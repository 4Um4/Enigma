# path: backend/tests/micro/test_c4_claim_speech_act_delivery.py
# Назначение: C4 — контракт доставки speech_act через существующий
# SOCIAL_ACTION → COMMUNICATION_CLAIM → ClaimEvent → BeliefRevisionEngine.
# Зависимости: pytest, EventBus, SocialActionSubscriber, ClaimEventSubscriber.
# Основные сущности: ClaimEvent, SpeechAct, EpistemicRecord.

from types import SimpleNamespace
from unittest.mock import patch

import pytest

from app.domain.events import EventDTO
from app.domain.epistemology import Predicate, Proposition, SpeechAct
from app.services.events.claim_event_subscriber import ClaimEventSubscriber
from app.services.events.event_bus import EventBus
from app.services.events.event_types import EventType
from app.services.events.social_action_subscriber import SocialActionSubscriber


class _Store:
    def __init__(self) -> None:
        self.records = []

    def get(self, listener_id, proposition):
        return None

    def upsert(self, record):
        self.records.append(record)


def _capture_revision(observed, listener, claim, kwargs):
    """Шпион на существующей границе BeliefRevisionEngine.revise."""
    observed.append((claim, kwargs))
    return SimpleNamespace(listener_id=listener, claim=claim, proposition=claim.proposition)


@pytest.mark.parametrize("speech_act", ["assert", "threat", "accusation", "confession"])
def test_existing_speech_act_survives_projection_and_reaches_revision(speech_act: str) -> None:
    """Существующий тип из SOCIAL_ACTION обязан сохраниться до engine.revise."""
    bus = EventBus()
    observed = []
    store = _Store()
    engine = SimpleNamespace(revise=lambda listener, claim, existing, **kwargs: _capture_revision(
        observed, listener, claim, kwargs
    ))
    subscriber = ClaimEventSubscriber(engine=engine, store=store)
    bus.subscribe(EventType.COMMUNICATION_CLAIM, subscriber.on_claim_event)
    SocialActionSubscriber(bus).on_social_action(
        EventDTO.create_social_action(
            source="player",
            payload={
                "action": "DIALOGUE",
                "actor": "player",
                "target": "merchant_goran",
                "speech_act": speech_act,
                "proposition": {
                    "subject_id": "player",
                    "predicate": "attacked",
                    "object_id": "merchant_goran",
                    "polarity": True,
                },
                "tick": 10,
                "event_tick": 10,
            },
        )
    )
    assert observed, "COMMUNICATION_CLAIM не дошёл до BeliefRevisionEngine.revise"
    claim, revision_context = observed[0]
    assert claim.speech_act.value == speech_act
    assert claim.speaker_id == "player"
    assert claim.listener_id == "merchant_goran"
    assert claim.event_id
    assert claim.claim_id.startswith("proj-")
    assert claim.tick == 10
    assert claim.proposition.subject_id == "player"
    assert claim.proposition.object_id == "merchant_goran"
    assert revision_context["reliability_context"]["source_type"] == "testimony"
    assert store.records
    # Claim/SpeechAct не являются мирным фактом; store хранит результат revise.
    assert store.records[0].claim.speech_act is claim.speech_act


def test_social_action_without_proposition_does_not_publish_claim() -> None:
    """Тип акта сам по себе не создаёт proposition/ClaimEvent (не WorldFact)."""
    bus = EventBus()
    received = []
    bus.subscribe(EventType.COMMUNICATION_CLAIM, received.append)
    SocialActionSubscriber(bus).on_social_action(
        EventDTO.create_social_action(
            source="player",
            payload={"action": "DIALOGUE", "target": "guard_borko", "speech_act": "confession"},
        )
    )
    assert received == []


def test_player_dialogue_without_proposition_creates_no_claim() -> None:
    """Текст/акт без proposition не материализуется как утверждение о мире."""
    bus = EventBus()
    received = []
    bus.subscribe(EventType.COMMUNICATION_CLAIM, received.append)
    SocialActionSubscriber(bus).on_social_action(
        EventDTO.create_social_action(
            source="player",
            payload={"action": "DIALOGUE", "target": "guard_borko", "speech_act": "assert", "text": "Я ударил Орма"},
        )
    )
    assert received == []


def test_classified_speech_act_flows_through_player_spoke_to_claim() -> None:
    """Классифицированный акт проходит через publisher и free-ASSERT Claim."""
    from app.domain.intent_profile import ActionType, ConfidenceVector, IntentSemanticField, SemanticAmbiguity
    from app.services.game_loop.phase_1_input import publish_classified_player_event, resolve_player_intent

    class _Store:
        def __init__(self):
            self.records = []

        def get(self, listener, proposition):
            return None

        def upsert(self, record):
            self.records.append(record)

    store = _Store()
    claims = []
    bus = EventBus()
    engine = SimpleNamespace(
        revise=lambda listener, claim, existing, **kwargs: (
            claims.append(claim)
            or SimpleNamespace(listener_id=listener, claim=claim, proposition=claim.proposition)
        )
    )
    claim_sub = ClaimEventSubscriber(engine=engine, store=store)
    bus.subscribe(EventType.PLAYER_SPOKE, claim_sub.on_player_spoke)
    bus.subscribe(EventType.COMMUNICATION_CLAIM, claim_sub.on_claim_event)

    semantic_field = IntentSemanticField(
        action=ActionType.DIALOGUE,
        raw_text="Признаюсь, я обманул Орма",
        speech_act=SpeechAct.CONFESSION,
        proposition=Proposition(subject_id="player", predicate=Predicate.ATTACKED, object_id="blacksmith_orm"),
        confidence=ConfidenceVector(action=1.0, parse=1.0),
        ambiguity=SemanticAmbiguity.CLEAR,
    )
    resolution = resolve_player_intent(
        raw_action="Признаюсь, я обманул Орма",
        action_type="dialogue",
        target="guard_borko",
        player_dict={"id": "player"},
        scene_context={"npc_positions": {"guard_borko": {}}},
        semantic_field=semantic_field,
    )
    params = resolution.original_intent.parameters
    assert params.speech_act == "confession"
    context = SimpleNamespace(
        action_type="dialogue",
        intent_resolution=resolution,
        semantic_field=semantic_field,
        player_target_id="guard_borko",
        body_arbiter_result=None,
        action_rejected=False,
        dialogue_partner="guard_borko",
        current_tick=42,
        scene_state={"tick": 42},
        npc_positions={"guard_borko": {}},
    )
    with patch("app.services.game_loop.phase_1_input.get_event_bus", return_value=bus):
        publish_classified_player_event(context, "tavern", "campaign", "Признаюсь, я обманул Орма")

    assert claims, "PLAYER_SPOKE free-ASSERT path должен создать ClaimEvent"
    assert claims[0].speech_act is SpeechAct.CONFESSION
    assert claims[0].speaker_id == "player"
    assert claims[0].listener_id == "guard_borko"
    assert claims[0].proposition.subject_id == "player"
    assert claims[0].proposition.predicate is Predicate.ASSERTS
    assert claims[0].proposition.object_id == "Признаюсь, я обманул Орма"
    assert claims[0].tick == 42
    assert store.records[0].claim.proposition == claims[0].proposition


def test_confession_claim_creates_uncertain_epistemic_record_not_world_fact() -> None:
    """Реальный Store/RevisionEngine: признание — testimony, confidence != truth."""
    from app.domain.epistemology import Predicate, Proposition
    from app.services.npc.belief_revision_engine import BeliefRevisionEngine
    from app.services.npc.epistemic_store import EpistemicStore

    class _Reliability:
        def get_reliability(self, observer, source, context=None):
            assert context["source_type"] == "testimony"
            return 0.4

    bus = EventBus()
    store = EpistemicStore()
    engine = BeliefRevisionEngine(_Reliability())
    subscriber = ClaimEventSubscriber(engine=engine, store=store)
    bus.subscribe(EventType.COMMUNICATION_CLAIM, subscriber.on_claim_event)
    proposition = Proposition(
        subject_id="player",
        predicate=Predicate.ATTACKED,
        object_id="blacksmith_orm",
        polarity=True,
    )
    SocialActionSubscriber(bus).on_social_action(
        EventDTO.create_social_action(
            source="player",
            payload={
                "action": "DIALOGUE",
                "target": "guard_borko",
                "speech_act": "confession",
                "proposition": proposition.to_dict(),
                "event_tick": 73,
            },
        )
    )
    record = store.get("guard_borko", proposition)
    assert record is not None
    assert record.proposition == proposition
    assert record.source_id == "player"
    assert record.first_observed_tick == 73
    assert record.source_type == "testimony"
    assert record.confidence == 0.4  # reliability evidence, not certainty/truth


def test_old_free_assert_defaults_assert_when_speech_act_absent() -> None:
    """Обратная совместимость: legacy PLAYER_SPOKE без поля остаётся ASSERT."""
    store = _Store()
    observed = []
    engine = SimpleNamespace(
        revise=lambda listener, claim, existing, **kwargs: _capture_revision(
            observed, listener, claim, kwargs
        )
    )
    subscriber = ClaimEventSubscriber(engine=engine, store=store)
    source = EventDTO.create(
        event_type=EventType.PLAYER_SPOKE.value,
        source="player",
        payload={
            "content": "Я ударил Орма",
            "semantic_action": "DIALOGUE",
            "target_id": "blacksmith_orm",
            "event_tick": 42,
        },
    )
    subscriber.on_player_spoke(source)
    assert observed
    claim, _ = observed[0]
    # Legacy payload without speech_act retains existing default.
    assert claim.speech_act is SpeechAct.ASSERT
    assert claim.proposition.predicate.value == "asserts"
    assert claim.proposition.object_id == "Я ударил Орма"
    assert claim.tick == 42


def test_confession_enum_gap_is_explicit() -> None:
    """Enum умеет сериализовать CONFESSION, но это не подтверждает доставку."""
    assert SpeechAct("confession") is SpeechAct.CONFESSION


def test_intent_compressor_fast_path_classifies_without_proposition() -> None:
    """RED: текущий classifier ставит CONFESSION без явного маркера.

    Эти ASSERT/None результаты фиксируют исходный gap (не green-acceptance
    C4). Они гарантируют, что тесты будущей реализации должны изменить
    контракт явно, а не оставить неверное «Я ударил Орма»=CONFESSION.
    """
    from app.services.input.intent_compressor import IntentCompressor

    compressor = IntentCompressor(llm_client=None)
    confession_candidate = compressor._fast_path_parse("Признаюсь, я ударил Орма")
    ambiguous_report = compressor._fast_path_parse("Я ударил Орма")
    ordinary_assertion = compressor._fast_path_parse("Ты вчера работал")

    # Явный перформатив распознаётся как CONFESSION, но proposition
    # не формируется автоматически.
    assert confession_candidate is not None
    assert confession_candidate.speech_act is SpeechAct.CONFESSION
    assert confession_candidate.proposition is None
    # Исправлено: простое сообщение о своём действии — не признание.
    assert ambiguous_report is not None
    assert ambiguous_report.speech_act is None
    # Нет attack/action-леммы — fast-path не выдаёт результат; slow-path
    # может позвать LLM. Это тоже часть незакрытого C4 разрыва.
    assert ordinary_assertion is None


def test_compress_fast_path_preserves_attack_without_false_confession() -> None:
    """Публичный fast-path оставляет простое «Я ударил» действием, не признанием."""
    import asyncio

    from app.services.input.intent_compressor import IntentCompressor

    class _ForbiddenLLM:
        async def compress_intent(self, *args, **kwargs):
            raise AssertionError("fast-path для ATTACK не должен вызывать LLM")

    result = asyncio.run(IntentCompressor(_ForbiddenLLM()).compress("Я ударил Орма", {}))
    assert result.speech_act is None
    assert result.action.value == "ATTACK"
