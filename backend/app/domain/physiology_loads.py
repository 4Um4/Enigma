# path: backend/app/domain/physiology_loads.py
# Назначение: SSOT-реестр физиологических нагрузок активностей (SP-4C-C2,
#   закрытие долга «HEAVY_ACTIVITY_LABELS статичен»). Единственный источник
#   истины: label → нагрузка per tick при load-формуле BodyEngine. Классификация
#   «тяжёлая/лёгкая» — ПРОИЗВОДНАЯ от порога, а не ручной список: новая метка
#   с нагрузкой ≥ HEAVY_LOAD_THRESHOLD автоматически становится тяжёлой
#   (verdict/premium подхватывают её без правки реестра классификации).
#   Сервисы (body_engine) читают домен — обратное запрещено (INV-DOMAIN-PURITY).
# Зависимости: typing (только).
# Основные сущности: PHYSIOLOGICAL_LOADS, HEAVY_LOAD_THRESHOLD,
#   heavy_activity_labels, is_heavy_activity.

from typing import Dict, FrozenSet

# Физиологическая нагрузка по метке активности (per tick, формула BodyEngine).
# Перенос дословно из body_engine._ACTIVITY_LOADS (числа не менялись).
PHYSIOLOGICAL_LOADS: Dict[str, float] = {
    "": 0.0,  # IDLE
    "idle": 0.0,
    "sleeping": 0.1,  # REST (low baseline, but high recovery via coupling)
    "resting": 0.1,
    "eating": 0.2,
    "Обедает за столом": 0.2,
    "Обедает в общем зале": 0.2,
    "guarding_gate": 0.5,  # WORK (standing watch)
    "working": 0.5,
    "serving": 0.5,  # SERVE: фактическая работа продавца (метка Living Activity)
}

# Порог «тяжёлой» деятельности: нагрузка ≥ порога требует манипуляции/усилия —
# на неё действуют verdict-ограничения режима и риск-надбавка.
HEAVY_LOAD_THRESHOLD: float = 0.5


def heavy_activity_labels() -> FrozenSet[str]:
    """Производная классификация тяжёлых активностей (не ручной список)."""
    return frozenset(
        label for label, load in PHYSIOLOGICAL_LOADS.items() if load >= HEAVY_LOAD_THRESHOLD
    )


def is_heavy_activity(activity_label: str) -> bool:
    """Тяжёлая ли деятельность: нагрузка метки ≥ HEAVY_LOAD_THRESHOLD."""
    return PHYSIOLOGICAL_LOADS.get(activity_label, 0.0) >= HEAVY_LOAD_THRESHOLD
