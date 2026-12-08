# -*- coding: utf-8 -*-
"""DUMP48: pozicii i perehody target-NPC v okne sessii (read-only)."""
import json
from datetime import datetime
from pathlib import Path

LOGS = Path("data/logs")
sess = json.loads((LOGS / "live_check_session.json").read_text(encoding="utf-8-sig"))
W0 = datetime.fromisoformat(sess["started_at"]).replace(tzinfo=None)

def _ts(rec):
    v = rec.get("ts")
    try:
        return datetime.fromisoformat(str(v)[:19])
    except (ValueError, TypeError):
        return None

TARGETS = ("blacksmith_orm", "merchant_goran", "guard_borko",
           "maid_lusya", "tavern_keeper_tornin", "thief_shadow")

pos = {n: [] for n in TARGETS}
trav = []
fields = {}
in_win = 0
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
        fld = str(rec.get("field", ""))
        fields[fld] = fields.get(fld, 0) + 1
        tgt = str(rec.get("target", ""))
        tick = rec.get("tick")
        if tgt in TARGETS and fld == "position":
            pos[tgt].append((t, tick, str(rec.get("value", ""))[:60]))
        if str(rec.get("cause", "")) in ("traversal_complete", "semantic_relocation_heading"):
            trav.append((t, tick, str(rec.get("cause", "")), tgt, str(rec.get("value", ""))[:50]))

print(f"v_okne={in_win}; polya: {dict(sorted(fields.items(), key=lambda kv: -kv[1]))}")
print("\n=== POZICII target-NPC (vse, strokek na NPC) ===")
for n in TARGETS:
    print(f"\n{n}: {len(pos[n])} smen pozicii")
    seen = []
    for t, tick, v in pos[n]:
        if not seen or seen[-1][2] != v:
            seen.append((t, tick, v))
    for t, tick, v in seen[:20]:
        print(f"  {t.strftime('%H:%M:%S')} t{tick} -> {v}")

print(f"\n=== traversal/relocation ({len(trav)}, pervye 25) ===")
for t, tick, c, tgt, v in trav[:25]:
    print(f"  {t.strftime('%H:%M:%S')} t{tick} {c} {tgt} -> {v}")
print("\nDUMP48-OK")
