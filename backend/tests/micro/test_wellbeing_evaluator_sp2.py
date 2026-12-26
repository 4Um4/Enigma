# path: backend/tests/micro/test_wellbeing_evaluator_sp2.py
# Назначение: SP-2 гейты (ADR-O-462 §12, вердикт Мастера APPROVED WITH
#   CLARIFICATIONS): (1) вклад на корневой причине — проявления усиливают
#   тяжесть, не создают вкладов (сцена Г-ядро); (2) P насыщаем (5 причин ≠ 5×);
#   (3) Danger — независимый канал: катастрофа не прячется в среднем (У1);
#   (4) критерий CRITICAL (danger ≥ 0.8 / кровь ≥ 0.5 = 50% объёма);
#   (5) исторические маркеры не греют P; (6) детерминизм; (7) границы.
# Зависимости: app.domain.body_conditions, app.services.body.wellbeing_evaluator.
# Основные сущности: Test*.

import sys
from pathlib import Path

_BACKEND = Path(__file__).resolve().parents[2]
if str(_BACKEND) not in sys.path:
    sys.path.insert(0, _BACKEND)

from app.domain.body_conditions import CauseKind, PhysiologicalCause  # noqa: E402
from app.services.body.wellbeing_evaluator import evaluate_wellbeing  # noqa: E402


def _cause(cid: str, caused_by: str | None, *, s: float = 0.0, u: float = 0.0,
           f: float = 0.0, d: float = 0.0, kind: CauseKind = CauseKind.CONDITION) -> PhysiologicalCause:
    return PhysiologicalCause(
        cause_id=cid, kind=kind, severity=s, urgency=u,
        functional_impairment=f, immediate_life_threat=d, caused_by=caused_by,
    )


class TestRootCauseContribution:
    def test_manifestations_boost_root_not_add_contributions(self) -> None:
        """Сцена Г-ядро: инфекция + жар + слабость (один caused_by) = ОДИН вклад
        в P; тяжесть корня усиливается насыщаемо (1−∏(1−S)), не суммируется."""
        root = _cause("cond_inf", "pathogen_1", s=0.6, u=0.6, f=0.5, d=0.5)
        fever = _cause("cond_fev", "pathogen_1", s=0.3)
        weakness = _cause("cond_wk", "pathogen_1", s=0.3)
        rep = evaluate_wellbeing((root, fever, weakness))
        assert len(rep.root_contributions) == 1, "проявления одной причины не создают самостоятельных вкладов"
        # S_eff = 1−(0.4×0.7×0.7) = 0.804 (усиление корня 0.6, не сумма 1.2);
        # p_i = S_eff × (0.5·0.6 + 0.3·0.5 + 0.2·0.5) = 0.804×0.55 ≈ 0.442;
        # голый корень без проявлений дал бы 0.6×0.55 = 0.33 → проявления усилили,
        # наивная сумма (1.2×0.55 = 0.66) — нет.
        name, p_i = rep.root_contributions[0]
        assert name == "pathogen_1"
        assert 0.33 < p_i < 0.66, f"вклад корня не насыщаемо-усиленный: {p_i}"

    def test_two_independent_causes_two_contributions(self) -> None:
        """Перелом + инфекция = две независимые причины (У4 §12.5)."""
        fracture = _cause("cond_frac", "fall_1", s=0.7, f=0.8)
        infection = _cause("cond_inf", "pathogen_1", s=0.6, u=0.6)
        rep = evaluate_wellbeing((fracture, infection))
        assert len(rep.root_contributions) == 2
        assert dict(rep.root_contributions).keys() == {"fall_1", "pathogen_1"}

    def test_saturation_five_causes(self) -> None:
        """P насыщаем: пять средних причин ≠ пятикратная тяжесть (P < 5×max p_i и < 1)."""
        causes = tuple(
            _cause(f"cond_{i}", f"root_{i}", s=0.2, u=0.3, f=0.2, d=0.1) for i in range(5)
        )
        rep = evaluate_wellbeing(causes)
        # одиночный вклад ≈ 0.2×(0.15+0.06+0.02)=0.046; насыщенный 5-кратный P < 0.25
        assert rep.p < 0.25, f"агрегация не насыщаема: P={rep.p}"
        assert rep.p < 1.0


class TestDangerChannel:
    def test_catastrophe_not_hidden_in_average(self) -> None:
        """У1: тяжёлое кровотечение — единственная причина; её вклад в P мал,
        но Danger-канал обязан показать катастрофу (не прятать в среднем)."""
        bleeding = _cause("cond_bl", None, s=0.3, u=0.9, f=0.3, d=0.95)
        rep = evaluate_wellbeing((bleeding,))
        assert rep.danger == 0.95
        assert rep.critical_reason, "критическая опасность не сработала через P — канал Danger сломан"

    def test_critical_direct_by_danger(self) -> None:
        """В1: CRITICAL пробивает напрямую по Danger ≥ 0.8, независимо от P."""
        moderate = _cause("cond_m", None, s=0.15, u=0.2, f=0.1, d=0.85)
        rep = evaluate_wellbeing((moderate,))
        assert rep.p < 0.3, "тест должен строиться на МАЛОМ P (иначе проверка пуста)"
        assert rep.critical_reason == "danger>=0.8"

    def test_critical_by_blood_loss_semantics(self) -> None:
        """У6: blood_loss ≥ 0.5 = потеря 50% расчётного объёма крови."""
        mild = _cause("cond_m", None, s=0.1, u=0.2, f=0.1, d=0.2)
        assert evaluate_wellbeing((mild,), blood_loss=0.49).critical_reason == ""
        assert "blood_loss" in evaluate_wellbeing((mild,), blood_loss=0.5).critical_reason

    def test_no_catastrophe_no_critical(self) -> None:
        """Обычная нагрузка: P работает, CRITICAL-канал молчит."""
        cold = _cause("cond_c", "chill_1", s=0.3, u=0.4, f=0.2, d=0.1)
        rep = evaluate_wellbeing((cold,))
        assert rep.p > 0.0
        assert rep.critical_reason == "" and rep.danger < 0.8


class TestHistoryAndDeterminism:
    def test_historical_markers_do_not_heat_p(self) -> None:
        """Запрет §7.1: зажившая травма (S=0) и trauma_marker-проекции не греют P."""
        healed = _cause("cond_old", None, s=0.0, u=0.0, f=0.0, d=0.0)
        marker = _cause("marker:will_broken", None, kind=CauseKind.TRAUMA_MARKER)
        rep = evaluate_wellbeing((healed, marker))
        assert rep.p == 0.0 and rep.danger == 0.0

    def test_deterministic_replay(self) -> None:
        causes = tuple(
            _cause(f"cond_{i}", f"root_{i % 3}", s=0.2 + 0.1 * (i % 4), u=0.3, f=0.2, d=0.1)
            for i in range(6)
        )
        r1, r2 = evaluate_wellbeing(causes), evaluate_wellbeing(causes)
        assert (r1.p, r1.danger, r1.root_contributions, r1.functional_limits) == (
            r2.p, r2.danger, r2.root_contributions, r2.functional_limits
        )

    def test_bounds_and_empty(self) -> None:
        """Границы [0,1] и честная пустота (§ENIGMA-003)."""
        empty = evaluate_wellbeing(())
        assert empty.p == 0.0 and empty.danger == 0.0 and empty.critical_reason == ""
        heavy = tuple(_cause(f"c{i}", f"r{i}", s=1.0, u=1.0, f=1.0, d=1.0) for i in range(4))
        rep = evaluate_wellbeing(heavy)
        assert 0.0 <= rep.p <= 1.0 and 0.0 <= rep.danger <= 1.0
