"""path: /project/backend/tests/micro/test_mem41_identity_single_call.py

Назначение: MEM-D41 — identity-провайдер вызывается РОВНО ОДИН раз на publish.
    Дефект (реестр): двойной вызов в _finalize_identity (try + повтор после
    except) — каждый publish сжигал 2 ординала; детерминированно, но
    семантика ординалов искажена (пропуски чисел, сдвиг нумерации).
    Инварианты: (1) провайдер вызван 1 раз на publish; (2) ординалы
    последовательны без дыр (0,1,2,...); (3) LookupError-путь не сжигает
    ординал повторно и возвращает provisional id.
Зависимости: app.services.events.event_bus, app.domain.events.
Основные сущности: тесты EventBus._finalize_identity.
"""

from __future__ import annotations

from app.domain.events import EventDTO
from app.services.events.event_bus import EventBus


def _event(event_type: str = "npc_spoke", source: str = "npc1") -> EventDTO:
    return EventDTO.create(event_type=event_type, source=source, payload={"text": "x"})


def test_identity_provider_called_once_per_publish() -> None:
    """Публикация сжигает ровно один ординал (было два — MEM-D41)."""
    bus = EventBus()
    calls: list[tuple[str, str]] = []

    def provider(event_type: str, source: str) -> tuple[int, int]:
        calls.append((event_type, source))
        return (7, len(calls) - 1)

    bus.set_identity_provider(provider)
    finalized = bus._finalize_identity(_event())
    assert len(calls) == 1, f"провайдер вызван {len(calls)} раз (нужно 1)"
    assert finalized.timestamp == 7.0


def test_ordinals_sequential_without_gaps() -> None:
    """Серия publish → ординалы 0,1,2 без дыр (двойной вызов давал 0,2,4)."""
    bus = EventBus()
    counter = {"n": 0}

    def provider(event_type: str, source: str) -> tuple[int, int]:
        ordinal = counter["n"]
        counter["n"] += 1
        return (10, ordinal)

    bus.set_identity_provider(provider)
    ordinals = []
    for _ in range(4):
        bus._finalize_identity(_event())
        # ordinal восстановим из id-семени нельзя, поэтому фиксируем счётчик
        ordinals.append(counter["n"] - 1)
    assert ordinals == [0, 1, 2, 3], f"ординалы с дырами: {ordinals}"


def test_lookup_error_burns_no_ordinal_and_returns_provisional() -> None:
    """LookupError: provisional id, ординал не сгорает, следующая публикация
    получает ординал по порядку."""
    bus = EventBus()
    counter = {"n": 0}

    def provider(event_type: str, source: str) -> tuple[int, int]:
        if source == "ghost":
            raise LookupError("no scene")
        ordinal = counter["n"]
        counter["n"] += 1
        return (5, ordinal)

    bus.set_identity_provider(provider)
    provisional = bus._finalize_identity(_event(source="ghost"))
    finalized = bus._finalize_identity(_event(source="npc1"))
    assert counter["n"] == 1, "LookupError не должен сжигать ординал"
    assert finalized.timestamp == 5.0
    # provisional сохраняет исходный id-объект (не перетёр)
    assert provisional.id == _event(source="ghost").id
