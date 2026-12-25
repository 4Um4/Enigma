# path: backend/app/services/verbalization/speech_act.py
# Назначение: ADR-O-454A.1 — каркас SpeechActSpec: ЧТО сказать решает система
#   (акт из вердикта disclosure_policy), КАК сказать — личность NPC,
#   СЛОВА — LLM. Каркас не хранится: вычисляется при сборке промпта и
#   компилируется в директиву. V1.1: компиляция withhold/mask воспроизводит
#   прежний GUARD_DIRECTIVE байт-в-байт (контроль «то же поведение»);
#   оси (основание/окраска/обращение/фрагменты голоса) — шаг Г.2, не
#   заполнены и в текст не попадают. Резервный конструктор клауз — шаг Д.
# Зависимости: dataclasses, typing; текст канона охраны — disclosure_policy
#   (один источник, K22-7).
# Основные сущности: SpeechActSpec, spec_for_verdict, spec_to_directive.

from dataclasses import dataclass
from typing import Optional

from app.services.verbalization.disclosure_policy import GUARD_DIRECTIVE


@dataclass(frozen=True)
class SpeechActSpec:
    """Замороженный каркас высказывания (не хранится, только компиляция).

    act — вердикт политики (withhold/mask/disclose); boundary_category —
    категория закрытой темы (для осей Г.2); вариативные оси в V1.1 —
    None/пусто: контрольный тест фиксирует прежнее поведение.
    """

    act: str
    boundary_category: str = ""
    hold_position: bool = True
    basis: Optional[str] = None
    emotion: Optional[str] = None
    address_form: Optional[str] = None
    voice_fragments: tuple = ()


def spec_for_verdict(verdict: str, boundary_category: str = "") -> SpeechActSpec:
    """Каркас из вердикта политики (решение вычислено, не прочитано из флажка)."""
    return SpeechActSpec(act=str(verdict or "disclose"), boundary_category=str(boundary_category or ""))


def spec_to_directive(spec: SpeechActSpec) -> str:
    """Каркас -> директива промпта (второго вызова LLM нет).

    V1.1: withhold/mask — прежний текст охраны байт-в-байт (контроль «то же
    поведение»); disclose — пусто (охраны не было). Оси Г.2 в текст не входят.
    """
    if spec.act in ("withhold", "mask"):
        return GUARD_DIRECTIVE
    return ""
