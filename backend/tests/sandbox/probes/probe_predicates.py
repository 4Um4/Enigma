# path: backend/tests/sandbox/probes/probe_predicates.py
# Назначение: реестр предикатов состояния PROBE-01 (ТЗ PROBE-01 §6).
#   Предикат читает ТОЛЬКО симуляционное состояние (scene_state), не DM-текст
#   (ЗАКОНЫ §17, эпистемическая граница). Возвращает список npc_id, для
#   которых условие истинно на данном кадре.
# Зависимости: нет (чистые функции над dict — import без backend).
# Основные сущности: REGISTRY, evaluate(), parse_spec(), activity_histogram().
#
# Правило (ТЗ §6.3): каждая новая механика регистрирует свои предикаты здесь —
#   часть DoD механики: без предиката механику нельзя показать Мастеру пробой.

from __future__ import annotations

from collections import Counter
from typing import Any, Callable

# Таксономия «сидит» — разведка Р1 (ТЗ §6.4): точный токен activity в снапшоте
# уточняется первым прогоном (см. activity_histogram в манифесте пробы).
# Набор широкий намеренно: лучше ложное срабатывание, которое видно на кадре,
# чем тихий пропуск; гистограмма покажет настоящий словарь активностей.
# ВАЖНО (ревью Мастера 2026-12-28 #2, симметрия): русский лексикон активностей
# — задача ИГРЫ (унификация словаря 4.5.4 BUILD_MAP), не теста; тест показывает
# то, что есть в игре, свои интерпретации не порождает.
_SITTING_TOKENS: set[str] = {
    "sit", "sits", "sitting", "seated", "sit_down", "sitdown",
    "сидит", "сидя", "сидеть", "сел", "села", "присел", "присела",
}


def _norm(value: Any) -> str:
    return str(value or "").strip().lower().replace(" ", "_")


def _npc_entries(scene_state: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """npc_positions без игрока; защита от мусорных записей."""
    out: dict[str, dict[str, Any]] = {}
    positions = scene_state.get("npc_positions")
    if not isinstance(positions, dict):
        return out
    for npc_id, entry in positions.items():
        if npc_id == "player" or not isinstance(entry, dict):
            continue
        out[str(npc_id)] = entry
    return out


def _activity(entry: dict[str, Any]) -> str:
    return _norm(entry.get("activity", "idle"))


# --- Предикаты -------------------------------------------------------------
# Контракт каждого: (scene_state, params) -> list[str] npc_id, где истинно.

def _npc_sitting(scene_state: dict[str, Any], params: dict[str, str]) -> list[str]:
    """«НПС именно сидит»: токен активности входит в сидячее множество."""
    return [
        npc_id
        for npc_id, entry in _npc_entries(scene_state).items()
        if _activity(entry) in _SITTING_TOKENS
    ]


def _activity_is(scene_state: dict[str, Any], params: dict[str, str]) -> list[str]:
    """«Активность равна X»: activity_is#value=sitting (точное совпадение)."""
    wanted = _norm(params.get("value", ""))
    if not wanted:
        return []
    return [
        npc_id
        for npc_id, entry in _npc_entries(scene_state).items()
        if _activity(entry) == wanted
    ]


def _npc_present(scene_state: dict[str, Any], params: dict[str, str]) -> list[str]:
    """«НПС есть в сцене»: NPC с позицией в кадре (для «покажи кто в кадре»)."""
    wanted = _norm(params.get("npc", ""))
    if wanted:
        return [wanted] if wanted in _npc_entries(scene_state) else []
    return list(_npc_entries(scene_state).keys())


def _npc_moving(scene_state: dict[str, Any], params: dict[str, str]) -> list[str]:
    """«НПС в движении»: активный траверс (in_transition) или ходьба."""
    return [
        npc_id
        for npc_id, entry in _npc_entries(scene_state).items()
        if bool(entry.get("in_transition", False))
        or _activity(entry) in {"walking", "walk", "идёт", "идет", "moving", "бег", "running"}
    ]


REGISTRY: dict[str, dict[str, Any]] = {
    "npc_sitting": {
        "func": _npc_sitting,
        "params": [],
        "doc": "НПС сидит (широкий словарь токенов; уточнение — по гистограмме первого прогона)",
    },
    "activity_is": {
        "func": _activity_is,
        "params": ["value"],
        "doc": "Активность строго равна значению: activity_is#value=sitting",
    },
    "npc_present": {
        "func": _npc_present,
        "params": ["npc"],
        "doc": "НПС присутствует в кадре; без параметра — все присутствующие",
    },
    "npc_moving": {
        "func": _npc_moving,
        "params": [],
        "doc": "НПС в движении (траверс/ходьба)",
    },
}


# --- Разбор спецификации ----------------------------------------------------

def parse_spec(spec: str) -> tuple[str, dict[str, str]]:
    """'predicate:activity_is#value=sitting' -> ('activity_is', {'value': 'sitting'}).

    Префикс 'predicate:' допустим и опционален. Пустой spec -> ('', {}).
    """
    body = spec.strip()
    if body.startswith("predicate:"):
        body = body[len("predicate:"):]
    if not body:
        return "", {}
    name, _, raw_params = body.partition("#")
    params: dict[str, str] = {}
    for chunk in raw_params.split("#") if raw_params else []:
        key, _, value = chunk.partition("=")
        if key.strip():
            params[key.strip()] = value.strip()
    return name.strip(), params


def evaluate(spec: str, scene_state: dict[str, Any]) -> list[str]:
    """Список npc_id, для которых предикат истинен. Пустой список — включая
    неизвестный предикат (fail-safe: проба продолжается, в манифесте warning)."""
    name, params = parse_spec(spec)
    if not name:
        return []
    entry = REGISTRY.get(name)
    if entry is None:
        return []
    try:
        return [str(x) for x in entry["func"](scene_state, params)]
    except Exception:  # noqa: BLE001 — предикат не имеет права ронять прогон
        return []


def is_known(spec: str) -> bool:
    name, _ = parse_spec(spec)
    return bool(name) and name in REGISTRY


def activity_histogram(scene_state: dict[str, Any]) -> dict[str, int]:
    """Гистограмма сырых активностей кадра — словарь таксономии для разведки Р1."""
    return Counter(_activity(entry) for entry in _npc_entries(scene_state).values())


def npc_hp(entry: dict[str, Any]) -> str:
    """HP НПС из записи снапшота (PROBE-R): правильный источник — поле
    `body_state_hp`, которое frame_probe кладёт из `body_state["current_hp"]`
    (SSOT, ADR-HP-UNIFICATION) в момент capture. Прочие ключи — legacy-канал
    для синтетических снапшотов; отсутствие поля — честная пустая строка,
    не выдумка (наблюдатель не превращает неизвестное в нормальное)."""
    for key in ("body_state_hp", "hp", "health", "hp_current", "current_hp"):
        value = entry.get(key)
        if isinstance(value, (int, float)):
            return str(value)
    return ""


def day_part(game_time_seconds: float) -> str:
    """Часть суток для групп уникальности (ТЗ §7.3): рассвет/день/вечер/ночь."""
    hour = int(game_time_seconds // 3600) % 24
    if 6 <= hour < 12:
        return "рассвет"
    if 12 <= hour < 18:
        return "день"
    if 18 <= hour < 24:
        return "вечер"
    return "ночь"


def game_time_hhmm(game_time_seconds: float) -> str:
    total = int(game_time_seconds)
    return f"{(total // 3600) % 24:02d}:{(total // 60) % 60:02d}"
