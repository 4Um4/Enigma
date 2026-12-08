# -*- coding: utf-8 -*-
"""DUMP47: srez scene_changes.jsonl po oknu sessii (read-only)."""
import json
from datetime import datetime
from pathlib import Path

LOGS = Path("data/logs")
sess = json.loads((LOGS / "live_check_session.json").read_text(encoding="utf-8-sig"))
W0 = datetime.fromisoformat(sess["started_at"]).replace(tzinfo=None)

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

def brief(rec, n=260):
    s = json.dumps(rec, ensure_ascii=False)
    return s[:n]

f = LOGS / "scene_changes.jsonl"
sleep_recs, big_tick, win_last, sched_sample = [], [], [], None
last_lines = []
idx = -1
with f.open("r", encoding="utf-8", errors="replace") as fh:
    for line in fh:
        idx += 1
        line = line.strip()
        if not line:
            continue
        try:
            rec = json.loads(line)
        except ValueError:
            continue
        t = _ts(rec)
        if t is not None and t >= W0:
            cause = str(rec.get("cause") or rec.get("type") or "")
            tick = rec.get("tick")
            if "sleep" in cause:
                sleep_recs.append((t, brief(rec, 400)))
            if isinstance(tick, (int, float)) and tick >= 100:
                big_tick.append((t, tick, cause))
            if cause == "life_engine_schedule" and sched_sample is None:
                sched_sample = (t, brief(rec, 500))
            win_last.append((t, idx, brief(rec, 260)))
        last_lines.append((t, idx, brief(rec, 200)))
        if len(last_lines) > 5:
            last_lines.pop(0)

print(f"=== sleep-sobytiya v okne ({len(sleep_recs)}) ===")
for t, s in sleep_recs[:12]:
    print(f"  {t.strftime('%H:%M:%S')} {s}")

print(f"\n=== zapisi s tick>=100 v okne: {len(big_tick)} ===")
if big_tick:
    print(f"  pervaya: {big_tick[0][0].strftime('%H:%M:%S')} tick={big_tick[0][1]} {big_tick[0][2]}")
    print(f"  poslednyaya: {big_tick[-1][0].strftime('%H:%M:%S')} tick={big_tick[-1][1]} {big_tick[-1][2]}")

print("\n=== poslednie 5 zapisi v okne ===")
for t, i, s in win_last[-5:]:
    print(f"  #{i} {t.strftime('%H:%M:%S')} {s}")

print("\n=== obrazec life_engine_schedule ===")
if sched_sample:
    print(f"  {sched_sample[0].strftime('%H:%M:%S')} {sched_sample[1]}")

print("\n=== poslednie 5 strok fayla (bez okna) ===")
for t, i, s in last_lines:
    print(f"  #{i} ts={t.strftime('%Y-%m-%d %H:%M:%S') if t else '?'} {s}")

print("\nDUMP47-OK")
