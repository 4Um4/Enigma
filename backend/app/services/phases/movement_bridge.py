# -*- coding: utf-8 -*-
"""
Phases/Movement Bridge — Изоляция Block 5 (Movement Bridge).

path: backend/app/services/phases/movement_bridge.py
Назначение: Каузальный мост: когнитивные решения → пространственное движение.
Зависимости: app.services.spatial.movement_engine, app.domain.movement
Основные сущности: process_movement_intents
"""

import logging
from typing import Any, Dict, List

from app.core.loud_getattr import loud_getattr as _lg_la

logger = logging.getLogger(__name__)

# S268-Ф1b: de-dup store для UNRESOLVED-warnings (модульный уровень —
# функция process_movement_intents не является методом, обращение к
# self здесь вызывало NameError: name 'self' is not defined).
_RESOLUTION_FAIL_SEEN: Dict[str, int] = {}

# K24a: TTL пина цели бегства (тики). Закрепляет выбранную «дальнюю зону»,
# пока угроза та же: без пина get_furthest(от угрозы) пересчитывается каждый
# тик и NPC мечется между зонами вслед за каждым шагом игрока.
FLEE_PIN_TTL_TICKS = 12


def _npc_bodies_map(all_npcs_raw: Any) -> Dict[str, Dict[str, Any]]:
    """Шаг 1.2: карта телесного состояния для планирования движения
    {npc_id: {energy, fatigue, injuries}} — SSOT body_state, read-only.
    None-поля → дефолты (свежее тело); форма травм — InjuryDTO asdict."""
    out: dict = {}
    for _npc in all_npcs_raw or []:
        if not isinstance(_npc, dict):
            continue
        _nid = str(_npc.get("npc_id") or _npc.get("id") or "")
        if not _nid:
            continue
        _bs = _npc.get("body_state") or {}
        if not isinstance(_bs, dict):
            continue
        out[_nid] = {
            "energy": _bs.get("energy", 100.0),
            "fatigue": _bs.get("fatigue", 0.0),
            "injuries": _bs.get("injuries", []),
        }
    return out


def resolve_target_intent(intent: Any, resolver: Any, npc_positions: Dict[str, Dict]) -> tuple:
    """D3-FIX: общий резолв target_intent в адрес движения (оба гейта).

    Раньше резолв жил только в Гейте ② — интенты LifeEngine с семантической
    целью (random:wanders_to_bar) доходили до MovementEngine с пустым
    target_node_id: 93 SILENT_DROP/прогон, «намерение без исполнения» каждый тик.

    Возвращает (result, resolved):
      (None, resolved)               — цель не разрешилась (дроп; лог — за вызывающим);
      (intent, resolved)             — NAV_NODE: intent.target_node_id заполнен;
      (LocalSteeringGoal, resolved)  — LOCAL_POSITION: микро-цель (LOD0).
    Арбитраж/пины/дедуп — ответственность вызывающего (различаются между гейтами).
    """
    from app.domain.spatial_target import SpatialResolutionMode, TargetResolutionStatus

    resolved = resolver.resolve(
        intent.target_intent,
        npc_positions=npc_positions,
        actor_id=intent.actor_id,
        location_id=getattr(intent, "location_id", None),
    )
    if resolved.resolution_status != TargetResolutionStatus.RESOLVED:
        return None, resolved
    if resolved.mode == SpatialResolutionMode.NAV_NODE:
        intent.target_node_id = resolved.anchor_node_id
        return intent, resolved
    if resolved.mode == SpatialResolutionMode.LOCAL_POSITION:
        if resolved.position is None:
            logger.error("[MOVEMENT_TARGET] RESOLVED LOCAL_POSITION without position")
            return None, resolved
        from app.domain.movement import LocalSteeringGoal

        return (
            LocalSteeringGoal(
                actor_id=intent.actor_id,
                local_target_xy=resolved.position,
                reason=intent.reason,
                priority=intent.priority,
            ),
            resolved,
        )
    return None, resolved


def process_movement_intents(movement_intents: List[Any], ctx: Any, orchestrator: Any) -> None:
    """Обрабатывает movement_intents через MovementEngine и применяет SceneChange.

    Мутирует ctx.scene_state через orchestrator._apply_with_shadow_observation.
    """
    _shared_ctx = getattr(ctx, "shared_context", None)
    if _shared_ctx is not None:
        # Досеивание pending — ТОЛЬКО в сцене, где физически есть игрок
        # (диагностика 2027-01-02: общая очередь съедалась первой локацией
        # итерации, micro_snap отбивался Atomic-Guard'ом чужой сцены torn-write).
        _player_in_scene = "player" in ((ctx.scene_state or {}).get("npc_positions") or {})
        _extra = getattr(_shared_ctx, "pending_movement_intents", None) if _player_in_scene else None
        if _extra:
            movement_intents = list(movement_intents) + list(_extra)
            _shared_ctx.pending_movement_intents = []
    if not movement_intents:
        return

    from app.domain.movement import LocalSteeringGoal
    from app.services.spatial.movement_engine import MovementEngine

    _merged_intents: List[Any] = []
    _per_npc: Dict[Any, List[Any]] = {}
    for i in movement_intents:
        _nid = getattr(i, "npc_id", None)  # noqa: ENIGMA002
        if _nid:
            _per_npc.setdefault(_nid, []).append(i)
        else:
            _merged_intents.append(i)

    for _nid, _intents in _per_npc.items():
        if len(_intents) > 1:
            _intents.sort(key=lambda x: isinstance(x, LocalSteeringGoal))
        _merged_intents.extend(_intents)

    _spatial_svc = orchestrator._resolve_spatial_service(ctx)
    if _spatial_svc:
        # ADR-O-330: Адаптер для SpatialTargetIntent (SA-2, SA-4, SA-5)
        from app.domain.movement import LocalSteeringGoal
        from app.domain.spatial_target import (  # K24a: типы для гистерезиса flee
            SpatialTargetIntent,
            SpatialTargetType,
        )
        from app.services.spatial.spatial_target_resolver import SpatialTargetResolver

        resolver = SpatialTargetResolver(_spatial_svc)
        _npc_positions = ctx.scene_state.get("npc_positions", {})
        _resolved_intents = []
        # S203.2 (Stage 2A, ADR-O-363): ГЕЙТ ② — тот же арбитр, что и в Гейте ①
        # (simulation.py). Микро-движение (LOCAL_POSITION/steering) не гейтится:
        # не создаёт обязательств (ADR-O-328). LOG_ONLY → тождество.
        from app.services.action.commitment_arbiter import CommitmentArbiter

        for intent in _merged_intents:
            if hasattr(intent, "target_intent") and intent.target_intent:
                # K24a: гистерезис цели бегства. Свежий пин переводит re-эмиссию
                # flee из REGION (пересчёт get_furthest) в ANCHOR того же узла.
                if (
                    _lg_la(intent, "reason", "") == "reactive:flee"
                    and _lg_la(intent.target_intent, "target_type", None) == SpatialTargetType.REGION
                ):
                    _pin_store = ctx.scene_state.setdefault("flee_pins", {})
                    _pin = _pin_store.get(intent.actor_id)
                    if (
                        _pin
                        and _pin.get("threat_id") == intent.target_intent.context_ref
                        and ctx.tick_number - int(_pin.get("tick", 0)) < FLEE_PIN_TTL_TICKS
                    ):
                        intent.target_intent = SpatialTargetIntent(
                            target_type=SpatialTargetType.ANCHOR,
                            target_id=_pin.get("node_id"),
                            reason="flee",
                            confidence=0.9,
                            context_ref=_pin.get("threat_id"),
                        )
                _result, resolved = resolve_target_intent(intent, resolver, _npc_positions)

                if _result is None:
                    # S268-Ф1b (endurance): de-dup warning — постоянный
                    # UNRESOLVED-интент (FLEE-петля) спамил лог каждый тик
                    # (8994 строки за прогон). Первый раз — WARNING с полным
                    # диагнозом; далее — раз в 100 повторов, чтобы тренд
                    # оставался наблюдаемым без затопления лога.
                    _dedup_key = f"{intent.actor_id}:{resolved.resolution_reason}"
                    _seen = _RESOLUTION_FAIL_SEEN
                    _count = _seen.get(_dedup_key, 0) + 1
                    _seen[_dedup_key] = _count
                    if _count == 1 or _count % 100 == 0:
                        logger.warning(
                            f"[MOVEMENT_BRIDGE] Target resolution failed for {intent.actor_id}: {resolved.resolution_reason} (repeat #{_count})"
                        )
                    if _count == 1:
                        _actor_pos = (_npc_positions or {}).get(intent.actor_id)
                        logger.warning(
                            f"[MOVEMENT_BRIDGE][DIAG_F1] actor={intent.actor_id} "
                            f"pos_entry={'MISSING' if _actor_pos is None else _actor_pos} "
                            f"positions_n={len(_npc_positions or {})}"
                        )
                    continue  # SA-4: Неразрешённая цель отбрасывается

                if _result is intent:
                    # NAV_NODE: макро-интент, target_node_id заполнен функцией.
                    # K24a: пин пишется только при свежем REGION-резолве;
                    # ANCHOR-проходы пин не продлевают (TTL тикает от первого).
                    if (
                        _lg_la(intent, "reason", "") == "reactive:flee"
                        and _lg_la(intent.target_intent, "target_type", None) == SpatialTargetType.REGION
                    ):
                        ctx.scene_state.setdefault("flee_pins", {})[intent.actor_id] = {
                            "node_id": resolved.anchor_node_id,
                            "threat_id": _lg_la(intent.target_intent, "context_ref", None),
                            "tick": ctx.tick_number,
                        }
                        logger.info(
                            f"[FLEE_PIN] npc={intent.actor_id} node={resolved.anchor_node_id} "
                            f"threat={intent.target_intent.context_ref} tick={ctx.tick_number}"
                        )
                    if CommitmentArbiter.enforce_for_intent(ctx.scene_state, intent, ctx.tick_number):
                        _resolved_intents.append(intent)
                    else:
                        logger.debug(f"[ARBITER_GATE_2] blocked npc={intent.actor_id} target={intent.target_node_id}")
                else:
                    # LOCAL_POSITION: микро-интент (LOD0) собран функцией; без арбитра (как было)
                    _resolved_intents.append(_result)
            else:
                # Гейт ②b: сквозные интенты без target_intent — гейт только
                # макро-подобные (с target_node_id); микро проходит свободно.
                _macro_target = getattr(intent, "target_node_id", None)  # noqa: ENIGMA002
                if _macro_target and not CommitmentArbiter.enforce_for_intent(ctx.scene_state, intent, ctx.tick_number):
                    logger.debug(
                        f"[ARBITER_GATE_2] blocked passthrough npc={getattr(intent, 'actor_id', '')}"  # noqa: ENIGMA002
                    )
                    continue
                _resolved_intents.append(intent)

        _merged_intents = _resolved_intents

        # Точная подводка «подойти к NPC» (диагностика 2027-01-02, проба Б PROBE-01):
        # микро-интент approach_exact добирает последние метры до local_position
        # цели. Пока жив макро-транзит актора (или macro в этой же партии — тогда
        # микро погибнет в арбитраже S139), микро возвращается в shared pending
        # и переживает тик; исполняется на первом тике после завершения транзита.
        # TODO: TTL-гвард от зависшего транзита (петля конечна: транзит конечен).
        from app.domain.movement import MacroMovementGoal

        _exact = next(
            (i for i in _merged_intents if getattr(i, "reason", "") == "player_action:approach_exact"),
            None,
        )
        if _exact is not None:
            _trav = (ctx.scene_state or {}).get("active_traversals", {}).get(_exact.actor_id)
            _has_macro = any(
                getattr(i, "actor_id", "") == _exact.actor_id and isinstance(i, MacroMovementGoal)
                for i in _merged_intents
            )
            if _has_macro or (isinstance(_trav, dict) and _trav.get("status") == "MOVING"):
                _merged_intents.remove(_exact)
                _shared_ctx = getattr(ctx, "shared_context", None)
                if _shared_ctx is not None and hasattr(_shared_ctx, "pending_movement_intents"):
                    _shared_ctx.pending_movement_intents.append(_exact)

        orchestrator._apply_drf_scoring_overlay(_merged_intents, ctx)
        me = MovementEngine()
        me.set_spatial_service(_spatial_svc)
        # Phase C: персональные знания для PERSONAL_ROUTE GATE
        me.set_epistemic_store(getattr(orchestrator, "_epistemic_store", None))  # noqa: ENIGMA002
        # Шаг 1.2: телесное состояние → планирование (истощение замедляет)
        _npc_bodies = _npc_bodies_map(getattr(ctx, "all_npcs_raw", None))
        spatial_changes = me.process_intents(
            _merged_intents,
            tick=ctx.tick_number,
            npc_positions=ctx.scene_state.get("npc_positions", {}),
            campaign_id=ctx.campaign_id,
            scene_state=ctx.scene_state,
            npc_bodies=_npc_bodies,
        )

        if spatial_changes and orchestrator._scene_manager:
            orchestrator._apply_with_shadow_observation(ctx, spatial_changes, phase_label="CAUSAL_BRIDGE")
    else:
        logger.error("[SPATIAL_AUTHORITY] SpatialService missing in Phase 5 (Movement Bridge)")
