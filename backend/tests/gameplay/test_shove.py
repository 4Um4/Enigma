# path: backend/tests/gameplay/test_shove.py
# Назначение: Шаг 1.6.2 (BUILD_MAP Ф6, ТЗ Ветвь 1) — толчок (SHOVE).
#     Гейт: «толкнуть/подножка/повалить» классифицируются в PUSH (не ATTACK);
#     толчок — малый урон (сила из массы толкающего) + большой кинематический
#     эффект (смещение цели ≤1.5 м, LocalSteeringGoal, никакой прямой записи
#     позиций); сильное Δv — событие KNOCKED_DOWN.
# Зависимости: combat_subscriber, intent_compressor, impact_kinematics
# Основные сущности: ActionType.PUSH, PLAYER_PUSHED, _shove_displacement,
#     shove_impulse, KNOCK_DOWN_DELTA_V
# Запуск: cd backend; python -m pytest tests/gameplay/test_shove.py -q

from app.domain.events import EventDTO
from app.services.combat.combat_subscriber import CombatSubscriber
from app.services.events.event_bus import EventBus
from app.services.events.event_types import EventType


def _subscriber() -> CombatSubscriber:
    return CombatSubscriber(EventBus())


def _push_event(pusher_mass: float = 70.0) -> EventDTO:
    return EventDTO.create(
        event_type=EventType.PLAYER_PUSHED.value,
        source="pusher",
        payload={"actor_id": "pusher", "target_id": "target", "pusher_mass_kg": pusher_mass},
        timestamp=10.0,
        ordinal=1,
    )


def _npc(npc_id: str, mass: float, x: float, y: float) -> dict:
    return {
        "id": npc_id,
        "body_capabilities": {"mass_kg": mass},
        "npc_positions_entry": {},
        "_pos": {"x": x, "y": y},
    }


def test_push_classified_not_attack():
    """«Толкнуть/пнуть» — PUSH; «подножка/повалить» — KNOCK_DOWN; ATTACK чист."""
    from app.domain.intent_profile import ActionType
    from app.services.input.intent_compressor import _ACTION_LEMMAS

    push = _ACTION_LEMMAS[ActionType.PUSH]
    knock = _ACTION_LEMMAS[ActionType.KNOCK_DOWN]
    attack = _ACTION_LEMMAS[ActionType.ATTACK]
    for word in ("толкнуть", "пнуть"):
        assert word in push, f"{word}: не в PUSH-лексиконе"
    for word in ("подножка", "повалить", "свалить"):
        assert word in knock, f"{word}: не в KNOCK_DOWN-лексиконе"
    for word in ("толкнуть", "пнуть"):
        assert word not in attack, f"{word}: остался в ATTACK"


def test_push_impact_force_from_mass():
    """Сила толчка — из массы толкающего (К-9), не из семантики."""
    sub = _subscriber()
    intent = sub._extract_impact_intent(_push_event(), {"pusher": {"body_capabilities": {"mass_kg": 90.0}}})
    assert intent is not None
    assert intent.target_id == "target"
    assert intent.damage_type == "blunt"
    # кузнец 90 кг × 2 м/тик / 10 (мост в боевую шкалу) = 18.0
    assert abs(intent.force - 18.0) < 1e-3


def test_push_lighter_than_attack():
    """Толчок слабее удара кулаком (малый урон — контракт SHOVE)."""
    sub = _subscriber()
    push = sub._extract_impact_intent(_push_event(), {"pusher": {"body_capabilities": {"mass_kg": 70.0}}})
    assert push is not None
    assert push.force < 15.0  # удар кулака ~ 30 × типичная интенсивность


def test_displacement_within_bounds_and_direction():
    """Смещение: от толкающего, ≤ 1.5 м, LocalSteeringGoal (не мутация)."""
    sub = _subscriber()
    intent = sub._extract_impact_intent(_push_event(), {"pusher": {"body_capabilities": {"mass_kg": 90.0}}})
    spatial = {
        "pusher": {"local_position": {"x": 1.0, "y": 1.0}},
        "target": {"local_position": {"x": 2.0, "y": 1.0}},
    }
    effect = sub._shove_displacement(_push_event(), intent, {}, spatial)
    assert effect is not None
    assert effect.reason == "shove_displacement"
    dx = effect.local_target_xy[0] - 2.0
    dy = effect.local_target_xy[1] - 1.0
    assert dx > 0.3  # от толкающего (вправо)
    assert abs(dy) < 1e-6
    assert (dx * dx + dy * dy) ** 0.5 <= 1.5 + 1e-6


def test_heavy_shove_knocks_down():
    """Подножка/повал (knock_down в payload) — падение без порога Δv."""
    bus = EventBus()
    _seen: list = []
    bus.subscribe(EventType.NPC_KNOCKED_DOWN, lambda e: _seen.append(e) or None)
    import app.services.events.event_bus as bus_mod

    _orig = bus_mod.get_event_bus
    bus_mod.get_event_bus = lambda: bus
    try:
        sub = _subscriber()
        _evt = EventDTO.create(
            event_type=EventType.PLAYER_PUSHED.value,
            source="pusher",
            payload={"actor_id": "pusher", "target_id": "target", "knock_down": True},
            timestamp=10.0,
            ordinal=1,
        )
        intent = sub._extract_impact_intent(_evt, {"pusher": {"body_capabilities": {"mass_kg": 70.0}}})
        spatial = {
            "pusher": {"local_position": {"x": 1.0, "y": 1.0}},
            "target": {"local_position": {"x": 2.0, "y": 1.0}},
        }
        sub._shove_displacement(_evt, intent, {}, spatial)
    finally:
        bus_mod.get_event_bus = _orig
    assert len(_seen) == 1
    assert _seen[0].payload["target_id"] == "target"


def test_light_shove_does_not_knock_down():
    """Лёгкий толкает тяжёлого: Δv < порога — без падения."""
    bus = EventBus()
    _seen: list = []
    bus.subscribe(EventType.NPC_KNOCKED_DOWN, lambda e: _seen.append(e) or None)
    import app.services.events.event_bus as bus_mod

    _orig = bus_mod.get_event_bus
    bus_mod.get_event_bus = lambda: bus
    try:
        sub = _subscriber()
        intent = sub._extract_impact_intent(_push_event(), {"pusher": {"body_capabilities": {"mass_kg": 55.0}}})
        spatial = {
            "pusher": {"local_position": {"x": 1.0, "y": 1.0}},
            "target": {"local_position": {"x": 2.0, "y": 1.0}},
        }
        sub._shove_displacement(_push_event(), intent, {}, spatial)
    finally:
        bus_mod.get_event_bus = _orig
    assert _seen == []
