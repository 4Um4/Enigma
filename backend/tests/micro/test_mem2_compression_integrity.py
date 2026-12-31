# path: /backend/tests/micro/test_mem2_compression_integrity.py
# Назначение: Страж 3.3/MEM-2 (MEM-D5): сжатие кэша удаляет РОВНО те записи,
# что вошли в абстракцию. Улика: EventMemory не имеет поля id, sequence_id
# в проде никогда не присваивается → все записи seq_0 → прежний kept-фильтр
# по ключу "seq_N" выметал ВЕСЬ кэш (включая секреты и важные события) при
# первом сжатии. Сжатие вызывается каждые 10 тиков (phases/memory.py) —
# это не латентный, а живой канал деструкции памяти.
# Зависимости: pytest; memory_manager, promotion_engine
# Основные сущности: test_prod_zero_sequence_no_mass_destruction,
# test_secrets_and_important_survive, test_only_group_removed

import pytest

from app.models.npc_state import EventMemory, MemoryStage
from app.services.memory.memory_manager import MemoryManager
from app.services.memory.layered_memory import LayeredMemory
from app.services.memory.promotion_engine import MemoryPromotionEngine


def _make_mem(tags: tuple = ("npc_spoke",), importance: float = 0.3, summary: str = "", **kw) -> EventMemory:
    """Прод-вид записи: sequence_id НЕ задаётся (0) — как в живом мире."""
    return EventMemory(
        event_type="npc_spoke",
        target_id="player",
        emotion_tag="neutral",
        day=0,
        importance=importance,
        summary=summary or f"событие {kw.get('_n', '')}",
        npc_id="npc1",
        tags=tags,
    )


def _make_manager(tmp_path):
    from app.services.memory.sqlite_store import SqliteMemoryStore

    store = SqliteMemoryStore(db_path=str(tmp_path / "mem.db"))
    return MemoryManager(LayeredMemory(store), data_dir=str(tmp_path))


def test_prod_zero_sequence_no_mass_destruction(tmp_path) -> None:
    """Реальный прод-вид: ВСЕ записи sequence_id=0. Первое сжатие обязано
    удалить только сжатую группу, не весь кэш (улика MEM-D5: раньше kept-фильтр
    'seq_0 not in removed' выкидывал каждую запись)."""
    mm = _make_manager(tmp_path)
    # 5 сжимаемых (одинаковые теги, low importance) + секрет + важное:
    low = [_make_mem(summary=f"болтовня {i}") for i in range(5)]
    secret = _make_mem(tags=("npc_spoke", "secret"), importance=0.9, summary="тайна")
    object.__setattr__(secret, "is_secret", True)
    important = _make_mem(importance=0.8, summary="важное событие")
    cache = tuple(low + [secret, important])

    result = mm.compress_narrative_cache(cache)
    # 5 исходников → 1 абстракция; секрет и важное на месте
    assert any(m.is_secret for m in result), "СЕКРЕТ выметен сжатием (MEM-D5 деструкция)"
    assert any(m.importance >= 0.6 for m in result), "важное событие выметено"
    assert any(m.is_compressed for m in result), "абстракция не создана"
    assert len([m for m in result if not m.is_compressed]) == 2, "исходники сжатой группы остались"


def test_only_group_removed(tmp_path) -> None:
    """Каждая группа сжимается в СВОЮ абстракцию; выметаются только записи,
    вошедшие в абстракции (две группы → две абстракции, исходников нет)."""
    mm = _make_manager(tmp_path)
    group_a = [_make_mem(tags=("trade",), summary=f"торговля {i}") for i in range(3)]
    group_b = [_make_mem(tags=("combat",), importance=0.2, summary=f"бой {i}") for i in range(3)]
    result = mm.compress_narrative_cache(tuple(group_a + group_b))
    non_compressed = [m for m in result if not m.is_compressed]
    compressed = [m for m in result if m.is_compressed]
    assert len(compressed) == 2, "две группы → две абстракции"
    assert len(non_compressed) == 0, "исходники сжатых групп обязаны уйти"
    tags_of = {frozenset(c.tags) for c in compressed}
    assert frozenset(("trade",)) in tags_of and frozenset(("combat",)) in tags_of


def test_engine_removed_object_ids_filled() -> None:
    """CompressionResult несёт объектные идентичности исходников —
    контракт фильтра kept (MEM-D5 починка)."""
    engine = MemoryPromotionEngine()
    mems = [_make_mem() for _ in range(3)]
    results = engine.compress(mems)
    assert results, "сжатие не сработало"
    r = results[0]
    assert r.removed_object_ids == tuple(id(m) for m in mems)
    assert set(r.removed_object_ids).isdisjoint({id(r.compressed)})


def test_compressed_from_single_id_space() -> None:
    """MEM-D8 (часть 1): compressed_from ссылается на исходники в том же
    формате, каким SQLite хранит записи (event_id:npc_id:digest) — ссылка
    переживает рестарт и резолвится в БД. Записи без event_id — честный
    seq-фолбэк."""
    import hashlib as _hl

    engine = MemoryPromotionEngine()
    mems = [
        EventMemory(
            event_type="npc_spoke",
            target_id="player",
            emotion_tag="neutral",
            day=0,
            importance=0.3,
            summary=f"факт {i}",
            npc_id="npc1",
            tags=("npc_spoke",),
            event_id=f"uuid-{i}" if i > 0 else "",
        )
        for i in range(3)
    ]
    results = engine.compress(mems)
    r = results[0]
    refs = list(r.compressed.compressed_from)
    assert len(refs) == 3
    for i, ref in enumerate(refs):
        if i == 0:
            assert ref == "seq_0", f"легаси-запись без event_id → seq-фолбэк: {ref!r}"
        else:
            expected = f"uuid-{i}:npc1:{_hl.md5(mems[i].summary.encode()).hexdigest()[:12]}"
            assert ref == expected, f"ссылка вне единого пространства: {ref!r} != {expected!r}"


def test_abstraction_persisted_to_sqlite(tmp_path) -> None:
    """MEM-D8 часть 2: абстракция персистится в SQLite (runtime truth,
    Закон 4.2.1) с mem_id compressed:{npc}:{tick}:{digest} — переживает
    рестарт и видна LTM-контуру. Дigest различает повторные сжатия."""
    from app.services.memory.sqlite_store import SqliteMemoryStore

    store = SqliteMemoryStore(db_path=str(tmp_path / "m.db"))
    mm = MemoryManager(LayeredMemory(store), data_dir=str(tmp_path))
    mems = tuple(_make_mem(summary=f"болтовня {i}", _n=i) for i in range(3))
    result = mm.compress_narrative_cache(mems, campaign_id="c1")
    compressed = [m for m in result if m.is_compressed]
    assert compressed, "абстракция не создана"
    # запись в SQLite жива и резолвится по unified mem_id
    import hashlib as _hl
    cm = compressed[0]
    d = _hl.md5((cm.summary or "").encode()).hexdigest()[:12]
    row = store._conn.execute(
        "SELECT summary, provenance FROM event_memories WHERE id = ?",
        (f"compressed:{cm.npc_id}:{cm.tick}:{d}",),
    ).fetchone()
    assert row is not None, "абстракция не попала в SQLite"
    assert row[1] == "compressed"
