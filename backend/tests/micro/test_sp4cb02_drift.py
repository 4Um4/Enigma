# path: backend/tests/micro/test_sp4cb02_drift.py
# Назначение: SP-4C-B0.2 (A) — измерение РЕАЛЬНОГО физиологического дрейфа
#   через настоящий TickOrchestrator.execute() с 1/3/5 локациями.
#   Доказывает величину дефекта кратности: дельты BodyEngine применяются
#   N раз за мировой тик → fatigue/energy/hydration/nutrition изменяются
#   пропорционально числу сцен, а не игровому времени.
# Зависимости: app.services.tick_orchestrator, app.services.body.body_engine,
#   StateApplicator (реальный, не мок — по п. В вердикта).
# Основные сущности: test_drift_scales_with_scene_count.

from pathlib import Path
import tempfile
from typing import Any, Dict, List
from unittest.mock import MagicMock

import pytest

from app.services.body.body_engine import BodyEngine
from app.services.events.event_bus import EventBus
from app.services.memory.relationship_store import RelationshipStore
from app.services.npc.state_applicator import StateApplicator
from app.services.tick_orchestrator import TickOrchestrator


def _scene(loc_id: str, with_npc: bool) -> Dict[str, Any]:
    return {
        "location_id": loc_id,
        "tick": 0,
        "game_time_seconds": 0,
        "npc_positions": (
            {"npc": {"location_id": loc_id, "position": f"{loc_id}:node", "activity": "working", "visible": True}}
            if with_npc
            else {}
        ),
    }


def _npc() -> Dict[str, Any]:
    """NPC с чистой физиологией (BODY-значения как в проде, шкала 0-100)."""
    return {
        "id": "npc",
        "npc_id": "npc",
        "location_id": "loc_0",
        "tier": "major",  # major, чтобыLifeEngine-мок был одинаков; решает мок
        "life_status": "ALIVE",
        "activity": "working",  # load=0.5 → гарантированные ненулевые дельты
        "body_mass": 1.0,
        "velocity": (0.0, 0.0),
        "coupling_mode": "",
        "psyche": {"stress": 10.0},
        "body_state": {
            "life_status": "ALIVE",
            "current_hp": 100,
            "max_hp": 100,
            "energy": 100.0,
            "fatigue": 0.0,
            "hydration": 100.0,
            "nutrition": 100.0,
            "pain": 0.0,
            "blood_loss": 0.0,
            "shock_impulse": 0.0,
            "consciousness": 1.0,
            "injuries": [],
            "modifiers": {},
            "statuses": [],
        },
    }


def _run_tick(locations: int) -> tuple[Dict[str, float], List[Any]]:
    """Один мировой execute() с N локациями, реальный StateApplicator.
    Возвращает (финальные body-показатели, applied_deltas)."""
    scenes = {f"loc_{i}": _scene(f"loc_{i}", i == 0) for i in range(locations)}
    npc = _npc()
    manager = MagicMock()
    manager.get_scene_state.side_effect = lambda cid, loc: scenes.get(loc)
    manager.commit.return_value = 2

    orch = TickOrchestrator(scene_manager=manager, memory_manager=MagicMock(), event_bus=EventBus())
    # РЕАЛЬНЫЙ StateApplicator (п. В: применяются ли дельты повторно)
    td = Path(tempfile.mkdtemp(prefix="sp4cb02_"))
    applicator = StateApplicator(relationship_store=RelationshipStore(data_dir=str(td / "rel")))
    applied: List[Any] = []
    _orig_apply = applicator.apply_batch

    def _count_apply(deltas, npcs, cid, cause=None):
        applied.append(list(deltas))
        return _orig_apply(deltas, npcs, cid, cause=cause)

    applicator.apply_batch = _count_apply  # type: ignore[method-assign]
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
        campaign_id="sp4cb02",
        scene_state=scenes["loc_0"],
        tick_number=1,
        all_npcs_raw=[npc],
        active_location_id="loc_0",
        location_ids=list(scenes),
    )
    assert result.status == "ok", result.error
    # result.all_npcs_raw — копия ctx-списка ПОСЛЕДНЕЙ сцены (создаётся в
    # сборке TickResultDTO:876 по ссылке, но world_pass apply_batch заменяет
    # npc["body_state"] новым dict — читаем СПИСОК ИЗ РЕЗУЛЬТАТА, в нём
    # актуальный носитель после мирового прохода).
    final = getattr(result, "all_npcs_raw", []) or []
    assert final, "result.all_npcs_raw пуст"
    bs = final[0]["body_state"]
    return {
        "energy": float(bs["energy"]),
        "fatigue": float(bs["fatigue"]),
        "hydration": float(bs["hydration"]),
        "nutrition": float(bs["nutrition"]),
    }, applied


class TestDriftScalesWithScenes:
    """A: дрейф физиологии пропорционален числу сцен (дефект) или константен (норма).

    Baseline-математика BodyEngine (working, mass=1.0), за ОДИН проход:
        energy:    100.0 - 0.1·N    (recovery 0.3×0.5 - expenditure 0.5×0.5)
        fatigue:   0.0 + 0.075·N    (wear 0.25×0.5 - recovery 0.1×0.5)
        hydration: 100.0 - 0.3·N    (BASE_HYDRATION_LOSS 0.2 × (1+load))
        nutrition: 100.0 - 0.075·N  (BASE_NUTRITION_LOSS 0.05 × (1+0.5·0.5))
    где N — фактическое число физиологических проходов.
    """

    @pytest.mark.parametrize("locations", [1, 3, 5])
    def test_drift_is_scene_invariant(self, locations: int) -> None:
        vals, applied = _run_tick(locations)
        measured = vals["energy"]
        n_effective = (100.0 - measured) / 0.1  # сколько «проходов» списала энергия
        print(
            f"[B0.2] locations={locations}: {vals} | apply_batch вызовов={len(applied)} | "
            f"физиологических проходов={n_effective:.1f}"
        )
        # SP-4C-B0: дрейф физиологии НЕ зависит от числа сцен (инвариант времени мира)
        assert abs(vals["energy"] - 99.9) < 0.001, (
            f"Дрейф зависит от числа сцен: {locations} сцен → энергия {vals['energy']}, "
            f"физиологических проходов {n_effective:.1f} (нужно 1)"
        )
        assert abs(vals["fatigue"] - 0.075) < 0.001, f"fatigue зависит от сцен: {vals['fatigue']}"
        assert abs(vals["hydration"] - 99.7) < 0.001, f"hydration зависит от сцен: {vals['hydration']}"
        assert abs(vals["nutrition"] - 99.9375) < 0.001, f"nutrition зависит от сцен: {vals['nutrition']}"
