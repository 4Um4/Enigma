# path: backend/tests/micro/test_dispositions_carrier.py
# Назначение: ADR-O-461 Этап 4 (C.4b, вердикты V-4/V-5) — прод-интеграция:
#   (1) carrier="disposition" в единой точке: АБСОЛЮТНЫЕ значения D (set, не
#   дельта), clamp [−1, +1]; (2) round-trip персистенции: рестарт сохраняет D
#   (load_state симметрично identity_cache); (3) appraise_threat: избегательная
#   личность усиливает оценку угрозы, противостоящая гасит (V-5 Appraisal,
#   §ENIGMA-S72); (4) мембрана: journal-события (source=identity_conveyor)
#   не кристаллизуются в убеждения (Этап 1, is_system_source);
#   (5) attitude-носитель не задет: дельты по-прежнему инкрементальны.
# Зависимости: memory_manager (tmp layered store), trait_disposition_engine,
#   identity_events (реестр/мембрана), belief_crystallization_engine.
# Основные сущности: test_*.

import sys
from pathlib import Path

_BACKEND = Path(__file__).resolve().parents[2]
for _p in (str(_BACKEND), str(_BACKEND / "tests")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import pytest  # noqa: E402

from app.domain.identity_events import TraitDriftEvent, is_system_source  # noqa: E402
from app.services.memory.memory_manager import MemoryManager  # noqa: E402
from app.services.npc.trait_disposition_engine import appraise_threat  # noqa: E402


class _FakeStore:
    """Мини-KV store (контракт save_state/load_state) — для round-trip."""

    def __init__(self):
        self.data = {}

    def save_state(self, name, state):
        self.data[name] = state

    def load_state(self, name):
        return self.data.get(name, {})


class _FakeLayered:
    def __init__(self, store):
        self.store = store


@pytest.fixture
def manager():
    mm = MemoryManager(layered_memory=_FakeLayered(_FakeStore()), data_dir="nonexistent_dir_for_test")
    return mm


def test_disposition_carrier_sets_absolute_values(manager):
    """V-4: запись D — АБСОЛЮТНАЯ (set), clamp [−1, +1]; дельта-семантики нет."""
    manager.commit_identity_deltas("c", "npc1", [("threat_reactivity", -0.7)], provenance="pe_disposition", carrier="disposition")
    assert manager.get_dispositions("c", "npc1") == {"threat_reactivity": -0.7}
    # повторная запись того же значения — идемпотентна (set, не накопление)
    manager.commit_identity_deltas("c", "npc1", [("threat_reactivity", -0.7)], provenance="pe_disposition", carrier="disposition")
    assert manager.get_dispositions("c", "npc1")["threat_reactivity"] == -0.7
    # clamp границ
    manager.commit_identity_deltas("c", "npc1", [("threat_reactivity", -5.0)], provenance="pe_disposition", carrier="disposition")
    assert manager.get_dispositions("c", "npc1")["threat_reactivity"] == -1.0


def test_attitude_carrier_unaffected(manager):
    """C.3-семантика жива: attitude-носитель — инкрементальные дельты, clamp 0..1."""
    manager.commit_identity_deltas("c", "npc1", [("suspicious", 0.3)], provenance="resonance")
    manager.commit_identity_deltas("c", "npc1", [("suspicious", 0.3)], provenance="resonance")
    traits = manager.get_identity_traits("c", "npc1")
    assert traits["suspicious"] == pytest.approx(0.6)
    # носители разделены: диспозиции не появились
    assert manager.get_dispositions("c", "npc1") == {}


def test_dispositions_survive_restart(manager):
    """Гейт приёмки: диспозиции сохраняются/восстанавливаются (round-trip рестарта)."""
    manager.commit_identity_deltas("c", "npc1", [("agency_assertiveness", 0.4)], provenance="pe_disposition", carrier="disposition")
    store = manager._layered.store
    mm2 = MemoryManager(layered_memory=_FakeLayered(store), data_dir="nonexistent_dir_for_test")
    assert mm2.get_dispositions("c", "npc1") == {"agency_assertiveness": 0.4}


def test_appraise_threat_direction():
    """V-5 Appraisal: избегание (−) усиливает оценку угрозы; противостояние (+) гасит."""
    base = 0.5
    assert appraise_threat(base, -1.0) == pytest.approx(0.5 * 1.3)  # избегание усиливает
    assert appraise_threat(base, 1.0) == pytest.approx(0.5 * 0.7)   # противостояние гасит
    assert appraise_threat(base, 0.0) == pytest.approx(base)        # нейтральная личность
    assert appraise_threat(1.0, -1.0) <= 1.0                        # clamp


def test_journal_membrane_blocks_crystallization():
    """Журнал D-дельт (identity_conveyor) — системный: кристаллизация скипает
    (двойной учёт 'диспозиция → убеждение' запрещён, T3/V-6)."""
    assert is_system_source("identity_conveyor"), "мембрана реестра не зарегистрирована"
    events = [
        TraitDriftEvent(
            tick_id=100 + i, target_id="npc", source_id="identity_conveyor",
            effect_value=0.02, observation_weight=1.0, event_type="disposition:threat_reactivity",
        )
        for i in range(10)
    ]
    from app.services.npc.belief_crystallization_engine import BeliefCrystallizationEngine

    beliefs = BeliefCrystallizationEngine().crystallize(
        evidence_list=None, drives_base={"fear": 0.45, "control": 0.15, "significance": 0.2, "desire": 0.2},
        existing_beliefs=[], current_tick=200,
    ) if False else BeliefCrystallizationEngine().crystallize(
        evidence_list=_detect(events),
        drives_base={"fear": 0.45, "control": 0.15, "significance": 0.2, "desire": 0.2},
        existing_beliefs=[], current_tick=200,
    )
    assert beliefs == [], "журнал конвейера просочился в убеждения — мембрана сломана"


def _detect(events):
    from app.services.npc.pattern_detector import PatternDetector

    return PatternDetector().detect(events)
