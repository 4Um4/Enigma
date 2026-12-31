# path: backend/tests/micro/test_l2_player_echo_and_public_intro.py
# Назначение: Л2 — анти-эхо кражи слов (Б-1) и публичное самопредставление (Б-2).
# Зависимости: response_validator, player_speech_act_subscriber, dataclasses.
# Основные сущности: ResponseValidator, PlayerSpeechActSubscriber.

import dataclasses
from typing import Any

from app.services.events.player_speech_act_subscriber import PlayerSpeechActSubscriber
from app.services.verbalization.response_validator import ResponseValidator


class _Contract:
    max_sentences = 4
    violation_markers: dict = {}


@dataclasses.dataclass
class _Evt:
    id: str
    source: str
    payload: dict
    type: str = "PLAYER_SPOKE"


class _Claim:
    def __init__(self, event_id: str) -> None:
        self.event_id = event_id


class _Session:
    def __init__(self) -> None:
        self.claims: list = []
        self.known_names: dict = {}

    def add_claim(self, text: str, speaker: str, confidence: float, tick: int, event_id: str = "") -> None:
        self.claims.append(_Claim(event_id))

    def add_self_introduction(self, speaker: str, name: str, tick: int, event_id: str = "") -> bool:
        # Контракт DialogueSession (DLG-L2): дедуп по event_id и (speaker, name).
        if event_id and any(c.event_id == event_id for c in self.claims):
            return False
        if self.known_names.get(speaker) == name:
            return False
        self.known_names[speaker] = name
        self.add_claim(f"представился как «{name}»", speaker, 0.9, tick, event_id)
        return True


class _Memory:
    def __init__(self) -> None:
        self.sessions: dict = {}

    def get_dialogue_session(self, campaign_id: str, npc_id: str, partner_id: str = "player") -> _Session:
        return self.sessions.setdefault(npc_id, _Session())


class _ClaimSub:
    def __init__(self) -> None:
        self.seen: list = []

    def on_claim_event(self, event: Any) -> None:
        self.seen.append(event)


def _validator() -> ResponseValidator:
    return ResponseValidator(_Contract())


def _sub(memory: _Memory, claim_sub: _ClaimSub, states: list) -> PlayerSpeechActSubscriber:
    s = PlayerSpeechActSubscriber(
        memory_manager=memory,
        campaign_id_provider=lambda: "c1",
        tick_provider=lambda: 5,
        claim_subscriber_provider=lambda: claim_sub,
    )
    s.wire_public_listeners(npc_states_provider=lambda: states, spatial_query_provider=None)
    return s


# ── Б-1: анти-эхо ──


def test_word_theft_is_rejected() -> None:
    v = _validator()
    stm = "[Краткая память — текущий разговор]\nПоследние реплики:\n  Игрок: Я Дав12 если что народ"
    res = v.validate("Да... Я Дав12 если что народ. Но я здесь кузнец.", recent_text=stm)
    assert res.violation == "player_echo"


def test_short_clarification_not_echo() -> None:
    v = _validator()
    stm = "  Игрок: Ты из Гильдии воров?"
    res = v.validate("Про Гильдию воров не спрашивай.", recent_text=stm)
    assert res.violation != "player_echo"


def test_partial_coverage_not_echo() -> None:
    v = _validator()
    stm = "  Игрок: Я Дав12 если что народ"
    res = v.validate("Народ тут разный ходит.", recent_text=stm)
    assert res.violation != "player_echo"


def test_no_player_lines_not_echo() -> None:
    v = _validator()
    stm = "  blacksmith_orm: Стою у горна."
    res = v.validate("Стою у горна и кую.", recent_text=stm)
    assert res.violation != "player_echo"


# ── Б-2: публичное самопредставление ──


def test_public_intro_reaches_all_hearers() -> None:
    memory, claim_sub = _Memory(), _ClaimSub()
    states = [{"id": "blacksmith_orm"}, {"id": "maid_lusya"}, {"id": "guard_borko"}]
    s = _sub(memory, claim_sub, states)
    ev = _Evt(
        id="ev-1",
        source="Дав12",
        payload={
            "semantic_acts": [{"type": "SELF_INTRODUCTION", "params": {"name": "Дав12"}}],
            "target_reference": "player",
            "target_id": "maid_lusya",
        },
    )
    s.on_player_spoke(ev)
    assert set(memory.sessions.keys()) == {"blacksmith_orm", "maid_lusya", "guard_borko"}
    assert len(claim_sub.seen) == 3
    for e in claim_sub.seen:
        assert e.payload["proposition"]["object_id"] == "Дав12"
        assert e.payload["target_id"] in {"blacksmith_orm", "maid_lusya", "guard_borko"}


def test_intro_without_any_target_is_public() -> None:
    # «Я Дав12 если что народ» вообще без целевых полей — крик в комнату:
    # слышат все, а не никто (тест test_intro_idempotent_by_event_id ловил
    # прежнюю дыру классификации).
    memory, claim_sub = _Memory(), _ClaimSub()
    states = [{"id": "blacksmith_orm"}]
    s = _sub(memory, claim_sub, states)
    ev = _Evt(
        id="ev-6",
        source="Дав12",
        payload={"semantic_acts": [{"type": "SELF_INTRODUCTION", "params": {"name": "Дав12"}}]},
    )
    s.on_player_spoke(ev)
    assert set(memory.sessions.keys()) == {"blacksmith_orm"}


def test_addressed_intro_single_listener() -> None:
    memory, claim_sub = _Memory(), _ClaimSub()
    states = [{"id": "blacksmith_orm"}, {"id": "maid_lusya"}]
    s = _sub(memory, claim_sub, states)
    ev = _Evt(
        id="ev-2",
        source="Дав12",
        payload={
            "semantic_acts": [{"type": "SELF_INTRODUCTION", "params": {"name": "Дав12"}}],
            "target_reference": "maid_lusya",
            "target_id": "maid_lusya",
        },
    )
    s.on_player_spoke(ev)
    assert set(memory.sessions.keys()) == {"maid_lusya"}
    assert len(claim_sub.seen) == 1


def test_no_acts_is_noop() -> None:
    memory, claim_sub = _Memory(), _ClaimSub()
    s = _sub(memory, claim_sub, [])
    ev = _Evt(id="ev-3", source="Дав12", payload={"content": "Я Дав12"})
    s.on_player_spoke(ev)
    assert memory.sessions == {}
    assert claim_sub.seen == []


def test_intro_idempotent_by_event_id() -> None:
    memory, claim_sub = _Memory(), _ClaimSub()
    s = _sub(memory, claim_sub, [{"id": "blacksmith_orm"}])
    ev = _Evt(
        id="ev-4",
        source="Дав12",
        payload={"semantic_acts": [{"type": "SELF_INTRODUCTION", "params": {"name": "Дав12"}}]},
    )
    s.on_player_spoke(ev)
    s.on_player_spoke(ev)
    assert len(memory.sessions["blacksmith_orm"].claims) == 1


def test_public_intro_without_hearers_is_noop() -> None:
    memory, claim_sub = _Memory(), _ClaimSub()
    s = _sub(memory, claim_sub, [])
    ev = _Evt(
        id="ev-5",
        source="Дав12",
        payload={
            "semantic_acts": [{"type": "SELF_INTRODUCTION", "params": {"name": "Дав12"}}],
            "target_reference": "народ",
        },
    )
    s.on_player_spoke(ev)
    assert memory.sessions == {}
