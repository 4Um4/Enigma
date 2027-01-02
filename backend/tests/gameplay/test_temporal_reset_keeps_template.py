# path: backend/tests/gameplay/test_temporal_reset_keeps_template.py
# Назначение: регресс раны 39418c21 — new_game не сносит world_state.template.json.
# Зависимости: pytest, app.services.temporal.temporal_engine.
# Основные сущности: тест reset_campaign сохраняет сид-шаблон, стирает runtime.
from __future__ import annotations

import json
from pathlib import Path

from app.services.temporal.temporal_engine import TemporalEngine


def test_reset_campaign_keeps_world_state_template(tmp_path: Path) -> None:
    sessions = tmp_path / "sessions"
    worlds = tmp_path / "worlds" / "Open_road"
    worlds.mkdir(parents=True)

    template = worlds / "world_state.template.json"
    template.write_text(json.dumps({"world_time": {"sim_tick": 0}, "agent_states": {}}), encoding="utf-8")

    engine = TemporalEngine(sessions_dir=sessions)
    # runtime-тик должен лежать рядом по своей схеме (sessions/<cid>/world_tick.json)
    engine._tick_cache["Open_road"] = 777  # noqa: SLF001 — тестируем RAM-сброс владельца

    engine.reset_campaign("Open_road")

    # сид-шаблон переживает сброс (ран rmtree 39418c21, повтор 2027-01-02)
    assert template.exists()
    assert json.loads(template.read_text(encoding="utf-8"))["world_time"]["sim_tick"] == 0
    # runtime-состояние мира сброшено
    assert engine.get_current_tick("Open_road") == 0
    if (worlds / "world_state.json").exists():
        # живой runtime-файл стирается, но не шаблон
        state = json.loads((worlds / "world_state.json").read_text(encoding="utf-8"))
        assert state is not None  # доступ получен — файл валиден


def test_reset_campaign_removes_runtime_world_state(tmp_path: Path) -> None:
    sessions = tmp_path / "sessions"
    worlds = tmp_path / "worlds" / "Open_road"
    worlds.mkdir(parents=True)

    runtime = worlds / "world_state.json"
    runtime.write_text(json.dumps({"world_time": {"sim_tick": 500}, "agent_states": {}}), encoding="utf-8")
    tmp_file = worlds / "world_state.json.tmp"
    tmp_file.write_text("{}", encoding="utf-8")

    engine = TemporalEngine(sessions_dir=sessions)
    engine.reset_campaign("Open_road")

    assert not runtime.exists()
    assert not tmp_file.exists()
