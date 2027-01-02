"""
path: /project/backend/app/services/phases/simulation.py
Назначение: Инкапсуляция логики Фазы 0 (LifeEngine, MovementEngine, Traversals).
Зависимости: app.services.npc.life_engine, app.services.spatial.movement_engine
Основные сущности: run_phase_0_simulation
"""

from __future__ import annotations

import logging
from typing import Any, Dict

logger = logging.getLogger(__name__)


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


def run_phase_0_simulation(ctx: Any, orchestrator: Any) -> None:
    logger.debug(f"[DIAG_SIM_RUN] ENTER for tick={ctx.tick_number}")
    """LifeEngine: need-driven, schedule, random events. Чистый Python.

    Применяет изменения сразу — phase 5 (Decision) должен видеть свежий state.
    Передаёт TransitTracker в MovementEngine для регистрации новых путей.
    """
    from app.services.tick_utils import get_npc_runtime_path

    engine = orchestrator._get_life_engine()
    runtime_path = get_npc_runtime_path(ctx.campaign_id)
    _trav_keys = sorted(ctx.scene_state.get("active_traversals", {}).keys())
    _pos_keys = sorted(ctx.scene_state.get("npc_positions", {}).keys())
    logger.debug(f"[NPC_SET] tick={ctx.tick_number} traversals={_trav_keys} positions={_pos_keys}")

    # ADR-048: Авторитетный SpatialService берется из единого резолвера
    _spatial_svc = orchestrator._resolve_spatial_service(ctx)
    if _spatial_svc:
        engine.set_spatial_service(_spatial_svc)
    # Phase D Э-3: персональное знание для frontier-выбора exploration
    # (зеркало set_epistemic_store movement_engine:133 — один store на контур)
    engine.set_epistemic_store(getattr(orchestrator, "_epistemic_store", None))  # noqa: ENIGMA002

    # DRF: Инъекция единой причинной шины в LifeEngine
    engine.set_claim_bus(ctx.drf_bus)
    logger.debug(f"[DRF_BIND_LIFE] bus_id={id(ctx.drf_bus)}")
    changes, life_intents = engine.tick(ctx.campaign_id, ctx.scene_state, runtime_path=runtime_path)
    logger.debug(
        f"[GATE_A] tick={ctx.tick_number} life_intents={len(life_intents)} cognitive_changes={len(changes or [])}"
    )
    ctx.scene_changes = changes or []
    # Заполняем полные стейты для фаз 3-6, 10 (Устав §3.1)
    ctx.npc_states = engine.get_npc_states(ctx.campaign_id) or []
    # ADR-002: Единый мутатор работает с all_npcs_raw. В idle-пути это те же данные, что и npc_states
    # ADR-030: Сохраняем аватара игрока, если он был передан в контексте (от GameLoop),
    # так как LifeEngine не кэширует аватара.
    if ctx.npc_states:
        _player_entry = next((n for n in (ctx.all_npcs_raw or []) if n.get("npc_id") == "player"), None)
        ctx.all_npcs_raw = ctx.npc_states
        if _player_entry:
            ctx.all_npcs_raw = [n for n in ctx.all_npcs_raw if n.get("npc_id") != "player"]
            ctx.all_npcs_raw.append(_player_entry)
    else:
        ctx.all_npcs_raw = ctx.npc_states or []
    if changes and orchestrator._scene_manager:
        orchestrator._apply_with_shadow_observation(ctx, changes, phase_label="IDLE_COGNITIVE")
        logger.debug(f"[TICK_ORCH] Фаза 0: {len(changes)} cognitive changes от LifeEngine")

    # Living Activity (шаги 2+4): продюсер желаний + конвертер деятельностей
    # ВНУТРИ Фазы 0, ДО Гейта① — MOVE-шаги деятельностей едут существующим
    # рельсом; цель конфликта решает арбитр, не шум скоринга (В4).
    orchestrator._update_npc_desires(ctx)
    # ADR-O-391 (WORK, S256): ORDER→SERVE — материализация деятельности
    # продавца из заказа (рождён Фазой 6 прошлого тика). Шов внутри Фазы 0
    # (L-W7: второго pipeline нет). OFF = no-op без вычислений (L-W5).
    from app.services.economy.work_orders import run_work_orders_pass

    run_work_orders_pass(ctx, orchestrator)
    from app.services.npc.activity_lifecycle_service import run_activity_lifecycle

    _activity_goals = run_activity_lifecycle(ctx, orchestrator)
    if _activity_goals:
        # S267 (L5): деятельность потребности вытесняет schedule-движение
        # того же NPC (потребность > расписание, закон L5; need-intent
        # уже несёт 0.8 > 0.6 — life_engine:1198). Activity-goals ВПЕРЕДИ
        # schedule-интенцов; дубликаты schedule-целей того же актора
        # не перекрывают деятельность.
        # SPATIAL-KNOWLEDGE-01 / SHADOW-RELOCATION (мандат): фильтр обязан
        # выбрасывать только КОНФЛИКТУЮЩИЕ schedule-инты (та же целевая
        # локация). Cross-loc relocation (target в другой локации —
        # schedule:guarding_gate → city_gate при activity.home=tavern) —
        # НЕ дубликат: проглатывание замыкало NPC в таверне навсегда
        # (forensic RCB: intent рождён LifeEngine и умирал здесь).
        _activity_actors = {g.actor_id for g in _activity_goals}
        _activity_loc_by_actor = {
            g.actor_id: str(getattr(g, "location_id", "") or "").split(":")[0]  # noqa: ENIGMA002
            for g in _activity_goals
        }
        life_intents = list(_activity_goals) + [
            _i
            for _i in (life_intents or [])
            if getattr(_i, "actor_id", "") not in _activity_actors  # noqa: ENIGMA002
            or str(getattr(_i, "location_id", "") or "").split(":")[0]  # noqa: ENIGMA002
            != _activity_loc_by_actor.get(getattr(_i, "actor_id", ""), "")  # noqa: ENIGMA002
        ]


    # ADR-049: LifeEngine De-godification. Замыкание контура локомоции.
    # Намерения расписания обрабатываются через MovementEngine, порождая TraversalState.
    if life_intents:
        # S203.2 (Stage 2A, ADR-O-363): ГЕЙТ ① — арбитраж LifeEngine-кандидатов
        # ДО MovementEngine. Один арбитр, два invocation points (Гейт ② —
        # movement_bridge). Read-only: реестр не пишется; commit — только mirror
        # при материализации. LOG_ONLY (enforce=True всегда) → фильтр —
        # тождество, поведение байтово прежнее; телеметрия [ARBITER_REJECT].
        from app.services.action.commitment_arbiter import CommitmentArbiter

        life_intents = [
            _i
            for _i in life_intents
            # S203.4: enforce_for_intent — вердикт + исполнение INTERRUPT
            if CommitmentArbiter.enforce_for_intent(ctx.scene_state, _i, ctx.tick_number)
        ]
        # ── Н-18/EXP-01 (санкция Мастера, ограниченный эксперимент) ──
        # Согласование решения хаба с деятельностью. Точка = Гейт①:
        # единственное место гейтинга LifeEngine-интентов ДО исполнения
        # (трассировка Этапа A: merge-point слишком позден — traversal
        # уже создан). Фильтр ТОЛЬКО reason="schedule:*" (need_driven/
        # еда защищены — прецедент reason-проверки SLEEP_GUARD
        # pipeline_runner:150) для NPC, чьё ПЕРСИСТЕНТНОЕ решение
        # прошлого тика (StateDeltas.intent → npc-dict 'intent',
        # pipeline:1118) = observe И внимание живо (attention_states:
        # evidence ≥ порога−гистерезиса, фаза ≠ lost). Возврат
        # естественный: E затухает → хаб меняет решение → фильтр
        # отпускает → расписание (свежая эмиссия каждый тик)
        # восстанавливается без TTL (ответ на риск №4). Flag default
        # OFF = поведение байтово прежнее; откат = снятие флага.
        import os as _os_n18  # noqa: PLC0415 — экспериментальный гейт

        if _os_n18.environ.get("N18_EXP", "").strip().lower() in ("1", "true", "yes"):
            _att_map = ctx.scene_state.get("attention_states") or {}
            # этап 2 / п-1 (санкция): приоритет ram-канона сцены (npc_intents
            # — single-writer проекция ssot-решений текущего тика) над
            # life-кэш-проекцией (adr-117), не получающей intent-обновлений.
            # контрфакт-зонд v4: фильтр слеп на источнике прода. fallback на
            # кэш сохранён (канон наполняется с первого тика моста). семантика
            # предиката не изменена (тот же ==observe, порог, фазы).
            _ssot_intents = ctx.scene_state.get("npc_intents") or {}
            _intents_by_id = {
                (n.get("npc_id") or n.get("id")): str(n.get("intent", "")).lower()
                for n in (ctx.all_npcs_raw or [])
                if isinstance(n, dict)
            }
            _intents_by_id.update(_ssot_intents)
            _dropped = 0
            _kept = []
            for _i in life_intents:
                _aid = getattr(_i, "actor_id", "")  # noqa: ENIGMA002
                _reason = str(getattr(_i, "reason", "") or "")  # noqa: ENIGMA002
                if _reason.startswith("schedule") and _intents_by_id.get(_aid) == "observe":
                    _pair = (_att_map.get(_aid) or {}).get("player") or {}
                    _e = float(_pair.get("approach_evidence", 0.0) or 0.0)
                    _phase = _pair.get("phase", "")
                    if (
                        _e >= 0.45  # порог−гистерезис: зона удержания
                        and _phase in ("oriented", "approaching", "near")
                    ):
                        _dropped += 1
                        continue  # NPC решил наблюдать — рутина ждёт
                _kept.append(_i)
            if _dropped:
                logger.info(
                    f"[N18_EXP] tick={ctx.tick_number} suppressed={_dropped} "
                    f"schedule intents (hub=observe, attention fresh)"
                )
            life_intents = _kept
        # D3-FIX: резолв target_intent для life-интентов. Раньше резолв жил
        # только в Гейте ② (movement_bridge) — интенты LifeEngine с семантической
        # целью (random:wanders_to_bar) доходили до движка с пустым target_node_id:
        # 93 SILENT_DROP/прогон, «намерение без исполнения» каждый тик.
        # Арбитраж уже выполнен выше (Гейт ①); здесь только адрес.
        if _spatial_svc and life_intents:
            from app.services.phases.movement_bridge import resolve_target_intent
            from app.services.spatial.spatial_target_resolver import SpatialTargetResolver

            _resolver = SpatialTargetResolver(_spatial_svc)
            _npc_pos = ctx.scene_state.get("npc_positions", {})
            _resolved_life: list = []
            for _i in life_intents:
                if getattr(_i, "target_intent", None):
                    _res = resolve_target_intent(_i, _resolver, _npc_pos)
                    if _res[0] is None:
                        logger.warning(
                            f"[GATE_1_TARGET] npc={getattr(_i, 'actor_id', '?')} "
                            f"target_intent unresolved: {_res[1].resolution_reason} — дроп"
                        )
                        continue
                    _resolved_life.append(_res[0])
                else:
                    _resolved_life.append(_i)
            life_intents = _resolved_life

        # DRF: Претензии уже собраны напрямую в ctx.claim_field через Side-Channel Bus
        from app.services.spatial.movement_engine import MovementEngine

        _loc_id = ctx.scene_state.get("location_id", "")
        if _loc_id and _spatial_svc:
            me = MovementEngine()
            me.set_spatial_service(_spatial_svc)
            # Phase C: персональные знания для PERSONAL_ROUTE GATE
            me.set_epistemic_store(getattr(orchestrator, "_epistemic_store", None))  # noqa: ENIGMA002
            spatial_changes = me.process_intents(
                life_intents,
                tick=ctx.tick_number,
                npc_positions=ctx.scene_state.get("npc_positions", {}),
                campaign_id=ctx.campaign_id,
                scene_state=ctx.scene_state,
                # Шаг 1.2: истощение/травмы замедляют (SSOT body_state)
                npc_bodies=_npc_bodies_map(ctx.all_npcs_raw),
            )
            logger.debug(
                f"[GATE_B2] tick={ctx.tick_number} spatial_changes={len(spatial_changes or [])} from_intents={len(life_intents)}"
            )
            if spatial_changes and orchestrator._scene_manager:
                orchestrator._apply_with_shadow_observation(ctx, spatial_changes, phase_label="IDLE_SPATIAL")
                logger.info(
                    f"[TICK_ORCH] Фаза 0: {len(spatial_changes)} spatial changes from {len(life_intents)} LifeEngine intents"
                )

    # ADR-019: Фаза 0.75 — Authoritative Traversal Lifecycle.
    # Бэкенд не интерполирует пиксели, но владеет жизненным циклом перемещения.
    orchestrator._process_traversals(ctx)

    # ETKE CONTINUOUS — ДЕМОНТИРОВАН (ADR-O-458, вердикт Мастера «ETKE Cleanup»):
    # производитель DriveVector никогда не существовал, ветка движения была
    # недостижима; единственный живой эффект (тормоз velocity→(0,0)) покрывается
    # дефолтом носителя (канон читателей tick_utils:151, world_snapshot_builder:324;
    # проекция Step A — life_engine:664–687). Формулы сохранены в досье
    # docs/audits/ADR-O-458_ETKE_DEPENDENCY_MAP.md §3 для этапа 3 (Locomotion).
