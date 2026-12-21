# backend/app/services/npc/epistemic_context_resolver.py
"""
path: /project/backend/app/services/npc/epistemic_context_resolver.py
Назначение: Проецирует сырые EpistemicRecord в EpistemicContext для DecisionHub.
Зависимости: app.domain.epistemology, app.services.npc.epistemic_store
"""

import logging

from app.core.loud_getattr import loud_getattr as _lg_la
from app.domain.epistemology import BeliefSummary, EpistemicContext, Predicate
from app.services.npc.epistemic_store import EpistemicStore

logger = logging.getLogger(__name__)

# S188: Архитектурный порог уверенности.
# Убеждения ниже этого порога не формируют perceived threats/allies.
CONFIDENCE_THRESHOLD = 0.5

# GATE-TRIGGER-01 (приёмка ТЗ, баг №2; вердикт Мастера): единый реестр
# угрозных предикатов — кормит И threats, И trigger_proposition (одна
# константа вместо двух списков, расходящихся при расширении).
# EXITS_TO-гео-записи (subject = узел графа, «NPC помнит двери») и HELPED
# (союзники) не могут стать WARN-целью S197-таргетинга: sanity_membrane
# can_address не различает NPC и узел графа, гвард в DecisionHub прозрачен.
_THREAT_PREDICATES = (Predicate.STOLE, Predicate.ATTACKED)

# COGNITIVE-CONTINUITY-01: report-канал — знание об оскорблении третьего лица.
# Отдельный порог (не CONFIDENCE_THRESHOLD): report — салиентность, а не угроза.
# Слышанное через цепочку свидетельств дешевеет (trust×100/100).
# Калибровочный кандидат, меняется отдельной ревизией. Перекалибровано 2026-12-08: 0.25 -> 0.20 (BUTTERFLY-01 crit7: факт 0.215 не проходил порог; 0.22 недостаточно — 0.215 < 0.22; 0.20 даёт запас на джиттер).
REPORT_PREDICATES = (Predicate.INSULTED, Predicate.STOLE, Predicate.ATTACKED, Predicate.HELPED)
REPORT_CONFIDENCE_THRESHOLD = 0.20


class EpistemicContextResolver:
    """
    Преобразует EpistemicStore -> EpistemicContext.
    Чистая функция (Read-Only). Не мутирует Store.
    """

    def __init__(self, store: EpistemicStore):
        self._store = store

    def get_confidence_for_subject(self, agent_id: str, subject_id: str) -> float:
        """S211 (§18): проекция убеждения агента о КОНКРЕТНОМ субъекте.

        Возвращает максимальную confidence по пропозициям с данным subject_id
        (polarity=True; опровержения считаются отдельными записями и в
        максимум не смешиваются). 0.0 = агент ничего не считает о субъекте.
        Гейт игровых возможностей (ACCUSE/BLACKMAIL-future) читает ТОЛЬКО
        этот API — никакой прямой доступ к Store вне резолвера (S208).
        """
        best = 0.0
        for r in self._store.get_all_for_agent(agent_id):
            if r.proposition.subject_id == subject_id and r.proposition.polarity and r.confidence > best:
                best = r.confidence
        return best

    def resolve(self, agent_id: str) -> EpistemicContext:
        records = self._store.get_all_for_agent(agent_id)

        threats = []
        allies = []
        violations = 0
        max_conf = 0.0
        # S197: Сохраняем утверждение с максимальной уверенностью для Causal Provenance.
        _trigger_prop = None
        _trigger_source = None
        _trigger_conf = 0.0  # GATE-TRIGGER-01: трекер conf только угрозных записей
        _lineage: dict = {}  # 4.3/ЭТАП-1 (В2): pkey -> (claim_id, original_source_id)
        # GC-RELEVANCE-01 (R1): клеймы о самом себе — отдельный канал сбора.
        # Stage B: track (proposition, confidence) pairs for sort-by-confidence
        about_self_with_conf = []
        max_self_conf = 0.0
        # COGNITIVE-CONTINUITY-01: report-канал. Знание об оскорблении третьего
        # лица — отдельный канал от threat (trigger) и self-relevance (about_self).
        _report_prop = None
        _report_conf = 0.0

        for record in records:
            # EPISTEMIC-005: Атрибутированные убеждения не формируют прямые триггеры/угрозы/репорты
            if _lg_la(record, "attribution_chain", None) is not None:
                continue
            pred = record.proposition.predicate
            subj = record.proposition.subject_id
            _obj = record.proposition.object_id
            # 4.3/ЭТАП-1 (В2): lineage каждой известной линии для переноса
            # через контекст диалога (claim_id + оригинальный источник).
            _lineage[(subj, pred.value, _obj, record.proposition.polarity)] = (
                record.source_claim_id or None,
                record.original_source_id or record.source_id,
            )

            # COGNITIVE-CONTINUITY-01: agent — жертва оскорбления (object_id == agent_id).
            # Канал about_self: салиентность собственного имени. Работает при любой
            # confidence > 0 (оскорбление себя — всегда салиентно).
            if pred == Predicate.INSULTED and _obj == agent_id:
                about_self_with_conf.append((record.proposition, record.confidence, record.source_id))
                if record.confidence > max_self_conf:
                    max_self_conf = record.confidence
                continue

            # COGNITIVE-CONTINUITY-01: report-канал. Знание об оскорблении третьего
            # лица (object_id != agent_id, subject_id != agent_id). Отдельный порог
            # (REPORT_CONFIDENCE_THRESHOLD < CONFIDENCE_THRESHOLD): report — салиентность,
            # не угроза; слышанное через цепочку свидетельств дешевеет.
            if (
                pred in REPORT_PREDICATES
                and record.confidence >= REPORT_CONFIDENCE_THRESHOLD
                and _obj != agent_id
                and subj != agent_id
            ):
                if record.confidence > _report_conf:
                    _report_conf = record.confidence
                    _report_prop = record.proposition

            if record.confidence < CONFIDENCE_THRESHOLD:
                continue

            if subj == agent_id:
                # GC-RELEVANCE-01 (R1): «обо мне» — не угроза в собственном лице,
                # не violation и не trigger (Epistemic Targeting DecisionHub:1922
                # целился бы warn-ом в самого себя). Полная развязка каналов.
                about_self_with_conf.append((record.proposition, record.confidence, record.source_id))
                if record.confidence > max_self_conf:
                    max_self_conf = record.confidence
                continue

            if record.confidence > max_conf:
                max_conf = record.confidence
            # GATE-TRIGGER-01: trigger — только угрозный предикат,
            # развязанный от max_conf-трекера (питает to_modifiers):
            # HELPED conf=0.9, идущий раньше STOLE conf=0.7, больше не
            # крадёт триггер у угрозы — гейт на СВОЁМ условии, уровень цикла.
            if pred in _THREAT_PREDICATES and record.confidence > _trigger_conf:
                _trigger_conf = record.confidence
                _trigger_prop = record.proposition
                _trigger_source = record.source_id

            if pred in _THREAT_PREDICATES:
                if subj not in threats:
                    threats.append(subj)
                violations += 1
            elif pred == Predicate.HELPED:
                if subj not in allies:
                    allies.append(subj)

        # Stage B: sort by confidence (desc) — consistent with trigger/report
        # selection pattern. claims_about_self[0] = highest-confidence self-claim.
        about_self_with_conf.sort(key=lambda x: x[1], reverse=True)
        _claim_source = about_self_with_conf[0][2] if about_self_with_conf else None  # noqa: ENIGMA001  # None = валидное отсутствие данных, не failure

        # A19.5 Step 2: Сборка топ-3 наиболее уверенных убеждений для DecisionHub
        # EPISTEMIC-005: Разделение каналов. Прямые убеждения не должны вытесняться атрибутированными.
        direct_records = [r for r in records if _lg_la(r, "attribution_chain", None) is None]
        attributed_records = [r for r in records if _lg_la(r, "attribution_chain", None) is not None]

        # Top-3 прямых убеждений для существующего target-aware scoring
        all_direct_sorted = sorted(direct_records, key=lambda r: r.confidence, reverse=True)[:3]
        _recent_beliefs = tuple(
            BeliefSummary(
                proposition=r.proposition,
                confidence=r.confidence,
                source_id=r.source_id,
                subject_id=r.proposition.subject_id,
                object_id=r.proposition.object_id,
                is_attributed=False,
            )
            for r in all_direct_sorted
        )

        # Top-3 атрибутированных убеждений для Theory of Mind (не влияют на прямой scoring)
        all_attributed_sorted = sorted(attributed_records, key=lambda r: r.confidence, reverse=True)[:3]
        _attributed_beliefs = tuple(
            BeliefSummary(
                proposition=r.proposition,
                confidence=r.confidence,
                source_id=r.source_id,
                subject_id=r.proposition.subject_id,
                object_id=r.proposition.object_id,
                is_attributed=True,
            )
            for r in all_attributed_sorted
        )

        return EpistemicContext(
            agent_id=agent_id,
            perceived_threats=tuple(threats),
            perceived_allies=tuple(allies),
            perceived_violations=violations,
            max_confidence=max_conf,
            trigger_proposition=_trigger_prop,
            trigger_source_id=_trigger_source,
            claim_lineage=_lineage,  # 4.3/ЭТАП-1 (В2)
            claims_about_self=tuple(p for p, _, _ in about_self_with_conf),
            claim_source_id=_claim_source,
            max_self_confidence=max_self_conf,
            # COGNITIVE-CONTINUITY-01: report-канал. Proposition об оскорблении
            # третьего лица — для DecisionHub report-targeting (Этап 4).
            report_proposition=_report_prop,
            # A19.5 Step 2: Топ-3 убеждений для target-aware scoring
            recent_beliefs=_recent_beliefs,
            attributed_beliefs=_attributed_beliefs,
        )

    @staticmethod
    def to_modifiers(context: EpistemicContext, archetype: str = "") -> dict[str, float]:
        """
        S188: Преобразует EpistemicContext в нейтральные decision modifiers.
        DecisionHub получает только числа, не зная об эпистемической семантике.

        S211 (слой 3, R7): архетип-дифференциация. Один и тот же belief
        ведёт к разным действиям по натуре агента (disposition-веса поверх
        epistemic_boost). archetype="" → прежнее поведение (обратная
        совместимость: все существующие вызовы не тронуты).
        """
        modifiers = {}
        if context.perceived_threats:
            # S189/S198: базовый буст = confidence × 1.5.
            _epistemic_boost = round(context.max_confidence * 1.5, 4)
            if archetype:
                from app.domain.epistemic_dispositions import (
                    get_epistemic_disposition,
                )

                _disp = get_epistemic_disposition(archetype)
                for _intent, _weight in _disp.items():
                    if _weight > 0.0:
                        modifiers[_intent] = round(_epistemic_boost * _weight, 4)
                # block_path — не диспозиция, а общий прессинг (все архетипы)
                modifiers["block_path"] = round(_epistemic_boost * 0.5, 4)
            else:
                # Легаси-ветка (S198): плоский warn=attack=boost — точка
                # R7-монокультуры, сохранена для вызовов без архетипа.
                modifiers["warn"] = _epistemic_boost
                modifiers["attack"] = _epistemic_boost
                modifiers["block_path"] = round(_epistemic_boost * 0.5, 4)

        # Союзники могут слегка повышать trade/help/approach
        if context.perceived_allies:
            _ally_boost = round(context.max_confidence * 0.2, 4)
            modifiers["trade"] = _ally_boost
            modifiers["help"] = _ally_boost

        # GC-RELEVANCE-01 (R2): self-relevance канал. Клейм о самом агенте
        # («обвинение в твой адрес») — салиентность собственного имени в
        # разговоре: агент вероятнее вступит в диалог. НЕ реакция (контратака/
        # оправдание/flee) — разрешение виновности и противостояние клейму
        # это RESIST/MODIFY, следующая ступень лестницы AGENCY. Вес вдвое ниже
        # threat-буста S198: салиентность, не паника. Ключ "talk" — живой
        # в словаре scores (Intent.TALK.value, применение через
        # apply_modifiers с lowercase-совпадением).
        if context.claims_about_self:
            _self_boost = round(context.max_self_confidence * 0.5, 4)
            modifiers["talk"] = round(modifiers.get("talk", 0.0) + _self_boost, 4)

        # COGNITIVE-CONTINUITY-01: report-канал. NPC знает об оскорблении третьего
        # лица — boost spread_rumor (сплетня — естественная форма) и talk.
        # spread_rumor сильнее talk: сообщение — основная цель. Веса — калибровочные
        # кандидаты; итоговый выбор — DecisionHub (модификаторы аддитивные).
        if context.report_proposition is not None:
            _rep_boost = round(context.max_confidence * 0.9, 4)
            modifiers["spread_rumor"] = round(modifiers.get("spread_rumor", 0.0) + _rep_boost, 4)
            modifiers["talk"] = round(modifiers.get("talk", 0.0) + _rep_boost * 0.6, 4)

        return modifiers
