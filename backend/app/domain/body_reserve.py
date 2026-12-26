# path: backend/app/domain/body_reserve.py
# Назначение: SP-3 (ADR-O-462 §13, вердикт Мастера APPROVED WITH CORRECTIONS) —
#   Reserve R: запас физиологической устойчивости организма и ЕДИНЫЙ механизм
#   его изменения. R — НЕ HP, НЕ выносливость, НЕ кровь: накопленная цена
#   жизни в неблагоприятных условиях (§13: два масштаба — краткосрочная
#   усталость живёт в BodyEngine-контуре, R — долгосрочный запас).
#   ГРАНИЦЫ (вердикт §13): без двойного списания с Fatigue/Stamina (R-механизм
#   не трогает fatigue/energy и не читает их как резерв); без автовосстановления
#   «прошёл день»; сон/еда/вода восстанавливают ПРИ УСЛОВИЯХ (активные причины
#   истощения перекрывают); асимметрия (глубокое истощение восстанавливается
#   медленнее); возраст/вид — ПАРАМЕТРАМИ вызывающего (профиль), не порогом.
# Зависимости: stdlib (dataclasses, typing) — domain-слой, чистые данные.
# Основные сущности: ReserveLimits (калибровки), apply_reserve_changes,
#   reserve_recovery_multiplier, sleep_recovery_quality, drain/restore-ops.

from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

# ── Калибровочные гипотезы (§13; НЕ канон, пересматриваются калибровкой) ──

# Асимметрия: глубина истощения режет скорость восстановления (чем глубже —
# тем медленнее; §13 «тяжёлое истощение требует продолжительного
# полноценного восстановления»).
_DEEP_EXHAUSTION: float = 0.25          # R ниже этой доли — глубокое истощение
_RECOVERY_MULT_HEALTHY: float = 1.0     # R выше 0.5 — нормальное восстановление
_RECOVERY_MULT_DEPLETED: float = 0.5    # R 0.25..0.5 — замедленное
_RECOVERY_MULT_CRITICAL: float = 0.25   # R < 0.25 — сильно замедленное


@dataclass(frozen=True)
class ReserveLimits:
    """Параметры организации (возраст/вид/особенности — §13: параметры профиля).

    Не пороги выживания, а скорости процессов: как быстро этот организм
    восстанавливается и как быстро его резерв тает.
    """

    recovery_multiplier: float = 1.0   # ≥0; <1 — вялый метаболизм, >1 — живучесть
    drain_multiplier: float = 1.0      # ≥0; <1 — выносливый, >1 — хрупкий


def reserve_recovery_multiplier(
    reserve_value: float,
    *,
    has_active_drains: bool,
    limits: Optional[ReserveLimits] = None,
) -> float:
    """Множитель скорости восстановления по текущему состоянию (§13).

    has_active_drains: продолжающаяся болезнь/дефицит/недосып — восстановление
    ПОЛНОСТЬЮ перекрыто (§13: «могут полностью перекрывать восстановление»;
    анти-эксплойт «отспался при активной болезни»).
    """
    if has_active_drains:
        return 0.0  # причина продолжает действовать — восстановления нет
    if reserve_value > 0.5:
        mult = 1.0
    elif reserve_value > _DEEP_EXHAUSTION:
        mult = _RECOVERY_MULT_DEPLETED
    else:
        mult = _RECOVERY_MULT_CRITICAL  # глубокое истощение: медленно
    return mult * float(limits.recovery_multiplier if limits else 1.0)


def sleep_recovery_quality(
    base_restore: float,
    *,
    organism_healthy: bool,
    rest_environment_ok: bool,
    has_active_drains: bool,
) -> float:
    """Качество восстановления от СНА (§13: сон — главный восстановитель,
    но только когда организм способен восстанавливаться).

    organism_healthy — отсутствие активных истощающих состояний (болезнь/дефицит);
    rest_environment_ok — безопасная/комфортная обстановка; has_active_drains —
    текущие потери, которые режут восстановление (fear/боль — вызывающий решает).

    Возвращает ДОЛЮ [0..1] от базового восстановления для этого сна.
    """
    if has_active_drains:
        return 0.0  # перекрыто (§13)
    frac = 1.0
    if not organism_healthy:
        frac *= 0.5   # болезнь/дефицит режут восстановление, не отменяют сон-базу
    if not rest_environment_ok:
        frac *= 0.5   # некомфортная обстановка — качество ниже
    return frac


def apply_reserve_changes(
    body_state: Dict[str, Any],
    ops: List[Tuple[str, float, str, str]],
    *,
    game_time: float = 0.0,
) -> Dict[str, Any]:
    """ЕДИНЫЙ механизм изменения Reserve R (прецедент apply_condition_changes).

    ops: список (source, amount, cause_id, context):
      - source: "sleep" | "food" | "water" | "exertion" | "disease" | "injury" | …
      - amount: положительное = восстановление, отрицательное = расход
        (доли [0..1] резерва; знак несёт семантику — валидируется);
      - cause_id: связанная причина (условие/событие) или None → "";
      - context: человеческое пояснение (условия/источник наблюдения).

    Контракт:
    - R ∈ [0,1] в body_state["reserve"]["value"] (float), история в
      ["reserve"]["history"] (список записей, newest-last);
    - запись создаётся ТОЛЬКО при реальном изменении (|delta| > eps —
      §13: не писать неизменное тик-к-тику); агрегация одного процесса —
      сливается в последнюю запись (история объясняет, не журналит шум);
    - расход НЕ заходит ниже 0, восстановление НЕ заходит выше 1 (clamp —
      «отсутствие резерва» = честный 0, не отсечение организации);
    - НЕ трогает fatigue/energy/blood_loss (§13: разные оси; двойное
      списание исключено самой формой API — механизм не видит эти поля).
    """
    if "reserve" in body_state and not isinstance(body_state["reserve"], dict):
        raise ValueError("body_state['reserve'] повреждён (не dict) — fail-loud, §ENIGMA-003")

    current = float(body_state.get("reserve", {}).get("value", 1.0))
    history: List[Dict[str, Any]] = list(body_state.get("reserve", {}).get("history", []))

    for source, amount, cause_id, context in ops:
        amount = float(amount)
        if amount == 0.0:
            continue
        prev = current
        current = max(0.0, min(1.0, current + amount))
        delta = round(current - prev, 6)
        if abs(delta) < 1e-6:
            continue  # изменение нулевое — историю не шумим
        record = {
            "delta": delta,
            "source": str(source),
            "cause_id": str(cause_id or ""),
            "game_time": float(game_time),
            "context": str(context or ""),
            "previous_value": round(prev, 6),
            "result_value": round(current, 6),
        }
        # Агрегация §13 («история объясняет, почему резерв изменился», не
        # тик-журнал): дельта того же (source, cause_id) и того же НАПРАВЛЕНИЯ
        # сливается в последнюю запись этого процесса; разворот направления —
        # новый эпизод (работал → отдыхал → снова работал = три записи).
        _target = next(
            (h for h in reversed(history) if h.get("source") == source and h.get("cause_id") == record["cause_id"] and (h["delta"] < 0) == (delta < 0)),
            None,
        )
        if _target is not None:
            _target["delta"] = round(_target["delta"] + delta, 6)
            _target["game_time"] = float(game_time)
            _target["result_value"] = round(current, 6)
        else:
            history.append(record)

    body_state["reserve"] = {"value": round(current, 6), "history": history}
    return body_state
