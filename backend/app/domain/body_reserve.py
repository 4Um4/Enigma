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

from app.domain.body_conditions import CauseKind, PhysiologicalCause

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


# ── Recovery Debt: долговые обязательства организма (ADR-O-462 §13.4) ───────
# Вариант B (вердикт Мастера): отдельные долги ПО ПРИЧИНАМ с происхождением
# и допустимым способом погашения; общий показатель — производное представление
# (total_recovery_debt), не хранилище. Воля НЕ стирает долг (канон
# CAN≠WANT≠INTEND≠ATTEMPT≠SUCCESS) — API воздействия вне механизма отсутствует.

# Каналы погашения: какой тип восстановления гасит какой долг (§13.4 таблица;
# «сон не лечит инфекцию», «лекарство не восстанавливает мышцы мгновенно»,
# «лёгкая работа не ускоряет заживление раны магически»).
REPAY_CHANNELS: Dict[str, Tuple[str, ...]] = {
    "exertion": ("sleep", "rest", "nutrition", "light_activity"),  # мышцы/ССС: отдых/сон/еда; лёгкая активность помогает
    "wound": ("treatment", "time_rest"),                            # ткани: лечение/покой, НЕ сон и НЕ лёгкая работа
    "disease": ("treatment", "time_rest"),                          # болезнь: устранение причины/лекарства/время
    "dehydration": ("hydration", "treatment"),                      # жидкость/электролиты
    "overexertion": ("rest", "sleep", "treatment"),                 # накопленная перегрузка: снижение нагрузки
}


class RecoveryDebtKindError(ValueError):
    """Неизвестный вид долга / канала (closed registry, fail-loud)."""


@dataclass(frozen=True)
class RecoveryDebt:
    """Одно долговое обязательство организма (происхождение + способ погашения).

    amount — накопленная потребность в восстановлении (усл. единицы, ≥0);
    kind — источник (ключ REPAY_CHANNELS); channel-ограничение — какие каналы
    гасят (из таблицы); settled — признак погашения (запись сохраняется
    в истории — не стирается); cause_id — связь с Condition/событием.
    """

    debt_id: str
    kind: str
    amount: float
    created_game_time: float
    cause_id: str = ""
    settled: bool = False

    def __post_init__(self) -> None:
        if not self.debt_id.startswith("debt_"):
            raise ValueError(f"debt_id обязан начинаться с debt_: {self.debt_id!r}")
        if self.kind not in REPAY_CHANNELS:
            raise RecoveryDebtKindError(f"неизвестный вид долга: {self.kind!r} (реестр закрытый)")
        if self.amount < 0:
            raise ValueError(f"долг не может быть отрицательным: {self.amount}")

    def to_dict(self) -> Dict[str, Any]:
        return {
            "debt_id": self.debt_id, "kind": self.kind, "amount": self.amount,
            "created_game_time": self.created_game_time, "cause_id": self.cause_id,
            "settled": self.settled,
        }

    @staticmethod
    def from_dict(d: Dict[str, Any]) -> "RecoveryDebt":
        return RecoveryDebt(
            debt_id=str(d.get("debt_id", "")), kind=str(d.get("kind", "")),
            amount=float(d.get("amount", 0.0)), created_game_time=float(d.get("created_game_time", 0.0)),
            cause_id=str(d.get("cause_id", "")), settled=bool(d.get("settled", False)),
        )


def total_recovery_debt(body_state: Dict[str, Any]) -> float:
    """Производный показатель совокупной нагрузки (сумма открытых долгов).

    НЕ хранится — вычисляется (второго хранилища истины нет, §13.4).
    """
    return round(sum(
        float(d.get("amount", 0.0))
        for d in body_state.get("recovery_debts", []) or []
        if not d.get("settled", False)
    ), 6)


def expenditure_with_debt(
    body_state: Dict[str, Any],
    wanted: float,
    *,
    kind: str,
    cause_id: str = "",
    game_time: float = 0.0,
    seq: int = 0,
) -> Tuple[float, float]:
    """Расход с переливом в долг (единая точка «нагрузка → резерв → долг»).

    Сначала тратится резерв R (apply_reserve_changes); если резерва не хватило —
    недостача УХОДИТ В ДОЛГ (не исчезает в клэмпе — устранение плато SP-3.5).
    Возвращает (фактически списано из R, долг-прирост).
    """
    wanted = float(wanted)
    if wanted < 0:
        raise ValueError("расход не может быть отрицательным (восстановление — через apply_reserve_changes)")
    current = float(body_state.get("reserve", {}).get("value", 1.0))
    from_reserve = min(current, wanted)
    if from_reserve > 0:
        apply_reserve_changes(body_state, [("exertion", -from_reserve, kind, "нагрузка")], game_time=game_time)
    overflow = wanted - from_reserve
    if overflow > 0:
        _accrue_debt(body_state, kind, overflow, cause_id=cause_id, game_time=game_time, seq=seq)
    return round(from_reserve, 6), round(overflow, 6)


def _accrue_debt(body_state: Dict[str, Any], kind: str, amount: float, *, cause_id: str, game_time: float, seq: int) -> None:
    """Нарастить долг того же (kind, cause_id): существующая открытая запись
    долга той же причины УВЕЛИЧИВАЕТСЯ (одно обязательство — один процесс),
    иначе создаётся новая (детерминированный id: seq + game_time)."""
    if kind not in REPAY_CHANNELS:
        raise RecoveryDebtKindError(f"неизвестный вид долга: {kind!r}")
    debts: List[Dict[str, Any]] = list(body_state.get("recovery_debts", []) or [])
    target = next(
        (d for d in debts if d.get("kind") == kind and d.get("cause_id") == cause_id and not d.get("settled", False)),
        None,
    )
    if target is not None:
        target["amount"] = round(float(target["amount"]) + amount, 6)
    else:
        debts.append(RecoveryDebt(
            debt_id=f"debt_{kind}_{int(game_time)}_{seq}", kind=kind, amount=round(amount, 6),
            created_game_time=game_time, cause_id=cause_id,
        ).to_dict())
    body_state["recovery_debts"] = debts


def repay_debts(
    body_state: Dict[str, Any],
    channel: str,
    amount: float,
    *,
    game_time: float = 0.0,
) -> float:
    """Погашение долгов каналом восстановления (FIFO по старшинству — детерминизм).

    channel: sleep/rest/nutrition/light_activity/treatment/hydration/time_rest —
    гасит ТОЛЬКО долги, допускающие этот канал (таблица REPAY_CHANNELS):
    сон не лечит рану, лекарство не наращивает мышцы, лёгкая работа не ускоряет
    заживление. Возвращает фактически погашенное.
    """
    amount = float(amount)
    if amount <= 0:
        return 0.0
    debts: List[Dict[str, Any]] = list(body_state.get("recovery_debts", []) or [])
    # открытые долги, допускающие канал; сортировка по created_game_time (FIFO)
    eligible = sorted(
        (d for d in debts if not d.get("settled", False) and channel in REPAY_CHANNELS.get(d.get("kind", ""), ())),
        key=lambda d: (float(d.get("created_game_time", 0.0)), str(d.get("debt_id", ""))),
    )
    remaining = amount
    paid = 0.0
    for d in eligible:
        if remaining <= 0:
            break
        take = min(float(d["amount"]), remaining)
        d["amount"] = round(float(d["amount"]) - take, 6)
        remaining -= take
        paid += take
        if d["amount"] <= 1e-9:
            d["settled"] = True  # погашено; запись сохраняется (история организма)
    body_state["recovery_debts"] = debts
    return round(paid, 6)


def debt_exceeds_threshold(
    body_state: Dict[str, Any],
    kind: str,
    *,
    threshold: float,
) -> bool:
    """Детектор порога долга (вход Condition = f(Debt, FI, Profile), §13.4).

    threshold — из OrganismProfile (параметр вызывающего; дефолт профиля —
    нейтральный). Создание Condition (истощение/перегрузка) — решение
    вызывающего через apply_condition_changes (единый механизм условий).
    """
    total = sum(
        float(d.get("amount", 0.0))
        for d in body_state.get("recovery_debts", []) or []
        if not d.get("settled", False) and d.get("kind") == kind
    )
    return total > float(threshold)


# ── SP-4B: долги → интерфейс причин (ADR-O-465 ACCEPTED, узкие границы) ─────
# Проекции открытых долгов для Wellbeing Evaluator. НЕ создают Conditions,
# НЕ являются хранилищем. Анти-двойной-учёт (условие 3 вердикта): если долг
# и Condition разделяют cause_id — группировка wellbeing по caused_by
# сводит их в ОДИН кластер (насыщаемое объединение, не сумма).

# Гипотезы проекции (калибровка): пассивный долг не ухудшается сам — urgency
# низкая; непосредственной угрозы жизни долг сам по себе не несёт.
_DEBT_URGENCY: float = 0.2


def debts_to_causes(body_state: Dict[str, Any]) -> Tuple["PhysiologicalCause", ...]:
    """Проекция ОТКРЫТЫХ долгов в интерфейс причин (read-only).

    - settled-долги не проецируются (погашенный долг не создаёт нагрузку);
    - kind → PhysiologicalCause с severity = min(1, amount) (накопленная
      потребность), urgency = _DEBT_URGENCY (гипотеза), FI = min(1, amount)
      (долг ограничивает работоспособность), threat = 0 (долг не убивает сам);
    - caused_by = cause_id долга → wellbeing кластеризует долг и породивший
      его Condition в ОДНУ причину (анти-двойной-учёт, SP-4B условие 3).
    """
    out: List[PhysiologicalCause] = []
    for d in body_state.get("recovery_debts", []) or []:
        if d.get("settled", False):
            continue
        amount = min(1.0, float(d.get("amount", 0.0)))
        if amount <= 0.0:
            continue
        out.append(PhysiologicalCause(
            cause_id=str(d.get("debt_id", "")),
            kind=CauseKind.RECOVERY_DEBT,
            severity=amount,
            urgency=_DEBT_URGENCY,
            functional_impairment=amount,  # гипотеза: долг = ограничение работоспособности
            immediate_life_threat=0.0,
            caused_by=str(d.get("cause_id", "")) or str(d.get("debt_id", "")),
        ))
    return tuple(out)
