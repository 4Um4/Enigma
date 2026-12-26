# path: backend/tests/micro/test_trait_disposition_engine.py
# Назначение: ADR-O-461 Этап 4 (C.4a) — математика диспозиций по калибровочным
#   сценариям Мастера: (1) мёртвая зона — единичное унижение не меняет характер
#   (Торнин); (2) насыщение — прирост затухает у полюса, за границу не выходит;
#   (3) разнообразие независимых источников ускоряет (устойчивость паттерна ≠
#   личности); (4) обратимость — противоречащий опыт возвращает диспозицию;
#   (5) пластичность: rigidity и возраст меняют итог (не сводится к возрасту);
#   (6) legacy-события без axes не участвуют; (7) разные оси — разные диспозиции
#   (матрица, не 1:1); (8) смерть близкого — несколько диспозиций с разными
#   скоростями (r_kj разные).
# Зависимости: trait_disposition_engine, identity_events, tmp-yaml (контроль данных).
# Основные сущности: test_*.

import sys
from pathlib import Path

_BACKEND = Path(__file__).resolve().parents[2]
for _p in (str(_BACKEND), str(_BACKEND / "tests")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import pytest  # noqa: E402

from app.domain.identity_events import TraitDriftEvent  # noqa: E402
from app.services.npc.trait_disposition_engine import (  # noqa: E402
    TraitDispositionEngine,
)


def _ev(source: str, effect: float, axes: dict, tick: int = 100, weight: float = 1.0):
    return TraitDriftEvent(
        tick_id=tick, target_id="npc", source_id=source,
        effect_value=effect, observation_weight=weight, event_type="test", axes=axes,
    )


@pytest.fixture
def engine():
    return TraitDispositionEngine()


def test_single_event_dead_zone(engine):
    """Торнин переживает единичное унижение — характер не обязан меняться.
    Двойная защита: G-механизм (1 событие = слабый паттерн) гасит, ε добивает."""
    ev = _ev("insulter", -0.9, {"significance": 1.0})
    d = engine.compute_next([ev], {})
    delta = d.get("social_validation_sensitivity", 0.0)
    assert abs(delta) < 0.01, f"единичное событие не должно заметно менять характер: {delta}"


def test_saturation_monotonic_decreasing(engine):
    """Повторяющаяся угроза → избегание (−), прирост затухает у полюса (насыщение)."""
    events = [_ev("bandit", -0.9, {"fear": 1.0}, tick=100 + i) for i in range(30)]
    d1 = engine.compute_next(events[:5], {})
    d2 = engine.compute_next(events, {})
    v1 = d1["threat_reactivity"]
    v2 = d2["threat_reactivity"]
    assert v1 < 0.0 < -v1, "угроза-опыт должен двигать к полюсу избегания (−)"
    assert v2 < v1, "больше свидетельств — глубже"
    assert v2 > -1.0, "за полюс выход запрещён"
    # насыщение: прирост следующей порции меньше предыдущей
    d3 = engine.compute_next(events + events[:5], {})
    growth1 = abs(v2 - v1)
    growth2 = abs(d3["threat_reactivity"] - v2)
    assert growth2 < growth1, "насыщение: прирост должен затухать у полюса"


def test_source_diversity_matters(engine):
    """Устойчивость паттерна ≠ личности: разнообразие НЕЗАВИСИМЫХ источников усиливает обобщение."""
    single = [_ev("bandit", -0.9, {"fear": 1.0}, tick=100 + i) for i in range(10)]
    diverse = single[:3] + [_ev("wild_beast", -0.8, {"fear": 1.0}, tick=110)] + [_ev("thief", -0.7, {"fear": 1.0}, tick=120)] + single[3:9]
    d_single = engine.compute_next(single, {})
    d_diverse = engine.compute_next(diverse, {})
    assert abs(d_diverse["threat_reactivity"]) > abs(d_single["threat_reactivity"]), (
        "разнообразие независимых источников должно усиливать обобщение"
    )


def test_reversibility_by_contradicting_experience(engine):
    """Надёжный человек после предательств: противоречащий опыт возвращает диспозицию."""
    betrayals = [_ev(f"traitor_{i % 3}", -0.9, {"fear": 1.0}, tick=100 + i) for i in range(20)]
    d_bad = engine.compute_next(betrayals, {})
    assert d_bad["threat_reactivity"] < 0.0
    kind = [_ev("kind_stranger", 0.9, {"fear": 1.0}, tick=200 + i) for i in range(20)]
    d_back = engine.compute_next(kind, dict(d_bad))
    assert d_back["threat_reactivity"] > d_bad["threat_reactivity"], (
        "противоречащий опыт двигает диспозицию обратно (обратимость)"
    )
    assert d_back["threat_reactivity"] < 0.9, "восстановление — частичное, не мгновенный флип"


def test_plasticity_rigidity_and_age(engine):
    """Индивидуальная пластичность: rigidity и возраст меняют итог; старый — не каменный."""
    events = [_ev("bandit", -0.9, {"fear": 1.0}, tick=100 + i) for i in range(20)]
    d_soft = engine.compute_next(events, {}, age_years=14, identity_rigidity=0.0)
    d_rigid = engine.compute_next(events, {}, age_years=14, identity_rigidity=1.0)
    assert abs(d_soft["threat_reactivity"]) > abs(d_rigid["threat_reactivity"]), (
        "ригидность снижает пластичность"
    )
    d_old = engine.compute_next(events, {}, age_years=146, identity_rigidity=0.0)
    d_young = engine.compute_next(events, {}, age_years=14, identity_rigidity=0.0)
    assert abs(d_young["threat_reactivity"]) > abs(d_old["threat_reactivity"]) > 0.0, (
        "возраст снижает пластичность, но старость — не неподвижность (Орм)"
    )


def test_legacy_events_without_axes_do_not_participate(engine):
    events = [
        TraitDriftEvent(tick_id=1, target_id="npc", source_id="old", effect_value=-0.9, event_type="trauma:fear"),
        _ev("bandit", -0.9, {"fear": 1.0}, tick=2),
    ]
    d = engine.compute_next(events, {})
    # legacy-событие (без axes) не учитывается в E — только осевое (меньше порога)
    assert d == {} or abs(d.get("threat_reactivity", 0.0)) < 0.5


def test_matrix_routes_axes_to_dispositions(engine):
    """Матрица, не 1:1: одно событие затрагивает несколько диспозиций с разной силой."""
    ev = _ev("victor", 0.9, {"control": 0.67, "desire": 0.33}, tick=100)  # Σ|осей|=1 (Этап 3)
    events = [ev] * 12
    d = engine.compute_next(events, {})
    # control-опыт в плюс: agency ↑ (0.7), approach ↑ (0.5×0.5-вклад), threat нет
    assert d["agency_assertiveness"] > 0.0
    assert d["approach_persistence"] > 0.0
    assert d.get("threat_reactivity", 0.0) == 0.0, "нулевая строка матрицы — не влияет"


def test_death_of_close_changes_several_dispositions(engine):
    """Смерть близкого: несколько диспозиций меняются с РАЗНЫМИ скоростями (r_kj разные)."""
    events = [_ev("grief", -0.9, {"fear": 0.67, "desire": -0.33}, tick=100 + i) for i in range(12)]
    d = engine.compute_next(events, {})
    assert d["threat_reactivity"] < 0.0, "grief-страх → избегание"
    assert d["approach_persistence"] != 0.0, "желание-ось задета (desire в матрице)"


def test_bounds_clamped(engine):
    """Границы: D всегда в [−1, +1] даже при экстремальном потоке."""
    events = [_ev("bandit", -1.0, {"fear": 1.0}, tick=i, weight=10.0) for i in range(200)]
    d = engine.compute_next(events, {})
    assert -1.0 <= d["threat_reactivity"] <= 1.0
