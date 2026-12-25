# path: backend/tests/micro/test_l2_fast_intro_anchor.py
# Назначение: Л2 — fast-якорь самопредставления: все формы представления
#   (словарь Мастера 2026-12-20), приветствие+толпа, инертность эталона.
# Зависимости: intent_compressor (fast_path_parse, без LLM).
# Основные сущности: IntentCompressor._fast_path_parse.

import pytest

from app.services.input.intent_compressor import IntentCompressor


def _comp() -> IntentCompressor:
    return IntentCompressor(llm_client=None)


def _intro_name(text: str):
    c = _comp()
    fast = c._fast_path_parse(text, None)
    if fast is None or not fast.semantic_acts:
        return None
    intro = next((a for a in fast.semantic_acts if a["type"] == "SELF_INTRODUCTION"), None)
    return intro["params"]["name"] if intro else None


@pytest.mark.parametrize(
    "text,expected",
    [
        ("Я Дав12 если что.", "Дав12"),
        ("Я Дав12.", "Дав12"),
        ("Меня зовут Мю.", "Мю"),
        ("Эй, уебаны, меня звать Мю...", "Мю"),
        ("Моё имя Марк.", "Марк"),
        ("Я есть Марк.", "Марк"),
        ("Имя мне капитан.", "капитан"),
        ("Разрешите представиться, Мю.", "Мю"),
        ("Позвольте представиться — Дав Серебряный.", "Дав"),
        ("Здравствуйте, народ! Я Дав12 если что.", "Дав12"),
    ],
)
def test_intro_forms(text, expected):
    assert _intro_name(text) == expected


def test_greeting_and_crowd_flags() -> None:
    c = _comp()
    fast = c._fast_path_parse("Здравствуйте, народ! Я Дав12 если что.", None)
    types = [str(a["type"]) for a in (fast.semantic_acts or [])]
    assert "GREETING" in types and "SELF_INTRODUCTION" in types
    assert fast.target_reference == "народ"


def test_inert_on_etalon_question() -> None:
    # Эталонная фраза сценария 4: якорь молчит — прежний путь (LLM).
    fast = _comp()._fast_path_parse("Люся, сколько ты уже работаешь у Торнина?", None)
    if fast is not None:
        types = [str(a["type"]) for a in (fast.semantic_acts or [])]
        assert "SELF_INTRODUCTION" not in types


def test_inert_on_verb_after_ya() -> None:
    # «я хочу» — после «я» слово с малой буквы: не имя.
    fast = _comp()._fast_path_parse("Я хочу чаю.", None)
    if fast is not None:
        types = [str(a["type"]) for a in (fast.semantic_acts or [])]
        assert "SELF_INTRODUCTION" not in types


def test_refusal_form_is_not_name() -> None:
    # «Моё имя — тайна» — «тайна» в стоп-словаре: имени нет.
    assert _intro_name("Моё имя — тайна.") in (None,)
