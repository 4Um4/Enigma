"""path: backend/tests/micro/test_d3_cross_location_intent_continuity.py
Назначение: Регрессионный тест контракта НЕПРЕРЫВНОСТИ НАМЕРЕНИЯ при смене локации
    (Дефект №3, S284): сквозной переход через промежуточную локацию.
    Проверяет ПОСЛЕДОВАТЕЛЬНОСТЬ реальных событий и состояний (не вызовы функций):
    старый интент -> очистка -> новый интент от актуальной позиции -> переход ->
    очистка -> новый интент -> переход -> достижение цели.
    География тестовая (3 мини-локации цепочкой), механизмы — реальные:
    MovementEngine, SpatialService (реальные графы), SceneStateManager,
    TraversalExecutionSystem, S186-оркестратор, EpistemicStore.
Зависимости: app.services.spatial.*, app.services.scene_state_manager,
    app.services.tick_orchestrator, app.services.npc.epistemic_store, unittest.mock.
Основные сущности: test_cross_location_intent_continuity (сценарий).
"""

import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

_project_root = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_project_root / "backend"))

from app.domain.epistemology import EpistemicRecord, Predicate, Proposition
from app.domain.movement import IntentDomain, MacroMovementGoal
from app.domain.traversal import BodyCapabilities
from app.models.spatial_contracts import SpatialOverlay
from app.services.npc.epistemic_store import EpistemicStore
from app.services.scene_state_manager import SceneStateManager
from app.services.spatial.graph_compiler import compile_graph
from app.services.spatial.movement_engine import MovementEngine
from app.services.spatial.spatial_service import SpatialService
from app.services.spatial.traversal_execution_system import TraversalExecutionSystem
from app.services.tick_orchestrator import TickOrchestrator

NPC_ID = "npc_test"
TARGET_LOCATION = "d3_market"
TARGET_NODE = "d3_market:stall"


def _mini_map(loc_id, nodes, neighbor_w, neighbor_e):
    """Минимальная карта: узлы цепочкой, границы строит compile_graph из adjacency."""
    return {
        "filename": f"{loc_id}.json",
        "label": loc_id,
        "location_id": loc_id,
        "size": {"w": 10, "h": 10},
        "grid_cell_size": 1,
        "is_outdoor": False,
        "rooms": [],
        "walls": [],
        "objects": [],
        "passages": [],
        "npcs": {},
        "global_coords": True,
        "origin": {"x": 0, "y": 0},
        "nodes": {
            name: {"x": x, "y": y, "label": name, "role": role, "connections": conns}
            for name, (x, y, role, conns) in nodes.items()
        },
        "adjacency": {k: v for k, v in (("west", neighbor_w), ("east", neighbor_e)) if v},
    }


MAPS = {
    "d3_inn": _mini_map(
        "d3_inn",
        {"room": (3, 5, "default", ["door_out"]), "door_out": (8, 5, "default", ["room"])},
        None,
        "d3_mid",
    ),
    "d3_mid": _mini_map(
        "d3_mid",
        {
            "door_w": (1, 5, "default", ["hall"]),
            "hall": (5, 5, "default", ["door_w", "door_e"]),
            "door_e": (9, 5, "default", ["hall"]),
        },
        "d3_inn",
        "d3_market",
    ),
    "d3_market": _mini_map(
        "d3_market",
        {"gate_in": (2, 5, "default", ["stall"]), "stall": (7, 5, "default", ["gate_in"])},
        "d3_mid",
        None,
    ),
}

_SERVICES = {}
for _name, _m in MAPS.items():
    # compile_graph возвращает 8 элементов; 4-й — boundary_map (ДОЛГ 6.2):
    # без неё get_boundary_to_neighbor слеп (пустая карта границ)
    _g, _c, _a, _bm, *_rest = compile_graph(_m, _name)
    _SERVICES[_name] = SpatialService(_g, _c, _a, SpatialOverlay(), location_id=_name, boundary_map=_bm)


class _FakeFactory:
    """Подмена только ДОСТУПА К ДИСКАМ (сборка графов из тестовых карт);
    логика выбора/построения сервиса не тронута."""

    @staticmethod
    def build_for_campaign(campaign_id, location_id, scene_state=None, **kw):
        svc = _SERVICES.get(location_id)
        if svc is not None and scene_state is not None:
            from app.services.spatial.spatial_overlay import build_overlay_from_scene

            svc.set_overlay(build_overlay_from_scene(scene_state))
        return svc


def _build_world():
    store = EpistemicStore()
    # Личные знания маршрута: оба ребра (как после реальных переходов, SPATIAL-KNOWLEDGE-01)
    for subj, obj in (
        ("d3_inn:exit_east", "d3_mid"),
        ("d3_mid:exit_east", "d3_market"),
    ):
        store.upsert(
            EpistemicRecord(
                agent_id=NPC_ID,
                proposition=Proposition(
                    subject_id=subj, predicate=Predicate.EXITS_TO, object_id=obj, polarity=True
                ),
                confidence=0.9,
                source_id=NPC_ID,
                source_claim_id=f"direct:{subj}",
                first_observed_tick=0,
                last_updated_tick=0,
                source_type="direct_observation",
            )
        )
    npc_dict = {
        "npc_id": NPC_ID,
        "id": NPC_ID,
        "name": "Тестник",
        "location_id": "d3_inn",
        "location": "d3_inn",
        "position": "room",
        "local_position": {"x": 3.0, "y": 5.0},
    }
    scene_state = {
        "location_id": "d3_inn",
        "adjacency": {"east": "d3_mid"},
        "npc_positions": {
            NPC_ID: {
                "position": "room",
                "local_position": {"x": 3.0, "y": 5.0},
                "location_id": "d3_inn",
                "name": "Тестник",
            }
        },
        "active_traversals": {},
        "tick": 0,
    }
    orch = TickOrchestrator()
    if not hasattr(orch, "_pending_transfers"):
        orch._pending_transfers = {}
    if not hasattr(orch, "_npc_runtime_locations"):
        orch._npc_runtime_locations = {}
    orch._epistemic_store = store
    me = MovementEngine()
    me.set_spatial_service(_SERVICES["d3_inn"])
    me.set_epistemic_store(store)
    ssm = SceneStateManager()
    ssm._persistence = None
    return store, npc_dict, scene_state, orch, me, ssm


def test_cross_location_intent_continuity() -> None:
    """Сквозной переход d3_inn -> d3_mid -> d3_market: намерение непрерывно,
    старый интент очищается на каждой границе, новый строится от актуальной
    позиции, дублей и переэмиссий без перемещения нет, цель достигнута."""
    store, npc_dict, scene_state, orch, me, ssm = _build_world()
    events = []  # (tick, событие) — только реальные изменения состояния
    caps = BodyCapabilities(movement_speed=2.0, can_jump=False)
    transfers = []  # (tick, куда)

    with patch("app.services.spatial.spatial_factory.SpatialFactory", _FakeFactory):
        for tick in range(1, 81):
            scene_state["tick"] = tick
            cur_loc = scene_state["location_id"]
            entry = scene_state["npc_positions"].get(NPC_ID)
            assert entry is not None, f"тик {tick}: NPC потерян из npc_positions"

            # Инвариант дублей: ровно одна запись NPC
            assert sum(1 for k in scene_state["npc_positions"] if k == NPC_ID) == 1

            # Инвариант очистки (FIX-6g/FIX-EC-2): стоящий в двери/очереди не несёт интент
            if (scene_state.get("boundary_dwell") or {}).get(NPC_ID):
                assert "intent" not in entry, f"тик {tick}: интент не очищен при постановке в двери"

            # Генератор намерений (модель LifeEngine): от АКТУАЛЬНОЙ позиции.
            # C2-правка спецификации: intent живёт ДО достижения финального УЗЛА —
            # цель может лежать ВНУТРИ целевой локации (последний лег gate_in→stall).
            _final_node = TARGET_NODE.split(":")[-1]
            _at_final = scene_state["location_id"] == TARGET_LOCATION and str(
                entry.get("position") or ""
            ).endswith(_final_node)
            if not _at_final:
                intent = MacroMovementGoal(
                    actor_id=NPC_ID,
                    target_node_id=TARGET_NODE,
                    from_node_id=entry.get("position", ""),
                    location_id=TARGET_LOCATION,
                    reason="schedule:haggling+relocation",
                    domain=IntentDomain.SURVIVAL,
                    priority=0.9,
                    body_capabilities=caps,
                )
                events.append(
                    (tick, f"INTENT from={entry.get('position')!r} loc={entry.get('location_id', cur_loc)}")
                )
                entry["intent"] = "move"
                entry["intent_target"] = TARGET_NODE

                me.set_spatial_service(_SERVICES[cur_loc])
                changes = me.process_intents(
                    [intent],
                    tick=tick,
                    npc_positions=scene_state["npc_positions"],
                    campaign_id="test",
                    scene_state=scene_state,
                )
                if changes:
                    ssm.apply_changes("test", changes, scene_state)
                    for ch in changes:
                        if ch.field == "position":
                            events.append((tick, f"MOVE position={ch.value!r} cause={ch.cause!r}"))

            # Продвижение транзитов (реальное)
            TraversalExecutionSystem.advance(
                scene_state, tick, spatial_service=_SERVICES.get(scene_state.get("location_id", ""))
            )

            # S186-перенос (реальный): фаза 1 — изъятие в очередь целевой локации.
            # C2-правка спецификации: после изъятия — эмуляция ленты тиков
            # (штатная материализация S186_INJECT, _run_core_phases:909):
            # позиция с чужим префиксом → восстановление (центральный узел),
            # local_position → снап к узлу целевой сцены.
            ctx = SimpleNamespace(
                scene_state=scene_state,
                tick_number=tick,
                all_npcs_raw=[npc_dict],
                campaign_id="test",
                npc_services=None,
            )
            orch._resolve_cross_location_transfers(ctx)
            if NPC_ID not in scene_state["npc_positions"]:
                for _p_loc, _q in list(getattr(orch, "_pending_transfers", {}).items()):
                    if NPC_ID in _q:
                        _injected = dict(_q.pop(NPC_ID))
                        _inj_pos = str(_injected.get("position") or "")
                        if not _inj_pos.startswith(f"{_p_loc}:"):
                            _snap = getattr(_SERVICES[_p_loc], "get_central_node", lambda: None)()
                        else:
                            _snap = _SERVICES[_p_loc].get_node(_inj_pos.split(":")[-1]) or _SERVICES[_p_loc].get_node(_inj_pos)
                        if _snap is not None:
                            _inj_nid = str(getattr(_snap, "node_id", "") or "")
                            if _inj_nid and ":" not in _inj_nid:
                                _inj_nid = f"{_p_loc}:{_inj_nid}"
                            _injected["position"] = _inj_nid or _inj_pos
                            _injected["local_position"] = {
                                "x": float(getattr(_snap, "x", 0.0)),
                                "y": float(getattr(_snap, "y", 0.0)),
                                "z": 0.0,
                            }
                        _injected["location_id"] = _p_loc
                        scene_state["location_id"] = _p_loc
                        scene_state["npc_positions"][NPC_ID] = _injected
                        transfers.append((tick, _p_loc))
                        events.append((tick, f"TRANSFER -> {_p_loc}"))
                        break

            # Финал
            entry2 = scene_state["npc_positions"].get(NPC_ID)
            if (
                entry2 is not None
                and scene_state["location_id"] == TARGET_LOCATION
                and str(entry2.get("position") or "").endswith(_final_node)
            ):
                events.append((tick, "REACHED_TARGET"))
                break

    # ── Проверки последовательности (по ТЗ Дефекта №3) ──
    timeline = "\n".join(f"  t{t:3}: {e}" for t, e in events)

    # 1-2. Два перехода: первый в промежуточную, второй в цель
    assert len(transfers) == 2, f"ожидались 2 перехода, было {len(transfers)}:\n{timeline}"
    assert transfers[0][1] == "d3_mid", f"первый переход — в промежуточную, был: {transfers[0]}\n{timeline}"
    assert transfers[1][1] == "d3_market", f"второй переход — в цель, был: {transfers[1]}\n{timeline}"

    # 3. Между переходами было РЕАЛЬНОЕ перемещение (нет переэмиссии без движения)
    moves_between = [e for t, e in events if transfers[0][0] < t < transfers[1][0] and e.startswith("MOVE")]
    assert moves_between, f"между переходами нет движения (переэмиссия без перемещения):\n{timeline}"

    # 4. Новый интент после первого перехода — от АКТУАЛЬНОЙ позиции (в d3_mid)
    intents_after_first = [
        e for t, e in events if t > transfers[0][0] and e.startswith("INTENT")
    ]
    assert intents_after_first, f"после первого перехода нет нового интента:\n{timeline}"
    first_new_intent = intents_after_first[0]
    assert "loc=d3_mid" in first_new_intent, (
        f"новый интент должен строиться от актуальной локации d3_mid: {first_new_intent}\n{timeline}"
    )

    # 5. Цель достигнута, позиция соответствует рынку, NPC один и с целью
    assert events[-1][1] == "REACHED_TARGET", f"цель не достигнута:\n{timeline}"
    entry = scene_state["npc_positions"][NPC_ID]
    assert str(entry["position"]).endswith("stall"), f"финальная позиция {entry['position']!r} != stall\n{timeline}"
    assert npc_dict.get("location_id") == TARGET_LOCATION, (
        f"npc_dict не перенесён: {npc_dict.get('location_id')}"
    )
    assert scene_state["location_id"] == TARGET_LOCATION
