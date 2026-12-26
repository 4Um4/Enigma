# path: /project/backend/app/domain/life_commitment.py
# Назначение: LIFE-1 (ADR-O-455, ADR-O-457) — GlobalLifeCommitment (GLC):
#   универсальная форма принятого агентом решения о способе жить. ВЕРДИКТ
#   МАСТЕРА 2026-12-24: «уединение — лишь пример одного из сотни желаний;
#   нужно ЛЮБОЕ желание — в этом смысл движка; возможность для чего угодно,
#   но не обязанность». Закрытый реестр ТЕМ удалён. GLC рождается из ЛЮБОГО
#   желания (focus = subject_class); utility-эффект — только для классов с
#   известной семантикой (открытый GLC_CLASS_PROFILE; класс без профиля —
#   биография БЕЗ веса, честный no-op). Расширение профиля = строка.
#   Приватность (§17): решение — приватный факт агента (обет — LIFE-3).
#   Пересмотр: смена = НОВОЕ решение (старое SUPERSEDED с superseded_by);
#   противоречия без преемника решение НЕ гасят — счётчик копится.
# Зависимости: app.domain.desire (ProvenanceEntry — L-M1-цепь).
# Основные сущности: GlobalLifeCommitment, LifeCommitmentState, LifeStance,
#   GLC_CLASS_PROFILE, glc_profile_for, build_glc_id.

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from enum import Enum
from typing import Any, Dict, Optional, Tuple

from app.domain.desire import ProvenanceEntry

_K_ID = "life_commitment_id"
_K_NPC = "npc_id"
_K_FOCUS = "focus"
_K_STANCE = "stance"
_K_STATE = "state"
_K_BORN = "born_tick"
_K_REINFORCED = "last_reinforced_tick"
_K_CONTRA = "contradiction_count"
_K_SUPERSEDED_BY = "superseded_by"
_K_LEXICON = "goal_lexicon"
_K_EFFECT = "effect"
_K_PROVENANCE = "provenance"


class LifeCommitmentState(str, Enum):
    ACTIVE = "ACTIVE"
    SUPERSEDED = "SUPERSEDED"


class LifeStance(str, Enum):
    APPROACH = "approach"
    AVOID = "avoid"


# Открытый профиль классов образа жизни (вердикт Мастера: «любое желание»);
# класс БЕЗ профиля — GLC живёт как биография БЕЗ utility-веса. Ключи effect
# = Intent.value НИЖНИЙ регистр (урок Этапа 3: TALK-верхний тихо
# игнорировался apply_modifiers).
GLC_CLASS_PROFILE: Dict[str, Dict[str, Any]] = {
    "solitude": {
        "stance": "avoid",
        # CALIBRATION_CANDIDATE (перенос Этапа 3): угнетать «общение ради
        # общения»; warn/help/intimidate/report не тронуты.
        "effect": {
            "talk": -0.4,
            "trade": -0.4,
            "offer_job": -0.4,
            "request_service": -0.4,
            "spread_rumor": -0.4,
            "call_for_help": -0.4,
            "approach": -0.4,
        },
    },
}


def glc_profile_for(focus: str) -> Optional[Dict[str, Any]]:
    """Профиль класса образа жизни; None — движок не знает семантику класса."""
    return GLC_CLASS_PROFILE.get((focus or "").strip().lower())


def build_glc_id(tick: int, npc_id: str, focus: str, ordinal: int) -> str:
    """Детерминированный id (md5; uuid4 запрещён — ADR-O-301)."""
    raw = f"{int(tick)}:{npc_id}:{(focus or '').strip()}:{int(ordinal)}"
    return "glc_" + hashlib.md5(raw.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class GlobalLifeCommitment:
    """Принятое решение о способе жить — универсальная форма (любое желание).

    INVARIANT (L-M4 Causal Opacity): provenance описывает ФАКТИЧЕСКУЮ
    причинную структуру рождения решения; NPC не обязан «знать» причину
    собственного поведения — само-модель (LIFE-2) читает её иначе.
    """

    life_commitment_id: str
    npc_id: str
    focus: str
    stance: LifeStance = LifeStance.APPROACH
    state: LifeCommitmentState = LifeCommitmentState.ACTIVE
    born_tick: int = 0
    last_reinforced_tick: int = 0
    contradiction_count: int = 0
    superseded_by: Optional[str] = None
    goal_lexicon: Tuple[str, ...] = ()
    effect: Tuple[Tuple[str, float], ...] = ()
    provenance: Tuple[ProvenanceEntry, ...] = ()

    def __post_init__(self) -> None:
        # Строки — легальный вход формы (тесты, снапшоты): нормализация живая,
        # mypy её не видит (поле аннотировано LifeStance) — unreachable-метка.
        if not isinstance(self.stance, LifeStance):
            object.__setattr__(self, "stance", LifeStance(self.stance))  # type: ignore[unreachable]
        if not isinstance(self.state, LifeCommitmentState):
            object.__setattr__(self, "state", LifeCommitmentState(self.state))  # type: ignore[unreachable]
        if not self.life_commitment_id.startswith("glc_"):
            raise ValueError(f"life_commitment_id обязан начинаться с glc_: {self.life_commitment_id!r}")
        if not self.npc_id:
            raise ValueError("GLC без npc_id — нарушение детерминизма")
        focus = (self.focus or "").strip()
        if not focus or any(ch.isspace() for ch in focus):
            raise ValueError(f"GLC.focus — slug класса цели без пробелов, получено {self.focus!r}")
        object.__setattr__(self, "focus", focus)
        if not self.provenance:
            raise ValueError("GLC без provenance — решение без происхождения запрещено")
        if self.state is LifeCommitmentState.SUPERSEDED and not self.superseded_by:
            raise ValueError("SUPERSEDED без ссылки на преемника (superseded_by)")
        for intent, delta in self.effect:
            if not -1.0 <= float(delta) <= 1.0:
                raise ValueError(f"effect-дельта вне [-1..1]: {intent}={delta}")

    def to_dict(self) -> Dict[str, Any]:
        return {
            _K_ID: self.life_commitment_id,
            _K_NPC: self.npc_id,
            _K_FOCUS: self.focus,
            _K_STANCE: self.stance.value,
            _K_STATE: self.state.value,
            _K_BORN: int(self.born_tick),
            _K_REINFORCED: int(self.last_reinforced_tick),
            _K_CONTRA: int(self.contradiction_count),
            _K_SUPERSEDED_BY: self.superseded_by,
            _K_LEXICON: list(self.goal_lexicon),
            _K_EFFECT: {intent: round(float(delta), 4) for intent, delta in self.effect},
            _K_PROVENANCE: [p.to_dict() for p in self.provenance],
        }

    @staticmethod
    def from_dict(d: Dict[str, Any]) -> "GlobalLifeCommitment":
        effect_raw = d.get(_K_EFFECT, {}) or {}
        effect = tuple(sorted((str(k), float(v)) for k, v in effect_raw.items()))
        return GlobalLifeCommitment(
            life_commitment_id=str(d.get(_K_ID, "")),
            npc_id=str(d.get(_K_NPC, "")),
            focus=str(d.get(_K_FOCUS, "")),
            # Персистентный путь — типо-честная конверсия (не сырая строка).
            stance=LifeStance(str(d.get(_K_STANCE, LifeStance.APPROACH.value))),
            state=LifeCommitmentState(str(d.get(_K_STATE, LifeCommitmentState.ACTIVE.value))),
            born_tick=int(d.get(_K_BORN, 0) or 0),
            last_reinforced_tick=int(d.get(_K_REINFORCED, 0) or 0),
            contradiction_count=int(d.get(_K_CONTRA, 0) or 0),
            superseded_by=d.get(_K_SUPERSEDED_BY) or None,
            goal_lexicon=tuple(str(w) for w in (d.get(_K_LEXICON, []) or [])),
            effect=effect,
            provenance=tuple(ProvenanceEntry.from_dict(p) for p in d.get(_K_PROVENANCE, [])),
        )

    def with_reinforcement(self, tick: int) -> "GlobalLifeCommitment":
        """Подкрепление: метка последнего факта обновляется, решение не
        переоценивается (подкрепление ≠ усиление веса)."""
        return GlobalLifeCommitment(
            life_commitment_id=self.life_commitment_id,
            npc_id=self.npc_id,
            focus=self.focus,
            stance=self.stance,
            state=self.state,
            born_tick=self.born_tick,
            last_reinforced_tick=int(tick),
            contradiction_count=self.contradiction_count,
            superseded_by=self.superseded_by,
            goal_lexicon=self.goal_lexicon,
            effect=self.effect,
            provenance=self.provenance,
        )

    def with_contradiction(self, tick: int) -> "GlobalLifeCommitment":
        """Противоречие: счётчик растёт, решение ПРОДОЛЖАЕТ действовать —
        противоречия без созревшего преемника решение не гасят."""
        return GlobalLifeCommitment(
            life_commitment_id=self.life_commitment_id,
            npc_id=self.npc_id,
            focus=self.focus,
            stance=self.stance,
            state=self.state,
            born_tick=self.born_tick,
            last_reinforced_tick=int(tick),
            contradiction_count=self.contradiction_count + 1,
            superseded_by=self.superseded_by,
            goal_lexicon=self.goal_lexicon,
            effect=self.effect,
            provenance=self.provenance,
        )

    def superseded_by_new(self, new_id: str, tick: int) -> "GlobalLifeCommitment":
        """Смена решения: старое → SUPERSEDED с ссылкой на преемника; паспорт
        происхождения сохраняется. Реактивация не предусмотрена."""
        if not str(new_id).startswith("glc_"):
            raise ValueError(f"superseded_by_new: преемник без glc_-префикса: {new_id!r}")
        return GlobalLifeCommitment(
            life_commitment_id=self.life_commitment_id,
            npc_id=self.npc_id,
            focus=self.focus,
            stance=self.stance,
            state=LifeCommitmentState.SUPERSEDED,
            born_tick=self.born_tick,
            last_reinforced_tick=int(tick),
            contradiction_count=self.contradiction_count,
            superseded_by=str(new_id),
            goal_lexicon=self.goal_lexicon,
            effect=self.effect,
            provenance=self.provenance,
        )
