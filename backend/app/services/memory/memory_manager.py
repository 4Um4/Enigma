from __future__ import annotations

# backend\app\services\memory\memory_manager.py
"""
R1.1 + R5.3 — MemoryManager.
Фасад всей памяти. Теперь поддерживает создание EventMemory с реальным clarity.


"""

import logging
from typing import TYPE_CHECKING, Any, Callable, Dict, List, Optional, Tuple, cast

logger = logging.getLogger(__name__)

if TYPE_CHECKING:
    from app.services.spatial.spatial_query_service import SpatialQueryService

from app.core.constants import DECAY_EVERY, NARRATIVE_CACHE_MAX
from app.domain.events import CONTRACT_TAGS, EventDTO
from app.models.npc_state import DiscoveryCrack, EventMemory, MemoryStage, NPCState
from app.services.memory import LayeredMemory
from app.services.memory.contradiction_resolver import resolve_all
from app.services.memory.dialogue_consolidator import DialogueConsolidator
from app.services.memory.dialogue_session import DialogueSession
from app.services.memory.importance_engine import score_event
from app.services.memory.promotion_engine import MemoryPromotionEngine

# A4-K.1 (S421): legacy RelationshipStore instance не создаётся в прод-пути.
# Класс остаётся для 18+ тестов-фикстур (mock backend); мигратор читает JSON
# напрямую через RelationshipStateStore.migrate_legacy_relationships (standalone reader).
from app.services.memory.resonance_engine import ResonanceEngine
from app.services.memory.working_memory import WorkingMemory
from app.services.npc.perception_filter import calculate_clarity


class MemoryManager:
    WORKING_MEMORY_SIZE: int = 20

    def __init__(self, layered_memory: LayeredMemory, data_dir: str = "data") -> None:
        self._layered = layered_memory
        # V8-MEM-16 FIX: threading.RLock для защиты _identity_cache от race condition
        import threading

        self._identity_lock = threading.RLock()
        self._working = WorkingMemory(maxlen=self.WORKING_MEMORY_SIZE)
        # A4-K.1 (S421): S234 cutover завершён — V2 backend сразу в __init__,
        # без создания legacy RelationshipStore-инстанса. M1b.1-совместимость
        # обеспечивается мигратором (RelationshipStateStore.migrate_legacy_relationships
        # — standalone JSON reader, не зависит от класса RelationshipStore).
        # npc_provider передаётся позже через switch_to_v2_relationships()
        # из GameLoop.__init__ (game_loop.py:144) — V2 backend переподнимается.
        self._v2_scene_ref: Dict[str, Any] = {"scene": None}
        from app.services.social.v2_relationship_backend import V2RelationshipBackend

        _provider = lambda: self._v2_scene_ref["scene"] or {}  # noqa: E731
        self._relationships: Any = V2RelationshipBackend(_provider, npc_provider=None)
        self._tick_counters: Dict[str, int] = {}
        self._last_decay_day: Dict[str, int] = {}
        self._resonance = ResonanceEngine()
        # Накопленные черты из ResonanceEngine — фактический NPCIdentityL1 (in-memory)
        # Ключ: f"{campaign_id}:{npc_id}", значение: {trait_name: weight}
        # WRITE: только через commit_identity_deltas() — единственная точка (T1/V-4)
        # V8-MEM-7 FIX: Загружаем identity_cache из SQLite/JSON при старте
        # Safe call: SqliteMemoryStore может не иметь load_state (legacy gap)
        self._identity_cache: Dict[str, Dict[str, float]] = (
            self._layered.store.load_state("identity_cache") if hasattr(self._layered.store, "load_state") else {}
        )
        # ADR-O-461 Этап 4 (V-4): носитель диспозиций — отдельная сущность,
        # D_j ∈ [−1, +1] (двухполюсность); симметрично identity_cache: загрузка при старте.
        self._dispositions_cache: Dict[str, Dict[str, float]] = (
            self._layered.store.load_state("identity_dispositions")
            if hasattr(self._layered.store, "load_state")
            else {}
        )
        # STM-сессии диалогов. Ключ: campaign_id:npc_id (Закон 4.1.1 — per-NPC)
        self._dialogue_sessions: Dict[str, DialogueSession] = {}

        # BUG-DL-06: Буфер отложенных диалоговых событий для записи в L2 (narrative_cache).
        # Заполняется в Фазе 6 (NpcDialogueSubscriber), опустошается в Фазе 3 следующего тика.
        self._pending_dialogue_memories: List[EventDTO] = []

        # BUG-DL-07: Экземпляр DialogueConsolidator для суммаризации STM перед очисткой.
        self._dialogue_consolidator = DialogueConsolidator()

    def switch_to_v2_relationships(self, npc_provider: Optional[Callable] = None) -> None:
        """A4-K.1 (S###): V2 backend уже стоит с __init__ (legacy bridge убран).
        Метод сохранён для обратной совместимости с GameLoop wiring (game_loop.py:144):
        переподнимает V2 backend с переданным npc_provider (lazy-bootstrap для
        второго прод-пути входа при живой сцене). Без npc_provider — no-op
        (V2 уже стоит с __init__)."""
        from app.services.social.v2_relationship_backend import V2RelationshipBackend

        _provider = lambda: self._v2_scene_ref["scene"] or {}  # noqa: E731
        self._relationships = V2RelationshipBackend(_provider, npc_provider=npc_provider)
        logger.info("[M1b.4.2] V2 cutover: late-bind + npc_provider (M1b.3.2)")

    @property
    def working_memory(self) -> WorkingMemory:
        return self._working

    # ──────────────────────────────────────────────────────────────────────
    # STM: кратковременная память диалога (Этап 1)
    # ──────────────────────────────────────────────────────────────────────

    def get_dialogue_session(self, campaign_id: str, npc_id: str, partner_id: str = "player") -> DialogueSession:
        """Возвращает сессию диалога для NPC. Создаёт если нет."""
        # V8-DLG-13 FIX: Используем сортированный ключ для изоляции пар A↔B от A↔C
        pair_key = tuple(sorted((npc_id, partner_id)))
        key = f"{campaign_id}:{pair_key[0]}:{pair_key[1]}"
        if key not in self._dialogue_sessions:
            self._dialogue_sessions[key] = DialogueSession(npc_id=npc_id, partner_id=partner_id)
        return self._dialogue_sessions[key]

    def get_dialogue_session_pair(self, campaign_id: str, npc_a: str, npc_b: str) -> DialogueSession:
        """V8-DLG-13: Явный метод для получения пер-парной сессии."""
        return self.get_dialogue_session(campaign_id, npc_a, npc_b)

    def add_dialogue_turn(
        self,
        campaign_id: str,
        npc_id: str,
        speaker: str,
        text: str,
        target_id: str = "",
        intent: str = "",
        tone: str = "",
        tick: int = 0,
        partner_id: str = "player",
    ) -> None:
        """Добавляет реплику в STM конкретного NPC."""
        session = self.get_dialogue_session(campaign_id, npc_id, partner_id)
        session.add_turn(speaker=speaker, text=text, target_id=target_id, intent=intent, tone=tone, tick=tick)

    def clear_dialogue_session(
        self, campaign_id: str, npc_id: str, partner_id: str = "player", *, purge: bool = False
    ) -> None:
        """Очищает STM при завершении диалога (NPC ушёл, смена сцены).

        DLG-L2: по умолчанию session.clear() сохраняет claims и known_names —
        знакомство переживает смену сцены/тиков. purge=True (новая игра)
        удаляет сессию вместе с устойчивым состоянием.
        """
        # BUG-DLG-007 FIX: Используем симметричный сортированный ключ, как в get_dialogue_session.
        pair_key = tuple(sorted((npc_id, partner_id)))
        key = f"{campaign_id}:{pair_key[0]}:{pair_key[1]}"
        session = self._dialogue_sessions.get(key)
        if session is None:
            return

        # BUG-DL-07: Consolidation в EventMemory перед discard
        if summary := self._dialogue_consolidator.consolidate(session):
            self._pending_dialogue_memories.append(
                EventDTO.create(
                    event_type="dialogue_consolidated",
                    source=npc_id,
                    payload={
                        "npc_id": npc_id,
                        "text": summary,
                        "topic": session.topic or "unknown",
                        "scene_state": {},
                        "npc_stress": 0.0,
                    },
                    visibility="private",
                    radius=0.0,
                    persistence_level="session",
                )
            )

        session.clear()
        if purge:
            self._dialogue_sessions.pop(key, None)

    def clear_all_dialogue_sessions(self, campaign_id: str, *, purge: bool = False) -> None:
        """Очищает все STM-сессии кампании — игрок ушёл из локации."""
        keys_to_remove = [k for k in self._dialogue_sessions if k.startswith(f"{campaign_id}:")]
        for key in keys_to_remove:
            # BUG-DLG-008 FIX: Извлекаем npc_a и npc_b из ключа "campaign_id:npc_a:npc_b"
            parts = key.split(":")
            if len(parts) >= 3:
                _, npc_a, npc_b = parts[0], parts[1], parts[2]
                self.clear_dialogue_session(campaign_id, npc_a, npc_b, purge=purge)
            else:
                self._dialogue_sessions.pop(key, None)

    def reset_campaign_state(self, campaign_id: str) -> dict:
        """Полный сброс runtime-состояния памяти кампании (DEGOD Phase3B.0-Seam3;
        ранее new_game делал это через internals: _tick_counters, _layered.store._collection_path,
        _recent_cache). Идемпотентен. Канон (campaign_canon) переживает reset.
        Возвращает сводку для отчёта new_game."""
        result = {"playthrough_files": 0, "sqlite_rows": 0}
        # 1. STM-сессии (публичный API; новая игра стирает и устойчивое знакомство)
        self.clear_all_dialogue_sessions(campaign_id, purge=True)
        # 2. Тик-счётчик (владелец — MemoryManager)
        if hasattr(self, "_tick_counters"):
            self._tick_counters.pop(campaign_id, None)
        if hasattr(self, "_last_decay_day"):
            self._last_decay_day.pop(campaign_id, None)
        # 2b. P0-1/P0-2: identity_cache per-campaign (Variant B — фильтр в MemoryManager).
        # Удаляем ТОЛЬКО ключи сбрасываемой кампании (prefix f"{campaign_id}:"),
        # остальные сохраняем. Persist — whole-dict (store остаётся generic-KV).
        with self._identity_lock:
            _prefix = f"{campaign_id}:"
            _stale = [k for k in self._identity_cache if k.startswith(_prefix)]
            for _k in _stale:
                del self._identity_cache[_k]
            if _stale and hasattr(self._layered.store, "save_state"):
                self._layered.store.save_state("identity_cache", self._identity_cache)
                logger.info(f"[MEM_RESET] identity_cache cleared for '{campaign_id}' ({len(_stale)} keys)")
        # 3. Хранилище (второй уровень: LayeredMemory -> store)
        if hasattr(self, "_layered") and hasattr(self._layered, "store"):
            store = self._layered.store
            # 3a. Хроника забега: JSONL или SQLite-вариант (канон переживает reset)
            for collection in [f"playthrough_{campaign_id}"]:
                if hasattr(store, "_collection_path"):
                    fpath = store._collection_path(collection)
                    if fpath.exists():
                        fpath.unlink()
                        result["playthrough_files"] += 1
                        logger.info(f"[MEM_RESET] Removed JSONL playthrough: {fpath}")
                elif hasattr(store, "delete_campaign"):
                    store.delete_campaign(campaign_id)
                    logger.info(f"[MEM_RESET] SQLite playthrough cleared for '{campaign_id}'")
            if hasattr(store, "_recent_cache"):
                store._recent_cache.clear()
            # 3b. SQLite-воспоминания (безусловно; исторически отдельный блок 12)
            if hasattr(store, "delete_campaign"):
                result["sqlite_rows"] += store.delete_campaign(campaign_id) or 0
        return result

    def add_pending_dialogue_memory(self, event: EventDTO) -> None:
        """Добавляет событие диалога в буфер отложенной записи в L2."""
        self._pending_dialogue_memories.append(event)

    def drain_pending_dialogue_memories(self) -> List[EventDTO]:
        """Извлекает и очищает буфер отложенных диалоговых событий."""
        if not self._pending_dialogue_memories:
            return []
        drained = self._pending_dialogue_memories
        self._pending_dialogue_memories = []
        return drained

    def get_stm_prompt_block(self, campaign_id: str, npc_id: str, partner_id: str = "player") -> str:
        """Возвращает текстуализацию STM для промпта. Пустую строку если нет сессии."""
        # V8-DLG-13 FIX: Используем get_dialogue_session для консистентности ключей
        session = self.get_dialogue_session(campaign_id, npc_id, partner_id)
        return session.to_prompt_block()

    def get_stm_prompt_block_pair(self, campaign_id: str, npc_a: str, npc_b: str) -> str:
        """Возвращает STM-блок для пары NPC (собственная нить спикера)."""
        return self.get_stm_prompt_block(campaign_id, npc_a, partner_id=npc_b)

    # ──────────────────────────────────────────────────────────────────────
    # EventBus и фазовая модель
    # ──────────────────────────────────────────────────────────────────────
    # EventBus.publish() — Фаза 2 (вход в систему, Закон 5.1).
    # MemoryManager.apply() — Фаза 3 (обработка для конкретного NPC).
    # Subscribe невозможен: EventDTO не содержит npc_state,
    # а npc_state доступен только после Фазы 2.
    # Поэтому apply() вызывается напрямую из game_loop после NPC-цикла.

    # ──────────────────────────────────────────────────────────────────────
    # Единственная точка входа события в память (Закон 4.1.2)
    # Фаза 3 Tick Orchestrator: EventDTO → обновлённый NPCState
    # ──────────────────────────────────────────────────────────────────────
    def apply(
        self,
        event: EventDTO,
        npc_state: NPCState,
        *,
        campaign_id: str,
        spatial_query: Optional["SpatialQueryService"] = None,
    ) -> NPCState:
        """Принимает EventDTO, создаёт EventMemory, обновляет narrative_cache.

        Заменяет прямые вызовы create_event_memory + ручную запись
        в narrative_cache из game_loop.py (нарушение 4.1.2).
        """
        payload = event.payload
        npc_id = payload.get("npc_id", "")

        # 4.3/ЭТАП-4 (A1-A3, A5, A9-A10): время события фиксируется ИСТОЧНИКОМ
        # (payload["event_tick"], ADR-O-399 — шина штампует при publish);
        # apply ТОЛЬКО читает: время обработки ≠ время события. Оси целых
        # тиков/секунд: float -> floor с логом (A9). Отсутствие времени =
        # fail-loud в явный канал ошибки (A10): запись не пишется нулём
        # и не удаляется молча. day = memory_day(игровые секунды) — канон
        # Шага 4.0 (Ориентир-1): единственная ось суток age_math; ось
        # TemporalContext.game_day (tick // 24 легаси) памяти не касается.
        import math as _math

        from app.core.constants import GAME_TICK_INTERVAL_SECONDS as _TICK_SECONDS
        from app.services.chronicle.age_math import memory_day as _memory_day_of

        _raw_time = payload.get("event_tick", payload.get("tick"))
        if _raw_time is None:
            logger.error(
                "[MEM-TIME][A10] FAIL-LOUD: %s/%s без event_tick — запись памяти "
                "не создаётся (отсутствующее время не пишется нулём)",
                event.type,
                event.source,
            )
            return npc_state
        if isinstance(_raw_time, float):
            _floored = _math.floor(_raw_time)
            if _floored != _raw_time:
                logger.warning("[MEM-TIME][A9] float-время %r -> floor %d", _raw_time, _floored)
            _event_time = int(_floored)
        else:
            _event_time = int(_raw_time)
        _memory_day = _memory_day_of(_event_time * _TICK_SECONDS)

        # 4.3/ЭТАП-4 (словарь provenance): реплика = direct_dialogue;
        # прочее наблюдённое = direct_observation. unknown НЕ ставится
        # произвольно — только когда происхождение невосстановимо.
        from app.services.events.event_types import EventType as _ET

        if event.type in (_ET.NPC_SPOKE.value, _ET.PLAYER_SPOKE.value, "dialogue_line"):
            _provenance = "direct_dialogue"
        else:
            _provenance = "direct_observation"

        # 3.2/MEM-1: роль записывающего (perspective записи). Запись ведётся
        # per-NPC (DialogueMemorySubscriber итерирует затронутых) — одна и та
        # же реплика в памяти спикера, адресата и свидетеля — три разные
        # записи с разной ролью. npc_id — ЧЬЯ память пишется (payload).
        if npc_id and npc_id == (event.source or ""):
            _perspective = "actor"
        elif npc_id and npc_id == str(payload.get("target_id", "")):
            _perspective = "hearer"
        else:
            _perspective = "witness"

        # 4.3/ЭТАП-5 (мост): память о разговоре НЕ свидетельство о событии —
        # EventMemory получает ССЫЛКУ на линию утверждения (claim_id из
        # payload; В2: диалоговый слой только переносит метаданные).
        # Нет линии — пусто: выдумывать claim запрещено (минт делает
        # CLAIM-канал по event.id). Эпистемическое содержимое не копируется.
        _claim_id = str(payload.get("claim_id") or "")
        if not _claim_id:
            # 4.3/ЭТАП-5 (live-fix): клейм речи минтится ПОСЛЕ публикации
            # исходного события, payload которого уходит без claim_id.
            # Реестр-мост даёт ссылку на РЕАЛЬНО минтнутый клейм по
            # (event.id, content); нет минта — пусто (выдумывать запрещено).
            from app.services.memory.claim_bridge import lookup as _bridge_lookup

            _claim_id = _bridge_lookup(str(event.id), str(payload.get("content") or ""))
        _related_claims = (_claim_id,) if _claim_id else ()

        # 1. Clarity восприятия (расстояние, свет, стресс NPC)
        scene_state = payload.get("scene_state", {})
        from app.services.npc.perception_filter import _npc_distance

        # MEM-D6: clarity считается от дистанции ЗАПИСЫВАЮЩЕГО до ИСТОЧНИКА
        # события, не до игрока. Прежде: свидетель рядом с местом события
        # помнил «смутно» (дистанция NPC→игрок), а NPC в прямом диалоге
        # с другим NPC — clarity по несвязанной дистанции до игрока.
        # Источник — игрок (или источник неизвестен) → прежняя дистанция
        # до игрока (легитимный случай прямой реплики игроку).
        _source_id = str(event.source or "")
        if spatial_query is not None and _source_id and _source_id not in ("player", npc_id):
            distance = spatial_query.distance(npc_id, _source_id)
        else:
            distance = _npc_distance(npc_id, spatial_query) if spatial_query else 99.9
        light_level = scene_state.get("environment", {}).get("light_level", "dim")
        npc_stress = payload.get("npc_stress", getattr(npc_state, "stress", 0.0))

        clarity = calculate_clarity(
            distance=distance,
            light_level=light_level,
            npc_stress=npc_stress,
        )

        # 2. Важность события
        emotion_tag = payload.get("emotion_tag", "neutral")
        importance = payload.get("importance")
        if importance is None:
            importance = score_event(
                event={"type": event.type, **payload},
                npc_clarity=clarity,
                npc_stress=npc_stress,
            )

        # ADR-O-206: Causal Purity. Decay rate определяется важностью (функцией ошибки модели),
        # а не оракулом EmotionTag. Чем важнее событие (больше ошибка), тем медленнее забывается.
        if importance >= 0.90:
            decay_rate = 0.005  # Структурный шок
        elif importance > 0.6:
            decay_rate = 0.03  # Значимая коррекция модели
        else:
            decay_rate = 0.05  # Предсказуемое событие

        # Этап 6: обязательства забываются медленнее (×0.4 от базового)
        _contract_tag_pending = payload.get("contract_tag", "")
        if _contract_tag_pending in CONTRACT_TAGS:
            decay_rate *= 0.4

        # ADR-O-206: Causal Purity. Удаляем наивную классификацию на основе EmotionTag.
        # Семантическую окраску (угроза/социум/аномалия) определяет EventSemanticTagger ниже.
        # Оставляем только базовый механический тег.
        _tags: list[str] = [event.type]

        # R8: EventSemanticTagger — социальный смысл события (изолирован от downstream)
        from app.services.memory.event_semantic_tagger import EventSemanticTagger

        _semantic_tags = EventSemanticTagger().tag(
            event_type=event.type,
            actor_id=event.source or "",
            intensity=getattr(event, "intensity", 1.0),
        )
        _tags.extend(_semantic_tags)

        # 4b. Этап 6: тег контракта — обязательства забываются медленнее
        contract_tag = payload.get("contract_tag", "")
        if contract_tag in CONTRACT_TAGS:
            _tags.append(contract_tag)

        # 5. Создаём EventMemory
        mem = EventMemory(
            event_type=event.type,
            target_id=payload.get("target_id", event.source),
            emotion_tag=emotion_tag,
            day=_memory_day,
            tick=_event_time,
            provenance=_provenance,
            perspective=_perspective,
            event_id=str(event.id),
            last_decay_day=_memory_day,
            related_claim_ids=_related_claims,
            importance=importance,
            clarity=clarity,
            confidence=0.95 if clarity > 0.7 else 0.75,
            decay_rate=decay_rate,
            stage=MemoryStage.FRESH,
            # Сохраняем сырую реальность (raw_text), смысл кристаллизуется в LLM
            summary=(
                payload.get("summary")
                or payload.get("raw_input")
                or payload.get("content")
                or payload.get("text")
                # Фаза A Шаг 4.5: бес-текстовые события (npc_moved,
                # npc_proximity_*) раньше давали записи-пустышки (12/13 строк
                # живой БД). Дефолт из event_type: память остаётся читаемой
                # для recall/DM, число перестаёт быть содержанием.
                or f"[{event.type}] {event.source or 'мир'}"
            ),
            npc_id=npc_id,
            tags=tuple(_tags),
            is_secret=payload.get("is_secret", False),
            actor_id=event.source or "",
            known_by=tuple(payload.get("known_by", ())),
            hidden_from=tuple(payload.get("hidden_from", ())),
            fulfilled=payload.get("fulfilled", False),
            contract_ref=payload.get("contract_ref", ""),
        )

        # 6. STM: per-NPC ключ (Закон 4.1.1)
        self._working.push(f"{campaign_id}:{npc_id}", mem)

        # 7. narrative_cache — ТОЛЬКО через MemoryManager (Закон 4.1.2)
        # MEM-D7 (остаток, 2027-01-01): fallback-канал (dialogue_line) наследует
        # event_id позвоночника NPC_SPOKE (ADR-O-404) — тот же факт приходит
        # в apply дважды (основной канал + fallback при сбое STM). Один факт —
        # одно место: прежняя запись того же event_id заменяется свежей
        # версией (последний apply несёт более новую важность/стадию).
        # Записи без event_id (legacy-сеялки) не дедуплицируются.
        cache = list(npc_state.narrative_cache)
        _mem_eid = str(mem.event_id or "")
        if _mem_eid:
            cache = [c for c in cache if str(getattr(c, "event_id", "") or "") != _mem_eid]
        cache.append(mem)
        cache.sort(key=lambda f: f.importance, reverse=True)
        npc_state.narrative_cache = tuple(cache[:NARRATIVE_CACHE_MAX])

        # 8. SQLite persistence — runtime truth (Закон 4.2.1)
        # Фаза A Шаг 9.6: BUG-FB-037 делает event.id детерминированным по
        # (type, source, timestamp), а timestamp у продюсеров всегда 0.0 —
        # все события одной пары (тип, источник) имели ОДИН mem_id, и
        # INSERT OR REPLACE каннибализировал память (одна строка на пару —
        # подтверждено дампом: 13 строк = 13 пар). Суффикс из длины кэша
        # NPC: монотонный, replay-детерминированный, без uuid.
        _store = self._layered.store
        _save_mem = getattr(_store, "save_event_memory", None)  # noqa: ENIGMA002
        if callable(_save_mem):
            # Шаг 9.6 (финал): len(cache) не глобально монотонен — подписчик
            # строит свежий npc_state на каждое событие (репетиция: 2 реплики
            # одного спикера → одинаковый суффикс → REPLACE съел первую).
            # Дискриминатор — контент: уникален per (event, npc, текст),
            # не зависит от состояния, детерминирован (INV-REPLAY-DETERMINISM);
            # идентичный контент схлопывается — анти-шум для [npc_moved]-спама.
            import hashlib as _hl

            _content_digest = _hl.md5((mem.summary or "").encode("utf-8")).hexdigest()[:12]
            # Шаг 9.6 (финал) + MEM-D9 (2026-12-30): дигест дополнен ИГРОВЫМ
            # временем события — дважды данное обещание (дословно одинаковый
            # текст в разные тики) теперь ДВА факта, а не одна запись.
            # Анти-шум внутри тика сохранён (тот же event.id + тот же текст
            # в один тик → тот же mem_id → честный дедуп).
            _mem_id = f"{event.id}:{npc_id}:{_content_digest}"
            _save_mem(
                mem_id=_mem_id,
                campaign_id=campaign_id,
                mem_data=mem,
            )

        # C-16 FIX: assess_beliefs был мёртвым кодом (результат не записывался).
        # Убран, чтобы не вводить в заблуждение. Реально пишет только BeliefTransitionEngine.

        # MRR (Memory Reconsolidation & Reinforcement): родственное значимое
        # повторение усиливает старые следы того же NPC (эпизодический уровень;
        # вердикт Мастера 2027-01-01). Уровни убеждений/ожиданий — смежные
        # контуры, отдельные шаги. Fail-open: сбой переосмысления не роняет
        # запись памяти (эпизод уже записан — главный эффект apply сохранён).
        try:
            self.reconsolidate(campaign_id, npc_id, mem, npc_state=npc_state)
        except Exception as _mrr_err:
            logger.warning(f"[MRR] reconsolidate failed for {npc_id}: {_mrr_err}")

        return npc_state

    # ──────────────────────────────────────────────────────────────────────
    # SQLite → RAM: восстановление narrative_cache при старте (Закон 4.2.1)
    # ──────────────────────────────────────────────────────────────────────

    def load_narrative_from_sqlite(
        self,
        campaign_id: str,
        npc_id: str,
    ) -> Optional[Tuple[EventMemory, ...]]:
        """Загружает narrative_cache из SQLite. Возвращает None если нет данных —
        вызывающая сторона fallback'ится на JSON (обратная совместимость)."""
        _store = self._layered.store
        _load_mems = getattr(_store, "load_event_memories", None)  # noqa: ENIGMA002
        if not callable(_load_mems):
            return None

        raw_list: Any = _load_mems(campaign_id, npc_id) or []
        if not raw_list:
            return None

        _result: List[EventMemory] = []
        for _d in raw_list:
            # stage хранится как строка, модель ждёт MemoryStage enum
            _stage_str = _d.pop("stage", "FRESH")
            try:
                _d["stage"] = MemoryStage(_stage_str)
            except ValueError:
                _d["stage"] = MemoryStage.FRESH
            # created_at, id, campaign_id — не поля EventMemory, убираем
            _d.pop("created_at", None)
            _d.pop("id", None)
            _d.pop("campaign_id", None)

            try:
                _mem = EventMemory(**_d)
                # Фаза A (Шаг 6/7, аудит P0 «искусственный decay»): распад
                # при десериализации запрещён — он привязан к игровым
                # механизмам, а не к частоте загрузок. Иначе SQLite-ветка
                # (путь решений после Шага 7) теряла бы ~5% важности
                # каждый тик — память умирала за 3-5 тиков.
                if not _mem.is_forgotten:
                    _result.append(_mem)
            except Exception as e:
                logger.warning(f"[MEMORY] Failed to restore EventMemory for {npc_id}: {e}")

        # Сортировка по importance; срез NARRATIVE_CACHE_MAX — только для
        # рестарта-восстановления кэша (контракт narrative_cache — промпт-бюджет).
        _result.sort(key=lambda f: f.importance, reverse=True)
        return tuple(_result[:NARRATIVE_CACHE_MAX])

    def purge_forgotten_from_runtime(self, campaign_id: str, npc_dicts: Any) -> int:
        """MEM-D3 (рестарт-инвариант «забытое в сессии не воскресает»).

        Рамка проблемы: WorkingMemory.apply_decay() выметает FORGOTTEN из
        RAM-буфера, LTM-ветка run_decay_if_needed() затухает SQLite, но
        третий носитель — npc_dict["narrative_cache"] (JSON-копия времени
        создания) — затухание никогда не догоняет: при рестарте сцены
        _restore_narrative_cache воскрешает забытое с исходной важностью
        (доказано зондом: stage=fresh, importance=1.0 после забывания).

        Фикс по иерархии истины (ADR-O-443: SQLite event_memories — runtime
        truth): записи JSON-кэша с event_id, дошедшим в SQLite до FORGOTTEN,
        удаляются. Ownership не меняется: MemoryManager — единственный
        писатель narrative_cache (Закон 4.1.2), вызов — Фаза 3 (после decay,
        до решений — transient-окно рестарта закрывается в первый же тик).

        Args:
            campaign_id: идентификатор кампании.
            npc_dicts: iterable dict'ов NPC runtime-снимка (формат to_persistence_dict).

        Returns:
            Число удалённых записей (для лога/теста). Записи без event_id
            (legacy-сеялки) не трогаются.
        """
        _forgotten_ids = getattr(self._layered.store, "forgotten_event_ids", None)  # noqa: ENIGMA002
        if not callable(_forgotten_ids):
            return 0  # store без метода — старый контракт, purge невозможен (не молчаливая потеря: см. страж-тест)
        forgotten = _forgotten_ids(campaign_id)
        if not forgotten:
            return 0

        purged = 0
        for npc_dict in npc_dicts:
            if not isinstance(npc_dict, dict):
                continue
            cache = npc_dict.get("narrative_cache")
            if not isinstance(cache, list) or not cache:
                continue
            kept = []
            for item in cache:
                if not isinstance(item, dict):
                    kept.append(item)
                    continue
                event_id = str(item.get("event_id", "") or "")
                if event_id and event_id in forgotten:
                    purged += 1
                    continue
                kept.append(item)
            if len(kept) != len(cache):
                npc_dict["narrative_cache"] = kept
        if purged:
            logger.info(f"[MEM-D3] purge forgotten from runtime cache: campaign={campaign_id!r} removed={purged}")
        return purged

    # MRR (Memory Reconsolidation & Reinforcement, вердикт Мастера 2027-01-01):
    # сила усиления следа — начальная проектная гипотеза 0.15 (не психологическая
    # константа). Убывающий эффект и кап — в формуле (остаток до 1.0).
    MRR_REINFORCE_FACTOR: float = 0.15
    # Порог родства: Жаккар-пересечение тегов ниже — события не «родственные»
    # (дважды опоздал ≠ предатель: бытовой шум не усиливает след).
    MRR_OVERLAP_THRESHOLD: float = 0.2

    def reconsolidate(
        self,
        campaign_id: str,
        npc_id: str,
        new_mem: "EventMemory",
        npc_state: Any = None,
    ) -> int:
        """MRR (эпизодический уровень, вердикт Мастера 2027-01-01): родственное
        значимое повторение усиливает старый след того же NPC.

        Семантика NL-INV-CONSOLIDATION (REINFORCEMENT): усиление НЕ меняет
        confidence записи, НЕ пишет убеждений/отношений (похожесть ≠
        подтверждение факта — выводы вердикт BC-контура) — только
        доступность эпизода для последующего извлечения.

        Формула (убывающий эффект, встроенный кап):
            delta = 0.15 * overlap * new_importance * (1.0 - old_importance)
        overlap — Жаккар по тегам; old_importance растёт → дельта падает;
        importance клампится в [0,1] — накопление ограничено.

        Граница с MEM-D3/MEM-D38: FORGOTTEN-эпизоды не переосмысляются
        (воскрешение — отдельный механизм MEM-5 с признаком неуверенности;
        усиление ≠ cue-воскрешение).

        Глубина поиска — вся жизнь NPC (runtime truth: SQLite event_memories),
        без перебора всего подряд: выборка узкая (campaign_id, npc_id).
        Изменённые записи персистятся той же LTM-веткой (save_event_memories_batch);
        RAM-кэш обновляется через замену по event_id (дедуп MEM-D7-остатка).

        Args:
            campaign_id: кампания.
            npc_id: ЧЬЯ память переосмысляется (новый эпизод уже её записан).
            new_mem: только что записанный эпизод-триггер.
            npc_state: опционально — RAM-носитель (apply-путь); усиленные
                версии заменяются в narrative_cache по event_id (дедуп MEM-D7).

        Returns:
            Число усиленных следов (для лога/теста).
        """
        from app.models.npc_state import _resolve_stage as _stage_of
        if new_mem.is_forgotten or not new_mem.tags or new_mem.importance <= 0.0:
            return 0
        _store = self._layered.store
        _load = getattr(_store, "load_event_memories", None)  # noqa: ENIGMA002
        _save_batch = getattr(_store, "save_event_memories_batch", None)  # noqa: ENIGMA002
        if not (callable(_load) and callable(_save_batch)):
            return 0

        new_tags = {str(t) for t in new_mem.tags}
        new_eid = str(new_mem.event_id or "")
        rows = _load(campaign_id, npc_id) or []
        changed: List[Dict[str, Any]] = []
        for row in rows:
            eid = str(row.get("event_id", "") or "")
            if not eid or eid == new_eid:
                continue  # сеялки без event_id и сам триггер не переосмысляются
            try:
                stage = MemoryStage(row.get("stage", "FRESH"))
            except ValueError:
                stage = MemoryStage.FRESH
            if stage == MemoryStage.FORGOTTEN:
                continue  # MRR не воскресает (граница MEM-D3/MEM-D38)
            old_tags = {str(t) for t in (row.get("tags") or ())}
            union = new_tags | old_tags
            if not union:
                continue
            overlap = len(new_tags & old_tags) / len(union)
            if overlap < self.MRR_OVERLAP_THRESHOLD:
                continue
            old_importance = float(row.get("importance", 0.0))
            delta = (
                self.MRR_REINFORCE_FACTOR
                * overlap
                * float(new_mem.importance)
                * (1.0 - old_importance)
            )
            if delta <= 0.0:
                continue
            data = dict(row)
            data["importance"] = round(max(0.0, min(1.0, old_importance + delta)), 4)
            # Стадия — производная важности (SSOT): поднимается по шкале
            # _resolve_stage естественно, форсирование свежести запрещено.
            data["stage"] = _stage_of(data["importance"]).value
            changed.append(data)

        if not changed:
            return 0
        _save_batch(campaign_id, npc_id, changed)

        # RAM-носитель: усиленные версии заменяют прежние по event_id
        # (MemoryManager — единственный писатель narrative_cache, Закон 4.1.2;
        # прямой setattr из чужого модуля роняет writer-гейт NPCState).
        if npc_state is not None:
            changed_ids = {str(c.get("event_id", "")) for c in changed}
            from dataclasses import replace as _dc_replace  # noqa: F401 — см. правило адаптеров

            from app.models.npc_state import EventMemory as _EM_RR

            rebuilt = []
            for m in npc_state.narrative_cache:
                mid = str(getattr(m, "event_id", "") or "")
                if mid in changed_ids:
                    row = next(c for c in changed if str(c.get("event_id", "")) == mid)
                    # storage-only колонки SQLite не входят в EventMemory
                    # (прецедент load_full_memory: pop id/created_at/campaign_id)
                    row = dict(row)
                    for _storage in ("id", "created_at", "campaign_id"):
                        row.pop(_storage, None)
                    row["tags"] = tuple(row.get("tags") or ())
                    row["known_by"] = tuple(row.get("known_by") or ())
                    row["hidden_from"] = tuple(row.get("hidden_from") or ())
                    rebuilt.append(_EM_RR(**row))
                else:
                    rebuilt.append(m)
            # Гейт писателя NPCState пропускает этот модуль (_ALLOWED_WRITERS)
            npc_state.narrative_cache = tuple(rebuilt)

        logger.info(
            f"[MRR] reconsolidation: npc={npc_id} trigger={new_mem.event_type} "
            f"reinforced={len(changed)} (factor={self.MRR_REINFORCE_FACTOR})"
        )
        return len(changed)

    def load_full_memory(
        self,
        campaign_id: str,
        npc_id: str,
    ) -> Tuple[EventMemory, ...]:
        """Этап 4.4 (NL-1/MEM-1): read-path ЗА пределами top-10 — ПОЛНАЯ память
        NPC из SQLite (все записи, importance-sorted, без среза кэша).

        Потребители — каналы, которым нужна полнота (история NPC→NPC-диалога
        T-04, X-Ray панель), а не промпт-бюджет. Промпт-кэш (top-10) не трогаем:
        это отдельный контракт narrative_cache. Рестарт-восстановление кэша —
        load_narrative_from_sqlite (со срезом), не этот метод.
        """
        _store = self._layered.store
        _load_mems = getattr(_store, "load_event_memories", None)  # noqa: ENIGMA002
        if not callable(_load_mems):
            return ()
        _raw_list: Any = _load_mems(campaign_id, npc_id) or []
        _result: List[EventMemory] = []
        for _d in _raw_list:
            _d = dict(_d)
            _stage_str = _d.pop("stage", "FRESH")
            try:
                _d["stage"] = MemoryStage(_stage_str)
            except ValueError:
                _d["stage"] = MemoryStage.FRESH
            _d.pop("created_at", None)
            _d.pop("id", None)
            _d.pop("campaign_id", None)
            try:
                _mem = EventMemory(**_d)
            except Exception as e:  # noqa: BLE001 — битая строка не роняет read-path
                logger.warning(f"[MEMORY] load_full_memory skip {npc_id}: {e}")
                continue
            if not _mem.is_forgotten:
                _result.append(_mem)
        _result.sort(key=lambda f: f.importance, reverse=True)
        return tuple(_result)

    # ──────────────────────────────────────────────────────────────────────
    # Pressure — доступ к счётчику DialogueSession (Этап 5 prep)
    # ──────────────────────────────────────────────────────────────────────
    def get_recent_speech_all_npcs(self, campaign_id: str, limit: int = 5) -> List[str]:
        """Собирает последние реплики из всех NPC-сессий кампании для DM."""
        lines: List[str] = []
        _session_count = 0
        for key, session in self._dialogue_sessions.items():
            if not key.startswith(f"{campaign_id}:"):
                continue
            _session_count += 1
            for turn in session.buffer:
                speaker = "Игрок" if turn.speaker == "player" else turn.speaker
                lines.append(f"{speaker}: {turn.text}")
        logger.debug(
            f"[STM_READ] campaign={campaign_id} sessions={_session_count} total_turns={len(lines)} keys={list(self._dialogue_sessions.keys())}"
        )
        return lines[-limit:]

    def get_dialogue_pressure(self, campaign_id: str, npc_id: str) -> int:
        """Давление по текущей теме диалога."""
        session = self.get_dialogue_session(campaign_id, npc_id)
        return session.get_pressure(session.topic) if session else 0

    # ──────────────────────────────────────────────────────────────────────
    # Suppressed secrets — то что NPC помнит но скрывает (Этап 5.5)
    # ──────────────────────────────────────────────────────────────────────
    def get_suppressed_secrets(
        self,
        narrative_cache: Tuple[EventMemory, ...],
        hidden_from_id: str = "player",
    ) -> List[EventMemory]:
        """Секреты которые NPC помнит но не раскрыл caller."""
        return [m for m in narrative_cache if m.is_secret and hidden_from_id in m.hidden_from and not m.is_forgotten]

    # ──────────────────────────────────────────────────────────────────────
    # Discovery — раскрытие секретов под давлением (Этап 5.2)
    # ──────────────────────────────────────────────────────────────────────
    _PRESSURE_STRENGTH: dict[str, float] = {
        "physical": 0.45,  # пытки, избиение — самый сильный эффект
        "threat": 0.35,  # прямая угроза
        "intimidation": 0.20,  # психологическое давление
        "question": 0.02,  # нудные вопросы — почти ничего
    }

    def discovery_check(
        self,
        memory: EventMemory,
        *,
        pressure_type: str = "question",
        pressure_count: int = 0,
        npc_stress: float = 0.0,
        npc_trust: float = 0.0,
    ) -> DiscoveryCrack:
        """Определяет уровень трещины в секрете под давлением.

        Формула: resistance - pressure_effect - stress_help
        - resistance = importance * 0.8 (глубокий секрет сложнее раскрыть)
        - pressure_effect зависит от ТИПА давления, не от количества вопросов
        - повторение одного типа даёт убывающий бонус (×1.1, ×1.2, max ×1.5)
        - низкий trust → упрямство (+resistance)
        - высокий стресс → хуже врёт (-resistance, но не auto-reveal)
        """
        strength = self._PRESSURE_STRENGTH.get(pressure_type, 0.0)
        if pressure_count > 1:
            strength *= min(1.0 + (pressure_count - 1) * 0.1, 1.5)

        resistance = memory.importance * 0.8
        trust_modifier = max(0.0, -npc_trust) * 0.15 if npc_trust < 0 else 0.0
        stress_modifier = max(0.0, (npc_stress - 0.8)) * 0.15 if npc_stress > 0.8 else 0.0

        total = resistance + trust_modifier - strength - stress_modifier

        if total > 0.5:
            return DiscoveryCrack.NONE
        if total > 0.2:
            return DiscoveryCrack.CRACK
        return DiscoveryCrack.PARTIAL if total > -0.1 else DiscoveryCrack.BROKEN

    def assess_secrets_under_pressure(
        self,
        narrative_cache: Tuple[EventMemory, ...],
        *,
        hidden_from_id: str = "player",
        pressure_type: str = "question",
        pressure_count: int = 0,
        npc_stress: float = 0.0,
        npc_trust: float = 0.0,
    ) -> List[Tuple[EventMemory, DiscoveryCrack]]:
        """Проверяет все секреты под давлением, возвращает треснувшие."""
        result: List[Tuple[EventMemory, DiscoveryCrack]] = []
        for m in narrative_cache:
            if not m.is_secret or m.is_forgotten:
                continue
            if hidden_from_id not in m.hidden_from:
                continue
            crack = self.discovery_check(
                m,
                pressure_type=pressure_type,
                pressure_count=pressure_count,
                npc_stress=npc_stress,
                npc_trust=npc_trust,
            )
            if crack != DiscoveryCrack.NONE:
                result.append((m, crack))
        return result

    # ──────────────────────────────────────────────────────────────────────
    # Recall — поиск в памяти (Этап 3)
    # Чистая функция от narrative_cache — не лезет в хранилища.
    # ──────────────────────────────────────────────────────────────────────
    def recall(
        self,
        narrative_cache: Tuple[EventMemory, ...],
        *,
        trigger_tags: Tuple[str, ...] = (),
        pressure: int = 0,
        hidden_from_id: str = "",
        npc_stress: float = 0.0,
        limit: int = 3,
        target_npc_id: str = "",
    ) -> List[EventMemory]:
        """Ищет релевантные воспоминания из narrative_cache.

        Три режима:
        1. Триггерный: тег совпал → сортировка по importance.
        2. По целевому NPC: target_npc_id совпал с target_id → сортировка по importance.
        3. Случайный: accessibility > 0.2 → сортировка по importance × accessibility.

        Секреты ВСЕГДА фильтруются из recall.
        Раскрытие секретов — через assess_secrets_under_pressure() отдельно.
        """
        if not narrative_cache:
            return []

        alive = [m for m in narrative_cache if not m.is_forgotten]
        if hidden_from_id:
            alive = [m for m in alive if not (m.is_secret and hidden_from_id in m.hidden_from)]
        if not alive:
            return []

        # Триггерный поиск: хотя бы один тег совпал
        triggered: List[EventMemory] = []
        if trigger_tags:
            _tag_set = set(trigger_tags)
            triggered.extend(m for m in alive if _tag_set.intersection(m.tags))

        if triggered:
            # Сортировка по importance — самые значимые триггеры первые
            triggered.sort(key=lambda m: m.importance, reverse=True)
            return triggered[:limit]

        # Этап 7: поиск памяти о конкретном NPC (NPC-NPC взаимодействия)
        if target_npc_id:
            if npc_memories := [m for m in alive if m.target_id == target_npc_id]:
                npc_memories.sort(key=lambda m: m.importance, reverse=True)
                return npc_memories[:limit]

        # Случайный recall: только доступные воспоминания
        accessible = [m for m in alive if m.accessibility > 0.2]
        if not accessible:
            return []

        # Сортировка: importance × accessibility — баланс значимости и свежести
        accessible.sort(
            key=lambda m: m.importance * m.accessibility,
            reverse=True,
        )
        return accessible[:limit]

    # ──────────────────────────────────────────────────────────────────────
    # Этап 6: контракты и обязательства
    # ──────────────────────────────────────────────────────────────────────
    def get_unfulfilled_contracts(
        self,
        narrative_cache: Tuple[EventMemory, ...],
        *,
        tag_filter: Tuple[str, ...] = (),
    ) -> List[EventMemory]:
        """Возвращает невыполненные обязательства из narrative_cache.

        Фильтрует по тегам из CONTRACT_TAGS (promise_given, promise_received, debt).
        fulfilled=True — исключается (обязательство выполнено).
        Сортировка: importance DESC — самые pressing первые.
        """
        from app.domain.events import CONTRACT_TAGS

        _filter = set(tag_filter) if tag_filter else CONTRACT_TAGS
        result = [m for m in narrative_cache if not m.is_forgotten and not m.fulfilled and _filter.intersection(m.tags)]
        result.sort(key=lambda m: m.importance, reverse=True)
        return result

    # ──────────────────────────────────────────────────────────────────────
    # Этап 9: сжатие памяти (Закон 4.1.3 — отдельный класс)
    # ──────────────────────────────────────────────────────────────────────
    def compress_narrative_cache(
        self,
        narrative_cache: Tuple[EventMemory, ...],
        campaign_id: str = "",
    ) -> Tuple[EventMemory, ...]:
        """Сжимает группу похожих событий в одну абстракцию.

        Вызывается после decay — события уже потеряли importance.
        Возвращает новый кортеж narrative_cache с заменёнными группами.
        """
        engine = MemoryPromotionEngine()
        results = engine.compress(narrative_cache)

        if not results:
            return narrative_cache

        # Собираем ключи событий, которые были сжаты.
        # 3.3/MEM-2 (MEM-D5): фильтр по ОБЪЕКТНОЙ идентичности — ключ
        # "seq_{sequence_id}" в проде выметал весь кэш (все sequence_id = 0,
        # поле id у EventMemory отсутствует → removed_ids = ("seq_0", ...)
        # для ЛЮБОЙ группы). Сжатие обязано удалять РОВНО те записи, что
        # вошли в абстракцию; секреты (is_secret не кандидат) и высоко
        # значимые события переживают сжатие гарантированно.
        _removed_obj_ids: set = set()
        compressed_mems: List[Any] = []
        for r in results:
            _removed_obj_ids.update(r.removed_object_ids)
            compressed_mems.append(r.compressed)

        # 3.3/MEM-2 (MEM-D8, часть 2): абстракция персистится в SQLite —
        # runtime truth (Закон 4.2.1). Без этого сжатая память живёт только
        # в world_state JSON, невидима для LTM-контура (decay/restore).
        # mem_id абстракции: "compressed:" + npc + tick + digest — уникален
        # per-сжатие (урок MEM-D9: md5 от текста каннибализирует повторы;
        # tick различает повторные сжатия).
        if compressed_mems:
            import hashlib as _hl2

            _store = self._layered.store
            _save_mem = getattr(_store, "save_event_memory", None)
            if callable(_save_mem):
                for cm in compressed_mems:
                    _c_digest = _hl2.md5((cm.summary or "").encode("utf-8")).hexdigest()[:12]
                    _save_mem(
                        mem_id=f"compressed:{cm.npc_id}:{cm.tick}:{_c_digest}",
                        campaign_id=campaign_id,
                        mem_data=cm,
                    )
            else:
                logger.debug("[MEM] store без save_event_memory — абстракции только в RAM-кэше")

        # Строим новый кэш: переживают только записи, не вошедшие в абстракции
        kept = [m for m in narrative_cache if id(m) not in _removed_obj_ids]
        new_cache = kept + compressed_mems
        new_cache.sort(key=lambda m: m.importance, reverse=True)
        return tuple(new_cache)

    # ──────────────────────────────────────────────────────────────────────
    # Persistence — единая точка записи в хранилище (Закон 4.1.2)
    # game_loop не вызывает layered_memory напрямую.
    # ──────────────────────────────────────────────────────────────────────
    def persist_world_canon(
        self,
        world_id: str,
        *,
        campaign_id: str,
        source: str,
        payload: Any,
    ) -> str:
        """Запись лора мира в канон. Вызывается при load_campaign."""
        return self._layered.write_world_canon(
            world_id,
            {"campaign_id": campaign_id, "source": source, "payload": payload},
        )

    def persist_campaign_event(
        self,
        campaign_id: str,
        *,
        event: str,
        world_id: str,
        data: Dict[str, Any],
    ) -> str:
        """Запись системного события кампании (load, save, etc)."""
        return self._layered.write_campaign_memory(
            campaign_id,
            {"event": event, "world_id": world_id, **data},
        )

    def persist_npc_note(
        self,
        campaign_id: str,
        *,
        note: str,
        source: str,
    ) -> str:
        """Запись заметки об NPC в журнал кампании."""
        return self._layered.write_npc_memory(
            campaign_id,
            {"note": note, "source": source},
        )

    def read_campaign_history(
        self,
        campaign_id: str,
        *,
        limit: int = 25,
    ) -> List[Dict[str, Any]]:
        """Чтение журнала кампании. Единственная точка чтения из game_loop."""
        return self._layered.read_campaign_memory(campaign_id, limit=limit)

    def persist_campaign_data(
        self,
        campaign_id: str,
        payload: Dict[str, Any],
    ) -> str:
        """Generic запись в журнал кампании. Для специфических случаев
        (DM-ответ, системное событие) использовать именованные методы."""
        return self._layered.write_campaign_memory(campaign_id, payload)

    def persist_dm_response(
        self,
        campaign_id: str,
        *,
        world_id: str,
        location: str,
        actions: List[Any],
        dm_text: str,
    ) -> str:
        """Запись DM-ответа в журнал кампании. Возвращает ID записи."""
        return self._layered.write_campaign_memory(
            campaign_id,
            {
                "world_id": world_id,
                "location": location,
                "actions": actions,
                "dm": dm_text,
            },
        )

    # ──────────────────────────────────────────────────────────────────────
    # Основные методы записи (используются game_loop.py) — ЛЕГАСИ, мигрируют на apply()
    # ──────────────────────────────────────────────────────────────────────

    def get_relationships(self, campaign_id: str) -> Dict[str, Any]:
        # S313: dual-backend holder объявлен Any (duck-typing M1b.4.2) —
        # контракт обоих бэкендов Dict[str, Any]; cast фиксирует его для mypy.
        return cast(Dict[str, Any], self._relationships.get_all(campaign_id))

    def update_beliefs(
        self,
        beliefs: List[Dict[str, Any]],
        new_event: Dict[str, Any],
    ) -> List[Dict[str, Any]]:
        _result = resolve_all(beliefs, new_event)
        # V8-FIX: resolve_all возвращает кортеж (beliefs, resolved), возвращаем первый элемент
        return _result[0] if isinstance(_result, tuple) else _result

    def get_weights_for_decision(
        self,
        campaign_id: str,
        npc_id: str,
        target_ids: List[str],
    ) -> Dict[str, Dict[str, float]]:
        """S128 FIX: Возвращает граф отношений для всех target_ids.
        Шкала: -100.0 .. 100.0 (нормализация выполняется в DecisionHub).
        """
        graph_weights = {}
        for tid in target_ids:
            rel = self._relationships.get_pair(campaign_id, npc_id, tid)
            recent = self._working.get(f"{campaign_id}:{npc_id}")

            recent_pressure = 0.0
            for e in recent:
                if isinstance(e, dict):
                    if e.get("actor") == tid or e.get("target") == tid:
                        recent_pressure += e.get("importance", 0.0)
                # V8-MEM-5 FIX: Фильтруем по target_id или actor_id, а не по npc_id
                elif (hasattr(e, "target_id") and e.target_id == tid) or (hasattr(e, "actor_id") and e.actor_id == tid):
                    recent_pressure += e.importance

            graph_weights[tid] = {
                "trust": rel.get("trust", 0.0),
                "fear": rel.get("fear", 0.0),
                "debt": rel.get("debt", 0.0),
                "recent_pressure": min(recent_pressure, 100.0),
            }
        return graph_weights

    def run_decay_if_needed(
        self,
        campaign_id: str,
        current_tick: int,
        *,
        current_game_day: Optional[int] = None,
        npc_ids: Tuple[str, ...] = (),
        game_days: Optional[float] = None,
    ) -> List[Tuple[str, float]]:
        """
        Применяет уже существующую функцию decay к разнице игровых дней.
        current_game_day — проекция единой оси времени; None сохраняет
        обратную совместимость для тестов и legacy-вызовов (одни игровые сутки).
        """
        last = self._tick_counters.get(campaign_id, 0)
        if current_tick - last < DECAY_EVERY:
            return []
        if current_game_day is None and game_days is None:
            # MEM-D2: легаси-ось (1.0 игрового дня за проход) не согласована
            # с календарём (8640 тиков/сутки → 86× ускорение). Production
            # обязан звать с current_game_day; громко, не молча — новый
            # вызов без календарной оси должен быть виден сразу.
            logger.warning(
                "[MEM-D2] run_decay_if_needed без current_game_day/game_days — "
                f"легаси-ось 1.0 дня за проход (campaign={campaign_id!r}); "
                "переведи вызов на календарную ось memory_day()."
            )
        elapsed_game_days = 1.0 if game_days is None else max(0.0, float(game_days))
        if current_game_day is not None:
            previous_day = self._last_decay_day.get(campaign_id, current_game_day)
            elapsed_game_days = float(max(0, current_game_day - previous_day))
            self._last_decay_day[campaign_id] = current_game_day

        all_weights: List[Tuple[str, float]] = []

        # Старый формат: один буфер на кампанию
        if self._working.get(campaign_id):
            all_weights.extend(
                self._working.apply_decay(
                    campaign_id,
                    game_days=elapsed_game_days,
                    current_game_day=current_game_day,
                )
            )

        # Новый формат: per-NPC буферы (campaign_id:npc_id)
        for key in self._working.get_keys_with_prefix(f"{campaign_id}:"):
            all_weights.extend(
                self._working.apply_decay(
                    key,
                    game_days=elapsed_game_days,
                    current_game_day=current_game_day,
                )
            )

        if current_game_day is not None:
            from app.models.npc_state import EventMemory as _EventMemory

            _load = getattr(self._layered.store, "load_event_memories", None)  # noqa: ENIGMA002
            _save_batch = getattr(self._layered.store, "save_event_memories_batch", None)  # noqa: ENIGMA002
            if callable(_load) and callable(_save_batch):
                for npc_id in sorted(set(npc_ids)):
                    rows = _load(campaign_id, npc_id) or []
                    if not rows:
                        continue
                    changed: List[Dict[str, Any]] = []
                    for row in rows:
                        data = dict(row)
                        try:
                            data["stage"] = MemoryStage(data.get("stage", "FRESH"))
                        except ValueError:
                            data["stage"] = MemoryStage.FRESH
                        data.pop("created_at", None)
                        data.pop("id", None)
                        data.pop("campaign_id", None)
                        memory = _EventMemory(**data)
                        last_day = memory.last_decay_day if memory.last_decay_day is not None else memory.day
                        elapsed_days = max(0, current_game_day - last_day)
                        if elapsed_days <= 0:
                            continue
                        updated = memory.decayed(game_days=float(elapsed_days))
                        from dataclasses import replace as _replace

                        changed.append(
                            vars(_replace(updated, last_decay_day=current_game_day))
                        )
                    if changed:
                        _save_batch(campaign_id, npc_id, changed)

        self._tick_counters[campaign_id] = current_tick
        return all_weights

    def detect_resonance(
        self,
        campaign_id: str,
        npc_id: str,
        actor_id: str = "player",
    ) -> List[Tuple[str, float]]:
        """
        R5.4 — детектирует паттерны в WorkingMemory, возвращает trait deltas.
        Вызывается из python_engines после run_decay_if_needed.
        Возвращает List[(trait_name, delta)] — тот же формат что и run_decay_if_needed.
        """
        # V8-MEM-13 FIX: Фильтруем буфер по npc_id, а не по всей кампании
        key = f"{campaign_id}:{npc_id}"
        events = self._working.get(key)
        if not events:
            return []

        from app.models.npc_state import EventMemory as _EM

        em_events = [e for e in events if isinstance(e, _EM)]

        patterns = self._resonance.detect(em_events, actor_id=actor_id)
        return [(p.trait_name, p.trait_delta) for p in patterns]

    def commit_identity_deltas(
        self,
        campaign_id: str,
        npc_id: str,
        weights: List[Tuple[str, float]],
        provenance: str = "resonance",
        carrier: str = "attitude",
    ) -> None:
        """
        Единый write-path эволюции личности (T1 поглощение + V-4): резонанс,
        promotion и pe_disposition — поставщики, самостоятельной записи нет.
        provenance — источник дельты (Решение 1: история формирования);
        применение журналируется.
        carrier: "attitude" — identity_cache, weights = ДЕЛЬТЫ (clamp 0..1);
                 "disposition" — identity_dispositions, weights = АБСОЛЮТНЫЕ
                 значения D (clamp −1..+1; движок сам считает насыщение).
        Два хранилища разных сущностей — один владелец эволюции (V-4).
        """
        key = f"{campaign_id}:{npc_id}"
        # V8-MEM-16 FIX: Обёрнут в RLock для безопасного read-modify-write
        with self._identity_lock:
            if carrier == "disposition":
                d_cache = self._dispositions_cache.setdefault(key, {})
                for name, value in weights:
                    # Абсолютные значения D: движок уже посчитал насыщение; граница −1..+1
                    d_cache[name] = round(max(-1.0, min(1.0, float(value))), 4)
                if hasattr(self._layered.store, "save_state"):
                    self._layered.store.save_state("identity_dispositions", self._dispositions_cache)
            else:
                cache = self._identity_cache.setdefault(key, {})
                for trait, delta in weights:
                    current = cache.get(trait, 0.0)
                    cache[trait] = round(max(0.0, min(1.0, current + delta)), 4)

                # V8-MEM-7 FIX: Персистируем обновлённый identity_cache
                self._layered.store.save_state(
                    "identity_cache", self._identity_cache
                )  # S313: реализация store шире Protocol
        logger.info(
            f"[IDENTITY] commit carrier={carrier} provenance={provenance} npc={npc_id} deltas={weights}"
        )

    def get_identity_traits(
        self,
        campaign_id: str,
        npc_id: str,
    ) -> Dict[str, float]:
        """
        Возвращает накопленные черты NPC из identity_cache.
        READ: для DecisionHub через DecisionView.identity.active_traits
        """
        key = f"{campaign_id}:{npc_id}"
        return dict(self._identity_cache.get(key, {}))

    def get_dispositions(
        self,
        campaign_id: str,
        npc_id: str,
    ) -> Dict[str, float]:
        """Чтение диспозиций NPC (носитель identity_dispositions, V-4).
        READ: для Appraisal/Decision потребителей (V-5); Drives запрещены."""
        key = f"{campaign_id}:{npc_id}"
        return dict(self._dispositions_cache.get(key, {}))

    def check_identity_promotion(
        self,
        campaign_id: str,
        npc_id: str,
    ) -> List[Tuple[str, float]]:
        """Этап 10: проверяет мета-паттерны в накопленных чертах.

        Если комбинация черт удовлетворяет правилу — генерирует новую черту.
        Возвращает список новых (trait_name, delta) для логирования.
        Новые черты сразу применяются в identity_cache.
        """
        current = self.get_identity_traits(campaign_id, npc_id)
        engine = MemoryPromotionEngine()
        new_traits = engine.check_identity(current)
        if new_traits:
            self.commit_identity_deltas(campaign_id, npc_id, new_traits, provenance="promotion")
        return new_traits
