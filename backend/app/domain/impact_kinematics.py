# path: backend/app/domain/impact_kinematics.py
# Назначение: Шаг 1.6 (BUILD_MAP Ф6, ТЗ Ветвь 1) — кинематика столкновений
#     и мост силы К-9: импульс сближения из масс и скоростей, сила удара
#     из импульса. Чистая математика, без состояния (детерминизм, DET-1).
# Зависимости: stdlib (typing)
# Основные сущности: reduced_mass, collision_impulse, impact_force,
#     shove_impulse
# Единицы: расстояние — метры, время — тик, масса — кг, импульс — кг·м/тик.

from __future__ import annotations

from typing import Tuple


def reduced_mass(mass_a: float, mass_b: float) -> float:
    """Приведённая масса пары: μ = m1·m2/(m1+m2); вырожденные массы → 0."""
    total = float(mass_a) + float(mass_b)
    if total <= 0.0:
        return 0.0
    return float(mass_a) * float(mass_b) / total


def collision_impulse(
    mass_a: float,
    mass_b: float,
    velocity_a: Tuple[float, float],
    velocity_b: Tuple[float, float],
    normal: Tuple[float, float],
) -> float:
    """Скалярный импульс сближения пары тел по нормали контакта (≥ 0).

    J = μ · (v_a − v_b)·n̂ — проекция относительной скорости на нормаль
    (n̂ — от A к B); тела сближаются → импульс положителен, расходятся → 0
    (пересечение без сближения — соприкосновение, не удар).
    """
    nx, ny = float(normal[0]), float(normal[1])
    norm = (nx * nx + ny * ny) ** 0.5
    if norm <= 1e-9:
        return 0.0
    nx, ny = nx / norm, ny / norm
    v_rel_n = (float(velocity_a[0]) - float(velocity_b[0])) * nx + (float(velocity_a[1]) - float(velocity_b[1])) * ny
    if v_rel_n <= 0.0:
        return 0.0
    return reduced_mass(mass_a, mass_b) * v_rel_n


def impact_force(impulse: float, dt_ticks: float = 1.0) -> float:
    """Средняя сила удара за длительность контакта: F = J/Δt (≥ 0).

    Δt контакта — 1 тик (ядро не моделирует деформацию); мост в боевую
    шкалу force (ImpactIntentDTO) — линейный множитель на стороне издателя.
    """
    if dt_ticks <= 0.0:
        return 0.0
    return max(0.0, float(impulse) / float(dt_ticks))


def shove_impulse(push_mass: float, push_speed: float, pusher_mass: float) -> float:
    """Импульс толчка (SHOVE): толкающий вкладывает свою массу и скорость.

    Приближение неупругого толчка: импульс цели ≈ μ·v_толчка, где μ —
    приведённая масса пары; «большой кинематический эффект, малый урон»
    (ТЗ Шаг 1.6.2) обеспечивается издателем: сила в боевой канал идёт
    пониженным множителем, смещение — полным.
    """
    if push_speed <= 0.0:
        return 0.0
    return reduced_mass(push_mass, pusher_mass) * float(push_speed)
