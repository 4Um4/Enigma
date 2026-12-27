# path: backend/tests/micro/test_sp4cb02_delta_flow.py
# Назначение: SP-4C-B0.2 (В) — карта применения дельт в многолокационном тике:
#   общий ли delta_buffer у сцен, сколько раз вызывается StateApplicator.apply_batch,
#   применяются ли одни и те же дельты повторно, кто получатель.
# Зависимости: настоящий TickOrchestrator.execute() + реальный StateApplicator.
# Основные сущности: test_delta_flow_map.

from typing import Any, Dict, List
import tempfile
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from app.services.body.body_engine import BodyEngine
from app.services.events.event_bus import EventBus
from app.services.memory.relationship_store import RelationshipStore
from app.services.npc.state_applicator import StateApplicator
from app.services.tick_orchestrator import TickOrchestrator


def test_delta_flow_3_scenes() -> None:
    """В: один execute(), 3 сцены — сколько apply_batch и какие дельты.
    Ожидание-дефект: 3 сцены × (фаза10 + полн) = 6 вызовов apply_batch;
    каждая сцена применяет свои НАКОПЛЕННЫЕ дельты к ОБЩЕМУ списку NPC
    (тот же объект npc в ctx.all_npcs_raw), поэтому дельты BodyEngine
    3 сцен складываются на теле: 3 × (-0.1 energy).
    """
    scenes: Dict[str, Dict[str, Any]] = {}
    for i in range(3):
        loc = f"loc_{i}"
        scenes[loc] = {
            "location_id": loc, "tick": 0, "game_time_seconds": 0,
            "npc_positions": (
                {"npc": {"location_id": loc, "position": f"{loc}:node", "activity": "idle", "visible": True}}
                if i == 0 else {}
            ),
        }
    npc = {
        "id": "npc", "npc_id": "npc", "location_id": "loc_0", "tier": "major",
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
    td = Path(tempfile.mkdtemp(prefix="sp4cb02d_"))
    applicator = StateApplicator(relationship_store=RelationshipStore(data_dir=str(td / "rel")))
    applied_log: List[List[str]] = []
    _orig = applicator.apply_batch

    def _spy(deltas, npcs, cid, cause=None):
        # npcs — тот же список/объекты между сценами? фиксируем id npc-дикта
        applied_log.append([f"{d.npc_id}:{d.source}:{getattr(d.payload, 'energy_delta', 0.0)}" for d in deltas])
        return _orig(deltas, npcs, cid, cause=cause)

    applicator.apply_batch = _spy  # type: ignore[method-assign]
    orch._state_applicator = applicator
    orch._snapshot_builder = MagicMock()
    orch._snapshot_builder.build.return_value = {}
    life = MagicMock()
    life.tick.return_value = ([], [])
    life.tick_decisions.return_value = ([], [], [])
    life.get_idle_pressure_map.return_value = {}
    life.get_npc_states.return_value = [npc]
    orch._life_engine = life
    orch.add_idle_handler(BodyEngine())

    result = orch.execute(
        campaign_id="sp4cb02d", scene_state=scenes["loc_0"], tick_number=1,
        all_npcs_raw=[npc], active_location_id="loc_0", location_ids=list(scenes),
    )
    assert result.status == "ok", result.error
    print(f"[B0.2-В] apply_batch вызовов={len(applied_log)}")
    for i, batch in enumerate(applied_log):
        print(f"[B0.2-В]   вызов {i + 1}: {batch}")
    # SP-4C-B0: дельты BodyEngine теперь ОДИН раз (мировой проход после цикла)
    body_batches = [b for b in applied_log if any("body_engine" in x for x in b)]
    print(f"[B0.2-В] BodyEngine-применений: {len(body_batches)} (норма = 1)")
    assert len(applied_log) >= 1
    assert len(body_batches) == 1, f"BodyEngine применялся {len(body_batches)} раз (норма 1 после B0)"
