# path: frontend/probe_frame_renderer.py
# Назначение: PROBE-01, рендерер кадра — headless-превращение снапшотов
#   (snapshots.jsonl от backend/tests/sandbox/probes/frame_probe.py) в PNG-кадры
#   и контактные листы, без окна игры (ТЗ PROBE-01 §4.2, §8).
#   SDL_VIDEODRIVER=dummy — прецедент frontend/map_editor/tests (headless pygame).
# Зависимости: pygame; модули frontend: game_screen._build_perceived_scene,
#   game_screen._player_xy, game_types, scene_renderer, constants.
#   backend НЕ импортируется (гейт lint_frontend_isolation).
# Основные сущности: render_frame(), build_sheets(), main().
#
# Детерминизм (ТЗ §11): кадр = f(снапшот). SceneRenderer пересоздаётся на
# каждый кадр (без lerp-памяти между кадрами) — один и тот же снапшот даёт
# побитово одинаковый PNG. dt фиксирован.
#
# Запуск (из корня репозитория; обычно вызывает frame_probe.py сам):
#   python frontend/probe_frame_renderer.py --in <probe_dir>/snapshots.jsonl \
#     --out-dir <probe_dir>/frames [--width 1280 --height 720] \
#     [--sheet-cols 12] [--crop 0] [--crop-npc <npc_id>]

from __future__ import annotations

import argparse
import hashlib
import json

# Headless-режим ставится ДО импорта pygame (прецедент map_editor/tests).
import os
import sys
from pathlib import Path
from typing import Any

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

_FRONTEND_DIR = Path(__file__).resolve().parent
if str(_FRONTEND_DIR) not in sys.path:
    sys.path.insert(0, str(_FRONTEND_DIR))
# Прецедент game_launcher.py:40-43: без map_editor в пути scene_renderer ->
# map_editor.sprite_registry не находит пакет assets.
_MAP_EDITOR_DIR = _FRONTEND_DIR / "map_editor"
if str(_MAP_EDITOR_DIR) not in sys.path:
    sys.path.insert(0, str(_MAP_EDITOR_DIR))

import pygame  # noqa: E402
from constants import FONT_NAME_MAIN  # noqa: E402

# Переиспользование, не копия (контракт ТЗ §3): сборка PerceivedScene и позиция
# игрока — те же функции, что рисуют живую сцену.
from game_screen import _build_perceived_scene, _player_xy  # noqa: E402
from game_types import PerceptionConfig  # noqa: E402
from scene_renderer import SceneRenderer  # noqa: E402

# 1 игровой тик = 10 игровых секунд (ADR-O-449; см. ТЗ PROBE-01 §5.3).
DEFAULT_SIZE = (1280, 720)
SHEET_CELL = (320, 204)  # 180 картинка + подпись
SHEET_COLS = 12


def _npc_hp(entry: dict[str, Any]) -> int | None:
    """PROBE-R: HP из правильного источника — поле `body_state_hp`, которое
    frame_probe кладёт из `body_state["current_hp"]` (SSOT,
    ADR-HP-UNIFICATION). Прочие ключи — legacy для синтетики. Нет данных —
    None: неизвестность не рисуется и не маскируется нормальным значением."""
    for key in ("body_state_hp", "hp", "health", "current_hp"):
        value = entry.get(key)
        if isinstance(value, (int, float)):
            return int(value)
    return None


def _detect_npc_fallbacks(scene_state: dict[str, Any]) -> list[dict[str, str]]:
    """PROBE-R (ТЗ §17.2 п.6): fallback-объекты кадра обязаны быть явно
    обозначены в отчёте. NPC рисуется треугольником тогда и только тогда,
    когда и его спрайт, и общий 'person' не нашлись (та же формула, что в
    scene_renderer._draw_npcs — переиспользование, не копия)."""
    from map_editor.sprite_registry import get_entity_sprite

    found: list[dict[str, str]] = []
    positions = scene_state.get("npc_positions") or {}
    for npc_id, entry in positions.items():
        if npc_id == "player" or not isinstance(entry, dict):
            continue
        if get_entity_sprite(npc_id) is None and get_entity_sprite("person") is None:
            found.append({"kind": "npc", "id": npc_id, "fallback": "triangle", "cause": "sprite_not_found"})
    return found


def _scene_size_meters(scene_state: dict[str, Any]) -> tuple[float, float]:
    """Размер сцены из bbox стен (метры); fallback 30×20 (ТЗ §8.4)."""
    xs: list[float] = []
    ys: list[float] = []
    for wall in scene_state.get("spatial_walls") or []:
        if isinstance(wall, dict):
            xs += [float(wall.get("x1", 0)), float(wall.get("x2", 0))]
            ys += [float(wall.get("y1", 0)), float(wall.get("y2", 0))]
    if not xs or not ys:
        return 30.0, 20.0
    w = max(xs) - min(xs)
    h = max(ys) - min(ys)
    return (w if w > 1 else 30.0, h if h > 1 else 20.0)


def _crop_center(
    surface: pygame.Surface,
    crop_px: int,
    crop_npc: str,
    scene_state: dict[str, Any],
) -> pygame.Surface:
    """Крупный план: crop_px вокруг центра (камера центрирована на игроке);
    с --crop-npc центр сдвигается на (npc − player) в пикселях (метры × SCALE
    даёт приблизительное смещение — v1, агенты уточнят по камере рендерера)."""
    from constants import SCALE_PIXELS_PER_METER

    w, h = surface.get_size()
    if crop_px <= 0:
        return surface
    crop_px = min(crop_px, w, h)
    cx, cy = w // 2, h // 2
    if crop_npc:
        positions = scene_state.get("npc_positions") or {}
        npc_lp = (positions.get(crop_npc) or {}).get("local_position") or {}
        px, py = _player_xy(scene_state)
        dx = float(npc_lp.get("x", px)) - px
        dy = float(npc_lp.get("y", py)) - py
        cx = int(min(max(cx + dx * SCALE_PIXELS_PER_METER, crop_px // 2), w - crop_px // 2))
        cy = int(min(max(cy + dy * SCALE_PIXELS_PER_METER, crop_px // 2), h - crop_px // 2))
    rect = pygame.Rect(0, 0, crop_px, crop_px)
    rect.center = (cx, cy)
    cropped = surface.subsurface(rect).copy()
    return pygame.transform.smoothscale(cropped, (w, h))


def _draw_activity_overlay(surface: pygame.Surface, record: dict[str, Any]) -> None:
    """Диагностический оверлей (--overlay activity, ТЗ §8.4/§17.4): активность
    и ОЗ бейджами. По умолчанию ВЫКЛЮЧЕН — кадр = чистая игра (симметрия,
    ревью Мастера 2026-12-28 #2: тест не добавляет своего визуального слоя,
    игровые бейджи — задача игрового рендера П3). Оверлей помечается в
    манифесте — диагностический кадр машинно отличим от чистого."""
    from constants import SCALE_PIXELS_PER_METER as SCALE

    scene_state = record.get("scene_state") or {}
    positions = scene_state.get("npc_positions") or {}
    if not positions:
        return
    px, py = _player_xy(scene_state)
    w, h = surface.get_size()
    cam_x = px * SCALE - w // 2
    cam_y = py * SCALE - h // 2
    font = pygame.font.SysFont(FONT_NAME_MAIN, 14)
    for npc_id, data in positions.items():
        if npc_id == "player":
            continue
        data = data or {}
        lp = data.get("local_position") or {}
        if not lp:
            continue
        sx = int(float(lp.get("x", 0)) * SCALE - cam_x)
        sy = int(float(lp.get("y", 0)) * SCALE - cam_y)
        # Токен — как в игре (симметрия); ОЗ под ногами (вердикт Мастера).
        lines = []
        activity = str(data.get("activity") or "").strip()
        if activity:
            lines.append((f"act:{activity}", (240, 200, 90), sy - 36))
        hp = _npc_hp(data)
        if hp is not None:
            # ОЗ под ногами: спрайт ~76px, низ ≈ sy + 38; бейдж ниже низа.
            lines.append((f"ОЗ {hp}", (210, 100, 100), sy + 44))
        if not lines:
            continue
        for text, color, y in lines:
            label = font.render(text, True, color)
            box = pygame.Surface((label.get_width() + 6, label.get_height() + 2), pygame.SRCALPHA)
            box.fill((10, 10, 12, 170))
            surface.blit(box, (sx - label.get_width() // 2 - 3, y - 1))
            surface.blit(label, (sx - label.get_width() // 2, y))


def render_frame(
    record: dict[str, Any], size: tuple[int, int], overlay: str = "none"
) -> tuple[pygame.Surface, list[dict[str, str]]]:
    """Один кадр = чистая функция снапшота (ТЗ §11.1).

    Симметрия (ревью Мастера 2026-12-28 #2): по умолчанию кадр = чистая
    игра, без тестовых слоёв. Диагностические слои — только по явному
    --overlay (помечаются в манифесте).

    PROBE-R: вместе с кадром возвращает препятствия, отрисованные
    fallback-прямоугольником (у SceneRenderer спрайта не нашлось) —
    зарегистрированная заглушка вместо нормального вида."""
    scene_state = record["scene_state"]
    perceived = _build_perceived_scene(scene_state, PerceptionConfig())
    walls = list(scene_state.get("spatial_walls") or [])
    obstacles = list(scene_state.get("spatial_obstacles") or [])
    scene_w, scene_h = _scene_size_meters(scene_state)

    surface = pygame.Surface(size)
    renderer = SceneRenderer(surface)  # свежий на кадр: без lerp-памяти
    obstacle_fallbacks: list[dict[str, str]] = []
    for obj in obstacles:
        if isinstance(obj, dict) and not renderer._custom_sprites.get(obj.get("id")):
            # BUG-S81 путь: непрозрачный прямоугольник вместо спрайта.
            # Проходимые (двери) рисуются пунктиром — тоже fallback, но мягкий.
            passable = bool(obj.get("passability", {}).get("walk", False)) or str(obj.get("type", "")) in renderer._PASSABLE_TYPES
            obstacle_fallbacks.append(
                {
                    "kind": "obstacle",
                    "id": str(obj.get("id")),
                    "fallback": "dashed_rect" if passable else "rect",
                    "cause": "sprite_not_found",
                }
            )
    renderer.render(
        scene=perceived,
        scene_w=scene_w,
        scene_h=scene_h,
        walls=walls,
        obstacles=obstacles,
        player_xy=_player_xy(scene_state),
        dt=0.016,  # фиксированный dt — детерминизм
        ambient_state=scene_state.get("ambient_phenomenology"),
        bed_occupancy=scene_state.get("bed_occupancy"),
    )
    if overlay == "activity":
        _draw_activity_overlay(surface, record)  # диагностический слой (ТЗ §8.4)
    return surface, obstacle_fallbacks


def _frame_label(record: dict[str, Any]) -> str:
    npc = str(record.get("npc") or "")
    display = str(record.get("npc_display") or npc or "")
    # Токен — как в игре (симметрия, ревью Мастера 2026-12-28 #2).
    activity = str(record.get("activity") or "")
    return (
        f"t{int(record.get('tick', 0))} {record.get('game_time_hhmm', '--:--')}"
        f" {display[:14]} {activity[:16]}"
    ).strip()


def build_sheets(
    out_dir: Path,
    frames: list[dict[str, Any]],
    cols: int,
    font: pygame.font.Font,
) -> tuple[list[str], list[dict[str, str]]]:
    """Контактные листы (ТЗ §8.3): сетка миниатюр с подписями, ≤ 96 на лист.

    PROBE-R: битый кадр не роняет лист — красная ячейка + зарегистрированная
    ошибка в отчёте (наблюдатель не превращает неизвестное в нормальное)."""
    sheets: list[str] = []
    sheet_errors: list[dict[str, str]] = []
    per_sheet = cols * 4  # 4 ряда миниатюр на лист (48 при 12 колонках)
    for base in range(0, len(frames), per_sheet):
        chunk = frames[base : base + per_sheet]
        rows = (len(chunk) + cols - 1) // cols
        sheet = pygame.Surface((cols * SHEET_CELL[0], rows * SHEET_CELL[1]))
        sheet.fill((24, 24, 28))
        for i, frame_info in enumerate(chunk):
            col, row = i % cols, i // cols
            cell = pygame.Rect(
                col * SHEET_CELL[0], row * SHEET_CELL[1], SHEET_CELL[0], SHEET_CELL[1]
            )
            try:
                # PROBE-R фикс (дефект v1, вскрыт стражем test_probe_r_reporting):
                # 'file' в отчёте — путь относительно out_dir, а pygame.image.load
                # с относительным путём резолвит его от cwd процесса. Рендерер
                # запускается из корня репо (cwd=корень) — относительная загрузка
                # молча давала красные ячейки на ВСЕХ листах при cwd ≠ out_dir.
                # Загрузка привязана к out_dir явно.
                image = pygame.image.load(str(out_dir / frame_info["file"]))
                image = pygame.transform.smoothscale(image, (SHEET_CELL[0], SHEET_CELL[1] - 24))
                sheet.blit(image, cell.topleft)
            except Exception as exc:  # noqa: BLE001 — лист переживает битый кадр, ошибка регистрируется
                pygame.draw.rect(sheet, (60, 20, 20), cell)
                sheet_errors.append(
                    {"frame": str(frame_info.get("file", "?")), "error": f"{type(exc).__name__}: {exc}"}
                )
            label = font.render(_frame_label(frame_info), True, (220, 220, 220))
            sheet.blit(label, (cell.x + 4, cell.y + SHEET_CELL[1] - 22))
        name = f"sheet_{len(sheets) + 1:02d}.png"
        pygame.image.save(sheet, str(out_dir / name))
        sheets.append(name)
    return sheets, sheet_errors


def main() -> None:
    parser = argparse.ArgumentParser(
        description="PROBE-01: headless-рендер кадров из snapshots.jsonl"
    )
    parser.add_argument("--in", dest="in_file", required=True, help="snapshots.jsonl пробы")
    parser.add_argument("--out-dir", required=True, help="каталог для frames/ и листов")
    parser.add_argument("--width", type=int, default=DEFAULT_SIZE[0])
    parser.add_argument("--height", type=int, default=DEFAULT_SIZE[1])
    parser.add_argument("--sheet-cols", type=int, default=SHEET_COLS)
    parser.add_argument("--crop", type=int, default=0, help="крупный план: px (0 = выкл)")
    parser.add_argument("--crop-npc", default="", help="центрировать кроп на НПС")
    parser.add_argument("--overlay", default="none", help="диагностический слой: none | activity (кадр помечается в отчёте)")
    args = parser.parse_args()

    in_path = Path(args.in_file)
    if not in_path.exists():
        raise SystemExit(f"frame_renderer: нет входного файла {in_path}")

    pygame.init()  # шрифты; видео — dummy (без окна)
    # FIX (ревью Мастера 2026-12-28, «НПС — стрелки»): без видеорежима
    # convert_alpha() бросает pygame.error, SpriteRegistry._load_sheet
    # молча глотает его — и ВСЕ спрайты становятся None. Итог: НПС рисуются
    # fallback-треугольниками (NEW-ORIENT-002), мебель — прямоугольниками
    # (BUG-S81). Дисплей 1×1 под dummy-драйвером окна не открывает, но даёт
    # convert_alpha() рабочую поверхность. Регрессия — в _smoke_test.py.
    pygame.display.set_mode((1, 1))

    records: list[dict[str, Any]] = []
    with in_path.open(encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if line:
                records.append(json.loads(line))
    if not records:
        raise SystemExit("frame_renderer: snapshots.jsonl пуст — рендерить нечего")

    out_dir = Path(args.out_dir)
    frames_dir = out_dir / "frames"
    frames_dir.mkdir(parents=True, exist_ok=True)

    caption_font = pygame.font.SysFont(FONT_NAME_MAIN, 14)
    size = (args.width, args.height)

    # PROBE-R (ТЗ §17.2): ошибка одного снапшота не уничтожает весь пакет.
    # Каждый кадр изолирован; все отказы регистрируются в failed_frames,
    # fallback-объекты — в fallbacks; exit: 0 = чисто, 2 = отрендерено с
    # ошибками (отчёт полный), 1 = полный провал (нет отчёта).
    report_frames: list[dict[str, Any]] = []
    failed_frames: list[dict[str, Any]] = []
    fallback_register: list[dict[str, Any]] = []
    for index, record in enumerate(records):
        tick = record.get("tick")
        try:
            surface, obstacle_fallbacks = render_frame(record, size, overlay=args.overlay)
            if args.crop or args.crop_npc:
                surface = _crop_center(surface, args.crop, args.crop_npc, record["scene_state"])
            name = (
                f"f{int(record.get('tick', 0)):06d}_"
                f"{str(record.get('reason', 'sample'))[:8]}_"
                f"{str(record.get('npc') or 'scene')[:24]}.png"
            )
            path = frames_dir / name
            pygame.image.save(surface, str(path))
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            frame_fallbacks = _detect_npc_fallbacks(record.get("scene_state") or {}) + obstacle_fallbacks
            report_frames.append(
                {
                    "file": str(path.relative_to(out_dir)),
                    "file_sha256": digest,
                    "tick": int(record.get("tick", 0)),
                    "game_time_hhmm": record.get("game_time_hhmm"),
                    "reason": record.get("reason"),
                    "npc": record.get("npc"),
                    "group": record.get("group"),
                    "fallbacks": frame_fallbacks,
                }
            )
            for entry in frame_fallbacks:
                fallback_register.append({"tick": tick, **entry})
        except Exception as exc:  # noqa: BLE001 — изоляция отказа кадра (PROBE-R п.4)
            failed_frames.append(
                {
                    "index": index,
                    "tick": int(tick) if isinstance(tick, (int, float)) else tick,
                    "reason": record.get("reason"),
                    "npc": record.get("npc"),
                    "error": f"{type(exc).__name__}: {exc}",
                }
            )

    sheets, sheet_errors = build_sheets(out_dir, report_frames, max(1, args.sheet_cols), caption_font)

    report = {
        "rendered": len(report_frames),
        "sheets": sheets,
        "frames": report_frames,
        "failed_frames": failed_frames,
        "sheet_errors": sheet_errors,
        "fallbacks": fallback_register,
        "overlays": [args.overlay] if args.overlay != "none" else [],
        "hp_source": "body_state.current_hp (поле body_state_hp от frame_probe; ADR-HP-UNIFICATION)",
    }
    (out_dir / "render_report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    has_errors = bool(failed_frames or sheet_errors or fallback_register)
    print(
        f"[frame_renderer] ИТОГО: кадров={len(report_frames)} листов={len(sheets)}"
        f" failed_frames={len(failed_frames)} sheet_errors={len(sheet_errors)}"
        f" fallbacks={len(fallback_register)} -> {out_dir}"
    )
    if has_errors:
        raise SystemExit(2)  # громкий сигнал при полном отчёте (PROBE-R п.5–6:
        # fallback-заглушка — зарегистрированная ошибка, не норма)


if __name__ == "__main__":
    main()
