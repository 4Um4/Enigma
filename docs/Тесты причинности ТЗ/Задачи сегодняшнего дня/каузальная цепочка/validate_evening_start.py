#!/usr/bin/env python3
"""Валидация гипотезы: старт в 19:00 (вечер) вместо 12:00 — уходит ли массовый исход."""

import logging
import os
import sys
from pathlib import Path

# Путь к backend проекта ENIGMA: переменная окружения ENIGMA_BACKEND
# или ./backend относительно текущего каталога (запуск из корня проекта).
BACKEND = Path(os.environ.get("ENIGMA_BACKEND", "backend")).resolve()
sys.path.insert(0, str(BACKEND))
logging.basicConfig(level=logging.WARNING)

from tests.gameplay.harness import TavernGameplayHarness  # noqa: E402

h = TavernGameplayHarness(seed=42)
h.new_game()

# Подмена начального времени: 19:00 вместо дефолтных 12:00
sm = h.game_loop.scene_manager
scene = sm.get_scene_state("Open_road", "tavern")
scene["environment"]["time_of_day"] = "19:00"
scene["game_time_seconds"] = 19 * 3600
sm.save_scene_state("Open_road", scene)

NPCS = [
    "tavern_keeper_tornin",
    "maid_lusya",
    "guard_borko",
    "blacksmith_orm",
    "thief_shadow",
    "merchant_goran",
    "player",
]

for i in range(30):
    h.game_loop.idle_tick("Open_road")

print("=== После 30 тиков при старте 19:00 ===")
for loc in ("tavern", "city_gate", "market_square"):
    sc = sm.get_scene_state("Open_road", loc) or {}
    env = sc.get("environment", {})
    pos = sc.get("npc_positions") or {}
    present = [k for k in NPCS if k in pos]
    print(f"  {loc}: tick={sc.get('tick')} time={env.get('time_of_day')!r} → {present}")
    for nid in present:
        p = pos[nid]
        print(
            f"     {nid}: node={p.get('position')} act={p.get('activity', '')!r} loc={p.get('location_id') or p.get('location')}"
        )
