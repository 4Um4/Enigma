"""
path: /project/backend/app/domain/life_commitment.py
Назначение: LIFE-1 (ТЗ «Стоящее обязательство», вердикт Мастера 2026-12-24) —
    GlobalLifeCommitment (GLC): принятое агентом решение о способе жить.
    Стратегический горизонт (вся жизнь), в отличие от тактических обязательств
    поведения (dom/action_commitment.py, ADR-O-363: «что делаю сейчас») —
    слияние двух пространств запрещено (коллизия имён разрешена вердиктом GLC).
    Свойства по ТЗ: рождается только из прожитого (NO-VACUUM — на стороне
    резолвера), несёт паспорт происхождения (L-M1 ProvenanceEntry), меняется
    только НОВЫМ решением (старое -> SUPERSEDED с ссылкой superseded_by;
    противоречия сами по себе решение не гасят — напряжение «слово vs жизнь»
    легально, материал рефлексии LIFE-2). Не черта, не скаляр, не флаг поведения:
    действует только через веса решения (Modifier Contract, читатель Этапа 3).
    Хранение: npc["commitments"] как list[dict] (прецедент npc["desires"],
    ADR-O-453); персистенция — цельный снимок all_npcs_raw (ADR-O-441).
Зависимости: dataclasses, hashlib, typing; app.domain.desire (ProvenanceEntry —
    домен->домен разрешён).
Основные сущности: GlobalLifeCommitment, LifeCommitmentState, GLC_PREDICATES,
    build_glc_id.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, replace
from enum import Enum
from typing import Any, Dict, Tuple

from app.domain.desire import ProvenanceEntry

# §12.1: ключи — модульные константы, не inline-строки
_KEY_GLC_ID = "life_commitment_id"
_KEY_NPC_ID = "npc_id"
_KEY_PREDICATE = "predicate"
_KEY_STATE = "state"
_KEY_BORN = "born_tick"
_KEY_LAST_REINFORCED = "last_reinforced_tick"
_KEY_CONTRADICTIONS = "contradiction_count"
_KEY_SUPERSEDED_BY = "superseded_by"
_KEY_PROVENANCE = "provenance"


class LifeCommitmentState(str, Enum):
    """Жизненный цикл решения. Смена решения = рождение нового GLC;
    старый не удаляется и не «выключается» — уходит в SUPERSEDED с ссылкой
    на преемника (вся цепь замен сохраняется; ТЗ LIFE-1 §3.1)."""

    ACTIVE = "ACTIVE"
    SUPERSEDED = "SUPERSEDED"


class GLCPredicate(str, Enum):
    """Закрытый реестр предикатов «образа жизни» v0 (ТЗ LIFE-1 §3.2).

    Ровно один предикат на старте — прецедент BC-1 (ADR-O-381: закрытый
    predicate-реестр, старт одним предикатом). Расширение = мини-ADR;
    npc_id-хардкоды в условиях резолвера запрещены.
    """

    SOLITARY_LIFE = "SOLITARY_LIFE"  # «принял решение жить в уединении» (эталонный кейс Мастера «отшельник»)


# Плоский кортеж для быстрых проверок гейтом/резолвером (порядок фиксирован)
GLC_PREDICATES: tuple[str, ...] = tuple(p.value for p in GLCPredicate)


def build_glc_id(tick: int, npc_id: str, predicate: str, ordinal: int) -> str:
    """Детерминированный идентификатор решения (replay-safe; uuid4 запрещён
    в kernel-слое, ADR-O-301; прецедент build_commitment_id ADR-O-363).

    Ограничения: tick/npc_id/predicate/ordinal — входы рождения; одинаковые
    входы дают одинаковый id (идемпотентность), разные — разные id.
    """
    raw = f"glc:{int(tick)}:{npc_id}:{predicate}:{int(ordinal)}"
    return f"glc_{hashlib.md5(raw.encode('utf-8')).hexdigest()[:12]}"


@dataclass(frozen=True)
class GlobalLifeCommitment:
    """Принятое решение о способе жить (standing commitment; ТЗ LIFE-0 §1).

    Инварианты:
      - predicate — только из закрытого реестра GLC_PREDICATES (fail-loud, L4);
      - state — только LifeCommitmentState (строка нормализуется);
      - provenance — непустой у активного решения (решение без происхождения
        запрещено: «запись, которую нельзя легально атрибутировать»);
      - смена решения — только через новое GLC + superseded_by (метод
        superseded_by_new); прямого перехода в ACTIVE из SUPERSEDED нет.
    """

    life_commitment_id: str
    npc_id: str
    predicate: str
    state: LifeCommitmentState = LifeCommitmentState.ACTIVE
    born_tick: int = 0
    last_reinforced_tick: int = 0
    contradiction_count: int = 0
    superseded_by: str = ""
    provenance: Tuple[ProvenanceEntry, ...] = ()

    def __post_init__(self) -> None:
        # Нормализация строк в enum на рождении (прецедент ProvenanceEntry.__post_init__)
        if not isinstance(self.state, LifeCommitmentState):
            object.__setattr__(self, "state", LifeCommitmentState(self.state))  # type: ignore[unreachable]
        # Закрытый реестр предикатов: неизвестное значение — громкий отказ (L4),
        # тихое принятие запрещено (урок dual-реестра, AUDIT_LIFE_GATES B3)
        if self.predicate not in GLC_PREDICATES:
            raise ValueError(
                f"GlobalLifeCommitment: predicate '{self.predicate}' вне закрытого "
                f"реестра {GLC_PREDICATES} (расширение = мини-АДР)"
            )
        if not self.life_commitment_id or not self.life_commitment_id.startswith("glc_"):
            raise ValueError(
                f"GlobalLifeCommitment: id обязан быть build_glc_id (префикс glc_), получено: {self.life_commitment_id!r}"
            )
        # Решение без происхождения запрещено (запрет 3 CCH: «причина без происхождения»)
        if not self.provenance:
            raise ValueError(
                "GlobalLifeCommitment: пустой provenance запрещён — решение обязано "
                "нести цепь происхождения (L-M1)"
            )
        # СуперSEDDED без преемника — противоречит контракту замещения
        if self.state is LifeCommitmentState.SUPERSEDED and not self.superseded_by:
            raise ValueError(
                "GlobalLifeCommitment: SUPERSEDED требует superseded_by (id решения-преемника)"
            )

    @property
    def is_active(self) -> bool:
        return self.state is LifeCommitmentState.ACTIVE

    def with_reinforcement(self, tick: int) -> "GlobalLifeCommitment":
        """Подкрепление решения новым событием: обновляет last_reinforced_tick.
        Не меняет state и счётчик противоречий (чистая функция, frozen)."""
        return replace(self, last_reinforced_tick=int(tick))

    def with_contradiction(self, tick: int) -> "GlobalLifeCommitment":
        """Противоречащее событие: счётчик растёт, решение ПРОДОЛЖАЕТ действовать
        (вердикт Мастера: противоречия без созревшего преемника решение не гасят;
        напряжение «слово vs жизнь» — материал рефлексии LIFE-2)."""
        return replace(self, contradiction_count=self.contradiction_count + 1, last_reinforced_tick=int(tick))

    def superseded_by_new(self, successor_id: str, tick: int) -> "GlobalLifeCommitment":
        """Родилось новое решение, замещающее это: старый уходит в SUPERSEDED
        с ссылкой на преемника (вся цепь и provenance сохраняются)."""
        if not successor_id or not successor_id.startswith("glc_"):
            raise ValueError(f"superseded_by_new: id преемника обязан быть glc_*, получено {successor_id!r}")
        return replace(
            self,
            state=LifeCommitmentState.SUPERSEDED,
            superseded_by=successor_id,
            last_reinforced_tick=int(tick),
        )

    def to_dict(self) -> Dict[str, Any]:
        """Сериализация для npc["commitments"] (§12.2: пишет каждое поле, которое читает from_dict)."""
        return {
            _KEY_GLC_ID: self.life_commitment_id,
            _KEY_NPC_ID: self.npc_id,
            _KEY_PREDICATE: self.predicate,
            _KEY_STATE: self.state.value,
            _KEY_BORN: int(self.born_tick),
            _KEY_LAST_REINFORCED: int(self.last_reinforced_tick),
            _KEY_CONTRADICTIONS: int(self.contradiction_count),
            _KEY_SUPERSEDED_BY: self.superseded_by,
            _KEY_PROVENANCE: [p.to_dict() for p in self.provenance],
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "GlobalLifeCommitment":
        """Обратная сборка (§12.2: читает каждое поле, которое пишет to_dict;
        происхождение восстанавливается через ProvenanceEntry.from_dict)."""
        return cls(
            life_commitment_id=d[_KEY_GLC_ID],
            npc_id=d.get(_KEY_NPC_ID, ""),
            predicate=d[_KEY_PREDICATE],
            state=d.get(_KEY_STATE, LifeCommitmentState.ACTIVE.value),
            born_tick=int(d.get(_KEY_BORN, 0)),
            last_reinforced_tick=int(d.get(_KEY_LAST_REINFORCED, 0)),
            contradiction_count=int(d.get(_KEY_CONTRADICTIONS, 0)),
            superseded_by=d.get(_KEY_SUPERSEDED_BY, ""),
            provenance=tuple(ProvenanceEntry.from_dict(p) for p in d.get(_KEY_PROVENANCE, [])),
        )
