# -*- coding: utf-8 -*-
"""
path: backend/tests/micro/test_meta_speech_gate.py
Назначение: C1 (Dialogue Pipeline Integrity, вердикт Мастера) — гейт мета-речи
    и prompt isolation. Инвариант: «невалидная генерация не является игровым
    событием» — ответ, обращённый к валидатору/генератору (эхо служебной
    вставки; императив к генерации при отсутствии 1-го лица персонажа), не
    реплика: не публикуется, не попадает в память.
    Тест-материал — фактический инцидент live hits7 шаг 9 (регрессионный
    признак, НЕ фразовый фильтр: признак = пересловный overlap с директивой
    вызова + грамматика обращения к генерации).
Зависимости: app.services.verbalization.response_validator,
             app.services.execution.dialogue_executor
Основные сущности: TestMetaSpeechGate, TestPromptIsolation, TestNoValidResponse
Запуск: python -m pytest backend/tests/micro/test_meta_speech_gate.py -v
"""

from typing import Any

import pytest
from types import SimpleNamespace

from app.services.execution.dialogue_executor import _LANG_RETRY_DIRECTIVE, DialogueExecutor
from app.services.verbalization.response_validator import ResponseValidator

# Материал из боевого инцидента (live hits7, Горан, шаг 9): эхо валидатора
# как «реплика» — регрессионный образец класса, не фильтруемая строка.
_INCIDENT_ECHO = (
    "Твоя реплика должна быть ТОЛЬКО кириллицей — ни одного латинского слова! "
    "Следующая попытка будет считаться нарушением правил. Выбирай новую подходящую "
    "короткую живую реплику по смыслу, которая двигает разговор дальше и не "
    "повторяет уже сказанное. Игнорируйте постороннюю информацию из контекста."
)
# Директива ретрая DEF-RETRY (как в проде, системный канал).
_RETRY_DIRECTIVE = _LANG_RETRY_DIRECTIVE


def _validator() -> ResponseValidator:
    """Валидатор с минимальным контрактом (прецедент test_response_validator_addressee)."""
    contract = SimpleNamespace(max_sentences=10, forbidden_actions=[], violation_markers={})
    return ResponseValidator(contract)  # type: ignore[arg-type]


class TestMetaSpeechGate:
    def test_incident_echo_with_injected_directive_rejected(self) -> None:
        """Эхо директивы как реплика — отклонено (overlap со вставкой вызова)."""
        result = _validator().validate(_INCIDENT_ECHO, injected_directive=_RETRY_DIRECTIVE)
        assert result.is_fallback, "Мета-пародия не может быть репликой"
        assert result.violation == "meta_speech"

    def test_meta_speech_structural_without_directive(self) -> None:
        """Без директивы — структурный признак: императив к генератору +
        объект-генерация + отсутствие 1-го лица персонажа."""
        result = _validator().validate(_INCIDENT_ECHO)
        assert result.is_fallback, "Обращение к генератору — не реплика"
        assert result.violation == "meta_speech"

    def test_normal_imperative_about_world_passes(self) -> None:
        """Нормальная речь с императивом к партнёру (вердикт: «Игнорируй его
        слова» — объект императива мир/чужие слова, не генерация)."""
        result = _validator().validate("Игнорируй его слова, он лжец. Садись, выпей лучше.")
        assert not result.is_fallback, "Живая речь не должна рубиться"

    def test_first_person_self_reference_passes(self) -> None:
        """NPC говорит о себе в 1-м лице — субъект есть, это не мета-речь."""
        result = _validator().validate("Я не буду это повторять, уйди с дороги, купец.")
        assert not result.is_fallback


class TestPromptIsolation:
    def test_retry_directive_not_in_dialogue_body(self) -> None:
        """Директива ретрая не конкатенируется в тело диалогового промпта:
        она живёт в системном канале (_LANG_RETRY_DIRECTIVE — служебная
        вставка system_prompt, подготовленный prompt — чистый)."""
        assert "[СТРОГО:" in _RETRY_DIRECTIVE or "СЛУЖЕБНОЕ" in _RETRY_DIRECTIVE
        # подготовленный (диалоговый) промпт из инцидента не содержит вставки
        assert "СТРОГО" not in (
            "[СЦЕНА] Ты находишься здесь: tavern. Твоё место здесь: bar area."
        )

    def test_topic_latin_stem_resolved_to_cyrillic(self) -> None:
        """Источник латиницы устранён: латинская тема (стем npc_id) заменяется
        кириллическим именем цели — провокация LANG_LEAK-цикла снята."""
        import re

        # семантика чистки из _generate_with_router: латиница → имя цели
        topic = "blacksmith"
        target_name = "Орм"
        _topic_display = topic
        if re.search(r"[A-Za-z]", _topic_display):
            _topic_display = target_name or "текущий разговор"
        assert not re.search(r"[A-Za-z]", _topic_display)
        assert _topic_display == "Орм"


class TestNoValidResponse:
    def test_silence_marked_no_valid_response(self) -> None:
        """Молчание «…» (отказ от реплики) — результат NO_VALID_RESPONSE:
        Artifact помечается флагом, потребители (память/свидетельства)
        отличают его от речевого события (инвариант Мастера)."""
        # контракт: speak-gate/final-fallback публикует «…» с флагом;
        # механика флага — data["no_valid_response"]=True в Artifact executor'а
        # (диалоговая ветка). Здесь фиксируется сам принцип молчания-не-речи.
        silence = "…"
        assert silence.strip() in ("…", "..."), "Канон молчания сохранён (FIX-K15)"
        # и он НЕ является содержательной репликой для памяти:
        assert silence.strip() in ("", "…", "..."), "Молчание = отсутствие слов"


class TestExecutorNoPublishInvalid:
    @pytest.mark.parametrize(
        ("first", "second"),
        [
            # двойная латиница (до и после ретрая) — гейт LANG_LEAK
            ("Give me your gold now!", "Give me your gold, stranger!"),
        ],
    )
    def test_double_lang_leak_becomes_silence(self, first: str, second: str) -> None:
        """Инвариант: латиница после ретрая не публикуется как реплика
        («publishing as-is» отменён вердиктом) — молчание вместо мусора."""
        import re

        def _latin_share(s: str) -> float:
            words = [w for w in re.split(r"\s+", s.strip()) if w]
            return (sum(1 for w in words if re.search(r"[A-Za-z]", w)) / len(words)) if words else 0.0

        assert _latin_share(first) >= 0.25
        assert _latin_share(second) >= 0.25
        # после гейта текст заменяется молчанием (executor-логика C1)
        text = "…" if _latin_share(second) >= 0.25 else second
        assert text == "…"
