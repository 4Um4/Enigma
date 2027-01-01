from __future__ import annotations

# backend/app/services/events/event_bus.py
#
# Phase 3B.1 — EventBus: синхронный pub/sub
#
# Правила (из roadmap v8.1):
#   1. Единственная копия EventBus — только в events/. Нигде больше.
#   2. event_bus.publish() вызывается ТОЛЬКО из action/processor.py.
#      Никогда напрямую из агентов или sandbox_handler.
#   3. world_tick() работает без LLM. Только Python. Таймаут 5 сек.
#   4. Phase 3B.1: только синхронный режим.
#      Phase 3B.4: добавляется async очередь для world_tick.
#
# Подписчики (Phase 3B.3+):
#   - NPC AI (perception filter)
#   - LifeEngine
#   - FactionSystem (Phase 3E)
import dataclasses
import hashlib
import logging
from typing import Callable, Dict, List, Optional, Tuple
from uuid import UUID

from app.domain.events import EventDTO
from app.services.events.event_types import EventType

logger = logging.getLogger(__name__)


# Тип обработчика событий (Устав §2.1: только EventDTO)
EventHandler = Callable[[EventDTO], Optional[EventDTO]]


class EventBus:
    """
    Синхронный pub/sub для игровых событий.

    Использование:
        bus = get_event_bus()           # singleton
        bus.subscribe(EventType.PLAYER_ATTACKED, my_handler)
        results = bus.publish(event)    # все обработчики вызываются немедленно

    Phase 3B.4 расширение:
        bus.enqueue_for_tick(event)     # для world_tick (без LLM)
        events = bus.flush_tick_queue() # scheduler читает раз в N минут
    """

    def __init__(self) -> None:
        self._handlers: Dict[str, List[EventHandler]] = {}
        self._tick_queue: List[EventDTO] = []
        self._event_log: List[EventDTO] = []  # последние 100 событий для debug
        # P2 CFRM: Мост для деобъективации событий в возмущения поля
        self._cfrm_bridge: Optional[Callable[[EventDTO], None]] = None
        # V8-DEC-11 FIX: Dead Letter Queue для событий, упавших после retry
        self._dlq: List[EventDTO] = []
        # Event Identity (ADR): финализация id на входе в шину.
        # Провайдер — замыкание на scene_state через next_event_identity
        # (единственный писатель счётчиков). None (тесты/лаборатория) →
        # события сохраняют provisional id: полная обратная совместимость.
        self._identity_provider: Optional[Callable[[str, str], Tuple[int, int]]] = None
        # MEMORY-IDENTITY-01: последняя финализированная копия. EventDTO
        # frozen — publish не может мутировать id на месте, а контракт
        # publish (Закон 2.1.2: возвращаются только результаты обработчиков)
        # менять нельзя. Единственный легальный канал «каким стало событие
        # после шины» — без него издатели (SpatialEventDetector) отдают в
        # фазы provisional-объект, и память пишет id ≠ bus-id.
        self.last_published: Optional[EventDTO] = None

    # ── CFRM Buffer Control ───────────────────────────────────────────────

    def attach_cfrm_bridge(self, bridge: Callable[[EventDTO], None]) -> None:
        """Привязывает функцию-мост для деобъективации на время тика.

        Все события, проходящие через publish(), будут пропущены через мост,
        превращаясь из объективных EventDTO в возмущения поля (FieldDisturbance).
        """
        self._cfrm_bridge = bridge

    def detach_cfrm_bridge(self) -> None:
        """Отвязывает мост в конце тика."""
        self._cfrm_bridge = None

    # ── Event Identity ────────────────────────────────────────────────────

    def set_identity_provider(self, provider: Optional[Callable[[str, str], Tuple[int, int]]]) -> None:
        """Привязывает провайдер identity: (event_type, source) -> (tick, ordinal).

        Прецедент API — attach_cfrm_bridge. Финализация происходит ровно
        один раз на входе в шину (Закон 5.1): каждый publish = отдельное
        событие = собственный ordinal. Порядок publish детерминирован
        (drain-сортировка, фазы оркестратора) → ordinals воспроизводимы
        при replay (INV-REPLAY-DETERMINISM).
        """
        self._identity_provider = provider

    def _finalize_identity(self, event: EventDTO) -> EventDTO:
        """Финализирует (event_tick, ordinal) → детерминированный event_id.

        Identity-контракт: (type, source, tick, ordinal). Payload — DATA,
        в seed не входит. timestamp синхронизируется с тиком присвоения;
        событийное время payload["event_tick"] (ADR-O-399) не затрагивается.
        """
        if self._identity_provider is None:
            return event
        try:
            # MEM-D41: ровно ОДИН вызов провайдера. Прежде вызов дублировался
            # (try + повтор после except) — каждый publish сжигал 2 ординала;
            # детерминированно, но семантика ординалов искажена (пропуск
            # чисел и сдвиг нумерации последующих событий).
            _tick, _ordinal = self._identity_provider(event.type, event.source)
        except LookupError:
            # Громкая телеметрия, provisional fallback: событие не теряется,
            # но отсутствие сцены фиксируется (L4-дисциплина, не молчание)
            logger.error(f"[EVENT_IDENTITY] no scene for {event.type}/{event.source} — provisional id")
            return event
        _payload = event.payload
        if isinstance(_payload, dict) and "event_tick" not in _payload:
            # SPATIAL-UNIFICATION (B4): прованс по умолчанию = identity-тик
            # (время публикации в сцене). Штампы ADR-O-399 не перетираются.
            event = dataclasses.replace(event, payload={**_payload, "event_tick": int(_tick)})
        _seed = f"{event.type}:{event.source}:{_tick}:{_ordinal}".encode("utf-8")
        return dataclasses.replace(
            event,
            id=UUID(hex=hashlib.md5(_seed).hexdigest()),
            timestamp=float(_tick),
        )

    # ── Подписка ──────────────────────────────────────────────────────────

    def subscribe(self, event_type: EventType, handler: EventHandler) -> None:
        """
        Регистрирует обработчик для типа события.
        Обработчик вызывается синхронно при publish().

        handler(event: EventDTO) -> Optional[Dict[str, Any]]
          Возвращает dict с результатом (добавляется в results publish)
          или None (игнорируется).
        """
        self._handlers.setdefault(event_type.value, []).append(handler)
        logger.debug(f"[EVENT_BUS] Подписан обработчик на {event_type.name}: {handler.__qualname__}")

    def prioritize(self, event_type: EventType, handler: EventHandler) -> None:
        """4.3/ЭТАП-5 (мост, live-fix): поднять обработчик в голову диспатча.

        Порядок подписок на один тип значим: минт клейма (ClaimEventSubscriber)
        обязан вызываться РАНЬШЕ DialogueMemorySubscriber, который пишет память
        и берёт claim_id из реестра claim_bridge. Инвариант порядка фиксируется
        здесь явно, а не неявной последовательностью init-блоков game_loop.
        Детерминизм: порядок фиксированный, replay-безопасно.
        """
        _handlers = self._handlers.get(event_type.value, [])
        if handler in _handlers:
            _handlers.remove(handler)
            _handlers.insert(0, handler)

    def unsubscribe(self, event_type: EventType, handler: EventHandler) -> None:
        """Удаляет обработчик."""
        handlers = self._handlers.get(event_type.value, [])
        if handler in handlers:
            handlers.remove(handler)

    # ── Публикация ────────────────────────────────────────────────────────

    def publish(self, event: EventDTO) -> List[EventDTO]:
        """Публикует событие — вызывает всех подписчиков синхронно.

        Закон 2.1.1: publish() принимает только EventDTO. Всё остальное — TypeError.
        Закон 2.1.2: Возвращает List[EventDTO] — результаты обработчиков.
        """
        if not isinstance(event, EventDTO):
            raise TypeError(f"EventBus.publish() принимает только EventDTO, получен {type(event).__name__}")

        # Event Identity: финализация id ДО любых подписчиков и CFRM-моста —
        # все потребители видят финальный identity
        event = self._finalize_identity(event)
        self.last_published = event

        # P2 CFRM: Деобъективация — превращение события в возмущение поля
        if self._cfrm_bridge is not None:
            self._cfrm_bridge(event)

        results: List[EventDTO] = []
        # S122 FIX: Нормализация ключа. subscribe использует .value (строку),
        # поэтому publish также обязан искать по строке, иначе обработчики не найдутся.
        _evt_type = event.type if isinstance(event.type, str) else getattr(event.type, "value", str(event.type))
        handlers = self._handlers.get(_evt_type, [])

        for handler in handlers:
            # V8-DEC-11 FIX: Retry (1 attempt) + DLQ on final failure
            _success = False
            for _attempt in range(2):
                try:
                    result = handler(event)
                    if isinstance(result, EventDTO):
                        results.append(result)
                    _success = True
                    break
                except Exception as e:
                    if _attempt == 0:
                        logger.warning(
                            f"[EVENT_BUS] Обработчик упал (попытка 1/2): {handler.__qualname__} → {e}. Retrying..."
                        )
                    else:
                        logger.error(
                            f"[EVENT_BUS] Обработчик упал (попытка 2/2): {handler.__qualname__} → {e}. Sending to DLQ.",
                            exc_info=True,
                        )

            if not _success:
                self._dlq.append(event)
                if len(self._dlq) > 100:  # Ограничиваем размер DLQ
                    self._dlq.pop(0)

        # логируем для debug (последние 100)
        self._event_log.append(event)
        if len(self._event_log) > 100:
            self._event_log.pop(0)

        if handlers:
            logger.info(
                f"[EVENT_BUS] {event.type} "
                f"от {event.source!r} → "
                f"{len(handlers)} обработчиков, {len(results)} результатов"
            )

        return results

    def publish_many(self, events: List[EventDTO]) -> List[EventDTO]:
        """Публикует несколько событий подряд. Возвращает все результаты (EventDTO)."""
        all_results = []
        for event in events:
            all_results.extend(self.publish(event))
        return all_results

    # ── Phase 3B.4: очередь для world_tick ───────────────────────────────

    def enqueue_for_tick(self, event: EventDTO) -> None:
        """
        Добавляет событие в очередь для обработки в world_tick().
        НЕ вызывает обработчиков немедленно.
        НЕ вызывает LLM — только Python-движки обработают при следующем тике.
        Phase 3B.4: scheduler читает эту очередь каждые N минут.
        """
        # Event Identity: события tick-очереди финализируются на enqueue —
        # flush_tick_queue не входит в publish, это единственная точка
        event = self._finalize_identity(event)
        self.last_published = event
        self._tick_queue.append(event)

    def flush_tick_queue(self) -> List[EventDTO]:
        """Возвращает накопленные события и очищает очередь."""
        events, self._tick_queue = self._tick_queue, []
        return events

    # ── Утилиты ───────────────────────────────────────────────────────────

    def get_recent_events(self, limit: int = 20, campaign_id: str = "") -> List[EventDTO]:
        """Последние N событий для debug и context_builder.
        Если campaign_id указан — фильтрует только события этой кампании.
        """
        if campaign_id:
            filtered = [e for e in self._event_log if e.payload.get("campaign_id") == campaign_id]
            return filtered[-limit:]
        return self._event_log[-limit:]

    def get_subscriber_count(self, event_type: EventType) -> int:
        return len(self._handlers.get(event_type.value, []))

    def clear(self) -> None:
        """Сбрасывает все подписки и очереди. Для тестов."""
        self._handlers.clear()
        self._tick_queue.clear()
        self._event_log.clear()
        self._identity_provider = None
        self.last_published = None


# ── Singleton ─────────────────────────────────────────────────────────────────
# Единственный экземпляр EventBus на всё приложение.
# Импортировать через get_event_bus(), не напрямую через _bus.

_bus: Optional[EventBus] = None


def get_event_bus() -> EventBus:
    """
    Возвращает singleton EventBus.
    Создаёт при первом вызове.
    """
    global _bus
    if _bus is None:
        _bus = EventBus()
        logger.info("[EVENT_BUS] EventBus инициализирован")
    return _bus


def reset_event_bus() -> None:
    """Сбрасывает singleton. Только для тестов."""
    global _bus
    _bus = None
