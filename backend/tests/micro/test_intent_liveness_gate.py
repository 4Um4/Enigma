"""
path: /project/backend/tests/micro/test_intent_liveness_gate.py
[GC-I01-E2] GC-INTERRUPT-01 micro: flee-гейт четырёх точек диспетчеризации.
Юнит-уровень: хелпер (fail-open S198-паритет), outbox 4-кортеж + drain-форвард
(обратная совместимость), fast-path-гейт execute_pending (терминал + недиспетчеризация),
death-priority (смерть сильнее), scope (attack вне v1 — по приказу Мастера).
Интеграционный контур третьего голоса — SUPERBOX gc_interrupt_test (следующий шаг).
"""

from __future__ import annotations

from unittest.mock import MagicMock

from app.services.game_loop.task_scheduler import TaskScheduler


def _row(npc_id="npc_a", intent="talk", life="ALIVE"):
    return {"npc_id": npc_id, "intent": intent, "body_state": {"life_status": life}}


def _task(owner="npc_a"):
    return {
        "kind": "dialogue",
        "owner_id": owner,
        "payload": {"intent_type": "talk", "target_id": "player", "emotional_state": "neutral"},
    }


def _scheduler(provider):
    s = TaskScheduler()
    s._npc_states_provider = provider
    s._executor_pool = MagicMock()
    return s


def _outbox(s):
    with s._commitment_outbox_lock:
        return list(s._commitment_outbox)


# ── хелпер: предикат + fail-open ────────────────────────────────────────────


def test_flee_helper_true_for_flee() -> None:
    s = _scheduler(lambda cid: [_row(intent="flee")])
    assert s._owner_intent_flees("t", "npc_a") is True


def test_flee_helper_false_for_talk() -> None:
    s = _scheduler(lambda cid: [_row(intent="talk")])
    assert s._owner_intent_flees("t", "npc_a") is False


def test_flee_helper_false_for_attack_scope_v1() -> None:
    # Приказ Мастера: attack — отдельный проверяемый вариант, НЕ v1-предикат.
    s = _scheduler(lambda cid: [_row(intent="attack")])
    assert s._owner_intent_flees("t", "npc_a") is False


def test_flee_helper_none_intent_false() -> None:
    s = _scheduler(lambda cid: [_row(intent=None)])
    assert s._owner_intent_flees("t", "npc_a") is False


def test_flee_helper_fail_open_no_provider() -> None:
    s = TaskScheduler()
    s._executor_pool = MagicMock()
    assert s._owner_intent_flees("t", "npc_a") is False


def test_flee_helper_fail_open_provider_error() -> None:
    def _boom(cid):
        raise RuntimeError("provider down")

    s = _scheduler(_boom)
    assert s._owner_intent_flees("t", "npc_a") is False


def test_flee_helper_not_found_false() -> None:
    s = _scheduler(lambda cid: [_row(npc_id="other")])
    assert s._owner_intent_flees("t", "npc_a") is False


# ── outbox/drain: interrupt_reason-форвард + backcompat ─────────────────────


def test_drain_forwards_interrupt_reason(monkeypatch):
    from app.services.action import commitment_registry as cr

    calls = []

    def _fake_mirror(ss, nid, tick, outcome, fail_reason=None, interrupt_reason=None):
        calls.append((nid, outcome, fail_reason, interrupt_reason))
        return True

    monkeypatch.setattr(cr.CommitmentRegistry, "mirror_task_terminal", staticmethod(_fake_mirror))
    s = TaskScheduler()
    s._executor_pool = MagicMock()
    s._record_task_outcome("npc_a", "INTERRUPTED", interrupt_reason="TASK_STALE_INTENT")
    s.drain_commitment_outbox({"tick": 5})
    assert calls == [("npc_a", "INTERRUPTED", None, "TASK_STALE_INTENT")]


def test_drain_backward_compat_legacy_three_tuple(monkeypatch):
    from app.services.action import commitment_registry as cr

    calls = []

    def _fake_mirror(ss, nid, tick, outcome, fail_reason=None, interrupt_reason=None):
        calls.append((nid, outcome, fail_reason, interrupt_reason))
        return True

    monkeypatch.setattr(cr.CommitmentRegistry, "mirror_task_terminal", staticmethod(_fake_mirror))
    s = TaskScheduler()
    s._executor_pool = MagicMock()
    with s._commitment_outbox_lock:
        s._commitment_outbox.append(("npc_a", "CANCELLED", None))  # legacy-формат
    s.drain_commitment_outbox({"tick": 5})
    assert calls == [("npc_a", "CANCELLED", None, None)]


# ── fast-path execute_pending: терминал + недиспетчеризация + приоритет смерти ────
# P1.7: параллельный dispatcher process_tasks удалён; те же проверки гейтов
# переехали на fast-path execute_pending (мок _process_tasks_async = «не диспетчеризуется»).


def test_fast_path_flee_owner_interrupted_not_dispatched() -> None:
    s = _scheduler(lambda cid: [_row(intent="flee")])
    _td = _task()
    _td["payload"]["intent_type"] = "warn"  # fast-path (не требует LLM)
    scene = {"campaign_id": "t", "pending_tasks": [_td]}
    s._process_tasks_async = MagicMock()
    s.execute_pending(scene, "t")
    assert s._process_tasks_async.call_count == 0  # воркер ничего не получил
    assert ("npc_a", "INTERRUPTED", None, "TASK_STALE_INTENT") in _outbox(s)


def test_fast_path_talk_owner_dispatched() -> None:
    # talk (requires LLM) живого владельца доходит до DialogueQueue; при
    # game_time=0 dequeue держит на cooldown (№156) → задача ждёт в очереди.
    s = _scheduler(lambda cid: [_row(intent="talk")])
    scene = {"campaign_id": "t", "pending_tasks": [_task()]}
    s.execute_pending(scene, "t")
    assert s._dialogue_queue.pending_count() == 1  # задача доехала до очереди
    assert not any(e[1] == "INTERRUPTED" for e in _outbox(s))


def test_fast_path_dead_beats_flee() -> None:
    # Смерть сильнее: DEAD + flee → EXPIRED (ADR-O-365), не INTERRUPTED.
    s = _scheduler(lambda cid: [_row(intent="flee", life="DEAD")])
    _td = _task()
    _td["payload"]["intent_type"] = "warn"
    scene = {"campaign_id": "t", "pending_tasks": [_td]}
    s._process_tasks_async = MagicMock()
    s.execute_pending(scene, "t")
    assert ("npc_a", "EXPIRED", None, None) in _outbox(s)
    assert not any(e[1] == "INTERRUPTED" for e in _outbox(s))
