#!/usr/bin/env python3
"""Probe 3m: verifikaciya FIX-D4 (270 tickov, seed=42, 20:00, 12x, izolyaciya world_tick.json)."""
import logging
import os
import sys
import time
from pathlib import Path

print("CANARY: start", flush=True)

BACKEND = Path(os.environ.get("ENIGMA_BACKEND", ".")).resolve()
sys.path.insert(0, str(BACKEND))

WT = BACKEND / "data" / "sessions" / "Open_road" / "world_tick.json"
_WT_BAK = WT.read_bytes() if WT.exists() else None
if WT.exists():
    WT.unlink()
print(f"CANARY: world_tick.json removed (was_exists={_WT_BAK is not None})", flush=True)

try:
    _CAP_RECORDS = []

    class _Cap(logging.Handler):
        def emit(self, record):
            try:
                _CAP_RECORDS.append(record.getMessage())
            except Exception:
                pass

    logging.basicConfig(level=logging.WARNING)
    for _lname in ("app.services.npc.sleep_lifecycle_service",
                   "app.services.spatial.graph_compiler"):
        _lg = logging.getLogger(_lname)
        _lg.setLevel(logging.INFO)
        _lg.addHandler(_Cap())
        _lg.propagate = False

    from app.services.npc.sleep_onset_resolver import SleepOnsetResolver

    _ORIG_RESOLVE = SleepOnsetResolver.resolve
    _TARGETS = {"blacksmith_orm", "merchant_goran", "guard_borko",
                "maid_lusya", "tavern_keeper_tornin"}
    _BYPASS = {"blocked_threat": 0, "blocked_paralysis": 0,
               "blocked_stress": 0, "travelling": 0}

    def _cnt_resolve(npc, tick, bed_ok, settled):
        _res = _ORIG_RESOLVE(npc, tick, bed_ok=bed_ok, settled=settled)
        _nid = npc.get("npc_id") or npc.get("id") or ""
        if _nid in _TARGETS and _res.reason in _BYPASS:
            _BYPASS[_res.reason] += 1
        return _res

    SleepOnsetResolver.resolve = staticmethod(_cnt_resolve)

    from app.core.calendar import Calendar
    from tests.gameplay.harness import TavernGameplayHarness

    h = TavernGameplayHarness(seed=42)
    h.new_game()
    sm = h.game_loop.scene_manager
    scene = sm.get_scene_state("Open_road", "tavern")
    scene["environment"]["time_of_day"] = "20:00"
    scene["game_time_seconds"] = 20 * 3600
    scene["time_scale"] = 12
    sm.save_scene_state("Open_road", scene)
    print("CANARY: setup done", flush=True)

    NPCS = ["maid_lusya", "blacksmith_orm", "thief_shadow",
            "tavern_keeper_tornin", "guard_borko", "merchant_goran"]

    def _find(obj, key, out):
        if isinstance(obj, dict):
            for k, v in obj.items():
                if k == key:
                    out.append(v)
                _find(v, key, out)
        elif isinstance(obj, list):
            for v in obj:
                _find(v, key, out)
        return out

    def first(obj, key):
        out = _find(obj, key, [])
        return out[0] if out else None

    def snapshot(i):
        sc_t = sm.get_scene_state("Open_road", "tavern") or {}
        sc_c = sm.get_scene_state("Open_road", "city_gate") or {}
        gts = sc_t.get("game_time_seconds", 0)
        print(f"\n=== tick {i} (time {Calendar.format_time(int(gts))}) ===", flush=True)
        for nid in NPCS:
            p = (sc_t.get("npc_positions") or {}).get(nid) or (sc_c.get("npc_positions") or {}).get(nid) or {}
            body = h.read_body(nid) or {}
            ins = h.inspect_npc(nid) or {}
            print(f"  {nid}: {p.get('position')} act={p.get('activity', '')!r}"
                  f" stress={first(ins, 'stress')} onset={first(body, 'sleep_onset_tick')}", flush=True)

    t0 = time.perf_counter()
    for i in range(270):
        t1 = time.perf_counter()
        h.game_loop.idle_tick("Open_road")
        if time.perf_counter() - t1 > 15:
            print(f"[SLOW] tick {i}", flush=True)
        if i % 30 == 0:
            print(f"... tick {i} ({time.perf_counter() - t0:.0f}s)", flush=True)
        if i in (100, 140, 180, 269):
            snapshot(i)

    _ons = [m for m in _CAP_RECORDS if "[SLEEP_ONSET]" in m]
    _fixd = [m for m in _CAP_RECORDS if "[GRAPH_COMPILER][FIX-D]" in m]
    print("\n=== SUMMARY ===", flush=True)
    print(f"SLEEP_ONSET captured={len(_ons)}", flush=True)
    for m in _ons[:20]:
        print(f"  {m}", flush=True)
    print(f"GRAPH_COMPILER FIX-D lines={len(_fixd)}", flush=True)
    for m in _fixd[:15]:
        print(f"  {m}", flush=True)
    print(f"SLEEP BYPASSED={sum(_BYPASS.values())} breakdown={_BYPASS}", flush=True)
    print("\nCANARY: probe done", flush=True)
finally:
    if _WT_BAK is not None:
        WT.parent.mkdir(parents=True, exist_ok=True)
        WT.write_bytes(_WT_BAK)
        print("CANARY: world_tick.json restored", flush=True)
