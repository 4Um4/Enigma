# path: backend/app/domain/survival_mode.py
# Назначение: SP-4A (ADR-O-465 ACCEPTED WITH CONDITIONS, вердикт Мастера) —
#   машина физиологических режимов организма: NORMAL / STRAINED / SURVIVAL /
#   CRITICAL. Режим — совокупная физиологическая опасность, не настроение.
#   Носитель — body_state["survival_mode"] (единый writer; ортогонален
#   LifeStatus: режим ЖИВОГО организма). Переходы — ЧИСТАЯ функция
#   new_mode = f(previous_mode, current_physiology, hold_state) — детерминизм,
#   без RNG/wall-clock; гистерезис каждой ступени (§12.6 ADR-O-462).
#   CRITICAL: вход НЕМЕДЛЕННО по непосредственной угрозе (Danger ≥ 0.8 или
#   кровопотеря ≥ 0.5 — потеря 50% объёма крови); выход НЕ мгновенный — три
#   независимых факта: причина стабилизирована, стабилизация удержана N тиков
#   (игровое время, переживает Save/Load), организм достиг достаточного
#   состояния (reserve ≥ floor — параметр профиля).
#   Условия вердикта: маска Viability — производная (механизм её не пишет);
#   долги — проекциями причин, не вторыми Conditions (мост — этап SP-4B);
#   воля не стирает физиологию (API влияния воли на режим отсутствует).
# Зависимости: typing — domain-слой, чистые данные.
# Основные сущности: SurvivalModeStatus, SURVIVAL_TRANSITIONS, survival_mode_step,
#   viability_constraints (read-only снапшот для Activity Constraints, SP-4C).

from dataclasses import dataclass
from enum import Enum
from typing import Any, Dict, List, Tuple

# ── Калибровочные гипотезы (числа НЕ канон — калибровка сценариями А–Г/1–9) ──
HOLD_TICKS_FOR_EXIT: int = 3            # удержание стабилизации CRITICAL (тики)
RESERVE_FLOOR_FOR_EXIT: float = 0.15    # «достаточное состояние» для выхода
_THETA_BASE: float = 0.05               # θ(R) = 0.05 + 0.25·R (§12.6)
_THETA_SLOPE: float = 0.25
_HYST_NORMAL_EXIT: float = 0.05         # NORMAL-выход ниже входа
_SURVIVAL_STEP: float = 0.25            # ступень SURVIVAL выше входа NORMAL→STRAINED
_HYST_SURVIVAL_EXIT: float = 0.20       # выход из SURVIVAL (ниже входа +0.25)
_DANGER_CRITICAL: float = 0.8
_BLOOD_CRITICAL: float = 0.5


class SurvivalModeStatus(str, Enum):
    """Четыре РЕЖИМА функционирования (не диагнозы; §12 ADR-O-462)."""

    NORMAL = "normal"
    STRAINED = "strained"
    SURVIVAL = "survival"
    CRITICAL = "critical"

    @property
    def rank(self) -> int:
        """Порядок тяжести (0..3) для правил «вверх — проскок, вниз — по одной»."""
        return ("normal", "strained", "survival", "critical").index(self.value)


_VIOLENCE_ORDER = ("normal", "strained", "survival", "critical")


def theta_enter(reserve: float) -> float:
    """Порог входа в STRAINED от запаса прочности (§12.6, вердикт Мастера)."""
    return _THETA_BASE + _THETA_SLOPE * max(0.0, min(1.0, float(reserve)))


class SurvivalModeError(ValueError):
    """Повреждение носителя режима (fail-loud, §ENIGMA-003)."""


def _read(bs: Dict[str, Any]) -> Dict[str, Any]:
    sm = bs.get("survival_mode")
    if sm is not None and not isinstance(sm, dict):
        raise SurvivalModeError("body_state['survival_mode'] повреждён (не dict)")
    if sm is None:
        # NPC без поля (старый сейв/новый NPC) → NORMAL при первой оценке;
        # далее режим хранится и восстанавливается из Save без пересчёта.
        return {"mode": SurvivalModeStatus.NORMAL.value, "since_game_time": 0.0, "hold": 0, "history": []}
    return sm


def survival_mode_step(
    body_state: Dict[str, Any],
    *,
    p: float,
    danger: float,
    blood_loss: float,
    reserve: float,
    game_time: float = 0.0,
    tick: int = 0,
    hold_ticks_required: int = HOLD_TICKS_FOR_EXIT,
    reserve_floor: float = RESERVE_FLOOR_FOR_EXIT,
) -> SurvivalModeStatus:
    """Один шаг машины режимов: ЕДИНЫЙ механизм записи survival_mode.

    Аргументы p/danger/blood_loss/reserve — производные физиологические входы
    (wellbeing/проекции/резерв — вызывающий считает по своим владельцам);
    здесь — только ПРАВИЛА переходов (детерминизм, без RNG).

    Правила (§12.6 + У1 вердикта ADR-O-465):
    - CRITICAL вход НЕМЕДЛЕННО из любого режима (danger/blood-канал);
    - P-ступени: вход вверх — проскок легален; вниз — одна ступень;
    - CRITICAL выход: причина стабилизирована И удержание ≥ N И reserve ≥ floor;
    - гистерезис: выход ниже входа (θ−0.05 / θ+0.20).
    """
    if not (0.0 <= p <= 1.0):
        raise SurvivalModeError(f"P вне [0,1]: {p}")
    sm = dict(_read(body_state))
    prev = SurvivalModeStatus(str(sm.get("mode", SurvivalModeStatus.NORMAL.value)))
    hold = int(sm.get("hold", 0))
    history: List[Dict[str, Any]] = list(sm.get("history", []) or [])

    theta = theta_enter(reserve)
    new = prev
    reason = ""

    if prev is SurvivalModeStatus.CRITICAL:
        # Выход: три независимых факта (условие 1 вердикта).
        cause_stable = danger < _DANGER_CRITICAL and blood_loss < _BLOOD_CRITICAL
        enough_state = reserve >= reserve_floor
        if cause_stable:
            hold += 1
        else:
            hold = 0  # причина нестабильна — удержание сбрасывается
        if cause_stable and hold >= hold_ticks_required and enough_state:
            new = SurvivalModeStatus.SURVIVAL
            reason = "critical_exit: стабилизация+удержание+достаточное состояние"
        else:
            reason = "critical_hold"
    else:
        # Немедленный вход в CRITICAL из любого режима (У1).
        if danger >= _DANGER_CRITICAL:
            new, reason = SurvivalModeStatus.CRITICAL, f"danger>={_DANGER_CRITICAL}"
        elif blood_loss >= _BLOOD_CRITICAL:
            new, reason = SurvivalModeStatus.CRITICAL, f"blood_loss>={_BLOOD_CRITICAL} (50% объёма)"
        elif prev is SurvivalModeStatus.NORMAL:
            # Проскок вверх легален (резкое ухудшение): сразу через ступень.
            if p >= theta + _SURVIVAL_STEP:
                new, reason = SurvivalModeStatus.SURVIVAL, "P>=theta+0.25 (проскок)"
            elif p >= theta:
                new, reason = SurvivalModeStatus.STRAINED, "P>=theta"
        elif prev is SurvivalModeStatus.STRAINED:
            if p >= theta + _SURVIVAL_STEP:
                new, reason = SurvivalModeStatus.SURVIVAL, "P>=theta+0.25"
            elif p < theta - _HYST_NORMAL_EXIT:
                new, reason = SurvivalModeStatus.NORMAL, "P<theta-0.05"
        elif prev is SurvivalModeStatus.SURVIVAL:
            if p < theta + _HYST_SURVIVAL_EXIT:
                new, reason = SurvivalModeStatus.STRAINED, "P<theta+0.20"
            # вниз к NORMAL — только через STRAINED (по одной ступени)

    hold = hold if prev is SurvivalModeStatus.CRITICAL else (hold if new is SurvivalModeStatus.CRITICAL else 0)
    if new is SurvivalModeStatus.CRITICAL and prev is not SurvivalModeStatus.CRITICAL:
        hold = 0  # свежий вход — удержание начинается заново

    if new is not prev:
        history.append({
            "tick": int(tick), "from": prev.value, "to": new.value,
            "game_time": float(game_time), "reason": reason,
        })

    body_state["survival_mode"] = {
        "mode": new.value,
        "since_game_time": float(game_time) if new is not prev else float(sm.get("since_game_time", game_time)),
        "hold": int(hold),
        "history": history,
    }
    return new


@dataclass(frozen=True)
class ActivityConstraints:
    """Read-only снапшот для Activity Constraints (Этап C; производное —
    единственный писатель режима — survival_mode_step; DecisionHub читает).

    Дискретизация вердикта: available / limited / risky / impossible.
    risky — действия, которые организм допускает, но которые причинно
    ухудшают состояние (воля может выбрать — последствия наступят)."""

    mode: SurvivalModeStatus
    available: Tuple[str, ...]
    limited: Tuple[str, ...]
    risky: Tuple[str, ...]
    impossible: Tuple[str, ...]


def viability_constraints(
    body_state: Dict[str, Any],
    *,
    physical_impossible: Tuple[str, ...] = (),
    risky_actions: Tuple[str, ...] = (),
    limited_actions: Tuple[str, ...] = (),
) -> ActivityConstraints:
    """Производный снапшот последствий режима (Этап C/D ADR-O-465).

    НЕ хранится и НЕ пишется: маска — вычисляемое представление последствий
    режима (Условие 3 вердикта). physical_impossible передаётся из
    телесных фактов (vital_state/capabilities) — режим их не переопределяет.
    """
    sm = dict(_read(body_state))
    mode = SurvivalModeStatus(str(sm.get("mode", SurvivalModeStatus.NORMAL.value)))
    if mode is SurvivalModeStatus.NORMAL:
        return ActivityConstraints(mode, (), (), risky_actions, physical_impossible)
    if mode is SurvivalModeStatus.STRAINED:
        return ActivityConstraints(mode, (), limited_actions, risky_actions, physical_impossible)
    if mode is SurvivalModeStatus.SURVIVAL:
        return ActivityConstraints(mode, (), tuple(limited_actions) + tuple(risky_actions), (), physical_impossible)
    # CRITICAL: организм на пределе — всё вне базовых витальных действий рискованно
    return ActivityConstraints(mode, (), tuple(limited_actions) + tuple(risky_actions), (), physical_impossible)


# ── SP-4C-C1 (Model C, вердикт Мастера): вердикт КОНКРЕТНОЙ активности ──
# Тяжёлая работа = ПРОИЗВОДНАЯ классификация от SSOT-реестра нагрузок
# (physiology_loads: нагрузка ≥ HEAVY_LOAD_THRESHOLD) — закрытие долга
# «HEAVY_ACTIVITY_LABELS статичен»: новая метка в реестре нагрузок
# автоматически попадает под вердикты/надбавку. Режим НЕ запрещает
# (physical_impossible — только из фактов тела vital_state/capabilities,
# не из режима): NORMAL → available; STRAINED → limited;
# SURVIVAL/CRITICAL → risky. Лёгкая активность всегда available
# (инвариант: невозможна тяжёлая ≠ невозможна лёгкая).
from app.domain.physiology_loads import is_heavy_activity

# Риск-надбавка к нагрузке BodyEngine (реальная физиологическая стоимость
# рискованного выбора, не score в DecisionHub). Растёт с тяжестью режима.
RISK_PREMIUM_BY_MODE: Dict[str, float] = {
    SurvivalModeStatus.NORMAL.value: 0.0,
    SurvivalModeStatus.STRAINED.value: 0.1,
    SurvivalModeStatus.SURVIVAL.value: 0.2,
    SurvivalModeStatus.CRITICAL.value: 0.3,
}


def activity_verdict(body_state: Dict[str, Any], activity_label: str) -> str:
    """Производный вердикт допустимости конкретной активности (SP-4C-C1).

    ЕДИНСТВЕННЫЙ production-консьюмер семантики viability_constraints на
    этапе генерации (life_engine.update_routine). Возвращает available /
    limited / risky; impossible из режима НЕ выдаётся никогда (Model C).
    """
    if not is_heavy_activity(activity_label):
        return "available"
    sm = dict(_read(body_state))
    mode = SurvivalModeStatus(str(sm.get("mode", SurvivalModeStatus.NORMAL.value)))
    if mode is SurvivalModeStatus.NORMAL:
        return "available"
    if mode is SurvivalModeStatus.STRAINED:
        return "limited"
    return "risky"


def risk_premium_for(body_state: Dict[str, Any], activity_label: str) -> float:
    """Риск-надбавка к физиологической нагрузке (плоское поле снапшота).

    Канал реальной стоимости: tick_utils.build_npc_snapshots пишет поле
    risk_premium → BodyEngine прибавляет к нагрузке. Лёгкой активности
    надбавки нет; NORMAL при отсутствии боли — no-op (все каналы прежние).
    limited тоже несёт надбавку (STRAINED: уставший организм тратит больше).
    Состав надбавки — см. risk_premium_components (закрытие долга
    «premium не различает причины риска»).
    """
    return round(sum(risk_premium_components(body_state, activity_label).values()), 4)


# ── SP-4C-C2 (закрытие долга «premium не различает причины риска»): ──
# причины физиологического риска разложены на НЕЗАВИСИМЫЕ компоненты:
#   (а) "mode" — режим организма (survival_mode_step, единственный writer);
#   (б) "pain" — работа через боль (факт тела; боль не банит — Model C —
#       но нагрузка при боли физиологически дороже).
# Порог боли — шкала body_state.pain 0–100 (удар кулаком ≈ +28 pain).
PAIN_RISK_THRESHOLD: float = 40.0
PAIN_RISK_PREMIUM: float = 0.1


def risk_premium_components(body_state: Dict[str, Any], activity_label: str) -> Dict[str, float]:
    """Разложение риск-надбавки по причинам (provenance для тестов/диагностики).

    Лёгкая деятельность надбавки не несёт ни по одной причине (отдых не
    «через боль» — тело не тратит нагрузку, которую надо оплачивать).
    Сумма компонент = risk_premium_for; каждая компонента — самостоятельная
    причина, а не множитель другой (инвариант независимости причин).
    """
    comps: Dict[str, float] = {}
    if not is_heavy_activity(activity_label):
        return comps
    sm = dict(_read(body_state))
    mode = str(sm.get("mode", SurvivalModeStatus.NORMAL.value))
    comps["mode"] = RISK_PREMIUM_BY_MODE.get(mode, 0.0)
    pain = float(body_state.get("pain", 0.0) or 0.0)
    if pain >= PAIN_RISK_THRESHOLD:
        comps["pain"] = PAIN_RISK_PREMIUM
    return comps


def physical_impossible_from_body(body_state: Dict[str, Any], activity_label: str) -> bool:
    """Физическая невозможность конкретной активности — ТОЛЬКО из фактов тела.

    Model C (вердикт Мастера): организм определяет физическую невозможность,
    режим её НЕ переопределяет и не создаёт (критический режим ≠ невозможность).
    Источник — vital_state.is_capable: шок ≥0.7 (моторика заблокирована) или
    структурная потеря ОБЕИХ рук (манипуляция невозможна). Тяжёлая работа
    (классификация physiology_loads) требует манипуляции; лёгкая (отдых/сон/
    еда) — нет (инвариант: невозможна тяжёлая ≠ невозможна лёгкая).
    """
    if not is_heavy_activity(activity_label):
        return False
    # Ленивый импорт: домен → домен, без циклов (vital_state зависит только от typing).
    from app.domain.vital_state import is_capable

    return not is_capable(body_state)
