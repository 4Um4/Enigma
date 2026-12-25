# path: backend/tests/micro/test_trait_drift_axes.py
# Назначение: ADR-O-461, PE Этап 3 — структурные оси в TraitDriftEvent:
#   (1) контракт axes (расклад давления по осям; Σ|·| ≤ 1; заморозка);
#   (2) персистенция осей в SQLite (round-trip через перезагрузку хроники и
#   архивацию); (3) заполнение создателями: травмы — расклад топологии,
#   диалоги — валентность (доверие→привязанность, страх→настороженность),
#   TIFL — по-драйвовое различение event_type (починка потери 3/4 событий
#   по UNIQUE-пятёрке).
# Зависимости: identity_events, l1_chronicle, break_progress_engine, sqlite_store.
# Основные сущности: test_*.

import sys
from pathlib import Path

_BACKEND = Path(__file__).resolve().parents[2]
for _p in (str(_BACKEND), str(_BACKEND / "tests")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import pytest

from app.domain.identity_events import TraitDriftEvent
from app.services.npc.break_progress_engine import compute_continuous_drift
from app.services.npc.l1_chronicle import L1Chronicle


def _ev(tick=100, target="maid_lusya", source="trauma:test", effect=-0.5, etype="trauma:test", axes=None):
    return TraitDriftEvent(
        tick_id=tick, target_id=target, source_id=source,
        effect_value=effect, event_type=etype, axes=axes or {},
    )


# --- (1) контракт axes ---


def test_axes_frozen_after_creation():
    ev = _ev(axes={"fear": 0.6, "control": 0.4})
    with pytest.raises(TypeError):
        ev.axes["fear"] = 99.0  # type: ignore[index]
    with pytest.raises(Exception):
        ev.axes = {"fear": 1.0}  # type: ignore[misc]  # frozen


def test_axes_sum_over_one_rejected():
    with pytest.raises(ValueError):
        _ev(axes={"fear": 0.7, "control": 0.7})  # Σ|·| = 1.4 > 1.05


def test_axes_component_out_of_range_rejected():
    with pytest.raises(ValueError):
        _ev(axes={"fear": 1.5})


def test_empty_axes_is_legacy_compatible():
    ev = _ev()  # как legacy-события из SQLite (без расклада)
    assert dict(ev.axes) == {}


# --- (2) персистенция осей ---


def test_axes_survive_sqlite_reload(tmp_path):
    """Round-trip: append → новый L1Chronicle на той же БД → оси на месте."""
    store_path = tmp_path / "chronicle.db"
    store1 = object.__new__(type(_mk_store(store_path)))
    store1.__dict__.update(_mk_store(store_path).__dict__)
    ch1 = L1Chronicle(store=store1, campaign_id="camp")
    ch1.bind_campaign("camp")
    ch1.append(_ev(tick=10, axes={"fear": 1.0}, effect=-0.5, etype="trauma:will_broken"))
    ch1.append(_ev(tick=11, target="guard_borko", source="player", axes={"desire": 1.0}, effect=0.3, etype="dialogue"))

    store2 = object.__new__(type(_mk_store(store_path)))
    store2.__dict__.update(_mk_store(store_path).__dict__)
    ch2 = L1Chronicle(store=store2, campaign_id="camp")
    ch2.bind_campaign("camp")
    reloaded = {e.source_id: e for e in ch2._events.get("maid_lusya", [])}
    assert "trauma:test" in reloaded, list(reloaded)
    assert dict(reloaded["trauma:test"].axes) == {"fear": 1.0}


def _mk_store(path):
    """Минимальный SQLiteStore-подобный контур (execute/query) на файле."""
    import sqlite3

    class _MiniStore:
        def __init__(self, db):
            self._conn = sqlite3.connect(str(db))
            self._conn.row_factory = sqlite3.Row

        def execute(self, sql, params=()):
            self._conn.execute(sql, params)
            self._conn.commit()

        def query(self, sql, params=()):
            cur = self._conn.execute(sql, params)
            return [dict(r) for r in cur.fetchall()]

    return _MiniStore(path)


def test_axes_survive_archivation(tmp_path):
    """Архивация переносит оси; query_raw читает их из архива."""
    store_path = tmp_path / "chronicle2.db"
    s1 = _mk_store(store_path)
    ch1 = L1Chronicle(store=s1, campaign_id="camp")
    ch1.bind_campaign("camp")
    ch1.append(_ev(tick=5, axes={"fear": 1.0}, effect=-0.9, etype="trauma:loss"))
    ch1.archive_old_events(current_tick=3000, max_ticks_in_memory=2000)

    s2 = _mk_store(store_path)
    ch2 = L1Chronicle(store=s2, campaign_id="camp")
    ch2.bind_campaign("camp")
    raw = ch2.query_raw("maid_lusya")
    archived = [e for e in raw if e.tick_id == 5]
    assert archived, "событие должно читаться из архива"
    assert dict(archived[0].axes) == {"fear": 1.0}


def test_legacy_row_without_axes_loads_empty(tmp_path):
    """Старые БД (до колонки) и NULL-строки: событие без расклада, не краш."""
    store_path = tmp_path / "legacy.db"
    s = _mk_store(store_path)
    ch1 = L1Chronicle(store=s, campaign_id="camp")
    ch1.bind_campaign("camp")
    # Сырая вставка без axes_json (имитация старой строки БД)
    s.execute(
        "INSERT INTO l1_chronicle_events (campaign_id, target_id, tick_id, source_id, effect_value, observation_weight, event_type) "
        "VALUES ('camp', 'maid_lusya', 1, 'old_source', -0.5, 1.0, 'legacy')",
    )
    ch2 = L1Chronicle(store=_mk_store(store_path), campaign_id="camp")
    ch2.bind_campaign("camp")
    raw = ch2.query_raw("maid_lusya")
    assert len(raw) == 1 and dict(raw[0].axes) == {}


# --- (3) заполнение создателями ---


def test_tifl_events_unique_per_drive():
    """Починка потери 3/4: четыре драйва — четыре события с различным
    event_type (pressure:{drive}); все долижили до хроники."""
    from app.domain.identity_events import EffectiveDrives, TraitDriftEvent
    from types import MappingProxyType

    drives = EffectiveDrives(values=MappingProxyType({"fear": 0.4, "control": 0.3, "significance": 0.2, "desire": 0.1}))
    events = compute_continuous_drift(
        effective_drives=drives,
        npc_id="maid_lusya",
        rigidity=0.5,
        prediction_error=0.5,
        error_vector={"fear": 0.34, "control": 0.33, "significance": 0.33},
        current_tick=77,
    )
    assert len(events) == 4, [e.event_type for e in events]
    etypes = {e.event_type for e in events}
    assert etypes == {"pressure:fear", "pressure:control", "pressure:significance", "pressure:desire"}
    for e in events:
        axis_name = e.event_type.split(":", 1)[1]
        assert dict(e.axes) == {axis_name: 1.0}


def test_tifl_events_survive_sqlite_uniqueness(tmp_path):
    """Сквозной: все 4 TIFL-события одного тика доходят до SQLite (прежде
    UNIQUE-пятёрка съедала 3 из 4)."""
    from app.domain.identity_events import EffectiveDrives, TraitDriftEvent
    from types import MappingProxyType

    store_path = tmp_path / "tifl.db"
    s1 = _mk_store(store_path)
    ch1 = L1Chronicle(store=s1, campaign_id="camp")
    ch1.bind_campaign("camp")
    drives = EffectiveDrives(values=MappingProxyType({"fear": 0.4, "control": 0.3, "significance": 0.2, "desire": 0.1}))
    events = compute_continuous_drift(
        effective_drives=drives, npc_id="npc_x", rigidity=0.5,
        prediction_error=0.5, error_vector={"fear": 0.34, "control": 0.33, "significance": 0.33},
        current_tick=77,
    )
    ch1.commit_tick_buffer(events, 77)
    ch2 = L1Chronicle(store=_mk_store(store_path), campaign_id="camp")
    ch2.bind_campaign("camp")
    reloaded = ch2.query_raw("npc_x")
    assert len(reloaded) == 4, len(reloaded)
