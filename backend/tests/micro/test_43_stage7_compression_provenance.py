from __future__ import annotations

# backend/tests/micro/test_43_stage7_compression_provenance.py
"""
path: backend/tests/micro/test_43_stage7_compression_provenance.py
Назначение: 4.3/этап-7 (A6) — сжатие памяти соблюдает контракт времени и
происхождения (этапы 4/5): сжатая абстракция наследует время (max тик
батча), несёт операционный provenance="compressed" (легально только при
is_compressed=True), объединяет related_claim_ids исходников; decay не
теряет tick/provenance/related_claim_ids; guard «compressed без
is_compressed» — fail-loud. Формулировка A6 в тексте ТЗ не развёрнута,
база — словарь ТЗ: «compressed — операционное значение, только у сжатых
записей; исходные происхождения через compressed_from».
Зависимости: pytest.
Основные сущности: MemoryPromotionEngine.compress, EventMemory.
"""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend"))

from app.models.npc_state import EventMemory  # noqa: E402
from app.services.memory.promotion_engine import MemoryPromotionEngine  # noqa: E402


def _event(seq, tick, day, related=(), prov="direct_dialogue"):
    return EventMemory(
        event_type="fight",
        target_id="player",
        emotion_tag="neutral",
        day=day,
        importance=0.3,
        sequence_id=seq,
        tags=("positive", "dialogue"),
        tick=tick,
        provenance=prov,
        related_claim_ids=related,
    )


def test_a6_compressed_carries_time_and_links() -> None:
    events = [
        _event(1, 100, 3, related=("c1",)),
        _event(2, 101, 3, related=("c2",)),
        _event(3, 102, 4, related=("c2",)),  # дубль линии — union без повторов
    ]
    results = MemoryPromotionEngine().compress(events)
    assert len(results) == 1
    c = results[0].compressed
    assert c.is_compressed and c.provenance == "compressed"
    assert c.tick == 102                           # max тик батча, не дефолт 0
    assert c.day == 4                              # день последнего исходника
    assert c.related_claim_ids == ("c1", "c2")     # union, отсортирован
    assert set(results[0].removed_ids) == {"seq_1", "seq_2", "seq_3"}


def test_a6_guard_compressed_without_flag_fails_loud() -> None:
    with pytest.raises(ValueError):
        EventMemory(
            event_type="fight",
            target_id="player",
            emotion_tag="neutral",
            day=1,
            importance=0.2,
            provenance="compressed",
            is_compressed=False,
        )


def test_a6_unknown_provenance_still_legal() -> None:
    e = EventMemory(
        event_type="fight",
        target_id="player",
        emotion_tag="neutral",
        day=1,
        importance=0.2,
    )
    assert e.provenance == "unknown" and not e.is_compressed


def test_a6_decay_preserves_time_and_links() -> None:
    e = _event(7, 77, 5, related=("c9",))
    d = e.decayed(game_days=2.0)
    assert d.tick == 77
    assert d.provenance == "direct_dialogue"
    assert d.related_claim_ids == ("c9",)
    assert d.importance < e.importance