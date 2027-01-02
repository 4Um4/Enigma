# path: backend/tests/gameplay/test_sit_points_materialization.py
# Назначение: Шаг 3.2a (ТЗ Ветвь 1) — материализация sit_points в сцену.
#     Гейт: graph_compiler._build_spatial_data переносит sit_points объекта
#     в словарь препятствия (путь к потребителю посадки — ACT-100/PostureFSM);
#     отсутствие поля — ключ не появляется (словарь не пухнет).
# Зависимости: app.services.spatial.graph_compiler
# Основные сущности: _build_spatial_data, sit_points
# Запуск: cd backend; python -m pytest tests/gameplay/test_sit_points_materialization.py -q

from app.services.spatial.graph_compiler import _build_spatial_data


def _location(sit_points: object) -> dict:
    obj = {
        "id": "chair_1",
        "type": "chair",
        "position": {"x": 5.0, "y": 5.0},
        "size": {"w": 0.5, "h": 0.5, "d": 0.5},
        "passability": {"walk": False},
    }
    if sit_points is not None:
        obj["sit_points"] = sit_points
    return {"nodes": {"n1": {"id": "n1", "x": 0.0, "y": 0.0}}, "walls": [], "objects": [obj]}


def test_sit_points_reach_scene_obstacle():
    _, obstacles = _build_spatial_data(_location([{"dx": 0.0, "dy": 0.0, "facing": 180.0}]))
    assert len(obstacles) == 1
    assert obstacles[0]["sit_points"] == [{"dx": 0.0, "dy": 0.0, "facing": 180.0}]


def test_no_sit_points_no_key():
    _, obstacles = _build_spatial_data(_location(None))
    assert len(obstacles) == 1
    assert "sit_points" not in obstacles[0]
