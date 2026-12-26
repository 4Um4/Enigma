# path: backend/tests/micro/test_c2_1_stream_binding_recon.py
# Назначение: C2.1/C2.2 — Speaker Binding на путях публикации (задание
#   Мастера). C2.1 (READ-ONLY) фиксировал обход: dm-текст stream_turn шёл
#   в токены и кампейн-память без binding. C2.2 (IMPLEMENTATION AUTHORIZED)
#   устраняет обход через общий метод _apply_speaker_binding — тесты
#   обновлены на пост-C2.2 факты: единая точка, bound-текст в persist,
#   финальный ответ в done, NPC-путь через общий защищённый слой.
# Зависимости: pytest, app.services.game_loop (GameLoop __new__-инъекция —
#   прецедент test_meta_speech_gate.py/TestSubscriberMemoryGate),
#   inspect.getsource (прецедент test_fe_events_channel_no_deltas).
# Основные сущности: тесты единой точки Binding (REST/SSE/Direct).

from __future__ import annotations

import asyncio
import inspect
import time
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
    gl.avatar_service = MagicMock()
    # Сцена — фейк (реальный get_scene_state полез бы в scene_manager):
    # вселенная имён C2 (позиции сцены, §21.1).
    gl.get_scene_state = lambda campaign_id, location: {  # type: ignore[method-assign]
        "npc_positions": {
            "blacksmith_orm": {"name": "Кузнец Орм"},
            "tavern_keeper_tornin": {"name": "Торнин Серебряная Луна"},
        }
    }
    gl._fake_scheduler = _FakeScheduler()  # type: ignore[attr-defined]
    gl._get_task_scheduler = lambda: gl._fake_scheduler  # type: ignore[method-assign,attr-defined]
    return gl


def _collect_stream(gl: GameLoop, dialogue_partner: str = "") -> list[dict]:
    async def _run() -> list[dict]:
        events: list[dict] = []
        async for ev in gl.stream_turn(
            campaign_id="c2_1",
            player="Tester",
            action_text="подойти к Орму",
            location="tavern",
            dialogue_partner=dialogue_partner,
        ):
            events.append(ev)
        return events

    return asyncio.run(_run())


# ── Этап A/C2.2: единая точка Binding ───────────────────────────────────────


def test_stream_turn_uses_shared_binding_method() -> None:
    """Пост-C2.2 факт: stream_turn применяет ОБЩИЙ метод привязки
    (_apply_speaker_binding — тот же, что в run_turn); второй реализации
    нет — enforce_speaker_binding не вызывается напрямую из stream_turn.
    Сигнатура принимает опциональный dialogue_partner (Этап B.2: передаётся
    только если определён вызывающей стороной; дефолт = отсутствие адресата)."""
    sig = inspect.signature(GameLoop.stream_turn)
    assert "dialogue_partner" in sig.parameters
    assert sig.parameters["dialogue_partner"].default == ""
    src = inspect.getsource(GameLoop.stream_turn)
    assert "_apply_speaker_binding" in src, "SSE идёт через общий метод (факт)"
    assert "enforce_speaker_binding" not in src, "вторая реализация запрещена (C2.2 Этап A)"
    assert "sanitize_utterance" not in src, "гигиена — в общей точке, не в transport-коде"
    # Единая точка: метод содержит и binding, и гигиену (K19-6 + Л1).
    method_src = inspect.getsource(GameLoop._apply_speaker_binding)
    assert "enforce_speaker_binding" in method_src
    assert "sanitize_utterance" in method_src


def test_direct_bridge_forwards_partner_and_uses_accepted_done_text() -> None:
    """Реальная Direct-цепь через bridge.turn: адресат прокидывается в
    stream_turn и финальный dm_text берётся из done.dm_response, не из сырых
    provisional-токенов. Это интеграционный вызов bridge, не source-pattern."""
    from pathlib import Path
    import sys

    frontend_dir = (
        Path(__file__).resolve().parents[3] / "frontend" / "game_loop_bridge.py"
    ).parent
    sys.path.insert(0, str(frontend_dir))
    try:
        from game_loop_bridge import GameLoopBridge
    finally:
        sys.path.pop(0)

    seen: dict[str, Any] = {}

    class _StreamLoop:
        def find_starting_location(self, campaign_id: str) -> str:
            return "tavern"

        async def stream_turn(self, **kwargs: Any):
            seen.update(kwargs)
            yield {"type": "token", "text": "СЫРОЙ ЧУЖОЙ ТЕКСТ"}
            yield {
                "type": "done",
                "tokens": 1,
                "dm_response": "Кузнец Орм: У меня дела.",
                "binding": {"status": "replaced", "reason": "hijack_prefix_replaced"},
                "partner_silent": False,
                "world_snapshot": {"tick": 1},
            }

    bridge = GameLoopBridge.__new__(GameLoopBridge)
    bridge._ready = True
    bridge._loop = _StreamLoop()
    bridge._async_loop = None
    bridge._get_campaign_state = lambda campaign_id: None
    bridge._last_player_pos = None
    result = bridge.turn(
        "c2_1",
        "Tester",
        "подойти к Орму",
        dialogue_partner="blacksmith_orm",
    )

    assert seen["dialogue_partner"] == "blacksmith_orm"
    assert result.dm_text == "Кузнец Орм: У меня дела."
    assert result.dm_text != "СЫРОЙ ЧУЖОЙ ТЕКСТ"


def test_direct_ui_worker_gateway_bridge_preserves_partner() -> None:
    """Полная локальная цепь UI-очереди: ActionQueue.submit → worker →
    DirectGameGateway.send_action → GameLoopBridge.turn. Проверяется не
    source-pattern, а фактический аргумент, дошедший до bridge.turn."""
    from pathlib import Path
    import sys

    frontend_dir = Path(__file__).resolve().parents[3] / "frontend"
    sys.path.insert(0, str(frontend_dir))
    try:
        from api_client import ActionQueue, DirectGameGateway
    finally:
        sys.path.pop(0)

    seen: dict[str, Any] = {}

    class _Bridge:
        ready = True

        def turn(self, **kwargs: Any) -> Any:
            seen.update(kwargs)
            return SimpleNamespace(
                error=None,
                action_type="SOCIAL",
                dm_text="Кузнец Орм: У меня дела.",
                npc_reactions=[],
                game_time_seconds=0,
                world_snapshot={},
                npc_positions={},
                confirmed_location_id=None,
                will_conflict_data=None,
                scene_state=None,
                metadata=None,
            )

    direct = DirectGameGateway.__new__(DirectGameGateway)
    direct._bridge = _Bridge()
    direct._last_player_pos = None
    queue = ActionQueue(direct)
    queue.start()
    try:
        action_id = queue.submit(
            "c2_1",
            "Tester",
            "подойти к Орму",
            dialogue_partner="blacksmith_orm",
        )
        completed = None
        deadline = time.monotonic() + 2.0
        while time.monotonic() < deadline:
            item = queue.poll()
            if item is not None:
                completed = item
                break
            time.sleep(0.01)
        assert completed is not None
        assert completed.action_id == action_id
        assert completed.error is None
        assert seen["dialogue_partner"] == "blacksmith_orm"
    finally:
        queue.stop()


# ── Этап B: SSE с заданным адресатом / перехват / молчание ──────────────────


def test_sse_hijack_bound_in_persist_and_done() -> None:
    """C2.2 Этап B.1/B.4: при заданном адресате чужой монолог-перехват НЕ
    попадает в кампейн-память сырым — persist/done несут bound-текст
    (реплика адресата из реакций). Токены — предварительный поток, финал
    отдельно в done.dm_response."""
    gl = _make_gl(_fake_state())
    events = _collect_stream(gl, dialogue_partner="blacksmith_orm")

    persisted = gl.memory_manager.persisted  # type: ignore[attr-defined]
    assert persisted == ["Кузнец Орм: У меня дела."], "persist несёт bound-текст"
    done = next(ev for ev in events if ev.get("type") == "done")
    assert done["dm_response"] == "Кузнец Орм: У меня дела."
    assert done["partner_silent"] is False
    assert done["binding"] == {"status": "replaced", "reason": "hijack_prefix_replaced"}
    tokens = "".join(str(ev.get("text", "")) for ev in events if ev.get("type") == "token")
    assert tokens == "".join(_HIJACK_TOKENS), "токены — предварительный поток (транспорт)"
    assert tokens != done["dm_response"], "предварительный поток ≠ принятый ответ"


def test_sse_narration_without_partner_persists_hygienized() -> None:
    """Повествование без адресата (урок r4) — не трогается: persist получает
    тот же текст (после общей гигиены K19-6/Л1 — для чистого текста
    идентичен сырому). Сторож не сочиняет и не гасит легитимное."""
    gl = _make_gl(_fake_state())
    _collect_stream(gl)  # dialogue_partner не задан (дефолт "")

    persisted = gl.memory_manager.persisted  # type: ignore[attr-defined]
    assert persisted == ["".join(_HIJACK_TOKENS)], "повествование без адресата сохранено"


def test_sse_partner_silence_structured() -> None:
    """Молчание адресата на SSE: перехват без реальной реплики адресата →
    канон «…» + partner_silent=True в done; сырой монолог не persist-ится
    (никакой выдуманной реплики ради заполнения)."""
    state = _fake_state()
    state.npc_result = {"npc_reactions": ["Купец Горан: Дорогой гость!"], "npc_actions": [], "model": "test"}
    gl = _make_gl(state)
    events = _collect_stream(gl, dialogue_partner="blacksmith_orm")

    persisted = gl.memory_manager.persisted  # type: ignore[attr-defined]
    assert persisted == ["…"], "в память — структурное молчание, не чужой монолог"
    done = next(ev for ev in events if ev.get("type") == "done")
    assert done["partner_silent"] is True
    assert done["dm_response"] == "…"
    assert done["binding"]["status"] == "silence"


def test_sse_done_event_carries_unbound_snapshot() -> None:
    """done-событие несёт world_snapshot из pipeline; финальный ответ и
    исход Binding — отдельными полями (клиенты будущего SSE читают финал
    из done, а не склейкой токенов)."""
    gl = _make_gl(_fake_state())
    events = _collect_stream(gl, dialogue_partner="blacksmith_orm")
    done = next(ev for ev in events if ev.get("type") == "done")
    assert done.get("world_snapshot") == {"tick": 5}
    assert "dm_response" in done and "binding" in done and "partner_silent" in done


# ── Этап B.5: NPC-путь через существующий защищённый слой ───────────────────


def test_sse_npc_speech_uses_shared_publishing_layer() -> None:
    """NPC-реплики на SSE исполняются тем же DialogueExecutor-слоем
    (execute_player_replies_async → executor → materializer → NPC_SPOKE),
    где действуют гейты C1 (валидация/no_valid_response) и гигиена C2
    (гвард молчания в working_memory_tick + подписчик). Общий слой —
    обход C1/C2 в NPC-речи отсутствует; C2.2 его не трогает."""
    gl = _make_gl(_fake_state())
    events = _collect_stream(gl)

    sched_calls = gl._fake_scheduler.calls  # type: ignore[attr-defined]
    assert "execute_player_replies_async" in sched_calls
    assert "execute_pending" in sched_calls
    npc_events = [ev for ev in events if ev.get("type") == "npc"]
    assert npc_events and "У меня дела." in str(npc_events[0].get("data", []))
