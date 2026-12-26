# path: backend/app/services/body/wellbeing_evaluator.py
# Назначение: SP-2 (ADR-O-462 §12 вердикт Мастера APPROVED WITH CLARIFICATIONS)
#   — Wellbeing Evaluator, блок 3 схемы §12.1: условия организма → самочувствие.
#   ЧИСТАЯ ФУНКЦИЯ: без режима (SP-4 машина состояний), без записи в body_state,
#   без формул поверх формул. Математика §12.5 (уточнение «вклад на корневой
#   причине»): p_i считается на КОРНЕВОЙ причине — проявления кластера участвуют
#   в оценке её тяжести (S_eff = 1−∏(1−S_k), насыщаемо), не создавая
#   самостоятельных вкладов; P = 1−∏(1−p_i) — насыщаемый агрегатор по корневым
#   причинам; Danger = max(immediate_life_threat) — НЕЗАВИСИМЫЙ канал
#   непосредственной угрозы (У1: агрегация не прячет катастрофу в среднем);
#   ограничения — объединение functional_effects корней (DecisionHub получает
#   готовое «можно/нельзя», не диагностику).
#   Все константы — калибровочные гипотезы (§2.5), НЕ канон.
# Зависимости: app.domain.body_conditions (PhysiologicalCause, CauseKind).
# Основные сущности: WellbeingReport, evaluate_wellbeing.

from dataclasses import dataclass, field
from typing import Dict, List, Tuple

from app.domain.body_conditions import PhysiologicalCause

# ── Калибровочные гипотезы (§2.5: НЕ архитектурные истины до испытаний) ──
# Веса вклада причины: p = S × (0.50·U + 0.30·F + 0.20·D)
_W_URGENCY: float = 0.50
_W_FUNCTION: float = 0.30
_W_DANGER: float = 0.20
# CRITICAL-канал (У1/§12.6): непосредственная угроза / критическая кровопотеря
_DANGER_CRITICAL: float = 0.8
_BLOOD_CRITICAL: float = 0.5  # = потеря 50% расчётного объёма крови (У6, §12.7)


@dataclass(frozen=True)
class WellbeingReport:
    """Результат оценки самочувствия (read-only, эфемерен — не храним).

    P — общая нагрузка ∈ [0,1]; danger — максимальная непосредственная
    угроза ∈ [0,1]; root_cause_contributions — вклад каждой корневой причины
    (наблюдаемость причинной цепи для приёмки А–Г); functional_limits —
    объединённые функциональные ограничения корней (вход Activity Constraints).
    """

    p: float
    danger: float
    critical_reason: str          # "" — критерия нет; иначе причина пробоя
    root_contributions: Tuple[Tuple[str, float], ...]
    functional_limits: Tuple[str, ...] = field(default_factory=tuple)


def _cluster_by_root(causes: List[PhysiologicalCause]) -> Dict[str, List[PhysiologicalCause]]:
    """Группировка по корневой причине (caused_by; None → самостоятельная)."""
    clusters: Dict[str, List[PhysiologicalCause]] = {}
    for c in causes:
        key = c.caused_by or c.cause_id
        clusters.setdefault(key, []).append(c)
    return clusters


def evaluate_wellbeing(causes: Tuple[PhysiologicalCause, ...], blood_loss: float = 0.0) -> WellbeingReport:
    """Чистая оценка: корневые причины → (P, Danger, ограничения).

    Правила вердикта §12:
    - p_i на КОРНЕВОЙ причине: S_eff кластера = 1−∏(1−S_k) — проявления
      усиливают тяжесть корня, не создают вкладов (анти-двойной-учёт);
      F_eff = max(F_k) (v1-гипотеза, пересмотр по калибровке);
      U/D — от носителя максимальной тяжести в кластере (они оси корня).
    - P = 1−∏(1−p_i) — насыщаемая агрегация по корням.
    - Danger = max(D_i) — независимый канал; CRITICAL-критерий: Danger ≥ 0.8
      или blood_loss ≥ 0.5 (потеря 50% объёма крови, У6).
    -创伤-маркеры (исторические) имеют S=0 — не греют P (запрет §7.1 ADR-462).
    - Без состояния: P=0, Danger=0 — §ENIGMA-003 (пусто = честно пусто).
    """
    if not causes:
        return WellbeingReport(p=0.0, danger=0.0, critical_reason="", root_contributions=(), functional_limits=())

    contributions: List[Tuple[str, float]] = []
    limits: List[str] = []
    product: float = 1.0

    for root_key, members in _cluster_by_root(list(causes)).items():
        # S_eff: проявления усиливают тяжесть корня (насыщаемо)
        s_eff = 1.0
        for m in members:
            s_eff *= (1.0 - m.severity)
        s_eff = 1.0 - s_eff
        # Носитель осей корня — самая тяжёлая запись кластера
        carrier = max(members, key=lambda m: m.severity)
        p_i = s_eff * (_W_URGENCY * carrier.urgency + _W_FUNCTION * carrier.functional_impairment + _W_DANGER * carrier.immediate_life_threat)
        p_i = round(max(0.0, min(1.0, p_i)), 6)
        contributions.append((root_key, p_i))
        product *= (1.0 - p_i)
        # functional_limits — по корню: у проекции cause нет списка эффектов,
        # поэтому v1 лимит = наличие impairment (таблица эффектов В6 — отдельный
        # вердикт; v1: нет импакта — нет лимита)
        if carrier.functional_impairment > 0.0:
            limits.append(f"{root_key}:impairment={carrier.functional_impairment:.2f}")

    p_total = round(max(0.0, min(1.0, 1.0 - product)), 6)
    danger = round(max((c.immediate_life_threat for c in causes), default=0.0), 6)

    critical_reason = ""
    if danger >= _DANGER_CRITICAL:
        critical_reason = f"danger>={_DANGER_CRITICAL}"
    elif blood_loss >= _BLOOD_CRITICAL:
        critical_reason = f"blood_loss>={_BLOOD_CRITICAL} (50% объёма)"

    return WellbeingReport(
        p=p_total,
        danger=danger,
        critical_reason=critical_reason,
        root_contributions=tuple(contributions),
        functional_limits=tuple(sorted(limits)),
    )
