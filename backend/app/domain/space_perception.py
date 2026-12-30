# -*- coding: utf-8 -*-
# path: backend/app/domain/space_perception.py
# Назначение: Вычислимая перцепция по человеческим нормам — область слышимости и
#             видимости людей, ограниченная метражом помещения (вердикт Мастера
#             2026-12-30: «радиус — согласно человеческим нормам. Вычисли метраж
#             комнаты, по ней определи размер области видимости и слышимости людей»).
# Зависимости: math, typing
# Основные сущности: HEARING_WHISPER_M, HEARING_SPEECH_M, HEARING_SHOUT_M,
#             SIGHT_CLEAR_M, SIGHT_NOTICE_M, room_diagonal_m, bounded_by_room,
#             location_sight_cap_m, location_hearing_cap_m

import math
from typing import Dict, Final, List, Optional, Sequence, Tuple

# ─────────────────────────────────────────────────────────────────────────────
# Человеческие нормы восприятия (метры).
#
# Слух (акусутика понимаемой речи в помещении, практика):
#   шёпот — 1.5 м (соседний шёпот различим вплотную);
#   разговорная речь — 6.0 м (понимается без напряжения в тихой комнате);
#   крик/грохот боя — 15.0 м (громкий звук в помещении, до стен зала).
# Зрение:
#   чёткая видимость (лица, детали) — 12.0 м;
#   замечание движения — 20.0 м (потолок помещения; в открытых полях больше —
#   сюда не относится, это модель интерьера).
#
# Таблица громкостей ADR-148 (ACTION_PERCEPTION_RADIUS) согласована с этими
# нормами по порядку: stealth 2 ≈ шёпот, dialogue 6 ≈ разговор, attack 15 ≈ крик.
# Сверх этих норм радиус не растёт — растёт только ГРОМКОСТЬ источника, а стены
# помещения ограничивают область раньше громкости (bounded_by_room).
#
# Метраж опорной локации (таверна «Серебряный волк», вычислено 2026-12-30 из
# frontend/map_editor/campaigns/Open_road/locations/tavern.json):
#   room_0 (зал): 13.5 × 12.5 = 168.75 м², диагональ ≈ 18.4 м;
#   room_1 (подсобка): 5.5 × 7.5 = 41.25 м², диагональ ≈ 9.3 м.
#   Итого 210 м². Слышимость крика (15 м) в подсобке ограничена 9.3 м (стены),
#   в зале — 15 м (норма ниже диагонали зала).
# ─────────────────────────────────────────────────────────────────────────────

HEARING_WHISPER_M: Final[float] = 1.5
HEARING_SPEECH_M: Final[float] = 6.0
HEARING_SHOUT_M: Final[float] = 15.0
SIGHT_CLEAR_M: Final[float] = 12.0
SIGHT_NOTICE_M: Final[float] = 20.0

# В крошечном помещении (каморка) перцепция не может упасть ниже этого —
# вплотную люди слышат/видят друг друга всегда (не моделируем глухоту).
_MIN_PERCEPTION_M: Final[float] = 2.0


def room_diagonal_m(polygon: Sequence[Tuple[float, float]]) -> float:
    """Диагональ прямоугольной комнаты из полигона (max расстояние между вершинами).

    Комнаты editor JSON — прямоугольники (x,y,w,h → 4 вершины), поэтому
    максимальное попарное расстояние вершин = диагональ. Для произвольного
    полигона это приближение сверху (охватывающая диагональ) — для CAP
    перцепции консервативно верно: стеныpolygon режут дальше LOS.
    """
    pts = list(polygon)
    if len(pts) < 2:
        return 0.0
    diag = 0.0
    for i in range(len(pts)):
        x1, y1 = pts[i]
        for j in range(i + 1, len(pts)):
            x2, y2 = pts[j]
            _d = math.hypot(x2 - x1, y2 - y1)
            if _d > diag:
                diag = _d
    return float(diag)


def bounded_by_room(norm_m: float, room_diag_m: float) -> float:
    """CAP нормы перцепции метражом помещения: стены раньше громкости/зрения.

    В маленькой комнате крик слышен всюду в комнате — но не «сквозь стены»:
    область = диагональ комнаты. В большом зале норма меньше диагонали —
    работает норма. Ниже _MIN_PERCEPTION_M не опускается (вплотную всегда).
    """
    if room_diag_m <= 0.0:
        return float(norm_m)  # геометрии нет — честная деградация к норме
    return float(min(max(norm_m, _MIN_PERCEPTION_M), max(room_diag_m, _MIN_PERCEPTION_M)))


def location_sight_cap_m(rooms_geometry: Optional[Dict[str, List[Tuple[float, float]]]]) -> float:
    """CAP видимости локации: диагональ самой большой комнаты (стены режут).

    rooms_geometry — карта room_id → полигон (SpatialService.rooms_geometry).
    None/пусто → дефолт SIGHT_NOTICE_M (геометрии нет — норма без CAP).
    """
    if not rooms_geometry:
        return float(SIGHT_NOTICE_M)
    diag = max((room_diagonal_m(poly) for poly in rooms_geometry.values()), default=0.0)
    return bounded_by_room(SIGHT_NOTICE_M, diag)


def location_hearing_cap_m(rooms_geometry: Optional[Dict[str, List[Tuple[float, float]]]], loudness_m: float) -> float:
    """CAP слышимости локации для громкости loudness_m (норма источника).

    loudness_m — радиус громкости источника (норма/ADR-148 таблица);
    возвращается область слышимости ВНУТРИ локации: min(норма, диагональ
    самой большой комнаты). Пересечение комнат/двери решает LOS-контур
    (звук в соседнюю комнату идёт через проём — не через стену).
    """
    if not rooms_geometry:
        return float(loudness_m)
    diag = max((room_diagonal_m(poly) for poly in rooms_geometry.values()), default=0.0)
    return bounded_by_room(loudness_m, diag)
