"""path: backend/tests/micro/test_spatial_overlay_target_reservation.py
Назначение: Б-6/O-3 — цель MOVING-транзита резервируется в overlay; два NPC не получают одну цель-узел.
Зависимости: app.services.spatial.spatial_overlay, app.services.spatial.spatial_service, graph_compiler, pytest.
Основные сущности: build_overlay_from_scene, SpatialOverlay, SpatialService.resolve_node.
"""

import sys
from pathlib import Path

_project_root = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_project_root / "backend"))

from app.services.spatial.spatial_overlay import build_overlay_from_scene


def _scene_with_moving(target="kitchen", mover="npc_a", standing=None, status="MOVING"):
    scene = {
        "location_id": "tavern_silver_wolf",
        "npc_positions": {},
        "active_traversals": {
            mover: {"status": status, "target_node": target, "source_node": "bar"}
        },
    }
    if standing:
        scene["npc_positions"][standing[0]] = {"position": standing[1], "visible": True}
    return scene


def test_moving_target_is_reserved() -> None:
    overlay = build_overlay_from_scene(_scene_with_moving())
    assert overlay.reserved_nodes.get("kitchen") == "npc_a"


def test_standing_beats_moving_on_same_node() -> None:
    scene = _scene_with_moving(standing=("npc_b", "kitchen"))
    overlay = build_overlay_from_scene(scene)
    assert overlay.reserved_nodes.get("kitchen") == "npc_b"


def test_arrival_releases_target() -> None:
    overlay = build_overlay_from_scene(_scene_with_moving(status="COMPLETED"))
    assert "kitchen" not in overlay.reserved_nodes


def test_no_traversals_no_reservation() -> None:
    overlay = build_overlay_from_scene({"npc_positions": {}, "active_traversals": {}})
    assert overlay.reserved_nodes == {}


def test_resolve_node_skips_moving_target() -> None:
    # Интеграция на реальной карте: зарезервированная цель не возвращается
    # резолвером роли другому NPC.
    from app.models.spatial_contracts import NodeRole
    from app.services.spatial.graph_compiler import compile_graph, load_editor_json
    from app.services.spatial.spatial_service import SpatialService

    search_dirs = [
        _project_root / "frontend" / "map_editor" / "campaigns" / "Open_road" / "locations",
        _project_root / "backend" / "data" / "campaigns" / "Open_road" / "locations",
    ]
    editor = load_editor_json("Open_road", "tavern_silver_wolf", search_dirs=search_dirs)
    graph, conns, alias_map, *_rest = compile_graph(editor, "tavern_silver_wolf")
    some_node = next(iter(graph.values()))
    target, role, zone = some_node.node_id, some_node.role, some_node.zone_id
    same_role = [n for n in graph.values() if n.role == role and n.zone_id == zone]
    overlay = build_overlay_from_scene(_scene_with_moving(target=target))
    svc = SpatialService(graph, conns, alias_map, overlay)
    ref = svc.resolve_node(role=role, origin_zone=zone, requesting_npc_id="npc_b")
    if len(same_role) > 1:
        assert ref is not None and ref.node_id != target
    else:
        assert ref is None
