# path: backend/tests/micro/test_sp4d_acceptance.py
# Назначение: SP-4D — приёмочные сценарии §E ADR-O-465 в ЖИВОМ цикле
#   (run_world_pass: BodyEngine-снапшоты → Reserve Dynamics → debts_to_causes →
#   wellbeing → survival_mode_step). Закрывает пробел: SP-3 контур был спящим
#   (0 production-вызовов) — R не таял, долги не росли, θ(R) стоял на максимуме.
# Зависимости: pytest, run_world_pass, domain/body_reserve, BodyEngine.
# Основные сущности: TestE9WillNotBan (долг растёт, режим деградирует,
#   save/load), test_e8_recovery_stairway (выход по ступеням),
#   test_e7_two_causes_no_double_count (анти-двойной-учёт сквозной).

import sys
from pathlib import Path
from unittest.mock import MagicMock

import pytest

_BACKEND = Path(__file__).resolve().parents[2]
if str(_BACKEND) not in sys.path:
    sys.path.insert(0, str(_BACKEND))

from app.domain.body_reserve import debts_to_causes  # noqa: E402
from app.services.body.wellbeing_evaluator import evaluate_wellbeing  # noqa: E402
from app.services.phases.world_pass import RESERVE_DRAIN_SCALE, run_world_pass  # noqa: E402


def _npc(reserve: float = 1.0, activity: str = "working", coupling: str = "") -> dict:
    return {
        "id": "orm", "npc_id": "orm", "location_id": "loc_0", "tier": "major",
        "life_status": "ALIVE", "activity": activity, "body_mass": 1.0,
        "velocity": (0.0, 0.0), "coupling_mode": coupling, "psyche": {"stress": 10.0},
        "body_state": {
            "life_status": "ALIVE", "current_hp": 100, "max_hp": 100,
            "energy": 100.0, "fatigue": 0.0, "hydration": 100.0, "nutrition": 100.0,
            "pain": 0.0, "blood_loss": 0.0, "shock_impulse": 0.0, "consciousness": 1.0,
            "injuries": [], "modifiers": {}, "statuses": [],
            "reserve": {"value": reserve, "history": []},
        },
    }


def _orchestrator():
    orch = MagicMock()
    orch._idle_handlers = []
    orch._state_applicator = None
    orch.l1_chronicle = None
    return orch


def _run_passes(npc: dict, ticks: int, *, scene_activity: str | None = None):
    """Прогнать N мировых проходов по одному NPC (режим времени — мировые тики)."""
    scenes = {"loc_0": {"npc_positions": {"orm": {"activity": scene_activity or npc.get("activity", "")}}}}
    orch = _orchestrator()
    for t in range(1, ticks + 1):
        run_world_pass(
            orch, campaign_id="sp4d", tick_number=t,
            all_npcs_raw=[npc], game_time_seconds=t * 60.0, scene_states=scenes,
        )
    return npc


class TestE9WillNotBan:
    """§E-9: NPC сознательно продолжает опасную деятельность — последствия
    наступают причинно (долг растёт), воля не запрещена."""

    def test_work_at_low_reserve_accrues_debt_and_degrades_mode(self) -> None:
        """Истощённый NPC (R=0.15) работает: резерв тает → перелив в долг →
        P растёт → θ(R=0)=0.05 низкий → вход в не-NORMAL режим. Это §E-3+§E-9.
        Калибровка: working 0.00075 R/тик → исчерпание на ~200 тике, долг 0.5
        (порог p≥θ) на ~867 тике."""
        npc = _npc(reserve=0.15)
        _run_passes(npc, ticks=900)
        bs = npc["body_state"]
        # Резерв истощён до нуля, недостача ушла в ДОЛГ (не исчезла в клэмпе).
        rsv = bs.get("reserve", {})
        assert float(rsv.get("value", 1.0)) <= 0.001, rsv
        debts = [d for d in bs.get("recovery_debts", []) if not d.get("settled")]
        assert debts, "перелив нагрузки не попал в recovery_debts"
        assert sum(float(d["amount"]) for d in debts) > 0.0
        # Проекция причин видит долг: P > 0 (wellbeing не слеп к истощению).
        causes = debts_to_causes(bs)
        assert causes, "debts_to_causes не проецирует долг"
        report = evaluate_wellbeing(causes, 0.0)
        assert report.p > 0.0
        # Режим деградировал по машине (не ветом — физиологией): при debt≥0.5
        # накопленный P ≥ θ(R=0)=0.05 → не-NORMAL. Тело, не запрет воли.
        mode = bs.get("survival_mode", {}).get("mode")
        assert mode in {"strained", "survival", "critical"}, mode
        # work_pass история: сцена не дублировала нагрузку (единственный проход).

    def test_debt_and_reserve_survive_sqlite_round_trip(self) -> None:
        """§E-9 persistence: долг/резерв/режим переживают atomic_commit → load."""
        import tempfile
        from pathlib import Path

        from app.services.state.sqlite_persistence_adapter import SqlitePersistenceAdapter

        npc = _npc(reserve=0.15)
        _run_passes(npc, ticks=900)
        bs = npc["body_state"]
        assert bs.get("recovery_debts"), "долг не накопился за смену"
        with tempfile.TemporaryDirectory() as td:
            adapter = SqlitePersistenceAdapter(Path(td) / "state.db")
            adapter.atomic_commit_all(campaign_id="sp4d", all_scenes={}, npc_states=[npc])
            adapter2 = SqlitePersistenceAdapter(Path(td) / "state.db")
            loaded = adapter2.load_npc_runtime("sp4d")
            lb = next(n for n in loaded if n.get("npc_id") == "orm")["body_state"]
            # Долги и резерв — носитель body_state, перезаписан честно.
            assert lb.get("recovery_debts") == bs.get("recovery_debts")
            assert abs(float(lb["reserve"]["value"]) - float(bs["reserve"]["value"])) < 0.001
            assert lb.get("survival_mode", {}).get("mode") == bs.get("survival_mode", {}).get("mode")
            adapter.close()
            adapter2.close()

    def test_work_drain_rate_matches_calibration(self) -> None:
        """📐 калибровка: working (load 0.5) за 1 тик списывает 0.5×0.0015=
        0.00075 R; 10 тиков от R=1.0 → 1.0−0.0075."""
        npc = _npc(reserve=1.0)
        _run_passes(npc, ticks=10)
        expected = round(1.0 - 10 * 0.5 * RESERVE_DRAIN_SCALE, 6)
        actual = float(npc["body_state"]["reserve"]["value"])
        assert abs(actual - expected) < 0.001, (actual, expected)


class TestE8RecoveryStairway:
    """§E-8: восстановление после истощения — выход по ступеням, не проскоком."""

    def test_rest_repays_debt_and_reserve_recovers(self) -> None:
        """После работы на истощении: отдых (idle) гасит exertion-долг по
        каналу 'rest', резерв восстанавливается — debt_to_causes P падает."""
        npc = _npc(reserve=0.15)
        _run_passes(npc, ticks=900)  # истощение + долг (см. §E-9a)
        bs = npc["body_state"]
        debts_before = sum(float(d["amount"]) for d in bs.get("recovery_debts", []) if not d.get("settled"))
        assert debts_before > 0.0

        npc["activity"] = ""  # покой: нагрузка 0 → rest-канал открыт
        _run_passes(npc, ticks=100)
        debts_after = sum(float(d["amount"]) for d in bs.get("recovery_debts", []) if not d.get("settled"))
        assert debts_after < debts_before, "rest-канал не гасит exertion-долг"
        assert float(bs["reserve"]["value"]) > 0.0, "покой не восстанавливает резерв"

    def test_mode_exits_one_step_at_a_time(self) -> None:
        """Выход из CRITICAL/SURVIVAL — по одной ступени за переход (§B.2):
        в истории режимов нет прыжков вниз через ступень."""
        npc = _npc(reserve=0.15)
        _run_passes(npc, ticks=900)
        npc["activity"] = ""
        _run_passes(npc, ticks=300)
        history = npc["body_state"].get("survival_mode", {}).get("history", [])
        order = ["normal", "strained", "survival", "critical"]
        for prev, cur in zip(history, history[1:]):
            f, t = prev["to"], cur["to"]
            if order.index(f) > order.index(t):  # движение вниз
                assert order.index(f) - order.index(t) == 1, (f, t)


class TestE7TwoCausesNoDoubleCount:
    """§E-7: две независимые причины — P насыщается, не суммируется (сквозной)."""

    def test_exertion_plus_dehydration_less_than_sum(self) -> None:
        npc = _npc(reserve=0.2)
        _run_passes(npc, ticks=900)
        bs = npc["body_state"]
        # Вторая независимая причина: обезвоживание (pre-seed как факт тела).
        bs.setdefault("recovery_debts", []).append({
            "debt_id": "debt_dehydration_1", "kind": "dehydration", "amount": 0.4,
            "created_game_time": 0.0, "cause_id": "thirst", "settled": False,
        })
        causes = debts_to_causes(bs)
        kinds = {c.cause_id for c in causes}
        assert len(causes) >= 2, kinds
        report = evaluate_wellbeing(causes, 0.0)
        raw_sum = sum(c.urgency * 0.5 + c.functional_impairment * 0.3 + c.immediate_life_threat * 0.2 for c in causes)
        assert report.p > 0.0
        assert report.p < raw_sum, "насыщающий агрегатор не работает (P == сумме)"


class TestECriticalPath:
    """§E-4: кровопотеря ≥ 0.5 — CRITICAL НЕМЕДЛЕННО (сквозной world pass)."""

    def test_blood_loss_critical_immediate(self) -> None:
        npc = _npc(reserve=1.0)
        npc["body_state"]["blood_loss"] = 0.55
        _run_passes(npc, ticks=1)
        assert npc["body_state"]["survival_mode"]["mode"] == "critical"
