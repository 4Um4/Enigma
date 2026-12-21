# -*- coding: utf-8 -*-
# path: backend/tests/micro/test_a4_decomposer_guards.py
# Назначение: Блок А4/Ш5 приёмника — гварды декомпозиции против догадок:
#   точный roster-match проходит без вопроса; опечатка и неизвестное лицо
#   получают roster_mismatch-вопрос (UNKNOWN_PERSON/LEAVE_WHITE_SPOT доступны,
#   RESOLVED не выдаётся), confidence понижен; событие в будущем -> SeederError.
# Зависимости: app.services.chronicle.decomposition_normalizer, chronicle_seeder.
# Основные сущности: 4 теста.

from __future__ import annotations

import json

import pytest

from app.services.chronicle import decomposition_normalizer as dn_mod
from app.services.chronicle.chronicle_seeder import SeederError, build_seed_memories
from app.services.chronicle.decomposition_normalizer import ChronicleDecompositionNormalizer
from app.domain.chronicle import ChronicleDocument, ChronicleEntry, EntityRef, EntityRefKind, EntryKind, EntryProvenance

ROSTER = {"blacksmith_orm": "Кузнец Орм", "maid_lusya": "Люся", "guard_borko": "Стражник Борко"}


def _rel(hint: str, summary: str = "связь", confidence: float = 0.8) -> str:
    return json.dumps({"items": [{"kind": "RELATIONSHIP", "draft_payload": {
        "summary": summary, "target_hint": hint, "nature": "trust", "valence": "positive"},
        "confidence": confidence}]})


def _norm(hint: str, summary: str = "связь"):
    return ChronicleDecompositionNormalizer.normalize(
        _rel(hint, summary), chronicle_id="maid_lusya", fragment_ord=0,
        roster=ROSTER, subject_id="maid_lusya")


def test_exact_roster_match_no_question_no_penalty():
    """Точное совпадение с display_name ростера (cross-NPC) — без вопроса,
    confidence автора сохраняется. Механизм не наказывает точные знания."""
    items = _norm("Кузнец Орм", "Орм ковал у горна")
    it = items[0]
    q = it.question
    assert q is None or not q.question_id.startswith("roster_mismatch"), "точный match не должен давать roster_mismatch: %r" % q
    assert it.confidence >= 0.8, "confidence не должен понижаться: %r" % it.confidence


def test_typo_never_guesses_npc(monkeypatch):
    """Опечатка («Барко» при alias борько/борко в реестре) — НЕ резолвится наугад:
    roster_mismatch-вопрос с опциями SELECT_EXISTING/UNKNOWN_PERSON/LEAVE_WHITE_SPOT.
    Неизвестное происхождение лучше ложного."""
    monkeypatch.setattr(dn_mod, "_REGISTRY_CACHE", {"борько": "guard_borko", "борко": "guard_borko"})
    items = _norm("Барко", "Барко подошёл к кухне")
    it = items[0]
    q = it.question
    assert q is not None and q.question_id == "roster_mismatch_0", "опечатка обязана дать roster_mismatch: %r" % q
    assert it.confidence <= 0.4, "confidence понижен: %r" % it.confidence
    opts = q.options
    from app.domain.chronicle import ClarificationOption
    assert ClarificationOption.UNKNOWN_PERSON in opts and ClarificationOption.LEAVE_WHITE_SPOT in opts


def test_unknown_person_white_spot_not_resolved(monkeypatch):
    """Неизвестное лицо («писарь квартальной управы») — roster_mismatch,
    резолва в существующего NPC нет, UNKNOWN_PERSON/LEAVE_WHITE_SPOT доступны."""
    monkeypatch.setattr(dn_mod, "_REGISTRY_CACHE", {})
    items = _norm("писарь квартальной управы", "Писарь донёс в управу")
    it = items[0]
    assert it.question is not None and it.question.question_id.startswith("roster_mismatch")
    from app.domain.chronicle import ClarificationOption
    assert ClarificationOption.UNKNOWN_PERSON in it.question.options
    assert it.confidence <= 0.4


def test_future_event_raises_seeder_error():
    """historical_age(50) > game_start_age(45) — событие в будущем: SeederError,
    а не выдуманный день. Время из будущего — порча данных (chronicle_seeder)."""
    entry = ChronicleEntry(
        entry_id="e_future",
        kind=EntryKind.EVENT,
        subject_id=EntityRef(ref_kind=EntityRefKind.RESOLVED, npc_id="maid_lusya"),
        provenance=EntryProvenance.AUTHOR_CONFIRMED,
        ordinal=10,
        historical_age=50,
        payload={"summary": "будущее событие"},
    )
    doc = ChronicleDocument(
        chronicle_id="maid_lusya", npc_ref="maid_lusya", entries=(entry,), game_start_age=45,
    )
    with pytest.raises(SeederError):
        build_seed_memories("maid_lusya", doc)
