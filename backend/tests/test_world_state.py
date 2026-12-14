"""Testi WorldStateStore (TZ Etap 2, razdel 6): roundtrip, atomarnost, restart-bezopasnost."""

import importlib.util
import tempfile
from pathlib import Path

_HERE = Path(__file__).resolve()
_spec = importlib.util.spec_from_file_location(
    "world_state", _HERE.parents[1] / "app" / "services" / "world" / "world_state.py"
)
ws = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ws)


def run() -> None:
    with tempfile.TemporaryDirectory() as td:
        store = ws.WorldStateStore(worlds_dir=td)
        cid = "test_campaign"

        # default sostoyanie pri otsutstvii fayla
        st = store.load(cid)
        assert st["schema_version"] == 1
        assert st["agent_states"] == {} and st["transitions"] == {}

        # agent_states: set/get + merge-semantika
        store.set_agent_state(cid, "npc_1", {"world_position": [120.0, 80.0], "life_status": "alive"})
        a = store.get_agent_state(cid, "npc_1")
        assert a["world_position"] == [120.0, 80.0] and a["life_status"] == "alive"
        store.set_agent_state(cid, "npc_1", {"mood": "calm"})
        a2 = store.get_agent_state(cid, "npc_1")
        assert a2["mood"] == "calm" and a2["life_status"] == "alive"

        # world_time
        store.set_world_time(cid, 42, 420.0)
        assert store.get_world_time(cid) == {"sim_tick": 42, "game_time_seconds": 420.0}

        # transitions (budushchaya zamesha RAM-only _pending_transfers)
        store.set_transition(cid, "npc_2", {"from": "tavern", "to": "market", "progress": 0.5})
        assert "npc_2" in store.pending_transitions(cid)

        # restart-bezopasnost: NOVYY ekzemplyar chitaet tot zhe fayl
        store2 = ws.WorldStateStore(worlds_dir=td)
        assert store2.get_agent_state(cid, "npc_1")["life_status"] == "alive"
        assert store2.get_world_time(cid)["sim_tick"] == 42
        assert "npc_2" in store2.pending_transitions(cid)

        # atomarnost: tmp-faylov ne ostalos
        assert not list((Path(td) / cid).glob("*.tmp"))

        # clear transition
        store.clear_transition(cid, "npc_2")
        assert "npc_2" not in store.pending_transitions(cid)

    print("WORLD-STATE-TEST-OK")


def test_world_state() -> None:
    run()


if __name__ == "__main__":
    run()
