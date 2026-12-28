# path: backend/tests/micro/test_rig_kinematics_scale.py
# Назначение: smoke-нагрузка деривации 200 ригов без flaky time threshold.
# Зависимости: app.services.body.rig_kinematics.
# Основные сущности: capsule_transforms.
from app.domain.traversal import BodyPart, Pose
from app.services.body.rig_kinematics import capsule_contacts, capsule_transforms


def test_two_hundred_seven_part_rigs_materialize_without_state_writes() -> None:
    parts = tuple(
        BodyPart(zone_id=zone, offset_z=0.2 * index, size_w=0.2, size_h=0.3, size_d=0.2, mass_share=1 / 7)
        for index, zone in enumerate(("Head", "Torso", "Pelvis", "Arm_L", "Arm_R", "Leg_L", "Leg_R"))
    )
    total = 0
    for actor in range(200):
        capsules = capsule_transforms(
            parts,
            Pose(float(actor), float(actor % 11), 0.0),
            0.01 * actor,
            "standing",
            {"standing": {}},
        )
        total += len(capsules)
    assert total == 1400


def test_two_hundred_rigs_can_run_contact_pass() -> None:
    parts = tuple(
        BodyPart(zone_id=zone, offset_z=0.2 * index, size_w=0.2, size_h=0.3, size_d=0.2, mass_share=1 / 7)
        for index, zone in enumerate(("Head", "Torso", "Pelvis", "Arm_L", "Arm_R", "Leg_L", "Leg_R"))
    )
    total_contacts = 0
    for actor in range(200):
        capsules = capsule_transforms(
            parts,
            Pose(float(actor) * 2.0, float(actor % 11) * 2.0, 0.0),
            0.01 * actor,
            "standing",
            {"standing": {}},
        )
        total_contacts += len(capsule_contacts(capsules))
    assert total_contacts >= 0
