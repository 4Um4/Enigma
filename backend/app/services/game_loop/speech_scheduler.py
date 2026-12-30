"""
path: /backend/app/services/game_loop/speech_scheduler.py
Назначение: Narrative Arbitration Layer. Арбитраж CommunicationIntent перед допуском к LLM.
Зависимости: app.services.memory.memory_manager
Основные сущности: SpeechScheduler
"""

from __future__ import annotations

import logging
from typing import Any, Dict, Optional

logger = logging.getLogger(__name__)


class SpeechScheduler:
    """
    Арбитр материализации речи (ADR-O-343).
    Решает, достойно ли намерение стать LLM-генерацией, основываясь на pacing, дедупликации и нарративной ценности.
    Живёт в infrastructure layer (game_loop), имеет право использовать wall-clock для pacing.
    """

    # IRON RIVER D-1/P0-2 (F2): admission на каузальной оси game_time
    # (1 тик = GAME_TICK_INTERVAL_SECONDS = 10 game-сек,
    # backend/app/core/constants.py:209). Прежние wall-секунды делали состав
    # реплик функцией реального времени (единственный оставшийся P0-генератор
    # кросс-процессного MISMATCH). Отношение порогов 1:2 сохранено.
    MINIMUM_RESPONSE_LATENCY_GAME_SEC = 120.0  # = 12 тиков между репликами NPC
    AMBIENT_MIN_RESPONSE_LATENCY_GAME_SEC = 600.0  # AMBIENT-CADENCE: 60 тиков для ambient-фона
    DEDUP_CONTEXT_TTL_GAME_SEC = 240.0  # = 24 тика; LLM-failure → честный повтор

    def __init__(self, memory_manager: Optional[Any] = None) -> None:
        self._memory_manager = memory_manager
        # Хранит wall-clock timestamp последней реплики NPC
        self._actor_last_speech_ts: Dict[str, float] = {}
        # Хранит wall-clock timestamp последней реплики в паре (для pacing диалога A->B->A)
        self._pair_last_speech_ts: Dict[str, float] = {}
        # Хранит сигнатуры контекста для дедупликации
        self._admitted_contexts: Dict[str, tuple[str, float]] = {}

    def admit(
        self,
        task_dict: dict,
        campaign_id: str = "",
        game_time_seconds: float = 0.0,
    ) -> tuple[bool, str]:
        """
        Арбитраж диалоговой задачи.
        Возвращает (True, "ADMITTED") если допущена.
        Возвращает (False, "PACING") если отклонена из-за тайминга (нужно вернуть в очередь).
        Возвращает (False, "DEDUP") если отклонена как дубликат (нужно уничтожить).

        IRON RIVER F2: время — каузальная ось game_time_seconds (от очереди,
        BUG-DLG-006). При 0.0 (легаси-вызов без оси) PACING срабатывает уже
        на первом admit (now-last=0 < MINIMUM_RESPONSE_LATENCY) — фактическое
        поведение; docstring-легенда «первая реплика всегда допущена» кодом
        не реализована (хвост S312/S313 — решение владельца IRON RIVER).
        """
        now = float(game_time_seconds)

        speaker_id = task_dict.get("owner_id", "")
        payload = task_dict.get("payload", {})
        target_id = payload.get("target_id", "all")
        pair_key = f"{speaker_id}->{target_id}"

        if not speaker_id:
            return True, "ADMITTED"  # Неизвестный спикер — пропускаем

        # 1. Minimum Response Latency (Human Pacing)
        last_speech = self._actor_last_speech_ts.get(speaker_id, 0.0)
        # AMBIENT-CADENCE (DEF-1 санитизация): PACING-пороги data-driven из
        # config.py; ambient-интенты (не produces_claim) получают отдельный,
        # более редкий порог — живые НПС-диалоги не замедляются.
        _cfg: Any = None
        try:
            # AMBIENT-CADENCE: SSOT настроек — модульный синглтон config.py
            from app.core.config import settings as _settings_mod

            _cfg = _settings_mod
        except Exception:
            _cfg = None
        _latency = float(getattr(_cfg, "speech_pacing_latency_game_sec", self.MINIMUM_RESPONSE_LATENCY_GAME_SEC))
        _lat_amb = float(
            getattr(_cfg, "speech_pacing_ambient_latency_game_sec", self.AMBIENT_MIN_RESPONSE_LATENCY_GAME_SEC)
        )
        _is_ambient = False
        try:
            # ADR-470-стык: семантика «ambient» консистентна с task_scheduler —
            # не claim И не requires_llm. Раньше talk (requires_llm=True,
            # produces_claim=False) считался ambient → PACING 600 game-сек →
            # DENIED каждые <600 сек: NPC→NPC-реплики не успевали
            # материализоваться (INV-DIALOGUE-E2E-LLM «не материализовалась
            # за 214 тиков»).
            from app.domain.intent_profiles import produces_claim as _produces_claim
            from app.domain.intent_profiles import requires_llm_materialization as _requires_llm

            _it = payload.get("intent_type", "talk")
            _is_ambient = not _produces_claim(_it) and not _requires_llm(_it)
        except Exception:
            _is_ambient = False
        # Бюджет агенды (ADR-470: живая NPC→NPC речь теперь через LLM):
        # разговоры с игроком — быстрый порог; NPC→NPC-агенда — средний
        # (30 тиков), чтобы канон-очередь успевала дренироваться
        # (INV-DIALOGUE-E2E-LLM: реплики агенды при 120-сек пороге
        # не успевали за wall-окно прогона). AMBIENT-класс (запечатан) —
        # редкий порог как прежде.
        _npc_to_npc = bool(target_id) and target_id != "player" and speaker_id != "player"
        _latency_eff = _latency
        _gate_ts = last_speech
        if _is_ambient:
            _latency_eff = _lat_amb
        elif _npc_to_npc and not target_id.endswith("player"):
            # Пейсинг ПАРЫ (не актора): темп продолжающегося разговора задаёт
            # конкретная пара собеседников. Гонка 2026-12-30 (IPT INV-E2E,
            # флак 1/3): окно пейсинга актора открывалось в тот же тик, что и
            # окно агенды (болтовня с unknown), агендная задача всплывала из
            # очереди первой и обновляла last_speech — прямой разговор с
            # другим адресатом голодал по 300+ game-сек за круг, десятки
            # кругов подряд. _pair_last_speech и ранее писался (:132), но
            # никогда не читался — мёртвое поле по определению.
            _gate_ts = self._pair_last_speech_ts.get(pair_key, 0.0)
            _latency_eff = max(_latency, 300.0)
        if now - _gate_ts < _latency_eff:
            logger.debug(
                f"[SPEECH_SCHED] Denied {speaker_id}->{target_id}: Pacing limit "
                f"(now={now:.2f}, gate_ts={_gate_ts:.2f}, latency={_latency_eff})"
            )
            return False, "PACING"

        intent_type = payload.get("intent_type", "talk")
        topic = payload.get("topic", "наблюдение")

        # 2. Causal Context Deduplication
        causal_context_version = f"{speaker_id}->{target_id}:{intent_type}:{topic}"

        admitted_context, admitted_ts = self._admitted_contexts.get(pair_key, ("", 0.0))
        if admitted_context == causal_context_version:
            _ttl = float(getattr(_cfg, "speech_dedup_ttl_game_sec", self.DEDUP_CONTEXT_TTL_GAME_SEC))
            if now - admitted_ts < _ttl:
                logger.debug(f"[SPEECH_SCHED] Denied {speaker_id}: Duplicate context {causal_context_version}")
                return False, "DEDUP"

        # Допуск (SpeechAdmission granted)
        self._actor_last_speech_ts[speaker_id] = now
        self._pair_last_speech_ts[pair_key] = now
        self._admitted_contexts[pair_key] = (causal_context_version, now)

        logger.info(f"[SPEECH_SCHED] Admitted {speaker_id} -> {target_id} ({intent_type})")
        return True, "ADMITTED"

    def reset_context(self, task_dict: dict) -> None:
        """Сбрасывает DEDUP-блокировку, если LLM физически упала и реплика не состоялась."""
        speaker_id = task_dict.get("owner_id", "")
        payload = task_dict.get("payload", {})
        target_id = payload.get("target_id", "all")
        pair_key = f"{speaker_id}->{target_id}"

        if pair_key in self._admitted_contexts:
            del self._admitted_contexts[pair_key]
            logger.debug(f"[SPEECH_SCHED] Reset context for {pair_key} due to execution failure.")

    def cleanup_stale_contexts(self, game_time_seconds: float = 0.0) -> None:
        """Очистка устаревших контекстов (каузальная ось, IRON RIVER F2)."""
        self._admitted_contexts = {
            k: v
            for k, v in self._admitted_contexts.items()
            if (game_time_seconds - v[1]) < self.DEDUP_CONTEXT_TTL_GAME_SEC
        }
