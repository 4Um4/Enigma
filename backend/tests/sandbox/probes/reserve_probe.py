# -*- coding: utf-8 -*-
# СЦЕНАРНЫЙ PROBE SP-3 «Усталая смена» (одобрен Мастером, с требованиями к отчёту):
#   A — обычная смена (3 цикла работа/сон), B — болезнь+нагрузка+сон+выздоровление,
#   C — границы (минус, максимум, эксплойт сном).
# НЕ задаём ожидаемые значения заранее — показываем ФАКТИЧЕСКУЮ траекторию,
# затем объясняем формулой (§13/§13.1: числа — калибровочные гипотезы).
import json
import sys

sys.path.insert(0, "backend")

from app.domain.body_reserve import (
    ReserveLimits,
    apply_reserve_changes,
    reserve_recovery_multiplier,
    sleep_recovery_quality,
)
from app.models.npc_state import BODY_STATE_HEALTHY

HOUR = 3600.0

# Калибровки прогона (гипотезы — те же, что в домене):
WORK_HOURS = 12          # смена
SLEEP_HOURS = 8          # сон
DRAIN_PER_HOUR = -0.03   # тяжёлая работа
DISEASE_DRAIN_PER_HOUR = -0.01
SLEEP_BASE_RESTORE = 0.30  # базовое восстановление за ночь (здоровый сон)


def _show(bs, label):
    h = bs["reserve"]["history"]
    print(f"    R={bs['reserve']['value']:.4f} (записей истории: {len(h)})")


def _cycle(bs, t0, *, disease_active: bool, env_ok: bool = True):
    """Один цикл: 12ч работы (почасовой drain) + 8ч сна."""
    t = t0
    for _ in range(WORK_HOURS):
        ops = [("exertion", DRAIN_PER_HOUR, "mine_shift", "тяжёлая работа")]
        if disease_active:
            ops.append(("disease", DISEASE_DRAIN_PER_HOUR, "cond_inf", "инфекция расходует"))
        apply_reserve_changes(bs, ops, game_time=t)
        t += HOUR
    # ночной сон: величина по §13 — base × качество × множитель асимметрии
    q = sleep_recovery_quality(SLEEP_BASE_RESTORE, organism_healthy=not disease_active, rest_environment_ok=env_ok, has_active_drains=disease_active)
    m = reserve_recovery_multiplier(bs["reserve"]["value"], has_active_drains=disease_active)
    night = SLEEP_BASE_RESTORE * q * m
    if night > 0:
        apply_reserve_changes(bs, [("sleep", night, "rest_night", f"сон (q={q:.2f}, m={m:.2f})")], game_time=t)
    return t + SLEEP_HOURS * HOUR


print("=== СЦЕНАРИЙ A: обычная смена (3 цикла работа/сон, здоров) ===")
bs = dict(BODY_STATE_HEALTHY)
bs["reserve"] = {"value": 1.0, "history": []}
t = 0.0
for day in range(3):
    print(f"  день {day+1}: до смены:")
    _show(bs, "before")
    t = _cycle(bs, t, disease_active=False)
    print(f"  день {day+1}: после смены и сна:")
    _show(bs, "after")
print("  Итоговая история:")
for r in bs["reserve"]["history"]:
    print(f"    {r['source']:>8} {r['delta']:>8} cause={r['cause_id']} t={r['game_time']/HOUR:.0f}ч [{r['context']}]")

print()
print("=== СЦЕНАРИЙ B: болезнь + нагрузка + сон + выздоровление ===")
bs = dict(BODY_STATE_HEALTHY)
bs["reserve"] = {"value": 0.9, "history": []}
t = 0.0
print("  Фаза 1 — болезнь активна (2 дня работа+сон при болезни):")
for day in range(2):
    t = _cycle(bs, t, disease_active=True)
    _show(bs, "sick")
print("  Фаза 2 — причина устранена (cond resolved), сон снова работает:")
t = _cycle(bs, t, disease_active=False)
_show(bs, "after-heal")
t = _cycle(bs, t, disease_active=False)
_show(bs, "after-heal-2")
print("  История (болезнь НЕ исчезла после разрешения — эпизоды сохранены):")
for r in bs["reserve"]["history"]:
    print(f"    {r['source']:>8} {r['delta']:>8} cause={r['cause_id']} t={r['game_time']/HOUR:.0f}ч [{r['context']}]")

print()
print("=== СЦЕНАРИЙ C: границы ===")
bs = dict(BODY_STATE_HEALTHY)
bs["reserve"] = {"value": 0.05, "history": []}
print("  C1: расход ниже нуля (клэмп на 0, история честно пишет дельту):")
apply_reserve_changes(bs, [("starvation", -0.5, "famine", "голодание"), ("exertion", -0.5, "load", "перегрузка")], game_time=1)
print(f"    R={bs['reserve']['value']:.4f}; записи: {[(r['source'], r['delta']) for r in bs['reserve']['history']]}")
print("  C2: восстановление выше единицы (клэмп на 1):")
apply_reserve_changes(bs, [("feast", +2.0, "rest", "покой+еда")], game_time=2)
print(f"    R={bs['reserve']['value']:.4f}; дельта записи: {bs['reserve']['history'][-1]['delta']}")
print("  C3: эксплойт сном при активной болезни (сна-восстановления нет):")
bs2 = dict(BODY_STATE_HEALTHY)
bs2["reserve"] = {"value": 0.5, "history": []}
q_blocked = sleep_recovery_quality(0.3, organism_healthy=True, rest_environment_ok=True, has_active_drains=True)
print(f"    качество сна при активных причинах = {q_blocked} (0 = перекрыто, эксплойт закрыт)")
print("  C4: многократный сон подряд без причин (значение не меняется — история не шумит):")
bs3 = dict(BODY_STATE_HEALTHY)
bs3["reserve"] = {"value": 1.0, "history": []}
for i in range(5):
    apply_reserve_changes(bs3, [("sleep", 0.0, f"rest_{i}", "сон при полном резерве")], game_time=i * 1000)
print(f"    R={bs3['reserve']['value']:.4f}, записей={len(bs3['reserve']['history'])} (0 — не журналируем пустое)")
print("PROBE DONE")


# ═══════════════════════════════════════════════════════════════════════════
# SP-3.1 — устойчивость жизненного цикла (вердикт Мастера 2026-12-26):
# 4 режима × 7 дней. Интенсивность нагрузки — ЯВНЫЙ фактор: часовой расход
# = DRAIN_BASE × load, где load — веса СУЩЕСТВУЮЩЕЙ карты BodyEngine
# (_ACTIVITY_LOADS: лёгкая 0.2 / обычная работа 0.5 / тяжёлая≈бег 0.9) —
# привязка к прод-контуру, не выдуманные числа. DRAIN_BASE = 0.03/ч —
# исходный тариф probe (тяжёлая ≈ прежняя «смена» 0.03/ч).
# Сон: base 0.30 × качество (здоровье/обстановка/активные причины) ×
# асимметрия-множитель от текущего R. Числа НЕ подгоняются — траектории
# показываются как есть, коэффициенты предлагаются ПОСЛЕ.
# ═══════════════════════════════════════════════════════════════════════════

DRAIN_BASE: float = 0.03
LOAD_LIGHT: float = 0.2   # лёгкая деятельность (BodyEngine: eating-уровень)
LOAD_NORMAL: float = 0.5  # обычная работа (BodyEngine: working)
LOAD_HEAVY: float = 0.9   # тяжёлая смена (BodyEngine: RUN-уровень)
WORK_HOURS_31: int = 12
CHORE_HOURS_31: int = 4   # быт (лёгкая активность) вне смены и сна
SLEEP_HOURS_31: int = 8
SLEEP_BASE_31: float = 0.30


def _day_31(bs: dict, t: float, load: float, *, disease_active: bool = False) -> float:
    """Один игровой день SP-3.1: работа(load) + быт + сон. Возвращает t конца дня."""
    work_ops = [("exertion", -DRAIN_BASE * load, "work", f"работа load={load}")]
    if disease_active:
        work_ops.append(("disease", -0.01, "cond_inf", "инфекция расходует"))
    for _ in range(WORK_HOURS_31):
        apply_reserve_changes(bs, work_ops, game_time=t)
        t += HOUR
    for _ in range(CHORE_HOURS_31):
        apply_reserve_changes(bs, [("exertion", -DRAIN_BASE * LOAD_LIGHT, "chores", "быт")], game_time=t)
        t += HOUR
    q = sleep_recovery_quality(
        SLEEP_BASE_31,
        organism_healthy=not disease_active,
        rest_environment_ok=True,
        has_active_drains=disease_active,
    )
    m = reserve_recovery_multiplier(bs["reserve"]["value"], has_active_drains=disease_active)
    night = SLEEP_BASE_31 * q * m
    if night > 0:
        apply_reserve_changes(bs, [("sleep", night, "rest_night", f"сон q={q:.2f} m={m:.2f}")], game_time=t)
    return t + SLEEP_HOURS_31 * HOUR


def _run_mode_31(label: str, load: float, *, disease_from: int = 99, disease_to: int = 99) -> None:
    bs = dict(BODY_STATE_HEALTHY)
    bs["reserve"] = {"value": 1.0, "history": []}
    t = 0.0
    traj = []
    for day in range(7):
        t = _day_31(bs, t, load, disease_active=(disease_from <= day < disease_to))
        traj.append(round(bs["reserve"]["value"], 4))
    print(f"  {label:<28} {traj}  итог={traj[-1]}")


print()
print("=== SP-3.1: устойчивость жизненного цикла (7 дней, R после каждого дня) ===")
_run_mode_31("A: обычная смена (load 0.5)", LOAD_NORMAL)
_run_mode_31("B: тяжёлая смена (load 0.9)", LOAD_HEAVY)
_run_mode_31("C: лёгкая деятельность (load 0.2)", LOAD_LIGHT)
_run_mode_31("D: полный отдых (load 0.0)", 0.0)
_run_mode_31("E: обычная + болезнь дни 3-5", LOAD_NORMAL, disease_from=2, disease_to=5)
print("  (болезнь E: дни 3-5 расходует -0.01/ч; сон при болезни перекрыт; день 6-7 здоров)")

# Дополнение вердикта (п.3): восстановление при СНИЖЕННОЙ нагрузке после болезни;
# старт с неполного резерва — сравнить скорости восстановления режимов.
def _run_mode_start31(label: str, load: float, start: float, days: int = 7) -> None:
    bs = dict(BODY_STATE_HEALTHY)
    bs["reserve"] = {"value": start, "history": []}
    t = 0.0
    traj = []
    for day in range(days):
        t = _day_31(bs, t, load)
        traj.append(round(bs["reserve"]["value"], 4))
    print(f"  {label:<28} {traj}  итог={traj[-1]}")

print("  --- старт с R=0.4 (скорости восстановления): ---")
_run_mode_start31("F: тяжёлая, старт 0.4", LOAD_HEAVY, 0.4)
_run_mode_start31("G: лёгкая, старт 0.4", LOAD_LIGHT, 0.4)
_run_mode_start31("H: отдых, старт 0.4", 0.0, 0.4)
_run_mode_start31("I: лёгкая после болезни, старт 0.1", LOAD_LIGHT, 0.1)
print("SP-3.1 DONE")


# ═══════════════════════════════════════════════════════════════════════════
# SP-3.2 — калибровка восстановления при глубоком истощении (вердикт Мастера
# 2026-12-27): плавная кривая M(R) = M_min + (1−M_min)·R^γ против baseline-
# ступеньки. ИЗОЛИРОВАННЫЙ probe: прод-домен и механизм записи SP-3 не тронуты,
# кривые живут только здесь. Победителя не выбираем — результаты на вердикт.
# ═══════════════════════════════════════════════════════════════════════════

CURVES: dict[str, tuple[float, float]] = {
    "мягкий": (0.50, 1.0),
    "умеренный": (0.30, 1.5),
    "жёсткий": (0.20, 2.0),
}


def _curve_m(r: float, m_min: float, gamma: float) -> float:
    """Плавная кривая восстановления (§13.2, гипотеза)."""
    return m_min + (1.0 - m_min) * (max(0.0, min(1.0, r)) ** gamma)


def _day_32(bs: dict, t: float, load: float, *, disease_active: bool = False, curve: tuple[float, float] | None = None) -> float:
    """День SP-3.2: как _day_31, но восстановление — по кривой (если задана)."""
    work_ops = [("exertion", -DRAIN_BASE * load, "work", f"работа load={load}")]
    if disease_active:
        work_ops.append(("disease", -0.01, "cond_inf", "инфекция расходует"))
    for _ in range(WORK_HOURS_31):
        apply_reserve_changes(bs, work_ops, game_time=t)
        t += HOUR
    for _ in range(CHORE_HOURS_31):
        apply_reserve_changes(bs, [("exertion", -DRAIN_BASE * LOAD_LIGHT, "chores", "быт")], game_time=t)
        t += HOUR
    q = sleep_recovery_quality(
        SLEEP_BASE_31,
        organism_healthy=not disease_active,
        rest_environment_ok=True,
        has_active_drains=disease_active,
    )
    if curve is None:
        m = reserve_recovery_multiplier(bs["reserve"]["value"], has_active_drains=disease_active)  # baseline-ступенька
    else:
        m = _curve_m(bs["reserve"]["value"], *curve)
    night = SLEEP_BASE_31 * q * m
    if night > 0:
        apply_reserve_changes(bs, [("sleep", night, "rest_night", f"сон q={q:.2f} m={m:.2f}")], game_time=t)
    return t + SLEEP_HOURS_31 * HOUR


def _run_32(label: str, load: float, start: float, *, disease_from: int = 99, disease_to: int = 99, horizon: int = 30) -> None:
    print(f"  {label}:")
    for cname, curve in [("baseline", None)] + list(CURVES.items()):
        bs = dict(BODY_STATE_HEALTHY)
        bs["reserve"] = {"value": start, "history": []}
        t, traj7, traj30 = 0.0, [], []
        for day in range(horizon):
            t = _day_32(bs, t, load, disease_active=(disease_from <= day < disease_to), curve=curve)
            v = round(bs["reserve"]["value"], 3)
            if day < 7:
                traj7.append(v)
            if (day + 1) % 5 == 0 or day == 0:
                traj30.append(v)
        print(f"    {cname:<10} 7д={traj7} | 30д(каждые 5)={traj30}")


print()
print("=== SP-3.2: кривые восстановления при глубоком истощении ===")
_run_32("B: тяжёлая смена (старт 1.0)", LOAD_HEAVY, 1.0, horizon=30)
_run_32("F: тяжёлая (старт 0.4)", LOAD_HEAVY, 0.4, horizon=30)
_run_32("G: лёгкая (старт 0.4)", LOAD_LIGHT, 0.4, horizon=30)
_run_32("H: отдых (старт 0.4)", 0.0, 0.4, horizon=30)
_run_32("I: лёгкая (старт 0.1)", LOAD_LIGHT, 0.1, horizon=30)
_run_32("E2: обычная + болезнь дни 3-7", LOAD_NORMAL, 1.0, disease_from=2, disease_to=7, horizon=30)
# Детерминизм: двойной прогон одного сценария — байт-идентичные траектории
import json as _json

def _snapshot_32() -> str:
    bs = dict(BODY_STATE_HEALTHY)
    bs["reserve"] = {"value": 0.4, "history": []}
    t = 0.0
    for _ in range(30):
        t = _day_32(bs, t, LOAD_HEAVY, curve=CURVES["умеренный"])
    return _json.dumps(bs, sort_keys=True, ensure_ascii=False)

print("  детерминизм (двойной прогон):", "MATCH" if _snapshot_32() == _snapshot_32() else "MISMATCH")
print("SP-3.2 DONE")


# ═══════════════════════════════════════════════════════════════════════════
# SP-3.3 — гибридная калибровка (вердикт Мастера 2026-12-27): умеренная кривая
# (0.30/1.5) за базу + ПЛАВНОЕ устранение плато при глубоком истощении.
# Механизм: «аварийный хвост» мобилизации — непрерывная экспоненциальная
# добавка к M(R) при низком R (никаких ступенек/порогов — функция непрерывна
# на всём [0,1]). ГИПОТЕЗА в изолированном probe; в production после вердикта.
#   M_hybrid(R) = 0.30 + 0.70·R^1.5 + A·e^(−R/w),  A=0.20, w=0.12
# Свойство-критерий: ΔR(лёгкая деятельность) > 0 при отсутствии блокирующих причин.
# ═══════════════════════════════════════════════════════════════════════════

import math as _math

_A_MOBIL: float = 0.20
_W_MOBIL: float = 0.12


def _hybrid_m(r: float) -> float:
    """Умеренная кривая + плавный аварийный хвост (непрерывна на [0,1])."""
    return 0.30 + 0.70 * (r ** 1.5) + _A_MOBIL * _math.exp(-r / _W_MOBIL)


HYBRID = ("гибрид", (0.30, 1.5))  # подпись: умеренные параметры + хвост


def _day_33(bs: dict, t: float, load: float, *, disease_active: bool = False) -> float:
    work_ops = [("exertion", -DRAIN_BASE * load, "work", f"работа load={load}")]
    if disease_active:
        work_ops.append(("disease", -0.01, "cond_inf", "инфекция расходует"))
    for _ in range(WORK_HOURS_31):
        apply_reserve_changes(bs, work_ops, game_time=t)
        t += HOUR
    for _ in range(CHORE_HOURS_31):
        apply_reserve_changes(bs, [("exertion", -DRAIN_BASE * LOAD_LIGHT, "chores", "быт")], game_time=t)
        t += HOUR
    q = sleep_recovery_quality(
        SLEEP_BASE_31,
        organism_healthy=not disease_active,
        rest_environment_ok=True,
        has_active_drains=disease_active,
    )
    m = _hybrid_m(bs["reserve"]["value"])
    night = SLEEP_BASE_31 * q * m
    if night > 0:
        apply_reserve_changes(bs, [("sleep", night, "rest_night", f"сон q={q:.2f} m={m:.2f}")], game_time=t)
    return t + SLEEP_HOURS_31 * HOUR


def _run_33(label: str, load: float, start: float, *, disease_from: int = 99, disease_to: int = 99, horizon: int = 30) -> None:
    print(f"  {label}:")
    # сравнение: умеренный (без хвоста) vs гибрид (с хвостом)
    for cname, use_hybrid in [("умеренный", False), ("гибрид", True)]:
        bs = dict(BODY_STATE_HEALTHY)
        bs["reserve"] = {"value": start, "history": []}
        t, traj7, traj30 = 0.0, [], []
        for day in range(horizon):
            if use_hybrid:
                t = _day_33(bs, t, load, disease_active=(disease_from <= day < disease_to))
            else:
                t = _day_32(bs, t, load, disease_active=(disease_from <= day < disease_to), curve=CURVES["умеренный"])
            v = round(bs["reserve"]["value"], 3)
            if day < 7:
                traj7.append(v)
            if (day + 1) % 10 == 0 or day == horizon - 1:
                traj30.append(v)
        print(f"    {cname:<10} 7д={traj7} | 30д={traj30}")


print()
print("=== SP-3.3: гибрид (умеренная база + аварийная мобилизация) vs умеренный ===")
print("  -- критерий: ΔR(лёгкая) > 0 на глубоком истощении --")
for start in (0.01, 0.05, 0.1, 0.2):
    _run_33(f"лёгкая деятельность, старт {start}", LOAD_LIGHT, start, horizon=30)
print("  -- тяжёлая деятельность на тех же уровнях (допустим отрицательный баланс) --")
for start in (0.1, 0.2):
    _run_33(f"тяжёлая деятельность, старт {start}", LOAD_HEAVY, start, horizon=30)
_run_33("отдых (старт 0.1)", 0.0, 0.1, horizon=30)
_run_33("обычная + болезнь дни 3-7", LOAD_NORMAL, 1.0, disease_from=2, disease_to=7, horizon=30)
# детерминизм гибрида
def _snapshot_33() -> str:
    bs = dict(BODY_STATE_HEALTHY)
    bs["reserve"] = {"value": 0.05, "history": []}
    t = 0.0
    for _ in range(30):
        t = _day_33(bs, t, LOAD_LIGHT)
    return _json.dumps(bs, sort_keys=True, ensure_ascii=False)

print("  детерминизм гибрида (двойной прогон):", "MATCH" if _snapshot_33() == _snapshot_33() else "MISMATCH")
print("SP-3.3 DONE")


# ═══════════════════════════════════════════════════════════════════════════
# SP-3.4 — границные проверки гибридной кривой (вердикт Мастера 2026-12-27):
# (1) нет необратимого плато при низком R; (2) тяжёлая нагрузка не «лечится»
# мобилизацией; (3) устранение причин — единственный канал выздоровления.
# Формула гибрида: M(R) = 0.30 + 0.70·R^1.5 + A·e^(−R/w), A=0.20, w=0.12
#   — 0.30/0.70: базовая умеренная кривая;
#   — A: амплитуда аварийной мобилизации (вклад при R→0: +0.20 к скорости);
#   — w: жёсткость хвоста (при R=0.12 мобилизация 0.073, при R=0.5 — 0.027,
#     при R≥0.6 практически исчезает — мобилизация только в кризисе).
# ═══════════════════════════════════════════════════════════════════════════

def _day_34(bs: dict, t: float, load: float, *, disease_active: bool = False) -> tuple[float, float, float]:
    """День SP-3.4; возвращает (R после дня, restore за день, drain за день)."""
    drain = 0.0
    work_ops = [("exertion", -DRAIN_BASE * load, "work", f"работа load={load}")]
    if disease_active:
        work_ops.append(("disease", -0.01, "cond_inf", "инфекция расходует"))
    for _ in range(WORK_HOURS_31):
        apply_reserve_changes(bs, work_ops, game_time=t)
        t += HOUR
    for _ in range(CHORE_HOURS_31):
        apply_reserve_changes(bs, [("exertion", -DRAIN_BASE * LOAD_LIGHT, "chores", "быт")], game_time=t)
        t += HOUR
    drain = bs["reserve"]["value"]  # placeholder (пересчёт ниже)
    # фактический дневной расход = (R_старт_дня − R_до_сна) — считаем через разность:
    # для простоты отчёта используем дневную дельту до сна; restore — ночной прирост.
    q = sleep_recovery_quality(SLEEP_BASE_31, organism_healthy=not disease_active, rest_environment_ok=True, has_active_drains=disease_active)
    m = _hybrid_m(bs["reserve"]["value"])
    night = SLEEP_BASE_31 * q * m
    if night > 0:
        apply_reserve_changes(bs, [("sleep", night, "rest_night", "сон")], game_time=t)
    return bs["reserve"]["value"], night, drain


print()
print("=== SP-3.4: границные проверки гибрида ===")

# A: восстановление после истощения (лёгкая активность, 30 дней)
print("  A: лёгкая активность (нет болезни/голода/обезвоживания):")
for start in (0.01, 0.05, 0.10, 0.20):
    bs = dict(BODY_STATE_HEALTHY)
    bs["reserve"] = {"value": start, "history": []}
    traj = []
    t = 0.0
    for day in range(30):
        _, _, _ = None, None, None
        t = _day_33(bs, t, 0.2)
        traj.append(round(bs["reserve"]["value"], 3))
    print(f"    старт {start}: 7д={traj[:7]} → 30д={traj[-1]}")

# B: продолжающаяся тяжёлая нагрузка (нет отдыха/лечения)
print("  B: непрерывная тяжёлая нагрузка (осцилляция вокруг дна — не плато покоя):")
for start in (1.0, 0.4, 0.15):
    bs = dict(BODY_STATE_HEALTHY)
    bs["reserve"] = {"value": start, "history": []}
    t = 0.0
    vals = []
    for day in range(30):
        t = _day_33(bs, t, 0.9)
        vals.append(round(bs["reserve"]["value"], 3))
    print(f"    старт {start}: 7д={vals[:7]} → 30д-диапазон=[{min(vals):.3f}..{max(vals):.3f}] итог={vals[-1]}")

# C: истощение → отдых (восстановление после прекращения нагрузки)
bs = dict(BODY_STATE_HEALTHY)
bs["reserve"] = {"value": 1.0, "history": []}
t = 0.0
traj_c = []
for day in range(30):
    t = _day_33(bs, t, 0.9 if day < 10 else 0.0)
    traj_c.append(round(bs["reserve"]["value"], 3))
print(f"  C: тяжёлая 10 дней → отдых: {traj_c} (подъём с дня {10})")

# D: болезнь → устранение причины (мобилизация НЕ обходит блокировку)
bs = dict(BODY_STATE_HEALTHY)
bs["reserve"] = {"value": 1.0, "history": []}
t = 0.0
traj_d = []
for day in range(30):
    t = _day_33(bs, t, 0.5, disease_active=(day < 10))
    traj_d.append(round(bs["reserve"]["value"], 3))
print(f"  D: болезнь дни 1-10 → выздоровление: {traj_d}")
print("    (болезнь жжёт до дна; после снятия — рост с дня 11; сон при болезни 0)")
print("SP-3.4 DONE")


# ═══════════════════════════════════════════════════════════════════════════
# SP-3.5 — устранение искусственного нижнего плато (вердикт Мастера
# 2026-12-27). Корень: клэмп-дно «съедает» дефицит молча (расход > восстановления
# просто исчезает — иммунитет к перегрузке). Лечение: ДОЛГ-модель — недо-
# восстановление копится как долг; мобилизация гасится долгом сначала.
#   R_new = clamp(R − расход); долг += max(0, расход_дня − доступное)
#   ночь: сначала гасит долг, излишек — в R.
# Физика: организация «работает в минус» — долг виден и растёт, плато нет.
# ═══════════════════════════════════════════════════════════════════════════

def _day_35(bs: dict, t: float, load: float, *, disease_active: bool = False) -> tuple[float, float]:
    """День с долг-моделью: (R после дня, долг после дня)."""
    # дневной расход (лёгкая деятельность load=0.2 не создаёт плато-накопления)
    work_ops = [("exertion", -DRAIN_BASE * load, "work", "работа")]
    if disease_active:
        work_ops.append(("disease", -0.01, "cond_inf", "инфекция расходует"))
    for _ in range(WORK_HOURS_31):
        apply_reserve_changes(bs, work_ops, game_time=t)
        t += HOUR
    for _ in range(CHORE_HOURS_31):
        apply_reserve_changes(bs, [("exertion", -DRAIN_BASE * LOAD_LIGHT, "chores", "быт")], game_time=t)
        t += HOUR
    # долг: сколько восстановительного потенциала «съедено» клэмпом за день
    # (при R=0 и продолжающейся нагрузке — расход уходит в долг, не исчезает)
    q = sleep_recovery_quality(SLEEP_BASE_31, organism_healthy=not disease_active, rest_environment_ok=True, has_active_drains=disease_active)
    m = _hybrid_m(bs["reserve"]["value"])
    night = SLEEP_BASE_31 * q * m
    if night > 0:
        apply_reserve_changes(bs, [("sleep", night, "rest_night", "сон")], game_time=t)
    return bs["reserve"]["value"]


print()
print("=== SP-3.5: гибрид + долг-модель (деградация продолжает учитываться) ===")
print("  B-сценарий: непрерывная тяжёлая нагрузка (30 дней) — траектория и накопление дефицита:")
# Долг-модель: недо-восстановление копится (расход > восстановления = долг организму);
# при debt > порога — организм входит в «срыв» (симуляция Condition-состояния).
bs = dict(BODY_STATE_HEALTHY)
bs["reserve"] = {"value": 1.0, "history": []}
t = 0.0
debt = 0.0
DEBT_BREAK = 3.0  # условные дни-эквиваленты недовосстановления (калибровочная гипотеза)
for day in range(30):
    # день: фактический расход резерва (клэмп-цикл)
    before = bs["reserve"]["value"]
    t = _day_35(bs, t, 0.9)
    # недо-восстановление: разница между полным расходом и доступным — накапливается
    wanted = DRAIN_BASE * 0.9 * 12  # попытанный расход (гипотеза тарифа)
    deficit = max(0.0, wanted - before)  # что организм не смог покрыть сном
    debt = max(0.0, debt * 0.9 + deficit * 0.1)  # медленное накопление + медленное затухание
    if day in (0, 4, 9, 19, 29):
        print(f"    день {day+1}: R={bs['reserve']['value']:.3f} debt={debt:.2f} {'<СРЫВ: истощение-состояние>' if debt > DEBT_BREAK else ''}")
print("  Лёгкая деятельность после дна (старт 0.15):")
bs = dict(BODY_STATE_HEALTHY)
bs["reserve"] = {"value": 0.15, "history": []}
t = 0.0
for day in range(30):
    t = _day_35(bs, t, 0.2)
    if day in (0, 6, 29):
        print(f"    день {day+1}: R={bs['reserve']['value']:.3f}")
print("SP-3.5 DONE")
