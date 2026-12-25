from __future__ import annotations

# backend/tests/micro/test_time_scale_advance.py
"""
path: backend/tests/micro/test_time_scale_advance.py
Назначение: приёмка 4.0б TIME-SCALE (замена живой проверки 2x/6x/12x,
решение Мастера): ускорение мира на разные значения В СЕРЕДИНЕ геймплея.
Контракт (tick_orchestrator._advance_idle_time, ADR-002/ADR-O-344,
BUG-P0-01): за тик мир проходит GAME_TICK_INTERVAL_SECONDS * time_scale
игр.сек; гвард не-int/вне 1..50 -> 1; единственный источник времени —
scene_state["game_time_seconds"], номер тика на скорость не влияет;
INV-TIME-FREEZE соблюдается при смене масштаба. Без LLM.
Основные сущности: _orch/_ctx, test_...
"""

from types import SimpleNamespace

import pytest

from app.core.constants import GAME_TICK_INTERVAL_SECONDS
from app.services.tick_orchestrator import TickOrchestrator


def _orch() -> TickOrchestrator:
    # __init__ строит подсистемы оркестратора — методу времени они не нужны.
    return TickOrchestrator.__new__(TickOrchestrator)


def _ctx(tick_number: int, shared=None) -> SimpleNamespace:
    return SimpleNamespace(
        scene_state={"game_time_seconds": 0},
        tick_number=tick_number,
        shared_context=shared,
    )


def test_midgame_scale_switch_increments_exact_10_per_ts() -> None:
    """1x->2x->6x->12x в середине прогона: каждый тик несёт ровно 10*ts
    игр.сек, независимо от предыдущих масштабов."""
    orch = _orch()
    ctx = _ctx(tick_number=1)
    elapsed = 0
    for i, ts in enumerate((1, 1, 2, 2, 6, 12), start=1):
        ctx.tick_number = i
        ctx.scene_state["time_scale"] = ts
        orch._advance_idle_time(ctx)
        elapsed += GAME_TICK_INTERVAL_SECONDS * ts
        assert ctx.scene_state["game_time_seconds"] == elapsed
        assert ctx.scene_state["environment"]["time_of_day"]  # календарь обновлён


@pytest.mark.parametrize("bad", [0, -3, 51, "6", 6.0, None])
def test_guard_invalid_scale_falls_back_to_1(bad):
    """Гвард: не-int и значения вне 1..50 дают обычный тик (10 игр.сек)."""
    orch = _orch()
    ctx = _ctx(tick_number=1)
    ctx.scene_state["time_scale"] = bad
    orch._advance_idle_time(ctx)
    assert ctx.scene_state["game_time_seconds"] == GAME_TICK_INTERVAL_SECONDS


def test_missing_key_defaults_to_1() -> None:
    """Ключа time_scale нет в scene_state — обычный тик."""
    orch = _orch()
    ctx = _ctx(tick_number=1)
    orch._advance_idle_time(ctx)
    assert ctx.scene_state["game_time_seconds"] == GAME_TICK_INTERVAL_SECONDS


def test_time_independent_of_tick_counter() -> None:
    """BUG-P0-01: время берётся из scene_state; номер тика скорость не
    задаёт — одинаковый масштаб с разными tick_number даёт одно время."""
    a, b = _orch(), _orch()
    ca, cb = _ctx(tick_number=1), _ctx(tick_number=9999)
    ca.scene_state["time_scale"] = 12
    cb.scene_state["time_scale"] = 12
    a._advance_idle_time(ca)
    b._advance_idle_time(cb)
    assert ca.scene_state["game_time_seconds"] == cb.scene_state["game_time_seconds"] == 120


def test_freeze_invariant_holds_across_scale_changes() -> None:
    """INV-TIME-FREEZE: при смене масштаба время монотонно растёт —
    _advance_idle_time не бросает SimulationIntegrityError."""
    orch = _orch()
    ctx = _ctx(tick_number=1)
    total_scales = 0
    for i, ts in enumerate((12, 1, 6, 2), start=1):
        ctx.tick_number = i
        ctx.scene_state["time_scale"] = ts
        orch._advance_idle_time(ctx)  # не бросает
        total_scales += ts
    assert ctx.scene_state["game_time_seconds"] == GAME_TICK_INTERVAL_SECONDS * total_scales


def test_shared_context_synced() -> None:
    """Idle-путь синхронизирует время и в shared_context."""
    orch = _orch()
    shared = SimpleNamespace(game_time_seconds=0)
    ctx = _ctx(tick_number=1, shared=shared)
    ctx.scene_state["time_scale"] = 6
    orch._advance_idle_time(ctx)
    assert ctx.scene_state["game_time_seconds"] == 60
    assert shared.game_time_seconds == 60