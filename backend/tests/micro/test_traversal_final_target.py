"""path: backend/tests/micro/test_traversal_final_target.py
Назначение: C1 (RECONCILIATION, Дефект №3) — транзит несёт финальную цель:
    proposal переносит final_* в traversal_dict (write-all-read-all, §12.2);
    пустые final легальны (TARGET_UNKNOWN); legacy-записи без ключей валидны;
    TRAVERSAL_REQUIRED_KEYS не расширен.
Зависимости: app.domain.traversal_schema.
Основные сущности: TraversalProposal, build_traversal_dict, validate_traversal_dict.
"""

import sys
from pathlib import Path

_project_root = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_project_root / "backend"))

from app.domain.traversal_schema import (
    TRAVERSAL_REQUIRED_KEYS,
    TraversalProposal,
    build_traversal_dict,
    validate_traversal_dict,
)


def _proposal(**extra):
    base = dict(
        npc_id="npc_test",
        source_node="d3_inn:room",
        target_node="d3_inn:exit_east",
        path_waypoints=((3.0, 5.0), (9.0, 5.0)),
        distance=6.0,
        speed=2.0,
        duration_ticks=3,
        source_intent_id="npc_test:schedule",
        planned_tick=1,
        topology_version=0,
    )
    base.update(extra)
    return TraversalProposal(**base)


def test_proposal_carries_final_into_traversal_dict() -> None:
    d = build_traversal_dict(_proposal(final_location_id="d3_market", final_node_id="stall"))
    assert d["final_location_id"] == "d3_market"
    assert d["final_node_id"] == "stall"
    assert d["status"] == "MOVING"


def test_proposal_default_empty_final_is_valid() -> None:
    d = build_traversal_dict(_proposal())
    assert d["final_location_id"] == ""
    assert d["final_node_id"] == ""
    assert d["status"] == "MOVING"


def test_legacy_dict_without_final_keys_is_valid() -> None:
    d = build_traversal_dict(_proposal(final_location_id="x", final_node_id="y"))
    del d["final_location_id"]
    del d["final_node_id"]
    assert validate_traversal_dict(d) == []


def test_required_keys_not_extended() -> None:
    assert "final_location_id" not in TRAVERSAL_REQUIRED_KEYS
    assert "final_node_id" not in TRAVERSAL_REQUIRED_KEYS


def test_target_node_stays_the_leg_not_final() -> None:
    # Различие сущностей: target_node — шаг (граница), final_* — конец маршрута
    d = build_traversal_dict(_proposal(final_location_id="d3_market", final_node_id="stall"))
    assert d["target_node"] == "d3_inn:exit_east"
    assert d["final_node_id"] == "stall"
