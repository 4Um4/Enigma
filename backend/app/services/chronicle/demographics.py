# path: backend/app/services/chronicle/demographics.py
# Назначение: ADR-O-461, PE Этап 2 — демография NPC: каноническая привязка
#   рождения, текущий возраст, жизненный этап. НЕ хранилище: возраст —
#   вычислимое свойство из единого времени (§14: game_time_seconds —
#   единственное время; возраст растёт и без игрока, потому что чистая
#   функция времени). Вся возрастная математика — age_math (ADR-O-420,
#   «один модуль — одна семантика года»); здесь только связка с каноном
#   NPC и профилями видов.
#   Политика источника рождения (вердикт Мастера): (1) явный birth_total_seconds —
#   каноническая привязка, если автору известна точная дата; (2) иначе
#   age_at_game_start + ДЕТЕРМИНИРОВАННОЕ правило восстановления даты рождения
#   (фаза года из хеша npc_id — не «все родились в один день»); (3) задавать
#   оба сразу запрещено (два независимых значения = будущий конфликт).
#   Для NPC, созданного во время игры, reference_total_seconds = текущий
#   момент кампании — правило то же.
# Зависимости: json, pathlib, typing; age_math (единственная конверсия),
#   app.core.config.BASE_DIR (путь к данным видов).
# Основные сущности: load_species_profiles, life_stage, resolve_birth_epoch,
#   resolve_current_age, resolve_age_from_canon.

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, Dict, Optional

from app.core.config import BASE_DIR
from app.core.constants import SECONDS_PER_DAY, SECONDS_PER_YEAR
from app.services.chronicle.age_math import (
    age_at,
)

_SPECIES_PATH = BASE_DIR / "config" / "npc" / "species.json"

# Окно разброса фазы года рождения при восстановлении из возраста (в днях):
# рождение распределяется по году детерминированно от npc_id, а не слипается
# в одну дату (вердикт Мастера: одинаковая фаза года у всех нежелательна).
_BIRTH_PHASE_WINDOW_DAYS = 365

_profiles_cache: Optional[Dict[str, Any]] = None


def load_species_profiles(path: Optional[Path] = None) -> Dict[str, Any]:
    """Профили жизненного цикла видов (данные config/npc/species.json).

    Контракт: словарь профиль → {"life_expectancy_years": int,
    "stages": [{"name", "label", "until_years": int|None}, ...]}; последний
    этап открытый. Новый вид — запись данных, без кода.
    """
    global _profiles_cache
    if path is None and _profiles_cache is not None:
        return _profiles_cache
    p = Path(path) if path is not None else _SPECIES_PATH
    with open(p, "r", encoding="utf-8") as f:
        data = json.load(f)
    profiles = {k: v for k, v in data.items() if not k.startswith("_")}
    if not profiles:
        raise ValueError(f"demographics: в данных видов нет ни одного профиля: {p}")
    for name, profile in profiles.items():
        if "stages" not in profile or not profile["stages"]:
            raise ValueError(f"demographics: у вида {name!r} нет stages")
    if path is None:
        _profiles_cache = data
    return profiles


def clear_cache() -> None:
    """Сброс кэша видов (тесты подменяют файл)."""
    global _profiles_cache
    _profiles_cache = None


def life_stage(age_years: int, profile: Dict[str, Any]) -> str:
    """Жизненный этап по возрасту и профилю вида (вычисляемый, не хранимый —
    противоречить возрасту не может по построению). Возраст до рождения —
    ошибка данных; до первого порога — первый этап.
    Контракт: чистая функция; индивидуальные отклонения от кривой вида —
    будущий слой (контракт не запрещает: добавка — новый аргумент, не ломка).
    """
    if age_years < 0:
        raise ValueError(f"life_stage: возраст до рождения: {age_years}")
    stages = profile["stages"]
    for stage in stages:
        until = stage.get("until_years")
        if until is None or age_years < int(until):
            return str(stage["name"])
    # Последний этап должен быть открытым (until null) — защита от данных.
    return str(stages[-1]["name"])


def resolve_birth_epoch(
    npc_id: str,
    *,
    age_at_game_start: Optional[int] = None,
    birth_total_seconds: Optional[int] = None,
    reference_total_seconds: int = 0,
) -> int:
    """Единственный канонический момент рождения на оси игровых секунд.

    Контракт (ADR-O-461, вердикт Мастера): либо явная дата рождения, либо
    возраст на опорный момент + детерминированное восстановление даты;
    оба сразу — ValueError (два независимых значения противоречат друг
    другу). Возраст восстанавливается всегда из этого момента и текущего
    времени, сам нигде не хранится.
    """
    if birth_total_seconds is not None and age_at_game_start is not None:
        raise ValueError(
            f"resolve_birth_epoch({npc_id!r}): заданы И дата рождения, И возраст — "
            "разрешён только один канонический источник (ADR-O-461)"
        )
    if birth_total_seconds is not None:
        return int(birth_total_seconds)
    if age_at_game_start is None:
        raise ValueError(f"resolve_birth_epoch({npc_id!r}): нет ни birth, ни age_at_game_start")
    age = int(age_at_game_start)
    if age < 0:
        raise ValueError(f"resolve_birth_epoch({npc_id!r}): возраст отрицательный: {age}")
    # Детерминированная фаза года рождения из имени NPC (без рантайм-случайности;
    # один и тот же NPC всегда восстанавливается в одну и ту же дату).
    digest = hashlib.md5(str(npc_id).encode("utf-8")).hexdigest()
    phase_days = int(digest, 16) % _BIRTH_PHASE_WINDOW_DAYS
    return (
        int(reference_total_seconds)
        - age * SECONDS_PER_YEAR
        - phase_days * SECONDS_PER_DAY
    )


def resolve_current_age(birth_epoch: int, current_total_seconds: int) -> int:
    """Текущий возраст (полных лет) NPC — единственная точка для потребителя.

    Контракт: потребители НЕ выводят возраст своими формулами (риск трёх
    разных возрастов в трёх подсистемах) — только через здесь; чистая
    функция времени (растёт без игрока).
    """
    return age_at(int(current_total_seconds), int(birth_epoch))


def resolve_age_from_campaign(
    world_store: Any,
    campaign_id: str,
    npc_id: str,
    canon: Dict[str, Any],
    current_total_seconds: int,
) -> Dict[str, Any]:
    """Единый доступ потребителя: возраст/этап NPC в кампании.

    Политика версионирования (требование Мастера, ADR-O-461): рождение
    лениво фиксируется в данных кампании при первом обращении; правка
    возраста в конфиге ПОСЛЕ фиксации не переписывает биографию
    существующей кампании. Для NPC, созданного во время игры,
    reference_total_seconds = текущий момент кампании.
    world_store — WorldStateStore (единственный писатель состояния мира).
    """
    existing = world_store.get_npc_births(campaign_id).get(npc_id)
    if existing is not None:
        birth_epoch = int(existing)
    else:
        birth_epoch = resolve_birth_epoch(
            npc_id,
            age_at_game_start=canon.get("age_at_game_start"),
            birth_total_seconds=canon.get("birth_total_seconds"),
            reference_total_seconds=current_total_seconds,
        )
        world_store.set_npc_birth(campaign_id, npc_id, birth_epoch)
    age = resolve_current_age(birth_epoch, current_total_seconds)
    species = str(canon.get("species", "") or "")
    profiles = load_species_profiles()
    if species not in profiles:
        raise ValueError(f"resolve_age_from_campaign({npc_id!r}): неизвестный вид {species!r}")
    return {
        "age_years": age,
        "life_stage": life_stage(age, profiles[species]),
        "age_approximate": bool(canon.get("age_approximate", False)),
    }


def resolve_age_from_canon(
    npc_id: str,
    canon: Dict[str, Any],
    current_total_seconds: int,
    *,
    reference_total_seconds: int = 0,
) -> Dict[str, Any]:
    """Возраст и этап из полей канона NPC (удобство для сборщиков контекстов).

    canon — поля уровня L0 (individuals/*.json): birth_total_seconds ИЛИ
    age_at_game_start (+ species). Возвращает {'age_years', 'life_stage',
    'age_approximate'}; возраст и этап — вычисленные, не сохранённые.
    """
    birth_epoch = resolve_birth_epoch(
        npc_id,
        age_at_game_start=canon.get("age_at_game_start"),
        birth_total_seconds=canon.get("birth_total_seconds"),
        reference_total_seconds=reference_total_seconds,
    )
    age = resolve_current_age(birth_epoch, current_total_seconds)
    species = str(canon.get("species", "") or "")
    profiles = load_species_profiles()
    if species not in profiles:
        raise ValueError(f"resolve_age_from_canon({npc_id!r}): неизвестный вид {species!r}")
    return {
        "age_years": age,
        "life_stage": life_stage(age, profiles[species]),
        "age_approximate": bool(canon.get("age_approximate", False)),
    }
