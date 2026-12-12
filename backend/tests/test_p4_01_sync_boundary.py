# path: backend/tests/test_p4_01_sync_boundary.py
"""P4-01 · T9 — доказательства безопасного зеркального sync (контракт D.3)."""

import sys
import json
import shutil
from pathlib import Path

import pytest

FRONTEND_DIR = Path(__file__).resolve().parents[2] / "frontend" / "map_editor"
if str(FRONTEND_DIR) not in sys.path:
    sys.path.insert(0, str(FRONTEND_DIR))

from campaign_manager import CampaignManager
from map_editor.data_manager import DataManager


@pytest.fixture
def temp_campaign(tmp_path):
    camp_dir = tmp_path / "campaigns" / "test_camp" / "locations"
    camp_dir.mkdir(parents=True)
    src_file = camp_dir / "loc1.json"
    src_file.write_text(json.dumps({"location_id": "loc1", "test": "data"}))

    dm = DataManager()
    dm.set_base_dir(camp_dir.parent.parent)

    cm = CampaignManager(dm)
    cm.current_campaign_name = "test_camp"
    cm._campaign_dir = camp_dir.parent

    yield cm, camp_dir, src_file

    # P4-02 (post-gate): P4-01 оставлял test_camp в двух staging-зеркалах.
    # Убираем все три зеркала, а не только saves/.
    _repo_root = Path(__file__).resolve().parents[2]
    for _rel in (
        "saves",
        "build/staging/saves",
        "build/staging/frontend/map_editor/campaigns",
    ):
        _p = _repo_root / _rel / "test_camp"
        if _p.exists():
            shutil.rmtree(_p, ignore_errors=True)


def test_t9_no_campaign_dir(temp_campaign):
    cm, camp_dir, src_file = temp_campaign
    cm._campaign_dir = None
    res = cm._sync_to_runtime()
    assert res["copied"] == 0 and res["deleted"] == 0 and res["failed"] == 0


