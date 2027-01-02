# path: backend/app/domain/humanoid_rig_profile.py
# Назначение: нейтральный эталонный набор зон для кинематического humanoid rig.
# Зависимости: app.domain.traversal.
# Основные сущности: HUMANOID_RIG_ZONES, validate_humanoid_rig_zones.
from __future__ import annotations

from dataclasses import dataclass
from math import isfinite
from typing import Mapping, Tuple

from app.domain.traversal import BodyPart

HUMANOID_RIG_ZONES: Tuple[str, ...] = (
    "Head",
    "Torso",
    "Pelvis",
    "Arm_L",
    "Arm_R",
    "Leg_L",
    "Leg_R",
)

# Шаг 1.5.2: единый словарь rig-часть → боевые зоны InjuryDTO. Единственный
# источник соответствия: и риг, и боевая система читают его, чтобы словари
# не разъехались. Порядок зон внутри части детерминирован (выбор суб-зоны —
# seeded rng владельца решения, не перебор словаря).
COMBAT_ZONES_BY_RIG_PART: Mapping[str, Tuple[str, ...]] = {
    "Head": ("head_skull", "head_face"),
    "Torso": ("torso_chest", "torso_gut"),
    "Pelvis": ("torso_groin",),
    "Arm_L": ("arm_l",),
    "Arm_R": ("arm_r",),
    "Leg_L": ("leg_l",),
    "Leg_R": ("leg_r",),
}


def combat_zones_for_part(zone_id: str) -> Tuple[str, ...]:
    """Возвращает боевые зоны для rig-части; неизвестная часть — громкая ошибка."""
    if zone_id not in COMBAT_ZONES_BY_RIG_PART:
        raise ValueError(f"rig-часть вне единого словаря боевых зон: {zone_id}")
    return COMBAT_ZONES_BY_RIG_PART[zone_id]


@dataclass(frozen=True)
class SpeciesRigProfile:
    """Калиброванный масштаб вида; не заменяет профиль жизненного цикла."""

    species_id: str
    height_scale: float = 1.0
    width_scale: float = 1.0
    depth_scale: float = 1.0
    head_scale: float = 1.0
    limb_scale: float = 1.0


@dataclass(frozen=True)
class BodyMorphProfile:
    """Индивидуальные входы морфинга; диапазоны проверяются до деривации."""

    height: float
    mass: float
    fatness: float = 0.0
    muscularity: float = 0.0
    boniness: float = 0.0
    reference_height: float = 1.8
    reference_mass: float = 75.0


@dataclass(frozen=True)
class BodyMorphCoefficients:
    """Калибруемые коэффициенты, не зашитые в демографию или вид."""

    width_fat: float = 0.0
    width_muscle: float = 0.0
    width_bone: float = 0.0
    depth_fat: float = 0.0
    depth_muscle: float = 0.0
    depth_bone: float = 0.0
    limb_muscle: float = 0.0
    limb_fat: float = 0.0
    limb_bone: float = 0.0
    width_mass: float = 0.0
    depth_mass: float = 0.0
    limb_mass: float = 0.0


def validate_body_morph_profile(profile: BodyMorphProfile) -> None:
    """Проверяет входы индивидуальной деривации без скрытых clamp-ов."""
    if (not isfinite(profile.height) or not isfinite(profile.mass)
            or profile.height <= 0.0 or profile.mass <= 0.0):
        raise ValueError("Рост и масса должны быть положительными")
    if (not isfinite(profile.reference_height) or not isfinite(profile.reference_mass)
            or profile.reference_height <= 0.0 or profile.reference_mass <= 0.0):
        raise ValueError("Эталонные рост и масса должны быть положительными")
    for name in ("fatness", "muscularity", "boniness"):
        value = getattr(profile, name)
        if not isfinite(value) or not 0.0 <= value <= 1.0:
            raise ValueError(f"{name} должен быть в диапазоне 0..1")


def derive_body_parts(
    parts: Tuple[BodyPart, ...],
    species: SpeciesRigProfile,
    body: BodyMorphProfile,
    coefficients: BodyMorphCoefficients = BodyMorphCoefficients(),
) -> Tuple[BodyPart, ...]:
    """Деривирует размеры частей из вида и индивидуального телосложения.

    Формула намеренно принимает коэффициенты отдельным объектом: пока калибровка
    не утверждена, нулевые коэффициенты дают только видовой и ростовой масштаб.
    """
    validate_species_rig_profile(species)
    validate_body_morph_profile(body)
    height = species.height_scale * body.height / body.reference_height
    mass = body.mass / body.reference_mass
    width = species.width_scale * (1.0 + coefficients.width_fat * body.fatness
                                   + coefficients.width_muscle * body.muscularity
                                   + coefficients.width_bone * body.boniness
                                   + coefficients.width_mass * (mass - 1.0))
    depth = species.depth_scale * (1.0 + coefficients.depth_fat * body.fatness
                                   + coefficients.depth_muscle * body.muscularity
                                   + coefficients.depth_bone * body.boniness
                                   + coefficients.depth_mass * (mass - 1.0))
    limb = species.limb_scale * (1.0 + coefficients.limb_muscle * body.muscularity
                                 + coefficients.limb_fat * body.fatness
                                 + coefficients.limb_bone * body.boniness
                                 + coefficients.limb_mass * (mass - 1.0))
    if any(not isfinite(value) or value <= 0.0 for value in (height, mass, width, depth, limb)):
        raise ValueError("Профиль телосложения дал неположительный масштаб")

    output = []
    for part in parts:
        is_head = part.zone_id == "Head"
        is_limb = part.zone_id in {"Arm_L", "Arm_R", "Leg_L", "Leg_R"}
        x_scale = width * (species.head_scale if is_head else limb if is_limb else 1.0)
        y_scale = depth * (species.head_scale if is_head else limb if is_limb else 1.0)
        z_scale = height * (species.head_scale if is_head else limb if is_limb else 1.0)
        output.append(BodyPart(
            zone_id=part.zone_id,
            offset_x=part.offset_x * x_scale,
            offset_y=part.offset_y * y_scale,
            offset_z=part.offset_z * z_scale,
            size_w=part.size_w * x_scale,
            size_h=part.size_h * z_scale,
            size_d=part.size_d * y_scale,
            mass_share=part.mass_share,
            capsule_axis_x=part.capsule_axis_x,
            capsule_axis_y=part.capsule_axis_y,
            capsule_axis_z=part.capsule_axis_z,
        ))
    return tuple(output)


def validate_species_rig_profile(profile: SpeciesRigProfile) -> None:
    """Запрещает нулевые/отрицательные коэффициенты профиля вида."""
    if not profile.species_id:
        raise ValueError("Пустой species_id профиля rig")
    values = (
        profile.height_scale,
        profile.width_scale,
        profile.depth_scale,
        profile.head_scale,
        profile.limb_scale,
    )
    if any(not isfinite(value) or value <= 0.0 for value in values):
        raise ValueError(f"Коэффициенты профиля вида должны быть положительными: {profile.species_id}")


def validate_humanoid_rig_zones(parts: Tuple[BodyPart, ...]) -> None:
    """Требует ровно семь канонических зон, не назначая размеров или весов."""
    zones = tuple(part.zone_id for part in parts)
    if len(zones) != len(HUMANOID_RIG_ZONES) or set(zones) != set(HUMANOID_RIG_ZONES):
        raise ValueError(
            "Humanoid rig должен содержать ровно зоны: "
            + ", ".join(HUMANOID_RIG_ZONES)
        )
