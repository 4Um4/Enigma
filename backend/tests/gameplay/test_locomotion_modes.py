# path: backend/tests/gameplay/test_locomotion_modes.py
# Назначение: Шаг 1.1 (BUILD_MAP Ф1) — режимы локомоции как данные.
#     Гейт: множители/длительности, инвариант «одинаковый snapshot → одинаковый
#     результат», legacy-совместимость traversal_dict, честная формула
#     duration = ceil(distance / (movement_speed × mult)).
# Зависимости: app.domain.traversal_schema
# Основные сущности: LOCOMOTION_MODES, locomotion_speed_mult,
#     traversal_duration_ticks, build_traversal_dict, validate_traversal_dict
# Запуск: cd backend; python -m pytest tests/gameplay/test_locomotion_modes.py -q

import pytest

from app.domain.traversal_schema import (
    TraversalProposal,
    LOCOMOTION_MODES,
    build_traversal_dict,
    locomotion_speed_mult,
    traversal_duration_ticks,
    validate_traversal_dict,
)

_MODES = ["WALK", "FAST_WALK", "RUN", "SPRINT", "SNEAK", "CROUCH"]


def test_table_contains_all_modes_with_required_axes():
    for mode in _MODES:
        entry = LOCOMOTION_MODES[mode]
        assert set(entry) == {"speed_mult", "load", "stealth"}
        assert 0 < entry["speed_mult"] <= 3.0
        assert 0 < entry["load"]
        assert 0.0 <= entry["stealth"] <= 1.0
    assert LOCOMOTION_MODES["WALK"]["speed_mult"] == 1.0
    # SNEAK/CROUCH медленнее шага и заметно скрытнее
    assert LOCOMOTION_MODES["SNEAK"]["speed_mult"] < 1.0 < LOCOMOTION_MODES["RUN"]["speed_mult"]
    assert LOCOMOTION_MODES["SNEAK"]["stealth"] > LOCOMOTION_MODES["RUN"]["stealth"]


def test_speed_mult_fallback_is_honest_walk():
    assert locomotion_speed_mult("WALK") == 1.0
    # легаси-значения кинематических режимов не роняют ядро
    assert locomotion_speed_mult("JUMP") == 1.0
    assert locomotion_speed_mult("NONE") == 1.0
    assert locomotion_speed_mult("неизвестный-режим") == 1.0
    assert locomotion_speed_mult("") == 1.0


def test_duration_formula_is_single_and_ceiling():
    base = 0.5  # узел/тик, дефолт BodyCapabilities
    # 10 юнитов: WALK 20 тиков, RUN 10, SNEAK 40, FAST_WALK 15 (10/0.7 → ceil)
    assert traversal_duration_ticks(10.0, base, "WALK") == 20
    assert traversal_duration_ticks(10.0, base, "RUN") == 10
    assert traversal_duration_ticks(10.0, base, "SNEAK") == 40
    assert traversal_duration_ticks(10.0, base, "FAST_WALK") == 15
    # минимальная длительность — 1 тик (короткие снапы)
    assert traversal_duration_ticks(0.01, base, "SPRINT") == 1
    # нулевая скорость не делит на ноль
    assert traversal_duration_ticks(10.0, 0.0) == 1


def test_npc_with_different_modes_arrive_at_different_time():
    base, distance = 0.5, 10.0
    ticks = {m: traversal_duration_ticks(distance, base, m) for m in _MODES}
    assert len(set(ticks.values())) >= 4  # режимы реально различаются
    assert ticks["SPRINT"] < ticks["WALK"] < ticks["SNEAK"]


def _proposal(locomotion: str = "WALK") -> TraversalProposal:
    return TraversalProposal(
        npc_id=1,
        source_node="tavern:hall",
        target_node="tavern:door",
        path_waypoints=((0.0, 0.0), (3.0, 4.0)),
        distance=5.0,
        speed=1.0,
        duration_ticks=traversal_duration_ticks(5.0, 1.0, locomotion),
        source_intent_id="i1",
        planned_tick=7,
        topology_version=0,
        locomotion=locomotion,
    )


def test_locomotion_roundtrip_through_traversal_dict():
    d = build_traversal_dict(_proposal("RUN"))
    assert d["locomotion"] == "RUN"
    assert d["duration_ticks"] == traversal_duration_ticks(5.0, 1.0, "RUN")
    assert validate_traversal_dict(d) == []


def test_legacy_traversal_dict_still_valid():
    d = build_traversal_dict(_proposal("WALK"))
    assert validate_traversal_dict(d) == []
    # легаси-данные со старыми кинематическими значениями не отбраковываются
    legacy = dict(d)
    legacy["locomotion"] = "JUMP"
    assert validate_traversal_dict(legacy) == []
    legacy2 = dict(d)
    del legacy2["locomotion"]
    # отсутствие ключа — ошибка схемы (обязательный ключ), но не исключение
    assert any("missing" in e for e in validate_traversal_dict(legacy2))


def test_unknown_locomotion_rejected_by_validation():
    d = build_traversal_dict(_proposal("WALK"))
    d["locomotion"] = "TELEPORT"
    assert any("locomotion" in e for e in validate_traversal_dict(d))


def test_determinism_same_input_same_result():
    a = build_traversal_dict(_proposal("SNEAK"))
    b = build_traversal_dict(_proposal("SNEAK"))
    assert a == b


def test_mode_does_not_change_geometry():
    """Режим влияет только на длительность: путь идентичен по байтам."""
    d_walk = build_traversal_dict(_proposal("WALK"))
    d_sneak = build_traversal_dict(_proposal("SNEAK"))
    assert d_walk["path_waypoints"] == d_sneak["path_waypoints"]
    assert d_walk["from_node"] == d_sneak["from_node"]
    assert d_walk["target_node"] == d_sneak["target_node"]
    assert d_walk["duration_ticks"] != d_sneak["duration_ticks"]


@pytest.mark.parametrize("mode", _MODES)
def test_every_mode_gives_positive_duration(mode):
    assert traversal_duration_ticks(5.0, 0.5, mode) >= 1
