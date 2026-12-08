# test_sleep_bed_binding.py — ТЗ «Тесты причинности»: привязка спальных мест (FIX-D).
# Канонический путь: load_editor_json -> compile_graph (с FIX-D-нормализацией
# BED-узлов из envelope объектов) -> SpatialService.get_node -> NodeRole.BED.
# Привязка obj->node в editor JSON ГЕОМЕТРИЧЕСКАЯ (объекты не содержат ссылки
# на узел — только position/size; pairing вычисляет graph_compiler, см. FIX-D
# "pushed out of envelope of obj_N"), поэтому привязка проверяется по
# ближайшему BED-узлу: obj_36->kitchen_bed_1, obj_37->kitchen_bed_2,
# city_gate obj_56-64->tent_1-9, obj_69->guard_bed.
import sys
from pathlib import Path

import pytest

_project_root = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(_project_root / "backend"))

from app.models.spatial_contracts import NodeRole, SpatialOverlay
from app.services.spatial.graph_compiler import compile_graph, load_editor_json
from app.services.spatial.spatial_service import SpatialService

_SEARCH_DIRS = [
    _project_root / "frontend" / "map_editor" / "campaigns" / "Open_road" / "locations",
    _project_root / "backend" / "data" / "campaigns" / "Open_road" / "locations",
]

_BED_NODES = {
    "tavern_silver_wolf": ["kitchen_bed_1", "kitchen_bed_2"],
    "city_gate": [f"tent_{i}" for i in range(1, 10)] + ["guard_bed"],
}

_OBJ_BINDING = {
    "tavern_silver_wolf": {"obj_36": "kitchen_bed_1", "obj_37": "kitchen_bed_2"},
    "city_gate": {**{f"obj_{55 + i}": f"tent_{i}" for i in range(1, 10)}, "obj_69": "guard_bed"},
}

_CACHE = {}


def _svc_for(location_id):
    if location_id not in _CACHE:
        editor = load_editor_json("Open_road", location_id, search_dirs=_SEARCH_DIRS)
        graph, conns, alias_map, *_rest = compile_graph(editor, location_id)
        _CACHE[location_id] = SpatialService(graph, conns, alias_map, SpatialOverlay())
    return _CACHE[location_id]


def _find_by_id(obj, target):
    if isinstance(obj, dict):
        if obj.get("id") == target:
            return obj
        for v in obj.values():
            r = _find_by_id(v, target)
            if r is not None:
                return r
    elif isinstance(obj, list):
        for v in obj:
            r = _find_by_id(v, target)
            if r is not None:
                return r
    return None


def _node_pos(node):
    x = getattr(node, "x", None)
    y = getattr(node, "y", None)
    if x is None or y is None:
        p = getattr(node, "position", None)
        if isinstance(p, dict):
            x, y = p.get("x"), p.get("y")
        elif p is not None:
            x, y = getattr(p, "x", None), getattr(p, "y", None)
    return (float(x), float(y))


@pytest.mark.parametrize(
    "location_id,node_id",
    [(loc, n) for loc, nodes in _BED_NODES.items() for n in nodes],
    ids=lambda v: str(v),
)
def test_bed_node_has_bed_role(location_id, node_id):
    svc = _svc_for(location_id)
    node = svc.get_node(f"{location_id}:{node_id}") or svc.get_node(node_id)
    assert node is not None, f"{location_id}:{node_id} отсутствует в скомпилированном графе"
    assert node.role == NodeRole.BED, f"{location_id}:{node_id}: role={node.role}"


@pytest.mark.parametrize(
    "location_id,obj_id,node_id",
    [(loc, o, n) for loc, m in _OBJ_BINDING.items() for o, n in m.items()],
    ids=lambda v: str(v),
)
def test_bed_object_binds_nearest_bed_node(location_id, obj_id, node_id):
    editor = load_editor_json("Open_road", location_id, search_dirs=_SEARCH_DIRS)
    obj = _find_by_id(editor, obj_id)
    assert obj is not None, f"{location_id}: объект {obj_id} не найден в editor JSON"
    pos = obj["position"]
    ox, oy = float(pos["x"]), float(pos["y"])
    svc = _svc_for(location_id)
    dists = []
    for n in _BED_NODES[location_id]:
        node = svc.get_node(f"{location_id}:{n}") or svc.get_node(n)
        assert node is not None, f"{location_id}:{n} отсутствует в графе"
        nx, ny = _node_pos(node)
        dists.append((n, (nx - ox) ** 2 + (ny - oy) ** 2))
    dists.sort(key=lambda t: t[1])
    nearest, best_d2 = dists[0]
    assert nearest == node_id, (
        f"{obj_id}: ближайший BED-узел = {nearest} (d={best_d2 ** 0.5:.2f}), "
        f"ожидается {node_id}; dists={[(n, round(d ** 0.5, 2)) for n, d in dists]}"
    )
    assert best_d2 <= 4.0 ** 2, f"{obj_id} -> {node_id}: слишком далеко ({best_d2 ** 0.5:.2f})"
