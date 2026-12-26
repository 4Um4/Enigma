"""
path: backend/app/domain/identity_events.py
Назначение: Онтология событий деформации идентичности (L1). L1 = время, а не состояние.
Зависимости: Нет
Основные сущности: TraitDriftEvent, L1EventStream
"""

from __future__ import annotations

from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Dict, List, Mapping, Optional, Protocol


@dataclass(frozen=True)
class EffectiveDrives:
    """
    L3-P1: Projection Is Read-Only.
    Эфемерный, неизменяемый снимок драйвов на момент запроса.
    Любая попытка мутации (projection["fear"] = x) вызовет TypeError.
    """

    values: MappingProxyType[str, float]

    @staticmethod
    def from_dict(d: Dict[str, float]) -> "EffectiveDrives":
        return EffectiveDrives(values=MappingProxyType(d))

    def get(self, key: str, default: float = 0.0) -> float:
        return float(self.values.get(key, default))


@dataclass(frozen=True)
class TraitDriftEvent:
    """Единичная запись о давлении мира на личность (L1 -> L1.5 Contract).

    ADR-O-305A: Строгий математический мост между L1 Chronicle и PatternDetector.
    Содержит направленный вектор effect_value (-1.0 до 1.0) и observation_weight.
    event_type существует исключительно как provenance и запрещён в формулах.

    ADR-O-461 (PE Этап 3): axes — СТРУКТУРНЫЙ расклад давления события по осям
    личности (fear/control/significance/desire): «куда бьёт» это давление.
    Заполняется СОЗДАТЕЛЕМ события — у него есть семантика происходящего
    (топология травмы, тон диалога, вектор дрейфа). Формулы агрегаторов
    работают по числам (axes × effect_value × observation_weight), условных
    ветвлений на строки нет — Hard Guard ADR-O-305A не нарушается: ярлык
    (event_type) остаётся provenance, семантика — структурированные числа.
    Пустой axes (default) — событие без расклада (legacy из SQLite; события
    без выраженной оси): в диспозиции личности не участвует, на убеждения
    влияет как прежде.
    """

    tick_id: int
    target_id: str
    source_id: str
    effect_value: float
    observation_weight: float = 1.0
    event_type: str = "generic"
    axes: Mapping[str, float] = field(default_factory=lambda: MappingProxyType({}))

    def __post_init__(self) -> None:
        # Заморозка расклада: событие неизменяемо после создания (инвариант L1).
        object.__setattr__(self, "axes", MappingProxyType(dict(self.axes)))
        for axis, share in self.axes.items():
            if not (-1.01 <= float(share) <= 1.01):
                raise ValueError(
                    f"TraitDriftEvent.axes[{axis!r}]={share!r} вне [-1, 1] "
                    "(ось — направление и доля давления, масштаб — effect_value)"
                )
        total = sum(abs(float(v)) for v in self.axes.values())
        if total > 1.05:
            raise ValueError(
                f"TraitDriftEvent.axes: Σ|осей|={total:.2f} > 1.05 — расклад не нормирован"
            )


@dataclass(frozen=True)
class EvidenceOfPersistence:
    """Агрегированная статистика PatternDetector (L1.5).

    ADR-O-306: Чистая статистика. Не содержит психологических полей (trait, emotion).
    Является входом для BeliefCrystallizationEngine (L2.5).
    """

    source_id: str
    cumulative_effect: float
    behavior_variance: float


@dataclass(frozen=True)
class CrystallizedBelief:
    """
    Психологическая проекция агрегированной статистики (L2.5).

    ADR-O-305: Сформирован BeliefCrystallizationEngine на основе EvidenceOfPersistence
    и модулирован drives_base (L0).
    ADR-O-307: Подвержен асимметричной травме (x6 множитель для опровержений).
    """

    source_id: str
    trait: str  # fear, trust, loyalty (психологический якорь)
    weight: float  # Уверенность в убеждении (0.0 - 1.0)
    last_updated_tick: int


# ── Реестр внутренних источников (ADR-O-461) ─────────────────────────────
# Граница «системная телеметрия / опыт NPC»: NPC формирует убеждения только о
# пережитом опыте — субъекты мира (имена NPC, "player") и обстоятельства
# ("trauma:*"). Событие с системным source_id — телеметрия симулятора, она не
# может стать содержанием убеждения (иначе двойной учёт давления: система
# влияет на NPC, NPC «формирует убеждение о системе», убеждение влияет снова).
# Владелец подсистемы, порождающей события деформации, ОБЯЗАН зарегистрировать
# свой системный source_id здесь: ключ — source_id (или префикс), значение —
# владелец и почему это телеметрия. Опыт реального мира регистрировать нельзя.
_SYSTEM_SOURCE_REGISTRY: Dict[str, str] = {
    "combat": "боевой канал — урон/страх без актора (npc_orchestration, integration, reduction); телеметрия: реальный противник не проставлен (хвост — проставить актора)",
    "world_tick": "фоновый пульс тика (tick_orchestrator:3071, npc_tick_pipeline:1487); телеметрия времени",
    "tifl_pressure_model": "непрерывный дрейф TIFL (phases/integration:330); телеметрия: давление уже конвертируется в убеждения через PatternDetector per-source — двойной учёт",
    "physiology_decay": "затухание физиологии (phases/idle_services:145); телеметрия тела",
    "will_break_system": "слом воли (state_applicator:363); внутреннее состояние, не субъект мира: последствия через will_state (L2)",
    "identity_conveyor": "конвейер личности (C.3/C.4, T1/V-4): журнал применённых дельт черт и диспозиций — факт изменения, не опыт NPC; мембрана: кристаллизация убеждений из него запрещена",
}
_SYSTEM_SOURCE_PREFIXES: tuple[str, ...] = ("break_progress:",)  # стадии слома (phases/decision)


def is_system_source(source_id: object) -> bool:
    """Граница «системная телеметрия / опыт NPC» (ADR-O-461).

    Единственная точка проверки; потребители (BeliefCrystallizationEngine,
    будущие агрегаторы L1) обязаны использовать её, а не локальные списки.
    """
    s = str(source_id or "")
    return s in _SYSTEM_SOURCE_REGISTRY or s.startswith(_SYSTEM_SOURCE_PREFIXES)


class L1EventStream(Protocol):
    """Append-only causal trace of identity deformation.

    Инвариант L1: L1 never mutates state. L1 only records causal pressure.
    """

    def append(self, event: TraitDriftEvent) -> None:
        """Единственная точка записи L1. Событие неизменяемо после создания."""
        ...

    def query(self, npc_id: str, t_from: int, t_to: Optional[int] = None) -> List[TraitDriftEvent]:
        """Чтение истории деформаций для вычисления проекции DriveResolver'ом."""
        ...
