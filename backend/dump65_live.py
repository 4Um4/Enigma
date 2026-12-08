# -*- coding: utf-8 -*-
"""DUMP65: zapisi s exit_west + srez po orm (read-only)."""
import json
from datetime import datetime
from pathlib import Path

LOGS = Path("data/logs")
sess = json.loads((LOGS / "defg_check_session.json").read_text(encoding="utf-8-sig"))
W0 = datetime.fromisoformat(sess["started_at"]).replace(tzinfo=None)

def _ts(rec):
    v = rec.get("ts")
    try:
        return datetime.fromisoformat(str(v)[:19])
    except (ValueError, TypeError):
        return None

n_ew = 0
orm_tl = []
with (LOGS / "scene_changes.jsonl").open("r", encoding="utf-8", errors="replace") as fh:
    for line in fh:
        try:
            rec = json.loads(line)
        except ValueError:
            continue
        t = _ts(rec)
        if t is None or t < W0:
            continue
        if "exit_west" in json.dumps(rec, ensure_ascii=False):
            n_ew += 1
            if n_ew <= 12:
                print(f"{t.strftime('%H:%M:%S')} {json.dumps(rec, ensure_ascii=False)[:230]}")
        if rec.get("target") == "blacksmith_orm" and datetime.fromisoformat("2026-12-09T00:36:50") <= t <= datetime.fromisoformat("2026-12-09T00:38:30"):
            orm_tl.append((t, json.dumps(rec, ensure_ascii=False)[:200]))

print(f"vsego exit_west-zapisey v okne: {n_ew}")
print(f"\nsrez orm 00:36:50-00:38:30 ({len(orm_tl)}):")
for t, s in orm_tl[:30]:
    print(f"  {t.strftime('%H:%M:%S')} {s}")
print("\nDUMP65-REPORT-OK")
