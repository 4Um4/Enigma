# path: backend/tests/micro/test_rig_kinematics.py
# Назначение: проверка pure-деривации мировых AABB collider rig.
# Зависимости: app.services.body.rig_kinematics.
# Основные сущности: part_world_boxes.
import math

import pytest

from app.domain.traversal import BodyPart, Pose
from app.services.body.rig_kinematics import (
    CapsuleTransform,
    capsule_contacts,
    capsule_distance,
    capsule_pair_clearance,
    capsule_transforms,
    locate_capsule_zone,
    locate_capsule_zones,
    part_world_boxes,
    validate_body_parts,
)


def test_heading_zero_projects_part_around_pelvis_origin() -> None:
    part = BodyPart("Head", offset_x=0.2, offset_z=1.6, size_w=0.2, size_h=0.24, size_d=0.18)
    result = part_world_boxes(Pose(3.0, 4.0, 0.0), 0.0, "standing", (part,), {"standing": {}})[0]

    assert result.zone_id == "Head"
    assert result.min_x == pytest.approx(3.1)
    assert result.max_x == pytest.approx(3.3)
    assert result.min_y == pytest.approx(3.91)
    assert result.max_y == pytest.approx(4.09)
    assert result.min_z == pytest.approx(1.48)
    assert result.max_z == pytest.approx(1.72)


def test_heading_rotates_local_offsets_and_aabb_extent() -> None:
    part = BodyPart("Torso", offset_x=1.0, size_w=2.0, size_h=1.0, size_d=0.5)
    result = part_world_boxes(Pose(0.0, 0.0), math.pi / 2, "standing", (part,), {"standing": {}})[0]

    assert result.min_x == pytest.approx(-0.25)
    assert result.max_x == pytest.approx(0.25)
    assert result.min_y == pytest.approx(0.0)
    assert result.max_y == pytest.approx(2.0)


def test_posture_adjustment_is_applied_in_local_frame() -> None:
    part = BodyPart("Head", offset_x=1.0, size_w=0.2, size_h=0.2, size_d=0.2)
    offsets = {"crouching": {"Head": Pose(0.0, 0.0, -0.4)}}
    result = part_world_boxes(Pose(0.0, 0.0), 0.0, "crouching", (part,), offsets)[0]

    assert result.min_z == pytest.approx(-0.5)
    assert result.max_z == pytest.approx(-0.3)


def test_unknown_posture_requires_calibrated_profile() -> None:
    with pytest.raises(ValueError, match="калиброванного профиля"):
        part_world_boxes(Pose(0.0, 0.0), 0.0, "prone", (), {})


def test_negative_part_dimensions_are_rejected() -> None:
    part = BodyPart("Pelvis", size_w=-0.2, size_h=0.2, size_d=0.2, mass_share=1.0)
    with pytest.raises(ValueError, match="положительным"):
        part_world_boxes(Pose(0.0, 0.0), 0.0, "standing", (part,), {"standing": {}})


def test_body_parts_require_unique_zones_and_unit_mass() -> None:
    parts = (
        BodyPart("Pelvis", size_w=1.0, size_h=1.0, size_d=1.0, mass_share=0.6),
        BodyPart("Pelvis", size_w=1.0, size_h=1.0, size_d=1.0, mass_share=0.4),
    )
    with pytest.raises(ValueError, match="Повторяющаяся"):
        validate_body_parts(parts)

    parts = (BodyPart("Pelvis", size_w=1.0, size_h=1.0, size_d=1.0, mass_share=0.6),)
    with pytest.raises(ValueError, match="Сумма mass_share"):
        validate_body_parts(parts, require_unit_mass=True)


def test_body_parts_reject_non_finite_mass_share() -> None:
    parts = (BodyPart("Pelvis", size_w=1.0, size_h=1.0, size_d=1.0, mass_share=float("nan")),)
    with pytest.raises(ValueError, match="Нефинитное"):
        validate_body_parts(parts)


def test_capsule_transform_fits_part_dimensions() -> None:
    part = BodyPart("Torso", size_w=0.4, size_h=0.8, size_d=0.3, mass_share=1.0)
    capsule = capsule_transforms(
        (part,), Pose(0.0, 0.0), 0.0, "standing", {"standing": {}}
    )[0]
    assert capsule.zone_id == "Torso"
    assert capsule.radius == pytest.approx(0.15)
    assert capsule.half_cylinder == pytest.approx(0.25)
    assert capsule.center == Pose(0.0, 0.0, 0.0)


def test_short_part_becomes_spherical_capsule() -> None:
    part = BodyPart("Head", size_w=0.3, size_h=0.2, size_d=0.3, mass_share=1.0)
    capsule = capsule_transforms(
        (part,), Pose(1.0, 2.0, 0.0), 0.0, "standing", {"standing": {}}
    )[0]
    assert capsule.radius == pytest.approx(0.15)
    assert capsule.half_cylinder == 0.0
    assert capsule.center == Pose(1.0, 2.0, 0.0)


def test_heading_rotates_capsule_center_without_inflating_radius() -> None:
    part = BodyPart("Torso", offset_x=1.0, size_w=0.4, size_h=1.0, size_d=0.2, mass_share=1.0)
    capsule = capsule_transforms(
        (part,), Pose(0.0, 0.0), 1.5707963267948966, "standing", {"standing": {}}
    )[0]
    assert capsule.center.x == pytest.approx(0.0)
    assert capsule.center.y == pytest.approx(1.0)
    assert capsule.radius == pytest.approx(0.1)
    assert capsule.half_cylinder == pytest.approx(0.4)
    assert (capsule.axis_x, capsule.axis_y, capsule.axis_z) == pytest.approx((0.0, 0.0, 1.0))


def test_capsule_distance_and_zone_lookup_are_deterministic() -> None:
    torso = capsule_transforms(
        (BodyPart("Torso", size_w=0.4, size_h=1.0, size_d=0.2, mass_share=1.0),),
        Pose(0.0, 0.0), 0.0, "standing", {"standing": {}},
    )[0]
    assert capsule_distance(Pose(0.0, 0.0, 0.0), torso) < 0.0
    assert locate_capsule_zone(Pose(0.0, 0.0, 0.0), (torso,)) == "Torso"
    assert locate_capsule_zone(Pose(10.0, 10.0, 10.0), (torso,)) is None


def test_capsule_distance_uses_round_cap_corner_distance() -> None:
    capsule = capsule_transforms(
        (BodyPart("Head", size_w=0.2, size_h=0.6, size_d=0.2, mass_share=1.0),),
        Pose(0.0, 0.0), 0.0, "standing", {"standing": {}},
    )[0]
    point = Pose(0.09, 0.0, 0.34)
    assert capsule_distance(point, capsule) > 0.0


def test_horizontal_arm_capsule_axis_rotates_with_actor_heading() -> None:
    part = BodyPart(
        "Arm_L", size_w=0.8, size_h=0.2, size_d=0.2, mass_share=1.0,
        capsule_axis_x=1.0, capsule_axis_z=0.0,
    )
    capsule = capsule_transforms(
        (part,), Pose(0.0, 0.0), 1.5707963267948966, "standing", {"standing": {}}
    )[0]
    assert capsule.axis_x == pytest.approx(0.0, abs=1e-7)
    assert capsule.axis_y == pytest.approx(1.0)
    assert capsule.half_cylinder == pytest.approx(0.3)


def test_non_unit_capsule_axis_is_rejected() -> None:
    part = BodyPart(
        "Arm_L", size_w=0.8, size_h=0.2, size_d=0.2, mass_share=1.0,
        capsule_axis_x=0.5, capsule_axis_z=0.0,
    )
    with pytest.raises(ValueError, match="единичной"):
        capsule_transforms((part,), Pose(0.0, 0.0), 0.0, "standing", {"standing": {}})


def test_diagonal_capsule_axis_is_rejected_until_orientation_model_exists() -> None:
    part = BodyPart(
        "Arm_L", size_w=0.8, size_h=0.2, size_d=0.2, mass_share=1.0,
        capsule_axis_x=0.70710678, capsule_axis_y=0.70710678, capsule_axis_z=0.0,
    )
    with pytest.raises(ValueError, match="локальной координатной осью"):
        capsule_transforms((part,), Pose(0.0, 0.0), 0.0, "standing", {"standing": {}})


def test_capsule_pair_clearance_reports_separation_touch_and_overlap() -> None:
    part = BodyPart("Torso", size_w=0.4, size_h=1.0, size_d=0.4, mass_share=1.0)
    first = capsule_transforms((part,), Pose(0.0, 0.0), 0.0, "standing", {"standing": {}})[0]
    separated = CapsuleTransform("Other", Pose(0.5, 0.0), 0.1, 0.3, 0.0, 0.0, 1.0)
    touching = CapsuleTransform("Other", Pose(0.4, 0.0), 0.1, 0.3, 0.0, 0.0, 1.0)
    overlapping = CapsuleTransform("Other", Pose(0.3, 0.0), 0.1, 0.3, 0.0, 0.0, 1.0)

    assert capsule_pair_clearance(first, separated) == pytest.approx(0.2)
    assert capsule_pair_clearance(first, touching) == pytest.approx(0.1)
    assert capsule_pair_clearance(first, overlapping) == pytest.approx(0.0)


def test_capsule_pair_clearance_handles_crossing_axes() -> None:
    horizontal = CapsuleTransform("Arm_L", Pose(0.0, 0.0), 0.1, 0.4, 1.0, 0.0, 0.0)
    vertical = CapsuleTransform("Torso", Pose(0.0, 0.0), 0.1, 0.4, 0.0, 0.0, 1.0)
    assert capsule_pair_clearance(horizontal, vertical) == pytest.approx(-0.2)


def test_capsule_contacts_returns_only_penetrating_pairs_in_input_order() -> None:
    capsules = (
        CapsuleTransform("Torso", Pose(0.0, 0.0), 0.2, 0.5, 0.0, 0.0, 1.0),
        CapsuleTransform("Pelvis", Pose(0.1, 0.0), 0.2, 0.3, 0.0, 0.0, 1.0),
        CapsuleTransform("Head", Pose(2.0, 0.0), 0.1, 0.2, 0.0, 0.0, 1.0),
    )
    contacts = capsule_contacts(capsules)
    assert tuple((c.first_zone, c.second_zone) for c in contacts) == (("Torso", "Pelvis"),)
    assert contacts[0].clearance < 0.0


def test_direct_capsule_contact_rejects_non_unit_axis_and_nan_geometry() -> None:
    invalid_axis = CapsuleTransform("Torso", Pose(0.0, 0.0), 0.2, 0.5, 0.0, 0.0, 2.0)
    good = CapsuleTransform("Pelvis", Pose(0.0, 0.0), 0.2, 0.3, 0.0, 0.0, 1.0)
    with pytest.raises(ValueError, match="единичной"):
        capsule_pair_clearance(invalid_axis, good)

    invalid_radius = CapsuleTransform("Torso", Pose(0.0, 0.0), float("nan"), 0.5, 0.0, 0.0, 1.0)
    with pytest.raises(ValueError, match="Нефинитная"):
        capsule_pair_clearance(invalid_radius, good)


def test_capsule_contacts_reject_duplicate_zone_ids() -> None:
    one = CapsuleTransform("Torso", Pose(0.0, 0.0), 0.2, 0.5, 0.0, 0.0, 1.0)
    with pytest.raises(ValueError, match="Повторяющийся zone_id"):
        capsule_contacts((one, one))


def test_overlapping_capsules_report_candidates_and_choose_deeper_hit() -> None:
    parts = (
        BodyPart("Torso", offset_z=0.0, size_w=0.4, size_h=1.0, size_d=0.4, mass_share=0.5),
        BodyPart("Pelvis", offset_z=-0.2, size_w=0.48, size_h=0.5, size_d=0.48, mass_share=0.5),
    )
    capsules = capsule_transforms(parts, Pose(0.0, 0.0), 0.0, "standing", {"standing": {}})
    point = Pose(0.0, 0.0, -0.20)

    assert locate_capsule_zones(point, capsules) == ("Torso", "Pelvis")
    assert locate_capsule_zone(point, capsules) == "Pelvis"


def test_equal_overlap_uses_profile_order_as_explicit_tie_break() -> None:
    parts = (
        BodyPart("Torso", size_w=0.4, size_h=0.8, size_d=0.4, mass_share=0.5),
        BodyPart("Pelvis", size_w=0.4, size_h=0.8, size_d=0.4, mass_share=0.5),
    )
    capsules = capsule_transforms(parts, Pose(0.0, 0.0), 0.0, "standing", {"standing": {}})

    assert locate_capsule_zones(Pose(0.0, 0.0, 0.0), capsules) == ("Torso", "Pelvis")
    assert locate_capsule_zone(Pose(0.0, 0.0, 0.0), capsules) == "Torso"
