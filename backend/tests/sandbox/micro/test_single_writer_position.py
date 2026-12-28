# -*- coding: utf-8 -*-
"""
path: backend/tests/sandbox/micro/test_single_writer_position.py
Назначение: гейт этапа 2 ADR-O-458 — «двойная запись координат отсутствует».
    ProjectionEngine — вычислитель/верификатор (shadow-проекция), единственный
    писатель факта движения в реальный scene_state — SceneStateManager.apply_changes.
    Фиксирует устранение dual-rail PE-записи (ADR-O-204 S103) и живость SSM-веток
    (traversal NEW из proposal, гейт G1 activity, зеркало CommitmentRegistry,
    SLEEP_FIX идемпотентность реплея).
Зависимости: app.services.phases.traversal, app.services.scene_state_manager,
             app.services.event_compiler, app.services.equivalence_validator,
             app.services.action.commitment_registry
Основные сущности: TestSingleWriterPositionGate
Запуск: python -m pytest backend/tests/sandbox/micro/test_single_writer_position.py -v
"""

import math
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock, patch

import pytest

from app.domain.traversal_schema import TraversalProposal
from app.models.spatial_contracts import NodeRef, NodeRole, SpatialOverlay
from app.models.world_snapshot import build_snapshot
from app.services.action import commitment_registry as cr_module
from app.services.equivalence_validator import DriftClass, EquivalenceValidator
from app.services.event_compiler import EventCompiler
from app.services.phases.traversal import apply_with_shadow_observation
from app.services.scene_change import ChangeType, SceneChange
from app.services.scene_state_manager import SceneStateManager
from app.services.spatial.spatial_service import SpatialService


def _make_node(node_id: str, role: NodeRole, x: float, y: float) -> NodeRef:
    return NodeRef(node_id=node_id, role=role, x=x, y=y, zone_id="tavern", tags=[])


def _make_spatial_service() -> SpatialService:
    graph = {
        "tavern:main_hall": _make_node("tavern:main_hall", NodeRole.DEFAULT, 10.0, 5.0),
        "tavern:kitchen": _make_node("tavern:kitchen", NodeRole.DEFAULT, 30.0, 15.0),
    }
    connections = {
        "tavern:main_hall": ["tavern:kitchen"],
        "tavern:kitchen": ["tavern:main_hall"],
    }
    alias_map = {"main_hall": "tavern:main_hall", "kitchen": "tavern:kitchen"}
    return SpatialService(
        graph,
        connections,
        alias_map,
        SpatialOverlay(),
        location_id="tavern",
        boundary_map={},
    )


def _make_scene_state() -> dict:
    return {
        "location_id": "tavern",
        "tick": 100,
        "npc_positions": {
            "npc_1": {
                "local_position": {"x": 10.0, "y": 5.0},
                "position": "tavern:main_hall",
                "activity": "working",
                "location_id": "tavern",
            },
        },
        "active_traversals": {},
    }


def _make_proposal(npc_id: str = "npc_1") -> TraversalProposal:
    """Валидный proposal: planned_tick совпадает с tick изменения (stale-гейт SSM)."""
    _dist = math.hypot(30.0 - 10.0, 15.0 - 5.0)
    return TraversalProposal(
        npc_id=npc_id,
        source_node="tavern:main_hall",
        target_node="tavern:kitchen",
        path_waypoints=((10.0, 5.0), (30.0, 15.0)),
        distance=_dist,
        speed=2.0,
        duration_ticks=max(1, math.ceil(_dist / 2.0)),
        source_intent_id="intent_1",
        planned_tick=100,
        topology_version=0,
    )


def _make_change(npc_id: str = "npc_1", tick: int = 100) -> SceneChange:
    return SceneChange(
        type=ChangeType.NPC_POSITION,
        target=npc_id,
        field="position",
        value="tavern:kitchen",
        cause="semantic_relocation:schedule:eating",
        tick=tick,
        traversal_proposal=_make_proposal(npc_id),
    )


class _Orch:
    """Стаб оркестратора: реальные SSM/компилятор/валидатор, PE не подсоединён.

    Зачем: гейт этапа 2 фиксирует, что PE к реальной записи не подключается —
    ленивая инициализация `_projection_engine` устранена вместе с записью.
    """

    def __init__(self, svc: SpatialService) -> None:
        self._scene_manager = SceneStateManager()
        self._spatial_service = svc
        self._event_compiler = EventCompiler()
        self._equivalence_validator = EquivalenceValidator()
        self._drift_stats: dict = {"total_comparisons": 0}
        self._projection_engine = None

    def _log_drift_summary(self) -> None:
        # периодический отчёт — в гейт-тесте не нужен
        return None

    def _validate_shadow_vs_legacy(
        self,
        snapshot: Any,
        tick: int,
        npc_id: str,
        thick: Any,
        scene_state: dict,
        phase_label: str = "",
    ) -> None:
        # паритет с TickOrchestrator: делегация в phases/validation
        from app.services.phases.validation import validate_shadow_vs_legacy

        validate_shadow_vs_legacy(
            orchestrator=self,
            snapshot=snapshot,
            tick=tick,
            npc_id=npc_id,
            thick=thick,
            scene_state=scene_state,
            phase_label=phase_label,
        )


@pytest.fixture()
def commitment_flags():
    """Зеркала обязательств включены (прод-канон S203.1); восстановление после теста."""
    saved_enabled = cr_module.COMMITMENT_REGISTRY_ENABLED
    saved_ownership = getattr(cr_module, "S203_4_OWNERSHIP_MIRRORS", None)
    cr_module.COMMITMENT_REGISTRY_ENABLED = True
    cr_module.S203_4_OWNERSHIP_MIRRORS = True
    yield
    cr_module.COMMITMENT_REGISTRY_ENABLED = saved_enabled
    if saved_ownership is not None:
        cr_module.S203_4_OWNERSHIP_MIRRORS = saved_ownership


@pytest.fixture()
def spatial_factory_patch():
    """EventCompiler резолвит SpatialFactory (event_compiler:342–349) — патчим источник."""
    svc = _make_spatial_service()
    with patch("app.services.spatial.spatial_factory.SpatialFactory") as mock_factory:
        mock_factory.build_for_campaign = MagicMock(return_value=svc)
        yield svc


def _make_ctx(ss: dict, snapshot) -> SimpleNamespace:
    return SimpleNamespace(
        campaign_id="test",
        tick_number=100,
        scene_state=ss,
        tick_snapshot=snapshot,
    )


class TestSingleWriterPositionGate:
    """ADR-O-458 этап 2: один писатель факта движения, дрейфа расчёта нет."""

    def test_pe_not_wired_to_real_state(
        self, spatial_factory_patch, commitment_flags
    ) -> None:
        """Гейт: PE.apply не вызывается на реальный scene_state — запись только SSM."""
        svc = spatial_factory_patch
        ss = _make_scene_state()
        snapshot = build_snapshot(
            tick=100,
            campaign_id="test",
            location_id="tavern",
            spatial_service=svc,
            scene_state=ss,
            rng_seed=100,
        )
        orch = _Orch(svc)
        ctx = _make_ctx(ss, snapshot)

        applied = apply_with_shadow_observation(
            ctx, orch, [_make_change()], phase_label="GATE_TEST"
        )

        assert applied == 1, "SSM должен применить изменение как единственный писатель"
        assert (
            orch._projection_engine is None
        ), "ProjectionEngine не должен подключаться к реальной записи (этап 2 ADR-O-458)"

    def test_position_written_once_by_ssm(
        self, spatial_factory_patch, commitment_flags
    ) -> None:
        """Позиция = целевой узел, геометрия = узел цели, ровно одна запись."""
        svc = spatial_factory_patch
        ss = _make_scene_state()
        snapshot = build_snapshot(
            tick=100,
            campaign_id="test",
            location_id="tavern",
            spatial_service=svc,
            scene_state=ss,
            rng_seed=100,
        )
        orch = _Orch(svc)
        ctx = _make_ctx(ss, snapshot)

        apply_with_shadow_observation(ctx, orch, [_make_change()], phase_label="GATE_TEST")

        entry = ss["npc_positions"]["npc_1"]
        node = svc.get_node("tavern:kitchen")
        assert entry["position"] == "tavern:kitchen"
        assert entry["local_position"] == {"x": node.x, "y": node.y}

    def test_traversal_new_and_gates_live_in_ssm(
        self, spatial_factory_patch, commitment_flags
    ) -> None:
        """Traversal NEW, гейт G1 и зеркало обязательств — единственный путь SSM."""
        svc = spatial_factory_patch
        ss = _make_scene_state()
        snapshot = build_snapshot(
            tick=100,
            campaign_id="test",
            location_id="tavern",
            spatial_service=svc,
            scene_state=ss,
            rng_seed=100,
        )
        orch = _Orch(svc)
        ctx = _make_ctx(ss, snapshot)

        apply_with_shadow_observation(ctx, orch, [_make_change()], phase_label="GATE_TEST")

        traversal = ss["active_traversals"]["npc_1"]
        assert traversal["status"] == "MOVING", "SM создаёт транзит из proposal"
        # Гейт G1 (Д-7 фикс, вердикт Мастера 2026-12-28 — уточнение SLEEP-SLICE):
        # ярлык в пути = ФАКТ движения, не пустота («занят ничем» не бывает,
        # жизнь непрерывна §20.1). Прежний контракт гасил в "".
        assert (
            ss["npc_positions"]["npc_1"]["activity"] == "walking"
        ), "Гейт G1: ярлык = факт движения (Д-7)"
        assert (
            "npc_1" in ss.get("active_commitments", {})
        ), "Зеркало обязательств — единственный канал SSM (S203.1)"

    def test_deterministic_replay_idempotent(
        self, spatial_factory_patch, commitment_flags
    ) -> None:
        """Повторный вызов на том же тике: SLEEP_FIX сохраняет started_tick, позиция та же."""
        svc = spatial_factory_patch
        ss = _make_scene_state()
        snapshot = build_snapshot(
            tick=100,
            campaign_id="test",
            location_id="tavern",
            spatial_service=svc,
            scene_state=ss,
            rng_seed=100,
        )
        orch = _Orch(svc)
        ctx = _make_ctx(ss, snapshot)
        change = _make_change()

        apply_with_shadow_observation(ctx, orch, [change], phase_label="GATE_TEST")
        _trav_before = dict(ss["active_traversals"]["npc_1"])
        _pos_before = dict(ss["npc_positions"]["npc_1"])

        apply_with_shadow_observation(ctx, orch, [change], phase_label="GATE_TEST")

        assert ss["active_traversals"]["npc_1"]["started_tick"] == _trav_before["started_tick"]
        assert ss["npc_positions"]["npc_1"]["position"] == _pos_before["position"]
        assert ss["npc_positions"]["npc_1"]["local_position"] == _pos_before["local_position"]

    def test_no_structural_drift(
        self, spatial_factory_patch, commitment_flags
    ) -> None:
        """Расчёт PE (thick) эквивалентен факту SSM: дрейф C/D/E отсутствует."""
        svc = spatial_factory_patch
        ss = _make_scene_state()
        snapshot = build_snapshot(
            tick=100,
            campaign_id="test",
            location_id="tavern",
            spatial_service=svc,
            scene_state=ss,
            rng_seed=100,
        )
        orch = _Orch(svc)
        ctx = _make_ctx(ss, snapshot)

        apply_with_shadow_observation(ctx, orch, [_make_change()], phase_label="GATE_TEST")

        structural = {
            DriftClass.TOPOLOGICAL: orch._drift_stats.get("drift_C", 0),
            DriftClass.CAUSAL: orch._drift_stats.get("drift_D", 0),
            DriftClass.ONTOLOGICAL: orch._drift_stats.get("drift_E", 0),
        }
        assert all(
            v == 0 for v in structural.values()
        ), f"Структурный дрейф: {structural}"
