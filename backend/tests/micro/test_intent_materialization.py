# path: /backend/tests/micro/test_intent_materialization.py
# Назначение: Страж LLM-MATERIALIZATION-001 (вердикт Мастера 2026-12-31):
# полный реестр интентов, нормализация ключей (Python 3.14: str((str,Enum))
# даёт 'Intent.TALK'), классы материализации Silent/Cheap/Contextual/Deep,
# карантин неизвестных без proposition, причинная защита proposition (P3).
# Улика LLM-THROUGHPUT-001: 82% допусков очереди — механические интенты
# approach/CHANGE_ROLE через LLM случайно (дефолт-ловушка requires_llm=True).
# Зависимости: pytest, app.domain.intent_profiles, app.domain.npc_intent_enum
# Основные сущности: test_registry_covers_all_enum_intents, test_normalization,
# test_class_materialization, test_route_quarantine, test_route_proposition_safety

from __future__ import annotations

import os
import sys
from typing import TYPE_CHECKING

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

import pytest

if TYPE_CHECKING:
    from app.domain.execution import QueuedTask

from app.domain.intent_profiles import (
    INTENT_PROFILES,
    MATERIALIZATION_CLASSES,
    get_materialization_class,
    is_known_intent,
    materialization_route,
    normalize_intent_key,
    produces_claim,
    requires_dialogue_context,
    requires_llm_materialization,
)
from app.domain.npc_intent_enum import Intent

# ── P2: нормализация ключей ──────────────────────────────────────────────────


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("Intent.CHANGE_ROLE", "change_role"),  # формат-мисматч из замера λ
        ("Intent.TALK", "talk"),
        (" talk ", "talk"),
        ("TALK", "talk"),
        ("player_reply", "player_reply"),
    ],
)
def test_normalization(raw: str, expected: str) -> None:
    assert normalize_intent_key(raw) == expected


def test_normalization_enum_object() -> None:
    """Enum-объект (не str): .value напрямую, а не str() с префиксом."""
    assert normalize_intent_key(Intent.CHANGE_ROLE) == "change_role"
    assert normalize_intent_key(Intent.TALK) == "talk"


# ── P1: полный реестр ────────────────────────────────────────────────────────


def test_registry_covers_all_enum_intents() -> None:
    """Каждый интент домена зарегистрирован: карантин не должен срабатывать
    ни на одном штатном Intent (вердикт Мастера, п.1 поручения)."""
    missing = [i.value for i in Intent if i.value not in INTENT_PROFILES]
    assert not missing, f"интенты без профиля (нужна регистрация): {missing}"


def test_registry_classes_valid() -> None:
    """Класс материализации у каждого профиля — из утверждённой шкалы."""
    bad = {k: v.get("cls") for k, v in INTENT_PROFILES.items() if v.get("cls") not in MATERIALIZATION_CLASSES}
    assert not bad, f"профили с неизвестным классом: {bad}"


# ── Классы материализации: Silent / Cheap / Contextual ───────────────────────

_SILENT = [
    "approach",
    "change_role",
    "flee",
    "attack",
    "observe",
    "idle",
    "steal",
    "seek_ally",
    "block_path",
    "ambush",
    "help",
]


@pytest.mark.parametrize("intent", _SILENT)
def test_silent_requires_no_llm(intent: str) -> None:
    """Действие тела немо: движение видно позой/маркерами, слова не нужны.
    (Улика 82% λ: approach+change_role наполняли LLM-очередь механикой.)"""
    assert get_materialization_class(intent) == "silent"
    assert requires_llm_materialization(intent) is False
    assert is_known_intent(intent)


def test_cheap_claims_preserved() -> None:
    """Cheap-интенты (warn/threaten/report/rumor) детерминированы, но их
    причинный груз (EpistemicClaim) сохранён — снижение глубины не стирает
    причинность (инвариант Мастера)."""
    for it in ("warn", "intimidate", "threaten", "report", "spread_rumor"):
        assert get_materialization_class(it) == "cheap"
        assert requires_llm_materialization(it) is False
        assert produces_claim(it) is True


def test_contextual_and_player_reply_need_llm() -> None:
    """Прямой ответ игроку и разговор — LLM-канал (IPT INV-DIALOGUE-E2E-LLM
    опирается на talk; player_reply-контракт теста
    test_player_dialogue_response.py:198 не должен сломаться)."""
    for it in ("talk", "player_reply", "explain", "call_for_help", "offer_job", "request_service", "trade"):
        assert requires_llm_materialization(it) is True
    assert requires_dialogue_context("talk") is True


# ── Карантин неизвестных (вердикт Мастера, п.5) ──────────────────────────────


def test_route_quarantine_unknown_without_proposition() -> None:
    """Неизвестный ключ без proposition → карантин: ни LLM, ни немое молчание."""
    assert not is_known_intent("totally_new_intent")
    assert materialization_route("totally_new_intent") == "quarantine"
    # И через префиксную форму тоже (формат-мисматч не открывает дыру).
    assert materialization_route("Intent.totally_new_intent") == "quarantine"


def test_route_proposition_safety() -> None:
    """P3 (правило Мастера): прямой ответ и proposition-bearing события не
    исчезают при оптимизации — неизвестный ключ с proposition уходит в LLM."""
    assert materialization_route("totally_new_intent", has_proposition=True) == "llm"


def test_route_known_intents() -> None:
    """Известные интенты маршрутизируются по профилю."""
    assert materialization_route("talk") == "llm"
    assert materialization_route("Intent.TALK") == "llm"
    assert materialization_route("approach") == "deterministic"
    assert materialization_route("Intent.CHANGE_ROLE") == "deterministic"
    assert materialization_route("warn") == "deterministic"


# ── Silent-gate в DialogueExecutor (улика postfix-4) ─────────────────────────


def _silent_task_fixture(intent: str) -> "QueuedTask":
    from app.domain.communication import DialogueRequest, ExposureLevel
    from app.domain.execution import QueuedTask, TaskKind, TaskPriority

    req = DialogueRequest(
        topic="наблюдение",
        target_id="t2",
        exposure=ExposureLevel.from_semantic("normal"),
        intent_type=intent,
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


@pytest.mark.parametrize("intent", ["approach", "change_role", "flee", "observe"])
def test_silent_gate_publishes_no_speech(intent: str) -> None:
    """Немой интент не публикует NPC_SPOKE и не зовёт LLM (улика 2026-12-31:
    заглушки «[approach] ...» заполнили EventMemory → промпт-мусор → 8B копирует
    журнальную нотацию → repeat-шторм). no_valid_response — тот же контракт,
    что speak-gate: materializer не публикует, память чиста."""
    from unittest.mock import MagicMock

    from app.services.execution.dialogue_executor import DialogueExecutor

    router = MagicMock()
    router.request_for_agent.return_value = "Живая реплика."
    executor = DialogueExecutor(router=router, context_provider=lambda c, n: {"name": "Т", "description": "Т"})
    artifacts = list(executor.execute(_silent_task_fixture(intent)))
    assert artifacts, "silent-задача обязана закрыться артефактом"
    a = artifacts[0]
    assert a.success is True
    assert a.data.get("no_valid_response") is True, "молчание помечено: публикация/память не проходят"
    assert a.data.get("text") == "…"
    router.request_for_agent.assert_not_called(), "LLM для немого действия не зовётся"


def test_cheap_intent_keeps_deterministic_text() -> None:
    """Cheap-интент (warn — причинный, claim) сохраняет прежний
    детерминированный текст S199.2: его публикация легитимна."""
    from unittest.mock import MagicMock

    from app.services.execution.dialogue_executor import DialogueExecutor

    router = MagicMock()
    executor = DialogueExecutor(router=router, context_provider=lambda c, n: {"name": "Т", "description": "Т"})
    artifacts = list(executor.execute(_silent_task_fixture("warn")))
    a = artifacts[0]
    assert a.success is True
    assert a.data.get("no_valid_response") is not True, "warn — реплика, не молчание"
    assert "npc1" in str(a.data.get("text", "")), "детерминированный текст S199.2 сохранён"
    router.request_for_agent.assert_not_called()
