"""
path: /project/backend/tests/micro/test_c4_speech_act_classifier.py
Назначение: C4 — детерминированный классификатор речевых актов реплик игрока
    (поправка A: конструкция, не словарь; поправка B: LLM не переписывает акт).
Зависимости: pytest, classify_speech_act
"""

import pytest

from app.services.dialogue.speech_act_classifier import classify_speech_act


class TestC4Classifier:
    @pytest.mark.parametrize(
        "text,expected",
        [
            # CONFESSION: 1-е лицо + перформатив признания / перфект действия
            ("Я ударил Орма", "confession"),
            ("признаюсь, я взял кошелёк", "confession"),
            ("Я признал свою вину", "confession"),
            # THREAT: 1-е лицо + будущее вредоносное действие
            ("Я тебя убью", "threat"),
            ("я уничтожу тебя", "threat"),
            # ACCUSATION: 2-е лицо + перфект обвинения
            ("ты украл деньги", "accusation"),
            ("вы обманули меня", "accusation"),
            # ASSERT: быт, не акт
            ("Привет, как дела", "assert"),
            ("Что здесь происходит", "assert"),
        ],
    )
    def test_classification(self, text: str, expected: str) -> None:
        assert classify_speech_act(text) == expected
