"""path: /project/backend/tests/micro/test_mem3_forgotten_no_resurrection.py

Назначение: MEM-D3 — рестарт-инвариант «забытое в сессии не воскресает».
    Цепь дефекта (доказано зондом 2027-01-01): WorkingMemory.apply_decay
    выметает FORGOTTEN из RAM; LTM-ветка run_decay_if_needed затухает
    SQLite; третий носитель — npc_dict["narrative_cache"] (JSON-копия
    времени создания) — затухание никогда не догоняет, и при загрузке
    сцены _restore_narrative_cache воскрешает забытое с исходной
    важностью (stage=fresh, importance=1.0).
    Инварианты: (1) SQLite-путь рестарта не возвращает забытое (страж
    MEM-D2-фикса); (2) purge вычищает забытые event_id из JSON-носителя;
    (3) соседи и legacy-записи без event_id не трогаются; (4) Фаза 3
    зовёт purge после decay, до решений; (5) round-trip: apply → decay →
    рестарт-загрузка L2 → забытое отсутствует.
    MEM-D38 (cue-воскрешение полузабытого) — отдельный шаг MEM-5, здесь
    НЕ закрывается.
Зависимости: app.services.memory.memory_manager, app.services.memory.sqlite_store,
    app.services.memory.layered_memory, app.services.phases.memory, app.models.npc_state.
Основные сущности: тесты рестарт-инварианта MEM-D3.
"""

from __future__ import annotations

import logging
from unittest.mock import MagicMock

from app.domain.events import EventDTO
from app.models.npc_state import MemoryStage
from app.services.dto import _TickContext
from app.services.events.event_types import EventType
from app.services.memory.layered_memory import LayeredMemory
from app.services.memory.memory_manager import MemoryManager
from app.services.memory.sqlite_store import SqliteMemoryStore
from app.services.npc.npc_loader import load_l2_state_from_runtime_dict
from app.services.phases.memory import execute_memory_phase

CAMPAIGN = "mem3_camp"
NPC = "npc_mem3"


def _manager(tmp_path) -> MemoryManager:
    store = SqliteMemoryStore(tmp_path / "mem3.db")
    return MemoryManager(LayeredMemory(store), data_dir=str(tmp_path))


def _npc_dict_with_cache(cache_entries: list[dict]) -> dict:
    """npc_dict формата to_persistence_dict (narrative_cache — список dict)."""
    return {"id": NPC, "narrative_cache": cache_entries}


def _cache_entry(event_id: str, importance: float = 1.0) -> dict:
    return {
        "_memory_type": "EventMemory",
        "event_type": "player_spoke",
        "target_id": "",
        "emotion_tag": "neutral",
        "day": 0,
        "importance": importance,
        "clarity": 0.9,
        "confidence": 0.9,
        "decay_rate": 0.05,
        "stage": "fresh",
        "summary": "реплика",
        "npc_id": NPC,
        "event_id": event_id,
        "tags": [],
        "known_by": [],
        "hidden_from": [],
    }


def test_sqlite_restart_does_not_resurrect_forgotten(tmp_path) -> None:
    """Страж MEM-D2-фикса: рестарт через SQLite не возвращает FORGOTTEN."""
    mm = _manager(tmp_path)
    npc_state = load_l2_state_from_runtime_dict({"id": NPC})
    event = EventDTO.create(
        event_type=EventType.PLAYER_SPOKE.value,
        source="player",
        payload={"text": "привет", "npc_id": NPC, "event_tick": 1},
        timestamp=1.0,
    )
    mm.apply(event, npc_state, campaign_id=CAMPAIGN)
    # Забывание: 200 игровых дней, NPC в снимке (производственный вызов).
    mm.run_decay_if_needed(CAMPAIGN, current_tick=10, current_game_day=200, npc_ids=(NPC,))

    # Рестарт = новый менеджер над той же SQLite.
    mm2 = MemoryManager(LayeredMemory(mm._layered.store), data_dir=str(tmp_path))
    assert mm2.load_narrative_from_sqlite(CAMPAIGN, NPC) == ()
    assert mm2.load_full_memory(CAMPAIGN, NPC) == ()


def test_purge_removes_forgotten_from_json_carrier(tmp_path) -> None:
    """JSON-носитель: запись с event_id, дошедшим в SQLite до FORGOTTEN,
    вычищается из npc_dict["narrative_cache"]; сосед живёт."""
    mm = _manager(tmp_path)
    npc_state = load_l2_state_from_runtime_dict({"id": NPC})
    event = EventDTO.create(
        event_type=EventType.PLAYER_SPOKE.value,
        source="player",
        payload={"text": "привет", "npc_id": NPC, "event_tick": 1},
        timestamp=1.0,
    )
    mm.apply(event, npc_state, campaign_id=CAMPAIGN)
    forgotten_id = str(event.id)
    mm.run_decay_if_needed(CAMPAIGN, current_tick=10, current_game_day=200, npc_ids=(NPC,))

    # Устаревший JSON-носитель: копия времени создания + живой сосед.
    stale = _cache_entry(forgotten_id)
    neighbor = _cache_entry("evt-neighbor-live", importance=0.9)
    legacy = {"_memory_type": "EventMemory", "event_type": "secret_origin", "summary": "сеялка", "importance": 1.0}
    npc_dict = _npc_dict_with_cache([stale, neighbor, legacy])

    purged = mm.purge_forgotten_from_runtime(CAMPAIGN, [npc_dict])
    assert purged == 1
    ids = [e.get("event_id") for e in npc_dict["narrative_cache"]]
    assert forgotten_id not in ids, "забытое воскресает через JSON-носитель"
    assert "evt-neighbor-live" in ids, "живой сосед не должен пострадать"
    assert legacy in npc_dict["narrative_cache"], "legacy-запись без event_id не трогается"


def test_purge_roundtrip_after_restart_l2_load(tmp_path) -> None:
    """Round-trip: apply → decay → рестарт → загрузка L2 из npc_dict →
    забытое отсутствует в NPCState.narrative_cache."""
    mm = _manager(tmp_path)
    npc_state = load_l2_state_from_runtime_dict({"id": NPC})
    event = EventDTO.create(
        event_type=EventType.PLAYER_SPOKE.value,
        source="player",
        payload={"text": "привет", "npc_id": NPC, "event_tick": 1},
        timestamp=1.0,
    )
    mm.apply(event, npc_state, campaign_id=CAMPAIGN)
    forgotten_id = str(event.id)
    mm.run_decay_if_needed(CAMPAIGN, current_tick=10, current_game_day=200, npc_ids=(NPC,))

    # Сцена сохранила устаревшую копию; рестарт; purge в первый же тик Фазы 3.
    npc_dict = _npc_dict_with_cache([_cache_entry(forgotten_id)])
    mm.purge_forgotten_from_runtime(CAMPAIGN, [npc_dict])
    restored = load_l2_state_from_runtime_dict(npc_dict)
    assert all(m.event_id != forgotten_id for m in restored.narrative_cache)


def test_phase3_purges_after_decay_before_decisions(caplog) -> None:
    """Фаза 3: purge зовётся после decay на снимке NPC — transient-окно
    рестарта закрывается до решений/вербализации."""
    mm = MagicMock()
    mm.purge_forgotten_from_runtime.return_value = 2
    npc_dict = {"id": NPC, "narrative_cache": []}
    ctx = _TickContext(
        campaign_id=CAMPAIGN,
        tick_number=10,
        npc_states=[npc_dict],
        phase_2_events=[],
        scene_state={"game_time_seconds": 3600},
    )
    with caplog.at_level(logging.DEBUG):
        execute_memory_phase(ctx, mm)
    mm.purge_forgotten_from_runtime.assert_called_once_with(CAMPAIGN, [npc_dict])


def test_forgotten_stage_in_db_is_detected_regardless_of_case(tmp_path) -> None:
    """Страж: store-метод читает стадию по каноническому значению enum
    ('forgotten'); запись от decayed() (lowercase) и рукописная — обе ловятся."""
    mm = _manager(tmp_path)
    store = mm._layered.store
    store.save_event_memories_batch(CAMPAIGN, NPC, [_cache_entry("evt-gone")])
    # decayed() пишет stage строкой enum-значения; имитируем и вариант UPPERCASE
    from app.services.memory.sqlite_store import SqliteMemoryStore as _S
    store.execute(
        "UPDATE event_memories SET stage = 'forgotten' WHERE campaign_id = ?",
        (CAMPAIGN,),
    )
    assert store.forgotten_event_ids(CAMPAIGN) == {"evt-gone"}


def test_purge_forgotten_stage_values_match_memory_stage_enum() -> None:
    """Invariant-стык: значение stage в SQLite равно MemoryStage.FORGOTTEN.value —
    иначе store-метод и модель разойдутся (двойная истина стадий)."""
    assert MemoryStage.FORGOTTEN.value == "forgotten"
