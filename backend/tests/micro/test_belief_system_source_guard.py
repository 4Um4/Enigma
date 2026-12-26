# path: backend/tests/micro/test_belief_system_source_guard.py
# Назначение: ADR-O-461 / Этап 1 — граница «системная телеметрия / опыт NPC».
#   NPC формирует убеждения только о пережитом опыте (субъекты мира: имена
#   NPC, "player"; обстоятельства: "trauma:*"). События с системным
#   source_id (тилеметрия симулятора) кристаллизоваться не могут — иначе
#   двойной учёт давления: система влияет на NPC, NPC «верит в систему»,
#   убеждение влияет снова (дефект S139-семейства, FIX-RC3).
#   Реестр — единая точка границы (domain/identity_events.is_system_source);
#   локальные списки в потребителях запрещены (двойная правда фильтра).
# Зависимости: identity_events, pattern_detector, belief_crystallization_engine.
# Основные сущности: test_*.

import sys
from pathlib import Path

_BACKEND = Path(__file__).resolve().parents[2]
for _p in (str(_BACKEND), str(_BACKEND / "tests")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from app.domain.identity_events import (
    TraitDriftEvent,
    _SYSTEM_SOURCE_REGISTRY,
    is_system_source,
)
from app.services.npc.belief_crystallization_engine import (
    BeliefCrystallizationEngine,
)
from app.services.npc.pattern_detector import PatternDetector

_DRIVES = {"fear": 0.45, "control": 0.15, "significance": 0.2, "desire": 0.2}


def _events(source_id: str, effect: float, n: int = 5, tick: int = 100) -> list:
    """n одинаковых событий одного источника — устойчивый паттерн."""
    return [
        TraitDriftEvent(
            tick_id=tick + i,
            target_id="maid_lusya",
            source_id=source_id,
            effect_value=effect,
            observation_weight=1.0,
        )
        for i in range(n)
    ]


def _crystallize_from_events(events: list) -> dict:
    """Сквозной путь: события -> PatternDetector -> crystallize -> beliefs."""
    evidence = PatternDetector().detect(events)
    beliefs = BeliefCrystallizationEngine().crystallize(
        evidence_list=evidence,
        drives_base=_DRIVES,
        existing_beliefs=[],
        current_tick=200,
    )
    return {(b.source_id, b.trait): b.weight for b in beliefs}


def test_system_sources_never_crystallize() -> None:
    """Ни один системный источник не становится содержанием убеждения."""
    sources = [f"sys_{i}" for i in range(0)] + list(_SYSTEM_SOURCE_REGISTRY)
    for src in sources:
        for effect in (-0.9, 0.9):  # и угроза, и помощь — одинаково запрещены
            beliefs = _crystallize_from_events(_events(src, effect))
            assert beliefs == {}, (src, effect, beliefs)


def test_system_prefixes_never_crystallize() -> None:
    """События стадий слома (break_progress:*) — телеметрия процесса."""
    beliefs = _crystallize_from_events(_events("break_progress:WARY", -0.7))
    assert beliefs == {}, beliefs


def test_real_sources_still_crystallize() -> None:
    """Не потерять реальный опыт: люди, игрок и пережитые обстоятельства
    кристаллизуются как прежде (негативный поток -> fear)."""
    for src in ("tavern_keeper_tornin", "player", "trauma:will_broken"):
        beliefs = _crystallize_from_events(_events(src, -0.9))
        assert (src, "fear") in beliefs, (src, beliefs)
        assert beliefs[(src, "fear")] > 0.0, (src, beliefs)


def test_real_positive_source_crystallizes_trust() -> None:
    """Позитивный опыт -> trust (не только страх-ветка)."""
    beliefs = _crystallize_from_events(_events("guard_borko", 0.9))
    assert ("guard_borko", "trust") in beliefs, beliefs


def test_pattern_detector_invalid_source_still_fails_loud() -> None:
    """Защита ADR-O-305 от скалярного страха (unknown/пусто) не тронута."""
    import pytest

    for bad in ("unknown", ""):
        with pytest.raises(ValueError):
            PatternDetector().detect(_events(bad, -0.9))


def test_registry_is_single_source_of_truth() -> None:
    """Потребитель обязан использовать реестр, а не локальные списки
    (двойная правда фильтра запрещена)."""
    import app.services.npc.belief_crystallization_engine as bce

    assert not hasattr(bce, "_SYSTEM_SOURCE_IDS")
    assert not hasattr(bce, "_SYSTEM_SOURCE_PREFIXES")


def test_registry_members_documented() -> None:
    """Каждый член реестра имеет владельца и обоснование — без «на всякий случай»."""
    for src, owner in _SYSTEM_SOURCE_REGISTRY.items():
        assert isinstance(src, str) and src, src
        assert isinstance(owner, str) and len(owner) > 10, src
