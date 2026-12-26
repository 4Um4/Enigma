# path: backend/tests/micro/test_demographics.py
# Назначение: ADR-O-461, PE Этап 2 — демография NPC: (1) возраст — вычислимое
#   свойство из единого времени (растёт без игрока; §14); (2) рождение —
#   один канонический источник (дата ИЛИ возраст+детерминированное правило
#   восстановления фазы года; оба сразу — запрещено); (3) жизненный этап —
#   вычисляемый из возраста и профиля вида, не хранимый; (4) новые виды —
#   данными, без кода.
# Зависимости: demographics, age_math (единственная конверсия года).
# Основные сущности: test_*.

import sys
from pathlib import Path

_BACKEND = Path(__file__).resolve().parents[2]
for _p in (str(_BACKEND), str(_BACKEND / "tests")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import pytest

from app.services.chronicle.age_math import SECONDS_PER_DAY, SECONDS_PER_YEAR
from app.services.chronicle.demographics import (
    load_species_profiles,
    life_stage,
    resolve_age_from_canon,
    resolve_birth_epoch,
    resolve_current_age,
)

_YEAR = SECONDS_PER_YEAR


def test_age_grows_with_game_time_without_player() -> None:
    """Возраст — чистая функция времени: растёт сам, никто не инкрементирует."""
    birth = resolve_birth_epoch("maid_lusya", age_at_game_start=14)
    a0 = resolve_current_age(birth, 0)
    a_year = resolve_current_age(birth, _YEAR)
    assert a0 == 14 - 1 or a0 == 14  # фаза года рождения смещает точный момент
    assert a_year == a0 + 1  # спустя год игры — старше ровно на год


def test_age_restored_deterministically_from_canon() -> None:
    """Один и тот же NPC всегда восстанавливается в одну дату рождения;
    разные NPC — в разные фазы года (не слипаются в одну дату)."""
    b1 = resolve_birth_epoch("maid_lusya", age_at_game_start=14)
    b2 = resolve_birth_epoch("maid_lusya", age_at_game_start=14)
    assert b1 == b2
    phases = {
        resolve_birth_epoch(npc, age_at_game_start=30) % _YEAR
        for npc in ("a", "b", "c", "d", "e")
    }
    assert len(phases) > 1, "фаза года рождения не должна слипаться у всех"


def test_birth_and_age_both_set_is_forbidden() -> None:
    """Два независимых источника рождения запрещены (будущий конфликт)."""
    with pytest.raises(ValueError):
        resolve_birth_epoch("x", age_at_game_start=30, birth_total_seconds=-30 * _YEAR)


def test_explicit_birth_is_canonical() -> None:
    """Явная дата рождения — канон без восстановления."""
    birth = -40 * _YEAR - 100 * SECONDS_PER_DAY
    assert resolve_birth_epoch("x", birth_total_seconds=birth) == birth
    assert resolve_current_age(birth, 0) == 40


def test_negative_age_rejected() -> None:
    with pytest.raises(ValueError):
        resolve_birth_epoch("x", age_at_game_start=-1)
    with pytest.raises(ValueError):
        life_stage(-1, load_species_profiles()["human"])


def test_life_stage_boundaries_and_open_last() -> None:
    profiles = load_species_profiles()
    human = profiles["human"]
    assert life_stage(0, human) == "child"
    assert life_stage(11, human) == "child"
    assert life_stage(12, human) == "youth"
    assert life_stage(44, human) == "adult"
    assert life_stage(45, human) == "elder"
    assert life_stage(300, human) == "aged"  # последний этап открытый
    assert life_stage(146, profiles["gnome"]) == "adult"  # Орм ещё в зрелости


def test_new_species_is_data_only() -> None:
    """Новый вид — запись данных (свой профиль цикла), без правки математики."""
    profiles = dict(load_species_profiles())
    profiles["elf"] = {
        "life_expectancy_years": 700,
        "stages": [
            {"name": "youth", "label": "юность", "until_years": 100},
            {"name": "adult", "label": "зрелость", "until_years": None},
        ],
    }
    assert life_stage(150, profiles["elf"]) == "adult"


def test_age_from_canon_end_to_end() -> None:
    """Сквозной: канон-поля (как в individuals/*.json) → возраст + этап."""
    canon = {"age_at_game_start": 14, "species": "human", "age_approximate": False}
    now = 10 * _YEAR  # десять игровых лет спустя
    out = resolve_age_from_canon("maid_lusya", canon, now)
    assert out["age_years"] == 24  # 14 + 10 — возраст растёт из рождения
    assert out["life_stage"] == "adult"
    assert out["age_approximate"] is False
    # приблизительность проходит насквозь (для UI)
    approx = resolve_age_from_canon("x", {"age_at_game_start": 50, "species": "human", "age_approximate": True}, 0)
    assert approx["age_approximate"] is True


def test_unknown_species_is_loud() -> None:
    with pytest.raises(ValueError):
        resolve_age_from_canon("x", {"age_at_game_start": 30, "species": "elf"}, 0)
