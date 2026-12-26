# path: backend/app/domain/body_conditions.py
# Назначение: SP-1 (ADR-O-462 §10 контракт, ADR-O-463 §7.4 вердикт Мастера —
#   IMPLEMENTATION AUTHORIZED, только инфраструктура) — структура условий
#   организма и ЕДИНЫЙ АВТОРИЗОВАННЫЙ механизм записи body_state.conditions.
#   S4 «одна травма — одна запись» (идентификация по (type, caused_by));
#   жизненный цикл 5 фаз (вердикт 2026-12-26: onset→worsening→stable→
#   recovering→resolved; отсутствие активного симптома ≠ заживление);
#   историческая причинность (origin_event_id/history — объяснение перехода
#   в режим, не «порог достигнут»); нормализованное представление причин
#   (SP-0 §10.2: kind/severity/urgency/F/D/caused_by) и кластеризация по
#   первопричинам; trauma_markers-адаптер БЕЗ миграции (читателей не трогает).
#   ГРАНИЦЫ (запрещено вердиктом §7.4): формулы Survival Pressure, новые
#   коэффициенты, Survival Mode, изменения DecisionHub/NeedEngine, каталог
#   заболеваний с игровой логикой, миграция trauma_markers.
# Зависимости: stdlib (dataclasses, enum, typing) — domain-слой, чистые данные.
# Основные сущности: ConditionStatus, CauseKind, Condition, PhysiologicalCause,
#   CONDITION_TYPE_REGISTRY, condition_to_cause, trauma_markers_to_causes,
#   cluster_causes, apply_condition_changes (единственный writer).

from dataclasses import dataclass
from enum import Enum
from typing import Any, Dict, List, Optional, Tuple


class ConditionStatus(str, Enum):
    """Фазы жизненного цикла состояния (вердикт Мастера 2026-12-26).

    resolved — терминал: зажившая запись остаётся исторической (не греет P,
    запрет §7.1 ADR-O-462), не стирается молча. Отсутствие активного симптома
    НЕ переводит в recovering/resolved автоматически — только явный переход.
    """

    ONSET = "onset"
    WORSENING = "worsening"
    STABLE = "stable"
    RECOVERING = "recovering"
    RESOLVED = "resolved"


LEGAL_STATUS_TRANSITIONS: Dict[ConditionStatus, Tuple[ConditionStatus, ...]] = {
    ConditionStatus.ONSET: (ConditionStatus.WORSENING, ConditionStatus.STABLE),
    ConditionStatus.WORSENING: (ConditionStatus.STABLE, ConditionStatus.RECOVERING),
    ConditionStatus.STABLE: (ConditionStatus.WORSENING, ConditionStatus.RECOVERING),
    ConditionStatus.RECOVERING: (ConditionStatus.STABLE, ConditionStatus.RESOLVED),
    # resolved — терминал: рецидив = НОВАЯ запись (новый onset, новый origin)
    ConditionStatus.RESOLVED: (),
}

_PROGRESSION_TO_STATUS: Dict[str, ConditionStatus] = {
    "worsening": ConditionStatus.WORSENING,
    "stable": ConditionStatus.STABLE,
    "improving": ConditionStatus.RECOVERING,
}


class CauseKind(str, Enum):
    """Виды источников причин (SP-0 §10.2 + SP-4B расширение, ADR-O-465).

    condition — записи body_state.conditions; trauma_marker — проекция
    исторических маркеров; need_deficit — проекция дефицитов NeedEngine;
    acute_body_state — проекция острых полей body_state; recovery_debt —
    проекция ОТКРЫТЫХ долгов восстановления (SP-4B: долги → интерфейс причин,
    НЕ вторые Conditions; анти-двойной-учёт — группировка по cause_id).
    """

    CONDITION = "condition"
    TRAUMA_MARKER = "trauma_marker"
    NEED_DEFICIT = "need_deficit"
    ACUTE_BODY_STATE = "acute_body_state"
    RECOVERY_DEBT = "recovery_debt"


class ConditionTypeError(ValueError):
    """Неизвестный тип условия (реестр закрытый; §ENIGMA-003 fail-loud)."""


@dataclass(frozen=True)
class Condition:
    """Идентифицируемое состояние организма (SP-0 §10.1 + вердикт 7.6).

    Идентичность причины: (type, caused_by). Повторное событие той же причины
    ОБНОВЛЯЕТ запись (S4: одна травма — одна запись), не создаёт вторую.
    history — список изменений {tick, what, from, to} (историческая причинность).
    """

    condition_id: str                  # детерминированный, префикс cond_ (канон id)
    type: str                          # ключ CONDITION_TYPE_REGISTRY
    status: ConditionStatus = ConditionStatus.ONSET
    severity: float = 0.0              # S ∈ [0,1]
    progression: str = "worsening"     # тренд динамики (данные; U вычислит SP-2)
    caused_by: Optional[str] = None    # первопричина/источник (L0); None — самостоятельная
    manifestations: Tuple[str, ...] = ()          # проявления — НЕ самостоятельные источники
    functional_effects: Tuple[str, ...] = ()      # функциональные ограничители (вход F в SP-2)
    recovery_conditions: Tuple[str, ...] = ()     # декларативный вход будущей Process-системы (D24)
    origin_event_id: str = ""          # событие-источник (историческая причинность)
    history: Tuple[Dict[str, Any], ...] = ()      # как состояние менялось

    def __post_init__(self) -> None:
        if not self.condition_id.startswith("cond_"):
            raise ValueError(f"condition_id обязан начинаться с cond_: {self.condition_id!r}")
        if self.type not in CONDITION_TYPE_REGISTRY:
            raise ConditionTypeError(
                f"тип условия {self.type!r} отсутствует в реестре (добавление — записью в реестр, §ENIGMA-002)"
            )
        if not (0.0 <= self.severity <= 1.0):
            raise ValueError(f"severity вне [0,1]: {self.severity}")
        if self.progression not in _PROGRESSION_TO_STATUS:
            raise ValueError(f"progression вне реестра {sorted(_PROGRESSION_TO_STATUS)}: {self.progression!r}")

    def to_dict(self) -> Dict[str, Any]:
        """JSON-safe форма для body_state.conditions (persistence round-trip)."""
        return {
            "condition_id": self.condition_id,
            "type": self.type,
            "status": self.status.value,
            "severity": self.severity,
            "progression": self.progression,
            "caused_by": self.caused_by,
            "manifestations": list(self.manifestations),
            "functional_effects": list(self.functional_effects),
            "recovery_conditions": list(self.recovery_conditions),
            "origin_event_id": self.origin_event_id,
            "history": [dict(h) for h in self.history],
        }

    @staticmethod
    def from_dict(d: Dict[str, Any]) -> "Condition":
        """Восстановление из JSON-формы (преемственность SP-0 §10.6)."""
        return Condition(
            condition_id=str(d.get("condition_id", "")),
            type=str(d.get("type", "")),
            status=ConditionStatus(d.get("status", ConditionStatus.ONSET.value)),
            severity=float(d.get("severity", 0.0)),
            progression=str(d.get("progression", "worsening")),
            caused_by=d.get("caused_by"),
            manifestations=tuple(d.get("manifestations", ()) or ()),
            functional_effects=tuple(d.get("functional_effects", ()) or ()),
            recovery_conditions=tuple(d.get("recovery_conditions", ()) or ()),
            origin_event_id=str(d.get("origin_event_id", "")),
            history=tuple(dict(h) for h in (d.get("history", ()) or ())),
        )


# Реестр ТИПОВ условий (инфраструктура идентификации, НЕ каталог болезней;
# игровая логика заболеваний запрещена вердиктом §7.4). Типы — из §2.1 ADR-O-462.
CONDITION_TYPE_REGISTRY: Dict[str, str] = {
    "trauma": "физическое повреждение (удар/падение/оружие)",
    "infection": "инфекционный процесс",
    "poisoning": "отравление",
    "hypothermia": "переохлаждение",
    "exhaustion": "истощение (хроническая перегрузка)",
    "deficiency": "дефицит (питание/вода/тепло как ресурсы)",
}


@dataclass(frozen=True)
class PhysiologicalCause:
    """Нормализованное представление причины (SP-0 §10.2, read-only проекция).

    SP-2 evaluator читает ТОЛЬКО этот интерфейс — не body_state напрямую
    (вердикт Мастера: внутренняя физиологическая модель меняется без
    переписывания оценки). urgency/immediate_life_threat — ВХОДЫ проекции,
    не формулы (коэффициенты запрещены до SP-2-вердикта).
    """

    cause_id: str
    kind: CauseKind
    severity: float                       # S ∈ [0,1]
    urgency: float = 0.0                  # U ∈ [0,1]
    functional_impairment: float = 0.0    # F ∈ [0,1]
    immediate_life_threat: float = 0.0    # D ∈ [0,1] — НЕПосредственная опасность
    caused_by: Optional[str] = None       # ключ кластеризации по первопричинам

    def __post_init__(self) -> None:
        for name in ("severity", "urgency", "functional_impairment", "immediate_life_threat"):
            v = float(getattr(self, name))
            if not (0.0 <= v <= 1.0):
                raise ValueError(f"{name} вне [0,1]: {v}")


def condition_to_cause(condition: Condition, *, urgency: float = 0.0, immediate_life_threat: float = 0.0) -> PhysiologicalCause:
    """Проекция Condition → нормализованная причина (kind=condition)."""
    if condition.status == ConditionStatus.RESOLVED:
        # Зажившая запись не греет P (запрет §7.1): проекция нулевой угрозы.
        return PhysiologicalCause(
            cause_id=condition.condition_id, kind=CauseKind.CONDITION,
            severity=0.0, urgency=0.0, functional_impairment=0.0,
            immediate_life_threat=0.0, caused_by=condition.caused_by,
        )
    return PhysiologicalCause(
        cause_id=condition.condition_id,
        kind=CauseKind.CONDITION,
        severity=condition.severity,
        urgency=urgency,
        # F = максимум функционального эффекта (реестр effects → SP-2 уточнит);
        # без формул: наличие эффектов даёт 1.0 тяжести ограничения? НЕТ —
        # коэффициенты запрещены; v1: F = 0.0 и заполняется адаптером эффектов
        # в SP-2 (TODO: временная заглушка — условие удаления: SP-2 evaluator).
        functional_impairment=0.0,
        immediate_life_threat=immediate_life_threat,
        caused_by=condition.caused_by or condition.condition_id,
    )


def trauma_markers_to_causes(trauma_markers: Any) -> Tuple[PhysiologicalCause, ...]:
    """Адаптер исторических trauma_markers → проекции (БЕЗ миграции).

    Исторические маркеры ≠ текущие травмы (запрет §7.1): нулевая угроза,
    пока маркер не подкреплён активной Condition (связь origin_event_id —
    SP-2). Читатели маркеров (will.py и др.) не затрагиваются.
    """
    if not isinstance(trauma_markers, (set, list, tuple)):
        return ()
    return tuple(
        PhysiologicalCause(
            cause_id=f"marker:{str(m)}",
            kind=CauseKind.TRAUMA_MARKER,
            severity=0.0,          # ноль: история, не активная травма
            caused_by=None,
        )
        for m in trauma_markers
        if m
    )


def cluster_causes(causes: Tuple[PhysiologicalCause, ...]) -> List[List[PhysiologicalCause]]:
    """Кластеризация по ПЕРВОПРИЧИНАМ (SP-0 §10.2 правило 1).

    Проекции с равным caused_by — один кластер (инфекция+температура+слабость
    ≠ три болезни). caused_by=None кластеризуется по собственному cause_id.
    Порядок детерминирован (первое появление) — deterministic replay.
    """
    clusters: Dict[str, List[PhysiologicalCause]] = {}
    order: List[str] = []
    for c in causes:
        key = c.caused_by or c.cause_id
        if key not in clusters:
            clusters[key] = []
            order.append(key)
        clusters[key].append(c)
    return [clusters[k] for k in order]


# ── ЕДИНЫЙ АВТОРИЗОВАННЫЙ МЕХАНИЗМ ЗАПИСИ body_state.conditions ─────────────
# Вердикт §7.2: «единственный писатель ≠ один метод» — разные причинные события
# и обработчики ДОПУСТИМЫ, но пишут ТОЛЬКО через apply_condition_changes.
# Гейт-тест: test_body_conditions_sp1::test_single_writer_gate.


@dataclass(frozen=True)
class ConditionOp:
    """Команда механизму записи. op: onset | transition | reinforce.

    onset — новая запись (при живой записи той же причины — ValueError:
    используйте reinforce, S4-уникальность);
    transition — явный сдвиг статуса (машина LEGAL_STATUS_TRANSITIONS);
    reinforce — обновление живой записи той же причины (severity/progression/
    manifestations/history; создание дубликата исключено).
    """

    op: str
    condition: Condition
    to_status: Optional[ConditionStatus] = None
    tick: int = 0

    def __post_init__(self) -> None:
        if self.op not in ("onset", "transition", "reinforce"):
            raise ValueError(f"неизвестная операция механизма записи: {self.op!r}")
        if self.op == "transition" and self.to_status is None:
            raise ValueError("transition требует to_status (fail-loud, §ENIGMA-003)")


def apply_condition_changes(body_state: Dict[str, Any], ops: List[ConditionOp]) -> Dict[str, Any]:
    """Единственная точка записи conditions (вердикт §7.2: механизм, не метод).

    Пишет body_state["conditions"] (list[dict], JSON-safe). Без формул, без
    RNG — детерминизм replay. Возвращает body_state (тот же объект).
    """
    records: List[Dict[str, Any]] = list(body_state.get("conditions", []) or [])
    index: Dict[str, int] = {str(r.get("condition_id")): i for i, r in enumerate(records)}

    def _identity(rec: Dict[str, Any]) -> Tuple[str, Optional[str]]:
        return (str(rec.get("type", "")), rec.get("caused_by"))

    for op in ops:
        c = op.condition
        if op.op == "onset":
            # S4: уникальность причины — живая запись той же причины запрещает onset
            for r in records:
                if _identity(r) == (c.type, c.caused_by) and r.get("status") != ConditionStatus.RESOLVED.value:
                    raise ValueError(
                        f"S4 «одна травма — одна запись»: причина ({c.type}, {c.caused_by}) уже жива "
                        f"как {r.get('condition_id')!r} — используйте reinforce"
                    )
            rec = c.to_dict()
            rec["history"] = list(rec["history"]) + [{"tick": op.tick, "what": "onset", "to": c.status.value}]
            index[c.condition_id] = len(records)
            records.append(rec)
        elif op.op == "reinforce":
            # обновление живой записи той же причины (не дубликат)
            target = next(
                (r for r in records if _identity(r) == (c.type, c.caused_by) and r.get("status") != ConditionStatus.RESOLVED.value),
                None,
            )
            if target is None:
                raise ValueError(f"reinforce: живая запись причины ({c.type}, {c.caused_by}) не найдена")
            target["severity"] = c.severity
            target["progression"] = c.progression
            target["manifestations"] = list(c.manifestations)
            target["history"] = list(target.get("history", [])) + [
                {"tick": op.tick, "what": "reinforce", "to": c.status.value}
            ]
        else:  # transition
            cur = ConditionStatus(str(records[index[c.condition_id]]["status"]))
            nxt = op.to_status
            if nxt is None:
                # Громче, чем AttributeError на .value ниже: op="transition"
                # обязан нести целевой статус (гвард __post_init__ дублируем
                # в apply-точке — данные могут прийти без конструктора).
                raise ValueError(f"transition без to_status ({c.condition_id})")
            if cur is ConditionStatus.RESOLVED:
                raise ValueError(f"resolved — терминал: рецидив = новый onset ({c.condition_id})")
            if nxt not in LEGAL_STATUS_TRANSITIONS[cur]:
                raise ValueError(
                    f"нелегальный переход статуса {cur.value} → {nxt.value} ({c.condition_id}); "
                    "машина LEGAL_STATUS_TRANSITIONS"
                )
            records[index[c.condition_id]]["status"] = nxt.value
            records[index[c.condition_id]]["history"] = list(records[index[c.condition_id]].get("history", [])) + [
                {"tick": op.tick, "what": "transition", "from": cur.value, "to": nxt.value}
            ]

    body_state["conditions"] = records
    return body_state
