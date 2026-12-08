# -*- coding: utf-8 -*-
"""DUMP61: srez scene_changes po oknu sessii (read-only)."""
import json
from datetime import datetime
from pathlib import Path

LOGS = Path("data/logs")
sess = json.loads((LOGS / "defg_check_session.json").read_text(encoding="utf-8-sig"))
W0 = datetime.fromisoformat(sess["started_at"]).replace(tzinfo=None)
print(f"SESSION: start={W0.isoformat()} pid={sess.get('pid')}")

def _ts(rec):
    v = rec.get("ts")
    try:
        return datetime.fromisoformat(str(v)[:19])
    except (ValueError, TypeError):
        return None

TARGETS = ("blacksmith_orm", "merchant_goran", "guard_borko", "maid_lusya",
           "tavern_keeper_tornin", "thief_shadow")

groups = {}
pos = {n: [] for n in TARGETS}
trav = []
in_win = 0
win_last = None
with (LOGS / "scene_changes.jsonl").open("r", encoding="utf-8", errors="replace") as fh:
    for line in fh:
        try:
            rec = json.loads(line)
        except ValueError:
            continue
        t = _ts(rec)
        if t is None or t < W0:
            continue
        in_win += 1
        win_last = t
        g = str(rec.get("cause") or rec.get("type") or "?")
        groups[g] = groups.get(g, 0) + 1
        tgt = str(rec.get("target", ""))
        fld = str(rec.get("field", ""))
        tick = rec.get("tick")
        if tgt in TARGETS and fld == "position":
            pos[tgt].append((t, tick, str(rec.get("value", ""))[:50]))
        if str(rec.get("cause", "")) in ("traversal_complete", "semantic_relocation_heading", "traversal_started"):
            trav.append((t, tick, str(rec.get("cause", "")), tgt, str(rec.get("value", ""))[:40]))

print(f"v_okne={in_win}, poslednee sobytie={win_last}")
print("gruppy (top-12):")
for g, c in sorted(groups.items(), key=lambda kv: -kv[1])[:12]:
    print(f"  {g}: {c}")
for n in TARGETS:
    seen = []
    for t, tick, v in pos[n]:
        if not seen or seen[-1][2] != v:
            seen.append((t, tick, v))
    print(f"\n{n}: {len(pos[n])} smen, unikalnyh poziciy {len(seen)}")
    for t, tick, v in seen[-12:]:
        print(f"  {t.strftime('%H:%M:%S')} t{tick} -> {v}")
print(f"\ntraversal/relocation ({len(trav)}, poslednie 20):")
for t, tick, c, tgt, v in trav[-20:]:
    print(f"  {t.strftime('%H:%M:%S')} t{tick} {c} {tgt} -> {v}")
print("\nDUMP61-REPORT-OK")
