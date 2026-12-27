# path: backend/tests/micro/test_event_bus_last_published_audit.py
# Назначение: MEMORY-IDENTITY-01 — READ-ONLY аудит адаптера EventBus.last_published.
#   Пять проверок Мастера: вложенная публикация, неудачная публикация, clear(),
#   enqueue_for_tick vs publish, параллельность (доказательство отсутствия в runtime).
# Зависимости: pytest, EventBus, SpatialEventDetector, EventDTO.
# Основные сущности: TestLastPublishedAudit.
# Ограничения: READ-ONLY — код шины и детектора аудитом не изменяется.

from pathlib import Path

import pytest

from app.domain.events import EventDTO
from app.services.events import event_bus as _eb_module
from app.services.events.event_bus import EventBus
from app.services.events.event_identity import next_event_identity
from app.services.events.event_types import EventType
from app.services.spatial.spatial_event_detector import SpatialEventDetector


@pytest.fixture()
def bus(monkeypatch: pytest.MonkeyPatch) -> EventBus:
    """Свежая шина вместо singleton — изоляция от прод-подписок."""
    instance = EventBus()
    monkeypatch.setattr(_eb_module, "_bus", instance)
    return instance


def _spoke(source: str, text: str) -> EventDTO:
    return EventDTO.create(
        EventType.NPC_SPOKE.value,
        source,
        {"npc_id": source, "target_id": "player", "event_tick": 35, "text": text},
    )


def _moved(source: str, node_from: str, node_to: str) -> EventDTO:
    return EventDTO.create(
        EventType.NPC_MOVED.value,
        source,
        {"from_node": node_from, "to_node": node_to, "x": 1.0, "y": 2.0, "event_tick": 35},
        visibility="public",
        radius=15.0,
        persistence_level="working",
    )


class TestLastPublishedAudit:
    """Аудит адаптера last_published (MEMORY-IDENTITY-01, перед коммитом)."""

    def test_1_nested_publish_does_not_leak_foreign_identity(
        self, bus: EventBus
    ) -> None:
        """Вложенная публикация: издатель spatial-события не получает чужой
        canonical ID — fail-safe детектора отбрасывает объект с другой
        identity (type, source) и отдаёт provisional своего события."""
        from app.services.events.event_identity import next_event_identity as _next

        scene = {"tick": 35}
        bus.set_identity_provider(lambda t, s: _next(scene, t, s))

        # Обработчик spatial-события публикует вложенное РАЗНОТИПНОЕ событие
        # (прецедент social_action_subscriber: обработчик → claim/spoke/attack).
        def _nested_publisher(event: EventDTO) -> None:
            bus.publish(_spoke("nested_speaker", "вложенная реплика"))

        bus.subscribe(EventType.NPC_MOVED, _nested_publisher)

        events = SpatialEventDetector().detect_and_publish(
            {"npc_walker": (0.0, 0.0, "tavern:bar")},
            {"tick": 35, "npc_positions": {"npc_walker": {"local_position": {"x": 1.0, "y": 1.0}, "position": "tavern:hall"}}},
        )
        assert len(events) == 1
        returned = events[0]
        # Fail-safe: identity (type, source) вложенного NPC_SPOKE не совпала —
        # издатель получил СВОЙ provisional объект (timestamp остался 0.0),
        # а не canonical вложенного события (timestamp=35).
        assert returned.type == EventType.NPC_MOVED.value
        assert returned.timestamp == 0.0, (
            "детектор получил чужой финализированный объект вместо своего provisional"
        )
        assert str(returned.id) == str(_moved("npc_walker", "tavern:bar", "tavern:hall").id), (
            "provisional seed собственного события изменён"
        )

    def test_1b_nested_publish_same_type_source_is_documented_boundary(
        self, bus: EventBus
    ) -> None:
        """Граница контракта: вложенная публикация ТОГО ЖЕ (type, source)
        неразличима по (type, source). Сценарий отсутствует в runtime:
        подписчиков на NPC_MOVED/NPC_PROXIMITY_* в проде нет (grep 0),
        повторный publish того же (type, source) из обработчика был бы
        бесконечной рекурсией. Тест фиксирует наблюдаемую семантику
        «last_published = последний финализированный» честно, без маскировки."""
        seen: list[EventDTO] = []

        def _reentrant_handler(event: EventDTO) -> None:
            if not seen:  # защита от бесконечной рекурсии (сценарий отсутствует)
                seen.append(event)
                bus.publish(_moved(event.source, "tavern:hall", "tavern:yard"))

        bus.subscribe(EventType.NPC_MOVED, _reentrant_handler)
        # Живая сцена в замыкании (как прод: game_loop:396-405) — счётчик
        # ordinals персистентен между вызовами, не пересоздаётся.
        scene = {"tick": 35}
        bus.set_identity_provider(lambda t, s: next_event_identity(scene, t, s))
        bus.publish(_moved("npc_walker", "tavern:bar", "tavern:hall"))
        # После вложенной публикации last_published — вложенное событие
        # (второй ordinal), семантика «последний» не маскируется.
        assert bus.last_published is not None
        assert bus.last_published.type == EventType.NPC_MOVED.value
        assert str(bus.last_published.id) != str(seen[0].id), (
            "вложенный publish того же (type, source) обязан иметь собственный ordinal"
        )

    def test_2_failed_provider_keeps_this_event_identity(self, bus: EventBus) -> None:
        """Неудачная публикация (LookupError в provider): last_published —
        provisional объект ЭТОЙ публикации, не устаревший от предыдущей."""
        first = _spoke("npc_first", "успешная реплика")
        bus.set_identity_provider(lambda t, s: next_event_identity({"tick": 35}, t, s))
        bus.publish(first)
        assert bus.last_published is not None

        # Вторая публикация без сцены → LookupError → provisional fallback
        bus.set_identity_provider(lambda t, s: (_ for _ in ()).throw(LookupError("no scene")))
        second = _spoke("npc_second", "реплика без сцены")
        bus.publish(second)

        assert bus.last_published is not None
        assert bus.last_published.type == EventType.NPC_SPOKE.value
        assert bus.last_published.source == "npc_second", (
            "last_published вернул объект чужой публикации"
        )
        assert str(bus.last_published.id) == str(second.id), (
            "provisional id события при неудачной финализации подменён"
        )

    def test_2b_handler_failure_dlq_keeps_finalized_identity(self, bus: EventBus) -> None:
        """Неудачная обработка (retry + DLQ): publish не бросает,
        last_published = финализированный объект этого события."""

        def _broken_handler(event: EventDTO) -> None:
            raise RuntimeError("обработчик сломан")

        scene = {"tick": 35}
        bus.set_identity_provider(lambda t, s: next_event_identity(scene, t, s))
        bus.subscribe(EventType.NPC_SPOKE, _broken_handler)

        event = _spoke("npc_speaker", "реплика в DLQ")
        results = bus.publish(event)  # не бросает

        assert results == []
        assert bus.last_published is not None
        assert bus.last_published.source == "npc_speaker"
        assert str(bus.last_published.id) == str(bus.get_recent_events(1)[-1].id), (
            "last_published расходится с финализированным событием в шине"
        )

    def test_3_clear_resets_last_published(self, bus: EventBus) -> None:
        """clear(): состояние адаптера сбрасывается вместе с остальным."""
        bus.set_identity_provider(lambda t, s: next_event_identity({"tick": 35}, t, s))
        bus.publish(_spoke("npc_speaker", "реплика"))
        assert bus.last_published is not None

        bus.clear()
        assert bus.last_published is None, "clear() не сбросил last_published"

    def test_4_enqueue_and_publish_track_own_event(self, bus: EventBus) -> None:
        """enqueue_for_tick и publish: last_published соответствует именно
        последнему финализированному событию; identity объектов очереди
        не смешивается с identity published-событий."""
        scene = {"tick": 35}
        bus.set_identity_provider(lambda t, s: next_event_identity(scene, t, s))

        queued = _moved("npc_walker", "tavern:bar", "tavern:hall")
        bus.enqueue_for_tick(queued)
        assert bus.last_published is not None
        assert bus.last_published.source == "npc_walker"
        assert bus.last_published.timestamp == 35.0, "enqueue не финализировал identity"
        flushed = bus.flush_tick_queue()
        assert len(flushed) == 1
        assert str(flushed[0].id) == str(bus.last_published.id), (
            "identity в очереди расходится с last_published"
        )

        published = _spoke("npc_speaker", "реплика")
        bus.publish(published)
        assert bus.last_published is not None
        assert bus.last_published.source == "npc_speaker", (
            "publish перезаписал last_published, но идентичность не его"
        )
        # Повторный enqueue того же provisional объекта = отдельное событие
        # (каждый publish/enqueue = собственный ordinal, Закон 5.1).
        bus.enqueue_for_tick(queued)
        assert bus.last_published is not None
        assert str(bus.last_published.id) != str(flushed[0].id), (
            "повторная постановка схлопнула identity двух событий"
        )
        bus.flush_tick_queue()

    def test_5_parallel_publish_absent_in_runtime(self, bus: EventBus) -> None:
        """Параллельные вызовы: сценарий отсутствует в runtime.
        Доказательство (координаты, не исполняемые здесь):
        - единственный читатель last_published в app/ — spatial_event_detector.py:175;
        - все 18 прод-вызовов bus.publish — в главном тик-потоке
          (окна lock_for_tick..unlock_tick, game_loop.py:384-407);
        - фоновые потоки app/ (llm/client.py:159 heartbeat, dm_agent.py:1158
          producer, llm/downloader.py:162-163) не вызывают publish.
        Тест закрепляет одно-поточную семантику: чтение сразу после publish
        в том же потоке возвращает объект этой публикации."""
        scene = {"tick": 35}
        bus.set_identity_provider(lambda t, s: next_event_identity(scene, t, s))
        mine = _spoke("npc_speaker", "реплика главного потока")
        bus.publish(mine)
        assert bus.last_published is not None
        assert str(bus.last_published.id) == str(bus.get_recent_events(1)[-1].id), (
            "одно-поточное чтение сразу после publish вернуло чужую идентичность"
        )
