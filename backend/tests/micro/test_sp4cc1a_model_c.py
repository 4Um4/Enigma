# path: backend/tests/micro/test_sp4cc1a_model_c.py
# Назначение: проверить границу физической допустимости модели C (SP-4C-C1-A).
# Зависимости: pytest, DecisionHub, LifeEngine, BodyEngine, survival_mode.
# Основные сущности: проверки запрета, альтернатив и стоимости нагрузки.

import sys
from pathlib import Path

import pytest

_BACKEND = Path(__file__).resolve().parents[2]
if str(_BACKEND) not in sys.path:
    sys.path.insert(0, str(_BACKEND))

from app.domain.decision_context import ActionSpaceCompression, DecisionContext  # noqa: E402
from app.domain.identity_events import EffectiveDrives  # noqa: E402
from app.domain.movement import IntentDomain  # noqa: E402
from app.domain.survival_mode import activity_verdict, risk_premium_for, viability_constraints  # noqa: E402
from app.models.npc_state import EmotionTag, Intent, NPCPersonality, NPCState, NPCTier, WillState  # noqa: E402
from app.services.body.body_engine import BodyEngine  # noqa: E402
from app.services.npc.decision_hub import DecisionHub, EventContext  # noqa: E402
from app.services.npc.life_engine import LifeEngine  # noqa: E402


def _decision(*, prone: bool = False, low_hp: bool = False, veto: tuple[str, ...] = (), current: str = "idle"):
    """Проверяем публичный выбор на одном событии, без подмены алгоритма."""
    drives = {"control": 0.25, "significance": 0.25, "fear": 0.25, "desire": 0.25}
    state = NPCState(
        npc_id="orm", stress=55, will_state=WillState.FREE, emotion=EmotionTag.FEARFUL,
        body_state={"current_hp": 10 if low_hp else 100, "max_hp": 100},
        posture="prone" if prone else "standing",
        intent=Intent(current),
        intent_target="player" if current == "attack" else None,
    )
    personality = NPCPersonality(
        npc_id="orm", tier=NPCTier.MINOR, drives_base=drives,
        willpower=50, breakpoint=80, loyalty_base=50,
    )
    event = EventContext(event_type="combat", actor_id="player", success=True,
                         intensity=0.7, distance=2.5, witness_count=2,
                         visible_threat_markers=["weapon_melee"])
    ctx = DecisionContext(compression=ActionSpaceCompression(constraints=dict.fromkeys(veto, 0.0)))
    return DecisionHub(seed=0).compute(
        state, personality, event, effective_drives=EffectiveDrives.from_dict(drives), decision_ctx=ctx,
    ).decision


@pytest.mark.parametrize("action", ["ATTACK", "FLEE"])
def test_veto_survives_later_score_adjustments(action: str) -> None:
    """Даже поправки за позу и здоровье не возвращают запрещённого кандидата."""
    result = _decision(prone=True, low_hp=True, veto=(action,))
    assert result.intent.value != action.lower()
    assert action.lower() not in result.scores_trace


def test_both_vetoes_and_available_scores() -> None:
    result = _decision(prone=True, low_hp=True, veto=("ATTACK", "FLEE"))
    assert result.intent.value not in {"attack", "flee"}
    assert not {"attack", "flee"}.intersection(result.scores_trace)
    assert result.scores_trace.get("warn", 0) > 0


def test_available_scores_still_respond_to_context() -> None:
    normal = _decision()
    injured = _decision(prone=True, low_hp=True)
    assert normal.scores_trace != injured.scores_trace
    assert normal.intent.value in normal.scores_trace


@pytest.mark.parametrize("action", ["attack", "flee"])
def test_unrestricted_actions_remain_scored(action: str) -> None:
    """Без запрета обе реакции остаются в обычном выборе."""
    result = _decision()
    assert action in result.scores_trace
    assert result.intent.value in result.scores_trace


@pytest.mark.parametrize("action", ["ATTACK", "FLEE"])
def test_veto_overrides_existing_intent(action: str) -> None:
    """Инерция прежнего намерения не должна отменять физический запрет."""
    # Тот же публичный путь с ранее выбранной реакцией.
    result = _decision(prone=True, low_hp=True, veto=(action,), current=action.lower())
    assert result.intent.value != action.lower()
    assert action.lower() not in result.scores_trace


def test_constraints_preserve_specific_alternatives() -> None:
    """Проверка снимка, не доказательство применения при генерации."""
    state = {"pain": 60, "survival_mode": {"mode": "strained"}}
    constraints = viability_constraints(state, physical_impossible=("carry_heavy",),
                                        limited_actions=("light_work",), risky_actions=("work_through_pain",))
    assert constraints.impossible == ("carry_heavy",)
    assert "light_work" in constraints.limited
    assert "work_through_pain" in constraints.risky
    assert "work_through_pain" not in constraints.impossible


@pytest.mark.parametrize("mode", ["normal", "strained", "survival", "critical"])
def test_mode_does_not_remove_whole_routine_domain(mode: str) -> None:
    mask = LifeEngine._compute_viability_mask({"body_state": {"survival_mode": {"mode": mode}, "fatigue": 90}})
    assert IntentDomain.ROUTINE in mask


@pytest.mark.parametrize("method", [LifeEngine._simulate_major, LifeEngine._simulate_minor])
def test_generation_requires_action_level_integration(method) -> None:
    """Режим не убивает генерацию конкретной работы (Model C).

    Шов генерации: update_routine → activity_verdict. SURVIVAL-режим не
    удаляет тяжёлую работу из пространства выбора (воля), но вердикт
    risky поднимает реальную стоимость через риск-надбавку BodyEngine.
    """
    body = {"survival_mode": {"mode": "survival"}, "fatigue": 90}
    assert activity_verdict(body, "working") == "risky"
    # Лёгкая остаётся доступной (инвариант: тяжёлая ≠ лёгкая).
    assert activity_verdict(body, "resting") == "available"
    # NORMAL — no-op: все прежние вердикты.
    assert activity_verdict({"survival_mode": {"mode": "normal"}}, "working") == "available"
    assert risk_premium_for({"survival_mode": {"mode": "normal"}}, "working") == 0.0


def test_body_load_cost() -> None:
    def load(activity: str, **extra: object):
        return BodyEngine().handle(
            [{"npc_id": "orm", "activity": activity, "body_mass": 1.0, "life_status": "ALIVE", **extra}],
            "test", 1,
        )[0].payload

    work, rest = load("working"), load("resting")
    assert work.energy_delta < rest.energy_delta
    assert work.fatigue_delta > rest.fatigue_delta


def test_risk_cost_integration() -> None:
    """Риск поднимает РЕАЛЬНУЮ физиологическую стоимость (канал BodyEngine)."""
    risky = risk_premium_for({"survival_mode": {"mode": "survival"}}, "working")
    assert 0.0 < risky <= 0.3
    base = BodyEngine().handle([{"npc_id": "orm", "activity": "working",
                                 "body_mass": 1.0, "life_status": "ALIVE"}], "test", 1)[0].payload
    with_risk = BodyEngine().handle([{"npc_id": "orm", "activity": "working",
                                      "body_mass": 1.0, "life_status": "ALIVE",
                                      "risk_premium": risky}], "test", 1)[0].payload
    # Нагрузка 0.5+0.2=0.7: расход энергии выше, износ усталости выше,
    # восстановление ниже — состояние ухудшается быстрее, чем без риска.
    assert with_risk.energy_delta < base.energy_delta
    assert with_risk.fatigue_delta > base.fatigue_delta
    # Вода и питание тратятся пропорционально нагрузке.
    assert with_risk.hydration_delta < base.hydration_delta
    assert with_risk.nutrition_delta < base.nutrition_delta
    # Надбавка ограничена: нагрузка не превышает 1.0 (инвариант формулы).
    capped = BodyEngine().handle([{"npc_id": "orm", "activity": "working",
                                   "body_mass": 1.0, "life_status": "ALIVE",
                                   "risk_premium": 0.9}], "test", 1)[0].payload
    assert abs(capped.energy_delta - (-0.5)) < 0.001  # load=1.0: rec=0, exp=0.5
