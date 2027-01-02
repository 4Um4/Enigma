"""
path: /project/backend/app/services/phases/traversal.py
Назначение: Инкапсуляция логики транзитов (Фаза 0.75) и Shadow Observation (Dual Rail).
Зависимости: app.services.scene_state_manager, app.services.projection_engine, app.services.event_compiler
Основные сущности: process_traversals, apply_with_shadow_observation
"""

from __future__ import annotations

import logging
from typing import Any, Dict, Optional

logger = logging.getLogger(__name__)


def process_traversals(ctx: Any, orchestrator: Any) -> None:
    """Фаза 0.75: Authoritative Traversal Lifecycle (STL Phase 1).
    Traversal НЕ мутирует мир напрямую.
    При завершении он генерирует SceneChange (факт перемещения) и маркирует статус.
    Единый Spatial Commit (apply_changes) схлопнет реальность позже.
    """
    from app.services.scene_change import ChangeType, SceneChange

    traversals = ctx.scene_state.get("active_traversals", {})
    if not traversals:
        return

    current_tick = ctx.scene_state.get("tick", 0)
    completion_changes = []

    for npc_id, trav in list(traversals.items()):
        _status = trav.get("status", "UNKNOWN")
        if _status != "MOVING":
            if ctx.tick_number % 50 == 0:
                logger.debug(f"[GATE_F_SKIP] npc={npc_id} status={_status}")
            continue

        started_tick = trav.get("started_tick", 0)
        duration_ticks = trav.get("duration_ticks", 1)
        expected_arrival_tick = started_tick + duration_ticks

        logger.debug(
            f"[GATE_F] npc={npc_id} current_tick={current_tick} started={started_tick} duration={duration_ticks} expected={expected_arrival_tick} remaining={expected_arrival_tick - current_tick}"
        )

        if current_tick >= expected_arrival_tick:
            # STL: Транзит завершён. Генерируем финальный факт перемещения.
            target_node = trav.get("target_node")
            wp = trav.get("path_waypoints", [])

            # ДОЛГ 6.2: Boundary resolution at completion time (не creation time).
            # Boundary — свойство ФАКТА пересечения, не свойства маршрута.
            # Runtime query к SpatialService в точке факта.
            _is_boundary = False
            _entry_node = target_node
            _target_location_id = ""

            # gde lezhit target_node. orchestrator._spatial_service — servis
            # AKTIVNOY sceny: pri igroke v tavern proverka
            # is_boundary_node("city_gate:exit_west") brala boundary_map
            # taverna i davala False -> boundary_arrival/dwell/S186 ne
            # zapuskalis, target_location_id='' (4/4 zapisi DUMP66-E),
            # NPC navsegda zastreval na exit_west.
            _svc = orchestrator._spatial_service
            _active_loc = ctx.scene_state.get("location_id", "") if ctx.scene_state else ""
            if target_node and ":" in target_node:
                _node_loc = target_node.split(":", 1)[0]
                if _node_loc and _node_loc != _active_loc:
                    try:
                        from app.services.spatial.spatial_factory import SpatialFactory

                        _svc = SpatialFactory.build_for_campaign(ctx.campaign_id, _node_loc, ctx.scene_state) or _svc
                    except Exception as _svc_e:  # noqa: ENIGMA001
                        logger.warning(f"[TRAVERSAL_BOUNDARY] FIX-I: service resolve failed for {_node_loc}: {_svc_e}")
            if _svc and target_node and _svc.is_boundary_node(target_node):
                _boundary_info = _svc.get_boundary_info(target_node)
                if _boundary_info:
                    _neighbor = _boundary_info.get("neighbor_chunk", "")
                    _entry_hint = _boundary_info.get("entry_node_hint", "")
                    _entry_dir = _boundary_info.get("entry_direction", "")
                    if _neighbor:
                        _is_boundary = True
                        _target_location_id = _neighbor

                        # Приоритет 1: Используем entry_node_hint из boundary_info (SSOT от GraphCompiler).
                        # Это исключает дорогие и ломающиеся запросы к SpatialFactory в рантайме.
                        if _entry_hint:
                            _entry_node = _entry_hint
                        else:
                            # Приоритет 2: Резолв через graph topology новой локации.
                            _current_loc = target_node.split(":")[0] if ":" in target_node else ""
                            try:
                                from app.services.spatial.spatial_factory import SpatialFactory

                                _target_svc = SpatialFactory.build_for_campaign(
                                    ctx.campaign_id, _neighbor, ctx.scene_state
                                )
                                if _target_svc and _current_loc:
                                    _entry_node_obj = _target_svc.get_boundary_to_neighbor(_current_loc)
                                    if _entry_node_obj:
                                        _entry_node = _entry_node_obj.node_id
                                        # Убираем префикс локации, если он есть (SSM ожидает чистый ID)
                                        if ":" in _entry_node:
                                            _entry_node = _entry_node.split(":")[-1]
                            except Exception as e:
                                logger.error(f"[TRAVERSAL_BOUNDARY] Failed to resolve entry_node for {_neighbor}: {e}")

                        logger.info(
                            f"[BOUNDARY_TRANSITION] npc={npc_id} "
                            f"node={target_node} → chunk={_neighbor} "
                            f"entry={_entry_node}"
                        )

            # Факт 1: Каузальная позиция (semantic truth, NO geometry)
            # FIX-6c: boundary-приход НЕ переносит мгновенно (закрытие ДОЛГА 6.2
            # в части видимости): NPC встаёт В дверь (position=boundary,
            # local_position=дверь — виден игроку на узле В, не на Б) и ждёт
            # BOUNDARY_DWELL_TICKS; перенос делает S186 по boundary_dwell.
            if _is_boundary:
                completion_changes.append(
                    SceneChange(
                        type=ChangeType.NPC_POSITION,
                        target=npc_id,
                        field="position",
                        value=target_node,
                        cause="boundary_arrival:traversal_complete",
                        tick=current_tick,
                    )
                )
                completion_changes.append(
                    SceneChange(
                        type=ChangeType.NPC_POSITION,
                        target=npc_id,
                        field="local_position",
                        value={"x": wp[-1][0], "y": wp[-1][1]},
                        cause="boundary_arrival:traversal_complete",
                        tick=current_tick,
                    )
                )
                from app.core.constants import BOUNDARY_DWELL_TICKS

                _scene_ref = getattr(ctx, "scene_state", None)  # noqa: ENIGMA002
                if _scene_ref is not None:
                    _bd = _scene_ref.setdefault("boundary_dwell", {})
                    _bd[npc_id] = {
                        "ready_tick": current_tick + BOUNDARY_DWELL_TICKS,
                        "neighbor": _neighbor,
                        # SPATIAL-KNOWLEDGE-01: via — какой выход пройден
                        # (источник direct-experience P4' в tick_orchestrator)
                        "via": target_node,
                    }
                    logger.info(
                        f"[BOUNDARY_DWELL] npc={npc_id} at {target_node}; transfer at tick {current_tick + BOUNDARY_DWELL_TICKS}"
                    )
            else:
                completion_changes.append(
                    SceneChange(
                        type=ChangeType.NPC_POSITION,
                        target=npc_id,
                        field="position",
                        value=_entry_node,
                        cause="traversal_complete",
                        tick=current_tick,
                        target_location_id=_target_location_id,  # ДОЛГ 6.2
                    )
                )

            # Факт 2: Визуальная позиция — только intra-location.
            # ДОЛГ 6.2: Boundary transition НЕ эмитит local_position.
            # SceneChange = semantic event, apply_changes = geometric resolver.
            if not _is_boundary and len(wp) >= 2:
                completion_changes.append(
                    SceneChange(
                        type=ChangeType.NPC_POSITION,
                        target=npc_id,
                        field="local_position",
                        value={"x": wp[-1][0], "y": wp[-1][1]},
                        cause="traversal_complete",
                        tick=current_tick,
                    )
                )

            # Шаг 1.4.5 (ТЗ Ветвь 1): приземление после прыжка — физическое
            # событие. Impact — единая физика вертикали (jump_impact_speed по
            # максимальной дуге JUMP-сегментов); потребитель — CombatSubscriber
            # (травма при превышении LANDING_DAMAGE_SPEED_THRESHOLD).
            # FALLING вне транзита (сброс с высоты) — будущая работа карт:
            # пол всех текущих локаций z=0 (аудит §5.2, 3D-геометрии пола нет).
            _seg_modes = trav.get("segment_modes") or []
            _jump_arcs = [
                float(trav.get("segment_arc_heights", [])[i])
                for i, _m in enumerate(_seg_modes)
                if str(_m).upper() == "JUMP" and i < len(trav.get("segment_arc_heights", []))
            ]
            _arc = max(_jump_arcs) if _jump_arcs else 0.0
            if _arc > 0.0:
                from app.domain.constants import LANDING_FORCE_PER_SPEED
                from app.domain.events import EventDTO
                from app.domain.traversal_schema import jump_impact_speed
                from app.services.events.event_bus import get_event_bus
                from app.services.events.event_identity import next_event_identity
                from app.services.events.event_types import EventType

                _impact = jump_impact_speed(_arc, float(duration_ticks))
                _evt_tick, _evt_ordinal = next_event_identity(ctx.scene_state, EventType.LANDING.value, npc_id)
                get_event_bus().publish(
                    EventDTO.create(
                        event_type=EventType.LANDING.value,
                        source=npc_id,
                        payload={
                            "actor_id": npc_id,
                            "target_id": npc_id,
                            "impact_speed": round(_impact, 4),
                            "damage_type": "blunt",
                            "target_zone": "legs",  # прыжок приземляет на ноги
                            "force": round(_impact * LANDING_FORCE_PER_SPEED, 4),
                        },
                        timestamp=float(_evt_tick),
                        ordinal=_evt_ordinal,
                    )
                )
                logger.info(
                    f"[LANDING] npc={npc_id} arc={_arc:.2f} impact={_impact:.2f} (порог травмы в потребителе)"
                )

            # ADR-XXX: Traversal Lifecycle — SSM owns status transitions.
            # TickOrchestrator только эмитит факты (SceneChange), не мутирует active_traversals.
            # SSM.apply_change выполнит: position snap → status COMPLETED → zombie cleanup.
            logger.debug(
                f"[TRAVERSAL] Lifecycle emit: npc={npc_id} arrived at {target_node} boundary={_is_boundary}. SceneChanges emitted."
            )

    # ADR-XXX: Zombie cleanup перенесён в SSM.apply_changes (SSOT owner).
    # TickOrchestrator больше не мутирует active_traversals напрямую.

    # STL: Схлопываем реальность через единый commit-point
    if completion_changes and orchestrator._scene_manager:
        apply_with_shadow_observation(ctx, orchestrator, completion_changes, phase_label="TRAVERSAL_COMPLETE")
        logger.info(f"[STL_COMMIT] Traversal completion: {len(completion_changes)} changes applied")


def apply_with_shadow_observation(ctx: Any, orchestrator: Any, changes: list, phase_label: str = "") -> int:
    """ФАЗА 1 (ADR-O-201): Legacy + Shadow parallel execution.

    Legacy = AUTHORITATIVE. Shadow = OBSERVER only.
    Нулевое изменение поведения системы.

    Порядок:
    1. Строим snapshot ДО мутации
    2. Shadow компилирует NPC_POSITION changes
    3. Legacy применяет (авторитетный)
    4. Сравниваем результаты через EquivalenceValidator
    """
    from app.models.world_snapshot import WorldSnapshot, build_snapshot
    from app.services.scene_change import ChangeType, SceneChange

    if not changes or not orchestrator._scene_manager:
        return 0

    # ── Shadow compilation (ДО мутации) ─────────────────────────
    _spatial_changes = [
        ch
        for ch in changes
        if isinstance(ch, SceneChange)
        and ch.type == ChangeType.NPC_POSITION
        and ch.field in ("position", "local_position")
    ]

    logger.debug(
        f"[GATE_C] phase={phase_label} total_changes={len(changes)} spatial_candidates={len(_spatial_changes)} has_svc={orchestrator._spatial_service is not None}"
    )
    _snapshot: Optional[WorldSnapshot] = None
    _shadow_results: Dict[str, Any] = {}

    if _spatial_changes and orchestrator._spatial_service:
        try:
            # Stage 1 Task 1.3: Используем снапшот из TickOrchestrator (единственный producer)
            _snapshot = getattr(ctx, "tick_snapshot", None)  # noqa: ENIGMA002
            if not _snapshot:
                # Fallback для обратной совместимости (если ctx.tick_snapshot не задан)
                _snapshot = build_snapshot(
                    tick=ctx.tick_number,
                    campaign_id=ctx.campaign_id,
                    location_id=ctx.scene_state.get("location_id", ""),
                    spatial_service=orchestrator._spatial_service,
                    scene_state=ctx.scene_state,
                    rng_seed=ctx.tick_number,
                )
            logger.debug(f"[GATE_D1] phase={phase_label} snapshot_created={_snapshot is not None}")
            _compiled_count = 0
            for _ch in _spatial_changes:
                _thick = orchestrator._event_compiler.compile(_snapshot, _ch)
                logger.debug(f"[GATE_D2] phase={phase_label} compiled_thick={_thick is not None}")
                if _thick is not None:
                    _shadow_results[_ch.target] = _thick
                    # CSSE Stage 2: collect ThickSceneChange for projection parity
                    if not hasattr(orchestrator, "_tick_thick_changes"):
                        orchestrator._tick_thick_changes = []
                    orchestrator._tick_thick_changes.append(_thick)
                    _compiled_count += 1
            logger.info(
                f"[DUAL_RAIL][{phase_label}] spatial_changes={len(_spatial_changes)} "
                f"shadow_compiled={_compiled_count} snapshot_id={_snapshot.snapshot_id.hex[:8]}"
            )
        except Exception as _e:
            logger.warning(f"[DUAL_RAIL] Shadow compilation failed: {_e}")

    # ── ADR-O-458 этап 2 (гейт «двойная запись координат отсутствует») ──
    # ProjectionEngine — вычислитель и верификатор (thick-контракт + shadow
    # через project()); ЕДИНСТВЕННЫЙ писатель факта движения в scene_state —
    # SSM.apply_changes (authoritative, ниже). Прежняя PE-запись в реальный
    # state до legacy (ADR-O-204 S103, «устраняет drift_B») создавала двух
    # писателей одних полей position/local_position/traversals в одном тике;
    # drift_B устраняется единственным писателем, а не вторым автором записи.

    # ── Legacy apply (AUTHORITATIVE) ────────────────────────────
    _applied = orchestrator._scene_manager.apply_changes(ctx.campaign_id, changes, ctx.scene_state)

    # ── Validation (ПОСЛЕ мутации) ──────────────────────────────
    if _shadow_results and _snapshot is not None:
        for _npc_id, _thick in _shadow_results.items():
            orchestrator._validate_shadow_vs_legacy(
                snapshot=_snapshot,
                tick=ctx.tick_number,
                npc_id=_npc_id,
                thick=_thick,
                scene_state=ctx.scene_state,
                phase_label=phase_label,
            )

    logger.debug(
        f"[GATE_E] phase={phase_label} validated={len(_shadow_results) if _shadow_results else 0} applied={_applied}"
    )
    return int(_applied)
