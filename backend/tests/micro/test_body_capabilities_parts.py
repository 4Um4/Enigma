"""path: backend/tests/micro/test_body_capabilities_parts.py
Назначение: round-trip нового опционального collider-rig контракта.
Зависимости: app.domain.traversal, app.models.npc_state.
Основные сущности: BodyPart, BodyCapabilities.
"""

from app.domain.traversal import BodyCapabilities, BodyPart
from app.models.npc_state import NPCState, NPCStateAdapter


def test_empty_body_parts_preserves_legacy_defaults() -> None:
    body = BodyCapabilities()
    assert body.body_parts == ()
    assert body.radius == 0.35
    assert body.height == 1.8


def test_body_parts_persist_through_npc_round_trip() -> None:
    part = BodyPart(
        zone_id="Pelvis",
        offset_z=0.9,
        size_w=0.36,
        size_h=0.28,
        size_d=0.24,
        mass_share=0.22,
        capsule_axis_x=1.0,
        capsule_axis_z=0.0,
    )
    state = NPCState(npc_id="collider-test", body_capabilities=BodyCapabilities(body_parts=(part,)))

    raw = {"npc_id": state.npc_id}
    NPCState.to_persistence_dict(state, raw)
    restored = NPCStateAdapter.from_legacy(raw)

    assert restored.body_capabilities.body_parts == (part,)
    assert restored.body_capabilities.body_parts[0].zone_id == "Pelvis"
