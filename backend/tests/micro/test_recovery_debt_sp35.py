# path: backend/tests/micro/test_recovery_debt_sp35.py
# Назначение: SP-3.5 гейты (ADR-O-462 §13.4, вердикт Мастера — вариант B):
#   Recovery Debt — долговые обязательства с происхождением; каналы погашения
#   раздельные (сон не лечит рану/инфекцию; лекарство не восстанавливает мышцы;
#   лёгкая работа не ускоряет заживление); общий долг — производное (не хранилище);
#   расход сверх резерва уходит в долг (нет плато-иммунитета SP-3.5);
#   settled-записи сохраняются; детерминизм; single-writer гейт.
# Зависимости: app.domain.body_reserve.
# Основные сущности: Test*.

import sys
from pathlib import Path

_BACKEND = Path(__file__).resolve().parents[2]
if str(_BACKEND) not in sys.path:
    sys.path.insert(0, _BACKEND)

import json  # noqa: E402
import subprocess  # noqa: E402

import pytest  # noqa: E402

from app.domain.body_reserve import (  # noqa: E402
    RecoveryDebt,
    debt_exceeds_threshold,
    expenditure_with_debt,
    repay_debts,
    total_recovery_debt,
)
from app.models.npc_state import BODY_STATE_HEALTHY  # noqa: E402


def _bs(start: float = 1.0) -> dict:
    bs = dict(BODY_STATE_HEALTHY)
    bs["reserve"] = {"value": start, "history": []}
    return bs


class TestDebtCreation:
    def test_overflow_goes_to_debt_not_vanish(self) -> None:
        """SP-3.5 ключ: расход сверх резерва уходит в ДОЛГ (не исчезает в клэмпе —
        нет плато-иммунитета к перегрузке)."""
        bs = _bs(0.1)
        spent, overflow = expenditure_with_debt(bs, 0.5, kind="exertion", cause_id="mine_shift", game_time=100, seq=1)
        assert abs(spent - 0.1) < 1e-6 and abs(overflow - 0.4) < 1e-6
        assert abs(total_recovery_debt(bs) - 0.4) < 1e-6
        assert bs["reserve"]["value"] == 0.0  # резерв честно на дне

    def test_same_cause_accrues_same_obligation(self) -> None:
        """Одно обязательство — один процесс: повторная нагрузка той же причины
        наращивает существующий долг (не плодит записи)."""
        bs = _bs(0.0)
        expenditure_with_debt(bs, 0.2, kind="exertion", cause_id="shift_1", game_time=10, seq=1)
        expenditure_with_debt(bs, 0.3, kind="exertion", cause_id="shift_1", game_time=20, seq=2)
        open_debts = [d for d in bs["recovery_debts"] if not d["settled"]]
        assert len(open_debts) == 1
        assert abs(open_debts[0]["amount"] - 0.5) < 1e-6

    def test_different_causes_separate_obligations(self) -> None:
        """Вариант B: разные причины = разные долги (работа ≠ рана ≠ болезнь)."""
        bs = _bs(0.0)
        expenditure_with_debt(bs, 0.2, kind="exertion", cause_id="shift", game_time=10, seq=1)
        expenditure_with_debt(bs, 0.3, kind="wound", cause_id="cond_w1", game_time=11, seq=2)
        expenditure_with_debt(bs, 0.1, kind="disease", cause_id="cond_i1", game_time=12, seq=3)
        assert len([d for d in bs["recovery_debts"] if not d["settled"]]) == 3


class TestRepayChannels:
    def test_sleep_repays_exertion_not_wound(self) -> None:
        """§13.4: сон гасит мышечный долг, НЕ лечит рану («сон не лечит инфекцию»)."""
        bs = _bs(0.0)
        expenditure_with_debt(bs, 0.3, kind="exertion", cause_id="shift", game_time=10, seq=1)
        expenditure_with_debt(bs, 0.5, kind="wound", cause_id="cond_w1", game_time=11, seq=2)
        paid = repay_debts(bs, "sleep", 10.0, game_time=100)
        assert abs(paid - 0.3) < 1e-6  # погасил только мышечный долг
        left = [d for d in bs["recovery_debts"] if not d["settled"]]
        assert len(left) == 1 and left[0]["kind"] == "wound"

    def test_treatment_repays_wound_disease_not_exertion(self) -> None:
        """Лекарство не восстанавливает мышцы мгновенно (канон §13.4)."""
        bs = _bs(0.0)
        expenditure_with_debt(bs, 0.4, kind="exertion", cause_id="shift", game_time=10, seq=1)
        expenditure_with_debt(bs, 0.2, kind="wound", cause_id="cond_w1", game_time=11, seq=2)
        paid = repay_debts(bs, "treatment", 10.0, game_time=100)
        assert abs(paid - 0.2) < 1e-6
        assert [d["kind"] for d in bs["recovery_debts"] if not d["settled"]] == ["exertion"]

    def test_light_activity_helps_muscles_not_wound(self) -> None:
        """Лёгкая активность помогает после обычной нагрузки, но НЕ ускоряет
        магически заживление раны (вердикт §13.4)."""
        bs = _bs(0.0)
        expenditure_with_debt(bs, 0.2, kind="exertion", cause_id="shift", game_time=10, seq=1)
        expenditure_with_debt(bs, 0.3, kind="wound", cause_id="cond_w1", game_time=11, seq=2)
        paid = repay_debts(bs, "light_activity", 10.0, game_time=100)
        assert abs(paid - 0.2) < 1e-6
        assert [d["kind"] for d in bs["recovery_debts"] if not d["settled"]] == ["wound"]

    def test_fifo_repay_order_deterministic(self) -> None:
        """Погашение — по старшинству долга (FIFO), без случайности/порядка dict."""
        bs = _bs(0.0)
        expenditure_with_debt(bs, 0.3, kind="exertion", cause_id="shift_old", game_time=10, seq=1)
        expenditure_with_debt(bs, 0.5, kind="exertion", cause_id="shift_new", game_time=50, seq=2)
        paid = repay_debts(bs, "sleep", 0.4, game_time=100)
        assert abs(paid - 0.4) < 1e-6
        states = {d["cause_id"]: (d["amount"], d["settled"]) for d in bs["recovery_debts"]}
        assert states["shift_old"][1] is True and abs(states["shift_old"][0]) < 1e-9
        assert abs(states["shift_new"][0] - 0.4) < 1e-6  # остаток нового долга


class TestDerivedTotalAndThreshold:
    def test_total_is_derived_not_stored(self) -> None:
        """Общий показатель — производное представление: суммарное поле НЕ
        хранится ни в body_state, ни в записях долгов (второго источника
        истины нет — §13.4)."""
        bs = _bs(0.5)
        expenditure_with_debt(bs, 1.2, kind="exertion", cause_id="s", game_time=1, seq=1)
        assert "total" not in bs and "total_debt" not in bs
        assert all(
            k not in d for d in bs["recovery_debts"] for k in ("total", "total_debt", "sum")
        )
        assert abs(total_recovery_debt(bs) - 0.7) < 1e-6

    def test_threshold_detector_for_condition(self) -> None:
        """Condition = f(Debt, FI, Profile): детектор порога — параметр профиля;
        создание Condition — решение вызывающего (не здесь)."""
        bs = _bs(0.0)
        expenditure_with_debt(bs, 1.5, kind="overexertion", cause_id="chronic", game_time=1, seq=1)
        assert debt_exceeds_threshold(bs, "overexertion", threshold=1.0) is True
        assert debt_exceeds_threshold(bs, "overexertion", threshold=2.0) is False
        assert debt_exceeds_threshold(bs, "wound", threshold=0.1) is False  # чужой вид — не считается


class TestPersistenceAndHistory:
    def test_settled_records_survive(self) -> None:
        """Погашенные долги НЕ стираются (история организма/биография)."""
        bs = _bs(0.0)
        expenditure_with_debt(bs, 0.3, kind="exertion", cause_id="s1", game_time=10, seq=1)
        repay_debts(bs, "sleep", 1.0, game_time=100)
        assert len(bs["recovery_debts"]) == 1
        assert bs["recovery_debts"][0]["settled"] is True
        assert total_recovery_debt(bs) == 0.0

    def test_round_trip_and_determinism(self) -> None:
        """JSON round-trip + одинаковые входы → идентичное состояние (без RNG)."""
        def _run() -> str:
            bs = _bs(0.5)
            expenditure_with_debt(bs, 0.9, kind="exertion", cause_id="s", game_time=10, seq=1)
            expenditure_with_debt(bs, 0.2, kind="disease", cause_id="ci", game_time=12, seq=2)
            repay_debts(bs, "sleep", 0.2, game_time=50)
            return json.dumps(bs, sort_keys=True, ensure_ascii=False)
        once = json.loads(_run())
        twice = json.loads(_run())
        assert once == twice
        debts = [RecoveryDebt.from_dict(d) for d in once["recovery_debts"]]
        assert debts[0].debt_id.startswith("debt_")

    def test_single_writer_gate(self) -> None:
        """Единственный писатель recovery_debts — body_reserve.py (grep по прод-коду).

        SP-4D: world_pass — READ-ONLY консьюмер (перечисляет долги для repay по
        каналам через repay_debts — запись остаётся внутри домена); AST-гейт
        запрещает world_pass писать subscript recovery_debts напрямую."""
        out = subprocess.run(
            ["git", "grep", "-l", "recovery_debts", "--", "backend/app"],
            cwd=_BACKEND.parent, capture_output=True, text=True,
        ).stdout.splitlines()
        allowed = {
            "backend/app/domain/body_reserve.py",
            "backend/app/services/phases/world_pass.py",
            # causality_manifest — декларация контракта (CONSUMER-GAP), не код.
            "backend/app/models/causality_manifest.py",
        }
        strays = [f for f in out if f not in allowed]
        assert not strays, f"писатели recovery_debts ВНЕ механизма: {strays}"
        import ast

        source = (_BACKEND / "app/services/phases/world_pass.py").read_text(encoding="utf-8")
        writes = [node for node in ast.walk(ast.parse(source))
                  if isinstance(node, ast.Subscript) and isinstance(node.ctx, (ast.Store, ast.Del))
                  and isinstance(node.slice, ast.Constant) and node.slice.value == "recovery_debts"]
        assert not writes, "world_pass напрямую пишет recovery_debts"

    def test_no_will_api(self) -> None:
        """Воля не стирает долг: в домене нет API произвольного обнуления долга
        (только accrue через expenditure / repay через каналы) — канон
        CAN≠WANT≠INTEND≠ATTEMPT≠SUCCESS."""
        import inspect

        from app.domain import body_reserve as mod
        public = [n for n, f in vars(mod).items() if callable(f) and not n.startswith("_")]
        assert not any("will" in n.lower() or "force" in n.lower() or "reset" in n.lower() for n in public), (
            f"недопустимый API влияния воли на долг: {public}"
        )
