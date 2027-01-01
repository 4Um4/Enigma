from __future__ import annotations

# backend/app/services/memory/sqlite_store.py
"""
Этап 11 — SqliteMemoryStore: SQLite backend для памяти.

Тот же интерфейс что JsonMemoryStore (append/recent) — drop-in замена.
Дополнительно: структурированная таблица event_memories для поиска по полям.

Закон 4.2.1: SQLite = runtime truth. Atomic commit.

path: backend/app/services/memory/sqlite_store.py
Назначение: SQLite backend для памяти — drop-in замена JsonMemoryStore с расширенным API для EventMemory
Зависимости: sqlite3, json, pathlib, typing
Основные сущности: SqliteMemoryStore
"""


import hashlib
import json
import logging
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Tuple
from uuid import uuid4

logger = logging.getLogger(__name__)


class _SafeEncoder(json.JSONEncoder):
    """Совместимость с JsonMemoryStore — сериализация dataclass/pydantic."""

    def default(self, o: Any) -> Any:
        import dataclasses

        if dataclasses.is_dataclass(o) and not isinstance(o, type):
            return dataclasses.asdict(o)
        if hasattr(o, "model_dump"):
            return o.model_dump()
        if hasattr(o, "dict"):
            return o.dict()
        if isinstance(o, set):
            return list(o)
        return str(o)


class SqliteMemoryStore:
    """SQLite backend — замена JsonMemoryStore с расширенным API.

    Интерфейс совместимости:
        append(collection, payload) -> str
        recent(collection, limit) -> List[Dict]
    """

    def __init__(self, db_path: str | Path = "data/enigma_memory.db") -> None:
        self._db_path = str(db_path)
        Path(self._db_path).parent.mkdir(parents=True, exist_ok=True)
        # S210 (P0 L1): connection общий между потоками (check_same_thread=False)
        # — доступ обязан сериализоваться. Без Lock: гонка in_transaction→commit
        # ("cannot commit - no transaction is active", TOCTOU).
        self._lock = threading.RLock()
        self._conn = self._connect()
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        # uvicorn обслуживает запросы в разных потоках — соединение
        # создаётся при старте, используется из worker-потоков
        conn = sqlite3.connect(self._db_path, check_same_thread=False)
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys=ON")
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self) -> None:
        # ДВОЙНАЯ КОПИЯ DDL: этот CREATE-набор и v1-миграция MigrationRunner
        # (ADR-O-426) обязаны оставаться в паритете — замок: тест T1
        # (test_migration_runner, сравнение множеств таблиц/индексов/колонок).
        # Меняешь схему здесь → зеркальная правка DDL + НОВАЯ миграция там.
        cur = self._conn.cursor()
        # Generic entries — совместимость с JsonMemoryStore
        cur.execute("""
            CREATE TABLE IF NOT EXISTS entries (
                id TEXT PRIMARY KEY,
                collection TEXT NOT NULL,
                timestamp TEXT NOT NULL,
                payload_json TEXT NOT NULL
            )
        """)
        cur.execute("""
            CREATE INDEX IF NOT EXISTS idx_entries_collection
            ON entries(collection, timestamp DESC)
        """)
        # KV-хранилище state-коллекций — контракт JsonMemoryStore.save_state/load_state.
        # Одна строка на коллекцию (identity_cache и другие state-кэши).
        cur.execute("""
            CREATE TABLE IF NOT EXISTS state_collections (
                collection TEXT PRIMARY KEY,
                payload_json TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
        """)
        # EMRL E1.2: кристаллы смысла — LTM-знания NPC. PK = триплет +
        # origin_reference (два одинаковых триплета от разных источников —
        # ДВЕ записи, анти-каннибализация урока 9.6).
        cur.execute("""
            CREATE TABLE IF NOT EXISTS memory_crystals (
                campaign_id TEXT NOT NULL,
                owner_id TEXT NOT NULL,
                subject TEXT NOT NULL,
                predicate TEXT NOT NULL,
                origin_reference TEXT NOT NULL,
                object TEXT NOT NULL,
                source TEXT NOT NULL,
                related_episodes_json TEXT DEFAULT '[]',
                confidence REAL DEFAULT 0.5,
                retrieval_strength REAL DEFAULT 0.5,
                emotional_weight REAL DEFAULT 0.0,
                last_reinforced INTEGER DEFAULT 0,
                times_recalled INTEGER DEFAULT 0,
                PRIMARY KEY (campaign_id, owner_id, subject, predicate, origin_reference)
            )
        """)
        # EMRL E1.0: проекции интерпретации над EventMemory (не SSOT).
        # PK = (campaign, owner, content_reference, source_id): trace_id.
        # E1: заполняется только diagnostic-резолвером; production-дельты — E2.
        cur.execute("""
            CREATE TABLE IF NOT EXISTS experience_traces (
                campaign_id TEXT NOT NULL,
                owner_id TEXT NOT NULL,
                content_reference TEXT NOT NULL,
                source_id TEXT NOT NULL,
                source_type TEXT NOT NULL,
                actor_id TEXT NOT NULL,
                meaning_json TEXT,
                valence REAL DEFAULT 0.0,
                arousal REAL DEFAULT 0.0,
                novelty REAL DEFAULT 0.0,
                personal_relevance REAL DEFAULT 0.0,
                social_relevance REAL DEFAULT 0.0,
                identity_relevance REAL DEFAULT 0.0,
                belief_relevance REAL DEFAULT 0.0,
                confidence REAL DEFAULT 0.5,
                retrieval_strength REAL DEFAULT 0.5,
                timestamp INTEGER DEFAULT 0,
                diagnostic INTEGER DEFAULT 0,
                applied_consumers_json TEXT DEFAULT '[]',
                PRIMARY KEY (campaign_id, owner_id, content_reference, source_id)
            )
        """)
        # Структурированные EventMemory — для поиска по полям (Этап 11.2)
        cur.execute("""
            CREATE TABLE IF NOT EXISTS event_memories (
                id TEXT PRIMARY KEY,
                npc_id TEXT NOT NULL,
                campaign_id TEXT NOT NULL,
                event_type TEXT NOT NULL,
                target_id TEXT DEFAULT '',
                emotion_tag TEXT DEFAULT '',
                summary TEXT DEFAULT '',
                day INTEGER DEFAULT 0,
                importance REAL DEFAULT 0.0,
                accessibility REAL DEFAULT 1.0,
                clarity REAL DEFAULT 1.0,
                confidence REAL DEFAULT 1.0,
                decay_rate REAL DEFAULT 0.05,
                stage TEXT DEFAULT 'FRESH',
                sequence_id INTEGER DEFAULT 0,
                tags_json TEXT DEFAULT '[]',
                is_secret INTEGER DEFAULT 0,
                known_by_json TEXT DEFAULT '[]',
                hidden_from_json TEXT DEFAULT '[]',
                fulfilled INTEGER DEFAULT 0,
                contract_ref TEXT DEFAULT '',
                is_compressed INTEGER DEFAULT 0,
                compressed_from_json TEXT DEFAULT '[]',
                secret_id TEXT DEFAULT NULL,
                event_id TEXT DEFAULT '',
                tick INTEGER DEFAULT 0,
                participants_json TEXT DEFAULT '[]',
                importance_original REAL DEFAULT 0.0,
                emotion_peak REAL DEFAULT 0.0,
                emotion_dominant TEXT DEFAULT '',
                occurrence_count INTEGER DEFAULT 1,
                rel_snapshot_json TEXT DEFAULT '[]',
                provenance TEXT DEFAULT 'unknown',
                perspective TEXT DEFAULT '',
                created_at TEXT NOT NULL,
                related_claim_ids_json TEXT DEFAULT '[]',
                last_decay_day INTEGER
            )
        """)
        cur.execute("""
            CREATE INDEX IF NOT EXISTS idx_event_memories_npc
            ON event_memories(campaign_id, npc_id, importance DESC)
        """)
        cur.execute("""
            CREATE INDEX IF NOT EXISTS idx_event_memories_tags
            ON event_memories(campaign_id, npc_id, tags_json)
        """)
        # M1/P1 (ТЗ «Таверна тайн»): колонка secret_id. Свежие БД рождаются
        # сразу в v2 (inline в CREATE выше). Миграция ЖИВЫХ легаси-БД v1→v2
        # — единый версионный путь: MigrationRunner (ADR-O-426, миграция
        # 1→2), ad-hoc ALTER-гвард удалён. Индекс — идемпотентный.
        cur.execute("""
            CREATE INDEX IF NOT EXISTS idx_event_memories_secret
            ON event_memories(campaign_id, secret_id)
        """)
        self._conn.commit()

    # ── Совместимость с JsonMemoryStore ──────────────────────────────

    def append(self, collection: str, payload: Dict[str, Any]) -> str:
        entry_id = str(uuid4())
        timestamp = datetime.now(timezone.utc).isoformat()
        payload_json = json.dumps(payload, ensure_ascii=False, cls=_SafeEncoder)
        try:
            # S210 (P0 L1): execute+commit — атомарная пара под Lock;
            # rollback в except — тоже операция соединения, под Lock
            with self._lock:
                self._conn.execute(
                    "INSERT INTO entries (id, collection, timestamp, payload_json) VALUES (?, ?, ?, ?)",
                    (entry_id, collection, timestamp, payload_json),
                )
                self._conn.commit()
        except sqlite3.Error as e:
            logger.error(f"[SQLITE] append to {collection} failed: {e}")
            with self._lock:
                self._conn.rollback()
        return entry_id

    def recent(self, collection: str, limit: int = 25) -> List[Dict[str, Any]]:
        try:
            # S210: чтение по общему соединению — под Lock
            with self._lock:
                rows = self._conn.execute(
                    "SELECT id, timestamp, payload_json FROM entries WHERE collection = ? ORDER BY timestamp DESC LIMIT ?",
                    (collection, limit),
                ).fetchall()
            result = []
            for row in rows:
                entry = json.loads(row["payload_json"])
                entry["id"] = row["id"]
                entry["timestamp"] = row["timestamp"]
                result.append(entry)
            return result
        except (sqlite3.Error, json.JSONDecodeError) as e:
            logger.error(f"[SQLITE] recent from {collection} failed: {e}")
            return []

    def save_state(self, collection: str, payload: Dict[str, Any]) -> None:
        """Перезаписывает состояние коллекции (контракт JsonMemoryStore).

        KV-семантика: одна строка на коллекцию, INSERT OR REPLACE.
        Сбой логируется и не поднимается — паритет с JSON-стором:
        identity_cache не должен убивать тик (L4: громкость = лог).
        """
        try:
            payload_json = json.dumps(payload, ensure_ascii=False, cls=_SafeEncoder)
        except TypeError as e:
            logger.error(f"[SQLITE] save_state serialize {collection} failed: {e}")
            return
        try:
            with self._lock:
                self._conn.execute(
                    """INSERT OR REPLACE INTO state_collections
                       (collection, payload_json, updated_at) VALUES (?, ?, ?)""",
                    (collection, payload_json, datetime.now(timezone.utc).isoformat()),
                )
                self._conn.commit()
        except sqlite3.Error as e:
            logger.error(f"[SQLITE] save_state to {collection} failed: {e}")
            with self._lock:
                self._conn.rollback()

    def load_state(self, collection: str) -> Dict[str, Any]:
        """Загружает состояние коллекции. {} если записи нет (контракт JsonMemoryStore)."""
        try:
            with self._lock:
                row = self._conn.execute(
                    "SELECT payload_json FROM state_collections WHERE collection = ?",
                    (collection,),
                ).fetchone()
            if row is None:
                return {}
            loaded = json.loads(row["payload_json"])
            return loaded if isinstance(loaded, dict) else {}
        except (sqlite3.Error, json.JSONDecodeError) as e:
            logger.error(f"[SQLITE] load_state from {collection} failed: {e}")
            return {}

    def save_trace(self, campaign_id: str, trace: Any) -> None:
        """EMRL E1.0: upsert проекции трейса. PK стабилен (trace_id).

        roadmap: Ф8 (эпик MEM, ТЗ P1.9) - в production не вызывается
        (только тесты); решение - подключить точку вызова или удалить - в Ф8.
        """
        import json as _json

        try:
            with self._lock:
                # §1.1: смысл трейса сериализуется явной веткой (None = у
                # трейса нет meaning — легальное состояние, не тихий отказ).
                _meaning_json: str | None = None
                if trace.meaning is not None:
                    _meaning_json = _json.dumps(trace.meaning, ensure_ascii=False)
                self._conn.execute(
                    """INSERT OR REPLACE INTO experience_traces
                       (campaign_id, owner_id, content_reference, source_id,
                        source_type, actor_id, meaning_json, valence, arousal,
                        novelty, personal_relevance, social_relevance,
                        identity_relevance, belief_relevance, confidence,
                        retrieval_strength, timestamp, diagnostic,
                        applied_consumers_json)
                       VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (
                        campaign_id,
                        trace.owner_id,
                        trace.content_reference,
                        trace.source_id,
                        trace.source_type.value,
                        trace.actor_id,
                        _meaning_json,
                        max(-1.0, min(1.0, trace.valence)),
                        max(0.0, min(1.0, trace.arousal)),
                        max(0.0, min(1.0, trace.novelty)),
                        max(0.0, min(1.0, trace.personal_relevance)),
                        max(0.0, min(1.0, trace.social_relevance)),
                        max(0.0, min(1.0, trace.identity_relevance)),
                        max(0.0, min(1.0, trace.belief_relevance)),
                        max(0.0, min(1.0, trace.confidence)),
                        max(0.0, min(1.0, trace.retrieval_strength)),
                        int(trace.timestamp),
                        int(trace.diagnostic),
                        _json.dumps(list(trace.applied_consumers)),
                    ),
                )
                self._conn.commit()
        except sqlite3.Error as e:
            logger.error(f"[SQLITE] save_trace failed: {e}")
            with self._lock:
                self._conn.rollback()

    def load_traces(self, campaign_id: str, owner_id: str) -> List[Dict[str, Any]]:
        """EMRL E1.0: все трейсы NPC кампании (проекции, не SSOT).

        roadmap: Ф8 (эпик MEM, ТЗ P1.9) - в production не вызывается.
        """
        import json as _json

        try:
            with self._lock:
                rows = self._conn.execute(
                    "SELECT * FROM experience_traces WHERE campaign_id = ? AND owner_id = ?",
                    (campaign_id, owner_id),
                ).fetchall()
            result: List[Dict[str, Any]] = []
            for row in rows:
                d = dict(row)
                # §1.1: пустой/отсутствующий meaning_json — явная ветка None
                # (ключ при пустом значении остаётся в dict — как и раньше).
                _meaning_raw = d.get("meaning_json")
                if _meaning_raw:
                    d["meaning"] = _json.loads(d.pop("meaning_json"))
                else:
                    d["meaning"] = None
                d["applied_consumers"] = tuple(_json.loads(d.pop("applied_consumers_json")))
                d["diagnostic"] = bool(d["diagnostic"])
                result.append(d)
            return result
        except (sqlite3.Error, _json.JSONDecodeError) as e:
            logger.error(f"[SQLITE] load_traces failed: {e}")
            return []

    def save_crystal(self, campaign_id: str, crystal: Any) -> None:
        """EMRL E1.2: upsert кристалла. PK стабилен (триплет+origin).

        roadmap: Ф8 (эпик MEM, ТЗ P1.9) - в production не вызывается
        (только тесты); решение - подключить точку вызова или удалить - в Ф8.
        """
        import json as _json

        try:
            with self._lock:
                self._conn.execute(
                    """INSERT OR REPLACE INTO memory_crystals
                       (campaign_id, owner_id, subject, predicate,
                        origin_reference, object, source,
                        related_episodes_json, confidence,
                        retrieval_strength, emotional_weight,
                        last_reinforced, times_recalled)
                       VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (
                        campaign_id,
                        crystal.owner_id,
                        crystal.subject,
                        crystal.predicate,
                        crystal.origin_reference,
                        crystal.object,
                        crystal.source,
                        _json.dumps(list(crystal.related_episodes)),
                        max(0.0, min(1.0, crystal.confidence)),
                        max(0.0, min(1.0, crystal.retrieval_strength)),
                        max(-1.0, min(1.0, crystal.emotional_weight)),
                        int(crystal.last_reinforced),
                        int(crystal.times_recalled),
                    ),
                )
                self._conn.commit()
        except sqlite3.Error as e:
            logger.error(f"[SQLITE] save_crystal failed: {e}")
            with self._lock:
                self._conn.rollback()

    def load_crystals(self, campaign_id: str, owner_id: str) -> List[Dict[str, Any]]:
        """EMRL E1.2: все кристаллы NPC кампании.

        roadmap: Ф8 (эпик MEM, ТЗ P1.9) - в production не вызывается.
        """
        import json as _json

        try:
            with self._lock:
                rows = self._conn.execute(
                    "SELECT * FROM memory_crystals WHERE campaign_id = ? AND owner_id = ?",
                    (campaign_id, owner_id),
                ).fetchall()
            result: List[Dict[str, Any]] = []
            for row in rows:
                d = dict(row)
                d["related_episodes"] = tuple(_json.loads(d.pop("related_episodes_json")))
                result.append(d)
            return result
        except (sqlite3.Error, _json.JSONDecodeError) as e:
            logger.error(f"[SQLITE] load_crystals failed: {e}")
            return []

    # ── EventMemory — структурированное API ───────────────────────────

    def save_event_memory(
        self,
        mem_id: str,
        campaign_id: str,
        mem_data: Any,
    ) -> None:
        """Сохраняет EventMemory в структурированную таблицу."""
        import dataclasses

        # Если передали dataclass — сериализуем
        if dataclasses.is_dataclass(mem_data) and not isinstance(mem_data, type):
            d = dataclasses.asdict(mem_data)
        else:
            d = mem_data

        tags = d.get("tags", ())
        known_by = d.get("known_by", ())
        hidden_from = d.get("hidden_from", ())
        compressed_from = d.get("compressed_from", ())

        try:
            # S210: execute+commit — атомарная пара под Lock
            with self._lock:
                self._conn.execute(
                    """INSERT OR REPLACE INTO event_memories (
                        id, npc_id, campaign_id, event_type, target_id, emotion_tag,
                        summary, day, importance, accessibility, clarity, confidence,
                        decay_rate, stage, sequence_id, tags_json, is_secret,
                        known_by_json, hidden_from_json, fulfilled, contract_ref,
                        is_compressed, compressed_from_json, secret_id, created_at,
                        related_claim_ids_json, tick, provenance, event_id, last_decay_day, perspective
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        mem_id,
                        d.get("npc_id", ""),
                        campaign_id,
                        d.get("event_type", ""),
                        d.get("target_id", ""),
                        d.get("emotion_tag", ""),
                        d.get("summary", ""),
                        d.get("day", 0),
                        d.get("importance", 0.0),
                        d.get("accessibility", 1.0),
                        d.get("clarity", 1.0),
                        d.get("confidence", 1.0),
                        d.get("decay_rate", 0.05),
                        d.get("stage", "FRESH"),
                        d.get("sequence_id", 0),
                        json.dumps(list(tags)),
                        int(d.get("is_secret", False)),
                        json.dumps(list(known_by)),
                        json.dumps(list(hidden_from)),
                        int(d.get("fulfilled", False)),
                        d.get("contract_ref", ""),
                        int(d.get("is_compressed", False)),
                        json.dumps(list(compressed_from)),
                        d.get("secret_id"),
                        datetime.now(timezone.utc).isoformat(),
                        json.dumps(list(d.get("related_claim_ids", ()))),
                        d.get("tick", 0),
                        d.get("provenance", "unknown"),
                        d.get("event_id", ""),
                        d.get("last_decay_day"),
                        d.get("perspective", ""),
                    ),
                )
                self._conn.commit()
        except (sqlite3.Error, json.JSONDecodeError, TypeError) as e:
            logger.error(f"[SQLITE] save_event_memory failed: {e}")
            with self._lock:
                self._conn.rollback()

    def load_event_memories(
        self,
        campaign_id: str,
        npc_id: str,
    ) -> List[Dict[str, Any]]:
        """Загружает все EventMemory для NPC из SQLite."""
        try:
            # S210: чтение по общему соединению — под Lock
            with self._lock:
                rows = self._conn.execute(
                    """SELECT * FROM event_memories
                       WHERE campaign_id = ? AND npc_id = ?
                       ORDER BY importance DESC""",
                    (campaign_id, npc_id),
                ).fetchall()
            result = []
            for row in rows:
                d = dict(row)
                d["tags"] = tuple(json.loads(d.pop("tags_json")))
                d["known_by"] = tuple(json.loads(d.pop("known_by_json")))
                d["hidden_from"] = tuple(json.loads(d.pop("hidden_from_json")))
                d["compressed_from"] = tuple(json.loads(d.pop("compressed_from_json")))
                # 4.2 (NL-1/MEM-1): storage-only колонки не входят в EventMemory;
                # вырезаем, чтобы EventMemory(**d) не падал и не терял записи.
                # 4.3/ЭТАП-4: tick и provenance — теперь поля EventMemory
                # (см. модель), из storage-only убраны.
                for _storage_only in (
                    "participants_json", "importance_original",
                    "emotion_peak", "emotion_dominant", "occurrence_count",
                    "rel_snapshot_json",
                ):
                    d.pop(_storage_only, None)
                # 4.3/ЭТАП-3 (A14): related_claim_ids — мост к линиям утверждений
                # (ТЗ 4.3); модель EventMemory расширена полем related_claim_ids.
                _rci = d.pop("related_claim_ids_json", "[]")
                d["related_claim_ids"] = tuple(json.loads(_rci or "[]"))
                d["is_secret"] = bool(d["is_secret"])
                d["fulfilled"] = bool(d["fulfilled"])
                d["is_compressed"] = bool(d["is_compressed"])
                result.append(d)
            return result
        except (sqlite3.Error, json.JSONDecodeError) as e:
            logger.error(f"[SQLITE] load_event_memories failed: {e}")
            return []

    def forgotten_event_ids(self, campaign_id: str) -> set:
        """Множество event_id записей кампании, дошедших до FORGOTTEN.

        MEM-D3 (рестарт-инвариант «забытое не воскресает»): read-only —
        источник истины остаётся этой таблицей; потребители (purge
        JSON-носителя narrative_cache) ничего не пишут.
        Записи без event_id (legacy-сеялки) не возвращаются — их
        забывание через этот признак не отслеживается.
        """
        try:
            with self._lock:
                rows = self._conn.execute(
                    """SELECT event_id FROM event_memories
                       WHERE campaign_id = ? AND stage = 'forgotten' AND event_id != ''""",
                    (campaign_id,),
                ).fetchall()
            return {str(r["event_id"]) for r in rows}
        except sqlite3.Error as e:
            logger.error(f"[SQLITE] forgotten_event_ids failed: {e}")
            return set()

    def save_event_memories_batch(
        self,
        campaign_id: str,
        npc_id: str,
        memories: List[Dict[str, Any]],
    ) -> None:
        """Atomic commit: все записи NPC за тик — одна транзакция (Закон 4.2.1)."""
        try:
            # S210: весь батч — одна транзакция под Lock: чужой commit
            # посреди цикла разорвал бы атомарность (Закон 4.2.1)
            with self._lock:
                for i, d in enumerate(memories):
                    # Закон 4.2.1: Откат всей транзакции при невалидных данных (None вместо dict)
                    if not isinstance(d, dict):
                        raise TypeError(f"Invalid memory data: expected dict, got {type(d)}")
                    event_id = str(d.get("event_id", "") or "")
                    if event_id:
                        digest = hashlib.md5(str(d.get("summary", "")).encode("utf-8")).hexdigest()[:12]
                        mem_id = f"{event_id}:{npc_id}:{digest}"
                    else:
                        mem_id = f"{npc_id}_seq_{d.get('sequence_id', i)}_{i}"
                    tags = d.get("tags", ())
                    known_by = d.get("known_by", ())
                    hidden_from = d.get("hidden_from", ())
                    compressed_from = d.get("compressed_from", ())
                    self._conn.execute(
                        # 4.2 (вердикт Мастера): DO UPDATE вместо OR REPLACE —
                        # REPLACE удаляет конфликтующую строку и вставляет новую,
                        # стирая незаписанные storage-only колонки (бэкфилл v3
                        # прожил бы до первого сохранения). Обновляются ТОЛЬКО
                        # 24 легаси-колонки; 9 новых — сохраняются при конфликте.
                        """INSERT INTO event_memories (
                            id, npc_id, campaign_id, event_type, target_id, emotion_tag,
                            summary, day, importance, accessibility, clarity, confidence,
                            decay_rate, stage, sequence_id, tags_json, is_secret,
                            known_by_json, hidden_from_json, fulfilled, contract_ref,
                            is_compressed, compressed_from_json, secret_id, created_at,
                            related_claim_ids_json, tick, provenance, event_id, last_decay_day, perspective
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        ON CONFLICT(id) DO UPDATE SET
                            npc_id=excluded.npc_id, campaign_id=excluded.campaign_id,
                            event_type=excluded.event_type, target_id=excluded.target_id,
                            emotion_tag=excluded.emotion_tag, summary=excluded.summary,
                            day=excluded.day, importance=excluded.importance,
                            accessibility=excluded.accessibility, clarity=excluded.clarity,
                            confidence=excluded.confidence, decay_rate=excluded.decay_rate,
                            stage=excluded.stage, sequence_id=excluded.sequence_id,
                            tags_json=excluded.tags_json, is_secret=excluded.is_secret,
                            known_by_json=excluded.known_by_json, hidden_from_json=excluded.hidden_from_json,
                            fulfilled=excluded.fulfilled, contract_ref=excluded.contract_ref,
                            is_compressed=excluded.is_compressed, compressed_from_json=excluded.compressed_from_json,
                            secret_id=excluded.secret_id, created_at=excluded.created_at,
                            related_claim_ids_json=excluded.related_claim_ids_json,
                            tick=excluded.tick, provenance=excluded.provenance,
                            event_id=excluded.event_id,
                            perspective=excluded.perspective,
                            last_decay_day=excluded.last_decay_day""",
                        (
                            mem_id,
                            npc_id,
                            campaign_id,
                            d.get("event_type", ""),
                            d.get("target_id", ""),
                            d.get("emotion_tag", ""),
                            d.get("summary", ""),
                            d.get("day", 0),
                            d.get("importance", 0.0),
                            d.get("accessibility", 1.0),
                            d.get("clarity", 1.0),
                            d.get("confidence", 1.0),
                            d.get("decay_rate", 0.05),
                            d.get("stage", "FRESH"),
                            d.get("sequence_id", 0),
                            json.dumps(list(tags)),
                            int(d.get("is_secret", False)),
                            json.dumps(list(known_by)),
                            json.dumps(list(hidden_from)),
                            int(d.get("fulfilled", False)),
                            d.get("contract_ref", ""),
                            int(d.get("is_compressed", False)),
                            json.dumps(list(compressed_from)),
                            d.get("secret_id"),
                            datetime.now(timezone.utc).isoformat(),
                            json.dumps(list(d.get("related_claim_ids", ()))),
                            d.get("tick", 0),
                            d.get("provenance", "unknown"),
                            d.get("event_id", ""),
                            d.get("last_decay_day"),
                            d.get("perspective", ""),
                        ),
                    )
                self._conn.commit()
        except (sqlite3.Error, json.JSONDecodeError, TypeError) as e:
            logger.error(f"[SQLITE] batch save failed for {npc_id}: {e}")
            with self._lock:
                self._conn.rollback()

    def delete_campaign(self, campaign_id: str) -> int:
        """Удаляет все записи кампании из обеих таблиц.
        Вызывается из new_game() для полной очистки памяти."""
        # S210: каскад из четырёх DELETE + commit — под Lock (атомарность пары)
        # P0-4/P0-5: memory_crystals + experience_traces — точный campaign_id,
        # в той же транзакции, что event_memories + entries (атомарность reset).
        with self._lock:
            cur = self._conn.cursor()
            cur.execute("DELETE FROM memory_crystals WHERE campaign_id = ?", (campaign_id,))
            deleted_crystals = cur.rowcount
            cur.execute("DELETE FROM experience_traces WHERE campaign_id = ?", (campaign_id,))
            deleted_traces = cur.rowcount
            cur.execute("DELETE FROM event_memories WHERE campaign_id = ?", (campaign_id,))
            deleted_events = cur.rowcount
            # RESET-COVERAGE (FIX-R1, вердикт Мастера: new_game обнуляет память
            # НПС полностью): L1-хроника + архив живут в этой же БД, но раньше
            # НЕ удалялись — накапливались между забегами (кейс: 38697+7994
            # строк вчерашних сессий просачивались в контекст чистого мира,
            # слух 'Дав12 напал' на тике 29 новой игры).
            # A2 (ТЗ V.0.5.4.8.1): l1_* — ленивые расширения, DDL принадлежит
            # L1Chronicle (l1_chronicle.py). На свежей БД таблиц может не быть:
            # отсутствующая таблица = 0 строк; CREATE здесь не навязываем
            # (один владелец DDL, INV-SQLITE-REGISTRY).
            existing = {
                row[0]
                for row in cur.execute(
                    "SELECT name FROM sqlite_master WHERE type='table' "
                    "AND name IN ('l1_chronicle_events', 'l1_chronicle_archive')"
                ).fetchall()
            }
            if "l1_chronicle_events" in existing:
                cur.execute("DELETE FROM l1_chronicle_events WHERE campaign_id = ?", (campaign_id,))
                deleted_chronicle = cur.rowcount
            else:
                deleted_chronicle = 0
                logger.debug("[SQLITE] delete_campaign: l1_chronicle_events отсутствует (свежая БД) — пропущено")
            if "l1_chronicle_archive" in existing:
                cur.execute("DELETE FROM l1_chronicle_archive WHERE campaign_id = ?", (campaign_id,))
                deleted_archive = cur.rowcount
            else:
                deleted_archive = 0
                logger.debug("[SQLITE] delete_campaign: l1_chronicle_archive отсутствует (свежая БД) — пропущено")
            # P0-X2: точное совпадение коллекций (было LIKE %cid% — cross-campaign
            # deletion: 'campaign_canon_abc' убивал 'campaign_canon_abc_old',
            # 'campaign_canon_abcd', 'playthrough_X_abc_suffix' и т.п.).
            # world_canon_{wid} — world-scoped, не per-campaign → не трогаем.
            cur.execute(
                "DELETE FROM entries WHERE collection IN (?, ?, ?)",
                (
                    f"campaign_canon_{campaign_id}",
                    f"playthrough_{campaign_id}",
                    f"npc_memory_{campaign_id}",
                ),
            )
            deleted_entries = cur.rowcount
            logger.debug(
                f"[SQLITE] delete_campaign {campaign_id}: "
                f"crystals={deleted_crystals}, traces={deleted_traces}, "
                f"events={deleted_events}, entries={deleted_entries}, "
                f"chronicle={deleted_chronicle}, archive={deleted_archive}"
            )
            self._conn.commit()
            return deleted_events + deleted_entries + deleted_chronicle + deleted_archive

    def execute(self, sql: str, params: Tuple[Any, ...] = ()) -> int:
        """
        PUBLIC API: Выполняет произвольный SQL-запрос (INSERT/UPDATE/DELETE)
        и коммитит. Возвращает lastrowid или количество затронутых строк.
        Используется сервисами, владеющими своей схемой (например, L1Chronicle).
        """
        # FIX: Явный commit только если транзакция действительно активна.
        if self._conn is None:
            raise RuntimeError("SQLite connection is not initialized.")
        # S210 (P0 L1): проверка in_transaction и commit() — атомарная пара
        # под Lock; иначе другой поток закрывает транзакцию в окне между ними.
        with self._lock:
            cur = self._conn.cursor()
            cur.execute(sql, params)
            if self._conn.in_transaction:
                self._conn.commit()
            return cur.lastrowid or cur.rowcount

    def query(self, sql: str, params: Tuple[Any, ...] = ()) -> List[Dict[str, Any]]:
        """
        PUBLIC API: Выполняет SELECT запрос и возвращает список словарей.
        row_factory уже настроен на sqlite3.Row в _connect().
        """
        with self._lock:
            cur = self._conn.cursor()
            cur.execute(sql, params)
            return [dict(row) for row in cur.fetchall()]

    def close(self) -> None:
        if self._conn:
            self._conn.close()
            self._conn = None  # type: ignore[assignment]
