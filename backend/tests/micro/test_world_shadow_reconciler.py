# path: backend/tests/micro/test_world_shadow_reconciler.py
# Назначение: WORLD-CENTRIC Ф4-shadow — юнит-контракт reconcile_tick_world
#   (read-only сверка сцена vs мир; вердикт Мастера 2026-12-27 п.1: поведение
#   тика не меняет, расхождения — только наблюдение).
# Зависимости: pytest, tick_world_reconciler, WorldStateStore.
# Основные сущности: TestWorldShadowReconciler.

from pathlib import Path

import json

from app.services.world.tick_world_reconciler import reconcile_tick_world
from app.services.world.world_state import WorldStateStore


def _store(tmp_path: Path) -> WorldStateStore:
    return WorldStateStore(worlds_dir=tmp_path / "worlds")


def _scene(gt: float = 43200.0, npcs: dict | None = None) -> dict:
    return {"tick": 35, "game_time_seconds": gt, "npc_positions": npcs or {}}


class TestWorldShadowReconciler:
    def test_none_store_returns_empty(self) -> None:
        assert reconcile_tick_world("c", _scene(), None, 35) == []

    def test_missing_world_file_is_default_time_drift(self, tmp_path: Path) -> None:
        """Отсутствующий world_state.json = default-мир (время 0): сцена на
        12:00 (43200) против мира 0 — честное расхождение, не пустота."""
        st = _store(tmp_path)
        d = reconcile_tick_world("c", _scene(43200.0), st, 35)
        assert any(x.kind == "time" for x in d), "default-мир должен дать time-расхождение"

    def test_time_drift_detected(self, tmp_path: Path) -> None:
        st = _store(tmp_path)
        st.set_world_time("c", sim_tick=40, game_time_seconds=43210.0)
        d = reconcile_tick_world("c", _scene(43200.0), st, 40)
        assert any(x.kind == "time" for x in d), "дрейф времени не замечен"

    def test_time_within_tolerance_is_clean(self, tmp_path: Path) -> None:
        st = _store(tmp_path)
        st.set_world_time("c", sim_tick=40, game_time_seconds=43200.5)
        assert reconcile_tick_world("c", _scene(43200.0), st, 40) == []

    def test_missing_agent_in_scene_detected(self, tmp_path: Path) -> None:
        st = _store(tmp_path)
        st.set_world_time("c", sim_tick=40, game_time_seconds=43200.0)
        st.set_agent_state("c", "npc_y", {"world_position": (5.0, 5.0)})
        d = reconcile_tick_world("c", _scene(), st, 40)
        assert any(x.kind == "position_missing_in_scene" and "npc_y" in x.detail for x in d)

    def test_scene_npc_missing_in_world_detected(self, tmp_path: Path) -> None:
        st = _store(tmp_path)
        st.set_world_time("c", sim_tick=40, game_time_seconds=43200.0)
        scene = _scene(npcs={"npc_x": {"local_position": {"x": 1.0, "y": 2.0}}})
        d = reconcile_tick_world("c", scene, st, 40)
        assert any(x.kind == "position_missing_in_world" and "npc_x" in x.detail for x in d)

    def test_player_excluded_from_world_expectation(self, tmp_path: Path) -> None:
        """PLAYER-STUB LAW: игрок не агент мира — его отсутствие в
        agent_states не расхождение."""
        st = _store(tmp_path)
        st.set_world_time("c", sim_tick=40, game_time_seconds=43200.0)
        scene = _scene(npcs={"player": {"local_position": {"x": 0.0, "y": 0.0}}})
        assert reconcile_tick_world("c", scene, st, 40) == []

    def test_read_only_neither_scene_nor_world_mutated(self, tmp_path: Path) -> None:
        st = _store(tmp_path)
        st.set_world_time("c", sim_tick=40, game_time_seconds=43210.0)
        st.set_agent_state("c", "npc_y", {})
        scene = _scene(43200.0, {"npc_x": {"local_position": {"x": 1.0}}})
        before_world = (tmp_path / "worlds" / "c" / "world_state.json").read_text(encoding="utf-8")
        scene_before = json.dumps(scene, sort_keys=True)
        reconcile_tick_world("c", scene, st, 40)
        assert (tmp_path / "worlds" / "c" / "world_state.json").read_text(encoding="utf-8") == before_world
        assert json.dumps(scene, sort_keys=True) == scene_before
