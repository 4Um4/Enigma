# path: backend/tests/micro/test_memory_lived_chain.py
# Назначение: сквозные проверки EventBus → память → SQLite → загрузка/recall.
# Зависимости: pytest, EventBus, DialogueMemorySubscriber, MemoryManager, SqliteMemoryStore.
# Основные сущности: test_event_identity_reaches_persistent_memory_and_recall.

from pathlib import Path

from app.domain.events import EventDTO
from app.services.events.event_bus import EventBus
from app.services.events.event_identity import next_event_identity
from app.services.events.event_types import EventType
from app.services.events.dialogue_memory_subscriber import DialogueMemorySubscriber
from app.services.memory.layered_memory import LayeredMemory
from app.services.memory.memory_manager import MemoryManager
from app.services.memory.sqlite_store import SqliteMemoryStore
from app.services.memory.working_memory import WorkingMemory


def test_event_identity_reaches_persistent_memory_and_recall(tmp_path: Path) -> None:
    """Финальный bus-id сохраняется в каждой памяти и переживает SQLite round-trip."""
    store = SqliteMemoryStore(tmp_path / "enigma_memory.db")
    manager = MemoryManager(LayeredMemory(store), data_dir=str(tmp_path))
    npc_dict = {"id": "npc_listener", "psyche": {}, "social_stats": {}}
    campaign_id = "memory-lived-chain"
    bus = EventBus()
    scene = {"tick": 42}
    bus.set_identity_provider(lambda event_type, source: next_event_identity(scene, event_type, source))
    subscriber = DialogueMemorySubscriber(
        memory_manager=manager,
        npc_states_provider=lambda: [npc_dict],
        campaign_id_provider=lambda: campaign_id,
    )
    bus.subscribe(EventType.NPC_SPOKE, subscriber.on_event)

    try:
        published = bus.publish(
            EventDTO.create(
                EventType.NPC_SPOKE.value,
                "npc_speaker",
                {
                    "npc_id": "npc_speaker",
                    "target_id": "npc_listener",
                    "event_tick": 42,
                    "text": "Ты помог мне пережить осаду.",
                },
            )
        )
        assert published == [], "Писатель памяти не должен заменять опубликованное событие"
        expected_event_id = str(bus._event_log[-1].id)

        bus.publish(
            EventDTO.create(
                EventType.NPC_SPOKE.value,
                "npc_speaker",
                {
                    "npc_id": "npc_speaker",
                    "target_id": "npc_listener",
                    "event_tick": 42,
                    "text": "Ты помог мне пережить осаду.",
                },
            )
        )
        repeated_event_id = str(bus._event_log[-1].id)
        assert repeated_event_id != expected_event_id, "Повторная публикация схлопнула EventBus identity"

        rows = store.load_event_memories(campaign_id, "npc_listener")
        assert len(rows) == 2, "Повторные эпизоды с одинаковым текстом схлопнулись"
        row_by_event_id = {row["event_id"]: row for row in rows}
        row = row_by_event_id[expected_event_id]
        assert repeated_event_id in row_by_event_id, "Повторный эпизод не сохранён в SQLite"
        assert row["tick"] == 42, "Событийное время потеряно при записи памяти"
        assert row["summary"] == "Ты помог мне пережить осаду."

        restored = manager.load_narrative_from_sqlite(campaign_id, "npc_listener")
        assert restored is not None and len(restored) == 2, "Память не восстановилась из SQLite"
        restored_by_event_id = {memory.event_id: memory for memory in restored}
        recalled = manager.recall(restored, trigger_tags=(EventType.NPC_SPOKE.value,))
        assert len(recalled) == 2, "Оба пережитых эпизода недоступны recall-потребителю"
        assert set(restored_by_event_id) == {expected_event_id, repeated_event_id}
        assert restored_by_event_id[expected_event_id].summary == row["summary"]
        assert restored_by_event_id[expected_event_id].tick == row["tick"]

        # Проверяем существующую игровую операцию изменения записи, не
        # подменяя календарное время event_tick временем забывания.
        working = WorkingMemory(maxlen=20)
        working.push(f"{campaign_id}:npc_listener", restored_by_event_id[expected_event_id])
        working.apply_decay(f"{campaign_id}:npc_listener", game_days=2.0)
        changed = working.get(f"{campaign_id}:npc_listener")[0]
        assert changed.importance < restored_by_event_id[expected_event_id].importance, (
            "Игровой decay не изменил живое воспоминание"
        )
        assert changed.event_id == expected_event_id, "Изменение памяти потеряло причинную identity"
        assert changed.tick == row["tick"], "Изменение памяти переписало время исходного события"
        store.save_event_memories_batch(campaign_id, "npc_listener", [vars(changed)])
        reloaded = manager.load_narrative_from_sqlite(campaign_id, "npc_listener")
        assert reloaded is not None and len(reloaded) == 2, "Изменённое воспоминание не пережило сохранение"
        reloaded_by_event_id = {memory.event_id: memory for memory in reloaded}
        assert reloaded_by_event_id[expected_event_id].importance == changed.importance, (
            "Изменение важности потерялось при save/load"
        )
        assert reloaded_by_event_id[expected_event_id].event_id == expected_event_id
        assert reloaded_by_event_id[expected_event_id].tick == 42

        second_day_weights = manager.run_decay_if_needed(
            campaign_id,
            current_tick=100,
            current_game_day=2,
            npc_ids=("npc_listener",),
        )
        assert second_day_weights == [], "DB decay неожиданно изменил личностные дельты"
        after_day_two = manager.load_narrative_from_sqlite(campaign_id, "npc_listener")
        assert after_day_two is not None
        after_by_id = {memory.event_id: memory for memory in after_day_two}
        assert after_by_id[expected_event_id].importance < reloaded_by_event_id[expected_event_id].importance
        assert after_by_id[expected_event_id].last_decay_day == 2

        same_day_weights = manager.run_decay_if_needed(
            campaign_id,
            current_tick=110,
            current_game_day=2,
            npc_ids=("npc_listener",),
        )
        assert same_day_weights == []
        after_same_day = manager.load_narrative_from_sqlite(campaign_id, "npc_listener")
        assert after_same_day is not None
        after_same_day_by_id = {memory.event_id: memory for memory in after_same_day}
        assert after_same_day_by_id[expected_event_id].importance == after_by_id[expected_event_id].importance

        resumed = manager.run_decay_if_needed(
            campaign_id,
            current_tick=120,
            current_game_day=5,
            npc_ids=("npc_listener",),
        )
        assert resumed == []
        after_resume = manager.load_narrative_from_sqlite(campaign_id, "npc_listener")
        assert after_resume is not None
        # При game_day > 2 запись может перейти в FORGOTTEN и исчезнуть из
        # active read projection; SQLite history остаётся доступна напрямую.
        history = store.load_event_memories(campaign_id, "npc_listener")
        history_by_event_id = {row["event_id"]: row for row in history}
        assert history_by_event_id[expected_event_id]["last_decay_day"] == 5
        assert history_by_event_id[expected_event_id]["importance"] < (
            after_same_day_by_id[expected_event_id].importance
        )
    finally:
        store.close()
