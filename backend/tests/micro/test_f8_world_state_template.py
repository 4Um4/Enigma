"""path: /project/backend/tests/micro/test_f8_world_state_template.py

Назначение: Ф-8 (вердикт Мастера 2027-01-01: «отдельно для игры, отдельно
    для тестов») — runtime-состояние мира отделено от шаблона.
    WorldStateStore.load при отсутствии рабочего файла инициализирует его
    ОДИН РАЗ из world_state.template.json (births/позиции, время → 0);
    runtime-записи потом не перетираются шаблоном.
    Инварианты: (1) нет файлов → дефолт (прежнее поведение, tmp-каталоги);
    (2) есть шаблон → рабочий файл создан, время 0, births сохранены;
    (3) повторная загрузка после runtime-записи НЕ сбрасывает состояние
    (шаблон не каннибализирует прогон);
    (4) save/load round-trip не ломается.
Зависимости: app.services.world.world_state.
Основные сущности: тесты WorldStateStore-шаблона.
"""

from __future__ import annotations

import json

from app.services.world.world_state import WorldStateStore


def _template(dir_path, campaign: str = "camp_f8") -> None:
    # Шаблон лежит рядом с рабочим файлом: worlds/<campaign>/world_state.template.json
    tpl_dir = dir_path / "worlds" / campaign
    tpl_dir.mkdir(parents=True, exist_ok=True)
    (tpl_dir / "world_state.template.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "coord_frame_version": 1,
                "world_time": {"sim_tick": 555, "game_time_seconds": 5550.0},
                "agent_states": {"npc1": {"local_x": 1.0, "local_y": 2.0, "last_tick": 10}},
                "npc_births": {"npc1": -100},
                "transitions": {},
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )


def test_no_files_defaults(tmp_path) -> None:
    """Ни шаблона, ни рабочего файла — дефолт (tmp-каталоги тестов)."""
    ws = WorldStateStore(worlds_dir=tmp_path / "worlds")
    st = ws.load("empty_camp")
    assert st["world_time"]["sim_tick"] == 0
    assert st["agent_states"] == {}


def test_template_seeds_runtime_file_with_zero_time(tmp_path) -> None:
    """Шаблон существует → рабочий файл создан из него, время сброшено в 0,
    births/агенты сохранены."""
    _template(tmp_path)
    ws = WorldStateStore(worlds_dir=tmp_path / "worlds")
    st = ws.load("camp_f8")
    assert st["world_time"]["sim_tick"] == 0, "шаблонное время обязано сброситься"
    assert st["npc_births"] == {"npc1": -100}, "births потеряны при инициализации"
    assert "npc1" in st["agent_states"]
    # рабочий файл физически создан (runtime живёт дальше)
    assert (tmp_path / "worlds" / "camp_f8" / "world_state.json").exists()


def test_runtime_state_survives_reload(tmp_path) -> None:
    """Runtime-запись после инициализации НЕ перетирается шаблоном."""
    _template(tmp_path)
    ws = WorldStateStore(worlds_dir=tmp_path / "worlds")
    ws.load("camp_f8")
    ws.set_world_time("camp_f8", sim_tick=999, game_time_seconds=9990.0)
    st2 = ws.load("camp_f8")
    assert st2["world_time"]["sim_tick"] == 999, "шаблон каннибализировал runtime"


def test_roundtrip_agent_state(tmp_path) -> None:
    """set_agent_state → load — значение доезжает (round-trip)."""
    _template(tmp_path)
    ws = WorldStateStore(worlds_dir=tmp_path / "worlds")
    ws.load("camp_f8")
    ws.set_agent_state("camp_f8", "npc2", {"local_x": 5.0, "local_y": 6.0})
    st = ws.load("camp_f8")
    assert st["agent_states"]["npc2"]["local_x"] == 5.0
