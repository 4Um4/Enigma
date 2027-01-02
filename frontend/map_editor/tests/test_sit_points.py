# path: frontend/map_editor/tests/test_sit_points.py
# Назначение: Шаг 3.2a (ТЗ Ветвь 1) — сидячая мебель с sit_points.
#     Гейт: блюпринты-сиденья несут sit_points (смещения + направленность);
#     валидатор: сиденье без sit_points — WARNING, битая точка — WARNING,
#     не-сиденье — не проверяется.
# Зависимости: schema_validator, assets.asset_store
# Основные сущности: _check_seats, SIT_POINTS, validate_location
# Запуск: cd frontend/map_editor; python -m pytest tests/test_sit_points.py -q

import json
from pathlib import Path

from schema_validator import validate_location

_BLUEPRINTS = Path(__file__).resolve().parents[1] / "assets" / "catalogs" / "base" / "blueprints"


def test_seat_blueprints_carry_sit_points():
    """Блюпринты-сиденья объявляют sit_points (dx/dy/facing); components пусты
    (инвариант «no unproven projection», test_me21_populate)."""
    for name in ("chair", "stool", "bed"):
        data = json.loads((_BLUEPRINTS / f"{name}.json").read_text(encoding="utf-8"))
        assert data.get("function", {}).get("components") == [], f"{name}: components не пусты"
        points = data.get("sit_points")
        assert isinstance(points, list) and points, f"{name}: нет sit_points"
        for point in points:
            assert {"dx", "dy", "facing"} <= set(point), f"{name}: точка без dx/dy/facing"


def _location_with_seat(sit_points: object) -> dict:
    if sit_points is None:
        return _full_location(_seat())
    return _full_location(_seat(sit_points=sit_points))


def _full_location(*objects: dict) -> dict:
    """Минимальная валидная локация (все required-ключи верхнего уровня)."""
    return {
        "label": "Т",
        "location_id": "t",
        "origin": {"x": 0.0, "y": 0.0},
        "size": {"w": 10.0, "h": 10.0},
        "rooms": [],
        "walls": [],
        "nodes": {"n1": {"id": "n1", "x": 1.0, "y": 1.0}},
        "objects": list(objects),
        "npcs": [],
        "labels": [],
        "global_coords": True,
    }


def _seat(**extra: object) -> dict:
    base = {
        "id": "chair_1",
        "type": "chair",
        "name": "Стул",
        "position": {"x": 5.0, "y": 5.0},
        "size": {"w": 0.5, "h": 0.5},
        "cover": 0.3,
        "passability": {"walk": False},
    }
    base.update(extra)
    return base


def test_seat_without_points_warns():
    errors, warnings = validate_location(_location_with_seat(None), "t")
    assert not errors
    assert any("chair_1" in w and "sit_points" in w for w in warnings)


def test_seat_with_points_clean():
    errors, warnings = validate_location(
        _location_with_seat([{"dx": 0.0, "dy": 0.0, "facing": 180.0}]), "t"
    )
    assert not errors
    assert not warnings


def test_malformed_point_warns():
    errors, warnings = validate_location(_location_with_seat([{"dx": 0.0}]), "t")
    assert not errors
    assert any("sit_points[0]" in w for w in warnings)


def test_non_seat_not_checked():
    table = {
        "id": "table_1",
        "type": "table",
        "name": "Стол",
        "position": {"x": 0, "y": 0},
        "size": {"w": 1, "h": 1},
        "cover": 0.5,
        "passability": {"walk": False},
    }
    errors, warnings = validate_location(_full_location(table), "t")
    assert not errors
    assert not any("table_1" in w for w in warnings)
