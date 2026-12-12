# -*- coding: utf-8 -*-
"""WATCH 2: zhivoy monitor WorldStateStore (agent_states + world_time). Zapusk: python watch_world_state.py"""
import json
import sys
import time
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
ROOT = Path(__file__).resolve().parent
WS = ROOT / "backend" / "data" / "worlds" / "Open_road" / "world_state.json"

def read_json(p):
    try:
        return json.loads(p.read_text(encoding="utf-8-sig"))
    except Exception:
        return None

print("WATCH WORLD-STATE START (Ctrl+C dlya ostanovki)")
print("  file:", WS)
last = None
while True:
    d = read_json(WS)
    if d is not None:
        wt = d.get("world_time", {})
        agents = {}
        for nid, a in (d.get("agent_states") or {}).items():
            agents[nid] = (a.get("location_id"), a.get("local_x"), a.get("local_y"), a.get("activity"))
        snap = (wt.get("sim_tick"), len(agents), agents)
        if snap != last:
            ts = time.strftime("%H:%M:%S")
            print("[%s] tick=%s agents=%d" % (ts, wt.get("sim_tick"), len(agents)))
            for nid, v in sorted(agents.items()):
                print("    %s: loc=%s xy=(%s,%s) %s" % (nid, v[0], v[1], v[2], v[3]))
            last = snap
    time.sleep(2)
