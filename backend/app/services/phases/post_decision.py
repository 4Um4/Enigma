"""
path: /project/backend/app/services/phases/post_decision.py
Назначение: Инкапсуляция логики Фаз 6 и 7 (IntentEventAdapter, Windup Registry).
Зависимости: app.services.events.intent_event_adapter, app.domain.action_windup
Основные сущности: run_phase_6_post_decision, run_phase_7_windup_resolution
"""

from __future__ import annotations

from app.core.loud_getattr import loud_getattr as _lg_la

# S203.4 (Э6, Н-40): ключи scene_state для персистентности RAM-структур
# оркестратора. Tuple-ключ (campaign_id, actor_id) → строковый для JSON.
_KEY_WINDUP_REGISTRY = "windup_registry"

# K24b: TTL кулдауна инициативных диалогов (тики). Report/threat-каналы
# пере-эмэмят однотипные DialogueRequest каждый тик, пока живо убеждение
# в EpistemicStore (у store нет распада записей) — K24: TALK-шторм.
DIALOGUE_COOLDOWN_TICKS = 20
_KEY_HELD_INTENTS = "windup_held_intents"  # НЕ "pending_tasks" — разные сущности


def _windup_key(campaign_id: str, actor_id: str) -> str:
    """F3: строковый ключ для JSON-сериализации tuple-ключа."""
    return f"{campaign_id}::{actor_id}"


import copy
import dataclasses
import logging
import uuid
from typing import Any, Dict, cast

from app.domain.intent_profiles import requires_dialogue_context

logger = logging.getLogger(__name__)


def run_phase_6_post_decision(ctx: Any, orchestrator: Any) -> None:
    """IntentEventAdapter: CommunicationIntent → EventDTO (Устав §3.3).

    Единственная легальная точка CommunicationIntent → EventDTO.
    Когда Phase 5 начнёт производить CommunicationIntent — провода уже готовы.
    ADR-O-310: WindupWriteGate — перехват ATTACK для создания ActionWindup.
    """
    if not ctx.communication_intents:
        return

    from app.services.events.event_bus import get_event_bus
    from app.services.events.intent_event_adapter import IntentEventAdapter

    # S264 (выравнивание весов, приказ Мастера): activity — единственный
    # поведенческий владелец на ВСЁМ стеке. Н-18-гейт (S261) глушит
    # легаси-треки LifeEngine; ЭТОТ гейт — decision-слой: NPC с живой
    # activity_state не порождает реплик (голодный трактирщик доедает,
    # не отвлекаясь; EAT-диагноз: TALK конкурировал с eat-шагами →
    # hunger 0.67 при DESTROYED=2). Желание остаётся давлением — не задачей.
    _by_id = {str(n.get("npc_id") or n.get("id") or ""): n for n in (ctx.all_npcs_raw or [])}
    import os as _b4diag_os

    if _b4diag_os.environ.get("B4_PROP_DIAG"):
        logger.info(
            "[B4_PROP] stage=s264_pre count=%d %s",
            len(ctx.communication_intents),
            [
                (_lg_la(_i, "speaker", "?"), _lg_la(_i, "proposition", None) is not None)
                for _i in ctx.communication_intents
            ],
        )
    ctx.communication_intents = [
        _i
        for _i in ctx.communication_intents
        if (
            _lg_la(_i, "intent_type", "") == "player_reply"  # noqa: ENIGMA002
            or not isinstance(
                _by_id.get(str(_lg_la(_i, "speaker", "")), {}).get("activity_state"),  # noqa: ENIGMA002
                dict,
            )
        )
    ]
    if _b4diag_os.environ.get("B4_PROP_DIAG"):
        logger.info(
            "[B4_PROP] stage=s264_post count=%d %s",
            len(ctx.communication_intents),
            [
                (_lg_la(_i, "speaker", "?"), _lg_la(_i, "proposition", None) is not None)
                for _i in ctx.communication_intents
            ],
        )
    if not ctx.communication_intents:
        return

    bus = get_event_bus()
    adapter = IntentEventAdapter()
    converted = 0
    windups_created = 0

    for intent in ctx.communication_intents:
        # ADR-O-391 (WORK, S256): INTENT→ORDER — единственная точка рождения
        # заказа из TRADE-интента (L-W2: DecisionHub не тронут — он по-прежнему
        # только выбирает). OFF (default) = ветка не исполняется, путь
        # байт-идентичен легаси (L-W5). ORDER родился → диалоговый трек
        # торга не нужен: сделка стала экономическим фактом, не репликой.
        if getattr(intent, "intent_type", "") == "trade":  # noqa: ENIGMA002
            from app.services.economy.work_orders import create_order_from_trade_intent

            _seller_ref = str(
                getattr(intent, "target_id", "")  # noqa: ENIGMA002
                or getattr(intent, "audience", "")  # noqa: ENIGMA002
                or ""
            )
            _order_id = create_order_from_trade_intent(
                ctx,
                speaker=str(getattr(intent, "speaker", "") or ""),  # noqa: ENIGMA002
                seller_ref=_seller_ref,
                orchestrator=orchestrator,
            )

            if _order_id:
                continue

        # ADR-O-313: Перехват разговорных интентов в Universal Task Layer.
        # Разговор больше не является немедленным событием. Это задача (QueuedTask).
        # Windowed-действия (attack, steal) уходят в Windup (S209), всё остальное —
        # диалог/социальное действие.
        if getattr(intent, "intent_type", "") not in ("attack", "steal"):  # noqa: ENIGMA002
            from app.domain.communication import DialogueRequest
            from app.domain.execution import QueuedTask, TaskKind, TaskPriority

            # S118 (doc-drift fix S292): адресат РЕЧИ — только audience.
            # Исторический комментарий «в CommunicationIntent нет поля target_id»
            # устарел: GAP8/V8-MEM-2 добавили target_id (ЦЕЛЬ директивы, не адресат).
            # Если audience="all", передаём None, чтобы TaskScheduler выбрал цель через SpatialQueryService.
            _target_id = intent.audience if intent.audience != "all" else None  # noqa: ENIGMA001

            _svc = ctx.npc_services
            _memory_mgr = _svc.memory_manager if _svc else _lg_la(orchestrator, "_memory_manager", None)  # noqa: ENIGMA002
            if _memory_mgr is None:
                logger.error("MemoryManager missing in both NpcServices and Orchestrator. Check wiring.")
            _intent_type = getattr(intent, "intent_type", "")  # noqa: ENIGMA002
            # ADR-O-342: Hard Contract (Принцип 2). Если нет STM (истории разговора),
            # нельзя начинать содержательный диалог. Принудительно меняем на approach.
            # Исключение: soliloquy (разговор с самим собой) — STM не нужен.
            from app.domain.communication import SELF_TALK_SENTINEL  # Р-А: доменный сентинел

            if _memory_mgr and _target_id and _target_id not in ("all", SELF_TALK_SENTINEL):
                _stm_check = _memory_mgr.get_stm_prompt_block_pair(ctx.campaign_id, intent.speaker, _target_id)
                # S199.2: Классификация интентов для обхода ADR-O-342.
                # claim-producing действия (warn, intimidate) не требуют контекста диалога (STM)
                # и могут быть материализованы детерминированно.
                _CLAIM_PRODUCING_INTENTS = {"warn", "intimidate"}
                # COGNITIVE-CONTINUITY-01: proposition-carrying клейм — cold-start delivery.
                _PROP_CARRY = _lg_la(intent, "proposition", None) is not None
                if (
                    not _stm_check
                    and _intent_type not in ("greeting", "approach")
                    and _intent_type not in _CLAIM_PRODUCING_INTENTS
                    and requires_dialogue_context(_intent_type)
                    and not (_PROP_CARRY and _prop_target_in_reach(ctx.scene_state, intent.speaker, _target_id))
                ):
                    logger.debug(
                        f"[POST_DECISION] Intercept {intent.speaker} -> {_target_id}: No STM, changing intent '{_intent_type}' to 'approach'"
                    )
                    _intent_type = "approach"

            # T-04: Формируем npc_npc_context (историю взаимодействий с целью)
            _history_text = ""
            if _svc and _svc.memory_manager and _target_id and _target_id != "all":
                try:
                    _cache = _svc.memory_manager.load_full_memory(ctx.campaign_id, intent.speaker)
                    _memories = _svc.memory_manager.recall(
                        narrative_cache=_cache,
                        target_npc_id=_target_id,
                        pressure=0,
                    )
                    if _memories:
                        # WORD-THEFT FIX B: каждая память — отдельная строка
                        # («- »), иначе модель читает записи как одну кашу
                        # без атрибуции (прежнее поведение " ".join).
                        _history_text = "\n".join(
                            f"- {getattr(_m, 'summary', getattr(_m, 'description', str(_m)))}" for _m in _memories[:3]
                        )
                except Exception as _e:
                    logger.warning(f"[POST_DECISION] T-04: Failed to recall memory for {intent.speaker}: {_e}")

            # BUG-DL-04: Генерируем thread_id для изоляции нити диалога
            _thread_id = getattr(intent, "thread_id", "") or f"thread-{uuid.uuid4().hex[:8]}"  # noqa: ENIGMA002

            # V8-DLG-10 FIX: Собираем prepared_prompt через VerbalizationContext
            _prepared_prompt = ""
            # EMB-1 E1.1 (SPEAK-GATE): гейты тела сериализуются в задачу.
            # Дефолт True = fail-open (паритет V8-DLG-10): не смогли вычислить —
            # NPC говорит, как прежде.
            _can_speak = True
            _can_move = True
            if _svc and _svc.memory_manager:
                try:
                    from app.services.npc.npc_loader import (
                        load_l2_state_from_runtime_dict,
                        load_profile_from_legacy_json,
                    )
                    from app.services.npc.npc_tick_pipeline import build_verbalization_context

                    _npc_dict = next(
                        (
                            n
                            for n in ctx.all_npcs_raw
                            if n.get("npc_id") == intent.speaker or n.get("id") == intent.speaker
                        ),
                        None,
                    )
                    if _npc_dict:
                        _npc_dict_copy = copy.deepcopy(dict(_npc_dict))
                        _profile_l0 = load_profile_from_legacy_json(_npc_dict_copy)
                        _state_l2 = load_l2_state_from_runtime_dict(_npc_dict_copy)

                        _hub_event = ctx.interventions[0] if ctx.interventions else None  # noqa: ENIGMA001
                        _raw_input = getattr(_hub_event, "payload", {}).get("raw_input", "") if _hub_event else ""  # noqa: ENIGMA002

                        _v_ctx = build_verbalization_context(
                            memory_manager=_svc.memory_manager,
                            profile_l0=_profile_l0,
                            state_for_llm=_state_l2,
                            intent_value=_intent_type,  # ADR-O-342: Используем перехваченный тип
                            intent_target=_target_id,
                            hub_event=_hub_event,
                            raw_input=_raw_input,
                            campaign_id=ctx.campaign_id,
                            topic=intent.topic,
                            # NL-D2 / ADR-O-205: причина решения из CommunicationIntent
                            # (decision-трейс). getattr fail-open — легаси-intent без
                            # полей говорит как прежде (neutral/0.0).
                            dominant_drive=getattr(intent, "dominant_drive", "neutral"),  # noqa: ENIGMA002
                            redirect_magnitude=float(getattr(intent, "redirect_magnitude", 0.0) or 0.0),  # noqa: ENIGMA002
                        )

                        # V8-DLG-10 FIX: Собираем статическую часть промпта из VerbalizationContext.
                        # Динамическая часть (STM, beliefs) будет добавлена в DialogueExecutor.
                        # C3: имя и профессия раздельно («Твоё имя: Орм. Ты — Кузнец.»).
                        _prepared_prompt = (
                            f"Твоё имя: {_v_ctx.npc_name}. "
                            f"Краткое описание твоей натуры: {_v_ctx.backstory or 'неизвестно'}. "
                        )
                        if _v_ctx.occupation:
                            _prepared_prompt = (
                                f"Твоё имя: {_v_ctx.npc_name}. "
                                f"Ты — {_v_ctx.occupation}. "
                                f"Краткое описание твоей натуры: {_v_ctx.backstory or 'неизвестно'}. "
                            )
                        if _v_ctx.voice_profile:
                            _prepared_prompt += f"Твоя манера речи: {_v_ctx.voice_profile}. "
                        if _v_ctx.author_notes:
                            _prepared_prompt += f"Важные ограничения: {_v_ctx.author_notes}. "
                        if _v_ctx.emotional_nuance:
                            _prepared_prompt += f"Твоё текущее состояние: {_v_ctx.emotional_nuance}. "
                        # Шаг 5.1 (NL-3, Веха-1): оживление recall-канала — воспоминания
                        # в промпт. recalled_facts уже тематические (recall по цели/
                        # триггерам, бюджет K ≤ 5 — лимит recall'а), чужие секреты —
                        # отдельный запретный блок (NL-3: «чужие секреты — нет»).
                        if _v_ctx.recalled_facts:
                            _facts_lines = "; ".join(
                                str(_m.summary)[:160] for _m in _v_ctx.recalled_facts[:5]
                            )
                            _prepared_prompt += f"[Что ты помнишь о собеседнике и событиях]: {_facts_lines}. "
                        if _v_ctx.suppressed_secrets:
                            _prepared_prompt += (
                                "[Некоторые вещи ты скрываешь — не раскрывай их без причины]. "
                            )
                        # EMB-1 E1.1 (SPEAK-GATE): забираем вычисленные гейты тела
                        # (can_speak вычислялся здесь и терялся — R2 диагностики ТЗ).
                        _can_speak = bool(_v_ctx.can_speak)
                        _can_move = bool(_v_ctx.can_move)
                except Exception as _e:
                    logger.warning(
                        f"[POST_DECISION] V8-DLG-10: Failed to build prepared_prompt for {intent.speaker}: {_e}"
                    )

            # S197: Конвертация Proposition в dict для сериализуемого DialogueRequest
            _prop = getattr(intent, "proposition", None)  # noqa: ENIGMA002
            _prop_data = None
            if _prop:
                _prop_data = {
                    "subject_id": _prop.subject_id,
                    "predicate": _prop.predicate.value,
                    "object_id": _prop.object_id,
                    "polarity": _prop.polarity,
                }

            # DEF-KNOW (FIX-K3): клейм должен иметь опору в прожитом опыте
            # спикера (закон Мастера «знание только из прожитой жизни»).
            # Proposition, выдуманная decision-фазой из ничего (кейс тика 5:
            # Lusya -> {player, attacked, maid_lusya} при нулевом опыте с
            # игроком), не улетает в диалог: клейм снимается, интент
            # демотируется до безобидного. Опора = собственное действие
            # (свою жизнь человек знает) ИЛИ опыт с сущностью: воспоминания
            # с target_id сущности, claims парной сессии, имя сущности в
            # воспоминаниях. Истинность предиката дальше проверяет P5-B
            # verifier — здесь отсеиваются только клеймы «из ничего».
            if _prop_data and _intent_type in ("spread_rumor", "warn", "intimidate", "accuse", "report"):
                try:
                    _g_subject = str(_prop_data.get("subject_id", "") or "")
                    _g_object = str(_prop_data.get("object_id", "") or "")
                    _g_self = _g_subject == intent.speaker or _g_subject in ("", "unknown")
                    _g_experienced = False
                    if not _g_self and _memory_mgr is not None:
                        _g_ids = {i for i in (_g_subject, _g_object) if i and i != "unknown"}
                        _g_pred = str(_prop_data.get("predicate", "") or "")
                        try:
                            # DEF-GROUND (FIX-K5): не любой claim в парной
                            # сессии, а клейм ТОГО ЖЕ предиката — болтовня о
                            # погоде не доказывает нападение.
                            _g_sess = _memory_mgr.get_dialogue_session_pair(ctx.campaign_id, intent.speaker, _g_object)
                            for _g_c in list(_lg_la(_g_sess, "claims", []) or []):
                                _g_cp = _lg_la(_g_c, "proposition", None)
                                _g_cpred = (
                                    _lg_la(_g_cp, "predicate", None)
                                    if _g_cp is not None
                                    else _lg_la(_g_c, "predicate", None)
                                )
                                _g_cpred_v = str(getattr(_g_cpred, "value", _g_cpred) or "")
                                if not _g_pred or not _g_cpred_v or _g_cpred_v == _g_pred:
                                    _g_experienced = True
                                    break
                        except Exception as _cg_err:
                            logger.warning(
                                "[CLAIM-GROUND] session-pair check failed: speaker=%s object=%s: %s",
                                intent.speaker,
                                _g_object,
                                _cg_err,
                            )
                        if not _g_experienced:
                            # DEF-GROUND (FIX-K5): слышал имя - не видел
                            # действие. Для угрозных предикатов опора обязана
                            # содержать лексику действия в воспоминании.
                            _g_lex = {
                                "attacked": ("напал", "напад", "атак", "ударил", "удар", "драк", "схватил"),
                                "stole": ("украл", "краж", "стащил", "своровал"),
                            }.get(_g_pred, ())
                            try:
                                _g_narr = _memory_mgr.load_narrative_from_sqlite(ctx.campaign_id, intent.speaker) or ()
                                for _g_m in _g_narr:
                                    _g_tid = str(_lg_la(_g_m, "target_id", "") or "")
                                    _g_sum = str(
                                        _lg_la(_g_m, "summary", "") or _lg_la(_g_m, "description", "") or ""
                                    ).lower()
                                    if _g_tid in _g_ids or any(i.lower() in _g_sum for i in _g_ids):
                                        if not _g_lex or any(w in _g_sum for w in _g_lex):
                                            _g_experienced = True
                                            break
                            except Exception as _cg_err2:
                                logger.warning(
                                    "[CLAIM-GROUND] narrative check failed: speaker=%s pred=%s: %s",
                                    intent.speaker,
                                    _g_pred,
                                    _cg_err2,
                                )
                    if not _g_experienced and _intent_type in ("spread_rumor", "report"):
                        # B4-BELIEF-GROUND (вердикт Мастера, FIX-2): убеждение
                        # спикера — легальная опора пересказа: услышанное =
                        # прожитый опыт. Факт ≠ убеждение: клейм уходит as-is
                        # с исходным provenance, истинность проверяет P5-B.
                        try:
                            from app.services.npc.epistemic_context_resolver import (
                                REPORT_CONFIDENCE_THRESHOLD,
                            )

                            _g_store = _lg_la(orchestrator, "_epistemic_store", None)
                            if _g_store is not None:
                                for _g_rec in _g_store.get_all_for_agent(intent.speaker):
                                    _g_rp = _lg_la(_g_rec, "proposition", None)
                                    if _g_rp is None:
                                        continue
                                    _g_rsubj = str(_lg_la(_g_rp, "subject_id", "") or "")
                                    _g_robj = str(_lg_la(_g_rp, "object_id", "") or "")
                                    _g_rpred = str(
                                        _lg_la(_g_rp.predicate, "value", _lg_la(_g_rp, "predicate", "")) or ""
                                    )
                                    _g_rpol = bool(_lg_la(_g_rp, "polarity", True))
                                    _g_rconf = float(_lg_la(_g_rec, "confidence", 0.0) or 0.0)
                                    if (
                                        _g_rsubj == _g_subject
                                        and _g_robj == _g_object
                                        and _g_rpred == _g_pred
                                        and _g_rpol == bool(_prop_data.get("polarity", True))
                                        and _g_rconf >= REPORT_CONFIDENCE_THRESHOLD
                                    ):
                                        _g_experienced = True
                                        break
                        except Exception as _cg_err3:
                            logger.warning(
                                "[CLAIM-GROUND] belief check failed: speaker=%s pred=%s: %s",
                                intent.speaker,
                                _g_pred,
                                _cg_err3,
                            )
                    if not (_g_self or _g_experienced):
                        logger.info(
                            "[CLAIM-GROUND] suppressed: no memory backing speaker=%s intent=%s prop=%s",
                            intent.speaker,
                            _intent_type,
                            _prop_data,
                        )
                        _prop_data = None
                        if _intent_type == "spread_rumor":
                            _intent_type = "talk"
                        elif _intent_type in ("warn", "intimidate", "accuse"):
                            _intent_type = "approach"
                except Exception as _cg_e:
                    logger.warning("[CLAIM-GROUND] ground-check failed: %s", _cg_e)

            # K24b: кулдаун инициативных диалогов. Ключ — фактический тип
            # (после CLAIM-GROUND демотации) и цель. player_reply не гейтится:
            # ответы игроку — отдельный intent_type (intent_profiles).
            if _target_id and _intent_type != "player_reply":
                _cd_store = ctx.scene_state.setdefault("dialogue_cooldowns", {})
                _cd_npc = _cd_store.setdefault(str(intent.speaker), {})
                _cd_key = "%s:%s" % (_intent_type, _target_id)
                _cd_last = int(_cd_npc.get(_cd_key, -(10**9)))
                if ctx.tick_number - _cd_last < DIALOGUE_COOLDOWN_TICKS:
                    logger.info(
                        "[DIALOGUE_COOLDOWN] suppressed npc=%s intent=%s target=%s age=%d",
                        intent.speaker,
                        _intent_type,
                        _target_id,
                        ctx.tick_number - _cd_last,
                    )
                    continue
                _cd_npc[_cd_key] = ctx.tick_number

            _req = DialogueRequest(
                topic=intent.topic,
                target_id=cast(str, _target_id),  # mypy: audience-ветка гарантирует str
                exposure=intent.exposure_level,
                intent_type=_intent_type,
                emotional_state=intent.emotional_state,
                npc_npc_context=_history_text,
                thread_id=_thread_id,
                prepared_prompt=_prepared_prompt,
                proposition=_prop_data,
                # EMB-1 E1.1 (SPEAK-GATE): тело едет с задачей (ТЗ E1.1 п.1).
                can_speak=_can_speak,
                can_move=_can_move,
            )

            # M-30 FIX: Добавляем counter в task_id для предотвращения коллизий
            _task_counter = len(ctx.communication_intents)
            _task = QueuedTask(
                task_id=f"task-{ctx.tick_number}-{intent.speaker}-{_task_counter}-dlg",
                tick=ctx.tick_number,
                counter=_task_counter,
                kind=TaskKind.DIALOGUE,
                priority=TaskPriority.NORMAL,
                creator_system="DecisionHub",
                owner_id=intent.speaker,
                target_ids=[intent.target_id] if intent.target_id else [],
                payload=_req,
                created_tick=ctx.tick_number,
            )

            if "pending_tasks" not in ctx.scene_state:
                ctx.scene_state["pending_tasks"] = []

            # M-29 FIX: Очищаем pending_tasks от старых задач (оставляем только текущего тика)
            # S203.4 (terminal-mapping v2): вычищенные = тихая смерть → EXPIRED
            # строго по executor_ref (mirror_task_expired_by_ref).
            from app.services.action.commitment_registry import CommitmentRegistry

            for _old in ctx.scene_state["pending_tasks"]:
                if _old.get("tick", 0) < ctx.tick_number - 1:
                    CommitmentRegistry.mirror_task_expired_by_ref(
                        ctx.scene_state,
                        _old.get("owner_id", ""),
                        _old.get("task_id", ""),
                        ctx.tick_number,
                    )
            ctx.scene_state["pending_tasks"] = [
                t for t in ctx.scene_state["pending_tasks"] if t.get("tick", 0) >= ctx.tick_number - 1
            ]
            # Ручная сериализация, чтобы избежать проблем с frozen dataclasses и Enums
            _task_dict: Dict[str, Any] = {
                "task_id": _task.task_id,
                "tick": _task.tick,
                "counter": _task.counter,
                "kind": _task.kind.value,
                "priority": _task.priority.value,
                "state": _task.state.value,
                "creator_system": _task.creator_system,
                "owner_id": _task.owner_id,
                "target_ids": _task.target_ids,
                "payload": {
                    "topic": _req.topic,
                    "target_id": _req.target_id,
                    "exposure_semantic": _req.exposure.semantic,
                    "intent_type": _req.intent_type,
                    "emotional_state": _req.emotional_state,
                    "npc_npc_context": _req.npc_npc_context,
                    "thread_id": _req.thread_id,
                    "prepared_prompt": _req.prepared_prompt,  # V8-DLG-10 FIX
                    "proposition": _req.proposition,  # S197: Добавлено для сериализации
                    # EMB-1 E1.1 (SPEAK-GATE): гейты тела переживают сериализацию
                    # задачи (без этого флаг умирал здесь, реконструкция
                    # дефолтила True — гейт молчал на async-пути).
                    "can_speak": _req.can_speak,
                    "can_move": _req.can_move,
                },
                "created_tick": _task.created_tick,
            }
            ctx.scene_state["pending_tasks"].append(_task_dict)
            import os as _b4diag_os

            if _b4diag_os.environ.get("B4_PROP_DIAG"):
                logger.info(
                    "[B4_PROP] stage=post_decision speaker=%s intent=%r prop=%r",
                    intent.speaker,
                    _intent_type,
                    _task_dict["payload"].get("proposition"),
                )
            # S203.4 (Ц1, D-8): canonical-класс = produces_claim ∨ proposition —
            # получает владельца; ambient — non-ownership Sims-слой (ADR-O-365).
            from app.domain.intent_profiles import produces_claim

            if produces_claim(_intent_type) or bool(_task_dict["payload"].get("proposition")):
                from app.domain.action_priority import resolve_candidate_priority
                from app.services.action.commitment_registry import CommitmentRegistry

                CommitmentRegistry.mirror_task_committed(
                    ctx.scene_state,
                    ctx.tick_number,
                    intent.speaker,
                    cause=f"dialogue_task:{_intent_type}",
                    task_id=_task.task_id,
                    priority=resolve_candidate_priority(intent_type=_intent_type),
                )
            continue

        event = adapter.to_event(intent)

        # ADR-O-310: Windup Write Gate (S209: параметризован attack|steal)
        _gate_intent_type = getattr(intent, "intent_type", "")  # noqa: ENIGMA002
        if _gate_intent_type in ("attack", "steal"):
            from app.domain.action_windup import ActionWindup, WindupStatus

            _actor_id = getattr(intent, "speaker", "")  # noqa: ENIGMA002
            _target_id = getattr(intent, "target_id", "")  # noqa: ENIGMA002

            if _actor_id and _target_id:
                # S203.4 (Э6, Н-40): персистентность через scene_state (строковый
                # ключ; tuple-ключ не сериализуется в JSON). F3.
                _wkey = _windup_key(ctx.campaign_id, _actor_id)
                _windup_store = ctx.scene_state.setdefault(_KEY_WINDUP_REGISTRY, {})
                _windup_list = _windup_store.setdefault(_wkey, [])

                # B1.5-FIX: Защита от накопления (Deduplication).
                _has_active = any(
                    w["target_id"] == _target_id
                    and w["action_type"] == _gate_intent_type
                    and w["status"] == WindupStatus.PENDING.value
                    for w in _windup_list
                )

                if not _has_active:
                    # S203.4 (Э5-c): зеркало владения ДО windup — commitment_id
                    # становится held_intent_id (детерминизм, закон №4; Н-31 не
                    # размножается). Коллизия → legacy uuid4-путь без владения.
                    from app.services.action.commitment_registry import CommitmentRegistry

                    _w_cm = CommitmentRegistry.mirror_windup_committed(
                        ctx.scene_state,
                        ctx.tick_number,
                        _actor_id,
                        action_type=_gate_intent_type,
                        target_id=_target_id,
                        cause=f"windup:{_gate_intent_type}",
                    )
                    _intent_id = _w_cm["commitment_id"] if _w_cm else uuid.uuid4().hex
                    # S203.4 (Э6): held intent → scene_state (персистентность).
                    _held_store = ctx.scene_state.setdefault(_KEY_HELD_INTENTS, {})
                    _held_store[_intent_id] = intent.to_dict()

                    from app.core.constants import (
                        ATTACK_WINDUP_DURATION_TICKS,
                        STEAL_WINDUP_DURATION_TICKS,
                    )

                    # S209: steal — windowed action: 2 тика подкрадывания =
                    # окно, где свидетель может заметить подготовку (драматургия slice).
                    _is_steal = _gate_intent_type == "steal"
                    windup = ActionWindup(
                        actor_id=_actor_id,
                        target_id=_target_id,
                        action_type=_gate_intent_type,
                        started_tick=ctx.tick_number,
                        duration_ticks=(STEAL_WINDUP_DURATION_TICKS if _is_steal else ATTACK_WINDUP_DURATION_TICKS),
                        status=WindupStatus.PENDING,
                        held_intent_id=_intent_id,
                    )
                    # S203.4 (Э6): windup → scene_state как dict (персистентность).
                    _windup_list.append(windup.to_dict())
                    windups_created += 1

                    continue

        bus.publish(event)
        converted += 1

    logger.info(f"[TICK_ORCH] Фаза 6: {converted} intents → EventDTO, {windups_created} windups created")


def _gate_type_is_object_action(action_type: str) -> bool:
    """S209: действия, чья цель — объект мира, а не сущность (кража).
    Расширение списка — с мини-ADR на каждое новое действие."""
    return action_type in ("steal",)


def run_phase_7_windup_resolution(ctx: Any, orchestrator: Any) -> None:
    """ADR-O-310: Windup Execution Gate.

    Проверяет self._windup_registry на завершённые подготовки.
    Если windup завершён (started_tick + duration_ticks <= ctx.tick_number),
    реконструирует CommunicationIntent из ActionCommitment и передаёт в IntentEventAdapter.
    """
    from app.domain.action_commitment import INTERRUPT_G3_OBJECT_REJECT
    from app.domain.action_windup import ActionWindup, WindupStatus
    from app.services.events.event_bus import get_event_bus
    from app.services.events.intent_event_adapter import IntentEventAdapter
    from app.services.world.g3_executor import (
        G3Status,
        execute_object_action,
    )

    bus = get_event_bus()
    adapter = IntentEventAdapter()
    executed_windups = 0

    # S203.4 (Э6, Н-40): чтение из scene_state (персистентность).
    _windup_store = ctx.scene_state.get(_KEY_WINDUP_REGISTRY) or {}
    _held_store = ctx.scene_state.get(_KEY_HELD_INTENTS) or {}

    for _wkey, _windup_dicts in list(_windup_store.items()):
        # F3: обратный трансформ строкового ключа
        _parts = _wkey.split("::", 1)
        if len(_parts) != 2:
            continue
        _campaign_id, _actor_id = _parts
        if _campaign_id != ctx.campaign_id:
            continue

        updated_windups = []
        for _wdict in _windup_dicts:
            windup = ActionWindup.from_dict(_wdict)
            # G3 (ADR-O-410): причина INTERRUPTED этого windup
            # (пусто = устоявшаяся семантика stale-интента).
            _g3_interrupt_reason = ""
            if windup.status == WindupStatus.PENDING:
                if windup.started_tick + windup.duration_ticks <= ctx.tick_number:
                    # DEBT-310.1: Windup completed! Pure release of held intent.
                    if windup.held_intent_id:
                        _held_dict = _held_store.pop(windup.held_intent_id, None)
                        if _held_dict:
                            from app.domain.communication import CommunicationIntent

                            _held_intent = CommunicationIntent.from_dict(_held_dict)
                            _actor_id = getattr(_held_intent, "speaker", "")  # noqa: ENIGMA002
                            _target_id = getattr(_held_intent, "target_id", "")  # noqa: ENIGMA002

                            # DEBT-310.2: Minimal Guard - Stale Intent Validation
                            _is_stale = False
                            _reason = ""

                            # 1. Actor validation
                            _actor_dict = next(
                                (
                                    n
                                    for n in ctx.all_npcs_raw
                                    if n.get("npc_id") == _actor_id or n.get("id") == _actor_id
                                ),
                                None,
                            )
                            if not _actor_dict:
                                _is_stale, _reason = True, "actor_missing"
                            elif _actor_dict.get("body_state", {}).get("life_status") == "DEAD":
                                _is_stale, _reason = True, "actor_dead"

                            # 2. Target validation (if actor is valid)
                            if not _is_stale and _target_id:
                                if _target_id == "player":
                                    if "player" not in ctx.scene_state.get("npc_positions", {}):
                                        _is_stale, _reason = (
                                            True,
                                            "target_player_missing",
                                        )
                                elif _gate_type_is_object_action(windup.action_type):
                                    # S209: кража целит в ОБЪЕКТ мира (сундук, золото),
                                    # не в сущность. Валидация существования живой цели
                                    # неприменима: объект не обязан быть в npc_positions.
                                    # Наличие цели — ответственность DecisionHub
                                    # (target resolve на этапе выбора интента).
                                    pass
                                else:
                                    _target_dict = next(
                                        (
                                            n
                                            for n in ctx.all_npcs_raw
                                            if n.get("npc_id") == _target_id or n.get("id") == _target_id
                                        ),
                                        None,
                                    )
                                    if _target_dict and _target_dict.get("body_state", {}).get("life_status") == "DEAD":
                                        _is_stale, _reason = True, "target_dead"
                                    elif not _target_dict and _target_id not in ctx.scene_state.get(
                                        "npc_positions", {}
                                    ):
                                        _is_stale, _reason = True, "target_missing"

                            if _is_stale:
                                logger.info(
                                    f"[PHASE_7][STALE_INTERRUPT] npc={_actor_id} target={_target_id} reason={_reason}"
                                )
                                windup = dataclasses.replace(windup, status=WindupStatus.INTERRUPTED)
                            else:
                                # G3 (ADR-O-410): объектная цель — исполнитель
                                # мира ДО проекции-события (D4: событие =
                                # утверждение факта, не намерения). SKIP —
                                # passthrough существующего пути (D7a).
                                _g3 = execute_object_action(
                                    ctx.scene_state,
                                    windup.action_type,
                                    _actor_id,
                                    _target_id,
                                    ctx.tick_number,
                                )
                                if _g3.status is G3Status.G3_REJECT:
                                    logger.info(
                                        f"[PHASE_7][G3_REJECT] npc={_actor_id} target={_target_id} reason={_g3.reason}"
                                    )
                                    _g3_interrupt_reason = INTERRUPT_G3_OBJECT_REJECT
                                    windup = dataclasses.replace(windup, status=WindupStatus.INTERRUPTED)
                                else:
                                    event = adapter.to_event(_held_intent)
                                    bus.publish(event)
                                    executed_windups += 1
                                    windup = dataclasses.replace(windup, status=WindupStatus.COMPLETED)
                        else:
                            windup = dataclasses.replace(windup, status=WindupStatus.COMPLETED)
                    else:
                        windup = dataclasses.replace(windup, status=WindupStatus.COMPLETED)
            # S203.4 (Э5-c terminals): windup достиг терминала — зеркало.
            # Одна точка после всего if/else (4 ветки COMPLETED + 1 INTERRUPTED).
            if windup.status == WindupStatus.INTERRUPTED:
                from app.domain.action_commitment import INTERRUPT_WINDUP_STALE_INTENT
                from app.services.action.commitment_registry import CommitmentRegistry

                CommitmentRegistry.mirror_task_terminal(
                    ctx.scene_state,
                    windup.actor_id,
                    ctx.tick_number,
                    "INTERRUPTED",
                    interrupt_reason=(_g3_interrupt_reason or INTERRUPT_WINDUP_STALE_INTENT),
                    executor="windup",
                )
            elif windup.status == WindupStatus.COMPLETED:
                from app.services.action.commitment_registry import CommitmentRegistry

                CommitmentRegistry.mirror_task_terminal(
                    ctx.scene_state,
                    windup.actor_id,
                    ctx.tick_number,
                    "COMPLETED",
                    executor="windup",
                )

            if windup.status == WindupStatus.PENDING:
                updated_windups.append(windup)

        # H-37 FIX: Сохраняем PENDING для audit trail (COMPLETED/INTERRUPTED
        # отфильтрованы выше). S203.4 (Э6): запись в scene_state (персистентность).
        _windup_store[_wkey] = [w.to_dict() for w in updated_windups] if updated_windups else []
        if not _windup_store[_wkey]:
            del _windup_store[_wkey]

    if executed_windups > 0:
        logger.info(f"[TICK_ORCH] Фаза 7: {executed_windups} windups executed (EventDTO published)")


def _prop_target_in_reach(scene_state: dict, speaker_id: str, target_id: str) -> bool:
    """COGNITIVE-CONTINUITY-01: клейм доставляем, если адресат в пределах речи
    (SSOT exposure 'normal' = 6.0 м, domain/communication.py) и в той же локации.
    Иначе — approach: NPC сначала подходит (существующее движение).
    Fail-closed: любая ошибка/отсутствие данных → False → approach."""
    try:
        _positions = scene_state.get("npc_positions", {})
        _sp = _positions.get(speaker_id, {})
        _tp = _positions.get(target_id, {})
        if not _sp or not _tp:
            return False
        _s_pos = str(_sp.get("position", ""))
        _t_pos = str(_tp.get("position", ""))
        if _s_pos.split(":")[0] != _t_pos.split(":")[0]:
            return False
        _s_local = _sp.get("local_position")
        _t_local = _tp.get("local_position")
        if _s_local is None or _t_local is None:
            return False
        import math

        # FIX: local_position is dict {"x":.., "y":..} — use .get(), not [0]/[1]
        _sx = _s_local.get("x", 0.0) if isinstance(_s_local, dict) else _s_local[0]
        _sy = _s_local.get("y", 0.0) if isinstance(_s_local, dict) else _s_local[1]
        _tx = _t_local.get("x", 0.0) if isinstance(_t_local, dict) else _t_local[0]
        _ty = _t_local.get("y", 0.0) if isinstance(_t_local, dict) else _t_local[1]
        return math.hypot(_sx - _tx, _sy - _ty) <= 6.0
    except Exception as _e:
        import logging

        logging.getLogger(__name__).warning(f"[PROP_TARGET_IN_REACH] failed for {speaker_id}->{target_id}: {_e}")
        return False
