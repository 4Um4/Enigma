# backend/tests/micro/test_life_commitment.py
"""
path: /project/backend/tests/micro/test_life_commitment.py
Назначение: LIFE-1 ADR-O-457 — универсальная форма GlobalLifeCommitment:
    решение может быть о ЛЮБОМ желании (вердикт Мастера: «уединение — лишь
    пример одного из сотни желаний»); профиль класса (эффект/биография без
    веса); round-trip; закрытая ФОРМА (fail-loud); пересмотр через новое
    решение.
Зависимости: app.domain.life_commitment, app.domain.desire (ProvenanceEntry).
Основные сущности: GlobalLifeCommitment, GLC_CLASS_PROFILE, glc_profile_for.
"""

import json

import pytest

from app.core.constants import TICKS_PER_DAY
from app.domain.desire import ProvenanceEntry
from app.domain.life_commitment import (
    GlobalLifeCommitment,
    LifeCommitmentState,
    build_glc_id,
    glc_profile_for,
)


def _prov() -> tuple:
    """Происхождение: авторское желание + ссылка на канон (L-M1)."""
    return (
        ProvenanceEntry(source="author", weight=0.7, origin_ref="desire:d:solitude"),
        ProvenanceEntry(source="need", weight=0.3, origin_ref="chronicle:m-01"),
    )


def _glc(focus="solitude", **kw) -> GlobalLifeCommitment:
    params = dict(
        life_commitment_id=build_glc_id(42, "maid_lusya", focus, 1),
        npc_id="maid_lusya",
        focus=focus,
        provenance=_prov(),
    )
    params.update(kw)
    return GlobalLifeCommitment(**params)


def test_universal_any_desire() -> None:
    """Вердикт Мастера: решение может быть о ЛЮБОМ желании — форма одна,
    темы не перечислимы; два разных фокуса — два разных решения."""
    hermit = _glc(focus="solitude")
    merchant = _glc(focus="wealth", stance="approach")
    assert hermit.focus == "solitude" and merchant.focus == "wealth"
    assert hermit.life_commitment_id != merchant.life_commitment_id


def test_class_profile_known_vs_unknown() -> None:
    """Класс в профиле — stance+эффект; класс вне профиля — биография БЕЗ
    веса (пустой effect валиден — «возможность, не обязанность»)."""
    prof = glc_profile_for("solitude")
    assert prof is not None and prof["stance"] == "avoid" and prof["effect"]["talk"] == -0.4
    assert glc_profile_for("wealth") is None
    assert _glc(focus="wealth").effect == ()


def test_roundtrip_full() -> None:
    """§12.2: to_dict → from_dict — поле-в-поле (вкл. лексикон и эффект)."""
    src_obj = _glc(goal_lexicon=("уедин", "тишин"), effect=(("talk", -0.4), ("trade", -0.2)))
    restored = GlobalLifeCommitment.from_dict(json.loads(json.dumps(src_obj.to_dict())))
    assert restored == src_obj


def test_id_determinism() -> None:
    assert build_glc_id(7, "a", "solitude", 1) == build_glc_id(7, "a", "solitude", 1)
    assert build_glc_id(7, "a", "solitude", 1) != build_glc_id(8, "a", "solitude", 1)
    assert build_glc_id(7, "a", "solitude", 1).startswith("glc_")


def test_fail_loud_form() -> None:
    """Закрытая ФОРМА (не тема): id-префикс, пустой фокус, фокус с пробелом,
    пустое происхождение, неверная stance, SUPERSEDED без преемника,
    effect вне границ."""
    with pytest.raises(ValueError, match="glc_"):
        GlobalLifeCommitment(life_commitment_id="xx", npc_id="a", focus="solitude", provenance=_prov())
    with pytest.raises(ValueError, match="GLC.focus"):
        _glc(focus="")
    with pytest.raises(ValueError, match="GLC.focus"):
        _glc(focus="мирная жизнь")
    with pytest.raises(ValueError, match="provenance"):
        GlobalLifeCommitment(
            life_commitment_id=build_glc_id(1, "a", "f", 1), npc_id="a", focus="f", provenance=()
        )
    # enum-конструктор бросает раньше проверки домена: сообщение
    # "'sideways' is not a valid LifeStance"
    with pytest.raises(ValueError, match="Stance"):
        _glc(stance="sideways")
    with pytest.raises(ValueError, match="superseded_by"):
        _glc(state="SUPERSEDED")
    with pytest.raises(ValueError, match="вне"):
        _glc(effect=(("talk", -1.5),))


def test_state_normalization_from_string() -> None:
    g = _glc(state="SUPERSEDED", superseded_by="glc_" + "0" * 28 + "1")
    assert g.state is LifeCommitmentState.SUPERSEDED and g.superseded_by


def test_reinforcement_and_contradiction() -> None:
    g = _glc(born_tick=42)
    r = g.with_reinforcement(50)
    assert r.last_reinforced_tick == 50 and r.born_tick == 42 and r.contradiction_count == 0
    c = g.with_contradiction(60)
    # противоречие не гасит решение (вердикт Мастера: «человек может менять
    # любое решение» — смена = новое решение, не износ)
    assert c.contradiction_count == 1 and c.state is LifeCommitmentState.ACTIVE


def test_supersession_chain() -> None:
    """Пересмотр: смена = НОВОЕ решение; старое SUPERSEDED с ссылкой;
    цепь происхождения сохраняется; реактивация старого не предусмотрена."""
    old = _glc()
    late = 70 * 365 * TICKS_PER_DAY
    new = _glc(focus="wealth", life_commitment_id=build_glc_id(late, "maid_lusya", "wealth", 1))
    superseded = old.superseded_by_new(new.life_commitment_id, late)
    assert superseded.state is LifeCommitmentState.SUPERSEDED
    assert superseded.superseded_by == new.life_commitment_id
    assert superseded.provenance == old.provenance
    with pytest.raises(ValueError, match="glc_"):
        old.superseded_by_new("bad_id", late)