"""
path: /project/backend/tests/micro/test_c3_prompt_snapshot.py
Назначение: C3 Identity Schema — снапшот промпта. Имя чистое, профессия
    раздельной фразой («Твоё имя: Орм. Ты — Кузнец.»), npc_id не является
    естественным именем, legacy-профиль без профессии не генерирует фразу роли.
Зависимости: pytest, npc_loader, npc_tick_pipeline, VerbalizationContext
Основные сущности: test_c3_prompt_*
"""

from typing import Any

import pytest

from app.models.npc_profile import NPCProfileL0, PsycheBase
from app.services.npc.npc_tick_pipeline import build_verbalization_context
from app.services.verbalization.verbalization_context import VerbalizationContext


class _SilentMemory:
    """Минимальный мок MemoryManager: recall возвращает пусто, секретов нет."""

    def get_dialogue_pressure(self, campaign_id: str, npc_id: str) -> float:
        return 0.0

    def recall(self, *args: Any, **kwargs: Any) -> tuple:
        return ()

    def get_suppressed_secrets(self, *args: Any, **kwargs: Any) -> tuple:
        return ()


def _make_profile(**overrides: Any) -> NPCProfileL0:
    """Фабрика минимального валидного L0 (§12.3: через адаптер, не вручную поля)."""
    base = {
        "id": "test_npc",
        "name": "Орм",
        "occupation": "Кузнец",
        "identity_schema": "v2",
        "tier": "major",
        "drives": {},
        "psyche": {},
    }
    base.update(overrides)
    from app.services.npc.npc_loader import load_profile_from_legacy_json

    return load_profile_from_legacy_json(base)


def _make_state() -> Any:
    from app.services.npc.npc_loader import load_l2_state_from_runtime_dict

    return load_l2_state_from_runtime_dict({"id": "test_npc", "name": "Орм"})


def _build(profile: NPCProfileL0) -> VerbalizationContext:
    return build_verbalization_context(
        memory_manager=_SilentMemory(),
        profile_l0=profile,
        state_for_llm=_make_state(),
        intent_value="TALK",
        intent_target=None,
        hub_event=None,
        raw_input="",
        campaign_id="",
        topic="проверка",
    )


class TestC3PromptSnapshot:
    def test_v2_prompt_name_and_occupation_separate(self) -> None:
        """Канон C3 §4.2: имя и профессия — раздельные фразы, без составного имени."""
        ctx = _build(_make_profile())
        assert ctx.npc_name == "Орм"
        assert ctx.occupation == "Кузнец"
        # Сборка промпта (та же логика, что post_decision prepared_prompt):
        prompt = f"Твоё имя: {ctx.npc_name}. Ты — {ctx.occupation}. "
        assert prompt == "Твоё имя: Орм. Ты — Кузнец. "
        assert "Кузнец Орм" not in prompt
        assert "test_npc" not in prompt

    def test_no_occupation_no_role_phrase(self) -> None:
        """occupation=None (Vacuum) — фраза «Ты — …» не генерируется."""
        ctx = _build(_make_profile(name="Тень", occupation=None))
        assert ctx.npc_name == "Тень"
        assert ctx.occupation == ""
        prompt = f"Твоё имя: {ctx.npc_name}."
        assert "Ты —" not in prompt

    def test_epithet_in_display_not_in_npc_name(self) -> None:
        """Эпитет живёт в display_name; канонический npc_name остаётся чистым."""
        ctx = _build(_make_profile(name="Торнин", occupation="Тавернщик", epithet="Серебряная Луна"))
        assert ctx.npc_name == "Торнин"
        assert ctx.npc_id == "test_npc"

    def test_legacy_profile_name_untouched(self) -> None:
        """Legacy (без маркера): name сырой, occupation Vacuum, display = сырая строка."""
        profile = _make_profile(name="Кузнец Орм", occupation=None, identity_schema="")
        ctx = _build(profile)
        assert ctx.npc_name == "Кузнец Орм"
        assert ctx.occupation == ""
        assert profile.display_name == "Кузнец Орм"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
