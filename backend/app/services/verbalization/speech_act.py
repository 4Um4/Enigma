# path: backend/app/services/verbalization/speech_act.py
# Назначение: ADR-O-454A — каркас SpeechActSpec: ЧТО сказать решает система
#   (акт из вердикта disclosure_policy), КАК сказать — личность NPC,
#   СЛОВА — LLM. Каркас не хранится: вычисляется при сборке промпта и
#   компилируется в директиву. V1.2 (шаг Г.2): оси basis/emotion/
#   address_form заполняются чистой функцией из СУЩЕСТВУЮЩИХ сигналов
#   (страх/стресс/эмоция/черты/доверие) пороговыми правилами — без
#   случайности и без текста секрета на входе (утечка структурно
#   невозможна: словари осей закрытые). Без осей компиляция даёт прежний
#   GUARD_DIRECTIVE байт-в-байт (контроль «то же поведение»).
#   voice_fragments — шаг Д (пулы клауз «Голос и повадка»), в Г.2 пусты.
# Зависимости: dataclasses, typing; текст канона охраны и пороги доверия —
#   disclosure_policy (один источник, K22-7).
# Основные сущности: SpeechActSpec, spec_for_verdict, spec_from_signals,
#   spec_to_directive.

from dataclasses import dataclass
from typing import Optional

from app.services.verbalization.disclosure_policy import (
    _TRUST_REVEAL,
    _TRUST_STRANGER,
    GUARD_DIRECTIVE,
)


@dataclass(frozen=True)
class SpeechActSpec:
    """Замороженный каркас высказывания (не хранится, только компиляция).

    act — вердикт политики (withhold/mask/disclose); boundary_category —
    категория закрытой темы; basis/emotion/address_form — значения ТОЛЬКО
    из закрытых словарей осей (не свободный текст); voice_fragments —
    авторские клаузы (шаг Д), в Г.2 пусто.
    """

    act: str
    boundary_category: str = ""
    hold_position: bool = True
    basis: Optional[str] = None
    emotion: Optional[str] = None
    address_form: Optional[str] = None
    voice_fragments: tuple = ()


# ── Закрытые словари осей (Г.2). Ключ = значение оси, значение = строка
#    директивы. Новых формулировок в рантайме не появляется: KeyError —
#    громкий отказ, а не выдуманная строка.

_BASIS_TEXT = {
    "не моё дело": "Причина отказа: это не дело постороннего.",
    "не могу говорить": "Причина отказа: ты не можешь об этом говорить.",
    "страх последствий": "Причина отказа: страх последствий для себя и своих.",
    "не знаю": "Причина отказа: ты правда этого не знаешь.",
}
_EMOTION_TEXT = {
    "страх": "Тон: испуганный, зажатый — страх сквозит в голосе.",
    "раздражение": "Тон: раздражённо, с досадой — тебе надоели расспросы.",
    "смущение": "Тон: смущённо, сбивчиво — тебе стыдно за эту тему.",
    "холод": "Тон: холодно, отстранённо — ты не станешь развивать тему.",
}
_ADDRESS_TEXT = {
    "чужой": "К собеседнику обращайся холодно, на «вы», как к чужаку.",
    "настороженный": "К собеседнику обращайся сдержанно-вежливо, на «вы».",
    "свой": "К собеседнику обращайся по-человечески, но тема всё равно закрыта.",
}

# Пороги правил по существующим шкалам: threat/drives 0–1 (PK, drives),
# stress 0–100 (§30.2), resentment 0–1 (R6.1), trust 0–100 — границы
# 20/50 берутся из disclosure_policy (те же рубежи «чужак/доверие»).
_THREAT_SCARED = 0.5
_FEAR_SCARED = 0.4
_STRESS_SCARED = 70.0
_RESENTMENT_IRRITATED = 0.5


def spec_for_verdict(verdict: str, boundary_category: str = "") -> SpeechActSpec:
    """Каркас из вердикта политики (оси пусты: путь без сигналов личности)."""
    return SpeechActSpec(act=str(verdict or "disclose"), boundary_category=str(boundary_category or ""))


def spec_from_signals(
    verdict: str,
    boundary_category: str = "",
    *,
    stress: Optional[float] = None,
    emotion_tag: object = "",
    threat: Optional[float] = None,
    fear_drive: Optional[float] = None,
    resentment: Optional[float] = None,
    trust: Optional[float] = None,
) -> SpeechActSpec:
    """Каркас с осями из существующих сигналов NPC (чистая функция).

    Контракт: входы — уже вычисленные сигналы (текста секрета нет ни в
    одном параметре — утечка невозможна по построению); выбор — пороговые
    правила, без случайности (ТЗ §2.1: детерминированы правила, а не
    фразы). «не знаю» здесь не возникает: в точке вызова запись секрета
    существует (HONEST_IGNORANCE — отдельный сигнал эпистемики, шаг Д/Ж).
    emotion_tag — EmotionTag (str-enum) или строка: сравнение по ==.
    """
    scared = (
        (threat is not None and threat >= _THREAT_SCARED)
        or (fear_drive is not None and fear_drive >= _FEAR_SCARED)
        or (stress is not None and stress >= _STRESS_SCARED)
    )
    if scared:
        basis = "страх последствий"
    elif boundary_category == "организация":
        # принадлежность/долг перед своими — «не могу говорить»
        basis = "не могу говорить"
    else:
        basis = "не моё дело"

    if scared or emotion_tag == "fearful":
        emotion = "страх"
    elif emotion_tag == "angry" or (resentment is not None and resentment >= _RESENTMENT_IRRITATED):
        emotion = "раздражение"
    elif boundary_category == "стыд":
        emotion = "смущение"
    else:
        emotion = "холод"

    if trust is None or trust < _TRUST_STRANGER:
        address_form = "чужой"
    elif trust < _TRUST_REVEAL:
        address_form = "настороженный"
    else:
        # доверие смягчает обращение, но не отменяет запрет (инвариант 1)
        address_form = "свой"

    return SpeechActSpec(
        act=str(verdict or "disclose"),
        boundary_category=str(boundary_category or ""),
        basis=basis,
        emotion=emotion,
        address_form=address_form,
    )


def spec_to_directive(spec: SpeechActSpec) -> str:
    """Каркас -> директива промпта (второго вызова LLM нет).

    Без осей — прежний текст охраны байт-в-байт (контроль «то же
    поведение»); с осями — тот же текст плюс фиксированные строки осей
    (только из закрытых словарей). disclose — пусто (охраны не было).
    """
    if spec.act not in ("withhold", "mask"):
        return ""
    if not (spec.basis or spec.emotion or spec.address_form or spec.voice_fragments):
        return GUARD_DIRECTIVE
    lines = [GUARD_DIRECTIVE.rstrip("\n")]
    if spec.basis:
        lines.append(_BASIS_TEXT[spec.basis])
    if spec.emotion:
        lines.append(_EMOTION_TEXT[spec.emotion])
    if spec.address_form:
        lines.append(_ADDRESS_TEXT[spec.address_form])
    for fragment in spec.voice_fragments:
        lines.append(str(fragment))
    return "\n".join(lines) + "\n"
