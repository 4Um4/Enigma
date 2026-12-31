# path: /backend/tests/micro/test_mem1_witness_memory.py
# Назначение: Страж 3.2/MEM-1 (MEM-D39): прямое наблюдение события (THEFT,
# PLAYER_ATTACKED) становится не только убеждением (EpistemicStore), но и
# памятью L2 свидетеля (EventMemory, perspective="witness"). Жертва исключена
# (её память ведёт реактивный контур; роль victim — отдельная семантика).
# Легаси (провайдеры None) — без памяти, эпистемика прежняя.
# Зависимости: pytest, unittest.mock; observation_subscriber
# Основные сущности: test_witness_gets_memory, test_victim_excluded,
# test_legacy_no_memory

from __future__ import annotations

from typing import Any

import pytest

from app.domain.events import EventDTO
from app.services.events.observation_subscriber import ObservationSubscriber


class _FakeSQ:
    """Минимальный SpatialQuery: два NPC, LOS открыт."""

    def __init__(self) -> None:
        self._npc_positions = {"tornin": {"id": "tornin"}, "borko": {"id": "borko"}}

    def distance(self, a: str, b: str) -> float:
        return 3.0

    def visibility(self, a: str, b: str) -> bool:
        return True


class _FakeEngine:
    def revise(self, npc_id: str, claim: Any, existing: Any, reliability_context: Any = None) -> Any:
        from app.domain.epistemology import EpistemicRecord

        return EpistemicRecord(
            agent_id=npc_id,
            proposition=claim.proposition,
            confidence=0.9,
            source_id=npc_id,
            source_claim_id=claim.claim_id,
            first_observed_tick=claim.tick,
            last_updated_tick=claim.tick,
        )


class _FakeStore:
    def get(self, npc_id: str, proposition: Any) -> Any:
        return None

    def upsert(self, record: Any) -> None:
        pass


class _RecordingMemory:
    """Фиксирует apply-вызовы: npc_id → последняя память."""

    def __init__(self) -> None:
        self.applied: dict[str, Any] = {}

    def apply(self, event: EventDTO, npc_state: Any, *, campaign_id: str, spatial_query: Any = None) -> Any:
        self.applied[str(event.payload.get("npc_id"))] = event
        return npc_state


def _theft_event() -> EventDTO:
    return EventDTO.create(
        event_type="theft",
        source="player",
        payload={"npc_id": "player", "target_id": "orm", "event_tick": 42},
        visibility="public",
        radius=10.0,
        persistence_level="session",
    )


def _make_sub(memory: _RecordingMemory | None, npc_states: list | None) -> ObservationSubscriber:
    return ObservationSubscriber(
        engine=_FakeEngine(),
        store=_FakeStore(),
        spatial_query_provider=lambda: _FakeSQ(),
        tick_provider=lambda: 42,
        memory_manager=memory,
        npc_states_provider=(lambda: npc_states) if npc_states is not None else None,
        campaign_id_provider=lambda: "c1",
    )


def test_witness_gets_memory() -> None:
    """Свидетель кражи получает EventMemory с summary «что видел»
    (память ≠ убеждение: тот же факт в двух слоях, без копирования
    эпистемического содержимого)."""
    memory = _RecordingMemory()
    npc_states = [{"id": "tornin", "psyche": {}, "social_stats": {}}]
    sub = _make_sub(memory, npc_states)
    ev0 = _theft_event()
    sub.on_world_event(ev0)
    assert "tornin" in memory.applied, "память свидетеля не создана"
    ev = memory.applied["tornin"]
    assert ev.payload["npc_id"] == "tornin"
    assert "player" in str(ev.payload.get("summary", "")) and "stole" in str(ev.payload.get("summary", ""))
    # Позвоночник события (A8/A13): память наследует id исходного события —
    # один id у убеждения и памяти, разные события = разные записи.
    assert ev.id == ev0.id, f"позвоночник потерян: {ev.id} != {ev0.id}"


def test_victim_excluded() -> None:
    """Жертва (target_id) не получает witness-память от этого канала:
    её память ведёт реактивный контур, роль victim — отдельная семантика."""
    memory = _RecordingMemory()
    npc_states = [
        {"id": "tornin", "psyche": {}, "social_stats": {}},
        {"id": "orm", "psyche": {}, "social_stats": {}},  # orm — жертва
    ]
    sub = _make_sub(memory, npc_states)
    sub.on_world_event(_theft_event())
    assert "tornin" in memory.applied, "свидетель потерян"
    assert "orm" not in memory.applied, "жертва не должна получать witness-запись"


def test_legacy_no_memory() -> None:
    """Легаси-конструкция (провайдеры None) — эпистемика работает, память
    не пишется (fail-open rollout-стиль, прецедент V8-DLG-06)."""
    memory = _RecordingMemory()
    sub = _make_sub(None, None)
    sub.on_world_event(_theft_event())
    assert memory.applied == {}, "легаси-подписчик не должен писать память"
