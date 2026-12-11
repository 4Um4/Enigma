# backend/app/core/clock.py
"""
Протокол Clock для изоляции реального времени (N-02 FIX).
LiveClock — для production (использует time.time / datetime.now).

Вердикт P3.4 (2026-12-12): класс FakeClock удалён — 0 вызовов
set_clock()/FakeClock() в репо; детерминизм replay обеспечивает
time_freezer.frozen_time. Seam set_clock() оставлен (N-02 DI).
"""

import datetime
import time
from typing import Protocol, runtime_checkable


@runtime_checkable
class Clock(Protocol):
    def now(self) -> datetime.datetime: ...
    def timestamp(self) -> float: ...


class LiveClock:
    def now(self) -> datetime.datetime:
        return datetime.datetime.now()

    def timestamp(self) -> float:
        return time.time()


# Глобальный синглтон часов
_current_clock: Clock = LiveClock()


def get_clock() -> Clock:
    return _current_clock


def set_clock(clock: Clock) -> None:
    global _current_clock
    _current_clock = clock
