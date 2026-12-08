# -*- coding: utf-8 -*-
"""FIX-G-DIAG: file-log dlya frontend (TICK-GATE/IDLE_TICK) — diagnostika DEF-G."""
import ast
import os
from pathlib import Path

p = Path("../game_launcher.py")
src = p.read_text(encoding="utf-8-sig")

OLD = "import pygame  # noqa: E402\n"
NEW = (
    "# FIX-G-DIAG (DEF-G): vremennyj file-log frontend — TICK-GATE/IDLE_TICK/D61\n"
    "logging.basicConfig(\n"
    "    level=logging.DEBUG,\n"
    "    filename=os.path.join(_BACKEND_DIR, \"data\", \"logs\", \"frontend_diag.log\"),\n"
    "    format=\"%(asctime)s %(levelname)s %(name)s: %(message)s\",\n"
    ")\n"
    "import pygame  # noqa: E402\n"
)
assert src.count(OLD) == 1, "OLD not unique: %d" % src.count(OLD)
src2 = src.replace(OLD, NEW)
ast.parse(src2)
tmp = p.with_name("game_launcher.py.diag_tmp")
tmp.write_text(src2, encoding="utf-8")
os.replace(tmp, p)
print("FIX-G-DIAG PATCH APPLIED")
