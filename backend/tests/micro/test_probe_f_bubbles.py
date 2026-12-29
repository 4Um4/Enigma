# path: backend/tests/micro/test_probe_f_bubbles.py
# Назначение: страж PROBE-01-F «облачка реплик» (ТЗ PROBE-01 §17.14/§17.15,
#   исполнение 2026-12-29). Облачка — данные игры из канала
#   scene_state["recent_dialogues"]; фаза видимости — каноническая, от тика
#   снимка (окно 120 game-сек = TTL шедулера); future/stale не показываются;
#   последняя реплика спикера побеждает; --no-bubbles выключает канал.
# Зависимости: pytest, subprocess (рендерер — отдельный процесс, изоляция
#   слоёв backend↔frontend, прецедент test_probe_r_reporting).
# Основные сущности: test_bubbles_from_recent_dialogues,
#   test_bubbles_window_and_future_excluded, test_last_per_speaker_wins,
#   test_no_bubbles_flag.

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[3]
_RENDERER = _REPO_ROOT / "frontend" / "probe_frame_renderer.py"


def _scene(tick: int, dialogues: list[dict[str, Any]]) -> dict[str, Any]:
    """Синтетическая сцена таверны с каналом реплик (формат писца
    task_scheduler.py:1045 — {speaker_id, text, exposure, timestamp,
    arrival_game_time})."""
    return {
        "location_id": "tavern_silver_wolf",
        "tick": tick,
        "game_time_seconds": tick * 10,
        "npc_positions": {
            "player": {"local_position": {"x": 5.0, "y": 5.0}},
            "thief_shadow": {"local_position": {"x": 2.0, "y": 8.0}, "display_name": "Тень"},
            "maid_lusya": {"local_position": {"x": 8.0, "y": 4.0}, "display_name": "Люся"},
        },
        "spatial_walls": [
            {"x1": 0, "y1": 0, "x2": 12, "y2": 0},
            {"x1": 12, "y1": 0, "x2": 12, "y2": 10},
            {"x1": 12, "y1": 10, "x2": 0, "y2": 10},
            {"x1": 0, "y1": 10, "x2": 0, "y2": 0},
        ],
        "spatial_obstacles": [],
        "recent_dialogues": dialogues,
        "perceived_narratives": [],
    }


def _replica(speaker: str, text: str, arrival: float, exposure: str = "normal") -> dict[str, Any]:
    return {
        "speaker_id": speaker,
        "target_id": "maid_lusya",
        "text": text,
        "exposure": exposure,
        "timestamp": arrival,
        "arrival_game_time": arrival,
    }


def _render(tmp_path: Path, records: list[dict[str, Any]], extra_args: list[str] | None = None) -> tuple[int, dict[str, Any]]:
    snapshot = tmp_path / "snapshots.jsonl"
    snapshot.write_text(
        "\n".join(json.dumps(r, ensure_ascii=False) for r in records), encoding="utf-8"
    )
    out_dir = tmp_path / "out"
    proc = subprocess.run(
        [sys.executable, str(_RENDERER), "--in", str(snapshot), "--out-dir", str(out_dir), "--width", "400", "--height", "300"]
        + (extra_args or []),
        capture_output=True,
        text=True,
        cwd=str(_REPO_ROOT),
    )
    report = json.loads((out_dir / "render_report.json").read_text(encoding="utf-8"))
    return proc.returncode, report


def test_bubbles_from_recent_dialogues(tmp_path: Path) -> None:
    """Реплика спикера в окне → пузырь рисуется тем же рендером, что игра;
    кадр остаётся чистым (без overlay) и отчёт помечает канал."""
    # game_time снимка 100.0 (тик 10); реплика дрейновалась на 95 — в окне 120.
    record = {
        "tick": 10,
        "game_time": 100.0,
        "game_time_hhmm": "00:15",
        "npc": "thief_shadow",
        "scene_state": _scene(10, [_replica("thief_shadow", "Кости шепчут!", 95.0, "shout")]),
    }
    code, report = _render(tmp_path, [record])
    assert code == 0, f"exit={code}, отчёт={report}"
    assert report["speech_bubbles"]["enabled"] is True
    assert report["speech_bubbles"]["drawn_total"] == 1
    assert report["frames"][0]["bubbles"] == ["thief_shadow"]


def test_bubbles_window_and_future_excluded(tmp_path: Path) -> None:
    """Фаза видимости каноническая (ТЗ §11.2): stale (старше окна 120) и
    future (после тика снимка) не показываются — кадр не придумывает мир."""
    scene = _scene(
        10,
        [
            _replica("thief_shadow", "древняя реплика", 100.0 - 121.0),
            _replica("maid_lusya", "реплика из будущего", 100.0 + 5.0),
        ],
    )
    record = {"tick": 10, "game_time": 100.0, "scene_state": scene}
    code, report = _render(tmp_path, [record])
    assert code == 0
    assert report["speech_bubbles"]["drawn_total"] == 0
    assert report["frames"][0]["bubbles"] == []


def test_last_per_speaker_wins(tmp_path: Path) -> None:
    """Две реплики одного спикера в окне → один пузырь (формат
    game_screen.npc_speech_bubbles — по пузырю на NPC)."""
    scene = _scene(
        10,
        [
            _replica("thief_shadow", "первая", 90.0),
            _replica("thief_shadow", "вторая (последняя)", 99.0),
        ],
    )
    record = {"tick": 10, "game_time": 100.0, "scene_state": scene}
    code, report = _render(tmp_path, [record])
    assert code == 0
    assert report["speech_bubbles"]["drawn_total"] == 1
    assert report["frames"][0]["bubbles"] == ["thief_shadow"]


def test_no_bubbles_flag(tmp_path: Path) -> None:
    """--no-bubbles: канал облачек выключен целиком, отчёт честен."""
    scene = _scene(10, [_replica("thief_shadow", "не рисовать", 95.0)])
    record = {"tick": 10, "game_time": 100.0, "scene_state": scene}
    code, report = _render(tmp_path, [record], extra_args=["--no-bubbles"])
    assert code == 0
    assert report["speech_bubbles"]["enabled"] is False
    assert report["speech_bubbles"]["drawn_total"] == 0


@pytest.mark.parametrize(
    "exposure,expected",
    [("shout", "SHOUT"), ("whisper", "WHISPER"), ("normal", "NORMAL"), ("", "NORMAL")],
)
def test_delivery_mapping(exposure: str, expected: str) -> None:
    """exposure → стиль пузыря: тот же словарь семантики, что в игре."""
    sys.path.insert(0, str(_REPO_ROOT / "frontend"))
    try:
        import probe_frame_renderer as pfr  # noqa: PLC0415 — путь поднят выше

        assert pfr._delivery_type(exposure) == expected
    finally:
        sys.path.remove(str(_REPO_ROOT / "frontend"))
