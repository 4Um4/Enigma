# path: backend/tests/gameplay/test_vertical_kinematics.py
# Назначение: Шаг 1.4 (ТЗ Ветвь 1, части 4.2–4.4) — вертикальная кинематика.
#     Гейт: прыжок через препятствие H>H_max отклоняется ядром (DELTA_TOO_HIGH);
#     вертикальные опциональные ключи валидируются, legacy без них валиден;
#     физика вертикали (vz0/g) согласована с closed-form параболой рендера;
#     impact-скорость приземления определена.
# Зависимости: app.domain.traversal_schema, traversal_transition_kernel
# Основные сущности: jump_z_at, jump_initial_speed, jump_impact_speed,
#     validate_traversal_dict, TransitionCandidate, _evaluate_jump
# Запуск: cd backend; python -m pytest tests/gameplay/test_vertical_kinematics.py -q

import math

from app.domain.traversal import BodyCapabilities, Pose, TransitionCandidate, TraversalMode
from app.domain.traversal_schema import (
    TRAVERSAL_GRAVITY,
    TraversalProposal,
    build_traversal_dict,
    jump_impact_speed,
    jump_initial_speed,
    jump_z_at,
    validate_traversal_dict,
)
from app.services.spatial.traversal_transition_kernel import TraversalTransitionKernel


def _jump_candidate(vertical_delta: float = 0.0, obstacle_height: float = 0.5) -> TransitionCandidate:
    return TransitionCandidate(
        mode=TraversalMode.JUMP,
        obstacle_id="obs_1",
        entry_pose=Pose(0.0, 0.0),
        exit_pose=Pose(1.0, 0.0, vertical_delta),
        horizontal_distance=1.0,
        vertical_delta=vertical_delta,
        obstacle_height=obstacle_height,
        trajectory_clearance=1.0,
    )


_KERNEL = TraversalTransitionKernel()
_BODY = BodyCapabilities()


def test_jump_up_beyond_capability_rejected():
    result = _KERNEL.evaluate_transition(_jump_candidate(vertical_delta=1.5), _BODY)
    assert not result.possible
    assert result.reason == "DELTA_TOO_HIGH"


def test_jump_down_always_allowed():
    result = _KERNEL.evaluate_transition(_jump_candidate(vertical_delta=-2.0), _BODY)
    assert result.possible, result.reason


def test_z_profile_peaks_at_arc_and_lands():
    _t = 4  # сегмент 4 тика
    _arc = 1.0
    assert jump_z_at(_arc, _t, 0.0) == 0.0
    assert math.isclose(jump_z_at(_arc, _t, _t / 2), _arc, abs_tol=1e-9)
    assert jump_z_at(_arc, _t, _t) == 0.0
    # параболическая форма в промежуточной точке (эквивалент рендера)
    assert math.isclose(jump_z_at(_arc, _t, _t / 4), 0.75, abs_tol=1e-9)


def test_fixed_gravity_asymmetric():
    """Заданная гравитация — физическое поле, высота пика < arc."""
    _t, _arc, _g = 4.0, 1.0, TRAVERSAL_GRAVITY
    peak = max(jump_z_at(_arc, _t, t, _g) for t in [i / 100 for i in range(1, 100)])
    assert peak < _arc  # тяжёлое поле: не допрыгивает до дуги
    assert jump_z_at(_arc, _t, _t, _g) == 0.0  # приземление честно


def test_impact_speed_grows_with_gravity():
    _t, _arc = 4.0, 1.0
    soft = jump_impact_speed(_arc, _t)  # согласованная гравитация
    hard = jump_impact_speed(_arc, _t, 30.0)  # тяжёлое поле
    assert soft > 0.0
    assert hard > soft


def test_optional_vertical_keys_validated():
    base = dict(
        npc_id="n",
        from_node="a",
        target_node="b",
        path_waypoints=[[0.0, 0.0], [1.0, 0.0]],
        speed=1.0,
        started_tick=0,
        duration_ticks=2,
        locomotion="WALK",
        status="MOVING",
        segment_modes=["WALK"],
        segment_arc_heights=[0.0],
    )
    assert validate_traversal_dict(base) == []  # legacy без вертикали — валиден
    assert validate_traversal_dict({**base, "vertical_velocity": 2.0, "gravity": 9.8, "landing_planned": True}) == []
    bad = validate_traversal_dict({**base, "vertical_velocity": "высоко", "landing_planned": 1})
    assert any("vertical_velocity" in e for e in bad)
    assert any("landing_planned" in e for e in bad)


def test_build_traversal_dict_stays_legacy():
    """Новые ключи не просачиваются в дефолтный dict (обязательных нет)."""
    proposal = TraversalProposal(
        npc_id="n",
        source_node="a",
        target_node="b",
        path_waypoints=((0.0, 0.0), (1.0, 0.0)),
        distance=1.0,
        speed=1.0,
        duration_ticks=2,
        source_intent_id="i1",
        planned_tick=0,
        topology_version=1,
    )
    d = build_traversal_dict(proposal)
    assert "vertical_velocity" not in d
    assert "gravity" not in d
    assert "landing_planned" not in d
    assert validate_traversal_dict(d) == []
