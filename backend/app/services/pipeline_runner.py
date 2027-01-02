# -*- coding: utf-8 -*-
"""
Pipeline Runner — Изоляция Pure Reducer (NpcTickPipeline.run) и Commit Bridge.

path: backend/app/services/pipeline_runner.py
Назначение: Выполнение чистого ядра симуляции и перенос результатов в _TickContext.
Зависимости: app.domain.tick, app.services.npc.npc_tick_pipeline, app.services.drf_bus, app.models.npc_state, app.models.state_delta
Основные сущности: build_tick_state, run_pipeline, build_npc_contexts_from_intents
"""

import logging
from typing import Any, Dict, List, Optional

from app.core.loud_getattr import loud_getattr as _lg_la
from app.domain.tick import TickMutation, create_tick_state
from app.services.drf_bus import DRFExecutionContext
from app.services.npc.npc_tick_pipeline import NpcTickPipeline

logger = logging.getLogger(__name__)


def build_tick_state(
    ctx: Any,
    alive_npcs: List[dict],
    effective_drives_map: Dict[str, Any],
    pe_mods_map: Dict[str, Dict[str, float]],
    memory_weights_map: Dict[str, Any],
    narrative_cache_map: Dict[str, Any],
    social_modifiers_map: Dict[str, Any],
    reputation_modifiers_map: Dict[str, Any],
    economic_profiles_map: Dict[str, Any],
    crystallized_beliefs_map: Dict[str, Any],
    identity_traits_map: Dict[str, Any],
    spatial_service: Optional[Any] = None,  # P5 FIX: Явная инъекция от оркестратора
    spatial_query: Optional[Any] = None,  # P5 FIX: Явная инъекция от оркестратора
    l1_chronicle: Optional[Any] = None,  # V8-PSY-1 FIX: Инъекция L1Chronicle
    idle_pressure_map: Optional[Any] = None,  # V8-SOC-5 FIX: Инъекция idle_pressure
    epistemic_store: Optional[Any] = None,  # S189: Инъекция EpistemicStore
    epistemic_context_resolver: Optional[Any] = None,  # S189: Инъекция EpistemicContextResolver
    affordance_facts_map: Optional[Dict[str, bool]] = None,  # ADR-O-378 (G2 v1): preloaded факты W2
    attention_states_map: Optional[Dict[str, Any]] = None,  # CognitionContext v0 (P1): preloaded внимание
    object_target_map: Optional[Dict[str, str]] = None,  # ADR-O-410 (G3 Этап 2): цели воли
) -> Any:
    """Сборка immutable TickState (causal snapshot) для NpcTickPipeline.run().

    ADR-TZ08-1: Ядро не знает 'player' или 'dm_ctx'. Только InterventionEvent.
    Удалён легаси-мост через DMContextDTO — данные читаются напрямую из
    авторитетных источников: ctx.hub_event и ctx.shared_context (PipelineContext).
    """
    _shared = ctx.shared_context
    _raw_input = ""
    for interv in ctx.interventions:
        if interv.source == "player":
            _raw_input = interv.payload.get("text", "")
            break

    _svc = ctx.npc_services
    # S266 / TEMPORAL EPOCH (приказ Мастера): S-143 deepcopy-изоляция
    # удалена на этом сайте. Обоснование: (1) NpcTickPipeline — pure
    # reducer (ADR-TZ10-1); INV-TEMPORAL-ISOLATION-хеш доказывает
    # годами: hash(TickState) BEFORE == AFTER на 99% тиков — редьюсер
    # не мутирует вход; (2) мутации идут через _npc_dict_for_write
    # (отдельная копия на NPC — писатель) и TickMutation →
    # StateApplicator (causal spine); (3) трипвайр остаётся: INV-хеш
    # гейтован 1/100 тиков (S265) — прямой писатель упадёт ГРОМКО,
    # а не замаскируется копией. 10 копий мира/тик → 0.
    from app.domain.world_epoch import WorldEpoch, WorldView

    # PR-5 (S268): Epoch-носитель для Фазы 5. ctx.scene_state — deepcopy-срез
    # (input_snapshot, create_tick_context) — единственная реальность редюсера.
    # Write-пути у WorldView нет (по построению). Легаси-писатели ctx.scene_state
    # (17 точек) — цель миграции PR-6 (TickOverlay, docstring world_epoch.md
    # обещает его с S266). До PR-6: контракт + INV-хеш-трипвайр (S265).
    _world_view = WorldView(WorldEpoch(ctx.tick_number, ctx.scene_state, alive_npcs))

    _tick_state = create_tick_state(
        tick_id=ctx.tick_number,
        campaign_id=ctx.campaign_id,
        scene_state=ctx.scene_state,  # S266-PR1 (восстановлен после разведки): редьюсер чистый (INV-хеш)
        all_npcs_raw=alive_npcs,  # S266-PR1: ссылка; писатель изолирован (3b)
        effective_drives_map=effective_drives_map,
        pe_modifiers_map=pe_mods_map,
        interventions=ctx.interventions,
        hub_event=getattr(ctx, "hub_event", None),  # noqa: ENIGMA002
        player_target_id=getattr(_shared, "player_target_id", "") or "",  # noqa: ENIGMA002
        action_type=getattr(_shared, "action_type", "idle") or "idle",
        raw_input=_raw_input,
        is_session_start=False,
        nearby_npcs=ctx.all_npcs_raw,  # S266: ссылка (было: deepcopy)
        line_of_sight={n.get("id", n.get("npc_id")): True for n in ctx.all_npcs_raw},
        scene_continuity=getattr(_shared, "scene_continuity", None),  # noqa: ENIGMA002
        spatial_events=getattr(_shared, "spatial_events", []),  # noqa: ENIGMA002
        drf_tick_id=ctx.tick_number,
        memory_weights_map=memory_weights_map,  # S266: read-only проекция
        narrative_cache_map=narrative_cache_map,  # S266
        social_modifiers_map=social_modifiers_map,  # S266
        reputation_modifiers_map=reputation_modifiers_map,  # S266
        economic_profiles_map=economic_profiles_map,  # S266
        crystallized_beliefs_map=crystallized_beliefs_map,  # S266
        identity_traits_map=identity_traits_map,  # S266
        relationship_store=_svc.relationship_store if _svc else None,  # noqa: ENIGMA001
        spatial_service=spatial_service
        or (_svc.spatial_service if _svc and hasattr(_svc, "spatial_service") else None),  # noqa: ENIGMA001
        spatial_query=spatial_query or (_svc.spatial_query if _svc and hasattr(_svc, "spatial_query") else None),  # noqa: ENIGMA001
        npc_topics=ctx.npc_topics,
        response_targets=ctx.response_targets,
        l1_chronicle=l1_chronicle,  # V8-PSY-1 FIX
        idle_pressure_map=idle_pressure_map,  # V8-SOC-5 FIX
        epistemic_store=epistemic_store,  # S189: Epistemic Core
        epistemic_context_resolver=epistemic_context_resolver,  # S189: Epistemic Core
        affordance_facts_map=affordance_facts_map,
        object_target_map=object_target_map,  # ADR-O-378 (G2 v1): pass-through
        attention_states_map=attention_states_map,  # CognitionContext v0 (P1): pass-through
        epoch_id=ctx.tick_number,  # PR-5 (S268): Temporal Epoch carrier
        world_view=_world_view,  # PR-5 (S268): read-only проекция эпохи
    )
    return _tick_state


def run_pipeline(state: Any, drf_ctx: "DRFExecutionContext", rng_factory: Any) -> TickMutation:
    """Вызов Pure Reducer (NpcTickPipeline.run)."""
    return NpcTickPipeline.run(state=state, drf_ctx=drf_ctx, rng_factory=rng_factory)


def build_npc_contexts_from_intents(ctx: Any, mutation: TickMutation) -> None:
    """Commit Bridge: Перенос результатов TickMutation в ctx и сборка npc_contexts.

    Без этого R3_DIRECT получает 0 decisions → DM видит пустой мир → "Ничего не произошло".
    """
    # Step 5 (вердикт Мастера): единый read-only cognition-резолвер на всю
    # сборку. Источник — TickBuffer.memory_manager (транспорт ссылки из
    # turn_pipeline; mvp_controller memory_manager не владеет — проверено
    # чтением конструктора). None → пустые cognition-блоки (sandbox-ctx).
    from app.services.npc.cognition_context import CognitionContextResolver

    _cog_mm = getattr(ctx, "memory_manager", None)  # noqa: ENIGMA002

    # COGNITIVE-CONTINUITY-01: name resolver from all_npcs_raw (ID -> game name)
    def _cog_name_resolver(npc_id: str) -> dict:
        for n in ctx.all_npcs_raw or []:
            if n.get("npc_id") == npc_id or n.get("id") == npc_id:
                return {"name": n.get("name", npc_id)}
        return {"name": npc_id}

    _cog_resolver: CognitionContextResolver | None = (
        CognitionContextResolver(  # noqa: ENIGMA001  # None = валидное отсутствие данных, не failure
            _cog_mm,
            epistemic_store=_lg_la(ctx, "epistemic_store", None),
            context_provider=_cog_name_resolver,
        )
        if _cog_mm
        else None  # noqa: ENIGMA001
    )
    ctx.communication_intents = mutation.communication_intents or []
    # SLEEP_FIX: Объединяем интенты от Фазы 0 (LifeEngine) и Фазы 5 (DecisionHub),
    # чтобы запланированное движение к кровати не отменялось, если DecisionHub вернул IDLE.
    _phase_5_intents = mutation.movement_intents or []
    _phase_0_intents = getattr(ctx, "movement_intents", []) or []  # noqa: ENIGMA001
    # Добор shared.pending (2027-01-02): посев в create_tick_context не доезжает
    # до merge этого же тика (несколько ctx-контуров); pending (инжект хода +
    # defer точечной подводки approach_exact) — единый хвост, который обязан
    # исполняться. Писцы pending — контур игрока.
    # ТОЛЬКО в сцене игрока: общая очередь съедалась первой локацией итерации
    # (micro_snap отбивался Atomic-Guard'ом чужой сцены — torn-write).
    _shared_ctx = getattr(ctx, "shared_context", None)
    if _shared_ctx is not None and "player" in ((ctx.scene_state or {}).get("npc_positions") or {}):
        _extra = getattr(_shared_ctx, "pending_movement_intents", None) or []
        if _extra:
            _phase_0_intents = list(_phase_0_intents) + list(_extra)
            _shared_ctx.pending_movement_intents = []
    _merged_intents = list(_phase_0_intents)
    for _intent in _phase_5_intents:
        if _intent not in _merged_intents:
            _merged_intents.append(_intent)

    # SLEEP_FIX: Если NPC спит, блокируем все движения, кроме schedule.
    # Это предотвращает перехват сна проактивными интентами от WorldTickEngine.
    _sleeping_npcs = set()
    for _n in ctx.all_npcs_raw or []:
        if _n.get("routine", {}).get("current") in ("sleeping", "resting"):
            _sleeping_npcs.add(_n.get("npc_id") or _n.get("id"))

    if _sleeping_npcs:
        _filtered_intents = []
        for _intent in _merged_intents:
            _actor_id = getattr(_intent, "actor_id", None)  # noqa: ENIGMA002
            if _actor_id in _sleeping_npcs:
                _reason = getattr(_intent, "reason", "")  # noqa: ENIGMA002
                if not _reason.startswith("schedule"):
                    logger.info(
                        f"[SLEEP_GUARD] npc={_actor_id} is sleeping, dropping non-schedule movement intent: {_reason}"
                    )
                    continue
            _filtered_intents.append(_intent)
        ctx.movement_intents = _filtered_intents
    else:
        ctx.movement_intents = _merged_intents

    ctx.significant_events = mutation.npc_deltas or []

    # [GC-I01-E1b-fix3] Committer-S1: дельты TickMutation едут в буфер применения
    # (Фаза 9 integration / Фаза 10 commit flush). Вариант (x): только intent-дельты —
    # доставляем S1-обещание для намерения, не трогая числовые контуры (те живут на
    # событийных дельтах). Вариант (y) (все decision-дельты) — отдельное решение
    # Мастера с собственным гейтом.
    ctx.delta_buffer.extend(
        d
        for d in (mutation.npc_deltas or [])
        if getattr(d, "intent", None) is not None  # noqa: ENIGMA002
    )

    # Применение L1 Drift Events (Append-only Chronicle)
    _svc = ctx.npc_services

    if mutation.l1_drift_events and _svc and _svc.memory_manager:
        _chronicle = _lg_la(_svc.memory_manager, "l1_chronicle", None) or _lg_la(
            _svc.memory_manager, "_l1_chronicle", None
        )  # noqa: ENIGMA002
        if _chronicle:
            for _event in mutation.l1_drift_events:
                _chronicle.append(_event)
        else:
            logger.debug("L1Chronicle missing in MemoryManager, skipping TraitDriftEvent append.")

    # Применение Memory Events (STM/L2 update)
    if mutation.memory_events and _svc and _svc.memory_manager:
        from app.models.npc_state import NPCState
        from app.services.npc.npc_loader import load_l2_state_from_runtime_dict

        _spatial_query: Any = getattr(ctx.shared_context, "spatial_query", None) if ctx.shared_context else None  # noqa: ENIGMA001, ENIGMA002
        if _spatial_query is None:
            logger.debug(
                "SpatialQueryService missing in shared_context. Falling back to scene_state reader (IPT/DriftLab)."
            )
        if not _spatial_query and ctx.scene_state:
            from app.services.spatial.spatial_query_service import SpatialQueryService

            _spatial_query = SpatialQueryService(
                npc_positions=ctx.scene_state.get("npc_positions", {}),
                scene_state=ctx.scene_state,  # S266: чистый читатель; изоляция — snapshot (Сайт 7)
                tick_id=int(ctx.scene_state.get("tick", 0)),
            )

        # BUG-AUDIT-11 (Фаза 2): Эпистемический барьер.
        # NPC не должен писать в память то, чего не видел/слышал (телепатия).
        from app.services.npc.perception_filter import filter_perceiving_npcs

        # Собираем ID всех живых NPC для фильтрации
        _all_npc_ids = [n.get("npc_id", n.get("id")) for n in ctx.all_npcs_raw if n.get("npc_id", n.get("id"))]

        # BUG-DL-06: Применяем отложенные диалоговые события (из предыдущего тика)
        _pending_dialogue_events = _svc.memory_manager.drain_pending_dialogue_memories()
        for _mem_evt in _pending_dialogue_events:
            _npc_id = _mem_evt.payload.get("npc_id")
            if not _npc_id:
                continue
            _npc_dict = next(
                (n for n in ctx.all_npcs_raw if n.get("npc_id") == _npc_id or n.get("id") == _npc_id), None
            )
            if not _npc_dict:
                continue
            try:
                _npc_state = load_l2_state_from_runtime_dict(_npc_dict)
                _npc_state = _svc.memory_manager.apply(
                    event=_mem_evt,
                    npc_state=_npc_state,
                    campaign_id=ctx.campaign_id,
                    spatial_query=_spatial_query,
                )
                NPCState.to_persistence_dict(_npc_state, _npc_dict)
            except Exception as e:
                logger.warning(f"[PIPELINE_RUNNER] Pending dialogue apply failed for {_npc_id}: {e}")

        for _mem_evt in mutation.memory_events:
            _npc_id = _mem_evt.payload.get("npc_id")
            if not _npc_id:
                continue

            # Проверка Line-of-Sight и hearing-radius через SpatialQueryService
            _perceiving_npcs = filter_perceiving_npcs(
                npc_ids=_all_npc_ids,
                event=_mem_evt,
                scene_state=ctx.scene_state,  # S266: чистый читатель; изоляция — snapshot (Сайт 7)
                spatial_query=_spatial_query,
            )
            if _npc_id not in _perceiving_npcs:
                logger.debug(f"[EPISTEMIC_FILTER] NPC {_npc_id} пропущен: не воспринимает событие {_mem_evt.type}")
                continue

            _npc_dict = next(
                (n for n in ctx.all_npcs_raw if n.get("npc_id") == _npc_id or n.get("id") == _npc_id), None
            )
            if not _npc_dict:
                continue
            try:
                _npc_state = load_l2_state_from_runtime_dict(_npc_dict)
                _npc_state = _svc.memory_manager.apply(
                    event=_mem_evt,
                    npc_state=_npc_state,
                    campaign_id=ctx.campaign_id,
                    spatial_query=_spatial_query,
                )
                NPCState.to_persistence_dict(_npc_state, _npc_dict)
            except Exception as e:
                logger.warning(f"[PIPELINE_RUNNER] Memory apply failed for {_npc_id}: {e}")

    # S189: SUPERBOX-005 FIX. Убран ранний возврат.
    # Даже если communication_intents пуст, мы должны собрать npc_contexts для молчащих NPC,
    # чтобы сохранить их scores_trace для каузальной атрибуции.
    # if not ctx.communication_intents:
    #     return

    from dataclasses import dataclass

    from app.models.delta_payloads import IdentityPayload
    from app.models.npc_state import Intent as NpcIntent
    from app.models.npc_state import personality_from_legacy
    from app.models.state_delta import DeltaDomain, StateDeltas

    @dataclass
    class _DecisionResultAdapter:
        """Адаптер CommunicationIntent → интерфейс DecisionResult для R3_DIRECT."""

        npc_id: str
        intent: Any
        intent_target: str = "player"
        score: float = 0.5
        deltas: Any = None
        communication: Any = None
        decision: Any = None
        narrative_fact: Optional[str] = None
        micro_event: Optional[str] = None

    for _intent in ctx.communication_intents:
        _speaker = getattr(_intent, "speaker", "") or getattr(_intent, "npc_id", "")  # noqa: ENIGMA002
        if not _speaker:
            continue
        _npc_dict = next(
            (n for n in ctx.all_npcs_raw if n.get("npc_id") == _speaker or n.get("id") == _speaker),
            None,
        )
        if not _npc_dict:
            continue
        _profile_l0 = personality_from_legacy(_npc_dict)
        _topic = getattr(_intent, "topic", "") or getattr(_intent, "intent_type", "")  # noqa: ENIGMA002
        _intent_type_str = getattr(_intent, "intent_type", "диалог").lower()
        _npc_intent = NpcIntent.TALK
        if "угроз" in _intent_type_str or "threat" in _intent_type_str:
            # Intent.THREATEN в closed-world реестре нет (ADR: Intent enum
            # npc_state) — семантика угрозы = INTIMIDATE (мост
            # action_intent_bridge: THREATEN -> INTIMIDATE).
            _npc_intent = NpcIntent.INTIMIDATE
        elif "atan" in _intent_type_str or "attack" in _intent_type_str:
            _npc_intent = NpcIntent.ATTACK
        elif "бег" in _intent_type_str or "flee" in _intent_type_str:
            _npc_intent = NpcIntent.FLEE
        _empty_deltas = StateDeltas(
            npc_id=_speaker,
            domain=DeltaDomain.IDENTITY,
            payload=IdentityPayload(),
            source="communication_intent_adapter",
        )
        _adapter = _DecisionResultAdapter(
            npc_id=_speaker,
            intent=_npc_intent,
            intent_target=getattr(_intent, "target_id", "player") or "player",
            score=0.5,
            deltas=_empty_deltas,
            communication=_intent,
            decision=None,
        )
        ctx.npc_contexts.append(
            {
                "npc_id": _speaker,
                "tier": _profile_l0.tier if _profile_l0 else "minor",
                "profile_l0": _profile_l0,
                "topic": _topic,
                "decision_result": _adapter,
                "observed_state": {
                    "name": _npc_dict.get("name", _speaker),
                    "description": _npc_dict.get("description", ""),
                    "narrative_cache": _npc_dict.get("narrative_cache", []),
                },
                "micro_events": [],
                "perceived_events": [],
                "communication_intent": _intent,
                "scores_trace": mutation.scores_trace_map.get(_speaker, {}),  # S189: SUPERBOX-005
                # Step 5 (вердикт Мастера): cognition-блок — фактура «что NPC
                # слышал», едет с контекстом в DMFrame. Read-only резолвер.
                "cognition": (_cog_resolver.resolve_block(_speaker) if _cog_resolver else ""),
            }
        )

    # S189: SUPERBOX-005 — Fallback для NPC без реплик (idle/observe).
    # Если NPC не создал CommunicationIntent, его scores_trace всё равно должен попасть в npc_contexts.
    # Молчание — это не отсутствие когнитивного состояния.
    _existing_ctx_ids = {c.get("npc_id") for c in ctx.npc_contexts}

    for _npc_id, _trace in mutation.scores_trace_map.items():
        if _npc_id in _existing_ctx_ids:
            continue

        _npc_dict = next((n for n in ctx.all_npcs_raw if n.get("npc_id") == _npc_id or n.get("id") == _npc_id), None)
        if not _npc_dict:
            continue

        _profile_l0 = personality_from_legacy(_npc_dict)
        _empty_deltas = StateDeltas(
            npc_id=_npc_id,
            domain=DeltaDomain.IDENTITY,
            payload=IdentityPayload(),
            source="silent_npc_adapter",
        )
        _adapter = _DecisionResultAdapter(
            npc_id=_npc_id,
            intent=NpcIntent.IDLE,
            score=0.0,
            deltas=_empty_deltas,
            communication=None,
            decision=None,
        )
        ctx.npc_contexts.append(
            {
                "npc_id": _npc_id,
                "tier": _profile_l0.tier if _profile_l0 else "minor",
                "profile_l0": _profile_l0,
                "topic": "",
                "decision_result": _adapter,
                "observed_state": {
                    "name": _npc_dict.get("name", _npc_id),
                    "description": _npc_dict.get("description", ""),
                    "narrative_cache": _npc_dict.get("narrative_cache", []),
                },
                "micro_events": [],
                "perceived_events": [],
                "communication_intent": None,
                "scores_trace": _trace,
                # Step 5: cognition-блок молчащего NPC (гард Optional).
                "cognition": (_cog_resolver.resolve_block(_npc_id) if _cog_resolver else ""),
            }
        )
