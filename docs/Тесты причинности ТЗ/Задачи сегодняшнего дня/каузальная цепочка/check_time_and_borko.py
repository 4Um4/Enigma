#!/usr/bin/env python3
"""Какое время видит LifeEngine на первых тиках + траектории Borko/Goran/Tornin."""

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

sm = h.game_loop.scene_manager
LOCS = ("tavern", "city_gate", "market_square")


class Col(logging.Handler):
    def __init__(self):
        super().__init__(level=logging.INFO)
        self.lines = []

    def emit(self, record):
        m = record.getMessage()
        if any(
            k in m
            for k in ("Тик #", "SCHED_TRACE", "INTENT_SCHEDULE", "BOUNDARY_DWELL", "S186", "Need-driven", "OFFSCREEN")
        ):
            self.lines.append(m)


col = Col()
lg = logging.getLogger("app.services.npc.life_engine")
lg.setLevel(logging.INFO)
lg.addHandler(col)
lg2 = logging.getLogger("app.services.spatial.movement_engine")
lg2.setLevel(logging.INFO)
lg2.addHandler(col)

print("=== Начальное состояние сцен ===")
for loc in LOCS:
    sc = sm.get_scene_state("Open_road", loc) or {}
    env = sc.get("environment", {})
    print(
        f"  {loc}: tick={sc.get('tick')} time_of_day={env.get('time_of_day')!r} npcs={sorted((sc.get('npc_positions') or {}).keys())}"
    )

for i in range(30):
    h.game_loop.idle_tick("Open_road")

print("\n=== Логи LifeEngine (первые ~70 строк) ===")
for m in col.lines[:70]:
    print(" ", m[:200])

print("\n=== Состояние сцен после 30 тиков ===")
for loc in LOCS:
    sc = sm.get_scene_state("Open_road", loc) or {}
    env = sc.get("environment", {})
    print(f"\n  --- {loc}: tick={sc.get('tick')} time={env.get('time_of_day')!r}")
    for nid, p in (sc.get("npc_positions") or {}).items():
        print(
            f"    {nid}: loc={p.get('location_id') or p.get('location')} node={p.get('position')} act={p.get('activity', '')!r} visible={p.get('visible')}"
        )
