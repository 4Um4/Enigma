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
