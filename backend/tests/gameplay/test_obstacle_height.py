# path: backend/tests/gameplay/test_obstacle_height.py
# Назначение: Шаг 3.2 (ТЗ Ветвь 1) — высота препятствия из карты (size.d)
#     доходит до физики. Гейт: `graph_compiler._build_spatial_data` передаёт
#     size.d → ключ `height` словаря препятствия → `SpatialService.get_local_geometry`
#     строит `Obstacle.height`; карта без size.d компилируется с дефолтом 1.0
#     (обратная совместимость, легаси-сохранения не ломаются).
# Зависимости: app.services.spatial.graph_compiler, app.services.spatial.spatial_service
# Основные сущности: _build_spatial_data, Obstacle.height, get_local_geometry
# Запуск: cd backend; python -m pytest tests/gameplay/test_obstacle_height.py -q

from app.services.spatial.graph_compiler import _build_spatial_data
from app.services.spatial.spatial_service import SpatialService
from app.services.spatial.spatial_overlay import build_overlay_from_scene


def _location_with_object(size: dict) -> dict:
    """Минимальная редактор-карта с одним непроходимым препятствием."""
    return {
        "walls": [],
        "nodes": {"n1": {"id": "n1", "x": 0.0, "y": 0.0}},
        "objects": [
            {
                "id": "crate_1",
                "type": "decoration",
                "position": {"x": 5.0, "y": 5.0},
                "size": {"w": 1.0, "h": 1.0, **size},
                "passability": {"walk": False},
            }
        ],
    }


def test_size_d_reaches_spatial_obstacle_dict():
    """size.d из карты попадает в словарь препятствия как height."""
    _, obstacles = _build_spatial_data(_location_with_object({"d": 2.5}))
    assert len(obstacles) == 1
    assert obstacles[0]["height"] == 2.5
    # рендерный ключ d не затронут (дефолт ADR-466 не смешивается с физикой)
    assert obstacles[0]["d"] == 2.5


def test_missing_d_defaults_height_to_one():
    """Карта без size.d (легаси) — height=1.0, препятствие не исчезает."""
    _, obstacles = _build_spatial_data(_location_with_object({}))
    assert len(obstacles) == 1
    assert obstacles[0]["height"] == 1.0


def test_height_flows_into_traversal_obstacle():
    """Потребитель физики (Obstacle.height) видит высоту из карты, не дефолт."""
    _, obstacles = _build_spatial_data(_location_with_object({"d": 3.0}))
    service = SpatialService(
        graph={},
        connections={},
        alias_map={},
        overlay=build_overlay_from_scene({}),
        spatial_walls=[],
        spatial_obstacles=obstacles,
    )
    geometry = service.get_local_geometry(center_xy=(5.0, 5.0), perception_radius=15.0)
    assert len(geometry.obstacles) == 1
    assert geometry.obstacles[0].height == 3.0
