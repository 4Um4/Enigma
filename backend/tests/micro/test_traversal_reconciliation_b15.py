"""path: backend/tests/micro/test_traversal_reconciliation_b15.py
Назначение: C2 (RECONCILIATION, Дефект №3) — гейт B1.5 решает судьбу
    relocation-переэмиссии по СТРОГОЙ ПАРЕ финала маршрута (ADR-410):
    TARGET_UNKNOWN (legacy без final_*) — транзит живёт, intent отклонён;
    CONTINUE (пара равна) — дубликат отклоняется, транзит живёт;
    RECONCILE (пара различается) — supersede, intent идёт дальше.
    + SSM no-op-гейт не теряет change с traversal_proposal.
Зависимости: app.services.spatial.movement_engine, app.services.scene_state_manager.
Основные сущности: MovementEngine.process_intents, SceneStateManager.apply_change.
"""

import sys
from pathlib import Path
from unittest.mock import patch

_project_root = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_project_root / "backend"))

from app.domain.movement import IntentDomain, MacroMovementGoal
from app.domain.traversal import BodyCapabilities
from app.domain.traversal_schema import TraversalProposal
from app.services.scene_change import ChangeType, SceneChange
from app.services.scene_state_manager import SceneStateManager
from app.services.spatial.movement_engine import MovementEngine

NPC_ID = "npc_test"


def _living_traversal(**extra):
    """Живой MOVING-транзит (формат traversal_dict после C1/ADR-410)."""
    trav = {
        "npc_id": NPC_ID,
        "from_node": "room",
        "target_node": "d3_inn:door_out",
        "path_waypoints": [[3.0, 5.0], [8.0, 5.0]],
        "speed": 2.0,
        "started_tick": 1,
        "duration_ticks": 3,
        "locomotion": "WALK",
        "status": "MOVING",
        "segment_modes": ["WALK"],
        "segment_arc_heights": [0.0],
        "final_location_id": "d3_market",
        "final_node_id": "stall",
    }
    trav.update(extra)
    return trav


def _relocation_intent(target="d3_market:stall", loc="d3_market"):
    return MacroMovementGoal(
        actor_id=NPC_ID,
        target_node_id=target,
        from_node_id="room",
        location_id=loc,
        reason="schedule:haggling+relocation",
        domain=IntentDomain.SURVIVAL,
        priority=0.9,
        body_capabilities=BodyCapabilities(movement_speed=2.0, can_jump=False),
    )


def _world(trav):
    me = MovementEngine()
    ssm = SceneStateManager()
    ssm._persistence = None
    scene_state = {
        "location_id": "d3_inn",
        "npc_positions": {
            NPC_ID: {
                "position": "room",
                "local_position": {"x": 3.0, "y": 5.0},
                "location_id": "d3_inn",
            }
        },
        "active_traversals": {NPC_ID: trav} if trav is not None else {},
        "tick": 2,
    }
    return me, ssm, scene_state


def test_continue_duplicate_emission_keeps_traversal() -> None:
    me, _ssm, scene_state = _world(_living_traversal())
    changes = me.process_intents(
        [_relocation_intent()],
        tick=2,
        npc_positions=scene_state["npc_positions"],
        campaign_id="test",
        scene_state=scene_state,
    )
    assert changes == []
    trav = scene_state["active_traversals"][NPC_ID]
    assert trav["status"] == "MOVING"
    assert trav["final_location_id"] == "d3_market"
    assert trav["final_node_id"] == "stall"


def test_target_unknown_legacy_traversal_not_interrupted() -> None:
    trav = _living_traversal()
    del trav["final_location_id"]
    del trav["final_node_id"]
    me, _ssm, scene_state = _world(trav)
    changes = me.process_intents(
        [_relocation_intent()],
        tick=2,
        npc_positions=scene_state["npc_positions"],
        campaign_id="test",
        scene_state=scene_state,
    )
    assert changes == []
    assert scene_state["active_traversals"][NPC_ID]["status"] == "MOVING"


def test_reconcile_different_final_supersedes() -> None:
    me, _ssm, scene_state = _world(_living_traversal(final_location_id="d3_tavern", final_node_id="bar"))
    me.process_intents(
        [_relocation_intent()],
        tick=2,
        npc_positions=scene_state["npc_positions"],
        campaign_id="test",
        scene_state=scene_state,
    )
    # RECONCILE (TRAVERSAL_OWNERSHIP_ENFORCEMENT default OFF => legacy-путь
    # S203.3): инкумбент тихо pop из реестра (запись удалена), commitment-mirror
    # отработал; intent пошёл дальше
    assert NPC_ID not in scene_state["active_traversals"]


def _proposal(tick=2):
    return TraversalProposal(
        npc_id=NPC_ID,
        source_node="room",
        target_node="d3_inn:door_out",
        path_waypoints=((3.0, 5.0), (8.0, 5.0)),
        distance=5.0,
        speed=2.0,
        duration_ticks=3,
        source_intent_id=f"{NPC_ID}:schedule",
        planned_tick=tick,
        topology_version=0,
    )


class _FakeNode:
    def __init__(self, node_id, x, y):
        self.node_id = node_id
        self.x = x
        self.y = y


class _FakeSvc:
    def get_node(self, nid):
        return _FakeNode(nid, 8.0, 5.0)


class _FakeFactory:
    @staticmethod
    def build_for_campaign(campaign_id, location_id, scene_state=None, **kw):
        return _FakeSvc()


def test_ssm_noop_gate_does_not_discard_proposal() -> None:
    ssm = SceneStateManager()
    ssm._persistence = None
    scene_state = {
        "location_id": "d3_inn",
        "npc_positions": {NPC_ID: {"position": "d3_inn:door_out", "local_position": {"x": 3.0, "y": 5.0}}},
        "active_traversals": {},
        "tick": 2,
    }
    change = SceneChange(
        type=ChangeType.NPC_POSITION,
        target=NPC_ID,
        field="position",
        value="d3_inn:door_out",
        cause="semantic_relocation:schedule:haggling+relocation",
        tick=2,
        traversal_proposal=_proposal(),
    )
    with patch("app.services.spatial.spatial_factory.SpatialFactory", _FakeFactory):
        assert ssm.apply_change("test", change, scene_state) is True
    trav = scene_state["active_traversals"][NPC_ID]
    assert trav["status"] == "MOVING"
    assert trav["final_location_id"] == ""
    assert trav["final_node_id"] == ""


def test_ssm_noop_gate_without_proposal_still_short_circuits() -> None:
    ssm = SceneStateManager()
    ssm._persistence = None
    scene_state = {
        "location_id": "d3_inn",
        "npc_positions": {NPC_ID: {"position": "d3_inn:door_out", "local_position": {"x": 3.0, "y": 5.0}}},
        "active_traversals": {},
        "tick": 2,
    }
    change = SceneChange(
        type=ChangeType.NPC_POSITION,
        target=NPC_ID,
        field="position",
        value="d3_inn:door_out",
        cause="semantic_relocation:schedule:haggling+relocation",
        tick=2,
    )
    assert ssm.apply_change("test", change, scene_state) is True
    assert scene_state["active_traversals"] == {}
