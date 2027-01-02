from __future__ import annotations

from app.core.loud_getattr import loud_getattr as _lg_la

# backend/app/services/spatial/graph_compiler.py
# Назначение: Компилирует editor JSON → runtime graph + alias_map
# Читает nodes из editor JSON напрямую. Сохраняет абсолютные x, y.
# Генерирует канонические ID: "location_id:editor_id"
# Строит alias_map для обратной совместимости: {"bar_area": "tavern_silver_wolf:bar_area"}
# Зависимости: app.models.spatial_contracts, app.services.spatial.role_resolver, stdlib
"""
- Добавить поддержку editor_tags, когда UI будет их отдавать
- В будущем: поддержка многоязычных лейблов (сейчас только русский и английский) — может потребоваться более сложная NLP-логика в RoleResolver
- Возможно, добавить в alias_map обратные ссылки для удобства (canonical_id → editor_id), если это будет нужно для UI
- В будущем можно добавить поддержку дополнительных типов узлов из editor JSON (например, "obstacle", "spawn_point") с соответствующими ролями
"""


import json
import logging
import math
from collections import deque
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

from app.models.spatial_contracts import NodeRef, NodeRole
from app.services.spatial.role_resolver import resolve_role

logger = logging.getLogger(__name__)

# ADR-121: Role-based legacy aliases — модульная константа (общая для обоих слоёв)
# Schedule/FLEE генерирует "bed", "bar_area" — эти имена должны резолвиться
# в канонические ID графа через alias_map
_ROLE_LEGACY_ALIASES: Dict[NodeRole, Set[str]] = {
    NodeRole.ENTRANCE: {"entrance", "entry"},
    NodeRole.BAR: {"bar_area", "behind_bar", "bar"},
    NodeRole.BED: {"bed", "sleeping_area"},
    NodeRole.TABLE: {"table_area", "dining"},
    NodeRole.WORKBENCH: {"workshop", "forge"},
    NodeRole.MARKET: {"market_area", "shop"},
}

# Корень проекта (Enigma/) — динамическое определение от расположения файла
_PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent.parent.parent


def compile_graph(
    editor_data: Dict[str, Any],
    location_id: str,
    level: Optional[str] = None,
) -> Tuple[
    Dict[str, NodeRef],
    Dict[str, Set[str]],
    Dict[str, str],
    Dict[str, Dict[str, Any]],
    Dict[str, List[Tuple[float, float]]],
    List[Dict[str, Any]],
    List[Dict[str, Any]],
    List[Dict[str, Any]],
]:
    """Компилирует editor JSON в runtime graph + alias_map.

    Аргументы:
        editor_data: словарь из editor JSON (с ключами "nodes", "passages")
        location_id: идентификатор локации (напр. "tavern_silver_wolf")
        level: вертикальный уровень (ground, basement, floor_2)

    Возвращает:
        (graph, alias_map)
        graph: dict[canonical_id, NodeRef]
        alias_map: dict[legacy_id, canonical_id]
    """
    if not editor_data:
        logger.error(f"[GRAPH_COMPILER] editor_data is None для {location_id}. Возвращаем пустой граф.")
        return {}, {}, {}, {}, {}, [], [], []

    graph: Dict[str, NodeRef] = {}
    connections: Dict[str, Set[str]] = {}
    alias_map: Dict[str, str] = {}

    # ADR-121: Двухслойная топология
    # "nodes" (dict) — навигационная топология (точки пути + связи между ними)
    # "rooms" (list) — физические контейнеры (bounding boxes для LOS/коллизий)
    # Оба слоя существуют одновременно и компилируются параллельно.
    # Ни один слой не деградирует при наличии другого.
    nodes_raw = editor_data.get("nodes") or {}
    rooms_raw = editor_data.get("rooms")
    _has_nav = isinstance(nodes_raw, dict) and bool(nodes_raw)
    _has_rooms = isinstance(rooms_raw, (list, dict)) and bool(rooms_raw)

    # ── Layer 1: Навигационная топология (nodes) ──────────────────
    # Навигационные узлы имеют точные координаты и явные связи.
    # Это первичный слой для pathfinding и семантического резолва.
    if _has_nav:
        for node_id, node_data in nodes_raw.items():
            if not isinstance(node_data, dict):
                continue
            canonical_id = f"{location_id}:{node_id}"
            nx = node_data.get("x", 0.0)
            ny = node_data.get("y", 0.0)
            node_label = node_data.get("label", node_data.get("name", node_id))

            # ADR-O-326: JSON role is absolute truth (SSOT). No guessing if role is explicit.
            _json_role = node_data.get("role")
            _manifest = None
            if _json_role:
                try:
                    _manifest = NodeRole(_json_role)
                except ValueError:
                    _manifest = None

            node_ref = NodeRef(
                node_id=canonical_id,
                x=nx,
                y=ny,
                role=resolve_role(
                    node_label=node_label,
                    editor_type=node_data.get("type"),
                    editor_tags=node_data.get("tags", []),
                    node_id=node_id,
                    manifest_override=_manifest,
                ),
                tags=node_data.get("tags", []),
                zone_id=location_id,
                level=level,
            )
            graph[canonical_id] = node_ref
            alias_map[node_id] = canonical_id

            # name-alias (label → canonical_id)
            if node_label and node_label.lower() not in alias_map:
                alias_map[node_label.lower()] = canonical_id

            # Явные алиасы из editor JSON
            for alias in node_data.get("aliases", []):
                alias_map[alias.lower()] = canonical_id

            # ADR-114: Role-based legacy aliases
            _legacy_names = _ROLE_LEGACY_ALIASES.get(node_ref.role, set())
            for _alias in _legacy_names:
                if _alias not in alias_map:
                    alias_map[_alias] = canonical_id

    # ── Layer 2: Физические контейнеры (rooms) ────────────────────
    # Комнаты — bounding boxes для LOS, коллизий, контейнмента.
    # Добавляются в граф ТОЛЬКО если не представлены навигационными узлами.
    # Комнаты с навигационным представлением обогащают alias_map своими именами.
    rooms: Dict[str, Dict[str, Any]] = {}
    if _has_rooms:
        if isinstance(rooms_raw, list):
            for item in rooms_raw:
                if isinstance(item, dict):
                    rid: str = str(item.get("id", item.get("room_id", f"room_{len(rooms)}")))
                    rooms[rid] = item
        elif isinstance(rooms_raw, dict):
            rooms = dict(rooms_raw)

        if rooms:
            # ADR-091: Фильтрация container-комнат (внешних границ)
            room_ids = list(rooms.keys())
            container_ids = set()
            for i in range(len(room_ids)):
                for j in range(len(room_ids)):
                    if i == j:
                        continue
                    r1 = rooms[room_ids[i]]
                    r2 = rooms[room_ids[j]]
                    x1_min, y1_min = r1.get("x", 0.0), r1.get("y", 0.0)
                    x1_max = x1_min + r1.get("width", 0.0)
                    y1_max = y1_min + r1.get("height", 0.0)
                    x2_min, y2_min = r2.get("x", 0.0), r2.get("y", 0.0)
                    x2_max = x2_min + r2.get("width", 0.0)
                    y2_max = y2_min + r2.get("height", 0.0)
                    if (
                        x1_min <= x2_min + 0.5
                        and y1_min <= y2_min + 0.5
                        and x1_max >= x2_max - 0.5
                        and y1_max >= y2_max - 0.5
                    ):
                        container_ids.add(room_ids[i])
                        logger.warning(
                            f"[GRAPH_COMPILER] Комната '{room_ids[i]}' содержит "
                            f"'{room_ids[j]}'. Это внешняя граница — исключена."
                        )
            if container_ids:
                rooms = {rid: data for rid, data in rooms.items() if rid not in container_ids}

    if not _has_nav and not rooms:
        logger.warning(f"[GRAPH_COMPILER] Нет узлов (rooms/nodes) в {location_id}")
        return {}, {}, {}, {}, {}, [], [], []

    # ── Извлечение физической геометрии (ETKE-IK v1) ─────────────
    # Геометрия комнат нужна WorldTopologyProvider для вычисления AffordanceVector.
    rooms_geometry: Dict[str, List[Tuple[float, float]]] = {}
    for room_id, room_data in rooms.items():
        polygon = room_data.get("polygon")
        if polygon and isinstance(polygon, list) and len(polygon) >= 3:
            rooms_geometry[room_id] = [(float(p[0]), float(p[1])) for p in polygon]
        else:
            rx = room_data.get("x", 0.0)
            ry = room_data.get("y", 0.0)
            rw = room_data.get("width") or room_data.get("w") or 0.0
            rh = room_data.get("height") or room_data.get("h") or 0.0
            if rw > 0 and rh > 0:
                rooms_geometry[room_id] = [
                    (rx, ry),
                    (rx + rw, ry),
                    (rx + rw, ry + rh),
                    (rx, ry + rh),
                ]

    # ── Room → graph (orphan rooms + name enrichment) ──────────────
    # Для каждой комнаты проверяем: есть ли навигационный узел,
    # представляющий эту комнату? Если да — обогащаем alias_map.
    # Если нет — добавляем как самостоятельный узел (обратная совместимость).
    if rooms:
        for room_id, room_data in rooms.items():
            canonical_id = f"{location_id}:{room_id}"
            room_name = room_data.get("name", "")

            # Стратегия маппинга: name → nav node (по label) или position → nav node (по центроиду)
            _nav_match = None

            # 1) Точное совпадение имени комнаты с label навигационного узла
            if _has_nav and room_name:
                # N5-style FIX: Гарантируем, что nodes_raw — это dict
                if not isinstance(nodes_raw, dict):
                    nodes_raw = {}

                for nid, ndata in nodes_raw.items():
                    if not isinstance(ndata, dict):
                        continue

                    # Безопасно извлекаем значение, по умолчанию пустая строка
                    nav_label_raw = ndata.get("label", ndata.get("name", ""))
                    # Явно приводим к строке, так как JSON может содержать числа или списки
                    nav_label = str(nav_label_raw) if nav_label_raw else ""

                    if nav_label and nav_label.lower() == str(room_name).lower():
                        _nav_match = f"{location_id}:{nid}"
                        break

            # 2) Центроид комнаты рядом с навигационным узлом
            if _nav_match is None and _has_nav:
                rx = room_data.get("x", 0.0)
                ry = room_data.get("y", 0.0)
                rw = room_data.get("width") or room_data.get("w") or 0.0
                rh = room_data.get("height") or room_data.get("h") or 0.0
                room_cx = rx + rw / 2
                room_cy = ry + rh / 2
                for nid, ndata in nodes_raw.items():
                    if not isinstance(ndata, dict):
                        continue
                    nav_x = ndata.get("x", 0.0)
                    nav_y = ndata.get("y", 0.0)
                    if abs(room_cx - nav_x) < 1.0 and abs(room_cy - nav_y) < 1.0:
                        _nav_match = f"{location_id}:{nid}"
                        break

            if canonical_id in graph or _nav_match:
                # Комната уже представлена навигационным узлом — enrich alias_map
                _target = _nav_match or canonical_id
                if room_name and room_name.lower() not in alias_map:
                    alias_map[room_name.lower()] = _target
                for alias in room_data.get("aliases", []):
                    if alias.lower() not in alias_map:
                        alias_map[alias.lower()] = _target
                continue

            # ADR-S91.1: Навигационная топология (nodes) — первичный источник графа.
            # Если есть nodes, orphan rooms (без навигационного узла) — это физические контейнеры (LOS/коллизии),
            # а не точки пути. Добавление их в graph создаёт изолированные компоненты.
            if _has_nav:
                logger.debug(f"[GRAPH_COMPILER] Orphan room '{room_id}' пропущена (nav layer active).")
                continue

            # Orphan room — нет навигационного представления (fallback mode: graph = rooms)
            rx = room_data.get("x", 0.0)
            ry = room_data.get("y", 0.0)
            rw = room_data.get("width") or room_data.get("w") or 0.0
            rh = room_data.get("height") or room_data.get("h") or 0.0
            center_x = rx + rw / 2
            center_y = ry + rh / 2

            node_ref = NodeRef(
                node_id=canonical_id,
                x=center_x,
                y=center_y,
                role=resolve_role(
                    node_label=room_data.get("name", room_id),
                    editor_type=room_data.get("type"),
                    node_id=room_id,
                ),
                tags=room_data.get("tags", []),
                zone_id=location_id,
                level=level,
            )
            graph[canonical_id] = node_ref
            alias_map[room_id] = canonical_id

            if room_name and room_name != room_id and room_name.lower() not in alias_map:
                alias_map[room_name.lower()] = canonical_id

            for alias in room_data.get("aliases", []):
                alias_map[alias.lower()] = canonical_id

            _legacy_names = _ROLE_LEGACY_ALIASES.get(node_ref.role, set())
            for _alias in _legacy_names:
                if _alias not in alias_map:
                    alias_map[_alias] = canonical_id

    # ── Компиляция связей ──────────────────────────────────────────
    if _has_nav:
        # Навигационные связи из per-node connections (первичный источник)
        for node_id, node_data in nodes_raw.items():
            if not isinstance(node_data, dict):
                continue
            from_canonical = alias_map.get(node_id, f"{location_id}:{node_id}")
            for target_id in node_data.get("connections", []):
                to_canonical = alias_map.get(target_id, f"{location_id}:{target_id}")
                if from_canonical in graph and to_canonical in graph:
                    connections.setdefault(from_canonical, set()).add(to_canonical)
                    connections.setdefault(to_canonical, set()).add(from_canonical)
                else:
                    logger.warning(f"[GRAPH_COMPILER] Пропуск связи {node_id}→{target_id}: узел не найден в графе")
    else:
        # Обратная совместимость: passages/connections из editor JSON
        # IPT-CLEANUP FIX: Не автогенерировать рёбра между комнатами, если в карте уже есть явные node connections.
        # Иначе появляются "призрачные" рёбра сквозь стены без дверей.
        passages = editor_data.get("passages", editor_data.get("connections", []))
        if not passages and len(rooms) > 1 and not connections:
            passages = _infer_connections_from_adjacency(rooms)

        for passage in passages:
            from_legacy = passage.get("from") or ""
            to_legacy = passage.get("to") or ""
            if not from_legacy or not to_legacy:
                continue
            from_canonical = alias_map.get(from_legacy, f"{location_id}:{from_legacy}")
            to_canonical = alias_map.get(to_legacy, f"{location_id}:{to_legacy}")
            if from_canonical in graph and to_canonical in graph:
                connections.setdefault(from_canonical, set()).add(to_canonical)
                if not passage.get("one_way", False):
                    connections.setdefault(to_canonical, set()).add(from_canonical)
            else:
                logger.warning(f"[GRAPH_COMPILER] Пропуск связи {from_legacy}→{to_legacy}: узел не найден в графе")

    # ── Layer 3: Boundary Nodes (ДОЛГ 6.2) ──────────────────────────
    # Читаем adjacency и создаём виртуальные узлы выхода из чанка.
    # Boundary node — семантическая точка перехода в соседний чанк.
    boundary_map: Dict[str, Dict[str, Any]] = {}
    adjacency = editor_data.get("adjacency")
    if isinstance(adjacency, dict) and adjacency and graph:
        _create_boundary_nodes(
            graph=graph,
            connections=connections,
            alias_map=alias_map,
            boundary_map=boundary_map,
            location_id=location_id,
            adjacency=adjacency,
            origin=editor_data.get("origin", {"x": 0.0, "y": 0.0}),
            size=editor_data.get("size", {"w": 10.0, "h": 10.0}),
        )

    _validate_connectivity(graph, connections, location_id)

    logger.info(
        f"[GRAPH_COMPILER] {location_id}: compiled {len(graph)} nodes, "
        f"{sum(len(v) for v in connections.values()) // 2} edges, "
        f"{len(alias_map)} aliases, "
        f"{len(boundary_map)} boundaries (nav={_has_nav}, rooms={_has_rooms})"
    )

    # ДОЛГ 6.2: _legacy_compile не имеет adjacency → boundary_map пуста
    # ETKE-IK v1: возвращаем rooms_geometry 5-м элементом
    # ADR-O-324: возвращаем spatial_walls и spatial_obstacles 6-м и 7-м элементом
    spatial_walls, spatial_obstacles = _build_spatial_data(editor_data)

    _normalize_bed_node_clearance(graph, spatial_obstacles, location_id)

    # S129 FIX: P4-02 — Геометрическая валидация графа. Ловим рёбра, проходящие сквозь стены.
    _validate_navigation_geometry(graph, connections, spatial_walls, spatial_obstacles, location_id)

    # ADR-O-330: Извлекаем физические объекты с аффордансами (кровати, палатки, верстаки)
    affordance_objects = _extract_affordance_objects(editor_data)
    return (
        graph,
        connections,
        alias_map,
        boundary_map,
        rooms_geometry,
        spatial_walls,
        spatial_obstacles,
        affordance_objects,
    )


def _validate_navigation_geometry(
    graph: Dict[str, Any],
    connections: Dict[str, Set[str]],
    spatial_walls: List[Dict[str, Any]],
    spatial_obstacles: List[Dict[str, Any]],
    location_id: str,
) -> None:
    """S129: Проверяет, что навигационные рёбра не пересекают физическую геометрию."""
    for from_id, neighbors in connections.items():
        from_node = graph.get(from_id)
        if not from_node:
            continue

        # S137.1: Собираем заблокированные рёбра, чтобы удалить их из графа.
        _blocked_edges = set()
        for to_id in list(neighbors):
            # Проверяем только A -> B, чтобы избежать дублирования логов (B -> A)
            if from_id > to_id:
                continue

            to_node = graph.get(to_id)
            if not to_node:
                continue

            is_blocked = False
            _is_wall_block = False  # S-142: Честный флаг блокировки стены
            _blocker = ""
            # 1. Проверка стен
            for wall in spatial_walls:
                if _segments_intersect(
                    from_node.x, from_node.y, to_node.x, to_node.y, wall["x1"], wall["y1"], wall["x2"], wall["y2"]
                ):
                    is_blocked = True
                    _is_wall_block = True
                    _blocker = f"WALL {wall}"
                    break

            # 2. Проверка препятствий (только walk=false)
            if not is_blocked:
                for obs in spatial_obstacles:
                    if not obs.get("passability", {}).get("walk", True):
                        if _line_rect_intersect(
                            from_node.x, from_node.y, to_node.x, to_node.y, obs["x"], obs["y"], obs["w"], obs["h"]
                        ):
                            # S140: Не блокируем ребро, если препятствие можно перепрыгнуть.
                            # LocalTraversalPlanner построит маршрут с JUMP-сегментом.
                            if not obs.get("passability", {}).get("jump_over", False):
                                is_blocked = True
                                _blocker = f"OBSTACLE {obs.get('id', obs)}"
                                break

            if is_blocked:
                # S-142 Topology Gate: Пересечение неразрезанной стены — критическая ошибка карты.
                # Стена уже разрезана дверями (wall_id) на этапе _build_spatial_data.
                # Если ребро пересекает оставшийся сегмент — это архитектурная ошибка карты.
                if _is_wall_block:
                    # BUG-TOPO-001 FIX: Временно логируем и удаляем ребро, не роняя SpatialService.
                    logger.warning(
                        f"[SPATIAL_VALIDATION] {location_id}: edge {from_id} -> {to_id} "
                        f"crosses solid wall. Missing door wall_id? Blocker: {_blocker}. Edge removed from graph.\n"
                        f"FIX: Добавьте door wall_id в стену ({_blocker}) в файле карты, либо удалите ребро {from_id} -> {to_id} из графа."
                    )
                    # Немедленно удаляем ребро из connections, чтобы оно не использовалось для маршрутизации
                    if from_id in connections:
                        connections[from_id].discard(to_id)
                    if to_id in connections:
                        connections[to_id].discard(from_id)
                else:
                    logger.debug(
                        f"[DEBUG_GEO_BLOCK] {from_id} ({from_node.x},{from_node.y}) -> {to_id} ({to_node.x},{to_node.y}) blocked by {_blocker}"
                    )
                    logger.warning(
                        f"[SPATIAL_VALIDATION] {location_id}: edge {from_id} -> {to_id} "
                        f"is geometrically blocked! Edge removed from graph.\n"
                        f"FIX: Проверьте координаты узлов или добавьте проход в карте."
                    )
                _blocked_edges.add((from_id, to_id))
                _blocked_edges.add((to_id, from_id))

        # S140 FIX: Фактическое удаление заблокированных рёбер из графа.
        for _src, _tgt in _blocked_edges:
            if _src in connections and _tgt in connections[_src]:
                connections[_src].remove(_tgt)


def _segments_intersect(
    x1: float, y1: float, x2: float, y2: float, x3: float, y3: float, x4: float, y4: float, eps: float = 1e-6
) -> bool:
    """Определение пересечения отрезков с ε-толерантностью (V8-SP-2 FIX)."""

    def _cross(ox: float, oy: float, ax: float, ay: float, bx: float, by: float) -> float:
        return (ax - ox) * (by - oy) - (ay - oy) * (bx - ox)

    d1 = _cross(x3, y3, x4, y4, x1, y1)
    d2 = _cross(x3, y3, x4, y4, x2, y2)
    d3 = _cross(x1, y1, x2, y2, x3, y3)
    d4 = _cross(x1, y1, x2, y2, x4, y4)
    if ((d1 > eps and d2 < -eps) or (d1 < -eps and d2 > eps)) and (
        (d3 > eps and d4 < -eps) or (d3 < -eps and d4 > eps)
    ):
        return True
    return False


def _line_rect_intersect(
    x1: float, y1: float, x2: float, y2: float, rx: float, ry: float, rw: float, rh: float
) -> bool:
    """Проверка пересечения отрезка с прямоугольником (AABB)."""
    # Если одна из точек внутри — уже пересечение
    if (rx <= x1 <= rx + rw and ry <= y1 <= ry + rh) or (rx <= x2 <= rx + rw and ry <= y2 <= ry + rh):
        return True
    # Проверка пересечения с 4 сторонами прямоугольника
    if _segments_intersect(x1, y1, x2, y2, rx, ry, rx + rw, ry):
        return True
    if _segments_intersect(x1, y1, x2, y2, rx + rw, ry, rx + rw, ry + rh):
        return True
    if _segments_intersect(x1, y1, x2, y2, rx, ry + rh, rx + rw, ry + rh):
        return True
    if _segments_intersect(x1, y1, x2, y2, rx, ry, rx, ry + rh):
        return True
    return False


def _extract_affordance_objects(editor_data: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Извлекает физические объекты с аффордансами из editor JSON.

    ADR-O-330: Кровать — это физический объект, а не навигационный узел.
    Возвращает список словарей с координатами и типами аффордансов.
    """
    objects = editor_data.get("objects", [])
    if not objects:
        return []

    # Временный детерминированный маппинг типа объекта → аффордансы
    _TYPE_TO_AFFORDANCE = {
        "bed": ["sleep", "rest"],
        "tent": ["sleep", "rest"],
        "forge": ["forge", "work"],
        "workbench": ["work", "craft"],
    }

    affordance_objects = []
    for obj in objects:
        obj_type = obj.get("type", "")
        affordances = _TYPE_TO_AFFORDANCE.get(obj_type)
        if not affordances:
            continue

        pos = obj.get("position", {})
        if not pos:
            continue

        affordance_objects.append(
            {
                "object_id": obj.get("id", obj_type),
                "source_type": obj_type,
                "affordances": affordances,
                "x": float(pos.get("x", 0.0)),
                "y": float(pos.get("y", 0.0)),
                "tags": obj.get("tags", []),
                "destroyed": obj.get("destroyed", False),
            }
        )
    return affordance_objects


def _find_walls_for_door(editor_data: Dict[str, Any], door: Dict[str, Any]) -> List[str]:
    """S143 §1: Авто-поиск ВСЕХ стен для двери по координатам.
    Возвращает список wall_id, на которых лежит дверь (perp_dist <= 0.5).
    Решает проблему дублирующихся стен между комнатами.
    """
    door_pos = door.get("position", {})
    px, py = door_pos.get("x", 0), door_pos.get("y", 0)

    found_walls: List[str] = []
    threshold = 0.5  # Порог дистанции

    for wall in editor_data.get("walls", []):
        wid = wall.get("id")
        x1, y1 = wall.get("x1", 0), wall.get("y1", 0)
        x2, y2 = wall.get("x2", 0), wall.get("y2", 0)
        dx, dy = x2 - x1, y2 - y1
        wall_len = (dx * dx + dy * dy) ** 0.5
        if wall_len == 0:
            continue

        ux = dx / wall_len
        uy = dy / wall_len
        vx, vy = px - x1, py - y1
        perp_dist = abs(vx * (-uy) + vy * ux)

        if perp_dist <= threshold:
            found_walls.append(wid)

    return found_walls


# Роль узла-спальни в editor JSON (SSOT: поле role в locations/*.json).
_SLEEP_NODE_ROLE: str = "bed"
# Аффорданс спального объекта (выставляется в _extract_affordance_objects).
_SLEEP_AFFORDANCE: str = "sleep"


def bind_sleep_objects_to_nodes(editor_data: Dict[str, Any]) -> Dict[str, str]:
    """Привязывает объекты-кровати/палатки к узлам BED один-к-одному.

    Вход:  editor_data — editor JSON локации (ключи "nodes", "objects").
    Выход: {object_id: editor_node_id}, например {"obj_57": "tent_2"}.
    Ограничения: учитываются только узлы с ролью BED; узел или объект
    участвует в привязке не более одного раза.

    Почему не «ближайший узел любой роли»: «Палатка №2» (obj_57) ближе к
    guard_post, чем к tent_2 — подпись спящего Гората оказалась бы на
    чужом объекте. Жадное сопоставление по возрастанию расстояния среди
    BED-узлов даёт однозначную пару для каждого места.
    """
    objects: List[Dict[str, Any]] = [
        o
        for o in _extract_affordance_objects(editor_data)
        if _SLEEP_AFFORDANCE in o["affordances"] and not o.get("destroyed", False)
    ]
    nodes: Dict[str, Dict[str, Any]] = {
        node_id: node
        for node_id, node in (editor_data.get("nodes") or {}).items()
        if node.get("role") == _SLEEP_NODE_ROLE
    }
    # Все пары (расстояние, объект, узел), ближайшие — первыми.
    pairs = sorted(
        (math.hypot(n["x"] - o["x"], n["y"] - o["y"]), o["object_id"], node_id)
        for o in objects
        for node_id, n in nodes.items()
    )
    bound_objects: Set[str] = set()
    bound_nodes: Set[str] = set()
    result: Dict[str, str] = {}
    for _distance, object_id, node_id in pairs:
        if object_id in bound_objects or node_id in bound_nodes:
            continue
        result[object_id] = node_id
        bound_objects.add(object_id)
        bound_nodes.add(node_id)

    # Громкая диагностика: потерянная пара означает, что спящий не получит подпись.
    for o in objects:
        if o["object_id"] not in bound_objects:
            logger.warning("[SLEEP_BIND] объект %s не получил BED-узел", o["object_id"])
    for node_id in nodes:
        if node_id not in bound_nodes:
            logger.warning("[SLEEP_BIND] BED-узел %s не получил объект кровати", node_id)
    return result


# своего спального объекта. Узел внутри envelope даёт сегмент пути с
# clearance < 0 (deep penetration): TransitionTopologySolver не строит
# кандидата, и план движения вечен PLAN_REJECTED
# (TRANSITION_TOPOLOGY_UNRESOLVED). Компилятор графа — владелец
# навигационной геометрии — нормализует координаты; editor JSON не меняется.
_BED_NODE_CLEARANCE = 0.5  # целевой зазор; эталон — рабочий guard_bed (~0.49)
_BED_BODY_RADIUS = 0.35  # BodyCapabilities.radius (contracts.py); порог срабатывания


def _normalize_bed_node_clearance(
    graph: Dict[str, NodeRef],
    spatial_obstacles: List[Dict[str, Any]],
    location_id: str,
) -> None:
    """FIX-D: выталкивает BED-узлы из collision envelope спальных объектов."""
    for obs in spatial_obstacles:
        bed_node = obs.get("bed_node")
        if not bed_node:
            continue
        node = graph.get(f"{location_id}:{bed_node}")
        if node is None:
            continue
        _push_bed_node_out_of_envelope(node, obs, graph, spatial_obstacles)


def _push_bed_node_out_of_envelope(
    node: NodeRef,
    obs: Dict[str, Any],
    graph: Dict[str, NodeRef],
    spatial_obstacles: List[Dict[str, Any]],
) -> None:
    """FIX-D: ближайшая валидная позиция BED-узла вне envelope препятствия."""
    import dataclasses

    from app.services.spatial.geometry_kernel import point_in_expanded_rect

    margin = _BED_NODE_CLEARANCE
    radius = _BED_BODY_RADIUS
    ox, oy = float(obs["x"]), float(obs["y"])
    ow, oh = float(obs["w"]), float(obs["h"])

    def dist_to_rect(px: float, py: float, rect: Dict[str, Any]) -> float:
        rx, ry = float(rect["x"]), float(rect["y"])
        rw, rh = float(rect["w"]), float(rect["h"])
        dx = max(rx - px, 0.0, px - (rx + rw))
        dy = max(ry - py, 0.0, py - (ry + rh))
        return math.hypot(dx, dy)

    # Семантика должна совпадать с solver'ом: point_in_expanded_rect —
    # осевое расширение AABB (включая границу), а не евклидова дистанция.
    if not point_in_expanded_rect((node.x, node.y), ox, oy, ow, oh, radius):
        return

    clamped_x = min(max(node.x, ox), ox + ow)
    clamped_y = min(max(node.y, oy), oy + oh)
    candidates = [
        (clamped_x, oy + oh + margin),
        (clamped_x, oy - margin),
        (ox + ow + margin, clamped_y),
        (ox - margin, clamped_y),
    ]
    candidates.sort(key=lambda pt: (pt[0] - node.x) ** 2 + (pt[1] - node.y) ** 2)

    others = [o for o in spatial_obstacles if o is not obs]
    for cand_x, cand_y in candidates:
        if any(dist_to_rect(cand_x, cand_y, o) < radius for o in others):
            continue
        old_x, old_y = node.x, node.y
        graph[node.node_id] = dataclasses.replace(node, x=cand_x, y=cand_y)
        logger.info(
            "[GRAPH_COMPILER][FIX-D] BED node %s pushed out of envelope of %s: (%.2f,%.2f) -> (%.2f,%.2f)",
            node.node_id,
            obs.get("id", "?"),
            old_x,
            old_y,
            cand_x,
            cand_y,
        )
        return
    logger.warning(
        "[GRAPH_COMPILER][FIX-D] BED node %s: no valid position outside envelope of %s",
        node.node_id,
        obs.get("id", "?"),
    )


def _build_spatial_data(editor_data: Dict[str, Any]) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Извлекает spatial_walls и spatial_obstacles из editor JSON.

    ADR-O-324: Перенесено из SceneStateManager для обеспечения Single Spatial Authority.
    SpatialService теперь владеет геометрией стен и может валидировать сегменты пути.
    """
    spatial_walls: List[Dict[str, Any]] = []
    spatial_obstacles: List[Dict[str, Any]] = []

    if not editor_data:
        return spatial_walls, spatial_obstacles

    # Разрезаем стены проёмами (двери)
    # S143 FIX §1: Дверь разрезает ВСЕ стены, проходящие через её координаты (решает проблему дубликатов стен)
    wall_openings: Dict[str, List[Dict[str, Any]]] = {}

    # 1. Читаем проёмы из objects (двери-переходы между локациями)
    for obj in editor_data.get("objects", []):
        if not obj.get("passability", {}).get("walk", True):
            continue  # Непроходимые объекты не могут быть дверными проёмами
        if obj.get("type") not in ("door", "door_transition"):
            continue

        # S143 FIX §1: Дверь разрезает стену, только если она архитектурно привязана к ней (wall_id).
        # Если привязка есть — ищем ВСЕ стены на координате двери, чтобы разрезать дубликаты.
        # Если привязки нет — стена не разрезается, что приведет к INV-TOPOLOGY-WALL-CROSS.
        # ME-1.5.1: единая форма wall_id (root) — триформ-fallback снят
        explicit_wall_id = obj.get("wall_id")

        # S-01 FIX: Ищем стены по координатам ВСЕГДА, даже если wall_id не указан явно.
        # Это чинит баг, когда дверь без wall_id не разрезала стену, вызывая "crosses solid wall".
        # BUG-SPATIAL-042 FIX: Дверь всегда разрезает стены по координатам, даже без wall_id.
        _door_pos = obj.get("position", {})
        _door_size = obj.get("size", {})
        _dx = _door_pos.get("x", 0)
        _dy = _door_pos.get("y", 0)
        _dw = _door_size.get("w", 1)
        _dh = _door_size.get("h", 1)

        walls_for_door: List[str] = _find_walls_for_door(editor_data, obj)
        if explicit_wall_id and explicit_wall_id not in walls_for_door:
            walls_for_door.append(explicit_wall_id)

        # Принудительно добавляем стены, пересекающие полигон двери
        for _wall in editor_data.get("walls", []):
            _wid = _wall.get("id")
            if _wid and _wid not in walls_for_door:
                if _line_rect_intersect(
                    _wall["x1"], _wall["y1"], _wall["x2"], _wall["y2"], _dx - _dw / 2, _dy - _dh / 2, _dw, _dh
                ):
                    walls_for_door.append(_wid)

        for wid in walls_for_door:
            wall_openings.setdefault(wid, []).append(obj)

    # 2. Читаем проёмы из passages (внутренние двери, созданные инструментом Passage)
    for p in editor_data.get("passages", []):
        wall_id = p.get("wall_id")
        if wall_id:
            wall_openings.setdefault(wall_id, []).append(p)

    for wall in editor_data.get("walls", []):
        wall_id = wall.get("id")
        openings = wall_openings.get(wall_id, [])
        segments = _split_wall_by_openings(wall, openings)
        if wall_id == "wall_7":
            logger.debug(f"[DIAG_SPLIT] wall_7 openings={len(openings)} segments={len(segments)}")
            for seg in segments:
                logger.debug(f"[DIAG_SPLIT_SEG] {seg}")
        spatial_walls.extend(segments)

    # V8-SP-9 FIX: print() заменены на logger.debug() для чистоты stdout в production
    logger.debug(f"[DIAG_RETURN] spatial_walls_count={len(spatial_walls)}")
    for w in spatial_walls:
        if w.get("x1") == 14.0 and w.get("x2") == 14.0 and w.get("y1") == 8.0 and w.get("y2") == 0.5:
            logger.debug(f"[DIAG_RETURN_BROKEN_WALL] {w}")

    # Привязка спальных объектов к BED-узлам: нужна подписи спящего над кроватью.
    _bed_bindings: Dict[str, str] = bind_sleep_objects_to_nodes(editor_data)

    # Препятствия с passability и blocks_los
    for obj in editor_data.get("objects", []):
        # S-01 FIX: Двери (type=door/door_transition) обрабатываются как проёмы в стенах выше.
        # Они не должны быть физическими препятствиями, иначе блокируют путь даже при разрезе стены.
        if obj.get("type") in ("door", "door_transition"):
            continue
        if obj.get("passability", {}).get("walk", True):
            continue
        pos = obj.get("position", {})
        size = obj.get("size", {})
        if pos and size:
            # S-01 FIX: Уменьшаем bounding box препятствий на 0.2м (0.1м с каждой стороны).
            # Это даёт NPC "зазор" для прохождения вплотную к мебели, не задевая её математически.
            _w = max(0.0, size.get("w", 0) - 0.2)
            _h = max(0.0, size.get("h", 0) - 0.2)
            _obstacle: Dict[str, Any] = {
                "x": pos["x"] - _w / 2,
                "y": pos["y"] - _h / 2,
                "w": _w,
                "h": _h,
                # ADR-466: высота объекта для рендера (size.d редактора);
                # отсутствие — легаси, рендер возьмёт фолбэк-таблицу
                "d": size.get("d", 0.5),
                # Шаг 3.2 (ТЗ Ветвь 1): физическая высота препятствия из size.d
                # редактора; отсутствие d — легаси-карта, дефолт 1.0 (совместимость).
                # Читатель — SpatialService.get_local_geometry → Obstacle.height
                # (прыжковое ядро, transition_topology_solver); d и height —
                # один источник (size.d), но разные дефолты: рендер 0.5, физика 1.0.
                "height": max(0.0, float(size.get("d", 1.0))),
                "id": obj.get("id", ""),
                "type": obj.get("type", "decoration"),
                "blocks_los": obj.get("cover", 0) >= 0.8,
                "passability": obj.get("passability", {}),
            }
            # Ключ добавляется только для спальных мест, остальные obstacles не меняются.
            _bed_node = _bed_bindings.get(obj.get("id", ""))
            if _bed_node:
                _obstacle["bed_node"] = _bed_node
            # Шаг 3.2a (ТЗ Ветвь 1): sit_points мебели доезжают до сцены
            # (потребитель — посадка ACT-100/PostureFSM, Шаг 5.1).
            _sit_points = obj.get("sit_points")
            if _sit_points:
                _obstacle["sit_points"] = _sit_points
            spatial_obstacles.append(_obstacle)

    return spatial_walls, spatial_obstacles


def _split_wall_by_openings(wall: Dict[str, Any], openings: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Разрезает сегмент стены на части, исключая проёмы (двери, проходы)."""
    if not openings:
        return [
            {
                "x1": wall["x1"],
                "y1": wall["y1"],
                "x2": wall["x2"],
                "y2": wall["y2"],
            }
        ]

    x1, y1 = wall["x1"], wall["y1"]
    x2, y2 = wall["x2"], wall["y2"]

    dx = x2 - x1
    dy = y2 - y1
    wall_len = (dx * dx + dy * dy) ** 0.5
    if wall_len == 0:
        return [{"x1": x1, "y1": y1, "x2": x2, "y2": y2}]

    # единичный вектор вдоль стены
    ux = dx / wall_len
    uy = dy / wall_len

    # Собираем интервалы проёмов вдоль стены (в метрах от начала стены)
    gaps = []
    for op in openings:
        pos = op.get("position", {})
        size = op.get("size", {})
        px, py = pos.get("x", 0), pos.get("y", 0)
        # Вектор от начала стены до центра объекта
        vx, vy = px - x1, py - y1
        # Расстояние вдоль стены от начала
        dist_along = vx * ux + vy * uy
        # Перпендикулярное расстояние (объект должен быть на стене)
        perp_dist = abs(vx * (-uy) + vy * ux)

        if perp_dist > 0.5:
            continue

        w = size.get("w", 0)
        h = size.get("h", 0)
        # Проекция размера объекта на стену
        # BUG-SPATIAL-043 FIX: Расширяем проём на 0.5м с каждой стороны, чтобы A* не цеплял угол стены.
        half_len = (abs(w * ux) + abs(h * uy)) / 2 + 0.5
        gap_start = max(0, dist_along - half_len)
        gap_end = min(wall_len, dist_along + half_len)
        if gap_end > gap_start:
            gaps.append((gap_start, gap_end))

    if not gaps:
        return [{"x1": x1, "y1": y1, "x2": x2, "y2": y2}]

    # Сортируем проёмы и объединяем перекрывающиеся
    gaps.sort()
    merged = [gaps[0]]
    for start, end in gaps[1:]:
        if start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))

    # Строим сегменты стены между проёмами
    segments = []
    current = 0.0
    for start, end in merged:
        if start > current:
            segments.append(
                {
                    "x1": x1 + ux * current,
                    "y1": y1 + uy * current,
                    "x2": x1 + ux * start,
                    "y2": y1 + uy * start,
                }
            )
        current = end

    if current < wall_len:
        segments.append(
            {
                "x1": x1 + ux * current,
                "y1": y1 + uy * current,
                "x2": x2,
                "y2": y2,
            }
        )

    return segments


def load_editor_json(
    campaign_id: str, location_id: str, search_dirs: Optional[List[Path]] = None
) -> Optional[Dict[str, Any]]:
    """Загружает JSON-файл локации.

    Поиск: search_dirs (если переданы) -> campaign_dir/locations -> campaign_dir.
    Сопоставление: по имени файла (location_id.json) или по полю location_id/id внутри JSON.
    Включает fuzzy match для случаев вроде "tavern" vs "tavern_silver_wolf".
    """
    # 1. Формируем список директорий для поиска
    dirs_to_search: List[Path] = []
    if search_dirs:
        dirs_to_search.extend(search_dirs)

    project_root = Path(__file__).resolve().parents[4]
    campaign_dir = project_root / "frontend" / "map_editor" / "campaigns" / campaign_id
    dirs_to_search.append(campaign_dir / "locations")
    dirs_to_search.append(campaign_dir)

    # 2. Ищем файл
    for d in dirs_to_search:
        if not d.exists():
            continue

        # Пробуем точное совпадение имени файла
        loc_file = d / f"{location_id}.json"
        if loc_file.exists():
            try:
                with open(loc_file, "r", encoding="utf-8-sig") as f:
                    _data = json.load(f)
                    return _data if isinstance(_data, dict) else None  # noqa: ENIGMA001
            except Exception as e:
                logger.error(f"[GRAPH_COMPILER] Failed to parse JSON from {loc_file}: {e}")

        # Пробуем искать по содержимому (поле location_id или id)
        for json_file in d.glob("*.json"):
            if json_file.name == "campaign.json":
                continue
            try:
                with open(json_file, "r", encoding="utf-8-sig") as f:
                    _data = json.load(f)
                    if not isinstance(_data, dict):
                        continue
                    data = _data
                    file_loc_id = data.get("location_id", data.get("id", ""))
                    if file_loc_id == location_id:
                        return data
                    # Fuzzy match для случаев вроде "tavern" vs "tavern_silver_wolf"
                    if file_loc_id and (file_loc_id in location_id or location_id in file_loc_id):
                        return data
            except Exception as e:
                logger.error(f"[GRAPH_COMPILER] Failed to parse JSON from {json_file}: {e}")

    # 3. Fallback: campaign.json (старый формат, где всё в одном файле)
    campaign_file = campaign_dir / "campaign.json"
    if campaign_file.exists():
        try:
            with open(campaign_file, "r", encoding="utf-8-sig") as f:
                _data = json.load(f)
            if not isinstance(_data, dict):
                pass
            else:
                if "locations" in _data:
                    for loc in _data["locations"]:
                        if isinstance(loc, dict) and (
                            loc.get("id") == location_id or loc.get("location_id") == location_id
                        ):
                            return loc
                if _data.get("id") == location_id or _data.get("location_id") == location_id:
                    return _data
        except Exception as e:
            logger.error(f"[GRAPH_COMPILER] Failed to parse JSON from {campaign_file}: {e}")

    logger.warning(f"[GRAPH_COMPILER] No map file found for {campaign_id}/{location_id}")
    return None


def _validate_connectivity(graph: Dict[str, NodeRef], connections: Dict[str, Set[str]], location_id: str) -> None:
    """Проверяет связность графа. Логирует предупреждения об изолированных узлах."""
    if not graph:
        return

    visited: Set[str] = set()
    queue = deque([next(iter(graph))])

    while queue:
        node = queue.popleft()
        if node in visited:
            continue
        visited.add(node)
        for neighbor in connections.get(node, set()):
            if neighbor not in visited:
                queue.append(neighbor)

    if len(visited) != len(graph):
        isolated = set(graph.keys()) - visited
        logger.warning(f"[GRAPH_COMPILER] Изолированные узлы в {location_id}: {isolated}")


def _create_boundary_nodes(
    graph: Dict[str, NodeRef],
    connections: Dict[str, Set[str]],
    alias_map: Dict[str, str],
    boundary_map: Dict[str, Dict[str, Any]],
    location_id: str,
    adjacency: Dict[str, Any],
    origin: Dict[str, float],
    size: Dict[str, float],
) -> None:
    """Создаёт виртуальные boundary nodes для перехода в соседние чанки (ДОЛГ 6.2)."""
    _OPPOSITE_DIRS = {"north": "south", "south": "north", "east": "west", "west": "east"}

    if not graph:
        return

    _w = float(size.get("w", 10.0))
    _h = float(size.get("h", 10.0))

    # R2-FLEE-FIX: boundary nodes coords в ЛОКАЛЬНОЙ системе (без origin offset).
    # Раньше: МИРОВЫЕ coords (origin + offset) → смешение с локальными coords
    # авторских узлов и стен → SpatialValidator удалял валидные рёбра.
    # Теперь: ЛОКАЛЬНЫЕ coords, согласованные с авторскими узлами и стенами.
    _DIR_OFFSETS_LOCAL = {
        "east": (_w - 1.0, _h / 2.0),
        "west": (1.0, _h / 2.0),
        "north": (_w / 2.0, _h - 1.0),
        "south": (_w / 2.0, 1.0),
    }

    # R2-FLEE-ROUTE-FIX: предпочтение авторскому entrance (role=ENTRANCE)
    # текущей локации. entrance — "внешнее пространство" за дверью (door_0).
    # Использование entrance coords связывает boundary node с реальным выходом,
    # а не с direction offset. NPC выходит через door_0, как задумано автором.
    # ИНВАРИАНТ: graph гарантированно содержит только узлы текущей локации
    # (canonical_id = f"{location_id}:{node_id}"). Фильтр по префиксу —
    # защитная проверка на случай будущих изменений контракта graph.
    _entrance_node = None
    _loc_prefix = f"{location_id}:"
    for _n in graph.values():
        _n_id = _lg_la(_n, "node_id", "")
        if not _n_id.startswith(_loc_prefix):
            continue  # узел чужой локации — пропускаем
        if str(_lg_la(_n, "role", "")).endswith("ENTRANCE"):
            _entrance_node = _n
            break  # детерминированно: первый ENTRANCE текущей локации

    for direction, neighbor_loc_id in adjacency.items():
        if not isinstance(neighbor_loc_id, str):
            continue

        _bx, _by = _DIR_OFFSETS_LOCAL.get(direction, (_w / 2.0, _h / 2.0))

        # P4-01A FIX: Ищем ближайший навигационный узел к границе (исключая другие boundary nodes)
        _nearest_node = None
        _min_dist_sq = float("inf")
        for node in graph.values():
            if node.role == NodeRole.BOUNDARY:
                continue
            _dx = node.x - _bx
            _dy = node.y - _by
            _dist_sq = _dx * _dx + _dy * _dy
            if _dist_sq < _min_dist_sq:
                _min_dist_sq = _dist_sq
                _nearest_node = node

        if not _nearest_node:
            logger.warning(f"[GRAPH_COMPILER] No navigation node found to attach boundary {direction} in {location_id}")
            continue

        boundary_id = f"{location_id}:exit_{direction}"
        _existing_node = graph.get(boundary_id)

        # Приоритет coords: authored boundary > entrance текущей локации > direction offset (LOCAL).
        # 1) authored exit_{direction} — автор явно задал coords boundary node.
        # 2) entrance (role=ENTRANCE) — авторская точка выхода из здания (door_0).
        # 3) direction offset в LOCAL coords — fallback для локаций без entrance.
        if _existing_node:
            _final_x = _existing_node.x
            _final_y = _existing_node.y
        elif _entrance_node:
            _final_x = _entrance_node.x
            _final_y = _entrance_node.y
        else:
            _final_x = _bx
            _final_y = _by

        boundary_node = NodeRef(
            node_id=boundary_id,
            x=_final_x,
            y=_final_y,
            role=NodeRole.BOUNDARY,
            tags=["boundary:exit"],
            zone_id=location_id,
        )

        graph[boundary_id] = boundary_node
        alias_map[f"exit_{direction}"] = boundary_id

        # P4-01 FIX: Соединяем boundary node со всеми навигационными узлами в радиусе 3.0 м
        # IPT-CLEANUP: Если узел уже явно прописан в JSON (_existing_node), он уже имеет связи.
        # Автогенерация в этом случае создаёт "призрачные" рёбра сквозь стены.
        if _existing_node is None:
            _CONNECTION_RADIUS = 3.0
            _connected_count = 0
            # R2-FLEE-FIX: авто-связи от final coords (entrance или direction offset),
            # не от сырого direction offset. Иначе связи строятся от точки (19, 7.5),
            # а boundary node находится в (8.16, 13.03) — связи проходят сквозь стены.
            for node in graph.values():
                if node.node_id == boundary_id or node.role == NodeRole.BOUNDARY:
                    continue
                _dx = node.x - _final_x
                _dy = node.y - _final_y
                if (_dx * _dx + _dy * _dy) <= (_CONNECTION_RADIUS**2):
                    connections.setdefault(node.node_id, set()).add(boundary_id)
                    connections.setdefault(boundary_id, set()).add(node.node_id)
                    _connected_count += 1

            if _connected_count == 0:
                # Fallback: если в радиусе 3м никого нет, цепляем хотя бы за ближайший
                connections.setdefault(_nearest_node.node_id, set()).add(boundary_id)
                connections.setdefault(boundary_id, set()).add(_nearest_node.node_id)
                _connected_count = 1
        else:
            _connected_count = 0  # Связи уже добавлены из JSON на предыдущем шаге

        logger.info(f"[GRAPH_COMPILER] boundary={direction} connected_to={_connected_count} nodes")

        _entry_dir = _OPPOSITE_DIRS.get(direction, direction)
        boundary_map[boundary_id] = {
            "neighbor_chunk": neighbor_loc_id,
            "node_id": boundary_id,
            "x": _final_x,  # V8-SP-28 FIX: используем actual boundary node coords
            "y": _final_y,
            "direction": direction,
            "entry_direction": _entry_dir,
            "entry_node_hint": f"{neighbor_loc_id}:exit_{_entry_dir}",
        }


def _infer_connections_from_adjacency(rooms: Dict[str, Dict[str, Any]], tolerance: float = 0.5) -> List[Dict[str, Any]]:
    """Выводит связи между комнатами на основе смежности их bounding box.
    Если две комнаты имеют общую стену (пересечение по оси > tolerance),
    между ними создаётся passage."""
    connections = []
    room_ids = list(rooms.keys())

    for i in range(len(room_ids)):
        for j in range(i + 1, len(room_ids)):
            r1_id = room_ids[i]
            r2_id = room_ids[j]
            r1 = rooms[r1_id]
            r2 = rooms[r2_id]

            x1_min, y1_min = r1.get("x", 0.0), r1.get("y", 0.0)
            x1_max = x1_min + r1.get("width", 0.0)
            y1_max = y1_min + r1.get("height", 0.0)

            x2_min, y2_min = r2.get("x", 0.0), r2.get("y", 0.0)
            x2_max = x2_min + r2.get("width", 0.0)
            y2_max = y2_min + r2.get("height", 0.0)

            x_overlap = min(x1_max, x2_max) - max(x1_min, x2_min)
            y_overlap = min(y1_max, y2_max) - max(y1_min, y2_min)

            if abs(x1_max - x2_min) < tolerance and y_overlap > tolerance:
                connections.append({"from": r1_id, "to": r2_id})
            elif abs(x2_max - x1_min) < tolerance and y_overlap > tolerance:
                connections.append({"from": r1_id, "to": r2_id})
            elif abs(y1_max - y2_min) < tolerance and x_overlap > tolerance:
                connections.append({"from": r1_id, "to": r2_id})
            elif abs(y2_max - y1_min) < tolerance and x_overlap > tolerance:
                connections.append({"from": r1_id, "to": r2_id})

    return connections
