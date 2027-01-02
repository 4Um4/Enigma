# path: backend/app/domain/dice.py
# Назначение: единственный примитив бросков вероятностных величин боёвки.
# Зависимости: stdlib (random.Random).
# Основные сущности: roll_d20.
from __future__ import annotations

import random

# Вердикт Мастера (2027-01-02, Шаг 1.5.5): кроме характеристик персонажа
# вероятностные величины в будущем распределяет кубик D20. Примитив живёт
# в домене, принимает ТОЛЬКО seeded rng ядра (DET-1: никакого wall-clock
# и глобального random); потребители передают собственный rng — источник
# зерна остаётся у владельца решения (прецедент KernelRNG combat seed).
_D20_SIDES = 20


def roll_d20(rng: random.Random) -> int:
    """Бросок D20 (1..20) детерминированным seeded-генератором вызывающего."""
    if not isinstance(rng, random.Random):
        raise TypeError("roll_d20 принимает только seeded random.Random ядра")
    return rng.randint(1, _D20_SIDES)
