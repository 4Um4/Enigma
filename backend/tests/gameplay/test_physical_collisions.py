# path: backend/tests/gameplay/test_physical_collisions.py
# Назначение: Шаг 1.6.1 (BUILD_MAP Ф6, ТЗ Ветвь 1) — столкновения капсул.
#     Гейт: два NPC навстречу порождают NPC_COLLIDED (событие-факт с импульсом
#     сближения из масс и скоростей, чистая кинематика impact_kinematics);
#     покоящееся соприкосновение и расхождение — события не рождают.
#     Силового разрешения нет (push-apart — отдельный вердикт после Ф8).
# Зависимости: spatial_event_detector, impact_kinematics, event_types
# Основные сущности: SpatialEventDetector._collision_events,
#     collision_impulse, reduced_mass, EventType.NPC_COLLIDED
# Запуск: cd backend; python -m pytest tests/gameplay/test_physical_collisions.py -q

import math

from app.domain.impact_kinematics import collision_impulse, reduced_mass
from app.services.events.event_types import EventType
from app.services.spatial.spatial_event_detector import SpatialEventDetector


def _scene(traversals: dict, tick: int = 100) -> dict:
    return {"tick": tick, "active_traversals": traversals, "npc_positions": {}}


def _traverse(npc_id: str, y: float, x_from: float, x_to: float, started: int, duration: int) -> dict:
    """MOVING-транзит вдоль оси X (движение за один тик)."""
    return {
        "npc_id": npc_id,
        "from_node": "a",
        "target_node": "b",
        "path_waypoints": [[x_from, y], [x_to, y]],
        "speed": 1.0,
        "started_tick": started,
        "duration_ticks": duration,
        "locomotion": "WALK",
        "status": "MOVING",
        "segment_modes": ["WALK"],
        "segment_arc_heights": [0.0],
    }


def _bodies(mass_a: float = 70.0, mass_b: float = 70.0) -> dict:
    return {
        "a": {"radius": 0.35, "mass_kg": mass_a},
        "b": {"radius": 0.35, "mass_kg": mass_b},
    }


_DETECTOR = SpatialEventDetector()


def test_head_on_crossing_produces_collision():
    """Два NPC навстречу — пересечение капсул → NPC_COLLIDED с импульсом."""
    # тик 100: a движется 1.0→2.0, b навстречу 3.0→2.0 (встреча в 1.5)
    scene = _scene(
        {
            "a": _traverse("a", 0.0, 1.0, 2.0, started=100, duration=1),
            "b": _traverse("b", 0.0, 3.0, 2.0, started=100, duration=1),
        }
    )
    positions = {"a": (1.0, 0.0, "a"), "b": (3.0, 0.0, "b")}
    events = _DETECTOR._collision_events(scene, positions, _bodies(), 100)
    assert len(events) == 1
    payload = events[0].payload
    assert payload["actor_id"] == "a"
    assert payload["target_id"] == "b"
    assert payload["impulse"] > 0.0
    assert payload["closing_speed"] > 0.0


def test_head_on_impulse_matches_kinematics():
    """Импульс = приведённая масса × скорость сближения (чистая физика)."""
    m_a, m_b = 70.0, 90.0
    scene = _scene(
        {
            "a": _traverse("a", 0.0, 1.0, 2.0, started=100, duration=1),
            "b": _traverse("b", 0.0, 3.0, 2.0, started=100, duration=1),
        }
    )
    events = _DETECTOR._collision_events(scene, {"a": (1.0, 0.0, "a"), "b": (3.0, 0.0, "b")}, _bodies(m_a, m_b), 100)
    mu = reduced_mass(m_a, m_b)
    # встреча в середине: скорости по 1.0 м/тик навстречу → closing = 2.0
    assert math.isclose(events[0].payload["impulse"], mu * 2.0, abs_tol=1e-3)


def test_standing_contact_is_not_impact():
    """Два NPC стоят в соприкосновении — скорости нулевые, события нет."""
    scene = _scene({})  # никто не движется
    positions = {"a": (1.0, 0.0, "a"), "b": (1.5, 0.0, "b")}  # dist 0.5 < 0.7
    events = _DETECTOR._collision_events(scene, positions, _bodies(), 100)
    assert events == []


def test_separation_is_not_impact():
    """Расходящиеся (дистанция растёт) — сближения нет, события нет."""
    # a движется от b; обе конечные точки далеко, транзит — прочь
    scene = _scene(
        {
            "a": _traverse("a", 0.0, 2.0, 3.0, started=100, duration=1),
            "b": _traverse("b", 0.0, 0.5, 0.0, started=100, duration=1),
        }
    )
    positions = {"a": (2.0, 0.0, "a"), "b": (0.5, 0.0, "b")}
    events = _DETECTOR._collision_events(scene, positions, _bodies(), 100)
    assert events == []


def test_collision_event_type_registered():
    assert EventType.NPC_COLLIDED.value == "npc_collided"


def test_heavier_pair_impulse_uses_reduced_mass():
    """Кирпич в стену: импульс пары с тяжёлым телом → приведённая масса
    стремится к массе лёгкого (65.4 ≈ 70 > μ равной пары 35)."""
    mu_heavy = reduced_mass(1000.0, 70.0)
    mu_equal = reduced_mass(70.0, 70.0)
    assert mu_equal == 35.0  # равная пара — половина массы
    assert mu_heavy > mu_equal  # тяжесть одного повышает импульс пары
    v_a = (2.0, 0.0)
    v_b = (0.0, 0.0)
    heavy_vs_light = collision_impulse(1000.0, 70.0, v_a, v_b, (1.0, 0.0))
    equal_pair = collision_impulse(70.0, 70.0, v_a, v_b, (1.0, 0.0))
    assert heavy_vs_light > equal_pair
