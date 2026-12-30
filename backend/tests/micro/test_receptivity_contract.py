# -*- coding: utf-8 -*-
# path: backend/tests/micro/test_receptivity_contract.py
# Назначение: стражи NL-8b Receptivity Contract (Веха-1, шаг 3.1; NL-D19):
#             ответ обязан отражать акт адресации — имя/активность/самочувствие/
#             новости; DEAF-ответы с атрибуцией по швам.
# Зависимости: pytest
# Основные сущности: TestReceptivityContract

import sys
from pathlib import Path

import pytest

ROOT = Path(r"C:\DDD\Codex\VSC_Enigma\Enigma")
sys.path.insert(0, str(ROOT / "backend"))

from app.services.verbalization.receptivity_validator import validate_receptivity  # noqa: E402


class TestReceptivityContract:
    def test_identity_question_needs_name(self) -> None:
        """«Кто ты?» → ответ обязан содержать имя (или честный отказ без имени
        остаётся DEAF: identity_missing_name)."""
        v = validate_receptivity("Кто ты такой?", "Я Орм, кузнец этой кузни.", npc_name="Орм")
        assert v is not None and v.bound and v.topic == "identity"

        v2 = validate_receptivity("Кто ты такой?", "Погода сегодня хорошая.", npc_name="Орм")
        assert v2 is not None and not v2.bound, "ответ про погоду на «кто ты?» — DEAF"

    def test_activity_question_needs_activity_lex(self) -> None:
        """«Что делаешь?» → ответ с лексикой деятельности биндится; ответ о погоде — DEAF."""
        v = validate_receptivity("Что ты сейчас делаешь?", "Отдыхаю у очага, только что вернулся из кузни.")
        assert v is not None and v.bound and v.topic == "activity"

        v2 = validate_receptivity("Что ты сейчас делаешь?", "Звёзды сегодня яркие.")
        assert v2 is not None and not v2.bound and v2.cause == "activity_lex_absent"

    def test_wellbeing_question_needs_self_state(self) -> None:
        """«Как дела?» → ответ о самочувствии биндится; рассказ о чужом — DEAF."""
        v = validate_receptivity("Ну как дела, Торнин?", "Нормально, спина болит с утра, но живой.")
        assert v is not None and v.bound and v.topic == "wellbeing"

        v2 = validate_receptivity("Ну как дела, Торнин?", "Борко вчера ушёл на пост.")
        assert v2 is not None and not v2.bound and v2.cause == "wellbeing_lex_absent"

    def test_news_question_needs_news_lex(self) -> None:
        """«Что нового?» → новости/слухи биндятся; молчание о новостях — DEAF."""
        v = validate_receptivity("Что нового в городе?", "Говорят, караван с юга опаздывает третий раз.")
        assert v is not None and v.bound and v.topic == "news"

        v2 = validate_receptivity("Что нового в городе?", "Я ем хлеб.")
        assert v2 is not None and not v2.bound

    def test_no_addressing_returns_none(self) -> None:
        """Без акта адресации контракт не применим (реплика-агенда — не DEAF)."""
        assert validate_receptivity("", "любой текст") is None
        assert validate_receptivity("просто болтаем", "а я пью эль") is None

    def test_dialogue_executor_has_deaf_gate(self) -> None:
        """Интеграция: [NL_DEAF] гейт в диалог-исполнителе существует."""
        src = (ROOT / "backend/app/services/execution/dialogue_executor.py").read_text(encoding="utf-8")
        assert "[NL_DEAF]" in src, "NL-DEAF-метрика не подключена в диалог-исполнителе"
