"""
backend/app/services/game_loop/__init__.py

Шаг 5 рефакторинга: единая точка входа для run_turn и stream_turn.

Раньше: orchestrator.run_turn() и stream_turn() — ~400 строк дублирования.
Теперь: один _pipeline() содержит общую логику.
        run_turn()    — ждёт DM целиком, возвращает ChatTurnResponse.
        stream_turn() — стримит DM токены через SSE.

GameLoop не знает про FastAPI, HTTP, SSE-формат.
Он только вызывает processor + engines + agents + memory.
"""

from __future__ import annotations

import asyncio
import logging
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any, AsyncIterator, Dict, List, Optional, cast

from app.core.loud_getattr import loud_getattr as _lg_la
from app.models.schemas import (
    ChatTurnRequest,
    ChatTurnResponse,
    PlayerAction,
)
from app.services.action.dm_orchestrator import DMOrchestrator
from app.services.events.event_bus import get_event_bus

# character_filter — используется только в npc_orchestration.py
from app.services.game_loop.agent_runner import (
    run_agent_safe,
    yield_model_info,
)
from app.services.tick_orchestrator import (
    TickOrchestrator,
)

if TYPE_CHECKING:
    from app.contracts.interventions import InterventionEvent
    from app.models.world_continuity import WorldContinuityMode
    from app.services.tick_orchestrator import TickResultDTO

# ─────────────────────────────────────────────────────────────────────────────
# R3 DIRECT MODE: DM как единственный источник речи
# True = DecisionResult → SceneOutcome → DMFrame → DM (1 LLM вызов)
# False = legacy путь (удалён: npc_agent)
# ─────────────────────────────────────────────────────────────────────────────
from app.core.config import settings
from app.models.schemas import CampaignLoadResponse
from app.services.character_service import CharacterService
from app.services.scene_state_manager import SceneStateManager

# AdventureLoader удалён (ADR-O-146) — vestigial слой, нет файлов для загрузки
from app.services.system_requirements import SystemRequirements
from app.services.verbalization.scene_continuity import SceneContinuity

# LayeredMemory удалён из GameLoop — все записи через MemoryManager (Закон 4.1.2)
# Старый model_router удалён — агенты сами управляют маршрутизацией через llm/router
from app.services.world_scheduler import WorldScheduler

logger = logging.getLogger(__name__)


def _filter_direct_reply_rce_reactions(
    reactions: list[Any],
    target_id: str | None,
    target_name: str | None,
) -> list[Any]:
    if not target_id:
        return reactions
    target_speakers = {
        target_id.casefold(),
        str(target_name or "").casefold(),
    }
    return [
        reaction
        for reaction in reactions
        if not (isinstance(reaction, str) and reaction.partition(":")[0].strip().casefold() in target_speakers)
    ]


def _append_direct_reply_reactions(
    dm_result: Any,
    entries: list[dict],
    target_id: str | None,
    target_name: str | None,
    npc_roster: Any,
) -> None:
    if not entries:
        return
    # DIAG-APPEND: видим реальные значения target_id vs speaker_id
    for _di, _de in enumerate(entries[:3]):
        logger.warning(
            "[DIAG-APPEND] entry[%d] speaker_id=%r target_id=%r match=%s text_len=%d preview=%r",
            _di,
            str(_de.get("speaker_id") or ""),
            target_id,
            str(_de.get("speaker_id") or "") == str(target_id or ""),
            len(str(_de.get("text") or "")),
            str(_de.get("text") or "")[:60],
        )
    if not isinstance(dm_result, dict):
        logger.error("[PLAYER_REPLY] direct line was materialized but game response is not a dictionary")
        return

    reactions = dm_result.get("npc_reactions")
    if reactions is None:
        reactions = []
        dm_result["npc_reactions"] = reactions
    if not isinstance(reactions, list):
        logger.error(
            "[PLAYER_REPLY] npc_reactions is not a list; direct line remains in dialogue journal/snapshot only"
        )
        return

    roster = (
        npc_roster
        if isinstance(npc_roster, list)
        else list(npc_roster.values())
        if isinstance(npc_roster, dict)
        else []
    )
    name_by_id = {
        str(npc.get("npc_id") or npc.get("id") or ""): str(npc.get("name") or "")
        for npc in roster
        if isinstance(npc, dict)
    }
    for entry in entries:
        speaker_id = str(entry.get("speaker_id") or "")
        text = str(entry.get("text") or "").strip()
        if speaker_id != target_id or not text:
            continue
        speaker_name = target_name or name_by_id.get(speaker_id) or "Незнакомец"  # D6-C: raw id не в UI (ADR-O-409)
        reaction = f"{speaker_name}: {text}"
        if reaction not in reactions:
            reactions.append(reaction)


def _scene_name_forms(scene_state: "dict | None") -> list:
    """Имена NPC вселенной сцены для фильтра прямого голоса (ADR: один
    голос на персонажа): name + display_name из npc_positions и name_gate."""
    _names: list = []
    _pos = (scene_state or {}).get("npc_positions") or {}
    for _d in _pos.values():
        if isinstance(_d, dict):
            _names.append(str(_d.get("name") or ""))
            _names.append(str(_d.get("display_name") or ""))
    _gate = (scene_state or {}).get("name_gate") or {}
    if isinstance(_gate, dict):
        _names.extend(str(v) for v in _gate.values())
    return [n for n in _names if n and n != "Незнакомец"]


# ────────────────────────────────────────────────────────────────────────────────
# DEGOD ITER5: _PipelineState и build_traces экстрагированы в
# app/services/game_loop/pipeline_state.py. Re-export сохраняет локальные имена.
# ────────────────────────────────────────────────────────────────────────────────
# ────────────────────────────────────────────────────────────────────────────────
# Re-exports из подмодулей
# ────────────────────────────────────────────────────────────────────────────────

# run_finalize_phase удалён (мёртвый код) — логика в TickOrchestrator._phase_finalize
# ────────────────────────────────────────────────────────────────────────────────
# GameLoop
# ────────────────────────────────────────────────────────────────────────────────
# DEGOD ITER5: E1-wiring экстрагирован в app/services/game_loop/e1_wiring.py.
from app.services.events.npc_speech_act_subscriber import NpcSpeechActSubscriber
from app.services.game_loop.e1_wiring import _e1_extract_subject

# commit_tick инлайн в TickOrchestrator.finalize_and_commit — phase_8_commit.py удалён
from app.services.game_loop.pipeline_state import _PipelineState, build_traces


class GameLoop:
    """
    Единая точка входа для одного игрового хода.

    run_turn()    → ChatTurnResponse   (REST)
    stream_turn() → AsyncIterator[dict] (SSE)
    """

    def __init__(
        self,
        *,
        data_dir: Path,
        memory_manager: Any,  # MemoryManager — единая точка записи (Закон 4.1.2)
        dm_orchestrator: DMOrchestrator,
        scene_manager: SceneStateManager,
        world_scheduler: WorldScheduler,
        character_service: CharacterService,
        avatar_service: Any,
        dm_agent: Any,
        load_npcs_func: Any,
        # adventure_loader удалён (ADR-O-146)
        system_requirements: SystemRequirements,
        saves_dir: Optional[Path] = None,
        store: Any = None,
    ) -> None:
        self.data_dir = data_dir
        self._saves_dir = Path(saves_dir) if saves_dir else data_dir / "campaigns"
        self.memory_manager = memory_manager
        # S159: Инъекция NarrativeProjector для фильтрации реплик
        from app.services.perception.narrative_projector import NarrativeProjector

        self._narrative_projector = NarrativeProjector()
        # S313: pre-declare lazy-атрибутов (использование в lambda/ветках
        # раньше присвоения; типы Any — классы импортируются локально ниже).
        self._load_npcs: Any = load_npcs_func
        self.mvp_controller: Any = None

        # P7-MVP: Инициализация эпистемического фасада

        # N1 FIX (v7): Используем BASE_DIR напрямую, чтобы найти config/canon/ от корня проекта
        from app.core.config import BASE_DIR
        from app.services.social.mvp_tavern_controller import MvpTavernController

        _canon_path = BASE_DIR / "config" / "canon" / "truth_state_tavern.json"
        if _canon_path.exists():
            # M1b.4.2 (ADR-O-371): V2 cutover — ДО первого захвата _relationships
            # подписчиками ниже. Все захватчики (mvp_controller, applicator,
            # reliability, npc_dialogue, shared_context) получат v2-адаптер
            # с late-bind; provider питается от _v2_scene_ref, который
            # наполняется в init_scene_state (первая сцена = первый bind).
            if memory_manager is not None:
                # M1b.3.2: npc_provider лямбдой на self — late-binding:
                # _load_npcs присвоится ниже (:196), лямбда выполнится
                # много позже (lazy-bootstrap при первом API-вызове) —
                # порядок построения не нарушен
                memory_manager.switch_to_v2_relationships(npc_provider=lambda: self._load_npcs())
            # P2 FIX: Проброс RelationshipStore в MVP-контроллер для эмерджентной драмы.
            _rel_store = memory_manager._relationships if memory_manager else None  # noqa: ENIGMA001
            self.mvp_controller = MvpTavernController(
                _canon_path, event_bus=get_event_bus(), relationship_store=_rel_store
            )
        else:
            logger.error(
                f"TruthState canon file not found at {_canon_path}. "
                f"DATA_DIR={self.data_dir}, BASE_DIR={BASE_DIR}. "
                "MVP epistemic pipeline DISABLED. End-Screen will be empty."
            )
            self.mvp_controller = None

        # P7-13: Опциональная персистентность мира. GameLoop выступает хранилищем diff'ов между кампаниями.

        self.dm_orchestrator = dm_orchestrator
        self.scene_manager = scene_manager
        self.world_scheduler = world_scheduler
        self.character_service = character_service
        self.avatar_service = avatar_service
        # self.model_router удалён
        self.dm_agent = dm_agent
        self._load_npcs = load_npcs_func  # static только (для движков)
        # self._data_dir удалён — runtime через self._saves_dir, config через self.data_dir
        # ADR-O-146: AdventureLoader удалён — vestigial слой (нет файлов world_lore.txt/npc.json/locations.json).
        # load_campaign() инлайнит пустой результат вместо вызова загрузчика.
        self.system_requirements = system_requirements

        self._session_started_campaigns: set = set()
        # B.3/B.4: SceneContinuity — эпизодическая фиксация сцены
        self._scene_continuities: Dict[str, SceneContinuity] = {}
        # _social_tick перенесён в SocialSubscriber (§5.1 EventBus подписки)
        # ФАЗА 3.1: Spatial Events — предыдущие расстояния для детекции переходов
        self._prev_player_distances: Dict[str, Dict[str, float]] = {}
        # S118 FIX: Внедрение LLM Slow-Path компрессора (P0: BUG-S117.1)
        from app.services.input.intent_compressor import IntentCompressor
        from app.services.input.llm_compressor_client import LlamaCppCompressorClient

        self._intent_compressor = IntentCompressor(llm_client=LlamaCppCompressorClient())
        # ФАЗА 3.4: WorldTickEngine — проактивные действия NPC
        from app.services.world.world_tick_engine import WorldTickEngine

        self._world_tick_engine = WorldTickEngine()
        # Ленивые сервисы — вынесены в ServiceFactory
        from app.services.game_loop.service_factories import ServiceFactory

        self._svc = ServiceFactory(load_npcs_func=load_npcs_func, data_dir=data_dir)
        # P1.1b: TickOrchestrator с DI — GameLoop передаёт свои инстансы
        self._tick_orch = TickOrchestrator(
            scene_manager=scene_manager,
            memory_manager=memory_manager,
            event_bus=get_event_bus(),
            store=store,
        )
        # P1.1f: внедряем фабрику SocialEngine в TickOrchestrator
        self._tick_orch.set_social_engine_factory(self._svc.get_social_engine)
        # ADR-O-391 (WORK, S256): проводка экономического SSOT-геттера в
        # оркестратор — Фаза 6 (ORDER) и Фаза 0 (SERVE/settlement) получают
        # профили из ServiceFactory (service_factories.py:105), не из
        # NpcServices. Симметрия паттерна set_social_engine_factory (P1.1f).
        self._tick_orch._economic_profiles_getter = self._svc.get_or_create_economic_profiles
        # ADR-O-391: EconomyTracker — тот же DI-паттерн (settlement-контур
        # record_income; контракт трекера замыкается здесь, не в NpcServices).
        self._tick_orch._economy_tracker = self._svc.economy_tracker

        # S150 FIX: Принудительная инициализация TaskScheduler для прохождения INV-DIALOGUE-INIT/SCHEDULER-FAIL
        _ = self._get_task_scheduler()

        # DEBT-E1-WIRING (S260, санкция Мастера): замыкание адресованного
        # вопроса игрока в disclosure-контур P7-A. Механика построена
        # (S255 E1 + S259 P7-A); потерто ЗВЕНО ВЫЗОВА: TaskScheduler
        # строился без epistemic-параметров, set_epistemic_wiring не
        # вызывался → production-executor без bridge → DENY-монокультура
        # (доказано T-W1). Это ПРОВОДКА, не механика: ни нового стора,
        # ни DTO, ни второго источника истины.
        _scheduler = self._get_task_scheduler()
        _scheduler.set_epistemic_wiring(
            discovery_bridge=(
                lambda: getattr(  # noqa: ENIGMA002
                    getattr(self, "mvp_controller", None),  # noqa: ENIGMA002
                    "discovery_bridge",
                    None,
                )
            )(),
            npc_states_provider=lambda cid: self._resolve_npcs_snapshot(cid),
            relationship_provider=self._e1_relationship_reader,
            subject_resolver=lambda topic: _e1_extract_subject(topic),
        )

        # Подсистема 2: Инициализация ReplayRecorder
        if settings.replay_mode != "off":
            settings.replay_record = True
            from app.services.replay.replay_recorder import ReplayRecorder
            from app.services.replay.replay_store import ReplayStore

            # R3 (Phantom fix): путь из settings.replay_store_path —
            # вне зоны изоляции/удаления DriftLab. wiring записи не тронут.
            _replay_db_path = Path(settings.replay_store_path)
            _replay_store = ReplayStore(_replay_db_path)
            # D72 (ADR-O-426 §1 II.Д): консервативный replay-бюджет.
            # Auto-prune только при явном включении (keep_last > 0);
            # default 0 = OFF — до подтверждения пути/активности ReplayStore
            # ничего не удаляется. Pinned-сессии ADR-O-351 защищены ВСЕГДА.
            # Prune ДО start_session: новая сессия не учитывается в keep_last
            # (после prune остаётся keep_last unpinned + новая = keep_last+1).
            # Replay = optional (вердикт В2 D70): prune failure не блокирует
            # ядро — логируем warning и продолжаем без recorder.
            if settings.replay_budget_keep_last > 0:
                try:
                    _pruned = _replay_store.prune_old_sessions(keep_last=settings.replay_budget_keep_last)
                    if _pruned:
                        logger.info(
                            f"[GAME_LOOP] Replay budget: pruned "
                            f"{len(_pruned)} old unpinned session(s) "
                            f"(keep_last={settings.replay_budget_keep_last}, "
                            f"pinned protected by ADR-O-351)"
                        )
                except Exception as _prune_err:
                    logger.warning(
                        f"[GAME_LOOP] Replay budget prune failed "
                        f"(keep_last={settings.replay_budget_keep_last}): "
                        f"{_prune_err}"
                    )
            _session_id = _replay_store.start_session(campaign_id="Open_road", commit_hash="dev")
            self._tick_orch._replay_recorder = ReplayRecorder(store=_replay_store, session_id=_session_id)
            logger.info(f"[GAME_LOOP] Replay Recorder started. Session ID: {_session_id}")

            # Инъекция контекста в ModelRouter для LLM Cache (Этап 2.3)
            _router = self.dm_agent.router
            _router.set_replay_context(store=_replay_store, session_id=_session_id)

        # Фаза 0.5: DI для idle-сервисов (social decay, reputation decay)
        _rep_engine = self._svc.get_reputation_engine()
        _rel_store = memory_manager._relationships if memory_manager else None  # noqa: ENIGMA001
        # AUD-D2 FIX: S198-читатель (idle_tick:1162) ждёт АТРИБУТ self._rel_store,
        # но до сих пор существовала только локальная переменная (обе точки :181/:264
        # локальные) → shared_context.relationship_store был ВСЕГДА None →
        # social_subscriber: None-ветка + индент-баг = None.apply ERROR каждый ход.
        self._rel_store = _rel_store
        _state_applicator = (
            self._svc.get_state_applicator(  # noqa: ENIGMA001
                relationship_store=_rel_store,
            )
            if _rel_store
            else None
        )

        if _state_applicator:
            self._tick_orch.set_state_applicator(_state_applicator)
        if _rep_engine:
            self._tick_orch.set_reputation_engine(_rep_engine)
            # ReputationDecayHandler — делегирует в ReputationEngine.compute_decay()
            from app.services.social.reputation_decay_handler import (
                ReputationDecayHandler,
            )

            self._tick_orch.add_idle_handler(ReputationDecayHandler(_rep_engine))

        # SocialDecayHandler — дрейф trust → base
        from app.services.social.social_decay_handler import SocialDecayHandler

        # Регистрация NpcDialogueSubscriber для замыкания цикла NPC-NPC диалогов
        self._register_npc_dialogue_subscriber(memory_manager, _rel_store)

        # Event Identity (ADR): провайдер финализации id на входе в шину.
        # Замыкание на ЖИВОЙ резолв scene_state (get_scene_state возвращает
        # tick-scoped объект внутри lock_for_tick..unlock_tick — все publish-
        # пути лежат в окнах, доказано картой окон). Вне окон/без сцены →
        # provisional id (задокументировано в ADR).
        # ВАЖНО: доступ к шине через модульный атрибут — локальный
        # from-import затеняет get_event_bus для всего __init__ (строка 142
        # использует его раньше этой вставки; UnboundLocalError, поймано
        # IPT-bootstrap).
        from app.services.events import event_bus as _eb_module
        from app.services.events.event_identity import next_event_identity

        def _event_identity_provider(event_type: str, source: str) -> tuple:
            _cid = getattr(self, "_current_campaign_id", "Open_road")
            _scene = self.scene_manager.get_scene_state(_cid, "")
            if not _scene:
                _scene = self.scene_manager.get_scene_state(_cid, "tavern")
            if not _scene:
                _scene = self.scene_manager.get_scene_state(_cid, "city_gate")
            if not _scene:
                raise LookupError("no scene for event identity")
            return cast('tuple[Any, ...]', next_event_identity(_scene, event_type, source))

        _eb_module.get_event_bus().set_identity_provider(_event_identity_provider)

        # S189: Epistemic Core Integration (ADR-O-354).
        self._register_epistemic_core(_rel_store)
        # SPATIAL-KNOWLEDGE-01: ранняя регистрация — store обязан быть на
        # orchestrator ДО первых relocation-тиков (borko уходит в тиках ~26;
        # ленивые вызовы после первого player-хода оставляли P4 с None).
        if getattr(self._tick_orch, "_epistemic_store", None) is None:  # noqa: ENIGMA002
            logger.info("[GAME_LOOP] SPATIAL-KNOWLEDGE: ранний проброс store — ленивая регистрация не успевала")
            self._register_epistemic_core(_rel_store)

        # B4-R8: Late wiring of epistemic_store to DialogueExecutor.
        # set_epistemic_wiring (line 224) ran before _register_epistemic_core (line 345)
        # set _epistemic_store on _tick_orch. Re-call with epistemic_store now available.
        if hasattr(self, "_task_scheduler"):
            self._task_scheduler.set_epistemic_wiring(
                epistemic_store=_lg_la(self._tick_orch, "_epistemic_store", None),
            )

        self._tick_orch.add_idle_handler(SocialDecayHandler())

        # InjuryProcessor — мост Injury → Physiology (кровотечение из ран)
        from app.services.combat.injury_processor import InjuryProcessor

        self._tick_orch.add_idle_handler(InjuryProcessor())

        # PhysiologyDecayHandler — leaky integrator (экспоненциальное затухание боли/усталости)
        from app.services.combat.physiology_decay_handler import PhysiologyDecayHandler

        self._tick_orch.add_idle_handler(PhysiologyDecayHandler())
        # S2B.1: BodyEngine — energy expenditure/recovery (pure calculator;
        # reads body_state SSOT + activity → PhysiologyPayload + Cause).
        from app.services.body.body_engine import BodyEngine

        self._tick_orch.add_idle_handler(BodyEngine())

        # S74: Непрерывное время психики. Аффективный интеграл затухает в idle.
        from app.services.affective.affective_decay_handler import AffectiveDecayHandler

        self._tick_orch.add_idle_handler(AffectiveDecayHandler())

        # TZ-08 Addendum: Time Skip Executor (Observation Layer)
        from app.services.world.time_skip_executor import TimeSkipExecutor

        self._time_skip = TimeSkipExecutor(self._tick_orch)
        self._skip_locks: Dict[str, threading.Lock] = {}  # Real locks per campaign
        # ADR-O-407 (APPROVED-BY-MASTER, реализация): player-turn time-gate.
        # Пока ход игрока in-flight (dispatch → resolve/abort), idle_tick НЕ
        # вызывает execute() — мировое время не растёт. Семантика F12/workbench
        # паузы, не global LLM-pause (подготовка мультиплеера). Set per-campaign
        # — идиома булева флага (прецедент _skip_locks:373). Anti-Race:
        # ядро TickOrchestrator не тронуто (ADR-O-344 в силе).
        self._player_turn_in_flight: set[str] = set()
        # SPATIAL-UNIFICATION (B4): реестр активных SQ-контекстов хода
        # {campaign_id: (token, sq)}; token — монотонный счётчик (не id()).
        # Release стирает запись только при совпадении token (поправка №3).
        self._active_turn_contexts: dict[
            str, dict[str, tuple[int, Any]]
        ] = {}  # {campaign_id: {location_id: (token, SQ)}}
        self._active_turn_ctx_seq = 0
        self._active_turn_ctx_lock = threading.Lock()
        self._spatial_pub_boxes: dict[str, dict] = {}
        # DEGOD Phase3B: CampaignLifecycle — владелец жизненного цикла кампании
        from app.services.game_loop.campaign_lifecycle import CampaignLifecycle

        self._campaign_lifecycle = CampaignLifecycle(
            scene_manager=scene_manager,
            rel_store=memory_manager._relationships if memory_manager else None,  # noqa: ENIGMA001
            memory_manager=memory_manager,
            tick_orch=self._tick_orch,
            avatar_service=self.avatar_service,
            mvp_controller=self.mvp_controller,
            get_life_engine=self._get_life_engine,
            load_npcs=self._load_npcs,
            saves_dir=self._saves_dir,
        )
        # DEGOD Phase3-3A.3: TurnPipeline — владелец фазовой машины player-turn
        from app.services.game_loop.turn_pipeline import TurnPipeline

        self._turn_pipeline = TurnPipeline(
            memory_manager=self.memory_manager,
            rel_store=self._rel_store,
            scene_manager=self.scene_manager,
            avatar_service=self.avatar_service,
            dm_orchestrator=self.dm_orchestrator,
            svc=self._svc,
            mvp_controller=self.mvp_controller,
            intent_compressor=self._intent_compressor,
            tick_orch=self._tick_orch,
            character_service=self.character_service,
            world_scheduler=self.world_scheduler,
            get_current_tick=self.get_current_tick,
            get_life_engine=self._get_life_engine,
            set_current_tick=self._set_current_tick,
            spawn_world_tick_task=self._spawn_world_tick_task,
            build_dm_phase_deps=self._build_dm_phase_deps,
            build_npc_orch_deps=self._build_npc_orch_deps,
            publish_spatial_context=self._publish_active_spatial_context,
        )

    def _publish_active_spatial_context(self, shared_context: Any) -> None:
        """SPATIAL-UNIFICATION (B4): регистрирует SQ активного хода в реестре.

        Вызывается из TurnPipeline._sync_shared_context_with_scene сразу после
        сборки spatial_query (замена демонтажного writer'а F-2). Ключ —
        campaign_id (изоляция кампаний), значение — (token, SQ).
        """
        _sq = getattr(shared_context, "spatial_query", None)  # noqa: ENIGMA002
        if _sq is None:
            logger.warning("[SPATIAL-REG] publish without spatial_query — skip")
            return
        _cid = getattr(shared_context, "campaign_id", None)  # noqa: ENIGMA002
        if not _cid:
            _cid = getattr(self, "_current_campaign_id", "Open_road")  # noqa: ENIGMA002
        _box = self._spatial_pub_boxes.setdefault(cast(str, _cid), {})
        _loc_id = shared_context.scene_state.get("location_id", "unknown")
        _box["token"] = self._register_active_spatial_context(cast(str, _cid), _loc_id, _sq)

    def _register_idle_spatial_context(self, campaign_id: str, location_id: str, spatial_query: Any) -> Any:
        """SPATIAL-UNIFICATION (B5): idle/skip публикуют SQ в общий реестр.

        Регистрация только if-absent: занятое ходом игрока окно не
        перетирается (его release защищён токеном). Возвращает токен или None.
        """
        if spatial_query is None:
            return None
        with self._active_turn_ctx_lock:
            if location_id in self._active_turn_contexts.get(campaign_id, {}):
                logger.debug(f"[SPATIAL-REG] idle bind skipped — campaign={campaign_id} уже в реестре (ход игрока)")
                return None
            self._active_turn_ctx_seq += 1
            _token = self._active_turn_ctx_seq
            self._active_turn_contexts.setdefault(campaign_id, {})[location_id] = (_token, spatial_query)
        return _token

    def _register_active_spatial_context(self, campaign_id: str, location_id: str, spatial_query: Any) -> int:
        """Bind: перезаписывает только СВОЮ кампанию (под локом); token — монотонный."""
        with self._active_turn_ctx_lock:
            self._active_turn_ctx_seq += 1
            _token = self._active_turn_ctx_seq
            self._active_turn_contexts.setdefault(campaign_id, {})[location_id] = (_token, spatial_query)
        return _token

    def _release_active_spatial_context(self, campaign_id: str, token: Any) -> None:
        """Clear: удаляет запись только при совпадении token; чужой/устаревший — WARN."""
        with self._active_turn_ctx_lock:
            _scenes = self._active_turn_contexts.get(campaign_id)
            if not _scenes:
                return
            # [SQ-RELEASE-FIX] реестр двухуровневый {campaign_id: {location_id: (token, SQ)}}
            # (см. init и _register_active_spatial_context) — release стирает
            # только записи с СОВПАВШИМ token, более новые контексты не трогает.
            _removed = 0
            for _loc in list(_scenes.keys()):
                _pair = _scenes.get(_loc)
                if _pair and _pair[0] == token:
                    del _scenes[_loc]
                    _removed += 1
            if not _removed:
                logger.warning(
                    f"[SPATIAL-REG] release skipped (campaign={campaign_id}): token mismatch — защищён более новый контекст"
                )
                return
            if not _scenes:
                del self._active_turn_contexts[campaign_id]

    def _get_spatial_query_for_subscriber(self) -> Any:
        """Провайдер SpatialQueryService для подписчиков (eavesdrop).

        SPATIAL-UNIFICATION (B5): единственный источник — реестр активных
        контекстов тика (ход игрока: run_turn register/release; idle/skip:
        _register_idle_spatial_context + release в finally). Исторические
        SQ недоступны по контракту (снапшот живёт внутри своего тика).
        """
        _provider_cid = getattr(self, "_current_campaign_id", "Open_road")  # noqa: ENIGMA002
        # DEF-1 (SPATIAL-PROVIDER SSOT): атрибут _current_location_id никем
        # не присваивается (аудит 2026-12-04: единственное упоминание — это
        # чтение) — провайдер ВСЕГДА падал в fallback «первая попавшаяся» и
        # отдавал подписчикам SQ чужой локации (keys=[guard_borko, player,
        # thief_shadow] при игроке в tavern → dist=999 → журнал «Услышанное»
        # и пузыри НПС-НПС молча мертвы). Источник правды — campaign_state
        # metadata.current_location; тот же доступ, что idle-путь (:1384-1392,
        _current_loc = _lg_la(self, "_current_location_id", None)
        if not _current_loc:
            try:
                from app.services.campaign_state_service import get_campaign_state_service

                _cs = get_campaign_state_service().get_campaign_state(_provider_cid)
                _current_loc = _cs.metadata.get("current_location") if _cs else None  # noqa: ENIGMA001  # None = валидное отсутствие данных, не failure
            except Exception as _loc_err:  # noqa: ENIGMA001
                logger.warning(f"[SPATIAL-PROVIDER] SSOT location lookup failed: {_loc_err}")
        with self._active_turn_ctx_lock:
            # [SYNTAX-HEAL] потерянные переводы строк восстановлены:
            # выбор SQ-контекста активной локации (замысел правки сохранён).
            _campaign_scenes = self._active_turn_contexts.get(_provider_cid, {})
            if _current_loc and _current_loc in _campaign_scenes:
                _active_entry = _campaign_scenes[_current_loc]
            elif len(_campaign_scenes) == 1:
                # Д-8 фикс (ревью Мастера 2026-12-28): единственная локация в
                # реестре — однозначный выбор, а не «чужая». Предыдущий код
                # кричал DEF-1-warning на каждое событие тика (сотни строк/тик,
                # лог суточного прогона ~857k строк) — шторм маскировал реальные
                # предупреждения и тормозил I/O. Неоднозначность (>1 локаций)
                # по-прежнему громкая.
                _active_entry = next(iter(_campaign_scenes.values()))
            elif _campaign_scenes:
                # ADR-469-этап 3 (мульти-сценовые тики): реестр содержит
                # ВСЕ локации тика; eavesdrop-мембрана — слух ИГРОКА, её SQ
                # обязан быть снимком сцены С ИГРОКОМ (иначе пустая дальняя
                # сцена отдаёт dist=999 → журнал «журнал: нет N» молча).
                _with_player = [
                    (_lid, _entry)
                    for _lid, _entry in _campaign_scenes.items()
                    if "player" in (getattr(_entry[1], "_npc_positions", None) or {})
                ]
                if _with_player:
                    _active_entry = _with_player[0][1]
                else:
                    _active_entry = next(iter(_campaign_scenes.values()))
                    # DEF-1: fail-wrong обязан быть наблюдаемым (был тихий).
                    logger.warning(
                        f"[SPATIAL-PROVIDER] DEF-1 fallback: loc={_current_loc!r} не в реестре "
                        f"(keys={list(_campaign_scenes.keys())}) — отдаю SQ чужой локации"
                    )
            else:
                _active_entry = None
        if _active_entry is not None:
            _dbg_pos = getattr(_active_entry[1], "_npc_positions", None) or {}
            if _dbg_pos:
                logger.info(
                    f"[SPATIAL-PROVIDER] active-registry: campaign={_provider_cid} "
                    f"entries={list(_campaign_scenes.keys()) if _campaign_scenes else []} "
                    f"chosen_positions={len(_dbg_pos)} has_player={'player' in _dbg_pos}"
                )
                return _active_entry[1]
            # Пустой SQ в реестре (сцена без материализованных позиций) бесполезен
            # для мембраны (dist=999 → журнал/облака молча глохнут) — деградация
            # к живой SSOT-сцене ниже, честная позиция вместо мёртвого снимка.
            logger.info("[SPATIAL-PROVIDER] active-registry пуст — деградация к SSOT-сцене")

        # B4-WITNESS FIX: между тиками реестр пуст (release в finally после
        # хода/idle), но события публикуются именно в этой паузе — подписчик
        # получал None → мембрана claim-канала деградировала в fallback
        # {target, player}: свидетели молча глохли (B4: insult в таверне —
        # вера только у жертвы, у свидетелей src=NONE). Строим СВЕЖИЙ SQ из
        # SSOT-сцены: между тиками overlay нет, scene_state — зафиксированная
        # правда, это не «исторический снапшот» (контракт B5 не нарушен).
        # Сборка — прецедент idle-пути (:1564-1568), локация — цепочка
        # _current_loc → DEFAULT_LOCATION_ID (прецедент :1398-1400).
        try:
            from app.core.constants import DEFAULT_LOCATION_ID
            from app.services.spatial.spatial_query_service import SpatialQueryService

            _loc_now = _current_loc or DEFAULT_LOCATION_ID
            _scene_now = self.scene_manager.get_scene_state(_provider_cid, _loc_now)
            if _scene_now is not None:
                _sq_now = SpatialQueryService(
                    npc_positions=_scene_now.get("npc_positions", {}),
                    scene_state=_scene_now,
                    tick_id=int(_scene_now.get("tick") or 0),
                )
                logger.info(
                    f"[SPATIAL-PROVIDER] между-тиковый SQ из SSOT-сцены: "
                    f"campaign={_provider_cid} loc={_loc_now} "
                    f"n={len(_scene_now.get('npc_positions', {}))} "
                    f"keys={sorted((_scene_now.get('npc_positions') or {}).keys())[:8]}"
                )
                return _sq_now
        except Exception as _sq_now_err:  # noqa: ENIGMA001
            logger.warning(f"[SPATIAL-PROVIDER] между-тиковый SQ build failed: {_sq_now_err}")

        logger.error(
            f"[SPATIAL-PROVIDER] no active SQ for campaign={_provider_cid} — подписчик получает None (диагностируемый skip гейта)"
        )
        return None

    def _on_npc_spoke_economy_tracker(self, event: Any) -> None:
        """S150 FIX: Регистрирует диалоги для EconomyTracker (потребность SOCIAL)."""
        try:
            _npc_id = getattr(event, "source", None)  # noqa: ENIGMA002
            if not _npc_id:
                return
            _campaign_id = getattr(self, "_current_campaign_id", "Open_road")
            _tick = self._tick_orch.get_current_tick(_campaign_id)
            self._svc.economy_tracker.record_talk(_npc_id, _tick)
        except Exception as e:
            logger.warning(f"[ECO_TRACKER] record_talk error: {e}")

    def _register_npc_dialogue_subscriber(self, memory_manager: Any, rel_store: Any) -> None:
        """Регистрирует NpcDialogueSubscriber на события NPC_SPOKE."""
        try:
            from app.services.events.event_bus import get_event_bus
            from app.services.events.npc_dialogue_subscriber import NpcDialogueSubscriber

            if not memory_manager or not rel_store:
                logger.warning("[GAME_LOOP] Cannot register NpcDialogueSubscriber — missing memory or relationships")
                return

            from app.services.memory.dialogue_update_extractor import DialogueUpdateExtractor

            _extractor = DialogueUpdateExtractor(router=self.dm_agent.router)

            # AG1-D8p Шаг 3.2 (ADR-O-382): проводка IntelligenceQueue.
            # Провайдеры — ТЕ ЖЕ, что у подписчика (единая точка истины);
            # pool-провайдер — через ленивый геттер :2490 (Q4а: существующий
            # executor-пул TaskScheduler, второй execution domain НЕ
            # создаётся). Wire — безусловно (OFF проверяется в enqueue-
            # точке через d8p_enabled; не-wired при ON = громкий warning
            # подписчика, INV-LLM-LOOP-EXILE by construction).
            from app.services.memory.intelligence_queue import (
                wire_intelligence_queue,
            )

            wire_intelligence_queue(
                memory_manager=memory_manager,
                extractor=_extractor,
                tick_provider=lambda: getattr(self, "_current_tick", 0),
                npc_states_provider=lambda: self._resolve_npcs_snapshot(
                    getattr(self, "_current_campaign_id", "Open_road")
                ),
                pool_provider=lambda: self._get_task_scheduler()._executor_pool,
            )

            # P7-B: production-резолвер темы речи → SubjectRef (канонический
            # P3-движок extract_subject; обёртка "про {topic}" — паттерн
            # E1-фикстур: тема речи подаётся как текст вопроса).
            from app.services.input.intent_compressor import extract_subject

            _subscriber = NpcDialogueSubscriber(
                memory_manager=memory_manager,
                relationship_store=rel_store,
                # Фаза A 9.12: _shared_context на _tick_orch НЕ существует —
                # getattr возвращал None, .all_npcs_raw бросал AttributeError,
                # глотавшийся try/except подписчика: eavesdrop и память речи
                # NPC молча умирали с самой регистрации. Провайдер зовёт
                # публичные загрузчики (прецедент npc_orchestration.py:83).
                npc_states_provider=lambda: self._resolve_npcs_snapshot(
                    getattr(self, "_current_campaign_id", "Open_road")
                ),  # noqa: ENIGMA002
                campaign_id_provider=lambda: getattr(self, "_current_campaign_id", "Open_road"),
                avatar_service=self.avatar_service,
                spatial_query_provider=self._get_spatial_query_for_subscriber,
                l1_chronicle=self._tick_orch.l1_chronicle,
                tick_provider=lambda: getattr(self, "_current_tick", 0),
                dialogue_update_extractor=_extractor,
                # E2 (S256): late-binding моста (прецедент :552-556);
                # инстанс = инстанс E1 — единый PlayerEpistemicState.
                discovery_bridge_provider=lambda: getattr(  # noqa: ENIGMA002
                    _lg_la(self, "mvp_controller", None),
                    "discovery_bridge",
                    None,  # noqa: ENIGMA002
                ),
                # P7-B: провенанс-метка EAVESDROP — резолвер темы в SubjectRef
                # (тот же P3-резолвер, что у E1; отсутствие = observation only).
                subject_resolver=lambda topic: extract_subject(f"про {topic}"),
            )
            # M17 этап 2: ссылка для drain-вызовов (прецедент self._get_task_scheduler)
            self._npc_dialogue_subscriber = _subscriber

            # V8-DLG-06 FIX: Регистрируем DialogueMemorySubscriber для записи в L2
            from app.services.events.dialogue_memory_subscriber import DialogueMemorySubscriber

            _mem_subscriber = DialogueMemorySubscriber(
                memory_manager=memory_manager,
                # Фаза A 9.12: тот же мёртвый атрибут — тот же тихий глоток.
                # Провод речь→память NPC оживает здесь.
                npc_states_provider=lambda: self._resolve_npcs_snapshot(
                    getattr(self, "_current_campaign_id", "Open_road")
                ),  # noqa: ENIGMA002
                campaign_id_provider=lambda: getattr(self, "_current_campaign_id", "Open_road"),
                spatial_query_provider=self._get_spatial_query_for_subscriber,
            )

            from app.services.events.event_types import EventType

            _bus = get_event_bus()
            _bus.subscribe(EventType.NPC_SPOKE, _subscriber.on_npc_spoke)
            _bus.subscribe(EventType.NPC_SPOKE, _mem_subscriber.on_event)  # V8-DLG-06
            # DLG-1 (Speaker Symmetry, §3.6 DLG-L1): NPC semantic_acts → Claim в cognition listener.
            # Симметричный PlayerSpeechActSubscriber для NPC-пути. Без LLM.
            # Дедупликация по event_id (Claim Bridge) — между контурами.
            _npc_speech_act_sub = NpcSpeechActSubscriber(
                memory_manager=memory_manager,
                campaign_id_provider=lambda: getattr(self, "_current_campaign_id", "Open_road"),
                tick_provider=lambda: int(getattr(self, "_current_tick", 0)),
            )
            _bus.subscribe(EventType.NPC_SPOKE, _npc_speech_act_sub.on_npc_spoke)
            _bus.subscribe(EventType.PLAYER_SPOKE, _mem_subscriber.on_event)  # V8-DLG-06
            # Consumption v0 (вердикт Мастера): речевые акты игрока → Claim.
            from app.services.events.player_speech_act_subscriber import (
                PlayerSpeechActSubscriber,
            )

            _speech_act_sub = PlayerSpeechActSubscriber(
                memory_manager=memory_manager,
                campaign_id_provider=lambda: getattr(self, "_current_campaign_id", "Open_road"),
                tick_provider=lambda: int(getattr(self, "_current_tick", 0)),
                # Шаг 4 (1α): ленивый провайдер — epistemic-регистрация идёт
                # ПОЗЖЕ dialogue-регистрации (game_loop:286 vs :314), прямая
                # ссылка взяла бы None. Разрешение — в момент использования.
                claim_subscriber_provider=lambda: getattr(  # noqa: ENIGMA002
                    self, "_claim_event_subscriber", None
                ),
            )
            # Л2 (Б-2): мембрана слушающих для публичного самопредставления.
            _speech_act_sub.wire_public_listeners(
                npc_states_provider=lambda: self._resolve_npcs_snapshot(
                    getattr(self, "_current_campaign_id", "Open_road")
                ),
                spatial_query_provider=self._get_spatial_query_for_subscriber,
            )
            _bus.subscribe(EventType.PLAYER_SPOKE, _speech_act_sub.on_player_spoke)

            # S150 FIX: Подписываем EconomyTracker для учёта диалогов (SOCIAL need)
            _bus.subscribe(EventType.NPC_SPOKE, self._on_npc_spoke_economy_tracker)

            self._npc_dialogue_subscriber = _subscriber
            logger.info("[GAME_LOOP] NpcDialogueSubscriber and DialogueMemorySubscriber registered")
        except Exception as e:
            logger.exception(f"[GAME_LOOP] Failed to register NpcDialogueSubscriber: {e}")

    def _register_epistemic_core(self, rel_store: Any) -> None:
        """S189: Инициализирует Epistemic Core и регистрирует ClaimEventSubscriber (ADR-O-354)."""
        try:
            from app.services.events.claim_event_subscriber import ClaimEventSubscriber
            from app.services.events.event_bus import get_event_bus
            from app.services.events.event_types import EventType
            from app.services.npc.belief_revision_engine import BeliefRevisionEngine
            from app.services.npc.epistemic_context_resolver import EpistemicContextResolver
            from app.services.npc.epistemic_store import EpistemicStore

            # ADR-O-357 enforcement: reliability вычисляет канонический провайдер,
            # инлайн в подписчике удалён (см. docs/audits/ADR-O-357_IMPACT.md, Addendum).
            from app.services.npc.trust_based_reliability_provider import TrustBasedReliabilityProvider

            _campaign_id = getattr(self, "_current_campaign_id", "Open_road")

            # S193: Загружаем убеждения из scene_state, если они там есть.
            _scene = self.scene_manager.get_scene_state(_campaign_id, "tavern")
            _epistemic_data = _scene.get("epistemic_records", []) if _scene else []
            _epistemic_store = EpistemicStore.from_dict(_epistemic_data)
            _reliability_provider = TrustBasedReliabilityProvider(rel_store, _campaign_id)
            _belief_engine = BeliefRevisionEngine(reliability_provider=_reliability_provider)
            _resolver = EpistemicContextResolver(store=_epistemic_store)

            _subscriber = ClaimEventSubscriber(
                engine=_belief_engine,
                store=_epistemic_store,
                spatial_query_provider=self._get_spatial_query_for_subscriber,
            )
            # Шаг 4 (1α): ссылка для PlayerSpeechActSubscriber — детерминированный
            # канал SELF_INTRODUCTION → EpistemicStore (без публикаций в шину).
            self._claim_event_subscriber = _subscriber
            _bus = get_event_bus()
            _bus.subscribe(EventType.COMMUNICATION_CLAIM, _subscriber.on_claim_event)
            # S199 (Фаза 8.3): Подписка на NPC_SPOKE для детерминированного fallback и интеграции игрока.
            _bus.subscribe(EventType.NPC_SPOKE, _subscriber.on_npc_spoke)
            # G1 (GC-SOCIAL-01, Stage-1.5): симметрия testimony-канала — речь
            # игрока порождает ClaimEvent для слышащих NPC (мембрана унаследована:
            # distance+can_observe по event.radius). НЕ понимание речи: proposition
            # приходит только из DM-вектора (ADR-035); без вектора — no-op.
            # Self-relevance/secret-семантика — M2/D, вне Stage-1.5.
            _bus.subscribe(EventType.PLAYER_SPOKE, _subscriber.on_player_spoke)
            # 4.3/ЭТАП-5 (мост, live-fix): минт клейма — в голову диспатча,
            # раньше DialogueMemorySubscriber (доказано live-прогоном k43fix:
            # память писалась с пустым related_claim_ids, т.к. epistemic-
            # регистрация идёт позже dialogue-блока).
            _bus.prioritize(EventType.PLAYER_SPOKE, _subscriber.on_player_spoke)
            # COGNITIVE-CONTINUITY-01: PLAYER_INSULTS → on_player_spoke (G1 fix).
            # on_player_spoke определяет PLAYER_INSULTS по event.type и строит
            # Proposition(player, INSULTED, victim) — отдельная ветка до free-ASSERT.
            _bus.subscribe(EventType.PLAYER_INSULTS, _subscriber.on_player_spoke)

            # S201: Регистрация SocialActionSubscriber для маршрутизации SOCIAL_ACTION
            from app.services.events.social_action_subscriber import SocialActionSubscriber

            _social_sub = SocialActionSubscriber(_bus)
            _bus.subscribe(EventType.SOCIAL_ACTION, _social_sub.on_social_action)

            # ADR-O-360 (Phase C): ObservationSubscriber — второй канал убеждений
            # (THEFT → LOS-свидетели → EpistemicStore). Мембрана: SpatialQueryService
            # (event.radius НЕ используется — DEBT-R1). Tick — через оркестратор
            # (существующий метод, без фантомных импортов).
            from app.services.events.observation_subscriber import ObservationSubscriber

            _obs_sub = ObservationSubscriber(
                engine=_belief_engine,
                store=_epistemic_store,
                spatial_query_provider=self._get_spatial_query_for_subscriber,
                tick_provider=lambda: self._tick_orch.get_current_tick(_campaign_id),
                # 3.2/MEM-1 (MEM-D39): witness-канал памяти L2 — наблюдение
                # становится не только убеждением, но и воспоминанием.
                memory_manager=self.memory_manager,
                npc_states_provider=lambda: self._resolve_npcs_snapshot(_campaign_id),
                campaign_id_provider=lambda: _campaign_id,
            )
            _bus.subscribe(EventType.THEFT, _obs_sub.on_world_event)
            # G3-B (мини-ревизия ADR-O-360): player-атака — наблюдаемое
            # событие. Свидетели (LOS+radius 10м мембрана) получают belief
            # «player ATTACKED target» через тот же testimony-движок.
            _bus.subscribe(EventType.PLAYER_ATTACKED, _obs_sub.on_world_event)

            self._tick_orch.set_epistemic_services(_epistemic_store, _resolver)

            # BC-1/ADR-O-381 (dormant): restore conclusions из scene_state
            # (S193-паттерн, сосед epistemic-restore :447-450). Ключ — из
            # той же сцены, что читает orchestrator; «tavern»-хардкод
            # соседа НЕ наследуем (досье §14.2/находка №11) — ключ берём из
            # той же get_scene_state, но чуть шире: пробуем локацию сцены
            # _tick_orch (по умолчанию — tavern-регион GC-00).
            try:
                from app.services.memory.conclusion_runtime import bc1_enabled
                from app.services.npc.conclusion_store import ConclusionStore

                # Дисциплина флага (INV-BC1-NOOP): restore только при ON
                # scene_state нетронутыми
                # (байт-идентичный проход, ключ не переписывается).
                _conclusion_data = _scene.get("conclusions", []) if _scene and bc1_enabled() else []
                if _conclusion_data:
                    # Restore ВНУТРИ try — если layer выключен (BC1_ENABLED
                    # off), стор всё равно восстановится (проекция в
                    # scene_state это допускает), но слой остаётся
                    # не-wired до ensure: слои создаются лениво в
                    # orchestrator'е при ON (см. conclusion_runtime).
                    self._tick_orch._conclusion_store = ConclusionStore.from_dict(_conclusion_data)
                    logger.info(
                        "[BC1] Restore: %s conclusion(s) из scene_state",
                        len(_conclusion_data),
                    )
            except Exception as _bc1_restore_err:  # noqa: ENIGMA001
                # D5-деградация: restore не роняет сцену (паттерн G2)
                logger.warning(f"[BC1] conclusions restore failed: {_bc1_restore_err}")

            # BC-2/ADR-O-XXX: restore expectations из scene_state
            # (симметрично BC-1, S193-паттерн). Dormant-дисциплина
            # (INV-BC2-NOOP): при OFF ключ не читается, стор не создаётся.
            try:
                from app.services.memory.expectation_runtime import bc2_enabled
                from app.services.npc.expectation_store import (
                    ContextualExpectationStore,
                )

                _expectation_data = _scene.get("expectations", []) if _scene and bc2_enabled() else []
                if _expectation_data:
                    self._tick_orch._expectation_store = ContextualExpectationStore.from_dict(_expectation_data)
                    logger.info(
                        "[BC2] Restore: %s expectation(s) из scene_state",
                        len(_expectation_data),
                    )
            except Exception as _bc2_restore_err:  # noqa: ENIGMA001
                logger.warning(f"[BC2] expectations restore failed: {_bc2_restore_err}")

            # S211 (§18): инъекция резолвера в ACCUSE-гейт компилятора
            # последствий (late binding: контроллер собирается раньше ядра).
            _mvp = getattr(self, "mvp_controller", None)  # noqa: ENIGMA002
            _compiler = getattr(_mvp, "action_compiler", None) if _mvp else None  # noqa: ENIGMA001, ENIGMA002
            if _compiler is not None and hasattr(_compiler, "set_epistemic_resolver"):
                _compiler.set_epistemic_resolver(_resolver)
                logger.info("[GAME_LOOP] EpistemicResolver injected into ActionConsequenceCompiler (ACCUSE gate)")

            logger.info("[GAME_LOOP] Epistemic Core (ClaimEventSubscriber) + SocialActionSubscriber registered")
        except Exception as e:
            logger.exception(f"[GAME_LOOP] Failed to register Epistemic Core: {e}")

    def _get_skip_lock(self, campaign_id: str) -> threading.Lock:
        """Возвращает lock для конкретной кампании, защищающий от параллельных skip/idle."""
        return self._skip_locks.setdefault(campaign_id, threading.Lock())

    @property
    def saves_dir(self) -> Path:
        """ADR-O-146: Публичный доступ к saves_dir. Единый runtime путь."""
        return self._saves_dir

    def get_current_tick(self, campaign_id: str) -> int:
        """Единый источник тика — scene_state["tick"] через TickOrchestrator (ADR-O-449)."""
        return self._tick_orch.get_current_tick(campaign_id)

    # ────────────────────────────────────────────────────────────────────────────
    # ПУБЛИЧНЫЙ API
    # ────────────────────────────────────────────────────────────────────────────

    # ADR-O-146: New Game Reset — сброс runtime мира при сохранении static
    def new_game(
        self,
        campaign_id: str,
        continuity_mode: Optional["WorldContinuityMode"] = None,
        source_campaign_id: Optional[str] = None,
    ) -> dict:
        """Фасад CampaignLifecycle (DEGOD Phase3B). GameLoop-owned:
        _current_campaign_id (wiring-лямбды) + _preserved_tick (bridge к scene_init)."""
        self._current_campaign_id = campaign_id
        result = self._campaign_lifecycle.reset_campaign(campaign_id, continuity_mode, source_campaign_id)
        if hasattr(self, "_preserved_tick"):
            self._preserved_tick = None
        return result

    def reset_session_flag(self, campaign_id: str) -> None:
        """Сбрасывает флаг начала сессии — следующий ход будет session_start.
        Вызывается при SESSION_REPLACED чтобы сбросить стресс NPC из прошлой сессии.
        """
        self._session_started_campaigns.discard(campaign_id)

    def _get_life_engine(self) -> Any:
        """Возвращает LifeEngine из TickOrchestrator."""
        return self._tick_orch._get_life_engine()

    def _resolve_npcs_snapshot(self, campaign_id: str) -> list:
        """ADR-TZ08-8: Explicit snapshot step.
        Гарантированно извлекает committed NPC states для PerceptionProjector.
        """
        engine = self._get_life_engine()
        if engine:
            return engine.get_npc_states(campaign_id) or []
        return []

    def _resolve_npcs_light_snapshot(self, campaign_id: str) -> list:
        """TZ-08 Addendum: Лёгкий срез для детекторов Time Skip.
        Делегирует в LifeEngine.get_npc_light_states, чтобы не нарушать инкапсуляцию кэша.
        """
        engine = self._get_life_engine()
        if engine:
            return cast(list[Any], engine.get_npc_light_states(campaign_id))
        return []

    def _build_dm_phase_deps(self) -> Any:
        """DEGOD Phase3-B1: контракт фазы DM собирается из владельцев.
        _prev_player_distances — GameLoop-owned (кросс-turn), доступ только через accessors."""
        from app.services.game_loop.dm_phase import DmPhaseDeps

        return DmPhaseDeps(
            load_npcs=self._load_npcs,
            memory_manager=self.memory_manager,
            dm_orchestrator=self.dm_orchestrator,
            scene_manager=self.scene_manager,
            l1_chronicle=self._tick_orch.l1_chronicle,
            get_prev_distances=lambda cid: self._prev_player_distances.get(cid, {}),
            commit_distances=lambda cid, d: self._prev_player_distances.__setitem__(cid, d),
        )

    def _build_npc_orch_deps(self) -> Any:
        """DEGOD Phase3-B2: контракт фазы NPC-оркестрации. B-состояния — через accessors,
        C — через callables (lazy/DEFERRED ownership), rel_store — идентичный захваченный объект."""
        from app.services.game_loop.npc_orchestration import NpcOrchDeps

        return NpcOrchDeps(
            character_service=self.character_service,
            reputation_engine_getter=self._svc.get_reputation_engine,
            social_engine_getter=self._svc.get_social_engine,
            economic_profiles_getter=self._svc.get_or_create_economic_profiles,
            economy_tracker=self._svc.economy_tracker,
            world_tick_engine=self._world_tick_engine,
            memory_manager=self.memory_manager,
            rel_store=self._rel_store,
            scene_manager=self.scene_manager,
            load_npcs_with_runtime=self._load_npcs_with_runtime,
            task_scheduler_getter=self._get_task_scheduler,
            get_or_create_continuity=lambda cid: self._scene_continuities.setdefault(
                cid,
                __import__(
                    "app.services.verbalization.scene_continuity", fromlist=["SceneContinuity"]
                ).SceneContinuity(),
            ),
            crystallized_belief_store=getattr(self._tick_orch, "crystallized_belief_store", None),  # noqa: ENIGMA002
        )

    def _spawn_world_tick_task(self, world_id: str) -> dict:
        """DEGOD Phase3-3A.3: lifecycle фоновых world-tick задач — GameLoop-owned.
        TurnPipeline получает meta-результат, мутабельный set задач не покидает владельца."""
        world_tick_meta = {"triggered": False, "events": []}
        _task = asyncio.create_task(
            asyncio.to_thread(
                self.world_scheduler.maybe_tick,
                world_id,
                settings.world_tick_minutes,
            )
        )
        if not hasattr(self, "_background_tasks"):
            self._background_tasks = set()
        self._background_tasks.add(_task)

        def _on_task_done(t: asyncio.Task) -> None:
            self._background_tasks.discard(t)
            if not t.cancelled() and t.exception():
                logger.error(f"[GAME_LOOP] Background task maybe_tick failed: {t.exception()}", exc_info=t.exception())

        _task.add_done_callback(_on_task_done)
        return world_tick_meta

    def _set_current_tick(self, value: int) -> None:
        """B-setter: _current_tick читается wiring-лямбдами подписчиков (владелец GameLoop)."""
        self._current_tick = value

    def _e1_relationship_reader(self, campaign_id: str, knower_id: str, recipient_id: str) -> dict:
        """DEGOD ITER5: делегат — тело в game_loop/e1_wiring.py."""
        from app.services.game_loop.e1_wiring import e1_relationship_reader

        return e1_relationship_reader(
            self.memory_manager,
            self._resolve_npcs_snapshot,
            campaign_id,
            knower_id,
            recipient_id,
        )

    def _project_perception(self, campaign_id: str, scene_state: dict, all_npcs_raw: list) -> Any:
        """ADR-TZ08-8: Вызов PerceptionProjector вне ядра."""
        from app.services.perception.perception_projector import PerceptionProjector

        _projector = PerceptionProjector()
        _tick = int(scene_state.get("tick", 0))  # ADR-O-449: авторитетный тик
        logger.debug(
            f"[ARCHAE_PROJECTOR] scene_state={bool(scene_state)} all_npcs_raw={len(all_npcs_raw) if all_npcs_raw else 0}"
        )
        _res = _projector.project(scene_state, all_npcs_raw, _tick)
        logger.debug(f"[ARCHAE_PROJECTOR] result={_res}")
        return _res

    def _load_npcs_with_runtime(self, campaign_id: str) -> list:
        """Загружает NPC с наложением runtime (стресс, HP и т.д.).
        Используется в игровом цикле, не для инициализации движков.
        ADR-030: Инъекция Аватара Игрока (Hybrid Consciousness Entity)
        """
        import logging

        from app.services.character_service import CharacterService
        from app.services.player_session_service import player_session_service

        # ADR-117: Приоритет LifeEngine кэша над файлом.
        # Без этого affective_load, emotion, body_state теряются между тиками —
        # каждый player turn загружает чистый статический конфиг с диска.
        engine = self._get_life_engine()
        npcs = engine.get_npc_states(campaign_id)
        if not npcs:
            from app.services.npc.npc_loader import load_npcs_merged
            from app.services.tick_utils import get_npc_runtime_path

            _runtime_path = get_npc_runtime_path(campaign_id)
            npcs = load_npcs_merged(runtime_path=_runtime_path)
            # ADR-117: После загрузки с диска — немедленно обновить кэш.
            # Без этого каждый player turn перечитывает диск и затирает
            # вычисленные affective_load, emotion, body_state (Инвариант 1).
            if npcs:
                engine.update_cache(campaign_id, npcs)

        # ADR-030: Игрок становится полноправным NPC в симуляции (Actor-Agnostic).
        # Удаляем протухшего аватара из кэша LifeEngine, если он там есть,
        # чтобы гарантированно инжектить свежий стейт из AvatarService.
        session = player_session_service.get_session(campaign_id)
        npcs = [n for n in npcs if n.get("id") != "player" and n.get("npc_id") != "player"]
        if session and session.player_name:
            try:
                _char_svc = CharacterService(root=str(self._saves_dir))
                characters = _char_svc.list_characters(campaign_id)
                if player_char := next(
                    (c for c in characters if c.name == session.player_name),
                    None,
                ):
                    # Извлекаем Вектор Начальных Условий
                    # Используем getattr для совместимости со старыми Pydantic-моделями
                    # ADR-035: Инъекция живого состояния аватара (плоть и кровь)
                    # Шаблон персонажа (player_char) — это кости. Нам нужна живая ткань из avatar_service.
                    _avatar_state = self.avatar_service.load_state(campaign_id, player_char.name)
                    from app.models.npc_state import BODY_STATE_HEALTHY

                    _live_body = getattr(_avatar_state, "body_state", None)  # noqa: ENIGMA002
                    if not _live_body:  # None или {} — новый аватар без сохранённой физиологии
                        _live_body = dict(BODY_STATE_HEALTHY)

                    # V8-WL-3 FIX: fear и willpower лежат внутри psyche dict, а не в корне NPCState
                    _avatar_psyche = getattr(_avatar_state, "psyche", {})  # noqa: ENIGMA002
                    _live_psyche = {
                        "stress": getattr(_avatar_state, "stress", 0.0),
                        "fear": _avatar_psyche.get("fear", 0.5),
                        "willpower": _avatar_psyche.get("willpower", 50.0),
                        "emotion": getattr(_avatar_state, "emotion", "NEUTRAL"),
                        "identity_rigidity": _avatar_psyche.get("identity_rigidity", 0.5),
                    }

                    player_dict: Dict[str, Any] = {
                        "id": "player",
                        "npc_id": "player",
                        "name": player_char.name,
                        "type": "player_avatar",  # Маркер для WillpowerGate
                        "archetype": getattr(player_char, "archetype", "Drifter"),
                        "temperament": getattr(player_char, "temperament", "Stoic"),
                        "body_profile": getattr(player_char, "body_profile", {}),  # noqa: ENIGMA002
                        "body_state": _live_body,  # Живая плоть: pain, blood_loss
                        "psyche": _live_psyche,  # Живой разум: stress, fear
                        "social_stats": {
                            "trust": 50.0,
                            "fear_of_player": 0.0,
                            "debt": 0.0,
                        },
                        "status_profile": {"faction_rank": {}},
                        "tier": "major",  # P3 FIX: Игрок участвует в макро-симуляции (NeedEngine, Stress)
                    }
                    npcs.append(player_dict)
            except Exception as e:
                logging.getLogger(__name__).warning(f"[AVATAR_INJECT] Ошибка инъекции аватара: {e}")

        # ADR-O-146: Страховка body_state для ВСЕХ NPC (не только аватара).
        # Если load_npcs_merged вернул static NPC без body_state — инжектим HEALTHY.
        # Без этого Normalization Gate впрыснет DISABLED (pain=100, shock=1.0) → смерть/кома.
        # BUG-P2-14: Проверяем наличие ключей, чтобы не перетирать пустой словарь раненого NPC.
        from app.models.npc_state import BODY_STATE_HEALTHY

        for _npc in npcs:
            _bs = _npc.get("body_state")
            if not _bs or not _bs.get("current_hp") or "life_status" not in _bs:
                _npc["body_state"] = dict(BODY_STATE_HEALTHY)

        return npcs

    def skip_time(self, campaign_id: str, ticks: int) -> dict:
        """Промотка времени через TimeSkipExecutor (TZ-08 Addendum).
        Использует Policy B (остановка на значимом событии).
        """
        lock = self._get_skip_lock(campaign_id)
        if not lock.acquire(blocking=False):
            return {"status": "skip_in_progress", "npc_positions": {}}

        try:
            from app.services.game_loop.scene_init import ensure_scene_initialized

            _prepped_scene = ensure_scene_initialized(self, campaign_id)
            _loc_id = _prepped_scene.get("location_id", "") if _prepped_scene else ""

            # BUG-FB-002 FIX: Блокируем конкретную локацию, а не пустую строку.
            _scene = self.scene_manager.lock_for_tick(campaign_id, _loc_id)
            if _scene is None:
                return {"status": "no_scene", "npc_positions": {}, "npc_addressing": []}
            _sq_local = None  # SPATIAL-UNIFICATION (B6): локальный байндинг тика
            _reg_token = None  # SPATIAL-UNIFICATION (B5): токен idle-байндинга
            _spatial_svc = None
            if _loc_id:
                from app.services.spatial.spatial_factory import SpatialFactory

                try:
                    _spatial_svc = SpatialFactory.build_for_campaign(
                        campaign_id=campaign_id, location_id=_loc_id, scene_state=_scene
                    )
                    from app.services.spatial.spatial_query_service import SpatialQueryService

                    _sq_local = SpatialQueryService(
                        npc_positions=_scene.get("npc_positions", {}),
                        scene_state=_scene,
                        tick_id=int(_scene.get("tick", 0)),
                    )
                    _loc_id = _scene.get("location_id", "unknown")
                    _reg_token = self._register_idle_spatial_context(campaign_id, _loc_id, _sq_local)
                except Exception as e:
                    logger.warning(f"[SPATIAL_AUTHORITY] SpatialService build failed: {e}")

            # AUDIT-003 §3.3: сервисный контекст NPC для тиков вне хода игрока
            from app.services.events.event_bus import get_event_bus
            from app.services.npc.npc_tick_contracts import NpcTickServices

            _npc_svc = NpcTickServices(
                memory_manager=self.memory_manager,
                relationship_store=self.memory_manager._relationships,
                social_engine=self._svc.get_social_engine(campaign_id),
                reputation_engine=self._svc.get_reputation_engine(),
                economic_profiles=self._svc.get_or_create_economic_profiles(campaign_id),
                event_bus=get_event_bus(),
                spatial_service=_spatial_svc,
                spatial_query=_sq_local,  # noqa: ENIGMA002  # SPATIAL-UNIFICATION (B6)
                crystallized_belief_store=getattr(  # noqa: ENIGMA002
                    getattr(self, "_tick_orch", None),  # noqa: ENIGMA002
                    "crystallized_belief_store",
                    None,
                ),
            )
            result = self._time_skip.skip(
                campaign_id=campaign_id,
                scene_state=_scene,
                ticks=ticks,
                policy="B",  # Останавливаемся на значимых событиях
                spatial_service=_spatial_svc,
                get_npcs_callback=self._resolve_npcs_light_snapshot,  # Используем лёгкий срез
                npc_services=_npc_svc,  # AUDIT-003 §3.3
            )

            # Формируем world_snapshot для фронтенда
            _all_npcs = self._resolve_npcs_snapshot(campaign_id)

            # FIX: Очистка npc_dict от сложных объектов, которые не сериализуются в JSON.
            for _npc in _all_npcs:
                _npc.pop("beliefs", None)
                _npc.pop("belief_state", None)

            # S313-целиком: импорт+создание атомарно (прежний импорт сидел в
            # if, а создание — вне: NameError при пустом final_state, Pylance
            # «возможно не привязан»); _ws строится здесь один раз —
            # getattr-гвард удалён (TimeSkipResult несёт final_state, а не
            # world_snapshot — снапшот не существует до build).
            from app.services.integration.world_snapshot_builder import (
                WorldSnapshotBuilder,
            )

            _builder = WorldSnapshotBuilder()
            _recent_d = self._get_task_scheduler().get_recent_dialogues(
                result.final_state.get("game_time_seconds", 0.0)
            )
            logger.info(f"[IDLE_TICK_WS] recent_dialogues_count={len(_recent_d) if _recent_d else 0}")
            _player_eco_profile = self._svc.get_or_create_economic_profiles(campaign_id).get("player")

            # S159: Фильтрация реплик через NarrativeProjector
            from app.domain.presentation import AvatarPerceptionProfile, PerceptionContext

            _npc_pos = result.final_state.get("npc_positions", {})
            _p_pos_data = _npc_pos.get("player", {}).get("local_position", {})
            _sp_positions = {
                nid: (d.get("local_position", {}).get("x", 0.0), d.get("local_position", {}).get("y", 0.0))
                for nid, d in _npc_pos.items()
                if nid != "player"
            }
            _ctx = PerceptionContext(
                player_position=(_p_pos_data.get("x", 0.0), _p_pos_data.get("y", 0.0)),
                speaker_positions=_sp_positions,
                avatar_profile=AvatarPerceptionProfile(perceptual_stability=1.0),
            )
            _narratives = self._narrative_projector.project(_recent_d, _ctx)

            _ws = _builder.build(
                result.final_state,
                result.final_state.get("tick", 0),
                None,
                _all_npcs,
                perceived_narratives=_narratives,
                player_body_topology=result.final_state.get("player_body_topology"),
                eco_profile=_player_eco_profile,
            )

            # BUG-FB-002 FIX: Сохраняем мутированное состояние в persistence buffer,
            # иначе изменения от TimeSkipExecutor будут потеряны при следующем idle_tick.
            if result.final_state:
                self.scene_manager.commit_tick_result(campaign_id, result.final_state)

            return {
                "status": "ok",
                "stop_reason": result.stop_reason,
                "ticks_skipped": result.ticks_skipped,
                "world_snapshot": _ws,
                "events": result.stops,
            }
        except Exception:
            # R4/GATE-9A D2: помечаем тик как аварийный (legitimate owner)
            # перед тем, как finally снимет блокировку. unlock_tick пропустит
            # atomic_commit_all — persistence остаётся в pre-tick.
            self.scene_manager.mark_tick_aborted(campaign_id)
            raise
        finally:
            # BUG-FB-002 FIX: Снимаем блокировку scene_manager, иначе ядро зависнет навсегда.
            self.scene_manager.unlock_tick(campaign_id)
            if _reg_token is not None:
                self._release_active_spatial_context(campaign_id, _reg_token)
            lock.release()

    # E.2: Публичные методы для инкапсуляции внутренних сервисов
    def apply_changes(self, campaign_id: str, changes: list, scene_state: dict) -> None:
        """E.2: Инкапсуляция scene_manager.apply_changes"""
        self.scene_manager.apply_changes(campaign_id, changes, scene_state)

    def get_scene_state(self, campaign_id: str, location_id: str) -> dict | None:
        """E.2: Инкапсуляция scene_manager.get_scene_state.

        WOUNDS-TZ FIX: контракт зеркалит SceneStateManager.get_scene_state —
        сцены может не быть вовсе (None), а не только пустой словарь.
        """
        return self.scene_manager.get_scene_state(campaign_id, location_id)

    def save_scene_state(self, campaign_id: str, scene_state: dict) -> None:
        """B1.4-RECEIVER (R2-В): единый семантический приёмник FE-канала.

        Контракт (anti-writer G3, AUDIT §6 RT2/RT4/RT5): из payload
        принимается ТОЛЬКО npc_positions["player"] (+ location_id для
        адресации); всё прочее игнорируется by construction. Сцена не
        найдена — честный отказ без записи (старая else-ветка писала
        полный FE-дикт без защиты). Internal-writers (scene_init/SSM/
        replay) пишут канон через scene_manager напрямую — не меняются.
        Tick-locked окно: get_scene_state возвращает живой _tick_scenes-объект —
        мутация ограничена санкционированной player-записью, полная
        замена сцены исключена (сужение B5-окна, очередь пушей — вне скоупа).
        """
        import copy as _copy

        if not isinstance(scene_state, dict):
            # S313: runtime-гвард (cast лжёт на мусоре)
            logger.warning(f"[B14-RECV] non-dict payload ({type(scene_state).__name__}) — ignored")
            return
        _loc_id = scene_state.get("location_id", "")
        _npc_pos = scene_state.get("npc_positions")
        _player_entry = _npc_pos.get("player") if isinstance(_npc_pos, dict) else None  # noqa: ENIGMA001
        if not isinstance(_player_entry, dict) or not _player_entry:
            return
        _current = self.scene_manager.get_scene_state(campaign_id, _loc_id)
        if not _current:
            logger.warning(
                f"[B14-RECV] scene not found: campaign={campaign_id} loc={_loc_id!r} "
                f"— запись отменена (whitelist-контракт)"
            )
            return
        # Удаляем игрока из всех других локаций перед записью в текущую
        for _loc_id, _scene in self.scene_manager._tick_scenes.items():
            if _loc_id != _current.get("location_id") and "player" in _scene.get("npc_positions", {}):
                del _scene["npc_positions"]["player"]

        _current.setdefault("npc_positions", {})["player"] = _copy.deepcopy(_player_entry)
        # TIME-SCALE: санкционированный FE-ключ темпа мира — дополнение whitelist
        # анти-writer контракта B1.4/R2-В. Всё прочее из payload игнорируется как раньше.
        _raw_scale = scene_state.get("time_scale")
        if isinstance(_raw_scale, int) and 1 <= _raw_scale <= 50:
            _current["time_scale"] = int(_raw_scale)
        self.scene_manager.save_scene_state(campaign_id, _current)

    def find_starting_location(self, campaign_id: str) -> str:
        """E.2: Инкапсуляция scene_manager.find_starting_location"""
        return self.scene_manager.find_starting_location(campaign_id)

    def list_characters(self, campaign_id: str) -> list:
        """E.2: Инкапсуляция character_service.list_characters"""
        return cast('list[Any]', self.character_service.list_characters(campaign_id))

    def ack_addressing(self, campaign_id: str, event_id: str) -> bool:
        """C3-A2-ACK: Подтверждение получения NPC addressing event клиентом.

        Делегирует в TickOrchestrator.ack_addressing() (public API).
        Thread-safe, idempotent. Не меняет NPCState.
        """
        return self._tick_orch.ack_addressing(campaign_id, event_id)

    def idle_tick(
        self,
        campaign_id: str,
        location_id: Optional[str] = None,
        interventions: Optional[List["InterventionEvent"]] = None,
    ) -> dict:
        """Idle tick — делегирует TickOrchestrator (10 фаз, Устав §3).

        Вызывается когда игрок бездействует (таймер pygame).
        Единая точка входа: GameLoopBridge и routes.py делегируют сюда.
        TickOrchestrator.execute(dm_ctx=None) — полный idle-цикл с
        WorldSnapshotBuilder на фазе 9.

        Конвертация DTO→dict происходит ЗДЕСЬ, не в мосту (Устав §1.1).
        Frontend не должен знать про backend-классы.
        """
        # S83.1: idle_tick = tick boundary compliant path.
        # Одна точка входа в мир. Не второй мир — та же причинная система.

        # Шаг 1: Подготовка — гарантируем что сцена существует (стены, NPC, время)
        from app.core.constants import DEFAULT_LOCATION_ID
        from app.services.game_loop.scene_init import ensure_scene_initialized

        _prepped_scene = ensure_scene_initialized(self, campaign_id)

        # ADR-O-407: player-turn time-gate. Пока ход in-flight, idle_tick
        # НЕ вызывает execute() — мировое время не растёт (корень П.4:
        # «мир съедает полдня за реплику»). Возвращает честный статус;
        # фронтенд-поллер видит его и не рисует «мир движется». NPC-NPC
        # диалоги продолжают материализоваться через TaskScheduler в
        # run_turn (ADR-O-313) — НЕ паузится. Anti-Race: ядро не тронуто.
        if campaign_id in self._player_turn_in_flight:
            logger.debug(f"[IDLE_TICK] ADR-O-407: skip — player turn in-flight (campaign={campaign_id})")
            return {
                "status": "player_turn_in_flight",
                "npc_positions": {},
                "npc_addressing": [],
            }

        # S-146 FIX: Поддержка принудительного тика для конкретной локации (для тестов)
        _active_loc = location_id or (_prepped_scene.get("location_id", "") if _prepped_scene else DEFAULT_LOCATION_ID)
        if not _active_loc:
            _active_loc = DEFAULT_LOCATION_ID

        # локация угадывается через load_scene() («первую попавшуюся», sqlite:206)
        # → при живых мульти-локациях активная скачет между сценами → фронтенд
        # получает снапшот ЧУЖОЙ локации → NPC рисуются в чужой системе
        # координат («гуляют сквозь стену»). metadata.current_location пишется
        # игрок-ходами (routes:927). Явный location_id (replay) не перекрывается.
        if location_id is None:
            try:
                from app.services.campaign_state_service import get_campaign_state_service

                _cs: Any = get_campaign_state_service().get_campaign_state(
                    campaign_id
                )  # S313: Optional по контракту сервиса; :1227 тот же запрос в другом контуре
                _player_loc = _cs.metadata.get("current_location") if _cs else None  # noqa: ENIGMA001
                if _player_loc and _player_loc != _active_loc:
                    logger.info(f"[IDLE_TICK] Player location authority: {_active_loc} → {_player_loc}")
                    _active_loc = _player_loc
            except Exception as _loc_err:
                logger.warning(f"[IDLE_TICK] player location lookup failed: {_loc_err}")

        # S186 FIX: Если запрошенная локация не была инициализирована в БД,
        # инициализируем её принудительно, чтобы TickOrchestrator смог её тикнуть.
        _active_scene = self.scene_manager.get_scene_state(campaign_id, _active_loc)
        if _active_scene is None:
            from app.services.game_loop.scene_init import _ensure_player_topology

            _active_scene = _ensure_player_topology(
                loop=self,
                campaign_id=campaign_id,
                scene_state=self.scene_manager.initialize_scene(campaign_id, _active_loc, "02:00"),
            )
            logger.info(f"[IDLE_TICK] Принудительная инициализация локации: {_active_loc}")

        # Дополнение Б: Получаем список всех локаций для глобального тика
        _location_ids = [_active_loc]
        try:
            from app.services.spatial.spatial_registry import SpatialRegistry

            _registry = SpatialRegistry.get_or_load(campaign_id)
            if _registry:
                _all_locs = _registry.get_all_location_ids()
                if _all_locs:
                    # S186 FIX: Гарантируем, что запрошенная локация всегда тикает,
                    # даже если SpatialRegistry не вернул её в списке всех локаций.
                    _location_ids = list(set(_all_locs + [_active_loc]))
        except Exception as e:
            logger.warning(f"[IDLE_TICK] Failed to get all locations: {e}")

        # _pending_transfers не дренируется (S186) и NPC зависает в лимбо.
        # 1) Реестр мог не вернуть полный список — дополняем всеми
        #    СУЩЕСТВУЮЩИМИ сценами кампании.
        # 2) Сцена-цель может не существовать — создаём ДО lock, наследуя
        #    tick/game_time активной сцены (паттерн _load_or_create_scene,
        #    не сырой initialize_scene с tick=0).
        try:
            _sm_persistence = getattr(self.scene_manager, "_persistence", None)  # noqa: ENIGMA002
            if _sm_persistence is not None:
                for _loc_key in _sm_persistence.load_all_scenes(campaign_id):
                    if _loc_key not in _location_ids:
                        _location_ids.append(_loc_key)
            for _ploc in list(getattr(self._tick_orch, "_pending_transfers", {}).keys()):  # noqa: ENIGMA002
                if not _ploc:
                    continue
                if self.scene_manager.get_scene_state(campaign_id, _ploc) is None:
                    from app.services.game_loop.scene_init import _ensure_player_topology

                    _target_scene = _ensure_player_topology(
                        loop=self,
                        campaign_id=campaign_id,
                        scene_state=self.scene_manager.initialize_scene(campaign_id, _ploc, "12:00"),
                    )
                    if _active_scene:
                        _target_scene["tick"] = _active_scene.get("tick", 0)
                        _gts = _active_scene.get("game_time_seconds", 43200.0)
                        _target_scene["game_time_seconds"] = _gts
                        from app.core.calendar import Calendar as _Calendar

                        _tenv = dict(_target_scene.get("environment") or {})
                        _aenv = _active_scene.get("environment") or {}
                        _tod = _aenv.get("time_of_day")
                        if not _tod and isinstance(_gts, (int, float)) and _gts > 0:
                            _tod = _Calendar.format_time(int(_gts))
                        if _tod:
                            _tenv["time_of_day"] = str(_tod)
                            _target_scene["environment"] = _tenv
                    self.scene_manager.save_scene_state(campaign_id, _target_scene)
                    logger.info(f"[IDLE_TICK] S186: создана сцена цели переноса {_ploc}")
                if _ploc not in _location_ids:
                    _location_ids.append(_ploc)  # S467: перенесено из легаси-хвоста (NameError при пустых transfers)
            # ADR-469 (этап 1, вердикт Мастера 2026-12-30 «до Вехи-7 — давай»):
            # мир живёт с ПЕРВОГО тика — локации кампании инициализируются сразу,
            # а не первым визитом игрока: иначе НПС дальних локаций мертвы
            # (сценоцентричная симуляция — SUPERBOX-критерий аудита). Время/среда
            # наследуются активной сценой (паттерн S186 «_load_or_create», не
            # сырой initialize_scene с tick=0).
            if _sm_persistence is not None:
                from app.core.calendar import Calendar as _Cal469

                _act_tick = int(_active_scene.get("tick", 0)) if _active_scene else 0
                _act_gt = float(_active_scene.get("game_time_seconds", 43200.0)) if _active_scene else 43200.0
                _act_env = (_active_scene or {}).get("environment") or {}
                _tod469 = _act_env.get("time_of_day") or (
                    _Cal469.format_time(int(_act_gt)) if _act_gt > 0 else None
                )
                for _loc_key in _location_ids:
                    if self.scene_manager.get_scene_state(campaign_id, _loc_key) is not None:
                        continue
                    try:
                        _new469 = self.scene_manager.initialize_scene(campaign_id, _loc_key, _tod469 or "12:00")
                        _new469["tick"] = _act_tick
                        _new469["game_time_seconds"] = _act_gt
                        _env469 = dict(_new469.get("environment") or {})
                        if _tod469:
                            _env469["time_of_day"] = str(_tod469)
                            _new469["environment"] = _env469
                        self.scene_manager.save_scene_state(campaign_id, _new469)
                        logger.info(f"[IDLE_TICK] ADR-469: инициализирована локация кампании {_loc_key} (мир живёт с первого тика)")
                    except Exception as _e469:
                        logger.warning(f"[IDLE_TICK] ADR-469: не удалось инициализировать {_loc_key}: {_e469}")
        except Exception as e:
            logger.warning(f"[IDLE_TICK] S186 target-scene ensure failed: {e}")

        # Шаг 2: LOCK всех локаций (Дополнение Б, п. Б.6.1)
        self.scene_manager.lock_all_for_tick(campaign_id, _location_ids)
        try:
            # F3 (S292): heal топологии ВНУТРИ lock-фазы. Снаружи lock
            # save_scene_state пишет на диск, но тик читает _tick_scenes-кэш,
            # куда lock положил pre-heal копию — heal до lock не доезжал до
            # снапшота (INV-SNAPSHOT-TOPOLOGY красный при зелёном диске).
            # Здесь: tick-кэш — единственная истина тика; heal мутит её
            # напрямую; персист — штатный unlock_tick.
            from app.services.game_loop.scene_init import _ensure_player_topology

            _scene = self.scene_manager.get_scene_state(campaign_id, _active_loc)
            if _scene is None:
                return {"status": "no_scene", "npc_positions": {}, "npc_addressing": []}
            if not _scene.get("player_body_topology"):
                _ensure_player_topology(loop=self, campaign_id=campaign_id, scene_state=_scene)
                logger.info("[IDLE_TICK] player_body_topology healed in-tick (F3)")

            # Spatial Oracle корректирует локацию только для активной сцены
            try:
                from app.services.campaign_state_service import get_campaign_state_service

                _campaign_svc = get_campaign_state_service()
                _cs = _campaign_svc.get_campaign_state(campaign_id) if _campaign_svc else None  # noqa: ENIGMA001
                if _cs:
                    _saved_wx = _cs.metadata.get("player_world_x")
                    _saved_wy = _cs.metadata.get("player_world_y")
                    if _saved_wx is not None and _saved_wy is not None:
                        from app.services.spatial.spatial_registry import SpatialRegistry

                        _registry = SpatialRegistry.get_or_load(campaign_id)
                        if _registry is not None:
                            # P2-01 (D.2): детерминированный владелец границы вместо [0].
                            _primary_chunk = _registry.resolve_primary(_saved_wx, _saved_wy)
                            # P2-02: структурный лог оракула (candidates/winner/rule).
                            _candidates_count = len(_registry.find_chunks(_saved_wx, _saved_wy))
                            if _primary_chunk is not None:
                                _oracle_loc = _primary_chunk.location_id
                                # P2-02: структурный лог (без поведенческих изменений).
                                from app.services.spatial.oracle_log import log_oracle_decision

                                log_oracle_decision(
                                    tag="IDLE",
                                    world_x=_saved_wx,
                                    world_y=_saved_wy,
                                    candidates_count=_candidates_count,
                                    winner_id=_oracle_loc,
                                    prev_location=_active_loc,
                                    new_location=_oracle_loc,
                                    source="game_loop.py:1317",
                                )
                                if _oracle_loc != _active_loc:
                                    _active_loc = _oracle_loc
                                    _scene["location_id"] = _oracle_loc

                                    # TZ 6.8: mir - istina; persistuem avtoritetnuyu lokaciyu v metadata (kesh dlya /npcs i resume).
                                    try:
                                        _cs.metadata["current_location"] = _oracle_loc
                                        _campaign_svc.save(campaign_id)
                                    except Exception as _persist_err:
                                        logger.warning(f"[SPATIAL_ORACLE_IDLE] metadata persist failed: {_persist_err}")
            except Exception as e:
                logger.warning(f"[SPATIAL_ORACLE_IDLE] Oracle lookup failed: {e}")
            _sq_local = None  # SPATIAL-UNIFICATION (B6): локальный байндинг тика
            _reg_token = None  # SPATIAL-UNIFICATION (B5): токен idle-байндинга
            # ADR-048: GameLoop собирает SpatialService для активной локации
            _spatial_svc = None
            if _active_loc:
                from app.services.spatial.spatial_factory import SpatialFactory

                try:
                    _spatial_svc = SpatialFactory.build_for_campaign(
                        campaign_id=campaign_id, location_id=_active_loc, scene_state=_scene
                    )
                    from app.services.spatial.spatial_query_service import SpatialQueryService

                    _sq_local = SpatialQueryService(
                        npc_positions=_scene.get("npc_positions", {}),
                        scene_state=_scene,
                        tick_id=int(_scene.get("tick", 0)),
                    )  # [SYNTAX-HEAL] закрывающая скобка вызова восстановлена
                    _loc_id = _scene.get("location_id", "unknown")
                    _reg_token = self._register_idle_spatial_context(campaign_id, _loc_id, _sq_local)
                except Exception as e:
                    logger.warning(f"[SPATIAL_AUTHORITY] SpatialService build failed: {e}")

            _player_eco_profile = self._svc.get_or_create_economic_profiles(campaign_id).get("player")

            # S259 (redesign v1, вердикт Мастера): fresh per-tick idle-контекст.
            # γ-3 REVERTED/CAUSAL — персистентный объект протекал через границу
            # тика; взамен СВЕЖИЙ SimpleNamespace каждый idle-тик, долгоживут
            # только SSOT-ссылки. Поля = спек варианта №1: scene_state = текущая
            # сцена (семантика tick_utils-фоллбэка), spatial_query = текущий тик
            # (R4/R5), relationship_store = SSOT-ссылка (R1), campaign_id (гейт
            # подписчика: даже легаси-строка shared_context.campaign_id валидна).
            # Конец тика → объект умирает. Никакого накопления атрибутов.
            from types import SimpleNamespace as _SNS

            _idle_ctx = _SNS(
                scene_state=_scene,
                spatial_query=_sq_local,  # noqa: ENIGMA002  # SPATIAL-UNIFICATION (B6)
                relationship_store=getattr(self, "_rel_store", None),  # noqa: ENIGMA002
                campaign_id=campaign_id,
            )

            # AUDIT-003 §3.3: контекст NPC для idle-тика — тот же паттерн сборки, что и путь игрока
            from app.services.events.event_bus import get_event_bus
            from app.services.npc.npc_tick_contracts import NpcTickServices

            _npc_svc = NpcTickServices(
                memory_manager=self.memory_manager,
                relationship_store=self.memory_manager._relationships,
                social_engine=self._svc.get_social_engine(campaign_id),
                reputation_engine=self._svc.get_reputation_engine(),
                economic_profiles=self._svc.get_or_create_economic_profiles(campaign_id),
                event_bus=get_event_bus(),
                spatial_service=_spatial_svc,
                spatial_query=_sq_local,  # noqa: ENIGMA002  # SPATIAL-UNIFICATION (B6)
                crystallized_belief_store=getattr(  # noqa: ENIGMA002
                    getattr(self, "_tick_orch", None),  # noqa: ENIGMA002
                    "crystallized_belief_store",
                    None,
                ),
            )
            # ADR-O-420 (LC-IMPL-1): наблюдательное окно проекции idle-событий.
            # Подписка ТОЛЬКО на v1-словарь; handler только захватывает (§11 —
            # наблюдение не создаёт причинность); демонтаж в finally — окно не
            # переживает execute, синглтон шины не течёт. Флаг OFF = окно не
            # открывается вовсе (no-op; Control-чистота — SUPERBOX LC-GC-01).
            from app.services.game_loop.idle_event_projection import (
                IdleEventTap,
                idle_events_projection_enabled,
                project_idle_events,
            )

            _idle_tap: Optional[IdleEventTap] = None
            if idle_events_projection_enabled():
                _idle_tap = IdleEventTap()
                _idle_tap.subscribe(get_event_bus())
            try:
                result = self._tick_orch.execute(
                    campaign_id=campaign_id,
                    scene_state=_scene,
                    tick_number=_scene.get("tick", 0) + 1,  # ADR-O-344: Оркестратор владеет инкрементом
                    spatial_service=_spatial_svc,
                    shared_context=_idle_ctx,  # noqa: ENIGMA002
                    active_location_id=_active_loc,
                    location_ids=_location_ids,
                    eco_profile=_player_eco_profile,  # S151: Профиль игрока для EmbodiedStatusDTO
                    # AVID-1 FIX: S113-контракт «явная передача NPC (включая аватара)»
                    # выполнялся только в REST-пути (:1422); idle-путь не передавал
                    # список → оркестратор (синхронизация позиций :327, S198-pipeline)
                    # работал без аватара → idle-мир (CFL/восприятие NPC/соцполе)
                    # был слеп к игроку между ходами. Источник = тот же production-метод
                    # инъекции ADR-030, что и REST: _load_npcs_with_runtime (:822,
                    # кэш→фильтр→сессия→sheet→player_dict; транзит, не персист).
                    all_npcs_raw=self._load_npcs_with_runtime(campaign_id),
                    mvp_controller=self.mvp_controller,  # ENIGMA SELF-HEALING: For probes
                    interventions=interventions,  # M1: Внедрение событий игрока
                    npc_services=_npc_svc,  # AUDIT-003 §3.3
                )
            finally:
                if _idle_tap is not None:
                    _idle_tap.unsubscribe()

            # S313: idle-путь возвращает только TickResultDTO (TickPlayerResultDTO —
            # REST/turn-контур); cast фиксирует инвариант пути для mypy.
            result = cast("TickResultDTO", result)

            # Коммит результатов оркестратора (если ядро не сделало это само)
            if result and result.final_scene_state is not None:
                # S193: Epistemic Persistence. Сохраняем убеждения в scene_state перед коммитом.
                if (
                    result.status == "ok"
                    and hasattr(self._tick_orch, "_epistemic_store")
                    and self._tick_orch._epistemic_store
                ):
                    result.final_scene_state["epistemic_records"] = self._tick_orch._epistemic_store.to_dict()
                self.scene_manager.commit_tick_result(campaign_id, result.final_scene_state)

            # S186 FIX: Обновляем HOT кэш LifeEngine после idle_tick.
            # и др.) применяются ПОСЛЕ Фазы 10 — в мировом проходе, чей мерж
            # в кэш уже записал пост-pass дикты. Слепой мерж из result
            # (снят ДО мирового прохода) откатывал кэш к pre-pass состоянию —
            # физиология не переживалa тик. Мерж дополняет только NPC,
            # отсутствующих в кэше (исходная цель «не стереть чужие локации»).
            if result and result.all_npcs_raw:
                _engine = self._get_life_engine()
                if _engine:
                    _cached_npcs = _engine.get_npc_states(campaign_id) or []
                    _updated_npcs = {n.get("npc_id", n.get("id")): n for n in _cached_npcs}
                    # кэше (пост-pass кэш актуальнее result, снятого до
                    # мирового прохода; исходная цель «не стереть чужие
                    # локации» сохранена).
                    for n in result.all_npcs_raw:
                        _nid = n.get("npc_id", n.get("id"))
                        if _nid and _nid not in _updated_npcs:
                            _updated_npcs[_nid] = n
                    _engine.update_cache(campaign_id, list(_updated_npcs.values()))

            if result is None:
                # S313: cast — типизация, не рантайм; ядро легально возвращает None ("no_scene")
                return {"status": "no_scene", "npc_positions": {}, "npc_addressing": []}

            # BUG-PERC-001 / BUG-CORE-006 FIX: GameLoop больше не перезаписывает perception.
            # Фаза 9 (integration.py) уже собрала корректный API DTO с observed_facts
            # и передала его в WorldSnapshotBuilder.build(), где прошла конвертацию.
            # Повторная проекция здесь приводила к потере observed_facts и структуры DTO.

            # S83.1 FIX: Ядро больше не вызывает commit_tick_result.
            # Дополнение Б: Мы уже закоммитили результат внутри цикла.
            # ДИАГНОСТИКА: Читаем из authoritative source (scene_manager._tick_scenes),
            # а не из устаревшей ссылки _scene (execute работает с deepcopy).
            _auth_scene = self.scene_manager._tick_scenes.get(_active_loc) if self.scene_manager else None  # noqa: ENIGMA001
            if _auth_scene is None:
                _auth_scene = result.final_scene_state or _scene
            _trav_after = (
                list(_auth_scene.get("active_traversals", {}).keys())
                if _auth_scene
                else list(_scene.get("active_traversals", {}).keys())
            )
            logger.debug(
                f"[IDLE_TRACE] AFTER tick={_scene.get('tick')} traversals={_trav_after} source={'tick_scene' if _auth_scene else 'stale_ref'}"
            )

            # ADR-O-313: Execution Framework. Материализация отложенных задач (LLM и др.)
            # Работаем с _auth_scene (_tick_scene), чтобы мутации подписчиков EventBus
            # (напр. SocialInputProjector) попали в финальный unlock_tick.
            # S262 (idle-немота, корень): гейт «pending_tasks в сцене» — рудимент
            # BUG-CORE-010 (задачи переехали в DialogueQueue, поле сцены пусто) →
            # idle-мир НИКОГДА не дренажировал очередь: интенты рождались каждый
            # тик, очередь капилась на 20, реплики — лотерея worker-таймингов
            # (25/3/0/0 замеров S262). Фикс: безусловный вызов — execute_pending
            # сам идемпотентен (внутри execute_pending: пусто → честный return),
            # а dequeue-очередь живёт в синглтоне scheduler'а. Pacing-гейт
            # SpeechScheduler остаётся честным тормозом (2 тика/спикер).
            if _auth_scene:
                self._get_task_scheduler().execute_pending(_auth_scene, campaign_id)

            # S203.4 (ADR-O-365, D-2): БЕЗУСЛОВНЫЙ sync-дренаж outbox — тихие тики
            # (без pending_tasks) не создают backlog терминалов; окно до unlock_tick (F24).
            if _auth_scene:
                self._get_task_scheduler().drain_commitment_outbox(_auth_scene)
            # M17 этап 2: tentative-распознавания адресатов подслушанных обращений
            if getattr(self, "_npc_dialogue_subscriber", None):  # noqa: ENIGMA002
                self._npc_dialogue_subscriber.drain_pending_recognition(_auth_scene)
            # ADR-O-399 (точка (б)): безусловный deterministic commit артефактов
            # воркера — тихие тики не создают backlog (симметрия F23);
            # pending_tasks == 0 не блокирует дренаж готовых артефактов.
            if _auth_scene:
                self._get_task_scheduler().drain_task_worker_outbox(_auth_scene)
            # M17: pending наполняется публикациями NPC_SPOKE (выше) — применяем
            # СРАЗУ после них, иначе tentative/confirmed доезжают на цикл позже.
            if getattr(self, "_npc_dialogue_subscriber", None):  # noqa: ENIGMA002
                self._npc_dialogue_subscriber.drain_pending_recognition(_auth_scene)

            # Конвертация WorldSnapshotDTO → dict для фронтенда
            from dataclasses import asdict

            _ws: dict | None = None
            _npc_pos_dict: dict = {}
            if result.world_snapshot is not None:
                _ws = asdict(result.world_snapshot)
                # A2-FIX: npc_positions уже Dict[str, NPCPositionDTO] (canonical). Адаптер удалён.
                _npc_pos_dict = _ws.get("npc_positions", {})
                # UUID → строка для JSON-совместимости
                if _ws.get("last_event_id") is not None:
                    _ws["last_event_id"] = str(_ws["last_event_id"])

                # ADR-O-313: Внедряем кэш реплик для Speech Bubbles (UI)
                try:
                    _recent_d = self._get_task_scheduler().get_recent_dialogues(_scene.get("game_time_seconds", 0.0))
                    logger.warning(
                        f"[DIAG-REBUILD] recent_dialogues={len(_recent_d) if _recent_d else 0} scene_id={id(_scene)} auth_scene_set={_auth_scene is not None}"
                    )
                    if _recent_d:
                        for _i, _rd in enumerate(_recent_d[:3]):
                            logger.warning(
                                f"  [DIAG-REBUILD] dialogue[{_i}] speaker={_rd.get('speaker_id')} target={_rd.get('target_id')} text={str(_rd.get('text', ''))[:50]}"
                            )
                    from app.domain.presentation import PerceptionContext
                    from app.services.integration.legacy_dialogue_adapter import LegacyDialogueAdapter

                    _npc_pos = _scene.get("npc_positions", {})
                    _p_pos_data = _npc_pos.get("player", {}).get("local_position", {})
                    _sp_positions = {
                        nid: (d.get("local_position", {}).get("x", 0.0), d.get("local_position", {}).get("y", 0.0))
                        for nid, d in _npc_pos.items()
                        if nid != "player"
                    }
                    _ctx = PerceptionContext(
                        player_position=(_p_pos_data.get("x", 0.0), _p_pos_data.get("y", 0.0)),
                        speaker_positions=_sp_positions,
                    )
                    _narratives = self._narrative_projector.project(_recent_d, _ctx)
                    _ws["perceived_narratives"] = [asdict(n) for n in _narratives]
                    _ws["recent_dialogues"] = [asdict(d) for d in LegacyDialogueAdapter.to_legacy_dto(_narratives)]
                except Exception as e:
                    logger.warning(f"[IDLE_TICK_WS] Failed to get recent dialogues: {e}")

                # S128 FIX: Инъекция dialog_journal (SSOT из AvatarService) для синхронизации UI в idle_tick
                # Фаза 2 PresentationProjection: проекция поверх SSOT AvatarService
                # (второго хранилища нет — чистая функция, ADR-O-404)
                from app.services.integration.journal_presentation import project_journal

                _ws["dialog_journal"] = project_journal(self.avatar_service.get_journal(campaign_id))

            # S83.1: UNLOCK — единственная точка persist для idle_tick.
            # commit_tick_result() уже обновил _tick_scene результатом тика.
            # unlock_tick сохраняет его на диск.
        except Exception:
            # R4/GATE-9A D2: mark tick as aborted; unlock_tick in finally
            # will skip atomic_commit_all — persistence stays in pre-tick.
            self.scene_manager.mark_tick_aborted(campaign_id)
            raise
        finally:
            # S83.1: UNLOCK — единственная точка persist для idle_tick.
            # commit_tick_result() уже обновил _tick_scene результатом тика.
            # unlock_tick сохраняет его на диск (если тик НЕ помечен aborted).
            self.scene_manager.unlock_tick(campaign_id)
            if _reg_token is not None:
                self._release_active_spatial_context(campaign_id, _reg_token)
        self.scene_manager.unlock_tick(campaign_id)

        # ADR-O-420 (LC-IMPL-1): наблюдаемая проекция захваченных idle-событий.
        # Read-only (§15.4-8): EventDTO уже произошедшего → {cause,target,value};
        # носитель позиций — авторитетная пост-тиковая сцена (_auth_scene,
        # прецедент harness:237), запасной — входная сцена тика. Отказ
        # наблюдателя = деградация канала, не тика (§11.2).
        _idle_events: list = []
        if _idle_tap is not None and _idle_tap.captured:
            _idle_events = [_p.to_front() for _p in project_idle_events(_idle_tap.captured, _auth_scene or _scene)]

        return {
            "status": result.status,
            "changes": result.changes_count,
            "npc_positions": _npc_pos_dict,  # DEPRECATED: читать из world_snapshot
            # FE-DELTAS долг закрыт S328 (Rule 11, Устав §6.3/§10.3-18): сырые
            # StateDeltas (stress/trust/fear — ментальные поля NPC) не покидают
            # ядро — бессрочно. Возрождение канона состоялось (ADR-O-420,
            # каталог LC 2026-10-05): 'events' = честная наблюдаемая проекция
            # {cause,target,value} уже произошедшего, строго read-only, сборка
            # за флагом IDLE_EVENTS_PROJECTION_ENABLED (OFF = [], замок
            # test_fe_events_channel_no_deltas).
            "events": _idle_events,
            "world_snapshot": _ws,
            # ADR-075: Idle-тики не содержат Волевых конфликтов (нет действия игрока).
            "will_conflict_data": None,
            # C3-A2: NPC_ADDRESSES_PLAYER delivery queue (C3-A1 subscriber drain)
            "npc_addressing": _lg_la(result, "npc_addressing", []) if hasattr(result, "npc_addressing") else [],
        }

    def _apply_speaker_binding(
        self,
        state: Any,
        dm_text: str,
        partner_id: str,
        campaign_id: str,
        location: str,
        reactions: list[str] | None = None,
    ) -> Any:
        """Шаг «Верный рассказчик» (C2 2026-12-26; C2.2 2026-12-27): ЕДИНАЯ
        точка привязки говорящего для ВСЕХ путей публикации dm-ответа
        (run_turn/REST, stream_turn/SSE+Direct). Вторая реализация запрещена
        контрактом C2.2 (Этап A): правки семантики — только здесь.

        Контракт C2 без изменений: адресат = говорящий; чужой NPC не
        подменяет его ни репликой, ни повествованием; чужие реакции —
        отдельный канал; молчание адресата — структурное отсутствие ответа
        («…» + статус SILENCE), никакой выдуманной реплики; повествование
        при НЕзаданном адресате легитимно (урок r4).

        Возвращает SpeakerBindingOutcome (text/status/reason) — машиночитаемый
        исход для persist/журнала/снапшота/флага partner_silent. Входы не
        мутируются; fail-open (гейт не роняет ответ). K19-6-чистки и Л1-гигиена
        применяются здесь же — до binding (единый порядок для всех путей).
        """
        from app.services.verbalization.speaker_binding import enforce_speaker_binding
        from app.services.verbalization.utterance_hygiene import sanitize_utterance

        # Вселенная имён: DMFrame (канонические имена, доказанно ловит
        # захваты) + npc_positions сцены (§21.1).
        _frame_names: dict = {}
        _npc_res = _lg_la(state, "npc_result", None)
        _frame_obj = _npc_res.get("dm_frame") if isinstance(_npc_res, dict) else None  # noqa: ENIGMA001  # None = валидное отсутствие данных, не failure
        if _frame_obj is not None:
            for _fnpc in list(_lg_la(_frame_obj, "focus_npcs", []) or []) + list(
                _lg_la(_frame_obj, "background_npcs", []) or []
            ):
                _fnid = str(_lg_la(_fnpc, "npc_id", "") or "")
                _fnm = str(_lg_la(_fnpc, "name", "") or "")
                if _fnid and _fnm and _fnm != _fnid:
                    _frame_names[_fnid] = _fnm
        _scene_now = self.get_scene_state(campaign_id, location) or {}

        # K19-6 (ЗЕРКАЛО): модель-рассказчик копировала действие игрока
        # дословно («Дав12: *смотрит на Стражника Борко...*», бой 15:1x тик
        # 398) — валидатор её пропускает легально (addressee передан,
        # звёздная чистка обойдена). Игроку не нужно эхо собственных жестов:
        # режем «Имя: *жест*» в начале и звёздочные ремарки; после чистки
        # пусто — не пишем ничего.
        # lowercase-латынь с подчёркиваниями, русская проза так не начинается.
        # Режем безусловно; окно звёзд — 200.
        _dm_clean_src = str(dm_text or "")
        if _dm_clean_src:
            import re as _dm_re

            _dm_t = _dm_re.sub(
                r"^\s*[-—–]?\s*[A-Za-zА-Яа-яЁё0-9_ ]{1,32}:\s*\*[^*\n]{0,120}\*\s*",
                "",
                _dm_clean_src,
            )
            _dm_t = _dm_re.sub(r"^\s*[-—–]?\s*[a-z0-9_]{3,}:\s*", "", _dm_t)
            _dm_t = _dm_re.sub(r"\*[^*\n]{0,200}\*", " ", _dm_t)
            _dm_t = _dm_re.sub(r"\s{2,}", " ", _dm_t).strip()
            _dm_clean_src = _dm_t

        # Л1 (Б-4): нарратив без рамки протокола; пусто — канонический fallback.
        _dm_clean = sanitize_utterance(_dm_clean_src) or "Ничего не произошло."
        return enforce_speaker_binding(
            dm_text=_dm_clean,
            reactions=[str(x) for x in (reactions or [])],
            partner_id=str(partner_id or ""),
            frame_names=_frame_names,
            scene_positions=(_scene_now.get("npc_positions", {}) or {}),
        )

    async def run_turn(self, req: ChatTurnRequest) -> ChatTurnResponse:
        logger.warning("[DIAG-ENTRY] run_turn called — action=%s", req.actions[0].action if req.actions else "?")
        logger.debug(f"[ARCHAE_PLAYER_ENTRY] req={req}")
        """Блокирующий путь (REST). DM-нарратив собирается целиком."""
        self.assert_requirements()
        _is_session_start_rest = req.campaign_id not in self._session_started_campaigns
        if _is_session_start_rest:
            self._session_started_campaigns.add(req.campaign_id)
        try:
            # ADR-O-407: помечаем ход как in-flight — idle_tick в окне
            # dispatch → resolve не будет вызывать execute(). Clear в finally
            # (покрывает success/FAILED/timeout-abort — ADR-O-364 переиспользуется).
            self._player_turn_in_flight.add(req.campaign_id)
            state = await self._turn_pipeline.execute(
                req.actions,
                req.campaign_id,
                req.world_id,
                req.location,
                is_session_start=_is_session_start_rest,
                player_position=req.player_position,
                dialogue_partner=req.dialogue_partner,
            )

            # Death Guard: если pipeline вернул ранний ChatTurnResponse (игрок мёртв)
            from app.models.schemas import ChatTurnResponse as _CTR

            if isinstance(state, _CTR):
                return state

            # G1 Intent Projection: observation-only снимок понимания. Объект
            # frozen и создан ДО WillpowerGate — чтение здесь = снимок «до».
            from app.services.game_loop.phase_1_input import build_intent_projection

            _intent_projection = (
                build_intent_projection(state.shared_context.intent_resolution)  # noqa: ENIGMA001
                if state.shared_context
                else None
            )

            # ADR-TZ08-8: Explicit snapshot step для PerceptionProjector
            # S122 FIX: Берём свежий all_npcs_raw из результата тика, а не из старого кэша.
            if state.shared_context:
                state.shared_context.all_npcs_raw = self._resolve_npcs_snapshot(req.campaign_id)
                # BUG-DLG-003 FIX: Проброс снимка NPC для DM-агента (Block 4.7: Контекст NPC).
                # Без этого DM LLM не получает описания NPC и генерит пустой нарратив.
                state.shared_context.all_npcs_raw_snapshot = state.shared_context.all_npcs_raw

            if state.shared_context and state.shared_context.scene_state:
                _perception = self._project_perception(
                    req.campaign_id,
                    state.shared_context.scene_state,
                    state.shared_context.all_npcs_raw,
                )
                if _perception:
                    state.shared_context.player_perception = _perception

            # Sprint P9: Проброс observed_facts в shared_context для DM-агента
            if hasattr(state, "observed_facts") and state.shared_context:
                state.shared_context.observed_facts = state.observed_facts

            # Sprint P9: Проброс observed_facts в DM-агент через world_result
            _dm_world_result = {
                "world_events": state.world_tick_meta.get("events", []),
                "observed_facts": getattr(state, "observed_facts", []),  # noqa: ENIGMA002
            }

            dm_result = await run_agent_safe(
                "dm",
                self.dm_agent,
                (
                    req.location,
                    req.actions,
                    state.rules_result,
                    state.npc_result,
                    _dm_world_result,
                    False,
                    state.shared_context,
                ),
                {},
            )
            # ADR-113: LLM Failure — честная ошибка + попытка рестарта
            if isinstance(dm_result, dict) and dm_result.get("error"):
                _err_msg = dm_result.get("human_msg", "LLM сервер недоступен")
                logger.error(f"[DM_RESULT] LLM FAILED: {_err_msg}")

                def _dm_unavailable_response() -> ChatTurnResponse:
                    """LLM недоступен: честная ошибка игроку + последний известный снапшот.
                    Контракт ChatTurnResponse (обязательные поля) соблюдён.
                    UX-FB (Тай): llm_degraded=True — фронт поднимает модалку-предложение
                    рестарта (D61); техдетали (_err_msg) — только в dialogue_log, не игроку.
                    Путь короткий (return до основного хука) — логируем здесь."""
                    try:
                        from app.services.game_loop.dialogue_log import log_turn

                        _uir = getattr(state.shared_context, "intent_resolution", None)  # noqa: ENIGMA002
                        _ui_intent = getattr(_uir, "original_intent", None)  # noqa: ENIGMA002
                        _uip = getattr(_ui_intent, "parameters", None)  # noqa: ENIGMA002
                        log_turn(
                            campaign_id=req.campaign_id,
                            location=req.location,
                            player_text=(req.actions[0].action if req.actions else ""),
                            dm_response="[СИСТЕМА] Движок не ответил — мир ждёт.",
                            npc_reactions=[],
                            understanding={
                                "semantic_action": getattr(_uip, "semantic_action", None),  # noqa: ENIGMA002
                                "target_id": getattr(_ui_intent, "target", None),  # noqa: ENIGMA002
                                "intent_readiness": getattr(_uip, "intent_readiness", None),  # noqa: ENIGMA002
                                "acts": [a.get("type") for a in (getattr(_uip, "semantic_acts", None) or [])],  # noqa: ENIGMA002
                                "llm_degraded": True,
                                "llm_degraded_reason": str(_err_msg)[:200],
                            },
                        )
                    except Exception as _dlg_log_err:  # noqa: ENIGMA002
                        logger.warning(f"[DIALOGUE_LOG] hook failed: {_dlg_log_err}")

                    from dataclasses import asdict

                    _snapshot = _lg_la(state.shared_context, "world_snapshot", None)
                    _snapshot_dict = asdict(_snapshot) if _snapshot is not None else {}

                    return ChatTurnResponse(
                        dm_response="[СИСТЕМА] Движок не ответил — мир ждёт.",
                        npc_reactions=[],
                        world_changes=[],
                        journal_entry_id="",
                        traces=[],
                        world_snapshot=_snapshot_dict,
                        will_conflict_data=None,
                        player_intent_projection=_intent_projection,
                        llm_degraded=True,
                    )

                # Recovery: пробуем перезапустить llama-server и повторить запрос
                try:
                    from app.services.llm.server_lifecycle import restart_llama_server as _restart_llama_server

                    if _restart_llama_server():
                        logger.info("[DM_RESULT] LLM рестартнул — повторяем запрос")
                        # DEGOD-fix: _run_dm никогда не существовал (мёртвый остаток
                        # до-рефакторингного API). Retry повторяет основной вызов
                        # run_agent_safe с теми же аргументами (дублирование кортежа —
                        # Tech Debt Note: синхронизировать при правке DM-вызова выше).
                        dm_result = await run_agent_safe(
                            "dm",
                            self.dm_agent,
                            (
                                req.location,
                                req.actions,
                                state.rules_result,
                                state.npc_result,
                                _dm_world_result,
                                False,
                                state.shared_context,
                            ),
                            {},
                        )
                        if not (isinstance(dm_result, dict) and dm_result.get("error")):
                            # Рестарт помог — продолжаем нормальный путь
                            pass
                        else:
                            return _dm_unavailable_response()
                    else:
                        return _dm_unavailable_response()
                except ImportError as e:
                    logger.warning(f"LLM ImportError: {e}")
                    return _dm_unavailable_response()
            logger.debug(f"[DM_RESULT] type={type(dm_result).__name__}")

            _ir_for_reply = getattr(state.shared_context, "intent_resolution", None)  # noqa: ENIGMA002
            _intent_for_reply = getattr(_ir_for_reply, "original_intent", None)  # noqa: ENIGMA002
            _params_for_reply = getattr(_intent_for_reply, "parameters", None)  # noqa: ENIGMA002
            _reply_semantic_action = _lg_la(_params_for_reply, "semantic_action", None)
            _reply_semantic_action = getattr(_reply_semantic_action, "value", _reply_semantic_action)
            _direct_reply_target_id = None
            if _intent_for_reply and str(_reply_semantic_action).upper() == "DIALOGUE" and _intent_for_reply.target:
                _direct_reply_target_id = _intent_for_reply.target
            _npc_roster_for_reply = getattr(  # noqa: ENIGMA002
                state.shared_context, "all_npcs_raw_snapshot", None
            )
            _direct_reply_target_name = None

            # RCE: Reality Commit Extractor — извлекаем npc_reactions из DM-нарратива
            # Инвариант: ни один LLM-выход не считается состоянием мира, пока не прошёл RCE-коммит
            # UX-FB (Тай): фоллбэк деградации — НЕ реплика NPC: RCE-атрибуция и
            # STM-запись запрещены (сбой ≠ речь; имя адресата не утекает в префикс,
            # мир не «запоминает» фоллбэк как сказанное NPC)
            _dm_degraded = bool(isinstance(dm_result, dict) and dm_result.get("llm_degraded"))
            if isinstance(dm_result, dict) and dm_result.get("dm_response") and not _dm_degraded:
                from app.services.memory.rce import extract_speech_events

                _anr_rce = getattr(state.shared_context, "all_npcs_raw_snapshot", None)  # noqa: ENIGMA002
                # Fallback: загружаем NPC из рантайма, если snapshot пуст
                if not _anr_rce:
                    try:
                        _anr_rce = self._load_npcs_with_runtime(req.campaign_id)
                    except Exception:
                        _anr_rce = []
                _npc_roster_for_reply = _anr_rce
                if _direct_reply_target_id:
                    _npc_iter = (
                        _anr_rce
                        if isinstance(_anr_rce, list)
                        else list(_anr_rce.values())
                        if isinstance(_anr_rce, dict)
                        else []
                    )
                    for _npc in _npc_iter:
                        if not isinstance(_npc, dict):
                            continue
                        _npc_id = _npc.get("npc_id", _npc.get("id", ""))
                        if _npc_id == _direct_reply_target_id:
                            _direct_reply_target_name = _npc.get("name")
                            break
                _target_id = _direct_reply_target_id or getattr(  # noqa: ENIGMA002
                    state.shared_context, "player_target_id", None
                )
                _player_name = req.actions[0].player_name if req.actions else None  # noqa: ENIGMA001
                _rce_reactions = extract_speech_events(
                    dm_text=dm_result.get("dm_response", ""),
                    target_npc_id=_target_id,
                    all_npcs_raw=_anr_rce,
                    player_name=_player_name,
                )

                if _direct_reply_target_id:
                    _rce_reactions = _filter_direct_reply_rce_reactions(
                        _rce_reactions,
                        _direct_reply_target_id,
                        _direct_reply_target_name,
                    )

                if _rce_reactions:
                    # Инжектим извлечённые реакции обратно в dm_result для downstream
                    dm_result["npc_reactions"] = _rce_reactions
                    # Записываем в STM — теперь мир помнит, что NPC говорил
                    try:
                        from app.services.memory.working_memory_tick import (
                            write_npc_reactions_to_memory,
                        )

                        write_npc_reactions_to_memory(
                            self.memory_manager,
                            _rce_reactions,
                            _anr_rce if isinstance(_anr_rce, (dict, list)) else {},
                            req.campaign_id,
                        )
                    except Exception as _rce_err:
                        logger.warning(f"[RCE] STM write failed: {_rce_err}")

            if _direct_reply_target_id and isinstance(dm_result, dict):
                _existing_reactions = dm_result.get("npc_reactions", [])
                if isinstance(_existing_reactions, list):
                    dm_result["npc_reactions"] = _filter_direct_reply_rce_reactions(
                        _existing_reactions,
                        _direct_reply_target_id,
                        _direct_reply_target_name,
                    )

            # R2.1: NarrativeExtractor R2.2.8 — синхронный путь (REST)
            try:
                from app.services.scene.narrative_extractor import get_extractor

                dm_text = dm_result.get("dm_response", "")
                scene_state = state.shared_context.scene_state or {}
                if dm_text and scene_state:
                    current_tick = int(scene_state.get("tick", 0))  # ADR-O-449
                    extraction = get_extractor().extract(dm_text, scene_state, current_tick)
                    if extraction.new_objects or extraction.new_events or extraction.updated_states:
                        self.scene_manager.apply_narrative_extractions(req.campaign_id, scene_state, extraction)
                        if current_tick % 50 == 0:
                            self.scene_manager.prune_dynamic_objects(req.campaign_id, scene_state, current_tick)
            except Exception as e:
                logger.warning(f"[R2.1] NarrativeExtractor REST error: {e}")

            # N-02 FIX: time.monotonic() для корректного elapsed_ms во время replay.
            elapsed_ms = int(time.monotonic() * 1000 - state.start_ms)
            traces = self._build_traces(state, dm_result, elapsed_ms)

            # NEW-8 FIX: Устанавливаем player_recognition ДО commit_tick_result,
            # чтобы deepcopy внутри commit_tick_result захватил confidence=1.0.
            _target_id = getattr(state.shared_context, "player_target_id", None) if state.shared_context else None  # noqa: ENIGMA001, ENIGMA002
            # M17 (вердикт Мастера): имя раскрывается ТОЛЬКО фактическим
            # вербальным обращением. Целеполагание (клик «подойти к X», движение)
            # ставит player_target_id, но имя не подтверждает.
            _verbal = getattr(state.shared_context, "action_type", "") in (  # noqa: ENIGMA002
                "dialogue",
                "blackmail",
                "bribe",
                "accuse",
                # NPC_SPEECH_SILENCE_ROOT_CAUSE D-VERBAL FIX: "player_interacts"
                # — default-fallback DM-classifier для непонятных входов, включая
                # приветствия. Прежний list не включал его → _verbal=False для
                # "Привет!" → M17 не persistит → NPC молчит. Включаем как verbal:
                # player_interacts = игрок пишет текст для взаимодействия = verbal.
                "player_interacts",
            )
            # [DIAG-M17] незагейтленный print снят (M17 закрыт: player_interacts=verbal)
            if (
                _target_id
                and _verbal
                and hasattr(state, "shared_context")
                and state.shared_context
                and state.shared_context.scene_state
            ):
                _recog_map = state.shared_context.scene_state.setdefault("player_recognition", {})
                _recog_entry = _recog_map.setdefault(_target_id, {"confidence": 0.0})
                _recog_entry["confidence"] = 1.0
                # M17: явный статус — имя подтверждено прямым диалогом.
                # builder читает status: tentative → «Имя (?)» независимо от порога.
                _recog_entry["status"] = "confirmed"
                logger.info(f"[RECOG_MEMORY] Dialogue trigger (Pre-Commit): NPC {_target_id} confidence=1.0")

            # S128 FIX: Обязательный commit_tick_result после _run_pipeline.
            # Без этого unlock_tick сохраняет старый _tick_scene, затирая мутации ядра (player_recognition).
            if hasattr(state, "shared_context") and state.shared_context and state.shared_context.scene_state:
                self.scene_manager.commit_tick_result(req.campaign_id, state.shared_context.scene_state)

            # PROBE 9.7 FIX (Фаза A, итерация «Пункт 5»): ADR-O-313 — материализация
            # отложенных задач в REST-пути. Idle-путь разбирает pending_tasks после
            # commit (см. idle:1245); run_turn не разбирал никогда → NPC_SPOKE не
            # публиковался, речь NPC не становилась памятью («0 строк npc_spoke»),
            # canonical-очередь копилась (DLG_QUEUE OVERFLOW, Н-56). Зеркало
            # idle-прецедента: авторитетная сцена = _tick_scenes[location_id]
            # (deepcopy от commit_tick_result), чтобы мутации task_scheduler и
            # подписчиков EventBus попали в финальный unlock_tick, а не потерялись
            # в устаревшей ссылке shared_context.scene_state.
            # WOUNDS-TZ FIX: _auth_scene объявляется ДО ветки — иначе при пустом
            # shared_context ниже был NameError, а при непустом — передача None.
            _auth_scene: dict | None = None
            _player_reply_entries: list[dict] = []
            # [J-ORDER FIX] ADR-JOURNAL: реплика игрока пишется ДО выполнения
            # тика — слова игрока существуют до ответа мира. Прежняя точка
            # (после unlock_tick) давала в SSOT порядок direct→self: ответ NPC
            # оказывался в журнале раньше вопроса в том же тике.
            for _a in req.actions:
                if _a.action:
                    self.avatar_service.append_journal(
                        campaign_id=req.campaign_id,
                        speaker=_a.player_name,
                        text=_a.action,
                        channel="self",
                        tick=int((state.shared_context.current_tick if state.shared_context else 0) or 0),
                    )
            if state.shared_context and state.shared_context.scene_state:
                _turn_scene = state.shared_context.scene_state
                if self.scene_manager:
                    _loc_key = _turn_scene.get("location_id", "default")
                    _auth_scene = self.scene_manager._tick_scenes.get(_loc_key)  # noqa: ENIGMA001
                if _auth_scene is None:
                    _auth_scene = _turn_scene
                # Fast-path (warn/spread_rumor/steal) публикует NPC_SPOKE синхронно —
                # реплики видны в recent_dialogues этого же хода; LLM-задачи уходят
                # на executor-пул, REST не блокируется (ADR-O-343/O-364).
                if _auth_scene.get("pending_tasks"):
                    # RE-D2 FIX (Variant Б): player_reply через async pool + wrap_future,
                    # затем autonomous drain через sync execute_pending.
                    _rt_pending = _auth_scene.get("pending_tasks", [])
                    logger.warning("[DIAG-RUNTURN] pending_tasks=%d scene_id=%d", len(_rt_pending), id(_auth_scene))
                    for _i, _td in enumerate(_rt_pending):
                        _intent = _td.get("payload", {}).get("intent_type", "?")
                        logger.warning(
                            "  [DIAG-RUNTURN] task[%d] kind=%s intent=%s owner=%s",
                            _i,
                            _td.get("kind"),
                            _intent,
                            _td.get("owner_id", "?"),
                        )
                    _player_reply_entries = await self._get_task_scheduler().execute_player_replies_async(
                        _auth_scene, req.campaign_id
                    )
                    logger.warning("[DIAG-RUNTURN] player_replies=%d", len(_player_reply_entries))
                    self._get_task_scheduler().execute_pending(_auth_scene, req.campaign_id)
                    # Drain пишет name_gate/player_recognition в авторитетную
                    # сцену (_tick_scenes), а снапшот ответа собирается из
                    # shared_context.scene_state — без синхронизации снапшот
                    # видел лицо без имени и срывался в настоящее имя мира
                    # (утечка «имя над головой»). Возвращаем оба ключа в копию.
                    try:
                        if (
                            _auth_scene is not None
                            and state.shared_context is not None
                            and state.shared_context.scene_state is not None
                        ):
                            _rm_ng = _auth_scene.get("name_gate")
                            if _rm_ng is not None:
                                state.shared_context.scene_state["name_gate"] = dict(_rm_ng)
                            _rm_rg = _auth_scene.get("player_recognition")
                            if _rm_rg is not None:
                                state.shared_context.scene_state["player_recognition"] = dict(_rm_rg)
                    except Exception as _rm_sync_e:
                        logger.warning("[RM-SYNC] name_gate/player_recognition sync failed: %s", _rm_sync_e)
                # NPC_SPEECH_SILENCE ROOT FIX: _direct_reply_target_id может быть None
                # (intent projection не содержит target). Прежний код пропускал все
                # entries в _append_direct_reply_reactions (speaker_id != None → skip).
                # Fallback: берём target_id из первой player_reply entry (speaker_id).
                _reply_target_id = _direct_reply_target_id
                if not _reply_target_id and _player_reply_entries:
                    _reply_target_id = str(_player_reply_entries[0].get("speaker_id") or "")
                    logger.warning("[DIAG-REPLY] target_id fallback from entry: %s", _reply_target_id)
                _append_direct_reply_reactions(
                    dm_result,
                    _player_reply_entries,
                    _reply_target_id,
                    _direct_reply_target_name,
                    _npc_roster_for_reply,
                )
                # NPC speech → journal (единое ответственное лицо для journal).
                # Прежний код логировал только player action (channel="self") и DM
                # narrative (channel="narrative"), но НЕ NPC speech из player_reply.
                # Журнал строится из avatar_service.get_journal() → dialog_journal
                # в world_snapshot → frontend journal window. Без этой правки
                # NPC speech появлялся в bubbles, но не в журнале.
                _reply_roster_names = {}
                if isinstance(_npc_roster_for_reply, list):
                    _reply_roster_names = {
                        str(_n.get("npc_id", _n.get("id", ""))): str(_n.get("name") or "")
                        for _n in _npc_roster_for_reply
                        if isinstance(_n, dict)
                    }
                elif isinstance(_npc_roster_for_reply, dict):
                    _reply_roster_names = {
                        str(_k): str(_v.get("name") or "")
                        for _k, _v in _npc_roster_for_reply.items()
                        if isinstance(_v, dict)
                    }
                for _entry in _player_reply_entries:
                    _spk_id = str(_entry.get("speaker_id") or "")
                    _txt = str(_entry.get("text") or "").strip()
                    if _spk_id and _txt:
                        _npc_name = _reply_roster_names.get(_spk_id) or _direct_reply_target_name or _spk_id
                        # Прямое обращение подтверждает ЛИЦО (M17 drain ->
                        # player_recognition), но НЕ имя (вердикт Мастера).
                        # Имя в книгу игрока — только SELF_INTRO (subscriber),
                        # доска (routes link-эндпоинт) или услышанное (heard).
                        # JOURNAL-SSOT (DEF-1): append_journal отсюда удалён — единственный
                        # писатель NPC-реплик в журнал — npc_dialogue_subscriber (NPC_SPOKE,
                        # event_id-провенанс, channel direct/overheard по слушателю).
                        # Дублирование direct-записей устранено; note_name_linked удалён (RM-LINK).
                # S203.4 (ADR-O-365, D-2): безусловный дренаж outbox до unlock (F24),
                # терминалы прошлого цикла применяются даже при пустой очереди.
                self._get_task_scheduler().drain_commitment_outbox(_auth_scene)
            # M17 этап 2: tentative-распознавания адресатов подслушанных обращений
            if getattr(self, "_npc_dialogue_subscriber", None) and _auth_scene is not None:  # noqa: ENIGMA002
                self._npc_dialogue_subscriber.drain_pending_recognition(_auth_scene)

            # BUG-FB-030 FIX: Используем world_snapshot, собранный ядром в Phase 9, вместо Force Merge
            _ws_dict = None
            _npc_pos_dict = None
            if state.shared_context and state.shared_context.world_snapshot:
                from dataclasses import asdict

                _ws_dict = asdict(state.shared_context.world_snapshot)
                _npc_pos_dict = _ws_dict.get("npc_positions", {})
                # ADR-O-313: Внедряем кэш реплик для Speech Bubbles (UI)
                try:
                    _scene = state.shared_context.scene_state or {}
                    _recent_d = self._get_task_scheduler().get_recent_dialogues(_scene.get("game_time_seconds", 0.0))
                    logger.warning(
                        f"[DIAG-REBUILD] recent_dialogues={len(_recent_d) if _recent_d else 0} scene_id={id(_scene)} auth_scene_set={_auth_scene is not None}"
                    )
                    if _recent_d:
                        for _i, _rd in enumerate(_recent_d[:3]):
                            logger.warning(
                                f"  [DIAG-REBUILD] dialogue[{_i}] speaker={_rd.get('speaker_id')} target={_rd.get('target_id')} text={str(_rd.get('text', ''))[:50]}"
                            )
                    from app.domain.presentation import PerceptionContext
                    from app.services.integration.legacy_dialogue_adapter import LegacyDialogueAdapter

                    _npc_pos = _scene.get("npc_positions", {})
                    _p_pos_data = _npc_pos.get("player", {}).get("local_position", {})
                    _sp_positions = {
                        nid: (d.get("local_position", {}).get("x", 0.0), d.get("local_position", {}).get("y", 0.0))
                        for nid, d in _npc_pos.items()
                        if nid != "player"
                    }
                    _ctx = PerceptionContext(
                        player_position=(_p_pos_data.get("x", 0.0), _p_pos_data.get("y", 0.0)),
                        speaker_positions=_sp_positions,
                    )
                    _narratives = self._narrative_projector.project(_recent_d, _ctx)
                    _ws_dict["perceived_narratives"] = [asdict(n) for n in _narratives]
                    _ws_dict["recent_dialogues"] = [asdict(d) for d in LegacyDialogueAdapter.to_legacy_dto(_narratives)]
                except Exception as e:
                    logger.warning(f"[IDLE_TICK_WS] Failed to get recent dialogues: {e}")
                # Фаза 2 PresentationProjection: проекция поверх SSOT (ADR-O-404)
                from app.services.integration.journal_presentation import project_journal

                _ws_dict["dialog_journal"] = project_journal(self.avatar_service.get_journal(req.campaign_id))

            # ADR-SCENE-LOCK: Разблокируем тик — финальный персист кэша.
        except Exception:
            # R4/GATE-9A D2: mark tick as aborted; unlock_tick in finally
            # will skip atomic_commit_all — persistence stays in pre-tick.
            self.scene_manager.mark_tick_aborted(req.campaign_id)
            raise
        finally:
            # ADR-O-407: clear time-gate — covers success/FAILED/timeout-abort
            # (ADR-O-364 reuse; вечный фриз невозможен). discard — идемпотентен
            # (safe при отсутствии в сете).
            self._player_turn_in_flight.discard(req.campaign_id)
            # SPATIAL-UNIFICATION (B4): release активного SQ-контекста хода
            # (только при совпадении token; более новый контекст не стираем).
            _spatial_pub = self._spatial_pub_boxes.pop(req.campaign_id, None)  # noqa: ENIGMA001
            if _spatial_pub is not None:
                self._release_active_spatial_context(req.campaign_id, _spatial_pub.get("token"))
            # ADR-SCENE-LOCK: Разблокируем тик — финальный персист кэша
            # (если тик НЕ помечен aborted).
            self.scene_manager.unlock_tick(req.campaign_id)
        self.scene_manager.unlock_tick(req.campaign_id)

        # Шаг «Верный рассказчик» (C2/C2.2): ЕДИНАЯ точка привязки говорящего
        # (_apply_speaker_binding — общий метод для run_turn и stream_turn).
        # Привязка ДО публикации: инвариант «невалидная генерация не является
        # игровым событием» — захваченный чужим NPC dm_response не попадает
        # в DM_NARRATED, narrative-журнал и снапшот; чужие реакции остаются
        # в npc_reactions — свидетель реагирует в своём канале.
        from app.services.verbalization.speaker_binding import STATUS_SILENCE

        _bind = self._apply_speaker_binding(
            state=state,
            dm_text=str(dm_result.get("dm_response", "") or ""),
            partner_id=str(_lg_la(req, "dialogue_partner", "") or ""),
            campaign_id=req.campaign_id,
            location=req.location,
            reactions=[str(x) for x in (dm_result.get("npc_reactions") or [])],
        )
        _dm_response_bound = _bind.text
        # C2: структурное молчание адресата (перехват чужим NPC отклонён,
        # реальной реплики адресата нет) — машиночитаемый флаг для downstream
        # (прецедент no_valid_response C1), не скобка-шаблон и не выдуманные
        # слова молчащего.
        _partner_silent = _bind.status == STATUS_SILENCE

        # Один голос на персонажа (критика №3 аудита, вердикт Мастера):
        # строки прямой речи NPC, вписанные моделью в прозу, изымаются —
        # голос NPC только у исполнителя реплик, Рассказчик описывает мир.
        from app.services.verbalization.narrative_speech_filter import strip_npc_direct_speech

        _ss_turn = None
        if state.shared_context is not None:
            _ss_turn = state.shared_context.scene_state
        _dm_text, _stripped = strip_npc_direct_speech(_dm_response_bound, _scene_name_forms(_ss_turn))
        if _stripped:
            logger.info("[ONE-VOICE] из нарратива изъяты реплики NPC: %r", _stripped)
        if _dm_text and _dm_text != "Ничего не произошло.":
            # Event Identity (ADR-O-404) + Фаза 3: DM-проза адресуема.
            # DM_NARRATED — observation-only: "Игра предъявила игроку этот
            # narrative-текст", НЕ утверждение истинности содержимого
            # (BELIEF/TRUTH — только через существующие domain-механизмы).
            # Identity: финализация на входе шины; journal наследует id/tick
            # финализированной копии (_event_log[-1] детерминирован: чтение
            # сразу после publish в том же main-thread, nested-publish
            # завершён до возврата publish).
            from app.domain.events import EventDTO
            from app.services.events.event_types import EventType

            _dm_evt = EventDTO.create(
                event_type=EventType.DM_NARRATED.value,
                source="Рассказчик",
                payload={
                    "campaign_id": req.campaign_id,
                    "text": _dm_text,
                },
                visibility="private",
                persistence_level="session",
            )
            get_event_bus().publish(_dm_evt)
            _final = get_event_bus()._event_log[-1]
            self.avatar_service.append_journal(
                campaign_id=req.campaign_id,
                speaker="Рассказчик",
                text=_dm_text,
                channel="narrative",
                event_id=str(_final.id),
                tick=int(_final.timestamp),
            )

        # Инжект журнала в WorldSnapshot (если снапшот собран)
        if _ws_dict is not None:
            # B1.3-FIX: Передача campaign_id для получения журнала
            # Фаза 2 PresentationProjection: проекция поверх SSOT (ADR-O-404)
            from app.services.integration.journal_presentation import project_journal

            _ws_dict["dialog_journal"] = project_journal(self.avatar_service.get_journal(req.campaign_id))
            # G3-B: beliefs-канал — пересборка из ФИНАЛЬНОГО store на границе
            # run_turn (snapshot ядра строился до publication'ов тика)
            try:
                _epi_final = getattr(self._tick_orch, "_epistemic_store", None)  # noqa: ENIGMA002
                if _epi_final is not None:
                    _all = _epi_final.to_dict()
                    _ws_dict["player_beliefs"] = [r for r in _all if r.get("agent_id") == "player"]
                    _ws_dict["npc_beliefs_about_player"] = [r for r in _all if r.get("agent_id") != "player"]
            except Exception as _epi_err:
                logger.warning(f"[EPI_DIAG] beliefs re-projection failed: {_epi_err}")
            # (EPI_DIAG зонд снят — G3-B закрыт, beliefs-канал выше)

        _resp_facts = getattr(state, "observed_facts", [])  # noqa: ENIGMA002
        logger.debug(f"[DEBUG_RUN_TURN] state.observed_facts count={len(_resp_facts)}")
        # UX-DLG-LOG (Тай): внешний авто-журнал диалогов (вне папки игры):
        # игрок/DM/NPC + проекция понимания — диагностика адекватности ответов
        try:
            from app.services.game_loop.dialogue_log import log_turn

            _ir = getattr(state.shared_context, "intent_resolution", None)  # noqa: ENIGMA002
            _logged_intent = getattr(_ir, "original_intent", None)  # noqa: ENIGMA002
            _ip = getattr(_logged_intent, "parameters", None)  # noqa: ENIGMA002
            log_turn(
                campaign_id=req.campaign_id,
                location=req.location,
                player_text=(req.actions[0].action if req.actions else ""),
                dm_response=_dm_response_bound,
                npc_reactions=dm_result.get("npc_reactions", []),
                binding={"status": _bind.status, "reason": _bind.reason, "partner_silent": _partner_silent},
                understanding={
                    "semantic_action": getattr(_ip, "semantic_action", None),  # noqa: ENIGMA002
                    "target_id": getattr(_logged_intent, "target", None),  # noqa: ENIGMA002
                    "intent_readiness": getattr(_ip, "intent_readiness", None),  # noqa: ENIGMA002
                    "acts": [a.get("type") for a in (getattr(_ip, "semantic_acts", None) or [])],  # noqa: ENIGMA002
                    "llm_degraded": bool(dm_result.get("llm_degraded", False)),
                    "llm_degraded_reason": dm_result.get("llm_degraded_reason"),
                },
            )
        except Exception as _dlg_log_err:  # noqa: ENIGMA002
            logger.warning(f"[DIALOGUE_LOG] hook failed: {_dlg_log_err}")

        _combat_feedback = (
            dict(state.shared_context.combat_data)  # noqa: ENIGMA001  # None = валидное отсутствие данных, не failure
            if (state.shared_context and state.shared_context.combat_data)
            else None
        )
        if _combat_feedback:
            logger.info(f"[COMBAT_FB] {_combat_feedback}")
        _final_response = ChatTurnResponse(
            dm_response=_dm_response_bound,
            # C2: True = адресат диалога молчал (перехват чужого NPC
            # отклонён); dm_response = канон молчания, не чужая речь.
            partner_silent=_partner_silent,
            npc_reactions=dm_result.get("npc_reactions", []),
            world_changes=dm_result.get("world_changes", []),
            world_snapshot=_ws_dict,
            npc_positions=_npc_pos_dict,
            # ADR-075: Строгий проброс Эмбодимента.
            will_conflict_data=state.shared_context.will_conflict_data  # noqa: ENIGMA001
            if state.shared_context
            else None,
            # Шаг C (UX-FB): фидбек боя игроку — промах/вне досягаемости
            combat_feedback=_combat_feedback,
            # G1: проекция понимания интента (observation-only)
            player_intent_projection=_intent_projection,
            # Sprint P9: Проброс ObservedFactsBundle для UI и DM
            observed_facts=_resp_facts,
            llm_degraded=bool(dm_result.get("llm_degraded", False)),
            # D1 fix (GC-01): degraded path must NOT persist fallback as journal entry.
            # _dm_degraded is set above (@1668) from dm_result.get("llm_degraded").
            journal_entry_id=(
                ""
                if _dm_degraded
                else self.memory_manager.persist_dm_response(
                    req.campaign_id,
                    world_id=req.world_id,
                    location=req.location,
                    actions=[a.model_dump() for a in req.actions],
                    dm_text=_dm_response_bound,
                )
            ),
            traces=traces,
        )
        return _final_response

    async def stream_turn(
        self,
        campaign_id: str,
        player: str,
        action_text: str,
        location: str,
        campaign_state: Any = None,
        player_position: tuple[float, float] | None = None,
        dialogue_partner: str = "",
    ) -> AsyncIterator[dict]:
        world_id = "manual"
        if campaign_state:
            world_id = campaign_state.metadata.get("world_id", "manual")

        actions = [PlayerAction(player_name=player, action=action_text)]

        is_session_start = campaign_id not in self._session_started_campaigns
        logger.warning(
            f"[SESSION_CHECK] campaign={campaign_id} known={self._session_started_campaigns} is_new={is_session_start}"
        )
        if is_session_start:
            self._session_started_campaigns.add(campaign_id)

        # Немедленно отвечаем клиенту — ещё до pipeline
        yield {"type": "ping"}
        yield {"type": "status", "text": "Мастер думает..."}

        # Классификация — 0 мс, сразу отдаём тип действия
        action_type_str = self.dm_orchestrator.classify_action(action_text)
        yield {"type": "action_type", "value": action_type_str}

        # Теперь запускаем тяжёлый pipeline
        state = await self._turn_pipeline.execute(
            actions,
            campaign_id,
            world_id,
            location,
            campaign_state=campaign_state,
            is_session_start=is_session_start,
            player_position=player_position,
        )

        # DIAG-PIPELINE: pipeline отработал — что в state?
        _diag_sc = _lg_la(state, "shared_context", None)
        _diag_scene = _lg_la(_diag_sc, "scene_state", None) if _diag_sc else None  # noqa: ENIGMA001  # None = валидное отсутствие данных, не failure
        _diag_pending = _diag_scene.get("pending_tasks", []) if _diag_scene else []
        logger.warning(
            "[DIAG-PIPELINE] action_type=%s pending=%d scene=%s",
            getattr(_diag_sc, "action_type", "?"),
            len(_diag_pending),
            "yes" if _diag_scene else "NO",
        )
        if _diag_pending:
            for _i, _td in enumerate(_diag_pending[:5]):
                logger.warning(
                    "  [DIAG-PIPELINE] task[%d] kind=%s intent=%s owner=%s",
                    _i,
                    _td.get("kind"),
                    _td.get("payload", {}).get("intent_type", "?"),
                    _td.get("owner_id", "?"),
                )

        # Death Guard: если pipeline вернул ранний ChatTurnResponse (игрок мёртв)
        # Аналог проверки в run_turn (строка ~451), но для SSE-потока
        from app.models.schemas import ChatTurnResponse as _CTR_STREAM

        if isinstance(state, _CTR_STREAM):
            # Для SSE — отправляем DM-ответ как токен и завершаем с флагом смерти
            if state.dm_response:
                yield {"type": "token", "text": state.dm_response, "n": 1}
            yield {
                "type": "done",
                "death": True,
                "tokens": 1,
                "ms": 0,
                "tps": 0.0,
                "game_time_seconds": 0,
                "will_conflict_data": None,
                "world_snapshot": state.world_snapshot,
            }
            return

        # Модели — метаинфо
        async for event in yield_model_info(state):
            yield event

        # RE-D2 FIX (Variant Б): player_reply tasks через async pool + wrap_future.
        # stream_turn (frontend path) прежде НЕ вызывал execute_player_replies_async —
        # player_reply tasks создавались в pipeline, но не исполнялись через
        # DialogueExecutor → LLM → NPC_SPOKE. run_turn (SUPERBOX path) имел фикс,
        # но frontend использует stream_turn. Теперь оба пути одинаковы.
        _stream_player_replies: list[dict] = []
        if state.shared_context and state.shared_context.scene_state:
            # RE-D2 FIX (Variant Б) + _tick_scenes indirection fix:
            # Используем shared_context.scene_state НАПРЯМУЮ — pipeline пишет
            # pending_tasks именно сюда. Прежний код через _tick_scenes.get(loc)
            # мог вернуть другой объект scene_state → pending_tasks пустой →
            # execute_player_replies_async не вызывается → NPC молчит.
            _stream_auth_scene = state.shared_context.scene_state
            _stream_pending = _stream_auth_scene.get("pending_tasks", [])
            logger.warning(
                f"[DIAG-STREAM] pending_tasks={len(_stream_pending)} "
                f"scene_id={id(_stream_auth_scene)} action_type={getattr(state.shared_context, 'action_type', '?')}"
            )
            for _i, _td in enumerate(_stream_pending):
                _intent = _td.get("payload", {}).get("intent_type", "?")
                logger.warning(
                    f"  [DIAG-STREAM] task[{_i}] kind={_td.get('kind')} intent={_intent} owner={_td.get('owner_id', '?')}"
                )
            if _stream_pending:
                _stream_player_replies = await self._get_task_scheduler().execute_player_replies_async(
                    _stream_auth_scene, campaign_id
                )
                logger.warning(f"[DIAG-STREAM] player_replies={len(_stream_player_replies)}")
                self._get_task_scheduler().execute_pending(_stream_auth_scene, campaign_id)
            else:
                logger.warning("[DIAG-STREAM] SKIP execute_player_replies_async — pending_tasks empty")
            self._get_task_scheduler().drain_commitment_outbox(_stream_auth_scene)
        else:
            logger.warning(
                f"[DIAG-STREAM] NO shared_context or scene_state — shared={state.shared_context is not None}"
            )

        # NPC реакции — ДО токенов DM (включая player_reply entries из execute_player_replies_async)
        _npc_reactions = state.npc_result.get("npc_reactions", []) + state.npc_result.get("npc_actions", [])
        _npc_reactions.extend(_stream_player_replies)
        if _npc_reactions:
            yield {
                "type": "npc",
                "data": _npc_reactions,
                "model": state.npc_result.get("model"),
            }

        # DM — стриминг токенов
        yield {"type": "status", "text": "Мастер рассказывает..."}
        token_count = 0
        world_result: dict[str, Any] = {"world_events": []}
        dm_text_parts: list[str] = []  # R2.1: буфер для экстрактора

        try:
            async for token in self.dm_agent.stream_narrate(
                location=location,
                actions=actions,
                rules_result=state.rules_result,
                npc_result=state.npc_result,
                world_result=world_result,
                world_canon_exists=False,
                context=state.shared_context,
                is_session_start=is_session_start,
            ):
                token_count += 1
                dm_text_parts.append(token)  # R2.1
                yield {"type": "token", "text": token, "n": token_count}
        except Exception as e:
            yield {"type": "error", "text": str(e)}
            return

        # N-02 FIX: time.monotonic() для корректного elapsed_ms и TPS во время replay.
        elapsed_ms = int(time.monotonic() * 1000 - state.start_ms)
        tps = round(token_count / (elapsed_ms / 1000), 1) if elapsed_ms > 0 else 0

        # ── C2.2 (Этап C — контракт потока, без буферизации): токены выше —
        # ПРЕДВАРИТЕЛЬНЫЙ, недоверенный вывод DM-агента. Транспорт SSE не
        # позволяет отозвать уже показанное (документированное ограничение
        # текущего протокола). Непроверенный текст НЕ записывается в
        # кампейн-память, журнал и снапшот; окончательно принятым ответом
        # является только результат Binding ниже (done.dm_response) —
        # предварительный поток не выдаётся за принятый ответ.

        # Шаг «Верный рассказчик» (C2/C2.2, Этап A): ЕДИНАЯ точка привязки
        # говорящего — тот же _apply_speaker_binding, что и в run_turn
        # (вторая реализация запрещена). Адресат передаётся только если
        # определён вызывающей стороной (Этап B.2); без адресата — жанровое
        # повествование легитимно.
        from app.services.verbalization.speaker_binding import STATUS_SILENCE

        _bind = self._apply_speaker_binding(
            state=state,
            dm_text="".join(dm_text_parts),
            partner_id=str(dialogue_partner or ""),
            campaign_id=campaign_id,
            location=location,
            reactions=[str(x) for x in (state.npc_result.get("npc_reactions", []) or [])]
            + [str(x) for x in _stream_player_replies],
        )
        _dm_bound = _bind.text
        _partner_silent = _bind.status == STATUS_SILENCE

        # Один голос на персонажа (паритет с run_turn): прямая речь NPC
        # в прозе изымается до публикации и persistence.
        from app.services.verbalization.narrative_speech_filter import strip_npc_direct_speech

        _ss_stream = None
        if state.shared_context is not None:
            _ss_stream = state.shared_context.scene_state
        _dm_bound, _stripped_s = strip_npc_direct_speech(_dm_bound, _scene_name_forms(_ss_stream))
        if _stripped_s:
            logger.info("[ONE-VOICE] stream: из нарратива изъяты реплики NPC: %r", _stripped_s)
        if _dm_bound:
            # Журнал + кампейн-память — только проверенный текст (паритет с
            # run_turn: DM_NARRATED + append_journal + persist_dm_response).
            from app.domain.events import EventDTO
            from app.services.events.event_types import EventType

            if _dm_bound != "Ничего не произошло.":
                _dm_evt = EventDTO.create(
                    event_type=EventType.DM_NARRATED.value,
                    source="Рассказчик",
                    payload={"campaign_id": campaign_id, "text": _dm_bound},
                    visibility="private",
                    persistence_level="session",
                )
                get_event_bus().publish(_dm_evt)
                _final = get_event_bus()._event_log[-1]
                self.avatar_service.append_journal(
                    campaign_id=campaign_id,
                    speaker="Рассказчик",
                    text=_dm_bound,
                    channel="narrative",
                    event_id=str(_final.id),
                    tick=int(_final.timestamp),
                )
            # Сохраняем DM-ответ в Campaign Memory ДО yield done — SSE не
            # гарантирует выполнение после. Сырой текст не persists: только bound.
            self.memory_manager.persist_dm_response(
                campaign_id,
                world_id=world_id,
                location=location,
                actions=[a.model_dump() for a in actions],
                dm_text=_dm_bound,
            )
            # Лог вопроса + ответа для отладки
            _player_msg = next((a.action for a in actions if a.action), "")
            _preview_q = f"{_player_msg[:80]}..." if len(_player_msg) > 80 else _player_msg
            _preview_a = f"{_dm_bound[:120]}..." if len(_dm_bound) > 120 else _dm_bound
            logger.warning(f"[DM] {_preview_q}")
            logger.warning(f"[NPC] {_preview_a}")

        _ss_scene = state.shared_context.scene_state or {}
        yield {
            "type": "done",
            "tokens": token_count,
            "ms": elapsed_ms,
            "tps": tps,
            # S139 FIX: SSOT — время читается из scene_state, а не из shared_context (mirror)
            "game_time_seconds": _ss_scene.get("game_time_seconds", 0),
            # ADR-075: Проброс Эмбодимента через SSE. Фронтенд собирает GameActionResponse из этого словаря.
            "will_conflict_data": state.shared_context.will_conflict_data  # noqa: ENIGMA001
            if state.shared_context
            else None,
            # BUG-FB-001 FIX: Проброс world_snapshot в финальном done-событии (как в ветке смерти)
            "world_snapshot": state.world_snapshot,
            # C2.2 (Этап B.4): окончательно ПРИНЯТЫЙ ответ — результат Binding
            # (не предварительный токен-поток); структурный исход привязки.
            # Клиенты будущего SSE читают финал отсюда.
            "dm_response": _dm_bound,
            "partner_silent": _partner_silent,
            "binding": {"status": _bind.status, "reason": _bind.reason},
        }

        # R2.1: NarrativeExtractor R2.2.8
        try:
            from app.services.scene.narrative_extractor import get_extractor

            dm_full_text = "".join(dm_text_parts)
            scene_state = state.shared_context.scene_state or {}
            if dm_full_text and scene_state:
                current_tick = int(scene_state.get("tick", 0))  # ADR-O-449
                extraction = get_extractor().extract(dm_full_text, scene_state, current_tick)
                if extraction.new_objects or extraction.new_events or extraction.updated_states:
                    self.scene_manager.apply_narrative_extractions(campaign_id, scene_state, extraction)
                    # Фикс #6: prune каждые 50 тиков
                    if current_tick % 50 == 0:
                        self.scene_manager.prune_dynamic_objects(campaign_id, scene_state, current_tick)
                    logger.debug(
                        f"[R2.1] objects={len(extraction.new_objects)} "
                        f"events={len(extraction.new_events)} "
                        f"state_updates={len(extraction.updated_states)}"
                    )
        except Exception as e:
            logger.warning(f"[R2.1] NarrativeExtractor error: {e}")

    # ────────────────────────────────────────────────────────────────────────────

    def _get_task_scheduler(self) -> Any:
        """Ленивая инициализация TaskScheduler с инъекцией LLM-провайдера."""
        if not hasattr(self, "_task_scheduler"):
            from app.services.game_loop.task_scheduler import TaskScheduler

            # Инъекция ModelRouter и контекстного колбэка для Эпистемического Барьера
            _router = self.dm_agent.router
            _ctx = self._get_life_engine().get_npc_observed_state
            _et = self._svc.economy_tracker
            _cbs = getattr(self._tick_orch, "crystallized_belief_store", None)  # noqa: ENIGMA002
            if _cbs is None:
                logger.error("TickOrchestrator missing crystallized_belief_store. Check wiring.")
            _cp = getattr(self.mvp_controller, "confession_parser", None) if self.mvp_controller else None  # noqa: ENIGMA001, ENIGMA002
            if _cp is None and self.mvp_controller is not None:
                logger.error("MvpTavernController missing confession_parser. Check wiring.")
            _scheduler = TaskScheduler(
                router=_router,
                context_provider=_ctx,
                economy_tracker=_et,
                belief_store=_cbs,
                memory_manager=self.memory_manager,
                confession_parser=_cp,
                npc_states_provider=lambda cid: self._resolve_npcs_snapshot(cid),
            )
            self._task_scheduler = _scheduler
        return self._task_scheduler

    def _get_character_dict(self, campaign_id: str, player_name: str) -> dict:
        """DEGOD Phase3B: тело возвращено из campaign_mgmt (файл расформирован)."""
        try:
            characters = self.character_service.list_characters(campaign_id)
            for char in characters:
                if char.name == player_name:
                    return cast('dict[Any, Any]', char.model_dump())
        except Exception as e:
            logger.warning(f"[GAME_LOOP] Персонаж '{player_name}' не найден: {e}")
        return {}

    def _build_traces(self, state: _PipelineState, dm_result: dict, elapsed_ms: int) -> list:
        """DEGOD ITER5: делегат — тело в game_loop/pipeline_state.py."""
        return build_traces(state, dm_result, elapsed_ms)

    # ────────────────────────────────────────────────────────────────────────────────
    # УПРАВЛЕНИЕ КАМПАНИЕЙ + СИСТЕМНЫЕ ПРОВЕРКИ
    # ────────────────────────────────────────────────────────────────────────────────

    def assert_requirements(self) -> dict:
        """DEGOD Phase3B: тело возвращено из campaign_mgmt (файл расформирован)."""
        from app.core.config import settings

        report = self.system_requirements.check()
        if settings.enforce_system_requirements and not report.meets:
            raise RuntimeError(f"Недостаточно ресурсов: {report.details}")
        return {"meets": report.meets, **report.details}

    def load_campaign(self, campaign_id: str, world_id: str) -> CampaignLoadResponse:
        """Фасад CampaignLifecycle (DEGOD Phase3B)."""
        return self._campaign_lifecycle.load_campaign(campaign_id, world_id)

    def session_state(self, campaign_id: str) -> Any:
        """Возвращает состояние сессии для UI."""
        world_id = self._resolve_world_id(campaign_id)

        @dataclass
        class State:
            campaign_id: str
            world_id: str
            session_log: list
            dice_input_required: bool
            scene_state: dict
            metadata: dict

        state = State(
            campaign_id=campaign_id,
            world_id=world_id,
            session_log=[],
            dice_input_required=False,
            scene_state={},
            metadata={},
        )

        # S85: Получаем scene_state из SceneStateManager (SSOT), а не из JSON.
        # M16-RESUME FIX: location_id="" уводил в load_scene() — «первая
        # фронтенд получал случайную локацию, resume телепортировал игрока.
        # Резолвим авторитетную локацию: metadata.current_location (пишется
        # факт-писателем action-пути). Пустая metadata → легаси-поведение.
        _resume_loc = ""
        _cs_resume = None
        try:
            from app.services.campaign_state_service import get_campaign_state_service

            _cs_resume = get_campaign_state_service().get_campaign_state(campaign_id)
            if _cs_resume is not None:
                _resume_loc = _cs_resume.metadata.get("current_location", "") or ""
                # DIAG: Логируем, что нашли в metadata
                _dbg_wx = _cs_resume.metadata.get("player_world_x")
                _dbg_wy = _cs_resume.metadata.get("player_world_y")
                logger.info(
                    f"[SESSION_STATE] campaign metadata: location={_resume_loc!r}, world_x={_dbg_wx}, world_y={_dbg_wy}"
                )
        except Exception as _e:
            logger.warning(f"[SESSION_STATE] current_location lookup failed: {_e}")

        # M16-RESUME FIX: Если _resume_loc пустой, используем find_starting_location.
        # Без этого get_scene_state(..., location_id="") вызывает load_scene() БЕЗ фильтра,
        # что возвращает ПЕРВУЮ ПОПАВШУЮСЯ сцену из SQLite → телепорт игрока.
        if not _resume_loc:
            _resume_loc = self.scene_manager.find_starting_location(campaign_id)
            logger.info(f"[SESSION_STATE] _resume_loc was empty, using starting location: {_resume_loc!r}")

        scene = self.scene_manager.get_scene_state(campaign_id, location_id=_resume_loc)
        state.scene_state = scene if scene else {}
        # M16-RESUME: отдаём текущую локацию в metadata (была заглушка).
        # Мёртвые строки после return (layers) удалены — никогда не исполнялись.
        state.metadata = {"current_location": _resume_loc} if _resume_loc else {}

        # S85-FIX: Копируем player_world_x/y из кампании для Spatial Oracle в idle-тике.
        # Без этого оракул получает None и не может определить локацию игрока при resume.
        if _cs_resume is not None:
            _saved_wx = _cs_resume.metadata.get("player_world_x")
            _saved_wy = _cs_resume.metadata.get("player_world_y")
            if _saved_wx is not None and _saved_wy is not None:
                state.metadata["player_world_x"] = _saved_wx
                state.metadata["player_world_y"] = _saved_wy

        return state

    def _resolve_world_id(self, campaign_id: str) -> str:
        """Фасад CampaignLifecycle (DEGOD Phase3B)."""
        return self._campaign_lifecycle.resolve_world_id(campaign_id)

    def dispose(self) -> None:
        """Закрывает все ресурсы (SQLite connections, cached services).

        Вызывать при shutdown/teardown. После dispose() GameLoop непригоден.
        Закрывает:
        - SqlitePersistenceAdapter (enigma_runtime.db)
        - SqliteMemoryStore (enigma_memory.db)
        - TickOrchestrator cached SpatialService
        """
        # R5: гарантированная остановка фоновой симуляции при dispose.
        # Opt-in: если игрок включил симуляцию и приложение завершилось —
        # stop_background_loop корректно завершает текущий тик.
        try:
            _sched = _lg_la(self, "world_scheduler", None)
            if _sched is not None and _sched.is_loop_running:
                # dispose синхронный — используем asyncio.run для stop_background_loop
                import asyncio as _asyncio

                try:
                    _loop = _asyncio.get_event_loop()
                    if _loop.is_running():
                        _loop.create_task(_sched.stop_background_loop())
                    else:
                        _asyncio.run(_sched.stop_background_loop())
                except Exception as _dispose_inner:
                    logger.warning(f"[GAME_LOOP] WorldScheduler stop_background_loop inner failed: {_dispose_inner}")
        except Exception as e:
            print(f"[GAME_LOOP] WorldScheduler stop on dispose warning: {e}")
        # 0. S269-QUIESCE (закрытие DEBT-QUIESCE, S213): собственный
        # диалоговый executor переживал dispose и писал в закрытые SQLite
        # (пост-teardown CRITICAL: [L1_CHRONICLE], NPC_DIALOGUE_SUB,
        # REPLAY_STORE). Lifecycle: stop-produce → drain worker → потом БД.
        # shutdown(wait=True) ждёт текущую задачу; повторный вызов = no-op
        # (idempotent teardown). Диагностика вместо бесконечного ожидания.
        if hasattr(self, "_task_scheduler"):
            _sched = getattr(self, "_task_scheduler", None)  # noqa: ENIGMA002
            _pool = getattr(_sched, "_executor_pool", None)  # noqa: ENIGMA002
            if _pool is not None:
                try:
                    _pool.shutdown(wait=True, cancel_futures=True)
                    print("[GAME_LOOP] Quiesce: dialogue executor drained (cancel_futures)")
                except TypeError:
                    # Python < 3.9: без cancel_futures
                    _pool.shutdown(wait=True)
                    print("[GAME_LOOP] Quiesce: dialogue executor drained")
                except Exception as e:
                    print(f"[GAME_LOOP] DEBT-QUIESCE WARNING: drain failed: {e}")

        # 1. Persistence adapter (enigma_runtime.db) — через scene_manager
        if hasattr(self, "scene_manager") and self.scene_manager is not None:
            _persistence = getattr(self.scene_manager, "_persistence", None)  # noqa: ENIGMA002
            if _persistence is not None and hasattr(_persistence, "close"):
                _persistence.close()

        # 2. Memory store (enigma_memory.db) — через memory_manager → layered → store
        if hasattr(self, "memory_manager") and self.memory_manager is not None:
            if not hasattr(self.memory_manager, "_layered"):
                raise TypeError("MemoryManager missing _layered attribute. Check wiring.")
            _layered = self.memory_manager._layered
            if not hasattr(_layered, "store"):
                raise TypeError("LayeredMemory missing store attribute. Check wiring.")
            _store = _layered.store
            if hasattr(_store, "close"):
                _store.close()

        # 3. Освобождаем cached spatial service
        if hasattr(self, "_tick_orch") and self._tick_orch is not None:
            self._tick_orch._spatial_service = None

        # 4. Обнуляем NPC loader — предотвращаем stale cache
        self._load_npcs = lambda runtime_path=None: []

        logger.info("[GAME_LOOP] Disposed — all SQLite connections closed, services released")


__all__ = ["GameLoop", "_PipelineState"]  # _PipelineState — контракт фасада __init__
