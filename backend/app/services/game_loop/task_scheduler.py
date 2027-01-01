"""
path: /backend/app/services/game_loop/task_scheduler.py
Назначение: Читает pending_tasks из scene_state, исполняет их через Executor'ы и публикует WorldEvent'ы.
Зависимости: app.domain.execution, app.services.execution.dialogue_executor, app.services.execution.dialogue_materializer
Основные сущности: TaskScheduler
"""

from __future__ import annotations

import logging
from concurrent.futures import Future as _CFFuture
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import Any, Iterable, Optional, cast

from app.core.loud_getattr import loud_getattr as _lg_la


# ADR-O-399: атомарный контейнер результата worker-задачи. Не SSOT, не шина,
# не manager — пассивные данные для deterministic commit на границе тика.
@dataclass(frozen=True)
class _TaskArtifactRecord:
    submit_tick: int
    task_id: str
    events: tuple
    dialogue_entry: Optional[dict]
    economy_talks: tuple
    speech_reset: Optional[dict]


from typing import Dict

from app.domain.communication import DialogueRequest
from app.domain.execution import (
    Materializer,
    QueuedTask,
    TaskExecutor,
    TaskKind,
    TaskPriority,
    TaskState,
)
from app.domain.intent_profiles import produces_claim, requires_dialogue_context
from app.services.events.event_bus import get_event_bus
from app.services.execution.dialogue_executor import DialogueExecutor
from app.services.execution.dialogue_materializer import DialogueMaterializer

logger = logging.getLogger(__name__)

# 021 Calibration candidates (behavior-identical extraction)
_DIALOGUE_TTL: float = 180.0
# IRON RIVER D-1 (F1b): TTL UI-кэша в ГЕЙМ-секундах (60 сек/тик × ~2 тика).
# Прежний wall-clock TTL (7с) несовместим с game-time осью timestamp (F1a).
# CALIBRATION_CANDIDATE: окно видимости реплики в UI при 60 сек/тик.
_RECENT_TTL_GAME_SEC: float = 120.0
_MAX_TASKS_PER_TICK: int = 1


class TaskScheduler:
    """
    Инфраструктурный компонент. Живёт в game_loop.
    Читает scene_state["pending_tasks"], вызывает исполнителей, генерирует события.
    """

    def __init__(
        self,
        router: Any = None,
        context_provider: Any = None,
        economy_tracker: Any = None,
        belief_store: Any = None,
        memory_manager: Any = None,
        confession_parser: Any = None,
        npc_states_provider: Any = None,
        epistemic_store: Any = None,
    ) -> None:
        from app.services.execution.npc_conversation import NpcConversation

        self._executors: Dict[TaskKind, TaskExecutor] = {
            TaskKind.DIALOGUE: DialogueExecutor(
                router,
                context_provider,
                belief_store=belief_store,
                memory_manager=memory_manager,
                confession_parser=confession_parser,
                epistemic_store=epistemic_store,
            )
        }
        # ADR-O-342: Сохраняем для проверки STM при резолве цели
        self._memory_manager = memory_manager
        # B (пункт 10, решение Мастера 2026-09-11): провайдер NPC-статов для
        # liveness-гейта диалоговых задач (Callable[[campaign_id], list[dict]]).
        # None = гейт выключен (fail-open) — sandbox/тесты без wiring как раньше.
        self._npc_states_provider = npc_states_provider
        # Блокер 5: Sims-слой для ambient-диалогов без LLM
        self._ambient_executor: NpcConversation = NpcConversation()

        # P5-B: PropositionVerifier wired через RouterAdapter.
        # Production (router is not None): реальный PropositionVerifier с LLM.
        # LLM-free (router=None): _verifier=None → fail-closed в materializer'е
        #   (candidate proposition suppress'ится, ERROR-лог).
        # Это НЕ default-Passthrough: тесты P1-P4, желающие структурную передачу,
        # должны ЯВНО подменить _materializers["dialogue_line"] на
        # DialogueMaterializer(proposition_verifier=PassthroughVerifier()) в
        # своём setUp (через _install_sync_pool или эквивалент).
        from app.services.cognition.proposition_verifier import PropositionVerifier
        from app.services.cognition.router_adapter import RouterAdapter

        _proposition_verifier: Any = None
        if router is not None:
            _proposition_verifier = PropositionVerifier(
                llm=RouterAdapter(router, agent_name="verifier"),
                timeout=5.0,
                max_tokens=8,
            )
            logger.info(
                "P5-B: PropositionVerifier wired (router=%s, timeout=5.0s)",
                type(router).__name__,
            )
        else:
            logger.warning(
                "P5-B: TaskScheduler initialized without router — "
                "proposition_verifier=None, materializer will be fail-closed. "
                "Acceptable for LLM-free tests with explicit materializer override; "
                "in production it is a misconfiguration."
            )

        self._materializers: Dict[str, Materializer] = {
            "dialogue_line": DialogueMaterializer(proposition_verifier=_proposition_verifier)
        }
        # BUG-N8 FIX: Инъекция EconomyTracker для трекинга разговоров
        self._economy_tracker = economy_tracker
        # BUG-DL-12: Кэш последних реплик для Speech Bubbles (TTL 180 сек игрового времени)
        self._recent_dialogues: list = []
        self._dialogue_ttl = _DIALOGUE_TTL
        # ADR-O-343 FIX: Блокировка для защиты _recent_dialogues от гонки с ThreadPoolExecutor
        import threading

        self._dialogue_lock = threading.Lock()
        # P1 FIX: Асинхронный пул для неблокирающего выполнения LLM
        # ADR-O-343 FIX: Сериализация LLM-вызовов (max_workers=1).
        # router.py не поддерживает concurrency > 1 (aborting stuck request bug).
        # SpeechScheduler гарантирует отсутствие спама, поэтому 1 поток безопасен и стабилен.
        self._executor_pool = ThreadPoolExecutor(max_workers=1)
        # ADR-O-342: Счётчик тихих отказов (для Causal Probes / IPT)
        self.failed_tasks = 0
        # ADR-O-399: Task Worker Outbox. Lifetime = от submit до первой
        # разрешённой drain boundary (может пересекать несколько тиков —
        # completion-время воркера не является канонической категорией).
        # Писатель push — воркер (под локом), потребитель — main-thread drain.
        self._task_outbox: list = []
        self._task_outbox_lock = threading.Lock()
        # ADR-O-343: Счётчик всех задач, попавших в обработку (для IPT INV-DIALOGUE-INIT)
        self.total_processed_tasks = 0
        self._spatial_query_service = None
        from app.services.execution.dialogue_queue import DialogueQueue

        self._dialogue_queue = DialogueQueue()
        # S262: множество enqueue-дедупа (speaker, intent) — см. DLG_ENQ_DEDUP
        self._enqueued_keys: set = set()
        # S203.4 (ADR-O-365, D-2): outbox терминалов task-исполнителя.
        # Воркеры пула НИКОГДА не пишут реестр (single-writer); sync-применение —
        # drain_commitment_outbox (вход execute_pending + безусловно из idle_tick).
        self._commitment_outbox: list = []
        self._commitment_outbox_lock = threading.Lock()
        logger.info("[TASK_SCHED] DialogueQueue initialized")

    def _owner_is_dead(self, campaign_id: str, owner_id: str) -> bool:
        """B (пункт 10): True только при доказанном life_status=DEAD владельца
        задачи — канонический ADR-O-365 terminal-mapping «actor DEAD → EXPIRED»
        (достройка заявленного мэппинга, НЕ новая система смерти). Fail-open по
        S198-паритету: провайдер не задан / владелец не найден / ошибка → False
        (задача исполняется; возрастной M-29 разбирает брошенные). Чтение —
        мир не мутируется."""
        if not self._npc_states_provider or not owner_id:
            return False
        try:
            _states = self._npc_states_provider(campaign_id) or []
        except Exception as _prov_err:
            logger.warning(f"[TASK_SCHED] liveness-gate provider failed: {_prov_err}")
            return False
        for _n in _states:
            if not isinstance(_n, dict):
                continue
            if _n.get("npc_id") == owner_id or _n.get("id") == owner_id:
                _bs = _n.get("body_state") or {}
                return _bs.get("life_status") == "DEAD"
        return False

    def _owner_is_sleeping(self, campaign_id: str, owner_id: str) -> bool:
        """SLEEP-GUARD (ambient): True только при доказанном sleeping/resting
        владельца задачи — предикат тот же, что SLEEP_GUARD pipeline_runner
        (routine.current). Спящий не болтает: canned-реплики NpcConversation
        «во сне» без адресата — дефект эпистемики канала. Fail-open по
        S198-паритету: провайдер не задан / владелец не найден / ошибка →
        False (задача исполняется). Чтение — мир не мутируется."""
        if not self._npc_states_provider or not owner_id:
            return False
        try:
            _states = self._npc_states_provider(campaign_id) or []
        except Exception as _prov_err:
            logger.warning(f"[TASK_SCHED] sleep-gate provider failed: {_prov_err}")
            return False
        for _n in _states:
            if not isinstance(_n, dict):
                continue
            _nid = _n.get("npc_id") or _n.get("id")
            if _nid == owner_id and str(_n.get("routine", {}).get("current", "")) in ("sleeping", "resting"):
                return True
        return False

    def _owner_intent_flees(self, campaign_id: str, owner_id: str) -> bool:
        """[GC-I01-E2] GC-INTERRUPT-01: True только при доказанном текущем
        intent='flee' владельца — воля владельца ушла из разговора
        (E1b-провод: NPCState.intent -> npc_dict -> снапшот провайдера).
        Зеркало _owner_is_dead; fail-open S198-паритет (нет провайдера/
        не найден/ошибка -> False -> исполнение). Чтение — мир не мутируется."""
        if not self._npc_states_provider or not owner_id:
            return False
        try:
            _states = self._npc_states_provider(campaign_id) or []
        except Exception as _prov_err:
            logger.warning(f"[TASK_SCHED] stale-intent-gate provider failed: {_prov_err}")
            return False
        for _n in _states:
            if not isinstance(_n, dict):
                continue
            if _n.get("npc_id") == owner_id or _n.get("id") == owner_id:
                return bool(_n.get("intent") == "flee")
        return False

    def _owner_cannot_speak(self, campaign_id: str, owner_id: str) -> bool:
        """EMB-1 E1.1 (SPEAK-GATE): True только при доказанной неспособности
        тела говорить (derive_can_speak по живому состоянию владельца —
        тот же npc-дикт, из которого executor строит NPCState через
        load_l2_state_from_runtime_dict). Зеркало _owner_is_dead/
        _owner_intent_flees; fail-open (нет провайдера / не найден /
        ошибка → False → исполнение; dispatch-флаг закрывает обычный
        случай, здесь — только расхождение). Чтение — мир не мутируется."""
        if not self._npc_states_provider or not owner_id:
            return False
        try:
            _states = self._npc_states_provider(campaign_id) or []
        except Exception as _prov_err:
            logger.warning(f"[TASK_SCHED] speak-gate provider failed: {_prov_err}")
            return False
        for _n in _states:
            if not isinstance(_n, dict):
                continue
            if _n.get("npc_id") == owner_id or _n.get("id") == owner_id:
                try:
                    from app.services.npc.npc_loader import load_l2_state_from_runtime_dict
                    from app.services.verbalization.state_interpreter import StateInterpreter

                    _state = load_l2_state_from_runtime_dict(_n)
                    return not StateInterpreter().derive_can_speak(_state.posture, _state.conditions)
                except Exception as _gate_err:
                    logger.warning(f"[TASK_SCHED] speak-gate derive failed: {_gate_err}")
                    return False
        return False

    @staticmethod
    def _is_player_reply_task(task_dict: dict) -> bool:
        return bool(task_dict.get("payload", {}).get("intent_type") == "player_reply")

    def set_epistemic_wiring(
        self,
        discovery_bridge: Any = None,
        npc_states_provider: Any = None,
        relationship_provider: Any = None,
        subject_resolver: Any = None,
        epistemic_store: Any = None,
    ) -> None:
        """P6/E1 (S255): проброс игрок-контура P3→P4→P5→P6 в DialogueExecutor
        (late-binding; прецедент set_spatial_query_service)."""
        _dlg = self._executors.get(TaskKind.DIALOGUE)
        if _dlg is None:
            logger.warning("[TASK_SCHED] set_epistemic_wiring: DialogueExecutor отсутствует")
            return
        cast(Any, _dlg).set_epistemic_wiring(
            discovery_bridge=discovery_bridge,
            npc_states_provider=npc_states_provider,
            relationship_provider=relationship_provider,
            subject_resolver=subject_resolver,
            epistemic_store=epistemic_store,
        )

    def set_spatial_query_service(self, sqs: Any) -> None:
        """Инъекция SpatialQueryService для Social Target Resolver."""
        self._spatial_query_service = sqs

    # ── S203.4 (ADR-O-365, D-2): outbox терминалов ──────────────────────

    def _record_task_outcome(
        self, npc_id: str, outcome: str, fail_reason: str = "", interrupt_reason: str = ""
    ) -> None:
        """Воркер/синхронный путь → thread-safe outbox. Реестр НЕ пишется здесь.
        [GC-I01-E2] interrupt_reason — четвёртая позиция кортежа (D-6:
        причина прерывания ≠ причина провала; закон №16 — единый реестр)."""
        with self._commitment_outbox_lock:
            self._commitment_outbox.append(  # [GC-I01-E2] 4-позиция: interrupt_reason
                (npc_id, outcome, fail_reason or None, interrupt_reason or None)
            )

    def drain_commitment_outbox(self, scene_state: dict) -> None:
        """Единственная точка применения терминалов task → реестр.

        Вызывается: (а) на входе execute_pending (покрывает calibration/тесты),
        (б) безусловно из idle_tick между execute_pending и unlock_tick
        (F23: тихие тики не создают backlog). terminal_tick = тик дренажа —
        честный момент наблюдения. Executor-mismatch (гонка/ambient) →
        mirror_task_terminal сам откажется без мутации.
        """
        if not self._commitment_outbox:
            return
        from app.services.action.commitment_registry import CommitmentRegistry

        _tick = scene_state.get("tick", 0)
        with self._commitment_outbox_lock:
            _batch = self._commitment_outbox
            self._commitment_outbox = []
        for _entry in _batch:  # [GC-I01-E2] 4-кортежи; legacy 3-кортежи живы
            _npc_id = _entry[0]
            _outcome = _entry[1]
            _fail = _entry[2] if len(_entry) > 2 else None  # noqa: ENIGMA001  # None = валидное отсутствие данных, не failure
            _interrupt = _entry[3] if len(_entry) > 3 else None  # noqa: ENIGMA001  # None = валидное отсутствие данных, не failure
            CommitmentRegistry.mirror_task_terminal(
                scene_state,
                _npc_id,
                _tick,
                _outcome,
                fail_reason=_fail,
                interrupt_reason=_interrupt,
            )

    def drain_task_worker_outbox(self, scene_state: dict) -> None:
        """ADR-O-399: deterministic commit артефактов воркера (main thread).

        Batch = артефакты, готовые к данной drain boundary (completion-время
        в канон не входит). Порядок записей — сортировка по стабильному ключу
        (submit_tick, task_id). Порядок эффектов per-record зеркалит прежнюю
        последовательность воркера: events → economy → dialogue → speech_reset.
        Две точки вызова: вход execute_pending + idle_tick до unlock_tick
        (симметрия S203.4/F23); третья точка запрещена. Обе — безусловные:
        pending_tasks == 0 не блокирует дренаж готовых артефактов.
        """
        if not self._task_outbox:
            return
        with self._task_outbox_lock:
            batch = self._task_outbox
            self._task_outbox = []
        batch.sort(key=lambda _r: (_r.submit_tick, _r.task_id))
        _bus = get_event_bus()
        for _rec in batch:
            for _ev in _rec.events:
                # ADR-O-399 Iter1: штамп событийного времени — submit_tick
                # (main thread). Единственный легальный источник event-time
                # для L1-датировки; arrival воркера в канон не входит.
                _payload = _lg_la(_ev, "payload", None)
                if isinstance(_payload, dict):
                    _payload.setdefault("event_tick", _rec.submit_tick)
                _bus.publish(_ev)
            for _npc, _tick in _rec.economy_talks:
                if self._economy_tracker:
                    self._economy_tracker.record_talk(_npc, _tick)
            if _rec.dialogue_entry is not None:
                # F9a (FIX Д-СВЯЗНОСТЬ): arrival_game_time — game-time точки дренажа
                # (main thread). Единственная точка append в кэш — здесь, штамп
                # ставится один раз, при поступлении реплики в кэш. Каузальная ось —
                # game-time (IRON RIVER F1a). ВАЖНО (шаг 2.9): тик дренажа зависит
                # от латентности LLM — поле НЕ детерминировано, в канон-хеш НЕ
                # входит (исключение: drift_laboratory._REALTIME_META_KEYS).
                _rec.dialogue_entry["arrival_game_time"] = scene_state.get("game_time_seconds", 0.0)
                with self._dialogue_lock:
                    self._recent_dialogues.append(_rec.dialogue_entry)
                # ADR-O-313: зеркалирование в scene_state — только здесь, main thread
                scene_state.setdefault("recent_dialogues", []).append(_rec.dialogue_entry)
            if _rec.speech_reset is not None and hasattr(self, "_speech_scheduler"):
                self._speech_scheduler.reset_context(_rec.speech_reset)

    def _push_task_artifact(
        self,
        submit_tick: int,
        task_id: str,
        events: list[Any],
        dialogue_entry: Any,
        talks: list[Any],
        speech_reset: Any,
    ) -> None:
        """ADR-O-399: единственный push воркера в outbox (данные, не эффекты)."""
        with self._task_outbox_lock:
            self._task_outbox.append(
                _TaskArtifactRecord(
                    submit_tick=submit_tick,
                    task_id=task_id,
                    events=tuple(events),
                    dialogue_entry=dialogue_entry,
                    economy_talks=tuple(talks),
                    speech_reset=speech_reset,
                )
            )

    def get_recent_dialogues(self, current_time: float) -> list:
        """Возвращает активные реплики для WorldSnapshotDTO.

        IRON RIVER D-1/P0-1 (F1b): единая каузальная ось. Запись timestamp =
        game_time (F1a); фильтр сравнивает game-time с game-time. UI-staleness
        переехал на real_ts (F1a) — отдельно, §15.2.

        F9a (FIX Д-СВЯЗНОСТЬ): окно жизни реплики отсчитывается от arrival —
        момента фактического поступления в кэш (drain), а не от сабмита.
        `timestamp` = game-time сабмита, но запись попадает в кэш только в
        дренаже через k тиков (латентность LLM-воркера), при этом Фаза 4
        (TopicExtractor) читает кэш ДО дренажа текущего тика — при TTL от
        сабмита тема «ответить: …» истекала до того, как адресат её читал.
        Фильтр берёт max(timestamp, arrival_game_time): для fast-path сабмит и
        дренаж совпадают, для LLM-путей окно продлевается легально; для записей
        без штампа (тесты, legacy) arrival=0 → работает прежнее поведение.

        Калибровка: 1 тик = GAME_TICK_INTERVAL_SECONDS = 10 game-сек
        (backend/app/core/constants.py:209); TTL 120 game-сек = 12 тиков.
        (Прежний комментарий «60 сек/тик × 2 тика» не соответствовал коду.)
        """
        with self._dialogue_lock:
            self._recent_dialogues = [
                d
                for d in self._recent_dialogues
                if (current_time - max(d.get("timestamp", 0.0), d.get("arrival_game_time", 0.0))) < _RECENT_TTL_GAME_SEC
            ]
            return list(self._recent_dialogues)

    async def execute_player_replies_async(self, scene_state: dict, campaign_id: str) -> list[dict]:
        """Process player-reply dialogue tasks through the executor pool without blocking the event loop.

        RE-D2 FIX (Variant Б, вердикт Мастера 2026-11-18): player_reply tasks
        ранее вызывались SYNC из execute_pending в event loop thread.
        request_for_agent детектил running loop → RE-D2 raise → NPC_SPOKE
        не публиковался → NPC молчал. Этот метод отправляет задачи в существующий
        _executor_pool и асинхронно ожидает результат через asyncio.wrap_future:
        не блокирует event loop, не создаёт поток на запрос, не меняет Router.
        """
        import asyncio

        pending = scene_state.get("pending_tasks", [])
        _game_time = scene_state.get("game_time_seconds", 0.0)
        direct_replies: list[dict] = []
        processed_indices: list[int] = []

        for _i, _td in enumerate(pending):
            if _td.get("kind") == "dialogue" and self._is_player_reply_task(_td):
                _future = self._executor_pool.submit(
                    self._process_tasks_async,
                    scene_state,
                    [_td],
                    campaign_id,
                    "player_reply",
                    _game_time,
                    scene_state.get("tick", 0),
                )
                direct_replies.extend(await asyncio.wrap_future(cast(_CFFuture[Iterable[dict[Any, Any]]], _future)))
                processed_indices.append(_i)

        # Удаляем обработанные player_reply tasks из pending — предотвращает
        # двойное исполнение при следующем вызове execute_pending (idle_tick).
        if processed_indices:
            scene_state["pending_tasks"] = [_td for _i, _td in enumerate(pending) if _i not in processed_indices]

        # S203.4 (D-2): drain outbox после player replies
        self.drain_task_worker_outbox(scene_state)
        self.drain_commitment_outbox(scene_state)

        return direct_replies

    def execute_pending(self, scene_state: dict, campaign_id: str) -> list[dict]:
        """Schedule remaining queued tasks (autonomous only).

        RE-D2 FIX: player_reply branch удалён — теперь обрабатывается
        execute_player_replies_async (async, через _executor_pool).
        Этот метод вызывается из sync контекстов (idle_tick, experiment_runner)
        и обрабатывает только autonomous tasks. Player_reply tasks в pending
        пропускаются autonomous loop (continue ниже) и будут обработаны
        execute_player_replies_async из run_turn (async context).
        """
        pending = scene_state.get("pending_tasks", [])
        # BUG-DLG-006 FIX: Используем game_time_seconds из scene_state вместо wall-clock.
        _game_time = scene_state.get("game_time_seconds", 0.0)

        # S203.4 (D-2): commit completed worker artifacts before dequeuing
        # autonomous tasks; includes any synchronous player reply above.
        self.drain_task_worker_outbox(scene_state)
        self.drain_commitment_outbox(scene_state)
        _queue_pending = self._dialogue_queue.pending_count() if hasattr(self._dialogue_queue, "pending_count") else 0
        if not pending and _queue_pending == 0:
            return []

        # ADR-O-343: SpeechScheduler Arbitration инициализируется здесь
        if not hasattr(self, "_speech_scheduler"):
            from app.services.game_loop.speech_scheduler import SpeechScheduler

            self._speech_scheduler = SpeechScheduler(self._memory_manager)

        # [GC-I01-E2] GC-INTERRUPT-01: причина прерывания (закон №16, локальный
        # импорт — прецедент файла; шрам-закон №1: поверхность перед использованием).
        from app.domain.action_commitment import INTERRUPT_TASK_STALE_INTENT
        from app.domain.intent_profiles import materialization_route  # локальный прецедент файла (шрам-закон №1)

        for task_dict in pending:
            if task_dict.get("kind") == "dialogue":
                if self._is_player_reply_task(task_dict):
                    continue
                speaker_id = task_dict.get("owner_id", "")
                _payload = task_dict.get("payload", {})
                _tone = _payload.get("emotional_state", "neutral").upper()
                _intent_type = _payload.get("intent_type", "")
                _has_prop = bool(_payload.get("proposition"))
                import os as _b4diag_os

                if _b4diag_os.environ.get("B4_PROP_DIAG"):
                    logger.info(
                        "[B4_PROP] stage=scheduler_gate speaker=%s intent=%r has_prop=%s",
                        speaker_id,
                        _intent_type,
                        _has_prop,
                    )

                # LLM-MATERIALIZATION-001: materialization_route импортирован на уровне модуля (строка 42).
                # S216 FIX (027.1): Fast-path для задач, не требующих LLM (warn, spread_rumor, steal).
                # Они исполняются синхронно, минуя DialogueQueue, чтобы не создавать backlog.
                # LLM-MATERIALIZATION-001 (вердикт Мастера 2026-12-31): маршрут
                # материализации вместо дефолт-ловушки «неизвестный → LLM».
                # Silent-интенты (approach, change_role, ... — 82% допусков λ в
                # замере LLM-THROUGHPUT-001) идут fast-path без LLM; неизвестный
                # без proposition — карантин (не в LLM, не молча); неизвестный
                # с proposition — в LLM (причинный груз P3 защищён).
                _route = materialization_route(_intent_type, has_proposition=_has_prop)
                if _route == "quarantine":
                    logger.warning(
                        f"[TASK_SCHED] INTENT_QUARANTINE: speaker={speaker_id} intent={_intent_type!r} "
                        f"→ QUARANTINED (неизвестный интент без proposition; "
                        f"зарегистрируйте профиль в intent_profiles.INTENT_PROFILES)"
                    )
                    self._record_task_outcome(speaker_id, "QUARANTINED", fail_reason="unknown_intent")
                    continue
                _requires_llm = _route == "llm" or (
                    _intent_type == "spread_rumor" and _payload.get("proposition") is not None
                )
                if not _requires_llm:
                    # FIX [4]: fast-path исполняется СИНХРОННО на вызывающем потоке
                    # (не через _executor_pool). warn/spread_rumor/steal не используют
                    # LLM (stub-режим или детерминированный текст) → мгновенно. Пул с
                    # max_workers=1 (ADR-O-343) более не блокирует доставку: warn-задача
                    # публикует NPC_SPOKE и обновляет EpistemicStore ДО возврата из
                    # execute_pending → поллинг видит conf в том же тике.
                    # LLM-задачи (talk и др.) остаются на пуле — ADR-O-343 не нарушен.
                    # B (пункт 10): liveness-гейт fast-path — тот же ADR-O-365
                    # terminal-mapping, main-thread sync-ветка (как DEDUP).
                    if self._owner_is_dead(campaign_id, speaker_id):
                        self._record_task_outcome(speaker_id, "EXPIRED")
                        logger.info(
                            f"[TASK_SCHED] liveness-gate (fast-path): owner={speaker_id} "
                            f"DEAD → task EXPIRED (mid-generation interrupt)"
                        )
                        continue
                    # [GC-I01-E2] GC-INTERRUPT-01: flee-гейт fast-path (после
                    # death-check): warn/spread_rumor убегающего тоже не
                    # материализуются — воля владельца сильнее типа задачи.
                    if self._owner_intent_flees(campaign_id, speaker_id):
                        self._record_task_outcome(
                            speaker_id, "INTERRUPTED", interrupt_reason=INTERRUPT_TASK_STALE_INTENT
                        )
                        logger.info(
                            f"[TASK_SCHED] stale-intent-gate (fast-path): owner={speaker_id} "
                            f"intent=flee → task INTERRUPTED (TASK_STALE_INTENT)"
                        )
                        continue
                    # FIX (S271, предгейт P1): fast-path omitил submit_tick →
                    # дефолт 0 → _TaskArtifactRecord.submit_tick=0 → event_tick=0
                    # в drain. Симметрично dequeue-пути —
                    # восстановление существующего контракта, не новая семантика.
                    self._process_tasks_async(
                        scene_state, [task_dict], campaign_id, "canonical", _game_time, scene_state.get("tick", 0)
                    )
                    continue

                # S216 FIX (027.1): Классификация canonical/ambient через intent_profiles.
                # Если интент produces_claim=True ИЛИ payload содержит proposition -> canonical.
                # Иначе -> ambient. Это предотвращает переполнение canonical-очереди
                # экономическими и социальными интентами без proposition.
                # S216 FIX (027.1) + AMBIENT-SIMS-SEAL (вердикт Мастера 2026-12-30):
                # Классификация canonical/ambient. LLM-требующие интенты (talk и
                # др. requires_llm) — ВСЕГДА canonical (DialogueExecutor): раньше
                # talk без proposition падал в ambient и исполнялся заготовленной
                # Sims-фразой — LLM не звался вовсе (в облачках был canned-шум,
                # «Монахиня убежала с наёмником» вместо живой речи). Sims-слой
                # запечатан (см. гейт ниже) — ambient остаётся только для не-LLM
                # не-claim интентов, и те в игру не публикуются.
                if _has_prop or produces_claim(_intent_type) or _requires_llm:
                    _task_type = "canonical"
                    _priority = 8  # Высокий приоритет по контракту DialogueQueue (выше = важнее)
                else:
                    _task_type = "ambient"
                    _priority = 3  # Низкий приоритет

                # AMBIENT-SIMS-SEAL (вердикт Мастера 2026-12-30): детерминированные
                # ambient-реплики («Монахиня убежала с наёмником» — Sims-слой
                # npc_conversation.py) в игру больше не идут — входы в файл фраз
                # перекрыты СПЕЦИАЛЬНО; слой остаётся сборником/учебным материалом
                # для будущих НПС-моделей. NPC→NPC живая речь — канонический
                # LLM-канал (canonical). Открытие слоя — только env
                # AMBIENT_SIMS_INGAME=1 (тесты канала ставят флаг сами).
                from app.domain.constants import AMBIENT_SIMS_INGAME as _sims_ingame

                if _task_type == "ambient" and not _sims_ingame:
                    logger.info(
                        f"[AMBIENT_SIMS_SEALED] skip: speaker={speaker_id} intent={_intent_type!r} "
                        f"(Sims-слой запечатан вердиктом Мастера 2026-12-30; входы в файл фраз обрублены)"
                    )
                    # Дедуп-ключ сбрасываем: интент честно не исполнен (не «висит
                    # в очереди») — S262-контракт дропа соблюдается на этом пути.
                    self._enqueued_keys.discard((speaker_id, _intent_type))
                    continue

                # S262 (очередной затор): enqueue-дедуп спикер+интент —
                # постоянные интенты (TRADE/CALL_FOR_HELP/OFFER_JOB каждый
                # тик от одного NPC) забивали очередь до капа 20, TALK
                # конкурировал со спамом в общем heap, ambient-потери
                # каждый тик (замер: 2-3 OVERFLOW/тик). Дедуп при enqueue
                # (а не dequeue): в очереди — не более одной задачи на
                # (speaker, intent); дубли skip с наблюдаемостью.
                # SpeechScheduler-pacing остаётся тормозом темпа; этот
                # гейт — тормозом заполнения. Множество живёт на
                # scheduler'е, очищается при dequeue/mark_completed.
                _enq_key = (speaker_id, _intent_type)
                if _enq_key in self._enqueued_keys:
                    # S262-багфикс (молчаливое исчезновение): дедуп-skip
                    # ОБЯЗАН завершать задачу честно — иначе интент висит
                    # в NPC-стейте без исполнителя → from_legacy-валидатор
                    # «intent without target» → TICK_CRASH (поймано тик-1
                    # superbox_social_deterministic). Протокол DEDUP-ветки:
                    # canonical → CANCELLED в реестре обязательств.
                    if _task_type == "canonical":
                        self._record_task_outcome(speaker_id, "CANCELLED")
                    logger.info(
                        "[DLG_ENQ_DEDUP] skip дубликата: speaker=%s intent=%s",
                        speaker_id,
                        _intent_type,
                    )
                    continue
                # S262: overflow-наблюдаемость (L4; закрывает молчаливую
                # потерю Н-56): при enqueue на полной очереди — WARNING.
                _queue_full = (
                    self._dialogue_queue.pending_count() >= 20
                    if hasattr(self._dialogue_queue, "pending_count")
                    else False
                )
                if _queue_full:
                    logger.warning(
                        "[DLG_QUEUE_OVERFLOW] enqueue при полной очереди "
                        f"(pending>=20, speaker={speaker_id}, "
                        f"intent={task_dict.get('payload', {}).get('intent_type', '?')})"
                    )
                self._enqueued_keys.add(_enq_key)
                self._dialogue_queue.enqueue(
                    task_type=_task_type,
                    payload={
                        "speaker_id": speaker_id,
                        "task_dict": task_dict,
                    },
                    priority=_priority,
                    game_time_seconds=_game_time,
                )

        # BUG-CORE-010 / BUG-DLG-005 FIX: Диалоговые задачи перенесены в DialogueQueue.
        # Удаляем их из pending_tasks, чтобы предотвратить бесконечный ре-enqueue и спам кучи.
        # Non-dialogue задачи (если появятся в будущем) остаются в pending.
        scene_state["pending_tasks"] = [t for t in pending if t.get("kind") != "dialogue"]

        # ADR-O-343: Жёсткий лимит 1 задача на тик для размеренного пейсинга (Human Pacing).
        # В сочетании с SpeechScheduler (2 сек) это даёт плавную последовательность реплик.
        # _MAX_TASKS_PER_TICK moved to module level (021)
        # S262 (DLG-стабилизация, приказ Мастера): адаптивный дренаж —
        # при переполнении очереди (>10) лимит 3/тик, иначе базовый 1.
        # Честный pacing остаётся за SpeechScheduler (2 тика/спикер);
        # дренаж лишь перестаёт душить очередь: enqueue (интент/NPC/тик)
        # стабильно превышал дренаж 1/тик → очередь на капе 20 →
        # молчаливая потеря задач (DLG_QUEUE OVERFLOW, Н-56) → реплики-
        # лотерея (25/3/0/0 в замерах S262).
        _pending_now = self._dialogue_queue.pending_count() if hasattr(self._dialogue_queue, "pending_count") else 0
        _drain_limit = _MAX_TASKS_PER_TICK + 2 if _pending_now > 10 else _MAX_TASKS_PER_TICK
        _processed_count = 0

        while _processed_count < _drain_limit:
            _eligible = self._dialogue_queue.dequeue_next(game_time_seconds=_game_time)
            if not _eligible:
                break

            task_dict = _eligible.payload.get("task_dict", {})
            # S196 FIX: task_type хранится на уровне объекта QueuedDialogue, не внутри payload.
            # Ранее всегда падало в "canonical", отправляя ambient-задачи в LLM (нарушение ADR-O-342).
            _task_type = getattr(_eligible, "task_type", "canonical")

            # SLEEP-GUARD (ambient): спящий спикер не болтает. Дроп ambient-
            # задачи ДО admit (не тратим pacing-слот). Ambient вне владения
            # (D-8) — дроп безопасен ноу-оп; canonical не трогаем (свой
            # жизненный цикл). Анатомия = прецедент liveness/flee-гейтов.
            if _task_type == "ambient" and self._owner_is_sleeping(campaign_id, task_dict.get("owner_id", "")):
                logger.info(
                    f"[TASK_SCHED] sleep-gate (dequeue): owner={task_dict.get('owner_id', '')} "
                    f"SLEEPING → ambient task dropped"
                )
                _sleep_intent = task_dict.get("payload", {}).get("intent_type", "")
                if _sleep_intent:
                    self._enqueued_keys.discard((task_dict.get("owner_id", ""), _sleep_intent))
                continue

            # ADR-O-343: Narrative Arbitration после извлечения из очереди
            # IRON RIVER D-1/P0-2 (F2): admission на каузальной оси —
            # game_time (в scope, BUG-DLG-006), не wall-clock.
            _admitted, _reason = self._speech_scheduler.admit(task_dict, campaign_id, game_time_seconds=_game_time)

            if not _admitted:
                if _reason == "PACING":
                    # Возвращаем в очередь для следующего тика.
                    # S262 (F2-регрессия): break был корректен для wall-clock-
                    # pacing (2 сек реального ожидания); на game-time оси
                    # (2 тика) PACING ОДНОГО спикера не должен блокировать
                    # чужие задачи — иначе первая непрошедшая разрывает
                    # весь дренаж (processed=1 при 20 ожидающих, S262-замер).
                    # continue: следующий кандидат очереди.
                    # Метрики очереди (вердикт Мастера): возврат через requeue —
                    # прежний «enqueue заново» выдавал новый task_id и новый
                    # enqueued_at, обнуляя возраст задачи на каждом PACING-
                    # отскоке (долгое ожидание/голодание были невидимы).
                    if hasattr(self._dialogue_queue, "requeue"):
                        self._dialogue_queue.requeue(_eligible)
                    else:  # мок в тестах без нового метода — прежний путь
                        self._dialogue_queue.enqueue(
                            task_type=_task_type,
                            payload=_eligible.payload,
                            priority=-_eligible.priority,  # heapq инвертирует обратно
                            game_time_seconds=_game_time,
                        )
                    continue
                elif _reason == "DEDUP":
                    # Уничтожаем спам-дубликат
                    if _task_type == "canonical":
                        self._record_task_outcome(task_dict.get("owner_id", ""), "CANCELLED")
                    # FIX: освобождаем ключ дедупа, задача покидает очередь
                    _dedup_intent = task_dict.get("payload", {}).get("intent_type", "")
                    if _dedup_intent:
                        self._enqueued_keys.discard((task_dict.get("owner_id", ""), _dedup_intent))
                    continue

            # ЧЕТЫРЕ МЕТРИКИ ОЧЕРЕДИ (вердикт Мастера, S462-бис): глубина,
            # ожидание задачи, старейшая задача, player-addressed latency.
            # Съём в момент старта обслуживания (dequeue + admit, main thread).
            # PACING-возвраты не сбрасывают возраст (requeue) — wait честен.
            # target из payload: latency игрока сравнивается с агендой NPC.
            _qm_wait = max(0.0, _game_time - _eligible.enqueued_at)
            _qm_pending = self._dialogue_queue.pending_count() if hasattr(self._dialogue_queue, "pending_count") else -1
            _qm_oldest = self._dialogue_queue.oldest_wait(_game_time) if hasattr(self._dialogue_queue, "oldest_wait") else -1.0
            logger.info(
                f"[QUEUE_METRICS] task_id={_eligible.task_id} wait_game={_qm_wait:.0f}s "
                f"pending={_qm_pending} oldest_wait_game={_qm_oldest:.0f}s "
                f"target={task_dict.get('payload', {}).get('target_id', '?')} "
                f"prio={-_eligible.priority} type={_task_type}"
            )

            # B (пункт 10, решение Мастера): liveness-гейт при dequeue — смерть
            # прерывает mid-generation: реплика мёртвого не материализуется,
            # задача получает EXPIRED по каноническому ADR-O-365 мэппингу
            # (жизненный цикл убитой задачи = прецедент DEDUP-ветки). Fail-open:
            # нет провайдера/не найден/ошибка → исполнение как раньше.
            if self._owner_is_dead(campaign_id, task_dict.get("owner_id", "")):
                self._record_task_outcome(task_dict.get("owner_id", ""), "EXPIRED")
                logger.info(
                    f"[TASK_SCHED] liveness-gate: owner={task_dict.get('owner_id', '')} "
                    f"DEAD → task EXPIRED (mid-generation interrupt)"
                )
                # FIX: освобождаем ключ, задача не будет исполнена
                _dead_intent = task_dict.get("payload", {}).get("intent_type", "")
                if _dead_intent:
                    self._enqueued_keys.discard((task_dict.get("owner_id", ""), _dead_intent))
                continue
            # [GC-I01-E2] GC-INTERRUPT-01: flee-гейт при dequeue (после
            # death-check). In-flight-политика = death-прецедент ADR-O-387:
            # гейт стоит до executor.execute — начатая генерация не отзывается.
            if self._owner_intent_flees(campaign_id, task_dict.get("owner_id", "")):
                self._record_task_outcome(
                    task_dict.get("owner_id", ""), "INTERRUPTED", interrupt_reason=INTERRUPT_TASK_STALE_INTENT
                )
                logger.info(
                    f"[TASK_SCHED] stale-intent-gate (dequeue): owner={task_dict.get('owner_id', '')} "
                    f"intent=flee → task INTERRUPTED (TASK_STALE_INTENT)"
                )
                # FIX: освобождаем ключ, задача прервана
                _flee_intent = task_dict.get("payload", {}).get("intent_type", "")
                if _flee_intent:
                    self._enqueued_keys.discard((task_dict.get("owner_id", ""), _flee_intent))
                continue
            # FIX: освобождаем ключ перед передачей в пул, задача покидает очередь
            _submit_intent = task_dict.get("payload", {}).get("intent_type", "")
            if _submit_intent:
                self._enqueued_keys.discard((task_dict.get("owner_id", ""), _submit_intent))

            # S448-DETERMINISTIC-AMBIENT: ambient-задача исполняется ЛОКАЛЬНО
            # (NpcConversation — Sims-слой без LLM), поэтому публикуется
            # синхронно на main thread: артефакт гарантированно попадает
            # в outbox до дренажа этого же тика. Раньше ambient ехал через
            # пул, и момент публикации зависел от планировщика ОС
            # (cold/warm-гонка дренажа → replay-determinism MISMATCH,
            # расхождение A/B с тика 1). Canonical (LLM) — по-прежнему
            # асинхронно (вердикт Мастера S448).
            if _task_type == "ambient":
                try:
                    self._process_tasks_async(
                        scene_state,
                        [task_dict],
                        campaign_id,
                        _task_type,
                        _game_time,
                        scene_state.get("tick", 0),
                    )
                except Exception as _amb_exc:  # noqa: ENIGMA001
                    # Инвариант 6: ошибка одной ambient-задачи не прерывает
                    # обработку остальных; терминал фиксируется ниже по
                    # существующему контракту _process_tasks_async.
                    logger.error(
                        f"[TASK_SCHEDULER] ambient sync FAILED task={task_dict.get('task_id', '?')} "
                        f"speaker={task_dict.get('owner_id', '?')}: {_amb_exc!r}",
                        exc_info=_amb_exc,
                    )
                _processed_count += 1
                continue

            # Запускаем в асинхронном пуле (только canonical/LLM-путь), чтобы
            # не блокировать idle_tick. Передаём _game_time явно, чтобы избежать
            # гонки с мутирующим scene_state.
            _fut = self._executor_pool.submit(
                self._process_tasks_async,
                scene_state,
                [task_dict],
                campaign_id,
                _task_type,
                _game_time,
                scene_state.get("tick", 0),
            )

            def _witness_future(
                f: Any, _tid: Any = task_dict.get("task_id", "?"), _spk: Any = task_dict.get("owner_id", "?")
            ) -> None:
                _exc = f.exception()
                if _exc is not None:
                    logger.error(
                        f"[TASK_SCHEDULER] worker future FAILED task={_tid} speaker={_spk}: {_exc!r}",
                        exc_info=_exc,
                    )

            _fut.add_done_callback(_witness_future)
            _processed_count += 1
        return []

    def _process_tasks_async(
        self,
        scene_state: dict,
        tasks: list,
        campaign_id: str = "",
        _task_type: str = "canonical",
        _game_time: float = 0.0,
        submit_tick: int = 0,
    ) -> list[dict]:
        """Фоновая обработка задач LLM (ADR-O-399: только compute, observable-эффекты — в drain)."""
        import os as _os
        import time

        dialogue_entries: list[dict] = []
        # ADR-O-399 / §15.2-паттерн DRIFT_*: test-only латентность воркера.
        # Моделирует время ГОТОВНОСТИ артефакта, не меняет его содержание —
        # гейт controlled-latency детерминизма. Production default = 0.
        _latency_ms = int(_os.environ.get("DRIFT_WORKER_LATENCY_MS", "0"))
        if _latency_ms > 0:
            time.sleep(_latency_ms / 1000.0)

        # S203.4: константы fail_reason для терминальных хуков (закон №16).
        # [GC-I01-E2] + INTERRUPT_TASK_STALE_INTENT (flee-гейт ниже).
        from app.domain.action_commitment import (
            FAIL_TASK_CRASH,
            FAIL_TASK_ERROR,
            INTERRUPT_TASK_STALE_INTENT,
        )

        # ADR-O-399: bus воркеру больше не нужен — publish только в drain
        # (main thread). Если это последнее использование get_event_bus в
        # функции — импорт ниже не встречается (проверяет structural probe).
        if not campaign_id:
            campaign_id = scene_state.get("campaign_id", "")

        for task_dict in tasks:
            # ADR-O-399: per-task коллекторы артефакта (сброс на каждой задаче)
            _events_collected: list = []
            _talks_collected: list = []
            _dlg_entry = None
            _speech_reset = None
            # B8 (пункт 10, №149/№151-ретракция): worker-гейт — последняя
            # точка прерывания mid-generation. Dispatch-гейты не покрывают
            # in-flight: задача сабмичена ДО смерти (владелец жил — гейты
            # честно прошли), воркер исполняет ПОСЛЕ. Проверка перед
            # executor.execute переспрашивает живость на каждом хопе
            # (enqueue→dequeue→submit→execute) — любые будущие dispatch-точки
            # закрыты by construction. EXPIRED — канонический ADR-O-365
            # terminal-mapping; outbox-дренаж воркера — прецедент D-2.
            if self._owner_is_dead(campaign_id, task_dict.get("owner_id", "")):
                self._record_task_outcome(task_dict.get("owner_id", ""), "EXPIRED")
                logger.info(
                    f"[TASK_SCHED] liveness-gate (worker): owner={task_dict.get('owner_id', '')} "
                    f"DEAD → task EXPIRED (mid-generation interrupt)"
                )
                continue
            # [GC-I01-E2] GC-INTERRUPT-01: flee-гейт worker — последний рубеж
            # до executor.execute (прецедент B8: задача, сабмиченная до
            # изменения воли, не исполняется; начатая генерация не отзывается).
            if self._owner_intent_flees(campaign_id, task_dict.get("owner_id", "")) and not self._is_player_reply_task(
                task_dict
            ):
                self._record_task_outcome(
                    task_dict.get("owner_id", ""), "INTERRUPTED", interrupt_reason=INTERRUPT_TASK_STALE_INTENT
                )
                logger.info(
                    f"[TASK_SCHED] stale-intent-gate (worker): owner={task_dict.get('owner_id', '')} "
                    f"intent=flee → task INTERRUPTED (TASK_STALE_INTENT)"
                )
                continue
            # EMB-1 E1.1 (SPEAK-GATE): worker-гейт — ТОЛЬКО расхождение
            # (payload говорил can_speak=True, живое тело уже не может;
            # семантика GC-INTERRUPT-01/B8). Обычный случай (флаг False при
            # dispatch) уходит в executor-гейт → честное «…» в журнале.
            # player_reply исключён (паритет flee-гейта). Терминал FAILED +
            # fail_reason speak_gate_blocked (S203.4/D-6) через outbox.
            _payload_can_speak = bool(task_dict.get("payload", {}).get("can_speak", True))
            if (
                _payload_can_speak
                and not self._is_player_reply_task(task_dict)
                and self._owner_cannot_speak(campaign_id, task_dict.get("owner_id", ""))
            ):
                self._record_task_outcome(task_dict.get("owner_id", ""), "FAILED", fail_reason="speak_gate_blocked")
                logger.info(
                    f"[TASK_SCHED] speak-gate (worker): owner={task_dict.get('owner_id', '')} "
                    f"cannot speak → task FAILED (speak_gate_blocked)"
                )
                continue
            self.total_processed_tasks += 1
            task = self._reconstruct_task(task_dict)
            if task is None:
                # ENIGMA-ARCH-038: Реконструкция провалена. Задача уже отброшена с ERROR-логом.
                continue

            # Блокер 5: Маршрутизация ambient -> NpcConversation, canonical -> DialogueExecutor
            executor: Any  # S313: два несводимых типа исполнителей в одной переменной
            # AMBIENT-SIMS-SEAL (вердикт Мастера 2026-12-30): финальный гейт — задачи,
            # приехавшие в ambient-очередь напрямую (минуя submit-классификацию),
            # до Sims-фраз не доходят. Слой запечатан СПЕЦИАЛЬНО (сборник/учебный
            # материал); открытие — только env AMBIENT_SIMS_INGAME=1 (тесты канала).
            if _task_type == "ambient":
                from app.domain.constants import AMBIENT_SIMS_INGAME as _sims_ingame

                if not _sims_ingame:
                    logger.info(
                        f"[AMBIENT_SIMS_SEALED] drop from queue: task={task.task_id} "
                        f"(Sims-слой запечатан вердиктом Мастера 2026-12-30)"
                    )
                    continue
                executor = self._ambient_executor
            else:
                executor = self._executors.get(task.kind)

            if not executor:
                logger.warning(f"[SCHEDULER] No executor for kind {task.kind}")
                if _task_type == "canonical":
                    self._record_task_outcome(task_dict.get("owner_id", ""), "CANCELLED")
                continue

            task.state = TaskState.PROCESSING
            task.campaign_id = campaign_id
            # S203.4: COMMITTED→EXECUTING (только canonical — ambient вне владения, D-8).
            if _task_type == "canonical":
                self._record_task_outcome(task.owner_id, "EXECUTING")

            # ADR-O-313: SocialTargetResolver — если цель не задана, выбираем ближнего NPC
            if isinstance(task.payload, DialogueRequest) and not task.payload.target_id:
                from dataclasses import replace as dc_replace

                from app.domain.communication import (
                    SELF_TALK_SENTINEL,  # Р-А: доменный сентинел вместо магической строки
                )

                _resolved_target = SELF_TALK_SENTINEL
                # C11 FIX: DialogueRequest уже импортирован на уровне модуля

                # P2 FIX: Использование SpatialQueryService для фильтрации по радиусу
                from app.services.spatial.spatial_query_service import (
                    SpatialQueryService,
                )

                _sqs = SpatialQueryService(
                    npc_positions=scene_state.get("npc_positions", {}),
                    scene_state=scene_state,
                    tick_id=int(scene_state.get("tick", 0)),
                )

                _candidates = []
                _all_npcs = [
                    nid
                    for nid in scene_state.get("npc_positions", {}).keys()
                    if nid != "player" and nid != task.owner_id
                ]
                for nid in _all_npcs:
                    _dist = _sqs.distance(task.owner_id, nid)
                    if _dist <= 5.0:
                        _candidates.append(nid)

                if _candidates:
                    # BUG-CORE-011 FIX: Используем KernelRNG вместо глобального random (ADR-O-301).
                    from app.services.npc.kernel_rng import KernelRNG

                    _tick = scene_state.get("tick", 0)
                    _rng = KernelRNG(tick=_tick, npc_id=task.owner_id, salt="task_target_resolve")
                    _resolved_target = _rng.choice(_candidates)

                task.payload = dc_replace(task.payload, target_id=_resolved_target)
                logger.debug(f"[SCHEDULER] Resolved missing target_id to '{_resolved_target}' for {task.owner_id}")

                # ADR-O-342: Hard Contract. Если STM пуст для резолвнутой цели, меняем intent на approach
                if (
                    self._memory_manager
                    and task.payload.intent_type not in ("greeting", "approach")
                    and requires_dialogue_context(task.payload.intent_type)
                ):
                    _stm_check = self._memory_manager.get_stm_prompt_block_pair(
                        campaign_id, task.owner_id, _resolved_target
                    )
                    if not _stm_check:
                        logger.debug(
                            f"[SCHEDULER] Intercept {task.owner_id} -> {_resolved_target}: No STM, changing intent '{task.payload.intent_type}' to 'approach'"
                        )
                        task.payload = dc_replace(task.payload, intent_type="approach")

            # F7-E2E (FIX тихая потеря): executor.execute — генератор; исключение
            # до первого yield всплывает только при итерации, future пула его
            # молча глотает — задача исчезает без следа (прогон 2026-12-13:
            # canonical-задача admittена, LLM-вызов не состоялся, лог пуст).
            # Честный терминал FAILED + witness-лог — прецедент F6
            # (Materializer failed, единый терминал на задачу).
            try:
                artifacts = list(executor.execute(task))
            except Exception as exec_exc:
                logger.error(
                    f"[SCHEDULER] Executor failed for task {task.task_id} "
                    f"(speaker={task.owner_id}, type={_task_type}): {exec_exc}",
                    exc_info=True,
                )
                task.state = TaskState.FAILED
                if _task_type == "canonical":
                    self._record_task_outcome(task.owner_id, "FAILED", fail_reason=f"executor: {exec_exc}")
                continue

            try:
                for artifact in artifacts:
                    if artifact.success:
                        materializer = self._materializers.get(artifact.result_type)
                        if materializer:
                            try:
                                events = materializer.materialize(artifact)
                                # ADR-O-399: publish из воркера запрещён — события
                                # уходят в артефакт, применяются в drain (main thread)
                                for ev in events:
                                    _events_collected.append(ev)
                            except Exception as mat_exc:
                                # F6 (FIX тихая потеря): материализатор упал —
                                # применение не состоялось, артефакт не имеет права
                                # числиться success. Честный терминал FAILED с
                                # fail_reason; COMPLETED переносён ниже — единый
                                # терминал на задачу (без COMPLETED→FAILED-пары).
                                logger.error(
                                    f"[SCHEDULER] Materializer failed for task {task.task_id}: {mat_exc}", exc_info=True
                                )
                                task.state = TaskState.FAILED
                                if _task_type == "canonical":
                                    self._record_task_outcome(
                                        task.owner_id, "FAILED", fail_reason=f"materializer: {mat_exc}"
                                    )
                                continue
                        else:
                            logger.warning(f"[SCHEDULER] No materializer for result_type={artifact.result_type}")
                            events = []

                        task.state = TaskState.FINISHED
                        if _task_type == "canonical":
                            self._record_task_outcome(task.owner_id, "COMPLETED")
                        logger.info(
                            f"[TASK_SCHED] dialogue executed: speaker={task.owner_id} target={task.payload.target_id if hasattr(task.payload, 'target_id') else 'unknown'}"
                        )

                        # ADR-O-313: Кэшируем реплику для Speech Bubbles
                        if artifact.result_type == "dialogue_line" and events:
                            # D1 FIX (NPC_SPEECH_SILENCE_ROOT_CAUSE §6.4): select NPC_SPOKE
                            # explicitly, не последний event из цикла. Прежний код строил
                            # _dlg_entry из ev — loop variable, после `for ev in events:`
                            # указывающей на ПОСЛЕДНИЙ event. Когда materializer возвращает
                            # [NPC_SPOKE, COMMUNICATION_CLAIM], ev = COMMUNICATION_CLAIM, у
                            # которого нет payload.text — пузырь речи терялся.
                            from app.services.events.event_types import EventType as _EventType

                            _speech_event = next(
                                (e for e in events if e.type == _EventType.NPC_SPOKE.value),
                                None,
                            )
                            if _speech_event is not None:
                                # BUG-N8 FIX: Регистрируем разговор в EconomyTracker
                                if self._economy_tracker:
                                    # ADR-O-399: observable economy — в drain
                                    _talks_collected.append((_speech_event.source, scene_state.get("tick", 0)))
                                import time

                                _dlg_entry = {
                                    "speaker_id": _speech_event.source,
                                    "target_id": _speech_event.payload.get("target_id", ""),
                                    "text": _speech_event.payload.get("text", ""),
                                    # Проброс exposure: материален в ev.payload (DialogueMaterializer),
                                    # потребитель — NarrativeProjector (delivery_type для портретов).
                                    # Чинит потерю provenance в ручной сборке entry.
                                    "exposure": _speech_event.payload.get("exposure", "normal"),
                                    # F4 (FIX Д-ОБЛОКА, ADR-O-404/409): проброс event_id —
                                    # NarrativeProjector ожидает его снаружи, без него
                                    # клик-облако → журнал (ADR-O-409) не работал.
                                    # UUID детерминирован (md5-сид) — в канон-хеш легален.
                                    "event_id": str(_lg_la(_speech_event, "event_id", "") or ""),
                                    # IRON RIVER D-1/P0-1 (F1a): timestamp — каузальная
                                    # ось game_time (значение уже в точке записи, :564),
                                    # детерминирован и входит в канон-хеш; real_ts —
                                    # UI-staleness (§15.2-исключение), из хеша исключён.
                                    "timestamp": _game_time,
                                    "real_ts": time.time(),
                                    # ADR-O-343 FIX: Используем зафиксированное время тика, чтобы избежать гонки с scene_state.
                                    "game_time": _game_time,
                                }
                                dialogue_entries.append(_dlg_entry)
                                # ADR-O-399: append в RAM-кэш перенесён в drain (main thread);
                                # _dlg_entry уходит в артефакт как есть
                                # ADR-O-313 FIX: Зеркалим в scene_state, иначе CDS видит 0 реплик (INV-DIALOGUE-PIPELINE)
                                # ADR-O-399: зеркалирование в scene_state — только в drain
                    else:
                        logger.error(f"[SCHEDULER] Task {task.task_id} failed: {artifact.error_message}")
                        task.state = TaskState.FINISHED  # Пока без сложного ретрая
                        if _task_type == "canonical":
                            self._record_task_outcome(task.owner_id, "FAILED", FAIL_TASK_ERROR)
                        self.failed_tasks += 1
                        # ADR-O-343: Сбрасываем DEDUP в SpeechScheduler, чтобы NPC мог повторить попытку
                        if hasattr(self, "_speech_scheduler"):
                            # ADR-O-399: мутация admission-состояния — в drain
                            _speech_reset = task_dict
            except Exception as task_exc:
                logger.error(f"[SCHEDULER] Crashed during task execution {task.task_id}: {task_exc}", exc_info=True)
                if _task_type == "canonical":
                    # Закрывает PROCESSING-лимбо (F9): crash-исполнение = FAILED.
                    self._record_task_outcome(task.owner_id, "FAILED", FAIL_TASK_CRASH)
                self.failed_tasks += 1
                if hasattr(self, "_speech_scheduler"):
                    # ADR-O-399: reset admission-состояния — в drain (главный поток)
                    _speech_reset = task_dict
                break
            finally:
                # ADR-O-399: артефакт задачи уходит в outbox при любом исходе
                # (success / failed / crash) — эффекты применит drain.
                self._push_task_artifact(
                    submit_tick,
                    task.task_id,
                    _events_collected,
                    _dlg_entry,
                    _talks_collected,
                    _speech_reset,
                )
        return dialogue_entries

    def _reconstruct_task(self, task_dict: dict) -> "Optional[QueuedTask]":
        """Собирает QueuedTask из словаря (после JSON сериализации).

        ENIGMA-ARCH-038: Строгая реконструкция без silent fallback'ов.
        Canonical reconstruction failure → FAILED / drop (никогда не raw dict).
        """
        from app.domain.communication import DialogueRequest, ExposureLevel

        payload_dict = task_dict.get("payload", {})
        task_id = task_dict.get("task_id", "UNKNOWN")

        # 1. Строгое восстановление Kind
        kind_str = task_dict.get("kind")
        try:
            kind = TaskKind(kind_str)
        except (ValueError, TypeError):
            logger.error(
                f"[SCHEDULER] Reconstruction FAILED for task {task_id}: unknown kind '{kind_str}'. Task dropped."
            )
            # S203.4 (terminal-mapping v2): drop-до-исполнения → CANCELLED
            # (ambient-дропы безопасно ноу-опят по executor-mismatch).
            self._record_task_outcome(task_dict.get("owner_id", ""), "CANCELLED")
            return None

        # 2. Строгое восстановление Priority
        try:
            priority_val = task_dict.get("priority", 1)
            if isinstance(priority_val, int):
                priority = TaskPriority(priority_val)
            else:
                priority = TaskPriority[priority_val]
        except (ValueError, KeyError, TypeError):
            logger.error(
                f"[SCHEDULER] Reconstruction FAILED for task {task_id}: invalid priority '{priority_val}'. Task dropped."
            )
            self._record_task_outcome(task_dict.get("owner_id", ""), "CANCELLED")
            return None

        # 3. Строгое восстановление Payload
        req = None
        if kind == TaskKind.DIALOGUE:
            _intent_type = payload_dict.get("intent_type", "")
            _has_prop = bool(payload_dict.get("proposition"))
            _is_canonical = _has_prop or _intent_type in (
                "warn",
                "talk",
                "intimidate",
                "threaten",
                "report",
                "spread_rumor",
                "call_for_help",
                "offer_job",
                "request_service",
                "trade",
            )

            try:
                semantic = payload_dict.get("exposure_semantic", "normal")
                _emotional_state = payload_dict.get("emotional_state", "нейтрально")

                req = DialogueRequest(
                    topic=payload_dict.get("topic", ""),
                    target_id=payload_dict.get("target_id", ""),
                    exposure=ExposureLevel(semantic=semantic),
                    intent_type=_intent_type,
                    emotional_state=_emotional_state,
                    npc_npc_context=payload_dict.get("npc_npc_context", ""),
                    thread_id=payload_dict.get("thread_id", ""),
                    prepared_prompt=payload_dict.get("prepared_prompt", ""),
                    proposition=payload_dict.get("proposition"),
                    # 4.3/ЭТАП-1 (В2): lineage переживает реконструкцию задачи.
                    claim_id=payload_dict.get("claim_id"),
                    original_source_id=payload_dict.get("original_source_id"),
                    # EMB-1 E1.1 (SPEAK-GATE): гейты тела переживают реконструкцию.
                    can_speak=bool(payload_dict.get("can_speak", True)),
                    can_move=bool(payload_dict.get("can_move", True)),
                )
            except Exception as e:
                logger.error(
                    f"[SCHEDULER] Reconstruction FAILED for task {task_id} (Canonical: {_is_canonical}): {e}. "
                    f"Task dropped. Payload: {payload_dict}",
                    exc_info=True,
                )
                # S203.4 (terminal-mapping v2): drop-до-исполнения → CANCELLED.
                self._record_task_outcome(task_dict.get("owner_id", ""), "CANCELLED")
                return None
        else:
            req = payload_dict

        return QueuedTask(
            task_id=task_dict["task_id"],
            tick=task_dict["tick"],
            counter=task_dict["counter"],
            kind=kind,
            priority=priority,
            state=TaskState.PENDING,
            creator_system=task_dict.get("creator_system", "AI"),
            owner_id=task_dict["owner_id"],
            target_ids=task_dict.get("target_ids", []),
            payload=req,
            created_tick=task_dict.get("created_tick", 0),
        )
