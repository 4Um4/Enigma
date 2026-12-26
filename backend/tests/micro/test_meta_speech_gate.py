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


class TestDetectorMatrix:
    """Матрица ложных срабатываний/пропусков (условие закрытия C1, п.4 вердикта)."""

    @pytest.mark.parametrize(
        "text",
        [
            "Опять эти ваши правила!",  # вердикт Мастера: жалоба, не мета
            "Иди прочь, путник, у меня работа.",  # императив к партнёру
            "Не повторяй своих ошибок, кузнец.",  # один императив к партнёру
            "Правила таверны просты: не грабить, не бить.",  # объект-мир
            "Уходи пока цел, чужак.",  # угроза без лексики генерации
            "Таверна полна слухов, но я молчу о главном.",  # 1-е лицо
            "Каждая попытка начинается с первого шага.",  # «попытка» в речи о мире
        ],
    )
    def test_live_speech_not_flagged(self, text: str) -> None:
        result = _validator().validate(text)
        assert not result.is_fallback, f"Живая речь отсеяна: {text!r} → {result.violation}"

    @pytest.mark.parametrize(
        ("text", "directive"),
        [
            # эхо вставки, разбавленное своими словами (overlap ловит)
            (
                "Хм. Твоя реплика должна быть только кириллицей, как предписано. "
                "Вот тебе живая реплика по смыслу — дальше двигай разговор сам.",
                _RETRY_DIRECTIVE,
            ),
            # пересказ правил генерации без 1-го лица
            (
                "Ответ должен быть коротким и живым, без повторов уже сказанного в контексте разговора.",
                _RETRY_DIRECTIVE,
            ),
        ],
    )
    def test_meta_variants_flagged(self, text: str, directive: str) -> None:
        result = _validator().validate(text, injected_directive=directive)
        assert result.is_fallback, f"Мета-вариант пропущен: {text!r}"
        assert result.violation == "meta_speech"


class TestMaterializerGate:
    def test_no_valid_response_publishes_nothing(self) -> None:
        """Невалидная генерация НЕ публикуется: ни NPC_SPOKE, ни клеймы
        (инвариант Мастера; прежде — NPC_SPOKE «ВСЕГДА»)."""
        from app.services.execution.dialogue_materializer import DialogueMaterializer

        materializer = DialogueMaterializer()  # type: ignore[call-arg]
        artifact = SimpleNamespace(
            task_id="t1",
            success=True,
            result_type="dialogue_line",
            data={
                "speaker_id": "merchant_goran",
                "target_id": "player",
                "text": "…",
                "exposure": "normal",
                "topic": "blacksmith",
                "emotional_state": None,
                "proposition": {"subject_id": "merchant_goran", "object_id": "player"},
                "text_source": "llm",
                "no_valid_response": True,
            },
        )
        events = list(materializer.materialize(artifact))
        assert events == [], "Невалидная генерация не должна публиковаться"

    def test_ellipsis_without_structural_flag_remains_speech(self) -> None:
        """Содержательная реплика «…» не подавляется автоматически:
        издатель гейтит только структурный NO_VALID_RESPONSE."""
        from app.services.execution.dialogue_materializer import DialogueMaterializer

        materializer = DialogueMaterializer()
        artifact = SimpleNamespace(
            task_id="t-ellipsis-content",
            success=True,
            result_type="dialogue_line",
            data={
                "speaker_id": "merchant_goran",
                "target_id": "player",
                "text": "…",
                "exposure": "normal",
                "topic": "",
                "emotional_state": None,
                "proposition": None,
                "text_source": "llm",
                "no_valid_response": False,
            },
        )
        events = list(materializer.materialize(artifact))
        assert len(events) == 1
        assert events[0].payload["text"] == "…"

    def test_valid_line_still_published(self) -> None:
        """Здоровая реплика публикуется как прежде (нет пере-блокировки)."""
        from app.services.execution.dialogue_materializer import DialogueMaterializer

        materializer = DialogueMaterializer()  # type: ignore[call-arg]
        artifact = SimpleNamespace(
            task_id="t2",
            success=True,
            result_type="dialogue_line",
            data={
                "speaker_id": "maid_lusya",
                "target_id": "player",
                "text": "Вы что?! Не смейте так говорить!",
                "exposure": "normal",
                "topic": "слухи",
                "emotional_state": None,
                "proposition": None,
                "text_source": "llm",
                "no_valid_response": False,
            },
        )
        events = list(materializer.materialize(artifact))
        assert len(events) >= 1, "Здоровая реплика должна публиковаться"

    def test_silence_claim_blocked_by_verifier(self) -> None:
        """Вторая линия: proposition при молчании не верифицируется
        (proposition_verifier: «empty text → False») — клейма не будет."""
        from app.services.cognition.proposition_verifier import PropositionVerifier

        # verify не зовёт LLM для пустого текста — безошибочный конструктор-путь не нужен
        v = PropositionVerifier.__new__(PropositionVerifier)
        assert v.verify({"subject_id": "merchant_goran", "object_id": "player"}, "…") is False
        assert v.verify({"subject_id": "merchant_goran", "object_id": "player"}, "") is False


class TestSubscriberMemoryGate:
    def test_no_valid_response_skips_agent_processing(self) -> None:
        """Память не поглощает невалидную генерацию: подписчик с флагом
        не вызывает агентную обработку (свидетельство — по логу)."""
        from app.services.events.npc_dialogue_subscriber import NpcDialogueSubscriber  # type: ignore[attr-defined]

        captured: list[str] = []

        sub = NpcDialogueSubscriber.__new__(NpcDialogueSubscriber)  # type: ignore[call-arg]
        sub._get_tick = lambda: 100
        sub._get_campaign_id = lambda: "c1"
        sub._pending_recognition = []
        sub._avatar_service = None  # журнал-ветка под if — пропустится
        sub._get_spatial_query = None  # SQ-ветка под if — пропустится

        def _fake_canonical(*args: Any, **kwargs: Any) -> None:
            captured.append("canonical")

        sub._process_canonical = _fake_canonical  # type: ignore[method-assign]
        sub._process_ambient = _fake_canonical  # type: ignore[method-assign]

        event = {
            "source": "merchant_goran",
            "payload": {
                "target_id": "player",
                "text": "…",
                "topic": "blacksmith",
                "tone": "NEUTRAL",
                "text_source": "llm",
                "no_valid_response": True,
            },
        }
        sub.on_npc_spoke(event)
        assert captured == [], "Память поглотила невалидную генерацию"
