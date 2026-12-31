"""
path: /backend/app/services/execution/dialogue_executor.py
Назначение: Исполнитель задач типа DIALOGUE. Вызывает LLM (или заглушку) и возвращает артефакт.
Зависимости: app.domain.execution, app.domain.communication
Основные сущности: DialogueExecutor
"""

from __future__ import annotations

import logging
from typing import Any, Callable, Iterable, Optional

from app.core.loud_getattr import loud_getattr as _loud_getattr  # шаг 2.14: единый хелпер §1.2
from app.domain.communication import DialogueRequest
from app.domain.disclosure import (
    DisclosureContext,
    InteractionPressure,
    SocialTarget,
    SocialTargetKind,
)
from app.domain.execution import Artifact, QueuedTask
from app.domain.intent_profiles import (
    get_materialization_class,
    requires_dialogue_context,
    requires_llm_materialization,
)
from app.domain.player_epistemics import SurfaceEvent, SurfaceKind
from app.services.npc.disclosure_decision import decide_disclosure
from app.services.npc.knowledge_retrieval import retrieve_knowledge
from app.services.npc.npc_loader import load_l2_state_from_runtime_dict

logger = logging.getLogger(__name__)

_L_TIMEOUT_SEC: float = 30.0  # 021 calibration (ARCH-022 timeout)

# C1 (Dialogue Pipeline Integrity, вердикт Мастера 2026-12-26): служебная
# директива ретрая живёт ТОЛЬКО в system-канале генерации (prompt isolation) —
# в теле диалогового промпта технике нет места, модели нечего «переигрывать»
# в реплику (инцидент: Горан выдал директиву как свою речь, live hits7 шаг 9).
_LANG_RETRY_DIRECTIVE: str = (
    "[СЛУЖЕБНОЕ ПРАВИЛО ГЕНЕРАЦИИ (не часть ролевой игры): ответ — только "
    "кириллицей, ни одного латинского слова; короткая живая реплика персонажа, "
    "новая по смыслу; служебные строки и формат журнала не воспроизводить.]"
)


class DialogueContractViolation(Exception):
    """Нарушение контракта диалоговой системы (например, отсутствие STM)."""

    pass


class DialogueExecutor:
    """
    Исполнитель диалоговых задач.
    В продакшене вызывает LlmProvider. Соблюдает Эпистемический Барьер (ADR-TZ08-6).
    """

    def __init__(
        self,
        router: Any = None,
        context_provider: Optional[Callable[[str, str], dict]] = None,
        belief_store: Any = None,
        memory_manager: Any = None,
        confession_parser: Any = None,  # V8-MVP-12 FIX
        discovery_bridge: Any = None,  # P6/E1 (S255): Bridge — владелец перехода
        npc_states_provider: Any = None,  # P6/E1: Callable[[cid], list[dict]]
        relationship_provider: Any = None,  # P6/E1: Callable[[cid, k, r], dict]
        subject_resolver: Any = None,  # P6/E1: Callable[[topic], SubjectRef]
        epistemic_store: Any = None,  # COGNITIVE-CONTINUITY-01: for cognition block
    ) -> None:
        self._router = router
        self._memory_manager = memory_manager
        self._get_context = context_provider or (lambda npc_id, camp_id: {"name": npc_id, "description": ""})
        self._belief_store = belief_store
        self._confession_parser = confession_parser
        # P6/E1 (S255): игрок-контур (late-binding: set_epistemic_wiring)
        self._discovery_bridge = discovery_bridge
        self._npc_states_provider = npc_states_provider
        self._relationship_provider = relationship_provider
        self._subject_resolver = subject_resolver
        self._epistemic_store = epistemic_store  # COGNITIVE-CONTINUITY-01
        # L-02: Валидатор реплик NPC
        from dataclasses import dataclass, field
        from uuid import uuid4

        from app.services.verbalization.response_validator import ResponseValidator

        @dataclass
        class NpcContract:
            system_prompt: str = ""
            user_prompt: str = ""
            max_sentences: int = 4
            contract_id: str = field(default_factory=lambda: uuid4().hex[:8])
            _forbidden_tuple: tuple[str, ...] = (
                "описывать действия за других",
                # NPC_SPEECH_SILENCE FIX: удалено "задавать вопросы игроку напрямую" —
                # NPC может задавать вопросы игроку в естественном диалоге
                # («Чего изволите?», «Как тебя зовут?»). _check_forbidden проверяет
                # подстроку в тексте NPC — если NPC говорит «хочешь спросить?»,
                # подстрока «задавать вопросы» может матчится.
                "упоминать игру, симуляцию, интерфейс",
            )

            @property
            def forbidden_actions(self) -> list[str]:
                return list(self._forbidden_tuple)

            @property
            def violation_markers(self) -> dict[str, tuple[str, ...]]:
                """Шаг 2.5: кодом проверяется только четвертая стена.
                «описывать действия за других» — инструкция, не признак
                нарушения (без маркеров). «игру» в маркеры не включаем —
                коллизия основ с «игрок/играть»."""
                return {
                    "упоминать игру, симуляцию, интерфейс": (
                        "симуляци",
                        "симулятор",
                        "интерфейс",
                        "видеоигр",
                    ),
                }

        self._validator = ResponseValidator(NpcContract())

    def set_epistemic_wiring(
        self,
        discovery_bridge: Any = None,
        npc_states_provider: Any = None,
        relationship_provider: Any = None,
        subject_resolver: Any = None,
        epistemic_store: Any = None,
    ) -> None:
        """P6/E1 (S255): late-binding игрок-контура (прецеденты:
        set_spatial_query_service; S211 set_epistemic_resolver)."""
        if discovery_bridge is not None:
            self._discovery_bridge = discovery_bridge
        if npc_states_provider is not None:
            self._npc_states_provider = npc_states_provider
        if relationship_provider is not None:
            self._relationship_provider = relationship_provider
        if subject_resolver is not None:
            self._subject_resolver = subject_resolver
        if epistemic_store is not None:
            self._epistemic_store = epistemic_store

    def execute(self, task: QueuedTask) -> Iterable[Artifact]:
        if not isinstance(task.payload, DialogueRequest):
            logger.error(f"[DIALOGUE_EXEC] Invalid payload type: {type(task.payload)}")
            yield Artifact(
                task_id=task.task_id,
                success=False,
                result_type="error",
                data={},
                error_message="Invalid payload for DialogueExecutor",
            )
            return

        req = task.payload
        # A1 (RE-D2, вердикт Мастера): provenance текста — по ПРОИСХОЖДЕНИЮ,
        # не эвристикой по содержимому. "llm" ставится только в LLM-ветке;
        # детерминированная материализация (stub / requires_llm=False) содержит
        # machine-id латиницей BY DESIGN — LANG_LEAK (замок S292) к ней не
        # применяется: ложный ретрай звал LLM с потока петли → RE-D2.
        _text_source = "deterministic"
        # C1: инвариант «невалидная генерация ≠ игровое событие» — флаг отказа
        # от реплики (молчание/отклонение) для всех потребителей Artifact.
        _no_valid_response = False
        logger.debug(f"[DIALOGUE_EXEC] Executing task for {task.owner_id} -> {req.target_id} on topic '{req.topic}'")

        # EMB-1 E1.1 (SPEAK-GATE): тело не способно говорить — слова не
        # генерируются вовсе (экономия LLM, ТЗ EMB-1 §6 E1.1 п.2). Вместо
        # реплики — телесное молчание: NPC_SPOKE с text="…" (контракт
        # FIX-K15). Claim и disclosure-эмит не проходят: DISCOVERY IS
        # DELIVERY — доставка не состоялась. Дефолт True = fail-open.
        if not getattr(req, "can_speak", True):
            logger.info(f"[DIALOGUE_EXEC] speak-gate: {task.owner_id} cannot speak → silence '…' (no LLM)")
            yield Artifact(
                task_id=task.task_id,
                success=True,
                result_type="dialogue_line",
                data={
                    "speaker_id": task.owner_id,
                    "target_id": req.target_id,
                    "text": "…",
                    # C2.3 residue 1: телесный speak-gate означает отсутствие
                    # реплики, а не NPC_SPOKE с текстом-маркером. Materializer
                    # не публикует такой Artifact; настоящая реплика «…» при
                    # can_speak=True этот структурный флаг не получает.
                    "no_valid_response": True,
                    "exposure": req.exposure.semantic,
                    "topic": req.topic,
                    "emotional_state": req.emotional_state,
                    "proposition": None,
                    "claim_id": _loud_getattr(req, "claim_id", None),
                    "original_source_id": _loud_getattr(req, "original_source_id", None),
                    "intent_type": req.intent_type,
                    "text_source": "deterministic",
                },
            )
            return

        # S197: Извлекаем Proposition на верхнем уровне, чтобы он был доступен во всех ветках
        _proposition = getattr(req, "proposition", None)  # noqa: ENIGMA002
        import os as _b4diag_os

        if _b4diag_os.environ.get("B4_PROP_DIAG"):
            logger.info(
                "[B4_PROP] stage=executor speaker=%s intent=%r prop=%r",
                task.owner_id,
                req.intent_type,
                _proposition,
            )

        # P7-A: вердикт disclosure выносится ДО вербализации, РОВНО ОДИН
        # раз на реплику (инвариант Мастера). LLM вербализует, не решает.
        _verdict = self._resolve_disclosure_verdict(task, req)

        # Если роутер не задан (sandbox/test), возвращаем заглушку
        if self._router is None:
            logger.warning("[DIALOGUE_EXEC] ModelRouter is None! Fallback to stub.")
            text = f"[Заглушка] {task.owner_id} обращается к {req.target_id} по теме: '{req.topic}'"
        elif (
            not requires_llm_materialization(req.intent_type)
            and get_materialization_class(req.intent_type) == "silent"
        ):
            # LLM-MATERIALIZATION-001 (улика 2026-12-31, прогон postfix-4):
            # немой класс (approach, change_role, ... — механика тела) НЕ
            # публикует реплику-заглушку. Раньше заглушки («[approach] X -> Y:
            # наблюдение») уходили NPC_SPOKE → EventMemory → промпт-блок
            # «[Ты помнишь из прожитой жизни]» заполнялся журнальным мусором →
            # 8B-модель копировала нотацию журнала → repeat-шторм валидатора
            # (8 фоллбэков за 16 с) → реплики терялись. Контракт C2.3/FIX-K15
            # (тот же, что speak-gate): no_valid_response — materializer не
            # публикует, память чиста; действие видно телом и маркерами.
            logger.info(
                f"[DIALOGUE_EXEC] silent-gate: {task.owner_id} intent={req.intent_type!r} → телесное молчание (no LLM, no NPC_SPOKE)"
            )
            yield Artifact(
                task_id=task.task_id,
                success=True,
                result_type="dialogue_line",
                data={
                    "speaker_id": task.owner_id,
                    "target_id": req.target_id,
                    "text": "…",
                    "no_valid_response": True,
                    "exposure": req.exposure.semantic,
                    "topic": req.topic,
                    "emotional_state": req.emotional_state,
                    "proposition": None,
                    "claim_id": _loud_getattr(req, "claim_id", None),
                    "original_source_id": _loud_getattr(req, "original_source_id", None),
                    "intent_type": req.intent_type,
                    "text_source": "deterministic",
                },
            )
            return
        elif not requires_llm_materialization(req.intent_type) and not (
            req.intent_type == "spread_rumor" and _proposition is not None
        ):
            # S199.2: Детерминированная материализация для claim-producing интентов без LLM
            text = f"[{req.intent_type}] {task.owner_id} -> {req.target_id}: {req.topic}"
        else:
            # ENIGMA-ARCH-022: LLM Execution Timeout.
            # Использует существующий cancellation boundary (router._abort_generation).
            # В будущем LLM_TIMEOUT_SEC будет вынесен в CalibrationProfile.
            import threading

            _timer = threading.Timer(_L_TIMEOUT_SEC, self._router._abort_generation)

            try:
                _timer.start()
                _text_source = "llm"
                text = self._generate_with_router(task, req, _verdict)
            except DialogueContractViolation as e:
                logger.warning(f"[DIALOGUE_EXEC] Contract violated: {e}")
                # BUGFIX: Возвращаем error artifact, а не success, т.к. текст не сгенерирован
                yield Artifact(task_id=task.task_id, success=False, result_type="error", data={}, error_message=str(e))
                return
            except Exception as e:
                logger.error(f"[DIALOGUE_EXEC] LLM call failed (timeout or error) for {task.owner_id}: {e}")
                # B5-D2 FIX: spread_rumor + proposition — fallback to deterministic stub
                # when LLM fails. Social event (NPC_SPOKE + COMMUNICATION_CLAIM) must
                # complete regardless of LLM availability. Proposition is preserved
                # in artifact.data["proposition"] for materializer.
                if req.intent_type == "spread_rumor" and _proposition is not None:
                    # Stage B Observability: preserve llm_materialization_failed
                    try:
                        from app.services.logging_tools import jsonl_log

                        jsonl_log(
                            {
                                "level": "ERROR",
                                "agent": "template_fallback",
                                "fallback_reason": "llm_materialization_failed",
                                "npc_id": task.owner_id,
                                "intent_type": req.intent_type,
                                "target_id": req.target_id,
                                "error": str(e),
                            }
                        )
                    except Exception:
                        logger.debug("[OBS] llm_materialization_failed observability skipped (non-critical)")
                    # B5-D2 FIX: log that fallback was used
                    try:
                        from app.services.logging_tools import jsonl_log

                        jsonl_log(
                            {
                                "level": "WARNING",
                                "agent": "spread_rumor_fallback",
                                "fallback_reason": "spread_rumor_fallback_used",
                                "npc_id": task.owner_id,
                                "intent_type": req.intent_type,
                                "target_id": req.target_id,
                                "error": str(e),
                            }
                        )
                    except Exception:
                        logger.debug("[OBS] spread_rumor_fallback_used observability skipped (non-critical)")
                    logger.warning(
                        f"[DIALOGUE_EXEC] LLM failed for spread_rumor, falling back to deterministic stub: {e}"
                    )
                    text = f"[spread_rumor] {task.owner_id} -> {req.target_id}: {req.topic}"
                    # Don't return — continue to yield SUCCESS Artifact (L269-283)
                else:
                    # Original error handling for other intents
                    try:
                        from app.services.logging_tools import jsonl_log

                        jsonl_log(
                            {
                                "level": "ERROR",
                                "agent": "template_fallback",
                                "fallback_reason": "llm_materialization_failed",
                                "npc_id": task.owner_id,
                                "intent_type": req.intent_type,
                                "target_id": req.target_id,
                                "error": str(e),
                            }
                        )
                    except Exception:
                        logger.debug("[OBS] llm_materialization_failed observability skipped (non-critical)")
                    yield Artifact(
                        task_id=task.task_id,
                        success=False,
                        result_type="error",
                        data={},
                        error_message=f"LLM execution failed: {e}",
                    )
                    return
            finally:
                _timer.cancel()

        if not text or not text.strip():
            yield Artifact(
                task_id=task.task_id,
                success=False,
                result_type="error",
                data={},
                error_message="LLM failed or returned empty text (stub avoided).",
            )
            return
        text = text.strip()

        # №3 (S292): language-leak gate. Русскоязычный мир — латинные вставки
        # LLM («Give me a name») ломают нарратив. Честная деградация (ADR-113):
        # измерить → один ретрай с усиленной директивой → при повторе лог+паблиш
        # как есть (не маскируем, не режем слова).
        import re as _re

        # RM-LEAD-ARROW: адресатный префикс модели («Имя → адресат: »)
        # тоже срезаем — модель копирует формат адресации из промпта.
        _lead_name_re = _re.compile(
            r"^[A-ZА-ЯЁ][\wа-яА-ЯёЁ\-' ]{0,48}(?:\s*(?:\u2192|->)\s*[\wа-яА-ЯёЁ\- ]{1,48})?:\s+"
        )
        if _lead_name_re.match(text):
            text = _lead_name_re.sub("", text, count=1).strip()
        _raw_before_clean = text
        text = _re.sub(r"\*[^*\n]{0,200}\*", " ", text)
        text = _re.sub(r"\s{2,}", " ", text).strip()
        if not text:
            text = _raw_before_clean

        def _latin_share(s: str) -> float:
            _words = [w for w in _re.split(r"\s+", s.strip()) if w]
            if not _words:
                return 0.0
            _latin = sum(1 for w in _words if _re.search(r"[A-Za-z]", w))
            return _latin / len(_words)

        # A1: LANG_LEAK гейтит ТОЛЬКО текст LLM-происхождения. Детерминированный
        # текст публикуется как есть (machine-id ≠ language leak).
        if _text_source == "llm" and _latin_share(text) >= 0.25:
            logger.warning(
                f"[LANG_LEAK] {task.owner_id}: latin_share={_latin_share(text):.2f} "
                f"text={text[:80]!r} — retry with reinforced directive"
            )
            _no_valid_response = False
            _retry_timer = None  # пред-связывание: finally ссылается всегда
            try:
                import threading as _th

                _retry_timer = _th.Timer(_L_TIMEOUT_SEC, self._router._abort_generation)
                _retry_timer.start()
                # C1: директива — в системный канал (prompt isolation),
                # тело диалогового промпта не перезаписывается.
                text = self._generate_with_router(task, req, _verdict, extra_directive=_LANG_RETRY_DIRECTIVE)
            except Exception as _retry_err:
                logger.error(f"[LANG_LEAK] retry failed for {task.owner_id}: {_retry_err}")
            finally:
                if _retry_timer is not None:
                    try:
                        _retry_timer.cancel()
                    except Exception as _cancel_err:
                        # L4 (S292): cancel-сбой логируется; ретрай уже завершён —
                        # исходная генерация не деградирует от этого отказа.
                        logger.debug(f"[LANG_LEAK] retry timer cancel skipped: {_cancel_err}")
        # A1: LANG_LEAK гейтит ТОЛЬКО текст LLM-происхождения. Детерминированный
        # текст публикуется как есть (machine-id ≠ language leak).
        # C1 (инвариант «невалидная генерация ≠ игровое событие»): латиница
        # после ретрая НЕ публикуется (прежде — «publishing as-is»): невалидная
        # генерация не становится репликой, памятью и свидетельством.
        if _text_source == "llm" and _latin_share(text) >= 0.25:
            logger.error(
                f"[LANG_LEAK] {task.owner_id}: retry still leaked "
                f"(share={_latin_share(text):.2f}) — NO_VALID_RESPONSE: реплика не публикуется"
            )
            text = "…"
            _no_valid_response = True

        # P6/E1 (S255): эмит — ТОЧКА УСПЕШНОЙ ДОСТАВКИ (DISCOVERY IS
        # DELIVERY: решение P5 материально только при доставленной
        # реплике; error-ветки выше не эмитят). Заменил вызов парсера
        # (V8-MVP-12): текст НЕ источник discovery — PROVENANCE, NOT
        # STRINGS. Писатель :109 — отдельным шагом ПОСЛЕ T8/T3.
        # C1 (инвариант Мастера): невалидная генерация (молчание/отказ)
        # НЕ создаёт свидетельства — доставка не состоялась, как в
        # speak-gate-ветке; эмит пропускается.
        if not _no_valid_response:
            self._emit_dialogue_outcome(task, req, _verdict)

        # B4-P5B-NAMEMAP: executor уже резолвит имена спикера — сохраняем
        # соответствие в Artifact, чтобы верификатор видел ту же картину.
        # Fail-open: ошибка резолва -> карта None -> верификация как прежде.
        _name_map: dict[str, str] | None = None
        if _proposition is not None:
            try:
                if isinstance(_proposition, dict):
                    _nm_subj = _proposition.get("subject_id", "")
                    _nm_obj = _proposition.get("object_id", "")
                else:
                    _nm_subj = _proposition.subject_id
                    _nm_obj = _proposition.object_id
                _name_map = {}
                if _nm_subj:
                    _name_map[_nm_subj] = self._resolve_name_for(task.campaign_id, task.owner_id, _nm_subj)
                if _nm_obj:
                    _name_map[_nm_obj] = self._resolve_name_for(task.campaign_id, task.owner_id, _nm_obj)
            except Exception as _nm_err:
                logger.warning("[B4-NAMEMAP] fail-open (без карты): %s", _nm_err)
                _name_map = None
        yield Artifact(
            task_id=task.task_id,
            success=True,
            result_type="dialogue_line",
            data={
                "speaker_id": task.owner_id,
                "target_id": req.target_id,
                "text": text,
                "exposure": req.exposure.semantic,
                "topic": req.topic,
                "emotional_state": req.emotional_state,
                "proposition": _proposition,  # S198 FIX: Сохраняем эпистемическое утверждение для COMMUNICATION_CLAIM
                "claim_id": _loud_getattr(req, "claim_id", None),
                "original_source_id": _loud_getattr(req, "original_source_id", None),
                "name_map": _name_map,  # B4-P5B-NAMEMAP: соответствие имён спикера для верификатора
                "intent_type": req.intent_type,  # S201 FIX: Пробрасываем intent_type для ClaimEventSubscriber fallback
                # STUB-JOURNAL (RM): провенанс текста — "llm" (живое перо) или
                # "deterministic" (болванка S199.2: "[{intent}] owner -> target:
                # topic"). Потребители решают по полю, что является прямой
                # речью, — data-driven, без парсинга текста (S292-замок цел).
                "text_source": _text_source,
                # C1 (инвариант «невалидная генерация ≠ игровое событие»):
                # True = реплики не было (молчание/отказ); память, убеждения
                # и свидетельства этот результат не потребляют.
                "no_valid_response": _no_valid_response,
            },
        )

    def _resolve_disclosure_verdict(self, task: QueuedTask, req: DialogueRequest) -> Any:
        """P7-A: ЕДИНСТВЕННОЕ вычисление вердикта на реплику — ДО слов.
        Гейты E1 (S255) сохранены дословно: bridge, target=='player',
        провайдеры, NPCState(owner), fail-open. Возвращает DisclosureOutcome
        или None (unwired/нет знания/ошибка = без эмита, как в E1)."""
        if self._discovery_bridge is None:
            return None
        if (req.target_id or "") != "player":
            return None
        if self._npc_states_provider is None or self._subject_resolver is None:
            logger.info("[P6_E1] wiring неполный (provider/resolver) — эмит пропущен")
            return None
        try:
            owner_raw = None
            for _n in self._npc_states_provider(task.campaign_id) or []:
                if isinstance(_n, dict):
                    if (_n.get("npc_id") or _n.get("id")) == task.owner_id:
                        owner_raw = _n
                        break
            if owner_raw is None:
                logger.info(f"[P6_E1] NPCState не найден: {task.owner_id}")
                return None
            owner_state = load_l2_state_from_runtime_dict(owner_raw)
            subject = self._subject_resolver(req.topic)
            items = retrieve_knowledge(owner_state, subject)
            if not items:
                return None
            rel: dict = {}
            if self._relationship_provider is not None:
                rel = self._relationship_provider(task.campaign_id, task.owner_id, "player") or {}
            pressure = 0.0
            if self._memory_manager is not None:
                try:
                    pressure = float(self._memory_manager.get_dialogue_pressure(task.campaign_id, task.owner_id))
                except Exception:
                    pressure = 0.0
            ctx = DisclosureContext(
                pressure=InteractionPressure.QUESTION,
                pressure_amount=pressure,
            )
            recipient = SocialTarget(SocialTargetKind.PERSON, "player")
            # P5 — один item на реплику: инвариант Мастера «один вердикт».
            # (E1 итерировал items; смена политики зафиксирована в досье.)
            return decide_disclosure(owner_state, recipient, rel, items[0], ctx)
        except Exception as e:
            logger.warning(f"[P6_E1] verdict resolve failed (fail-open): {e}", exc_info=True)
            return None

    def _emit_dialogue_outcome(self, task: QueuedTask, req: DialogueRequest, verdict: Any) -> None:
        """P7-A: эмит из УЖЕ вычисленного вердикта (точка доставки — та же,
        что в E1: DISCOVERY IS DELIVERY). Повторное вычисление вердикта
        здесь = DOUBLE TRUTH — запрещено (инвариант Мастера)."""
        if verdict is None or self._discovery_bridge is None:
            return
        if (req.target_id or "") != "player":
            return
        try:
            self._discovery_bridge.process(
                SurfaceEvent(
                    kind=SurfaceKind.DIALOGUE_OUTCOME,
                    tick=task.tick,
                    source_id=task.owner_id,
                    secret_id=verdict.secret_id,
                    disclosure_level=verdict.level,
                    subject_hint=req.topic,
                )
            )
        except Exception as e:
            logger.warning(f"[P6_E1] emit failed (fail-open): {e}", exc_info=True)

    def _format_causal_context(self, ledger: list) -> str:
        """CC-09: Format causal_ledger entries for LLM prompt.

        Показывает NPC ПОЧЕМУ его состояние изменилось:
        причина (source) + величина (delta) + тик.
        Не новый SSOT — читает существующий causal_ledger.
        """
        _FIELD_MAP = {
            "trust": "доверие",
            "fear": "страх",
            "hp": "здоровье",
            "stress": "напряжение",
            "anger": "гнев",
        }
        lines = []
        for entry in ledger[-10:]:
            if not isinstance(entry, dict):
                continue
            _field = str(entry.get("field", "") or "")
            _source = str(entry.get("source", "") or "")
            if not _field and not _source:
                continue  # CC-09: skip empty entries (no fabrication)
            _field_text = _FIELD_MAP.get(_field, _field)
            _delta = float(entry.get("delta", 0.0) or 0.0)
            _tick = entry.get("tick", 0)
            _sign = "+" if _delta > 0 else ""
            lines.append(f"  • {_field_text} изменилось на {_sign}{_delta:.1f} (причина: {_source}, тик: {_tick})")
        if lines:
            return "[Причины изменений твоего состояния]:\n" + "\n".join(lines)
        return ""

    def _format_contradictions(self, agent_id: str, campaign_id: str) -> str:
        """Priority 4 Part A: Format polarity=False records (negations/contradictions).

        Показывает NPC противоречивые сведения — опровержения:
        "Ты слышал, что X НЕ оскорблял Y (от Z, уверенность: 0.30)"
        Не разрешает противоречие — только expose для LLM.
        Не новый SSOT — читает существующий EpistemicStore.
        """
        if self._epistemic_store is None:
            return ""
        try:
            records = self._epistemic_store.get_all_for_agent(agent_id)
        except Exception as e:
            print(f"[DIALOGUE_EXECUTOR] _epistemic_store.get_all_for_agent(agent_id={agent_id}) failed: {e}")
            return ""
        negations = [r for r in records if not r.proposition.polarity]
        if not negations:
            return ""
        _PRED_MAP = {
            "insulted": "оскорблял",
            "stole": "воровал у",
            "attacked": "нападал на",
            "helped": "помогал",
            "asserts": "утверждал",
        }
        lines = []
        for r in negations[-5:]:
            _subj = r.proposition.subject_id
            _pred = r.proposition.predicate.value
            _obj = r.proposition.object_id
            _source = r.source_id
            _conf = r.confidence
            _subj_name = self._get_context(_subj, campaign_id).get("name", _subj) if _subj else _subj
            _obj_name = self._get_context(_obj, campaign_id).get("name", _obj) if _obj else _obj
            _source_name = self._get_context(_source, campaign_id).get("name", _source) if _source else _source
            _pred_text = _PRED_MAP.get(_pred, str(_pred))
            lines.append(
                f"  • Ты слышал, что {_subj_name} НЕ {_pred_text} {_obj_name} "
                f"(от {_source_name}, уверенность: {_conf:.2f})"
            )
        if lines:
            return "[Противоречивые сведения, о которых ты знаешь]:\n" + "\n".join(lines)
        return ""

    @staticmethod
    def _verdict_directive(verdict: Any) -> str:
        """P7-A: сериализация вердикта в поведенческую директиву промпта.
        P5 решил ЧТО; P7 вербализует КАК; LLM не решает (DisclosureLevel)."""
        from app.domain.disclosure import DisclosureLevel as _DL

        if verdict is None:
            return ""
        _texts = {
            _DL.REVEAL: "ты решил полностью раскрыть это знание — расскажи о нём прямо",
            _DL.PARTIAL: "ты решил сказать лишь часть — намекни на суть, не раскрывая деталей",
            _DL.HINT: "ты решил лишь намекнуть — не раскрывай, о чём речь",
            _DL.DENY: (
                "ты решил уклониться от ответа — НЕ раскрывай знание: это твоя тайна, и, выдав её "
                "постороннему, ты ставишь под удар себя. Не подтверждай её существование: уйди от "
                "темы, отшутись или соври правдоподобно"
            ),
            _DL.REDIRECT: "ты решил сменить тему — мягко уведи разговор в сторону",
        }
        _t = _texts.get(verdict.level)
        if _t is None:
            return ""
        return f"[ДИРЕКТИВА РАСКРЫТИЯ: {verdict.level.value.upper()}] {_t}."

    # DEF-KNOW (FIX-K1): закон Мастера «как в жизни» — если кто-то кого-то
    # не знает, то он его не знает. Имя чужой сущности известно viewer'у
    # только из прожитого опыта:
    #   1) своя сущность — себя человек знает;
    #   2) introduction-claims парной сессии («представился как X»);
    #   3) событийные воспоминания viewer'а — seed-автобиография и услышанное
    #      имя через мембрану слышимости (закон №3 Мастера).
    # Иначе — «незнакомец». Гейт влияет только на речь/мысли viewer'а:
    # настоящее имя остаётся в мире (снапшот, журнал).
    def _resolve_name_for(self, campaign_id: str, viewer_id: str, entity_id: str) -> str:
        try:
            if not entity_id:
                return ""
            if str(entity_id) in ("all", "unknown"):
                return str(entity_id)
            try:
                from app.domain.communication import SELF_TALK_SENTINEL

                if entity_id == SELF_TALK_SENTINEL:
                    return str(entity_id)
            except Exception as _ng_imp_err:
                logger.warning("[NAME-GATE] self-talk import failed: %s", _ng_imp_err)
            _base = self._get_context(campaign_id, entity_id) or {}
            _real = str(_base.get("name", "") or "").strip()
            if not viewer_id or str(viewer_id) == str(entity_id):
                return _real or str(entity_id)
            if not _real or _real.lower() == str(entity_id).lower():
                # имя не резолвится в человеческое — чужаку нечего показывать
                return "незнакомец"
            _needle = _real.lower()
            _mm = self._memory_manager
            if _mm is not None:
                # DEF-KNOW (FIX-K1-seed): носитель №4 «родная деревня».
                # Граф отношений (village_relations.json, сид из
                # автобиографий) — SSOT «кто с кем прожил жизнь».
                # Ребро viewer->entity в графе = знакомы с рождения.
                # Игрока в графе нет — для графа он чужак, пока не
                # познакомится (data-driven, без хардкора).
                try:
                    _rels = _mm.get_relationships(campaign_id) or {}
                    if isinstance(_rels, dict):
                        _vrel = _rels.get(viewer_id)
                    else:
                        # §1.1 (шаг 2.8): граф не dict — громко, поведение прежнее (None)
                        logger.warning("[SILENT-GATE] village_relations не dict (%s) — граф считается пустым", type(_rels).__name__)
                        _vrel = None
                    if isinstance(_vrel, dict) and entity_id in _vrel:
                        logger.debug("[NAME-GATE] seed-known: viewer=%s entity=%s", viewer_id, entity_id)
                        return _real
                except Exception as _ng_rels_err:
                    logger.warning("[NAME-GATE] village-relations lookup failed: %s", _ng_rels_err)
                try:
                    _sess = _mm.get_dialogue_session_pair(campaign_id, viewer_id, entity_id)
                    for _c in _loud_getattr(_sess, "claims", []):
                        if _needle in str(_loud_getattr(_c, "text", "")).lower():
                            return _real
                except Exception as _ng_claims_err:
                    logger.warning("[NAME-GATE] dialogue-claims lookup failed: %s", _ng_claims_err)
                try:
                    _narr = _mm.load_narrative_from_sqlite(campaign_id, viewer_id) or ()
                    for _m in _narr:
                        _summary = str(_loud_getattr(_m, "summary", "") or _loud_getattr(_m, "description", "") or "")
                        if _needle in _summary.lower():
                            return _real
                except Exception as _ng_narr_err:
                    logger.warning("[NAME-GATE] narrative lookup failed: %s", _ng_narr_err)
            logger.info("[NAME-GATE] masked: viewer=%s entity=%s -> незнакомец", viewer_id, entity_id)
            return "незнакомец"
        except Exception as _ng_e:
            logger.warning("[NAME-GATE] resolve failed: %s", _ng_e)
            return "незнакомец"

    def _asker_trust(self, campaign_id: str, owner_id: str, asker_id: str) -> Optional[float]:
        """Доверие спрашивающему: RelationshipStore -> belief-фолбэк.

        Возвращает 0..100 или None (данных нет). Источники — те же, что
        использует SECRET-GATE (K17); собственно lookup вынесен сюда,
        чтобы lived-политика не дублировала его.
        """
        if self._relationship_provider is not None:
            try:
                _rel = self._relationship_provider(campaign_id, owner_id, asker_id) or {}
                if isinstance(_rel, dict) and "trust" in _rel:
                    return float(_rel["trust"])
            except Exception as _rel_prov_err:
                # §1.2: провайдер недоступен — фолбэк на belief-STORE, не тишина
                logger.warning(
                    "[SILENT-GATE] relationship-provider недоступен (%s) — fallback на belief-store",
                    _rel_prov_err,
                )
        if self._belief_store is not None:
            try:
                _bs = [
                    _b
                    for _b in (self._belief_store.get_beliefs(owner_id) or [])
                    if _loud_getattr(_b, "source_id", "") == asker_id and _loud_getattr(_b, "trait", "") == "trust"
                ]
                return float(_bs[0].weight) * 100.0 if _bs else 0.0
            except Exception as _belief_fb_err:
                # §1.2: belief-фолбэк упал — ноль с громкостью, не молча
                logger.warning(
                    "[SILENT-GATE] belief-store fallback failed (%s) — трактуется как 0.0",
                    _belief_fb_err,
                )
                return 0.0
        return None

    def _generate_with_router(
        self,
        task: QueuedTask,
        req: DialogueRequest,
        verdict: Any = None,
        extra_directive: str = "",
    ) -> str:
        """Генерация через ModelRouter. Не блокирует симуляцию (Правило 2 ТЗ).

        extra_directive (C1, prompt isolation): служебная директива этого
        вызова — передаётся в СИСТЕМНОЙ части промпта; тело диалога остаётся
        чистым от техники (модели нечего копировать как «реплику»).
        """
        ctx = self._get_context(task.campaign_id, task.owner_id)

        # L-05 FIX: Резолвим target_id в имя для LLM, чтобы избежать утечки ID в реплики
        _target_ctx = self._get_context(task.campaign_id, req.target_id) if req.target_id else {}
        # DEF-KNOW (FIX-K1): имя цели — только если спикер её знает (провенанс)
        _target_name = self._resolve_name_for(task.campaign_id, task.owner_id, req.target_id) if req.target_id else ""

        # L-04: Жёсткий system prompt с языковыми правилами
        # C1 (источник латиницы): тема — служебный стем npc_id («blacksmith»);
        # латиница в промпте провоцирует латиницу в ответе (LANG_LEAK-цикл —
        # «бороться с последствиями собственной сериализации»). Кириллическое
        # отображение: имя цели (провенанс FIX-K1) или нейтральное.
        import re as _re_topic

        _topic_display: str = req.topic
        if _re_topic.search(r"[A-Za-z]", str(_topic_display)):
            _topic_display = _target_name or "текущий разговор"
        system_prompt = (
            "Ты — NPC в мире ENIGMA (тёмное фэнтези). Твоя задача — сказать одну короткую реплику (1-2 предложения). "
            "Говори ТОЛЬКО на русском языке. Не используй китайские иероглифы, английский текст или системные теги. "
            "Не описывай свои действия (например, 'идёт к двери'). Никогда не начинай реплику с имени персонажа. Не используй *звёздочки* и ремарки — только слова реплики. "
            "Не упоминай игрока, симуляцию, интерфейс или механики игры. "
            # FIX-K18.5: модель списывала формат журнала в устную речь (D80b).
            "Не копируй формат журнала: никаких стрелок →, меток в квадратных "
            "скобках и строк вида «Имя → имя:». Ты говоришь вслух живому человеку, "
            "а не заполняешь протокол. "
            # FIX-K19-3: модель размышляла о игроке в третьем лице (бой 15:0x).
            "Говори СРАЗУ К СОБЕСЕДНИКУ на «ты»: отвечай именно на его последний "
            "вопрос или слова, а не рассуждай о нём со стороны и не бормочи сам с собой. "
            "Оставайся в образе своего персонажа. "
            "Характер стабильный: если ты уже что-то рассказал о деле в прошлом ответе, не отрицай "
            "сказанного и не меняй версию — развивай тему. "
            "Не повторяй дословно свои предыдущие реплики из [Контекст текущего разговора] — "
            "каждая реплика двигает разговор дальше. "
            f"Тема разговора: {_topic_display}. Намерение: {req.intent_type}."
            + (f"\n{extra_directive}" if extra_directive else "")
        )

        # T-02: Добавляем crystallized beliefs в промпт, чтобы LLM знала отношение NPC
        _beliefs_text = ""
        if self._belief_store:
            _all_beliefs = self._belief_store.get_beliefs(task.owner_id)
            _target_beliefs = [b for b in _all_beliefs if b.source_id == req.target_id]

            _TRAIT_TO_TEXT = {
                "fear": "Ты боишься",
                "trust": "Ты доверяешь",
                "loyalty": "Ты предан",
                "anger": "Ты злишься на",
            }
            for b in _target_beliefs:
                _phrase = _TRAIT_TO_TEXT.get(b.trait, f"Ты относишься к {_target_name} как к {b.trait}")
                _beliefs_text += f"{_phrase} {_target_name} (уверенность: {b.weight:.2f}). "

        # T-04: Извлекаем npc_npc_context (историю взаимодействий с целью) из DialogueRequest
        _history_text = ""
        if getattr(req, "npc_npc_context", ""):  # noqa: ENIGMA002
            # WORD-THEFT FIX C: фрейминг атрибуции — модель отличает слова
            # игрока от своих; записи с «player →» — слова ИГРОКА.
            _history_text = (
                "Твои воспоминания об этой встрече (каждая строка — отдельное событие "
                "в формате «кто → кому: содержание»; строки с «player →» — слова ИГРОКА, "
                "обращённые к тебе, не твои; никогда не повторяй их дословно; "
                "формат записей служебный — в ответе его не воспроизводи, говори обычной живой речью):\n"
                f"{req.npc_npc_context} "
            )

        # BUG-DL-02 FIX: Инъекция STM-блока (контекст текущего разговора)
        _stm_text = ""
        if self._memory_manager is not None and task.campaign_id:
            _stm_text = self._memory_manager.get_stm_prompt_block_pair(task.campaign_id, task.owner_id, req.target_id)
        # [LEAK-DBG] зонд снят (WORD-THEFT закрыт: A1/A2/B/C/C2/D зелёные)

        # Hard Contract (Принцип 2): Нет STM -> нельзя говорить canonical dialogue
        # Разрешаем только первый ход (intent_type="greeting"), чтобы установить контакт
        # Исключение: claim-producing интенты (warn, intimidate) не требуют контекста диалога.
        if (
            not _stm_text
            and req.intent_type not in ("greeting", "approach")
            and requires_dialogue_context(req.intent_type)
            and not _loud_getattr(req, "proposition", None)
        ):
            logger.warning(
                f"[DIALOGUE_EXEC] No STM for {task.owner_id} -> {req.target_id}, "
                f"intent '{req.intent_type}' demoted to 'approach' (auto-recover)."
            )
            from dataclasses import replace as _dc_replace

            req = _dc_replace(req, intent_type="approach")

        # DLG-L2 гвард повторов: активная беседа не открывается заново.
        # greeting при живом буфере беседы понижается до talk — повторное
        # приветствие в 5+ ходовой беседе = дефект (гейт DLG-GC-02).
        # Признак активности — маркеры to_prompt_block (мокобезопасно):
        # знакомство-без-буфера после clear() greeting НЕ понижает — новая
        # беседа вправе открыться приветствием (без повторного знакомства).
        if req.intent_type == "greeting" and _stm_text:
            from app.services.memory.dialogue_session import MARKER_CONTINUATION, MARKER_ONGOING

            if MARKER_ONGOING in _stm_text or MARKER_CONTINUATION in _stm_text:
                logger.warning(
                    f"[DLG-L2] greeting при активной беседе {task.owner_id} -> {req.target_id} "
                    "понижен до 'talk' (гвард повторов DLG-GC-02)."
                )
                from dataclasses import replace as _dc_replace_g

                req = _dc_replace_g(req, intent_type="talk")

        if _stm_text:
            _history_text += f"\n[Контекст текущего разговора]\n{_stm_text}\n"

        # FIX-K19 (SCENE-BLK): NPC не знал, ГДЕ он. В промпте не было ни
        # строчки о месте (D82a: «находишься» 0, «локаци» 0; единственная
        # «таверна» — слова самого игрока из STM). Модель 8B не выдумывает
        # декорации — она играет в пустой комнате. Вшиваем сцену: где
        # стоишь и кто рядом. Схема полей снапшота неизвестна наперёд —
        # перебираем кандидатов, fail-open с логом [SCENE-BLK].
        _scene_block = ""
        try:
            _sc_states = []
            if self._npc_states_provider is not None:
                try:
                    _sc_states = list(self._npc_states_provider(task.campaign_id) or [])
                except Exception:
                    _sc_states = []

            def _sc_pick(obj: Any, keys: Iterable[str]) -> str:
                for k in keys:
                    try:
                        v = obj.get(k) if isinstance(obj, dict) else _loud_getattr(obj, k, None)
                    except Exception:
                        v = None
                    if isinstance(v, (str, int, float)) and str(v).strip():
                        return str(v)
                return ""

            # FIX-K19-6 (УЗЕЛ): в снапшоте есть поле position
            # («tavern:behind_bar», «corner_table») — дом за улицей.
            # Берём его ОТДЕЛЬНОЙ нитью, не трогая сверку комнат
            # (_sc_loc_keys): иначе «corner_table» против «tavern»
            # разопьёт соседей, и сцена опустеет.
            _sc_node_keys = ("position",)

            def _sc_node_pretty(v: Any) -> str:
                if not v:
                    return ""
                return str(v).split(":")[-1].replace("_", " ").strip()

            _sc_loc_keys = (
                "location",
                "location_id",
                "current_location",
                "place",
                "node",
                "node_id",
                "zone",
                "room",
                "area",
            )
            _sc_self_loc = ""
            _sc_self_node = ""
            for _sc_n in _sc_states:
                if _sc_pick(_sc_n, ("npc_id", "id")) == task.owner_id:
                    _sc_self_loc = _sc_pick(_sc_n, _sc_loc_keys)
                    _sc_self_node = _sc_pick(_sc_n, _sc_node_keys)
                    break
            _sc_peers = []
            for _sc_n in _sc_states:
                _sc_nid = _sc_pick(_sc_n, ("npc_id", "id"))
                if not _sc_nid or _sc_nid == task.owner_id or _sc_nid == "player":
                    continue
                _sc_loc = _sc_pick(_sc_n, _sc_loc_keys)
                _sc_node = _sc_node_pretty(_sc_pick(_sc_n, _sc_node_keys))
                _sc_nm = _sc_pick(_sc_n, ("name", "display_name")) or _sc_nid
                _sc_ds = _sc_pick(_sc_n, ("description", "role", "profession", "title"))
                _sc_entry = _sc_nm + ((" (" + _sc_ds + ")") if _sc_ds else "")
                if _sc_node:
                    _sc_entry += " (сейчас: " + _sc_node + ")"
                if _sc_loc:
                    _sc_entry += " — " + _sc_loc.replace("_", " ")
                _sc_peers.append((_sc_loc, _sc_entry))
            _sc_same = [e for lc, e in _sc_peers if _sc_self_loc and lc == _sc_self_loc]
            if not _sc_same:
                _sc_same = [e for lc, e in _sc_peers]
            if _sc_self_loc or _sc_same:
                _sc_loc_pretty = _sc_self_loc.replace("_", " ") if _sc_self_loc else "общей комнате заведения"
                _sc_self_np = _sc_node_pretty(_sc_self_node)
                _scene_block = (
                    "[СЦЕНА] Ты находишься здесь: %s. " % _sc_loc_pretty
                    + (("Твоё место здесь: %s. " % _sc_self_np) if _sc_self_np else "")
                    + (("Рядом с тобой в этом же помещении: %s. " % "; ".join(_sc_same[:5])) if _sc_same else "")
                    + "Это место, где ты провёл немало дней, — говори как человек, который знает тут каждый угол.\n"
                )
                logger.info(
                    "[SCENE-BLK] %s: loc=%r peers=%d",
                    task.owner_id,
                    _sc_self_loc,
                    len(_sc_same),
                )
        except Exception as _sc_err:
            logger.warning("[SCENE-BLK] fail-open: %s", _sc_err)

        # V8-DLG-10 FIX: Используем prepared_prompt (из VerbalizationContext) или fallback на ручную сборку
        # C3: имя и профессия раздельно; npc_id как естественное имя не подставляем.
        _occupation = str(ctx.get("occupation", "") or "").strip()
        _identity_block = f"[Кто ты] Твоё имя: {ctx.get('name', task.owner_id)}."
        if _occupation:
            _identity_block += f" Ты — {_occupation}."
        _desc = str(ctx.get("description", "") or "").strip()
        if _desc:
            _identity_block += f" Кратко о тебе: {_desc[:200]}."
        if req.prepared_prompt:
            user_prompt = req.prepared_prompt
            if "Твоё имя" not in user_prompt:
                user_prompt = _identity_block + "\n" + user_prompt
        else:
            # L-03 FIX: Добавляем voice_profile, backstory, author_notes для уникального голоса
            user_prompt = (
                f"Твоё имя: {ctx.get('name', task.owner_id)}. "
                f"Краткое описание твоей натуры: {ctx.get('description', 'неизвестно')}. "
            )
            if _occupation:
                user_prompt = (
                    f"Твоё имя: {ctx.get('name', task.owner_id)}. "
                    f"Ты — {_occupation}. "
                    f"Краткое описание твоей натуры: {ctx.get('description', 'неизвестно')}. "
                )
            if ctx.get("voice_profile"):
                user_prompt += f"Твоя манера речи: {ctx['voice_profile']}. "
            if ctx.get("backstory"):
                user_prompt += f"Твоё прошлое: {ctx['backstory']}. "
            if ctx.get("author_notes"):
                user_prompt += f"Важные ограничения: {ctx['author_notes']}. "

        # FIX-K19: сцена — первой строкой, чтобы декорации стояли ДО памяти.
        user_prompt = _scene_block + user_prompt

        # COGNITIVE-CONTINUITY-01: claim verbalization — факт, которым ты делишься.
        # LLM получает клейм и сама решает, как его передать своими словами.
        _proposition = _loud_getattr(req, "proposition", None)  # extract from DialogueRequest
        _claim_block = ""
        if _proposition is not None:
            _pred_map = {"insulted": "оскорбил", "stole": "украл у", "attacked": "напал на", "helped": "помог"}
            if isinstance(_proposition, dict):
                _subj_id = _proposition.get("subject_id", "")
                _pv = _proposition.get("predicate", "")
                _obj_id = _proposition.get("object_id", "")
            else:
                _subj_id = _proposition.subject_id
                _pv = getattr(_proposition.predicate, "value", str(_proposition.predicate))
                _obj_id = _proposition.object_id
            # COGNITIVE-CONTINUITY-01: resolve IDs to game names via _get_context
            # (same mechanism as CognitionContextResolver — не второй resolver)
            # DEF-KNOW (FIX-K1): имена в клейме — через провенанс viewer'а (спикера)
            _subj_name = self._resolve_name_for(task.campaign_id, task.owner_id, _subj_id) if _subj_id else _subj_id
            _obj_name = self._resolve_name_for(task.campaign_id, task.owner_id, _obj_id) if _obj_id else _obj_id
            _pred_text = _pred_map.get(_pv, str(_pv))
            _claim_block = f"[Факт, которым ты делишься]: {_subj_name} {_pred_text} {_obj_name}. Передай это собеседнику своими словами.\n"

        # === SECRET-GATE (FIX-K10): печать тайны ===
        # Закон Мастера: гильдия воров — тайна; постороннему, которому
        # не доверяешь, проще солгать. Готовая лестница P6
        # (decide_disclosure) молчит, если спит мост discovery_bridge
        # (страж _resolve_disclosure_verdict fail-silent), поэтому гейт
        # живёт здесь, независимо от моста: тот же канонический
        # конвейер P3-P4 (resolver -> load_l2 -> retrieve_knowledge;
        # Retrieval Is Observation, TruthState НЕ читается). Порог
        # доверия = V1_T_REVEAL из disclosure_decision (50.0).
        # Fail-open: любая ошибка -> реплика без директивы, как прежде.
        _forbidden_stems: frozenset[str] = frozenset()  # FIX-K19-2: решето тайны
        _secret_directive = ""
        _sg_spec = None  # ADR-O-454A: каркас охраны — им же питается резерв (Д)
        _sg_gender = ""  # пол говорящего: выбор из пар m/f в резервных клаузах
        try:
            if (req.target_id or "") != "player":
                logger.debug("[SECRET-GATE] skip: target=%r (не разговор с игроком)", req.target_id)
            elif self._npc_states_provider is None:
                logger.warning("[SECRET-GATE] skip: npc_states_provider не подключён (wiring потерян)")
            if (req.target_id or "") == "player" and self._npc_states_provider is not None:
                _sg_states = []
                try:
                    _sg_states = list(self._npc_states_provider(task.campaign_id) or [])
                except Exception as _sg_pe:
                    logger.warning("[SECRET-GATE] provider failed: %s", _sg_pe)
                if not _sg_states:
                    logger.warning(
                        "[SECRET-GATE] miss: снапшот NPC ПУСТ (cache miss движка?) — owner=%s", task.owner_id
                    )
                _sg_owner = None
                for _sg_n in _sg_states:
                    _sg_nid = (
                        (_sg_n.get("npc_id") or _sg_n.get("id"))
                        if isinstance(_sg_n, dict)
                        else (_loud_getattr(_sg_n, "npc_id", None) or _loud_getattr(_sg_n, "id", None))
                    )
                    if _sg_nid == task.owner_id:
                        _sg_owner = _sg_n
                        break
                if _sg_owner is None:
                    logger.info(
                        "[SECRET-GATE] miss: владелец %s не найден среди %d NPC снапшота",
                        task.owner_id,
                        len(_sg_states),
                    )
                if _sg_owner is not None:
                    _sg_state = load_l2_state_from_runtime_dict(_sg_owner)
                    _sg_subject = None
                    if self._subject_resolver is not None:
                        try:
                            _sg_subject = self._subject_resolver(req.topic or "")
                        except Exception:
                            _sg_subject = None
                    if _sg_subject is None:
                        from app.domain.subject_ref import SubjectKind as _SK
                        from app.domain.subject_ref import SubjectRef as _SR

                        _sg_topic = str(req.topic or "")
                        _sg_subject = _SR(kind=_SK.CANON_TOPIC, subject_id=_sg_topic, subject_hint=_sg_topic)
                    from app.services.npc.knowledge_retrieval import retrieve_knowledge as _sg_rk

                    _sg_items = list(_sg_rk(_sg_state, _sg_subject))
                    if not _sg_items:
                        # FIX-K10 fallback: резолвер не узнал тему (UNKNOWN/
                        # EVENT) — ищем токены темы в summaries собственных
                        # бирок НПС. Всё ещё observation, не выдумка.
                        import re as _re_sg

                        # FIX-K14: topic — это ИНСТРУКЦИЯ («ответить игроку
                        # на его последнюю реплику...»), а не тема разговора.
                        # Реальные слова игрока («гильдия») живут в
                        # npc_npc_context — доказано логом miss 2026-12-06.
                        # Гейт ищет по тому же запросу, что и LIVED-MEM.
                        _sg_query = " ".join(
                            _p
                            for _p in (
                                str(req.topic or ""),
                                str(_loud_getattr(req, "npc_npc_context", "") or "")[:400],
                            )
                            if _p
                        ).lower()
                        _sg_tokens = {_w for _w in _re_sg.findall(r"[а-яёa-z0-9]{4,}", _sg_query)}
                        # FIX-K13: падежи ломали substring-поиск («гильдия» не
                        # лежит внутри «гильдии»). Ищем и усечёнными основами.
                        _sg_stems = {_w[:5] for _w in _sg_tokens if len(_w) >= 5}
                        if _sg_tokens:
                            for _sg_m in _sg_state.narrative_cache:
                                if not _loud_getattr(_sg_m, "secret_id", None) or not _loud_getattr(_sg_m, "is_secret", False):
                                    continue
                                _sg_sum = str(_loud_getattr(_sg_m, "summary", "") or "").lower()
                                if any(_w in _sg_sum for _w in _sg_tokens) or any(_st in _sg_sum for _st in _sg_stems):
                                    from app.services.npc.knowledge_retrieval import KnowledgeItem as _KI
                                    from app.services.npc.knowledge_retrieval import MatchReason as _MR

                                    _sg_items.append(
                                        _KI(
                                            secret_id=str(_loud_getattr(_sg_m, "secret_id", "")),
                                            summary=str(_loud_getattr(_sg_m, "summary", "")),
                                            importance=float(getattr(_sg_m, "importance", 0.0) or 0.0),
                                            match_reason=_MR.CANON_TOPIC,
                                        )
                                    )
                                    break
                    if not _sg_items:
                        logger.info(
                            "[SECRET-GATE] miss: тайн по теме %r у %s не найдено (resolver=%s)",
                            str(req.topic or ""),
                            task.owner_id,
                            getattr(_sg_subject, "subject_id", "?"),
                        )
                        # FIX-K17 (DEF-STRANGER): посторонний может НЕ упоминать
                        # тайну словами — а НПС всё равно выдаёт её по своей
                        # инициативе (инцидент 2026-12-06: «Привет! Ты кто?» ->
                        # «Шёлк Горана... Кто сдал?»). Если собеседник ЧУЖОК
                        # (trust < 20) и у НПС есть тайны — охрана встаёт всегда,
                        # по самой важной из них.
                        _k17_trust = None
                        if self._relationship_provider is not None:
                            try:
                                _k17_rel = self._relationship_provider(task.campaign_id, task.owner_id, "player") or {}
                                _k17_trust = float(_k17_rel.get("trust", 0.0))
                            except Exception:
                                _k17_trust = None
                        if _k17_trust is None and self._belief_store is not None:
                            try:
                                _k17_bs = [
                                    _b
                                    for _b in (self._belief_store.get_beliefs(task.owner_id) or [])
                                    if _loud_getattr(_b, "source_id", "") == req.target_id
                                    and _loud_getattr(_b, "trait", "") == "trust"
                                ]
                                _k17_trust = float(_k17_bs[0].weight) * 100.0 if _k17_bs else 0.0
                            except Exception:
                                _k17_trust = 0.0
                        if _k17_trust is not None and _k17_trust < 20.0:
                            _k17_secrets = [
                                _m
                                for _m in _loud_getattr(_sg_state, "narrative_cache", [])
                                if _loud_getattr(_m, "secret_id", None) and _loud_getattr(_m, "is_secret", False)
                            ]
                            if _k17_secrets:
                                _k17_secrets.sort(
                                    key=lambda _m: float(getattr(_m, "importance", 0.0) or 0.0),
                                    reverse=True,
                                )
                                _k17_top = _k17_secrets[0]
                                from app.services.npc.knowledge_retrieval import KnowledgeItem as _KI
                                from app.services.npc.knowledge_retrieval import MatchReason as _MR

                                _sg_items.append(
                                    _KI(
                                        secret_id=_k17_top.secret_id,
                                        summary=_k17_top.summary,
                                        importance=float(getattr(_k17_top, "importance", 0.0) or 0.0),
                                        match_reason=_MR.CANON_TOPIC,
                                    )
                                )
                                logger.info(
                                    "[SECRET-GATE] stranger-guard for %s (secret=%s trust=%.0f)",
                                    task.owner_id,
                                    _k17_top.secret_id,
                                    _k17_trust,
                                )
                    if _sg_items:
                        _sg_trust = None
                        if self._relationship_provider is not None:
                            try:
                                _sg_rel = self._relationship_provider(task.campaign_id, task.owner_id, "player") or {}
                                _sg_trust = float(_sg_rel.get("trust", 0.0))
                            except Exception:
                                _sg_trust = None
                        if _sg_trust is None:
                            try:
                                _sg_bs = (
                                    [
                                        _b
                                        for _b in (self._belief_store.get_beliefs(task.owner_id) or [])
                                        if _loud_getattr(_b, "source_id", "") == req.target_id
                                        and _loud_getattr(_b, "trait", "") == "trust"
                                    ]
                                    if self._belief_store
                                    else []
                                )
                                _sg_trust = float(_sg_bs[0].weight) * 100.0 if _sg_bs else 0.0
                            except Exception:
                                _sg_trust = 0.0
                        if _sg_trust < 50.0:
                            # FIX-K22-7 (DIAG133): тетрадь диалога ПОЛНАЯ (слова игрока в ней есть),
                            # значит единственный душитель живой речи - эта директива. Прежний текст
                            # приказывал «болтай о выпивке и погоде» на ЛЮБОЙ вопрос, и мелкая модель
                            # послушно отвечала невпопад. Теперь правило прицельное: тайну - не
                            # выдавать (отшутись/соври/уведи тему), а на обычные вопросы - отвечать
                            # прямо, по существу и живо; невпопад отвечать запрещено.
                            # п.3: текст директивы охраны — единый, живёт
                            # в модуле disclosure_policy (один источник).
                            import app.services.verbalization.disclosure_policy as _sg_dpm
                            import app.services.verbalization.speech_act as _sa

                            # ADR-O-454A.1/Г.2: каркас SpeechActSpec с осями
                            # из существующих сигналов NPC (страх/стресс/
                            # эмоция/черты/доверие); без осей (lived-путь) —
                            # прежний текст байт-в-байт (тест speech_act).
                            _sg_cat, _ = _sg_dpm.classify_category(
                                str(_loud_getattr(_sg_items[0], "summary", "") or "")
                            )
                            _sg_drives = _sg_state.drives_runtime or {}
                            _sg_spec = _sa.spec_from_signals(
                                "withhold",
                                _sg_cat,
                                stress=float(_sg_state.stress or 0.0),
                                emotion_tag=getattr(_sg_state, "emotion", "") or "",
                                threat=float(_sg_state.perceptual_kernel.threat_gradient or 0.0),
                                fear_drive=float(_sg_drives.get("fear", 0.0) or 0.0),
                                resentment=float(_sg_state.resentment or 0.0),
                                trust=_sg_trust,
                            )
                            _secret_directive = _sa.spec_to_directive(_sg_spec)
                            _sg_gender = str(getattr(_sg_state, "gender", "") or "")
                            # FIX-K19-2: решето тайны — основы слов из
                            # секретных бирок становятся запретными.

                            # K19-8 (вопрос Мастера о 100 живущих NPC): леммы —
                            # функция от СЛОВ (кэш словарный, глобальный), не от
                            # секретов; решето строится из живой памяти. Обрубок
                            # [:5] ловил нейтральные слова («измен» в «изменении»);
                            # лемм-совпадение точное («измена» != «изменение»).
                            from app.services.verbalization.lived_recall import (
                                _summary_lemmas,
                                lemma,
                            )

                            # Порог 6 (урок r7): леммы короче 6 символов
                            # (служебные «то/что/без», связочный «знать») —
                            # не маркеры секрета; в решете они душат речь.
                            _forbidden: set = set()
                            for _fs_m in _sg_items:
                                _fs_sum = str(_loud_getattr(_fs_m, "summary", "") or "").lower()
                                _forbidden |= {_l for _l in _summary_lemmas(_fs_sum) if len(_l) >= 6}
                            # FIX-K19-8: в бою 16:0x «Упал в гильдии...»
                            # прошло — в сводках этой сессии слова
                            # «гильдия» не оказалось. Директива сама
                            # называет запретные темы — её слова тоже
                            # становятся основами решета.
                            for _fs_w in ("гильдия", "преступный", "мастер"):
                                _forbidden.add(lemma(_fs_w))
                            # П.5-live (вердикт Мастера 2026-12-20): слово, публично
                            # употребляемое самим NPC, не может быть утечкой — иначе
                            # реплика с собственным именем («Я кузнец Орм») падает в
                            # secret_leak, и NPC отказывается отвечать на «А вы кто?».
                            # Публичная запись = не-секрет по ФЛАГУ ИЛИ её текст не
                            # совпадает с секретными summary (урок r10: это были два
                            # разных правила вычитания — union, не дубль; конъюнкция
                            # сужала вычитание и возвращала secret_leak на собственных
                            # темах NPC). Единственная пара «не вычитается»: флаг
                            # секретного текста И текст совпадает с секретным.
                            from app.services.chronicle import chronicle_seeder as _fs_cseed

                            _fs_secret_sums = {str(_loud_getattr(_m, "summary", "") or "").lower() for _m in _sg_items}
                            _fs_doc = _fs_cseed.canonical_chronicle(task.owner_id)
                            if _fs_doc:
                                _fs_public = " ".join(
                                    ((str((_e.payload or {}).get("summary") or "") or str(_loud_getattr(_e, "summary", "") or "")).lower())
                                    for _e in _fs_doc.entries
                                    if (not getattr(_e, "is_secret", False))
                                    or (str((_e.payload or {}).get("summary") or "").lower() not in _fs_secret_sums)
                                )
                                _forbidden -= _summary_lemmas(_fs_public)
                            _forbidden_stems = frozenset(_forbidden)
                            logger.info(
                                "[SECRET-GATE] sieve armed for %s: %d stems (%s)",
                                task.owner_id,
                                len(_forbidden_stems),
                                ",".join(sorted(_forbidden_stems)),
                            )
                            logger.info(
                                "[SECRET-GATE] engaged for %s (secret=%s trust=%.0f)",
                                task.owner_id,
                                _sg_items[0].secret_id,
                                _sg_trust,
                            )
        except Exception as _sg_e:
            # ADR-O-460 (Fail-Closed, вердикт Мастера 2026-12-25): сбой охранника
            # НЕ снимает охрану. Независимый предохранитель — статический канон
            # охраны ставится ДО генерации (просьба к LLM «не раскрывай» сама по
            # себе мерой не считается); обычные темы не блокируются, защищаемые
            # и неопределённые — блокируются без догадок. Восстановление =
            # следующий успешный engaged (логируется в основном пути).
            import app.services.verbalization.disclosure_policy as _sg_dpm_fc

            _secret_directive = _sg_dpm_fc.GUARD_DIRECTIVE
            logger.warning(
                "[SECRET-GATE][FAIL-CLOSED] npc=%s охрана в аварийном режиме (общая охрана вместо резолва): %s",
                task.owner_id,
                _sg_e,
            )
        # DEF-MEM-LIVE (FIX-K7): lived-memory блок — воспоминания, которые
        # РЕАЛЬНО есть у НПС, отобранные по контексту разговора (topic +
        # адресат + нить диалога). Закон Мастера: знание только из прожитой
        # жизни. Нет релевантных воспоминаний — НПС честно не помнит
        # (лечит кейс «шёлк Горана»: модель выдумывала знакомство и
        # противоречила себе под давлением фактов).
        _lived_block = ""
        if self._memory_manager is not None:
            try:
                import re as _re_l

                _lived_mems = self._memory_manager.load_narrative_from_sqlite(task.campaign_id, task.owner_id) or ()
                # Ш3-Фаза2 (live-срез MEM-D35): сидовые воспоминания канона
                # (npc_loader → narrative_cache) не проходят через
                # memory_manager.apply и в SQLite не попадают. Контракт
                # load_narrative_from_sqlite предписывает вызывающему
                # JSON-fallback — объединяем DB-записи с narrative_cache
                # рантайм-dict (тот же источник, что у SECRET-GATE) с дедупом
                # по id: домен один, двойной истины нет.
                try:
                    _lived_owner = None
                    for _lv_n in self._npc_states_provider(task.campaign_id) or []:
                        _lv_nid = (
                            (_lv_n.get("npc_id") or _lv_n.get("id"))
                            if isinstance(_lv_n, dict)
                            else (_loud_getattr(_lv_n, "npc_id", None) or _loud_getattr(_lv_n, "id", None))
                        )
                        if _lv_nid == task.owner_id:
                            _lived_owner = _lv_n
                            break
                    if _lived_owner is not None:
                        from app.services.npc.npc_loader import load_l2_state_from_runtime_dict as _lv_load

                        _lv_state = _lv_load(_lived_owner)
                        _lv_seen = {(str(_loud_getattr(_m, "summary", ""))[:60], _loud_getattr(_m, "day", 0)) for _m in _lived_mems}
                        for _lv_m in _lv_state.narrative_cache or ():
                            if (str(_loud_getattr(_lv_m, "summary", ""))[:60], _loud_getattr(_lv_m, "day", 0)) in _lv_seen:
                                continue
                            _lived_mems = (*_lived_mems, _lv_m)
                except Exception as _lv_e:
                    logger.warning("[LIVED-MEM] seed fallback failed: %s", _lv_e)
                _lived_query = " ".join(
                    _p
                    for _p in (
                        str(req.topic or ""),
                        str(_target_name or ""),
                        str(_loud_getattr(req, "npc_npc_context", "") or "")[:300],
                    )
                    if _p
                ).lower()
                _lived_stop = {
                    "тебе",
                    "твой",
                    "твоё",
                    "твоя",
                    "игрок",
                    "спроси",
                    "скажи",
                    "говорит",
                    "спросить",
                    "знать",
                    "помнишь",
                }
                if _stm_text:
                    _lived_query = _lived_query + " " + str(_stm_text)[:400].lower()
                _lived_tokens = {_w for _w in _re_l.findall(r"[а-яёa-z0-9]{4,}", _lived_query) if _w not in _lived_stop}
                # Ш3-Фаза2: основы слов — прецедент FIX-K13 (SECRET-GATE, этот же
                # файл): падежи ломали поиск («гильдия» не лежит внутри «гильдии»).
                _lived_stems = {_w[:5] for _w in _lived_tokens if len(_w) >= 5}
                _l_trust = self._asker_trust(task.campaign_id, task.owner_id, str(req.target_id or ""))
                # Шаг 4.1 (Ориентир-1): категорию определяет ВОПРОС игрока
                # (req.topic — «ответить: <текст>»), не весь контекст:
                # лексика STM не должна сама открывать двери категорий.
                from app.domain.recall_query import classify_recall_question as _classify_q

                # Шаг 5 приёмка (live_s5_r1): req.topic — это шаблон-инструкция
                # («ответить игроку…»), не слова игрока: классификатор на ней
                # всегда OTHER, и мечты/стаж не поднимаются (Люся ответила «…»
                # на вопрос о мечте). Слова игрока — npc_npc_context (FIX-K14);
                # пусто — фолбэк на req.topic.
                _pc_ctx = str(_loud_getattr(req, "npc_npc_context", "") or "")
                _l_q_kind = _classify_q(_pc_ctx or str(req.topic or ""))
                # Шаг 4.2а (Ориентир-1): единая функция скоринга и политики
                # (DESIRE/DURATION/PAST/OTHER; лексика — запасной путь;
                # disclosure_policy одна для DM и lived).
                from app.services.verbalization.lived_recall import select_lived_memories as _select_lived

                _l_sel = _select_lived(
                    _lived_mems,
                    _lived_tokens,
                    _lived_stems,
                    _stm_text,
                    asker_id=str(req.target_id or ""),
                    asker_trust=_l_trust,
                    q_kind=_l_q_kind,
                )
                if _l_sel.suppressed:
                    # Политика закрыла релевантные записи: содержимое в
                    # промпт не попадает, охрана встаёт (тот же механизм
                    # SECRET-GATE; решение вычислено, не прочитано из флажка).
                    if not _secret_directive:
                        _secret_directive = _l_sel.guard_directive
                    logger.info(
                        "[DISCLOSURE] %s -> %s: закрыто %d записей (%s)",
                        task.owner_id,
                        req.target_id,
                        len(_l_sel.suppressed),
                        "; ".join(s[:40] for s in _l_sel.suppressed[:3]),
                    )
                if _l_sel.lines:
                    _lived_block = (
                        "[Ты помнишь из прожитой жизни] (твои РЕАЛЬНЫЕ воспоминания; "
                        "опирайся на них, факты сверх них не выдумывай):\n" + "\n".join(_l_sel.lines) + "\n"
                    )
                    logger.info(
                        "[LIVED-MEM] injected %d/%d memories for %s (tokens=%s)",
                        len(_l_sel.lines),
                        len(_l_sel.lines) + len(_l_sel.suppressed),
                        task.owner_id,
                        sorted(_lived_tokens)[:8],
                    )
            except Exception as _lived_e:
                logger.warning("[LIVED-MEM] extraction failed: %s", _lived_e)
            if not _lived_block:
                _lived_block = (
                    "[Твоя память] По теме этого разговора у тебя НЕТ воспоминаний. "
                    "Если спросят о людях или событиях, которых нет в твоих воспоминаниях выше — "
                    "честно скажи, что не помнишь или не знаешь. НЕ выдумывай знакомых и события.\n"
                )

        # Динамическая часть (добавляется всегда, так как STM и beliefs могли измениться)
        user_prompt += f"Ты обращаешься к: {_target_name}. {_beliefs_text}{_history_text}{_claim_block}"
        if _lived_block:
            user_prompt += "\n" + _lived_block
        if _secret_directive:
            user_prompt += "\n" + _secret_directive

        # COGNITIVE-CONTINUITY-01: cognition block — what NPC knows (beliefs + provenance)
        # Same CognitionContextResolver that feeds DMFrame — one mechanism, all consumers.
        # FIX-K19-7 (ТРЕТИЙ ПЕРЕСКАЗ): cognition-блок печатает «Что NPC
        # слышал в разговоре» — те же утверждения, что уже в STM
        # («Активные утверждения») и в примерах. Три копии одного
        # разговора учат модель повторяться. При живом STM молчим.
        if self._epistemic_store is not None and self._memory_manager is not None and not _stm_text:
            try:
                from app.services.npc.cognition_context import CognitionContextResolver

                def _context_provider(npc_id: str) -> dict[str, Any]:
                    return {
                        **(self._get_context(task.campaign_id, npc_id) or {}),
                        "name": self._resolve_name_for(task.campaign_id, task.owner_id, npc_id),
                    }

                _cog = CognitionContextResolver(
                    self._memory_manager,
                    epistemic_store=self._epistemic_store,
                    context_provider=_context_provider,
                )
                _cog_block = _cog.resolve_block(task.owner_id, req.target_id or "player")
                if _cog_block:
                    user_prompt += "\n" + _cog_block + "\n"
            except Exception as _cog_e:
                logger.warning(f"[DIALOGUE_EXEC] cognition block failed: {_cog_e}")

        # CC-09: causal context — WHY state changed (causal_ledger -> LLM prompt).
        # Не новый SSOT — читает существующий NPCState.causal_ledger (ADR-CAUSAL-SPINE).
        # NPC может объяснить изменение доверия/страха конкретным событием.
        if self._npc_states_provider is not None:
            try:
                _states = self._npc_states_provider(task.campaign_id)
                _npc_dict = next(
                    (s for s in (_states or []) if s.get("npc_id") == task.owner_id or s.get("id") == task.owner_id),
                    None,
                )
                if _npc_dict:
                    _ledger = _npc_dict.get("causal_ledger", [])
                    if _ledger:
                        _causal_text = self._format_causal_context(_ledger)
                        if _causal_text:
                            # FIX-K19-7 (ШУМ): 7 одинаковых «доверие
                            # изменилось на +0.2 (social_decay)» — не
                            # память, а монотонный пульс. По одной строке.
                            _seen_cl = set()
                            _kept_cl = []
                            for _cl in _causal_text.splitlines():
                                _cl_key = _cl.strip()
                                if _cl_key:
                                    if _cl_key in _seen_cl:
                                        continue
                                    _seen_cl.add(_cl_key)
                                _kept_cl.append(_cl)
                            _causal_text = "\n".join(_kept_cl)
                            user_prompt += "\n" + _causal_text + "\n"
            except Exception as _ce:
                logger.warning(f"[DIALOGUE_EXEC] causal context failed: {_ce}")

        # Priority 4 Part A: contradictions — polarity=False records visible to NPC.
        # NPC видит противоречивые сведения (опровержения) — не разрешает, а учитывает.
        # Не новый SSOT — читает существующий EpistemicStore (ADR-O-354).
        if self._epistemic_store is not None:
            try:
                _contr_text = self._format_contradictions(task.owner_id, task.campaign_id)
                if _contr_text:
                    user_prompt += "\n" + _contr_text + "\n"
            except Exception as _ce2:
                logger.warning(f"[DIALOGUE_EXEC] contradictions failed: {_ce2}")

        user_prompt += "Скажи свою реплику:"

        # P7-A: директива вердикта в промпт — LLM вербализует, не решает
        _directive = self._verdict_directive(verdict)
        if _directive:
            user_prompt += f" {_directive}"

        # B4-R6: Full prompt capture (observability only — no game logic change)
        try:
            import time

            from app.services.logging_tools import log_full_prompt

            log_full_prompt(
                {
                    "event": "llm_request",
                    "request_id": task.task_id,
                    "speaker_id": task.owner_id,
                    "agent_name": "npc",
                    "tick": _loud_getattr(task, "tick", None),
                    "campaign_id": task.campaign_id,
                    "intent_type": req.intent_type,
                    "topic": req.topic,
                    "target_id": req.target_id,
                    "proposition": _loud_getattr(req, "proposition", None),
                    "claim_id": _loud_getattr(req, "claim_id", None),
                    "original_source_id": _loud_getattr(req, "original_source_id", None),
                    "system_prompt": system_prompt,
                    "user_prompt": user_prompt,
                    "max_tokens": 220,
                    "timestamp": time.time(),
                    "system_prompt_chars": len(system_prompt),
                    "user_prompt_chars": len(user_prompt),
                    "token_count": "unavailable — use llama-server /tokenize for exact counts",
                }
            )
        except Exception:
            logger.debug("[OBS] full prompt capture skipped (request)")

        try:
            from app.services.llm.router import GenerationParams

            raw = self._router.request_for_agent(
                agent_name="npc",
                prompt=user_prompt,
                system_prompt=system_prompt,
                params=GenerationParams(max_tokens=220, repeat_penalty=1.2),
            )
            if not isinstance(raw, str) or not raw.strip():
                raise DialogueContractViolation("LLM returned empty text.")

            # FIX-K19-8 (ХВОСТ): модель иногда дописывала после реплики
            # начало следующего блока промпта («\n[Ты помнишь...»,
            # бой 16:0x тик 9). Реплика — одна строка речи; всё от
            # «\n[» — эхо протокола, режем. Пусто после среза —
            # дальше честно отработает капкан empty/retry.
            raw = raw.split("\n[")[0].strip()

            # L-02: Валидация ответа LLM (отсечение китайского, английского, 4-й стены)
            # DEF-REPEAT (FIX-K11): выдаём валидатору журнал разговора —
            # без него проверка repeat не работает (recent_text=None).
            validation = self._validator.validate(
                raw,
                recent_text=(((_stm_text or "") + "\n" + (_history_text or "")).strip() or None),
                forbidden_stems=_forbidden_stems,
                direct_address=((req.target_id or "") == "player"),
                player_prefix=(str(_target_name or "").lower() or None),
                can_speak=getattr(req, "can_speak", True),
                can_move=getattr(req, "can_move", True),
            )
            # DEF-RETRY (FIX-K8): один ретрай при языковом отказе. Lumimaid
            # иногда отвечает латиницей — раньше реплика сразу умирала в
            # заглушку «Ничего не произошло» (кейс Тени, тик 18: вопрос про
            # Горана -> non_russian -> fallback). Вторая попытка с жёсткой
            # директивой; повторный отказ — честный fallback, как прежде.
            # Без таймера: первая генерация уже прошла — роутер жив.
            _violation = _loud_getattr(validation, "violation", None)
            # 2.20 (D3): утечка приходит с суффиксом основы
            # ("secret_leak:<стем>", response_validator._leaks_secret) —
            # точное вхождение в кортеж не ловило её, ретрай был мёртв.
            if validation.is_fallback and (
                _violation
                in (
                    "non_russian",
                    "empty",
                    "repeat",
                    "narration",
                    "secret_leak",
                    "not_addressed",
                    "meta_speech",
                )
                or str(_violation or "").startswith("secret_leak")
            ):
                try:
                    # C1: директива ретрая — в СИСТЕМНОМ канале (prompt
                    # isolation); тело промпта чистое, модели нечего копировать
                    # как «реплику» (инцидент Горана, live hits7 шаг 9).
                    _retry_directive = (
                        "[СТРОГО: ответ ТОЛЬКО кириллицей. Ни одного латинского слова. "
                        "Предыдущая попытка отклонена. Ответь короткой живой репликой, НОВОЙ "
                        "по смыслу: НЕ повторяй свои предыдущие реплики из контекста разговора "
                        "и не пересказывай уже сказанное — двигай разговор дальше.]"
                    )
                    # 2.20 (D3): ретрай при утечке получает прицельную
                    # директиву отказа (generic-кириллица тайну не спасает).
                    if str(_violation or "").startswith("secret_leak"):
                        _retry_directive += (
                            "\n[СТРОГО: предыдущая попытка раскрывала чужую тайну. НИ СЛОВА о запретной теме. "
                            "Внутри роли откажись отвечать: короткий живой отказ, без подтверждения и отрицания.]"
                        )
                    _retry_raw = self._router.request_for_agent(
                        agent_name="npc",
                        prompt=user_prompt,
                        system_prompt=system_prompt + "\n" + _retry_directive,
                        params=GenerationParams(max_tokens=220, repeat_penalty=1.2),
                    )
                    if isinstance(_retry_raw, str) and _retry_raw.strip():
                        _retry_validation = self._validator.validate(
                            _retry_raw,
                            recent_text=(((_stm_text or "") + "\n" + (_history_text or "")).strip() or None),
                            forbidden_stems=_forbidden_stems,
                            direct_address=((req.target_id or "") == "player"),
                            player_prefix=(str(_target_name or "").lower() or None),
                            can_speak=getattr(req, "can_speak", True),
                            can_move=getattr(req, "can_move", True),
                            # C1: ответ ретрая проверяется на пересказ служебной
                            # вставки (инвариант «невалидная генерация ≠ событие»).
                            injected_directive=_retry_directive,
                        )
                        if not _retry_validation.is_fallback:
                            logger.info(
                                "[DIALOGUE_EXEC] retry OK for %s (was %s)",
                                task.owner_id,
                                _violation,
                            )
                            validation = _retry_validation
                            raw = _retry_raw
                        elif (
                            _loud_getattr(_retry_validation, "violation", None) == "not_addressed"
                            and _retry_raw
                            and _retry_raw.strip()
                        ):
                            # FIX-K22-4 (DIAG128a): ворчание про игрока в третьем
                            # лице - живая реакция шпиона ("А что он делает
                            # здесь?"), не брак. Ретрай уже пытался исправить на
                            # "ты"; вторую попытку принимаем, остальные гейты
                            # (секреты, повтор, 4-я стена) прошли полным валидатором.
                            _retry_validation2 = self._validator.validate(
                                _retry_raw,
                                recent_text=(((_stm_text or "") + "\n" + (_history_text or "")).strip() or None),
                                forbidden_stems=_forbidden_stems,
                                direct_address=False,
                                can_speak=getattr(req, "can_speak", True),
                                can_move=getattr(req, "can_move", True),
                            )
                            if not _retry_validation2.is_fallback:
                                logger.info(
                                    "[DIALOGUE_EXEC] mutter accepted for %s (not_addressed -> live)", task.owner_id
                                )
                                validation = _retry_validation2
                                raw = _retry_raw
                except Exception as _retry_e:
                    logger.warning("[DIALOGUE_EXEC] non_russian retry failed: %s", _retry_e)

            # ADR-O-454B V1: детектор прямого противоречия клеймам. Валидный
            # черновик против клейма имени игрока (NAME, polarity=True) в
            # ЭПИСТЕМИКЕ САМОГО адресата (§17: чужие store не читаются).
            # Порядок: pass -> лог; противоречие -> ОДНА перегенерация с
            # прицельной директивой (только клейм самого NPC); снова
            # противоречие/брак -> детерминированная безопасная клауза.
            # Логи [CLAIM-CONTRADICTION] без тихих пропусков.
            _cc_name = None
            if (
                (not validation.is_fallback)
                and (req.target_id or "") == "player"
                and self._epistemic_store is not None
            ):
                try:
                    from app.services.verbalization.claim_contradiction import (
                        detect_claim_contradiction as _cc_detect,
                    )
                    from app.services.verbalization.claim_contradiction import (
                        fallback_name_reply as _cc_fallback,
                    )
                    from app.services.verbalization.claim_contradiction import (
                        resolve_known_name as _cc_resolve,
                    )

                    _cc_name = _cc_resolve(
                        self._epistemic_store.get_all_for_agent(task.owner_id),
                        str(req.target_id or "player"),
                    )
                    if _cc_name:
                        _cc_verdict = _cc_detect(
                            str(_loud_getattr(validation, "text", "") or raw), _cc_name
                        )
                        if not _cc_verdict:
                            logger.info(
                                "[CLAIM-CONTRADICTION] npc=%s claim=name:%s verdict=pass",
                                task.owner_id,
                                _cc_name,
                            )
                        else:
                            logger.info(
                                "[CLAIM-CONTRADICTION] npc=%s claim=name:%s verdict=retry (%s)",
                                task.owner_id,
                                _cc_name,
                                _cc_verdict,
                            )
                            _cc_retry_prompt = (
                                user_prompt
                                + f"\n\n[СТРОГО: тебе известно имя собеседника — он представился как «{_cc_name}». "
                                + "НЕ отрицай это знание, не переспрашивай имя и не говори, что не знаешь его. "
                                + "Отвечай по существу вопроса.]"
                            )
                            _cc_raw = self._router.request_for_agent(
                                agent_name="npc",
                                prompt=_cc_retry_prompt,
                                system_prompt=system_prompt,
                                params=GenerationParams(max_tokens=220, repeat_penalty=1.2),
                            )
                            if isinstance(_cc_raw, str) and _cc_raw.strip():
                                _cc_val = self._validator.validate(
                                    _cc_raw,
                                    recent_text=(((_stm_text or "") + "\n" + (_history_text or "")).strip() or None),
                                    forbidden_stems=_forbidden_stems,
                                    direct_address=True,
                                    player_prefix=(str(_target_name or "").lower() or None),
                                    can_speak=getattr(req, "can_speak", True),
                                    can_move=getattr(req, "can_move", True),
                                )
                                _cc_again = _cc_detect(str(_cc_val.text or ""), _cc_name)
                                if not _cc_val.is_fallback and not _cc_again:
                                    validation, raw = _cc_val, _cc_raw
                                    logger.info(
                                        "[CLAIM-CONTRADICTION] npc=%s claim=name:%s verdict=pass (after retry)",
                                        task.owner_id,
                                        _cc_name,
                                    )
                                else:
                                    _cc_fb = _cc_fallback(str(task.campaign_id or ""), str(task.owner_id), _cc_name)
                                    _cc_fb_val = self._validator.validate(
                                        _cc_fb,
                                        recent_text=(((_stm_text or "") + "\n" + (_history_text or "")).strip() or None),
                                        forbidden_stems=_forbidden_stems,
                                        direct_address=True,
                                        player_prefix=(str(_target_name or "").lower() or None),
                                        can_speak=getattr(req, "can_speak", True),
                                        can_move=getattr(req, "can_move", True),
                                    )
                                    if not _cc_fb_val.is_fallback:
                                        validation, raw = _cc_fb_val, _cc_fb
                                    logger.info(
                                        "[CLAIM-CONTRADICTION] npc=%s claim=name:%s verdict=fallback",
                                        task.owner_id,
                                        _cc_name,
                                    )
                            else:
                                logger.info(
                                    "[CLAIM-CONTRADICTION] npc=%s claim=name:%s verdict=fallback (retry empty)",
                                    task.owner_id,
                                    _cc_name,
                                )
                except Exception as _cc_e:
                    # D5-паттерн: деградация канала, не тика (честный лог)
                    logger.warning("[CLAIM-CONTRADICTION] gate failed (fail-open): %s", _cc_e)
            if validation.is_fallback:
                # IPT-CLEANUP: WARNING → INFO. IPT использует fallback/stub LLM, который может возвращать не-русский текст.
                # В production это останется WARNING, но для IPT-лога это ожидаемый шум.
                logger.info(f"[DIALOGUE_EXEC] LLM response rejected ({validation.violation}). Using fallback.")

            # B4-R6: Response capture
            try:
                from app.services.logging_tools import log_full_prompt

                log_full_prompt(
                    {
                        "event": "llm_response",
                        "request_id": task.task_id,
                        "speaker_id": task.owner_id,
                        "raw_response": raw,
                        "validated_text": validation.text,
                        "validation_fallback": validation.is_fallback,
                        "validation_violation": _loud_getattr(validation, "violation", None),
                    }
                )
            except Exception:
                logger.debug("[OBS] response capture skipped")
            # FIX-K15 (удар 2): заглушки валидатора («Мир замирает в ожидании»,
            # «Ничего не произошло») — служебный текст рассказчика, а не
            # реплика НПС. Прежде они утекали в канал прямой речи
            # (тик 12, сессия 2026-12-06). НПС молчит по-человечески:
            # пустая реплика вместо служебной фразы.
            # FIX-K23 (DIAG137/138): слова -> дела. После ЖИВОЙ реплики НПС
            # классифицируем последнюю строку игрока из тетради и ставим
            # одноразовый импульс; DecisionHub следующего тика сам взвесит
            # (давление искривляет utility, не приказывает - ADR-O-391).
            if not validation.is_fallback:
                # NL-8b Receptivity Contract (шаг 3.1 / NL-D19, Веха-1): ответ
                # обязан отражать акт адресации («кто ты?» → имя, «что делаешь?»
                # → активность, «как дела?» → самочувствие). DEAF — наблюдаемость
                # (лог [NL_DEAF] — метрика шва), не блок: перегенерация — полный
                # гвард NL-8 (шаг 5.5, после зелёного NL-9).
                try:
                    from app.services.npc.dialogue_impulse import (
                        extract_last_player_line as _rv_line,
                    )
                    from app.services.verbalization.receptivity_validator import (
                        validate_receptivity as _rv_check,
                    )

                    _rv_question = _rv_line(_stm_text)
                    if _rv_question:
                        _rv = _rv_check(
                            raw_input=_rv_question,
                            response_text=str(validation.text or raw or ""),
                            npc_name=str(_target_name or ""),
                        )
                        if _rv is not None and not _rv.bound:
                            logger.warning(
                                f"[NL_DEAF] npc={task.owner_id} topic={_rv.topic} "
                                f"cause={_rv.cause} — ответ не отражает адресацию "
                                f"(вопрос: {_rv_question[:80]!r})"
                            )
                except Exception as _rv_err:  # noqa: BLE001 — наблюдатель не роняет диалог
                    logger.debug(f"[NL_DEAF] validator skipped: {_rv_err}")
                try:
                    from app.services.npc.dialogue_impulse import (
                        add_from_dialogue as _k23_add,
                    )
                    from app.services.npc.dialogue_impulse import (
                        extract_last_player_line as _k23_line,
                    )

                    _k23_q = _k23_line(_stm_text)
                    if _k23_q:
                        _k23_add(
                            str(task.campaign_id or ""),
                            str(task.owner_id or ""),
                            _k23_q,
                            secret_directive=bool(_secret_directive),
                        )
                except Exception as _k23_err:
                    logger.warning("[K23-IMPULSE] queue failed for %s: %s", task.owner_id, _k23_err)
            if validation.is_fallback:
                # 2.20 (D3): при secret_leak телесное молчание «…» заменено
                # внутриролевым отказом. ADR-O-454A.2 (Д): отказ собирает
                # резервный конструктор из целых клауз по Voice-профилю NPC
                # (тот же SpeechActSpec, что в директиве охраны; без LLM;
                # ключ md5 — прежний, прецедент К0-б). Остальные нарушения —
                # прежний контракт молчания (FIX-K15).
                _final_violation = str(_loud_getattr(validation, "violation", None) or "")
                if _final_violation.startswith("secret_leak"):
                    from app.services.verbalization.refusal_builder import (
                        build_refusal as _d3_build,
                    )
                    from app.services.verbalization.speech_act import (
                        spec_for_verdict as _d3_default_spec,
                    )

                    _refusal = _d3_build(
                        _sg_spec if _sg_spec is not None else _d3_default_spec("withhold"),
                        npc_id=str(task.owner_id or ""),
                        gender=_sg_gender,
                        key="{0}:{1}:{2}:{3}:{4}".format(
                            task.campaign_id,
                            task.owner_id,
                            req.target_id,
                            req.topic,
                            _loud_getattr(task, "tick", 0),
                        ),
                    )
                    logger.info(
                        "[D3-REFUSAL] %s: %s -> внутриролевой отказ (не «…»)",
                        task.owner_id,
                        _final_violation,
                    )
                    return _refusal
                return "…"
            from app.services.verbalization.utterance_hygiene import sanitize_utterance
            # Л1 (Б-3): срез эха директив/рамки; пусто после срезки — честная тишина.
            _utt_clean = sanitize_utterance(validation.text)
            return _utt_clean if _utt_clean.strip() else "…"
        except Exception as e:
            logger.error(f"[DIALOGUE_EXEC] LLM call failed: {e}. Raising exception to prevent silent failure.")
            raise
