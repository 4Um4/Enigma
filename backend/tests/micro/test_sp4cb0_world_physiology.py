# path: backend/tests/micro/test_sp4cb0_world_physiology.py
# Назначение: доказать кратность физиологии при многолокационном тике.
# Зависимости: TickOrchestrator, BodyEngine, pytest.
# Основные сущности: тест кратности прохода BodyEngine.

from unittest.mock import MagicMock

import pytest

from app.services.body.body_engine import BodyEngine
from app.services.events.event_bus import EventBus
from app.services.tick_orchestrator import TickOrchestrator


@pytest.mark.parametrize("locations", [1, 3, 5])
def test_body_pass_once_per_world_tick(locations: int, monkeypatch: pytest.MonkeyPatch) -> None:
    """Число сцен не должно менять скорость тела, включая оффскрин-NPC."""
    scenes = {
        f"loc_{i}": {"location_id": f"loc_{i}", "tick": 0, "game_time_seconds": 0,
                     "npc_positions": {"npc": {"location_id": "loc_0", "position": "loc_0:node"}} if i == 0 else {}}
        for i in range(locations)
    }
    npc = {"id": "npc", "npc_id": "npc", "location_id": "loc_0", "tier": "minor",
           "body_state": {"life_status": "ALIVE", "current_hp": 100, "energy": 100}}
    manager = MagicMock()
    manager.get_scene_state.side_effect = lambda campaign, loc: scenes.get(loc)
    manager.commit.return_value = 2
    orch = TickOrchestrator(scene_manager=manager, memory_manager=MagicMock(), event_bus=EventBus())
    orch._state_applicator = MagicMock()
    orch._snapshot_builder = MagicMock()
    orch._snapshot_builder.build.return_value = {}
    npc = {"id": "npc", "npc_id": "npc", "location_id": "loc_0", "tier": "minor",
           "body_state": {"life_status": "ALIVE", "current_hp": 100, "energy": 100}}
    life = MagicMock()
    life.tick.return_value = ([], [])
    life.tick_decisions.return_value = ([], [], [])
    life.get_idle_pressure_map.return_value = {}
    life.get_npc_states.return_value = [npc]
    orch._life_engine = life
    body = BodyEngine()
    calls = []
    original = body.handle

    def record(npcs, campaign_id, tick):
        calls.append((campaign_id, tick, [n.get("npc_id") for n in npcs]))
        return original(npcs, campaign_id, tick)

    monkeypatch.setattr(body, "handle", record)
    orch.add_idle_handler(body)
    result = orch.execute(campaign_id="sp4cb0", scene_state=scenes["loc_0"], tick_number=1,
                          all_npcs_raw=[npc], active_location_id="loc_0", location_ids=list(scenes))
    assert result.status == "ok", result.error
    # SP-4C-B0: BodyEngine — один проход на execute() (норматив, вердикт)
    assert len(calls) == 1, f"BodyEngine вызван {len(calls)} раз за мировой тик: {calls}"
