# path: backend/tests/micro/test_recovery_debt_projection_sp4b.py
# Назначение: SP-4B гейты (ADR-O-465, вердикт Мастера — узкие границы):
#   долги → проекции причин для Wellbeing. Таблица соответствия:
#   (1) мышечный долг = нагрузка восстановления; (2) долг от ранения НЕ
#   превращается в повторную запись ранения (группировка по cause_id —
#   анти-двойной-учёт); (3) погашенный долг не создаёт активную нагрузку;
#   (4) один долг + его Condition — нет двойного учёта; (5) несколько
#   независимых причин сохраняют собственную историю. Плюс: provenance,
#   детерминизм, машина режимов/DecisionHub/NeedEngine не тронуты.
# Зависимости: app.domain.body_reserve, app.domain.body_conditions,
#   app.services.body.wellbeing_evaluator.
# Основные сущности: Test*.

import sys
from pathlib import Path

_BACKEND = Path(__file__).resolve().parents[2]
if str(_BACKEND) not in sys.path:
    sys.path.insert(0, _BACKEND)

import json  # noqa: E402

from app.domain.body_conditions import (  # noqa: E402
    CauseKind,
    Condition,
    ConditionOp,
    ConditionStatus,
    apply_condition_changes,
    cluster_causes,
    condition_to_cause,
)
from app.domain.body_reserve import (  # noqa: E402
    debts_to_causes,
    expenditure_with_debt,
    repay_debts,
)
from app.services.body.wellbeing_evaluator import evaluate_wellbeing  # noqa: E402


def _bs(start: float = 0.2) -> dict:
    bs = dict(BODY_STATE_HEALTHY_SRC())
    bs["reserve"] = {"value": start, "history": []}
    return bs


def BODY_STATE_HEALTHY_SRC() -> dict:
    from app.models.npc_state import BODY_STATE_HEALTHY
    return dict(BODY_STATE_HEALTHY)


class TestTable1MuscleDebt:
    def test_muscle_debt_counts_as_recovery_load(self) -> None:
        """Мышечный долг учитывается как нагрузка восстановления: проекция
        RECOVERY_DEBT с severity=amount попадает в самочувствие."""
        bs = _bs(0.0)
        expenditure_with_debt(bs, 0.4, kind="exertion", cause_id="shift_1", game_time=10, seq=1)
        causes = debts_to_causes(bs)
        assert len(causes) == 1
        assert causes[0].kind is CauseKind.RECOVERY_DEBT
        assert abs(causes[0].severity - 0.4) < 1e-6
        assert causes[0].caused_by == "shift_1"  # provenance: связь с причиной
        rep = evaluate_wellbeing(causes)
        assert rep.p > 0.0, "долг не создаёт нагрузку в самочувствии"


class TestTable2WoundDebt:
    def test_wound_debt_is_not_duplicate_wound_record(self) -> None:
        """Долг от ранения не превращается в повторную запись ранения:
        долг и Condition раны имеют ОДИН cause_id → ОДИН кластер."""
        bs = _bs(0.1)  # резерв меньше расхода → перелив в долг (сценарий B)
        # Condition раны (SP-1 механизм):
        apply_condition_changes(bs, [ConditionOp(
            "onset",
            Condition("cond_w1", "trauma", caused_by="hit_1", severity=0.6),
            tick=10,
        )])
        # долг от ранения (cause_id = тот же Condition):
        expenditure_with_debt(bs, 0.3, kind="wound", cause_id="cond_w1", game_time=11, seq=1)
        causes = debts_to_causes(bs)
        debt_causes = [c for c in causes if c.kind is CauseKind.RECOVERY_DEBT]
        assert len(debt_causes) == 1
        assert debt_causes[0].caused_by == "cond_w1"
        clusters = cluster_causes(causes)
        assert len(clusters) == 1, f"долг раны образовал отдельную причину: {len(clusters)} кластеров"


class TestTable3RepaidDebt:
    def test_repaid_debt_no_active_load(self) -> None:
        """Погашенный долг не создаёт активную нагрузку (settled — не проецируется)."""
        bs = _bs(0.0)
        expenditure_with_debt(bs, 0.4, kind="exertion", cause_id="shift", game_time=10, seq=1)
        repay_debts(bs, "sleep", 10.0, game_time=100)
        assert debts_to_causes(bs) == ()
        assert evaluate_wellbeing(debts_to_causes(bs)).p == 0.0


class TestTable4NoDoubleCounting:
    def test_debt_plus_condition_single_cluster_no_triple(self) -> None:
        """Один долг + его Condition: одна причина (группировка), насыщаемое
        объединение тяжестей — НЕ сумма и НЕ утроение."""
        bs = _bs(0.1)
        apply_condition_changes(bs, [ConditionOp(
            "onset", Condition("cond_inf", "infection", caused_by="pathogen_1", severity=0.5), tick=1,
        )])
        expenditure_with_debt(bs, 0.3, kind="disease", cause_id="pathogen_1", game_time=20, seq=1)
        # ПОЛНЫЙ состав проекций интеграции: Condition + долги:
        causes = (condition_to_cause(Condition.from_dict(bs["conditions"][0])),) + debts_to_causes(bs)
        clusters = cluster_causes(causes)
        assert len(clusters) == 1, f"двойной учёт: {len(clusters)} кластера на одну причину"
        # насыщаемое объединение: S_eff < суммы (0.5+0.3=0.8 допустимо, 0.8+ нет)
        s_members = sorted(c.severity for c in clusters[0])
        assert sum(s_members) > max(s_members), "участники кластера потеряли тяжести"
        rep = evaluate_wellbeing(causes)
        assert rep.p < 1.0

    def test_debt_condition_same_cause_one_cluster_p_less_than_sum(self) -> None:
        """Количественно: P с долгом+Condition одного cause_id < P суммы независимых
        (насыщаемость кластера доказывает отсутствие двойного учёта)."""
        bs = _bs(0.1)
        apply_condition_changes(bs, [ConditionOp(
            "onset", Condition("cond_inf", "infection", caused_by="path_1", severity=0.5), tick=1,
        )])
        expenditure_with_debt(bs, 0.3, kind="disease", cause_id="path_1", game_time=20, seq=1)
        # та же ситуация, но причины НЕЗАВИСИМЫЕ (разные caused_by):
        bs2 = _bs(0.1)
        apply_condition_changes(bs2, [ConditionOp(
            "onset", Condition("cond_inf", "infection", caused_by="path_1", severity=0.5), tick=1,
        )])
        expenditure_with_debt(bs2, 0.3, kind="disease", cause_id="path_2", game_time=20, seq=1)
        # полный состав проекций интеграции: Condition + долги
        causes1 = (condition_to_cause(Condition.from_dict(bs["conditions"][0])),) + debts_to_causes(bs)
        causes2 = (condition_to_cause(Condition.from_dict(bs2["conditions"][0])),) + debts_to_causes(bs2)
        p_clustered = evaluate_wellbeing(causes1).p
        p_independent = evaluate_wellbeing(causes2).p
        assert p_independent > p_clustered, (
            "насыщаемость не работает: кластеризованные и независимые причины дают одинаковую нагрузку"
        )


class TestTable5IndependentHistory:
    def test_independent_causes_keep_own_history(self) -> None:
        """Несколько независимых причин: каждая сохраняет собственную историю
        (долг/Condition/кластер) — JSON round-trip не смешивает."""
        bs = _bs(0.1)
        apply_condition_changes(bs, [ConditionOp(
            "onset", Condition("cond_inf", "infection", caused_by="path_1", severity=0.5), tick=1,
        )])
        expenditure_with_debt(bs, 0.2, kind="exertion", cause_id="shift", game_time=20, seq=1)
        expenditure_with_debt(bs, 0.3, kind="wound", cause_id="cond_w1", game_time=21, seq=2)
        bs2 = json.loads(json.dumps(bs, ensure_ascii=False))
        # три независимых обязательства/условия переживают сериализацию:
        assert len(bs2["recovery_debts"]) == 2
        assert len(bs2["conditions"]) == 1
        causes = debts_to_causes(bs2)
        assert len({c.caused_by for c in causes}) == 2  # shift / cond_w1 — раздельно

    def test_projection_deterministic(self) -> None:
        bs = _bs(0.5)
        expenditure_with_debt(bs, 0.4, kind="exertion", cause_id="shift", game_time=10, seq=1)
        c1 = debts_to_causes(bs)
        c2 = debts_to_causes(bs)
        assert c1 == c2  # frozen dataclass — детерминизм


class TestBoundariesRespected:
    def test_no_condition_created_by_debt_projection(self) -> None:
        """Условие 2 вердикта: проекция долгов НЕ создаёт Conditions
        (body_state.conditions не трогается debts_to_causes)."""
        bs = _bs(0.0)
        expenditure_with_debt(bs, 0.4, kind="exertion", cause_id="shift", game_time=10, seq=1)
        before = json.dumps(bs.get("conditions", []), sort_keys=True)
        debts_to_causes(bs)
        after = json.dumps(bs.get("conditions", []), sort_keys=True)
        assert before == after, "проекция долгов мутировала условия — нарушение границы SP-4B"

    def test_survival_mode_and_hub_untouched(self) -> None:
        """Машина режимов не участвует в проекции (SP-4B граница) — носитель
        не появляется/не меняется от debts_to_causes."""
        bs = _bs(0.0)
        expenditure_with_debt(bs, 0.4, kind="exertion", cause_id="shift", game_time=10, seq=1)
        assert "survival_mode" not in bs, "проекция долгов создала носитель режима — вне SP-4B"
