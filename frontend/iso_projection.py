"""
path: frontend/iso_projection.py
Назначение: Единая изометрическая проекция мира (ADR-466) — SSOT для игры
    (scene_renderer) и редактора карт (map_editor). Принцип «одного взгляда»:
    редактор предпросматривает то, что игра нарисует, — расхождений нет.
Зависимости: math (только)
Основные сущности: ISO_AXONOMETRIC_X, ISO_AXONOMETRIC_Y, world_to_screen,
    screen_to_world, world_polygon, iso_box_corners

Канон:
- ADR-466: единая чистая проекция (x,y,z) → экран; данные остаются
  (x,y)-топологией — SSOT координат не меняется, проекция — чтение.
- §10 (визуальная доктрина): рендер — проекция исполнения, не второй
  источник фактов; SurfaceVisual может приукрашивать, геометрия — нет.
- Чертёжный масштаб (вердикт Мастера 2026-12-28): комната задаёт метры,
  всё внутри — реальные размеры одной шкалы; фиксированных пикселей нет.

Проекция — классическая изометрия (ось Y экрана «на юго-восток вниз»):
    sx = (wx - wy) * cos30 * S
    sy = (wx + wy) * sin30 * S - wz * S
Высота z уходит строго вверх по экрану, пол — ромбы.
"""

import math
from typing import List, Tuple

# Классическая изометрия: cos(30°); наклон осей пола калиброван вердиктом
# Мастера (плейтест 2027-01-02: «камеру чуть более сверху»): 0.5 → 0.44.
ISO_AXONOMETRIC_X = math.cos(math.radians(30.0))  # ≈ 0.866 — сжатие по горизонтали
ISO_AXONOMETRIC_Y = 0.44  # наклон осей пола (высота взгляда камеры)

# Направление экранной высоты: мир Z растёт вверх (экранный Y — вниз)
Z_SCREEN_SIGN = -1.0


def world_to_screen(
    wx: float,
    wy: float,
    wz: float,
    cam_x: float,
    cam_y: float,
    scale: float,
    zoom: float = 1.0,
) -> Tuple[int, int]:
    """Мировые метры (wx, wy, wz) → экранные пиксели.

    cam_x/cam_y — экранный оффсет камеры (пиксели), как в текущей камере
    игры и редактора. z растёт вверх (экранный y уменьшается).
    """
    eff = scale * zoom
    sx = (wx - wy) * ISO_AXONOMETRIC_X * eff + cam_x
    sy = (wx + wy) * ISO_AXONOMETRIC_Y * eff + Z_SCREEN_SIGN * wz * eff + cam_y
    return int(sx), int(sy)


def screen_to_world(
    sx: float,
    sy: float,
    cam_x: float,
    cam_y: float,
    scale: float,
    zoom: float = 1.0,
    wz: float = 0.0,
) -> Tuple[float, float]:
    """Экранные пиксели → мировые метры на высоте wz (по умолчанию пол).

    Обратная проекция — единственный источник правды для кликов и курсора
    редактора. Для точек не на полу нужно передать их wz.
    """
    eff = scale * zoom
    # снимаем камеру и z-компоненту
    dx = sx - cam_x
    dy = sy - cam_y - Z_SCREEN_SIGN * wz * eff
    # обратное к ((wx-wy)*k1, (wx+wy)*k2):
    wx = 0.5 * (dx / (ISO_AXONOMETRIC_X * eff) + dy / (ISO_AXONOMETRIC_Y * eff))
    wy = 0.5 * (dy / (ISO_AXONOMETRIC_Y * eff) - dx / (ISO_AXONOMETRIC_X * eff))
    return wx, wy


def world_offset_to_screen(mx: float, my: float, scale: float, zoom: float = 1.0) -> Tuple[int, int]:
    """Смещение в мировых метрах → экранные пиксели (дельта, без камеры).

    Для рисования повёрнутых частей тела: вектор направления персонажа
    и перпендикуляр к нему проецируются той же проекцией, что и пол,
    — поворот тела читается на экране честно (плечи сужаются в профиль).
    """
    eff = scale * zoom
    return (int((mx - my) * ISO_AXONOMETRIC_X * eff), int((mx + my) * ISO_AXONOMETRIC_Y * eff))


def screen_dir_to_world(ex: float, ey: float) -> tuple[float, float]:
    """Направление НА ЭКРАНЕ (жажание клавиш) → направление В МИРЕ.

    Инверсия плоскости пола проекции: ex = (wx-wy)*KX, ey = (wx+wy)*KY.
    Клавиша «влево» двигает персонажа влево НА ЭКРАНЕ (вердикт Мастера,
    плейтест 2027-01-02), физика и коллизии остаются в мировых осях.
    """
    wx = 0.5 * (ex / ISO_AXONOMETRIC_X + ey / ISO_AXONOMETRIC_Y)
    wy = 0.5 * (ey / ISO_AXONOMETRIC_Y - ex / ISO_AXONOMETRIC_X)
    return wx, wy


def world_polygon(
    points: List[Tuple[float, float, float]],
    cam_x: float,
    cam_y: float,
    scale: float,
    zoom: float = 1.0,
) -> List[Tuple[int, int]]:
    """Список мировых точек (x, y, z) → экранный полигон (для пола, стен, объёмов)."""
    return [world_to_screen(x, y, z, cam_x, cam_y, scale, zoom) for x, y, z in points]


def iso_box_faces(
    ox: float,
    oy: float,
    oz: float,
    w: float,
    h: float,
    d: float,
    cam_x: float,
    cam_y: float,
    scale: float,
    zoom: float = 1.0,
) -> dict:
    """Грани параллелепипеда (мебель/объект) в изометрии.

    (ox, oy) — левый верхний угол основания (как в данных карт),
    w×h — основание, d — высота (Шаг 3.2: size.d → высота объекта).
    Возвращает dict граней: top (ромб основания на высоте), left, right —
    видимые при классическом ракурсе «сверху-спереди».
    Отрисовка в порядке top → left → right (заливка) даёт псевдообъём.
    """
    x0, y0, z0 = ox, oy, oz
    x1, y1, z1 = ox + w, oy + h, oz + d
    # нижние углы
    b10 = (x1, y0, z0)
    b11 = (x1, y1, z0)
    b01 = (x0, y1, z0)
    # верхние углы
    t00 = (x0, y0, z1)
    t10 = (x1, y0, z1)
    t11 = (x1, y1, z1)
    t01 = (x0, y1, z1)

    def _face(corners):
        return world_polygon(corners, cam_x, cam_y, scale, zoom)

    return {
        "top": _face([t00, t10, t11, t01]),
        "left": _face([t01, t11, b11, b01]),  # грань «к зрителю» по −Y… на экране — юго-западная
        "right": _face([t11, t10, b10, b11]),  # юго-восточная
    }
