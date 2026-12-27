# path: backend/tests/micro/test_sp4cb0_persistence.py
# Назначение: SP-4C-B0 финал (п. А вердикта) — мировое состояние переживает
#   ПОЛНЫЙ цикл сохранения: world_pass → unlock_tick → atomic_commit_all →
#   SQLite → load_npc_runtime. Ключевой риск: cache обновлён, SQLite — старое.
# Зависимости: настоящий TickOrchestrator.execute() + production SQLite-путь.
# Основные сущности: test_world_pass_survives_save_load.

from typing import Any, Dict
import tempfile
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from app.services.body.body_engine import BodyEngine
from app.services.events.event_bus import EventBus
from app.services.memory.memory_manager import MemoryManager
from app.services.memory.relationship_store import RelationshipStore
from app.services.npc.state_applicator import StateApplicator
from app.services.scene_state_manager import SceneStateManager
from app.services.state.sqlite_persistence_adapter import SqlitePersistenceAdapter
from app.services.tick_orchestrator import TickOrchestrator


def _npc() -> Dict[str, Any]:
    return {
        "id": "npc", "npc_id": "npc", "location_id": "loc_0", "tier": "major",
        "life_status": "ALIVE", "activity": "working", "body_mass": 1.0,
        "velocity": (0.0, 0.0), "coupling_mode": "", "psyche": {"stress": 10.0},
        "body_state": {
            "life_status": "ALIVE", "current_hp": 100, "max_hp": 100,
            "energy": 100.0, "fatigue": 0.0, "hydration": 100.0, "nutrition": 100.0,
            "pain": 0.0, "blood_loss": 0.0, "shock_impulse": 0.0, "consciousness": 1.0,
            "injuries": [], "modifiers": {}, "statuses": [],
        },
    }


def test_world_pass_survives_save_load() -> None:
    """Один execute() с world_pass → unlock_tick (atomic_commit_all) → SQLite →
    load_npc_runtime. Энергия (списанная BodyEngine) И survival_mode (Wellbeing
    Projection) восстанавливаются; SQLite == cache (нет рассинхрона)."""
    with tempfile.TemporaryDirectory() as td:
        td_path = Path(td)
        adapter = SqlitePersistenceAdapter(td_path / "state.db")
        try:
            sm = SceneStateManager(persistence=adapter)
            # Сцена в persistence (контракт lock: сцена обязана существовать)
            adapter.atomic_commit_all(
                campaign_id="sp4cb0p",
            all_scenes={"loc_0": {"location_id": "loc_0", "tick": 0, "game_time_seconds": 0,
                                   "npc_positions": {"npc": {"location_id": "loc_0", "position": "loc_0:node",
                                                                "activity": "working"}}}},
                npc_states=[],
            )
            sm.lock_all_for_tick("sp4cb0p", ["loc_0"])

            npc = _npc()
            # Routine содержит план; scene activity подтверждает исполнение.
            npc["routine"] = {"current": "resting"}
            npc["body_state"]["energy"] = 80.0
            npc["body_state"]["fatigue"] = 30.0
            memory_manager = MemoryManager(layered_memory=MagicMock(), data_dir=str(td_path / "mem"))
            orch = TickOrchestrator(scene_manager=sm, memory_manager=memory_manager, event_bus=EventBus())
            orch._state_applicator = StateApplicator(relationship_store=RelationshipStore(data_dir=str(td_path / "rel")))
            orch._snapshot_builder = MagicMock()
            orch._snapshot_builder.build.return_value = {}
            life = MagicMock()
            life.tick.return_value = ([], [])
            life.tick_decisions.return_value = ([], [], [])
            life.get_idle_pressure_map.return_value = {}
            life.get_npc_states.return_value = [npc]
            life.get_current_tick.return_value = 1
            orch._life_engine = life
            orch.add_idle_handler(BodyEngine())

            result = orch.execute(
                campaign_id="sp4cb0p", scene_state=sm.get_scene_state("sp4cb0p", "loc_0"),
                tick_number=1, all_npcs_raw=[npc], active_location_id="loc_0", location_ids=["loc_0"],
            )
            assert result.status == "ok", result.error
            # Cache после тика (контракт game_loop:1721): обновляется из result
            cache_after_tick = result.all_npcs_raw
            cache_energy = next(n for n in cache_after_tick if n.get("npc_id") == "npc")["body_state"]["energy"]
            cache_mode = next(n for n in cache_after_tick if n.get("npc_id") == "npc")["body_state"].get("survival_mode")
            print(f"[B0-А] cache после execute: energy={cache_energy} mode={(cache_mode or {}).get('mode')}")

            # Сохранение: production-путь unlock_tick → atomic_commit_all.
            # SSM._tick_scenes заполнен lock_all; npc_runtime — deepcopy npc_dicts
            # (обновлён post-pass корректором refresh_tick_runtime_snapshot).
            sm.unlock_tick("sp4cb0p")

            # Полная загрузка из SQLite (новый адаптер = как рестарт процесса)
            adapter2 = SqlitePersistenceAdapter(td_path / "state.db")
            loaded = adapter2.load_npc_runtime("sp4cb0p")
            assert loaded, "SQLite не содержит NPC runtime"
            loaded_npc = next(n for n in loaded if n.get("npc_id") == "npc")
            lb = loaded_npc["body_state"]
            print(f"[B0-А] SQLite после load: energy={lb.get('energy')} mode={(lb.get('survival_mode') or {}).get('mode')}")

            # 1. Физиология доехала до SQLite (не только в cache)
            assert abs(float(lb["energy"]) - float(cache_energy)) < 0.001, (
                f"SQLite energy {lb['energy']} != cache {cache_energy} — cache впереди SQLite"
            )
            assert abs(float(lb["energy"]) - 79.9) < 0.001, (
                "BodyEngine должен брать фактическую scene activity=working, а не routine.current=resting"
            )
            assert abs(float(lb["fatigue"]) - 30.075) < 0.001, "Рабочий износ не сохранён"
            saved_scene = adapter2.load_scene_at("sp4cb0p", "loc_0")
            assert saved_scene["npc_positions"]["npc"]["activity"] == "working"
            # 2. survival_mode (Wellbeing Projection) в SQLite
            assert lb.get("survival_mode"), "survival_mode не сохранён в SQLite"
            assert lb["survival_mode"].get("mode"), "режим пуст"
            # 3. Cache == SQLite (нет состояния «cache обновлён, SQLite старое»)
            assert lb["survival_mode"]["mode"] == (cache_mode or {}).get("mode", ""), "режим cache≠SQLite"
            # 4. Round-trip: следующий шаг машины на загруженном носителе легален
            from app.domain.survival_mode import survival_mode_step

            result2 = survival_mode_step(lb, p=0.0, danger=0.1, blood_loss=0.0, reserve=1.0)
            assert result2 is not None, "режим после load не продолжается"
            adapter2.close()
        finally:
            adapter.close()
