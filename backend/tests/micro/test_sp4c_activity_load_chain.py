# path: backend/tests/micro/test_sp4c_activity_load_chain.py
# Назначение: проверить цепь фактической деятельности и физиологической нагрузки.
# Зависимости: ActivityState, BodyEngine, build_npc_snapshots, StateApplicator.
# Основные сущности: проверки проекции деятельности и последствий нагрузки.

from copy import deepcopy

import pytest

from app.domain.activity import ActivityState, ActivityStep, ActivityType, StepKind
from app.domain.body_state_view import build_body_state_view
from app.domain.vital_state import is_capable
from app.domain.world_object import WorldObject
from app.models.npc_state import PerceptualKernel
from app.services.cfrm.pressure_translator import translate_kernel_to_context
from app.services.body.body_engine import BodyEngine
from app.services.tick_utils import build_npc_snapshots
from app.services.world.affordance_resolver import AffordanceResolver


def _npc() -> dict:
    return {
        "id": "orm", "npc_id": "orm", "location_id": "tavern",
        "body_state": {"life_status": "ALIVE", "current_hp": 100, "energy": 80, "fatigue": 30},
        "routine": {"current": ""},
    }


def test_intention_is_not_proof_of_physical_work() -> None:
    """План работы не равен исполнению: в пути нагрузка работы не начисляется."""
    npc = _npc()
    npc["routine"]["current"] = "working"
    scenes = {"tavern": {"npc_positions": {"orm": {"activity": ""}}}}
    snap = build_npc_snapshots([npc], scene_states=scenes)[0]
    assert snap["activity"] == ""
    scenes["tavern"]["npc_positions"]["orm"]["activity"] = "working"
    assert build_npc_snapshots([npc], scene_states=scenes)[0]["activity"] == "working"


def test_persisted_activity_is_not_load_input() -> None:
    """Показывает, какой канал ещё не связан с физиологией."""
    npc = _npc()
    state = ActivityState(
        activity_id="orm:serve:1", activity_type=ActivityType.SERVE, desire_id="order:1",
        target_ref="order:1", steps=(ActivityStep(StepKind.BODY_ACTION, "SERVE", duration_ticks=2),),
    )
    before = build_npc_snapshots([npc])[0]
    npc["activity_state"] = state.to_dict()
    after = build_npc_snapshots([npc])[0]
    assert ActivityState.from_dict(npc["activity_state"]) == state
    assert before["activity"] == after["activity"]
    assert BodyEngine().handle([before], "test", 1) == BodyEngine().handle([after], "test", 1)


@pytest.mark.parametrize("activity", ["working", "resting"])
def test_load_survives_snapshot_round_trip(activity: str) -> None:
    npc = _npc()
    npc["routine"]["current"] = activity
    restored = deepcopy(npc)
    engine = BodyEngine()
    assert engine.handle(build_npc_snapshots([npc]), "test", 1) == engine.handle(
        build_npc_snapshots([restored]), "test", 1,
    )


def test_work_and_rest_have_different_physiological_costs() -> None:
    engine = BodyEngine()
    work, rest = (_npc(), _npc())
    work["routine"]["current"] = "working"
    rest["routine"]["current"] = "resting"
    work_delta = engine.handle(build_npc_snapshots([work]), "test", 1)[0].payload
    rest_delta = engine.handle(build_npc_snapshots([rest]), "test", 1)[0].payload
    assert work_delta.energy_delta < rest_delta.energy_delta
    assert work_delta.fatigue_delta > rest_delta.fatigue_delta


def test_scene_fact_drives_load_for_each_location() -> None:
    """План второго NPC не заменяет фактическую работу первого."""
    worker, traveller = _npc(), _npc()
    traveller.update(id="guest", npc_id="guest", location_id="market")
    worker["routine"]["current"] = traveller["routine"]["current"] = "working"
    scenes = {
        "tavern": {"npc_positions": {"orm": {"activity": "working"}}},
        "market": {"npc_positions": {"guest": {"activity": ""}}},
    }
    snapshots = build_npc_snapshots([worker, traveller], scene_states=scenes)
    assert [s["activity"] for s in snapshots] == ["working", ""]
    deltas = BodyEngine().handle(snapshots, "test", 1)
    assert deltas[0].payload.energy_delta < deltas[1].payload.energy_delta


def test_scene_load_survives_reload() -> None:
    npc = _npc()
    npc["routine"]["current"] = "working"
    scenes = {"tavern": {"npc_positions": {"orm": {"activity": ""}}}}
    engine = BodyEngine()
    before = engine.handle(build_npc_snapshots([npc], scene_states=scenes), "test", 1)
    after = engine.handle(build_npc_snapshots([deepcopy(npc)], scene_states=deepcopy(scenes)), "test", 1)
    assert before == after


def test_pain_alone_does_not_block_actions() -> None:
    body = {"pain": 90, "shock_impulse": 0.0, "consciousness": 1.0}
    assert is_capable(body)
    ctx = translate_kernel_to_context(PerceptualKernel(), body_state=body)
    assert ctx.compression.constraints.get("FLEE", 1.0) > 0
    door = WorldObject("door", "door", "tavern", (0.0, 0.0), "CLOSED")
    actions = AffordanceResolver.resolve(door, build_body_state_view(body, "orm"), (0.0, 0.0))
    assert "OPEN" in {a.action_type.value for a in actions}


def test_shock_and_structural_loss_still_block_capability() -> None:
    assert not is_capable({"shock_impulse": 0.8})
    assert not is_capable({"injuries": [
        {"target_zone": "arm_l", "functional_loss": 1.0},
        {"target_zone": "arm_r", "functional_loss": 1.0},
    ]})


def test_serving_uses_existing_work_load_only_at_scene() -> None:
    npc = _npc()
    npc["routine"]["current"] = "working"
    scenes = {"tavern": {"npc_positions": {"orm": {"activity": "serving"}}}}
    snap = build_npc_snapshots([npc], scene_states=scenes)[0]
    engine = BodyEngine()
    work = engine.handle([snap], "test", 1)[0].payload
    ordinary = engine.handle([{**snap, "activity": "working"}], "test", 1)[0].payload
    assert work == ordinary
