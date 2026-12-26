# path: backend/tests/micro/test_campaign_birth_registry.py
# Назначение: ADR-O-461, PE Этап 2.2 — фиксация рождения NPC в кампании.
#   Политика версионирования канона (требование Мастера): правка возраста
#   в конфиге ПОСЛЕ фиксации не переписывает биографию существующей
#   кампании; рождение перезаписи не подлежит; NPC, созданный во время
#   игры, получает рождение от текущего момента кампании; перезапуск
#   сохраняет реестр (WorldStateStore: атомарная запись, единый писатель).
# Зависимости: demographics, world_state.WorldStateStore (tmp-каталог).
# Основные сущности: test_*.

import sys
from pathlib import Path

_BACKEND = Path(__file__).resolve().parents[2]
for _p in (str(_BACKEND), str(_BACKEND / "tests")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import pytest

from app.services.chronicle.age_math import SECONDS_PER_YEAR
from app.services.chronicle.demographics import (
    resolve_age_from_campaign,
)
from app.services.world.world_state import WorldStateStore

_YEAR = SECONDS_PER_YEAR
_CANON = {"age_at_game_start": 14, "species": "human", "age_approximate": False}


def _store(tmp_path):
    return WorldStateStore(worlds_dir=tmp_path / "worlds")


def test_first_fix_comes_from_canon(tmp_path):
    s = _store(tmp_path)
    out = resolve_age_from_campaign(s, "camp1", "maid_lusya", _CANON, 0)
    assert out["age_years"] in (13, 14)  # фаза года рождения от npc_id
    births = s.get_npc_births("camp1")
    assert "maid_lusya" in births, "рождение должно быть зафиксировано в кампании"


def test_canon_edit_after_fix_does_not_rewrite_history(tmp_path):
    """КЛЮЧЕВОЙ тест политики: автор изменил возраст в конфиге —
    существующая кампания не переписывается."""
    s = _store(tmp_path)
    before = resolve_age_from_campaign(s, "camp1", "maid_lusya", _CANON, 0)
    canon_changed = dict(_CANON, age_at_game_start=40)  # автор «помолодил/постарил»
    after = resolve_age_from_campaign(s, "camp1", "maid_lusya", canon_changed, 0)
    assert after["age_years"] == before["age_years"], "биографию переписало задним числом"


def test_birth_rewrite_is_rejected(tmp_path):
    s = _store(tmp_path)
    resolve_age_from_campaign(s, "camp1", "maid_lusya", _CANON, 0)
    fixed = s.get_npc_births("camp1")["maid_lusya"]
    with pytest.raises(ValueError):
        s.set_npc_birth("camp1", "maid_lusya", fixed + 12345)


def test_same_birth_rewrite_is_noop(tmp_path):
    s = _store(tmp_path)
    resolve_age_from_campaign(s, "camp1", "maid_lusya", _CANON, 0)
    fixed = s.get_npc_births("camp1")["maid_lusya"]
    s.set_npc_birth("camp1", "maid_lusya", fixed)  # идемпотентно, без ошибки


def test_midgame_newborn_anchors_to_campaign_now(tmp_path):
    """NPC, созданный во время игры (ребёнок/путешественник): рождение —
    от ТЕКУЩЕГО момента кампании, не от её старта."""
    s = _store(tmp_path)
    now = 500_000
    canon = {"age_at_game_start": 0, "species": "human"}  # новорождённый
    out = resolve_age_from_campaign(s, "camp1", "newborn", canon, now)
    assert out["age_years"] == 0
    birth = s.get_npc_births("camp1")["newborn"]
    assert 0 <= now - birth <= _YEAR


def test_registry_survives_restart(tmp_path):
    """Перезапуск: новый WorldStateStore на той же папке видит фиксации."""
    s1 = _store(tmp_path)
    resolve_age_from_campaign(s1, "camp1", "maid_lusya", _CANON, 0)
    s2 = _store(tmp_path)
    births = s2.get_npc_births("camp1")
    assert "maid_lusya" in births


def test_age_does_not_leak_into_agent_states(tmp_path):
    """Возраст — вычислимое свойство: в состоянии агентов не хранится
    (анти-дубль с единым временем, §14)."""
    s = _store(tmp_path)
    resolve_age_from_campaign(s, "camp1", "maid_lusya", _CANON, 0)
    st = s.load("camp1")
    assert "maid_lusya" not in st.get("agent_states", {})
