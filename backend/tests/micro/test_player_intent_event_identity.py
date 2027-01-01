"""path: /project/backend/tests/micro/test_player_intent_event_identity.py

Назначение: identity-контракт СОБЫТИЙ воли игрока (ADR Event Identity) — каждое
    действие игрока в фазе 1 получает уникальный (тип, источник, тик, ordinal).
    Коллизия (найдена трассой V-LUCY-01): прежде EventDTO.create с дефолтами
    давал md5("player_interacts:player:0.0:0") — один event_id на все ходы;
    дедуп по event_id ронял разные события как «дубль».
    Не путать с test_player_intent_identity.py (intent_id, Step 3.1) —
    имя историческое, зона другая (intent_lifecycle, не EventBus).
Зависимости: app.services.phases.input, app.services.events.event_bus.
Основные сущности: тесты publish_player_intent.
"""

from __future__ import annotations

from types import SimpleNamespace

from app.services.events.event_bus import get_event_bus
from app.services.events.event_types import EventType
from app.services.phases.input import publish_player_intent


def _ctx() -> SimpleNamespace:
    return SimpleNamespace(scene_state={"tick": 21, "event_ordinals": {}})


def _intent(action: str = "talk") -> SimpleNamespace:
    return SimpleNamespace(action=action, target="maid_lusya", parameters=None)


def test_player_intent_ids_unique_per_turn() -> None:
    """Два хода игрока → два РАЗНЫХ event_id (прежде — один на оба)."""
    bus = get_event_bus()
    bus.clear()
    seen: list = []
    bus.subscribe(EventType.PLAYER_INTERACTS, lambda e: seen.append(e))
    try:
        ctx = _ctx()
        publish_player_intent(ctx, _intent("talk"))
        publish_player_intent(ctx, _intent("talk"))
    finally:
        bus.clear()
    assert len(seen) == 2, f"ожидается 2 события, получено {len(seen)}"
    ids = [str(e.id) for e in seen]
    assert len(set(ids)) == 2, f"коллизия event_id: {ids}"
    assert ids[0] != "1eda72b48893909f2d23570f1ac306f3", "дефолтный md5-констант-id вернулся"


def test_player_intent_identity_deterministic() -> None:
    """Replay: одинаковая последовательность → одинаковые id (без uuid/wall-clock)."""
    bus = get_event_bus()
    bus.clear()
    run_a: list = []
    run_b: list = []
    try:
        bus.subscribe(EventType.PLAYER_INTERACTS, lambda e: run_a.append(str(e.id)))
        publish_player_intent(_ctx(), _intent("talk"))
        bus.clear()
        bus.subscribe(EventType.PLAYER_INTERACTS, lambda e: run_b.append(str(e.id)))
        publish_player_intent(_ctx(), _intent("talk"))
    finally:
        bus.clear()
    assert run_a == run_b, f"не-детерминизм идентичности: {run_a} != {run_b}"


def test_attack_still_deferred_to_wv_gate() -> None:
    """G3C: атака публикуется только за WV-гейтом — здесь молчание (попытка ≠ событие)."""
    bus = get_event_bus()
    bus.clear()
    seen: list = []
    bus.subscribe(EventType.PLAYER_INTERACTS, lambda e: seen.append(e))
    bus.subscribe(EventType.PLAYER_ATTACKS, lambda e: seen.append(e))
    try:
        publish_player_intent(_ctx(), _intent("attack"))
    finally:
        bus.clear()
    assert seen == [], "атака не имеет права публиковаться до WV-гейта"
