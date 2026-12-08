# -*- coding: utf-8 -*-
"""DUMP66: kontrakty boundary v spatial_service + polnye exit_west zapisi (read-only)."""
import json
import re
from datetime import datetime
from pathlib import Path


def dump_func(path, name, maxlines=140):
    src = Path(path).read_text(encoding="utf-8", errors="replace").splitlines()
    start = None
    indent = ""
    for i, line in enumerate(src):
        m = re.match(r"^(\s*)def\s+" + re.escape(name) + r"\b", line)
        if m:
            start = i
            indent = m.group(1)
            break
    if start is None:
        print(f"!!! {name}: NE NAYDENO v {path}")
        return
    print(f"--- {path}:{start + 1}")
    j = start
    while j < len(src) and j - start < maxlines:
        line = src[j]
        if j > start and line.strip():
            m2 = re.match(r"^(\s*)(def\s+\w+|class\s+\w+|@\w+)", line)
            if m2 and len(m2.group(1)) <= len(indent):
                break
        print(f"{j + 1}: {line}")
        j += 1
    print()


print("===== A. spatial_service.py: boundary-kontrakty =====")
dump_func("app/services/spatial/spatial_service.py", "is_boundary_node")
dump_func("app/services/spatial/spatial_service.py", "get_boundary_info")
dump_func("app/services/spatial/spatial_service.py", "get_boundary_to_neighbor")

print("===== B. spatial_service.py: init / hranenie boundary =====")
dump_func("app/services/spatial/spatial_service.py", "__init__", 80)

print("===== C. spatial_factory.py: build_for_campaign =====")
dump_func("app/services/spatial/spatial_factory.py", "build_for_campaign", 120)

print("===== D. graph_compiler.py: _create_boundary_nodes (polnostyu) =====")
dump_func("app/services/spatial/graph_compiler.py", "_create_boundary_nodes", 110)

print("===== E. scene_changes: polnye exit_west zapisi (target_location_id!) =====")
LOGS = Path("data/logs")
sess = json.loads((LOGS / "defg_check_session.json").read_text(encoding="utf-8-sig"))
W0 = datetime.fromisoformat(sess["started_at"]).replace(tzinfo=None)


def _ts(rec):
    v = rec.get("ts")
    try:
        return datetime.fromisoformat(str(v)[:19])
    except (ValueError, TypeError):
        return None


with (LOGS / "scene_changes.jsonl").open("r", encoding="utf-8", errors="replace") as fh:
    for line in fh:
        try:
            rec = json.loads(line)
        except ValueError:
            continue
        t = _ts(rec)
        if t is None or t < W0:
            continue
        if "exit_west" in str(rec.get("value", "")):
            print(f"{t.strftime('%H:%M:%S')} target_location_id={rec.get('target_location_id')!r}")
            print(f"   full={json.dumps(rec, ensure_ascii=False)}")

print("\nDUMP66-REPORT-OK")
