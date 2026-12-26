# -*- coding: utf-8 -*-
"""
path: backend/tests/micro/test_physical_state_projection_step_a.py
Назначение: приёмка Step A (ADR-O-458 «Physical State Projection Integrity»):
    проекция физического состояния (velocity/exertion_level) из SSOT сцены
    (npc_positions) в npc-dict — единая точка синхронизации LifeEngine.
    npc-dict — проекция, не второй SSOT; живого источника exertion нет
    (ETKE-писатель мёртв до отдельного вердикта) — проекция переносит
    фактическое значение носителя, ничего не генерируя.
Зависимости: app.services.npc.life_engine, app.services.tick_utils,
             app.services.body.body_engine
Основные сущности: TestVelocityProjection, TestExertionProjection,
                   TestConsumerIntegrity, TestLifecycle, TestNoSecondWriter
Запуск: python -m pytest backend/tests/micro/test_physical_state_projection_step_a.py -v
"""

import json
import re
from pathlib import Path
from typing import Any

import pytest

from app.services.body.body_engine import BodyEngine
from app.services.npc.life_engine import LifeEngine
from app.services.tick_utils import build_npc_snapshots

_CAMPAIGN = "proj-campaign"
_NPC_ID = "tavern_keeper_tornin"
_APP_DIR = Path(__file__).resolve().parents[2] / "app"


def _make_npc() -> dict:
    """Минимальный major-NPC: stable-позиция (bar), расписание working —
    чтобы тик не порождал движение и не менял velocity сам."""
    return {
        "id": _NPC_ID,
        "name": "Торнин",
        "tier": "major",
        "location": "tavern_silver_wolf",
        "routine": {
            "current": "working",
            "mood": "focused",
            "interrupted": False,
            "schedule": {"06:00-22:00": "working", "22:00-06:00": "sleeping"},
        },
        "activity_map": {
            "working": {"location": "tavern_silver_wolf", "position": "bar", "display": "за баром"},
            "sleeping": {"location": "tavern_silver_wolf", "position": "bedroom", "display": "спит"},
        },
        "psyche": {
            "willpower": 65,
            "stress": 30,
            "breakpoint": 80,
            "loyalty_true": 60,
            "loyalty_fake": 60,
            "state": "free",
            "trauma_flags": [],
        },
    }


def _make_scene(npc_entry: dict | None) -> dict:
    """Сцена: 14:00 (working-слот), NPC на своём месте (интентов движения нет)."""
    positions = {}
    if npc_entry is not None:
        positions[_NPC_ID] = {
            "location_id": "tavern_silver_wolf",
            "position": "tavern_silver_wolf:bar",
            "activity": "working",
            "visible": True,
            "local_position": {"x": 4.0, "y": 4.0},
            **npc_entry,
        }
    return {
        "location_id": "tavern_silver_wolf",
        "tick": 0,
        "environment": {"time_of_day": "14:00", "light_level": "bright"},
        "objects": {},
        "npc_positions": positions,
        "active_effects": [],
    }


@pytest.fixture()
def engine(tmp_path: Path) -> LifeEngine:
    npcs_dir = tmp_path / "npcs"
    npcs_dir.mkdir(parents=True)
    (npcs_dir / "major_npcs.json").write_text(
        json.dumps([_make_npc()], ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return LifeEngine(data_dir=str(tmp_path))


def _projected_npc(engine: LifeEngine) -> dict:
    for n in engine.get_npc_states(_CAMPAIGN):
        if n.get("id") == _NPC_ID:
            return n
    pytest.fail(f"{_NPC_ID} не найден в живом кэше LifeEngine")


# ── A. Velocity projection ────────────────────────────────────────────────────


class TestVelocityProjection:
    def test_rest_velocity_defaults_zero(self, engine: LifeEngine) -> None:
        """Покой: носитель SSOT без velocity → проекция (0.0, 0.0) — канон
        читателей scene_state (motion_pipeline:67), не вымышленное значение."""
        engine.tick(_CAMPAIGN, _make_scene(npc_entry={}))
        assert _projected_npc(engine).get("velocity") == (0.0, 0.0)

    def test_moving_velocity_projected(self, engine: LifeEngine) -> None:
        """Движение: фактическая скорость носителя переносится в проекцию."""
        engine.tick(_CAMPAIGN, _make_scene({"velocity": (1.2, 0.3)}))
        assert _projected_npc(engine).get("velocity") == (1.2, 0.3)

    def test_velocity_change_follows_ssot(self, engine: LifeEngine) -> None:
        """Изменение скорости: проекция следует за SSOT (не фиксируется)."""
        engine.tick(_CAMPAIGN, _make_scene({"velocity": (0.8, 0.2)}))
        engine.tick(_CAMPAIGN, _make_scene({"velocity": (0.2, 0.5)}))
        assert _projected_npc(engine).get("velocity") == (0.2, 0.5)

    def test_stop_velocity_projected_zero(self, engine: LifeEngine) -> None:
        """Остановка (ETKE-тормоз пишет (0,0) в SSOT): проекция гаснет."""
        engine.tick(_CAMPAIGN, _make_scene({"velocity": (0.9, 0.4)}))
        engine.tick(_CAMPAIGN, _make_scene({"velocity": (0.0, 0.0)}))
        assert _projected_npc(engine).get("velocity") == (0.0, 0.0)

    def test_no_stale_when_velocity_field_dropped(self, engine: LifeEngine) -> None:
        """Отсутствие stale: носитель пересоздан без velocity (S186-семантика
        материализации в новой локации) → проекция (0,0), не старое значение."""
        engine.tick(_CAMPAIGN, _make_scene({"velocity": (1.5, 0.5)}))
        engine.tick(_CAMPAIGN, _make_scene(npc_entry={}))
        assert _projected_npc(engine).get("velocity") == (0.0, 0.0)

    def test_offscreen_npc_projection_not_touched(self, engine: LifeEngine) -> None:
        """NPC отсутствует в тикаемой сцене (тело в другой локации): проекция
        не перезаписывается отсутствующим источником (нет источника — не пишем)."""
        engine.tick(_CAMPAIGN, _make_scene({"velocity": (1.5, 0.5)}))
        empty_scene = _make_scene(npc_entry={})
        empty_scene["npc_positions"] = {}
        engine.tick(_CAMPAIGN, empty_scene)
        assert _projected_npc(engine).get("velocity") == (1.5, 0.5)


# ── B. Exertion projection ────────────────────────────────────────────────────


class TestExertionProjection:
    def test_exertion_projected_from_ssot(self, engine: LifeEngine) -> None:
        """Проекция exertion == носитель SSOT (копия, не генерация)."""
        engine.tick(_CAMPAIGN, _make_scene({"exertion_level": 0.25}))
        assert _projected_npc(engine).get("exertion_level") == 0.25

    def test_exertion_absent_source_zero_no_fabrication(self, engine: LifeEngine) -> None:
        """Источник отсутствует: проекция = дефолт носителя 0.0; никакое
        вымышленное значение не генерируется."""
        engine.tick(_CAMPAIGN, _make_scene(npc_entry={}))
        npc = _projected_npc(engine)
        assert npc.get("exertion_level") == 0.0
        # повторный тик — проекция стабильна (не накапливается выдуманное)
        engine.tick(_CAMPAIGN, _make_scene(npc_entry={}))
        assert _projected_npc(engine).get("exertion_level") == 0.0

    def test_exertion_live_source_is_absent_static_gate(self) -> None:
        """Подтверждение факта «живого источника exertion нет»: единственный
        прод-эмиттер exertion_level — мёртвый ETKE-канал (motion.py) через
        SSM-ветку; запись в npc-dict — только LifeEngine-проекция."""
        _emit_hits: list[str] = []
        _dict_write_hits: list[str] = []
        for py in _APP_DIR.rglob("*.py"):
            text = py.read_text(encoding="utf-8", errors="ignore")
            if re.search(r'field\s*=\s*"exertion_level"', text):
                _emit_hits.append(py.name)
            if re.search(r'\[.exertion_level.\]\s*=', text):
                _dict_write_hits.append(py.name)
        assert _emit_hits == ["motion.py"], "exertion эмитит только мёртвый ETKE-канал"
        assert _dict_write_hits == ["life_engine.py"], "запись exertion в npc-dict — только проекция"


# ── C. Consumer integrity ─────────────────────────────────────────────────────


class TestConsumerIntegrity:
    def test_snapshot_sees_projected_velocity(self, engine: LifeEngine) -> None:
        """tick_utils: снапшоты собирают фактическую скорость из проекции."""
        engine.tick(_CAMPAIGN, _make_scene({"velocity": (0.8, 0.0)}))
        snapshots = build_npc_snapshots(
            engine.get_npc_states(_CAMPAIGN),
            relationship_store=None,
            campaign_id=_CAMPAIGN,
        )
        snap = next(s for s in snapshots if s.get("npc_id") == _NPC_ID)
        assert snap["velocity"] == (0.8, 0.0)

    def test_body_engine_load_uses_projected_velocity(self, engine: LifeEngine) -> None:
        """BodyEngine: нагрузка WALK из фактической скорости, а не нулевого
        дефолта вследствие потери проекции (end-to-end SSOT→проекция→снапшот).
        Канон порогов (body_engine:84–91): speed=|vx|+|vy|; >0.5 RUN, >0.1 WALK."""
        engine.tick(_CAMPAIGN, _make_scene({"velocity": (0.3, 0.0)}))
        snapshots = build_npc_snapshots(
            engine.get_npc_states(_CAMPAIGN),
            relationship_store=None,
            campaign_id=_CAMPAIGN,
        )
        snap = next(s for s in snapshots if s.get("npc_id") == _NPC_ID)
        assert snap["velocity"] == (0.3, 0.0)
        assert BodyEngine()._get_activity_load(snap) == 0.7  # WALK
        # контроль: остановка — нагрузка НЕ залипает на WALK (velocity (0,0)
        # доходит до BodyEngine: нагрузка по activity-строке, здесь IDLE 0.0)
        engine.tick(_CAMPAIGN, _make_scene(npc_entry={}))
        snapshots_rest = build_npc_snapshots(
            engine.get_npc_states(_CAMPAIGN),
            relationship_store=None,
            campaign_id=_CAMPAIGN,
        )
        snap_rest = next(s for s in snapshots_rest if s.get("npc_id") == _NPC_ID)
        assert snap_rest["velocity"] == (0.0, 0.0)
        assert BodyEngine()._get_activity_load(snap_rest) == 0.0  # IDLE (activity пуст)


# ── D. Lifecycle ──────────────────────────────────────────────────────────────


class TestLifecycle:
    def test_reload_fresh_engine_projects_velocity(self, tmp_path: Path) -> None:
        """Сохранение/загрузка: velocity персистентна в npc_positions (Фаза 10);
        свежий LifeEngine на той же сцене восстанавливает проекцию."""
        npcs_dir = tmp_path / "npcs"
        npcs_dir.mkdir(parents=True)
        (npcs_dir / "major_npcs.json").write_text(
            json.dumps([_make_npc()], ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        scene = _make_scene({"velocity": (0.6, 0.1)})
        LifeEngine(data_dir=str(tmp_path)).tick(_CAMPAIGN, scene)
        fresh = LifeEngine(data_dir=str(tmp_path))
        fresh.tick(_CAMPAIGN, scene)
        for n in fresh.get_npc_states(_CAMPAIGN):
            if n.get("id") == _NPC_ID:
                assert n.get("velocity") == (0.6, 0.1)
                return
        pytest.fail(f"{_NPC_ID} не найден после перезагрузки")

    def test_determinism_same_inputs_same_projection(self, tmp_path: Path) -> None:
        """Детерминизм: одинаковые входы → одинаковые проекции (синхронизация —
        чистое копирование, без RNG)."""
        proj_a: Any = None
        proj_b: Any = None
        for holder in ("a", "b"):
            npcs_dir = tmp_path / holder / "npcs"
            npcs_dir.mkdir(parents=True)
            (npcs_dir / "major_npcs.json").write_text(
                json.dumps([_make_npc()], ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            eng = LifeEngine(data_dir=str(tmp_path / holder))
            eng.tick(_CAMPAIGN, _make_scene({"velocity": (0.7, 0.2), "exertion_level": 0.4}))
            eng.tick(_CAMPAIGN, _make_scene({"velocity": (0.1, 0.3), "exertion_level": 0.2}))
            npc = _projected_npc(eng)
            if holder == "a":
                proj_a = (npc.get("velocity"), npc.get("exertion_level"))
            else:
                proj_b = (npc.get("velocity"), npc.get("exertion_level"))
        assert proj_a == proj_b == ((0.1, 0.3), 0.2)


# ── D/E. Отсутствие второго писателя ─────────────────────────────────────────


class TestNoSecondWriter:
    def test_velocity_npcdict_single_projection_writer(self) -> None:
        """Статический гейт: запись velocity в npc-dict — ровно одна точка
        (LifeEngine-проекция из SSOT); нового писателя не появилось."""
        hits: list[str] = []
        for py in _APP_DIR.rglob("*.py"):
            text = py.read_text(encoding="utf-8", errors="ignore")
            if re.search(r'\[.velocity.\]\s*=', text):
                hits.append(py.name)
        assert hits == ["life_engine.py"], f"Лишние писатели velocity в npc-dict: {hits}"
