# tests/test_persistence_port.py
"""Тесты PersistencePort и SceneStateManager.commit()"""

from unittest.mock import MagicMock

import pytest
from app.domain.identity_events import EffectiveDrives

_MOCK_DRIVES = EffectiveDrives.from_dict({"control": 0.5, "significance": 0.5, "fear": 0.5, "desire": 0.5})

from app.services.scene_state_manager import SceneStateManager
from app.services.state.sqlite_persistence_adapter import SqlitePersistenceAdapter
from app.services.state.persistence_port import PersistencePort


class TestPersistencePortContract:
    """Порт требует реализации обоих методов."""

    def test_cannot_instantiate_abstract(self):
        """PersistencePort нельзя создать напрямую."""
        with pytest.raises(TypeError):
            PersistencePort()

    def test_concrete_implementation_works(self, tmp_path):
        """SqlitePersistenceAdapter реализует порт."""
        adapter = SqlitePersistenceAdapter(tmp_path / "state.db")
        assert hasattr(adapter, "save_scene")
        assert hasattr(adapter, "save_npc_runtime")


class TestSqlitePersistenceAdapter:
    """Тесты SQLite реализации."""

    def test_save_scene_creates_kv_record(self, tmp_path):
        """save_scene пишет и читает из state_kv (SQLite)."""
        adapter = SqlitePersistenceAdapter(tmp_path / "state.db")
        scene = {"location_id": "tavern", "objects": {}}
        adapter.save_scene("test-campaign", scene)
        loaded = adapter.load_scene("test-campaign")
        assert loaded is not None
        assert loaded["location_id"] == "tavern"


class TestSaveVersioningContract:
    """COV-D59 / ADR-O-426 Шаг 2 (вердикт В5): содержимое сейва и
    обратная совместимость v0-ридера — раздельные проверки, не подгонка.
    JSON-писатель удалён (P1.8); версионирование campaign_state.json
    живёт в no-port fallback (scene_state_manager) и save_migrations."""

    def test_save_scene_at_roundtrip(self, tmp_path):
        adapter = SqlitePersistenceAdapter(tmp_path / "state.db")
        adapter.save_scene_at("c", "tavern", {"location_id": "tavern", "x": 1})
        loaded = adapter.load_scene_at("c", "tavern")
        assert loaded is not None
        assert loaded["location_id"] == "tavern"
        assert loaded["x"] == 1

    def test_v0_reader_compat(self):
        from app.services.state.save_migrations import extract_scene_payload

        data = {"scenes": {"tavern": {"location_id": "tavern", "x": 1}}}
        scene = extract_scene_payload(data, "tavern")
        assert scene is not None and scene["x"] == 1
