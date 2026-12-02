#!/usr/bin/env python3
"""Проверка ресурсов: объекты сцены, экономические профили, торговля."""

import json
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

scene = h.game_loop.scene_manager.get_scene_state("Open_road", "tavern")
objects = scene.get("objects", {})
print(f"=== objects в сцене tavern: {len(objects)} ===")
for k, v in objects.items():
    print(f"  {k}: name={v.get('name')!r} type={v.get('type')!r} state={v.get('state')!r}")
    extra = {
        kk: vv
        for kk, vv in v.items()
        if kk
        not in (
            "name",
            "type",
            "state",
            "position",
            "size",
            "interactable",
            "material",
            "hp",
            "max_hp",
            "light",
            "count",
            "sprite",
            "id",
            "rotation",
            "passability",
            "cover",
            "color",
            "show_name",
        )
    }
    if extra:
        print(f"      EXTRA: {json.dumps(extra, ensure_ascii=False)[:200]}")

# Экономические профили
profiles = h.game_loop._svc.get_or_create_economic_profiles("Open_road")
print("\n=== Экономические профили (stock_for_sale / goods) ===")
for nid, p in profiles.items():
    stock = getattr(p, "stock_for_sale", None)
    goods = getattr(p, "goods", None)
    if stock or goods:
        print(f"  {nid}: stock={stock} goods={goods}")
print("  (остальные профили — без товара)")

# Проверка прямой торговли без ручного посева
from types import SimpleNamespace

ctx = SimpleNamespace(
    scene_state=scene,
    tick_number=1,
    campaign_id="Open_road",
    npc_services=h.game_loop._svc,
    all_npcs_raw=h.game_loop._resolve_npcs_snapshot("Open_road") or [],
)
import os

os.environ["WORK_ENABLED"] = "1"
from app.services.economy.work_orders import create_order, work_enabled

print("\nwork_enabled:", work_enabled())
try:
    oid = create_order(ctx, buyer="player", good="ale", orchestrator=h.game_loop._tick_orch)
    print("create_order(player, ale) →", oid)
    if oid:
        print("  order:", ctx.scene_state.get("work_orders", {}).get(oid))
except Exception as e:
    print("create_order failed:", type(e).__name__, e)
os.environ.pop("WORK_ENABLED", None)
