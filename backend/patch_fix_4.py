# -*- coding: utf-8 -*-
"""FIX-4 (TZ kausalnaya tsep): movement_speed 2.0 -> 1.2 v body-capabilities."""
import ast
import os
from pathlib import Path

p = Path("app/models/contracts.py")
src = p.read_text(encoding="utf-8-sig")

OLD = "    movement_speed: float = 2.0\n"
NEW = (
    "    # FIX-4 (TZ kausalnaya tsep): 2.0 -> 1.2\n"
    "    movement_speed: float = 1.2\n"
)
assert src.count(OLD) == 1, "OLD not unique: %d" % src.count(OLD)
src2 = src.replace(OLD, NEW)
ast.parse(src2)
tmp = p.with_name("contracts.py.fix4_tmp")
tmp.write_text(src2, encoding="utf-8")
os.replace(tmp, p)
print("FIX-4 PATCH APPLIED")
