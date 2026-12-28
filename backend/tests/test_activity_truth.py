# -*- coding: utf-8 -*-
"""
ACTIVITY-TRUTH: ярлык деятельности = проекция ФАКТА, а не намерения.

Регрессия фальш-репорта окна «Наблюдение» (Ё): окно описывало деятельность,
которой NPC физически не делал («ест»/«разговаривает у бара», пока модель
идёт или стоит в другом месте). Причины: ярлык писался в момент РЕШЕНИЯ
(расписание/потребность/случайное событие) и не гасился в пути.

Гейты:
  G1 — SSM: создание traversal (тело в пути) гасит ярлык.
  G2 — расписание: уход → гашение; прибытие/steady-state → проекция display.
  G3 — need-driven: победа интента НЕ пишет display-ярлык.
  G4 — случайные события: «talking_at_bar» не пишется в момент события.

Запуск: cd backend; python -m pytest tests/test_activity_truth.py -v
"""

import copy
import unittest

from app.services.scene_change import ChangeType, SceneChange
from app.services.scene_state_manager import SceneStateManager


def _ssm() -> SceneStateManager:
    """SSM без персистенции (in-memory apply_change)."""
    from app.services.scene_state.change_validator import ChangeValidator

    ssm = SceneStateManager.__new__(SceneStateManager)
    ssm._persistence = None
    ssm.validator = ChangeValidator()
    return ssm


def _scene() -> dict:
    return {
        "location_id": "tavern",
        "npc_positions": {
            "tavern_keeper_tornin": {
                "name": "Торнин",
                "location_id": "tavern",
                "position": "behind_bar",
                "activity": "innkeeping",
                "local_position": {"x": 28.4, "y": 7.2},
            }
        },
        "active_traversals": {},
    }


class TestG1TraversalClearsLabel(unittest.TestCase):
    """G1: тело отправилось — ярлык деятельности гаснет.

    ADR-O-458 этап 2: единственный писатель факта движения в реальном
    scene_state — SSM (прод-гейт G1 — там); ProjectionEngine — чистая
    проекция/верификатор. Тест фиксирует контракт PE-проекции
    (shadow-рельс); прод-гейт — backend/tests/sandbox/micro/test_single_writer_position.py.
    """

    def setUp(self) -> None:
        self.ssm = _ssm()
        from app.services.projection_engine import ProjectionEngine

        self.projection = ProjectionEngine()

    def _thick_departure(self):
        from app.models.thick_scene_change import ThickSceneChange, TraversalContract

        return ThickSceneChange(
            change_type="npc_position",
            target="tavern_keeper_tornin",
            field="position",
            value="main_hall",
            cause="semantic_relocation:schedule:eating",
            tick=5,
            target_local_xy=(31.0, 9.9),
            target_location_id="tavern",
            traversal=TraversalContract(
                status="NEW",
                fields={
                    "npc_id": "tavern_keeper_tornin",
                    "from_node": "behind_bar",
                    "target_node": "tavern:main_hall",
                    "path_waypoints": [[28.4, 7.2], [31.0, 9.9]],
                    "speed": 2.0,
                    "started_tick": 5,
                    "duration_ticks": 2,
                    "locomotion": "WALK",
                    "status": "MOVING",
                    "current_waypoint_idx": 0,
                    "segment_modes": ["WALK"],
                    "segment_arc_heights": [0.0],
                },
            ),
        )

    def test_label_cleared_when_traversal_created(self) -> None:
        scene = _scene()
        ok = self.projection.apply(scene, self._thick_departure())
        self.assertTrue(ok)
        label = scene["npc_positions"]["tavern_keeper_tornin"]["activity"]
        # Д-7 фикс (вер­дикт Мастера 2026-12-28): ярлык = ФАКТ движения.
        # «Занят ничем» не бывает (жизнь непрерывна, §20.1) — идущий NPC идёт.
        self.assertEqual(label, "walking", "Ярлык в пути = факт движения (Д-7)")
        self.assertIn("tavern_keeper_tornin", scene["active_traversals"])
        self.assertEqual(scene["active_traversals"]["tavern_keeper_tornin"]["status"], "MOVING")

    def test_no_noise_when_label_already_empty(self) -> None:
        scene = _scene()
        scene["npc_positions"]["tavern_keeper_tornin"]["activity"] = ""
        ok = self.projection.apply(scene, self._thick_departure())
        self.assertTrue(ok)
        # Д-7: даже ПУСТОЙ ярлык в момент ухода тела становится фактом движения —
        # пустая активность не переживает создание traversal.
        self.assertEqual(scene["npc_positions"]["tavern_keeper_tornin"]["activity"], "walking")


class TestG2ScheduleLabelProtocol(unittest.TestCase):
    """G2: расписание — гашение в пути, проекция на месте, heal в steady-state."""

    def setUp(self) -> None:
        from app.services.npc.life_engine import LifeEngine

        self.engine = LifeEngine.__new__(LifeEngine)
        self.engine._spatial_service = None
        self.npc = {
            "id": "tavern_keeper_tornin",
            "location": "tavern",
            "location_id": "tavern",
            "position": "behind_bar",
            "local_position": {"x": 28.4, "y": 7.2},
            "routine": {
                "current": "working",
                "schedule": {"06:00-12:00": "working", "12:00-14:00": "eating", "22:00-06:00": "sleeping"},
            },
            "psyche": {"stress": 0, "life_project": "wealth_creator"},
            "perceptual_kernel": {"threat_gradient": 0.0},
            "activity_map": {
                "working": {"location": "tavern", "position": "behind_bar", "display": "innkeeping"},
                "eating": {"location": "tavern", "position": "right_table", "display": "Обедает за столом"},
                "sleeping": {"location": "tavern", "position": "kitchen_bed_2", "display": "sleeping"},
            },
        }

    def test_departure_does_not_project_display_label(self) -> None:
        """Уход (NPC не на месте слота) НЕ ставит ярлык «Обедает за столом»."""
        scene = _scene()
        changes, intent = self.engine.update_routine(self.npc, "12:30", tick=10, scene_state=scene)
        labels = [c for c in changes if c.field == "activity"]
        self.assertTrue(intent is not None, "Движение к столу должно быть запланировано")
        for ch in labels:
            self.assertNotEqual(ch.value, "Обедает за столом", "Ярлык деятельности не должен опережать факт (G2)")

    def test_departure_clears_stale_scene_label(self) -> None:
        """Уход гасит прежний ярлык сцены (innkeeping) — окно не врёт в пути."""
        scene = _scene()
        scene["npc_positions"]["tavern_keeper_tornin"]["activity"] = "innkeeping"
        changes, _ = self.engine.update_routine(self.npc, "12:30", tick=10, scene_state=scene)
        labels = [c for c in changes if c.field == "activity"]
        self.assertTrue(any(c.value == "" for c in labels), "Уход должен гасить ярлык (G2)")

    def test_arrival_projects_display_label(self) -> None:
        """NPC уже на месте слота — ярлык = display (факт)."""
        npc = copy.deepcopy(self.npc)
        npc["position"] = "right_table"
        npc["routine"]["current"] = "working"
        scene = _scene()
        changes, intent = self.engine.update_routine(npc, "12:30", tick=11, scene_state=scene)
        labels = [c for c in changes if c.field == "activity"]
        self.assertTrue(any(c.value == "Обедает за столом" for c in labels), "На месте — ярлык-факт (G2)")

    def test_steady_state_heals_stale_label(self) -> None:
        """Steady-state: сцена потеряла ярлык — лечится проекцией из факта позиции."""
        npc = copy.deepcopy(self.npc)
        npc["position"] = "behind_bar"
        npc["routine"]["current"] = "working"
        scene = _scene()
        scene["npc_positions"]["tavern_keeper_tornin"]["activity"] = "ОБЕДАЕТ-100500-ЛЕТ"
        changes, _ = self.engine.update_routine(npc, "10:00", tick=12, scene_state=scene)
        self.assertTrue(
            any(isinstance(c, SceneChange) and c.value == "innkeeping" for c in changes),
            "Stale-ярлык лечится фактом позиции (G2 heal)",
        )

    def test_steady_state_no_noise_when_label_ok(self) -> None:
        """Ярлык совпадает — SceneChange не генерируется (нулевые помехи)."""
        npc = copy.deepcopy(self.npc)
        npc["position"] = "behind_bar"
        npc["routine"]["current"] = "working"
        scene = _scene()
        scene["npc_positions"]["tavern_keeper_tornin"]["activity"] = "innkeeping"
        changes, _ = self.engine.update_routine(npc, "10:00", tick=13, scene_state=scene)
        labels = [c for c in changes if c.field == "activity"]
        self.assertEqual(labels, [], "Совпадающий ярлык не переписывается (идемпотентность)")


class TestG3NeedDrivenLabel(unittest.TestCase):
    """G3: победа need-driven интента не пишет display-ярлык (тело ещё в пути)."""

    def test_no_display_label_on_need_intent(self) -> None:
        from app.services.npc.life_engine import LifeEngine, _NEED_TO_ACTIVITY

        # Контракт маппинга не разрушен (hunger → eating остаётся для routine.current)
        self.assertEqual(_NEED_TO_ACTIVITY.get("hunger"), "eating")
        # Гашение ярлыка при победе need-интента (G3): идемпотентность на уровне
        # применения — первый SceneChange гасит, повторный creation после apply — None.
        engine = LifeEngine.__new__(LifeEngine)
        engine._spatial_service = None
        scene = _scene()
        scene["npc_positions"]["tavern_keeper_tornin"]["activity"] = "innkeeping"
        ch = engine._label_projection_change(scene, "tavern_keeper_tornin", "", tick=7)
        self.assertIsNotNone(ch)
        self.assertEqual(ch.value, "")
        # Применяем (как оркестратор) — и повторная генерация молчит (нет шума).
        _ssm().apply_change("c", ch, scene)
        ch2 = engine._label_projection_change(scene, "tavern_keeper_tornin", "", tick=8)
        self.assertIsNone(ch2, "Повторное гашение после apply — без шума")


class TestG4RandomEventsLabel(unittest.TestCase):
    """G4: случайное событие не пишет ярлык «talking_at_bar» в момент решения."""

    def test_wanders_to_bar_has_no_activity_change(self) -> None:
        from app.services.npc.life_engine import LifeEngine
        from app.services.npc.kernel_rng import KernelRNG

        engine = LifeEngine.__new__(LifeEngine)
        engine._spatial_service = None
        npc = {
            "id": "merchant_goran",
            "location_id": "tavern",
            "position": "main_hall",
            "routine": {"current": "drinking"},
            "psyche": {},
            "perceptual_kernel": {"initiative_suppression": 0.0},
        }
        events = engine._make_random_events(npc, tick=3)
        for event_id, changes, _ in events:
            if event_id == "wanders_to_bar":
                activity_changes = [c for c in changes if c.field == "activity"]
                self.assertEqual(
                    activity_changes,
                    [],
                    "Случайное событие не должно ставить ярлык до факта (G4)",
                )


if __name__ == "__main__":
    unittest.main()
