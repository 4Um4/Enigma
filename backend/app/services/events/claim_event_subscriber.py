# backend/app/services/events/claim_event_subscriber.py
"""
path: /project/backend/app/services/events/claim_event_subscriber.py
Назначение: Адаптер между инфраструктурным событием (EventDTO) и эпистемической моделью (ClaimEvent).
Зависимости: app.domain.epistemology, app.services.events.event_bus
"""

import logging
from typing import Any, Optional

from app.core.loud_getattr import loud_getattr as _lg_la
from app.domain.epistemology import ClaimEvent, Predicate, Proposition, SpeechAct
from app.services.memory.claim_bridge import record as _bridge_record
from app.services.npc.belief_revision_engine import BeliefRevisionEngine
from app.services.npc.epistemic_store import EpistemicStore

logger = logging.getLogger(__name__)

# S20x (ADR-O-357 enforcement): инлайн-провайдер reliability УДАЛЁН.
# Каноническая реализация: app/services/npc/trust_based_reliability_provider.py
# (TrustBasedReliabilityProvider). Подписчик — потребитель reliability,
# но не владелец формулы trust → reliability.

HEARING_RADIUS = 10.0


class ClaimEventSubscriber:
    """
    Слушает COMMUNICATION_CLAIM и NPC_SPOKE на EventBus.
    Преобразует EventDTO в ClaimEvent и передаёт в BeliefRevisionEngine.
    S192: Observation Divergence — фильтрует слушателей через пространственную мембрану (SpatialQueryService).
    S199 (Фаза 8.3): Поддержка игрока как наблюдателя (observer_id="player").
    """

    def __init__(
        self,
        engine: BeliefRevisionEngine,
        store: EpistemicStore,
        spatial_query_provider: Optional[Any] = None,
    ):
        self._engine = engine
        self._store = store
        self._get_spatial_query = spatial_query_provider

    def on_npc_spoke(self, event: Any) -> None:
        """
        Фаза 8.3: Детерминированный fallback для NPC_SPOKE.
        Если LLM не предоставила proposition, извлекает его из intent_type.
        """
        import dataclasses

        if not hasattr(event, "payload"):
            return

        payload = event.payload
        # Если LLM уже предоставила proposition, COMMUNICATION_CLAIM обработает его.
        if payload.get("proposition"):
            return

        # DEF-KNOW (FIX-K2, закон Мастера «как в жизни»): СЛОВА — НЕ ФАКТЫ.
        # Фолбэк-фабрика intent->Proposition (accuse/praise/intimidate/attack
        # -> STOLE/HELPED/ATTACKED) выключена: она производила клеймы о третьих
        # лицах из одного типа интента — без verifier (P5-B) и без
        # свершившегося действия. Клеймы из речи рождаются только в
        # COMMUNICATION_CLAIM (verified) и само-референтных актах
        # (insult/assert) в on_player_spoke. Хвост метода ниже недостижим
        # (мёртвый код — убрать при уборке DEF-KNOW).
        return

        intent_type = payload.get("intent_type", "talk")
        target_id = payload.get("target_id")
        speaker_id = event.source

        # Маппинг интентов на пропозиции
        # subject_id — кто совершил действие, object_id — над кем/чем.
        prop = None
        if intent_type == "accuse" and target_id:
            # "Я обвиняю тебя в краже" -> target украл неизвестно что
            prop = Proposition(subject_id=target_id, predicate=Predicate.STOLE, object_id="unknown")
        elif intent_type == "praise" and target_id:
            # "Я хвалю тебя за помощь" -> target помог неизвестно кому
            prop = Proposition(subject_id=target_id, predicate=Predicate.HELPED, object_id="unknown")
        elif intent_type in ("intimidate", "attack") and target_id:
            # "Я угрожаю тебе" -> speaker напал на target
            prop = Proposition(subject_id=speaker_id, predicate=Predicate.ATTACKED, object_id=target_id)

        if prop:
            # Создаём НОВЫЙ payload и НОВЫЙ event, чтобы не мутировать frozen EventDTO
            new_payload = dict(payload)
            new_payload["proposition"] = {
                "subject_id": prop.subject_id,
                "predicate": prop.predicate.value,
                "object_id": prop.object_id,
                "polarity": True,
            }
            new_payload.setdefault("claim_id", f"fallback-{event.id}")
            new_payload.setdefault("speech_act", "assert")

            # Создаём новый event с теми же полями, но новым payload
            new_event = dataclasses.replace(event, payload=new_payload)
            self.on_claim_event(new_event)

    def on_player_spoke(self, event: Any) -> None:
        """G1 (GC-SOCIAL-01, Stage-1.5): PLAYER_SPOKE → ClaimEvent для слышащих
        NPC — симметрия testimony-канала (NPC→player доказан S200/β-G6).
        Зеркало on_npc_spoke-фоллбека: proposition строится ТОЛЬКО из DM-вектора
        (ADR-035: semantic_action/target_reference/target_id). Обычный dialogue
        без вектора — no-op: Stage-1.5 не «понимает» речь (граница M2/D —
        self-relevance/secret-семантика запрещены). Мембрана унаследована из
        on_claim_event (distance + can_observe по event.radius = SSOT Р-В)."""
        import dataclasses  # локальный — прецедент on_npc_spoke (шрам трека: №181)

        if not hasattr(event, "payload"):
            return

        payload = event.payload
        # COGNITIVE-CONTINUITY-01: PLAYER_INSULTS → Proposition(player, INSULTED, victim).
        # Ветка перед semantic_action / free-ASSERT: оскорбление — отдельный канал,
        # не требует DM-вектора. subject = игрок (оскорбитель), object = жертва.
        # Мембрана on_claim_event (distance + can_observe) фильтрует слушателей.
        _evt_type = str(_lg_la(event, "type", "") or "")
        _action_type = str(payload.get("action_type", "") or "")
        if "player_insults" in (_evt_type, _action_type):
            _victim = payload.get("target_id") or ""
            if _victim:
                _new_payload = dict(payload)
                _new_payload["proposition"] = {
                    "subject_id": getattr(event, "source", "player"),
                    "predicate": Predicate.INSULTED.value,
                    "object_id": _victim,
                    "polarity": True,
                }
                _new_payload.setdefault("claim_id", f"player-claim-{event.id}")
                _new_payload.setdefault("speech_act", "insult")
                # 4.3/ЭТАП-5 (мост, live-fix): реестр (event.id, content) -> claim_id
                _bridge_record(str(event.id), str(_new_payload.get("content") or ""), str(_new_payload["claim_id"]))
                self.on_claim_event(dataclasses.replace(event, payload=_new_payload))
            return
        semantic_action = payload.get("semantic_action")
        if not semantic_action:
            # USL-1.4 (ADR-O-437): free ASSERT path — игрок сказал что-то без
            # DM-вектора. Строим proposition(speaker, ASSERTS, content) и
            # делегируем on_claim_event. Существующие гейты эпистемики
            # (Proposition-guard line 154-189, can_observe line 217,
            # BeliefRevisionEngine + trust) фильтруют невалидные утверждения.
            # PLAYER_ASSERTION → CANON запрещён (USL-2) — on_claim_event
            # не пишет в канон/TruthState. Вердикт Мастера: не ограничивать
            # ASSERT временными маркерами — пусть все свободные утверждения
            # проходят через гейты.
            _content = payload.get("content") or ""
            if _content:
                _speaker = getattr(event, "source", "player")
                _new_payload = dict(payload)
                _new_payload["proposition"] = {
                    "subject_id": _speaker,
                    "predicate": Predicate.ASSERTS.value,
                    "object_id": str(_content)[:300],
                    "polarity": True,
                }
                _new_payload.setdefault("claim_id", f"player-claim-{event.id}")
                _new_payload.setdefault("speech_act", "assert")
                # 4.3/ЭТАП-5 (мост, live-fix): реестр (event.id, content) -> claim_id
                _bridge_record(str(event.id), str(_new_payload.get("content") or ""), str(_new_payload["claim_id"]))
                _new_event = dataclasses.replace(event, payload=_new_payload)
                self.on_claim_event(_new_event)
            return  # G1: без DM-вектора обработка завершена

        subject_of_claim = payload.get("target_reference") or payload.get("target_id")
        speaker = getattr(event, "source", "player")

        prop = None
        if semantic_action == "ACCUSE" and subject_of_claim:
            # "Игрок обвиняет target в краже" → target украл неизвестно что
            # (зеркало NPC-фоллбека accuse→STOLE, №177)
            prop = Proposition(subject_id=subject_of_claim, predicate=Predicate.STOLE, object_id="unknown")
        elif semantic_action == "THREATEN" and subject_of_claim:
            # "Игрок угрожает target" → игрок напал(угроза) на target
            prop = Proposition(subject_id=speaker, predicate=Predicate.ATTACKED, object_id=subject_of_claim)
        elif semantic_action == "HELP" and subject_of_claim:
            # "Игрок помог target" → игрок помог target
            prop = Proposition(subject_id=speaker, predicate=Predicate.HELPED, object_id=subject_of_claim)

        # 4.3/ЭТАП-5 (мост, live-fix ч.4): речевой вектор без пропозиции.
        # Live-факт k43fix4: DM/intent-resolution ставит semantic_action=DIALOGUE
        # для обычной речи (7/7 реплик), free-ASSERT-ветка (USL-1.4) не
        # выполнялась и клейм для реплики не минтился вовсе — мост
        # related_claim_ids в бою мёртв. Реплика с content при речевом векторе
        # (DIALOGUE/TALK) минтит ASSERT-клейм как в free-ASSERT: дословная
        # реплика, «понимания» речи нет, канон не пишется (USL-2). Векторы-
        # действия (MOVE/ATTACK/STEAL/GRAPPLE/...) — исполнение, не
        # утверждение: не минтят (их событие ведёт другая труба).
        if prop is None and semantic_action in ("DIALOGUE", "TALK"):
            _content = str(payload.get("content") or "")
            if _content:
                _new_payload = dict(payload)
                _new_payload["proposition"] = {
                    "subject_id": speaker,
                    "predicate": Predicate.ASSERTS.value,
                    "object_id": _content[:300],
                    "polarity": True,
                }
                _new_payload.setdefault("claim_id", f"player-claim-{event.id}")
                _new_payload.setdefault("speech_act", "assert")
                # мост: реестр (event.id, content) -> claim_id
                _bridge_record(str(event.id), str(_new_payload.get("content") or ""), str(_new_payload["claim_id"]))
                self.on_claim_event(dataclasses.replace(event, payload=_new_payload))
            return

        if prop:
            new_payload = dict(payload)
            new_payload["proposition"] = {
                "subject_id": prop.subject_id,
                "predicate": prop.predicate.value,
                "object_id": prop.object_id,
                "polarity": True,
            }
            new_payload.setdefault("claim_id", f"player-claim-{event.id}")
            new_payload.setdefault("speech_act", "assert")
            # 4.3/ЭТАП-5 (мост, live-fix): реестр (event.id, content) -> claim_id
            _bridge_record(str(event.id), str(new_payload.get("content") or ""), str(new_payload["claim_id"]))
            new_event = dataclasses.replace(event, payload=new_payload)
            self.on_claim_event(new_event)

    def on_claim_event(self, event: Any) -> None:
        if not hasattr(event, "payload"):
            logger.warning("[CLAIM_SUB] Event has no payload")
            return

        payload = event.payload
        prop_data = payload.get("proposition")
        if not prop_data:
            logger.warning("[CLAIM_SUB] No proposition in payload")
            return

        try:
            prop = Proposition(
                subject_id=prop_data.get("subject_id"),
                predicate=Predicate(prop_data.get("predicate")),
                object_id=prop_data.get("object_id"),
                polarity=prop_data.get("polarity", True),
            )

            # Proposition-guard (Understanding research, очередь №3, вердикт Мастера):
            # мусорная пропозиция не доезжает до веры. Галлюцинации LLM вида
            # {predicate: stole, object_id: None, polarity: None} ранее рождали
            # веры "[X] stole(player->None) conf=0.0" — повреждение эпистемики.
            # Проверяем СКОНСТРУИРОВАННЫЙ prop: .get(key, default) не подставляет
            # default при ключе со значением None.
            # Легитимные каналы не задеваются: observation-ветка и оба fallback'а
            # уже guard'ят target_id до построения пропозиции.
            _guard_reason = None
            if not prop.subject_id:
                _guard_reason = f"empty subject_id={prop.subject_id!r}"
            elif not prop.object_id:
                _guard_reason = f"empty object_id={prop.object_id!r}"
            elif prop.polarity is None:
                _guard_reason = "polarity=None"  # S313: runtime-гвард (cast лжёт на мусоре)
            else:
                # ⑤-B фаза-2 (S292): акторная мембрана subject'а. Claim о
                # не-акторе (subject='tavern:exit_south' — узел графа из
                # movement-семантики) попадал в EpistemicStore → S197-
                # таргетинг резолвил дверь целью WARN → шторм ~60/мин.
                # sanity_membrane.can_address — третий потребитель шва
                # (§ENIGMA-002: два домена есть → ADR-кандидат). Player —
                # легальный subject (NPC верят про игрока). Fail-closed:
                # мусорный claim не доходит до веры НИКОГДА.
                from app.domain.sanity_membrane import can_address

                if not can_address(event.source, str(prop.subject_id)) and str(prop.subject_id) != "player":
                    _guard_reason = (
                        f"non-actor subject_id={prop.subject_id!r} (sanity_membrane: claim о не-акторе не создаёт веру)"
                    )
            if _guard_reason:
                print(
                    f"[CLAIM_GUARD] proposition REJECTED: {_guard_reason} "
                    f"(predicate={getattr(prop.predicate, 'value', prop.predicate)}, "
                    f"source={getattr(event, 'source', '?')})"
                )  # временный зонд исследования
                return

            # S192.1: Perception Membrane Hardening.
            # target_id — это семантический адресат, но физически услышать могут только те, кто в радиусе.
            # Телепатия (передача убеждений без физического контакта) запрещена.
            _listeners = set()

            # S202: Определяем источник звука. Если это атака, звук исходит от цели (удар).
            _origin_id = event.source
            _prop_data = payload.get("proposition")
            if _prop_data and _prop_data.get("predicate") == "attacked":
                _origin_id = payload.get("target_id", event.source)

            if self._get_spatial_query:
                _sq = self._get_spatial_query()
                if _sq:
                    _npc_positions = getattr(_sq, "_npc_positions", {})  # noqa: ENIGMA002
                    # S198: Если spatial_query пуст, fallback на target_id (гарантия детерминизма)
                    if not _npc_positions:
                        _primary_target = payload.get("target_id")
                        if _primary_target:
                            _listeners.add(_primary_target)
                        # S199-завершение (RED-1): без пространственных данных fallback
                        # слышит и игрока — симметрично S198 (target_id); иначе игрок оглушён.
                        _listeners.add("player")
                    else:
                        from app.models.npc_state import PerceptualKernel

                        for _nid in _npc_positions.keys():
                            # S199 (Фаза 8.3): Игрок больше не исключается — он полноправный наблюдатель.
                            if _nid == _origin_id:
                                continue
                            _dist = _sq.distance(_origin_id, _nid)
                            if PerceptualKernel.can_observe(event, _dist, _nid, payload.get("target_id")):
                                _listeners.add(_nid)
                        # S198: Явно проверяем target_id, даже если он отсутствует в _npc_positions
                        _primary_target = payload.get("target_id")
                        if _primary_target and _primary_target not in _listeners:
                            if _primary_target not in _npc_positions:
                                _listeners.add(_primary_target)
                            else:
                                _dist = _sq.distance(_origin_id, _primary_target)
                                if PerceptualKernel.can_observe(event, _dist, _primary_target, _primary_target):
                                    _listeners.add(_primary_target)
                else:
                    _primary_target = payload.get("target_id")
                    if _primary_target:
                        _listeners.add(_primary_target)
                    # S199-завершение (RED-1): игрок не оглушается в degraded-режиме.
                    _listeners.add("player")
            else:
                _primary_target = payload.get("target_id")
                if _primary_target:
                    _listeners.add(_primary_target)
                # S199-завершение (RED-1): игрок не оглушается в degraded-режиме.
                _listeners.add("player")

            # S443 (0.5.4.8.7, Детерминизм): итерация слушателей — строго
            # отсортированная. set-итерация строк зависела от PYTHONHASHSEED:
            # при выпавшем порядке "player" раньше цели его собственная запись
            # (listener-копия, conf=0.5) успевала стать speaker_confidence для
            # остальных слушателей и занижала входящий клейм (0.305 вместо 0.6
            # в butterfly-тесте) — недетерминизм формулы доверия.
            for _listener_id in sorted(_listeners):
                # DEBT-R4 (S208): изоляция per-listener. Сбой ревизии одного
                # слушателя не должен молча убивать убеждения остальных
                # (класс инцидента S207: один битый элемент глушит хвост цикла).
                # Политика ARCH-017: Belief → degrade (продолжаем), но отказ
                # наблюдаем с идентификатором жертвы. Полная типизация ошибок
                # (PerceptionError-категории) — отдельная задача, не здесь.
                try:
                    claim = ClaimEvent(
                        event_id=str(event.id),
                        claim_id=payload.get("claim_id", str(event.id)),
                        speaker_id=event.source,
                        listener_id=_listener_id,
                        proposition=prop,
                        speech_act=SpeechAct(payload.get("speech_act", "assert")),
                        # R4 (Claim Bridge): событийное время — event_tick
                        # (ADR-O-399, ставится drain'ом в payload), fallback
                        # на legacy "tick". Неверный ноль устранён.
                        tick=int(payload.get("event_tick", 0) or payload.get("tick", 0) or 0),
                    )
                    existing = self._store.get(_listener_id, prop)
                    # COGNITIVE-CONTINUITY-01: provenance chain — original_source_id
                    # from speaker record (if exists), else speaker is original.
                    _speaker_record = self._store.get(event.source, prop)
                    _speaker_orig = _speaker_record.original_source_id if _speaker_record else event.source
                    updated_record = self._engine.revise(
                        _listener_id,
                        claim,
                        existing,
                        reliability_context={
                            "source_type": "testimony",
                            "original_source_id": _speaker_orig,
                            "speaker_confidence": _speaker_record.confidence if _speaker_record else 1.0,
                        },
                    )
                    self._store.upsert(updated_record)
                except Exception as _listener_err:
                    logger.error(
                        f"[CLAIM_SUB] Belief revision failed: listener={_listener_id}, "
                        f"claim={payload.get('claim_id', event.id)}: {_listener_err}",
                        exc_info=True,
                    )

        except Exception as e:
            logger.exception(f"[CLAIM_SUB] Failed to process claim event: {e}")
