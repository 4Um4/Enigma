"""
path: /project/backend/app/services/perception/narrative_projector.py
Назначение: Эпистемический фильтр для реплик. Превращает сырые события в PerceivedNarrativeDTO.
Зависимости: app.domain.presentation, math
Основные сущности: NarrativeProjector
"""

import logging
import math
from typing import Dict, List

from app.domain.communication import exposure_radius
from app.domain.presentation import PerceivedNarrativeDTO, PerceptionContext
from app.services.perception.auditory_distortion_policy import AuditoryDistortionPolicy

logger = logging.getLogger(__name__)

# Каноническое сжатие ExposureLevel.semantic (6 значений) → presentation delivery_type (3).
# Presentation-канал различает только физически наблюдаемые классы громкости;
# secret/private неотличимы от whisper для наблюдателя (эпистемическая честность).
_DELIVERY_MAP = {
    "secret": "WHISPER",
    "private": "WHISPER",
    "whisper": "WHISPER",
    "normal": "NORMAL",
    "loud": "SHOUT",
    "shout": "SHOUT",
}

# S159: Вынесены из хардкода в конфигурацию радиусов
PERCEPTION_CLEAR_RADIUS = 5.0
PERCEPTION_PARTIAL_RADIUS = 10.0
PERCEPTION_MAX_RADIUS = 15.0


class NarrativeProjector:
    """
    Инжектируется в GameLoop. Принимает чистый PerceptionContext и сырые диалоги.
    Не генерирует event_id (ожидает его в raw_dialogues).
    """

    def __init__(self) -> None:
        self._distortion = AuditoryDistortionPolicy()

    def project(self, raw_dialogues: List[Dict], context: PerceptionContext) -> List[PerceivedNarrativeDTO]:
        if not raw_dialogues:
            return []

        narratives: List[PerceivedNarrativeDTO] = []
        p_x, p_y = context.player_position
        stability = context.avatar_profile.perceptual_stability

        for d in raw_dialogues:
            speaker_id = d.get("speaker_id")
            text = d.get("text", "")
            event_id = d.get("event_id", "")  # Ожидаем event_id снаружи!

            # F3 (FIX Д-ОБЛОКА, parity с журналом ADR-O-387 ось 3 / ADR-O-311):
            # мембрана слышимости облаков = SSOT-лестница exposure
            # (communication.exposure_radius), не собственные радиусы. Заглушки —
            # не речь (тот же is_canonical-класс, что у журнала); спикер без
            # позиции и речь за мембраной — честная тишина, не «*невнятно*»-мусор.
            if not text or text.startswith("[Заглушка]") or "Stub LLM" in text:
                continue
            _semantic = d.get("exposure", "normal")
            if _semantic == "private":
                # private (radius 0) — внутренняя когниция, никогда не слышна
                continue
            _max_radius = exposure_radius(_semantic)

            dist = 999.0
            if speaker_id and speaker_id in context.speaker_positions:
                s_x, s_y = context.speaker_positions[speaker_id]
                dist = math.sqrt((p_x - s_x) ** 2 + (p_y - s_y) ** 2)
            else:
                # Наблюдаемость недоказуема — облако не строим
                continue

            if dist > _max_radius:
                # За мембраной слышимости облака нет — parity с журналом
                continue

            if dist <= PERCEPTION_CLEAR_RADIUS:
                perception_certainty = 0.9 * stability
                auditory_clarity = 0.9 * stability
            elif dist <= PERCEPTION_PARTIAL_RADIUS:
                perception_certainty = 0.5 * stability
                auditory_clarity = 0.4 * stability
            elif dist <= PERCEPTION_MAX_RADIUS:
                perception_certainty = 0.2 * stability
                auditory_clarity = 0.1 * stability
            else:
                perception_certainty = 0.0
                auditory_clarity = 0.0

            visible_text = self._distortion.distort(text, auditory_clarity)

            narratives.append(
                PerceivedNarrativeDTO(
                    event_id=event_id,
                    speaker_id=speaker_id,
                    visible_text=visible_text,
                    perception_certainty=max(0.0, min(1.0, perception_certainty)),
                    auditory_clarity=max(0.0, min(1.0, auditory_clarity)),
                    delivery_type=_DELIVERY_MAP.get(d.get("exposure", "normal"), "NORMAL"),
                )
            )

        return narratives
