# path: backend/app/services/spatial/traversal_execution_system.py
"""
TraversalExecutionSystem — вычисляет текущую позицию NPC на основе TraversalState.
Реализация ADR-O-315: Движение — это процесс во времени, координата — производная.
"""

import logging
import math
from typing import Any, Dict, List, Tuple

logger = logging.getLogger(__name__)


class TraversalExecutionSystem:
    """Продвигает TraversalState и проецирует его в local_position (Derived State).
    S132.1: Segment-Aware Execution. Учитывает segment_modes (WALK/JUMP) для честной кинематики.
    """

    @staticmethod
    def advance(
        scene_state: Dict[str, Any],
        current_tick: int,
        spatial_service: Any = None,  # Phase D Э-2: перцепция дверей (is_boundary_node) — None = сим выключен
    ) -> None:
        """Вызывается в Фазе 0.5. Продвигает все активные маршруты."""
        traversals = scene_state.get("active_traversals", {})
        if not traversals:
            return

        logger.debug(f"[TRAV_EXEC_ADVANCE] tick={current_tick} active_traversals={list(traversals.keys())}")

        npc_positions = scene_state.setdefault("npc_positions", {})
        completed_npcs = []

        for npc_id, trav in traversals.items():
            if trav.get("status") != "MOVING":
                continue

            started_tick = trav.get("started_tick", current_tick)
            duration_ticks = trav.get("duration_ticks", 1)
            waypoints = trav.get("path_waypoints", [])

            # S134.1: Жёсткая валидация кинематического контракта.
            segment_modes = trav.get("segment_modes")
            segment_arc_heights = trav.get("segment_arc_heights")

            modes_missing = segment_modes is None
            arcs_missing = segment_arc_heights is None

            if modes_missing and arcs_missing:
                # A. Legacy fallback для старых сохранений без сегментов
                logger.warning(f"[TRAV_EXEC] Legacy traversal for {npc_id}, synthesizing WALK.")
                expected_segs = max(0, len(waypoints) - 1)
                segment_modes = ["WALK"] * expected_segs
                segment_arc_heights = [0.0] * expected_segs
            elif modes_missing or arcs_missing:
                # C. Partial corruption — игра должна упасть громко
                from app.errors import SimulationIntegrityError

                raise SimulationIntegrityError(
                    invariant_id="INV-TRAV-CONTRACT",
                    message=f"Partial contract corruption for {npc_id}: one of segment_modes/arc_heights is missing",
                    suspect_files=["backend/app/services/spatial/movement_engine.py"],
                    file=__file__,
                    line=48,
                )
            elif len(segment_modes) != len(waypoints) - 1 or len(segment_arc_heights) != len(waypoints) - 1:
                # B. Invalid length — игра должна упасть громко
                from app.errors import SimulationIntegrityError

                raise SimulationIntegrityError(
                    invariant_id="INV-TRAV-CONTRACT",
                    message=f"Kinematic contract violated for {npc_id}: len(segment_modes) != len(waypoints)-1",
                    suspect_files=[
                        "backend/app/services/spatial/movement_engine.py",
                        "backend/app/domain/traversal_schema.py",
                    ],
                    file=__file__,
                    line=57,
                )

            if not waypoints:
                continue

            elapsed_ticks = current_tick - started_tick

            if elapsed_ticks >= duration_ticks:
                # Маршрут завершён — Snap на финальную точку
                target_xy = waypoints[-1]
                npc_positions.setdefault(npc_id, {}).update(
                    {
                        "local_position": {
                            "x": target_xy[0],
                            "y": target_xy[1],
                            "z": 0.0,  # S132.1: Завершение прыжка — возврат на землю
                        }
                    }
                )
                # BUG-SPATIAL-026 FIX: Используем transition_traversal() FSM вместо прямой мутации.
                from app.domain.traversal_schema import transition_traversal

                if not transition_traversal(trav, "COMPLETED"):
                    logger.error(f"[TRAV_EXEC_FSM] Failed to transition to COMPLETED for npc={npc_id}")
                completed_npcs.append(npc_id)
                # BUG-SPATIAL-031 FIX: Обновляем position (node_id) при завершении транзита
                target_node_id = trav.get("target_node")
                if target_node_id:
                    npc_positions[npc_id]["position"] = target_node_id
                logger.info(f"[TRAV_EXEC] COMPLETED: npc={npc_id} snapped to {target_xy} node={target_node_id}")
                # Phase D Э-2 (Mechanism A, вердикт Мастера): arrival на
                # boundary-узел без знания маршрута наружу = вход в существующий
                # transfer-контур. Пишем ТОЛЬКО канонический dwell-payload
                # (ready_tick/neighbor/via — форма movement_engine:414-418).
                # neighbor — из boundary_map (физика двери, объект среды), НЕ из
                # эпистемики NPC: сосед узнается после transfer через
                # dwell-ветку EXITS_TO. Transfer/location/position/S186 — не
                # здесь: единственный владелец исполнения — tick_orchestrator
                # (_resolve_cross_location_transfers), прецедент «много
                # producers, один executor» (ADR-O-363).
                if spatial_service is not None and spatial_service.is_boundary_node(target_node_id):
                    _dwell = scene_state.setdefault("boundary_dwell", {})
                    if npc_id not in _dwell:
                        _b_info = spatial_service.get_boundary_info(target_node_id) or {}
                        _neighbor = _b_info.get("neighbor_chunk", "")
                        if _neighbor:
                            from app.core.constants import BOUNDARY_DWELL_TICKS

                            _dwell[npc_id] = {
                                "ready_tick": current_tick + BOUNDARY_DWELL_TICKS,
                                "neighbor": _neighbor,
                                "via": target_node_id,
                            }
                            logger.info(
                                f"[BOUNDARY_DWELL] npc={npc_id} arrival-seam at {target_node_id}; "
                                f"transfer at tick {current_tick + BOUNDARY_DWELL_TICKS}"
                            )
            else:
                # Маршрут активен — интерполяция по пути
                progress = elapsed_ticks / duration_ticks if duration_ticks > 0 else 1.0
                pos, seg_idx = TraversalExecutionSystem._interpolate_path(
                    waypoints, progress, segment_modes, segment_arc_heights
                )
                if pos:
                    npc_positions.setdefault(npc_id, {}).update(
                        {
                            "local_position": {
                                "x": pos[0],
                                "y": pos[1],
                                "z": pos[2],  # S132.1: Z-координата для прыжков
                            }
                        }
                    )
                    # Обновляем current_waypoint_idx для фронтенда
                    trav["current_waypoint_idx"] = seg_idx

        # Очистка завершённых маршрутов из active_traversals (FIX NEW-SPATIAL-001)
        # Удаляем зомби-записи, чтобы NPC могли начать новый маршрут.
        _active_traversals = scene_state.get("active_traversals", {})
        # S203.3 (Stage 2A, ADR-O-363; Ц1): SSM zombie-GC — ЕДИНСТВЕННЫЙ
        # владелец удаления. TES завершает lifecycle (transition→COMPLETED),
        # запись остаётся терминальной до GC-прохода SSM (контракт плейсхолдера
        # ADR-XXX, поглощённого O-363). Не-MOVING записи TES не двигает —
        # физика остановлена статусом.
        from app.services.action.commitment_registry import CommitmentRegistry

        for npc_id in completed_npcs:
            CommitmentRegistry.mirror_traversal_completed(scene_state, npc_id, current_tick)

    @staticmethod
    def sample_positions(
        scene_state: Dict[str, Any],
        current_tick: int,
        substeps_k: int = 4,
    ) -> Dict[str, list]:
        """Шаг 1.3 (BUILD_MAP Ф3.1): подшаг-сэмплы позиций MOVING транзитов.

        ЧИСТАЯ READ-ONLY функция: детерминированные промежуточные позиции
        {npc_id: [(x, y, z) × K]} внутри тика (dt_sub = 1/K тика, НЕ
        wall-clock — DET-1). SSOT local_position пишет TES один раз за тик
        (владелец производной координаты прежний); сэмплы — производные для
        коллизий, событий близости и анимации фронта. Порядок NPC — по id.
        """
        out: Dict[str, list] = {}
        if substeps_k <= 0:
            return out
        _trav_map = scene_state.get("active_traversals") or {}
        for npc_id in sorted(_trav_map.keys()):
            trav = _trav_map[npc_id]
            if not isinstance(trav, dict) or trav.get("status") != "MOVING":
                continue
            _waypoints = trav.get("path_waypoints") or []
            if len(_waypoints) < 2:
                continue
            _modes = trav.get("segment_modes") or ["WALK"]
            _arcs = trav.get("segment_arc_heights") or [0.0]
            _started = float(trav.get("started_tick", current_tick))
            _duration = float(trav.get("duration_ticks", 1)) or 1.0
            _samples = []
            for k in range(substeps_k):
                # позиция на подшаге k: elapsed + (k+1)/K доля тика;
                # elapsed — в тиках ядра (не wall-clock, DET-1)
                _elapsed = (current_tick - _started) + (k + 1) / substeps_k
                _progress = min(1.0, max(0.0, _elapsed / _duration))
                _pos, _seg_idx = TraversalExecutionSystem._interpolate_path(
                    _waypoints, _progress, _modes, _arcs
                )
                _round = lambda v: round(float(v), 4)  # noqa: E731
                _samples.append((_round(_pos[0]), _round(_pos[1]), _round(_pos[2])))
            out[npc_id] = _samples
        return out

    @staticmethod
    def resolve(npc_id: str, scene_state: Dict[str, Any], current_tick: int) -> Tuple[float, float]:
        """Чистая функция: возвращает текущую мировую позицию NPC (x, y)."""
        trav = scene_state.get("active_traversals", {}).get(npc_id)
        if trav and trav.get("status") == "MOVING":
            started_tick = trav.get("started_tick", current_tick)
            duration_ticks = trav.get("duration_ticks", 1)
            waypoints = trav.get("path_waypoints", [])
            segment_modes = trav.get("segment_modes", [])
            segment_arc_heights = trav.get("segment_arc_heights", [])
            if not segment_modes or len(segment_modes) != len(waypoints) - 1:
                segment_modes = ["WALK"] * max(1, len(waypoints) - 1)
                segment_arc_heights = [0.0] * max(1, len(waypoints) - 1)

            if waypoints:
                elapsed_ticks = current_tick - started_tick
                if elapsed_ticks >= duration_ticks:
                    return (waypoints[-1][0], waypoints[-1][1])
                progress = elapsed_ticks / duration_ticks if duration_ticks > 0 else 1.0
                pos, _ = TraversalExecutionSystem._interpolate_path(
                    waypoints, progress, segment_modes, segment_arc_heights
                )
                if pos:
                    return (pos[0], pos[1])

        # Fallback на кэшированную позицию
        lp = scene_state.get("npc_positions", {}).get(npc_id, {}).get("local_position", {})
        return (lp.get("x", 0.0), lp.get("y", 0.0))

    @staticmethod
    def _interpolate_path(
        waypoints: List[Any], progress: float, segment_modes: List[str], segment_arc_heights: List[float]
    ) -> Tuple[Tuple[float, float, float], int]:
        """S132.1: Интерполяция вдоль пути с учётом сегментов (WALK/JUMP).
        Возвращает ((x, y, z), current_segment_index).
        """
        if not waypoints:
            return ((0.0, 0.0, 0.0), 0)
        if len(waypoints) == 1:
            return ((waypoints[0][0], waypoints[0][1], 0.0), 0)

        total_dist = 0.0
        segment_dists = []
        for i in range(len(waypoints) - 1):
            dx = waypoints[i + 1][0] - waypoints[i][0]
            dy = waypoints[i + 1][1] - waypoints[i][1]
            d = math.hypot(dx, dy)
            segment_dists.append(d)
            total_dist += d

        if total_dist == 0:
            return ((waypoints[0][0], waypoints[0][1], 0.0), 0)

        target_dist = total_dist * progress
        current_dist = 0.0

        for i, seg_dist in enumerate(segment_dists):
            if current_dist + seg_dist >= target_dist:
                seg_progress = (target_dist - current_dist) / seg_dist if seg_dist > 0 else 0.0

                # S132.1: Линейная интерполяция для X и Y (работает для обоих режимов)
                x = waypoints[i][0] + (waypoints[i + 1][0] - waypoints[i][0]) * seg_progress
                y = waypoints[i][1] + (waypoints[i + 1][1] - waypoints[i][1]) * seg_progress

                # S132.1: Вычисление Z (высоты) в зависимости от режима сегмента
                mode = segment_modes[i] if i < len(segment_modes) else "WALK"
                if mode == "JUMP":
                    # Параболическая траектория: z(t) = 4 * h * t * (1 - t)
                    # где h - максимальная высота прыжка, t - локальный прогресс сегмента [0..1]
                    arc_h = segment_arc_heights[i] if i < len(segment_arc_heights) else 1.0
                    z = 4.0 * arc_h * seg_progress * (1.0 - seg_progress)
                else:
                    z = 0.0  # WALK - движение по земле

                return ((x, y, z), i)

            current_dist += seg_dist

        return ((waypoints[-1][0], waypoints[-1][1], 0.0), len(segment_dists) - 1)
