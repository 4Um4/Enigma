"""path: /project/backend/tests/micro/test_queue_metrics_observability.py

Назначение: четыре метрики очереди (вердикт Мастера, S462-бис) — глубина,
    ожидание, старейшая задача, player-addressed latency. Стражи:
    requeue сохраняет идентичность задачи и original enqueued_at (возраст
    не обнуляется PACING-отскоками — прежде «enqueue заново» прятал долгое
    ожидание от измерений); oldest_wait считает возраст по каузальной оси.
Зависимости: app.services.execution.dialogue_queue.
Основные сущности: тесты DialogueQueue.requeue / oldest_wait.
"""

from __future__ import annotations

from app.services.execution.dialogue_queue import QueuedDialogue, DialogueQueue


def _task(seq: int, enqueued_at: float, priority: int = 8) -> QueuedDialogue:
    return QueuedDialogue(
        priority=-priority,
        enqueued_at=enqueued_at,
        task_type="canonical",
        payload={"speaker_id": f"npc_{seq}", "task_dict": {}},
        task_id=f"dlg-0-{seq:06d}",
    )


def test_requeue_preserves_identity_and_age() -> None:
    """PACING-возврат: тот же task_id, тот же enqueued_at — wait честен."""
    q = DialogueQueue()
    q.enqueue(task_type="canonical", payload={"speaker_id": "npc_a", "task_dict": {}}, priority=8, game_time_seconds=100.0)
    task = q.dequeue_next(game_time_seconds=100.0)
    assert task is not None
    original_id = task.task_id
    original_enqueued_at = task.enqueued_at

    q.requeue(task)

    assert q.pending_count() == 1
    again = q.dequeue_next(game_time_seconds=200.0)
    assert again is not None
    assert again.task_id == original_id, "requeue обязан сохранить task_id"
    assert again.enqueued_at == original_enqueued_at, (
        "requeue обязан сохранить enqueued_at — иначе PACING-отскоки обнуляют возраст"
    )


def test_requeue_fifo_within_priority() -> None:
    """При равном приоритете порядок обслуживания — по оригинальному enqueue
    (heapq сравнивает (-priority, enqueued_at): старейший — первым)."""
    q = DialogueQueue()
    # cooldown NPC 30 game-сек: первый dequeue обязан быть за порогом (>=30).
    q.enqueue(task_type="canonical", payload={"speaker_id": "npc_a", "task_dict": {}}, priority=8, game_time_seconds=100.0)
    q.enqueue(task_type="canonical", payload={"speaker_id": "npc_b", "task_dict": {}}, priority=8, game_time_seconds=110.0)
    first = q.dequeue_next(game_time_seconds=110.0)
    assert first is not None
    assert first.payload["speaker_id"] == "npc_a"
    q.requeue(first)  # PACING-возврат: возраст сохранён → npc_a снова старейшая
    second = q.dequeue_next(game_time_seconds=140.0)
    assert second is not None
    assert second.payload["speaker_id"] == "npc_a", "FIFO: старейшая задача обслуживается первой"
    third = q.dequeue_next(game_time_seconds=150.0)
    assert third is not None
    assert third.payload["speaker_id"] == "npc_b"


def test_oldest_wait_causal_axis() -> None:
    """Старейшая задача: возраст по каузальной оси, пустая очередь = 0."""
    q = DialogueQueue()
    assert q.oldest_wait(100.0) == 0.0
    q.enqueue(task_type="canonical", payload={"speaker_id": "npc_a", "task_dict": {}}, priority=8, game_time_seconds=40.0)
    q.enqueue(task_type="canonical", payload={"speaker_id": "npc_b", "task_dict": {}}, priority=8, game_time_seconds=90.0)
    assert q.oldest_wait(100.0) == 60.0, "возраст считается от СТАРЕЙШЕЙ задачи"
    assert q.oldest_wait(30.0) == 0.0, "отрицательный возраст клампится в 0"
