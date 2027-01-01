"""path: /project/backend/tests/micro/test_mem6_clarity_source_distance.py

Назначение: MEM-D6 — clarity считается от дистанции записывающего до
    ИСТОЧНИКА события, не до игрока.
    Дефект: свидетель рядом с местом события (но далеко от игрока) помнил
    «смутно»; NPC в прямом диалоге с другим NPC получал clarity по
    несвязанной дистанции до игрока.
    Инварианты: (1) близость к источнику → высокая clarity, игрок далеко;
    (2) источник — игрок → прежняя дистанция до игрока; (3) нет spatial_query
    → честная 99.9 (смутно, не факт).
Зависимости: app.services.memory.memory_manager, app.domain.events,
    app.services.spatial.spatial_query_service.
Основные сущности: тесты clarity-дистанции MemoryManager.apply.
"""

from __future__ import annotations

import tempfile
from pathlib import Path
from unittest.mock import MagicMock

from app.domain.events import EventDTO
from app.services.memory.layered_memory import LayeredMemory
from app.services.memory.memory_manager import MemoryManager
from app.services.memory.sqlite_store import SqliteMemoryStore
from app.services.npc.npc_loader import load_l2_state_from_runtime_dict
from app.services.spatial.spatial_query_service import SpatialQueryService

CAMPAIGN = "mem6_camp"


def _manager(tmp_path: Path) -> MemoryManager:
    store = SqliteMemoryStore(tmp_path / "mem6.db")
    return MemoryManager(LayeredMemory(store), data_dir=str(tmp_path))


def _positions() -> dict:
    """NPC-B у источника NPC-A; игрок далеко (источник события не игрок)."""
    return {
        "npc_b": {"local_position": {"x": 1.0, "y": 1.0, "z": 0.0}},
        "npc_a": {"local_position": {"x": 1.5, "y": 1.0, "z": 0.0}},
        "player": {"local_position": {"x": 50.0, "y": 50.0, "z": 0.0}},
    }


def _spoke(source: str, target: str) -> EventDTO:
    return EventDTO.create(
        event_type="npc_spoke",
        source=source,
        payload={"npc_id": target, "text": "реплика", "event_tick": 1},
        timestamp=1.0,
    )


def test_witness_near_source_clear_despite_far_player(tmp_path) -> None:
    """Свидетель (hearer) в 0.5 м от спикера, игрок в 69 м → clarity высокая."""
    mm = _manager(tmp_path)
    sq = SpatialQueryService(_positions(), tick_id=1)
    st = load_l2_state_from_runtime_dict({"id": "npc_b"})
    mm.apply(_spoke("npc_a", "npc_b"), st, campaign_id=CAMPAIGN, spatial_query=sq)
    mem = st.narrative_cache[0]
    assert mem.clarity >= 0.8, f"свидетель у источника помнит смутно: clarity={mem.clarity}"


def test_player_source_uses_player_distance(tmp_path) -> None:
    """Источник — игрок: прежнее поведение (дистанция NPC→игрок)."""
    mm = _manager(tmp_path)
    # NPC рядом с игроком
    sq = SpatialQueryService(
        {
            "npc_b": {"local_position": {"x": 50.5, "y": 50.0, "z": 0.0}},
            "player": {"local_position": {"x": 50.0, "y": 50.0, "z": 0.0}},
        },
        tick_id=1,
    )
    st = load_l2_state_from_runtime_dict({"id": "npc_b"})
    mm.apply(_spoke("player", "npc_b"), st, campaign_id=CAMPAIGN, spatial_query=sq)
    assert st.narrative_cache[0].clarity >= 0.8, "реплика игроку вплотную обязана быть чёткой"


def test_no_spatial_query_is_vague_not_fact(tmp_path) -> None:
    """Нет spatial_query → clarity понижена (честная смутность), запись живёт."""
    mm = _manager(tmp_path)
    st = load_l2_state_from_runtime_dict({"id": "npc_b"})
    mm.apply(_spoke("npc_a", "npc_b"), st, campaign_id=CAMPAIGN, spatial_query=None)
    assert len(st.narrative_cache) == 1
    assert st.narrative_cache[0].clarity < 0.8
