"""path: /project/backend/tests/micro/test_mrr_reconsolidation.py

Назначение: MRR (Memory Reconsolidation & Reinforcement) — эпизодический уровень,
    вердикт Мастера 2027-01-01 (docs/audits/MEM-2_CONSOLIDATION_PHASE_PROPOSAL.md §6).
    Реалистичная память: повторяющийся опыт влияет на то, как NPC помнит
    прошлое («дважды обманут — старая обида ярче, чем вкус ужина того дня»).
    Инварианты:
    (1) родственное повторение (та же персона, пересечение тегов) усиливает
        старый след — RAM и SQLite согласованно;
    (2) неродственное событие (бытовой шум, другой предмет) не усиливает —
        «дважды опоздал ≠ предатель»;
    (3) убывающий эффект: усиление при высоком old_importance меньше,
        чем при низком; кап 1.0 не нарушается;
    (4) FORGOTTEN не воскресает (стык MEM-D3, страж S463);
    (5) усиление не трогает confidence (похожесть ≠ подтверждение факта);
    (6) детерминизм: два прогона — байт-в-байт одинаковый результат;
    (7) эпизоды-сеялки без event_id не переосмысляются.
Зависимости: app.services.memory.memory_manager, app.services.memory.layered_memory,
    app.services.memory.sqlite_store, app.domain.events, app.services.npc.npc_loader.
Основные сущности: тесты MemoryManager.reconsolidate.
"""

from __future__ import annotations

import tempfile
from pathlib import Path

import pytest

from app.domain.events import EventDTO
from app.services.memory.layered_memory import LayeredMemory
from app.services.memory.memory_manager import MemoryManager
from app.services.memory.sqlite_store import SqliteMemoryStore
from app.services.npc.npc_loader import load_l2_state_from_runtime_dict

CAMPAIGN = "mrr_camp"
NPC = "maid_lusya"
BORKO = "guard_borko"


def _manager(tmp_path: Path) -> MemoryManager:
    store = SqliteMemoryStore(tmp_path / "mrr.db")
    return MemoryManager(LayeredMemory(store), data_dir=str(tmp_path))


def _deception(target: str, eid_seed: str, importance: float = 0.7) -> EventDTO:
    """Реплика-событие с социальным тегом обмана (теггер каноничен для R8)."""
    return EventDTO.create(
        event_type="npc_spoke",
        source=BORKO,
        payload={
            "npc_id": NPC,
            "target_id": target,
            "text": "обещание дано и нарушено",
            "event_tick": 10,
            "importance": importance,
        },
        timestamp=10.0,
        event_id=__import__("uuid").uuid5(__import__("uuid").NAMESPACE_DNS, eid_seed),
    )


def _tagged_mem(tmp_path: Path, tags: tuple[str, ...], event_id: str, importance: float = 0.8):
    """Старый след в SQLite с заданными тегами (прямо через store — LTM)."""
    from app.models.npc_state import EventMemory

    store = SqliteMemoryStore(tmp_path / "mrr.db")
    mem = EventMemory(
        event_type="npc_spoke",
        target_id=NPC,
        emotion_tag="neutral",
        day=1,
        importance=importance,
        npc_id=NPC,
        event_id=event_id,
        tags=tags,
        summary="старый след",
        last_decay_day=1,
    )
    store.save_event_memories_batch(CAMPAIGN, NPC, [vars(mem)])
    return mem


def test_related_repeat_reinforces_old_trace_ram_and_sqlite(tmp_path) -> None:
    """Дважды обманута: старая обида ярче и в RAM, и в SQLite."""
    mm = _manager(tmp_path)
    old = _tagged_mem(tmp_path, ("npc_spoke", "social:deception", BORKO), "evt-old-1", importance=0.5)
    st = load_l2_state_from_runtime_dict({"id": NPC})
    # RAM-носитель со старой версией: dataclasses.replace — разрешённый
    # способ (правило адаптеров; прямой setattr роняет writer-гейт)
    from dataclasses import replace as _dc_replace

    st = _dc_replace(st, narrative_cache=(old,))

    trigger = _deception(BORKO, "evt-new-1")
    mm.apply(trigger, st, campaign_id=CAMPAIGN)

    ram_old = next(m for m in st.narrative_cache if m.event_id == "evt-old-1")
    assert ram_old.importance > 0.5, "RAM-след не усилен"
    assert ram_old.confidence == old.confidence, "confidence не должен меняться (похожесть ≠ факт)"

    rows = mm._layered.store.load_event_memories(CAMPAIGN, NPC)
    sql_old = next(r for r in rows if r["event_id"] == "evt-old-1")
    assert sql_old["importance"] == pytest.approx(ram_old.importance, abs=1e-3), "RAM и SQLite разошлись"


def test_unrelated_noise_does_not_reinforce(tmp_path) -> None:
    """Бытовой шум (непересекающиеся теги) след не усиливает."""
    mm = _manager(tmp_path)
    _tagged_mem(tmp_path, ("npc_moved",), "evt-move-1", importance=0.5)
    st = load_l2_state_from_runtime_dict({"id": NPC})
    mm.apply(_deception(BORKO, "evt-new-2"), st, campaign_id=CAMPAIGN)
    rows = mm._layered.store.load_event_memories(CAMPAIGN, NPC)
    assert next(r for r in rows if r["event_id"] == "evt-move-1")["importance"] == 0.5


def test_diminishing_effect_and_cap(tmp_path) -> None:
    """Убывающий эффект: усиление при высокой важности слабее; кап ≤ 1.0."""
    mm = _manager(tmp_path)
    low = _tagged_mem(tmp_path, ("npc_spoke", "social:deception"), "evt-low", importance=0.2)
    high = _tagged_mem(tmp_path, ("npc_spoke", "social:deception"), "evt-high", importance=0.95)
    st = load_l2_state_from_runtime_dict({"id": NPC})
    mm.apply(_deception(BORKO, "evt-new-3", importance=1.0), st, campaign_id=CAMPAIGN)
    rows = {r["event_id"]: r for r in mm._layered.store.load_event_memories(CAMPAIGN, NPC)}
    gain_low = rows["evt-low"]["importance"] - low.importance
    gain_high = rows["evt-high"]["importance"] - high.importance
    assert gain_low > gain_high, "убывающий эффект нарушен"
    assert rows["evt-high"]["importance"] <= 1.0, "кап 1.0 нарушен"


def test_forgotten_never_reinforced(tmp_path) -> None:
    """FORGOTTEN след не переосмысляется (граница MEM-D3/MEM-D38)."""
    mm = _manager(tmp_path)
    _tagged_mem(tmp_path, ("npc_spoke", "social:deception"), "evt-dead", importance=0.05)
    mm._layered.store.execute(
        "UPDATE event_memories SET stage='forgotten' WHERE campaign_id=?",
        (CAMPAIGN,),
    )
    st = load_l2_state_from_runtime_dict({"id": NPC})
    mm.apply(_deception(BORKO, "evt-new-4"), st, campaign_id=CAMPAIGN)
    rows = {r["event_id"]: r for r in mm._layered.store.load_event_memories(CAMPAIGN, NPC)}
    assert rows["evt-dead"]["stage"] == "forgotten"
    assert rows["evt-dead"]["importance"] == pytest.approx(0.05, abs=1e-6)


def test_reconsolidation_deterministic(tmp_path) -> None:
    """Два одинаковых прогона — одинаковый результат (INV-REPLAY-DETERMINISM)."""
    results = []
    for run in ("a", "b"):
        tmp = tmp_path / run
        mm = _manager(tmp)
        _tagged_mem(tmp, ("npc_spoke", "social:deception"), "evt-old-9", importance=0.5)
        st = load_l2_state_from_runtime_dict({"id": NPC})
        mm.apply(_deception(BORKO, "evt-new-9"), st, campaign_id=CAMPAIGN)
        rows = sorted(
            (r["event_id"], round(r["importance"], 6))
            for r in mm._layered.store.load_event_memories(CAMPAIGN, NPC)
        )
        results.append(rows)
    assert results[0] == results[1], "MRR недетерминирован"


def test_seed_entries_without_event_id_untouched(tmp_path) -> None:
    """Legacy-сеялки без event_id не переосмысляются."""
    mm = _manager(tmp_path)
    store = mm._layered.store
    from app.models.npc_state import EventMemory

    seed = EventMemory(
        event_type="secret_origin", target_id="", emotion_tag="neutral", day=-1000,
        importance=1.0, npc_id=NPC, summary="сеялка", tags=("npc_spoke", "social:deception"),
        last_decay_day=0,
    )
    # mem_id без event_id — путь legacy-сеялки в save_event_memories_batch
    store.save_event_memories_batch(CAMPAIGN, NPC, [{**vars(seed), "event_id": ""}])
    st = load_l2_state_from_runtime_dict({"id": NPC})
    mm.apply(_deception(BORKO, "evt-new-10"), st, campaign_id=CAMPAIGN)
    rows = store.load_event_memories(CAMPAIGN, NPC)
    seed_row = next(r for r in rows if r["summary"] == "сеялка")
    assert seed_row["importance"] == 1.0, "сеялка усилена — не должна"
