# path: backend/tests/micro/test_speech_act_spec.py
# Назначение: ADR-O-454A.1 — контрольный тест «то же поведение»: компиляция
#   каркаса V1.1 обязана воспроизводить прежний GUARD_DIRECTIVE байт-в-байт
#   (ТЗ ADR-O-454 §4: сначала контроль, потом оси).
# Зависимости: speech_act; disclosure_policy (источник канона текста).
# Основные сущности: test_*.

from app.services.verbalization.disclosure_policy import GUARD_DIRECTIVE
from app.services.verbalization.speech_act import (
    SpeechActSpec,
    spec_for_verdict,
    spec_to_directive,
)


def test_withhold_compiles_to_legacy_text_bytewise():
    spec = spec_for_verdict("withhold", "организация")
    assert spec_to_directive(spec) == GUARD_DIRECTIVE


def test_mask_compiles_to_legacy_text_bytewise():
    # lived-путь ставил охрану и при mask (обе вердикта подавляют записи)
    assert spec_to_directive(spec_for_verdict("mask")) == GUARD_DIRECTIVE


def test_disclose_compiles_to_empty():
    assert spec_to_directive(spec_for_verdict("disclose")) == ""


def test_spec_is_frozen_and_axes_empty_v11():
    spec = spec_for_verdict("withhold", "организация")
    assert isinstance(spec, SpeechActSpec)
    assert spec.basis is None and spec.emotion is None
    assert spec.address_form is None and spec.voice_fragments == ()
    assert spec.hold_position is True


def test_legacy_text_keys_present():
    # строковой замок канона охраны: ключевые правила на месте
    for key in ("не подтверждай", "отшутись", "НЕЛЬЗЯ", "гильдии"):
        assert key in GUARD_DIRECTIVE, key
