"""path: /project/backend/app/services/events/player_speech_act_subscriber.py

Назначение: Consumption v0 (вердикт Мастера, α-вариант): PLAYER_SPOKE →
    semantic_acts → SELF_INTRODUCTION{name} → Claim в существующую
    DialogueSession (v0-хранилище, DialogueSession.add_claim).
    ГРАНИЦА: Claim = «игрок представился как X» — кратковременный вход
    в cognition NPC, НЕ permanent memory. Запрещено вердиктом:
    TruthState, глобальный player_name, NameKnowledge-persistence,
    запись памяти LLM (детерминированная конвертация акт→claim).
    Идемпотентность по event_id (прецедент Q5/ADR-O-382).
Зависимости: app.services.memory.memory_manager (инъекция).
Основные сущности: PlayerSpeechActSubscriber.
"""

import logging
from typing import Any

logger = logging.getLogger(__name__)

_MAX_NAME_LEN = 64
_INTRO_CONFIDENCE = 0.9


class PlayerSpeechActSubscriber:
    """Детерминированный потребитель речевых актов игрока (v0: только
    SELF_INTRODUCTION). Без LLM: Python — хозяин причинной записи."""

    def __init__(
        self,
        memory_manager: Any,
        campaign_id_provider: Any = None,
        tick_provider: Any = None,
        claim_subscriber_provider: Any = None,  # Шаг 4 (1α): ленивый геттер ClaimEventSubscriber
    ) -> None:
        self._memory = memory_manager
        self._get_campaign_id = campaign_id_provider or (lambda: "Open_road")
        self._get_tick = tick_provider or (lambda: 0)
        # Ленивое разрешение: epistemic-подписчик регистрируется позже
        # dialogue-проводки — ссылка резолвится в момент использования.
        self._get_claim_subscriber = claim_subscriber_provider or (lambda: None)

    def on_player_spoke(self, event: Any) -> None:
        try:
            payload = getattr(event, "payload", {}) or {}  # noqa: ENIGMA002
            acts = payload.get("semantic_acts") or []
            # Л2-наблюдаемость: различаем «PSA не получил событие» и «акт
            # не SELF_INTRODUCTION» — обе причины раньше были невидимы.
            logger.info(
                "[SPEECH_ACT] on_player_spoke: acts=%d types=%s",
                len(acts),
                [str(a.get("type")) for a in acts if isinstance(a, dict)],
            )
            if not acts:
                # Л2 (Б-2) наблюдаемость: прежний тихий return прятал разрыв
                # доставки актов (компрессор построил — шина отдала пусто).
                logger.info("[SPEECH_ACT] PLAYER_SPOKE без semantic_acts — no-op")
                return
            event_id = str(getattr(event, "id", "") or "")  # noqa: ENIGMA002
            campaign_id = self._get_campaign_id()
            tick = int(self._get_tick())

            for act in acts:
                if not isinstance(act, dict) or act.get("type") != "SELF_INTRODUCTION":
                    continue
                params = act.get("params") or {}
                name = str(params.get("name") or "").strip()
                if not name or len(name) > _MAX_NAME_LEN:
                    logger.warning(f"[SPEECH_ACT] SELF_INTRODUCTION с невалидным name — пропущен (len={len(name)})")
                    continue
                # Л2 (Б-2): мембрана слушающих. Публичное представление
                # («встал в центре таверны — Здравствуйте, народ!») доходит
                # до всех услышавших; адресное — одному (Consumption v0).
                listeners = self._intro_listeners(payload, event)
                if not listeners:
                    logger.info("[SPEECH_ACT] SELF_INTRODUCTION: слушателей не найдено — claim не пишется")
                    continue
                for npc_id in listeners:
                    self._deliver_intro(campaign_id, tick, event_id, name, npc_id, payload, event)
                logger.info(
                    f"[SPEECH_ACT] SELF_INTRO «{name}» → {len(listeners)} слушающих: {','.join(listeners)}"
                )
        except Exception as e:
            # Подписчик не роняет тик (прецедент per-listener изоляции S208).
            logger.warning(f"[SPEECH_ACT] on_player_spoke failed: {e}")

    def wire_public_listeners(self, npc_states_provider: Any, spatial_query_provider: Any = None) -> None:
        """Л2 (Б-2): поздняя проводка мембраны слушающих (конструктор не трогаем)."""
        self._get_npc_states = npc_states_provider
        self._get_spatial_query = spatial_query_provider

    _CROWD_REFS = frozenset({"player", "all", "все", "всех", "народ", "public", "everyone", "crowd"})

    def _intro_listeners(self, payload: dict, event: Any) -> list:
        """Л2 (Б-2): кто слышит самопредставление.
        Адресная реплика (target_reference на конкретного NPC или структурный
        target_id из клика) — один слушатель (семантика Consumption v0).
        Обращение к толпе или реплика БЕЗ адресата (крик в комнату) —
        мембрана слышимости: spatial can_observe, фолбэк v0 — весь
        NPC-снапшот (уточнение радиуса — шаг Л5)."""
        npc_id = str(payload.get("target_id") or payload.get("target") or "")
        target_reference = str(payload.get("target_reference") or "").strip().lower()
        if target_reference not in self._CROWD_REFS:
            if npc_id and npc_id not in ("player", "all"):
                # конкретный адресат (имя в речи или клик) — адресная реплика
                return [npc_id]
        listeners: list = []
        _get_sq = getattr(self, "_get_spatial_query", None)
        _sq = _get_sq() if _get_sq else None
        if _sq is not None:
            try:
                from app.models.npc_state import PerceptualKernel

                positions = getattr(_sq, "_npc_positions", {}) or {}
                _origin = str(getattr(event, "source", "") or "")
                for nid in sorted(positions.keys()):
                    if nid == _origin:
                        continue
                    _dist = _sq.distance(_origin, nid)
                    if PerceptualKernel.can_observe(event, _dist, nid, payload.get("target_id") or None):
                        listeners.append(nid)
            except Exception as _mem_err:  # noqa: ENIGMA001
                logger.warning(f"[SPEECH_ACT] spatial membrane failed: {_mem_err}")
        if not listeners:
            _get_states = getattr(self, "_get_npc_states", None)
            for st in (_get_states() or []) if _get_states else []:
                if isinstance(st, dict):
                    nid = str(st.get("id") or st.get("npc_id") or "")
                else:
                    nid = str(getattr(st, "id", "") or getattr(st, "npc_id", "") or "")
                if nid and nid not in ("player", "all") and nid != str(getattr(event, "source", "") or ""):
                    listeners.append(nid)
        return sorted(set(listeners))

    def _deliver_intro(self, campaign_id: str, tick: int, event_id: str, name: str, npc_id: str, payload: dict, event: Any) -> None:
        """Л2: клейм самопредставления одному слушающему NPC:
        DialogueSession (кратковременная cognition) + EpistemicStore
        через ClaimEventSubscriber (детерминированный Шаг 4, без LLM)."""
        session = self._memory.get_dialogue_session(campaign_id, npc_id, partner_id="player")
        if event_id and any(
            c.event_id == event_id
            for c in getattr(session, "claims", [])  # noqa: ENIGMA002
        ):
            logger.debug(f"[SPEECH_ACT] дубль event_id={event_id[:8]} для {npc_id} — skip")
            return
        session.add_claim(
            text=f"представился как «{name}»",
            speaker="player",
            confidence=_INTRO_CONFIDENCE,
            tick=tick,
            event_id=event_id,
        )
        _claim_sub = self._get_claim_subscriber()
        if _claim_sub is not None:
            import dataclasses as _dc

            _new_payload = dict(payload)
            _new_payload["proposition"] = {
                "subject_id": "player",
                "predicate": "name",
                "object_id": name,
                "polarity": True,
            }
            _new_payload.setdefault("claim_id", f"player-selfintro-{event_id}")
            _new_payload.setdefault("speech_act", "assert")
            # перезапись обязательна: structural target публичной реплики —
            # цель прошлой реплики, а не адресат этой
            _new_payload["target_id"] = npc_id
            _claim_sub.on_claim_event(_dc.replace(event, payload=_new_payload))

        """Адресат = реальный актор мира (F2-гард прецедента
        npc_dialogue_subscriber: узлы графа/объекты не заводят сессий)."""
        npc_id = str(payload.get("target_id") or payload.get("target") or "")
        if not npc_id or npc_id in ("player", "all"):
            return ""
        return npc_id
