"""
path: /project/backend/app/services/npc/commitment_resolver.py
Назначение: LIFE-1 Этап 2 (ADR-O-457) — рождение/подкрепление GLC из прожитой
    жизни. УНИВЕРСАЛЬНО (вердикт Мастера 2026-12-24): решение рождается из
    ЛЮБОГО желания NPC — без перечня тем. Условия (все обязательны):
    (1) желание устоялось: urgency>0, возраст >= GLC_MIN_DESIRE_AGE_TICKS,
        provenance непуст;
    (2) подкрепление жизнью: >= GLC_MIN_SUPPORT_MEMORIES фактов, связанных с
        желанием (тег desire:<desire_id> / subject_class в tags записи ИЛИ
        пересечение основ слов summary с лексиконом цели);
    (3) НОВЫЙ факт тика (NO-VACUUM): fresh-запись памяти тика с маркером
        желания ИЛИ событие тика, связанное с желанием;
    (4) нет противоречащего факта тика: avoid (известный профиль класса) —
        событие подавляемого домена по NPC (социальное действие: структура
        мира — типы событий, не леммы текста); approach — fresh-факт тика,
        подкрепляющий ДРУГОЕ желание с urgency выше (жизнь пошла в более
        сильную сторону).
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
import re
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

from app.core.loud_getattr import loud_getattr
from app.domain.desire import DesireSource, ProvenanceEntry
from app.domain.life_commitment import (
    GlobalLifeCommitment,
    LifeCommitmentState,
    LifeStance,
    build_glc_id,
    glc_profile_for,
)

logger = logging.getLogger(__name__)

_ENV_FLAG = "LIFE_COMMITMENTS_ENABLED"

# CALIBRATION_CANDIDATE (ТЗ LIFE-1 §3.2; не магические числа в телах)
GLC_MIN_DESIRE_AGE_TICKS = 10  # желание «устоялось»: возраст >= порога
GLC_MIN_SUPPORT_MEMORIES = 2  # устойчивость: >= 2 фактов жизни по желанию
GLC_MIN_SUPPORT_CONFIDENCE = 0.5  # существующее поле confidence, без новых шкал

# Основы слов факта (прецедент FIX-K13: падежи ломали поиск — основы [:5])
_RE_WORD = re.compile(r"[а-яёa-z0-9]{4,}")
_LEXICON_MAX_WORDS = 8
_DESIRE_TAG_PREFIX = "desire:"

# Подавляемый домен для avoid-решений с известным профилем: событие тика
# «социального действия» по NPC — структура мира (типы событий), не леммы.
_SOCIAL_EVENT_TYPES: frozenset = frozenset(
    {"npc_spoke", "social_action", "dialogue_line", "player_spoke", "dialogue"}
)


def life_commitments_enabled() -> bool:
    """Env-флаг LIFE_COMMITMENTS_ENABLED (default OFF = полный no-op,
    INV-GLC-NOOP; прецедент bc1_enabled). Включение — авто-активация §3.2.1
    ТЗ LIFE-1 (без ручной команды Мастера; по COV-0-протоколу)."""
    return os.environ.get(_ENV_FLAG, "").strip().lower() in ("1", "true", "yes", "on")


@dataclass(frozen=True)
class CommitmentProposal:
    """Предложение рождённого решения (transient; гейт валидирует форму,
    резолвер пишет). provenance — паспорт: цепь желания-основания + ссылка
    на триггер-факт тика. effect — utility-дельты из профиля класса
    (пусто — биография без веса)."""

    npc_id: str
    focus: str
    stance: str
    tick: int
    goal_lexicon: Tuple[str, ...]
    effect: Tuple[Tuple[str, float], ...]
    provenance: Tuple[ProvenanceEntry, ...]
    trigger: str  # след триггера (лог; не промпт)


def _field(obj: Any, key: str, default: Any = None) -> Any:
    """Dual-access: dict.get или loud_getattr (narrative_cache содержит и
    dict-сиды, и EventMemory-объекты — прецедент scene_outcome_builder)."""
    if isinstance(obj, dict):
        return obj.get(key, default)
    return loud_getattr(obj, key, default)


_LOUD_DEFAULT_SEEN: set = set()


def _loud_default(key: tuple, message: str) -> None:
    """Лог первого вхождения дефолта (§1.2: дефолт — валидное состояние,
    но не молча)."""
    if key not in _LOUD_DEFAULT_SEEN:
        _LOUD_DEFAULT_SEEN.add(key)
        logger.warning("[SILENT-GATE] %s", message)


def _mem_tick(mem: Any) -> int:
    try:
        return int(_field(mem, "tick", 0) or 0)
    except (TypeError, ValueError) as exc:
        _loud_default(("mem_tick", type(mem).__name__), f"[SILENT-GATE] memory.tick нечитаем ({exc}) — взят 0")
        return 0


def _mem_confidence(mem: Any) -> float:
    try:
        return float(_field(mem, "confidence", 1.0))
    except (TypeError, ValueError) as exc:
        _loud_default(("mem_confidence", type(mem).__name__), f"[SILENT-GATE] memory.confidence нечитаем ({exc}) — взят 0.0")
        return 0.0


def _text_stems(text: str) -> frozenset:
    words = _RE_WORD.findall((text or "").lower())
    return frozenset(w[:5] for w in words if len(w) >= 4)


def _mem_tags(mem: Any) -> frozenset:
    raw = _field(mem, "tags", ()) or ()
    if isinstance(raw, str):
        raw = (raw,)
    return frozenset(str(t) for t in raw)


def _desire_tokens(d: Dict[str, Any]) -> Tuple[frozenset, frozenset]:
    """Маркеры связи факта жизни с желанием (универсально, без тем):
    тег desire:<id> (сидер канона), subject_class-тег и лексикон цели."""
    desire_id = str(d.get("desire_id", "") or "")
    subject = str(d.get("subject_class", "") or "").strip().lower()
    tags = frozenset({f"{_DESIRE_TAG_PREFIX}{desire_id}", subject}) - {"", _DESIRE_TAG_PREFIX}
    lexicon = frozenset(str(w).lower() for w in (d.get("goal_lexicon") or ())) | _text_stems(subject)
    return tags, lexicon


def _fact_matches(mem: Any, tags: frozenset, lexicon: frozenset) -> bool:
    """Факт жизни связан с желанием: тег желания в tags записи (жёсткая
    связь, приоритет) ИЛИ пересечение основ слов summary с лексиконом цели."""
    if _mem_tags(mem) & tags:
        return True
    if lexicon and (_text_stems(str(_field(mem, "summary", "") or "")) & lexicon):
        return True
    return False


def _event_text(event: Any) -> str:
    payload = loud_getattr(event, "payload", None) or {}
    text = ""
    if isinstance(payload, dict):
        text = str(payload.get("content") or payload.get("summary") or payload.get("text") or "")
    return f"{loud_getattr(event, 'type', '')} {text}".lower()


def _event_touches(event: Any, npc_id: str) -> bool:
    return (
        loud_getattr(event, "source", "") == npc_id
        or loud_getattr(event, "target_id", "") == npc_id
    )


def _event_matches(event: Any, tags: frozenset, lexicon: frozenset) -> bool:
    payload = loud_getattr(event, "payload", None) or {}
    if isinstance(payload, dict):
        raw_tags = payload.get("tags") or ()
        if isinstance(raw_tags, str):
            raw_tags = (raw_tags,)
        if frozenset(str(t) for t in raw_tags) & tags:
            return True
    return bool(lexicon) and bool(_text_stems(_event_text(event)) & lexicon)


def _desire_is_settled(d: Dict[str, Any], tick: int) -> bool:
    """Устоявшееся желание-основание: живая urgency, возраст >= порога,
    происхождение непусто. Универсально — ЛЮБОЙ класс (вердикт Мастера)."""
    if not isinstance(d, dict) or not d.get("provenance"):
        return False
    try:
        if float(d.get("urgency", 0.0) or 0.0) <= 0.0:
            return False
    except (TypeError, ValueError) as exc:
        _loud_default(
            ("desire_urgency", d.get("desire_id", "?")),
            f"[SILENT-GATE] desire.urgency нечитаем ({exc}) — желание пропущено",
        )
        return False
    born = int(d.get("born_tick", 0) or 0)
    return (tick - born) >= GLC_MIN_DESIRE_AGE_TICKS


def _contradiction_in_tick(
    npc: Dict[str, Any],
    phase_events: List[Any],
    desire: Dict[str, Any],
    tick: int,
    npc_id: str,
) -> bool:
    """Противоречащий факт ТИКА (универсально, без тем):
    - avoid (известный профиль класса): событие тика подавляемого домена
      (социальное действие по NPC — структура мира, не леммы текста);
    - approach: fresh-факт тика, подкрепляющий ДРУГОЕ желание с urgency
      выше (жизнь тика пошла в сторону более сильного желания)."""
    focus = str(desire.get("subject_class", "") or "").strip().lower()
    stance = str((glc_profile_for(focus) or {}).get("stance", "approach"))
    if stance == "avoid":
        for e in (phase_events or []):
            if _event_touches(e, npc_id) and str(loud_getattr(e, "type", "") or "").lower() in _SOCIAL_EVENT_TYPES:
                return True
        return False
    cache = npc.get("narrative_cache") or []
    own_urgency = float(desire.get("urgency", 0.0) or 0.0)
    for other in (npc.get("desires") or []):
        if not isinstance(other, dict) or other is desire:
            continue
        try:
            other_urgency = float(other.get("urgency", 0.0) or 0.0)
        except (TypeError, ValueError):
            # Громкий skip (L4): нечисловая urgency в desire - аномалия данных;
            # поведение прежнее (пропуск в проверке противоречия), но факт наблюдаем.
            logger.warning(
                "[GLC] desire с нечисловой urgency пропущен в проверке противоречия: npc=%r desire=%r",
                npc.get("npc_id"), other.get("id"),
            )
            continue
        if other_urgency <= own_urgency:
            continue
        other_tags, other_lex = _desire_tokens(other)
        for m in cache:
            if _mem_tick(m) == tick and _fact_matches(m, other_tags, other_lex):
                return True
    return False


def detect_life_commitment(
    npc: Dict[str, Any], phase_events: List[Any], tick: int
) -> Optional[CommitmentProposal]:
    """Pure-детектор: решение рождается только из жизни (NO-VACUUM).
    Универсально: ЛЮБОЕ устоявшееся желание + факты жизни в его направлении
    + новый факт тика + нет противоречащего факта тика (§3.2 п.3)."""
    npc_id = str(npc.get("npc_id") or npc.get("id") or "")
    if not npc_id:
        return None

    cache = npc.get("narrative_cache") or []
    for desire in (npc.get("desires") or []):
        if not _desire_is_settled(desire, tick):
            continue
        tags, lexicon = _desire_tokens(desire)
        supporting = [
            m
            for m in cache
            if _mem_confidence(m) >= GLC_MIN_SUPPORT_CONFIDENCE and _fact_matches(m, tags, lexicon)
        ]
        fresh_hits = [m for m in supporting if _mem_tick(m) == tick]
        event_hits = [
            e
            for e in (phase_events or [])
            if _event_touches(e, npc_id) and _event_matches(e, tags, lexicon)
        ]
        if not fresh_hits and not event_hits:
            continue  # NO-VACUUM: без новых фактов тика нет нового решения
        if len(supporting) < GLC_MIN_SUPPORT_MEMORIES and not event_hits:
            continue  # единичный эпизод — не образ жизни
        if _contradiction_in_tick(npc, phase_events, desire, tick, npc_id):
            continue  # жизнь тика противоречит направлению — решения нет

        focus = str(desire.get("subject_class", "") or "").strip()
        profile = glc_profile_for(focus)
        stance = str((profile or {}).get("stance", "approach"))
        effect_raw = (profile or {}).get("effect", {}) or {}
        effect = tuple(sorted((str(k), float(v)) for k, v in effect_raw.items()))
        provenance = tuple(ProvenanceEntry.from_dict(p) for p in desire.get("provenance", []))
        trigger_source = f"desire:{desire.get('desire_id', '')}"
        if event_hits:
            trigger_source = f"event:{loud_getattr(event_hits[0], 'type', '')}:{tick}"
        elif fresh_hits:
            trigger_source = f"memory:{str(_field(fresh_hits[0], 'summary', '') or '')[:40]}:{tick}"
        provenance = provenance + (
            ProvenanceEntry(source=DesireSource.LEARNED, weight=1.0, origin_ref=trigger_source),
        )
        trigger = f"supporting={len(supporting)}, fresh_mem={len(fresh_hits)}, events={len(event_hits)}"
        return CommitmentProposal(
            npc_id=npc_id,
            focus=focus,
            stance=stance,
            tick=int(tick),
            goal_lexicon=tuple(sorted(lexicon))[:_LEXICON_MAX_WORDS],
            effect=effect,
            provenance=provenance,
            trigger=trigger,
        )
    return None


def _active_glc_index(commitments: List[Dict[str, Any]], focus: str) -> Optional[int]:
    for i, c in enumerate(commitments):
        if (
            isinstance(c, dict)
            and c.get("focus") == focus
            and c.get("state", "ACTIVE") == "ACTIVE"
        ):
            return i
    return None


def apply_commitment_proposal(npc: Dict[str, Any], proposal: CommitmentProposal) -> Optional[str]:
    """Применение решения: создание GLC или подкрепление активного с тем же
    фокусом. Единственный писатель npc["commitments"] в рантайме (D-2).
    Возвращает life_commitment_id или None (не удалось — с логом)."""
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

    idx = _active_glc_index(commitments, proposal.focus)
    if idx is not None:
        existing = GlobalLifeCommitment.from_dict(commitments[idx])
        refreshed = existing.with_reinforcement(proposal.tick)
        commitments[idx] = refreshed.to_dict()
        logger.debug(
            "[COMMITMENT] %s: %s подкреплён (tick=%s)",
            proposal.npc_id,
            proposal.focus,
            proposal.tick,
        )
        return refreshed.life_commitment_id

    ordinal = 1 + sum(
        1 for c in commitments if isinstance(c, dict) and c.get("focus") == proposal.focus
    )
    glc = GlobalLifeCommitment(
        life_commitment_id=build_glc_id(proposal.tick, proposal.npc_id, proposal.focus, ordinal),
        npc_id=proposal.npc_id,
        focus=proposal.focus,
        stance=LifeStance(proposal.stance),
        state=LifeCommitmentState.ACTIVE,
        born_tick=proposal.tick,
        last_reinforced_tick=proposal.tick,
        goal_lexicon=proposal.goal_lexicon,
        effect=proposal.effect,
        provenance=proposal.provenance,
    )
    commitments.append(glc.to_dict())
    # Наблюдаемость рождения (MOT-L7: тишина запрещена); событие в шину — LIFE-3
    logger.info(
        "[COMMITMENT] %s: %s (%s) born (%s) id=%s",
        proposal.npc_id,
        proposal.focus,
        proposal.stance,
        proposal.trigger,
        glc.life_commitment_id,
    )
    return glc.life_commitment_id


def commitment_utility_modifiers(npc: Dict[str, Any]) -> Optional[Dict[str, float]]:
    """Читатель GLC: активные решения деформируют utility по СВОИМ effect-
    дельтам (вычислены при рождении из профиля класса; GLC без эффекта —
    биография без веса, честный no-op). OFF = None (байт-идентичный no-op).
    Битые записи — лог + skip (L4)."""
    if not life_commitments_enabled():
        return None
    commitments = npc.get("commitments")
    if not isinstance(commitments, list):
        return None
    mods: Dict[str, float] = {}
    for c in commitments:
        if not isinstance(c, dict):
            continue
        try:
            glc = GlobalLifeCommitment.from_dict(c)
        except (ValueError, KeyError, TypeError) as glc_err:
            _loud_default(
                ("glc_read", str(c.get("life_commitment_id", "?"))),
                f"[SILENT-GATE] commitment-запись невалидна ({glc_err}) — пропущена",
            )
            continue
        if glc.state is not LifeCommitmentState.ACTIVE:
            continue
        for intent, delta in glc.effect:
            mods[intent] = round(mods.get(intent, 0.0) + float(delta), 4)
    return mods or None


def apply_life_contradiction(npc: Dict[str, Any], focus: str, tick: int) -> bool:
    """Противоречащее событие по активному GLC (фокус = класс цели):
    счётчик +1, решение продолжает действовать (не гасим). Возвращает True,
    если активный GLC найден."""
    commitments = npc.get("commitments")
    if not isinstance(commitments, list):
        return False
    idx = _active_glc_index(commitments, focus)
    if idx is None:
        return False
    existing = GlobalLifeCommitment.from_dict(commitments[idx])
    strained = existing.with_contradiction(tick)
    commitments[idx] = strained.to_dict()
    logger.debug(
        "[COMMITMENT] %s: %s противоречие #%d (решение держится)",
        npc.get("npc_id") or npc.get("id"),
        focus,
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
