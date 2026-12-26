"""path: backend/tests/micro/test_d3_target_intent_resolve.py
Назначение: D3-FIX — общая функция resolve_target_intent (оба гейта движения):
NAV_NODE наполняет target_node_id макро-интента; LOCAL_POSITION даёт микро-цель;
не-RESOLVED и LOCAL-без-позиции — честный None (дроп на вызывающем).
Зависимости: app.services.phases.movement_bridge, app.domain.movement, app.domain.spatial_target.
Основные сущности: resolve_target_intent.
"""

from types import SimpleNamespace

from app.domain.spatial_target import SpatialResolutionMode, TargetResolutionStatus
from app.services.phases.movement_bridge import resolve_target_intent


def _intent():
    return SimpleNamespace(
        target_intent=SimpleNamespace(),
        actor_id="npc_a",
        location_id="tavern",
        target_node_id="",
        reason="random:wanders_to_bar",
        priority=1,
    )


def _resolver_returning(resolved):
    class _R:
        def resolve(self, *args, **kwargs):
            return resolved

    return _R()


def test_nav_node_fills_target_node_id() -> None:
    intent = _intent()
    resolved = SimpleNamespace(
        resolution_status=TargetResolutionStatus.RESOLVED,
        mode=SpatialResolutionMode.NAV_NODE,
        anchor_node_id="tavern:bar_area",
        position=(1.0, 2.0),
        resolution_reason="ok",
    )
    result, res = resolve_target_intent(intent, _resolver_returning(resolved), {})
    assert result is intent
    assert intent.target_node_id == "tavern:bar_area"
    assert res.resolution_reason == "ok"


def test_local_position_returns_micro_goal() -> None:
    from app.domain.movement import LocalSteeringGoal

    intent = _intent()
    resolved = SimpleNamespace(
        resolution_status=TargetResolutionStatus.RESOLVED,
        mode=SpatialResolutionMode.LOCAL_POSITION,
        anchor_node_id="",
        position=(3.0, 4.0),
        resolution_reason="ok",
    )
    result, _ = resolve_target_intent(intent, _resolver_returning(resolved), {})
    assert isinstance(result, LocalSteeringGoal)
    assert result.local_target_xy == (3.0, 4.0)
    assert result.actor_id == "npc_a"


def test_unresolved_returns_none() -> None:
    intent = _intent()
    resolved = SimpleNamespace(
        resolution_status=TargetResolutionStatus.UNAVAILABLE,
        mode=None,
        anchor_node_id="",
        position=None,
        resolution_reason="Anchor bar not found in graph",
    )
    result, res = resolve_target_intent(intent, _resolver_returning(resolved), {})
    assert result is None
    assert res.resolution_reason == "Anchor bar not found in graph"


def test_local_without_position_returns_none() -> None:
    intent = _intent()
    resolved = SimpleNamespace(
        resolution_status=TargetResolutionStatus.RESOLVED,
        mode=SpatialResolutionMode.LOCAL_POSITION,
        anchor_node_id="",
        position=None,
        resolution_reason="ok",
    )
    result, _ = resolve_target_intent(intent, _resolver_returning(resolved), {})
    assert result is None
