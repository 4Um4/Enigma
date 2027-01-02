# -*- coding: utf-8 -*-
"""
Tick Utils — чистые функции тик-оркестратора (DRSL, Snapshots, Paths).

path: backend/app/services/tick_utils.py
Назначение: Изоляция stateless-логики из TickOrchestrator для соблюдения Устав §1.2 (domain isolation).
Зависимости: app.core.config, app.models.delta_payloads, app.models.idle_tick, app.models.state_delta, app.services.dto, app.services.events.event_types
Основные сущности: resolve_affected_npcs, build_npc_snapshots, aggregate_deltas, get_npc_runtime_path
"""

import logging
import types
from pathlib import Path
from typing import TYPE_CHECKING, Any, Dict

from app.core.debug_gate import debug_print  # PERF-A: гейт print-зондов
from app.core.loud_getattr import loud_getattr as _lg_la

if TYPE_CHECKING:
    from app.services.drf_bus import DRFBus
    from app.services.dto import _TickContext

from app.core.config import settings
from app.domain.survival_mode import risk_premium_for
from app.models.delta_payloads import (
    EmotionPayload,
    IdentityPayload,
    PerceptionPayload,
    ReputationPayload,
    SocialPayload,
)
from app.models.idle_tick import NPCStateSnapshot
from app.models.state_delta import (
    DELTA_POLICY_REGISTRY,
    DeltaDomain,
    ReductionPolicy,
    StateDeltas,
)
from app.services.events.event_types import EventType

logger = logging.getLogger(__name__)


def resolve_affected_npcs(event: Any) -> list[str]:
    """Определяет список NPC затронутых событием."""
    affected: list[str] = []
    etype = event.type

    if etype == EventType.NPC_MOVED.value:
        affected.append(event.source)
    elif etype in (
        EventType.NPC_PROXIMITY_CLOSE.value,
        EventType.NPC_PROXIMITY_LEAVE.value,
    ):
        affected.extend((event.payload.get("npc_a", ""), event.payload.get("npc_b", "")))

    return [n for n in affected if n]


def build_npc_snapshots(
    all_npcs_raw: list,
    relationship_store: Any = None,
    campaign_id: str = "",
    scene_states: Dict[str, dict] | None = None,
) -> list:
    """Проецирует all_npcs_raw → List[NPCStateSnapshot] для handlers.

    Handlers работают только с контрактом, не с внутренностями scene_state.

    Маппинг данных:
      social_stats.trust         → relationship_cache["player"]["trust"] (0-100)
      social_stats.fear_of_player → relationship_cache["player"]["fear"]
      psyche.loyalty_true        → base_values["player"] (базовое доверие к игроку)
      status_profile.faction_rank → faction_affiliations (ключи фракций)

    NPC-to-NPC связи обогащаются через _enrich_with_social_relations() при загрузке.
    После обогащения relationship_cache содержит записи NPC→NPC из village_relations.json.
    Player entry гарантированно добавляется из social_stats (даже при наличии NPC→NPC записей).
    """
    snapshots = []
    for npc in all_npcs_raw:
        if not isinstance(npc, dict):
            continue

        npc_id = npc.get("id", "")
        psyche = npc.get("psyche", {})
        ss = npc.get("social_stats", {})

        # M1b.3.6 (RE-D8): канон кэша — Graph {target: {attr}}, Graph > Vacuum.
        # Плоских прод-писателей не существует (Scalar-ветка social_deltas
        # удалена); плоский вход = повреждённый legacy → санитайзер сбрасывает
        # в {} (поведение сохранено дословно; pinned: test_build_npc_snapshots).
        existing_rc = npc.get("relationship_cache", {})
        if isinstance(existing_rc, dict) and any(isinstance(v, dict) for v in existing_rc.values()):
            relationship_cache = dict(existing_rc)
        else:
            relationship_cache = {}

        # M1b.3.3+3.4 (ADR-RE-M1b.3): каноническая гидратация из V2-RAM.
        # Кэш-слой снапшота = ПРОЕКЦИЯ; decay/BehaviorMask читают свежий
        # канон (sticky-кэш закрыт). base_values/nature НЕ переносятся:
        # drift-конфиг decay-домена (loyalty_true ≠ trust). Player-дефолты
        # social_stats — фолбэк только при Vacuum в V2.
        _v2_cache = None
        if (
            relationship_store is not None
            and npc_id
            and campaign_id
            and getattr(relationship_store, "_campaign_id", None) == campaign_id  # noqa: ENIGMA002
        ):
            try:
                _v2_cache = relationship_store.get_all_for_source(campaign_id, npc_id)
            except Exception as _e:
                logger.warning(f"[SNAPSHOT_V2] hydrate failed npc={npc_id}: {_e}")
                _v2_cache = None
        if _v2_cache:
            relationship_cache = {**relationship_cache, **_v2_cache}

        _player_trust = float(ss.get("trust", 0.0))
        _player_fear = float(ss.get("fear_of_player", 0.0))
        _player_debt = float(ss.get("debt", 0.0))
        if "player" not in relationship_cache and (_player_trust != 0.0 or _player_fear != 0.0 or _player_debt != 0.0):
            relationship_cache["player"] = {
                "trust": _player_trust,
                "fear": _player_fear,
                "debt": _player_debt,
            }

        existing_bv = npc.get("base_values", {})
        base_values = dict(existing_bv) if existing_bv else {}

        if "player" not in base_values:
            _loyalty = float(psyche.get("loyalty_true", 50.0))
            base_values["player"] = _loyalty

        if existing_fa := npc.get("faction_affiliations", []):
            faction_affiliations = existing_fa
        else:
            _faction_rank = npc.get("status_profile", {}).get("faction_rank", {})
            faction_affiliations = list(_faction_rank.keys())

        body_profile = npc.get("body_profile", {})
        body_state = npc.get("body_state", {})

        _max_hp = float(body_profile.get("max_hp", 100.0))
        _current_hp = float(body_state.get("current_hp", _max_hp))

        _base_abilities = body_profile.get("abilities", {})
        _modifiers = body_state.get("modifiers", {})
        _statuses = body_state.get("statuses", [])

        # S2B.5 / ADR-O-373: плоская READ-ONLY проекция полей BodyEngine.
        _vel_raw = npc.get("velocity")
        if isinstance(_vel_raw, (tuple, list)) and len(_vel_raw) >= 2:
            _velocity = (float(_vel_raw[0]), float(_vel_raw[1]))
        else:
            _velocity = (0.0, 0.0)
        # Факт сцены важнее плана: пустая метка означает, что NPC ещё в пути.
        _loc = str(npc.get("location_id") or npc.get("location") or "")
        _scene = (scene_states or {}).get(_loc)
        _entry = (_scene.get("npc_positions") or {}).get(npc_id) if isinstance(_scene, dict) else None
        if isinstance(_entry, dict) and "activity" in _entry:
            _activity = str(_entry["activity"] or "")
        else:
            _activity = str(npc.get("activity", "") or npc.get("routine", {}).get("current", "") or "")
        _coupling_mode = str((body_state.get("coupling_profile") or {}).get("coupling_mode", "") or "")
        # Шаг 1.2 (мост 2.1): режим активного транзита — фактическая нагрузка
        # тела; velocity-писец-призрак демонтирован (ADR-O-458 карта рисков)
        _locomotion = ""
        _scene_for_trav = (scene_states or {}).get(_loc)
        _trav_map = (_scene_for_trav or {}).get("active_traversals") if isinstance(_scene_for_trav, dict) else None
        _trav = _trav_map.get(npc_id) if isinstance(_trav_map, dict) else None
        if isinstance(_trav, dict) and str(_trav.get("status", "")) in ("PENDING", "MOVING"):
            _locomotion = str(_trav.get("locomotion", "WALK") or "WALK")
        _body_mass = float(body_state.get("body_mass", 1.0))
        # SP-4C-C1 (Model C): риск-надбавка = производное (режим, метка
        # активности). Пишется в ПЛОСКУЮ проекцию; писателем режима
        # risk_premium_for не является (read-only вычисление).
        _risk_premium = float(risk_premium_for(body_state, _activity))

        _raw_injuries = body_state.get("injuries", [])
        injuries_by_zone: Dict[str, list] = {}
        for inj in _raw_injuries:
            zone = inj.get("target_zone", "unknown")
            if zone not in injuries_by_zone:
                injuries_by_zone[zone] = []
            injuries_by_zone[zone].append(inj)

        _affective_load = float(npc.get("affective_load", 0.0))
        _emotion = str(npc.get("emotion", "neutral") or "neutral")

        snapshots.append(
            NPCStateSnapshot(
                npc_id=npc_id,
                stress=float(psyche.get("stress", 0.0)),
                relationship_cache=relationship_cache,
                base_values=base_values,
                faction_affiliations=faction_affiliations,
                hp=_current_hp,
                max_hp=_max_hp,
                pain=float(body_state.get("pain", 0.0)),
                fatigue=float(body_state.get("fatigue", 0.0)),
                blood_loss=float(body_state.get("blood_loss", 0.0)),
                consciousness=float(body_state.get("consciousness", 1.0)),
                shock_impulse=float(body_state.get("shock_impulse", 0.0)),
                life_status=str(body_state.get("life_status", "ALIVE")),
                injuries_by_zone=injuries_by_zone,
                base_abilities=_base_abilities,
                modifiers=_modifiers,
                statuses=_statuses,
                velocity=_velocity,
                activity=_activity,
                coupling_mode=_coupling_mode,
                locomotion=_locomotion,
                body_mass=_body_mass,
                risk_premium=_risk_premium,
                affective_load=_affective_load,
                emotion=_emotion,
            )
        )
    return snapshots


def _reduce_additive(p1: Any, p2: Any) -> Any:
    """Сливает два payload для ADDITIVE/BOUNDED_ADDITIVE доменов."""
    if p1 is None:
        return p2
    if p2 is None:
        return p1
    if type(p1) != type(p2):
        return p2

    if isinstance(p1, SocialPayload):
        return SocialPayload(
            trust_delta=p1.trust_delta + p2.trust_delta,
            fear_delta=p1.fear_delta + p2.fear_delta,
            affection_delta=p1.affection_delta + p2.affection_delta,
            debt_delta=p1.debt_delta + p2.debt_delta,
        )
    if isinstance(p1, EmotionPayload):
        return EmotionPayload(
            stress_delta=p1.stress_delta + p2.stress_delta,
            emotion_delta=p1.emotion_delta + p2.emotion_delta,
            emotion_tag=p2.emotion_tag if p2.emotion_tag is not None else p1.emotion_tag,
            new_trauma=p2.new_trauma if p2.new_trauma is not None else p1.new_trauma,
            affective_load=p2.affective_load if p2.affective_load is not None else p1.affective_load,
        )
    if isinstance(p1, ReputationPayload):
        return ReputationPayload(reputation_delta=p1.reputation_delta + p2.reputation_delta)
    if isinstance(p1, IdentityPayload):
        return IdentityPayload(
            identity_integrity_delta=p1.identity_integrity_delta + p2.identity_integrity_delta,
            pressure_resistance_delta=p1.pressure_resistance_delta + p2.pressure_resistance_delta,
            will_state_override=p2.will_state_override
            if p2.will_state_override is not None
            else p1.will_state_override,
            # S115: раньше эти поля терялись при агрегации (мерджился только
            # trio identity_integrity/pressure/will_state — остальные обнулялись).
            compliance_bias_delta=p1.compliance_bias_delta + p2.compliance_bias_delta,
            aggression_inhibition_delta=p1.aggression_inhibition_delta + p2.aggression_inhibition_delta,
            initiative_suppression_delta=p1.initiative_suppression_delta + p2.initiative_suppression_delta,
            recent_directive_data=p2.recent_directive_data or p1.recent_directive_data,
            drives_snapshot=p2.drives_snapshot if p2.drives_snapshot is not None else p1.drives_snapshot,
            strain_snapshot=p2.strain_snapshot if p2.strain_snapshot is not None else p1.strain_snapshot,
        )
    if isinstance(p1, PerceptionPayload):
        return PerceptionPayload(
            threat_gradient_delta=p1.threat_gradient_delta + p2.threat_gradient_delta,
            uncertainty_delta=p1.uncertainty_delta + p2.uncertainty_delta,
            anomaly_score_delta=p1.anomaly_score_delta + p2.anomaly_score_delta,
        )
    return p2


def aggregate_deltas(deltas: list) -> list:
    """Domain Reduction Semantics Layer (DRSL): редукция по законам физики доменов.

    Мастер Тай: система не различала коммутативные и некоммутативные эффекты.
    Бухгалтерия (Social) ≠ Физика (Physiology).

    PHYSICS_COMPOSITE (Physiology) обходит merge — это инъекции энергии в тело,
    они обрабатываются ImpactEngine/StateApplicator как эволюция состояния, а не сумма.
    """
    # Разделение потоков: Физика (PHYSICS_COMPOSITE) обходит merge
    physics_deltas = []
    algebraic_deltas = []

    for d in deltas:
        if not isinstance(d, StateDeltas):
            continue

        policy = (
            DELTA_POLICY_REGISTRY.get(d.domain, ReductionPolicy.ADDITIVE)
            if d.domain is not None
            else ReductionPolicy.ADDITIVE
        )

        if policy == ReductionPolicy.PHYSICS_COMPOSITE:
            physics_deltas.append(d)
        else:
            algebraic_deltas.append(d)

    # Бухгалтерская редукция (ADDITIVE / BOUNDED_ADDITIVE / OVERWRITE)
    groups: dict[tuple, StateDeltas] = {}

    for d in algebraic_deltas:
        key: tuple[Any, Any, Any]
        if d.domain is not None:
            key = (d.npc_id, d.domain, d.target)
        else:
            key = (d.npc_id, None, d.intent_target or d.social_target or d.faction_id)

        if key in groups:
            existing = groups[key]
            policy = (
                DELTA_POLICY_REGISTRY.get(d.domain, ReductionPolicy.ADDITIVE)
                if d.domain is not None
                else ReductionPolicy.ADDITIVE
            )

            if policy == ReductionPolicy.OVERWRITE and d.domain == DeltaDomain.IDENTITY:
                existing.identity_integrity_delta += d.identity_integrity_delta
                existing.pressure_resistance_delta += d.pressure_resistance_delta
                if d.will_state_override is not None:
                    existing.will_state_override = d.will_state_override
                # S115 FIX: мерж payload (compliance/recent_directive и пр.) выполняется
                # в _reduce_additive (единая точка мержа payload, ниже по коду):
                # инкремент frozen-полей IdentityPayload здесь падал бы с
                # FrozenInstanceError, а результат в любом случае затирался бы
                # общим мержем payload той же итерации.
            else:
                existing.stress_delta += d.stress_delta
                existing.emotion_delta += d.emotion_delta
                existing.trust_delta += d.trust_delta
                existing.fear_delta += d.fear_delta
                existing.reputation_delta += d.reputation_delta
                existing.identity_integrity_delta += d.identity_integrity_delta
                existing.pressure_resistance_delta += d.pressure_resistance_delta

                for k, v in d.trait_updates.items():
                    existing.trait_updates[k] = existing.trait_updates.get(k, 0.0) + v

            if d.intent_target is not None:
                existing.intent_target = d.intent_target
            if d.social_target is not None:
                existing.social_target = d.social_target
            if d.faction_id is not None:
                existing.faction_id = d.faction_id

            if d.source != "unknown":
                existing.source = d.source

            # [GC-I01-E1b] intent-перенос (мерж-семантика will_state_override:
            # last-write-wins, None не переносится). Без этого первая же
            # одногрупповая дельта теряла intent решения.
            if d.intent is not None:
                existing.intent = d.intent
            if d.intent_tick:
                existing.intent_tick = d.intent_tick
            if d.target is not None:
                existing.target = d.target

            if d.emotion_tag is not None:
                existing.emotion_tag = d.emotion_tag
            if d.new_trauma is not None:
                existing.new_trauma = d.new_trauma
            if d.will_state_override is not None:
                existing.will_state_override = d.will_state_override

            existing.payload = _reduce_additive(existing.payload, d.payload)
        else:
            groups[key] = d

    _result = list(groups.values()) + physics_deltas
    if physics_deltas:
        logger.debug(
            f"[AGGREGATE] algebraic={len(groups.values())} physics={len(physics_deltas)} physics_domains={[d.domain for d in physics_deltas[:3]]}"
        )
    return _result


def get_npc_runtime_path(campaign_id: str) -> Path:
    """Путь к runtime-данным NPC для кампании (saves_dir/campaign_id/npc_runtime.json)."""
    return Path(settings.saves_dir) / campaign_id / "npc_runtime.json"


def create_tick_context(
    campaign_id: str,
    scene_state: dict,
    tick_number: int,
    interventions: list,
    npc_services: Any,
    drf_bus: "DRFBus",
    all_npcs_raw: list[Any] | None = None,
    shared_context: Any = None,
    task_scheduler: Any = None,
    hub_event: Any = None,
    eco_profile: Any = None,  # S151: Профиль игрока для EmbodiedStatusDTO
    active_location_id: str = "",  # PLAYER-STUB LAW: локация игрока (гейт стабов)
    mvp_controller: Any = None,  # ENIGMA SELF-HEALING: For MvpPipelineProbe (N1, M-03)
    epistemic_store: Any = None,  # S189: Epistemic Core (ADR-O-354)
    epistemic_context_resolver: Any = None,  # S189: Epistemic Core (ADR-O-354)
) -> "_TickContext":
    """[S98] Чистая сборка _TickContext для TickOrchestrator.execute().

    Изолирует deepcopy, rng_factory и инициализацию DTO от сайд-эффектов оркестратора.
    """
    import copy

    from app.services.dto import _TickContext
    from app.services.npc.kernel_rng import KernelRNG

    # S189: Epistemic services injection (read-only)
    _epistemic_store = epistemic_store
    _epistemic_resolver = epistemic_context_resolver

    # S83.1: Tick = Pure Function Evaluation. Freeze input snapshot.
    # S268-7b-ЭКСПЕРИМЕНТ: транспорт входа — A/B измерение (приказ:
    # copy vs move на одном fixture+seed, не догма). move = передача
    # владения живой сценой (SMOKE-уровень: SceneStateManager —
    # единственный писатель до коммита; фазы получают overlay).
    import os as _os

    if _os.environ.get("EPOCH_INPUT_TRANSPORT", "copy") == "move":
        input_snapshot = scene_state
    else:
        input_snapshot = copy.deepcopy(scene_state)

    # PR-6b (S268): Overlay-транспорт тика. Фазы пишут в TickOverlay
    # (duck-typed dict), читают через shadow-read (epoch → overlay).
    # Каждая мутация — в mutation_log (наблюдаемость, мандат VIII).
    # Терминальная материализация — orchestrator, единая точка перед
    # сборкой TickResultDTO (overlay.commit() → dict для SSM deepcopy).
    from app.domain.world_epoch import TickOverlay, WorldEpoch

    _epoch = WorldEpoch(tick_number, input_snapshot)
    _overlay = TickOverlay(_epoch)

    # S268/STM-FIX: мембрана диалог-подписчика читает
    # shared_context.spatial_query._npc_positions — слепок locked сцены
    # начала тика (_sync_shared_context_with_scene, вне overlay). Движения
    # тика живут в overlay-мире → мембрана сравнивала устаревшие позиции
    # → ложный can_observe=False → молчаливая смерть STM
    # (INV-DIALOGUE-STM). Алиас на живой вложенный dict тика: shadow-read
    # отдаёт epoch-объект, фазы мутируют его на месте — алиас всегда
    # актуален в течение тика.
    _sq = getattr(shared_context, "spatial_query", None)  # noqa: ENIGMA002
    if _sq is not None and hasattr(_sq, "_npc_positions"):
        _sq._npc_positions = input_snapshot.setdefault("npc_positions", {})

    # KERNEL-ISOLATION: factory для per-NPC deterministic RNG.
    _rng_factory = lambda npc_id: KernelRNG(tick=tick_number, npc_id=npc_id, salt="tick_context_factory")

    # Извлекаем player_intent (IntentDTO) из interventions (если есть действие игрока)
    _player_intent = None
    if interventions:
        for _interv in interventions:
            if getattr(_interv, "source", "") == "player":  # noqa: ENIGMA002
                _payload = getattr(_interv, "payload", {})  # noqa: ENIGMA002
                _action_str = _payload.get("semantic_action", "OBSERVE")
                # Мапим строковое действие в стандартный формат IntentDTO
                from app.domain.intent import IntentDTO, IntentParametersDTO

                _params = IntentParametersDTO(
                    semantic_action=_action_str,
                    target_reference=_payload.get("target_id", ""),
                    target_id=_payload.get("target_id", ""),
                )
                _player_intent = IntentDTO(
                    action=_action_str.lower(),  # 'attack', 'move', etc.
                    target=_payload.get("target_id", ""),
                    parameters=_params,
                    text=_payload.get("text", ""),
                )
                break

    _is_player = any(getattr(i, "source", "") == "player" for i in interventions)  # noqa: ENIGMA002
    _spatial_query = getattr(shared_context, "spatial_query", None) if shared_context else None  # noqa: ENIGMA001, ENIGMA002
    if _spatial_query is None:
        logger.debug("SpatialQueryService missing in shared_context (tick_utils). Falling back or IPT/DriftLab.")
    ctx = _TickContext(
        campaign_id=campaign_id,
        scene_state=_overlay,  # PR-6b: TickOverlay (dict-compat); терминал — orchestrator
        scene_overlay=_overlay,
        tick_number=tick_number,
        interventions=interventions,
        npc_services=npc_services,
        drf_bus=drf_bus,
        rng_factory=_rng_factory,
        task_scheduler=task_scheduler,
        player_intent=_player_intent,
        all_npcs_raw=all_npcs_raw or [],
        shared_context=shared_context
        if shared_context is not None
        else types.SimpleNamespace(
            # M1 (Лаборатория): пустой фоллбэк S116 ронял Фазу 10 на тике
            # с InterventionEvent — player-ветка commit_phase (is_player_turn)
            # читает shared_context.scene_state, которого в пустом
            # SimpleNamespace нет (AttributeError -> TICK_CRASH).
            # Подкладываем живую сцену: это тот же dict, которым владеет
            # scene_manager (idle_tick передаёт её как scene_state), —
            # семантика равна боевому shared_context. Пути без
            # вмешательств (IPT/DriftLab/idle) флаг не включают и
            # атрибут не читают — для них изменение нейтрально.
            scene_state=scene_state
        ),
        is_player_turn=_is_player,  # S116 FIX: Передаём флаг в контекст
        spatial_query=_spatial_query,
        eco_profile=eco_profile,  # S151: Профиль игрока для EmbodiedStatusDTO
        hub_event=hub_event,  # BUG-CORE-003 FIX: Проброс контекста игрока в ядро
        mvp_controller=mvp_controller,  # ENIGMA SELF-HEALING: For probes
    )
    # Z-фикс: player-MOVE (ADR-O-330) — интенты едут через shared_context
    # (PipelineContext.pending_movement_intents) и сеются в ctx тика ДО Фазы 5,
    # где pipeline_runner смержит их с NPC-интентами → movement_bridge.
    # Критерий _is_player отсекает time-контекст (interventions=[] → False),
    # иначе сидирование съело бы интент на пустом _time_ctx.
    # Диагностика 2027-01-02: точная подводка approach_exact живёт в pending
    # до завершения макро-транзита (см. movement_bridge), но idle-таки не имеют
    # player-intervention — микро застревал в pending до следующего хода.
    # Сеем также при непустом pending (писцы pending — только контур игрока).
    if shared_context is not None and (getattr(shared_context, "pending_movement_intents", None) or _is_player):
        _pending = getattr(shared_context, "pending_movement_intents", None)  # noqa: ENIGMA002
        debug_print(
            f"[Z-DIAG] is_player=True pending={len(_pending or [])} "
            f"shared={type(shared_context).__name__} id={id(shared_context)}"
        )
        if _pending:
            ctx.movement_intents = list(_pending)
            shared_context.pending_movement_intents = []
            print(
                f"[Z-FIX] factory seeded {len(ctx.movement_intents)} player movement intents"
            )  # print: logger.info невидим в sandbox (S216)
    elif shared_context is not None:
        debug_print(
            f"[Z-DIAG] is_player=False interventions={[(_lg_la(i, 'source', '?'), _lg_la(i, 'payload', {}).get('semantic_action', '?')) for i in interventions][:3]}"
        )  # noqa: ENIGMA002
    return ctx
