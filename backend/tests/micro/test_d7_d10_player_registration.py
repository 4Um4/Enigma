"""2.21 (D7+D10): регистрация игрока.

D7: journal-only player_avatar.json (только dialog_journal/name_knowledge,
пишется _persist_journal до первого save_state) не должен отбраковываться
гардом имени в load_avatar — отсутствие ключа "state" не mismatch.
D10: _update_player_position при player_position=None резолвит позицию
детерминированным fallback (metadata player_world_x/y → editor player_spawn).
"""

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from app.models.npc_state import BODY_STATE_HEALTHY, NPCState
from app.services.player_avatar_service import PlayerAvatarService


def test_d7_journal_only_file_is_not_mismatch(tmp_path):
    """Journal-only файл (без ключа state) не отбраковывается гардом имени."""
    svc = PlayerAvatarService(root=str(tmp_path))
    svc.append_journal("camp", "DM", "Таверна полна дыма.", channel="narrative")
    # _persist_journal уже создал файл без "state"
    raw = json.loads((tmp_path / "camp" / "player_avatar.json").read_text(encoding="utf-8"))
    assert "state" not in raw

    assert svc.load_avatar("camp", "Tester") is not None
    state = svc.load_state("camp", "Tester")
    assert state is not None
    assert state.npc_id == "Tester"


def test_d7_real_name_mismatch_still_rejected(tmp_path):
    """Настоящий mismatch (чужое имя в state) по-прежнему отбраковывается."""
    svc = PlayerAvatarService(root=str(tmp_path))
    foreign = NPCState(npc_id="Other", body_state=dict(BODY_STATE_HEALTHY))
    svc.save_state("camp", foreign)
    assert svc.load_avatar("camp", "Tester") is None


def test_d10_fallback_from_editor_spawn(tmp_path):
    """player_position=None + editor player_spawn → узел получает local_position."""
    from app.services.game_loop.scene_init import _update_player_position

    editor_root = tmp_path / "locations"
    editor_root.mkdir()
    (editor_root / "tavern.json").write_text(
        json.dumps({"player_spawn": {"x": 30.5, "y": 8.9, "z": 0}}), encoding="utf-8"
    )

    scene = {"npc_positions": {}}
    _update_player_position(scene, None, campaign_id="camp", location="tavern", editor_root=editor_root)
    pos = scene["npc_positions"]["player"].get("local_position")
    assert pos is not None
    assert float(pos["x"]) == pytest.approx(30.5)
    assert float(pos["y"]) == pytest.approx(8.9)


def test_d10_no_sources_keeps_legacy_behavior(tmp_path):
    """Нет ни metadata, ни editor-файла → прежнее поведение (нет local_position, не креш)."""
    from app.services.game_loop.scene_init import _update_player_position

    scene = {"npc_positions": {}}
    _update_player_position(scene, None, campaign_id="camp", location="nowhere", editor_root=tmp_path / "absent")
    assert "local_position" not in scene["npc_positions"]["player"]


def test_d10_explicit_position_wins(tmp_path):
    """Явная позиция из запроса имеет приоритет над fallback."""
    from app.services.game_loop.scene_init import _update_player_position

    scene = {"npc_positions": {}}
    _update_player_position(scene, (1.0, 2.0), campaign_id="camp", location="tavern")
    pos = scene["npc_positions"]["player"]["local_position"]
    assert float(pos["x"]) == pytest.approx(1.0)
    assert float(pos["y"]) == pytest.approx(2.0)
