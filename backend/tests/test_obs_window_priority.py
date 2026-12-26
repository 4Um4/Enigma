# -*- coding: utf-8 -*-
"""
ACTIVITY-TRUTH: юнит-тесты приоритет-логики окна «Наблюдение» (Ё).

collect_observation_lines (game_screen.py) — контракт приоритетов:
  1. ФИЗИКА: NPC в транзите (PENDING/MOVING) -> «направляется/идёт к <место>»,
     ярлык деятельности игнорируется (какой бы stale он ни был).
  2. Симптомы (embodied_traces) — только у стоящего NPC, поверх ярлыка.
  3. Ярлык activity — только для стоящего NPC.
  + [NODE-LABEL-FIX]: безымянный узел (дефолт редактора «Узел») не даёт мусора.

Запуск: cd backend; python -m pytest tests/test_obs_window_priority.py -v
"""

import importlib.util
import os
import sys
import unittest

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
# Порядок как в scripts/act_truth/verify_obs_window.py: backend первым,
# иначе пакет «data» резолвится в map_editor/data и ломает бэкенд-импорты.
sys.path.insert(0, os.path.join(_ROOT, "frontend", "map_editor"))
sys.path.insert(0, os.path.join(_ROOT, "frontend"))
sys.path.insert(0, os.path.join(_ROOT, "backend"))

# [OBS-FULL-RUN-FIX] Полный прогон: test_game_launcher.py (алфавитно раньше)
# уже мог связать имя «data» с map_editor/data по цепочке game_launcher.py:49
# -> game_screen.py:46 -> scene_renderer.py:43 -> map_editor/sprite_registry.py:30.
# Кэш sys.modules старее порядка sys.path: сбрасываем ТОЛЬКО пакет «data»
# и прогреваем его как бэкенд-пакет (backend в sys.path[0] — строками выше).
# data.runtime_ports НЕ импортируем: DEPRECATED (Этап 6), Устав §19.1.4
# («data/runtime_ports в новых файлах запрещён»); прогреву достаточно пакета.
sys.modules.pop("data", None)
import data as _backend_data  # noqa: E402,F401  прогрев бэкенд-пакета data

# map_editor npc_data: файловая загрузка под каноническим именем (шим verify-скрипта)
_npc_spec = importlib.util.spec_from_file_location(
    "data.npc_data", os.path.join(_ROOT, "frontend", "map_editor", "data", "npc_data.py")
)
_npc_mod = importlib.util.module_from_spec(_npc_spec)
sys.modules["data.npc_data"] = _npc_mod
_npc_spec.loader.exec_module(_npc_mod)

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import game_screen  # noqa: E402
from game_screen import GameScreen  # noqa: E402


class _FakeLoader:
    """Герметичная подмена SpatialDataLoader: метки узлов заданы тестом."""

    def __init__(self, labels):
        self._labels = labels

    def node_label(self, campaign_id, location_id, node_id):
        return self._labels.get(str(node_id or "").split(":")[-1], "")


class _Stub:
    """Стаб GameScreen с забинженными реальными методами окна (паттерн
    verify_obs_window.StubScreen)."""

    campaign_folder = "Open_road"
    npc_manifest_indicators = {}

    def __init__(self, labels):
        self._obs_label_loader = _FakeLoader(labels)
        self.collect_observation_lines = GameScreen.collect_observation_lines.__get__(self)
        self._obs_node_label = GameScreen._obs_node_label.__get__(self)
        self._obs_movement_phrase = GameScreen._obs_movement_phrase.__get__(self)


# node_16 — дефолтная метка редактора «Узел», отфильтрованная [NODE-LABEL-FIX]
_LABELS = {"kitchen": "Кухня", "right_table": "За столом", "node_16": ""}


def _scene(activity="innkeeping", trav=None, traces=None):
    nd = {
        "name": "Торнин",
        "location_id": "tavern",
        "position": "behind_bar",
        "activity": activity,
        "local_position": {"x": 28.4, "y": 7.2},
    }
    scene = {
        "location_id": "tavern",
        "npc_positions": {"tavern_keeper_tornin": nd},
        "active_traversals": {},
        "player_perception": {},
    }
    if trav:
        scene["active_traversals"]["tavern_keeper_tornin"] = trav
    if traces:
        scene["player_perception"]["embodied_traces"] = traces
    return scene


def _tornin_line(lines):
    return next(ln for ln in lines if ln.startswith("Торнин"))


class TestObsPriorityPhysicsFirst(unittest.TestCase):
    """Приоритет 1: тело в пути — окно говорит о движении, не о ярлыке."""

    def setUp(self) -> None:
        self.stub = _Stub(_LABELS)

    def test_moving_uses_movement_verb_not_label(self) -> None:
        trav = {"status": "MOVING", "locomotion": "WALK", "target_node": "tavern:kitchen"}
        line = _tornin_line(self.stub.collect_observation_lines(_scene(activity="eating", trav=trav)))
        self.assertEqual(line, "Торнин: идёт к Кухня")
        self.assertNotIn("ест", line)

    def test_pending_shows_heading_not_walking(self) -> None:
        trav = {"status": "PENDING", "locomotion": "WALK", "target_node": "tavern:right_table"}
        line = _tornin_line(self.stub.collect_observation_lines(_scene(activity="eating", trav=trav)))
        self.assertEqual(line, "Торнин: направляется к За столом")
        self.assertNotIn("идёт", line)

    def test_moving_to_unnamed_node_no_garbage(self) -> None:
        trav = {"status": "MOVING", "locomotion": "WALK", "target_node": "tavern:node_16"}
        line = _tornin_line(self.stub.collect_observation_lines(_scene(trav=trav)))
        self.assertEqual(line, "Торнин: направляется")
        self.assertNotIn("Узел", line)
        self.assertNotIn("node 16", line)

    def test_stale_label_ignored_while_moving(self) -> None:
        trav = {"status": "MOVING", "locomotion": "RUN", "target_node": "tavern:kitchen"}
        line = _tornin_line(self.stub.collect_observation_lines(_scene(activity="talking_at_bar", trav=trav)))
        self.assertEqual(line, "Торнин: бежит к Кухня")


class TestObsPrioritySymptomsSecond(unittest.TestCase):
    """Приоритет 2: симптомы стоят выше ярлыка деятельности."""

    def setUp(self) -> None:
        self.stub = _Stub(_LABELS)

    def test_frozen_beats_activity(self) -> None:
        traces = [{"npc_id": "tavern_keeper_tornin", "is_frozen": True}]
        line = _tornin_line(self.stub.collect_observation_lines(_scene(activity="innkeeping", traces=traces)))
        self.assertIn("окаменел", line)
        self.assertNotIn(game_screen.activity_ru("innkeeping"), line)


class TestObsPriorityLabelThird(unittest.TestCase):
    """Приоритет 3: стоящий NPC — ярлык-факт; чужая локация — молчание."""

    def setUp(self) -> None:
        self.stub = _Stub(_LABELS)

    def test_standing_shows_activity_label(self) -> None:
        line = _tornin_line(self.stub.collect_observation_lines(_scene(activity="eating")))
        self.assertEqual(line, f"Торнин: {game_screen.activity_ru('eating')}")

    def test_empty_activity_shows_bare_name(self) -> None:
        lines = self.stub.collect_observation_lines(_scene(activity=""))
        line = _tornin_line(lines)
        self.assertEqual(line, "Торнин")

    def test_other_location_npc_skipped(self) -> None:
        scene = _scene()
        scene["npc_positions"]["tavern_keeper_tornin"]["location_id"] = "city_gate"
        lines = self.stub.collect_observation_lines(scene)
        self.assertFalse(any(ln.startswith("Торнин") for ln in lines))


if __name__ == "__main__":
    unittest.main()
