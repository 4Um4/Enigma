# path: backend/tests/micro/test_speech_act_spec.py
# Назначение: ADR-O-454A — контроль каркаса SpeechActSpec: (1) без осей
#   компиляция воспроизводит прежний GUARD_DIRECTIVE байт-в-байт («то же
#   поведение»); (2) оси (Г.2) заполняются пороговыми правилами из
#   существующих сигналов, детерминированно; (3) директива с осями —
#   базовый текст + ТОЛЬКО строки закрытых словарей (утечка секрета
#   структурно невозможна: текста секрета нет в сигнатуре функции).
# Зависимости: speech_act; disclosure_policy (источник канона и порогов).
# Основные сущности: test_*.

from app.services.verbalization.disclosure_policy import GUARD_DIRECTIVE
from app.services.verbalization.speech_act import (
    SpeechActSpec,
    spec_for_verdict,
    spec_from_signals,
    spec_to_directive,
)


def test_withhold_compiles_to_legacy_text_bytewise() -> None:
    spec = spec_for_verdict("withhold", "организация")
    assert spec_to_directive(spec) == GUARD_DIRECTIVE


def test_mask_compiles_to_legacy_text_bytewise() -> None:
    # lived-путь ставил охрану и при mask (обе вердикта подавляют записи)
    assert spec_to_directive(spec_for_verdict("mask")) == GUARD_DIRECTIVE


def test_disclose_compiles_to_empty() -> None:
    assert spec_to_directive(spec_for_verdict("disclose")) == ""


def test_spec_is_frozen_and_axes_empty_without_signals() -> None:
    spec = spec_for_verdict("withhold", "организация")
    assert isinstance(spec, SpeechActSpec)
    assert spec.basis is None and spec.emotion is None
    assert spec.address_form is None and spec.voice_fragments == ()
    assert spec.hold_position is True


def test_legacy_text_keys_present() -> None:
    # строковой замок канона охраны: ключевые правила на месте
    for key in ("не подтверждай", "отшутись", "НЕЛЬЗЯ", "гильдии"):
        assert key in GUARD_DIRECTIVE, key


# --- Г.2: оси из существующих сигналов (пороговые правила, без случайности) ---


def test_fear_signals_give_fear_basis_and_tone() -> None:
    spec = spec_from_signals("withhold", "преступление", threat=0.8, trust=10.0)
    assert spec.basis == "страх последствий"
    assert spec.emotion == "страх"
    assert spec.address_form == "чужой"


def test_stress_and_fear_drive_same_rule() -> None:
    a = spec_from_signals("withhold", "преступление", stress=80.0, trust=10.0)
    b = spec_from_signals("withhold", "преступление", fear_drive=0.5, trust=10.0)
    assert a.basis == b.basis == "страх последствий"
    assert a.emotion == b.emotion == "страх"


def test_org_category_gives_cannot_say_and_cold_default() -> None:
    spec = spec_from_signals("withhold", "организация", trust=30.0)
    assert spec.basis == "не могу говорить"
    assert spec.emotion == "холод"
    assert spec.address_form == "настороженный"


def test_resentment_gives_irritated_tone() -> None:
    spec = spec_from_signals("withhold", "преступление", resentment=0.6, trust=30.0)
    assert spec.emotion == "раздражение"
    assert spec.basis == "не моё дело"


def test_shame_category_gives_embarrassed_tone() -> None:
    spec = spec_from_signals("withhold", "стыд", trust=60.0)
    assert spec.emotion == "смущение"
    assert spec.address_form == "свой"


def test_trust_tiers_address_form() -> None:
    assert spec_from_signals("withhold", trust=None).address_form == "чужой"
    assert spec_from_signals("withhold", trust=19.0).address_form == "чужой"
    assert spec_from_signals("withhold", trust=30.0).address_form == "настороженный"
    assert spec_from_signals("withhold", trust=80.0).address_form == "свой"


def test_emotion_tag_enum_and_plain_string_equivalent() -> None:
    # EmotionTag — str-enum: сравнение по == обязано работать для обоих видов
    from app.models.npc_state import EmotionTag

    a = spec_from_signals("withhold", "преступление", emotion_tag=EmotionTag.FEARFUL, trust=10.0)
    b = spec_from_signals("withhold", "преступление", emotion_tag="fearful", trust=10.0)
    assert a.emotion == b.emotion == "страх"


def test_directive_with_axes_is_base_plus_closed_vocabulary_lines() -> None:
    # утечек 0 структурно: директива = базовый текст + точные строки
    # закрытых словарей, ничего третьего появиться не может
    spec = spec_from_signals("withhold", "преступление", threat=0.8, trust=10.0)
    text = spec_to_directive(spec)
    base = GUARD_DIRECTIVE.rstrip("\n")
    assert text.startswith(base)
    extra = set(text.splitlines()) - {base}
    assert extra == {
        "Причина отказа: страх последствий для себя и своих.",
        "Тон: испуганный, зажатый — страх сквозит в голосе.",
        "К собеседнику обращайся холодно, на «вы», как к чужаку.",
    }


def test_axes_deterministic_same_signals_same_directive() -> None:
    kw = dict(stress=55.0, emotion_tag="angry", trust=30.0)
    assert spec_to_directive(spec_from_signals("withhold", "стыд", **kw)) == spec_to_directive(
        spec_from_signals("withhold", "стыд", **kw)
    )
