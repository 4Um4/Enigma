# path: /project/backend/tests/micro/test_43_stage1_claim_lineage.py
# Назначение: приёмка 4.3/ЭТАП-1 (В2) — перенос lineage исходной линии через
#   контекст диалога. Коммуникационный слой переносит claim_id в payload
#   COMMUNICATION_CLAIM; claim_event_subscriber сохраняет линию при
#   ретрансляции и минтит новую только для первого высказывания.
# Запуск: cd backend; python -m pytest tests/micro/test_43_stage1_claim_lineage.py -v; cd ..
from types import SimpleNamespace

from app.domain.epistemology import Proposition, Predicate
from app.services.events.claim_event_subscriber import ClaimEventSubscriber
from app.services.npc.belief_revision_engine import BeliefRevisionEngine
from app.services.npc.epistemic_store import EpistemicStore

_PROP_D = {"subject_id": "npc_v", "predicate": "stole", "object_id": "player", "polarity": True}
_PROP = Proposition(subject_id="npc_v", predicate=Predicate.STOLE, object_id="player", polarity=True)


class _StubProvider:
    """reliability_provider-стаб: любой метод -> 0.8 (float).

    MagicMock протекал в incoming_confidence (max(0.0, MagicMock) = TypeError);
    для приёмки канала lineage нужна только численная надёжность источника.
    """

    def __getattr__(self, name):
        def _f(*args, **kwargs):
            return 0.8
        return _f


def _subscriber():
    return ClaimEventSubscriber(
        BeliefRevisionEngine(reliability_provider=_StubProvider()),
        EpistemicStore(),
        None,
    )


def _claim_event(event_id, source, claim_id=None, target="npc_b", tick=5):
    payload = {"target_id": target, "proposition": _PROP_D, "speech_act": "assert", "event_tick": tick}
    if claim_id is not None:
        payload["claim_id"] = claim_id
        payload["original_source_id"] = "npc_v"
    return SimpleNamespace(id=event_id, source=source, payload=payload)


def test_relay_preserves_claim_line() -> None:
    """В2: ретрансляция сохраняет claim_id; одна реплика - одна линия у всех слушателей."""
    sub = _subscriber()
    sub.on_claim_event(_claim_event("ev-1", "npc_a", claim_id="claim-1"))
    for agent in ("npc_b", "player"):
        rec = sub._store.get(agent, _PROP)
        assert rec is not None, f"нет записи у {agent}"
        assert rec.source_claim_id == "claim-1", f"{agent}: линия подменена на {rec.source_claim_id}"


def test_relay_does_not_mint_new_claim() -> None:
    """Повторная ретрансляция той же линии не минтит новый claim."""
    sub = _subscriber()
    sub.on_claim_event(_claim_event("ev-1", "npc_a", claim_id="claim-1"))
    sub.on_claim_event(_claim_event("ev-2", "npc_c", claim_id="claim-1", tick=6))
    rec = sub._store.get("npc_b", _PROP)
    assert rec.source_claim_id == "claim-1"
    assert "ev-2" not in (rec.seen_claim_ids or ())


def test_first_utterance_mints_own_claim() -> None:
    """Отсутствие claim_id в payload = первое высказывание: легитимный минт по event.id."""
    sub = _subscriber()
    sub.on_claim_event(_claim_event("ev-3", "npc_d", tick=7))
    rec = sub._store.get("npc_b", _PROP)
    assert rec is not None
    assert rec.source_claim_id == "ev-3"