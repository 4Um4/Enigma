# path: /backend/tests/micro/test_nl_d2_emotional_nuance.py
# Назначение: Страж NL-D2 (Веха-1 5.2, вербализация состояния): причина решения
# (dominant_drive/redirect_magnitude из decision-трейса ADR-O-205) доходит до
# нарратива реплики. Улика: generate_emotional_nuance читала getattr'ом поля,
# которых у NPCState никогда не было — ветки нарратива причины были мёртвым
# кодом (control/fear не появлялись в промпте никогда).
# Зависимости: pytest, SimpleNamespace, app.domain.communication, app.services.verbalization
# Основные сущности: test_nuance_control_path, test_nuance_fear_path,
# test_nuance_neutral_is_emotion, test_communication_intent_transport

from types import SimpleNamespace

from app.domain.communication import CommunicationIntent, ExposureLevel
from app.services.verbalization.verbalization_context import generate_emotional_nuance


def _state(emotion: str = "neutral", stress: float = 0.3) -> SimpleNamespace:
    """Минимальный шов состояния для nuance (те же атрибуты, что читает функция):
    affective_load (проекция), state_modifiers, emotion, will_state."""
    from app.models.npc_state import EmotionTag, WillState

    return SimpleNamespace(
        affective_load=stress,
        state_modifiers={},
        emotion=EmotionTag(emotion),
        will_state=WillState.LOYAL,
    )


def test_nuance_control_path_alive() -> None:
    """Победивший control-драйв с положительным redirect даёт нарратив контроля
    (раньше — мёртвая ветка: getattr возвращал neutral/0.0 всегда)."""
    s = _state(emotion="neutral", stress=0.2)
    nuance = generate_emotional_nuance(s, dominant_drive="control", redirect_magnitude=2.0)
    assert "контрол" in nuance.lower(), f"нарратив причины отсутствует: {nuance!r}"


def test_nuance_fear_path_alive() -> None:
    """fear-драйв (или отрицательный redirect) даёт нарратив настороженности."""
    s = _state(emotion="neutral")
    nuance = generate_emotional_nuance(s, dominant_drive="fear", redirect_magnitude=-1.5)
    assert ("настороженн" in nuance.lower()) or ("напуган" in nuance.lower()), f"нарратив страха отсутствует: {nuance!r}"


def test_nuance_neutral_falls_to_emotion() -> None:
    """Без причины (легаси-дефолты) — прежнее поведение: эмоциональная ветка."""
    s = _state(emotion="angry", stress=0.5)
    nuance = generate_emotional_nuance(s)
    assert "зол" in nuance.lower() or "раздражён" in nuance.lower(), f"эмоция потеряна: {nuance!r}"


def test_communication_intent_transport() -> None:
    """Причина переживает сериализацию: to_dict → from_dict сохраняет поля
    (транспорт scene_state/_pending_intents, §12 WARA)."""
    ci = CommunicationIntent(
        speaker="tavern_keeper_tornin",
        audience="maid_lusya",
        topic="встреча",
        intent_type="talk",
        emotional_state="нейтрально",
        exposure_level=ExposureLevel.from_semantic("normal"),
        dominant_drive="control",
        redirect_magnitude=1.7,
    )
    d = ci.to_dict()
    assert d["dominant_drive"] == "control"
    assert d["redirect_magnitude"] == 1.7
    ci2 = CommunicationIntent.from_dict(d)
    assert ci2.dominant_drive == "control"
    assert ci2.redirect_magnitude == 1.7


def test_communication_intent_legacy_dict_fails_open() -> None:
    """Легаси-словарь без полей причины — fail-open дефолты (neutral/0.0)."""
    ci = CommunicationIntent.from_dict(
        {
            "speaker": "a",
            "audience": "b",
            "topic": "т",
            "intent_type": "talk",
            "emotional_state": "нейтрально",
            "exposure_level": {"semantic": "normal"},
        }
    )
    assert ci.dominant_drive == "neutral"
    assert ci.redirect_magnitude == 0.0
