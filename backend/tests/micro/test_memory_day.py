# backend/tests/micro/test_memory_day.py
"""Этап 4.0 (NL-1/MEM-1): memory_day — единственная ось игровых суток памяти.

Приёмка шага 4.0: начало кампании = сутки 0; граница суток по SECONDS_PER_DAY;
переход через несколько суток; прошлое до старта — легальный минус.
"""
from app.services.chronicle.age_math import memory_day

_SECONDS_PER_DAY = 86400


def test_campaign_start_is_day_zero() -> None:
    assert memory_day(0) == 0
    # 07:00 первого дня (DEFAULT_START_SECOND_ABS) — всё ещё сутки 0
    assert memory_day(25200) == 0


def test_day_boundary() -> None:
    assert memory_day(_SECONDS_PER_DAY - 1) == 0
    assert memory_day(_SECONDS_PER_DAY) == 1


def test_multiple_days() -> None:
    assert memory_day(3 * _SECONDS_PER_DAY + 500) == 3
    assert memory_day(30 * _SECONDS_PER_DAY) == 30


def test_past_before_campaign_is_negative_and_legal() -> None:
    assert memory_day(-1) == -1
    assert memory_day(-_SECONDS_PER_DAY) == -1