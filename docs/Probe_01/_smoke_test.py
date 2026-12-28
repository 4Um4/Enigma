# path: PROBE-01/_smoke_test.py
# Дымовой тест поставки PROBE-01. Запуск:
#   python _smoke_test.py <корень_репозитория_enigma>
# Что делает:
#   1) py_compile трёх модулей поставки;
#   2) юниты реестра предикатов (без репозитория);
#   3) копирует модули в репозиторий (точные пути установки) и гонит
#      рендерер на синтетическом snapshots.jsonl ПРОТИВ РЕАЛЬНЫХ
#      game_screen/scene_renderer (SDL dummy): кадры + лист + отчёт;
#   4) проверяет детерминизм: повторный рендер бит-в-бит.
import hashlib
import json
import py_compile
import shutil
import subprocess
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent
PROBES = BASE / "backend" / "tests" / "sandbox" / "probes"
FRONT = BASE / "frontend"
REPO = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else None

print("== 1. py_compile ==")
for f in [PROBES / "frame_probe.py", PROBES / "probe_predicates.py", FRONT / "probe_frame_renderer.py"]:
    py_compile.compile(str(f), doraise=True)
    print("  OK", f.name)

print("== 2. предикаты ==")
sys.path.insert(0, str(PROBES))
import probe_predicates as pp

scene = {
    "npc_positions": {
        "player": {"local_position": {"x": 5, "y": 5}},
        "thief_shadow": {"local_position": {"x": 2, "y": 8}, "display_name": "Тень", "activity": "сидит"},
        "maid_lusya": {"local_position": {"x": 3, "y": 9}, "display_name": "Люся", "activity": "walking", "in_transition": True},
    }
}
assert pp.evaluate("predicate:npc_sitting", scene) == ["thief_shadow"]
assert pp.evaluate("predicate:activity_is#value=walking", scene) == ["maid_lusya"]
assert pp.evaluate("predicate:npc_moving", scene) == ["maid_lusya"]
assert pp.evaluate("predicate:npc_present", scene) == ["thief_shadow", "maid_lusya"]
assert pp.game_time_hhmm(3600 * 18 + 42 * 60) == "18:42"
assert pp.day_part(3600 * 19) == "вечер"
assert pp.npc_hp({"hp": 84}) == "84" and pp.npc_hp({}) == ""
print("  OK реестр: sitting/activity_is/moving/present/время/HP")

if REPO is None:
    print("\n(путь к репозиторию не передан — шаг 3 пропущен)")
    print("ДЫМОВОЙ ТЕСТ ПРОЙДЕН (частично)")
    raise SystemExit(0)

print("== 3. установка в репозиторий и рендер против реальных модулей ==")
shutil.copy2(PROBES / "probe_predicates.py", REPO / "backend/tests/sandbox/probes/probe_predicates.py")
shutil.copy2(FRONT / "probe_frame_renderer.py", REPO / "frontend/probe_frame_renderer.py")
print("  установлено: backend/tests/sandbox/probes/, frontend/")

work = BASE / "_smoke_out"
shutil.rmtree(work, ignore_errors=True)
work.mkdir(parents=True)

def make_record(tick, gt, reason, npc):
    ss = {
        "location_id": "tavern_silver_wolf",
        "tick": tick, "game_time_seconds": gt,
        "npc_positions": {
            "player": {"local_position": {"x": 5.0, "y": 5.0}},
            "thief_shadow": {"local_position": {"x": 2.0 + (tick % 5) * 0.2, "y": 8.0},
                "display_name": "Тень", "activity": "сидит", "velocity": [0.0, 0.0], "body_heading": 1.5708},
            "maid_lusya": {"local_position": {"x": 8.0, "y": 4.0},
                "display_name": "Люся", "activity": "idle", "velocity": [0.0, 0.0], "body_heading": 0.0},
        },
        "spatial_walls": [
            {"x1": 0, "y1": 0, "x2": 12, "y2": 0}, {"x1": 12, "y1": 0, "x2": 12, "y2": 10},
            {"x1": 12, "y1": 10, "x2": 0, "y2": 10}, {"x1": 0, "y1": 10, "x2": 0, "y2": 0},
        ],
        # Мебель (ревью Мастера 2026-12-28: «мебели вообще нет»): obj_2 — id из
        # реальной кампании Open_road/locations/tavern.json → подтянется спрайт
        # из _custom_sprites; obj_probe_crate — без спрайта → прямоугольник (BUG-S81).
        "spatial_obstacles": [
            {"id": "obj_2", "type": "table", "x": 6.0, "y": 6.0, "w": 1.5, "h": 1.5},
            {"id": "obj_probe_crate", "type": "crate", "x": 9.5, "y": 7.5, "w": 1.0, "h": 1.0},
        ],
        "visual_dto": {"npcs": []},
        "perceived_narratives": [], "player_perception": {"embodied_traces": [], "peripheral_cues": []},
        "active_traversals": [],
    }
    return {"tick": tick, "game_time": gt, "game_time_hhmm": pp.game_time_hhmm(gt),
            "reason": reason, "npc": npc, "npc_display": "Тень", "activity": "сидит",
            "group": f"{npc}|сидит|{pp.day_part(gt)}", "scene_state": ss}

records = [make_record(1125, 11250, "strip", "thief_shadow"),
           make_record(1128, 11280, "event", "thief_shadow"),
           make_record(1134, 11340, "frontier", "thief_shadow"),
           make_record(3600, 36000, "sample", "")]
(work / "snapshots.jsonl").write_text(
    "\n".join(json.dumps(r, ensure_ascii=False) for r in records), encoding="utf-8")

cmd = [sys.executable, str(REPO / "frontend/probe_frame_renderer.py"),
       "--in", str(work / "snapshots.jsonl"), "--out-dir", str(work),
       "--width", "800", "--height", "600", "--sheet-cols", "2"]
proc = subprocess.run(cmd, capture_output=True, text=True)
print(proc.stdout.strip()[-200:])
if proc.returncode != 0:
    print(proc.stderr[-2000:])
    raise SystemExit("рендерер упал")

pngs = sorted((work / "frames").glob("*.png"))
sheets = sorted(work.glob("sheet_*.png"))
report = json.loads((work / "render_report.json").read_text(encoding="utf-8"))
assert len(pngs) == 4, f"ожидалось 4 кадра, есть {len(pngs)}"
assert sheets, "нет контактных листов"

print("== 3b. регрессия «НПС — стрелки» (спрайты грузятся) ==")
# Ревью Мастера 2026-12-28: в headless без display.set_mode convert_alpha()
# падает, SpriteRegistry молча глотает pygame.error — все спрайты None,
# НПС рисуются треугольниками. Рендерер чинится set_mode((1,1)); здесь —
# страж, чтобы регрессия не вернулась. Дисплей ДО загрузки спрайтов!
import pygame  # noqa: E402

pygame.init()
pygame.display.set_mode((1, 1))
sys.path.insert(0, str(REPO / "frontend"))
sys.path.insert(0, str(REPO / "frontend" / "map_editor"))
from map_editor.sprite_registry import get_entity_sprite  # noqa: E402

for sid in ("thief_shadow", "maid_lusya", "person"):
    spr = get_entity_sprite(sid)
    assert spr is not None, f"спрайт {sid} не загрузился — НПС упадут в стрелки"
print("  OK спрайты: thief_shadow / maid_lusya / person")

os_env = dict()
os_env["SDL_VIDEODRIVER"] = "dummy"
import os
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
import pygame
pygame.init()
pygame.display.set_mode((1, 1))  # без этого convert_alpha() в этом процессе тоже падает
for png in pngs:
    surf = pygame.image.load(str(png))
    w, h = surf.get_size()
    assert (w, h) == (800, 600), (png.name, w, h)
    buf = pygame.image.tobytes(surf, "RGB")
    non_bg = sum(1 for i in range(0, len(buf), 499) if buf[i] > 26 or buf[i + 1] > 26 or buf[i + 2] > 26)
    n = len(range(0, len(buf), 499))
    assert non_bg / n > 0.05, f"{png.name} выглядит пустым"

# Пиксельная масса НПС (регрессия «НПС — стрелки»): в коробке 90×90 вокруг
# Тени (кадр тика 3600: игрок (5,5) — камера (−200,−100), Тень (2,8) → экран
# (280,420)) спрайт 76×76 даёт ~1700 непрозрачных пикселей, треугольник ~200.
# Порог 900 — с запасом над стрелкой+именем+бейджем.
probe = pygame.image.load(str(work / "frames" / "f003600_sample_scene.png"))
floor = probe.get_at((240, 140))[:3]  # пол вдали от всех объектов
cnt = 0
for yy in range(375, 466):
    for xx in range(235, 326):
        c = probe.get_at((xx, yy))[:3]
        if abs(c[0] - floor[0]) + abs(c[1] - floor[1]) + abs(c[2] - floor[2]) > 30:
            cnt += 1
assert cnt > 900, f"Тень подозрительно худой: {cnt} px (спрайт?) — похоже на стрелку"
print(f"  OK пиксельная масса Тени: {cnt} px (спрайт, не стрелка)")

print("== 4. детерминизм ==")
before = {f["file"]: f["file_sha256"] for f in report["frames"]}
proc2 = subprocess.run(cmd, capture_output=True, text=True)
assert proc2.returncode == 0, proc2.stderr
after = {f["file"]: f["file_sha256"] for f in
         json.loads((work / "render_report.json").read_text(encoding="utf-8"))["frames"]}
same = all(before[k] == after[k] for k in before)
print("  повтор бит-в-бит:", "OK" if same else "FAIL")
assert same

print(f"\nДЫМОВОЙ ТЕСТ ПРОЙДЕН: кадров={len(pngs)} листов={len(sheets)} детерминизм=OK")
