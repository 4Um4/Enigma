# path: backend/tests/vision/test_v_mem_01_day_stamp.py
# Назначение: V-MEM-01 — регресс-тест игровых суток в записях памяти через production-фазу.
# Зависимости: pytest, EventDTO, MemoryManager, LayeredMemory, SqliteMemoryStore, phases.memory.
# Основные сущности: test_v_mem_01_day_stamp_reaches_phase3_path, test_v_mem_01_first_day_event_stays_day_zero.
# Статус: маяк XPASS 2026-12-27 → конвертирован в регресс по §9.9 (гейт §1.4 закрыт).

from pathlib import Path

import pytest

from app.domain.events import EventDTO
from app.services.dto import _TickContext
from app.services.events.event_types import EventType
from app.services.memory.layered_memory import LayeredMemory
from app.services.memory.memory_manager import MemoryManager
from app.services.memory.sqlite_store import SqliteMemoryStore
from app.services.phases.memory import execute_memory_phase


def _moved_event(source: str, event_tick: int) -> EventDTO:
    """Точная прод-форма spatial-события (SpatialEventDetector, штамп A10):
    время события фиксирует источник тиком сцены, шина его не перетирает."""
    return EventDTO.create(
        EventType.NPC_MOVED.value,
        source,
        {
            "from_node": "tavern:entrance",
            "to_node": "tavern:hall",
            "x": 1.0,
            "y": 2.0,
            "event_tick": event_tick,
        },
        visibility="public",
        radius=15.0,
        persistence_level="working",
    )


@pytest.mark.vision
def test_v_mem_01_day_stamp_reaches_phase3_path(tmp_path: Path) -> None:
    """V-MEM-01 (регресс, XPASS→§9.9): событие вторых игровых суток доезжает
    до памяти через production-фазу Phase 3 с day >= 1."""
    store = SqliteMemoryStore(tmp_path / "enigma_memory.db")
    manager = MemoryManager(LayeredMemory(store), data_dir=str(tmp_path))
    campaign_id = "v-mem-01"
    npc_dict = {"id": "npc_walker", "psyche": {}, "social_stats": {}}
    # Вторые игровые сутки: 9000 тиков * 10 с = 90 000 с >= 86 400.
    scene = {"tick": 9000, "game_time_seconds": 90000}
    ctx = _TickContext(
        campaign_id=campaign_id,
        scene_state=scene,
        tick_number=9001,
        phase_2_events=[_moved_event("npc_walker", 9000)],
        npc_states=[npc_dict],
    )
    try:
        processed = execute_memory_phase(ctx, manager)

        assert processed == 1, "Phase 3 не довела spatial-событие до писателя памяти"
        rows = store.load_event_memories(campaign_id, "npc_walker")
        assert len(rows) == 1, "Запись памяти не сохранилась в SQLite runtime truth"
        row = rows[0]
        assert row["day"] == 1, (
            f"V-MEM-01: после >= 86 400 игровых секунд запись имеет day={row['day']}, ожидался 1"
        )
        assert row["tick"] == 9000, "Время события потеряно при записи памяти"

        restored = manager.load_narrative_from_sqlite(campaign_id, "npc_walker")
        assert restored is not None and len(restored) == 1, "Память не восстановилась из SQLite"
        memory = restored[0]
        assert memory.day == 1, f"V-MEM-01: day={memory.day} после полных игровых суток"
        assert memory.tick == 9000, "Время события потеряно при round-trip"
        assert memory.event_id == str(row["event_id"]), "Event identity потеряна при записи памяти"
    finally:
        store.close()


@pytest.mark.vision
def test_v_mem_01_first_day_event_stays_day_zero(tmp_path: Path) -> None:
    """V-MEM-01 (регресс, XPASS→§9.9): контроль оси — событие первых суток
    (1000 с < 86 400) не получает day >= 1."""
    store = SqliteMemoryStore(tmp_path / "enigma_memory.db")
    manager = MemoryManager(LayeredMemory(store), data_dir=str(tmp_path))
    campaign_id = "v-mem-01"
    npc_dict = {"id": "npc_sleeper", "psyche": {}, "social_stats": {}}
    # Первые игровые сутки: 100 тиков * 10 с = 1000 с < 86 400.
    scene = {"tick": 100, "game_time_seconds": 1000}
    ctx = _TickContext(
        campaign_id=campaign_id,
        scene_state=scene,
        tick_number=101,
        phase_2_events=[_moved_event("npc_sleeper", 100)],
        npc_states=[npc_dict],
    )
    try:
        processed = execute_memory_phase(ctx, manager)

        assert processed == 1, "Phase 3 не довела spatial-событие до писателя памяти"
        rows = store.load_event_memories(campaign_id, "npc_sleeper")
        assert len(rows) == 1, "Запись памяти не сохранилась в SQLite runtime truth"
        assert rows[0]["day"] == 0, "Ось суток завышена для первых игровых суток"
    finally:
        store.close()


@pytest.mark.vision
@pytest.mark.xfail(strict=False, reason="ROADMAP: V-LUCY-01 — сквозной Люси-тест ещё не принят")
def test_v_lucy_01_living_memory() -> None:
    """Маяк намеренно остаётся красным до приёмки полной вертикали Люси."""
    pytest.fail(
        "V-LUCY-01: требуется полный ритуал Ориентира-1 — NPC проживает события, "
        "помнит последствия и отвечает игроку из собственной истории"
    )
