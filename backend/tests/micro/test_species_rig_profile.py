# path: backend/tests/micro/test_species_rig_profile.py
# Назначение: проверка видового масштаба Collider Rig.
# Зависимости: app.domain.humanoid_rig_profile.
# Основные сущности: SpeciesRigProfile.
import pytest

from app.domain.humanoid_rig_profile import SpeciesRigProfile, validate_species_rig_profile


def test_species_profile_accepts_human_and_gnome_scale_contract() -> None:
    for species in ("human", "gnome", "elf", "goblin", "troll"):
        validate_species_rig_profile(SpeciesRigProfile(species_id=species))


def test_species_profile_rejects_non_positive_scale() -> None:
    with pytest.raises(ValueError, match="положительными"):
        validate_species_rig_profile(SpeciesRigProfile(species_id="elf", head_scale=0.0))
