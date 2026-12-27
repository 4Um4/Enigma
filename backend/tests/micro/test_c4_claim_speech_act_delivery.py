# path: backend/tests/micro/test_c4_claim_speech_act_delivery.py
# Назначение: C4 — контракт доставки speech_act через существующий
# SOCIAL_ACTION → COMMUNICATION_CLAIM → ClaimEvent → BeliefRevisionEngine.
# Зависимости: pytest, EventBus, SocialActionSubscriber, ClaimEventSubscriber.
# Основные сущности: ClaimEvent, SpeechAct, EpistemicRecord.

from types import SimpleNamespace

import pytest

from app.domain.events import EventDTO
from app.domain.epistemology import SpeechAct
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


def test_player_spoke_source_payload_omits_speech_act_so_free_assert_defaults() -> None:
    """RED seam: production publisher omits speech_act; subscriber defaults assert."""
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
            "content": "Признаюсь, я ударил Орма",
            "semantic_action": "DIALOGUE",
            "target_id": "blacksmith_orm",
            "event_tick": 42,
        },
    )
    subscriber.on_player_spoke(source)
    assert observed
    claim, _ = observed[0]
    # `setdefault` in on_player_spoke preserves a value if present, but
    # publish_classified_player_event currently does not include this field.
    assert claim.speech_act is SpeechAct.ASSERT
    assert claim.proposition.predicate.value == "asserts"
    assert claim.proposition.object_id == "Признаюсь, я ударил Орма"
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

    # Даже без «признаюсь» классификатор интерпретирует перфект в 1P
    # как CONFESSION; пропозиция при этом отсутствует.
    assert confession_candidate is not None
    assert confession_candidate.speech_act is SpeechAct.CONFESSION
    # Ложноположительное распознавание «Я ударил Орма» == CONFESSION.
    assert ambiguous_report is not None
    assert ambiguous_report.speech_act is SpeechAct.CONFESSION
    # Нет attack/action-леммы — fast-path не выдаёт результат; slow-path
    # может позвать LLM. Это тоже часть незакрытого C4 разрыва.
    assert ordinary_assertion is None


def test_compress_fast_path_returns_confession_without_llm() -> None:
    """Публичный fast-path сохраняет ложный CONFESSION, не создавая claim."""
    import asyncio

    from app.services.input.intent_compressor import IntentCompressor

    class _ForbiddenLLM:
        async def compress_intent(self, *args, **kwargs):
            raise AssertionError("fast-path для ATTACK не должен вызывать LLM")

    result = asyncio.run(IntentCompressor(_ForbiddenLLM()).compress("Я ударил Орма", {}))
    assert result.speech_act is SpeechAct.CONFESSION
    assert result.action.value == "DIALOGUE"
