"""
path: /project/backend/app/services/npc/commitment_gate.py
Назначение: LIFE-1 Этап 2 — CommitmentGate: мембрана-валидатор перед записью
    GlobalLifeCommitment (по образу ConclusionGate/DeltaGate: гейт = аудит,
    НЕ писатель). Закрытый реестр предикатов, обязательность происхождения,
    идемпотентность смысла (один активный GLC на предиката — на стороне
    резолвера). Нарушение = ValueError (громко, L4).
Зависимости: app.domain.life_commitment.
Основные сущности: validate_proposal, validate_life_commitment_dict.
"""

from __future__ import annotations

from typing import Any, Dict

from app.core.loud_getattr import loud_getattr
from app.domain.life_commitment import GLC_PREDICATES


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def validate_proposal(proposal: Any) -> None:
    """Валидация CommitmentProposal перед записью (fail-loud)."""
    _require(proposal is not None, "CommitmentGate: proposal отсутствует")
    _require(
        loud_getattr(proposal, "npc_id", "") != "",
        "CommitmentGate: proposal без npc_id",
    )
    predicate = loud_getattr(proposal, "predicate", "")
    _require(
        predicate in GLC_PREDICATES,
        f"CommitmentGate: predicate '{predicate}' вне закрытого реестра {GLC_PREDICATES}",
    )
    _require(
        int(loud_getattr(proposal, "tick", -1)) >= 0,
        "CommitmentGate: некорректный tick",
    )
    provenance = loud_getattr(proposal, "provenance", None)
    _require(
        bool(provenance),
        "CommitmentGate: proposal без provenance — решение без происхождения запрещено",
    )


def validate_life_commitment_dict(d: Dict[str, Any]) -> None:
    """Валидация dict-формы (перед записью/при чтении чужих данных): структура,
    реестр, происхождение. Не пишет и не чинит — только суд."""
    _require(isinstance(d, dict), "CommitmentGate: запись не dict")
    _require(
        str(d.get("life_commitment_id", "")).startswith("glc_"),
        "CommitmentGate: life_commitment_id обязан начинаться с glc_",
    )
    _require(
        d.get("predicate") in GLC_PREDICATES,
        f"CommitmentGate: predicate '{d.get('predicate')}' вне закрытого реестра",
    )
    _require(bool(d.get("provenance")), "CommitmentGate: пустой provenance запрещён")
    _require(
        d.get("state", "ACTIVE") in ("ACTIVE", "SUPERSEDED"),
        f"CommitmentGate: недопустимое state={d.get('state')!r}",
    )
    if d.get("state") == "SUPERSEDED":
        _require(
            bool(d.get("superseded_by")),
            "CommitmentGate: SUPERSEDED без superseded_by",
        )
