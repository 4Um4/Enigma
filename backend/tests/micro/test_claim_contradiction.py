# path: backend/tests/micro/test_claim_contradiction.py
# Назначение: ADR-O-454B V1 — rules-кейсы детектора противоречия клеймам
#   (примеры «Ками» из разбора аудитора; ТЗ ADR-O-454 §3). Без LLM.
# Зависимости: claim_contradiction; dom/epistemology.Predicate.
# Основные сущности: test_lvl1_*, test_lvl3_*, test_resolve_*, test_fallback_*.

from types import SimpleNamespace

from app.domain.epistemology import Predicate
from app.services.verbalization.claim_contradiction import (
    _FALLBACK_POOL,
    detect_claim_contradiction,
    fallback_name_reply,
    resolve_known_name,
)

KNOWN = "Ками"


# ── Уровень 1: детектируется ──
def test_lvl1_negation_of_introduction() -> None:
    assert detect_claim_contradiction("Ками? Ты мне имени не называл.", KNOWN)

def test_lvl1_negation_of_knowledge() -> None:
    assert detect_claim_contradiction("Я не знаю твоего имени.", KNOWN)

def test_lvl1_name_query() -> None:
    assert detect_claim_contradiction("Как тебя зовут?", KNOWN)

def test_lvl1_past_tense_query() -> None:
    assert detect_claim_contradiction("А как тебя звали-то? Я забыл.", KNOWN)

# ── Уровень 3: не флагуется ──
def test_lvl3_uncertainty_not_flagged() -> None:
    assert detect_claim_contradiction(
        "Ты говорил, что ты Ками, но я не уверен, что могу тебе доверять.", KNOWN
    ) is None

def test_lvl3_identity_question_not_flagged() -> None:
    # Знание имени ≠ знание человека (ТЗ §3)
    assert detect_claim_contradiction("Кто ты такой?", KNOWN) is None

def test_positive_use_not_flagged() -> None:
    assert detect_claim_contradiction("Ками, рад знакомству. Что тебе нужно?", KNOWN) is None

def test_own_name_not_flagged() -> None:
    # Отрицание СВОЕГО имени — не противоречие клейму имени игрока
    assert detect_claim_contradiction("Я не назову своего имени.", KNOWN) is None

def test_unknown_name_pass() -> None:
    # Клейма нет — «как тебя зовут?» легитимен
    assert detect_claim_contradiction("Как тебя зовут?", None) is None

def test_empty_text_pass() -> None:
    assert detect_claim_contradiction("", KNOWN) is None

# ── resolve_known_name (§17: только свой store) ──
def _rec(subj, pred, obj, conf=0.9, tick=1, polarity=True):
    return SimpleNamespace(
        proposition=SimpleNamespace(subject_id=subj, predicate=pred, object_id=obj, polarity=polarity),
        confidence=conf,
        last_updated_tick=tick,
    )

def test_resolve_name_positive() -> None:
    recs = [_rec("player", Predicate.NAME, "Ками"), _rec("player", Predicate.INSULTED, "npc1")]
    assert resolve_known_name(recs, "player") == "Ками"

def test_resolve_negative_polarity_ignored() -> None:
    recs = [_rec("player", Predicate.NAME, "Ками", polarity=False)]
    assert resolve_known_name(recs, "player") is None

def test_resolve_latest_wins() -> None:
    recs = [_rec("player", Predicate.NAME, "Старое", tick=1), _rec("player", Predicate.NAME, "Ками", tick=2)]
    assert resolve_known_name(recs, "player") == "Ками"

def test_resolve_none_without_name_claims() -> None:
    assert resolve_known_name([_rec("player", Predicate.INSULTED, "npc1")], "player") is None

def test_resolve_other_subjects_skipped() -> None:
    # чужие NAME-клеймы (не про игрока) не дают имени игрока
    assert resolve_known_name([_rec("npc2", Predicate.NAME, "Ками")], "player") is None

# ── Fallback-пул (детерминизм) ──
def test_fallback_deterministic() -> None:
    a = fallback_name_reply("camp", "npc1", "Ками")
    b = fallback_name_reply("camp", "npc1", "Ками")
    assert a == b
    assert "Ками" in a

def test_fallback_in_pool() -> None:
    pool = [p.format(name="Ками") for p in _FALLBACK_POOL]
    for npc in ("npc1", "npc2", "npc3", "npc4"):
        assert fallback_name_reply("camp", npc, "Ками") in pool
