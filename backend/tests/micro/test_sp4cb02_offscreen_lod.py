# path: backend/tests/micro/test_sp4cb02_offscreen_lod.py
# Назначение: SP-4C-B0.2 (В-доп) — LOD для NPC вне активной сцены:
#   обрабатывается ли оффскрин-NPC фазой 0.5, применяется ли LOD-пропуск к
#   BodyEngine и как кратность зависит от того, где «живёт» NPC.
# Зависимости: настоящий TickOrchestrator.execute().
# Основные сущности: test_offscreen_npc_body_pass.

from typing import Any, Dict, List
import tempfile
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from app.services.body.body_engine import BodyEngine
from app.services.events.event_bus import EventBus
from app.services.tick_orchestrator import TickOrchestrator


def test_offscreen_npc_body_pass() -> None:
    """NPC в НЕактивной сцене: BodyEngine вызывает/не вызывает и сколько раз.
    Факт фиксируем (не норматив): сейчас Phase 0.5 гоняет ВСЕ сцены с
    ОДНИМ all_npcs_raw → оффскрин-NPC получает дельты на КАЖДУЮ сцену."""
    scenes: Dict[str, Dict[str, Any]] = {}
    for i in range(3):
        loc = f"loc_{i}"
        # NPC стоит в loc_2 (неактивная), игрок в loc_0 (активная)
        scenes[loc] = {
            "location_id": loc, "tick": 0, "game_time_seconds": 0,
            "npc_positions": (
                {"npc": {"location_id": "loc_2", "position": "loc_2:node", "activity": "idle", "visible": True}}
                if i == 2 else {}
            ),
        }
    npc = {
        "id": "npc", "npc_id": "npc", "location_id": "loc_2", "tier": "major",
        "life_status": "ALIVE", "activity": "working", "body_mass": 1.0,
        "velocity": (0.0, 0.0), "coupling_mode": "", "psyche": {"stress": 10.0},
        "body_state": {
            "life_status": "ALIVE", "current_hp": 100, "max_hp": 100,
            "energy": 100.0, "fatigue": 0.0, "hydration": 100.0, "nutrition": 100.0,
            "pain": 0.0, "blood_loss": 0.0, "shock_impulse": 0.0, "consciousness": 1.0,
            "injuries": [], "modifiers": {}, "statuses": [],
        },
    }
    manager = MagicMock()
    manager.get_scene_state.side_effect = lambda cid, loc: scenes.get(loc)
    manager.commit.return_value = 2
    orch = TickOrchestrator(scene_manager=manager, memory_manager=MagicMock(), event_bus=EventBus())
    orch._state_applicator = MagicMock()
    orch._snapshot_builder = MagicMock()
    orch._snapshot_builder.build.return_value = {}
    life = MagicMock()
    life.tick.return_value = ([], [])
    life.tick_decisions.return_value = ([], [], [])
    life.get_idle_pressure_map.return_value = {}
    life.get_npc_states.return_value = [npc]
    orch._life_engine = life
    body = BodyEngine()
    calls: List[List[str]] = []
    original = body.handle

    def record(npcs, campaign_id, tick):
        calls.append([n.get("npc_id") for n in npcs])
        return original(npcs, campaign_id, tick)

    body.handle = record  # type: ignore[method-assign]
    orch.add_idle_handler(body)
    result = orch.execute(
        campaign_id="sp4cb02o", scene_state=scenes["loc_0"], tick_number=1,
        all_npcs_raw=[npc], active_location_id="loc_0", location_ids=list(scenes),
    )
    assert result.status == "ok", result.error
    print(f"[B0.2-LOD] вызовов BodyEngine={len(calls)}, охват по вызовам={calls}")
    # SP-4C-B0: BodyEngine — один проход на execute() (норматив, вердикт)
    assert len(calls) == 1, f"факт изменился: {calls}"
    assert calls[0] == ["npc"], f"охват изменился: {calls}"
