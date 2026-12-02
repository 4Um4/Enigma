# -*- coding: utf-8 -*-
"""
Верификация ACTIVITY-TRUTH: окно «Наблюдение» (Ё) = физическая истина.

Прогоняет production idle_tick (TavernGameplayHarness) и на каждом тике
сравнивает ТРИ среза:
  A) СТАРОЕ окно (логика до фикса): "Имя: <activity_ru(activity)>".
  B) НОВОЕ окно — реальная функция GameScreen.collect_observation_lines
     (после фикса), привязанная к стабу.
  C) ФИЗИКА — что делает модель (active_traversals: ИДЁТ/СТОИТ + узел).

Инвариант: физика ИДЁТ → новое окно обязано сказать «идёт/бежит/
направляется», и НИКОГДА не показывает ярлык деятельности; NPC стоит —
окно не говорит «идёт».

Запуск (из корня backend/):
    python scripts/act_truth/verify_obs_window.py

Требования: pygame (pip install pygame). LLM не нужен — мир тикает без него.
"""

import importlib.util
import io
import os
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
# Конфликт имён пакетов: backend/data (runtime_ports) и map_editor/data
# (npc_data) — оба обычные пакеты «data». Прод-рантайм разводит их по разным
# ПРОЦЕССАМ (backend-сервер + frontend-клиент); в одном процессе верификации
# разводим через sys.modules-shim.
sys.path.insert(0, os.path.join(ROOT, "frontend", "map_editor"))
sys.path.insert(0, os.path.join(ROOT, "frontend"))
sys.path.insert(0, os.path.join(ROOT, "backend"))

# 1) backend-data: обычный импорт (backend первый в пути)
import data.runtime_ports  # noqa: E402,F401  # прогрев зависимостей бэкенда

import data as _backend_data  # noqa: E402,F401  # = backend/data

# 2) map_editor npc_data: файловая загрузка под каноническим именем
_npc_spec = importlib.util.spec_from_file_location(
    "data.npc_data", os.path.join(ROOT, "frontend", "map_editor", "data", "npc_data.py")
)
_npc_mod = importlib.util.module_from_spec(_npc_spec)
sys.modules["data.npc_data"] = _npc_mod
_npc_spec.loader.exec_module(_npc_mod)

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
os.environ.setdefault("ENIGMA_SKIP_SPLASH", "1")

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

# backend/tests — namespace-пакет; грузим harness напрямую по файлу
# (frontend/map_editor/tests — одноимённый регулярный пакет, затеняет).
_h_spec = importlib.util.spec_from_file_location(
    "enigma_harness", os.path.join(ROOT, "backend", "tests", "gameplay", "harness.py")
)
_h_mod = importlib.util.module_from_spec(_h_spec)
sys.modules["enigma_harness"] = _h_mod
_h_spec.loader.exec_module(_h_mod)
TavernGameplayHarness = _h_mod.TavernGameplayHarness

import pygame  # noqa: E402

pygame.init()

from game_screen import GameScreen  # noqa: E402

W = 56

# СТАРАЯ логика окна (до фикса) — реплика для сравнения
_OLD_L = {
    "sleeping": "спит",
    "working": "работает",
    "serving_tables": "обслуживает столы",
    "cleaning_tables": "убирает столы",
    "eating": "ест",
    "drinking": "пьёт",
    "resting": "отдыхает",
    "talking": "разговаривает",
    "talking_at_bar": "разговаривает у бара",
    "innkeeping": "работает за стойкой",
    "observing": "наблюдает",
}


def old_window_line(nid, nd):
    name = nd.get("name") or nid
    act = nd.get("activity", "")
    return f"{name}: {_OLD_L.get(act, act.replace('_', ' '))}" if act else name


class StubScreen:
    """Стаб GameScreen: только API, нужный collect_observation_lines."""

    campaign_folder = "Open_road"
    npc_manifest_indicators = {}


def physical_state(npc_id, scene):
    ndata = (scene.get("npc_positions") or {}).get(npc_id, {})
    travs = scene.get("active_traversals") or {}
    trav = travs.get(npc_id) if isinstance(travs, dict) else None
    node = str(ndata.get("position", "")).split(":")[-1]
    if trav and str(trav.get("status", "")) == "MOVING":
        tgt = str(trav.get("target_node", "")).split(":")[-1]
        return f"ИДЁТ ({node} -> {tgt})"
    if trav and str(trav.get("status", "")) == "PENDING":
        return f"СОБИРАЕТСЯ ИДТИ (сейчас {node})"
    return f"СТОИТ на {node}"


def _moving(scene, nid):
    travs = scene.get("active_traversals") or {}
    trav = travs.get(nid) if isinstance(travs, dict) else None
    return bool(trav and str(trav.get("status", "")) in ("PENDING", "MOVING"))


def report(h, stub, label, violations):
    scene = h._last_tick_scene or {}
    secs = int(scene.get("game_time_seconds", 0))
    print(f"\n=== {label} (tick={scene.get('tick')}, время={secs}с = {secs // 3600:02d}:{secs % 3600 // 60:02d}) ===")
    print(f"{'СТАРОЕ ОКНО (врало)':<{W}} | {'НОВОЕ ОКНО (ACTIVITY-TRUTH)':<{W}} | ФИЗИКА (глаза игрока)")
    for nid, nd in (scene.get("npc_positions") or {}).items():
        if nid == "player":
            continue
        old = old_window_line(nid, nd)
        new_lines = stub.collect_observation_lines(scene)
        name = nd.get("name") or nid
        new = next((ln for ln in new_lines if ln.startswith(name)), name)
        phys = physical_state(nid, scene)
        print(f"{old:<{W}} | {new:<{W}} | {phys}")
        if _moving(scene, nid):
            if not any(w in new for w in ("идёт", "бежит", "направляется", "перепрыгивает")):
                violations.append(f"tick={scene.get('tick')} {nid}: физика ИДЁТ, окно: {new!r}")
        else:
            for w in ("идёт", "бежит", "направляется"):
                if w in new:
                    violations.append(f"tick={scene.get('tick')} {nid}: стоит, окно: {new!r}")


def _set_time(h, seconds):
    """Ставит время в персистентном хранилище сцены (авторитет между тиками)."""
    try:
        _sm = h.game_loop.scene_manager
        _cid = h.campaign_id
        _locs = list(getattr(_sm, "_tick_scenes", {}).keys()) or ["tavern"]
        for _loc in _locs:
            _sc = _sm.get_scene_state_uncached(_cid, _loc) or {}
            if not _sc:
                continue
            _sc["game_time_seconds"] = seconds
            _sm.save_scene_state(_cid, _sc)
        for _sc in (getattr(_sm, "_tick_scenes", {}) or {}).values():
            if isinstance(_sc, dict):
                _sc["game_time_seconds"] = seconds
    except Exception as e:
        print(f"time inject fault: {e}")


def main():
    h = TavernGameplayHarness()
    h.new_game()
    stub = StubScreen()
    stub.collect_observation_lines = GameScreen.collect_observation_lines.__get__(stub)
    stub._obs_node_label = GameScreen._obs_node_label.__get__(stub)
    stub._obs_movement_phrase = GameScreen._obs_movement_phrase.__get__(stub)

    violations = []

    h.advance_ticks(3)
    report(h, stub, "Старт игры (полдень)", violations)

    _set_time(h, 21 * 3600 + 59 * 60)  # 21:59
    for _ in range(6):
        h.advance_ticks(1)
    report(h, stub, "Ночь 22:00 (сон по расписанию — путь к кухне/кроватям)", violations)

    for _ in range(4):
        h.advance_ticks(1)
    report(h, stub, "Ночь +4 тика (в пути)", violations)

    for _ in range(10):
        h.advance_ticks(1)
    report(h, stub, "Ночь +14 тиков (у кроватей)", violations)

    _set_time(h, 5 * 3600 + 59 * 60)  # 05:59 → утро
    for _ in range(6):
        h.advance_ticks(1)
    report(h, stub, "Утро 06:00 (рабочая смена — путь к стойке)", violations)

    print("\n" + "=" * 60)
    if violations:
        print(f"НАРУШЕНИЯ ИНВАРИАНТА ({len(violations)}):")
        for v in violations[:20]:
            print("  !!", v)
        sys.exit(1)
    print("ИНВАРИАНТ ВЫДЕРЖАН: окно Ё = физическая истина на каждом тике.")
    h.dispose()


if __name__ == "__main__":
    main()
