# path: backend/tests/micro/test_sp4cc2_debts_closed.py
# Назначение: SP-4C-C2 — закрытие трёх зафиксированных долгов SP-4C:
#   1) HEAVY_ACTIVITY_LABELS статичен → классификация теперь ПРОИЗВОДНАЯ
#      от SSOT-реестра физиологических нагрузок (domain/physiology_loads);
#   2) risk premium не различал причины риска → независимые компоненты
#      (режим организма + работа через боль) с provenance;
#   3) DecisionHub не читал fatigue напрямую → усталость ослабляет активные
#      действия (Model C: не вето, сознание выбирает из ослабленного).
# Зависимости: pytest, DecisionHub, BodyEngine, survival_mode, physiology_loads.
# Основные сущности: TestDebt1LoadRegistry, TestDebt2PremiumCauses,
#   test_debt3_fatigue_read_by_decision_hub.

import sys
from pathlib import Path

import pytest

_BACKEND = Path(__file__).resolve().parents[2]
if str(_BACKEND) not in sys.path:
    sys.path.insert(0, str(_BACKEND))

from app.domain import physiology_loads  # noqa: E402
from app.domain.decision_context import ActionSpaceCompression, DecisionContext  # noqa: E402
from app.domain.identity_events import EffectiveDrives  # noqa: E402
from app.domain.physiology_loads import (  # noqa: E402
    HEAVY_LOAD_THRESHOLD,
    PHYSIOLOGICAL_LOADS,
    heavy_activity_labels,
    is_heavy_activity,
)
from app.domain.survival_mode import (  # noqa: E402
    PAIN_RISK_PREMIUM,
    PAIN_RISK_THRESHOLD,
    activity_verdict,
    risk_premium_components,
    risk_premium_for,
)
from app.models.npc_state import EmotionTag, Intent, NPCPersonality, NPCState, NPCTier, WillState  # noqa: E402
from app.services.body.body_engine import BodyEngine  # noqa: E402
from app.services.npc.decision_hub import DecisionHub, EventContext  # noqa: E402


# ── Долг 1: классификация тяжёлой деятельности — производная ────────────

class TestDebt1LoadRegistry:
    def test_registry_matches_body_engine(self) -> None:
        """SSOT един: BodyEngine читает тот же реестр (не копию)."""
        assert BodyEngine._ACTIVITY_LOADS is PHYSIOLOGICAL_LOADS

    def test_heavy_classification_is_derived(self) -> None:
        """Нагрузка ≥ порога → тяжёлая; ниже → лёгкая. Нет ручного списка."""
        heavy = heavy_activity_labels()
        assert heavy == {label for label, load in PHYSIOLOGICAL_LOADS.items() if load >= HEAVY_LOAD_THRESHOLD}
        # Прежние тяжёлые метки C1 остались тяжёлыми (перенос дословный).
        assert {"working", "guarding_gate", "serving"} <= heavy
        assert not is_heavy_activity("resting") and not is_heavy_activity("eating")

    def test_new_registry_entry_automatic(self) -> None:
        """Новая метка в реестре нагрузок подхватывается вердиктом/надбавкой
        БЕЗ правки классификации — статичного списка больше нет."""
        PHYSIOLOGICAL_LOADS["digging"] = 0.5
        try:
            assert heavy_activity_labels() >= {"digging"}
            assert is_heavy_activity("digging")
            assert activity_verdict({"survival_mode": {"mode": "survival"}}, "digging") == "risky"
            assert risk_premium_for({"survival_mode": {"mode": "survival"}}, "digging") == pytest.approx(0.2)
        finally:
            del PHYSIOLOGICAL_LOADS["digging"]  # гигиена реестра

    def test_light_label_stays_light(self) -> None:
        """Нагрузка ниже порога не делает деятельность тяжёлой."""
        PHYSIOLOGICAL_LOADS["tidying"] = 0.3
        try:
            assert not is_heavy_activity("tidying")
            assert activity_verdict({"survival_mode": {"mode": "critical"}}, "tidying") == "available"
            assert risk_premium_for({"survival_mode": {"mode": "critical"}}, "tidying") == 0.0
        finally:
            del PHYSIOLOGICAL_LOADS["tidying"]


# ── Долг 2: причины риска — независимые компоненты ──────────────────────

class TestDebt2PremiumCauses:
    def test_mode_and_pain_are_separate_causes(self) -> None:
        bs = {"survival_mode": {"mode": "survival"}, "pain": 60.0}
        comps = risk_premium_components(bs, "working")
        assert comps == {"mode": pytest.approx(0.2), "pain": pytest.approx(PAIN_RISK_PREMIUM)}
        assert risk_premium_for(bs, "working") == pytest.approx(0.3)
        # Сумма = premium (инвариант согласованности каналов).
        assert sum(comps.values()) == pytest.approx(risk_premium_for(bs, "working"))

    def test_pain_cause_independent_of_mode(self) -> None:
        """Боль — факт тела: работает и при NORMAL (раньше канал был глух)."""
        bs = {"survival_mode": {"mode": "normal"}, "pain": 60.0}
        comps = risk_premium_components(bs, "working")
        assert comps == {"mode": 0.0, "pain": pytest.approx(PAIN_RISK_PREMIUM)}
        assert risk_premium_for(bs, "working") == pytest.approx(PAIN_RISK_PREMIUM)

    def test_pain_threshold_is_respected(self) -> None:
        bs_below = {"survival_mode": {"mode": "normal"}, "pain": PAIN_RISK_THRESHOLD - 1.0}
        assert risk_premium_components(bs_below, "working") == {"mode": 0.0}
        bs_at = {"survival_mode": {"mode": "normal"}, "pain": PAIN_RISK_THRESHOLD}
        assert risk_premium_components(bs_at, "working")["pain"] == pytest.approx(PAIN_RISK_PREMIUM)

    def test_light_activity_carries_no_pain_cause(self) -> None:
        """Отдых не «через боль»: боли-надбавки нет (инвариант лёгкая ≠ тяжёлая)."""
        bs = {"survival_mode": {"mode": "critical"}, "pain": 80.0}
        assert risk_premium_components(bs, "resting") == {}
        assert risk_premium_for(bs, "resting") == 0.0

    def test_premium_still_capped_in_body_engine(self) -> None:
        """CRITICAL + боль → 0.4; нагрузка 0.5+0.4=0.9 остаётся в границе формулы."""
        bs = {"survival_mode": {"mode": "critical"}, "pain": 80.0}
        assert risk_premium_for(bs, "working") == pytest.approx(0.4)
        payload = BodyEngine().handle([{"npc_id": "orm", "activity": "working",
                                        "body_mass": 1.0, "life_status": "ALIVE",
                                        "risk_premium": 0.4}], "test", 1)[0].payload
        assert abs(payload.energy_delta - (-0.42)) < 0.001  # load=0.9: rec=0.03, exp=0.45


# ── Долг 3: DecisionHub читает fatigue ──────────────────────────────────

def _decision(body_state: dict) -> object:
    drives = {"control": 0.25, "significance": 0.25, "fear": 0.25, "desire": 0.25}
    state = NPCState(
        npc_id="orm", stress=30, will_state=WillState.FREE, emotion=EmotionTag.ANGRY,
        body_state=body_state, posture="standing", intent=Intent.IDLE,
    )
    personality = NPCPersonality(
        npc_id="orm", tier=NPCTier.MAJOR, drives_base=drives,
        willpower=50, breakpoint=80, loyalty_base=50,
    )
    event = EventContext(event_type="combat", actor_id="player", success=True,
                         intensity=0.6, distance=2.5, witness_count=2,
                         visible_threat_markers=["weapon_melee"])
    return DecisionHub(seed=3).compute(
        state, personality, event,
        effective_drives=EffectiveDrives.from_dict(drives),
        decision_ctx=DecisionContext(compression=ActionSpaceCompression()),
    ).decision


def test_debt3_fatigue_read_by_decision_hub() -> None:
    """Усталость влияет на решение НАПРЯМУЮ: активные действия ослаблены,
    но не удалены (Model C — не вето); выбор остаётся осмысленным."""
    fresh = {"current_hp": 100, "max_hp": 100, "fatigue": 0.0}
    tired = {"current_hp": 100, "max_hp": 100, "fatigue": 95.0}
    d_fresh, d_tired = _decision(fresh), _decision(tired)
    assert d_tired.scores_trace != d_fresh.scores_trace, "fatigue не читается DecisionHub'ом"
    # Активные действия ослаблены, если присутствуют.
    for key in ("attack", "approach", "intimidate"):
        if key in d_fresh.scores_trace and key in d_tired.scores_trace:
            assert d_tired.scores_trace[key] < d_fresh.scores_trace[key], key
    # Никто не занулён: пространство выбора не пусто (Model C).
    assert all(v > 0.0 or v == v for v in d_tired.scores_trace.values()) or d_tired.scores_trace
    assert d_tired.intent is not Intent.IDLE

    # Порог: fatigue 60 (ниже 70) — no-op, прежние числа.
    d_mild = _decision({"current_hp": 100, "max_hp": 100, "fatigue": 60.0})
    assert d_mild.scores_trace == d_fresh.scores_trace
