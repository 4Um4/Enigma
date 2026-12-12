# -*- coding: utf-8 -*-
"""
PerceptionEngine — как NPC воспринимает статус игрока
backend/app/services/npc/perception_engine.py

Работает < 15ms. Не использует LLM.
"""

from __future__ import annotations

from typing import Dict, List

# Маркеры → статус (сумма = воспринимаемый статус)
MARKER_STATUS: Dict[str, int] = {
    "royal_crown": +50,
    "noble_clothes": +30,
    "fine_armor": +20,
    "guild_badge": +20,
    "heavy_armor": +10,
    "military_emblem": +15,
    "merchant_clothes": +10,
    "tunic": 0,
    "rags": -30,
    "slave_collar": -60,
    "chains": -50,
    "blood_on_clothes": -10,
    "begging_bowl": -40,
}


def assess_status(visible_markers: List[str]) -> int:
    """Вычисляет воспринимаемый статус игрока (0–100)."""
    score = 50  # базовый нейтральный
    for marker in visible_markers:
        score += MARKER_STATUS.get(marker, 0)
    return max(0, min(100, score))

