# path: backend/tests/micro/test_humanoid_rig_profile.py
# Назначение: контракт полноты семичастного кинематического rig.
# Зависимости: app.domain.humanoid_rig_profile.
# Основные сущности: validate_humanoid_rig_zones.
import pytest

from app.domain.humanoid_rig_profile import HUMANOID_RIG_ZONES, validate_humanoid_rig_zones
from app.domain.traversal import BodyPart


def test_canonical_rig_has_seven_actor_agnostic_zones() -> None:
    assert HUMANOID_RIG_ZONES == (
        "Head", "Torso", "Pelvis", "Arm_L", "Arm_R", "Leg_L", "Leg_R"
    )
    parts = tuple(BodyPart(zone_id=zone) for zone in HUMANOID_RIG_ZONES)
    validate_humanoid_rig_zones(parts)


def test_missing_or_duplicate_rig_zone_is_rejected() -> None:
    parts = tuple(BodyPart(zone_id=zone) for zone in HUMANOID_RIG_ZONES[:-1])
    with pytest.raises(ValueError, match="ровно зоны"):
        validate_humanoid_rig_zones(parts)

    duplicate = tuple(BodyPart(zone_id=zone) for zone in HUMANOID_RIG_ZONES[:-1]) + (
        BodyPart(zone_id="Arm_L"),
    )
    with pytest.raises(ValueError, match="ровно зоны"):
        validate_humanoid_rig_zones(duplicate)
