# path: backend/tests/sandbox/probes/memory_reader.py
# Назначение: структурная проверка памяти NPC после прогона (ТЗ PROBE-01
#   §17.17-3, вердикт Мастера: «детерминированный факт, даже если LLM не
#   озвучит»). Читает SQLite памяти изоляции (saves/enigma_memory.db) и
#   печатает записи указанного NPC: EventMemory (event_memories) + клеймы/
#   кристаллы (memory_crystals) + entries. Проверка факта НЕ зависит от
#   LLM-реплик: факт должен существовать в записях до/независимо от озвучки.
# Зависимости: стандартная библиотека (sqlite3, json, argparse).
# Основные сущности: main(). Запуск: из корня репо.

import argparse
import json
import sqlite3
from pathlib import Path


def _rows(conn: sqlite3.Connection, sql: str, args: tuple) -> list[dict]:
    conn.row_factory = sqlite3.Row
    try:
        return [dict(r) for r in conn.execute(sql, args).fetchall()]
    except sqlite3.OperationalError as e:
        print(f"  (таблица недоступна: {e})")
        return []


def main() -> int:
    parser = argparse.ArgumentParser(description="Читатель памяти NPC из изоляции прогона")
    parser.add_argument("--db", required=True, help="путь к enigma_memory.db")
    parser.add_argument("--npc", required=True, help="npc_id (напр. tavern_keeper_tornin)")
    parser.add_argument("--grep", default="", help="фильтр подстроки (без учёта регистра)")
    parser.add_argument("--limit", type=int, default=30)
    ns = parser.parse_args()

    db = Path(ns.db)
    if not db.exists():
        print(f"[MEMORY-READER] FAIL: нет файла {db}")
        return 1
    conn = sqlite3.connect(str(db))
    grep = ns.grep.lower()

    print(f"=== event_memories: npc={ns.npc} ===")
    rows = _rows(conn, "SELECT * FROM event_memories WHERE npc_id = ? ORDER BY rowid DESC LIMIT ?", (ns.npc, ns.limit))
    for r in rows:
        blob = json.dumps(r, ensure_ascii=False)
        if grep and grep not in blob.lower():
            continue
        summary = str(r.get("summary", ""))[:160]
        print(
            f"  day={r.get('day')} imp={r.get('importance')} stage={r.get('stage')} "
            f"type={r.get('event_type')} target={r.get('target_id')} :: {summary}"
        )

    print(f"=== memory_crystals: npc={ns.npc} ===")
    rows = _rows(conn, "SELECT * FROM memory_crystals ORDER BY rowid DESC LIMIT ?", (ns.limit * 2,))
    for r in rows:
        blob = json.dumps(r, ensure_ascii=False).lower()
        if ns.npc not in blob:
            continue
        if grep and grep not in blob:
            continue
        print("  " + json.dumps(r, ensure_ascii=False)[:260])

    print("=== entries (LayeredMemory) ===")
    rows = _rows(conn, "SELECT * FROM entries ORDER BY rowid DESC LIMIT ?", (ns.limit * 4,))
    for r in rows:
        blob = json.dumps(r, ensure_ascii=False).lower()
        if ns.npc not in blob:
            continue
        if grep and grep not in blob:
            continue
        print("  " + json.dumps(r, ensure_ascii=False)[:260])

    conn.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
