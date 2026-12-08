# -*- coding: utf-8 -*-
import ast
from pathlib import Path

SRC = Path("probe_timescale_sleep3c.py")
DST = Path("probe_timescale_sleep3d.py")
raw = SRC.read_text(encoding="utf-8-sig")
nl = "\r\n" if "\r\n" in raw else "\n"
text = raw.replace("\r\n", "\n").lstrip("\ufeff")


def rep(t, old, new, tag):
    n = t.count(old)
    assert n == 1, f"{tag}: found {n}"
    return t.replace(old, new)


text = rep(
    text,
    '    ("app.services.spatial.movement_engine", logging.INFO),\n',
    '    ("app.services.spatial.movement_engine", logging.DEBUG),\n',
    "A",
)
text = rep(
    text,
    '    ("app.services.game_loop.game_loop", logging.WARNING),\n):\n',
    '    ("app.services.game_loop.game_loop", logging.WARNING),\n'
    '    ("app.services.scene_state_manager", logging.DEBUG),\n'
    '    ("app.services.spatial.traversal_execution_system", logging.DEBUG),\n'
    '    ("app.services.phases.traversal", logging.DEBUG),\n'
    '    ("app.services.phases.movement_bridge", logging.DEBUG),\n'
    '    ("app.services.action.commitment_arbiter", logging.INFO),\n'
    '):\n',
    "B",
)
old_c = (
    '    if i == 55:\n'
    '        struct_dump("blacksmith_orm")\n'
    '        struct_dump("merchant_goran")\n'
)
new_c = old_c + (
    '    if 60 <= i <= 130:\n'
    '        _sct = sm.get_scene_state("Open_road", "tavern") or {}\n'
    '        _scc = sm.get_scene_state("Open_road", "city_gate") or {}\n'
    '        for _nid in ("blacksmith_orm", "merchant_goran", "guard_borko"):\n'
    '            _p = (_sct.get("npc_positions") or {}).get(_nid) or (_scc.get("npc_positions") or {}).get(_nid) or {}\n'
    '            _tv = (_sct.get("active_traversals") or {}).get(_nid) or (_scc.get("active_traversals") or {}).get(_nid) or {}\n'
    '            print(\n'
    '                f"[W{i:03d}] {_nid}: pos={_p.get(\'position\', \'\')!r} act={_p.get(\'activity\', \'\')!r} "\n'
    '                f"trav={_tv.get(\'status\', \'\')!r}/{_tv.get(\'target_node\', \'\')!r}/s{_tv.get(\'started_tick\')}/d{_tv.get(\'duration_ticks\')}",\n'
    '                flush=True,\n'
    '            )\n'
)
text = rep(text, old_c, new_c, "C")
ast.parse(text)
DST.write_text(text, encoding="utf-8", newline=nl)
print("PROBE3D-WRITTEN", DST)
