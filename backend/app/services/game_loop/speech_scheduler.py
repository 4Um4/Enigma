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
    # (1 тик = 60 game-сек). Прежние wall-секунды делали состав реплик
    # функцией реального времени (единственный оставшийся P0-генератор
    # кросс-процессного MISMATCH). Отношение порогов 1:2 сохранено.
    MINIMUM_RESPONSE_LATENCY_GAME_SEC = 120.0  # = 2 тика между репликами NPC
    AMBIENT_MIN_RESPONSE_LATENCY_GAME_SEC = 600.0  # AMBIENT-CADENCE: 10 тиков для ambient-фона
    DEDUP_CONTEXT_TTL_GAME_SEC = 240.0  # = 4 тика; LLM-failure → честный повтор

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

        if not speaker_id:
            return True, "ADMITTED"  # Неизвестный спикер — пропускаем

        # 1. Minimum Response Latency (Human Pacing)
        last_speech = self._actor_last_speech_ts.get(speaker_id, 0.0)
        # AMBIENT-CADENCE (DEF-1 санитизация): PACING-пороги data-driven из
        # config.py; ambient-интенты (не produces_claim) получают отдельный,
        # более редкий порог — живые НПС-диалоги не замедляются.
        try:
            # AMBIENT-CADENCE: SSOT настроек — модульный синглтон config.py
            from app.core.config import settings as _cfg  # noqa: F811
        except Exception:
            _cfg = None
        _latency = float(getattr(_cfg, "speech_pacing_latency_game_sec", self.MINIMUM_RESPONSE_LATENCY_GAME_SEC))
        _lat_amb = float(getattr(_cfg, "speech_pacing_ambient_latency_game_sec", self.AMBIENT_MIN_RESPONSE_LATENCY_GAME_SEC))
        # AMBIENT-CADENCE (исправление прокси, срез V.0.5.4.8.1): ambient =
        # интент ВНЕ реестра INTENT_PROFILES (фон: greeting/наблюдения).
        # Прежний прокси "не produces_claim" после S216 (027.1) относил к
        # ambient живые диалоговые интенты (talk, player_reply,
        # request_service, trade) - порог 600 game-сек душил диалоги
        # (красные test_dialogue_cadence / test_duplicate_suppression).
        # Зарегистрированные канонические интенты - общий порог 120.
        try:
            from app.domain.intent_profiles import INTENT_PROFILES as _PROFILES

            _is_ambient = payload.get("intent_type", "talk") not in _PROFILES
        except Exception:
            _is_ambient = False
        if now - last_speech < (_lat_amb if _is_ambient else _latency):
            logger.debug(f"[SPEECH_SCHED] Denied {speaker_id}: Pacing limit (now={now:.2f}, last={last_speech:.2f})")
            return False, "PACING"

        intent_type = payload.get("intent_type", "talk")
        topic = payload.get("topic", "наблюдение")

        # 2. Causal Context Deduplication
        causal_context_version = f"{speaker_id}->{target_id}:{intent_type}:{topic}"
        pair_key = f"{speaker_id}->{target_id}"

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
