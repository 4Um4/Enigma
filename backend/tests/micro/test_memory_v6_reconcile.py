"""path: backend/tests/micro/test_memory_v6_reconcile.py
Назначение: проверка согласования исторических вариантов схемы памяти v5.
Зависимости: MigrationRunner, миграции памяти, SqliteMemoryStore.
Основные сущности: тесты перехода v5→v6 на временных БД.
"""

import sqlite3
from pathlib import Path

import pytest

from app.services.memory.schema_migrations import (
    MEMORY_V6_SPEC,
    register_enigma_memory_v3,
    register_enigma_memory_v4,
    register_enigma_memory_v5,
    register_enigma_memory_v6,
)
from app.services.memory.sqlite_store import SqliteMemoryStore
from app.services.state import migration_runner as mr


@pytest.mark.parametrize("has_cursor", [False, True])
def test_v6_reconciles_both_v5_schemas(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, has_cursor: bool
) -> None:
    """Старый штамп не гарантирует наличие колонки; существующий курсор сохраняется."""
    monkeypatch.setattr(mr, "_EXTERNAL_SPECS", [])
    db = tmp_path / "memory.db"
    store = SqliteMemoryStore(db)
    store.close()
    with sqlite3.connect(db) as conn:
        if not has_cursor:
            conn.execute("ALTER TABLE event_memories DROP COLUMN last_decay_day")
        conn.execute("PRAGMA user_version = 5")
        conn.execute(
            "INSERT INTO event_memories (id,npc_id,campaign_id,event_type,created_at,day) "
            "VALUES ('old','npc','camp','talk','test',2)"
        )
        if has_cursor:
            conn.execute("UPDATE event_memories SET last_decay_day = 7 WHERE id = 'old'")

    register_enigma_memory_v3()
    register_enigma_memory_v4()
    register_enigma_memory_v5()
    register_enigma_memory_v6()
    reg = mr.StoreRegistration("enigma_memory", lambda: db, mr._classify_enigma_memory, ())
    result = mr.run_startup_migrations([reg], make_backup=True)[0]
    assert result.applied == ((MEMORY_V6_SPEC.from_version, MEMORY_V6_SPEC.to_version),)
    with sqlite3.connect(db) as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 6
        assert conn.execute("SELECT last_decay_day FROM event_memories WHERE id='old'").fetchone()[0] == (
            7 if has_cursor else 2
        )
    assert mr.run_startup_migrations([reg])[0].status == "ok-noop"
    store = SqliteMemoryStore(db)
    try:
        store.save_event_memory("new", "camp", {"npc_id": "npc", "event_type": "talk", "day": 3})
        assert len(store.load_event_memories("camp", "npc")) == 2
    finally:
        store.close()


def test_startup_gate_registers_reconciliation(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Production startup registry must include the reconciliation step."""
    from app.core.startup_gate import _check_migrations

    from app.core.config import settings

    monkeypatch.setattr(mr, "_EXTERNAL_SPECS", [])
    monkeypatch.setattr(settings, "saves_dir", str(tmp_path / "saves"))
    monkeypatch.setattr(settings, "replay_store_path", str(tmp_path / "replay.db"))
    errors, _ = _check_migrations()
    assert not errors
    chain = mr._merged_specs("enigma_memory")
    assert [(spec.from_version, spec.to_version) for spec in chain][-4:] == [
        (2, 3),
        (3, 4),
        (4, 5),
        (5, 6),
    ]
