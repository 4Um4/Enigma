# path: backend/tests/micro/test_c2_1_stream_binding_recon.py
# Назначение: C2.1 — READ-ONLY разведка полноты Speaker Binding на путях
#   публикации (задание Мастера, изменения production-кода запрещены).
#   Тесты ФИКСИРУЮТ фактическое поведение (не требуют нового):
#   1) SSE/Direct-пути не несут dialogue_partner → контракт C2 структурно
#      неприменим без расширения API (сигнатурные доказательства);
#   2) dm-текст stream_turn попадает в кампейн-память (persist_dm_response)
#      НЕобработанным — без binding/sanitize/K19-6 (обход инварианта C2
#      «невалидный ответ не попадает в память» на недоминантном пути);
#   3) NPC-речь на SSE идёт через ОБЩИЙ издательский слой
#      (execute_player_replies_async → DialogueExecutor → materializer) —
#      гигиена C1/C2 (гейты, гвард молчания) на этом пути действует.
# Зависимости: pytest, app.services.game_loop (GameLoop __new__-инъекция —
#   прецедент test_meta_speech_gate.py/TestSubscriberMemoryGate),
#   inspect.getsource (прецедент test_fe_events_channel_no_deltas).
# Основные сущности: тесты-доказательства Этапа C вердикта C2.1.

from __future__ import annotations

import asyncio
import inspect
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock

from app.services.game_loop import GameLoop

_HIJACK_TOKENS = (
    "Торнин Серебряная Луна: ",
    "забирает микрофон",
    " и говорит свою речь.",
)


class _FakePipeline:
    """TurnPipeline-дублёр: возвращает заранее собранный state."""

    def __init__(self, state: Any) -> None:
        self._state = state

    async def execute(self, *args: Any, **kwargs: Any) -> Any:
        return self._state


class _MemRecorder:
    """MemoryManager-дублёр: пишет вызовы persist_dm_response."""

    def __init__(self) -> None:
        self.persisted: list[str] = []

    def persist_dm_response(
        self, campaign_id: str, *, world_id: str, location: str, actions: list, dm_text: str
    ) -> str:
        self.persisted.append(str(dm_text))
        return "journal-1"


class _FakeScheduler:
    """TaskScheduler-дублёр: фиксирует вызовы общего издательского слоя."""

    def __init__(self) -> None:
        self.calls: list[str] = []

    async def execute_player_replies_async(self, scene: Any, campaign_id: str) -> list[dict]:
        self.calls.append("execute_player_replies_async")
        return [{"speaker_id": "blacksmith_orm", "text": "У меня дела."}]

    def execute_pending(self, scene: Any, campaign_id: str) -> None:
        self.calls.append("execute_pending")

    def drain_commitment_outbox(self, scene: Any) -> None:
        self.calls.append("drain_commitment_outbox")


def _fake_state() -> SimpleNamespace:
    shared = SimpleNamespace(
        scene_state={
            "tick": 5,
            "game_time_seconds": 100,
            # Непустой pending_tasks — ветка общего издательского слоя
            # (execute_player_replies_async) в stream_turn выполняется.
            "pending_tasks": [{"kind": "player_reply", "payload": {"intent_type": "talk"}}],
        },
        will_conflict_data=None,
        python_engines={},
    )
    return SimpleNamespace(
        shared_context=shared,
        npc_result={"npc_reactions": ["Кузнец Орм: У меня дела."], "npc_actions": [], "model": "test"},
        rules_result={},
        start_ms=0.0,
        world_snapshot={"tick": 5},
    )


def _make_gl(state: SimpleNamespace) -> GameLoop:
    """GameLoop через __new__ с минимальной инъекцией (прецедент C1-тестов)."""
    gl = GameLoop.__new__(GameLoop)
    gl._session_started_campaigns = set()
    gl.dm_orchestrator = SimpleNamespace(classify_action=lambda text: "SOCIAL")
    gl._turn_pipeline = _FakePipeline(state)
    gl.memory_manager = _MemRecorder()
    gl.scene_manager = MagicMock()

    async def _fake_stream_narrate(**kwargs: Any):
        for tok in _HIJACK_TOKENS:
            yield tok

    gl.dm_agent = SimpleNamespace(stream_narrate=_fake_stream_narrate)
    gl._fake_scheduler = _FakeScheduler()  # type: ignore[attr-defined]
    gl._get_task_scheduler = lambda: gl._fake_scheduler  # type: ignore[method-assign,attr-defined]
    return gl


def _collect_stream(gl: GameLoop) -> list[dict]:
    async def _run() -> list[dict]:
        events: list[dict] = []
        async for ev in gl.stream_turn(
            campaign_id="c2_1",
            player="Tester",
            action_text="подойти к Орму",
            location="tavern",
        ):
            events.append(ev)
        return events

    return asyncio.run(_run())


# ── Этап A.3/A.4: структура SSE-пути ────────────────────────────────────────


def test_stream_turn_has_no_dialogue_partner_input() -> None:
    """Сигнатурное доказательство: stream_turn не принимает dialogue_partner —
    контракт C2 (адресат задан → binding) на SSE-пути структурно неактивен:
    адресата в запросе нет, сторож не вызывается вовсе (grep-факт: enforce_
    speaker_binding импортируется только в run_turn)."""
    sig = inspect.signature(GameLoop.stream_turn)
    assert "dialogue_partner" not in sig.parameters
    src = inspect.getsource(GameLoop.stream_turn)
    assert "enforce_speaker_binding" not in src, "binding в stream_turn отсутствует (факт)"
    assert "sanitize_utterance" not in src, "Л1-гигиена в stream_turn отсутствует (факт)"


def test_direct_bridge_turn_has_no_dialogue_partner_input() -> None:
    """Direct mode (frontend/game_loop_bridge.py) — единственный вход игры
    без HTTP — собирает ход из stream_turn и тоже не несёт адресата."""
    from pathlib import Path

    bridge_src = (
        Path(__file__).resolve().parents[3] / "frontend" / "game_loop_bridge.py"
    ).read_text(encoding="utf-8")
    assert "stream_turn(" in bridge_src, "Direct mode идёт через stream_turn (факт)"
    # Сигнатура turn(...) — без dialogue_partner (координата :102–112).
    turn_def = bridge_src.split("def turn(", 1)[1].split(") -> TurnResult:", 1)[0]
    assert "dialogue_partner" not in turn_def


# ── Этап A.3: токены и память на SSE-пути ───────────────────────────────────


def test_sse_dm_text_reaches_campaign_memory_unbound() -> None:
    """Доказательство обхода: dm-текст (в т.ч. чужой монолог-захват) на
    SSE/Direct-пути попадает в кампейн-память (persist_dm_response) и в
    токены клиенту БЕЗ binding/sanitize/K19-6 — инвариант C2 «невалидный
    ответ не публикуется и не попадает в память» на этом пути не действует.
    Фиксация факта (READ-ONLY): тест — координата устранения, не требование.
    """
    gl = _make_gl(_fake_state())
    events = _collect_stream(gl)

    tokens = "".join(str(ev.get("text", "")) for ev in events if ev.get("type") == "token")
    assert tokens == "".join(_HIJACK_TOKENS), "клиент получает сырой текст (факт)"

    persisted = gl.memory_manager.persisted  # type: ignore[attr-defined]
    assert persisted == ["".join(_HIJACK_TOKENS)], (
        "кампейн-память получает необвязанный текст (обход инварианта — факт)"
    )
    # Контраст с REST-путём (run_turn:2449): тот же текст при заданном
    # адресате был бы заменён репликой адресата или структурным молчанием.


def test_sse_done_event_carries_unbound_snapshot() -> None:
    """done-событие SSE несёт world_snapshot из pipeline — журнал диалогов
    в снапшоте не содержит bound-текста, т.к. binding на пути отсутствует
    (фиксация факта; на REST-пути снапшот собирается с bound-текстом)."""
    gl = _make_gl(_fake_state())
    events = _collect_stream(gl)
    done = next(ev for ev in events if ev.get("type") == "done")
    assert done.get("world_snapshot") == {"tick": 5}
    assert "binding" not in done and "partner_silent" not in done


# ── Этап A.4: NPC-речь идёт через общий издательский слой ───────────────────


def test_sse_npc_speech_uses_shared_publishing_layer() -> None:
    """NPC-реплики на SSE исполняются тем же DialogueExecutor-слоем
    (execute_player_replies_async → executor → materializer → NPC_SPOKE),
    где действуют гейты C1 (валидация/no_valid_response) и гигиена C2
    (гвард молчания в working_memory_tick + подписчик). Общий слой —
    поэтому обход C1/C2 в NPC-речи на SSE отсутствует."""
    gl = _make_gl(_fake_state())
    events = _collect_stream(gl)

    sched_calls = gl._get_task_scheduler().calls  # type: ignore[attr-defined]
    assert "execute_player_replies_async" in sched_calls
    assert "execute_pending" in sched_calls
    npc_events = [ev for ev in events if ev.get("type") == "npc"]
    assert npc_events and "У меня дела." in str(npc_events[0].get("data", []))
