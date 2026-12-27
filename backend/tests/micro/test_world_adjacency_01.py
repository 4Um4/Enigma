# path: backend/tests/micro/test_world_adjacency_01.py
# Назначение: WORLD-ADJACENCY-01 — сквозной жизненный цикл adjacency:
#   Editor location.json → compile (builder) → artifact (authored + derived
#   + validation) → SpatialRegistry → runtime-потребители (LOD, cross-lookup).
#   Закрывает Ф1 (мёртвый scene-канал) и Ф2 (единый автор adjacency) ТЗ
#   WORLD-CENTRIC Этап 2 (§5.2, §6.3, И-3, И-8, §12.1).
# Зависимости: pytest, SpatialRegistryBuilder (frontend), SpatialRegistry.
# Основные сущности: test_adjacency_full_lifecycle, TestCompileContract,
#                    TestDeadSceneChannelRemoved, TestRegistryConsumers.
# Ограничения: frontend-модуль импортируется через sys.path (builder живёт в
#   map_editor); временная кампания в tmp_path — территория редактора не трогается.

import json
import sys
from pathlib import Path

import pytest

_FRONTEND = str(Path(__file__).resolve().parents[3] / "frontend")
if _FRONTEND not in sys.path:
    sys.path.insert(0, _FRONTEND)

from map_editor.spatial_registry_builder import (  # noqa: E402
    SpatialRegistryBuilder,
)

from app.services.spatial.spatial_registry import SpatialRegistry  # noqa: E402


def _write_location(campaign: Path, name: str, *, origin: dict, size: dict, adjacency: dict | None) -> None:
    """Минимальный location.json прод-формы (редакторский авторский слой)."""
    loc = {
        "location_id": name,
        "name": name,
        "origin": origin,
        "size": size,
        "global_coords": True,
    }
    if adjacency is not None:
        loc["adjacency"] = adjacency
    path = campaign / "locations" / f"{name}.json"
    path.write_text(json.dumps(loc, ensure_ascii=False, indent=2), encoding="utf-8")


def _make_campaign(tmp_path: Path) -> Path:
    campaign = tmp_path / "adj_test_campaign"
    (campaign / "locations").mkdir(parents=True)
    # A и B касаются по x (восток A = запад B); C — вдали (не касается никого).
    _write_location(campaign, "loc_a", origin={"x": 0.0, "y": 0.0}, size={"w": 10.0, "h": 10.0}, adjacency={"east": "loc_b"})
    _write_location(campaign, "loc_b", origin={"x": 10.0, "y": 0.0}, size={"w": 10.0, "h": 10.0}, adjacency={"west": "loc_a"})
    _write_location(campaign, "loc_c", origin={"x": 100.0, "y": 100.0}, size={"w": 5.0, "h": 5.0}, adjacency=None)
    return campaign


class TestCompileContract:
    """Compile = Contract (§5.2, §12.1): авторская adjacency валидируется."""

    def test_authored_collected_and_saved(self, tmp_path: Path) -> None:
        campaign = _make_campaign(tmp_path)
        artifact = SpatialRegistryBuilder().build_and_save(campaign)

        assert len(artifact.authored_adjacency or []) == 2
        pairs = {(a.location_id, a.direction, a.neighbor) for a in artifact.authored_adjacency or []}
        assert ("loc_a", "east", "loc_b") in pairs
        assert ("loc_b", "west", "loc_a") in pairs

        saved = json.loads((campaign / "compiled" / "spatial_registry.json").read_text(encoding="utf-8"))
        assert len(saved["authored_adjacency"]) == 2
        assert saved["adjacency_validation"]["errors"] == []

    def test_authored_without_contact_is_compile_error(self, tmp_path: Path) -> None:
        campaign = _make_campaign(tmp_path)
        # Авторская связь на дальнюю локацию без касания — противоречие уровней
        _write_location(campaign, "loc_a", origin={"x": 0.0, "y": 0.0}, size={"w": 10.0, "h": 10.0}, adjacency={"east": "loc_c"})
        with pytest.raises(ValueError, match="Compile=Contract"):
            SpatialRegistryBuilder().build(campaign)

    def test_contact_without_authored_is_warning(self, tmp_path: Path) -> None:
        """Касание есть, авторской связи нет ни у одной стороны — предупреждение
        «возможна стена» (§5.2); артефакт компилируется."""
        campaign = _make_campaign(tmp_path)
        _write_location(campaign, "loc_a", origin={"x": 0.0, "y": 0.0}, size={"w": 10.0, "h": 10.0}, adjacency=None)
        _write_location(campaign, "loc_b", origin={"x": 10.0, "y": 0.0}, size={"w": 10.0, "h": 10.0}, adjacency=None)
        artifact = SpatialRegistryBuilder().build(campaign)
        assert artifact.adjacency_validation is not None
        assert artifact.adjacency_validation["errors"] == []
        assert any("loc_a" in w and "loc_b" in w for w in artifact.adjacency_validation["warnings"]), (
            "касание без авторской связи обязано дать предупреждение «возможна стена»"
        )

    def test_authoring_edit_recompile_updates_registry(self, tmp_path: Path) -> None:
        """Этап 4.1/4.5: изменение adjacency через редактор → повторная
        компиляция → registry отражает новую авторскую связь."""
        campaign = _make_campaign(tmp_path)
        builder = SpatialRegistryBuilder()
        builder.build_and_save(campaign)
        # Автор (редактор) управляет связями: убираем авторскую west у B —
        # registry должен это увидеть (обе стороны пары обновляются).
        _write_location(campaign, "loc_b", origin={"x": 10.0, "y": 0.0}, size={"w": 10.0, "h": 10.0}, adjacency=None)
        _write_location(campaign, "loc_a", origin={"x": 0.0, "y": 0.0}, size={"w": 10.0, "h": 10.0}, adjacency=None)
        artifact = builder.build_and_save(campaign)
        assert len(artifact.authored_adjacency or []) == 0, "устаревшая авторская связь пережила перекомпиляцию"


class TestRegistryConsumers:
    """Runtime-потребители читают авторский индекс (Ф2)."""

    def _registry(self, tmp_path: Path) -> SpatialRegistry:
        campaign = _make_campaign(tmp_path)
        SpatialRegistryBuilder().build_and_save(campaign)
        artifact = json.loads((campaign / "compiled" / "spatial_registry.json").read_text(encoding="utf-8"))
        return SpatialRegistry.from_artifact(artifact)

    def test_directed_neighbor_from_authored(self, tmp_path: Path) -> None:
        reg = self._registry(tmp_path)
        assert reg.get_directed_neighbor("loc_a", "east") == "loc_b"
        assert reg.get_directed_neighbor("loc_a", "west") is None, (
            "ненаписанное направление не выдумывается (У4 — единственный автор)"
        )
        assert reg.get_directed_neighbor("loc_a", "north") is None

    def test_authored_beats_derived_for_unknown_pair(self, tmp_path: Path) -> None:
        """§5.2 (живой кейс Open_road): геометрический контакт пары без
        авторской связи НЕ создаёт направленного соседа."""
        campaign = _make_campaign(tmp_path)
        # Третья локация касается B, но автор её не связал
        _write_location(campaign, "loc_d", origin={"x": 20.0, "y": 0.0}, size={"w": 10.0, "h": 10.0}, adjacency=None)
        builder = SpatialRegistryBuilder()
        builder.build_and_save(campaign)  # warning, не ошибка
        artifact = json.loads((campaign / "compiled" / "spatial_registry.json").read_text(encoding="utf-8"))
        reg = SpatialRegistry.from_artifact(artifact)

        derived_pairs = {(e.location_a, e.location_b) for e in reg.get_neighbors("loc_b")}
        assert ("loc_b", "loc_d") in derived_pairs or ("loc_d", "loc_b") in derived_pairs, (
            "геометрический контакт должен попасть в derived"
        )
        assert reg.get_directed_neighbor("loc_b", "east") is None, (
            "derived-контакт не должен подменять авторскую adjacency (И-8)"
        )

    def test_lod_connected_from_authored(self, tmp_path: Path) -> None:
        """Этап 4.7: LOD-потребитель получает соседей из авторского индекса."""
        reg = self._registry(tmp_path)
        connected = [
            a.neighbor
            for a in reg.get_authored_adjacency("loc_a")
            if a.neighbor in {c.location_id for c in reg.chunks}
        ]
        assert connected == ["loc_b"]

    def test_legacy_artifact_without_authored_degrades(self) -> None:
        """Артефакт до Ф2 (без authored_adjacency) читается, потребители
        деградируют на пусто, не падают (обратная совместимость)."""
        legacy = {
            "version": 1,
            "campaign_id": "legacy",
            "compiled_at": "2020-01-01T00:00:00",
            "chunks": [
                {
                    "location_id": "x1",
                    "filename": "x1.json",
                    "origin_x": 0.0,
                    "origin_y": 0.0,
                    "width": 10.0,
                    "height": 10.0,
                    "is_outdoor": True,
                    "label": "X1",
                    "content_hash": "h",
                    "global_coords": True,
                }
            ],
            "adjacency": [],
            "world_bounds": {"min_x": 0.0, "min_y": 0.0, "max_x": 10.0, "max_y": 10.0},
        }
        reg = SpatialRegistry.from_artifact(legacy)
        assert reg.get_authored_adjacency("x1") == []
        assert reg.get_directed_neighbor("x1", "east") is None


class TestDeadSceneChannelRemoved:
    """Ф1: scene_state["adjacency"] больше не читается рантаймом (И-3)."""

    def test_no_scene_adjacency_reads_in_app(self) -> None:
        app_root = Path(__file__).resolve().parents[2] / "app"
        offenders: list[str] = []
        for py in app_root.rglob("*.py"):
            text = py.read_text(encoding="utf-8", errors="replace")
            if 'scene_state.get("adjacency"' in text or "scene_state['adjacency']" in text:
                offenders.append(str(py.relative_to(app_root.parent)))
        assert offenders == [], f"мёртвый scene-канал adjacency читается в: {offenders}"

    def test_movement_engine_uses_authored_lookup(self) -> None:
        text = (Path(__file__).resolve().parents[2] / "app" / "services" / "spatial" / "movement_engine.py").read_text(
            encoding="utf-8"
        )
        assert "_authored_neighbor_locations" in text, "cross-loc lookup не переключён на авторскую adjacency"


class TestFullLifecycle:
    """Сквозной жизненный цикл топологии (Этап 4: п.1–7)."""

    def test_adjacency_full_lifecycle(self, tmp_path: Path) -> None:
        # 1) Редактор пишет авторскую adjacency (location.json)
        campaign = _make_campaign(tmp_path)
        builder = SpatialRegistryBuilder()

        # 2) Компиляция: authored canonical + derived + валидация
        artifact = builder.build_and_save(campaign)
        assert artifact.adjacency_validation is not None
        assert artifact.adjacency_validation["errors"] == []
        assert not artifact.adjacency_validation["warnings"], "A и B связаны и касаются — предупреждений нет"

        # 3) Derived registry построен из артефакта
        artifact_data = json.loads((campaign / "compiled" / "spatial_registry.json").read_text(encoding="utf-8"))
        reg = SpatialRegistry.from_artifact(artifact_data)
        assert reg.get_directed_neighbor("loc_a", "east") == "loc_b"
        assert reg.get_directed_neighbor("loc_b", "west") == "loc_a"
        assert reg.get_directed_neighbor("loc_c", "east") is None

        # 4) Сохранение и повторная загрузка не меняют identity связей
        reg2 = SpatialRegistry.from_artifact(
            json.loads((campaign / "compiled" / "spatial_registry.json").read_text(encoding="utf-8"))
        )
        assert reg2.get_directed_neighbor("loc_a", "east") == reg.get_directed_neighbor("loc_a", "east")
        assert len(reg2.get_authored_adjacency("loc_a")) == len(reg.get_authored_adjacency("loc_a"))

        # 5) Автор меняет связь → повторная компиляция → registry обновлён.
        # loc_c переносится вплотную к A (запад): авторская связь west→loc_c
        # получает геометрическое основание — Compile=Contract соблюдён.
        _write_location(campaign, "loc_c", origin={"x": -10.0, "y": 0.0}, size={"w": 10.0, "h": 10.0}, adjacency={"east": "loc_a"})
        _write_location(campaign, "loc_a", origin={"x": 0.0, "y": 0.0}, size={"w": 10.0, "h": 10.0}, adjacency={"west": "loc_c"})
        artifact_after = builder.build_and_save(campaign)
        pairs_after = {(a.location_id, a.neighbor) for a in artifact_after.authored_adjacency or []}
        assert ("loc_a", "loc_c") in pairs_after and ("loc_a", "loc_b") not in pairs_after

        # 6) Сцена/мир/registry не расходятся: у registry ровно то, что написал автор
        final_data = json.loads((campaign / "compiled" / "spatial_registry.json").read_text(encoding="utf-8"))
        authored_in_file = {(a["location_id"], a["neighbor"]) for a in final_data["authored_adjacency"]}
        on_disk = json.loads((campaign / "locations" / "loc_a.json").read_text(encoding="utf-8"))["adjacency"]
        for direction, neighbor in on_disk.items():
            assert ("loc_a", neighbor) in authored_in_file

        # 7) Второго писца нет: единственный писатель артефакта — builder
        # (save вызывается только из build_and_save; runtime — read-only),
        # инвариант закреплён греп-тестом TestDeadSceneChannelRemoved.
        assert artifact_after.adjacency_validation["errors"] == []
