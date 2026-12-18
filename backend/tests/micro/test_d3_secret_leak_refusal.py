# path: /backend/tests/micro/test_d3_secret_leak_refusal.py
"""
Назначение: 2.20 (D3) — при secret_leak NPC отвечает внутриролевым отказом,
    а не «…». Детерминированный выбор пула по md5 (прецедент К0-б).
    Утечка с суффиксом основы ("secret_leak:<стем>") попадает в ретрай.
Запуск: cd backend && python -m pytest tests/micro/test_d3_secret_leak_refusal.py -v
"""

import sys
from pathlib import Path
from types import SimpleNamespace

_BACKEND = Path(__file__).resolve().parents[2]
for _p in (str(_BACKEND), str(_BACKEND / "tests")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from app.domain.communication import DialogueRequest, ExposureLevel
from app.domain.execution import QueuedTask, TaskKind, TaskPriority
from app.services.execution.dialogue_executor import (
    _D3_REFUSALS,
    _d3_pick_refusal,
    DialogueExecutor,
)


class _CountingRouter:
    """Отдаёт реплики по очереди; считает вызовы (ретрай = 2-й вызов)."""

    def __init__(self, replies):
        self._replies = list(replies)
        self.calls = 0

    def request_for_agent(self, agent_name, prompt, system_prompt, params):
        self.calls += 1
        return self._replies[min(self.calls, len(self._replies)) - 1]

    def _abort_generation(self) -> None:
        pass


def _make_task_req():
    req = DialogueRequest(
        topic="гильдия",
        target_id="player",
        exposure=ExposureLevel(semantic="normal"),
        intent_type="talk",
    )
    task = QueuedTask(
        task_id="d3-1",
        tick=100,
        counter=0,
        kind=TaskKind.DIALOGUE,
        priority=TaskPriority.NORMAL,
        creator_system="test",
        owner_id="thief_shadow",
        target_ids=["player"],
        payload=req,
        created_tick=100,
    )
    return task, req


def _executor_with_validator(router, sequence):
    """sequence: (is_fallback, violation, text) по вызовам validate."""
    ex = DialogueExecutor(router=router)
    calls = {"n": 0}

    def _validate(*args, **kwargs):
        i = min(calls["n"], len(sequence) - 1)
        calls["n"] += 1
        f, v, t = sequence[i]
        return SimpleNamespace(is_fallback=f, violation=v, text=t)

    ex._validator = SimpleNamespace(validate=_validate)
    return ex


def test_d3_double_leak_returns_in_role_refusal():
    """Обе попытки бракуются по secret_leak -> детерминированный отказ, не «...»."""
    task, req = _make_task_req()
    router = _CountingRouter(["Я из гильдии теней.", "Да я в гильдии состою."])
    ex = _executor_with_validator(
        router,
        [(True, "secret_leak:гильд", ""), (True, "secret_leak:гильд", "")],
    )
    text = ex._generate_with_router(task, req, None)
    assert router.calls == 2, "ретрай при утечке должен был случиться"
    assert text in _D3_REFUSALS
    assert text != "…"


def test_d3_retry_pass_gives_live_reply():
    """Ретрай с директивой прошёл валидатор -> живая реплика, не отказ-пул."""
    task, req = _make_task_req()
    router = _CountingRouter(["Я из гильдии теней.", "Не стану этого обсуждать."])
    ex = _executor_with_validator(
        router,
        [(True, "secret_leak:гильд", ""), (False, "", "Не стану этого обсуждать.")],
    )
    text = ex._generate_with_router(task, req, None)
    assert text == "Не стану этого обсуждать."


def test_d3_non_russian_keeps_silence_contract():
    """Не-утечные нарушения (non_russian) — прежнее молчание «...» (FIX-K15)."""
    task, req = _make_task_req()
    router = _CountingRouter(["Hmm, whatever...", "Still latin..."])
    ex = _executor_with_validator(
        router,
        [(True, "non_russian", ""), (True, "non_russian", "")],
    )
    text = ex._generate_with_router(task, req, None)
    assert text == "…"


def test_d3_pick_refusal_deterministic():
    assert _d3_pick_refusal("a:1") == _d3_pick_refusal("a:1")
    assert _d3_pick_refusal("b:2") == _d3_pick_refusal("b:2")
    assert _D3_REFUSALS
