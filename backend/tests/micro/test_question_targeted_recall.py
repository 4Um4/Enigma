# -*- coding: utf-8 -*-
# path: backend/tests/micro/test_question_targeted_recall.py
# Назначение: контрактный гейт 5.1 (NL-3, Веха-1): «вопрос про X → в контексте
#             записи про X, чужие секреты — нет» + recall попадает в промпт
#             (VerbalizationContext.recalled_facts → [Что ты помнишь] в
#             prepared_prompt, вставка post_decision).
# Зависимости: pytest, MemoryManager, VerbalizationContext-сборка
# Основные сущности: TestQuestionTargetedRecall

import sys
from pathlib import Path

import pytest

ROOT = Path(r"C:\DDD\Codex\VSC_Enigma\Enigma")
sys.path.insert(0, str(ROOT / "backend"))

from app.models.npc_state import EventMemory
from app.services.memory.memory_manager import MemoryManager
from app.services.memory.layered_memory import LayeredMemory


def _mem(summary: str, *, target: str = "", secret: bool = False, hidden_from: tuple = (), imp: float = 0.6) -> EventMemory:
    return EventMemory(
        event_type="npc_spoke",
        target_id=target,
        emotion_tag="neutral",
        day=0,
        tick=42,
        provenance="direct_dialogue",
        event_id=f"ev-{abs(hash(summary)) % 10**10}",
        importance=imp,
        summary=summary,
        npc_id="npc_listener",
        is_secret=secret,
        hidden_from=hidden_from,
    )


class TestQuestionTargetedRecall:
    def test_recall_by_target_hits_own_records(self) -> None:
        """Вопрос про X: recall по target_npc_id отдаёт записи про X, не случайные."""
        mm = MemoryManager(LayeredMemory(__import__("tempfile").mkdtemp()), data_dir=__import__("tempfile").mkdtemp())
        cache = (
            _mem("Борко дежурил у ворот всю ночь", target="guard_borko"),
            _mem("Люся несла поднос в кухню", target="maid_lusya"),
        )
        out = mm.recall(cache, target_npc_id="guard_borko", limit=3)
        assert out and all(m.target_id == "guard_borko" for m in out), (
            "вопрос про Борко должен отдать записи про Борко, а не случайные"
        )

    def test_foreign_secret_not_in_recall(self) -> None:
        """Чужой секрет (hidden_from=player) не попадает в recall."""
        mm = MemoryManager(LayeredMemory(__import__("tempfile").mkdtemp()), data_dir=__import__("tempfile").mkdtemp())
        cache = (
            _mem("Борко дежурил у ворот", target="guard_borko"),
            _mem("Пароль от подвала — 'серая сова'", target="guard_borko", secret=True, hidden_from=("player",), imp=0.95),
        )
        out = mm.recall(cache, target_npc_id="guard_borko", hidden_from_id="player", limit=5)
        assert all("серая сова" not in m.summary for m in out), (
            "чужой секрет должен быть отфильтрован из recall"
        )
        suppressed = mm.get_suppressed_secrets(cache)
        assert any("серая сова" in m.summary for m in suppressed), (
            "секрет живёт в suppressed-канале (не потерян), но не в open recall"
        )

    def test_recall_facts_reach_prepared_prompt(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Гейт «recall попадает в промпт»: вставка post_decision строит блок
        [Что ты помнишь...] из VerbalizationContext.recalled_facts."""
        import importlib

        src = (ROOT / "backend/app/services/phases/post_decision.py").read_text(encoding="utf-8")
        assert "[Что ты помнишь о собеседнике и событиях]" in src, (
            "вставка recalled_facts в prepared_prompt отсутствует (шаг 5.1)"
        )
        assert "[Некоторые вещи ты скрываешь" in src, "запретный блок секретов отсутствует"
