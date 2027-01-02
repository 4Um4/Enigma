# path: backend/tests/gameplay/test_archetype_body_capabilities.py
# Назначение: Шаг 3.1 (ТЗ Ветвь 1) — тело и скорость по архетипам.
#     Гейт: body_capabilities из архетипа доходит до npc_state
#     (канал восстановления жив); персонажи различаются телом; загрузка
#     старых сохранений без поля — дефолты, не ошибки; валидатор громок
#     на битые данные (неизвестный ключ / нечисловое значение).
# Зависимости: app.services.npc.npc_loader, app.models.npc_state
# Основные сущности: _load_archetype_chain, _validate_body_capabilities,
#     NPCState.from_dict, body_capabilities.movement_speed
# Запуск: cd backend; python -m pytest tests/gameplay/test_archetype_body_capabilities.py -q

import pytest

from app.models.npc_state import NPCStateAdapter
from app.services.npc.npc_loader import (
    _load_archetype_chain,
    _validate_body_capabilities,
)


def test_base_archetype_carries_defaults():
    """База несёт дефолты BodyCapabilities — поведение не меняется."""
    merged = _load_archetype_chain({"id": "t0"})
    caps = merged["body_capabilities"]
    assert caps["movement_speed"] == 0.5
    assert caps["radius"] == 0.35
    assert caps["height"] == 1.8


def test_archetypes_differ_in_body():
    """Персонажи разных архетипов различаются телом (гейт dиф-тестов)."""
    speeds = {}
    for archetype in ("guard", "thief", "blacksmith", "maid"):
        merged = _load_archetype_chain({"id": "t2", "_archetype": archetype})
        speeds[archetype] = merged["body_capabilities"]["movement_speed"]
    assert speeds["thief"] > speeds["blacksmith"]
    assert len(set(speeds.values())) > 1


def test_flows_into_npc_state():
    """Канал восстановления: npc_state.from_dict читает данные архетипа."""
    merged = _load_archetype_chain({"id": "t3", "_archetype": "thief"})
    state = NPCStateAdapter.from_legacy(merged)
    assert state.body_capabilities.movement_speed == 0.65
    assert state.body_capabilities.height == 1.75


def test_runtime_without_caps_falls_back_to_static():
    """Старое сохранение (без body_capabilities в runtime) — данные из static."""
    static = _load_archetype_chain({"id": "t4", "_archetype": "guard"})
    runtime = {"id": "t4", "hp": 100}
    merged = dict(static)
    merged.update(runtime)  # runtime поверх, static-ключи живут
    state = NPCStateAdapter.from_legacy(merged)
    assert state.body_capabilities.movement_speed == 0.55


def test_validator_rejects_unknown_field():
    with pytest.raises(ValueError, match="неизвестное поле"):
        _validate_body_capabilities({"body_capabilities": {"speed": 1.0}})


def test_validator_rejects_non_numeric():
    with pytest.raises(ValueError, match="ожидалось число"):
        _validate_body_capabilities({"body_capabilities": {"movement_speed": "быстрый"}})


def test_validator_warns_out_of_range(caplog):
    _validate_body_capabilities({"body_capabilities": {"movement_speed": 99.0}})
    assert any("вне диапазона" in r.message for r in caplog.records)
