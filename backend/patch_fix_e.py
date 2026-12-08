# -*- coding: utf-8 -*-
"""FIX-E (dizayn Mastera): spyashchiy NPC ostaetsya vidimym — skrytie pri onset otmeneno."""
import ast
import os
from pathlib import Path

p = Path("app/services/npc/sleep_lifecycle_service.py")
src = p.read_text(encoding="utf-8-sig")

OLD = (
    "                    ),\n"
    "                    # Спящий ложится на кровать: модель скрывается, подпись над\n"
    "                    # кроватью строит WorldSnapshotBuilder из этого же факта.\n"
    '                    self._visibility_change(npc.get("id", "unknown"), tick, False, "sleep_onset_projection"),\n'
    "                ]\n"
)
NEW = (
    "                    ),\n"
    "                    # FIX-E (вердикт Мастера): спящий остаётся видимым и\n"
    "                    # интерактивным — имя над кроватью/палаткой даёт сама\n"
    "                    # модель на BED-узле (модель сливается с постелью — это\n"
    "                    # норма). Скрытие при onset отменено; wake-ветки\n"
    "                    # visible=True остаются (идемпотентный True легален,\n"
    "                    # VISIBILITY CONTRACT V-2).\n"
    "                ]\n"
)
assert src.count(OLD) == 1, "OLD not unique: %d" % src.count(OLD)
src2 = src.replace(OLD, NEW)
ast.parse(src2)
tmp = p.with_name("sleep_lifecycle_service.py.fixe_tmp")
tmp.write_text(src2, encoding="utf-8")
os.replace(tmp, p)
print("FIX-E PATCH APPLIED")
