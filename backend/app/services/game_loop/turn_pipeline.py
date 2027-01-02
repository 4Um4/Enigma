# path: backend/app/services/game_loop/turn_pipeline.py
"""
TurnPipeline — владелец фазовой машины player-turn (DEGOD Phase3-3A.3).

Отвечает на вопрос: «Как выполняется player turn?»
Фазы: init-context → avatar-load(DEATH-GATE) → scene-lock → DM+intent → NPC-orchestration → finalize(Rules/Avatar/R3).
Получает зависимости явными контрактами (DmPhaseDeps/NpcOrchDeps-фабрики — GameLoop) и DI-ссылками.
Не владеет: _background_tasks/_current_tick (GameLoop; доступ через провайдеры),
коммит результата (фасад), campaign lifecycle (HOLD).

Назначение: владелец фазовой машины player-turn (DEGOD Phase3-3A.3). Отвечает на вопрос «как выполняется player turn».
Зависимости: game_loop.pipeline_state, dm_phase, npc_orchestration, tick_context, phase_1_input, scene_init
Основные сущности: TurnPipeline, R3_DIRECT_MODE
"""

from __future__ import annotations

import asyncio
import logging
import time
from typing import Any, Optional, cast

from app.core.config import settings
from app.core.loud_getattr import loud_getattr as _lg_la
from app.domain.constants import BODY_PART_LEMMAS, BODY_REACH_M, WEAPON_REACH_M
from app.models.schemas import ChatTurnResponse
from app.services.game_loop.agent_runner import run_agent_safe
from app.services.game_loop.dm_phase import run_dm_phase
from app.services.game_loop.npc_orchestration import run_npc_orchestration
from app.services.game_loop.phase_1_input import (
    _lemmatize,
    build_intent_projection,
    project_intent_to_hub_event,
    publish_classified_player_event,
    resolve_player_intent,
)
from app.services.game_loop.pipeline_state import _PipelineState
from app.services.game_loop.scene_init import init_scene_state
from app.services.game_loop.tick_context import _TickContext
from app.services.state.context_builder import build_context
from app.services.tick_orchestrator import TickPlayerResultDTO

logger = logging.getLogger(__name__)

R3_DIRECT_MODE: bool = True


def _tool_in_topology(topo: dict, tool_reference: str) -> bool:
    """WV-3: точное (lower/lemma) совпадение tool с name/item_id любого слота.
    Семантическая подмена предмета запрещена (вердикт Q3)."""
    _want = {_lemmatize(tool_reference.lower()), tool_reference.lower()}
    for _slot_items in (topo.get("contents") or {}).values():
        for _it in _slot_items or []:
            _name = _it.get("name", "") if isinstance(_it, dict) else _lg_la(_it, "name", "")
            _iid = _it.get("item_id", "") if isinstance(_it, dict) else _lg_la(_it, "item_id", "")
            if _lemmatize(str(_name).lower()) in _want or str(_iid).lower() in _want:
                return True
    return False


def effective_reach_m(tool_reference: str | None) -> float:
    """WV: досягаемость = тело + reach предмета (SSOT dom.constants, Q1)."""
    if not tool_reference:
        return BODY_REACH_M
    return BODY_REACH_M + WEAPON_REACH_M.get(_lemmatize(tool_reference.lower()), 0.0)


class TurnPipeline:
    """Фазовая машина player-turn. Один вопрос: как выполняется ход игрока."""

    def __init__(
        self,
        *,
        memory_manager: Any,
        rel_store: Any,
        scene_manager: Any,
        avatar_service: Any,
        dm_orchestrator: Any,
        svc: Any,
        mvp_controller: Any,
        intent_compressor: Any,
        tick_orch: Any,
        character_service: Any,
        world_scheduler: Any,
        get_current_tick: Any,
        get_life_engine: Any,
        set_current_tick: Any,
        spawn_world_tick_task: Any,
        build_dm_phase_deps: Any,
        build_npc_orch_deps: Any,
        publish_spatial_context: Any = None,  # SPATIAL-UNIFICATION (B4)
    ) -> None:
        # Имена атрибутов = прежние self-имена => тела методов переезжают 1-в-1
        self.memory_manager = memory_manager
        self._rel_store = rel_store
        self.scene_manager = scene_manager
        self.avatar_service = avatar_service
        self.dm_orchestrator = dm_orchestrator
        self._svc = svc
        self.mvp_controller = mvp_controller
        self._intent_compressor = intent_compressor
        self._tick_orch = tick_orch
        self.character_service = character_service
        self.world_scheduler = world_scheduler
        self.get_current_tick = get_current_tick
        self._get_life_engine = get_life_engine
        self._set_current_tick = set_current_tick
        self._spawn_world_tick_task = spawn_world_tick_task
        self._build_dm_phase_deps = build_dm_phase_deps
        self._build_npc_orch_deps = build_npc_orch_deps
        self._publish_spatial_context = publish_spatial_context

    # ── B-провайдеры (GameLoop-owned) ──────────────────────────────────────

    def _sync_shared_context_with_scene(self, scene_state: dict, shared_context: Any) -> None:
        """Синхронизирует shared_context с заблокированным scene_state."""
        shared_context.scene_state = scene_state

        from app.services.spatial.spatial_query_service import SpatialQueryService

        shared_context.spatial_query = SpatialQueryService(
            npc_positions=scene_state.get("npc_positions", {}),
            scene_state=scene_state,
            tick_id=int(scene_state.get("tick", 0)),
        )
        if self._publish_spatial_context is not None:
            self._publish_spatial_context(shared_context)  # SPATIAL-UNIFICATION (B4)

        if hasattr(shared_context, "current_tick"):
            shared_context.current_tick = scene_state.get("tick", 0) + 1
        self._set_current_tick(scene_state.get("tick", 0) + 1)

    async def _finalize_pipeline_and_build_dm_frame(
        self,
        shared_context: Any,
        _ctx: Any,
        campaign_id: str,
        actions: list,
        _player_result: TickPlayerResultDTO,
    ) -> tuple[dict, dict]:
        """ФАЗА 7 (Rules) + ФАЗЫ 8-10 (R3 Frame) + Avatar Sync."""
        _state_observed_facts = getattr(_player_result, "observed_facts", [])  # noqa: ENIGMA002
        logger.debug(f"[DEBUG_GAME_LOOP] _state_observed_facts count={len(_state_observed_facts)}")

        from app.services.events.rules_subscriber import RulesSubscriber

        _action_type = shared_context.action_type or "player_interacts"
        _rules_action_type = self.dm_orchestrator._router.get_rules_action_type(_action_type)

        _rules_event = type(
            "Event",
            (),
            {
                "type": "player_attacks" if "attack" in _rules_action_type.lower() else "player_interacts",
                "payload": {"target_id": shared_context.player_target_id},
                "source": actions[0].player_name if actions else "player",
                "id": f"rules_{shared_context.current_tick}",
            },
        )()

        # Этап D-3 [ADR-O-449]: tick_number ниже — уже авторитетный shared_context.current_tick
        # (фасад get_current_tick, D-1); rules-ось RNG правки не требует.
        _rules_snapshot = {
            "all_npcs_raw": _ctx.all_npcs_raw or [],
            "tick_number": shared_context.current_tick or 0,
            "campaign_id": campaign_id,
            "relationship_store": self._rel_store,
            "raw_input": actions[0].action if actions else "",
        }

        # S-UE/D4 (мини-ADR, вариант A): Rules/экономика-гейт —
        # не-RESOLVED намерение не порождает rules-последствий
        # (чексы/экономика замкнуты): классификация action_type не
        # доверяется непонятому вводу. PLAYER_SPOKE/raw_input уже
        # опубликованы game_loop (если WV не подавил публикацию —
        # action_rejected не трогаем, другая семантика).
        # intent_readiness=None (легаси) — гейт не срабатывает.
        _ue_readiness = _lg_la(
            _lg_la(
                _lg_la(shared_context, "intent_resolution", None),
                "original_intent",
                None,
            ),
            "parameters",
            None,
        )
        _ue_readiness = _lg_la(_ue_readiness, "intent_readiness", None)
        _rules_delta = None
        if _ue_readiness and _ue_readiness != "RESOLVED":
            logger.warning(f"[UE-GATE-RULES] rules-последствия подавлены (intent_readiness={_ue_readiness})")
        else:
            _rules_sub = RulesSubscriber()
            _rules_delta = _rules_sub.handle(_rules_event, _rules_snapshot)

        # Priority 2 Commit 2: TRADE → create_order (shared mechanism)
        if _rules_delta and _rules_delta.trade_request:
            from app.services.economy.work_orders import create_order

            _tr = _rules_delta.trade_request
            _order_id = create_order(
                ctx=_ctx,
                buyer=_tr.get("buyer", "player"),
                good=_tr.get("good", ""),
                seller_ref=_tr.get("seller_ref", ""),
                orchestrator=self._tick_orch,
            )
            if _order_id:
                logger.info(f"[TRADE_ORDER] Created order {_order_id} for player (good={_tr.get('good')})")
            else:
                logger.warning(
                    f"[TRADE_ORDER] create_order returned None (good={_tr.get('good')}, seller={_tr.get('seller_ref')})"
                )

        rules_result = {"checks": _rules_delta.checks} if _rules_delta else {}
        logger.warning(f"[RULES] action_type={_action_type} → {_rules_action_type} (synchronous reducer)")

        _player_name = actions[0].player_name if actions else ""
        _avatar_state = self.avatar_service.load_state(campaign_id, _player_name)

        import copy

        _avatar_state_before = copy.deepcopy(_avatar_state) if _avatar_state else None  # noqa: ENIGMA001

        # Stage 0 Task 0.8: SSOT Economic. Прямая мутация аватара запрещена.
        # Дельта денег применяется через StateApplicator.apply_batch вместе с остальными NPC.
        if _rules_delta and _rules_delta.money_delta != 0.0:
            from app.models.delta_payloads import EconomicPayload
            from app.models.state_delta import DeltaDomain, StateDeltas

            _eco_delta = StateDeltas(
                npc_id="player",
                domain=DeltaDomain.ECONOMY,
                payload=EconomicPayload(money_delta=_rules_delta.money_delta),
            )
            _state_applicator = self._svc.get_state_applicator(campaign_id)
            _player_dict = next((n for n in _ctx.all_npcs_raw if n.get("npc_id") == "player"), None)
            if _player_dict and _state_applicator:
                _state_applicator.apply_batch([_eco_delta], _ctx.all_npcs_raw, campaign_id)
                logger.info(
                    f"[TRADE_FIX] Applied money_delta={_rules_delta.money_delta} to avatar via StateApplicator."
                )

        from dataclasses import asdict, is_dataclass

        if is_dataclass(_avatar_state) and not isinstance(_avatar_state, type):
            _avatar_dict = asdict(_avatar_state)
            _avatar_dict["npc_id"] = "player"
            _avatar_dict["id"] = "player"
            # 2.21 (D10): игрок в raw-ростре с локацией и координатой
            # (DEF-1 loc=None) — из SSOT npc_positions (узел уже с
            # fallback-регистрацией из scene_init).
            try:
                _scene_for_player = _lg_la(_ctx, "scene_state", None) or _lg_la(shared_context, "scene_state", None) or {}
                _player_node = (_scene_for_player.get("npc_positions", {}) or {}).get("player", {}) or {}
                if _scene_for_player.get("location_id"):
                    _avatar_dict.setdefault("location_id", _scene_for_player.get("location_id"))
                if _player_node.get("local_position"):
                    _avatar_dict["local_position"] = _player_node["local_position"]
            except Exception as _avatar_loc_err:
                # §1.2: синхронизация локации аватара не должна молчать (L4)
                logging.getLogger(__name__).warning(
                    "[SILENT-GATE] avatar location sync failed (%s) — аватар без локации из сцены",
                    _avatar_loc_err,
                )
            if hasattr(_ctx, "all_npcs_raw") and _ctx.all_npcs_raw is not None:
                _ctx.all_npcs_raw = [n for n in _ctx.all_npcs_raw if n.get("npc_id") != "player"]
                _ctx.all_npcs_raw.append(_avatar_dict)

        shared_context.npc_contexts = getattr(_player_result, "npc_contexts", []) or []  # noqa: ENIGMA002
        try:
            from app.services.scene.r3_direct_builder import build_r3_dm_frame

            npc_result = build_r3_dm_frame(shared_context, actions, rules_result) if R3_DIRECT_MODE else {}

            logger.debug(
                f"[TRAV_CHECK_P1_5] after_finalize_return: id={id(shared_context.scene_state)} traversals={list(shared_context.scene_state.get('active_traversals', {}).keys()) if shared_context.scene_state else 'NONE'}"
            )

            _updated_avatar_dict = next(
                (
                    n
                    for n in getattr(_ctx, "all_npcs_raw", [])  # noqa: ENIGMA002
                    if n.get("npc_id") == "player"
                ),
                None,
            )
            from app.models.npc_state import NPCState

            if _updated_avatar_dict and isinstance(_avatar_state, NPCState):
                # S208 (P0-B): GameLoop — оркестратор, не писатель NPCState.
                # Каноническая граница мутации — AvatarStateApplicator.
                from app.services.avatar_state_applicator import AvatarStateApplicator

                AvatarStateApplicator.apply_pipeline_result(_avatar_state, _updated_avatar_dict)

            if _avatar_state and _avatar_state_before and _avatar_state != _avatar_state_before:
                self.avatar_service.save_state(campaign_id, _avatar_state)
                _avatar_hp = getattr(_avatar_state, "effective_hp", getattr(_avatar_state, "hp", 0))
                logger.warning(
                    f"[AVATAR] STATE APPLIED: pain={_avatar_state.body_state.get('pain', 0.0):.1f} shock={_avatar_state.body_state.get('shock_impulse', 0.0):.2f} money={_avatar_state.body_state.get('money', 0.0):.1f} hp={_avatar_hp}"
                )

            _engine = self._get_life_engine()
            if _engine and hasattr(_ctx, "all_npcs_raw") and _ctx.all_npcs_raw is not None:
                _engine.update_cache(campaign_id, _ctx.all_npcs_raw)

        except Exception as _fin_err:
            logger.error(f"[GAME_LOOP] Finalize error: {_fin_err}", exc_info=True)
            # H-34 FIX: Не маскируем ошибку пустым npc_result, пробрасываем исключение (ADR-O-308)
            raise

        try:
            from app.models.npc_state import EmotionTag
            from app.services.game_loop.phase_6_avatar import (
                update_avatar_from_npc_intents,
            )

            update_avatar_from_npc_intents(
                self.avatar_service,
                campaign_id,
                _player_name,
                shared_context.npc_contexts or [],
                EmotionTag,
            )
        except Exception as _av_err:
            logger.warning(f"[AVATAR] update error: {_av_err}")

        return rules_result, npc_result

    async def _execute_dm_and_intent_resolution(
        self,
        actions: list,
        shared_context: Any,
        scene_state: dict,
        _ctx: Any,
        campaign_id: str,
        location: str,
    ) -> tuple[Any, Any]:
        """ФАЗА 1-3: Запуск DM-фазы и резолв интента игрока."""
        # H-32 FIX: Загружаем профиль игрока из avatar_service, а не используем None
        _player_name = shared_context.player_name or "player"
        _match = self.avatar_service.load_state(campaign_id, _player_name)
        try:
            import time as _perf_time

            _perf_t0 = _perf_time.perf_counter()
            dm_result = run_dm_phase(
                self._build_dm_phase_deps(),
                actions,
                shared_context,
                scene_state,
                _ctx,
                campaign_id,
                location,
            )
            _perf_t1 = _perf_time.perf_counter()
            import dataclasses as _dc

            # Порядок условий по контракту typeshed: is_dataclass сужает тип к
            # DataclassInstance | type[...], затем isinstance исключает класс —
            # asdict получает чистый DataclassInstance.
            if _match and _dc.is_dataclass(_match) and not isinstance(_match, type):
                _player_data_dict = _dc.asdict(_match)
            elif _match and hasattr(_match, "model_dump"):
                _player_data_dict = _match.model_dump()
            else:
                _player_data_dict = None
            _raw_action = actions[0].action if actions else ""

            # S200: Получаем сессию диалога игрока с целевым NPC для контекстного резолва
            _target_npc = shared_context.player_target_id or "player"
            _dialogue_session = None
            if self.memory_manager and _target_npc != "player":
                try:
                    _dialogue_session = self.memory_manager.get_dialogue_session(
                        campaign_id=campaign_id, npc_id=_target_npc, partner_id="player"
                    )
                except Exception as _ds_err:
                    logger.warning(f"[S200] Failed to get dialogue session for {_target_npc}: {_ds_err}")

            _semantic_field = await self._intent_compressor.compress(
                raw_text=_raw_action, scene_context=scene_state, dialogue_session=_dialogue_session
            )

            # Л2 (Б-2): проброс поля comprehension для публикации —
            # phase_1_input берёт фолбэк-акты, если шов resolve→DTO потерял их.
            shared_context.semantic_field = _semantic_field

            _perf_t2 = _perf_time.perf_counter()
            _resolution = resolve_player_intent(
                raw_action=_raw_action,
                action_type=shared_context.action_type or "player_interacts",
                target=shared_context.player_target_id or "",
                player_dict=_player_data_dict,
                scene_context=scene_state,
                semantic_field=_semantic_field,
            )
            shared_context.intent_resolution = _resolution
            _resolved_target_id = _resolution.original_intent.target
            shared_context.player_intent_projection = build_intent_projection(_resolution)
            _ctx.hub_event = project_intent_to_hub_event(_ctx.hub_event, _resolution)
            _perf_t3 = _perf_time.perf_counter()

            # Step 3.1: Player Intent Identity — симметрия с AvatarIntentRecord.
            # Player Intent получает детерминированный intent_id через
            # next_intent_identity + IntentIdentity.for_player_input,
            # записывается в scene_state["intent_lifecycle"] (canonical store).
            # Continuity: тот же (action, target) → тот же intent_id (как Avatar).
            # НЕ urgency=1.0 (Master test 9) — urgency=None, BodyArbiter решает.
            #
            # Step 3.1-Final: fail-open diagnostics — BodyArbiter различает:
            #   - intent_id is not None → намерение сформировано
            #   - intent_id is None AND error is None → намерения нет
            #   - intent_id is None AND error is not None → ошибка формирования
            # На exception: voided_player_intents (stale cleanup, как Avatar).
            shared_context.player_intent_id = None
            shared_context.player_intent_error = None
            try:
                from app.services.avatar.player_intent_formation import (
                    store_player_intent,
                    voided_player_intents,
                )

                _player_intent_id = store_player_intent(
                    scene_state=scene_state,
                    player_name=_player_name,
                    action=shared_context.action_type or "player_interacts",
                    target=_resolved_target_id,
                    tick=shared_context.current_tick or 0,
                )
                shared_context.player_intent_id = _player_intent_id
            except Exception as _err:
                logger.warning(f"[PLAYER_INTENT] formation fault: {_err}")
                shared_context.player_intent_error = str(_err)
                # Stale cleanup: активный Player intent → VOIDED, не остаётся
                # доступным как актуальный после ошибки формирования.
                voided_player_intents(scene_state, shared_context.current_tick or 0)

            # Step 3.2 Stage C: BodyArbiter — авторизация намерений Player и Avatar.
            # Вызывается после Player Intent Identity, до WV.
            # DEFERRED не запускает физические и социальные эффекты.
            # AUTHORIZED сохраняет существующий путь исполнения.
            # Не меняет DM Stage E, NPC pipeline, ACTOR_ATTACKS, INPUT_MERGE.
            shared_context.body_arbiter_result = None
            try:
                from app.services.body_arbiter import BodyArbiter

                _arbiter = BodyArbiter()
                shared_context.body_arbiter_result = _arbiter.authorize(scene_state, shared_context.current_tick or 0)
            except Exception as _arb_err:
                logger.warning(f"[BODY_ARBITER] fault: {_arb_err}")
                shared_context.body_arbiter_result = None

            # ── WV-2/3: World Validation ДО DM-нарратива (каузальность вердикта:
            # понять → проверить мир → отказ/исполнение). Канал отказа —
            # существующий physics_validation (dm_agent:548). UNKNOWN ≠ догадка:
            # нет данных для проверки → проверка честно пропускается.
            _wv_params = _resolution.original_intent.parameters if _resolution else None  # noqa: ENIGMA001  # None = валидное отсутствие данных, не failure
            _wv_is_attack = "attack" in (shared_context.action_type or "")
            # K26-S2f: захват — unarmed-класс физики, валидируется тем же WV:
            # reach = BODY_REACH_M (effective_reach_m(None)); инструмент не
            # требуется, но при tool_reference получает WV-3 честно.
            _wv_is_grapple = "grapple" in (shared_context.action_type or "")
            if _wv_params and (_wv_is_attack or _wv_is_grapple or _wv_params.tool_reference):
                _wv_notes: list = []
                # WV-3: инструмент (lower+lemma; семантическая подмена запрещена — Q3)
                if _wv_params.tool_reference and _lemmatize(_wv_params.tool_reference.lower()) not in BODY_PART_LEMMAS:
                    _topo = scene_state.get("player_body_topology") or {}
                    if _topo.get("contents") is not None:
                        if not _tool_in_topology(_topo, _wv_params.tool_reference):
                            _wv_notes.append(
                                {
                                    "valid": False,
                                    "reason": f"действие инструментом {_wv_params.tool_reference!r}",
                                    "explanation": f"у тебя нет {_wv_params.tool_reference!r}",
                                    "alternative": "действие без инструмента или найди его",
                                }
                            )
                    else:
                        logger.warning("[WV] player_body_topology отсутствует — tool-check пропущен")
                # WV-2: дистанция (канон SpatialQuery; нет канона — gate disabled)
                _wv_target = _resolved_target_id
                _wv_sq = _lg_la(shared_context, "spatial_query", None)
                if _wv_target and _wv_sq is not None:
                    try:
                        _wv_dist = float((_wv_sq.player_distances([_wv_target]) or {}).get(_wv_target, 0.0))
                        _wv_reach = effective_reach_m(_wv_params.tool_reference)
                        if _wv_dist > _wv_reach:
                            _wv_notes.append(
                                {
                                    "valid": False,
                                    "reason": ("атака " if _wv_is_attack else "захват ") + str(_wv_target),
                                    "explanation": f"цель в {_wv_dist:.1f} м, досягаемость {_wv_reach:.1f} м",
                                    "alternative": "подойти ближе",
                                }
                            )
                    except Exception as _wv_err:
                        logger.warning(f"[WV] distance check failed: {_wv_err}")
                elif _wv_target:
                    logger.warning("[WV] spatial_query отсутствует — distance gate DISABLED")
                if _wv_notes:
                    shared_context.physics_validation = (
                        _lg_la(shared_context, "physics_validation", None) or []
                    ) + _wv_notes
                    print(f"[WV] REJECTED x{len(_wv_notes)}: {[n['explanation'] for n in _wv_notes]}")
                    # Вердикт: попытка ≠ событие. Класс действия не подменяется —
                    # игрок пытался атаковать. Факт rejected явный: публикация
                    # события подавляется, DM сообщает отказ через physics_validation.
                    shared_context.action_rejected = True
                    shared_context.rejection_reason = "; ".join(n["explanation"] for n in _wv_notes)

            # Step 3.2 Stage C2b-R1: Unified authorization gate.
            # Вычисляется один раз после BodyArbiter и WV, до всех gated блоков:
            # SOCIOAL_ACTION, MOVE, MvpController.
            # Fail-closed: fault → blocked.
            from app.services.body_arbiter import (
                AuthorizationDecision,
                AuthorizationResult,
            )

            _arb_result: Optional[AuthorizationResult] = _lg_la(shared_context, "body_arbiter_result", None)
            _arb_authorized = False  # Default: blocked (fail-closed)
            if _arb_result is not None:
                _arb_authorized = _arb_result.player_decision == AuthorizationDecision.AUTHORIZED
            _wv_rejected = getattr(shared_context, "action_rejected", False)
            _dp = (_lg_la(shared_context, "dialogue_partner", "") or "").strip()
            _dp_valid = bool(_dp) and _dp in (scene_state.get("npc_positions") or {})

            # П3-фикс двухистинности (вердикт Мастера 2026-12-29, §17.17-2):
            # WV вердикт готов — немедленно пересматриваем hub_event для
            # NPC-фазы. Отклонённая атака = ЗАМАХ (player_attack_attempted,
            # success=False): свидетели с LOS реагируют спектром (WARN/FLEE),
            # цель — право на самооборону (decision_hub); тип player_attacks
            # остаётся только для валидного удара («попытка ≠ событие» —
            # диагностика pamyat_ovespas: 4×ATTACK на промахе из 8.9 м).
            # Здесь, а не в dm_phase: action_rejected известен только теперь
            # (dm_phase отработал до WV).
            if _wv_rejected and _ctx.hub_event is not None:
                from app.services.events.event_types import EventType

                _hub_et = _ctx.hub_event.event_type
                _hub_et_val = _hub_et.value if hasattr(_hub_et, "value") else str(_hub_et)
                if _hub_et_val in (
                    EventType.PLAYER_ATTACKS.value,
                    EventType.PLAYER_ATTACK.value,
                    "player_attacks",
                    "player_attack",
                ):
                    import dataclasses as _dc_hub

                    _ctx.hub_event = _dc_hub.replace(
                        _ctx.hub_event,
                        event_type=EventType.PLAYER_ATTACK_ATTEMPTED,
                        success=False,
                    )
                    logger.warning(
                        "[ATTEMPT] hub_event: player_attacks → player_attack_attempted (WV-отклонение; замах ≠ факт)"
                    )

            # Step 3.2 Stage C2b: SOCIOAL_ACTION публикуется только при
            # BodyArbiter AUTHORIZED и WV не отклонил. Fail-closed.
            # Перемещено после BodyArbiter и WV.
            # Раньше публиковалось до арбитража — projections (ACTOR_ATTACKS,
            # COMMUNICATION_CLAIM) создавали факты для неавторизованного действия.
            _sem_action_val = _semantic_field.action.value if _semantic_field else "UNCERTAIN"
            if (
                _sem_action_val in ("ATTACK", "THREATEN", "DIALOGUE", "STEAL", "GIVE")
                and _arb_authorized
                and not _wv_rejected
            ):
                from app.domain.events import EventDTO
                from app.services.events.event_bus import get_event_bus

                _prop = None
                if _semantic_field.proposition:
                    _prop = {
                        "subject_id": _semantic_field.proposition.subject_id,
                        "predicate": _semantic_field.proposition.predicate.value,
                        "object_id": _semantic_field.proposition.object_id,
                        "polarity": _semantic_field.proposition.polarity,
                    }

                _payload = {
                    "action": _sem_action_val,
                    "actor": _semantic_field.actor or "player",
                    "target": _resolved_target_id or _semantic_field.target or "",
                    "speech_act": _semantic_field.speech_act.value if _semantic_field.speech_act else "assert",
                    "proposition": _prop,
                    "physical_force": _semantic_field.physical_force,
                    "emotional_charge": _semantic_field.emotional_charge,
                    "social_pressure": _semantic_field.social_pressure,
                    # SPATIAL-UNIFICATION (B4, вердикт б): прованс = тик сцены-источника.
                    # event_tick — канон (поправка №2); "tick" — легаси прежних потребителей.
                    "tick": int(scene_state.get("tick", 0)),
                    "event_tick": int(scene_state.get("tick", 0)),
                }

                _event = EventDTO.create_social_action(
                    source=_semantic_field.actor or "player", payload=_payload, visibility="public", radius=10.0
                )
                _bus = get_event_bus()
                _bus.publish(_event)

            # ADR-O-330: Player MOVE action creates MacroMovementGoal for MovementEngine
            # Если игрок пишет "подойти к [NPC]", мы должны найти узел NPC и двигаться к нему.
            # ADR-O-330: Player MOVE action creates MacroMovementGoal for MovementEngine
            # Step 3.2 Stage C2a: Gate Player MOVE by BodyArbiter + WV.
            # DEFERRED or WV rejected → movement blocked.
            # _arb_authorized and _wv_rejected computed above (unified gate).
            _sem_action_val = _semantic_field.action_type.value if _semantic_field else ""
            # Диагностика 2027-01-02 (проба Б PROBE-01): `not _dp_valid`
            # глушил движение игрока при ЛЮБОМ активном dialogue_partner —
            # «подойти к Тени» с выбранным партнёром не двигал ноги. Явное
            # семантическое MOVE (игрок просит ноги, не речь) движёт и при
            # активном диалоге; речь при партнёре ходит по своему конвейеру.
            if (
                _sem_action_val == "MOVE"
                and _resolved_target_id
                and _arb_authorized
                and not _wv_rejected
            ):
                _target_id = _resolved_target_id
                _target_pos = scene_state.get("npc_positions", {}).get(_target_id, {}).get("position", "")
                if _target_pos:
                    from app.domain.movement import MacroMovementGoal

                    _player_goal = MacroMovementGoal(
                        actor_id="player",
                        target_node_id=_target_pos,
                        location_id=location,
                        reason="player_action:approach",
                        priority=1.0,
                    )
                    shared_context.pending_movement_intents.append(_player_goal)
                    # Точная подводка (2027-01-02): узел цели — не точка, где
                    # стоит NPC (внутри узла до 3+ м; reach 2.0 → «подошёл, а
                    # удар из 2.8 м»). Носитель обязательства — ПЕРСИСТЕНТНЫЕ
                    # metadata кампании (прецедент player_world_x/y): сцена-
                    # overlay тика не переживает служебные ключи между тиками
                    # (доказано пробой: запись тика 1121 умерла к 1122).
                    # Исполнитель/стиратель — movement_bridge; xy цели читается
                    # живьём (догоняет ушедшего).
                    if _resolved_target_id:
                        try:
                            from app.services.campaign_state_service import get_campaign_state_service

                            _csvc = get_campaign_state_service()
                            _cstate = _csvc.get_campaign_state(campaign_id) if _csvc else None
                            if _cstate is not None:
                                _cstate.metadata["exact_approach"] = {
                                    "actor": "player",
                                    "target": _resolved_target_id,
                                    "tick": int(scene_state.get("tick", 0)),
                                }
                        except Exception as _ea_err:
                            logger.warning(f"[EXACT_APPROACH] постановка не удалась: {_ea_err}")
                    logger.warning(f"[PLAYER_MOVE] Injected MacroMovementGoal for player -> {_target_pos}")

            # Step 3.2 Stage C2a: Gate MvpController by BodyArbiter + WV.
            # _arb_authorized and _wv_rejected computed above (unified gate).
            if self.mvp_controller and _arb_authorized and not _wv_rejected:
                # S199: Уничтожен раздвоенный semantic authority.
                # MvpTavernController теперь получает PlayerAction через bridge из расширенного IntentSemanticField.
                from app.services.player_cognition.legacy_bridge import intent_to_player_action

                _action = intent_to_player_action(
                    intent=_semantic_field,
                    tick=shared_context.current_tick,
                    truth_state=self.mvp_controller.truth_state,
                )
                self.mvp_controller.action_compiler.process_action(_action)

            if _ctx.hub_event and _resolution and _resolution.original_intent:
                _params = _resolution.original_intent.parameters
                logger.debug(
                    f"[ARCHAE-PAYLOAD] params={_params} sa={getattr(_params, 'semantic_action', 'NO_SA') if _params else 'NO_PARAMS'}"
                )
                if _params:
                    _sa = getattr(_params, "semantic_action", None)  # noqa: ENIGMA002
                    _tid = getattr(_params, "target_id", None)  # noqa: ENIGMA002
                    _tref = getattr(_params, "target_reference", None)  # noqa: ENIGMA002
                    _sem_payload = {}
                    if _sa:
                        _sem_payload["semantic_action"] = _sa
                    if _tid:
                        _sem_payload["target_id"] = _tid
                    if _tref:
                        _sem_payload["target_reference"] = _tref.lower()
                if _dp_valid:
                    _sem_payload = {"semantic_action": "DIALOGUE", "target_id": _dp}
                    logger.warning(
                        f"[DIALOGUE_MODE] partner={_dp} — адресат из выделения, LLM-резолв адресата обходится"
                    )
                if _sem_payload:
                    import dataclasses

                    if _dp_valid:
                        _ctx.hub_event = dataclasses.replace(_ctx.hub_event, payload=_sem_payload, target_id=_dp)
                    else:
                        _ctx.hub_event = dataclasses.replace(_ctx.hub_event, payload=_sem_payload)
                    logger.warning(
                        f"[PAYLOAD_INJECT] hub_event.payload={_sem_payload} attr_target={_ctx.hub_event.target_id} id={id(_ctx.hub_event)} event_type={_ctx.hub_event.event_type}"
                    )
        except Exception as e:
            logger.error(f"[DM_INTENT_PHASE] Error: {e}", exc_info=True)
            raise

        return dm_result, _resolution

    def _prepare_and_lock_scene(
        self,
        campaign_id: str,
        location: str,
        shared_context: Any,
        campaign_state: Any,
        player_position: tuple[float, float] | None,
    ) -> dict:
        """Блокирует scene_state на время тика, гарантируя единственный объект."""
        from app.services.game_loop.scene_init import ensure_scene_initialized

        _prepped_scene = ensure_scene_initialized(self, campaign_id)
        _loc_id = _prepped_scene.get("location_id", "") if _prepped_scene else location
        if not _loc_id:
            _loc_id = location

        scene_state = self.scene_manager.lock_for_tick(campaign_id, _loc_id)
        if scene_state is None:
            scene_state = init_scene_state(
                self,
                campaign_id,
                _loc_id,
                shared_context,
                campaign_state,
                player_position=player_position,
            )
            # BUG-CORE-008 FIX: ADR-SCENE-LOCK — _tick_scenes это Dict[str, dict].
            self.scene_manager.adopt_scene_for_tick(campaign_id, _loc_id, scene_state)
        else:
            from app.services.game_loop.scene_init import (
                _sync_game_time,
                _update_player_position,
            )

            _update_player_position(scene_state, player_position, campaign_id=campaign_id, location=_loc_id)
            _sync_game_time(scene_state, shared_context)

        return cast(dict[str, Any], scene_state)

    async def _load_player_avatar(
        self, actions: list, campaign_id: str, location: str, shared_context: Any
    ) -> Optional[ChatTurnResponse]:
        """Загружает аватар игрока. Если игрок мёртв, возвращает ответ смерти."""
        _player_name = actions[0].player_name if actions else ""
        try:
            _avatar_state = self.avatar_service.load_state(campaign_id, _player_name)

            # P0: ACTION ELIGIBILITY GATE — мёртвый игрок не может действовать (ADR-127, Rule 59)
            _player_life = (
                _avatar_state.body_state.get("life_status", "ALIVE")
                if _avatar_state and _avatar_state.body_state
                else "ALIVE"
            )
            if _player_life == "DEAD":
                logger.warning(f"[DEATH_GATE] Player '{_player_name}' is DEAD. DM narrates death.")
                from app.services.game_loop.phase_6_avatar import avatar_to_prompt

                shared_context.player_state = {_player_name: avatar_to_prompt(_avatar_state)}
                _bs = _avatar_state.body_state if _avatar_state and _avatar_state.body_state else {}
                _death_avatar_dict = {
                    "physical_state": "dead",
                    "mental_state": "broken",
                    "perceptual_stability": 0.0,
                    "cognitive_coherence": 0.0,
                    "sensory_noise": 1.0,
                    "motor_disruption": 1.0,
                    "perceptual_latency": 1.0,
                    "reality_reconciliation_rate": 0.0,
                    "blood_visibility": min(1.0, float(_bs.get("blood_loss", 0.0)) * 1.5),
                    "breathing_profile": "none",
                    "posture_state": "collapsed",
                    "will_resistance": 0.0,
                    "embodied_vector": None,
                    "life_status": "DEAD",
                }
                _death_ws = {"avatar_state": _death_avatar_dict}
                try:
                    _engine = self._get_life_engine()
                    _cached = _engine.get_npc_states(campaign_id) if _engine else None  # noqa: ENIGMA001  # None = валидное отсутствие данных, не failure
                    if _cached:
                        _death_ws["npc_positions"] = {
                            str(n.get("npc_id") or n.get("id") or f"npc_{i}"): n
                            for i, n in enumerate(_cached)
                            if isinstance(n, dict)
                        }
                except Exception as e:
                    logger.warning(f"[B5-FIX] silent failure suppressed: {e}")
                _death_dm_response = (
                    "Тьма поглощает тебя. Твоё тело безжизненно, а сознание растворяется в абсолютной тишине."
                )
                try:
                    _death_result = await run_agent_safe(
                        "dm",
                        _lg_la(self, "dm_agent", None),  # S313: атрибут инджектируется фасадом легаси-путём
                        (location, actions, {}, {}, {}, False, shared_context),
                        {},
                    )
                    if isinstance(_death_result, dict) and _death_result.get("dm_response"):
                        _death_dm_response = _death_result["dm_response"]
                except Exception as _dg_err:
                    logger.warning(f"[DEATH_GATE] DM narration failed: {_dg_err}, using fallback")
                return ChatTurnResponse(
                    dm_response=_death_dm_response,
                    npc_reactions=[],
                    world_changes=[],
                    world_snapshot=_death_ws,
                    npc_positions=None,
                    will_conflict_data=None,
                    journal_entry_id="",
                    traces=[],
                )

            _sheets = self.character_service.list_characters(campaign_id)
            _match = next((s for s in _sheets if s.name == _player_name), None)
            if _match and self.avatar_service.load_avatar(campaign_id, _player_name) is None:
                self.avatar_service.migrate_from_characters_json(campaign_id, _match)
                _avatar_state = self.avatar_service.load_state(campaign_id, _player_name)
            from app.services.game_loop.phase_6_avatar import avatar_to_prompt

            shared_context.player_state = {_player_name: avatar_to_prompt(_avatar_state)}

            # ТЗ Presentation v2.0: Инициализация BodyTopology игрока
            from app.services.body.body_topology_service import BodyTopologyService

            _sheet_str = getattr(_match, "stats", {}) if _match else {}  # noqa: ENIGMA002
            _str_score = _sheet_str.get("STR", 10) if isinstance(_sheet_str, dict) else 10

            _persistence = self.scene_manager._persistence  # noqa: ENIGMA002
            _topo_data = _persistence.load_scene(campaign_id) if _persistence else None  # noqa: ENIGMA001  # None = валидное отсутствие данных, не failure
            if not _topo_data or not _topo_data.get("player_body_topology"):
                _topo = BodyTopologyService.create_topology("player", strength_score=_str_score)
                _old_inv = _topo_data.get("player_inventory_snapshot", {}) if _topo_data else {}
                if _old_inv:
                    _start_slot = _topo.hands.get("right_hand")
                    if _start_slot:
                        for item_id, qty in _old_inv.items():
                            for _ in range(qty if isinstance(qty, int) else 1):
                                from app.domain.body import Item

                                BodyTopologyService.add_item(
                                    _topo, "backpack_main", Item(item_id=item_id, name=item_id)
                                )
                _tmp_scene = self.scene_manager.lock_for_tick(campaign_id, location)
                if _tmp_scene:
                    _tmp_scene["player_body_topology"] = BodyTopologyService.serialize(_topo)
                    self.scene_manager.unlock_tick(campaign_id)
        except Exception as _e:
            logger.warning(f"[AVATAR] ошибка загрузки: {_e}")

        return None

    def _init_pipeline_context(self, actions: list, campaign_id: str, world_id: str, location: str) -> tuple[Any, dict]:
        """Инициализирует shared_context и запускает фоновый world tick."""
        # 0. World tick — асинхронный фон, не блокирует ответ игроку
        world_tick_meta = {"triggered": False, "events": []}
        _task = asyncio.create_task(
            asyncio.to_thread(
                self.world_scheduler.maybe_tick,
                world_id,
                settings.world_tick_minutes,
            )
        )
        # H-35 FIX: Предотвращаем GC задачи и логируем исключения
        if not hasattr(self, "_background_tasks"):
            self._background_tasks = set()
        self._background_tasks.add(_task)

        def _on_task_done(t: asyncio.Task) -> None:
            self._background_tasks.discard(t)
            if not t.cancelled() and t.exception():
                logger.error(f"[GAME_LOOP] Background task maybe_tick failed: {t.exception()}", exc_info=t.exception())

        _task.add_done_callback(_on_task_done)

        # 1. Базовый shared_context
        _raw_mem = self.memory_manager.read_campaign_history(campaign_id, limit=3)
        if _raw_mem:
            logger.warning(f"[RECENT_MEM] {len(_raw_mem)} entries, dm_fields={[bool(e.get('dm')) for e in _raw_mem]}")
        shared_context = build_context(
            campaign_id=campaign_id,
            world_id=world_id,
            location=location,
            player=actions[0].player_name if actions else "",
            scene_state={},
            python_engines={},
            recent_memory=[e["dm"] for e in _raw_mem if e.get("dm")],
            reaction_order=[],
            relationship_store=_lg_la(self, "_rel_store", None),  # Phase 8.2
        )
        return shared_context, world_tick_meta

    async def execute(
        self,
        actions: list,
        campaign_id: str,
        world_id: str,
        location: str,
        campaign_state: Any = None,
        is_session_start: bool = False,
        player_position: tuple[float, float] | None = None,
        dialogue_partner: str | None = None,
    ) -> _PipelineState | ChatTurnResponse:
        """Фазовый пайплайн: DM → NPC → Perception → Social → Rules → Finalize → Commit.

        Каждый блок — отдельный модуль в game_loop/. Подробнее: dm_phase, npc_orchestration.
        Смерть игрока — ранний возврат ChatTurnResponse (Death Guard в game_loop).
        """
        # N-02 FIX: time.monotonic() для корректного start_ms во время replay.
        start_ms = time.monotonic() * 1000
        _ctx = _TickContext(
            mvp_controller=self.mvp_controller,
            memory_manager=self.memory_manager,
        )

        shared_context, world_tick_meta = self._init_pipeline_context(actions, campaign_id, world_id, location)
        if dialogue_partner:
            try:
                shared_context.dialogue_partner = dialogue_partner
            except Exception as _e:
                logger.error(f"[DIALOGUE_MODE] partner не записан в shared_context: {_e}")

        # 2. Загрузка аватара игрока
        _death_response = await self._load_player_avatar(actions, campaign_id, location, shared_context)
        if _death_response is not None:
            return _death_response  # S313: легаси-контракт возврата смерти сквозь state-пайплайн (заявлен в сигнатуре)

        scene_state = self._prepare_and_lock_scene(
            campaign_id, location, shared_context, campaign_state, player_position
        )

        self._sync_shared_context_with_scene(scene_state, shared_context)

        dm_result, _resolution = await self._execute_dm_and_intent_resolution(
            actions, shared_context, scene_state, _ctx, campaign_id, location
        )

        try:
            # ADR-091 FIX: Публикация ПОСЛЕ intent_resolution (иначе _semantic_action=None).
            # WV/вердикт: несовершённое действие не публикуется как событие
            # (попытка ≠ событие; свидетели не получают вер о несостоявшемся ударе).
            #
            # Step 3.2 Stage C: BodyArbiter gating.
            # DEFERRED Player Intent не запускает publish_classified_player_event.
            # AUTHORIZED сохраняет существующий путь исполнения.
            # Если BodyArbiter не запущен (fault) — fallback на существующий
            # action_rejected gate (обратная совместимость).
            _arb_result = _lg_la(shared_context, "body_arbiter_result", None)
            _arb_authorized = True  # Default: authorized (fallback)
            if _arb_result is not None:
                from app.services.body_arbiter import AuthorizationDecision

                _arb_authorized = _arb_result.player_decision == AuthorizationDecision.AUTHORIZED

            if dm_result.is_valid and not getattr(shared_context, "action_rejected", False) and _arb_authorized:
                publish_classified_player_event(
                    shared_context,
                    location,
                    campaign_id,
                    actions[0].action if actions else "",
                )

            # ФАЗА 3-6: NPC оркестрация → TickPlayerResultDTO (Устав §3)
            _player_result: TickPlayerResultDTO = TickPlayerResultDTO()

            logger.debug(
                f"[ARCHAE-PRE-ORCH] dm_valid={dm_result.is_valid} has_scene_ctx={dm_result.scene_context is not None} hub_event={_ctx.hub_event is not None}"
            )
            if dm_result.is_valid and dm_result.scene_context:
                _player_result = run_npc_orchestration(
                    self._build_npc_orch_deps(),
                    actions,
                    shared_context,
                    scene_state,
                    _ctx,
                    campaign_id,
                    location,
                    is_session_start,
                    tick_orchestrator=self._tick_orch,
                )

            python_engines_result = {
                "dm_result": dm_result,
                "npc_contexts": _player_result.npc_contexts,
            }
        except Exception as e:
            logger.error(f"[GAME_LOOP] DM/NPC phase error: {e}", exc_info=True)
            # H-33 FIX: Не маскируем ошибку пустым DTO, пробрасываем исключение (ADR-O-308)
            raise

        rules_result, npc_result = await self._finalize_pipeline_and_build_dm_frame(
            shared_context, _ctx, campaign_id, actions, _player_result
        )

        _state_observed_facts = getattr(_player_result, "observed_facts", [])  # noqa: ENIGMA002
        return _PipelineState(
            shared_context=shared_context,
            classification_results=[],
            world_tick_meta=world_tick_meta,
            rules_result=rules_result,
            npc_result=npc_result,
            python_engines_result=python_engines_result,
            start_ms=start_ms,
            observed_facts=_state_observed_facts,
        )
