# path: /project/backend/tests/micro/test_43_stage6_revise_independence.py
# Назначение: приёмка 4.3/ЭТАП-6 — антидвойной учёт revise. A4: новый
#   event_id при том же claim_id не меняет запись (идемпотентность по
#   ЛИНИИ, не по событию). A15: два независимых источника дают
#   независимый буст (больше same-source). Фикс дрейфа: source_claim_id
#   хранит каноничную первую линию, не последний claim (Gate 0).
import pytest

from app.domain.epistemology import Proposition, Predicate, SpeechAct
from app.services.npc.belief_revision_engine import BeliefRevisionEngine


class _StubProvider:
    """reliability-стаб: любой метод -> 0.8 (см. этап-1: MagicMock протекал)."""

    def __getattr__(self, name):
        def _f(*args, **kwargs):
            return 0.8
        return _f


_PROP_D = {"subject_id": "npc_v", "predicate": "stole", "object_id": "player", "polarity": True}
_PROP = Proposition(subject_id="npc_v", predicate=Predicate.STOLE, object_id="player", polarity=True)


def _engine():
    return BeliefRevisionEngine(reliability_provider=_StubProvider())


def _claim(event_id, speaker, claim_id, tick, prop=_PROP):
    from app.domain.epistemology import ClaimEvent

    return ClaimEvent(
        event_id=event_id,
        claim_id=claim_id,
        speaker_id=speaker,
        listener_id="npc_b",
        proposition=prop,
        speech_act=SpeechAct("assert"),
        tick=tick,
    )


def test_a4_same_claim_new_event_idempotent() -> None:
    eng = _engine()
    r1 = eng.revise("npc_b", _claim("ev-1", "npc_v", "claim-1", 5), None)
    r2 = eng.revise("npc_b", _claim("ev-2", "npc_a", "claim-1", 6), r1)
    assert r2 is r1  # тот же claim_id: новый event_id не меняет запись


def test_a4_claim_line_recorded_once() -> None:
    eng = _engine()
    r1 = eng.revise("npc_b", _claim("ev-1", "npc_v", "claim-1", 5), None)
    r2 = eng.revise("npc_b", _claim("ev-2", "npc_a", "claim-1", 6), r1)
    assert r2.seen_claim_ids == ("claim-1",)  # повтор линии не дублируется


def test_drift_fixed_canonical_line_survives() -> None:
    eng = _engine()
    r1 = eng.revise("npc_b", _claim("ev-1", "npc_v", "claim-1", 5), None)
    r2 = eng.revise("npc_b", _claim("ev-2", "npc_a", "claim-2", 6), r1)
    # Gate 0: дрейф к последнему claim запрещён — линия каноничная
    assert r2.source_claim_id == "claim-1"
    assert "claim-2" in r2.seen_claim_ids


def test_a15_independent_sources_boost_more_than_same_source() -> None:
    eng = _engine()
    # Путь 1: повтор от ТОГО ЖЕ источника (новая линия, малый буст)
    ra = eng.revise("npc_x", _claim("ev-1", "npc_v", "claim-1", 5), None)
    ra2 = eng.revise("npc_x", _claim("ev-2", "npc_v", "claim-2", 6), ra)
    same_delta = ra2.confidence - ra.confidence
    # Путь 2: НЕЗАВИСИМЫЙ источник (другой спикер, своя линия, полный буст)
    rb = eng.revise("npc_y", _claim("ev-3", "npc_v", "claim-1", 5), None)
    rb2 = eng.revise("npc_y", _claim("ev-4", "npc_w", "claim-9", 6), rb)
    ind_delta = rb2.confidence - rb.confidence
    assert ind_delta > same_delta  # A15: независимость не подавляется
    assert ind_delta > 0.0 and same_delta > 0.0


def test_a11_same_source_different_propositions_not_suppressed() -> None:
    """A11: один источник передаёт разные утверждения — второе не подавляется
    первым; идентичность утверждения независима от идентичности источника."""
    eng = _engine()
    # Торнин сообщает две разные вещи (разные proposition, разные claim_id)
    _p2 = Proposition(subject_id="npc_g", predicate=Predicate.STOLE, object_id="player", polarity=True)
    r1 = eng.revise("npc_b", _claim("ev-1", "npc_t", "claim-1", 5), None)
    r2 = eng.revise("npc_b", _claim("ev-2", "npc_t", "claim-2", 6, prop=_p2), None)
    assert r2 is not None and r2 is not r1          # отдельные записи
    assert r2.confidence == r1.confidence           # не подавлено (полная начальная)
    assert r1.source_claim_id == "claim-1" and r2.source_claim_id == "claim-2"


def test_a16_unknown_origin_no_independent_boost() -> None:
    """A16 (Gate 0): unknown НИКОГДА не независимое подтверждение."""
    eng = _engine()
    r1 = eng.revise("npc_b", _claim("ev-1", "npc_v", "claim-1", 5), None)
    r2 = eng.revise(
        "npc_b", _claim("ev-2", "npc_w", "claim-2", 6), r1,
        reliability_context={"source_type": "testimony", "original_source_id": "unknown", "speaker_confidence": 1.0},
    )
    assert r2.confidence == r1.confidence           # буста нет
    assert r2.seen_claim_ids == ("claim-1", "claim-2")  # линия учтена


def test_a16_unknown_origin_repeat_never_double_counts() -> None:
    eng = _engine()
    r1 = eng.revise("npc_b", _claim("ev-1", "npc_v", "claim-1", 5), None)
    r2 = eng.revise(
        "npc_b", _claim("ev-2", "npc_w", "claim-2", 6), r1,
        reliability_context={"original_source_id": "unknown", "speaker_confidence": 1.0},
    )
    r3 = eng.revise(
        "npc_b", _claim("ev-3", "npc_u", "claim-2", 7), r2,
        reliability_context={"original_source_id": "unknown", "speaker_confidence": 1.0},
    )
    assert r3.confidence == r1.confidence           # повтор неизвестной линии не учитывается вновь


def test_a16_known_distinct_origin_still_boosts() -> None:
    """Известное и отличное происхождение — буст легален (A15-путь жив)."""
    eng = _engine()
    r1 = eng.revise("npc_b", _claim("ev-1", "npc_v", "claim-1", 5), None)
    r2 = eng.revise(
        "npc_b", _claim("ev-2", "npc_w", "claim-3", 6), r1,
        reliability_context={"original_source_id": "npc_x", "speaker_confidence": 1.0},
    )
    assert r2.confidence > r1.confidence