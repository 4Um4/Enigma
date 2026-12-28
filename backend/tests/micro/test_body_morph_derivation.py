# path: backend/tests/micro/test_body_morph_derivation.py
# Назначение: монотонность и границы деривации размеров тела.
# Зависимости: app.domain.humanoid_rig_profile, app.domain.traversal.
# Основные сущности: derive_body_parts.
import pytest

from app.domain.humanoid_rig_profile import (
    BodyMorphCoefficients,
    BodyMorphProfile,
    SpeciesRigProfile,
    derive_body_parts,
)
from app.domain.traversal import BodyPart


BASE = (BodyPart("Torso", offset_z=0.8, size_w=0.4, size_h=0.7, size_d=0.25, mass_share=1.0),)


def test_neutral_profile_applies_height_and_species_scale() -> None:
    result = derive_body_parts(
        BASE,
        SpeciesRigProfile("gnome", height_scale=0.8, width_scale=1.1),
        BodyMorphProfile(height=1.8, mass=75.0),
    )[0]
    assert result.size_h == pytest.approx(0.56)
    assert result.size_w == pytest.approx(0.44)


def test_fatness_and_muscularity_use_explicit_coefficients() -> None:
    coefficients = BodyMorphCoefficients(width_fat=0.4, depth_muscle=0.2)
    lean = derive_body_parts(BASE, SpeciesRigProfile("human"), BodyMorphProfile(1.8, 75.0), coefficients)[0]
    broad = derive_body_parts(
        BASE, SpeciesRigProfile("human"), BodyMorphProfile(1.8, 75.0, fatness=1.0, muscularity=1.0), coefficients
    )[0]
    assert broad.size_w > lean.size_w
    assert broad.size_d > lean.size_d
    assert broad.size_h == pytest.approx(lean.size_h)


def test_invalid_body_input_is_rejected() -> None:
    with pytest.raises(ValueError, match="диапазоне"):
        derive_body_parts(BASE, SpeciesRigProfile("elf"), BodyMorphProfile(1.8, 75.0, fatness=2.0))
