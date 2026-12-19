"""
Единственная конверсия возраста хроники (ADR-O-420).

Файл: backend/app/services/chronicle/age_math.py
Назначение: age ⇄ total_seconds ⇄ day<0 для хроники и seed. Один модуль —
            одна семантика года. Никакого второго множителя в проекте.
Зависимости: app.core.constants (SECONDS_PER_YEAR, SECONDS_PER_DAY)
Основные сущности: SENTINEL_DAY, birth_epoch_from_age, age_at,
                   historical_event_seconds, day_offset

ВЕРДИКТ МАСТЕРА (S331):
- точный отрицательный day — нормальная историческая координата;
- -1000 — исключительно legacy-sentinel «точная дата неизвестна»;
- любое вычисление времени знания из исторического (и наоборот) запрещено —
  это оси разных доменов (запрет 4 ADR-O-420).
"""

from __future__ import annotations

from typing import cast

from app.core.constants import SECONDS_PER_DAY, SECONDS_PER_YEAR

# Legacy-sentinel «без точной даты». Совместим с прецедентом
# npc_loader._convert_origin_events (day=-1000, decay 0.001).
SENTINEL_DAY: int = -1000


def birth_epoch_from_age(age_at_game_start: int, campaign_start_total_seconds: int) -> int:
    """Абсолютный момент рождения на оси Calendar.total_seconds."""
    if age_at_game_start < 0:
        raise ValueError(f"age_at_game_start не может быть отрицательным: {age_at_game_start}")
    return cast('int', campaign_start_total_seconds - age_at_game_start * SECONDS_PER_YEAR)


def age_at(total_seconds: int, birth_epoch: int) -> int:
    """Возраст (полных лет) в момент total_seconds. До рождения — ошибка данных."""
    if total_seconds < birth_epoch:
        raise ValueError("total_seconds раньше birth_epoch: событие до рождения")
    return cast('int', (total_seconds - birth_epoch) // SECONDS_PER_YEAR)


def historical_event_seconds(age_years: int, birth_epoch: int) -> int:
    """Абсолютный момент события «в N лет» (N ≥ 0; может быть < 0 на оси эпохи)."""
    if age_years < 0:
        raise ValueError(f"age_years не может быть отрицательным: {age_years}")
    return cast('int', birth_epoch + age_years * SECONDS_PER_YEAR)


def day_offset(event_total_seconds: int, reference_total_seconds: int) -> int:
    """
    Смещение события от опорной точки в днях (floor: полные сутки).
    Отрицательный результат — прошлое до старта кампании (легальная координата
    EventMemory.day < 0, прецедент origin_events).
    """
    return cast('int', (event_total_seconds - reference_total_seconds) // SECONDS_PER_DAY)

def memory_day(game_time_seconds: int) -> int:
    """
    Этап 4.0 (NL-1/MEM-1): единственная ось игровых суток для памяти.
    Ось та же, что у хроник (day_offset, reference=0): сутки кампании 0,
    прошлое до старта — легальные отрицательные значения.
    Ограничение этапа 4.0 VERIFIED: game_time_seconds стартует с 0
    (world_state.json); DEFAULT_START_SECOND_ABS — только fallback parse_hhmm,
    на ось не влияет. TemporalContext.game_day / TICKS_PER_DAY памяти не
    касаются (два масштаба суток — дефект 4.0).
    """
    return day_offset(game_time_seconds, 0)
