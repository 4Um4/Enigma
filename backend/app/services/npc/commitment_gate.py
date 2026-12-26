"""
path: /project/backend/app/services/npc/commitment_gate.py
Назначение: LIFE-1 (ADR-O-457) — CommitmentGate: мембрана-валидатор перед
    записью GlobalLifeCommitment (гейт = аудит, НЕ писатель). Валидирует
    ФОРМУ решения (id, фокус-slug, направленность, происхождение, границы
    эффекта, state-переходы) — НЕ тему: вердикт Мастера 2026-12-24 —
    решение может быть о чём угодно («любое желание»). Нарушение = ValueError.
Зависимости: app.domain.life_commitment.
Основные сущности: validate_proposal, validate_life_commitment_dict.
"""

from __future__ import annotations

from typing import Any, Dict

from app.core.loud_getattr import loud_getattr
from app.domain.life_commitment import LifeStance


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def _valid_focus(value: Any) -> bool:
    focus = str(value or "").strip()
    return bool(focus) and not any(ch.isspace() for ch in focus)


def validate_proposal(proposal: Any) -> None:
    """Валидация CommitmentProposal перед записью (fail-loud): форма, не тема."""
    _require(proposal is not None, "CommitmentGate: proposal отсутствует")
    _require(str(loud_getattr(proposal, "npc_id", "")) != "", "CommitmentGate: proposal без npc_id")
    _require(
        _valid_focus(loud_getattr(proposal, "focus", "")),
        f"CommitmentGate: фокус обязателен и без пробелов: {loud_getattr(proposal, 'focus', '')!r}",
    )
    stance = str(loud_getattr(proposal, "stance", "approach"))
    _require(
        stance in (LifeStance.APPROACH.value, LifeStance.AVOID.value),
        f"CommitmentGate: недопустимая stance={stance!r}",
    )
    _require(int(loud_getattr(proposal, "tick", -1)) >= 0, "CommitmentGate: некорректный tick")
    provenance = loud_getattr(proposal, "provenance", None)
    _require(
        bool(provenance),
        "CommitmentGate: proposal без provenance — решение без происхождения запрещено",
    )


def validate_life_commitment_dict(d: Dict[str, Any]) -> None:
    """Валидация dict-формы: форма, происхождение, границы эффекта. Не пишет
    и не чинит — только суд."""
    _require(isinstance(d, dict), "CommitmentGate: запись не dict")
    _require(
        str(d.get("life_commitment_id", "")).startswith("glc_"),
        "CommitmentGate: life_commitment_id обязан начинаться с glc_",
    )
    _require(bool(d.get("npc_id")), "CommitmentGate: запись без npc_id")
    _require(
        _valid_focus(d.get("focus", "")),
        f"CommitmentGate: фокус обязателен и без пробелов: {d.get('focus')!r}",
    )
    _require(bool(d.get("provenance")), "CommitmentGate: пустой provenance запрещён")
    state = str(d.get("state", "ACTIVE"))
    _require(state in ("ACTIVE", "SUPERSEDED"), f"CommitmentGate: недопустимое state={d.get('state')!r}")
    if state == "SUPERSEDED":
        _require(bool(d.get("superseded_by")), "CommitmentGate: SUPERSEDED без superseded_by")
    stance = str(d.get("stance", "approach"))
    _require(
        stance in (LifeStance.APPROACH.value, LifeStance.AVOID.value),
        f"CommitmentGate: недопустимая stance={stance!r}",
    )
    for k, v in (d.get("effect", {}) or {}).items():
        _require(-1.0 <= float(v) <= 1.0, f"CommitmentGate: effect-дельта вне [-1..1]: {k}={v}")
