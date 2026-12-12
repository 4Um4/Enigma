# -*- coding: utf-8 -*-
"""WATCH: zhivoy monitor metadata kampanii (retest FIX-4a). Zapusk: python watch_campaign_meta.py"""
import json
import sys
import time
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
ROOT = Path(__file__).resolve().parent
META = ROOT / "saves" / "Open_road" / "campaign_meta.json"
SCENE = ROOT / "backend" / "data" / "campaigns" / "Open_road" / "campaign_state.json"
WS = ROOT / "backend" / "data" / "worlds" / "Open_road" / "world_state.json"

def read_json(p):
    try:
        return json.loads(p.read_text(encoding="utf-8-sig"))
    except Exception:
        return None

print("WATCH START (Ctrl+C dlya ostanovki)")
print("  meta:  ", META)
print("  scene: ", SCENE)
last = {}
while True:
    snap = {}
    m = read_json(META)
    if m is not None:
        md = m.get("metadata", {})
        snap["wx"] = md.get("player_world_x")
        snap["wy"] = md.get("player_world_y")
        snap["cur_loc"] = md.get("current_location")
    s = read_json(SCENE)
    if s is not None:
        snap["scene_loc"] = (s.get("scene_state") or {}).get("location_id")
    w = read_json(WS)
    if w is not None:
        snap["tick"] = (w.get("world_time") or {}).get("sim_tick")
    if snap != last:
        ts = time.strftime("%H:%M:%S")
        print("[%s] %s" % (ts, snap))
        last = dict(snap)
    time.sleep(2)
