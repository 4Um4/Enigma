# path: backend/app/services/body/rig_kinematics.py
# Назначение: чистая деривация мировых AABB частей кинематического collider rig.
# Зависимости: stdlib, app.domain.traversal.
# Основные сущности: PartWorldBox, part_world_boxes.
from __future__ import annotations

import logging
import random
from dataclasses import dataclass
from math import cos, hypot, isfinite, sin
from typing import Mapping, Tuple

from app.domain.traversal import BodyPart, Pose

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class PartWorldBox:
    """Мировой axis-aligned box с сохранённой зоной части тела."""

    zone_id: str
    min_x: float
    min_y: float
    min_z: float
    max_x: float
    max_y: float
    max_z: float


@dataclass(frozen=True)
class CapsuleTransform:
    """Капсула вдоль мировой оси, заданная центром и полуразмерами."""

    zone_id: str
    center: Pose
    radius: float
    half_cylinder: float
    axis_x: float
    axis_y: float
    axis_z: float


@dataclass(frozen=True)
class CapsuleContact:
    """Пара пересекающихся капсул и signed clearance между ними."""

    first_zone: str
    second_zone: str
    clearance: float


def _validate_capsule(capsule: CapsuleTransform) -> None:
    values = (
        capsule.center.x,
        capsule.center.y,
        capsule.center.z,
        capsule.radius,
        capsule.half_cylinder,
        capsule.axis_x,
        capsule.axis_y,
        capsule.axis_z,
    )
    if not capsule.zone_id:
        raise ValueError("Пустой zone_id капсулы")
    if not all(isfinite(value) for value in values):
        raise ValueError(f"Нефинитная геометрия капсулы: {capsule.zone_id}")
    if capsule.radius <= 0.0 or capsule.half_cylinder < 0.0:
        raise ValueError(f"Невалидный размер капсулы: {capsule.zone_id}")
    axis_length_sq = capsule.axis_x**2 + capsule.axis_y**2 + capsule.axis_z**2
    if abs(axis_length_sq - 1.0) > 1e-6:
        raise ValueError(f"Ось капсулы должна быть единичной: {capsule.zone_id}")
    if sum(abs(value) > 1e-6 for value in (capsule.axis_x, capsule.axis_y, capsule.axis_z)) != 1:
        raise ValueError(f"Ось капсулы должна совпадать с локальной координатной осью: {capsule.zone_id}")


def capsule_distance(point: Pose, capsule: CapsuleTransform) -> float:
    """Возвращает signed distance точки до ориентированной капсулы.

    Отрицательное значение означает попадание внутрь капсулы, ноль — на границе.
    Ось капсулы проходит через отрезок center ± axis * half_cylinder.
    """
    _validate_capsule(capsule)
    if not all(isfinite(value) for value in (point.x, point.y, point.z)):
        raise ValueError("Нефинитная точка capsule_distance")
    delta = (
        point.x - capsule.center.x,
        point.y - capsule.center.y,
        point.z - capsule.center.z,
    )
    projection = delta[0] * capsule.axis_x + delta[1] * capsule.axis_y + delta[2] * capsule.axis_z
    clamped = max(-capsule.half_cylinder, min(capsule.half_cylinder, projection))
    closest = (
        capsule.center.x + capsule.axis_x * clamped,
        capsule.center.y + capsule.axis_y * clamped,
        capsule.center.z + capsule.axis_z * clamped,
    )
    return hypot(point.x - closest[0], point.y - closest[1], point.z - closest[2]) - capsule.radius


def capsule_pair_clearance(first: CapsuleTransform, second: CapsuleTransform) -> float:
    """Signed clearance между двумя капсулами.

    Отрицательное значение означает пересечение, ноль — касание. Расчёт основан
    на минимальном расстоянии между центральными отрезками; функция не разрешает
    контакт и не меняет положение объектов.
    """
    _validate_capsule(first)
    _validate_capsule(second)
    return _capsule_pair_clearance_unchecked(first, second)


def capsule_contacts(capsules: Tuple[CapsuleTransform, ...]) -> Tuple[CapsuleContact, ...]:
    """Возвращает пересекающиеся пары в детерминированном порядке входа."""
    if len({capsule.zone_id for capsule in capsules}) != len(capsules):
        raise ValueError("Повторяющийся zone_id в наборе капсул")
    for capsule in capsules:
        _validate_capsule(capsule)
    contacts = []
    for i, first in enumerate(capsules):
        for second in capsules[i + 1:]:
            clearance = _capsule_pair_clearance_unchecked(first, second)
            if clearance < 0.0:
                contacts.append(CapsuleContact(first.zone_id, second.zone_id, clearance))
    return tuple(contacts)


def _capsule_pair_clearance_unchecked(first: CapsuleTransform, second: CapsuleTransform) -> float:
    """Внутренний расчёт после единой валидации набора капсул."""
    p1 = (first.center.x, first.center.y, first.center.z)
    p2 = (second.center.x, second.center.y, second.center.z)
    d1 = (first.axis_x, first.axis_y, first.axis_z)
    d2 = (second.axis_x, second.axis_y, second.axis_z)
    a = tuple(p1[i] - d1[i] * first.half_cylinder for i in range(3))
    b = tuple(p1[i] + d1[i] * first.half_cylinder for i in range(3))
    c = tuple(p2[i] - d2[i] * second.half_cylinder for i in range(3))
    d = tuple(p2[i] + d2[i] * second.half_cylinder for i in range(3))
    u = tuple(b[i] - a[i] for i in range(3))
    v = tuple(d[i] - c[i] for i in range(3))
    w = tuple(a[i] - c[i] for i in range(3))
    dot = lambda x, y: sum(x[i] * y[i] for i in range(3))
    aa, bb, cc = dot(u, u), dot(u, v), dot(v, v)
    dd, ee = dot(u, w), dot(v, w)
    denom = aa * cc - bb * bb
    if aa <= 1e-15 and cc <= 1e-15:
        s = t = 0.0
    elif aa <= 1e-15:
        s, t = 0.0, max(0.0, min(1.0, ee / cc))
    elif cc <= 1e-15:
        s, t = max(0.0, min(1.0, -dd / aa)), 0.0
    else:
        s = max(0.0, min(1.0, (bb * ee - cc * dd) / denom)) if denom > 1e-15 else 0.0
        t = (bb * s + ee) / cc
        if t < 0.0:
            t = 0.0
            s = max(0.0, min(1.0, -dd / aa))
        elif t > 1.0:
            t = 1.0
            s = max(0.0, min(1.0, (bb - dd) / aa))
    delta = tuple(w[i] + s * u[i] - t * v[i] for i in range(3))
    return hypot(*delta) - first.radius - second.radius


def locate_capsule_zones(point: Pose, capsules: Tuple[CapsuleTransform, ...]) -> Tuple[str, ...]:
    """Возвращает все содержащие точку зоны в порядке профиля.

    Несколько зон означают геометрическое перекрытие на стыке; вызывающий слой
    может сохранить неоднозначность, не теряя кандидатов narrowphase.
    """
    return tuple(c.zone_id for c in capsules if capsule_distance(point, c) <= 0.0)


def locate_capsule_zone(point: Pose, capsules: Tuple[CapsuleTransform, ...]) -> str | None:
    """Выбирает зону с наибольшим проникновением внутрь капсулы.

    При точном равенстве глубин остаётся первая зона в переданном профиле.
    Это явный tie-break, а не дополнительная таблица приоритетов зон.
    """
    best_zone = None
    best_distance = 0.0
    for capsule in capsules:
        distance = capsule_distance(point, capsule)
        if distance <= 0.0 and (best_zone is None or distance < best_distance):
            best_zone = capsule.zone_id
            best_distance = distance
    return best_zone


def validate_body_parts(parts: Tuple[BodyPart, ...], require_unit_mass: bool = False) -> None:
    """Проверяет калиброванный набор частей до его допуска в narrowphase."""
    seen = set()
    mass_total = 0.0
    for part in parts:
        if not part.zone_id or part.zone_id in seen:
            raise ValueError(f"Повторяющаяся или пустая зона части: {part.zone_id!r}")
        seen.add(part.zone_id)
        values = (
            part.offset_x, part.offset_y, part.offset_z,
            part.size_w, part.size_h, part.size_d, part.mass_share,
            part.capsule_axis_x, part.capsule_axis_y, part.capsule_axis_z,
        )
        if not all(isfinite(value) for value in values):
            raise ValueError(f"Нефинитное значение части: {part.zone_id}")
        if min(part.size_w, part.size_h, part.size_d) <= 0.0:
            raise ValueError(f"Размер части должен быть положительным: {part.zone_id}")
        if not 0.0 <= part.mass_share <= 1.0:
            raise ValueError(f"mass_share вне диапазона: {part.zone_id}")
        axis = (part.capsule_axis_x, part.capsule_axis_y, part.capsule_axis_z)
        if abs(sum(value * value for value in axis) - 1.0) > 1e-6:
            raise ValueError(f"Ось капсулы должна быть единичной: {part.zone_id}")
        if sum(abs(value) > 1e-6 for value in axis) != 1:
            raise ValueError(f"Ось капсулы должна совпадать с локальной координатной осью: {part.zone_id}")
        mass_total += part.mass_share
    if require_unit_mass and parts and abs(mass_total - 1.0) > 1e-6:
        raise ValueError(f"Сумма mass_share должна быть 1.0, получено {mass_total}")


def capsule_transforms(
    parts: Tuple[BodyPart, ...],
    local_position: Pose,
    body_heading: float,
    posture: str,
    posture_offsets: Mapping[str, Mapping[str, Pose]],
) -> Tuple[CapsuleTransform, ...]:
    """Выводит локально ориентированные капсулы из AABB-габаритов частей.

    Капсула ориентирована вертикально по Z до применения body_heading; её
    центральный цилиндр неотрицателен. Функция не запускает столкновения и ничего
    не записывает в состояние актёра.
    """
    if not posture:
        raise ValueError("posture не должен быть пустым")
    adjustments = posture_offsets.get(posture)
    if adjustments is None:
        raise ValueError(f"Нет калиброванного профиля позы: {posture}")
    validate_body_parts(parts)
    c, s = cos(body_heading), sin(body_heading)
    result = []
    for part in parts:
        adjustment = adjustments.get(part.zone_id, Pose(0.0, 0.0, 0.0))
        local_x = part.offset_x + adjustment.x
        local_y = part.offset_y + adjustment.y
        center = Pose(
            x=local_position.x + c * local_x - s * local_y,
            y=local_position.y + s * local_x + c * local_y,
            z=local_position.z + part.offset_z + adjustment.z,
        )
        local_axis_x, local_axis_y, local_axis_z = (
            part.capsule_axis_x, part.capsule_axis_y, part.capsule_axis_z
        )
        axis_x = c * local_axis_x - s * local_axis_y
        axis_y = s * local_axis_x + c * local_axis_y
        axis_z = local_axis_z
        if abs(local_axis_z) > 1e-6:
            axial_size = part.size_h
            radius = min(part.size_w, part.size_d) / 2.0
        elif abs(local_axis_x) > 1e-6:
            axial_size = part.size_w
            radius = min(part.size_h, part.size_d) / 2.0
        else:
            axial_size = part.size_d
            radius = min(part.size_w, part.size_h) / 2.0
        half_cylinder = max(0.0, (axial_size - 2.0 * radius) / 2.0)
        result.append(
            CapsuleTransform(
                zone_id=part.zone_id,
                center=center,
                radius=radius,
                half_cylinder=half_cylinder,
                axis_x=axis_x,
                axis_y=axis_y,
                axis_z=axis_z,
            )
        )
    return tuple(result)


def part_world_boxes(
    local_position: Pose,
    body_heading: float,
    posture: str,
    parts: Tuple[BodyPart, ...],
    posture_offsets: Mapping[str, Mapping[str, Pose]],
) -> Tuple[PartWorldBox, ...]:
    """Проецирует локальные части в мировые AABB без записи состояния.

    `posture_offsets` — калиброванные локальные добавочные смещения по posture и
    zone_id. Таблица передаётся владельцем профиля тела: модуль не выдумывает
    антропометрические поправки. Heading задаётся радианами вокруг оси Z.
    Локальные X/Y вращаются в плоскости, Z остаётся вертикалью.
    """
    if not posture:
        raise ValueError("posture не должен быть пустым")
    adjustments = posture_offsets.get(posture)
    if adjustments is None:
        raise ValueError(f"Нет калиброванного профиля позы: {posture}")
    validate_body_parts(parts)

    c, s = cos(body_heading), sin(body_heading)
    boxes = []
    for part in parts:
        adjustment = adjustments.get(part.zone_id, Pose(0.0, 0.0, 0.0))
        local_x = part.offset_x + adjustment.x
        local_y = part.offset_y + adjustment.y
        center_x = local_position.x + c * local_x - s * local_y
        center_y = local_position.y + s * local_x + c * local_y
        center_z = local_position.z + part.offset_z + adjustment.z

        half_x = (abs(c) * part.size_w + abs(s) * part.size_d) / 2.0
        half_y = (abs(s) * part.size_w + abs(c) * part.size_d) / 2.0
        half_z = part.size_h / 2.0
        boxes.append(
            PartWorldBox(
                zone_id=part.zone_id,
                min_x=center_x - half_x,
                min_y=center_y - half_y,
                min_z=center_z - half_z,
                max_x=center_x + half_x,
                max_y=center_y + half_y,
                max_z=center_z + half_z,
            )
        )
    return tuple(boxes)


def part_box_volume(part: BodyPart) -> float:
    """Объём AABB части в локальных осях (поворот не меняет произведение размеров)."""
    return part.size_w * part.size_h * part.size_d


def zone_from_point(boxes: Tuple[PartWorldBox, ...], point: Pose) -> str | None:
    """Возвращает zone_id первой части (детерминированный порядок входа),
    чей мировой AABB содержит точку; ни одна — None (зона из факта, не из весов).
    """
    for box in boxes:
        if (
            box.min_x <= point.x <= box.max_x
            and box.min_y <= point.y <= box.max_y
            and box.min_z <= point.z <= box.max_z
        ):
            return box.zone_id
    return None


def sample_zone_by_geometry(
    parts: Tuple[BodyPart, ...],
    body_heading: float,
    local_position: Pose,
    posture: str,
    posture_offsets: Mapping[str, Mapping[str, Pose]],
    rng: random.Random,
) -> str | None:
    """Геометрическое разрешение зоны попадания (Шаг 1.5.5, вердикт Мастера
    2027-01-02: «зона — из математики, геометрия»).

    Часть выбирается объёмно-взвешенно (вероятность = доля объёма части
    в силуэте: высокий NPC уязвимее в ноги, ребёнок — в голову, без
    рукописных весов), точка попадания бросается внутри её мирового AABB —
    это факт попадания; зона возвращается из факта через zone_from_point.
    Seeded rng ядра (не wall-clock). Слот D20-кубика Мастера: дискретная
    лестница бросков заменит uniform-прокатку без смены контракта.

    Возвращает rig zone_id или None (геометрия не калибрована —
    вызывающий честно падает в legacy-веса).
    """
    validate_body_parts(parts)
    try:
        boxes = part_world_boxes(local_position, body_heading, posture, parts, posture_offsets)
    except ValueError as _geom_err:
        logger.warning("[RIG] геометрия части не построена (%s) — fallback в legacy-веса", _geom_err)
        return None
    weights = [part_box_volume(part) for part in parts]
    total = sum(weights)
    if total <= 0.0:
        return None
    roll = rng.uniform(0.0, total)
    accumulator = 0.0
    chosen_box = boxes[-1]
    for part, weight, box in zip(parts, weights, boxes):
        accumulator += weight
        if roll <= accumulator:
            chosen_box = box
            break
    point = Pose(
        rng.uniform(chosen_box.min_x, chosen_box.max_x),
        rng.uniform(chosen_box.min_y, chosen_box.max_y),
        rng.uniform(chosen_box.min_z, chosen_box.max_z),
    )
    return zone_from_point(boxes, point)
