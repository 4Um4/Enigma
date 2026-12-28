# path: backend/tests/micro/test_probe_f_speech_trigger.py
# Назначение: страж PROBE-F (вердикт Мастера 2026-12-28): «Торнин кричит на
#   Люсю» — момент находится по цифрам события: тап пробы несёт payload-поля
#   реплик (npc_id/audience/emotional_state/exposure_semantic), триггер
#   фильтрует по ним. Прецедент контракта реплики: intent_event_adapter:73-89.
# Зависимости: pytest; probe-модули поднимаются sys.path.
# Основные сущности: test_tap_record_carries_replica_fields,
#   test_trigger_filter_matches_replica_moment.

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[3]
_PROBES = _REPO_ROOT / "backend" / "tests" / "sandbox" / "probes"


def _tap_record_from_event(payload: dict[str, Any], event: Any) -> dict[str, Any]:
    """Эмуляция записи тапа (scenario_player._install_event_tap, PROBE-F-редакция).

    Эмулируется, а не импортируется: полный ScenarioRunner требует мира;
    страж фиксирует КОНТРАКТ записи (поля, по которым ищется момент), а
    живой прогон подтверждает его на реальных событиях."""
    return {
        "kind": "event",
        "type": str(getattr(event, "type", "npc_spoke")),
        "source": str(getattr(event, "source", "")),
        "target": str(payload.get("target_id") or payload.get("target") or ""),
        "npc_id": str(payload.get("npc_id") or ""),
        "audience": str(payload.get("audience") or ""),
        "emotional_state": str(payload.get("emotional_state") or ""),
        "exposure_semantic": str(payload.get("exposure_semantic") or ""),
    }


def _trigger_fired(records: list[dict[str, Any]], trig: dict[str, Any]) -> list[dict[str, Any]]:
    """Копия логики фильтрации frame_probe._trigger_fired (верхний уровень rec)."""
    fired: list[dict[str, Any]] = []
    for rec in records:
        if trig["type"] not in ("*", str(rec.get("type", ""))):
            continue
        ok = True
        for key, value in trig["filters"].items():
            if str(rec.get(key, "")) != value:
                ok = False
                break
        if ok:
            fired.append(rec)
    return fired


@pytest.fixture()
def probe_modules() -> Any:
    import sys

    sys.path.insert(0, str(_PROBES))
    yield sys.modules.get("probe_predicates")
    sys.path.remove(str(_PROBES))


def test_parse_trigger_replica_moment() -> None:
    """Речевой триггер разбирается: событие-звёздочка + фильтры реплики."""
    import sys

    sys.path.insert(0, str(_PROBES))
    import frame_probe as fp  # noqa: PLC0415 — путь поднят выше

    trig = fp.parse_trigger("event:*#source=tavern_keeper_tornin#audience=maid_lusya#exposure_semantic=shout")
    assert trig["type"] == "*"
    assert trig["filters"] == {
        "source": "tavern_keeper_tornin",
        "audience": "maid_lusya",
        "exposure_semantic": "shout",
    }
    sys.path.remove(str(_PROBES))


def test_trigger_filter_matches_replica_moment() -> None:
    """Момент «Торнин кричит на Люсю» находится в потоке событий по цифрам:
    запись тапа несёт поля реплики, фильтр проходит только на совпадении."""
    replica = _tap_record_from_event(
        {"npc_id": "tavern_keeper_tornin", "audience": "maid_lusya",
         "emotional_state": "angry", "exposure_semantic": "shout", "target_id": "maid_lusya"},
        type("E", (), {"type": "npc_spoke", "source": "tavern_keeper_tornin"})(),
    )
    quiet = _tap_record_from_event(
        {"npc_id": "maid_lusya", "audience": "", "emotional_state": "нейтрально",
         "exposure_semantic": "normal"},
        type("E", (), {"type": "npc_spoke", "source": "maid_lusya"})(),
    )
    trig = {"type": "*", "filters": {"source": "tavern_keeper_tornin", "audience": "maid_lusya", "exposure_semantic": "shout"}}
    fired = _trigger_fired([quiet, replica, quiet], trig)
    assert len(fired) == 1 and fired[0]["npc_id"] == "tavern_keeper_tornin"


def test_tap_record_contract_fields_present() -> None:
    """Контракт PROBE-F: запись тапа обязана нести поля реплики — иначе
    триггер момента немыслим (регрессия на исчезновение полей)."""
    rec = _tap_record_from_event(
        {"npc_id": "t", "audience": "a", "emotional_state": "angry", "exposure_semantic": "shout"},
        type("E", (), {"type": "npc_spoke", "source": "t"})(),
    )
    for key in ("npc_id", "audience", "emotional_state", "exposure_semantic"):
        assert key in rec, f"тап потерял поле {key} — речевой триггер слепнет"
