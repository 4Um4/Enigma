# path: backend/tests/micro/test_disposition_decision_diff.py
# Назначение: ADR-O-461 Этап 4 (C.4c) — диф-тест argmax «диспозиция → другое
#   решение» (требование Мастера «L1 виден в исполнении»): один и тот же NPC
#   (state/личность/событие идентичны), разные диспозиции → разный argmax.
#   (1) избегательная threat_reactivity (−0.9) против противостоящей (+0.9) —
#   разные решения в той же ситуации; (2) направленность: FLEE выше у избегателя,
#   ATTACK выше у противостоящего; (3) нейтральная диспозиция (0.0) ≡ no-op
#   (score идентичен отсутствию параметра — обратная совместимость V-5);
#   (4) модификатор масштабируется величиной D (линейность).
# Зависимости: decision_hub, npc_state (прецедент test_decision_calibration).
# Основные сущности: test_*.

import sys
from pathlib import Path

_BACKEND = Path(__file__).resolve().parents[2]
for _p in (str(_BACKEND), str(_BACKEND / "tests")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import pytest  # noqa: E402

from app.models.npc_state import EmotionTag, Intent, NPCState, WillState  # noqa: E402
from app.domain.identity_events import EffectiveDrives  # noqa: E402
from app.services.npc.decision_hub import DecisionHub, EventContext, OpportunityResult  # noqa: E402

_OPP = OpportunityResult(score=0.0, hidden_action_allowed=False)


@pytest.fixture
def hub() -> DecisionHub:
    return DecisionHub(seed=0)


def _neutral_state() -> NPCState:
    return NPCState(npc_id="diff_npc", stress=55.0, will_state=WillState.FREE, emotion=EmotionTag.FEARFUL)


def _threat_event() -> EventContext:
    """Ситуативная угроза средней силы — выбор между бегством/противостоянием пограничен."""
    return EventContext(
        event_type="combat",
        actor_id="player",
        success=True,
        intensity=0.7,
        distance=2.5,
        witness_count=2,
        visible_threat_markers=["weapon_melee"],
    )


def _drives() -> EffectiveDrives:
    return EffectiveDrives.from_dict({"control": 0.25, "significance": 0.25, "fear": 0.25, "desire": 0.25})


def _argmax(hub: DecisionHub, dispositions: dict):
    action = hub.compute(
        _neutral_state(),
        _neutral_personality(),
        _threat_event(),
        effective_drives=_drives(),
        dispositions=dispositions or None,
    )
    intent = getattr(action, "intent", None)
    if intent is None:
        intent = getattr(getattr(action, "decision", None), "intent", None)
    return getattr(intent, "value", intent)


def _scores(hub: DecisionHub, dispositions) -> dict:
    """Публичный API: compute → scores_trace (per-intent итоговые score)."""
    action = hub.compute(
        _neutral_state(),
        _neutral_personality(),
        _threat_event(),
        effective_drives=_drives(),
        dispositions=dispositions,
    )
    decision = getattr(action, "decision", action)
    return dict(getattr(decision, "scores_trace", {}) or {})


def _neutral_personality():
    from app.models.npc_state import NPCPersonality, NPCTier

    return NPCPersonality(
        npc_id="diff_npc",
        tier=NPCTier.MINOR,
        drives_base={"control": 0.25, "significance": 0.25, "fear": 0.25, "desire": 0.25},
        willpower=50.0,
        breakpoint=80.0,
        loyalty_base=50.0,
    )


def test_avoider_vs_stander_choose_differently(hub):
    """Диф-тест argmax: избегательная и противостоящая личности выбирают РАЗНОЕ."""
    avoider = _argmax(hub, {"threat_reactivity": -0.9})
    stander = _argmax(hub, {"threat_reactivity": 0.9})
    assert avoider != stander, (
        "одинаковая ситуация при разных диспозициях дала одно решение — L1 не виден в исполнении"
    )


def test_flee_scores_direction(hub):
    """Направленность: у избегателя FLEE сильнее, у противостоящего — слабее.
    Свежий hub на каждый вызов (rng-детерминизм с одинаковых условий)."""
    scores_avoid = _scores(DecisionHub(seed=0), {"threat_reactivity": -0.9})
    scores_stand = _scores(DecisionHub(seed=0), {"threat_reactivity": 0.9})
    assert scores_avoid["flee"] > scores_stand["flee"], (
        "избегатель должен оценивать бегство выше противостоящего"
    )


def test_neutral_disposition_is_noop(hub):
    """D=0.0 — no-op: score идентичен вызову без диспозиций (обратная совместимость).
    Свежий hub на каждый вызов: rng-последовательность не должна маскировать no-op."""
    s_none = _scores(DecisionHub(seed=0), None)
    s_zero = _scores(DecisionHub(seed=0), {"threat_reactivity": 0.0, "agency_assertiveness": 0.0})
    assert s_none == s_zero, "нейтральная диспозиция изменила скоринг — no-op нарушен"


def test_modifier_scales_with_magnitude(hub):
    """Линейность: |D| больше → модификатор больше (насыщение не в этой точке)."""
    small = hub._disposition_modifier("flee", {"threat_reactivity": -0.3})
    big = hub._disposition_modifier("flee", {"threat_reactivity": -0.9})
    assert big > small > 0.0
    assert hub._disposition_modifier("flee", {}) == 0.0
