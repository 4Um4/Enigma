# path: backend/app/services/world/tick_world_reconciler.py
# Назначение: Ф4-shadow WORLD-CENTRIC — read-only сверка «сцена vs мир» в конце тика.
#   Вердикт Мастера 2026-12-27 (п.1): время — единственное мировое состояние,
#   TemporalEngine — владелец; shadow-сверка не меняет поведение тика, только
#   логирует расхождения (CDS-наблюдаемость до Ф5-enforcement).
# Зависимости: app.services.world.world_state.WorldStateStore
# Основные сущности: reconcile_tick_world, ShadowDiscrepancy

# TODO: временная заглушка shadow-логирования
# будет удалено после: Ф5-enforcement — время станет авторитетом мира,
# сценическая копия перестанет существовать как самостоятельная запись

import logging
from dataclasses import dataclass
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)

# Расхождение времени меньше этого допуска — джиттер округления, не дрейф
_TIME_TOLERANCE_SECONDS = 1.0


@dataclass(frozen=True)
class ShadowDiscrepancy:
    """Одно расхождение сцены против мира (read-only наблюдение)."""

    kind: str  # "time" | "position_missing_in_scene" | "position_missing_in_world"
    detail: str


def reconcile_tick_world(
    campaign_id: str,
    scene_state: Dict[str, Any],
    world_store: Optional[Any],
    tick_number: int,
) -> List[ShadowDiscrepancy]:
    """Ф4-shadow: сверяет сценические копии времени/позиций с WorldStateStore.

    Read-only: ни сцену, ни мир не мутирует. Расхождения — CDS-лог
    (logger.warning) + возвращаемый список. Вызывается в конце тика
    (после commit_staged, до unlock_tick) — под гварды ADR-O-407.

    Контракт WorldStateStore: load(campaign_id) -> dict с ключами
    world_time.game_time_seconds / agent_states (world_state.py:45-82).

    Ограничения (вердикт п.6): attention_states/npc_intents сверке не
    подлежат — их производность не доказана (Ф5 NO-GO для них).
    """
    discrepancies: List[ShadowDiscrepancy] = []
    if world_store is None:
        return discrepancies

    try:
        world: Dict[str, Any] = world_store.load(campaign_id)
    except Exception as e:  # noqa: ENIGMA001 — shadow не роняет тик
        logger.debug(f"[WORLD_SHADOW] world load failed: {e}")
        return discrepancies

    _wt = world.get("world_time") or {}
    _world_time = _wt.get("game_time_seconds")
    _scene_time = scene_state.get("game_time_seconds")

    if isinstance(_world_time, (int, float)) and isinstance(_scene_time, (int, float)):
        if abs(float(_scene_time) - float(_world_time)) > _TIME_TOLERANCE_SECONDS:
            discrepancies.append(
                ShadowDiscrepancy(
                    kind="time",
                    detail=(
                        f"scene game_time_seconds={_scene_time} != world "
                        f"{_world_time} (tick={tick_number}) — дрейф времени сцены"
                    ),
                )
            )

    discrepancies.extend(_reconcile_positions(scene_state, world))

    for d in discrepancies:
        logger.warning(f"[WORLD_SHADOW] {d.kind}: {d.detail}")
    return discrepancies


def _reconcile_positions(
    scene_state: Dict[str, Any],
    world: Dict[str, Any],
) -> List[ShadowDiscrepancy]:
    """Покрытие позиций: NPC в мире без сценической записи (и наоборот)."""
    discrepancies: List[ShadowDiscrepancy] = []
    world_agents = world.get("agent_states") or {}
    scene_positions = scene_state.get("npc_positions") or {}
    scene_ids = set(str(k) for k in scene_positions.keys())
    world_ids = set(str(k) for k in world_agents.keys())

    for _missing in sorted(world_ids - scene_ids):
        discrepancies.append(
            ShadowDiscrepancy(
                kind="position_missing_in_scene",
                detail=f"NPC {_missing} есть в мире, отсутствует в npc_positions сцены",
            )
        )
    for _extra in sorted(scene_ids - world_ids):
        if _extra == "player":
            continue  # игрок не агент мира (PLAYER-STUB LAW)
        discrepancies.append(
            ShadowDiscrepancy(
                kind="position_missing_in_world",
                detail=f"NPC {_extra} в npc_positions сцены, в мире не зарегистрирован",
            )
        )
    return discrepancies
