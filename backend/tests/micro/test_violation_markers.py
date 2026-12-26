"""Шаг 2.5 ТЗ Ориентир-1 (хвост F8): кодовая проверка forbidden — только по
violation_markers контракта; правила-инструкции кодом не бракуются."""
from app.services.verbalization.response_validator import ResponseValidator


class _StubContract:
    contract_id = "stub"
    system_prompt = ""
    user_prompt = ""
    max_sentences = 3

    @property
    def forbidden_actions(self) -> list[str]:
        return ["описывать действия за других", "упоминать игру, симуляцию, интерфейс"]

    @property
    def violation_markers(self) -> dict[str, tuple[str, ...]]:
        return {"упоминать игру, симуляцию, интерфейс": ("симуляци", "интерфейс")}


def _validator() -> ResponseValidator:
    return ResponseValidator(_StubContract())


def test_instruction_phrase_passes() -> None:
    """«Я не буду описывать их действия» — отказ-фраза не нарушение."""
    assert _validator()._check_forbidden("Я не буду описывать их действия.") is None


def test_marker_phrase_rejected() -> None:
    hit = _validator()._check_forbidden("Ты будто внутри симуляции, странно всё это.")
    assert hit is not None and "симуляцию" in hit