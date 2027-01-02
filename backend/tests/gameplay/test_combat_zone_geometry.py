# path: backend/tests/gameplay/test_combat_zone_geometry.py
# Назначение: гейт Шага 1.5.5 — зона попадания удара из факта геометрии тела.
# Зависимости: pytest, app.services.body.rig_kinematics, app.services.combat.impact_engine,
#              app.domain.humanoid_rig_profile, app.domain.dice.
# Основные сущности: манекен 7 частей, тесты словаря зон, геометрии, fallback-весов, D20.
from __future__ import annotations

import random

import pytest

from app.domain.dice import roll_d20
from app.domain.humanoid_rig_profile import (
    COMBAT_ZONES_BY_RIG_PART,
    combat_zones_for_part,
)
from app.domain.traversal import BodyPart, Pose
from app.services.body.rig_kinematics import (
    part_box_volume,
    part_world_boxes,
    sample_zone_by_geometry,
    zone_from_point,
)
from app.services.combat.impact_engine import _resolve_target_zone


def _mannequin(height_scale: float = 1.0) -> tuple:
    """Манекен 7 частей (Head/Torso/Pelvis/руки/ноги), масштабируется по росту.

    Тестовая антропометрия: origin = pelvis (z ~0.95 м), стоящий человек.
    """
    s = height_scale

    def part(zone: str, ox: float, oz: float, w: float, h: float, d: float) -> BodyPart:
        return BodyPart(
            zone_id=zone, offset_x=ox, offset_y=0.0, offset_z=oz * s,
            size_w=w * s, size_h=h * s, size_d=d * s,
            mass_share=0.0, capsule_axis_x=0.0, capsule_axis_y=0.0, capsule_axis_z=1.0,
        )

    return (
        part("Pelvis", 0.0, 0.95, 0.30, 0.20, 0.20),
        part("Torso", 0.0, 1.30, 0.36, 0.50, 0.22),
        part("Head", 0.0, 1.68, 0.18, 0.22, 0.20),
        part("Arm_L", -0.24, 1.25, 0.10, 0.55, 0.10),
        part("Arm_R", 0.24, 1.25, 0.10, 0.55, 0.10),
        part("Leg_L", -0.09, 0.38, 0.12, 0.76, 0.12),
        part("Leg_R", 0.09, 0.38, 0.12, 0.76, 0.12),
    )


# ── 5.2: единый словарь боевых зон ────────────────────────────────────────

def test_combat_zone_map_covers_all_rig_parts() -> None:
    assert set(COMBAT_ZONES_BY_RIG_PART) == {
        "Head", "Torso", "Pelvis", "Arm_L", "Arm_R", "Leg_L", "Leg_R",
    }


def test_combat_zone_map_legacy_zone_names_preserved() -> None:
    # Боевые множители impact_engine (head*, torso_gut, torso_groin, arm*, leg*) живы
    legacy = {"head_skull", "head_face", "torso_chest", "torso_gut", "torso_groin",
              "arm_l", "arm_r", "leg_l", "leg_r"}
    mapped = {z for zones in COMBAT_ZONES_BY_RIG_PART.values() for z in zones}
    assert mapped == legacy


def test_combat_zone_map_unknown_part_fails_loud() -> None:
    with pytest.raises(ValueError):
        combat_zones_for_part("Wing_L")


# ── 5.5: зона из факта геометрии ─────────────────────────────────────────

def test_hit_in_upper_box_resolves_head_zone() -> None:
    # Гейт Шага 1.5: попадание в верхнюю AABB → Head-зона
    parts = _mannequin()
    boxes = part_world_boxes(Pose(2.0, 3.0, 0.0), 0.0, "standing", parts, {"standing": {}})
    head_box = next(b for b in boxes if b.zone_id == "Head")
    point = Pose(
        (head_box.min_x + head_box.max_x) / 2.0,
        (head_box.min_y + head_box.max_y) / 2.0,
        head_box.max_z - 0.01,
    )
    assert zone_from_point(boxes, point) == "Head"


def test_point_outside_silhouette_returns_none() -> None:
    parts = _mannequin()
    boxes = part_world_boxes(Pose(0.0, 0.0, 0.0), 0.0, "standing", parts, {"standing": {}})
    assert zone_from_point(boxes, Pose(10.0, 10.0, 0.1)) is None


def test_geometry_zone_deterministic_and_valid() -> None:
    parts = _mannequin()
    first = sample_zone_by_geometry(
        parts, 0.0, Pose(1.0, 1.0, 0.0), "standing", {"standing": {}}, random.Random(42),
    )
    again = sample_zone_by_geometry(
        parts, 0.0, Pose(1.0, 1.0, 0.0), "standing", {"standing": {}}, random.Random(42),
    )
    assert first == again
    assert first in COMBAT_ZONES_BY_RIG_PART


def test_volume_weights_head_share_less_than_torso() -> None:
    # Вероятность «в голову» из объёма силуэта, не из рукописных весов
    parts = _mannequin()
    head = part_box_volume(next(p for p in parts if p.zone_id == "Head"))
    torso = part_box_volume(next(p for p in parts if p.zone_id == "Torso"))
    assert 0.0 < head < torso


# ── impact_engine: лестница зоны (явная → геометрия → веса) ─────────────

def _defender(parts: tuple, with_geometry: bool) -> dict:
    defender = {
        "npc_id": "target",
        "rig_parts": parts,
        "local_x": 1.0,
        "local_y": 1.0,
        "body_heading": 0.0,
    }
    if not with_geometry:
        for key in ("local_x", "local_y"):
            defender.pop(key)
    return defender


class _Intent:
    def __init__(self, zone: str | None) -> None:
        self.target_zone = zone


def test_explicit_intent_zone_wins_over_geometry() -> None:
    zone = _resolve_target_zone(
        _Intent("arm_r"), random.Random(7), _defender(_mannequin(), True),
    )
    assert zone == "arm_r"


def test_geometry_defender_zone_from_combat_vocabulary() -> None:
    zone = _resolve_target_zone(_Intent(None), random.Random(11), _defender(_mannequin(), True))
    assert zone in {"head_skull", "head_face", "torso_chest", "torso_gut",
                    "torso_groin", "arm_l", "arm_r", "leg_l", "leg_r"}


def test_no_geometry_falls_back_to_legacy_weights() -> None:
    zone = _resolve_target_zone(_Intent(None), random.Random(7), _defender(_mannequin(), False))
    assert zone in {"torso_chest", "torso_gut", "arm_l", "arm_r", "leg_l", "leg_r",
                    "head_skull", "head_face"}


# ── D20-слот Мастера ─────────────────────────────────────────────────────

def test_roll_d20_range_and_determinism() -> None:
    assert roll_d20(random.Random(1)) == roll_d20(random.Random(1))
    assert all(1 <= roll_d20(random.Random(n)) <= 20 for n in range(50))


def test_roll_d20_rejects_unseeded_global_random_module() -> None:
    with pytest.raises(TypeError):
        roll_d20("not-an-rng")  # type: ignore[arg-type]
