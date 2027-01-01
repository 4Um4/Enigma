from __future__ import annotations

# backend/tests/micro/test_memory_v3_migration.py
"""
4.2 (NL-1/MEM-1): приёмка миграции enigma_memory v2->v3.
Три ловушки из вердикта Мастера:
1) рестор EventMemory не теряет записи (storage-only вырезаются при load);
2) перезапись батчем сохраняет бэкфилл (ON CONFLICT DO UPDATE);
3) новая запись после миграции получает provenance='unknown', не 'legacy'.
Все сценарии на tmp-файлах (II.5: живые saves/ в тестах не участвуют).
"""
import sqlite3

import pytest

from app.models.npc_state import EventMemory, MemoryStage
from app.services.memory.schema_migrations import (
    MEMORY_V3_SPEC,
    MEMORY_V4_SPEC,
    MEMORY_V5_SPEC,
    register_enigma_memory_v3,
)
from app.services.memory.sqlite_store import SqliteMemoryStore
from app.services.state import migration_runner as mr


@pytest.fixture(autouse=True)
def _clean_external():
    """Изоляция тестов от глобального _EXTERNAL_SPECS (register_migrations)."""
    mr._EXTERNAL_SPECS.clear()
    yield
    mr._EXTERNAL_SPECS.clear()


# 4.3/этап-4: tick и provenance — поля EventMemory, storage-only не являются
_STORAGE_ONLY = (
    "participants_json", "importance_original",
    "emotion_peak", "emotion_dominant", "occurrence_count",
    "rel_snapshot_json",
)

_V2_COLS = (
    "id TEXT PRIMARY KEY, npc_id TEXT NOT NULL, campaign_id TEXT NOT NULL, "
    "event_type TEXT NOT NULL, target_id TEXT DEFAULT '', emotion_tag TEXT DEFAULT '', "
    "summary TEXT DEFAULT '', day INTEGER DEFAULT 0, importance REAL DEFAULT 0.0, "
    "accessibility REAL DEFAULT 1.0, clarity REAL DEFAULT 1.0, confidence REAL DEFAULT 1.0, "
    "decay_rate REAL DEFAULT 0.05, stage TEXT DEFAULT 'FRESH', sequence_id INTEGER DEFAULT 0, "
    "tags_json TEXT DEFAULT '[]', is_secret INTEGER DEFAULT 0, known_by_json TEXT DEFAULT '[]', "
    "hidden_from_json TEXT DEFAULT '[]', fulfilled INTEGER DEFAULT 0, contract_ref TEXT DEFAULT '', "
    "is_compressed INTEGER DEFAULT 0, compressed_from_json TEXT DEFAULT '[]', "
    "secret_id TEXT DEFAULT NULL, created_at TEXT NOT NULL"
)


def _v2_db(tmp_path, n_rows: int = 2):
    db = tmp_path / "enigma_memory.db"
    conn = sqlite3.connect(db)
    conn.execute(f"CREATE TABLE event_memories ({_V2_COLS})")
    for i in range(n_rows):
        conn.execute(
            "INSERT INTO event_memories (id, npc_id, campaign_id, event_type, created_at, importance)"
            " VALUES (?, ?, 'camp', 'TALK', '2026-01-01T00:00:00', ?)",
            # id по продовой формуле mem_id (иначе save вставит новую строку вместо конфликта)
            (f"npc{i}_seq_0_0", f"npc{i}", 0.5 + 0.1 * i),
        )
    conn.commit()
    conn.close()
    return db


def test_v3_spec_chain_validates_head3() -> None:
    register_enigma_memory_v3()
    heads = dict(mr.validate_registry())
    assert heads["enigma_memory"] == 3


def test_migration_backfill_and_defaults(tmp_path):
    db = _v2_db(tmp_path)
    conn = sqlite3.connect(db)
    MEMORY_V3_SPEC.apply(conn)
    conn.commit()
    cols = {r[1] for r in conn.execute("PRAGMA table_info(event_memories)")}
    assert set(_STORAGE_ONLY) <= cols
    rows = conn.execute(
        "SELECT importance, importance_original, provenance, occurrence_count, event_id"
        " FROM event_memories ORDER BY id"
    ).fetchall()
    for imp, orig, prov, occ, eid in rows:
        assert orig == imp        # бэкфилл: исходная важность = значение до затухания
        assert prov == "legacy"   # легаси честно помечены
        assert occ == 1           # одиночное воспоминание = одно исходное событие
        assert eid == ""          # контракт: '' = неизвестное исходное событие
    conn.close()


def _as_event_memory(d: dict) -> EventMemory:
    d = dict(d)
    # stage в БД хранится значением enum ("fresh"...); легаси-DEFAULT
    # "FRESH" невалиден — fallback как в memory_manager.load_narrative_from_sqlite
    try:
        d["stage"] = MemoryStage(d.get("stage", "FRESH"))
    except ValueError:
        d["stage"] = MemoryStage.FRESH
    d.pop("created_at", None)
    d.pop("id", None)
    d.pop("campaign_id", None)
    return EventMemory(**d)


def test_store_roundtrip_no_loss_after_migration(tmp_path):
    db = _v2_db(tmp_path, n_rows=3)
    conn = sqlite3.connect(db)
    MEMORY_V3_SPEC.apply(conn)
    conn.commit()
    conn.close()

    store = SqliteMemoryStore(db)
    mems = store.load_event_memories("camp", "npc0")
    assert len(mems) == 1
    for k in _STORAGE_ONLY:
        assert k not in mems[0]   # storage-only не протекают в модель
    mem = _as_event_memory(mems[0])   # ловушка 1: сборка EventMemory не падает
    assert mem.event_type == "TALK"


def test_batch_resave_preserves_backfill(tmp_path):
    db = _v2_db(tmp_path, n_rows=1)
    conn = sqlite3.connect(db)
    MEMORY_V3_SPEC.apply(conn)
    # 4.3/этап-4: batch write-путь пишет related_claim_ids_json/tick/
    # provenance (v4-колонки). Прод-жизненный цикл (startup_gate) всегда
    # доводит схему до HEAD — тест повторяет полную цепочку (v6/v7 —
    # 3.2/MEM-1: perspective пишется batch-путём).
    MEMORY_V4_SPEC.apply(conn)
    from app.services.memory.schema_migrations import MEMORY_V5_SPEC, MEMORY_V6_SPEC, MEMORY_V7_SPEC

    MEMORY_V5_SPEC.apply(conn)
    MEMORY_V6_SPEC.apply(conn)
    MEMORY_V7_SPEC.apply(conn)
    conn.commit()
    before = conn.execute(
        "SELECT importance_original, provenance FROM event_memories WHERE id='npc0_seq_0_0'"
    ).fetchone()
    conn.close()

    store = SqliteMemoryStore(db)
    mems = store.load_event_memories("camp", "npc0")
    d = dict(mems[0])
    d["importance"] = 0.42      # затухание изменило важность
    store.save_event_memories_batch("camp", "npc0", [d])

    conn = sqlite3.connect(db)
    imp_orig, prov = conn.execute(
        "SELECT importance_original, provenance FROM event_memories WHERE id='npc0_seq_0_0'"
    ).fetchone()
    imp_now = conn.execute("SELECT importance FROM event_memories WHERE id='npc0_seq_0_0'").fetchone()[0]
    conn.close()
    assert (imp_orig, prov) == before   # ловушка 2: перезапись не стирает бэкфилл
    assert abs(imp_now - 0.42) < 1e-9   # легаси-колонки обновляются как раньше


def test_new_row_after_migration_is_unknown_not_legacy(tmp_path):
    store = SqliteMemoryStore(tmp_path / "fresh.db")   # свежая БД рождается v3
    store.save_event_memories_batch("camp", "npcX", [
        {
            "event_type": "TALK", "target_id": "", "emotion_tag": "neutral",
            "summary": "привет", "day": 0, "importance": 0.3, "sequence_id": 0,
            "tags": [], "known_by": [], "hidden_from": [], "compressed_from": [],
        }
    ])
    conn = sqlite3.connect(tmp_path / "fresh.db")
    prov, occ, eid = conn.execute(
        "SELECT provenance, occurrence_count, event_id FROM event_memories"
    ).fetchone()
    conn.close()
    assert prov == "unknown"    # ловушка 3: новая запись НЕ 'legacy'
    assert occ == 1
    assert eid == ""


def test_fresh_db_classifier_v7(tmp_path):
    # Свежая схема соответствует последней версии.
    SqliteMemoryStore(tmp_path / "fresh2.db")
    conn = sqlite3.connect(tmp_path / "fresh2.db")
    assert mr._classify_enigma_memory(conn) == 7
    cols = {r[1] for r in conn.execute("PRAGMA table_info(event_memories)")}
    conn.close()
    assert {
        "provenance", "importance_original", "occurrence_count",
        "related_claim_ids_json",
        "last_decay_day",
        "perspective",
    } <= cols


def test_v5_adds_decay_cursor_and_backfills_from_event_day(tmp_path):
    db = _v2_db(tmp_path, n_rows=1)
    conn = sqlite3.connect(db)
    MEMORY_V3_SPEC.apply(conn)
    MEMORY_V4_SPEC.apply(conn)
    MEMORY_V5_SPEC.apply(conn)
    row = conn.execute("SELECT day, last_decay_day FROM event_memories").fetchone()
    table_columns = {record[1] for record in conn.execute("PRAGMA table_info(event_memories)")}
    conn.close()
    assert row == (0, 0)
    assert "last_decay_day" in table_columns
