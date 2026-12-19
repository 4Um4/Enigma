# path: /project/backend/app/services/memory/claim_bridge.py
"""
Назначение: 4.3/ЭТАП-5 (мост, live-fix) — реестр «речевое событие → минтнутый
клейм». В2: диалоговый слой только переносит метаданные. Клейм речи минтится
в ClaimEventSubscriber ПОСЛЕ публикации исходного PLAYER_SPOKE, чей payload
уходит в memory_manager.apply без claim_id. Реестр связывает их по
детерминированному ключу (event.id + md5(content)): запись появляется ТОЛЬКО
при реальном минте (выдумывать claim запрещено, ТЗ 4.3), эпистемическое
содержимое не копируется. Ключ включает дайджест контента: event.id
детерминирован по (type, source, timestamp=0.0, ordinal) — BUG-FB-037 — и
коллизирует между репликами одного источника; дайджест их разводит.
Коллизия event.id — отдельный тикет (S444/3).
"""
import hashlib
import threading

_lock = threading.Lock()
_registry: dict[str, str] = {}


def bridge_key(event_id: str, content: str) -> str:
    _digest = hashlib.md5((content or "").encode("utf-8")).hexdigest()[:12]
    return f"{event_id}:{_digest}"


def record(event_id: str, content: str, claim_id: str) -> None:
    if not event_id or not claim_id:
        return
    with _lock:
        _registry.setdefault(bridge_key(event_id, content), claim_id)


def lookup(event_id: str, content: str) -> str:
    with _lock:
        return _registry.get(bridge_key(event_id, content), "")


def clear() -> None:
    """Сброс реестра (поддержка микротестов)."""
    with _lock:
        _registry.clear()
