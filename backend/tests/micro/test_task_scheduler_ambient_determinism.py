# path: /project/backend/tests/micro/test_task_scheduler_ambient_determinism.py
"""
Назначение: S448 — регрессионные тесты контракта детерминированной публикации
ambient-диалоговых артефактов (синхронный main-thread исполнитель вместо
гонки ThreadPoolExecutor с дренажом). Контракт вердикта Мастера:
- ambient, извлечённый до drain тика N, публикуется в drain этого тика;
- ambient, извлечённый после drain, публикуется в следующем drain;
- порядок публикации = порядок dequeue;
- canonical (LLM) остаётся на асинхронном пуле;
- exactly-once и изоляция отказов.
Зависимости: pytest, app.services.game_loop.task_scheduler.TaskScheduler
Основные сущности: тесты A–F контракта детерминизма ambient.
"""

import pytest

from app.services.game_loop.task_scheduler import TaskScheduler


def _make_scheduler() -> TaskScheduler:
    """Scheduler без router: ambient-ветка (NpcConversation) не требует LLM."""
    return TaskScheduler()


def _ambient_task(speaker: str, target: str, tick: int = 1, counter: int = 0) -> dict:
    """Ambient-диалоговая задача: produces_claim=False + без proposition."""
    return {
        "kind": "dialogue",
        "task_id": f"task-{tick}-{speaker}-{counter}-dlg",
        "tick": tick,
        "counter": counter,
        "owner_id": speaker,
        "target_ids": [target],
        "priority": 3,
        "payload": {
            "intent_type": "offer_job",
            "target_id": target,
            "emotional_state": "нейтрально",
            "exposure_semantic": "normal",
        },
    }


def _canonical_task(speaker: str, target: str, tick: int = 1, counter: int = 0) -> dict:
    """Canonical-задача: proposition → enqueue-классификация canonical (пул)."""
    task = _ambient_task(speaker, target, tick=tick, counter=counter)
    task["payload"]["proposition"] = {"pred": "test", "text": "тест"}
    task["priority"] = 8
    return task


class _PoolSpy:
    """Шпион пула: фиксирует submit, ничего не исполняет (canonical не доезжает)."""

    def __init__(self) -> None:
        self.submits: list = []

    def submit(self, fn, *args, **kwargs):  # noqa: ANN001, ANN002, ANN003
        self.submits.append(fn)
        return _DoneFuture()


class _DoneFuture:
    def add_done_callback(self, cb) -> None:  # noqa: ANN001
        pass


class _ExecSpy:
    """Шпион executor'а: считает вызовы, делегирует внутреннему."""

    def __init__(self, inner) -> None:  # noqa: ANN001
        self.inner = inner
        self.calls: list[str] = []

    def execute(self, task):  # noqa: ANN001
        self.calls.append(task.task_id)
        yield from self.inner.execute(task)


class _Broken:
    """Executor, всегда бросающий исключение (проверка изоляции отказа)."""

    def execute(self, task):  # noqa: ANN001
        raise RuntimeError("boom")


def _scene(tick: int, tasks: list) -> dict:
    # game_time >= 600: PACING-порог ambient (600 game-сек) и очередь-cooldown
    # (30 game-сек) отсчитываются от дефолтного last=0 — первый admit требует now >= 600.
    return {"tick": tick, "game_time_seconds": 1000.0 + float(tick) * 10.0, "pending_tasks": tasks}


# A. Ambient до drain: артефакт в drain того же тика
def test_ambient_publishes_in_same_tick_drain() -> None:
    s = _make_scheduler()
    ss = _scene(1, [_ambient_task("merchant_goran", "blacksmith_orm")])
    s.execute_pending(ss, "c1")
    # синхронное исполнение: артефакт уже в outbox до явного drain
    s.drain_task_worker_outbox(ss)
    rd = ss.get("recent_dialogues", [])
    assert len(rd) == 1, f"ожидалась 1 реплика, получено {len(rd)}"
    assert rd[0]["speaker_id"] == "merchant_goran"


# B. Ambient после drain: отсутствует в завершённом drain, появляется в следующем
def test_ambient_after_drain_goes_to_next_drain() -> None:
    s = _make_scheduler()
    ss = _scene(1, [])
    s.execute_pending(ss, "c1")
    s.drain_task_worker_outbox(ss)
    assert ss.get("recent_dialogues", []) == [], "дренаж тика 1 обязан быть пустым"
    # задача попадает в очередь ПОСЛЕ дренажа тика 1 (поздний enqueue/PACING-возврат)
    s._dialogue_queue.enqueue(
        task_type="ambient",
        payload={"speaker_id": "merchant_goran", "task_dict": _ambient_task("merchant_goran", "blacksmith_orm")},
        priority=3,
        game_time_seconds=1010.0,
    )
    ss["tick"] = 2
    ss["game_time_seconds"] = 1010.0  # PACING 600+ и queue-cooldown 30+ от дефолтных нулей
    s.execute_pending(ss, "c1")
    s.drain_task_worker_outbox(ss)
    assert len(ss.get("recent_dialogues", [])) == 1, "артефакт обязан появиться в drain тика 2"


# C. Порядок публикации ambient = порядок dequeue (лимит 1 задача/тик, ADR-O-343:
# порядок проявляется последовательностью по тикам; при равном приоритете — FIFO)
def test_ambient_order_matches_dequeue() -> None:
    s = _make_scheduler()
    ss = _scene(
        1,
        [
            _ambient_task("merchant_goran", "blacksmith_orm", tick=1, counter=0),
            _ambient_task("maid_lusya", "blacksmith_orm", tick=1, counter=1),
        ],
    )
    s.execute_pending(ss, "c1")  # тик 1: enqueue обе, исполнение только первой (limit=1)
    s.drain_task_worker_outbox(ss)
    ss["pending_tasks"] = []
    ss["tick"] = 2
    ss["game_time_seconds"] = 1020.0
    s.execute_pending(ss, "c1")  # тик 2: вторая
    s.drain_task_worker_outbox(ss)
    rd = ss["recent_dialogues"]
    assert [e["speaker_id"] for e in rd] == ["merchant_goran", "maid_lusya"], (
        "порядок публикации обязан следовать порядку dequeue (FIFO при равном приоритете)"
    )


# D. Canonical isolation: canonical остаётся на пуле, ambient — синхронно
def test_canonical_stays_async() -> None:
    s = _make_scheduler()
    spy = _PoolSpy()
    s._executor_pool = spy  # type: ignore[assignment]
    ss = _scene(
        1,
        [
            _canonical_task("merchant_goran", "blacksmith_orm"),
            _ambient_task("maid_lusya", "blacksmith_orm"),
        ],
    )
    s.execute_pending(ss, "c1")  # тик 1: canonical (p8) dequeue первым → в пул; ambient ждёт (limit=1)
    s.drain_task_worker_outbox(ss)
    assert len(spy.submits) == 1, "canonical-задача обязана уехать в пул (1 submit)"
    assert ss.get("recent_dialogues", []) == [], "ambient в тике 1 ещё не исполнялась (limit=1/тик)"
    # тик 2: ambient доходит до синхронного исполнения
    ss["pending_tasks"] = []
    ss["tick"] = 2
    ss["game_time_seconds"] = 1020.0
    s.execute_pending(ss, "c1")
    s.drain_task_worker_outbox(ss)
    assert len(ss.get("recent_dialogues", [])) == 1, "ambient публикуется синхронно в тике dequeue"


# E. Exactly-once: без двойного исполнения и повторной публикации
def test_ambient_exactly_once() -> None:
    s = _make_scheduler()
    s._ambient_executor = _ExecSpy(s._ambient_executor)  # type: ignore[assignment]
    task = _ambient_task("merchant_goran", "blacksmith_orm")
    ss = _scene(1, [task])
    s.execute_pending(ss, "c1")
    s.drain_task_worker_outbox(ss)
    # повторный тик: pending_tasks очищен, задача не реконструируется заново
    ss["pending_tasks"] = []
    s.execute_pending(ss, "c1")
    s.drain_task_worker_outbox(ss)
    assert len(s._ambient_executor.calls) == 1, "задача обязана исполниться ровно один раз"
    assert len(ss.get("recent_dialogues", [])) == 1, "повторной публикации быть не должно"


# F. Failure isolation: отказ одной ambient-задачи не теряет остальные
def test_ambient_failure_isolated() -> None:
    s = _make_scheduler()
    s._ambient_executor = _Broken()  # type: ignore[assignment]
    ss = _scene(
        1,
        [
            _ambient_task("merchant_goran", "blacksmith_orm", tick=1, counter=0),
            _ambient_task("maid_lusya", "blacksmith_orm", tick=1, counter=1),
        ],
    )
    s.execute_pending(ss, "c1")  # тик 1: первая задача падает в _Broken, цикл жив
    s.drain_task_worker_outbox(ss)
    assert s.total_processed_tasks == 1, "первая задача дошла до исполнения (и упала изолированно)"
    # тик 2: следующая задача тоже исполняется — отказ первой не остановил очередь
    ss["pending_tasks"] = []
    ss["tick"] = 2
    ss["game_time_seconds"] = 1020.0
    s.execute_pending(ss, "c1")  # не бросает
    s.drain_task_worker_outbox(ss)
    assert s.total_processed_tasks == 2, "отказ первой задачи не должен прерывать очередь"
    assert ss.get("recent_dialogues", []) == []
