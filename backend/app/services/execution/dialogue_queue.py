"""
path: /project/backend/app/services/execution/dialogue_queue.py
Назначение: Единая очередь LLM-вызовов с приоритетами и rate limiting для автономных NPC-NPC диалогов.
Зависимости: heapq, time, logging, uuid
Основные сущности: QueuedDialogue, DialogueQueue
"""

from __future__ import annotations

import heapq
import logging
from dataclasses import dataclass, field
from typing import Optional

logger = logging.getLogger(__name__)


@dataclass(order=True)
class QueuedDialogue:
    """Задача на LLM-генерацию реплики. Сортируется по priority (desc)."""

    priority: int  # 0-15, выше = важнее
    enqueued_at: float  # timestamp
    task_type: str = field(compare=False)  # canonical, eavesdrop, culmination, dm_response, ...
    payload: dict = field(compare=False)  # данные для LLM-вызова
    task_id: str = field(compare=False)


class DialogueQueue:
    """Единая очередь LLM-вызовов с приоритетами.

    Один LLM-вызов за раз (single-threaded). Все canonical/eavesdrop/DM
    запросы идут через эту очередь.

    Приоритеты (0-15):
        15 = crisis_anger (NPC в гневе, может атаковать)
        12 = dm_response (ответ игроку — высокий, но не кризис)
        10 = secret_relevant (разговор о секрете)
        8 = eavesdrop (игрок подошёл к разговору)
        5 = culmination (10+ ходов разговора)
        3 = npc_initiates_player (NPC подошёл к игроку)
    """

    MAX_RATE_PER_MINUTE = 20  # 20 LLM-вызовов в минуту максимум
    COOLDOWN_PER_NPC_SEC = 30  # Один NPC говорит раз в 30 сек
    # ENIGMA-ARCH-027: Базовый эксплуатационный лимит размера очереди.
    # В будущем выносится в CalibrationProfile.
    MAX_PENDING_TASKS = 20
    # BUG-05-v2: доля заполнения, с которой ambient-задачи дропаются
    # превентивно (мягкий backpressure). Переопределяется конструктором —
    # точка подключения CalibrationProfile (ENIGMA-ARCH-027).
    DEFAULT_BACKPRESSURE_RATIO: float = 0.7

    def __init__(self, backpressure_ratio: float = DEFAULT_BACKPRESSURE_RATIO) -> None:
        self._heap: list[QueuedDialogue] = []
        self._minute_count: int = 0
        self._minute_start: float = 0.0  # симуляционное время (game_time_seconds)
        self._recent_npc_speak: dict[str, float] = {}  # npc_id -> last_speak_game_time
        # ADR-O-399: монотонный ordering-counter для детерминированных task_id
        self._dlg_seq: int = 0
        # F5 (FIX тихая потеря): счётчик мусорных задач (speaker_id не строка),
        # снятых с кучи честно — с логом. INV-DIALOGUE-SCHEDULER-FAIL проверяет == 0.
        self._malformed_dropped: int = 0
        if not (0.0 < backpressure_ratio <= 1.0):
            raise ValueError(f"backpressure_ratio must be in (0, 1], got {backpressure_ratio}")
        self._backpressure_ratio = backpressure_ratio

    def enqueue(self, task_type: str, payload: dict, priority: int, game_time_seconds: float) -> str:
        """Добавить задачу в очередь с учётом BackpressurePolicy (ENIGMA-ARCH-027).

        Правила:
        - Ambient overflow: DROP (фоновая болтовня уничтожается).
        - Canonical overflow: PRESERVE (вытесняет ambient, если队列 полна).
        - Никакой деградации canonical -> ambient.
        """
        # ADR-O-399: task_id здесь — НЕ identity сущности и НЕ persistent ID,
        # а детерминированный ordering key конкретного enqueue-потока
        # (main-thread; последовательность enqueue детерминирована).
        # uuid4 запрещён: ключ входит в каноническую сортировку outbox
        # (прецедент ADR-O-365: domain/tasks.py).
        task_id = f"dlg-{int(game_time_seconds)}-{self._dlg_seq:06d}"
        self._dlg_seq += 1
        task = QueuedDialogue(
            priority=-priority,  # heapq = min-heap, инвертируем
            enqueued_at=game_time_seconds,
            task_type=task_type,
            payload=payload,
            task_id=task_id,
        )

        is_canonical = task_type == "canonical"
        current_size = len(self._heap)

        # BUG-05 backpressure (мягкий порог, аудит релиза): при заполнении
        # >=70% ambient-задачи не ставятся вовсе — очередь держит запас для
        # canonical, а WARNING-шторм на жёстком лимите (634 дропа/сессия на
        # медленном LLM) заменяется ранним INFO-дропом.
        if not is_canonical and current_size >= int(self.MAX_PENDING_TASKS * self._backpressure_ratio):
            logger.info(
                f"[DLG_QUEUE] Backpressure: dropped ambient task {task_id} "
                f"preemptively ({current_size}/{self.MAX_PENDING_TASKS} >= 70%)."
            )
            return task_id

        if current_size >= self.MAX_PENDING_TASKS:
            if not is_canonical:
                # Ambient overflow → DROP
                logger.warning(
                    f"[DLG_QUEUE] OVERFLOW: Dropped ambient task {task_id}. "
                    f"Queue is full ({current_size}/{self.MAX_PENDING_TASKS})."
                )
                return task_id  # Возвращаем ID, чтобы caller не падал, но в очередь не кладём

            # Canonical overflow → PRESERVE
            # Ищем ambient задачу для вытеснения
            evicted_idx = -1
            for i, item in enumerate(self._heap):
                if item.task_type == "ambient":
                    evicted_idx = i
                    break

            if evicted_idx != -1:
                evicted_task = self._heap.pop(evicted_idx)
                heapq.heapify(self._heap)  # Восстанавливаем инвариант кучи
                logger.warning(
                    f"[DLG_QUEUE] OVERFLOW: Evicted ambient task {evicted_task.task_id} "
                    f"to make room for canonical {task_id}."
                )
            else:
                # Очередь полна canonical задачами. Критическое насыщение.
                logger.error(
                    f"[DLG_QUEUE] OVERFLOW CRITICAL: Queue is full of canonical tasks "
                    f"({current_size}/{self.MAX_PENDING_TASKS}). Enqueueing {task_id} anyway, "
                    f"but system is lagging behind causal events."
                )

        heapq.heappush(self._heap, task)
        logger.info(f"[DLG_QUEUE] enqueued task_id={task_id} type={task_type} priority={priority}")
        return task_id

    def dequeue_next(self, game_time_seconds: float) -> Optional[QueuedDialogue]:
        """Возвращает следующую задачу с учётом rate limit и cooldown NPC."""
        now = game_time_seconds

        # Сброс минутного счётчика
        if now - self._minute_start > 60.0:
            self._minute_count = 0
            self._minute_start = now

        if self._minute_count >= self.MAX_RATE_PER_MINUTE:
            return None

        if not self._heap:
            return None

        # Ищем задачу, которая не нарушает cooldown NPC
        temp_skipped = []
        task = None

        while self._heap:
            candidate = heapq.heappop(self._heap)
            speaker_id = candidate.payload.get("speaker_id")
            if not isinstance(speaker_id, str):
                # F5 (FIX тихая потеря): задача с не-строчным speaker_id — мусор
                # по контракту очереди, но она не имеет права исчезать из кучи
                # молча: честная потеря = лог + счётчик (L4, INV-SILENT-FAILURE).
                self._malformed_dropped += 1
                logger.warning(
                    f"[DLG_QUEUE] malformed task dropped: task_id={candidate.task_id} "
                    f"speaker_id={speaker_id!r} (не строка), total={self._malformed_dropped}"
                )
                continue

            if speaker_id:
                last_speak = self._recent_npc_speak.get(speaker_id, 0)
                if now - last_speak < self.COOLDOWN_PER_NPC_SEC:
                    # NPC на cooldown'е, пропускаем
                    temp_skipped.append(candidate)
                    continue

            task = candidate
            self._recent_npc_speak[speaker_id] = now
            self._minute_count += 1
            break

        # Возвращаем пропущенные задачи обратно в очередь
        for skipped in temp_skipped:
            heapq.heappush(self._heap, skipped)

        return task

    def mark_completed(self, task_id: str) -> None:
        """Отметить задачу как выполненную."""
        pass  # В текущей реализации не требуется, так как dequeue_next уже вытащил задачу

    def requeue(self, task: QueuedDialogue) -> None:
        """PACING-возврат задачи в очередь БЕЗ пересоздания.

        Метрики очереди (вердикт Мастера: глубина / wait p90 / старейшая
        задача / player-addressed latency): прежний путь «enqueue заново»
        выдавал задаче новый task_id и новый enqueued_at — возраст задачи
        обнулялся на каждом отскоке, и долгое ожидание (в т.ч. голодание)
        было невидимо для измерений. requeue сохраняет идентичность и
        original enqueued_at: FIFO внутри приоритета честный, wait считается
        от первого enqueue. Размер инвариантен: один dequeue → один push.
        """
        heapq.heappush(self._heap, task)

    def oldest_wait(self, game_time_seconds: float) -> float:
        """Возраст старейшей задачи в очереди (каузальная ось), 0 если пусто."""
        if not self._heap:
            return 0.0
        return max(0.0, game_time_seconds - min(t.enqueued_at for t in self._heap))

    def pending_count(self) -> int:
        return len(self._heap)
