# backend/tests/micro/test_life_commitment.py
"""
path: /project/backend/tests/micro/test_life_commitment.py
Назначение: LIFE-1 Этап 1 — контракт GlobalLifeCommitment (GLC): round-trip,
    закрытый реестр предикатов (fail-loud), детерминизм id, пересмотр через
    новое решение (supersede), счётчик противоречий без гашения решения,
    восстановление provenance.
Зависимости: app.domain.life_commitment, app.domain.desire (ProvenanceEntry).
Основные сущности: GlobalLifeCommitment.
"""

import pytest

from app.core.constants import TICKS_PER_DAY
from app.domain.desire import ProvenanceEntry
from app.domain.life_commitment import (
    GLC_PREDICATES,
    GlobalLifeCommitment,
    LifeCommitmentState,
    build_glc_id,
)


def _make_provenance() -> tuple:
    """Происхождение по ТЗ: авторское желание + ссылка на канон."""
    return (
        ProvenanceEntry(source="author", weight=0.7, origin_ref="desire:escape_south"),
        ProvenanceEntry(source="need", weight=0.3, origin_ref="chronicle:m-03"),
    )


def _make_glc() -> GlobalLifeCommitment:
    return GlobalLifeCommitment(
        life_commitment_id=build_glc_id(42, "maid_lusya", "SOLITARY_LIFE", 1),
        npc_id="maid_lusya",
        predicate="SOLITARY_LIFE",
        born_tick=42,
        last_reinforced_tick=42,
        provenance=_make_provenance(),
    )


def test_glc_roundtrip():
    """§12.2: from_dict(to_dict(x)) сохраняет все поля (write-all-read-all)."""
    glc = _make_glc()
    restored = GlobalLifeCommitment.from_dict(glc.to_dict())
    assert restored == glc
    assert restored.life_commitment_id == glc.life_commitment_id
    assert restored.predicate == "SOLITARY_LIFE"
    assert restored.state is LifeCommitmentState.ACTIVE
    assert restored.born_tick == 42
    assert len(restored.provenance) == 2
    assert restored.provenance[0].origin_ref == "desire:escape_south"


def test_glc_id_deterministic():
    """ADR-O-301-дух: одинаковые входы — одинаковый id; разные — разные."""
    a = build_glc_id(42, "maid_lusya", "SOLITARY_LIFE", 1)
    b = build_glc_id(42, "maid_lusya", "SOLITARY_LIFE", 1)
    c = build_glc_id(43, "maid_lusya", "SOLITARY_LIFE", 1)
    d = build_glc_id(42, "maid_lusya", "SOLITARY_LIFE", 2)
    assert a == b
    assert a != c
    assert a != d
    assert a.startswith("glc_")


def test_glc_predicate_registry_fail_loud():
    """Закрытый реестр: неизвестный предикат — громкий отказ, не тихое принятие."""
    with pytest.raises(ValueError, match="вне закрытого"):
        GlobalLifeCommitment(
            life_commitment_id=build_glc_id(1, "x", "HERMIT_MODE", 0),
            npc_id="x",
            predicate="HERMIT_MODE",
            provenance=_make_provenance(),
        )
    assert GLC_PREDICATES == ("SOLITARY_LIFE",)


def test_glc_empty_provenance_forbidden():
    """Решение без происхождения запрещено (запрет 3 CCH: причина без origin)."""
    with pytest.raises(ValueError, match="пустой provenance"):
        GlobalLifeCommitment(
            life_commitment_id=build_glc_id(1, "x", "SOLITARY_LIFE", 0),
            npc_id="x",
            predicate="SOLITARY_LIFE",
            provenance=(),
        )


def test_glc_bad_id_forbidden():
    """id обязан приходить из build_glc_id (префикс glc_) — не uuid4/ручная строка."""
    with pytest.raises(ValueError, match="glc_"):
        GlobalLifeCommitment(
            life_commitment_id="abc123",
            npc_id="x",
            predicate="SOLITARY_LIFE",
            provenance=_make_provenance(),
        )


def test_glc_state_normalization():
    """Строка из JSON нормализуется в enum (прецедент ProvenanceEntry)."""
    d = _make_glc().to_dict()
    d["state"] = "SUPERSEDED"
    d["superseded_by"] = build_glc_id(99, "maid_lusya", "SOLITARY_LIFE", 2)
    restored = GlobalLifeCommitment.from_dict(d)
    assert restored.state is LifeCommitmentState.SUPERSEDED
    assert restored.superseded_by.startswith("glc_")


def test_glc_supersede_requires_successor():
    """SUPERSEDED без ссылки на преемника — невалидно (контракт замещения)."""
    with pytest.raises(ValueError, match="superseded_by"):
        GlobalLifeCommitment(
            life_commitment_id=build_glc_id(1, "x", "SOLITARY_LIFE", 0),
            npc_id="x",
            predicate="SOLITARY_LIFE",
            state="SUPERSEDED",
            provenance=_make_provenance(),
        )


def test_glc_contradiction_does_not_kill_decision():
    """Вердикт Мастера: противоречия без созревшего преемника решение НЕ гасят —
    счётчик растёт, состояние остаётся ACTIVE (напряжение «слово vs жизнь»)."""
    glc = _make_glc()
    strained = glc.with_contradiction(50).with_contradiction(51)
    assert strained.contradiction_count == 2
    assert strained.state is LifeCommitmentState.ACTIVE
    assert strained.is_active
    # оригинал не мутирован (frozen)
    assert glc.contradiction_count == 0


def test_glc_supersede_by_new_decision():
    """Смена решения = рождение нового + SUPERSEDED старого с ссылкой;
    вся цепь и provenance сохраняются (пример Мастера: новое решение в 70)."""
    old = _make_glc()
    new_id = build_glc_id(70 * 365 * TICKS_PER_DAY, "maid_lusya", "SOLITARY_LIFE", 2)
    old_glc = old.with_contradiction(10)
    superseded = old_glc.superseded_by_new(new_id, 70 * 365 * TICKS_PER_DAY)
    assert superseded.state is LifeCommitmentState.SUPERSEDED
    assert superseded.superseded_by == new_id
    assert superseded.contradiction_count == 1  # история сохранена
    assert superseded.provenance == old.provenance  # паспорт не теряется
    with pytest.raises(ValueError, match="glc_"):
        old_glc.superseded_by_new("bad_id", 1)


def test_glc_reinforcement_updates_tick_only():
    """Подкрепление обновляет только метку последнего подтверждения."""
    glc = _make_glc()
    reinforced = glc.with_reinforcement(77)
    assert reinforced.last_reinforced_tick == 77
    assert reinforced.born_tick == 42
    assert reinforced.contradiction_count == 0
    assert reinforced.state is LifeCommitmentState.ACTIVE
