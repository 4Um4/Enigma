# backend/tests/micro/test_event_tick_stamp.py
# Назначение: гвард A10 — перцептивные и пространственные EventDTO несут event_tick
#   (ADR-O-399: время события фиксирует ИСТОЧНИК; шина добивает только отсутствующий штамп).
# Зависимости: pytest, types; app.services.npc.npc_tick_pipeline; app.services.spatial.spatial_event_detector.
# Основные сущности: TestPerceptionEventTick, TestSpatialDetectorEventTick.
# Ограничения: unit-уровень; детектор публикует в общую шину (без identity-провайдера — безвредно).

from __future__ import annotations

import types
from enum import Enum


class _FakeIntent(Enum):
    TALK = "TALK"


def _state_l2():
    """Mock NPCState: только поля, читаемые фабриками памяти."""
    return types.SimpleNamespace(emotion=types.SimpleNamespace(value="neutral"), stress=0.0)


class TestPerceptionEventTick:
    """A10: фабрики перцептивной памяти штампуют event_tick от источника."""

    def test_apply_perception_memory_stamps_tick(self) -> None:
        from app.services.npc.npc_tick_pipeline import apply_perception_memory

        hub_event = types.SimpleNamespace(event_type="player_interacts", actor_id="player", payload={})
        evt = apply_perception_memory(
            memory_manager=None,
            state_l2=_state_l2(),
            hub_event=hub_event,
            npc_id="guard_borko",
            player_target_id="player",
            player_text="привет",
            campaign_id="test",
            event_tick=42,
        )
        assert evt is not None
        assert evt.payload["event_tick"] == 42, "A10: перцептивный DTO без event_tick — память не пишет запись"

    def test_create_memory_event_stamps_tick(self) -> None:
        from app.services.npc.npc_tick_pipeline import create_memory_event

        decision = types.SimpleNamespace(intent=_FakeIntent.TALK, intent_target="merchant_goran", deltas=[])
        hub_event = types.SimpleNamespace(event_type="world_tick", actor_id="guard_borko", payload={})
        evt = create_memory_event(
            memory_manager=None,
            state_l2=_state_l2(),
            decision=decision,
            npc_id="guard_borko",
            hub_event=hub_event,
            player_target_id="merchant_goran",
            player_text="",
            scene_state={},
            campaign_id="test",
            event_tick=43,
        )
        assert evt is not None
        assert evt.payload["event_tick"] == 43


class TestSpatialDetectorEventTick:
    """A10: детектор штампует event_tick из тика сцены — его список уходит
    в Фазу 3 в обход шины, штамп шины на возвращённые DTO не попадает."""

    def test_npc_moved_stamps_scene_tick(self) -> None:
        from app.services.spatial.spatial_event_detector import SpatialEventDetector

        old_positions = {"npc_a": (0.0, 0.0, "tavern:bar")}
        new_scene_state = {
            "tick": 35,
            "npc_positions": {
                "npc_a": {"local_position": {"x": 1.0, "y": 1.0}, "position": "tavern:fireplace"}
            },
        }
        events = SpatialEventDetector().detect_and_publish(old_positions, new_scene_state)
        assert events, "ожидался npc_moved (узел сменился)"
        for evt in events:
            assert evt.payload.get("event_tick") == 35, (
                "A10: %s без event_tick — перцептивная память Фазы 3 мертва" % evt.type
            )
