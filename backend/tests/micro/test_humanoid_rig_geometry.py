# path: backend/tests/micro/test_humanoid_rig_geometry.py
# Назначение: интеграционная проверка семичастной геометрии collider rig.
# Зависимости: app.domain.humanoid_rig_profile, app.services.body.rig_kinematics.
# Основные сущности: семь BodyPart, capsule_transforms, locate_capsule_zone.
from app.domain.humanoid_rig_profile import HUMANOID_RIG_ZONES, validate_humanoid_rig_zones
from app.domain.traversal import BodyPart, Pose
from app.services.body.rig_kinematics import capsule_transforms, locate_capsule_zone, locate_capsule_zones


def _parts() -> tuple[BodyPart, ...]:
    return (
        BodyPart("Head", offset_z=1.75, size_w=0.24, size_h=0.28, size_d=0.24, mass_share=0.12),
        BodyPart("Torso", offset_z=1.15, size_w=0.48, size_h=0.9, size_d=0.30, mass_share=0.32),
        BodyPart("Pelvis", offset_z=0.72, size_w=0.42, size_h=0.35, size_d=0.30, mass_share=0.18),
        BodyPart("Arm_L", offset_x=-0.38, offset_z=1.20, size_w=0.18, size_h=0.72, size_d=0.18, mass_share=0.08),
        BodyPart("Arm_R", offset_x=0.38, offset_z=1.20, size_w=0.18, size_h=0.72, size_d=0.18, mass_share=0.08),
        BodyPart("Leg_L", offset_x=-0.14, offset_z=0.30, size_w=0.20, size_h=0.75, size_d=0.22, mass_share=0.11),
        BodyPart("Leg_R", offset_x=0.14, offset_z=0.30, size_w=0.20, size_h=0.75, size_d=0.22, mass_share=0.11),
    )


def test_seven_part_profile_covers_all_canonical_zones() -> None:
    parts = _parts()
    validate_humanoid_rig_zones(parts)
    capsules = capsule_transforms(parts, Pose(0.0, 0.0), 0.0, "standing", {"standing": {}})
    assert tuple(c.zone_id for c in capsules) == HUMANOID_RIG_ZONES


def test_seven_part_profile_selects_head_torso_pelvis_and_legs() -> None:
    capsules = capsule_transforms(_parts(), Pose(0.0, 0.0), 0.0, "standing", {"standing": {}})
    probes = {
        "Head": Pose(0.0, 0.0, 1.75),
        "Torso": Pose(0.0, 0.0, 1.15),
        "Pelvis": Pose(0.0, 0.0, 0.72),
        "Leg_L": Pose(-0.14, 0.0, 0.30),
        "Leg_R": Pose(0.14, 0.0, 0.30),
    }
    selected = {zone: locate_capsule_zone(point, capsules) for zone, point in probes.items()}
    assert selected == {zone: zone for zone in probes}


def test_heading_rotates_left_and_right_leg_centers_together() -> None:
    capsules = capsule_transforms(_parts(), Pose(2.0, 3.0), 1.5707963267948966, "standing", {"standing": {}})
    legs = {c.zone_id: c.center for c in capsules if c.zone_id in {"Leg_L", "Leg_R"}}
    assert legs["Leg_L"].x == 2.0
    assert legs["Leg_R"].x == 2.0
    assert legs["Leg_L"].y < legs["Leg_R"].y


def test_torso_pelvis_joint_reports_overlap_without_losing_selected_zone() -> None:
    capsules = capsule_transforms(_parts(), Pose(0.0, 0.0), 0.0, "standing", {"standing": {}})
    joint = Pose(0.0, 0.0, 0.88)
    candidates = locate_capsule_zones(joint, capsules)
    assert "Torso" in candidates
    assert "Pelvis" in candidates
    assert locate_capsule_zone(joint, capsules) in candidates
