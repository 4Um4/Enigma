# path: backend/tests/micro/test_probe_r_reporting.py
# Назначение: страж PROBE-01-R «надёжность наблюдателя» (вердикт Мастера
#   2026-12-28; ТЗ PROBE-01 §17.2). Наблюдатель не имеет права превращать
#   неизвестное в нормальное: (1) ошибка одного снапшота не уничтожает пакет
#   и регистрируется в failed_frames; (2) exit 2 при наличии ошибок;
#   (3) fallback-объекты явно обозначаются в отчёте; (4) HP читается из
#   правильного источника (body_state_hp — проекция body_state.current_hp).
# Зависимости: pytest, subprocess (рендерер — отдельный процесс, изоляция
#   слоёв backend↔frontend); frontend/probe_frame_renderer.py через SDL dummy.
# Основные сущности: test_failed_frame_isolated_and_reported,
#   test_clean_packet_exits_zero, test_npc_hp_source_priority.

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[3]
_RENDERER = _REPO_ROOT / "frontend" / "probe_frame_renderer.py"


def _scene(tick: int, with_crate: bool = False) -> dict[str, Any]:
    """Синтетическая сцена таверны (тот же формат, что в поставке PROBE-01)."""
    obstacles: list[dict[str, Any]] = [
        {"id": "obj_2", "type": "table", "x": 6.0, "y": 6.0, "w": 1.5, "h": 1.5}
    ]
    if with_crate:
        # Ящик без спрайта: рендер обязан уйти в fallback-прямоугольник и
        # ЗАРЕГИСТРИРОВАТЬ его (BUG-S81 путь, ревью Мастера 2026-12-28).
        obstacles.append(
            {"id": "obj_probe_crate", "type": "crate", "x": 9.5, "y": 7.5, "w": 1.0, "h": 1.0}
        )
    return {
        "location_id": "tavern_silver_wolf",
        "tick": tick,
        "game_time_seconds": tick * 10,
        "npc_positions": {
            "player": {"local_position": {"x": 5.0, "y": 5.0}},
            "thief_shadow": {
                "local_position": {"x": 2.0, "y": 8.0},
                "display_name": "Тень",
                "activity": "сидит",
                "body_state_hp": 84,
            },
            "maid_lusya": {"local_position": {"x": 8.0, "y": 4.0}, "display_name": "Люся"},
        },
        "spatial_walls": [
            {"x1": 0, "y1": 0, "x2": 12, "y2": 0},
            {"x1": 12, "y1": 0, "x2": 12, "y2": 10},
            {"x1": 12, "y1": 10, "x2": 0, "y2": 10},
            {"x1": 0, "y1": 10, "x2": 0, "y2": 0},
        ],
        "spatial_obstacles": obstacles,
        "visual_dto": {"npcs": []},
        "perceived_narratives": [],
        "player_perception": {"embodied_traces": [], "peripheral_cues": []},
        "active_traversals": [],
    }


def _render(tmp_path: Path, records: list[dict[str, Any]]) -> tuple[int, dict[str, Any]]:
    """Прогон рендерера субпроцессом; (exit_code, render_report)."""
    snapshot = tmp_path / "snapshots.jsonl"
    snapshot.write_text(
        "\n".join(json.dumps(r, ensure_ascii=False) for r in records), encoding="utf-8"
    )
    out_dir = tmp_path / "out"
    proc = subprocess.run(
        [
            sys.executable,
            str(_RENDERER),
            "--in",
            str(snapshot),
            "--out-dir",
            str(out_dir),
            "--width",
            "400",
            "--height",
            "300",
        ],
        capture_output=True,
        text=True,
        cwd=str(_REPO_ROOT),
    )
    report = json.loads((out_dir / "render_report.json").read_text(encoding="utf-8"))
    return proc.returncode, report


@pytest.mark.parametrize("with_crate,expect_exit", [(False, 0), (True, 2)])
def test_fallback_registration_and_exit(
    tmp_path: Path, with_crate: bool, expect_exit: int
) -> None:
    """Чистый пакет → exit 0; пакет с fallback-объектом → exit 2 + запись."""
    code, report = _render(tmp_path, [{"tick": 10, "scene_state": _scene(10, with_crate)}])
    assert code == expect_exit, f"exit={code}, отчёт={report}"
    assert report["rendered"] == 1
    assert report["failed_frames"] == []
    if with_crate:
        crate = [e for e in report["fallbacks"] if e.get("id") == "obj_probe_crate"]
        assert crate, "fallback ящика не зарегистрирован"
        assert crate[0]["fallback"] == "rect"
        assert crate[0]["cause"] == "sprite_not_found"
    else:
        assert report["fallbacks"] == []


def test_failed_frame_isolated_and_reported(tmp_path: Path) -> None:
    """PROBE-R п.4: ошибка одного снапшота не уничтожает весь пакет.
    Битая запись (scene_state=None) → failed_frames=1, остальные кадры живы,
    отчёт полный, exit 2 (п.5)."""
    records = [
        {"tick": 10, "scene_state": _scene(10)},
        {"tick": 11, "scene_state": None},  # битая запись
        {"tick": 12, "scene_state": _scene(12)},
    ]
    code, report = _render(tmp_path, records)
    assert code == 2
    assert report["rendered"] == 2, f"живых кадров должно быть 2: {report}"
    assert len(report["failed_frames"]) == 1
    failed = report["failed_frames"][0]
    assert failed["index"] == 1 and failed["tick"] == 11
    assert failed["error"]
    assert len(report["sheets"]) >= 1


def test_npc_hp_source_priority() -> None:
    """PROBE-R п.1: HP читается из правильного источника — поле
    body_state_hp (проекция body_state['current_hp'], ADR-HP-UNIFICATION)
    приоритетнее legacy-ключей; отсутствие — честная пустая строка."""
    sys.path.insert(0, str(_REPO_ROOT / "backend" / "tests" / "sandbox" / "probes"))
    import probe_predicates as pp  # noqa: PLC0415 — путь поднят выше

    assert pp.npc_hp({"body_state_hp": 84, "hp": 1}) == "84"
    assert pp.npc_hp({"hp": 42}) == "42"  # legacy-синтетика
    assert pp.npc_hp({}) == ""  # нет данных — не выдумываем
    assert pp.npc_hp({"body_state_hp": None, "hp": 42}) == "42"
