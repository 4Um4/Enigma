#!/usr/bin/env python3
"""Детальный трекинг: куда уходит каждый НПС + аватар игрока, тик за тиком."""

import logging
import os
import sys
from pathlib import Path

# Путь к backend проекта ENIGMA: переменная окружения ENIGMA_BACKEND
# или ./backend относительно текущего каталога (запуск из корня проекта).
BACKEND = Path(os.environ.get("ENIGMA_BACKEND", "backend")).resolve()
sys.path.insert(0, str(BACKEND))

logging.basicConfig(level=logging.WARNING)
for name in [
    "app.services.npc.life_engine",
    "app.services.spatial.movement_engine",
]:
    logging.getLogger(name).setLevel(logging.INFO)

from tests.gameplay.harness import TavernGameplayHarness  # noqa: E402

h = TavernGameplayHarness(seed=42)
h.new_game()

NPCS = [
    "tavern_keeper_tornin",
    "maid_lusya",
    "guard_borko",
    "blacksmith_orm",
    "thief_shadow",
    "merchant_goran",
    "player",
]

rows = {n: [] for n in NPCS}
trav_events = []
need_events = []


class Handler(logging.Handler):
    def emit(self, record):
        msg = record.getMessage()
        if (
            "INTENT_SCHEDULE" in msg
            or "RELOCATE" in msg
            or "boundary" in msg.lower()
            or "S186" in msg
            or "TRANSFER" in msg.upper()
        ):
            trav_events.append(msg)
        if "Need-driven" in msg:
            need_events.append(msg)


logging.getLogger("app.services.npc.life_engine").addHandler(Handler())
logging.getLogger("app.services.spatial.movement_engine").addHandler(Handler())

for i in range(45):
    r = h.game_loop.idle_tick("Open_road")
    h.counters.ticks += 1
    scene = h._scene_after_tick(r)
    if scene is None:
        continue
    h._last_tick_scene = scene
    positions = scene.get("npc_positions", {})
    for npc_id in NPCS:
        p = positions.get(npc_id)
        if not p:
            rows[npc_id].append((i, "ABSENT"))
            continue
        rows[npc_id].append(
            (
                i,
                f"loc={p.get('location_id') or p.get('location')} node={p.get('position')} act={p.get('activity', '')!r} lp=({round(p.get('local_position', {}).get('x', 0), 1)},{round(p.get('local_position', {}).get('y', 0), 1)})",
            )
        )

print("=" * 100)
for npc_id in NPCS:
    print(f"\n### {npc_id}")
    prev = None
    for tick, desc in rows[npc_id]:
        if desc != prev:
            print(f"  t{tick}: {desc}")
            prev = desc

print("\n\n=== NEED-DRIVEN СОБЫТИЯ (первые 60) ===")
for m in need_events[:60]:
    print(" ", m)

print("\n\n=== TRAVERSAL/BOUNDARY СОБЫТИЯ (первые 80) ===")
for m in trav_events[:80]:
    print(" ", m)
