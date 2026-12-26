# path: backend/tests/micro/test_trait_registry.py
# Назначение: ADR-O-461 (T4 + вердикты V-4/V-8) — реестр имён черт и yaml-реестр
#   диспозиций: (1) каждая запись реестра полна (группа/статус/семантика/носитель);
#   (2) уникальность имён; (3) phantom/mismatch/deferred имена имеют вердикт-заметку;
#   (4) пространства разведены: код-реестр НЕ содержит диспозиционных имён
#   (они — данные yaml, V-1), yaml-реестр не содержит attitude-имён;
#   (5) yaml-реестр валиден: полюсы, ε ∈ (0, 1], класс скорости, потребители
#   без Drives (V-5: прямое влияние на драйвы запрещено до доказательства).
# Зависимости: trait_registry, yaml, pathlib.
# Основные сущности: test_*.

import sys
from pathlib import Path

_BACKEND = Path(__file__).resolve().parents[2]
for _p in (str(_BACKEND), str(_BACKEND / "tests")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from pathlib import Path as _P  # noqa: E402

import yaml  # noqa: E402

from app.domain.trait_registry import (  # noqa: E402
    TRAIT_REGISTRY,
    TraitGroup,
    TraitStatus,
    get_trait,
)

_ROOT = _P(__file__).resolve().parents[3]


def test_all_entries_complete():
    for name, info in TRAIT_REGISTRY.items():
        assert info.name == name, name
        assert isinstance(info.group, TraitGroup), name
        assert isinstance(info.status, TraitStatus), name
        assert info.semantics.strip(), name
        assert info.writer or info.readers, f"{name}: ни писателя, ни читателя — зачем имя"


def test_names_unique():
    names = [i.name for i in TRAIT_REGISTRY.values()]
    assert len(names) == len(set(names))


def test_special_statuses_have_notes():
    for name, info in TRAIT_REGISTRY.items():
        if info.status in (TraitStatus.PHANTOM, TraitStatus.MISMATCH, TraitStatus.DEFERRED, TraitStatus.GHOST):
            assert info.note.strip(), f"{name}: статус {info.status.value} требует вердикт-заметки"


def test_resonance_attitude_alive_group():
    # V-2: 11 резонансных имён — attitude-группа, сохраняются (не переводятся на оси)
    for name in ("distrust_player", "paranoid", "vindictive", "trust_bias", "dependent",
                 "obligated", "suspicious", "hypervigilant"):
        info = get_trait(name)
        assert info.group is TraitGroup.ATTITUDE and info.writer == "memory_manager.commit_identity_deltas", name
    # живой поведенческий эффект L1 — только suspicious (аудит условия 8 §3)
    assert "decision_hub.py:1892" in get_trait("suspicious").readers


def test_mismatch_and_deferred_documented():
    assert get_trait("dependency").status is TraitStatus.MISMATCH
    assert "dependent" in get_trait("dependency").note
    assert get_trait("traumatized").status is TraitStatus.DEFERRED
    assert get_trait("resentment").status is TraitStatus.DEFERRED
    # Решение 1: L2-resentment — владелец текущей обиды; L1 — отложено
    assert "Решение 1" in get_trait("resentment").note


def test_code_registry_does_not_contain_dispositions():
    # V-1/V-4: диспозиции — отдельный реестр-данные (−1..+1), не код-реестр черт
    dispositions = {"threat_reactivity", "agency_assertiveness",
                    "social_validation_sensitivity", "approach_persistence"}
    assert not (dispositions & set(TRAIT_REGISTRY))


def test_dispositions_yaml_valid():
    data = yaml.safe_load((_ROOT / "config" / "npc" / "dispositions.yaml").read_text(encoding="utf-8"))
    items = data["dispositions"]
    assert set(items) == {"threat_reactivity", "agency_assertiveness",
                          "social_validation_sensitivity", "approach_persistence"}
    for name, d in items.items():
        assert d["definition"].strip(), name
        assert d["poles"]["negative"].strip() and d["poles"]["positive"].strip(), name
        # V-6: ε — калибруемый per-диспозиция, ∈ (0, 1]
        assert 0.0 < float(d["epsilon"]) <= 1.0, name
        assert d["rate_class"], name
        assert d["affected_by"], name
        # V-5: потребители — только Appraisal/Decision; Drives запрещено до доказательства
        for c in d["consumers"]:
            assert not c.strip().lower().startswith("drive"), f"{name}: {c}"
