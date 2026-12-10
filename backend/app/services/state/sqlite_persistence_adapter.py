"""
Файл: backend/app/services/state/world_diff_builder.py
Назначение: Сборка WorldStateDiff из всех трекеров.
Зависимости: typing, app.models., app.services.
"""

from __future__ import annotations

# backend/app/services/state/sqlite_persistence_adapter.py
"""
SqlitePersistenceAdapter — SQLite реализация PersistencePort.

Устав 4.2.1: SQLite = runtime truth. Atomic commit. Всё или ничего.
JSON файлы = export для человека, не runtime truth.

Принцип: key-value хранилище JSON blob'ов в SQLite.
Ключи: scene:{campaign_id}, runtime:{session_id}, npcs:{campaign_id}

path: /backend/app/services/state/sqlite_persistence_adapter.py
Назначение: SQLite реализация PersistencePort с атомарным коммитом (Устав 4.2.1)
Зависимости: sqlite3 (stdlib), persistence_port, json, logging
Основные сущности: SqlitePersistenceAdapter
"""


import json
import logging
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Union, cast

from app.services.state.persistence_port import PersistencePort

logger = logging.getLogger(__name__)


class SqlitePersistenceAdapter(PersistencePort):
    """
    SQLite реализация порта сохранения.

    Каждая операция save_* — отдельный INSERT OR REPLACE.
    atomic_commit — атомарная транзакция (сцена + NPC runtime + events вместе).
    """

    def __init__(self, db_path: Path) -> None:
        self._db_path = db_path
        self._conn: Optional[sqlite3.Connection] = None
        self._lock = threading.RLock()
        # S268-ЭСКАЛАЦИЯ3: read-кэш load_all_scenes (см. load_all_scenes);
        # инвалидируется бампом _cache_gen в atomic_commit/atomic_commit_all
        self._all_scenes_cache: Dict[str, tuple] = {}
        self._cache_gen: int = 0
        self._init_db()

    def _get_conn(self) -> sqlite3.Connection:
        """Ленивое подключение — не держим соединение при импорте."""
        if self._conn is None:
            self._conn = sqlite3.connect(
                str(self._db_path),
                check_same_thread=False,
                isolation_level="IMMEDIATE",  # немедленная блокировка на запись
            )
            # WAL mode — читатели не блокируют писателей
            self._conn.execute("PRAGMA journal_mode=WAL")
            # S268-ЭНДУРАНС: fsync-на-коммит → NORMAL (WAL-семантика:
            # атомарность против краша процесса сохранена; риск только
            # при отключении питания ОС). 8.5 fsync/тик → 0.
            self._conn.execute("PRAGMA synchronous=NORMAL")
            self._conn.execute("PRAGMA foreign_keys=ON")
        return self._conn

    def _init_db(self) -> None:
        """Создаёт таблицу если не существует."""
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = self._get_conn()
        conn.execute("""
            CREATE TABLE IF NOT EXISTS state_kv (
                key         TEXT PRIMARY KEY,
                value       TEXT NOT NULL,
                updated_at  TEXT NOT NULL
            )
        """)
        conn.commit()
        logger.debug(f"[SQLITE_PERSISTENCE] Инициализирован: {self._db_path}")

    def _upsert(self, key: str, value: Union[Dict[str, Any], List[Dict[str, Any]]]) -> None:
        """INSERT OR REPLACE одной записью."""
        with self._lock:
            conn = self._get_conn()
            conn.execute(
                "INSERT OR REPLACE INTO state_kv (key, value, updated_at) VALUES (?, ?, ?)",
                (
                    key,
                    json.dumps(
                        value,
                        ensure_ascii=False,
                        default=lambda o: list(o) if isinstance(o, set) else str(o),
                    ),
                    datetime.now(timezone.utc).isoformat(),  # §15.2: Persistence metadata (updated_at)
                ),
            )

    def _select(self, key: str) -> Any:
        """SELECT одной записи. None если не найдена. Может вернуть dict или list.
        S268-урок №8 (повтор): read-кэш _select с прямой ссылкой давал
        порчу потребителями-мутаторами (канон MISMATCH a20ea79f/a7649364).
        Deep-copy-возврат = дорог; прямой = опасен. Оставлено БЕЗ кэша
        до Epoch-финала (решение по измеренному отказу)."""
        with self._lock:
            conn = self._get_conn()
            row = conn.execute("SELECT value FROM state_kv WHERE key = ?", (key,)).fetchone()
        if row is None:
            return None
        try:
            return json.loads(row[0])
        except json.JSONDecodeError as e:
            logger.error(f"[SQLITE_PERSISTENCE] Ошибка парсинга JSON для ключа {key}: {e}")
            return None

    def save_scene(self, campaign_id: str, scene_state: Dict[str, Any]) -> None:
        """Сохраняет состояние сцены (с поддержкой location_id)."""
        with self._lock:
            try:
                # Дополнение Б: извлекаем location_id из scene_state, если есть
                _loc_id = scene_state.get("location_id", "default") if isinstance(scene_state, dict) else "default"
                self._upsert(f"scene:{campaign_id}:{_loc_id}", scene_state)
                self._get_conn().commit()
                # S268-ЭСКАЛАЦИЯ3: инвалидация read-кэша load_all_scenes
                self._cache_gen += 1
                logger.debug(f"[SQLITE_PERSISTENCE] Scene saved: {campaign_id}:{_loc_id}")
            except sqlite3.Error as e:
                logger.error(f"[SQLITE_PERSISTENCE] Error saving scene: {e}")
                self._get_conn().rollback()

    # НОВЫЕ МЕТОДЫ (Дополнение Б, п. Б.5.2)
    def save_scene_at(self, campaign_id: str, location_id: str, scene_state: Dict[str, Any]) -> None:
        """Сохраняет состояние конкретной локации."""
        with self._lock:
            try:
                self._upsert(f"scene:{campaign_id}:{location_id}", scene_state)
                self._get_conn().commit()
                # S268-ЭСКАЛАЦИЯ3: инвалидация read-кэша
                self._cache_gen += 1
            except sqlite3.Error as e:
                logger.error(f"[SQLITE_PERSISTENCE] Error saving scene_at: {e}")
                self._get_conn().rollback()

    def save_npcs(self, npc_dicts: List[Dict[str, Any]]) -> None:
        """Сохраняет NPC статические данные (legacy)."""
        with self._lock:
            try:
                self._upsert("npcs:major", npc_dicts)
                self._get_conn().commit()
                # S268-ЭСКАЛАЦИЯ3: инвалидация read-кэша
                self._cache_gen += 1
                logger.debug(f"[SQLITE_PERSISTENCE] NPCs saved: {len(npc_dicts)} records")
            except sqlite3.Error as e:
                logger.error(f"[SQLITE_PERSISTENCE] Error saving NPCs: {e}")
                self._get_conn().rollback()

    def save_npc_runtime(self, session_id: str, npc_dicts: List[Dict[str, Any]]) -> None:
        """Сохраняет runtime-состояние NPC в сессию."""
        if not session_id:
            logger.warning("[SQLITE_PERSISTENCE] save_npc_runtime без session_id — пропуск")
            return
        with self._lock:
            try:
                self._upsert(f"runtime:{session_id}", npc_dicts)
                self._get_conn().commit()
                # S268-ЭСКАЛАЦИЯ3: инвалидация read-кэша
                self._cache_gen += 1
                logger.debug(f"[SQLITE_PERSISTENCE] NPC runtime saved: {session_id} ({len(npc_dicts)} records)")
            except sqlite3.Error as e:
                logger.error(f"[SQLITE_PERSISTENCE] Error saving NPC runtime: {e}")
                self._get_conn().rollback()

    def delete_campaign(self, campaign_id: str) -> None:
        """Удаляет все данные кампании (scene + runtime) из SQLite.
        New Game: полная очистка persistence-слоя."""
        with self._lock:
            try:
                conn = self._get_conn()
                # BUG-FB-010 FIX: Удаляем все per-location rows (scene:{id}:{loc}, runtime:{id}:{loc})
                conn.execute(
                    "DELETE FROM state_kv WHERE key LIKE ?",
                    (f"scene:{campaign_id}:%",),
                )
                conn.execute(
                    "DELETE FROM state_kv WHERE key LIKE ?",
                    (f"runtime:{campaign_id}:%",),
                )
                # И точечные ключи (без суффикса локации)
                conn.execute(
                    "DELETE FROM state_kv WHERE key IN (?, ?, ?)",
                    (f"scene:{campaign_id}", f"runtime:{campaign_id}", f"events_tick:{campaign_id}"),
                )
                conn.commit()
                # S268-ЭСКАЛАЦИЯ3: инвалидация read-кэша (удаление сцен!)
                self._cache_gen += 1
                logger.info(f"[SQLITE_PERSISTENCE] Campaign deleted: {campaign_id}")
            except sqlite3.Error as e:
                logger.error(f"[SQLITE_PERSISTENCE] Error deleting campaign {campaign_id}: {e}")
                self._get_conn().rollback()

    def load_scene(self, campaign_id: str) -> Dict[str, Any] | None:
        """Дополнение Б: shim для legacy-кода. Возвращает "default" сцену, если она есть, иначе первую попавшуюся."""
        _default_scene = self._select(f"scene:{campaign_id}:default")
        if _default_scene:
            return cast(Dict[str, Any], _default_scene)

        # Ищем любую сцену этой кампании
        _all_scenes = self.load_all_scenes(campaign_id)
        if _all_scenes:
            return next(iter(_all_scenes.values()))
        return None

    def load_scene_at(self, campaign_id: str, location_id: str) -> Dict[str, Any] | None:
        """Загружает состояние конкретной локации."""
        return cast(Optional[Dict[str, Any]], self._select(f"scene:{campaign_id}:{location_id}"))

    def load_all_scenes(self, campaign_id: str) -> Dict[str, Dict[str, Any]]:
        """Загружает все локации кампании.
        S268-ЭСКАЛАЦИЯ3: read-кэш с инвалидацией ПО ЗАПИСИ того же
        адаптера (_upsert/atomic_commit_all бампят _cache_gen). Ничего
        «вроде одинакового»: каждый writer обязан инвалиждировать
        (единый файл — контракт замкнут). INV-SAVE-LOAD гейт."""
        with self._lock:
            try:
                _cached = self._all_scenes_cache.get(campaign_id)
                if _cached is not None and _cached[0] == self._cache_gen:
                    # Верхнеуровневая копия: вызывающий может мутировать
                    # возвращённый dict локаций (не трогая вложенные) —
                    # кэш не должен подставляться под чужие мутации.
                    return dict(_cached[1])
                _conn = self._get_conn()
                _cursor = _conn.cursor()
                _prefix = f"scene:{campaign_id}:%"
                _cursor.execute("SELECT key, value FROM state_kv WHERE key LIKE ?", (_prefix,))
                _rows = _cursor.fetchall()
                _result = {}
                for _key, _value in _rows:
                    _loc_id = _key.split(":")[-1]
                    _result[_loc_id] = json.loads(_value)
                self._all_scenes_cache[campaign_id] = (self._cache_gen, _result)
                return _result
            except Exception as e:
                logger.error(f"[SQLITE_PERSISTENCE] Error loading all scenes: {e}")
                return {}

    def load_npc_runtime(self, session_id: str) -> Optional[List[Dict[str, Any]]]:
        """Загружает runtime-состояние NPC из сессии."""
        if not session_id:
            return None
        data = self._select(f"runtime:{session_id}")
        if data is None:
            return None
        if isinstance(data, list):
            return data
        logger.warning(f"[SQLITE_PERSISTENCE] runtime:{session_id} не список, а {type(data)}")
        return None

    def atomic_commit(
        self,
        campaign_id: str,
        scene_state: Dict[str, Any],
        npc_states: Optional[List[Dict[str, Any]]] = None,
        events: Optional[List[Dict[str, Any]]] = None,
    ) -> bool:
        """Атомарный коммит: сцена + NPC runtime + events в одной транзакции.

        Устав 4.2.1: всё или ничего.
        Events сохраняются как JSON blob для аудита (ключ events_tick:{campaign_id}).
        """
        with self._lock:
            conn = self._get_conn()
            try:
                # BUG-FB-011 FIX: atomic_commit должен писать с суффиксом локации,
                # как это делает save_scene, иначе load_scene_at не найдёт данные.
                _loc_id = scene_state.get("location_id", "default") if isinstance(scene_state, dict) else "default"
                self._upsert(f"scene:{campaign_id}:{_loc_id}", scene_state)
                if npc_states is not None:
                    self._upsert(f"runtime:{campaign_id}", npc_states)
                if events is not None:
                    self._upsert(f"events_tick:{campaign_id}", events)
                conn.commit()
                # S268-ЭСКАЛАЦИЯ3: инвалидация read-кэша load_all_scenes
                self._cache_gen += 1
                logger.debug(f"[SQLITE_PERSISTENCE] Atomic commit OK: {campaign_id}:{_loc_id}")
                return True
            except sqlite3.Error as e:
                logger.error(f"[SQLITE_PERSISTENCE] Atomic commit FAILED ({campaign_id}): {e} — откат")
                conn.rollback()
                return False

    def atomic_commit_all(
        self,
        campaign_id: str,
        all_scenes: Dict[str, Dict[str, Any]],
        npc_states: Optional[List[Dict[str, Any]]] = None,
        events: Optional[List[Dict[str, Any]]] = None,
    ) -> bool:
        """Атомарный коммит всех локаций в одной транзакции (Устав 4.2.1)."""
        with self._lock:
            conn = self._get_conn()
            try:
                for _loc_id, scene_state in all_scenes.items():
                    # TZ WORLD-CENTRIC FIX-7: klyuch — adresat istiny. Esli payload
                    # neset chuzhoy location_id (split-brain _tick_scenes),
                    # shtampuem klyuch v payload: pisets ne vosproizvodit rassinhron.
                    if isinstance(scene_state, dict) and scene_state.get("location_id") != _loc_id:
                        logger.warning(
                            f"[FIX-7] scene key/payload mismatch: key={_loc_id} "
                            f"payload={scene_state.get('location_id')!r} — shtampuem klyuch"
                        )
                        scene_state["location_id"] = _loc_id
                    self._upsert(f"scene:{campaign_id}:{_loc_id}", scene_state)
                if npc_states is not None:
                    self._upsert(f"runtime:{campaign_id}", npc_states)
                if events is not None:
                    self._upsert(f"events_tick:{campaign_id}", events)
                conn.commit()
                # S268-ЭСКАЛАЦИЯ3: инвалидация read-кэша load_all_scenes
                self._cache_gen += 1
                logger.debug(f"[SQLITE_PERSISTENCE] Atomic commit ALL OK: {campaign_id} ({len(all_scenes)} scenes)")
                return True
            except sqlite3.Error as e:
                logger.error(f"[SQLITE_PERSISTENCE] Atomic commit ALL FAILED ({campaign_id}): {e} — откат")
                conn.rollback()
                return False

    def close(self) -> None:
        """Закрывает соединение. Вызывать при shutdown."""
        if self._conn is not None:
            self._conn.close()
            self._conn = None
