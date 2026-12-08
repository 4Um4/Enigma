# -*- coding: utf-8 -*-
"""live_check_report v2: statistika sessii (read-only). Fiks tz: sravnenie naive."""
import json
from datetime import datetime
from pathlib import Path

LOGS = Path("data/logs")
sess = json.loads((LOGS / "live_check_session.json").read_text(encoding="utf-8-sig"))
W0 = datetime.fromisoformat(sess["started_at"]).replace(tzinfo=None)
print(f"SESSION: start={W0.isoformat()} stamp={sess['stamp']} pid={sess.get('pid')}")

TS_KEYS = ("ts", "timestamp", "time", "created_at", "updated_at", "datetime")

def _ts(rec):
    for k in TS_KEYS:
        v = rec.get(k)
        if isinstance(v, str) and len(v) >= 19:
            try:
                return datetime.fromisoformat(v[:19])
            except ValueError:
                pass
    return None

TARGETS = ("blacksmith_orm", "merchant_goran", "guard_borko", "maid_lusya",
           "tavern_keeper_tornin", "thief_shadow")


def scan(name, need_group=False, need_targets=False, errors_only=False):
    f = LOGS / name
    if not f.exists():
        print(f"\n=== {name}: OTSUTSTVUET ===")
        return
    total = in_win = 0
    groups = {}
    tl = []
    npcs_seen = {}
    errs = []
    with f.open("r", encoding="utf-8", errors="replace") as fh:
        for line in fh:
            total += 1
            line = line.strip()
            if not line:
                continue
            try:
                rec = json.loads(line)
            except ValueError:
                continue
            t = _ts(rec)
            if t is None or t < W0:
                continue
            in_win += 1
            if errors_only:
                lvl = str(rec.get("level", "")).upper()
                msg = str(rec.get("message", rec.get("msg", rec.get("event", ""))))[:160]
                if "ERROR" in lvl or "CRITICAL" in lvl or "ERROR" in line[:200].upper():
                    errs.append(f"  {t.isoformat()} {lvl}: {msg}")
            if need_group:
                g = str(rec.get("cause") or rec.get("type") or rec.get("event") or rec.get("kind") or "?")
                groups[g] = groups.get(g, 0) + 1
            if need_targets:
                tgt = str(rec.get("target") or rec.get("npc_id") or rec.get("npc") or "")
                if not tgt:
                    continue
                npcs_seen[tgt] = npcs_seen.get(tgt, 0) + 1
                if tgt in TARGETS:
                    tl.append((t, tgt, rec.get("field", rec.get("change", "")),
                               str(rec.get("value", ""))[:70], rec.get("tick")))
    print(f"\n=== {name}: vsego_strok={total}, v_okne_sessii={in_win} ===")
    if need_group and groups:
        print("gruppy (top-20):")
        for g, c in sorted(groups.items(), key=lambda kv: -kv[1])[:20]:
            print(f"  {g}: {c}")
    if npcs_seen:
        print(f"unikalnyh NPC v okne: {len(npcs_seen)}")
        print("  " + ", ".join(sorted(npcs_seen)))
    if tl:
        print(f"sobytiya target-NPC ({len(tl)}, poslednie 40):")
        for t, tgt, fld, val, tick in tl[-40:]:
            print(f"  {t.strftime('%H:%M:%S')} tick={tick} {tgt} {fld} -> {val}")
    if errors_only and errs:
        print(f"ERROR/CRITICAL ({len(errs)}, poslednie 15):")
        for e in errs[-15:]:
            print(e)


scan("scene_changes.jsonl", need_group=True, need_targets=True)
scan("enigma_audit.jsonl", errors_only=True)
for day in ("enigma_20261208.jsonl", "enigma_20261209.jsonl"):
    scan(day, errors_only=True)
scan("combat_log.jsonl", need_group=True)

wt = Path("data/sessions/Open_road/world_tick.json")
if wt.exists():
    print("\n=== world_tick.json (tekuschee) ===")
    print(wt.read_text(encoding="utf-8", errors="replace")[:300])

print("\nLIVE-CHECK-REPORT-OK")
