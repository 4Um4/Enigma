# backend/tests/micro/test_commitment_resolver.py
"""
path: /project/backend/tests/micro/test_commitment_resolver.py
Назначение: LIFE-1 Этап 2 — детектор/применитель GlobalLifeCommitment:
    рождение из жизни (NO-VACUUM), идемпотентность (подкрепление вместо дубля),
    противоречия без гашения, флаг OFF = no-op, гейт-валидации.
Зависимости: app.services.npc.commitment_resolver, app.domain.life_commitment.
Основные сущности: detect_life_commitment, apply_commitment_proposal,
    run_commitment_formation_guarded, CommitmentGate.
"""

from types import SimpleNamespace

import pytest

from app.domain.desire import ProvenanceEntry
from app.domain.life_commitment import (
    GlobalLifeCommitment,
    build_glc_id,
)
from app.services.npc.commitment_gate import (
    validate_life_commitment_dict,
    validate_proposal,
)
from app.services.npc.commitment_resolver import (
    CommitmentProposal,
    apply_commitment_proposal,
    apply_life_contradiction,
    detect_life_commitment,
    life_commitments_enabled,
    run_commitment_formation_guarded,
)


def _desire(born_tick: int = 0, desire_id: str = "d:solitude") -> dict:
    return {
        "desire_id": desire_id,
        "subject_class": "solitude",
        "urgency": 0.6,
        "target_class": "lifestyle",
        "provenance": [
            {"source": "author", "weight": 0.8, "origin_ref": "chronicle:m-01"},
        ],
        "born_tick": born_tick,
        "last_fulfilled_tick": -1,
        "weight": 1.0,
        "learned_from": [],
    }


def _memory(text: str, tick: int, confidence: float = 1.0) -> dict:
    return {
        "event_type": "origin",
        "summary": text,
        "tick": tick,
        "day": -5,
        "confidence": confidence,
        "importance": 0.6,
    }


def _npc(with_desire: bool = True, memories: list | None = None) -> dict:
    npc = {
        "npc_id": "maid_lusya",
        "desires": [_desire()] if with_desire else [],
        "narrative_cache": memories or [],
    }
    return npc


def _event(npc_id: str = "maid_lusya", text: str = "уединение в лесу", t: str = "npc_moved") -> SimpleNamespace:
    return SimpleNamespace(type=t, source=npc_id, target_id="", payload={"content": text})


@pytest.fixture()
def flag_on(monkeypatch):
    monkeypatch.setenv("LIFE_COMMITMENTS_ENABLED", "1")


def test_flag_default_off():
    """Default OFF = полный no-op (INV-GLC-NOOP)."""
    import os

    saved = os.environ.pop("LIFE_COMMITMENTS_ENABLED", None)
    try:
        assert life_commitments_enabled() is False
    finally:
        if saved is not None:
            os.environ["LIFE_COMMITMENTS_ENABLED"] = saved


def test_birth_from_life(flag_on):
    """Рождение: устоявшееся желание + свежая запись тика + история подкреплений."""
    npc = _npc(
        memories=[
            _memory("жила в уединении в горах", tick=5),
            _memory("уединение у моря", tick=40),
        ]
    )
    proposal = detect_life_commitment(npc, [_event(text="ищет уединения")], tick=50)
    assert proposal is not None
    assert proposal.predicate == "SOLITARY_LIFE"
    assert proposal.npc_id == "maid_lusya"
    # паспорт: наследует желание + ссылка на триггер
    sources = [p.source for p in proposal.provenance]
    assert "author" in sources and "learned" in sources

    glc_id = apply_commitment_proposal(npc, proposal)
    assert glc_id and glc_id.startswith("glc_")
    commitments = npc["commitments"]
    assert len(commitments) == 1
    validate_life_commitment_dict(commitments[0])  # гейт-структура
    assert commitments[0]["state"] == "ACTIVE"
    assert commitments[0]["born_tick"] == 50


def test_no_vacuum_without_fresh_facts(flag_on):
    """NO-VACUUM: без новых фактов тика решение не рождается (0/0/0)."""
    npc = _npc(
        memories=[
            _memory("жила в уединении", tick=5),
            _memory("уединение у моря", tick=6),
        ]
    )
    # события тика не про этого NPC и без маркеров
    proposal = detect_life_commitment(npc, [_event(npc_id="other", text="торговля")], tick=50)
    assert proposal is None
    assert "commitments" not in npc


def test_no_birth_without_desire(flag_on):
    """Нет желания-основания — нет решения (пустая почва)."""
    npc = _npc(with_desire=False, memories=[_memory("уединение", tick=50), _memory("уединение", tick=49)])
    assert detect_life_commitment(npc, [], 50) is None


def test_no_birth_young_desire(flag_on):
    """Желание моложе порога — не основание (устойчивость)."""
    npc = _npc()
    npc["desires"] = [_desire(born_tick=45)]  # возраст 5 < 10
    npc["narrative_cache"] = [_memory("уединение", tick=50), _memory("уединение", tick=49)]
    assert detect_life_commitment(npc, [], 50) is None


def test_no_birth_single_episode(flag_on):
    """Один эпизод без событий тика — не образ жизни (нужны >=2 или событие)."""
    npc = _npc(memories=[_memory("уединение", tick=50)])
    assert detect_life_commitment(npc, [], 50) is None


def test_contradiction_blocks_birth(flag_on):
    """Социальный факт тика блокирует рождение решения об уединении."""
    npc = _npc(
        memories=[
            _memory("жила в уединении", tick=5),
            _memory("уединение у моря", tick=40),
        ]
    )
    proposal = detect_life_commitment(npc, [_event(text="веселилась вместе с толпой")], tick=50)
    assert proposal is None


def test_idempotent_reinforcement(flag_on):
    """Повторное применение — подкрепление существующего, не дубль."""
    npc = _npc(
        memories=[
            _memory("жила в уединении", tick=5),
            _memory("уединение у моря", tick=40),
        ]
    )
    proposal = detect_life_commitment(npc, [_event()], tick=50)
    first_id = apply_commitment_proposal(npc, proposal)
    second = detect_life_commitment(npc, [_event()], tick=51)
    second_id = apply_commitment_proposal(npc, second)
    assert first_id == second_id
    assert len(npc["commitments"]) == 1
    assert npc["commitments"][0]["last_reinforced_tick"] == 51


def test_contradiction_counts_not_kills(flag_on):
    """Активный GLC + социальный факт тика: счётчик растёт, решение держится."""
    npc = _npc(
        memories=[
            _memory("жила в уединении", tick=5),
            _memory("уединение у моря", tick=40),
        ]
    )
    apply_commitment_proposal(npc, detect_life_commitment(npc, [_event()], tick=50))
    assert apply_life_contradiction(npc, "SOLITARY_LIFE", 60) is True
    assert npc["commitments"][0]["contradiction_count"] == 1
    assert npc["commitments"][0]["state"] == "ACTIVE"
    # без активного — тихий False (нечему противоречить)
    empty = _npc()
    assert apply_life_contradiction(empty, "SOLITARY_LIFE", 1) is False


def test_guarded_off_is_noop(monkeypatch):
    """OFF: guarded-вызов не делает ничего (даже при валидных данных)."""
    monkeypatch.delenv("LIFE_COMMITMENTS_ENABLED", raising=False)
    npc = _npc(
        memories=[
            _memory("жила в уединении", tick=5),
            _memory("уединение у моря", tick=40),
        ]
    )
    ctx = SimpleNamespace(all_npcs_raw=[npc], phase_2_events=[_event()], tick_number=50)
    run_commitment_formation_guarded(ctx=ctx)
    assert "commitments" not in npc


def test_guarded_on_creates(flag_on):
    """ON: guarded-вызов полного цикла — рождение через ctx."""
    npc = _npc(
        memories=[
            _memory("жила в уединении", tick=5),
            _memory("уединение у моря", tick=40),
        ]
    )
    ctx = SimpleNamespace(all_npcs_raw=[npc], phase_2_events=[_event()], tick_number=50)
    run_commitment_formation_guarded(ctx=ctx)
    assert len(npc["commitments"]) == 1


def test_guarded_swallows_errors(monkeypatch, flag_on):
    """D5: ошибка резолвера — деградация канала (лог), не падение тика."""
    npc = {"npc_id": "x"}  # без desires/narrative_cache — структуры нет
    ctx = SimpleNamespace(all_npcs_raw=[npc], phase_2_events=[], tick_number=1)
    # не должно упасть
    run_commitment_formation_guarded(ctx=ctx)


def test_gate_rejects_bad_proposal():
    """Гейт = аудит: чужой предикат/пустое происхождение — отказ."""
    ok = CommitmentProposal(
        npc_id="x",
        predicate="SOLITARY_LIFE",
        tick=1,
        provenance=(ProvenanceEntry(source="author", weight=1.0, origin_ref="desire:d"),),
        trigger="t",
    )
    validate_proposal(ok)
    with pytest.raises(ValueError, match="реестр"):
        validate_proposal(
            CommitmentProposal(npc_id="x", predicate="HERMIT", tick=1, provenance=ok.provenance, trigger="t")
        )
    with pytest.raises(ValueError, match="provenance"):
        validate_proposal(CommitmentProposal(npc_id="x", predicate="SOLITARY_LIFE", tick=1, provenance=(), trigger="t"))


def test_gate_rejects_bad_dict():
    with pytest.raises(ValueError, match="glc_"):
        validate_life_commitment_dict({"life_commitment_id": "xx", "predicate": "SOLITARY_LIFE", "provenance": [1]})
    good = GlobalLifeCommitment(
        life_commitment_id=build_glc_id(1, "x", "SOLITARY_LIFE", 1),
        npc_id="x",
        predicate="SOLITARY_LIFE",
        provenance=(ProvenanceEntry(source="author", weight=1.0, origin_ref="d"),),
    ).to_dict()
    validate_life_commitment_dict(good)


# ── Этап 3: читатель — вес слова в utility ────────────────────────────────


def test_reader_social_penalty(flag_on):
    """Активный SOLITARY_LIFE угнетает социальные интенты (TALK/TRADE/...)."""
    from app.services.npc.commitment_resolver import commitment_utility_modifiers

    npc = _npc()
    apply_commitment_proposal(npc, detect_life_commitment(npc, [_event()], tick=50))
    mods = commitment_utility_modifiers(npc)
    assert mods is not None
    assert mods["talk"] == -0.4
    assert mods["approach"] == -0.4
    # warn/help/intimidate/report не тронуты (консервативный v0)
    assert "warn" not in mods
    assert "help" not in mods


def test_reader_off_returns_none(monkeypatch):
    """OFF = None — байт-идентичный no-op (модификаторы не собираются)."""
    from app.services.npc.commitment_resolver import commitment_utility_modifiers

    monkeypatch.delenv("LIFE_COMMITMENTS_ENABLED", raising=False)
    npc = _npc(memories=[])
    apply_commitment_proposal.__wrapped__ if hasattr(apply_commitment_proposal, "__wrapped__") else None
    # записываем GLC напрямую (флаг не нужен для записи через apply)
    from app.domain.life_commitment import build_glc_id as _bid

    npc["commitments"] = [
        GlobalLifeCommitment(
            life_commitment_id=_bid(1, "x", "SOLITARY_LIFE", 1),
            npc_id="x",
            predicate="SOLITARY_LIFE",
            provenance=(ProvenanceEntry(source="author", weight=1.0, origin_ref="d"),),
        ).to_dict()
    ]
    assert commitment_utility_modifiers(npc) is None


def test_reader_superseded_ignored(flag_on):
    """SUPERSEDED-решение не действует (вес только у ACTIVE)."""
    from app.services.npc.commitment_resolver import commitment_utility_modifiers

    old_id = build_glc_id(1, "x", "SOLITARY_LIFE", 1)
    new_id = build_glc_id(2, "x", "SOLITARY_LIFE", 2)
    old_glc = GlobalLifeCommitment(
        life_commitment_id=old_id,
        npc_id="x",
        predicate="SOLITARY_LIFE",
        provenance=(ProvenanceEntry(source="author", weight=1.0, origin_ref="d"),),
    ).superseded_by_new(new_id, 2)
    new_glc = GlobalLifeCommitment(
        life_commitment_id=new_id,
        npc_id="x",
        predicate="SOLITARY_LIFE",
        born_tick=2,
        last_reinforced_tick=2,
        provenance=(ProvenanceEntry(source="learned", weight=1.0, origin_ref="event:x:2"),),
    )
    npc = {"npc_id": "x", "commitments": [old_glc.to_dict(), new_glc.to_dict()]}
    mods = commitment_utility_modifiers(npc)
    assert mods is not None
    assert mods["talk"] == -0.4  # только ОДИН активный (не суммировался с суперсайдом)


def test_reader_broken_record_skipped(flag_on):
    """Битая запись — лог + skip, не падение (L4)."""
    from app.services.npc.commitment_resolver import commitment_utility_modifiers

    npc = {
        "npc_id": "x",
        "commitments": [
            {"life_commitment_id": "broken", "predicate": "SOLITARY_LIFE"},  # нет provenance
            GlobalLifeCommitment(
                life_commitment_id=build_glc_id(1, "x", "SOLITARY_LIFE", 2),
                npc_id="x",
                predicate="SOLITARY_LIFE",
                provenance=(ProvenanceEntry(source="author", weight=1.0, origin_ref="d"),),
            ).to_dict(),
        ],
    }
    mods = commitment_utility_modifiers(npc)
    assert mods is not None  # живая запись сработала
    assert mods["talk"] == -0.4


def test_apply_modifiers_contract_with_commitment():
    """Modifier Contract: commitment_modifiers аддитивны, вход не мутируется."""
    from app.services.npc.decision_hub import DecisionHub

    scores = {"talk": 1.0, "flee": 2.0}
    mods = {"talk": -0.4}
    result = DecisionHub.apply_modifiers(scores, commitment_modifiers=mods)
    assert result["talk"] == 0.6  # аддитивно
    assert result["flee"] == 2.0  # не задет
    assert scores["talk"] == 1.0  # вход не мутирован (изоляция)


# ── Гейт Этапа 3: диф-тест argmax (вес слова меняет решение) ──────────────


def _hub_npc() -> tuple:
    """Минимальный стенд DecisionHub (прецедент test_phase3_spatial_social)."""
    from app.domain.identity_events import EffectiveDrives
    from app.models.npc_state import EmotionTag, NPCPersonality, NPCState, NPCTier, WillState
    from app.services.npc.decision_hub import EventContext

    state = NPCState(npc_id="tavern_keeper_tornin", stress=20.0, will_state=WillState.FREE, emotion=EmotionTag.NEUTRAL)
    personality = NPCPersonality(
        npc_id="tavern_keeper_tornin",
        tier=NPCTier.MAJOR,
        drives_base={"control": 0.5, "significance": 0.3, "fear": 0.1, "desire": 0.1},
        willpower=60.0,
        breakpoint=80.0,
        loyalty_base=50.0,
    )
    drives = EffectiveDrives.from_dict({"control": 0.5, "significance": 0.5, "fear": 0.5, "desire": 0.5})
    event = EventContext(event_type="player_interacts", actor_id="player")
    return state, personality, drives, event


def test_stage3_glc_flips_argmax(flag_on):
    """Гейт Этапа 3: вес слова (commitment_modifiers) меняет argmax решения.
    Сценарий: pending_response_target (Bridge 7) поднимает talk в ландшафт.
    Control: intent=talk. Treatment: тот же вход + активный SOLITARY_LIFE
    (talk −0.4) → talk теряет вершину (давление деформирует выбор)."""
    from app.services.npc.decision_hub import DecisionHub

    state, personality, drives, event = _hub_npc()
    control = DecisionHub().compute(
        state=state,
        personality=personality,
        effective_drives=drives,
        event=event,
        pending_response_target="player",
        topic="ответить: привет",
    )
    assert control.intent.value == "talk", f"контроль: talk обязан выигрывать, получено {control.intent.value}"

    state2, personality2, drives2, event2 = _hub_npc()
    treatment = DecisionHub().compute(
        state=state2,
        personality=personality2,
        effective_drives=drives2,
        event=event2,
        pending_response_target="player",
        topic="ответить: привет",
        commitment_modifiers={"talk": -0.4},  # активный SOLITARY_LIFE
    )
    assert treatment.intent.value != "talk", (
        "вес слова обязан сместить argmax: SOLITARY_LIFE давит talk ниже альтернатив"
    )


def test_stage3_no_flag_no_flip(monkeypatch):
    """OFF: те же входы без commitment-штрафа — talk остаётся (no-op)."""
    from app.services.npc.decision_hub import DecisionHub

    monkeypatch.delenv("LIFE_COMMITMENTS_ENABLED", raising=False)
    state, personality, drives, event = _hub_npc()
    result = DecisionHub().compute(
        state=state,
        personality=personality,
        effective_drives=drives,
        event=event,
        pending_response_target="player",
        topic="ответить: привет",
    )
    assert result.intent.value == "talk"
