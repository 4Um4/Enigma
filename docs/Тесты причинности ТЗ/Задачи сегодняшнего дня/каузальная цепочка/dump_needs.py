#!/usr/bin/env python3
"""Дамп потребностей НПС после 30 тиков — проверка насыщения shelter_urge."""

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
for i in range(30):
    h.game_loop.idle_tick("Open_road")

engine = h.game_loop._get_life_engine()
npcs = engine.get_npc_states("Open_road")
print("=== Потребности после 30 тиков (порог 0.5) ===")
for n in npcs:
    nid = n.get("id") or n.get("npc_id")
    needs = n.get("needs") or {}
    routine = (n.get("routine") or {}).get("current")
    print(f"  {nid}: needs={ {k: round(v, 2) for k, v in needs.items() if v} } routine.current={routine!r}")
