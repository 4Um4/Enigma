"""path: /project/backend/tests/micro/test_mem2_decay_axis_unification.py

Назначение: MEM-D2 — единый decay-контур LTM+STM на Δticks/календарной оси.
    Инварианты: (1) один decay-проход за тик (календарная ось memory_day);
    (2) аддитивность decay по дням — 10 проходов × 1 день ≡ 1 проход × 10 дней;
    (3) время без событий не старит память (0 дней → importance не меняется);
    (4) легаси-ось (без current_game_day) громкая, не молчаливая;
    (5) LTM (SQLite) затухает по календарю — пропуск дней ≠ тики;
    (6) GREEN GATE ADR-S86.7: резонанс только при событиях.
Зависимости: app.services.memory.memory_manager, app.services.phases.memory,
    app.services.memory.sqlite_store, app.services.memory.layered_memory,
    app.models.npc_state, app.domain.events.
Основные сущности: тесты MEM-D2 decay-axis.
"""

from __future__ import annotations

import logging
import math
from unittest.mock import MagicMock

import pytest

from app.domain.events import EventDTO
from app.services.dto import _TickContext
from app.services.events.event_types import EventType
from app.services.memory.layered_memory import LayeredMemory
from app.services.memory.memory_manager import MemoryManager
from app.services.memory.sqlite_store import SqliteMemoryStore
from app.models.npc_state import EventMemory
from app.services.phases.memory import execute_memory_phase

CAMPAIGN = "decay_axis_camp"
NPC = "npc_decay"


def _em(importance: float = 1.0, day: int = 0, last_decay_day: int | None = 0) -> EventMemory:
    return EventMemory(
        event_type="test_event",
        target_id="t1",
        emotion_tag="neutral",
        day=day,
        importance=importance,
        npc_id=NPC,
        last_decay_day=last_decay_day,
    )


def _manager(tmp_path) -> MemoryManager:
    store = SqliteMemoryStore(tmp_path / "decay_axis.db")
    return MemoryManager(LayeredMemory(store), data_dir=str(tmp_path))


def _buffer_importance(mm: MemoryManager, key: str) -> float:
    events = mm.working_memory.get(key)
    ems = [e for e in events if isinstance(e, EventMemory)]
    return ems[0].importance if ems else -1.0


def test_decay_additive_over_days_ten_passes_equal_one(tmp_path) -> None:
    """Δdays-инвариант: 10 проходов × 1 день ≡ 1 проход × 10 дней."""
    mm_stepwise = _manager(tmp_path / "a")
    mm_single = _manager(tmp_path / "b")
    for mm in (mm_stepwise, mm_single):
        mm.working_memory.push(f"{CAMPAIGN}:{NPC}", _em())

    for i in range(1, 11):
        mm_stepwise.run_decay_if_needed(CAMPAIGN, current_tick=i * 10, current_game_day=i)
    mm_single.run_decay_if_needed(CAMPAIGN, current_tick=100, current_game_day=10)

    imp_stepwise = _buffer_importance(mm_stepwise, f"{CAMPAIGN}:{NPC}")
    imp_single = _buffer_importance(mm_single, f"{CAMPAIGN}:{NPC}")
    expected = 1.0 * math.exp(-0.05 * 10)
    # decayed() хранит importance с округлением до 4 знаков — допуск хранения.
    assert imp_stepwise == pytest.approx(expected, rel=2e-3)
    assert imp_single == pytest.approx(expected, rel=2e-3)


def test_time_without_events_does_not_age_memory(tmp_path) -> None:
    """100 тиков в пределах одних суток → 0 дней → importance не меняется.

    Прежняя легаси-ось (1.0 день за проход) давала 10 проходов × 1 день на
    те же 100 тиков — 86× ускорение против календаря (MEM-D2).
    """
    mm = _manager(tmp_path)
    mm.working_memory.push(f"{CAMPAIGN}:{NPC}", _em())
    for i in range(1, 11):
        mm.run_decay_if_needed(CAMPAIGN, current_tick=i * 10, current_game_day=0)
    assert _buffer_importance(mm, f"{CAMPAIGN}:{NPC}") == pytest.approx(1.0, rel=1e-9)


def test_phase3_runs_decay_once_on_calendar_axis() -> None:
    """Фаза 3: ровно один decay-проход за тик, на календарной оси (memory_day).

    Прежде блок 4 звал run_decay_if_needed второй раз без current_game_day —
    no-op лишь из-за порядка вызовов (урок MEM-D2).
    """
    mm = MagicMock()
    ctx = _TickContext(
        campaign_id=CAMPAIGN,
        tick_number=10,
        npc_states=[],
        phase_2_events=[],
        scene_state={"game_time_seconds": 0},
    )
    execute_memory_phase(ctx, mm)
    assert mm.run_decay_if_needed.call_count == 1
    _args, kwargs = mm.run_decay_if_needed.call_args
    assert kwargs.get("current_game_day") == 0, "decay обязан идти по календарной оси"


def test_phase3_resonance_gated_on_events() -> None:
    """GREEN GATE ADR-S86.7: detect_resonance только при phase_2_events."""
    mm = MagicMock()
    idle_ctx = _TickContext(
        campaign_id=CAMPAIGN,
        tick_number=10,
        npc_states=[{"id": NPC}],
        phase_2_events=[],
        scene_state={"game_time_seconds": 0},
    )
    execute_memory_phase(idle_ctx, mm)
    mm.detect_resonance.assert_not_called()

    event = EventDTO.create(
        event_type=EventType.NPC_MOVED.value,
        source=NPC,
        payload={"npc_id": NPC},
        visibility="public",
    )
    event_ctx = _TickContext(
        campaign_id=CAMPAIGN,
        tick_number=11,
        npc_states=[{"id": NPC}],
        phase_2_events=[event],
        scene_state={"game_time_seconds": 3600},
    )
    execute_memory_phase(event_ctx, mm)
    mm.detect_resonance.assert_called()


def test_legacy_axis_is_loud_not_silent(tmp_path, caplog) -> None:
    """Вызов без current_game_day/game_days пишет громкий warning [MEM-D2]."""
    mm = _manager(tmp_path)
    with caplog.at_level(logging.WARNING, logger="app.services.memory.memory_manager"):
        mm.run_decay_if_needed(CAMPAIGN, current_tick=10)
    assert any("[MEM-D2]" in r.message for r in caplog.records), "легаси-ось должна быть громкой"


def test_ltm_sqlite_decays_by_calendar_days(tmp_path) -> None:
    """LTM-ветка: пропуск 10 игровых дней затухает как 10 дней, не как 1 проход."""
    mm = _manager(tmp_path)
    store = mm._layered.store
    store.save_event_memories_batch(CAMPAIGN, NPC, [vars(_em(importance=0.8))])

    mm.run_decay_if_needed(CAMPAIGN, current_tick=10, current_game_day=10, npc_ids=(NPC,))
    rows = store.load_event_memories(CAMPAIGN, NPC)
    assert rows, "LTM-запись потеряна после decay"
    row = rows[0]
    expected = 0.8 * math.exp(-0.05 * 10)
    # SQLite-хранение округляет importance (0.4852 против 0.485224) —
    # проверяем с допуском хранения, не с машинной точностью.
    assert row["importance"] == pytest.approx(expected, rel=2e-3)
    assert row["last_decay_day"] == 10, "календарь decay обязан продвинуться"
