# path: /frontend/map_editor/tests/test_iso_projection.py
# Назначение: ADR-466 — единая изометрическая проекция (SSOT игры и редактора).
#     Гейты: round-trip world→screen→world (пол и высота), высота уходит
#     строго вверх, детерминизм, грани бокса согласованы с основанием.
# Зависимости: pytest, iso_projection
# Запуск: cd frontend; python -m pytest map_editor/tests/test_iso_projection.py -q

import math

from iso_projection import (
    ISO_AXONOMETRIC_X,
    ISO_AXONOMETRIC_Y,
    iso_box_faces,
    screen_to_world,
    world_polygon,
    world_to_screen,
)

_SCALE = 40.0
_CAM = (500, 300)


def test_floor_round_trip():
    """Точка пола: world → screen → world тождественна (допуск округления пикселя)."""
    for wx, wy in [(0.0, 0.0), (3.5, 7.25), (12.0, 1.0), (-2.0, 5.0)]:
        sx, sy = world_to_screen(wx, wy, 0.0, *_CAM, _SCALE, 1.0)
        rx, ry = screen_to_world(sx, sy, *_CAM, _SCALE, zoom=1.0, wz=0.0)
        _tol = (1 / ISO_AXONOMETRIC_X + 1 / ISO_AXONOMETRIC_Y) / _SCALE + 1e-6  # пиксель int()
        assert abs(rx - wx) < _tol and abs(ry - wy) < _tol, (wx, wy, rx, ry)


def test_height_goes_strictly_up():
    """Высота z не трогает экранную x и уменьшает y (вверх экрана)."""
    x0, y0 = world_to_screen(2.0, 3.0, 0.0, *_CAM, _SCALE)
    x1, y1 = world_to_screen(2.0, 3.0, 1.5, *_CAM, _SCALE)
    assert x1 == x0
    assert y1 < y0
    assert math.isclose(y0 - y1, 1.5 * _SCALE, abs_tol=1.5)


def test_screen_to_world_on_elevated_plane():
    """Клик по объекту на высоте: с передачей wz обратная проекция точна."""
    sx, sy = world_to_screen(4.0, 2.0, 0.9, *_CAM, _SCALE)
    wx, wy = screen_to_world(sx, sy, *_CAM, _SCALE, zoom=1.0, wz=0.9)
    # int()-округление даёт до 1px на ось: допуск = (1/KX + 1/KY)/eff
    _tol = (1 / ISO_AXONOMETRIC_X + 1 / ISO_AXONOMETRIC_Y) / _SCALE + 1e-6
    assert abs(wx - 4.0) < _tol and abs(wy - 2.0) < _tol, (wx, wy)


def test_axonometric_ratios():
    """Наклон осей: движение по мировой X идёт вправо-вниз, по Y — влево-вниз."""
    ex, ey = world_to_screen(1.0, 0.0, 0.0, 0, 0, 40.0, 1.0)
    assert ex > 0 and ey > 0
    nx, ny = world_to_screen(0.0, 1.0, 0.0, 0, 0, 40.0, 1.0)
    assert nx < 0 and ny > 0
    assert math.isclose(abs(ex) / ey, ISO_AXONOMETRIC_X / ISO_AXONOMETRIC_Y, rel_tol=0.05)


def test_determinism():
    a = world_to_screen(1.234, 5.678, 0.42, *_CAM, _SCALE)
    b = world_to_screen(1.234, 5.678, 0.42, *_CAM, _SCALE)
    assert a == b


def test_polygon_and_box_faces_consistent():
    """Полигон и грани бокса строятся из тех же преобразований."""
    pts = [(0.0, 0.0, 0.0), (2.0, 0.0, 0.0), (2.0, 2.0, 0.0)]
    poly = world_polygon(pts, *_CAM, _SCALE, 1.0)
    assert len(poly) == 3
    faces = iso_box_faces(0.0, 0.0, 0.0, 2.0, 2.0, 1.0, *_CAM, _SCALE, 1.0)
    # верхняя грань — ромб из 4 точек, все её вершины выше основания при d>0
    assert len(faces["top"]) == 4
    assert len(faces["left"]) == 4 and len(faces["right"]) == 4
    base = world_to_screen(0.0, 0.0, 0.0, *_CAM, _SCALE, 1.0)
    top = world_to_screen(0.0, 0.0, 1.0, *_CAM, _SCALE, 1.0)
    assert top[1] < base[1]


def test_editor_game_share_one_projection():
    """WC3-принцип: масштаб редактора (SCALE=20, zoom) и игры (SCALE=40)
    дают одинаковый экран при согласованных параметрах — модуль один."""
    a = world_to_screen(5.0, 5.0, 1.0, 100, 100, 20.0, 2.0)
    b = world_to_screen(5.0, 5.0, 1.0, 100, 100, 40.0, 1.0)
    assert a == b
