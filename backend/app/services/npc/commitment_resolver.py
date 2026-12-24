"""
path: /project/backend/app/services/npc/commitment_resolver.py
Назначение: LIFE-1 Этап 2 — рождение/подкрепление GlobalLifeCommitment (GLC)
    из прожитой жизни. Детерминированный резолвер без LLM (INV-LLM-NOT-SSOT).
    NO-VACUUM (вердикт владельца BC-1, применён по ТЗ LIFE-1 §3.2): рождение
    только из НОВЫХ фактов тика (запись памяти тика или событие тика с
    маркером темы) + устойчивое желание (возраст ≥ порога) + достаточная
    история подкреплений. Противоречащие события без созревшего преемника
    решение НЕ гасят — только наращивают счётчик (вердикт Мастера
    2026-12-24: «человек может менять любое решение» — смена = новое решение).
    Запись — в npc["commitments"] по пути desires (D-2 PRE-FLIGHT:
    desire_generator-прецедент; персистенция снимком ADR-O-441).
    Вызов — из _phase_9_integration guarded-паттерном (conclusion_runtime).
Зависимости: app.domain.life_commitment, app.domain.desire (ProvenanceEntry).
Основные сущности: CommitmentProposal, life_commitments_enabled,
    detect_life_commitment, apply_commitment_proposal,
    apply_life_contradiction, run_commitment_formation_guarded.
"""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

from app.core.loud_getattr import loud_getattr
from app.domain.desire import DesireSource, ProvenanceEntry
from app.domain.life_commitment import (
    GlobalLifeCommitment,
    LifeCommitmentState,
    build_glc_id,
)

logger = logging.getLogger(__name__)

_ENV_FLAG = "LIFE_COMMITMENTS_ENABLED"

# CALIBRATION_CANDIDATE (не магические числа в телах; ТЗ LIFE-1 §3.2 п.1)
GLC_MIN_DESIRE_AGE_TICKS = 10  # желание «устоялось»: возраст >= порога
GLC_MIN_SUPPORT_MEMORIES = 2  # устойчивость: >= 2 подкрепляющих записей в памяти
GLC_MIN_SUPPORT_CONFIDENCE = 0.5  # существующее поле confidence, без новых шкал

# Корни слов тем предиката (прецедент _DESIRE_Q_ROOTS в домене желаний:
# лексика живёт в домене владельца, формы слов не склоняются вручную)
_SOLITARY_ROOTS: tuple[str, ...] = (
    "уедин",
    "одиноч",
    "отшельн",
    "solitude",
    "solitary",
)
# Противоположный полюс — социальная активность (блокирует рождение в тик,
# где такой факт произошёл; ТЗ §3.2 п.3 «отсутствие противоречащего факта»)
_SOCIAL_ROOTS: tuple[str, ...] = (
    "толп",
    "вместе",
    "разговор",
    "гост",
    "компан",
    "social",
    "crowd",
)


def life_commitments_enabled() -> bool:
    """Env-флаг LIFE_COMMITMENTS_ENABLED (default OFF = полный no-op,
    INV-GLC-NOOP; прецедент bc1_enabled, conclusion_runtime.py:22-30).
    Включение — авто-активация по условиям ТЗ LIFE-1 §3.2.1 (без ручной
    команды Мастера; активация — по COV-0-протоколу)."""
    return os.environ.get(_ENV_FLAG, "").strip().lower() in ("1", "true", "yes", "on")


@dataclass(frozen=True)
class CommitmentProposal:
    """Предложение рождённого решения (transient; гейт валидирует, резолвер пишет).

    provenance — паспорт происхождения: наследует цепь желания-источника
    (+ ссылка на триггер-факт тика); без него запись запрещена.
    """

    npc_id: str
    predicate: str
    tick: int
    provenance: Tuple[ProvenanceEntry, ...]
    trigger: str  # human-readable след триггера (для лога, не для промпта)


def _field(obj: Any, key: str, default: Any = None) -> Any:
    """Dual-access: dict.get или loud_getattr (narrative_cache содержит и dict-сиды,
    и EventMemory-объекты — прецедент scene_outcome_builder.py:626-634)."""
    if isinstance(obj, dict):
        return obj.get(key, default)
    return loud_getattr(obj, key, default)


_LOUD_DEFAULT_SEEN: set = set()


def _loud_default(key: tuple, message: str) -> None:
    """Лог первого вхождения дефолта (§1.2: дефолт как валидное состояние —
    допустим, но не молча; мини-аналог loud_getattr для except-веток)."""
    if key not in _LOUD_DEFAULT_SEEN:
        _LOUD_DEFAULT_SEEN.add(key)
        logger.warning("[SILENT-GATE] %s", message)


def _mem_tick(mem: Any) -> int:
    try:
        return int(_field(mem, "tick", 0) or 0)
    except (TypeError, ValueError) as exc:
        _loud_default(
            ("mem_tick", type(mem).__name__),
            f"[SILENT-GATE] memory.tick нечитаем ({exc}) — взят 0 (первое вхождение)",
        )
        return 0


def _mem_confidence(mem: Any) -> float:
    try:
        return float(_field(mem, "confidence", 1.0))
    except (TypeError, ValueError) as exc:
        _loud_default(
            ("mem_confidence", type(mem).__name__),
            f"[SILENT-GATE] memory.confidence нечитаем ({exc}) — взят 0.0 (первое вхождение)",
        )
        return 0.0


def _mem_text(mem: Any) -> str:
    text = _field(mem, "summary", "") or _field(mem, "description", "")
    return str(text).lower()


def _has_root(text: str, roots: tuple) -> bool:
    return any(root in text for root in roots)


def _event_text(event: Any) -> str:
    payload = loud_getattr(event, "payload", None) or {}
    text = ""
    if isinstance(payload, dict):
        text = str(
            payload.get("content")
            or payload.get("summary")
            or payload.get("text")
            or ""
        ).lower()
    return f"{loud_getattr(event, 'type', '')} {text}".lower()


def _event_touches(event: Any, npc_id: str) -> bool:
    return (
        loud_getattr(event, "source", "") == npc_id
        or loud_getattr(event, "target_id", "") == npc_id
    )


def _find_solitary_desire(npc: Dict[str, Any], tick: int) -> Optional[Dict[str, Any]]:
    """Устоявшееся желание-основание: маркер уединения в идентификации желания
    + возраст >= порога + живая Urgency. Возвращает dict желания (Desire.to_dict)."""
    desires = npc.get("desires")
    if not isinstance(desires, list):
        return None
    for d in desires:
        if not isinstance(d, dict):
            continue
        identity = " ".join(
            str(d.get(k, "") or "") for k in ("desire_id", "subject_class", "target_class")
        ).lower()
        if not _has_root(identity, _SOLITARY_ROOTS):
            continue
        born = int(d.get("born_tick", 0) or 0)
        if tick - born < GLC_MIN_DESIRE_AGE_TICKS:
            continue
        try:
            if float(d.get("urgency", 0.0)) <= 0.0:
                continue
        except (TypeError, ValueError) as _urg_err:
            # §1.2: нечитаемая urgency — желание пропускается с громкостью
            _loud_default(
                ("desire_urgency", d.get("desire_id", "?")),
                f"[SILENT-GATE] desire.urgency нечитаем ({_urg_err}) — желание пропущено (первое вхождение)",
            )
            continue
        if not d.get("provenance"):
            continue
        return d
    return None


def detect_life_commitment(
    npc: Dict[str, Any], phase_events: List[Any], tick: int
) -> Optional[CommitmentProposal]:
    """Pure-детектор (без мутаций): решение рождается только из жизни.

    Условия (все обязательны; ТЗ LIFE-1 §3.2):
      1. устоявшееся желание-основание (маркер уединения, возраст, urgency);
      2. НОВЫЙ факт тика: запись памяти этого тика или событие тика с маркером;
      3. устойчивость: >= GLC_MIN_SUPPORT_MEMORIES подкрепляющих записей
         (confidence >= порога) в памяти NPC;
      4. нет противоречащего (социального) факта среди новых.
    Активный GLC с тем же предикатом не даёт нового рождения (идемпотентность —
    на стороне apply: подкрепление).
    """
    npc_id = str(npc.get("npc_id") or npc.get("id") or "")
    if not npc_id:
        return None

    desire = _find_solitary_desire(npc, tick)
    if desire is None:
        return None

    raw_cache = npc.get("narrative_cache") or []
    supporting: list[Any] = []
    fresh_hits: list[Any] = []
    for mem in raw_cache:
        text = _mem_text(mem)
        if not _has_root(text, _SOLITARY_ROOTS):
            continue
        if _mem_confidence(mem) < GLC_MIN_SUPPORT_CONFIDENCE:
            continue
        supporting.append(mem)
        if _mem_tick(mem) == tick:
            fresh_hits.append(mem)

    # Новые факты тика: память этого тика ИЛИ событие тика по этому NPC
    event_hits = [
        e
        for e in (phase_events or [])
        if _event_touches(e, npc_id) and _has_root(_event_text(e), _SOLITARY_ROOTS)
    ]
    if not fresh_hits and not event_hits:
        return None  # NO-VACUUM: без новых фактов нет нового решения
    if len(supporting) < GLC_MIN_SUPPORT_MEMORIES and not event_hits:
        return None  # единичный эпизод — не образ жизни

    # Противоречащий факт тика (социальная активность) блокирует рождение
    social_events = [
        e
        for e in (phase_events or [])
        if _event_touches(e, npc_id) and _has_root(_event_text(e), _SOCIAL_ROOTS)
    ]
    fresh_social = [
        mem
        for mem in (npc.get("narrative_cache") or [])
        if _mem_tick(mem) == tick and _has_root(_mem_text(mem), _SOCIAL_ROOTS)
    ]
    if social_events or fresh_social:
        return None

    # Паспорт: наследуем цепь желания + ссылка на триггер-факт (L-M1)
    provenance = tuple(ProvenanceEntry.from_dict(p) for p in desire.get("provenance", []))
    trigger_source = f"desire:{desire.get('desire_id', '')}"
    if event_hits:
        trigger_source = f"event:{loud_getattr(event_hits[0], 'type', '')}:{tick}"
    elif fresh_hits:
        trigger_source = f"memory:{_mem_text(fresh_hits[0])[:40]}:{tick}"
    provenance = provenance + (
        ProvenanceEntry(source=DesireSource.LEARNED, weight=1.0, origin_ref=trigger_source),
    )

    trigger = f"supporting={len(supporting)}, fresh_mem={len(fresh_hits)}, events={len(event_hits)}"
    return CommitmentProposal(
        npc_id=npc_id,
        predicate="SOLITARY_LIFE",
        tick=int(tick),
        provenance=provenance,
        trigger=trigger,
    )


def _active_glc_index(commitments: List[Dict[str, Any]], predicate: str) -> Optional[int]:
    for i, c in enumerate(commitments):
        if (
            isinstance(c, dict)
            and c.get("predicate") == predicate
            and c.get("state", "ACTIVE") == "ACTIVE"
        ):
            return i
    return None


def apply_commitment_proposal(npc: Dict[str, Any], proposal: CommitmentProposal) -> Optional[str]:
    """Применение решения: создание GLC или подкрепление существующего.
    Единственный писатель npc["commitments"] в рантайме (D-2). Возвращает
    life_commitment_id или None (если применить не удалось — с логом)."""
    commitments = npc.get("commitments")
    if not isinstance(commitments, list):
        if commitments is not None:
            logger.warning(
                "[COMMITMENT] %s: commitments не list (%s) — пересоздаю",
                proposal.npc_id,
                type(commitments).__name__,
            )
        commitments = []
        npc["commitments"] = commitments

    idx = _active_glc_index(commitments, proposal.predicate)
    if idx is not None:
        existing = GlobalLifeCommitment.from_dict(commitments[idx])
        refreshed = existing.with_reinforcement(proposal.tick)
        commitments[idx] = refreshed.to_dict()
        logger.debug(
            "[COMMITMENT] %s: %s подкреплён (tick=%s)",
            proposal.npc_id,
            proposal.predicate,
            proposal.tick,
        )
        return refreshed.life_commitment_id

    ordinal = 1 + sum(
        1 for c in commitments if isinstance(c, dict) and c.get("predicate") == proposal.predicate
    )
    glc = GlobalLifeCommitment(
        life_commitment_id=build_glc_id(proposal.tick, proposal.npc_id, proposal.predicate, ordinal),
        npc_id=proposal.npc_id,
        predicate=proposal.predicate,
        state=LifeCommitmentState.ACTIVE,
        born_tick=proposal.tick,
        last_reinforced_tick=proposal.tick,
        provenance=proposal.provenance,
    )
    commitments.append(glc.to_dict())
    # Наблюдаемость рождения (MOT-L7: тишина запрещена); событие в шину — LIFE-3
    logger.info(
        "[COMMITMENT] %s: SOLVED-IN %s born (%s) id=%s",
        proposal.npc_id,
        proposal.predicate,
        proposal.trigger,
        glc.life_commitment_id,
    )
    return glc.life_commitment_id


# SOLITARY_LIFE: какие интенты угнетаются весом слова (v0 — консервативно:
# только «общение ради общения»; warn/help/intimidate/report не трогаем —
# защита/сообщение не нарушают уединение; расширение = калибровка).
# Ключи = Intent.value (НИЖНИЙ регистр — ключи scоров; урок пробника Этапа 3)
_SOLITARY_SUPPRESSED_INTENTS: tuple[str, ...] = (
    "talk",
    "trade",
    "offer_job",
    "request_service",
    "spread_rumor",
    "call_for_help",
    "approach",
)
# Вес слова (CALIBRATION_CANDIDATE; давление, не приказ — §26.1)
GLC_SOLITARY_SOCIAL_PENALTY = -0.4


def commitment_utility_modifiers(npc: Dict[str, Any]) -> Optional[Dict[str, float]]:
    """Читатель GLC (Этап 3): активные решения деформируют utility через
    Modifier Contract (ADR-O-355: аддитивно, изолированно; давление, не приказ).
    OFF = None (байт-идентичный no-op). Битые записи — лог + skip (L4)."""
    if not life_commitments_enabled():
        return None
    commitments = npc.get("commitments")
    if not isinstance(commitments, list):
        return None
    mods: Dict[str, float] = {}
    from app.domain.life_commitment import LifeCommitmentState

    for c in commitments:
        if not isinstance(c, dict):
            continue
        try:
            glc = GlobalLifeCommitment.from_dict(c)
        except (ValueError, KeyError, TypeError) as glc_err:
            _loud_default(
                ("glc_read", str(c.get("life_commitment_id", "?"))),
                f"[SILENT-GATE] commitment-запись невалидна ({glc_err}) — пропущена (первое вхождение)",
            )
            continue
        if glc.state is not LifeCommitmentState.ACTIVE:
            continue
        if glc.predicate == "SOLITARY_LIFE":
            for intent in _SOLITARY_SUPPRESSED_INTENTS:
                mods[intent] = round(mods.get(intent, 0.0) + GLC_SOLITARY_SOCIAL_PENALTY, 4)
    return mods or None


def apply_life_contradiction(npc: Dict[str, Any], predicate: str, tick: int) -> bool:
    """Противоречащее событие по активному GLC: счётчик +1, решение продолжает
    действовать (не гасим). Возвращает True, если активный GLC найден."""
    commitments = npc.get("commitments")
    if not isinstance(commitments, list):
        return False
    idx = _active_glc_index(commitments, predicate)
    if idx is None:
        return False
    existing = GlobalLifeCommitment.from_dict(commitments[idx])
    strained = existing.with_contradiction(tick)
    commitments[idx] = strained.to_dict()
    logger.debug(
        "[COMMITMENT] %s: %s противоречие #%d (решение держится)",
        npc.get("npc_id") or npc.get("id"),
        predicate,
        strained.contradiction_count,
    )
    return True


def run_commitment_formation_guarded(*, ctx: Any, orchestrator: Any = None) -> None:
    """Guarded-обвязка Фазы 9 (паттерн conclusion_runtime: default OFF = no-op;
    ошибка резолвера — лог, не падение тика, D5). Читает только факты тика;
    единственная запись — npc["commitments"] через apply_commitment_proposal."""
    if not life_commitments_enabled():
        return
    try:
        npcs = list(loud_getattr(ctx, "all_npcs_raw", None) or loud_getattr(ctx, "npc_states", None) or [])
        events = list(loud_getattr(ctx, "phase_2_events", None) or [])
        tick = int(loud_getattr(ctx, "tick_number", 0) or 0)
        for npc in npcs:
            if not isinstance(npc, dict):
                continue  # NPCState-объекты в v0 не обслуживаются (носитель — dict)
            proposal = detect_life_commitment(npc, events, tick)
            if proposal is None:
                continue
            from app.services.npc.commitment_gate import validate_proposal

            validate_proposal(proposal)
            apply_commitment_proposal(npc, proposal)
    except Exception as exc:  # noqa: ENIGMA001 — деградация канала, не тика (D5)
        logger.warning("[COMMITMENT] formation failed (no-op): %s", exc)
