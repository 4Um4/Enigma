# backend/app/services/npc/belief_revision_engine.py
"""
path: /project/backend/app/services/npc/belief_revision_engine.py
Назначение: Детерминированный движок ревизии убеждений.
Зависимости: app.domain.epistemology
"""

import logging
from typing import Optional, Protocol

from app.domain.epistemology import ClaimEvent, EpistemicRecord

logger = logging.getLogger(__name__)

# 021 Calibration candidates (behavior-identical extraction)
_CLAIM_WEIGHT: float = 1.0
_SAME_SOURCE_BOOST: float = 0.2


class SourceReliabilityProvider(Protocol):
    """
    Интерфейс для получения надёжности источника.
    Изолирует движок убеждений от социальных систем (RelationshipStore).
    """

    def get_reliability(self, observer: str, source: str, context: Optional[dict] = None) -> float: ...


class BeliefRevisionEngine:
    """
    DeterministicBeliefRevisionPolicy v0.1.
    Не использует LLM. Не мутирует RelationshipStore.
    """

    def __init__(self, reliability_provider: SourceReliabilityProvider):
        self._reliability_provider = reliability_provider

    def revise(
        self,
        listener_id: str,
        claim: ClaimEvent,
        existing_record: Optional[EpistemicRecord],
        reliability_context: Optional[dict] = None,
    ) -> EpistemicRecord:
        """
        Обрабатывает ClaimEvent и возвращает новую/обновлённую EpistemicRecord.

        ADR-O-360: reliability_context позволяет источнику события указать
        тип канала (testimony / direct_observation). Провайдер — единственный
        владелец формулы reliability; движок только пробрасывает контекст.
        """
        # 1. Оценка надёжности источника (делегируется провайдеру)
        _context = {"claim": claim}
        if reliability_context:
            _context.update(reliability_context)
        reliability = self._reliability_provider.get_reliability(
            observer=listener_id, source=claim.speaker_id, context=_context
        )

        # Базовый вес утверждения (в будущем может зависеть от speech_act)
        # A21: Dampening by speaker's own confidence (trust propagation chain)
        _speaker_conf = (reliability_context or {}).get("speaker_confidence", 1.0)
        incoming_confidence = reliability * _CLAIM_WEIGHT * _speaker_conf

        current_tick = claim.tick

        if existing_record is None:
            # S199.6 FIX: Восстановлено first-order убеждение (claim.proposition) вместо преждевременного Second-Order ToM (ASSERTS).
            # Second-Order ToM будет реализован позже, как отдельный слой (EPISTEMIC-005), после прохождения EPISTEMIC CORE GATE.
            # COGNITIVE-CONTINUITY-01: provenance chain. source_type из
            # reliability_context (по умолчанию "testimony" — канал речи).
            # original_source_id = первичный источник (speaker первой записи).
            _src_type = (reliability_context or {}).get("source_type", "testimony")
            # COGNITIVE-CONTINUITY-01: original_source_id from reliability_context (multi-hop chain)
            _orig_src = (reliability_context or {}).get("original_source_id", claim.speaker_id)
            new_record = EpistemicRecord(
                agent_id=listener_id,
                proposition=claim.proposition,  # First-order belief: P (e.g. "B stole X")
                # S199 (Фаза 8.3): max(0.0, ...) — защита от ухода в минус при отрицательной reliability (враги).
                confidence=max(0.0, incoming_confidence),
                source_id=claim.speaker_id,
                source_claim_id=claim.claim_id,
                first_observed_tick=current_tick,
                last_updated_tick=current_tick,
                source_type=_src_type,
                original_source_id=_orig_src,
                # A19.5: Инициализация истории обработанных claim_id
                seen_claim_ids=(claim.claim_id,),
            )
            logger.info(
                f"[BELIEF_REVISE] New belief: {listener_id} believes {claim.proposition.subject_id} {claim.proposition.predicate.value} {claim.proposition.object_id} (conf={new_record.confidence:.2f})"
            )
        else:
            # A19.5: ИДЕМПОТЕНТНОСТЬ — проверка на повторную доставку того же claim_id
            if claim.claim_id in existing_record.seen_claim_ids:
                # Этот claim уже был обработан. Возвращаем существующую запись БЕЗ ИЗМЕНЕНИЙ.
                # Не обновляем ни confidence, ни last_updated_tick.
                # Повторная доставка старого слуха — не новая информация.
                logger.debug(
                    f"[BELIEF_REVISE] Idempotent: {listener_id} already processed claim_id={claim.claim_id}, returning existing record unchanged"
                )
                return existing_record

            # Обновление существующего убеждения
            # 4.3/ЭТАП-6 (A16, Gate 0): консервативная обработка неизвестного
            # происхождения — unknown НИКОГДА не независимое подтверждение:
            # линия невосстановимого происхождения от ДРУГОГО источника
            # учитывается (seen_claim_ids, идемпотентность A4), но буста нет.
            # Fail-open: легаси-вызовы без ключа original_source_id не меняются
            # (fallback = claim.speaker_id — сам источник, происхождение известно).
            _orig_ctx = str((reliability_context or {}).get("original_source_id", claim.speaker_id) or "")
            _origin_unknown = _orig_ctx.strip().lower() in ("", "unknown")
            if _origin_unknown and existing_record.source_id != claim.speaker_id:
                updated_conf = existing_record.confidence
                logger.info(
                    "[BELIEF_REVISE] A16: origin unknown (%s) — буста нет, линия %s учтена",
                    claim.speaker_id,
                    claim.claim_id,
                )
            elif existing_record.source_id == claim.speaker_id:
                # Подтверждение от того же источника (небольшой буст)
                # S199 (Фаза 8.2): max(0.0, ...) — защита от ухода в минус при отрицательной reliability (враги).
                updated_conf = max(
                    0.0, min(1.0, existing_record.confidence + (incoming_confidence * _SAME_SOURCE_BOOST))
                )
            else:
                # Независимое подтверждение (больший буст)
                updated_conf = max(0.0, min(1.0, existing_record.confidence + incoming_confidence))

            # COGNITIVE-CONTINUITY-01: original_source_id сохраняется от
            # прежней записи (не перезаписывается свежим спикером — G10 fix).
            # source_type сохраняется от прежней записи, если не пуст.
            _orig_src = existing_record.original_source_id or claim.speaker_id
            _src_type = existing_record.source_type or (reliability_context or {}).get("source_type", "testimony")

            # A19.5: Добавляем текущий claim_id в историю обработанных
            new_seen = existing_record.seen_claim_ids + (claim.claim_id,)

            new_record = EpistemicRecord(
                agent_id=listener_id,
                proposition=claim.proposition,
                confidence=updated_conf,
                source_id=claim.speaker_id,  # Обновляем источник на самый свежий
                # 4.3/ЭТАП-6 (антидвойной учёт): source_claim_id — каноничная
                # ПЕРВАЯ линия (Gate 0: дрейф к последнему claim рвёт линию
                # provenance; симметрично original_source_id/G10). Свежие
                # линии учитываются в seen_claim_ids (идемпотентность A4).
                source_claim_id=existing_record.source_claim_id or claim.claim_id,
                first_observed_tick=existing_record.first_observed_tick,
                last_updated_tick=current_tick,
                source_type=_src_type,
                original_source_id=_orig_src,
                seen_claim_ids=new_seen,  # A19.5: Обновлённая история
            )
            logger.info(
                f"[BELIEF_REVISE] Updated belief: {listener_id} belief updated to conf={new_record.confidence:.2f}"
            )

        return new_record
