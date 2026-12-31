# path: C:\DDD\Codex\VSC_Enigma\Enigma\backend\app\services\npc\npc_tick_pipeline.py
"""
Чистые функции NPC пайплайна (Фазы 3-6).

Без self, без побочных эффектов кроме логирования.
Мутируют только переданные state_l2 / npc_dict — не трогают внешние сервисы.


Назначение: Чистые функции NPC пайплайна — без self, без побочных эффектов кроме логгирования
Зависимости: logging, app.services.reaction, app.services.npc, app.services.verbalization, app.models
Основные сущности: BASE_IMPORTANCE, apply_perception_memory, create_memory_event, build_verbalization_context, run_npc_pipeline
"""

import copy
import logging
import math
from typing import TYPE_CHECKING, Any, Callable, Dict, List, Optional, cast

from app.core.loud_getattr import loud_getattr as _lg_la
from app.domain.constants import action_perception_radius  # COGNITIVE-CONTINUITY-01 S7: SSOT sound radius
from app.domain.tick import TickMutation, TickState
from app.services.npc.belief_modifier_resolver import BeliefModifierResolver
from app.services.npc.legacy_delta_adapter import LegacyStateDeltaAdapter
from app.services.spatial.spatial_runtime import line_of_sight, sound_reach

if TYPE_CHECKING:
    from app.domain.movement import LocalSteeringGoal, MacroMovementGoal
    from app.services.npc.kernel_rng import KernelRNG
from app.services.npc.domain_phases import (
    age_temporary_drives,
    compute_economy,
    reset_session_state,
    resolve_physical_attack,
    tick_conditions,
)
from app.services.npc.kernel_rng import KernelRNG

logger = logging.getLogger(__name__)

# X1 FIX: канонический импорт Intent на уровне модуля. Веточные импорты
# внутри run() (:993, :1001) делали имя функционально-локальным → ветка
# MOVE-command (:934-941) падала UnboundLocalError на :939 при первом
# исполнении (оживлённый LLM-MOVE путь). Семантику MOVE не меняем.
from app.models.npc_state import Intent

_OPP_ATTENTION_RANGE_M: float = 10.0  # 021 calibration (ADR-O-366 producer proxy)


def _resolve_proactive_target(
    intent_value: str,
    npc_id: str,
    intent_target: str | None,
    scene_state: dict,
    spatial_service: Any,
    location_id: str,
) -> str | None:
    """Возвращает target_node для proactive movement intent."""
    if not spatial_service:
        return None

    # 1. Явный target_id — резолвим его позицию через граф
    if intent_target and intent_target != "player":
        target_pos = scene_state.get("npc_positions", {}).get(intent_target, {})
        lp = target_pos.get("local_position")
        if lp:
            _node_ref = spatial_service.get_nearest(
                zone_id=location_id,
                origin_xy=(lp.get("x", 0), lp.get("y", 0)),
            )
            if _node_ref:
                return getattr(_node_ref, "node_id", str(_node_ref))

    # 2. Резолвим по intent type через NodeRole
    from app.models.spatial_contracts import NodeRole

    _INTENT_TO_ROLE = {
        "request_service": NodeRole.BAR,
        "offer_job": NodeRole.BAR,
        "block_path": NodeRole.ENTRANCE,
        "ambush": NodeRole.DEFAULT,
        "change_role": NodeRole.WORKBENCH,
    }
    if intent_value in _INTENT_TO_ROLE:
        _node_ref = spatial_service.resolve_node(_INTENT_TO_ROLE[intent_value])
        if _node_ref:
            return getattr(_node_ref, "node_id", str(_node_ref))

    # 3. Социальные intents — к ближайшему NPC
    if intent_value in ("seek_ally", "call_for_help", "spread_rumor", "talk"):
        npc_positions = scene_state.get("npc_positions", {})
        my_pos = npc_positions.get(npc_id, {}).get("local_position", {"x": 0, "y": 0})
        nearest_npc_id = None
        nearest_dist = float("inf")
        for other_id, other_data in npc_positions.items():
            if other_id == npc_id or other_id == "player":
                continue
            other_pos = other_data.get("local_position", {})
            if not other_pos:
                continue
            dx = other_pos.get("x", 0) - my_pos.get("x", 0)
            dy = other_pos.get("y", 0) - my_pos.get("y", 0)
            dist = (dx * dx + dy * dy) ** 0.5
            if dist < nearest_dist:
                nearest_dist = dist
                nearest_npc_id = other_id
        if nearest_npc_id:
            other_pos = npc_positions[nearest_npc_id].get("local_position", {})
            _node_ref = spatial_service.get_nearest(
                zone_id=location_id,
                origin_xy=(other_pos.get("x", 0), other_pos.get("y", 0)),
            )
            if _node_ref:
                return getattr(_node_ref, "node_id", str(_node_ref))
    return None


def _ensure_direct_player_reply(
    state: TickState,
    npc_id: str,
    state_l2: Any,
    communication_intents: List[Any],
) -> None:
    """Create one NPC-owned reply only for an explicitly addressed verbal act."""
    event = state.hub_event
    if event is None or not state.raw_input.strip():
        return

    event_type = _lg_la(event, "event_type", "")
    event_type = getattr(event_type, "value", event_type)
    from app.domain.constants import (
        DIRECT_REPLY_AGGRESSIVE_EVENT_TYPES,
        direct_reply_event_types,
    )

    # BN-SILENCE FIX: SSOT whitelist + aggressive-вербальные классы (insult/threaten).
    _evt_lower = str(event_type).lower()
    _agg_verbal = _evt_lower in DIRECT_REPLY_AGGRESSIVE_EVENT_TYPES
    if _evt_lower not in direct_reply_event_types():
        return

    payload = _lg_la(event, "payload", {}) or {}
    semantic_action = (payload.get("semantic_action") if isinstance(payload, dict) else None) or _lg_la(  # noqa: ENIGMA001  # None = валидное отсутствие данных, не failure
        event, "semantic_action", None
    )
    semantic_action = getattr(semantic_action, "value", semantic_action)
    target_id = _lg_la(event, "target_id", None)
    if target_id is None and isinstance(payload, dict):
        target_id = payload.get("target_id")
    if (str(semantic_action).upper() != "DIALOGUE" and not _agg_verbal) or target_id != npc_id:
        return

    from app.domain.control_source import ControlSource, resolve_control_source

    if resolve_control_source(npc_id) is not ControlSource.NPC_DECISION:
        return

    import dataclasses

    # WORD-THEFT WT-D: raw_input (дословные слова игрока) протекал в topic →
    # system_prompt («Тема разговора: <сырая фраза>») — модель передразнивала
    # слова игрока (прецедент тик 20 «В смысле?»). Слова игрока уже доходят до
    # LLM через STM с атрибуцией; topic — content-free указатель.
    from app.core.config import settings as _wt_cfg

    if _wt_cfg.dialogue_topic_raw_echo:
        topic = state.raw_input.strip()[:300]
    else:
        topic = "ответить игроку на его последнюю реплику (её дословное содержание — в памяти диалога; слова игрока не повторять)"
    direct_indices = [
        index
        for index, intent in enumerate(communication_intents)
        if _lg_la(intent, "speaker", None) == npc_id and _lg_la(intent, "audience", None) == "player"
    ]
    if direct_indices:
        first = direct_indices[0]
        communication_intents[first] = dataclasses.replace(
            communication_intents[first],
            topic=topic,
            intent_type="player_reply",
            target_id="player",
        )
        for index in reversed(direct_indices[1:]):
            communication_intents.pop(index)
        return

    from app.domain.communication import CommunicationIntent, ExposureLevel

    _emotion_raw = getattr(state_l2, "emotion", "neutral")
    _fallback_emotion = getattr(_emotion_raw, "value", _emotion_raw)
    logger.warning(
        f"[NPC_REPLY_FALLBACK] npc={npc_id} tick={state.tick_id} comm_intents=0 — естественного интента нет, принудительный reply (содержание и отказ словами решает LLM)"
    )
    communication_intents.append(
        CommunicationIntent(
            speaker=npc_id,
            audience="player",
            topic=topic,
            intent_type="player_reply",
            emotional_state=_fallback_emotion,
            exposure_level=ExposureLevel.from_semantic("normal"),
            semantic_action="DIALOGUE",
            target_id="player",
        )
    )
    return


class NpcTickPipeline:
    """
    TZ-09: Execution Kernel as Pure Deterministic Reducer.

    Инварианты (внедрены в S97, ADR-TZ10-1):
    - НИКАКИХ вызовов MemoryManager, StateApplicator или SQLite внутри.
    - НИКАКИХ скрытых мутаций состояния.
    - Принимает TickState, возвращает TickMutation.
    """

    @staticmethod
    def run(
        state: TickState,
        drf_ctx: Optional[Any] = None,
        rng_factory: Optional[Callable[[str], "KernelRNG"]] = None,
    ) -> TickMutation:
        """TZ-10: Pure Deterministic Reducer. Сервисы исключены (Strangulation Pattern)."""
        from app.models.npc_state import NPCIdentityL1, compute_drive_modifiers
        from app.services.events.event_types import EventType
        from app.services.npc.decision_hub import DecisionHub, EventContext
        from app.services.npc.interpretation_engine import InterpretationEngine
        from app.services.npc.npc_loader import (
            load_l2_state_from_runtime_dict,
            load_profile_from_legacy_json,
        )
        from app.services.npc.state_applicator import StateApplicator

        _attack_target = (
            state.player_target_id  # noqa: ENIGMA001
            if state.action_type in ("player_attacks", "PLAYER_ATTACKED", "combat")
            else None
        )

        _is_player_turn = state.hub_event is not None
        _idle_pressure_updates: Dict[Any, float] = {}  # V8-SOC-5 FIX

        # V8-SOC-5 FIX: Константы для аккумуляции давления
        from app.core.constants import IDLE_PRESSURE_ACCUM_RATE, IDLE_PRESSURE_DECAY_RATE

        _npcs_to_process = state.nearby_npcs if _is_player_turn else state.all_npcs_raw

        # S198 DIAGNOSTIC: Неопровержимый маркер входа в цикл
        _npc_ids_in_pipeline = [n.get("npc_id") or n.get("id") for n in (_npcs_to_process or [])]
        logger.warning(
            f"[S198_PIPELINE_ENTER] is_player_turn={_is_player_turn} count={len(_npc_ids_in_pipeline)} ids={_npc_ids_in_pipeline}"
        )

        logger.debug(
            f"[SHI_TRACE_2] NpcTickPipeline.run ENTERED. is_player_turn={_is_player_turn} npcs_to_process={len(_npcs_to_process or [])} nearby_npcs={len(state.nearby_npcs or [])} all_npcs={len(state.all_npcs_raw or [])}"
        )

        communication_intents: List[Any] = []
        movement_intents: List[Any] = []
        npc_deltas: List[Any] = []
        _scores_trace_map: Dict[str, Dict[str, float]] = {}  # S189: SUPERBOX-005
        _l1_events: List[Any] = []
        memory_events: List[Any] = []

        # CognitionContext v0 (P3d): проход внимания ДО цикла решений —
        # cognition_modifiers обязаны быть СВЕЖИМИ в compute этого тика
        # (Закон 3.1: Stale Cognition = баг). Pure-проход: TickState →
        # дельты внимания + orient SceneChange + снимки. Флаг OFF → no-op.
        from app.services.npc.attention_reflex import run_attention_pass

        _pass = run_attention_pass(state)
        _attention_delta = _pass.attention_delta
        _orient_changes = _pass.orient_changes
        if _attention_delta or _orient_changes or _pass.cognition_snapshots:
            logger.info(
                f"[ATTENTION] tick={state.tick_id} observers={len(_attention_delta)} "
                f"orients={len(_orient_changes)} "
                f"snapshots={len(_pass.cognition_snapshots)}"
            )

        for npc in _npcs_to_process:
            npc_id = npc.get("npc_id") or npc.get("id")
            _los = state.line_of_sight.get(npc_id, False) if state.line_of_sight else False
            _is_attack_target = npc_id == _attack_target

            # S1 FIX: Используем deepcopy для проверки слуха, чтобы избежать мутации оригинального npc
            state_l2 = load_l2_state_from_runtime_dict(dict(npc)) if npc_id else None  # noqa: ENIGMA001
            # S266: shallow dict() достаточно — load_l2 строит НОВЫЙ объект;
            # deepcopy копировал весь профиль ради конструктора

            _npc_hub_event = state.hub_event
            _is_hearing_only = False

            if npc_id and (_is_player_turn and not (_los or _is_attack_target)):
                # NPC без LOS в ход игрока: считает позицию игрока по слуху..
                _npc_pos_dict = npc.get("local_position", {"x": 0.0, "y": 0.0})
                _npc_pos = (
                    _npc_pos_dict.get("x", 0.0),
                    _npc_pos_dict.get("y", 0.0),
                )
                _player_pos_dict = (
                    state.scene_state.get("npc_positions", {})
                    .get("player", {})
                    .get("local_position", {"x": 0.0, "y": 0.0})
                )
                _player_pos = (
                    _player_pos_dict.get("x", 0.0),
                    _player_pos_dict.get("y", 0.0),
                )
                _dist_to_player = math.hypot(
                    _npc_pos[0] - _player_pos[0],
                    _npc_pos[1] - _player_pos[1],
                )

                if state.hub_event is None:
                    continue

                _et = state.hub_event.event_type
                _et_val = _et.value if hasattr(_et, "value") else str(_et)
                _et_name = str(_et_val).lower()
                _has_sound = (
                    sound_reach(
                        action_perception_radius(_et_val),
                        state.scene_state,
                    )
                    >= _dist_to_player
                )

                if not _has_sound:
                    continue

                _is_spoken_event = _et_name in {"player_interacts", "player_spoke", "dialogue"} and bool(
                    state.raw_input and state.raw_input.strip()
                )

                if _is_spoken_event:
                    # Слух-передача речи: NPC вне LOS слышит говор, поэтому в
                    # hub_event остаются только аудибельные поля payload.
                    import dataclasses

                    _source_payload = _lg_la(state.hub_event, "payload", {})
                    _source_payload = _source_payload if isinstance(_source_payload, dict) else {}
                    _audible_payload_keys = {
                        "raw_input",
                        "action_type",
                        "semantic_action",
                        "target_id",
                        "semantic_acts",
                        "target_reference",
                        "force",
                        "social_pressure",
                    }
                    _audible_payload = {
                        key: value for key, value in _source_payload.items() if key in _audible_payload_keys
                    }

                    _npc_hub_event = dataclasses.replace(
                        state.hub_event,
                        distance=_dist_to_player,
                        witness_count=0,
                        visible_threat_markers=[],
                        target_routine="",
                        scene_flags=set(),
                        scene_facts=[],
                        payload=_audible_payload,
                    )
                    _is_hearing_only = True
                else:
                    # Слух-ветка (hearing-only): NPC слышит событие, но не видит
                    # участников — память пишется здесь, DecisionHub не вызывается.
                    if state_l2 is not None:
                        _p_target = state.player_target_id or state.hub_event.target_id or ""
                        try:
                            _mem_evt = apply_perception_memory(
                                None,
                                state_l2,
                                state.hub_event,
                                npc_id,
                                _p_target,
                                "(слышал, не видел)",
                                state.campaign_id,
                                spatial_query=state.spatial_query,
                                event_tick=state.tick_id,
                            )
                            if _mem_evt:
                                memory_events.append(_mem_evt)
                        except Exception as _perc_mem_err:
                            logger.warning(f"[MEMORY] hearing perception apply failed for {npc_id}: {_perc_mem_err}")
                    continue

            _npc_drf_ctx = drf_ctx.for_npc(npc_id) if drf_ctx else None  # noqa: ENIGMA001

            _npc_profile = None
            for _n in state.all_npcs_raw:
                if _n.get("id") == npc_id or _n.get("npc_id") == npc_id:
                    _npc_profile = _n
                    break

            if not _npc_profile:
                continue

            # Deep copy замороженного снимка для безопасной мутации легаси-кодом
            _npc_dict_for_write = copy.deepcopy(dict(_npc_profile))
            profile_l0 = load_profile_from_legacy_json(_npc_dict_for_write)

            # TZ-10 / Фаза A Шаг 7: preloaded narrative_cache инъектится через
            # загрузчик ДО построения state_l2. Раньше инъект шёл в dict после
            # load_l2 — решения читали JSON-копию, SQLite-ветка выбрасывалась
            # (мёртвый I/O на каждом тике на каждого NPC).
            # None = нет данных в SQLite → JSON-fallback (контракт
            # load_narrative_from_sqlite).
            _sqlite_cache = state.narrative_cache_map.get(npc_id)
            # S265-фикс (мертвая работа): второй вызов затирал SQLite-кэш
            # первого — двойная гидратация L2 на NPC/тик (2622 вызова/100
            # тиков, RUST_CANDIDATE §III-6). Удалён; результат идентичен
            # (второй вызов перезаписывал первый тем же входом).
            state_l2 = load_l2_state_from_runtime_dict(
                _npc_dict_for_write,
                narrative_cache_override=_sqlite_cache,
            )

            age_temporary_drives(state_l2, _npc_dict_for_write, npc_id)

            state_l2, _reflex_constraints = resolve_physical_attack(
                npc_id=npc_id,
                npc_profile=_npc_dict_for_write,
                npc_dict_for_write=_npc_dict_for_write,
                state_l2=state_l2,
                action_type=state.action_type,
                target_id=state.player_target_id or "player",
                current_tick=state.tick_id,
                scene_continuity=state.scene_continuity,
                scene_state=state.scene_state,  # S266-PR2: чистый читатель; изоляция — Сайт 1 (TickState)
                relationship_store=state.relationship_store,
            )

            state_l2 = tick_conditions(state_l2, _npc_dict_for_write, state.tick_id, state.scene_continuity)
            reset_session_state(state_l2, npc_id, state.is_session_start)

            # TZ-10: Чтение preloaded memory weights из TickState
            _mem_weights = state.memory_weights_map.get(npc_id, {})
            if _mem_weights:
                try:
                    # S128 FIX: _mem_weights теперь граф Dict[str, Dict[str, float]].
                    # Применяем player отдельно, так как его нет в nearby_npcs.
                    _player_weights = _mem_weights.get("player", {})
                    if _player_weights:
                        state_l2.relationship_cache.setdefault("player", {}).update(_player_weights)

                    # ADR-O-331: Safe Position Extraction. local_position может быть dict {"x":, "y":} или tuple (x, y);
                    # потребители ниже читают только [0]/[1] — нормализация к 2-кортежу (форма :298) идентична.
                    _raw_pos = state_l2.local_position if hasattr(state_l2, "local_position") else (0.0, 0.0)
                    _npc_pos = (
                        (_raw_pos.get("x", 0.0), _raw_pos.get("y", 0.0))
                        if isinstance(_raw_pos, dict)
                        else (_raw_pos[0], _raw_pos[1])
                    )

                    for _nearby_npc in state.nearby_npcs:
                        _nearby_id = _nearby_npc.get("npc_id") or _nearby_npc.get("id")
                        if _nearby_id and _nearby_id != npc_id:
                            _raw_target = _nearby_npc.get("local_position", _npc_pos)
                            _target_pos = (
                                (_raw_target.get("x", 0.0), _raw_target.get("y", 0.0))
                                if isinstance(_raw_target, dict)
                                else tuple(_raw_target)
                            )
                            _dist = math.hypot(_npc_pos[0] - _target_pos[0], _npc_pos[1] - _target_pos[1])
                            _has_los = line_of_sight(
                                _dist, state.scene_state, _npc_pos[0], _npc_pos[1], _target_pos[0], _target_pos[1]
                            )
                            # COGNITIVE-CONTINUITY-01 S7: SSOT default radius (ambient NPC-NPC)
                            _has_sound = sound_reach(action_perception_radius(""), state.scene_state) >= _dist
                            if not _has_los and not _has_sound:
                                continue
                            _npc_weights = _mem_weights.get(_nearby_id, {})
                            state_l2.relationship_cache.setdefault(_nearby_id, {}).update(_npc_weights)
                except Exception as _mem_e:
                    logger.error(
                        f"[MEMORY] get_weights failed for {npc_id}: {_mem_e}",
                        exc_info=True,
                    )

            # TZ-10: Сборка memory_events для отложенного применения (без I/O внутри run)
            if _npc_hub_event:
                try:
                    _memory_target = (
                        (_lg_la(_npc_hub_event, "target_id", None) or "")
                        if _is_hearing_only
                        else (state.player_target_id or "player")
                    )
                    _mem_evt = apply_perception_memory(
                        None,
                        state_l2,
                        _npc_hub_event,
                        npc_id,
                        _memory_target,
                        state.raw_input,
                        state.campaign_id,
                        spatial_query=state.spatial_query,
                        event_tick=state.tick_id,
                    )
                    if _mem_evt:
                        memory_events.append(_mem_evt)
                except Exception as _perc_mem_err:
                    logger.warning(f"[MEMORY] perception apply failed for {npc_id}: {_perc_mem_err}")

            try:
                from app.services.npc.belief_transition_engine import (
                    BeliefTransitionEngine,
                )

                _event_for_belief = (
                    _npc_hub_event
                    if _npc_hub_event
                    else EventContext(
                        event_type=EventType.WORLD_TICK,
                        actor_id=npc_id,
                        success=True,
                        intensity=0.2,
                        distance=0.0,
                        witness_count=0,
                        location=state.scene_state.get("location_id", ""),
                        scene_flags=set(state.scene_state.get("active_flags", [])),
                        scene_facts=[],
                    )
                )
                _belief_deltas = BeliefTransitionEngine().commit(state_l2, _event_for_belief, state.tick_id)
                if state.relationship_store is not None:
                    _applicator = StateApplicator(state.relationship_store)
                    for _bd in _belief_deltas:
                        _applicator.apply_belief_delta(state_l2, _bd)
            except Exception as _belief_err:
                logger.warning(f"[BELIEF] belief update failed for {npc_id}: {_belief_err}")

            # ADR-O-208: L3-P2. InterpretationEngine использует эфемерную проекцию (L3).
            _ed = state.effective_drives_map.get(npc_id)
            _drives_for_interp = _ed.values if _ed else profile_l0.drives_base
            _event_for_interp = (
                _npc_hub_event
                if _npc_hub_event
                else EventContext(
                    event_type=EventType.WORLD_TICK,
                    actor_id=npc_id,
                    success=True,
                    intensity=0.2,
                    distance=0.0,
                    witness_count=0,
                    location=state.scene_state.get("location_id", ""),
                    scene_flags=set(state.scene_state.get("active_flags", [])),
                    scene_facts=[],
                )
            )
            interpretation = InterpretationEngine().compute(
                state=state_l2, event=_event_for_interp, drives_base=_drives_for_interp
            )

            # TZ-10: Чтение preloaded identity traits из TickState
            _identity_traits = state.identity_traits_map.get(npc_id, {})
            _identity = NPCIdentityL1(npc_id=npc_id, active_traits=_identity_traits)

            # TZ-10: Чтение preloaded social modifiers из TickState
            _social_mods = state.social_modifiers_map.get(npc_id, {})

            # TZ-10: Чтение preloaded economic profile из TickState
            _eco_profile = state.economic_profiles_map.get(npc_id)
            _current_activity = npc.get("routine", {}).get("current", "")

            # ADR-O-391 (WORK, S256): канал давления желания → TRADE.
            # Канонический принцип: давление искривляет utility, не приказывает
            # (DecisionHub не тронут — модификатор проходит существующим
            # eco_modifiers-рельсом, единая точка применения :379/:626).
            # Линейный по urgency; только production-рождённые желания
            # (desire_generator Фазы 0); предмет — рыночный (GOODS_PRICES).
            # OFF (WORK_ENABLED, default) = побитово прежний блок (L-W5).
            _work_trade_pressure: float = 0.0
            from app.services.economy.work_orders import work_enabled

            if work_enabled():
                from app.core.constants import GOODS_PRICES
                from app.services.economy.work_orders import WORK_TRADE_PRESSURE_K
                from app.services.npc.desire_generator import _NEED_TO_DESIRE

                for _d in npc.get("desires") or []:
                    _subj = str(_d.get("subject_class", "") or "")
                    _urg = float(_d.get("urgency", 0.0) or 0.0)
                    if _subj in GOODS_PRICES and _urg >= 0.5 and _subj in {_s for (_s, _t) in _NEED_TO_DESIRE.values()}:
                        _work_trade_pressure = max(_work_trade_pressure, _urg * WORK_TRADE_PRESSURE_K)
                if _work_trade_pressure > 0.0:
                    logger.info(
                        "[WORK] %s: trade pressure +%.3f (desire)",
                        npc_id,
                        _work_trade_pressure,
                    )

            _eco_result = compute_economy(
                npc_id,
                _eco_profile,
                state_l2,
                _current_activity,
                relationship_store=state.relationship_store,
            )
            # FIX (Phase-0 0.3): eco-стресс применяется через StateApplicator
            # внутри compute_economy — забираем обновлённый NPCState.
            if _eco_result.get("state_l2") is not None:
                state_l2 = _eco_result["state_l2"]
            _all_modifiers = {**interpretation.score_modifiers}
            if _eco_modifiers := _eco_result["modifiers"]:
                for _intent, _mod in _eco_modifiers.items():
                    _all_modifiers[_intent] = _all_modifiers.get(_intent, 0.0) + _mod
            # ADR-O-391 (WORK, S256): давление желания → TRADE — через тот же
            # eco-рельс и в ту же аддитивную сумму. Pressure deforms, not
            # commands (L-W2: DecisionHub не тронут). OFF = блок не исполняется
            # (L-W5). Линейный по urgency; предмет — рыночный (GOODS_PRICES).
            if _work_trade_pressure > 0.0:
                _all_modifiers["trade"] = _all_modifiers.get("trade", 0.0) + _work_trade_pressure

            # TZ-10: Чтение preloaded reputation modifier из TickState
            _rep_modifiers_for_hub = state.reputation_modifiers_map.get(npc_id)

            # S189: epistemic_modifiers передаются как независимый числовой слой (ADR-O-355).
            # TODO (Фаза 2 / Эпоха 7): Интеграция ExpectationStore (Active Inference).
            # Здесь должен вычисляться prediction_error и добавляться drive_modifiers
            # на основе ожиданий NPC (награда/угроза).
            # Ожидания (EMA) хранятся в ExpectationStore (SQLite, Single Writer).

            # TODO (Фаза 2 / Эпоха 7): Интеграция PerceptionEngine (Социальный статус).
            # Здесь должен вызываться assess_status(state.player_markers) и
            # get_social_permissions() для формирования модификаторов для DecisionHub.
            # Например: низкий статус игрока → буст ATTACK/IGNORE, высокий → буст OBEY/TRADE.

            _drive_modifiers_for_hub = None
            _drives = getattr(state_l2, "temporary_drives", [])  # noqa: ENIGMA002
            if _drives:
                _drive_mods = compute_drive_modifiers(_drives)
                if _drive_mods:
                    _drive_modifiers_for_hub = _drive_mods

            from app.services.npc.topic_extractor import extract_topic

            # Сбор belief-модификаторов в изолированный слой (R7 + R8).
            # R7 (событийный) и R8 (кристаллизованный) описывают частично одно и то же
            # явление (страх/угроза от источника). Простое сложение даёт нелинейное
            # усиление — доминирующий сигнал должен поглощать слабый, а не удваивать его.
            _belief_layer_mods: Dict[str, float] = {}

            _belief_mods = BeliefModifierResolver().resolve(state_l2.beliefs)
            if _belief_mods:
                for _bk, _bv in _belief_mods.items():
                    _belief_layer_mods[_bk] = _bv

            # TZ-10: Чтение preloaded crystallized beliefs из TickState
            _crystallized_beliefs = state.crystallized_beliefs_map.get(npc_id, [])
            if _crystallized_beliefs:
                from app.services.npc.crystallized_belief_modifier_resolver import (
                    CrystallizedBeliefModifierResolver,
                )

                _crystallized_mods = CrystallizedBeliefModifierResolver().resolve(_crystallized_beliefs)
                if _crystallized_mods:
                    for _ck, _cv in _crystallized_mods.items():
                        _existing = _belief_layer_mods.get(_ck, 0.0)
                        # Dominant-take-all: берём значение с большей абсолютной величиной.
                        # Это предотвращает двойной подсчёт страха/угрозы от одного источника,
                        # когда R7 (событийный DANGER) и R8 (кристаллизованный fear) активны одновременно.
                        if abs(_cv) > abs(_existing):
                            _belief_layer_mods[_ck] = _cv

            # Применяем объединённые belief-модификаторы к base drives (если есть).
            if _belief_layer_mods:
                if _drive_modifiers_for_hub:
                    for _bk, _bv in _belief_layer_mods.items():
                        _drive_modifiers_for_hub[_bk] = round(_drive_modifiers_for_hub.get(_bk, 0.0) + _bv, 4)
                else:
                    _drive_modifiers_for_hub = _belief_layer_mods

            # S129: Bridge 7 — Если Фаза 4 уже сформировала тему ответа, используем её.
            _topic = state.npc_topics.get(npc_id)
            _response_target = state.response_targets.get(npc_id)

            if not _topic:
                _topic = extract_topic(
                    event_type=_event_for_interp.event_type.value
                    if hasattr(_event_for_interp.event_type, "value")
                    else str(_event_for_interp.event_type),
                    scene_facts=_event_for_interp.scene_facts,
                    raw_input=state.raw_input,
                )

            _dir = getattr(  # noqa: ENIGMA002
                _lg_la(state_l2, "perceptual_kernel", None),
                "recent_directive",
                None,  # noqa: ENIGMA002
            ) or (
                isinstance(_npc_dict_for_write, dict)
                and _npc_dict_for_write.get("perceptual_kernel", {}).get("recent_directive")
            )
            if _dir:
                _topic = "разговор" if _dir.get("is_obedience") else "угроза"

            from app.services.cfrm.pressure_translator import (
                translate_kernel_to_context,
            )

            _body = getattr(state_l2, "body_state", None)  # noqa: ENIGMA002
            _kernel = getattr(state_l2, "perceptual_kernel", None)  # noqa: ENIGMA002
            _social_input_ema = getattr(state_l2, "social_input_ema", 0.0)
            _psyche = getattr(state_l2, "psyche", {})  # noqa: ENIGMA002
            _greg = _psyche.get("gregariousness", 0.5) if isinstance(_psyche, dict) else 0.5
            from app.services.action.commitment_registry import CommitmentRegistry

            # S189 ARCH-SLEEP Phase C → S203.2 (Stage 2A, ADR-O-363): проекция
            # has_active_commitment мигрирована на реестр обязательств (Мастер:
            # сейчас, как рефактор). Registry-first + legacy-fallback: при
            # traversal-only реестре NEW == OLD; FLAG=OFF → fallback → поведение
            # байтово прежнее. ACTIVE = {PROPOSED, COMMITTED, EXECUTING, BLOCKED}.
            if state.scene_state:
                _has_active_commitment = CommitmentRegistry.has_behavioral_owner(state.scene_state, npc_id)
            else:
                _has_active_commitment = False

            # ADR-O-208: L3-P2. DecisionContext использует корректную сигнатуру pressure_translator.
            _decision_ctx = (
                translate_kernel_to_context(  # noqa: ENIGMA001
                    _kernel,
                    body_state=_body,
                    social_input_ema=_social_input_ema,
                    gregariousness=_greg,
                    has_active_commitment=_has_active_commitment,
                )
                if _kernel
                else None
            )

            _effective_drives = state.effective_drives_map.get(npc_id)

            # S189: Epistemic Core Integration (ADR-O-354).
            # Редюсер читает EpistemicStore (read-only) и преобразует в нейтральные модификаторы.
            # DecisionHub остаётся изолирован от эпистемической семантики.
            _epistemic_modifiers: Optional[Dict[str, float]] = None
            _epistemic_ctx = None  # S197: Инициализация для предотвращения UnboundLocalError

            if state.epistemic_store and state.epistemic_context_resolver:
                try:
                    _epistemic_ctx = state.epistemic_context_resolver.resolve(npc_id)
                    # S211 (слой 3): архетип-дифференциация — один belief,
                    # разные действия по натуре (R7-монокультура WARN мертва).
                    _epistemic_modifiers = state.epistemic_context_resolver.to_modifiers(
                        _epistemic_ctx, archetype=profile_l0.archetype
                    )
                except Exception as _epistemic_err:
                    logger.exception(f"[EPISTEMIC] Context resolution failed for {npc_id}: {_epistemic_err}")

            # R5 CAUSAL SLICE 1 (мини-АДР CS1-CS6): DesiredChange из
            # угрозы ДО выбора способа; сборка существующих машин
            # (threat/fear-атрибуция/disposition/drives/allies/body),
            # проекция в Modifier Contract. None/ошибка = no-op (срез
            # аддитивен; мир без угроз не меняется).
            _causal_modifiers: Optional[Dict[str, float]] = None
            # 2b-ii: адресат победившей причины каскада (threat>hunger>
            # grievance>affection) — доезжает в _resolve_target ступенью 1.5
            _causal_addressee: Optional[str] = None
            # R6 (ADR-O-395): rel-view общий для причинных продюсеров
            # (угроза R5 + голод R6); вынесен из try среза-1, чтобы
            # исключение в threat-блоке не осиротило hunger-блок.
            _rel_view: Dict[str, Dict[str, float]] = {}
            try:
                from app.domain.epistemic_dispositions import (
                    get_epistemic_disposition,
                )
                from app.services.npc.causal_slice_threat import (
                    ThreatDesiredChangeProducer,
                )

                if state.relationship_store is not None and state.campaign_id:
                    _all_rel = state.relationship_store.get(state.campaign_id, npc_id) or {}
                    for _rk, _rv in _all_rel.items():
                        _t = _rk.split("→", 1)
                        if len(_t) == 2 and _t[0] == npc_id and isinstance(_rv, dict):
                            _rel_view[_t[1]] = _rv
                _belief_src = getattr(_epistemic_ctx, "trigger_proposition", None) if _epistemic_ctx else None  # noqa: ENIGMA001,ENIGMA002
                _dc = ThreatDesiredChangeProducer.resolve(
                    # S264-фикс (живая проводка R5, класс D-R6-LIVE-PROBE):
                    # продюсер написан под NPC-state (perceptual_kernel,
                    # effective_hp, drives) — получал TickState → гейт
                    # threat=0.0 → вечный None (документированная ≠ живая
                    # причинность; 4-й случай класса за S262-S264).
                    # state_l2 — тот же экземпляр, что получает DecisionHub
                    # ниже по циклу.
                    state=state_l2,
                    rel=_rel_view,
                    disposition=get_epistemic_disposition(getattr(profile_l0, "archetype", "commoner")),
                    # DEBT-R5-ALLIES: исходная проводка ссылалась на
                    # _allies_cache, не существующий в этом скоупе —
                    # threat-блок был мёртв в живом конвейере с мержа
                    # S261 (NameError → no-op каждый тик; пойман живым
                    # зондом R6). Минимальное воскрешение: изолированный
                    # NPC (allies=0) — семантика продюсера сохранена;
                    # настоящий источник союзников — OpportunityContext
                    # (ADR-O-366, perceived_allies, строится ниже по
                    # потоку :676+) — проводка при его постройке.
                    allies=0,
                    belief_source=_belief_src,
                )
                _causal_modifiers = ThreatDesiredChangeProducer.to_modifiers(_dc) or None
                if _dc is not None:
                    _causal_addressee = _dc.addressee
                    logger.info(
                        f"[CAUSAL_SLICE] npc={npc_id} desired_change="
                        f"{_dc.state_type}:{_dc.target_of_change} methods={_dc.method_weights}"
                    )
            except Exception as _causal_err:
                logger.warning(f"[CAUSAL_SLICE] producer failed (no-op) for {npc_id}: {_causal_err}")

            # R6 CAUSAL SLICE 2b-i (ADR-O-395): hunger-проводка зеркально
            # срезу-1. Приоритет причин: угроза (R5) > голод (R6) —
            # дооценка только если угроза молчала. Гейт NEED_GATE ДО
            # distance-вычислений (дешёвый вход; сытый NPC = ноль
            # spatial-запросов). Production-режим = capability-вакуум
            # (goods пусты, находка R6) → None → инертно до контента.
            # 2b-ii (addressee→_resolve_target) — SOCIAL-сессия S262+.
            if _causal_modifiers is None:
                try:
                    from app.core.constants import GOODS_PRICES
                    from app.services.npc.causal_slice_hunger import (
                        NEED_GATE,
                        HungerDesiredChangeProducer,
                    )

                    # Production-источник голода: body_state["hunger"]
                    # (0-100, LEGACY до S2B.10 — LifeEngine:498-508, только
                    # чтение); fallback — needs-слой desire_generator (0-1).
                    # Двухисточниковая правда закрыта приоритетом, не слиянием.
                    _body_state = (_npc_dict_for_write or {}).get("body_state", {}) or {}
                    _hunger_raw = _body_state.get("hunger", None)
                    if _hunger_raw is not None:
                        _hunger = max(0.0, min(1.0, float(_hunger_raw) / 100.0))
                    else:
                        _needs_view = (_npc_dict_for_write or {}).get("needs", {}) or {}
                        _hunger = float(_needs_view.get("hunger", 0.0))
                    if _hunger >= NEED_GATE:
                        _opp_will = getattr(state, "will_state", None)  # noqa: ENIGMA002
                        _will_str = (
                            _opp_will.value
                            if _opp_will is not None and hasattr(_opp_will, "value")
                            else str(_opp_will or "free")
                        )
                        _eco_map = getattr(state, "economic_profiles_map", {}) or {}  # noqa: ENIGMA002
                        _dist_view: Dict[str, float] = {}
                        if state.spatial_query is not None and len(_eco_map) > 1:
                            for _nid in _eco_map:
                                if _nid == npc_id:
                                    continue
                                try:
                                    _dist_view[_nid] = float(state.spatial_query.distance(npc_id, _nid))
                                except Exception:
                                    _dist_view[_nid] = float("inf")
                        _dc_h = HungerDesiredChangeProducer.resolve(
                            who=npc_id,
                            hunger=_hunger,
                            own_profile=_eco_map.get(npc_id),
                            profiles=_eco_map,
                            distances=_dist_view,
                            rel=_rel_view,
                            food_price=float(GOODS_PRICES.get("food", 2.0)),
                            archetype=getattr(profile_l0, "archetype", "commoner"),
                            will_state=_will_str,
                        )
                        _causal_modifiers = HungerDesiredChangeProducer.to_modifiers(_dc_h) or None
                        if _dc_h is not None:
                            _causal_addressee = _dc_h.addressee
                            logger.info(
                                f"[CAUSAL_SLICE_HUNGER] npc={npc_id} "
                                f"desired_change={_dc_h.state_type}:"
                                f"{_dc_h.target_of_change}→{_dc_h.addressee} "
                                f"methods={_dc_h.method_weights}"
                            )
                except Exception as _hunger_err:
                    logger.warning(f"[CAUSAL_SLICE_HUNGER] producer failed (no-op) for {npc_id}: {_hunger_err}")

            # R7 CAUSAL SLICE 3 (ADR-O-396): grievance-проводка. Каскад
            # причин: threat (R5) > hunger (R6) > grievance (R7) — обида
            # дооценивается только когда мир спокоен и сыт. CS15: горячая
            # фаза отсечена внутри продюсера (тот же THREAT_GATE).
            if _causal_modifiers is None:
                try:
                    from app.domain.epistemic_dispositions import (
                        get_epistemic_disposition,
                    )
                    from app.services.npc.causal_slice_grievance import (
                        GrievanceDesiredChangeProducer,
                    )

                    _dc_g = GrievanceDesiredChangeProducer.resolve(
                        who=npc_id,
                        state=state,
                        rel=_rel_view,
                        disposition=get_epistemic_disposition(getattr(profile_l0, "archetype", "commoner")),
                        # DEBT-R5-ALLIES: союзники = 0 до проводки
                        # OpportunityContext (см. DEBT в threat-блоке)
                        allies=0,
                    )
                    # R7 интерференс-оборона (урок p7_e1): обида —
                    # направленный СОЦИАЛЬНЫЙ акт; если вредителя нет в
                    # сцене и нет ни одного слушателя (изолированная
                    # сцена), продюсер честно молчит — зеркально W5
                    # hunger-среза (кандидат без физического пути не
                    # кандидат). Системное решение — 2b-ii: addressee→
                    # _resolve_target (координация с SOCIAL-сессией).
                    if _dc_g is not None:
                        _g_others = {_n.get("npc_id") or _n.get("id") for _n in (state.all_npcs_raw or [])} - {npc_id}
                        if not _g_others:
                            _dc_g = None
                    _causal_modifiers = GrievanceDesiredChangeProducer.to_modifiers(_dc_g) or None
                    if _dc_g is not None:
                        _causal_addressee = _dc_g.addressee
                        logger.info(
                            f"[CAUSAL_SLICE_GRIEVANCE] npc={npc_id} "
                            f"desired_change={_dc_g.state_type}:"
                            f"{_dc_g.target_of_change} "
                            f"methods={_dc_g.method_weights}"
                        )
                except Exception as _griev_err:
                    logger.warning(f"[CAUSAL_SLICE_GRIEVANCE] producer failed (no-op) for {npc_id}: {_griev_err}")

            # R8 CAUSAL SLICE 4 (ADR-O-398): affection-проводка. Каскад
            # причин: threat > hunger > grievance > affection. Тёплая
            # пара + видимый голод B + capacity A → забота. CS18-долг:
            # чтение B.hunger из world-снапшота (proxy, perception-
            # мембрана — будущий шов). Ось читается attraction|affection.
            if _causal_modifiers is None:
                try:
                    from app.core.constants import GOODS_PRICES
                    from app.services.npc.causal_slice_affection import (
                        AffectionDesiredChangeProducer,
                    )

                    _eco_map = getattr(state, "economic_profiles_map", {}) or {}  # noqa: ENIGMA002
                    _others_state: Dict[str, Dict[str, float]] = {}
                    for _n in state.all_npcs_raw or []:
                        _nid = _n.get("npc_id") or _n.get("id")
                        if _nid and _nid != npc_id:
                            _bs = _n.get("body_state") or {}
                            _others_state[_nid] = {"hunger": float(_bs.get("hunger", 0.0) or 0.0)}
                    _aff_dist: Dict[str, float] = {}
                    if state.spatial_query is not None:
                        for _nid in _others_state:
                            try:
                                _aff_dist[_nid] = float(state.spatial_query.distance(npc_id, _nid))
                            except Exception:
                                _aff_dist[_nid] = float("inf")
                    _dc_a = AffectionDesiredChangeProducer.resolve(
                        who=npc_id,
                        rel=_rel_view,
                        others_state=_others_state,
                        own_profile=_eco_map.get(npc_id),
                        distances=_aff_dist,
                        food_price=float(GOODS_PRICES.get("food", 2.0)),
                    )
                    _causal_modifiers = AffectionDesiredChangeProducer.to_modifiers(_dc_a) or None
                    if _dc_a is not None:
                        _causal_addressee = _dc_a.addressee
                        logger.info(
                            f"[CAUSAL_SLICE_AFFECTION] npc={npc_id} "
                            f"desired_change={_dc_a.state_type}:"
                            f"{_dc_a.target_of_change}←care "
                            f"methods={_dc_a.method_weights}"
                        )
                except Exception as _aff_err:
                    logger.warning(f"[CAUSAL_SLICE_AFFECTION] producer failed (no-op) for {npc_id}: {_aff_err}")

            # R6: дубликат-черновик hunger-блока удалён (двойное применение
            # патча; урок D-R6-DUPLICATE-PATCH). Единственный блок — выше.

            # S198 FIX: SLEEP_GUARD не должен полностью обрывать каузальную цепь.
            # Если drives is None (спящий NPC), используем fallback на base_drives,
            # чтобы DecisionHub мог вычислить utility и эпистемика могла его перебить.
            if _effective_drives is None:
                continue

            # V8-PSY-FIX: Если NPC должен спать, подавляем проактивные интенты и FLEE,
            # чтобы он не повышал стресс и мог уснуть (GAP9 контракт).
            # SLEEP_FIX_V3 #1: Проверяем _scheduled_activity (из schedule + game_time),
            # а не routine["current"]. LifeEngine делает early return при active
            # traversal, и routine["current"] не обновляется — но NPC всё равно
            # ДОЛЖЕН спать по расписанию. Используем тот же алгоритм, что и
            # LifeEngine (хелперы _parse_game_time, _time_to_minutes, _in_time_range).
            from app.services.npc.life_engine import (
                _in_time_range,
                _parse_game_time,
                _time_to_minutes,
            )

            _game_time_str = _parse_game_time(state.scene_state)
            _game_minutes = _time_to_minutes(_game_time_str)
            _schedule = _npc_dict_for_write.get("routine", {}).get("schedule", {})
            _scheduled_activity = next(
                (act for _range, act in _schedule.items() if _in_time_range(_range, _game_minutes)),
                "",
            )
            _should_sleep = _scheduled_activity in ("sleeping", "resting", "спит") or _current_activity in (
                "sleeping",
                "resting",
                "спит",
            )
            if _should_sleep:
                from app.services.npc.decision_hub import PROACTIVE_INTENTS

                for _p_intent in PROACTIVE_INTENTS:
                    _p_key = getattr(_p_intent, "value", _p_intent)
                    _all_modifiers[_p_key] = _all_modifiers.get(_p_key, 0.0) - 10.0
                _all_modifiers["flee"] = _all_modifiers.get("flee", 0.0) - 10.0

            # Phase 4.5 (Фаза A, P0): Temporal Validation — УДАЛЁНА целиком.
            # Легаси-читатель list[dict] из active_commitments конфликтовал с
            # каноничным CommitmentRegistry (S215/ADR-O-363, dict[npc_id →
            # commitment_dict]): итерация dict перебирала ключи, а after
            # удаления писателя (Phase 5.5) источник _npc_tc исчез.
            # Валидация/эволюция обязательств — обязанность CommitmentRegistry
            # и S203.x-исполнителей; TemporalSpec-домен остаётся для их
            # будущей интеграции (не легаси-веткой в редюсере).

            # P3d (санкция Мастера): транспорт перцептивного вывода → utility.
            # Снимки внимания этого наблюдателя → cognition_modifiers для
            # compute ЭТОГО же тика (Закон 3.1: свежесть). Producer pure,
            # OFF → {} (no-op); ключи — существующие интенты, ±0.5-санкция.
            from app.services.npc.attention_reflex import produce_cognition_modifiers

            _cognition_mods = produce_cognition_modifiers(
                [_s for _s in _pass.cognition_snapshots if _s.get("observer_id") == npc_id],
                drives=dict(getattr(_effective_drives, "values", {}) or {}),  # noqa: ENIGMA002
            )

            # P3d (санкция Мастера): транспорт перцептивного вывода → utility.
            # Снимки внимания ЭТОГО наблюдателя → cognition_modifiers для
            # compute ЭТОГО тика; характер — пирамида драйвов L3 (не
            # профессия; формульные веса ∈ [0,1] → санкция ±0.5 недостижима).
            from app.services.npc.attention_reflex import produce_cognition_modifiers

            _cognition_mods = produce_cognition_modifiers(
                [_s for _s in _pass.cognition_snapshots if _s.get("observer_id") == npc_id],
                drives=dict(getattr(_effective_drives, "values", {}) or {}),  # noqa: ENIGMA002
            )

            # KERNEL-ISOLATION: DecisionHub получает deterministic RNG через единую фабрику.
            _rng = KernelRNG(tick=state.tick_id, npc_id=npc_id, salt="decision_hub")
            _all_npc_ids = [n.get("npc_id") for n in state.all_npcs_raw if n.get("npc_id")]

            # ADR-O-366: OpportunityProducer (DEBT-OPP-PRODUCER fix).
            # Phase 1: proximity proxy for player_attention; real distance
            # from SpatialQueryService; real allies from EpistemicContext
            # (subjective, per ENIGMA Invariant V); weapon=False (Phase 2).
            # INVARIANT: producer builds DATA only — no Intent/score/unlocked.
            from app.services.economy.opportunity_engine import OpportunityContext as _OppCtx

            _opp_dist = state.spatial_query.distance_player(npc_id) if state.spatial_query else 999.0
            _opp_att = max(0.0, min(1.0, 1.0 - _opp_dist / _OPP_ATTENTION_RANGE_M))
            _opp_allies = len(getattr(_epistemic_ctx, "perceived_allies", ())) if _epistemic_ctx else 0
            # ADR-O-378 (G2 v1, b1′ producer-facts): производный факт доступности
            # оружия из замороженного снапшота тика. Пустая карта (флаг OFF или
            # оружия в сцене нет) -> False, байт-идентично легаси-литералу.
            # DecisionHub остаётся object-agnostic: факт приходит данными.
            # ADR-O-378: поле ЗАЯВЛЕНО в TickState (tick.py, P2) и заполняется
            # оркестратором (P4); getattr-гвард (вставка параллельной сессии)
            # оставлен как защита частичного отката P3-без-P2: отсутствует =
            # оружие недоступно (консервативно).
            _weapon_access_fact = bool(
                getattr(state, "affordance_facts_map", {}).get(npc_id, False)  # noqa: ENIGMA002
            )
            # ADR-O-410 (G3 Этап 2): объектная цель воли из preloaded-карты
            # (getattr-гвард по прецеденту weapon_access — частичный откат
            # P17-без-P16 консервативен: цели нет).
            _steal_target_fact = getattr(state, "object_target_map", {}).get(  # noqa: ENIGMA002
                npc_id
            )
            _opp_ctx = _OppCtx(
                player_attention=_opp_att,
                distance=_opp_dist,
                weapon_access=_weapon_access_fact,
                allies=_opp_allies,
                steal_target=_steal_target_fact,
            )
            # [HOTFIX-FOR-ADR-O-366, санкция Мастера W2, DIAGNOSTIC_PROBE_CRASH]:
            # TickState не несёт will_state (DTO Registry §11; воля живёт per-NPC
            # в psyche). Зонд обязан быть менее хрупким, чем наблюдаемый код
            # (DIAG-PROBE-SAFETY): деградирует до None до проброса поля владельцем ADR.
            _opp_will_state = getattr(state, "will_state", None)  # noqa: ENIGMA002
            _opp_will = (
                _opp_will_state.value
                if _opp_will_state is not None and hasattr(_opp_will_state, "value")
                else str(_opp_will_state)
            )
            logger.debug(
                f"[DIAG-OPP] npc={npc_id} will={_opp_will} dist={_opp_dist:.1f} att={_opp_att:.2f} allies={_opp_allies}"
            )
            # R2 (CCH-15 P1): NeedLevel → need_modifiers → DecisionHub utility.
            # Принцип 4: NeedLevel — давление потребности, не влюблённость.
            # Модулирует score (искривляет utility), не приказывает.
            # CALIBRATION_CANDIDATE: веса — placeholder, калибровка в Lab.
            _need_modifiers: Optional[Dict[str, float]] = None
            try:
                from app.services.social.relationship_state_store import (
                    RelationshipStateStore,
                )

                _need_levels = RelationshipStateStore.get_need_levels(state.scene_state, npc_id)
                _need_modifiers = {}
                # intimacy → seek_ally / talk / approach (принцип 1: раздельные потребности)
                _intimacy = _need_levels.get("intimacy")
                if _intimacy and _intimacy.current_intensity > 0.0:
                    _int = _intimacy.current_intensity
                    _need_modifiers["seek_ally"] = _need_modifiers.get("seek_ally", 0.0) + _int * 0.5
                    _need_modifiers["talk"] = _need_modifiers.get("talk", 0.0) + _int * 0.3
                    _need_modifiers["approach"] = _need_modifiers.get("approach", 0.0) + _int * 0.2
                # sexual → approach (телесная близость; принцип 5: без эксклюзивности)
                _sexual = _need_levels.get("sexual")
                if _sexual and _sexual.current_intensity > 0.0:
                    _need_modifiers["approach"] = _need_modifiers.get("approach", 0.0) + _sexual.current_intensity * 0.4
                if not _need_modifiers:
                    _need_modifiers = None
            except Exception as _need_err:
                logger.warning(f"[NEED_MODIFIERS] failed to read NeedLevel for {npc_id}: {_need_err}")
                _need_modifiers = None
            # E0: Autonomous Social Impulse — LifeEngine needs["social_urge"] → need_modifiers["talk"]
            # Источник: npc["needs"]["social_urge"] ∈ [0..1] (LifeEngine._tick_needs, production).
            # Растёт на _NEED_DECAY_PER_TICK каждый тик, гасится "socializing" активностью.
            # Мост: need_modifiers["talk"] → compute → apply_modifiers → scores["talk"].
            # НЕ двойной учёт: movement (Phase 0) = opportunity (proximity);
            # scoring (Phase 5) = decision (want to talk). Ортогональные фазы.
            # Вес 0.3 = parity с intimacy * 0.3 (существующий паттерн bridge→modifier).
            try:
                _npc_raw_e0 = next((n for n in state.all_npcs_raw if n.get("npc_id") == npc_id), None)
                if _npc_raw_e0 is not None:
                    _su_e0 = _npc_raw_e0.get("needs", {}).get("social_urge", 0.0)
                    _su_e0 = float(_su_e0) if _su_e0 else 0.0
                    if _su_e0 > 0.0:
                        if _need_modifiers is None:
                            _need_modifiers = {}
                        _need_modifiers["talk"] = _need_modifiers.get("talk", 0.0) + _su_e0 * 0.3
            except Exception as _e0_su:
                logger.debug(f"[E0_SOCIAL_URGE] fallback for {npc_id}: {_e0_su}")
            # MEM-3 (F5): npc_memory_modifiers — оживление MEM-D28.
            # memory_manager.get_weights_for_decision возвращает recent_pressure
            # per target. Если NPC имеет травматический опыт с конкретным target
            # (target_id в EventMemory), recent_pressure > 0 → boost flee,
            # suppress approach. Pressure deforms, not commands (ADR-O-391).
            _npc_memory_modifiers: Optional[Dict[str, float]] = None
            try:
                _mm = _lg_la(state, "memory_manager", None)
                if _mm is not None:
                    _all_tgt_ids = [
                        n.get("npc_id") for n in state.all_npcs_raw if n.get("npc_id") and n.get("npc_id") != npc_id
                    ]
                    if _all_tgt_ids:
                        _mem_weights = _mm.get_weights_for_decision(state.campaign_id, npc_id, _all_tgt_ids)
                        _total_pressure = 0.0
                        for _tid, _w in _mem_weights.items():
                            _total_pressure += _w.get("recent_pressure", 0.0)
                        if _total_pressure > 0.01:
                            _npc_memory_modifiers = {
                                "flee": min(_total_pressure * 0.01, 0.5),
                                "approach": -min(_total_pressure * 0.01, 0.3),
                            }
            except Exception as _mem_err:
                logger.warning(f"[MEM-3] npc_memory_modifiers failed for {npc_id}: {_mem_err}")

            # FIX-K23 (DIAG138a): одноразовые импульсы диалога -> utility.
            # Прецедент MEM-3 выше: давление искривляет, не приказывает.
            _k23_mods = None
            try:
                from app.services.npc.dialogue_impulse import get_dialogue_impulse_registry

                _k23_mods = get_dialogue_impulse_registry().drain(state.campaign_id, npc_id)
            except Exception as _k23_err:
                logger.warning("[K23-IMPULSE] drain failed for %s: %s", npc_id, _k23_err)
            if _k23_mods:
                if _npc_memory_modifiers:
                    _k23_merged = dict(_npc_memory_modifiers)
                    for _k23_iv, _k23_w in _k23_mods.items():
                        _k23_merged[_k23_iv] = round(_k23_merged.get(_k23_iv, 0.0) + _k23_w, 4)
                    _npc_memory_modifiers = _k23_merged
                else:
                    _npc_memory_modifiers = _k23_mods
                logger.info("[K23-IMPULSE] applied for %s: %s", npc_id, _k23_mods)

            # LIFE-1 (ADR-O-455, Этап 3): вес слова — активные GLC деформируют
            # utility через Modifier Contract (давление, не приказ; OFF = None).
            _commitment_mods = None
            try:
                from app.services.npc.commitment_resolver import commitment_utility_modifiers

                _commitment_mods = commitment_utility_modifiers(_npc_dict_for_write or {})
            except Exception as _glc_err:
                logger.warning("[GLC-READ] commitment modifiers failed for %s: %s", npc_id, _glc_err)

            decision = DecisionHub(rng=_rng).compute(
                state=state_l2,
                personality=profile_l0,
                effective_drives=_effective_drives,
                event=_event_for_interp,
                identity=_identity,
                eco_modifiers=_all_modifiers or None,
                social_modifiers=_social_mods or None,
                reputation_modifiers=_rep_modifiers_for_hub,
                drive_modifiers=_drive_modifiers_for_hub or None,
                reflex_constraints=_reflex_constraints,
                topic=_topic,
                decision_ctx=_decision_ctx,
                spatial_query=state.spatial_query,
                all_npc_ids=_all_npc_ids,
                pending_response_target=_response_target,  # S129: Bridge 7
                relationship_store=state.relationship_store,  # S135: SSOT
                campaign_id=state.campaign_id,  # S135: SSOT
                epistemic_modifiers=_epistemic_modifiers,  # S189: ADR-O-354/355
                causal_modifiers=_causal_modifiers,  # R5: ADR среза CS2
                causal_addressee=_causal_addressee,  # 2b-ii: причина→адресат→действие
                cognition_modifiers=_cognition_mods,  # P3d: внимание→utility (санкция)
                need_modifiers=_need_modifiers,  # R2 (CCH-15 P1): NeedLevel→utility
                npc_memory_modifiers=_npc_memory_modifiers,  # MEM-3 (F5): memory→utility
                commitment_modifiers=_commitment_mods,  # LIFE-1 (ADR-O-455): GLC→utility
                epistemic_context=_epistemic_ctx,  # S197: Causal Provenance
                opportunity_ctx=_opp_ctx,  # ADR-O-366: DEBT-OPP-PRODUCER
            )

            # Phase 5.5 (Фаза A, P0): Temporal Commitment — УДАЛЁН.
            # Легаси-писатель list[dict] в active_commitments конфликтовал
            # с каноничным CommitmentRegistry (S215, ADR-O-363, dict[npc_id →
            # commitment_dict], COMMITMENT_REGISTRY_ENABLED=True):
            # setdefault(npc_id, []).append поверх dict реестра → AttributeError
            # → TICK_CRASH → фазы 6-10 мертвы. Владение обязательствами
            # унифицировано за реестром; TemporalSpec-слой — домен, его
            # интеграция — будущий S203.x, не легаси-ветка.

            _evt_type = getattr(_npc_hub_event, "event_type", "unknown")
            logger.info(
                f"[DECISION_HUB] {npc_id}: intent=Intent.{decision.intent.value} score={decision.score:.3f} event={_evt_type}"
            )

            # V8-SOC-5 FIX: Накопление idle_pressure
            _key = (state.campaign_id, npc_id)
            _current_pressure = state.idle_pressure_map.get(_key, 0.0)
            _intent_val = decision.intent.value if decision.intent else "none"
            if decision.intent and _intent_val != "idle":
                _pressure_delta = decision.score * IDLE_PRESSURE_ACCUM_RATE
            else:
                _pressure_delta = -_current_pressure * IDLE_PRESSURE_DECAY_RATE
            _new_pressure = max(0.0, min(1.0, _current_pressure + _pressure_delta))
            _idle_pressure_updates[_key] = _new_pressure

            _is_move_command = False
            if _npc_hub_event:
                _payload = getattr(_npc_hub_event, "payload", {})  # noqa: ENIGMA002
                if isinstance(_payload, dict) and _payload.get("semantic_action") == "MOVE":
                    _target_ref = _payload.get("target_reference", "").lower()
                    npc_name = _npc_dict_for_write.get("name", "").lower()
                    npc_id_lower = npc_id.lower()
                    _name_words = [w for w in npc_name.split() if len(w) >= 3]
                    if _target_ref in ("player", ""):
                        _is_move_command = True
                    elif (
                        _target_ref in npc_name
                        or _target_ref in npc_id_lower
                        or any(_target_ref in w or w in _target_ref for w in _name_words)
                    ):
                        _is_move_command = True

            if _is_move_command and decision.intent.value != "approach":
                import dataclasses

                new_result = dataclasses.replace(decision.decision, intent=Intent.APPROACH, intent_target="player")
                decision = dataclasses.replace(decision, decision=new_result)

            if decision.communication is not None:
                communication_intents.append(decision.communication)
                import os as _b4diag_os

                if _b4diag_os.environ.get("B4_PROP_DIAG"):
                    logger.info(
                        "[B4_PROP] stage=pipeline_append speaker=%s prop=%r",
                        getattr(decision.communication, "speaker", "?"),
                        _lg_la(decision.communication, "proposition", None),
                    )

            _intent_value = decision.intent.value if decision.intent else ""

            if _intent_value not in {
                "approach",
                "flee",
                "seek_ally",
                "offer_job",
                "request_service",
                "call_for_help",
                "spread_rumor",
                "block_path",
                "ambush",
                "talk",
                "change_role",
            }:
                if _is_move_command:
                    _intent_value = "approach"
                    decision.decision.intent_target = "player"

            _MOVE_INTENTS = {
                "approach",
                "flee",
                "seek_ally",
                "offer_job",
                "request_service",
                "call_for_help",
                "spread_rumor",
                "block_path",
                "ambush",
                "change_role",
            }  # V8-SOC-8 FIX: убран "talk"
            # S-143 FIX: Sleep non-interruptible. Если NPC спит, блокируем реактивные движения.
            _current_routine = _npc_dict_for_write.get("routine", {})

            if _intent_value == "attack":
                # INV-PLAYER-AUTHORSHIP (мини-ADR F1, уровень 2): attack-фабрика
                # обходит _build_communication — симметричный гвард creation-time.
                from app.domain.control_source import ControlSource, resolve_control_source

                if resolve_control_source(npc_id) is not ControlSource.NPC_DECISION:
                    logger.info(
                        f"[INV-PLAYER-AUTHORSHIP] attack-factory: speaker={npc_id!r} "
                        f"автономный attack-CommunicationIntent запрещён "
                        f"(control_source={resolve_control_source(npc_id).value})"
                    )
                else:
                    from app.domain.communication import CommunicationIntent, ExposureLevel

                    _emotion_raw = getattr(state_l2, "emotion", "angry")
                    _attack_emotion = getattr(_emotion_raw, "value", _emotion_raw)
                    _attack_intent = CommunicationIntent(
                        speaker=npc_id,
                        audience=decision.intent_target or "player",
                        topic="attack",
                        intent_type="attack",
                        emotional_state=_attack_emotion,
                        exposure_level=ExposureLevel.from_semantic("shout"),
                        semantic_action="ATTACK",
                        target_id=decision.intent_target or "player",
                    )
                    communication_intents.append(_attack_intent)
            else:
                # BUG-CORE-005 FIX: Добавлена else-ветвь для всех movement-capable intents (approach, flee, и т.д.).
                # Ранее не-спящие NPC с intent=approach/flee/seek_ally просто дропали movement_intent.
                # SLEEP_FIX_V3 #2: reactive SLEEP_GUARD проверяет _should_sleep
                # (вычислен выше в V3-1), а не routine["current"]. NPC в transit
                # тоже защищён от реактивных движений.
                # FIX-EC-3: Target-обязательный intent без резолвнутой цели
                # (пустая комната: TRADE/TALK в city_gate кроме player-стаба)
                # ронял тик валидатором npc_state:878 ("TALK without target").
                # Деградация в observe — тот же паттерн, что SLEEP_GUARD ниже.
                if (
                    _intent_value in ("talk", "trade", "warn", "accuse", "praise", "blackmail")
                    and not decision.intent_target
                ):
                    logger.warning(
                        f"[INTENT_DEGRADE] npc={npc_id}: {_intent_value} без цели (пустая комната) → observe"
                    )
                    _intent_value = "observe"
                    import dataclasses

                    # X1: веточный импорт удалён (создавал локальную тень Intent
                    # для всей run() → UnboundLocalError на MOVE-command ветке).
                    # Канонический источник — модульный импорт (голова файла).
                    decision = dataclasses.replace(
                        decision,
                        decision=dataclasses.replace(decision.decision, intent=Intent.OBSERVE, intent_target=None),
                    )

                if _intent_value in _MOVE_INTENTS and _should_sleep:
                    logger.info(
                        f"[SLEEP_GUARD] npc={npc_id} scheduled=sleeping, blocking reactive movement={_intent_value}"
                    )
                    _intent_value = "idle"
                    import dataclasses

                    # X1: веточный импорт удалён (вторая тень, см. вхождение 1)
                    decision = dataclasses.replace(
                        decision, decision=dataclasses.replace(decision.decision, intent=Intent.IDLE)
                    )

                if _intent_value in _MOVE_INTENTS:
                    _movement = _resolve_reactive_movement(
                        npc_id=npc_id,
                        intent=_intent_value,
                        intent_target=decision.intent_target or "player",
                        scene_state=state.scene_state,  # S266-PR2: чистый читатель; изоляция — Сайт 1 (TickState)
                        location_id=state.scene_state.get("location_id", ""),
                        spatial_service=state.spatial_service,
                        spatial_query=state.spatial_query,
                        drf_ctx=_npc_drf_ctx,
                    )
                    if not _movement:
                        # S-КАУЗ FIX-8: proactive-цель не создаётся, пока NPC в живом
                        # не-proactive транзите (иначе RELOCATE рвёт relocations каждые
                        # 1-2 тика — ТЗ FIX-8). Причина — поле reason записи traversal
                        # (semantic_relocation:{intent.reason}); защита обобщённая:
                        # все не-proactive причины (schedule/need_driven/exploration).
                        _active_trav = (state.scene_state.get("active_traversals") or {}).get(npc_id)
                        _trav_blocks_proactive = (
                            isinstance(_active_trav, dict)
                            and _active_trav.get("status") == "MOVING"
                            and "proactive_" not in str(_active_trav.get("reason", ""))
                        )
                        if _trav_blocks_proactive:
                            logger.debug(
                                f"[PROACTIVE_DEFER] npc={npc_id} intent={_intent_value} "
                                f"busy_target={(_active_trav or {}).get('target_node')} "
                                f"busy_reason={(_active_trav or {}).get('reason', '')}"
                            )
                        if state.spatial_service and not _trav_blocks_proactive:
                            try:
                                _target_node = _resolve_proactive_target(
                                    intent_value=_intent_value,
                                    npc_id=npc_id,
                                    intent_target=decision.intent_target,
                                    scene_state=state.scene_state,  # S266-PR2: чистый читатель; изоляция — Сайт 1 (TickState)
                                    spatial_service=state.spatial_service,
                                    location_id=state.scene_state.get("location_id", ""),
                                )
                                logger.debug(
                                    f"[PROACTIVE_MOVE] npc={npc_id} intent={_intent_value} target_node={_target_node}"
                                )
                                if _target_node:
                                    from app.domain.movement import MacroMovementGoal

                                    _movement = MacroMovementGoal(
                                        actor_id=npc_id,
                                        target_node_id=_target_node,
                                        reason=f"proactive_{_intent_value}",
                                        intent_type=_intent_value,
                                        body_capabilities=state_l2.body_capabilities,
                                    )
                            except Exception as _e:
                                logger.exception(f"[PROACTIVE_MOVE_ERROR] npc={npc_id} intent={_intent_value}: {_e}")
                        elif _trav_blocks_proactive:
                            logger.debug(
                                f"[PROACTIVE_MOVE_SKIP] npc={npc_id} intent={_intent_value} reason=traversal_fix8_defer"
                            )
                        else:
                            logger.warning(
                                f"[PROACTIVE_MOVE_SKIP] npc={npc_id} intent={_intent_value} reason=spatial_service is None"
                            )
                    if _movement:
                        movement_intents.append(_movement)

            _ensure_direct_player_reply(
                state,
                npc_id,
                state_l2,
                communication_intents,
            )

            # S1 FIX (Pure Reducer): Сборка npc_deltas напрямую из DecisionResult.
            # StateApplicator удалён из ядра. Мутация relationship_store и l1_chronicle
            # будет выполнена TickOrchestrator'ом при применении TickMutation.

            # [GC-I01-E1b] Завершение S1: решение -> NPCState.intent через дельту.
            # Вне if decision.deltas: решение существует даже без дельт.
            # Тик = state.tick_id (тот же штамп, что у TraitDriftEvent ниже).
            from app.models.state_delta import (
                StateDeltas,  # [GC-I01-E1b-fix1] локальный импорт (прецедент attack-ветки)
            )

            npc_deltas.append(
                StateDeltas(
                    npc_id=npc_id,
                    intent=decision.intent,
                    target=decision.intent_target,
                    intent_tick=state.tick_id,
                    source="decision_hub",
                )
            )

            # TODO (Фаза 2 / Эпоха 7): Интеграция ResolutionEngine.
            # Здесь будет вызов ResolutionEngine().resolve(state, profile, expected_success)
            # и передача ResolutionOutcome в формирование TickMutation (вместо applicator.apply).
            if decision.deltas:
                npc_deltas.extend(decision.deltas)
                # Генерируем L1-событие для этого NPC, так как у него есть дельта (Causal Provenance)
                from app.domain.identity_events import TraitDriftEvent

                _l1_events.append(
                    TraitDriftEvent(
                        tick_id=state.tick_id,
                        target_id=npc_id,
                        source_id="world_tick",
                        effect_value=0.0,
                        observation_weight=0.1,
                    )
                )

            # S189: Сохраняем scores_trace для SUPERBOX-005
            _scores_trace_map[npc_id] = decision.decision.scores_trace

            # Сборка memory_events для отложенного применения
            try:
                _mem_evt = create_memory_event(
                    memory_manager=None,  # NpcTickPipeline — pure reducer, MemoryManager применяется в Фазе 3
                    state_l2=state_l2,  # Используем pre-decision state
                    decision=decision,
                    npc_id=npc_id,
                    hub_event=_event_for_interp,
                    player_target_id=state.player_target_id or decision.intent_target or "",
                    player_text=state.raw_input,
                    scene_state=state.scene_state,  # S266-PR2: чистый читатель; изоляция — Сайт 1 (TickState)
                    campaign_id=state.campaign_id,
                    event_tick=state.tick_id,
                )
                if _mem_evt:
                    memory_events.append(_mem_evt)
            except Exception as e:
                logger.warning(f"[MEMORY_EVENT] create_memory_event failed for {npc_id}: {e}")

        # CognitionContext v0 (P3d): проход внимания ПЕРЕНЕСЁН в начало Фазы 5 —
        # cognition_modifiers обязаны быть СВЕЖИМИ в compute этого же тика
        # (Закон 3.1: Stale Cognition = баг). Дельты/orient/снимки — те же.

        # INV-PLAYER-AUTHORSHIP (мини-ADR F1, уровень 3): детектор на границе
        # формирования мутации. Ловит ЛЮБОЙ путь рождения авторского акта
        # аватара в reducer'е: известные фабрики загвардены (уровни 1-2),
        # будущие — падают ЗДЕСЬ громко (ADR-INV-DEF), не тихим удалением.
        from app.domain.control_source import ControlSource, resolve_control_source
        from app.errors import SimulationIntegrityError

        _ghost_authors = [
            getattr(_ci, "speaker", "")  # noqa: ENIGMA002
            for _ci in communication_intents
            if resolve_control_source(getattr(_ci, "speaker", "")) is not ControlSource.NPC_DECISION  # noqa: ENIGMA002
        ]
        if _ghost_authors:
            raise SimulationIntegrityError(
                invariant_id="INV-PLAYER-AUTHORSHIP",
                message=(
                    "Autonomous decision pipeline attempted to author player action: "
                    f"communication_intents speakers={_ghost_authors}. "
                    "Player authorship belongs to player-input pipeline only."
                ),
                suspect_files=[
                    "backend/app/services/npc/npc_tick_pipeline.py",
                    "backend/app/services/npc/decision_hub.py",
                ],
                file=__file__,
                line=1098,
            )
        return TickMutation(
            npc_deltas=npc_deltas,
            communication_intents=communication_intents,
            movement_intents=movement_intents,
            l1_drift_events=_l1_events,
            memory_events=memory_events,
            idle_pressure_updates=_idle_pressure_updates,  # V8-SOC-5 FIX
            scores_trace_map=_scores_trace_map,  # S189: SUPERBOX-005
            attention_states_delta=_attention_delta,  # CognitionContext v0 (P2)
            orient_scene_changes=_orient_changes,  # CognitionContext v0 (P2)
            cognition_snapshots=list(_pass.cognition_snapshots),  # P3c-3 (DATA-only)
        )


# ── Константы ──────────────────────────────────────────────────────────────────

BASE_IMPORTANCE: dict[str, float] = {
    "TALK": 0.6,
    "TRADE": 0.7,
    "HELP": 0.8,
    "ATTACK": 0.9,
    "FLEE": 0.8,
    "GIVE": 0.5,
    "ASK": 0.5,
    "THREATEN": 0.85,
    "OBSERVE": 0.3,
}


# ── Session reset ─────────────────────────────────────────────────────────────
# ── ConditionEngine ───────────────────────────────────────────────────────────

# ── Temporary drives aging ───────────────────────────────────────────────────

# ── Reaction resolver ────────────────────────────────────────────────────────

# ── Memory event creation ───────────────────────────────────────────────────


def apply_perception_memory(
    memory_manager: Any,
    state_l2: Any,
    hub_event: Any,
    npc_id: str,
    player_target_id: str,
    player_text: str,
    campaign_id: str,
    spatial_query: Optional[Any] = None,
    *,
    # A10 (ADR-O-399): время события — от ИСТОЧНИКА (тик восприятия);
    # перцептивный DTO в шину не проходит, штамп шины его не добьёт
    event_tick: int,
) -> Any:
    """ФАЗА 3 (§3.1): Запись восприятия события в память NPC ДО DecisionHub.

    DecisionHub должен видеть СВЕЖИЙ state — NPC помнит что произошло (Устав §3.1, §7.7).
    Важно: не использует decision — он ещё не принят.
    Возвращает обновлённый state_l2.
    """
    from app.domain.events import EventDTO

    _evt_type = hub_event.event_type if hub_event else ""
    _evt_actor = hub_event.actor_id or "player" if hub_event else "player"
    _has_target = bool(player_target_id)

    # Базовая важность по типу события — без decision (ещё не принято)
    _importance = 0.4
    if _evt_type in ("npc_interacts_npc", "npc_proximity_close"):
        _importance = 0.6
    elif _evt_type == "player_interacts" and _has_target:
        _importance = 0.5

    _summary = (
        f"{_evt_actor} → {player_target_id}: {player_text[:60]}" if _has_target else f"{_evt_actor}: {player_text[:60]}"
    )
    _emotion = getattr(state_l2.emotion, "value", "neutral") if state_l2.emotion else "neutral"

    _evt_dto = EventDTO.create(
        event_type=_evt_type,
        source=_evt_actor,
        payload={
            "npc_id": npc_id,
            "target_id": player_target_id,
            "action_type": "perception",
            "emotion_tag": _emotion,
            "summary": _summary,
            "importance": _importance,
            "npc_stress": getattr(state_l2, "stress", 0.0),
            "event_tick": int(event_tick),
        },
        persistence_level="working",
    )
    # ADR-TZ09-1: NpcTickPipeline.run() — pure reducer. I/O запрещено.
    # Возвращаем EventDTO для отложенного применения в pipeline_runner.py (Фаза 3).
    return _evt_dto


def create_memory_event(
    memory_manager: Any,
    state_l2: Any,
    decision: Any,
    npc_id: str,
    hub_event: Any,
    player_target_id: str,
    player_text: str,
    scene_state: Dict[str, Any],
    campaign_id: str,
    spatial_query: Optional[Any] = None,
    *,
    # A10 (ADR-O-399): источник штампует сам (перцептивный DTO в шину не идёт)
    event_tick: int,
) -> Any:
    """ФАЗА 1: NPC становятся живыми — запоминаем взаимодействия.

    Вычисляет importance, создаёт EventDTO, применяет через MemoryManager.
    Возвращает обновлённый state_l2 (память может его мутировать).
    """
    from app.domain.events import EventDTO

    _evt_type = hub_event.event_type if hub_event else ""
    _evt_actor = hub_event.actor_id or "player" if hub_event else "player"
    _evt_target = player_target_id or ""
    _intent_val = getattr(decision.intent, "value", "") if decision.intent else ""  # noqa: ENIGMA002
    _intent_upper = _intent_val.upper() if _intent_val else ""
    _has_target = bool(_evt_target)
    # WORD-THEFT FIX A1: само-событие (actor == target — NPC «слышит» собственную
    # реплику; след двойной публикации npc_spoke) в память не пишется: иначе
    # recall под собственный target_id возвращает само-пару, и dialogue_executor
    # подаёт её модели как «воспоминание» — источник эха собственных фраз.
    if _has_target and _evt_actor == _evt_target:
        # HOTFIX: контракт create_memory_event — EventDTO | None (см. :1672-1673
        # и потребителя pipeline_runner.py:262 _mem_evt.payload). state_l2 здесь
        # ломал Фазу 3: AttributeError 'NPCState' object has no attribute
        # 'payload' на каждом тике. None = «событие не пишется», как в
        # штатном None-пути при _importance is None.
        return None

    _importance = None
    _summary = ""

    # ADR-013: Деградационный шлюз v2 -> v1 — вычисляем ДО ветвления
    # Иначе _legacy_d не определена в третьем elif → UnboundLocalError → память мертва
    _legacy_d = LegacyStateDeltaAdapter.collapse(decision.deltas)

    if _evt_type in ("npc_interacts_npc", "npc_proximity_close"):
        _summary = f"{_evt_actor} → {_evt_target}: {_intent_val}"
        _importance = 0.6
    elif _evt_type == "player_interacts" and _has_target:
        _summary = f"{_evt_actor} → {_evt_target}: {player_text[:60]}"
        _base = BASE_IMPORTANCE.get(_intent_upper, 0.4)
        _emotion_boost = min(abs(_legacy_d.emotion_delta) / 5.0, 1.0) * 0.3
        _importance = min(_base + _emotion_boost, 1.0)
    elif _has_target and _intent_upper in (
        "TALK",
        "TRADE",
        "HELP",
        "ATTACK",
        "FLEE",
        "GIVE",
        "ASK",
        "THREATEN",
    ):
        # WORD-THEFT FIX A2: хвост не из player_text, когда текста хода
        # игрока нет (NPC-ход): AG1-D7 fallback мёртв — «actor → target: »
        # всегда truthy, or не срабатывает. Берём цепочку из события.
        _pl = _lg_la(hub_event, "payload", {}) or {}
        _tail = player_text[:60].strip() or (
            _pl.get("summary")
            or _pl.get("raw_input")
            or _pl.get("content")
            or _pl.get("text")
            or f"[{_evt_type}] {_intent_val or 'событие'}"
        )
        _summary = f"{_evt_actor} → {_evt_target}: {_tail}"
        _base = BASE_IMPORTANCE.get(_intent_upper, 0.0)
        _emotion_boost = min(abs(_legacy_d.emotion_delta) / 5.0, 1.0) * 0.3
        _importance = min(_base + _emotion_boost, 1.0)

    if _importance is not None:
        # AG1-D7: третья ветка (NPC-интенты TALK/...) строила summary из
        # player_text — поля хода игрока, которого в NPC-ходе нет:
        # «actor → player: » с пустым хвостом при imp=0.8. Fallback-цепочка
        # по событию (Шаг 4) + дефолт-тип (Шаг 4.5) — хвост не пустеет:
        _summary = _summary or (
            hub_event.payload.get("summary")
            or hub_event.payload.get("raw_input")
            or hub_event.payload.get("content")
            or hub_event.payload.get("text")
            or f"[{_evt_type}] {_evt_actor}"
        )
        _emotion = getattr(state_l2.emotion, "value", "neutral") if state_l2.emotion else "neutral"
        _evt_dto = EventDTO.create(
            event_type=_evt_type,
            source=_evt_actor,
            payload={
                "npc_id": npc_id,
                "target_id": _evt_target,
                "action_type": _intent_upper,
                "emotion_tag": _emotion,
                "summary": _summary,
                "importance": _importance,
                "npc_stress": getattr(state_l2, "stress", 0.0),
                "event_tick": int(event_tick),
                "scene_state": scene_state,
            },
            persistence_level="session",
        )
        # S186 FIX: Pure Reducer. MemoryManager.apply() вызывается в pipeline_runner.py (Фаза 3).
        # Здесь только создаём EventDTO для отложенного применения.
        return _evt_dto
    return None


# ── Verbalization context builder ───────────────────────────────────────────


# TODO: EXPRESSION LAYER (ADR-TZ05-1). Функция временно размещена здесь, но не является частью симуляционного ядра.
# Подлежит переносу в DM/LLM verbalization слой и переписыванию на observed_state вместо state_for_llm.
# В execution path (run_npc_pipeline) вызов удалён.
def build_verbalization_context(
    memory_manager: Any,
    profile_l0: Any,
    state_for_llm: Any,
    intent_value: str,
    intent_target: Optional[str],
    hub_event: Any,
    raw_input: str,
    campaign_id: str = "",
    topic: str = "",
    dominant_drive: str = "neutral",
    redirect_magnitude: float = 0.0,
) -> Any:
    """Упаковка данных NPC в VerbalizationContext для LLM-промпта."""
    from app.services.verbalization.state_interpreter import StateInterpreter
    from app.services.verbalization.verbalization_context import (
        VerbalizationContext,
        generate_emotional_nuance,
    )

    # ADR-139: drives из runtime canonical (state), НЕ из frozen profile.
    # profile_l0.drives_base = seed (Layer 1). state.drives_runtime = current (Layer 2).
    # DecisionHub должен видеть ТЕКУЩИЕ драйвы (с учётом мутаций), не seed.
    # ИСПРАВЛЕНО: аргумент называется state_for_llm, не state. NameError на `state`.
    # ADR-O-208: L3-P2. VerbalizationContext использует эфемерную проекцию (L3).
    _ed = (
        state_for_llm.effective_drives_map.get(profile_l0.id)  # noqa: ENIGMA001  # None = валидное отсутствие данных, не failure
        if hasattr(state_for_llm, "effective_drives_map")
        else None
    )  # noqa: ENIGMA001
    _drives_raw = _ed.values if _ed else profile_l0.drives_base
    if isinstance(_drives_raw, dict) and _drives_raw:
        _dominant_drive = max(_drives_raw.items(), key=lambda x: x[1])[0]
    else:
        _dominant_drive = "desire"

    _scene_hint = raw_input[:500].strip() if raw_input else ""
    _interpreter = StateInterpreter()
    _npc_desc = _interpreter.interpret(state_for_llm)  # GAP5 FIX: Витализм — боль и шок перекрывают HP

    # Этап 3.5-3.6 + 5: Recall с поддержкой секретов
    _pressure = memory_manager.get_dialogue_pressure(campaign_id, profile_l0.id) if campaign_id else 0
    _npc_stress = getattr(state_for_llm, "stress", 0.0)
    _recalled = memory_manager.recall(
        state_for_llm.narrative_cache,
        hidden_from_id="player",
        pressure=_pressure,
        npc_stress=_npc_stress,
    )
    _suppressed = memory_manager.get_suppressed_secrets(
        state_for_llm.narrative_cache,
    )

    # Инвариант 2: Намерение → Физика. LLM знает о движении только через этот флаг.
    _movement_intents = {"APPROACH", "FLEE", "RETREAT", "FOLLOW", "PATROL"}
    _is_moving = intent_value in _movement_intents and _interpreter.derive_can_move(
        state_for_llm.posture, state_for_llm.conditions, state_for_llm.effective_hp
    )

    return VerbalizationContext(
        npc_id=profile_l0.id,
        npc_name=profile_l0.name,
        # C3: профессия идёт в промпт раздельно от имени (dossier C3 §4.2)
        occupation=profile_l0.occupation or "",
        tier=profile_l0.tier,
        emotion=state_for_llm.emotion.value,
        will_state=state_for_llm.will_state.value,
        physical_state=_npc_desc.physical_state,  # GAP5 FIX: Витализм
        intent=intent_value,
        intent_target=intent_target,
        topic=topic,
        scene_hint=_scene_hint,
        emotional_nuance=generate_emotional_nuance(state_for_llm, dominant_drive=dominant_drive, redirect_magnitude=redirect_magnitude),
        speech_style=_dominant_drive,
        voice_profile=profile_l0.voice_profile,
        backstory=profile_l0.backstory,
        author_notes=profile_l0.author_notes,
        can_speak=_interpreter.derive_can_speak(state_for_llm.posture, state_for_llm.conditions),
        can_move=_interpreter.derive_can_move(
            state_for_llm.posture, state_for_llm.conditions, state_for_llm.effective_hp
        ),
        # Инвариант 2: LLM не может галлюцинировать движение без TraversalState
        is_moving=_is_moving,
        movement_intent=intent_value if _is_moving else "",
        gender=profile_l0.gender,
        narrative_hints=state_for_llm.narrative_cache,
        recalled_facts=tuple(_recalled),
        suppressed_secrets=tuple(_suppressed),
    )


# ─────────────────────────────────────────────────────────────────────────
# Мост: DecisionResult → MovementIntent (реактивное движение NPC)
# ─────────────────────────────────────────────────────────────────────────


def _resolve_reactive_movement(
    npc_id: str,
    intent: str,
    intent_target: Optional[str],
    scene_state: Dict[str, Any],
    location_id: str,
    spatial_service: Optional[Any] = None,
    spatial_query: Optional[Any] = None,  # ADR-048: Authoritative Spatial Spine
    drf_ctx: Optional[Any] = None,  # DRF: scoped causal execution context (DRFExecutionContext)
) -> Optional["MacroMovementGoal | LocalSteeringGoal"]:
    """Конвертирует пространственный intent в MovementIntent.

    DecisionHub решает ЧТО (approach), эта функция решает КУДА (целевой узел графа).
    MovementEngine потом резолвит узел в {x, y}.

    Поддерживаемые интенты:
    - approach: идёт к intent_target (игрок/NPC) → ближайший к цели узел графа
    - flee: уходит от intent_target → find_furthest_node от позиции угрозы

    ADR-102: Единственный источник графа — SpatialService. load_graph удалён.
    ADR-048: Если передан spatial_query, чтение позиций идёт ТОЛЬКО через него.
    """
    # FIX-PLAYER-AGENCY: аватар игрока не двигается автономно. Реактивный
    # flee для "player" — авто-бегство без ввода: аватар перебегал локации
    # в обход игрок-хода (метаданные локации не обновлялись → камера и
    # сцена расходились). Движение игрока — только через игрок-действия.
    if npc_id == "player":
        return None

    from app.domain.movement import (
        PRIORITY_REACTIVE,
        LocalSteeringGoal,
        MacroMovementGoal,
    )

    # ADR-048: Spatial Authority. Единственный источник пространственной истины.
    # Чтение npc_positions из scene_state ЗАПРЕЩЕНО для decisions (ADR-048 Этап 1).
    def _pos(eid: str) -> Dict[str, Any]:
        if spatial_query:
            return spatial_query.get_entity_position(eid) or {}
        return cast(
            Dict[str, Any],
            scene_state.get("npc_positions", {}).get(eid, {}),
        )

    # Текущий узел NPC
    npc_entry = _pos(npc_id)
    current_node = npc_entry.get("position", "")

    # FIX: Если position пустое (data integrity bug), восстанавливаем из local_position через SpatialService.
    if not current_node and spatial_service:
        _lp = npc_entry.get("local_position", {})
        _x = _lp.get("x")
        _y = _lp.get("y")
        if _x is not None and _y is not None:
            _nearest = spatial_service.get_nearest(zone_id=location_id, origin_xy=(_x, _y))
            if _nearest:
                current_node = getattr(_nearest, "node_id", str(_nearest))
                logger.debug(f"[PIPELINE][NAV] npc={npc_id} recovered current_node={current_node} from xy=({_x},{_y})")

    # ADR-045: Макро-зона цели берется НАПРЯМУЮ из position, без поиска по координатам.
    target_node_id: Optional[str] = None
    _target_id = intent_target or "player"

    if intent == "approach":
        # ADR-048: Игрок внедрен как npc_id="player" (ADR-031), его позиция находится в npc_positions.
        # player_spatial удален. denormalize_id удален.
        target_entry = _pos(_target_id)
        # v2.2 Spatial Ontology: Для approach микро-позиция (local_position) приоритетнее макро-узла (position).
        # Макро-узел игрока может быть "entrance", но его local_position указывает точное место.
        lp = target_entry.get("local_position", {})
        target_x = lp.get("x")
        target_y = lp.get("y")
        target_node_id = None
        logger.debug(
            f"[PIPELINE][NAV] npc={npc_id} target_id={_target_id} player_xy=({target_x},{target_y}) position={target_entry.get('position')}"
        )

        # Путь 1: Точное позиционирование через local_position (предпочтительно)
        if target_x is not None and target_y is not None and spatial_service:
            nearest_ref = spatial_service.get_nearest(zone_id=location_id, origin_xy=(target_x, target_y))
            if nearest_ref:
                target_node_id = getattr(nearest_ref, "node_id", str(nearest_ref))

        # Путь 2: Fallback на макро-узел (если нет spatial_service или координат)
        if not target_node_id:
            target_node_id = target_entry.get("position")

        logger.warning(
            f"[APPROACH_NAV] npc={npc_id} target={_target_id} resolved_node={target_node_id} has_xy={target_x is not None} xy=({target_x},{target_y}) fallback={target_entry.get('position')}"
        )

        if not target_node_id:
            logger.warning(f"[APPROACH_NAV] target={_target_id} not found in npc_positions! Movement blocked.")
            return None

    elif intent == "flee":
        # ADR-048: Единый пространственный авторитет. Игрок внедрен как npc_id="player".
        # player_spatial и denormalize_id удалены.
        target_entry = _pos(_target_id)
        if target_entry:
            lp = target_entry.get("local_position", {})
            threat_x = lp.get("x")
            threat_y = lp.get("y")
        else:
            logger.warning(f"[FLEE_NAV] threat={_target_id} not found in npc_positions! Flee blocked.")
            return None

        if threat_x is not None and threat_y is not None:
            from app.domain.spatial_target import SpatialTargetIntent, SpatialTargetType

            # ADR-O-330: Формируем семантическое намерение убежать (SA-1).
            # Поиск физической цели (макро-узел или микро-позиция) делегирован SpatialTargetResolver.
            flee_intent = SpatialTargetIntent(
                target_type=SpatialTargetType.REGION,
                target_id=None,
                reason="flee",
                confidence=0.9,
                context_ref=_target_id,  # ID угрозы
            )
            return MacroMovementGoal(
                actor_id=npc_id,
                target_intent=flee_intent,
                from_node_id=current_node,
                location_id=location_id,
                reason="reactive:flee",
                intent_type="flee",
                priority=PRIORITY_REACTIVE,
            )
        return None

    # ADR-045: Проверка на нахождение в одной макро-зоне (нормализация префиксов)
    # Строковое несовпадение "main_hall" и "tavern:main_hall" убивало микро-движение
    current_base = current_node.split(":")[-1] if current_node else ""
    target_base = target_node_id.split(":")[-1] if target_node_id else ""

    if target_base and current_base == target_base:
        # Микро-сближение (LOD0). Цель и NPC в одной зоне — идем к локальным координатам.
        target_entry = _pos(_target_id)
        lp = target_entry.get("local_position", {})
        target_x = lp.get("x")
        target_y = lp.get("y")

        if intent == "approach" and target_x is not None and target_y is not None:
            logger.debug(
                f"[TRACE][INTENT_CREATED] npc={npc_id} intent=micro_snap:{intent} target_node={current_node} target_xy=({target_x},{target_y})"
            )
            # Возвращаем канонический current_node для трассировки, сравнение было по базе
            return LocalSteeringGoal(
                actor_id=npc_id,
                local_target_xy=(target_x, target_y),
                reason=f"micro_snap:{intent}",
                priority=PRIORITY_REACTIVE,
            )

        if intent == "flee":
            # Для побега из той же зоны ищем другой узел
            logger.info(f"[PIPELINE][REACTIVE_MOVEMENT][FLEE_MICRO] npc={npc_id} пытается бежать из своей зоны")
        else:
            logger.warning(
                f"[PIPELINE][REACTIVE_MOVEMENT][SKIP] npc={npc_id} already at target macro-zone {current_base}, no local coords"
            )
            return None

    if not target_node_id:
        # Тихий возврат для не-реактивных интентов (seek_ally, offer_job и др.),
        # чтобы они прошли через _resolve_proactive_target без ложного спама.
        return None

    logger.debug(
        f"[PIPELINE][REACTIVE_MOVEMENT][CREATE] npc={npc_id} target_node={target_node_id} from_node={current_node}"
    )
    logger.debug(f"[TRACE][INTENT_CREATED] npc={npc_id} intent=reactive:{intent} target_node={target_node_id}")

    # DRF: Испускаем претензию через scoped контекст (авто-привязка npc_id, tick_id)
    _claim = {
        "source": "reactive_cognition",
        "pressure_type": "SURVIVAL" if intent == "flee" else "SOCIAL",
        "vector": intent,
        "energy": 0.9 if intent == "flee" else 0.6,
        "target_node": target_node_id,
        "half_life": 1.0,
    }
    if drf_ctx is not None:
        drf_ctx.emit(_claim)
    logger.debug(
        f"[DRF_EMIT] source=reactive npc={npc_id} tick={drf_ctx.tick_id if drf_ctx else '?'} vector={intent} ctx_bound={drf_ctx is not None}"
    )
    # Передаём претензию вверх через интент (временный хак до внедрения ctx)
    _goal = MacroMovementGoal(
        actor_id=npc_id,
        target_node_id=target_node_id,
        from_node_id=current_node,
        location_id=location_id,
        reason=f"reactive:{intent}",
        priority=PRIORITY_REACTIVE,
        target_local_xy=(target_x, target_y)  # noqa: ENIGMA001
        if intent == "approach" and target_x is not None and target_y is not None
        else None,
    )
    # Используем легаси-поле для прокидывания тени, чтобы не ломать DTO
    _claims: list = getattr(_goal, "causal_claims", [])  # noqa: ENIGMA002
    if not _claims:
        object.__setattr__(_goal, "causal_claims", _claims)
    _claims.append(_claim)

    return _goal
