# path: backend/tests/micro/test_memory_identity_01.py
# Назначение: MEMORY-IDENTITY-01 — целостность идентичности событий spatial-ветки:
#   detect_and_publish → шина (canonical id) → phase_2_events → Phase 3 → Memory → SQLite → load.
# Зависимости: pytest, EventBus, SpatialEventDetector, MemoryManager, phases.memory.
# Основные сущности: test_spatial_memory_carries_bus_identity,
#                    test_spatial_memories_of_different_ticks_not_cannibalized,
#                    test_spoke_memory_identity_matches_bus, test_reload_preserves_identity.

from pathlib import Path

import pytest

from app.domain.events import EventDTO
from app.services.dto import _TickContext
from app.services.events import event_bus as _eb_module
from app.services.events.event_bus import EventBus
from app.services.events.event_identity import next_event_identity
from app.services.events.event_types import EventType
from app.services.memory.layered_memory import LayeredMemory
from app.services.memory.memory_manager import MemoryManager
from app.services.memory.sqlite_store import SqliteMemoryStore
from app.services.phases.memory import execute_memory_phase
from app.services.spatial.spatial_event_detector import SpatialEventDetector


@pytest.fixture()
def isolated_bus(monkeypatch: pytest.MonkeyPatch) -> EventBus:
    """Свежая шина вместо singleton — изоляция от прод-подписок."""
    bus = EventBus()
    monkeypatch.setattr(_eb_module, "_bus", bus)
    return bus


def _make_scene(tick: int, npc_positions: dict) -> dict:
    """Прод-форма scene_state: тик сцены + игровые секунды (1 тик = 10 с)."""
    return {
        "tick": tick,
        "game_time_seconds": tick * 10,
        "npc_positions": npc_positions,
    }


def _run_spatial_tick(
    bus: EventBus,
    scene: dict,
    old_positions: dict,
    npc_dict: dict,
) -> list:
    """Прод-форму Фазы 2+3: детектор публикует в шину, список уходит в Phase 3."""
    events = SpatialEventDetector().detect_and_publish(old_positions, scene)
    assert events, "детектор не создал spatial-событие"
    ctx = _TickContext(
        campaign_id="memory-identity-01",
        scene_state=scene,
        tick_number=int(scene["tick"]),
        phase_2_events=list(events),
        npc_states=[npc_dict],
    )
    execute_memory_phase(ctx, _manager_holder["manager"])
    return events


_manager_holder: dict = {}


def test_spatial_memory_carries_bus_identity(
    tmp_path: Path, isolated_bus: EventBus, monkeypatch: pytest.MonkeyPatch
) -> None:
    """MEMORY-IDENTITY-01: id в шине, памяти и SQLite — ОДИН canonical.
    На прежнем коде Phase 3 получал provisional-объект (bus финализирует только
    свою копию) и писал в память provisional id вместо canonical."""
    store = SqliteMemoryStore(tmp_path / "enigma_memory.db")
    _manager_holder["manager"] = MemoryManager(LayeredMemory(store), data_dir=str(tmp_path))
    scene = _make_scene(35, {"npc_walker": {"local_position": {"x": 1.0, "y": 1.0}, "position": "tavern:fireplace"}})
    isolated_bus.set_identity_provider(lambda t, s: next_event_identity(scene, t, s))
    try:
        events = _run_spatial_tick(
            isolated_bus,
            scene,
            {"npc_walker": (0.0, 0.0, "tavern:bar")},
            {"id": "npc_walker", "psyche": {}, "social_stats": {}},
        )

        canonical_id = str(events[0].id)
        recent = isolated_bus.get_recent_events(1)[-1]
        assert str(recent.id) == canonical_id, "детектор вернул не финализированное событие"

        rows = store.load_event_memories("memory-identity-01", "npc_walker")
        assert len(rows) == 1, "запись памяти не сохранилась"
        assert rows[0]["event_id"] == canonical_id, (
            f"MEMORY-IDENTITY-01: SQLite хранит {rows[0]['event_id']!r}, "
            f"canonical bus-id — {canonical_id!r}"
        )

        restored = _manager_holder["manager"].load_narrative_from_sqlite("memory-identity-01", "npc_walker")
        assert restored is not None and len(restored) == 1
        assert restored[0].event_id == canonical_id, "загрузка из SQLite изменила идентичность события"
    finally:
        store.close()
        _manager_holder.clear()


def test_spatial_memories_of_different_ticks_not_cannibalized(
    tmp_path: Path, isolated_bus: EventBus
) -> None:
    """Прежний дефект: provisional id не зависит от тика (timestamp=0.0),
    summary без-текстового npc_moved постоянен → mem_id один на ВСЕ
    перемещения NPC за игру — SQLite каннибализировал историю движения."""
    store = SqliteMemoryStore(tmp_path / "enigma_memory.db")
    _manager_holder["manager"] = MemoryManager(LayeredMemory(store), data_dir=str(tmp_path))
    npc_dict = {"id": "npc_walker", "psyche": {}, "social_stats": {}}
    try:
        # Тик 35: bar → fireplace
        scene_a = _make_scene(35, {"npc_walker": {"local_position": {"x": 1.0, "y": 1.0}, "position": "tavern:fireplace"}})
        isolated_bus.set_identity_provider(lambda t, s: next_event_identity(scene_a, t, s))
        _run_spatial_tick(isolated_bus, scene_a, {"npc_walker": (0.0, 0.0, "tavern:bar")}, npc_dict)

        # Тик 36: fireplace → hall
        scene_b = _make_scene(36, {"npc_walker": {"local_position": {"x": 2.0, "y": 2.0}, "position": "tavern:hall"}})
        isolated_bus.set_identity_provider(lambda t, s: next_event_identity(scene_b, t, s))
        _run_spatial_tick(isolated_bus, scene_b, {"npc_walker": (1.0, 1.0, "tavern:fireplace")}, npc_dict)

        rows = store.load_event_memories("memory-identity-01", "npc_walker")
        ids = {row["event_id"] for row in rows}
        assert len(rows) == 2, (
            f"MEMORY-IDENTITY-01: два перемещения в разные тики схлопнулись в {len(rows)} строку(и) — "
            "provisional id стал постоянным идентификатором"
        )
        assert len(ids) == 2, "разные тики дали одинаковую идентичность события"
        # event_tick различим: время события сохранилось в каждой записи
        ticks = sorted(row["tick"] for row in rows)
        assert ticks == [35, 36], "время события потеряно при каннибализации"
    finally:
        store.close()
        _manager_holder.clear()


def test_spoke_memory_identity_matches_bus(
    tmp_path: Path, isolated_bus: EventBus
) -> None:
    """Контроль: реплика через шину (DialogueMemorySubscriber) несёт canonical id —
    паритет со spatial после патча."""
    from app.services.events.dialogue_memory_subscriber import DialogueMemorySubscriber

    store = SqliteMemoryStore(tmp_path / "enigma_memory.db")
    manager = MemoryManager(LayeredMemory(store), data_dir=str(tmp_path))
    npc_dict = {"id": "npc_listener", "psyche": {}, "social_stats": {}}
    scene = _make_scene(35, {})
    isolated_bus.set_identity_provider(lambda t, s: next_event_identity(scene, t, s))
    subscriber = DialogueMemorySubscriber(
        memory_manager=manager,
        npc_states_provider=lambda: [npc_dict],
        campaign_id_provider=lambda: "memory-identity-01",
    )
    isolated_bus.subscribe(EventType.NPC_SPOKE, subscriber.on_event)
    try:
        published = isolated_bus.publish(
            EventDTO.create(
                EventType.NPC_SPOKE.value,
                "npc_speaker",
                {
                    "npc_id": "npc_speaker",
                    "target_id": "npc_listener",
                    "event_tick": 35,
                    "text": "Слушай, что было у кузнеца.",
                },
            )
        )
        assert published == []
        canonical_id = str(isolated_bus.get_recent_events(1)[-1].id)

        rows = store.load_event_memories("memory-identity-01", "npc_listener")
        assert len(rows) == 1
        assert rows[0]["event_id"] == canonical_id, "реплика потеряла canonical bus-id в памяти"
    finally:
        store.close()


def test_reload_preserves_identity(tmp_path: Path, isolated_bus: EventBus) -> None:
    """Сохранение и загрузка не меняют идентичность: round-trip SQLite."""
    store = SqliteMemoryStore(tmp_path / "enigma_memory.db")
    _manager_holder["manager"] = MemoryManager(LayeredMemory(store), data_dir=str(tmp_path))
    scene = _make_scene(35, {"npc_walker": {"local_position": {"x": 1.0, "y": 1.0}, "position": "tavern:fireplace"}})
    isolated_bus.set_identity_provider(lambda t, s: next_event_identity(scene, t, s))
    try:
        events = _run_spatial_tick(
            isolated_bus,
            scene,
            {"npc_walker": (0.0, 0.0, "tavern:bar")},
            {"id": "npc_walker", "psyche": {}, "social_stats": {}},
        )
        canonical_id = str(events[0].id)

        # Первая загрузка
        first = _manager_holder["manager"].load_narrative_from_sqlite("memory-identity-01", "npc_walker")
        assert first is not None and len(first) == 1
        assert first[0].event_id == canonical_id

        # Повторная загрузка — идентичность стабильна
        second = _manager_holder["manager"].load_narrative_from_sqlite("memory-identity-01", "npc_walker")
        assert second is not None
        assert [m.event_id for m in second] == [m.event_id for m in first], (
            "повторная загрузка изменила идентичность записей"
        )
        assert second[0].event_id == canonical_id
    finally:
        store.close()
        _manager_holder.clear()
