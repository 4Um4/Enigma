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
