# path: /backend/tests/micro/test_mem1_perspective.py
# Назначение: Страж 3.2/MEM-1 (Веха-1 1.7 → Веха-3): роль записывающего
# (perspective записи) — actor/hearer/witness — вычисляется в memory_manager.apply
# и переживает SQLite round-trip. Миграция enigma_memory v6→v7 (колонка
# perspective, storage-default '' — легаси-записи честно «роль неизвестна»).
# Зависимости: pytest, app.services.memory.memory_manager / sqlite_store / schema_migrations
# Основные сущности: test_apply_actor, test_apply_hearer, test_apply_witness,
# test_sqlite_roundtrip, test_migration_v7

from __future__ import annotations

import sqlite3
from pathlib import Path

from app.domain.events import EventDTO
from app.models.npc_state import EventMemory
from app.services.memory.memory_manager import MemoryManager
from app.services.memory.layered_memory import LayeredMemory
from app.services.npc.npc_loader import load_l2_state_from_runtime_dict


def _make_manager(tmp_path: Path) -> MemoryManager:
    from app.services.memory.sqlite_store import SqliteMemoryStore

    store = SqliteMemoryStore(db_path=str(tmp_path / "mem_test.db"))
    return MemoryManager(LayeredMemory(store), data_dir=str(tmp_path))


def _spoke_event(source: str, npc_id: str, target_id: str, text: str = "реплика") -> EventDTO:
    return EventDTO.create(
        event_type="npc_spoke",
        source=source,
        payload={"npc_id": npc_id, "target_id": target_id, "text": text, "event_tick": 10},
    )


def test_apply_actor(tmp_path: Path) -> None:
    """NPC запоминает СВОЮ реплику — perspective='actor' (раньше роль не
    различалась: спикер и адресат имели одинаковый вид записи)."""
    mm = _make_manager(tmp_path)
    state = load_l2_state_from_runtime_dict({"id": "tornin", "psyche": {}, "social_stats": {}})
    mm.apply(_spoke_event("tornin", "tornin", "lusya"), state, campaign_id="c1")
    mem = mm._working.get("c1:tornin")[0]
    assert isinstance(mem, EventMemory)
    assert mem.perspective == "actor", f"роль исполнителя не записана: {mem.perspective!r}"


def test_apply_hearer(tmp_path: Path) -> None:
    """Адресат реплики — perspective='hearer' (слышал напрямую).
    Контракт apply: память пишется в payload.npc_id (как делает
    DialogueMemorySubscriber: подмена npc_id на канонического владельца)."""
    mm = _make_manager(tmp_path)
    state = load_l2_state_from_runtime_dict({"id": "tornin", "psyche": {}, "social_stats": {}})
    mm.apply(_spoke_event("lusya", "tornin", "tornin"), state, campaign_id="c1")
    mem = mm._working.get("c1:tornin")[0]
    assert mem.perspective == "hearer", f"роль адресата не записана: {mem.perspective!r}"


def test_apply_witness(tmp_path: Path) -> None:
    """Свидетель со стороны (не спикер, не адресат) — perspective='witness'."""
    mm = _make_manager(tmp_path)
    state = load_l2_state_from_runtime_dict({"id": "borko", "psyche": {}, "social_stats": {}})
    mm.apply(_spoke_event("lusya", "borko", "tornin"), state, campaign_id="c1")
    mem = mm._working.get("c1:borko")[0]
    assert mem.perspective == "witness", f"роль свидетеля не записана: {mem.perspective!r}"


def test_sqlite_roundtrip(tmp_path: Path) -> None:
    """perspective переживает сохранение и загрузку (SQLite, 3.2/MEM-1)."""
    from app.services.memory.sqlite_store import SqliteMemoryStore

    store = SqliteMemoryStore(db_path=str(tmp_path / "rt.db"))
    mem = EventMemory(
        event_type="npc_spoke",
        target_id="lusya",
        emotion_tag="neutral",
        day=0,
        importance=0.5,
        tick=10,
        provenance="direct_dialogue",
        perspective="hearer",
        summary="реплика адресата",
        npc_id="tornin",
    )
    store.save_event_memory("m1", "c1", mem)
    loaded = store.load_event_memories("c1", "tornin")
    assert loaded, "запись потеряна при roundtrip"
    d = loaded[0]
    assert d.get("perspective") == "hearer", f"perspective потерян: {d.get('perspective')!r}"


def test_migration_v7(tmp_path: Path) -> None:
    """Миграция enigma_memory v6→v7: колонка perspective добавляется,
    существующие строки получают '' (легаси — роль неизвестна)."""
    from app.services.memory.schema_migrations import MEMORY_V7_SPEC

    db = tmp_path / "mig.db"
    conn = sqlite3.connect(db)
    # Схема v6 (упрощённо до колонок, важных для теста):
    conn.execute("CREATE TABLE event_memories (id TEXT PRIMARY KEY, npc_id TEXT, provenance TEXT DEFAULT 'unknown')")
    conn.execute("INSERT INTO event_memories (id, npc_id) VALUES ('m1', 'tornin')")
    conn.commit()

    MEMORY_V7_SPEC.apply(conn)
    columns = {row[1] for row in conn.execute("PRAGMA table_info(event_memories)")}
    assert "perspective" in columns
    row = conn.execute("SELECT perspective FROM event_memories WHERE id='m1'").fetchone()
    assert row[0] == "", f"легаси-строка должна иметь пустую роль: {row[0]!r}"
    conn.close()
