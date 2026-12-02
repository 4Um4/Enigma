#!/usr/bin/env python3
"""Headless-воспроизведение старта игры: куда уходят НПС в первые 40 тиков."""

import json
import logging
import os
import sys
from pathlib import Path

# Путь к backend проекта ENIGMA: переменная окружения ENIGMA_BACKEND
# или ./backend относительно текущего каталога (запуск из корня проекта).
BACKEND = Path(os.environ.get("ENIGMA_BACKEND", "backend")).resolve()
sys.path.insert(0, str(BACKEND))

logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")
# Включаем INFO для ключевых модулей
for name in [
    "app.services.npc.life_engine",
    "app.services.spatial.movement_engine",
    "app.services.spatial.graph_compiler",
    "app.services.game_loop",
]:
    logging.getLogger(name).setLevel(logging.INFO)

from tests.gameplay.harness import TavernGameplayHarness  # noqa: E402

h = TavernGameplayHarness(seed=42)
h.new_game()

NPCS = ["tavern_keeper_tornin", "maid_lusya", "guard_borko", "blacksmith_orm", "thief_shadow", "merchant_goran"]


def snap(label):
    scene = h._last_tick_scene
    if scene is None:
        print(f"[{label}] no scene")
        return
    print(f"\n=== {label} | tick={scene.get('tick')} game_time={scene.get('game_time_seconds')} ===")
    positions = scene.get("npc_positions", {})
    for npc_id in NPCS:
        p = positions.get(npc_id)
        if not p:
            print(f"  {npc_id}: ABSENT from scene")
            continue
        loc = p.get("location_id") or p.get("location")
        pos = p.get("position")
        lp = p.get("local_position")
        print(f"  {npc_id}: loc={loc} node={pos} local={lp}")

    trav = scene.get("active_traversals", {})
    for tid, t in list(trav.items())[:12]:
        print(
            f"  TRAVERSAL {tid}: {json.dumps({k: t.get(k) for k in ('actor_id', 'from_node_id', 'to_node_id', 'target_node_id', 'mode', 'status', 'via_node', 'target_location_id') if k in t}, ensure_ascii=False)}"
        )


for i in range(41):
    r = h.game_loop.idle_tick("Open_road")
    h.counters.ticks += 1
    scene = h._scene_after_tick(r)
    if scene is not None:
        h._last_tick_scene = scene
        h.counters.observe_scene(scene)
    if i in (0, 1, 2, 3, 4, 5, 7, 9, 12, 15, 20, 25, 30, 35, 40):
        snap(f"after tick {i}")

print("\nCounters:", json.dumps(h.counters.events_by_type, ensure_ascii=False))
print("ticks:", h.counters.ticks, "game_time:", h.counters.game_time_seconds)
