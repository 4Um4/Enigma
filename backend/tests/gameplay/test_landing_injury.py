# path: backend/tests/gameplay/test_landing_injury.py
# Назначение: Шаг 1.4.5 (ТЗ Ветвь 1) — приземление как физическое событие.
#     Гейт: LANDING с impact выше порога доходит до боевого контура как
#     ImpactIntent (травма ног); мягкое приземление — не событие урона;
#     порог и перевод силы — калибровочные константы из domain.constants.
# Зависимости: combat_subscriber, event_types, constants
# Основные сущности: CombatSubscriber._extract_impact_intent, EventType.LANDING,
#     LANDING_DAMAGE_SPEED_THRESHOLD, LANDING_FORCE_PER_SPEED
# Запуск: cd backend; python -m pytest tests/gameplay/test_landing_injury.py -q

from app.domain.events import EventDTO
from app.services.combat.combat_subscriber import CombatSubscriber
from app.services.events.event_bus import EventBus
from app.services.events.event_types import EventType


def _subscriber() -> CombatSubscriber:
    return CombatSubscriber(EventBus())


def _landing_event(impact: float) -> EventDTO:
    return EventDTO.create(
        event_type=EventType.LANDING.value,
        source="npc_1",
        payload={
            "actor_id": "npc_1",
            "target_id": "npc_1",
            "impact_speed": impact,
            "damage_type": "blunt",
            "target_zone": "legs",
            "force": impact * 10.0,
        },
        timestamp=10.0,
        ordinal=1,
    )


def test_hard_landing_becomes_impact():
    sub = _subscriber()
    intent = sub._extract_impact_intent(_landing_event(impact=8.0), {})
    assert intent is not None
    assert intent.target_id == "npc_1"
    assert intent.target_id == intent.actor_id  # приземляется сам
    assert intent.damage_type == "blunt"
    assert intent.target_zone == "legs"
    assert abs(intent.force - 80.0) < 1e-6


def test_soft_landing_is_not_injury():
    sub = _subscriber()
    assert sub._extract_impact_intent(_landing_event(impact=2.0), {}) is None


def test_landing_threshold_from_constants():
    from app.domain.constants import LANDING_DAMAGE_SPEED_THRESHOLD

    sub = _subscriber()
    # ровно на пороге — травма (строгая нижняя граница)
    intent = sub._extract_impact_intent(_landing_event(impact=LANDING_DAMAGE_SPEED_THRESHOLD), {})
    assert intent is not None


def test_other_events_unaffected():
    sub = _subscriber()
    event = EventDTO.create(
        event_type=EventType.PLAYER_ATTACKED.value,
        source="player",
        payload={"target_id": "npc_1", "intensity": 0.8},
        timestamp=1.0,
        ordinal=1,
    )
    intent = sub._extract_impact_intent(event, {})
    assert intent is not None
    assert intent.target_id == "npc_1"
