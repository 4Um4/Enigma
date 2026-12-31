from __future__ import annotations

# backend/app/services/memory/schema_migrations.py
"""
path: backend/app/services/memory/schema_migrations.py
Назначение: сторонняя миграция enigma_memory v2->v3 (4.2/NL-1/MEM-1) через
register_migrations (S1-контракт ADR-O-426; механика раннера не правится,
HEAD выводится из цепочки). Владелец стора регистрирует spec ДО запуска
раннера (startup_gate._check_migrations).

Семантика 4.2 (вердикт Мастера):
- миграция ТОЛЬКО схемы; сохранение утверждённой семантики, новые
  механизмы памяти — не здесь (write-path 4.3);
- 9 колонок storage-only: модель EventMemory НЕ расширяется;
- легаси-строки: явный DML-бэкфилл provenance='legacy' и
  importance_original=importance (DEFAULT на значение другой колонки
  в SQLite невозможен — II.2);
- новые строки: provenance DEFAULT 'unknown' — отсутствие реализации
  provenance не выдаётся за историческую неопределённость (ловушка 3);
- event_id='' = контракт «неизвестное исходное событие» (легаси);
  собственный идентификатор сжатой записи (4.3) остаётся независимым
  от event_id — основа будущей цепочки происхождения.
Основные сущности: MEMORY_V3_SPEC, register_enigma_memory_v3.
"""

import sqlite3

from app.services.state.migration_runner import MigrationSpec

_V3_STATEMENTS: tuple[str, ...] = (
    "ALTER TABLE event_memories ADD COLUMN event_id TEXT DEFAULT ''",
    "ALTER TABLE event_memories ADD COLUMN tick INTEGER DEFAULT 0",
    "ALTER TABLE event_memories ADD COLUMN participants_json TEXT DEFAULT '[]'",
    "ALTER TABLE event_memories ADD COLUMN importance_original REAL DEFAULT 0.0",
    "ALTER TABLE event_memories ADD COLUMN emotion_peak REAL DEFAULT 0.0",
    "ALTER TABLE event_memories ADD COLUMN emotion_dominant TEXT DEFAULT ''",
    "ALTER TABLE event_memories ADD COLUMN occurrence_count INTEGER DEFAULT 1",
    "ALTER TABLE event_memories ADD COLUMN rel_snapshot_json TEXT DEFAULT '[]'",
    "ALTER TABLE event_memories ADD COLUMN provenance TEXT DEFAULT 'unknown'",
    # Бэкфилл легаси (порядок строго после ADD COLUMN):
    "UPDATE event_memories SET importance_original = importance",
    "UPDATE event_memories SET provenance = 'legacy'",
)


def _apply_v3(conn: sqlite3.Connection) -> None:
    # Чистая функция соединения: только execute, без COMMIT (ведёт раннер).
    for stmt in _V3_STATEMENTS:
        conn.execute(stmt)


MEMORY_V3_SPEC = MigrationSpec(
    store_id="enigma_memory",
    from_version=2,
    to_version=3,
    owner="4.2/NL-1/MEM-1",
    description=(
        "event_memories: event_id, tick, participants_json, importance_original"
        " (backfill=importance), emotion_peak, emotion_dominant, occurrence_count"
        " (DEFAULT 1), rel_snapshot_json, provenance (backfill='legacy',"
        " DEFAULT 'unknown'); storage-only, модель EventMemory не расширяется"
    ),
    apply=_apply_v3,
)


def register_enigma_memory_v3() -> None:
    """Единственная точка регистрации spec 2->3 (S1). Идемпотентна на
    процесс: гвард по (store_id, from_version) в _EXTERNAL_SPECS —
    _check_migrations зовётся многократно (тесты гейта d70), повторная
    регистрация = дубль from_version=2, раннер отклоняет fail-fast."""
    from app.services.state.migration_runner import (
        _EXTERNAL_SPECS,
        register_migrations,
    )

    for _s in _EXTERNAL_SPECS:
        if _s.store_id == MEMORY_V3_SPEC.store_id and _s.from_version == MEMORY_V3_SPEC.from_version:
            return
    register_migrations(MEMORY_V3_SPEC)


_V4_STATEMENTS: tuple[str, ...] = (
    "ALTER TABLE event_memories ADD COLUMN related_claim_ids_json TEXT DEFAULT '[]'",
)


def _apply_v4(conn: sqlite3.Connection) -> None:
    # Чистая функция соединения: только execute, без COMMIT (ведёт раннер).
    for stmt in _V4_STATEMENTS:
        conn.execute(stmt)


MEMORY_V4_SPEC = MigrationSpec(
    store_id="enigma_memory",
    from_version=3,
    to_version=4,
    owner="4.3/этап-3",
    description=(
        "event_memories.related_claim_ids_json TEXT DEFAULT '[]' — мост памяти"
        " к линиям утверждений (ТЗ 4.3 этап 3, A14 roundtrip); модель"
        " EventMemory получает related_claim_ids, эпистемическое содержимое"
        " НЕ копируется"
    ),
    apply=_apply_v4,
)


def register_enigma_memory_v4() -> None:
    """Единственная точка регистрации spec 3->4 (S1). Идемпотентна на
    процесс: гвард по (store_id, from_version) — см. register_enigma_memory_v3."""
    from app.services.state.migration_runner import (
        _EXTERNAL_SPECS,
        register_migrations,
    )

    for _s in _EXTERNAL_SPECS:
        if _s.store_id == MEMORY_V4_SPEC.store_id and _s.from_version == MEMORY_V4_SPEC.from_version:
            return
    register_migrations(MEMORY_V4_SPEC)


def _apply_v5(conn: sqlite3.Connection) -> None:
    # Старые записи уже учитывают затухание до дня своего создания.
    conn.execute("ALTER TABLE event_memories ADD COLUMN last_decay_day INTEGER")
    conn.execute("UPDATE event_memories SET last_decay_day = day")


MEMORY_V5_SPEC = MigrationSpec(
    store_id="enigma_memory",
    from_version=4,
    to_version=5,
    owner="MEM/event-decay-day",
    description="Дата последнего учтённого затухания; backfill из day",
    apply=_apply_v5,
)


def register_enigma_memory_v5() -> None:
    from app.services.state.migration_runner import _EXTERNAL_SPECS, register_migrations

    if any(s.store_id == MEMORY_V5_SPEC.store_id and s.from_version == MEMORY_V5_SPEC.from_version
           for s in _EXTERNAL_SPECS):
        return
    register_migrations(MEMORY_V5_SPEC)


def _apply_v6(conn: sqlite3.Connection) -> None:
    # Номер v5 ранее был занят нормализацией event_id на живых БД.
    # Исправляем только отсутствующий курсор, не затирая уже применённый decay.
    columns = {row[1] for row in conn.execute("PRAGMA table_info(event_memories)")}
    if "last_decay_day" not in columns:
        conn.execute("ALTER TABLE event_memories ADD COLUMN last_decay_day INTEGER")
    conn.execute("UPDATE event_memories SET last_decay_day = day WHERE last_decay_day IS NULL")


MEMORY_V6_SPEC = MigrationSpec(
    store_id="enigma_memory",
    from_version=5,
    to_version=6,
    owner="MEM/event-decay-day-reconcile",
    description="Согласование двух исторических схем v5: курсор затухания из day",
    apply=_apply_v6,
)


def register_enigma_memory_v6() -> None:
    """Регистрирует восстановление курсора для обеих исторических схем v5."""
    from app.services.state.migration_runner import _EXTERNAL_SPECS, register_migrations

    if any(s.store_id == MEMORY_V6_SPEC.store_id and s.from_version == MEMORY_V6_SPEC.from_version
           for s in _EXTERNAL_SPECS):
        return
    register_migrations(MEMORY_V6_SPEC)


# ── 3.2/MEM-1 (Веха-3): perspective записи (роль записывающего) ──────────────
# actor — сам совершил; hearer — прямой адресат; witness — свидетель;
# '' — легаси/невосстановимо. Семантика живёт в EventMemory.perspective.

def _apply_v7(conn: sqlite3.Connection) -> None:
    # Чистая функция соединения: только execute, без COMMIT (ведёт раннер).
    conn.execute("ALTER TABLE event_memories ADD COLUMN perspective TEXT DEFAULT ''")


MEMORY_V7_SPEC = MigrationSpec(
    store_id="enigma_memory",
    from_version=6,
    to_version=7,
    owner="3.2/MEM-1",
    description=(
        "event_memories.perspective TEXT DEFAULT '' — роль записывающего"
        " (actor/hearer/witness); storage-only в БД, модель EventMemory"
        " расширяется полем perspective (легаси-строки = '')"
    ),
    apply=_apply_v7,
)


def register_enigma_memory_v7() -> None:
    """Единственная точка регистрации spec 6->7 (S1); идемпотентна."""
    from app.services.state.migration_runner import _EXTERNAL_SPECS, register_migrations

    if any(s.store_id == MEMORY_V7_SPEC.store_id and s.from_version == MEMORY_V7_SPEC.from_version
           for s in _EXTERNAL_SPECS):
        return
    register_migrations(MEMORY_V7_SPEC)
