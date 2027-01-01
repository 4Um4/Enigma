"""path: /project/backend/tests/micro/test_mem7_no_duplicate_episode.py

Назначение: MEM-D7 (остаток) — один факт — одно место в RAM-кэше.
    Fallback-канал (dialogue_line в except-ветке npc_dialogue_subscriber)
    наследует event_id позвоночника NPC_SPOKE (ADR-O-404); тот же факт
    доходит до MemoryManager.apply дважды (основной DialogueMemorySubscriber
    + fallback при сбое STM). Прежде apply дублировал эпизод в
    narrative_cache (SQLite-строка едина по mem_id, RAM — два).
    Инварианты: (1) повторный apply того же event_id не плодит эпизод —
    свежая версия заменяет прежнюю; (2) записи без event_id не дедуплицируются
    (legacy-сеялки); (3) разные event_id живут как разные эпизоды.
Зависимости: app.services.memory.memory_manager, app.services.memory.layered_memory,
    app.services.memory.sqlite_store, app.domain.events, app.services.npc.npc_loader.
Основные сущности: тесты дедупликации MemoryManager.apply.
"""

from __future__ import annotations

import tempfile
import uuid
from pathlib import Path

from app.domain.events import EventDTO
from app.services.memory.layered_memory import LayeredMemory
from app.services.memory.memory_manager import MemoryManager
from app.services.memory.sqlite_store import SqliteMemoryStore
from app.services.npc.npc_loader import load_l2_state_from_runtime_dict

CAMPAIGN = "mem7_camp"


def _manager(tmp_path: Path) -> MemoryManager:
    store = SqliteMemoryStore(tmp_path / "mem7.db")
    return MemoryManager(LayeredMemory(store), data_dir=str(tmp_path))


def _spoke(event_id: uuid.UUID, text: str = "привет") -> EventDTO:
    return EventDTO.create(
        event_type="npc_spoke",
        source="spk1",
        payload={"npc_id": "npc1", "text": text, "event_tick": 1},
        timestamp=1.0,
        event_id=event_id,
    )


def test_same_event_id_replaces_not_duplicates(tmp_path) -> None:
    """Основной канал + fallback: один event_id → один эпизод в RAM."""
    mm = _manager(tmp_path)
    st = load_l2_state_from_runtime_dict({"id": "npc1"})
    eid = uuid.uuid5(uuid.NAMESPACE_DNS, "same-fact")
    mm.apply(_spoke(eid), st, campaign_id=CAMPAIGN)
    mm.apply(_spoke(eid), st, campaign_id=CAMPAIGN)  # fallback-канал
    ids = [m.event_id for m in st.narrative_cache]
    assert len(ids) == len(set(ids)), f"дубль эпизода в RAM: {ids}"
    assert ids.count(str(eid)) == 1


def test_legacy_entries_without_event_id_not_deduped(tmp_path) -> None:
    """Записи без event_id (legacy-сеялки) не считаются одним фактом."""
    mm = _manager(tmp_path)
    st = load_l2_state_from_runtime_dict({"id": "npc1"})
    mm.apply(_spoke(uuid.uuid5(uuid.NAMESPACE_DNS, "a")), st, campaign_id=CAMPAIGN)
    # Имитация legacy: ручная запись без event_id (прецедент сеялок);
    # dataclasses.replace — разрешённый способ (СПРАВОЧНИК §4, правило адаптеров)
    from dataclasses import replace as _dc_replace

    from app.models.npc_state import EventMemory, MemoryStage

    legacy = EventMemory(
        event_type="secret_origin", target_id="", emotion_tag="neutral", day=-1000,
        importance=1.0, npc_id="npc1", stage=MemoryStage.FRESH, summary="сеялка",
    )
    st = _dc_replace(st, narrative_cache=st.narrative_cache + (legacy,))
    mm.apply(_spoke(uuid.uuid5(uuid.NAMESPACE_DNS, "b")), st, campaign_id=CAMPAIGN)
    summaries = [m.summary for m in st.narrative_cache]
    assert summaries.count("сеялка") == 1, "legacy-запись потеряна дедупом"


def test_different_event_ids_are_separate_episodes(tmp_path) -> None:
    """Две реплики (разные event_id) — два эпизода (не анти-шум-каннибализация)."""
    mm = _manager(tmp_path)
    st = load_l2_state_from_runtime_dict({"id": "npc1"})
    mm.apply(_spoke(uuid.uuid5(uuid.NAMESPACE_DNS, "e1"), "первая"), st, campaign_id=CAMPAIGN)
    mm.apply(_spoke(uuid.uuid5(uuid.NAMESPACE_DNS, "e2"), "вторая"), st, campaign_id=CAMPAIGN)
    assert len(st.narrative_cache) == 2
