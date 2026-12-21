"""
Debug API Routes (F1-T03)
Agent Health Dashboard + VRAM/logs
"""

import time
from typing import Any

from app.core.loud_getattr import loud_getattr as _lg_la
from app.services.error_interpreter import get_error_interpreter
from app.services.llm.provider_manager import get_model_pool
from app.services.vram_monitor import get_vram_monitor
from fastapi import APIRouter, Request

router = APIRouter(prefix="/debug", tags=["debug"])


@router.get("/positions/{campaign_id}")
def debug_positions(campaign_id: str, request: Request, location_id: str = "") -> dict[str, Any]:
    """DIAG (D-ИГРА-1): живой срез npc_positions сцены — игрок и NPC.

    Измерительный зонд для боевых проверок: ловит рассинхрон визуальных
    и бэкендовских позиций. Читает через game_loop.scene_manager —
    настоящий менеджер с persistence (модульный синглтон в тике не
    участвует и показывает замороженный спавн). Не для прод-UI."""
    _gl = _lg_la(_lg_la(request, "app", None), "state", None) if request is not None else None  # noqa: ENIGMA001  # None = валидное отсутствие данных, не failure
    _gl = _lg_la(_gl, "game_loop", None) if _gl is not None else None  # noqa: ENIGMA001  # None = валидное отсутствие данных, не failure
    _mgr = _lg_la(_gl, "scene_manager", None)
    if _mgr is None:
        from app.services.scene_state_manager import get_scene_state_manager

        _mgr = get_scene_state_manager()
    _loc = location_id or _mgr.find_starting_location(campaign_id)
    _scene = _mgr.get_scene_state(campaign_id, _loc) or {}
    _pos = _scene.get("npc_positions", {})
    _tick_scenes = _lg_la(_mgr, "_tick_scenes", None) or {}
    _tick_snapshot: dict[str, Any] = {}
    for _tick_loc, _tick_scene in _tick_scenes.items():
        if not isinstance(_tick_scene, dict):
            continue
        _tick_snapshot[_tick_loc] = {
            _npc_id: {
                "local_position": (_e.get("local_position") if isinstance(_e, dict) else None),  # noqa: ENIGMA001  # None = валидное отсутствие данных, не failure
                "position": (_e.get("position") if isinstance(_e, dict) else None),  # noqa: ENIGMA001  # None = валидное отсутствие данных, не failure
            }
            for _npc_id, _e in (_tick_scene.get("npc_positions", {}) or {}).items()
        }
    return {
        "campaign_id": campaign_id,
        "location_id": _loc,
        "tick": _scene.get("tick"),
        "positions": {
            _npc_id: {
                "local_position": (_entry.get("local_position") if isinstance(_entry, dict) else None),  # noqa: ENIGMA001  # None = валидное отсутствие данных, не failure
                "position": (_entry.get("position") if isinstance(_entry, dict) else None),  # noqa: ENIGMA001  # None = валидное отсутствие данных, не failure
                "location_id": (_entry.get("location_id") if isinstance(_entry, dict) else None),  # noqa: ENIGMA001  # None = валидное отсутствие данных, не failure
            }
            for _npc_id, _entry in _pos.items()
        },
        "tick_scenes": _tick_snapshot,
    }


@router.get("/npc-states/{campaign_id}")
def debug_npc_states(campaign_id: str) -> dict[str, Any]:
    """DIAG (D-ИГРА-1): живой срез npc_states из LifeEngine — позиция и тело."""
    from app.services.npc.life_engine import get_life_engine

    _le = get_life_engine()
    _states = _le.get_npc_states(campaign_id) or []
    _out = []
    for _n in _states:
        if not isinstance(_n, dict):
            continue
        _bs = _n.get("body_state") or {}
        _out.append(
            {
                "npc_id": _n.get("npc_id") or _n.get("id"),
                "local_position": _n.get("local_position"),
                "location_id": _n.get("location_id"),
                "current_hp": _bs.get("current_hp"),
                "pain": _bs.get("pain"),
                "blood_loss": _bs.get("blood_loss"),
                "consciousness": _bs.get("consciousness"),
                "life_status": _bs.get("life_status"),
                "injuries": _bs.get("injuries"),
                "statuses": _bs.get("statuses"),
            }
        )
    return {"campaign_id": campaign_id, "count": len(_out), "npcs": _out}


@router.get("/health/agents")
async def agent_health_dashboard() -> dict[str, Any]:
    """Per-agent status for dashboard (model/VRAM/last_error)."""
    pool = get_model_pool()
    status = await pool.get_status()
    errors = get_error_interpreter().analyze_recent_errors()

    # Agent-specific (mock for now, extend from orchestrator/agents)
    active_model = status.get("active_model", "none")
    has_model = status.get("has_active_model", False)
    agents_status = {
        "dm": {"model": active_model, "ready": has_model},
        "rules": {"model": active_model, "ready": has_model},
        "npc": {"model": active_model, "ready": has_model},
        "world": {"model": active_model, "ready": has_model},
        "memory": {"model": active_model, "ready": has_model},
    }

    return {
        "timestamp": time.time(),
        "vram": status.get("current_vram_mb", 0),
        "agents": agents_status,
        "recent_errors": errors,
        "logs_tail": get_error_interpreter().get_recent_logs(20),
    }


@router.get("/vram")
async def vram_status() -> Any:
    """Real-time VRAM (F1-T02)."""
    monitor = get_vram_monitor()
    return await monitor.get_dashboard()


@router.get("/logs-tail")
async def logs_tail(lines: int = 50) -> dict[str, Any]:
    """Tail of JSONL logs."""
    interpreter = get_error_interpreter()
    return {"logs": interpreter.get_recent_logs(lines)}


@router.get("/reset-errors/{model_key}")
async def reset_model_errors(model_key: str) -> dict[str, Any]:
    """Reset error_count for model (dev tool)."""
    pool = get_model_pool()
    if pool.active_model_key == model_key and pool.active_model:
        pool.active_model.reset_errors()
        return {"status": "ok", "model": model_key}
    return {"status": "error", "model": model_key}


@router.get("/npc/{npc_id}/causal_ledger")
async def get_npc_causal_ledger(npc_id: str, campaign_id: str, request: Request) -> dict[str, Any]:
    """
    God Mode: просмотр CausalLedger NPC.
    Показывает полную цепочку причинно-следственных связей —
    почему NPC имеет текущее состояние, роль, уровень стресса.
    """
    from app.services.game_loop_accessor import get_game_loop

    loop = get_game_loop(request)
    all_npcs = loop._load_npcs_with_runtime(campaign_id)

    for npc_dict in all_npcs:
        if npc_dict.get("id") == npc_id:
            ledger_raw = npc_dict.get("causal_ledger", [])
            drives_raw = npc_dict.get("temporary_drives", [])
            return {
                "npc_id": npc_id,
                "current_role": npc_dict.get("current_role", "unknown"),
                "stress": npc_dict.get("psyche", {}).get("stress", 0),
                "will_state": npc_dict.get("psyche", {}).get("state", "free"),
                "temporary_drives": drives_raw,
                "ledger": ledger_raw,
                "ledger_size": len(ledger_raw),
            }

    return {"error": f"NPC '{npc_id}' not found in campaign '{campaign_id}'"}


@router.post("/reset-relationships/{campaign_id}")
async def reset_campaign_relationships(request: Request, campaign_id: str) -> dict[str, Any]:
    """Миграция: сброс relationships после бага #7 (дублирование дельт).

    AUDIT #1: прежний код импортировал несуществующий модуль game_loop
    и звал аксессор без Request -> 500 на любой вызов.
    Выровнено по образцу get_npc_causal_ledger (:74-76).
    """
    from app.services.game_loop_accessor import get_game_loop

    loop = get_game_loop(request)
    if not loop or not loop.memory_manager:
        return {"status": "error", "message": "GameLoop not initialized"}
    count = loop.memory_manager._relationships.reset_campaign(campaign_id)
    return {"status": "ok", "campaign_id": campaign_id, "reset_count": count}
