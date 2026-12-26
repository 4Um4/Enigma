# backend/tests/test_emb1_speak_gate.py
"""EMB-1 E1.1 (SPEAK-GATE): тело не умеет говорить — реплика не генерируется.

ТЗ EMB-1 §7 Этап 1: NPC с posture="prone" / speech-blocking condition
severity > 0.3 / confused выше порога не произносит реплик; в канале
реплики — честное молчание «…» (FIX-K15) без вызова LLM.
"""

from dataclasses import dataclass, field
from unittest.mock import MagicMock

import pytest

from app.domain.communication import DialogueRequest, ExposureLevel
from app.domain.execution import QueuedTask, TaskKind, TaskPriority
from app.models.physical import Condition
from app.services.execution.dialogue_executor import DialogueExecutor
from app.services.verbalization.response_validator import ResponseValidator
from app.services.verbalization.state_interpreter import StateInterpreter


@pytest.fixture
def mock_router():
    router = MagicMock()
    router.request_for_agent.return_value = "Здравствуй, друг мой."
    return router


@pytest.fixture
def mock_context_provider():
    return lambda camp_id, npc_id: {"name": "Тест", "description": "Тестовый NPC"}


@dataclass
class _StubContract:
    """Минимальный контракт для ResponseValidator (max_sentences + forbidden_actions)."""

    max_sentences: int = 3
    forbidden_actions: list = field(default_factory=list)
    violation_markers: dict[str, tuple[str, ...]] = field(default_factory=dict)


def _make_task(can_speak: bool = True) -> QueuedTask:
    req = DialogueRequest(
        topic="test",
        target_id="target",
        exposure=ExposureLevel.from_semantic("normal"),
        can_speak=can_speak,
    )
    return QueuedTask(
        task_id="t1",
        tick=1,
        counter=1,
        kind=TaskKind.DIALOGUE,
        owner_id="npc1",
        campaign_id="c1",
        priority=TaskPriority.NORMAL,
        payload=req,
    )


# ── Уровень 1: гейт тела (derive_can_speak) ──────────────────────────


def test_speak_gate_healthy_body_can_speak() -> None:
    si = StateInterpreter()
    assert si.derive_can_speak("standing", {}) is True


def test_speak_gate_prone_blocks_speech() -> None:
    si = StateInterpreter()
    assert si.derive_can_speak("prone", {}) is False


def test_speak_gate_speech_blocking_conditions_block() -> None:
    si = StateInterpreter()
    for cond_type in ("stunned", "silenced"):
        conditions = {cond_type: Condition(type=cond_type, severity=0.5)}
        assert si.derive_can_speak("standing", conditions) is False, cond_type


def test_speak_gate_condition_below_threshold_allows_speech() -> None:
    si = StateInterpreter()
    conditions = {"stunned": Condition(type="stunned", severity=0.2)}
    assert si.derive_can_speak("standing", conditions) is True


def test_speak_gate_confused_blocks_above_threshold() -> None:
    si = StateInterpreter()
    conditions = {"confused": Condition(type="confused", severity=0.5)}
    assert si.derive_can_speak("standing", conditions) is False


# ── Уровень 2: валидатор (чек-бокс O1) ───────────────────────────────


def test_speak_gate_validator_rejects_speech_when_blocked() -> None:
    validator = ResponseValidator(_StubContract())
    result = validator.validate("Здравствуй, друг мой.", can_speak=False)
    assert result.is_fallback is True
    assert result.violation == "cannot_speak"


def test_speak_gate_validator_allows_speech_when_able() -> None:
    validator = ResponseValidator(_StubContract())
    result = validator.validate("Здравствуй, друг мой.")
    assert result.is_fallback is False


# ── Уровень 3: executor — молчание «…» без LLM ───────────────────────


def test_speak_gate_executor_emits_silence_without_llm(mock_router, mock_context_provider):
    executor = DialogueExecutor(router=mock_router, context_provider=mock_context_provider)

    artifacts = list(executor.execute(_make_task(can_speak=False)))

    assert len(artifacts) == 1
    artifact = artifacts[0]
    assert artifact.success is True
    assert artifact.result_type == "dialogue_line"
    assert artifact.data["text"] == "…"
    assert artifact.data["proposition"] is None
    assert artifact.data["text_source"] == "deterministic"
    assert artifact.data["no_valid_response"] is True
    mock_router.request_for_agent.assert_not_called()


def test_speak_gate_executor_default_keeps_speech(mock_router, mock_context_provider):
    executor = DialogueExecutor(router=mock_router, context_provider=mock_context_provider)

    artifacts = list(executor.execute(_make_task(can_speak=True)))

    assert len(artifacts) > 0
    assert "Здравствуй" in artifacts[0].data.get("text", "")
    mock_router.request_for_agent.assert_called()
