"""
path: backend/app/services/events/observation_subscriber.py
Назначение: Phase C (ADR-O-360) — второй канал поступления убеждений после
            testimony: прямое наблюдение мировых событий. Слушает THEFT,
            строит ClaimEvent(witness→witness) для агентов с LOS к источнику
            события. Пространственная мембрана — SpatialQueryService.visibility,
            НЕ event.radius (DEBT-R1).
Зависимости: app.domain.epistemology, app.domain.events, app.services.npc.*,
            app.services.spatial.spatial_query_service
Основные сущности: ObservationSubscriber, OBSERVABLE_EVENTS
"""

from __future__ import annotations

import logging
from typing import Any, Callable, Optional

from app.domain.epistemology import ClaimEvent, Predicate, Proposition
from app.domain.events import EventDTO
from app.services.npc.belief_revision_engine import BeliefRevisionEngine
from app.services.npc.epistemic_store import EpistemicStore
from app.services.npc.npc_loader import load_l2_state_from_runtime_dict

logger = logging.getLogger(__name__)

# ADR-O-360: дальность прямой видимости для наблюдения (калибруемый параметр,
# симметричен base_range="dim" из spatial_runtime.line_of_sight). ВАЖНО:
# SpatialQueryService.visibility() проверяет ТОЛЬКО стены (is_line_of_sight_clear),
# без дальности — поэтому мембрана наблюдения = visibility + distance.
# Полная унификация (light_level/density/danger) — ревизия ADR-O-360.
_OBSERVATION_SIGHT_RADIUS: float = 10.0

# События, наблюдаемые напрямую. Расширение списка — отдельной ревизией ADR-O-360
# (каждый новый EventType обязан иметь детерминированный маппинг на Predicate).
# ADR-O-360.
_OBSERVABLE_EVENT_PREDICATES: dict[str, Predicate] = {
    "theft": Predicate.STOLE,
    # G3-B (мини-ревизия ADR-O-360, вердикт Мастера): player-атака —
    # наблюдаемое событие. Свидетели (LOS+radius мембрана) получают
    # belief «player ATTACKED target» через тот же testimony-движок.
    "player_attacked": Predicate.ATTACKED,
    # SPATIAL-KNOWLEDGE-01 P3: «X прошёл через boundary в направлении Y».
    # payload: actor=X (source), target_id=Y (целевая локация). Свидетели —
    # те, кто ВИДИТActor в момент ухода (LOS-мембрана та же).
    "npc_exited_location": Predicate.EXITS_TO,
}

# ObservationSubscriber сам себе testimony: повторное наблюдение того же
# события тем же агентом усиливает убеждение через same-source ветку движка
# (+0.9*0.2), а не дублирует его. Это позволяет не патчить BeliefRevisionEngine.


class ObservationSubscriber:
    """Phase C: WORLD EVENT → (LOS мембрана) → ClaimEvent(witness→witness) → Store.

    Эпистемические гарантии:
    - Truth Immutability: подписчик только читает событие, ничего не пишет в мир;
    - No Telepathy: убеждение получает только агент с visibility() == True;
    - Epistemic Isolation: подписчик не читает TruthState / RelationshipStore.
    """

    def __init__(
        self,
        engine: BeliefRevisionEngine,
        store: EpistemicStore,
        spatial_query_provider: Optional[Callable[[], Any]] = None,
        tick_provider: Optional[Callable[[], int]] = None,
        memory_manager: Optional[Any] = None,
        npc_states_provider: Optional[Callable[[], list]] = None,
        campaign_id_provider: Optional[Callable[[], str]] = None,
    ) -> None:
        self._engine = engine
        self._store = store
        self._get_spatial_query = spatial_query_provider
        self._get_tick = tick_provider or (lambda: 0)
        # 3.2/MEM-1 (MEM-D39): witness-канал памяти L2. Убеждение свидетеля
        # (EpistemicStore) ≠ память о событии (EventMemory): NPC, видевший
        # кражу/атаку, должен ПОМНИТЬ её, а не только поверить. Провайдеры
        # None (легаси/тесты) — память не пишется, эпистемика прежняя.
        self._memory = memory_manager
        self._get_npc_states = npc_states_provider
        self._get_campaign_id = campaign_id_provider

    def on_world_event(self, event: Any) -> None:
        """Точка входа EventBus. THEFT → убеждение свидетелей (player, STOLE, target)."""
        event_type = getattr(event, "type", None)  # noqa: ENIGMA002
        # [OBS_DIAG] временный зонд (санитарно, удаляется после G3-B закрытия)
        print(f"[OBS_DIAG] on_world_event: type={event_type!r}")
        if event_type is None:
            return

        predicate = _OBSERVABLE_EVENT_PREDICATES.get(event_type.lower())
        if predicate is None:
            return

        payload = getattr(event, "payload", None) or {}  # noqa: ENIGMA002
        actor_id = getattr(event, "source", None)  # noqa: ENIGMA002
        target_id = payload.get("target_id")
        if not actor_id or not target_id:
            logger.warning(f"[OBSERVATION_SUB] {event_type}: нет actor/target — наблюдение пропущено")
            return

        witnesses = self._get_witnesses(actor_id)
        # [OBS_DIAG] временный зонд
        print(f"[OBS_DIAG] witnesses={witnesses} (actor={actor_id}, target={target_id})")
        if not witnesses:
            return

        proposition = Proposition(
            subject_id=actor_id,
            predicate=predicate,
            object_id=target_id,
            polarity=True,
        )
        tick = self._get_tick()
        for witness_id in witnesses:
            claim = ClaimEvent(
                event_id=str(getattr(event, "id", "")),  # noqa: ENIGMA002
                claim_id=f"observation-{getattr(event, 'id', '')}-{witness_id}",  # noqa: ENIGMA002
                speaker_id=witness_id,
                listener_id=witness_id,
                proposition=proposition,
                tick=tick,
            )
            existing = self._store.get(witness_id, proposition)
            record = self._engine.revise(
                witness_id,
                claim,
                existing,
                reliability_context={"source_type": "direct_observation"},
            )
            self._store.upsert(record)
            logger.info(
                f"[OBSERVATION_SUB] {witness_id} наблюдал {actor_id} "
                f"{predicate.value} {target_id} (conf={record.confidence:.2f})"
            )

        # 3.2/MEM-1 (MEM-D39): witness-память L2. Убеждение ≠ память: запись
        # EventMemory (perspective="witness" — apply вычислит: npc_id ≠ source
        # и ≠ target) в narrative_cache свидетеля. Жертва (witness == target_id)
        # исключена: её память ведёт реактивный контур боя, роль «victim» —
        # отдельная семантика (вердикт Мастера, S457 спектр реакций).
        if self._memory is not None and self._get_npc_states is not None:
            self._record_witness_memories(
                event_type=event_type,
                actor_id=str(actor_id),
                target_id=str(target_id),
                predicate=str(predicate.value),
                witnesses=[w for w in witnesses if w != str(target_id)],
                event_obj=event,
            )

    def _record_witness_memories(
        self,
        event_type: str,
        actor_id: str,
        target_id: str,
        predicate: str,
        witnesses: list[str],
        event_obj: Any,
    ) -> None:
        """Пишет EventMemory свидетеля через единый apply (та же мембрана
        clarity, тот же event_id-позвоночник, что у прямой записи)."""
        if not witnesses:
            return
        # гейты Optional-провайдеров (mypy misc/union-attr): провайдеры None
        # (легаси/тесты) — witness-память не пишется, эпистемика прежняя
        if self._memory is None or self._get_npc_states is None:
            return
        try:
            _npc_states = self._get_npc_states() or []
            if not _npc_states:
                return
            _campaign_id = self._get_campaign_id() if self._get_campaign_id else ""
            if not _campaign_id:
                return
            _tick = int(self._get_tick())
            for witness_id in witnesses:
                npc_dict = next(
                    (n for n in _npc_states if n.get("id") == witness_id or n.get("npc_id") == witness_id),
                    None,
                )
                if not npc_dict:
                    continue
                from app.models.npc_state import NPCState

                npc_state = load_l2_state_from_runtime_dict(npc_dict)
                mem_event = EventDTO.create(
                    event_type=event_type,
                    source=actor_id,
                    payload={
                        "npc_id": witness_id,
                        "target_id": target_id,
                        # Содержательная память: «что видел», не только тип.
                        "summary": f"Видел: {actor_id} {predicate} {target_id}",
                        "event_tick": _tick,
                    },
                    visibility="public",
                    radius=10.0,
                    persistence_level="session",
                    event_id=getattr(event_obj, "id", None),  # позвоночник события (A8/A13)
                )
                self._memory.apply(
                    mem_event,
                    npc_state,
                    campaign_id=_campaign_id,
                    spatial_query=self._get_spatial_query() if self._get_spatial_query else None,
                )
                NPCState.to_persistence_dict(npc_state, npc_dict)
                logger.info(f"[OBSERVATION_SUB] witness-memory: {witness_id} помнит {actor_id} {predicate} {target_id}")
        except Exception as mem_err:
            # Память — не эпистемика: провал witness-записи не валит belief-канал
            logger.warning(f"[OBSERVATION_SUB] witness-memory failed: {mem_err}")

    def _get_witnesses(self, actor_id: str) -> list[str]:
        """LOS-мембрана. Актёр не свидетель себе (self-exclusion), player включён
        как агент (ADR-O-358, S200). Радиус события игнорируется (DEBT-R1)."""
        sq = self._get_spatial_query() if self._get_spatial_query else None  # noqa: ENIGMA001
        if sq is None:
            logger.warning(
                "[OBSERVATION_SUB] SpatialQueryService недоступен — "
                "наблюдение невозможно (no telepathy, убеждение не создаётся)"
            )
            return []

        witnesses: list[str] = []
        positions = getattr(sq, "_npc_positions", {})  # noqa: ENIGMA002
        for entity_id in sorted(positions):  # детерминизм итерации
            if entity_id == actor_id:
                continue
            try:
                _dist = sq.distance(entity_id, actor_id)
                if _dist > _OBSERVATION_SIGHT_RADIUS:
                    continue
                if sq.visibility(entity_id, actor_id):
                    witnesses.append(entity_id)
            except Exception as e:
                logger.warning(f"[OBSERVATION_SUB] visibility({entity_id}, {actor_id}) failed: {e}")
        return witnesses
