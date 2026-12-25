# path: backend/tests/micro/test_l5_public_reply_plan.py
# Назначение: Л5 — план публичной реплики: публичность по содержанию,
#   мотивационный выбор (характер − стресс), лимит 1+2, детерминизм.
# Зависимости: tick_orchestrator (чистые методы через __new__).
# Основные сущности: TickOrchestrator._build_public_reply_plan.

from types import SimpleNamespace

from app.services.tick_orchestrator import TickOrchestrator


def _orch() -> TickOrchestrator:
    return TickOrchestrator.__new__(TickOrchestrator)


def _ctx(hub_target, tref, states, spatial_positions=None):
    hub = SimpleNamespace(
        event_type="player_spoke",
        target_id=hub_target,
        payload={"semantic_action": "DIALOGUE", "target_id": hub_target, "target_reference": tref},
    )
    spatial = None
    if spatial_positions is not None:
        spatial = SimpleNamespace(_npc_positions=spatial_positions)
    return SimpleNamespace(
        hub_event=hub,
        npc_states=states,
        shared_context=SimpleNamespace(spatial_query=spatial),
    )


def test_no_address_at_all_is_public() -> None:
    # «Я Дав12 если что народ» — структурная цель осталась от прошлого
    # диалога (maid_lusya), но обращение шло к себе: публичная.
    states = [
        {"id": "maid_lusya", "personality": {"gregariousness": 0.9}, "stress": 0.0},
        {"id": "blacksmith_orm", "personality": {"gregariousness": 0.2}, "stress": 0.0},
    ]
    plan = _orch()._build_public_reply_plan(_ctx("maid_lusya", "player", states))
    assert plan["is_public"] is True
    assert plan["primary"] == "maid_lusya"  # общительнее — ей долг
    assert plan["soft"] == ["blacksmith_orm"]


def test_crowd_reference_overrides_structural_target() -> None:
    states = [{"id": "blacksmith_orm", "personality": {"gregariousness": 0.5}, "stress": 0.0}]
    plan = _orch()._build_public_reply_plan(_ctx("maid_lusya", "народ", states))
    assert plan["is_public"] is True
    assert plan["primary"] == "blacksmith_orm"


def test_specific_address_is_not_public() -> None:
    states = [{"id": "maid_lusya", "personality": {"gregariousness": 0.5}, "stress": 0.0}]
    plan = _orch()._build_public_reply_plan(_ctx("maid_lusya", "maid_lusya", states))
    assert plan["is_public"] is False
    assert plan["primary"] is None and plan["soft"] == []


def test_soft_capped_at_two() -> None:
    states = [
        {"id": "a", "personality": {"gregariousness": 0.9}, "stress": 0.0},
        {"id": "b", "personality": {"gregariousness": 0.8}, "stress": 0.0},
        {"id": "c", "personality": {"gregariousness": 0.7}, "stress": 0.0},
        {"id": "d", "personality": {"gregariousness": 0.6}, "stress": 0.0},
        {"id": "e", "personality": {"gregariousness": 0.5}, "stress": 0.0},
    ]
    plan = _orch()._build_public_reply_plan(_ctx("", "", states))
    assert plan["is_public"] is True
    assert plan["primary"] == "a"
    assert plan["soft"] == ["b", "c"]


def test_stress_lowers_motivation() -> None:
    states = [
        {"id": "calm", "personality": {"gregariousness": 0.5}, "stress": 0.0},
        {"id": "tense", "personality": {"gregariousness": 0.5}, "stress": 1.0},
    ]
    plan = _orch()._build_public_reply_plan(_ctx("", "", states))
    assert plan["primary"] == "calm"


def test_deterministic_tie_break() -> None:
    states = [
        {"id": "zeta", "personality": {"gregariousness": 0.5}, "stress": 0.0},
        {"id": "alpha", "personality": {"gregariousness": 0.5}, "stress": 0.0},
    ]
    plan = _orch()._build_public_reply_plan(_ctx("", "", states))
    assert plan["primary"] == "alpha"  # лексикографический тай-брейк


def test_empty_hub_event_not_public() -> None:
    plan = _orch()._build_public_reply_plan(SimpleNamespace(hub_event=None, npc_states=[], shared_context=None))
    assert plan["is_public"] is False


def test_no_verbal_event_not_public() -> None:
    states = [{"id": "a", "personality": {"gregariousness": 0.5}, "stress": 0.0}]
    ctx = _ctx("", "", states)
    ctx.hub_event = SimpleNamespace(
        event_type="player_attacks",
        target_id="blacksmith_orm",
        payload={"semantic_action": "ATTACK", "target_id": "blacksmith_orm"},
    )
    plan = _orch()._build_public_reply_plan(ctx)
    assert plan["is_public"] is False
