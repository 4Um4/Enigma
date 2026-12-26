"""path: backend/app/services/chronicle/chronicle_seeder.py
Назначение: CCH-4 / ADR-O-423 — сеялка хроники: чистый транслятор канона
            ChronicleDocument → seed стартового состояния ДО первого тика.
            НИЧЕГО не пишет сама: возвращает структуры; единственный
            применяющий — npc_loader (легален во всех цензусах —
            ADR-O-380 / NPCState._ALLOWED_WRITERS; расширений НЕ требуется).
            Гейт «новая игра» открывает загрузчик (L2 пуста везде).
Зависимости: app.core.config, app.domain.chronicle, app.services.chronicle
             .{age_math, chronicle_store}, app.models.npc_state,
             app.models.npc.beliefs (ленивые внутри функций), stdlib
Основные сущности: SeederError, canonical_chronicles, canonical_chronicle,
                   build_seed_memories, build_seed_knowledge,
                   build_seed_relationships, build_seed_imprints,
                   build_seed_beliefs, build_full_seed, SEED_* (CALIBRATION_CANDIDATE)"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Set, Tuple, cast

from app.core.config import BASE_DIR
from app.domain.chronicle import (
    KP_CERTAINTY,
    KP_EVENT_REF,
    KP_KNOWER,
    KP_LEARNED_AGE,
    ChronicleDocument,
    ChronicleEntry,
    EntityRefKind,
    EntryKind,
    EntryProvenance,
)
from app.services.chronicle.age_math import (
    SENTINEL_DAY,
    day_offset,
    historical_event_seconds,
)

logger = logging.getLogger(__name__)

# ── Ключи payload-схем kind (§12.1: ключи — константы, не строки) ────────────

_PL_SUMMARY: str = "summary"
_PL_VALENCE: str = "valence"
_PL_EFFECT_KIND: str = "effect_kind"
_PL_TRIGGERS: str = "triggers"  # авторская пометка триггеров trauma (CCH-4)
_PL_BELIEF_TYPE: str = "belief_type"  # авторская пометка типа убеждения
_PL_IS_RECURRING: str = "is_recurring"  # S380: маркер повторяемости EVENT (REPEAT-якорь)

# ── Seed-константы (CALIBRATION_CANDIDATE — ТЗ CCH-01 §11, риск №4) ─────────

SEED_EVENT_IMPORTANCE: float = 0.6  # ТЗ §7.4: «по умолчанию 0.6»
SEED_TRAUMA_EVENT_IMPORTANCE: float = 0.9  # ТЗ §7.4: «для травм ≥0.9»
SEED_DECAY_RATE: float = 0.001  # прецедент _convert_origin_events
SEED_DECAY_RATE_RECURRING: float = 0.0005  # S380: повторяющиеся события забываются медленнее (CALIBRATION_CANDIDATE)
SEED_TRUST_NEGATIVE: float = -40.0  # valence=negative (словарь nature
SEED_FEAR_NEGATIVE: float = 60.0  # F5: fear для negative valence + nature=страх/вражда/зависимость
SEED_TRUST_POSITIVE: float = 30.0  #  НЕ закрыт — калибровка CCH-6)
SEED_TRAUMA_PAIN: float = 0.7
SEED_TRAUMA_FEAR: float = 0.5
SEED_TRAUMA_HUMILIATION: float = 0.3
SEED_TRAUMA_TRUST_SHIFT: float = -0.2
SEED_TRAUMA_REINFORCEMENT: float = 0.3
SEED_BELIEF_VALUE: float = 0.7
SEED_BELIEF_CONFIDENCE: float = 0.8


class SeederError(ValueError):
    """Fail-loud нарушение канона при посеве (запреты 3/4 ADR-O-420)."""


# ── Канон: чтение с mtime-кэшем (загрузчик зовётся несколько раз за тик) ─────

_cache: Dict[str, Any] = {"dir_mtime": None, "docs": {}}


def _canon_dir() -> Any:
    # Зеркало routes_chronicle._get_store (один путь, два читателя —
    # комментарий-парный якорь routes_chronicle:38; api→services запрещён).
    return BASE_DIR / "config" / "npc" / "chronicles"


def _store() -> Any:
    from app.services.chronicle.chronicle_store import ChronicleStore

    return ChronicleStore(canonical_dir=_canon_dir(), drafts_root=BASE_DIR / "saves")


def canonical_chronicles() -> Dict[str, ChronicleDocument]:
    """Все каноны. Кэш процесса с инвалидацией по mtime каталога: mtime НЕ
    входит в данные seed (T-CCH-05 не нарушен) — только решает, перечитать
    ли. Битый канон = fail-loud валидатора store (L4)."""
    try:
        mtime = _canon_dir().stat().st_mtime
    except OSError:
        # L4: отказ наблюдаем. Папки канона нет = канонов нет = legacy-путь
        # (легальная деградация, но не молчаливая). debug: idle зовёт
        # загрузчик несколько раз за тик — warning вечно спамил бы.
        logger.debug("[CCH_SEED] канон-папка отсутствует — seed выключен")
        return {}
    if _cache["dir_mtime"] != mtime or not _cache["docs"]:
        docs: Dict[str, ChronicleDocument] = {}
        for p in sorted(_canon_dir().glob("*.json")):
            doc = _store().load_canonical(p.stem)
            if doc is not None:
                docs[p.stem] = doc
        _cache["docs"] = docs
        _cache["dir_mtime"] = mtime
        logger.info(f"[CCH_SEED] канон перечитан: {len(docs)} хроник")
    return cast(Dict[str, ChronicleDocument], _cache["docs"])


def canonical_chronicle(npc_id: str) -> Optional[ChronicleDocument]:
    return canonical_chronicles().get(npc_id)


# ── Внутренние трансляции ────────────────────────────────────────────────────

_AUTHOR_OK = (EntryProvenance.AUTHOR_CONFIRMED, EntryProvenance.AUTHOR_AUTHORED)


def _author_entries(doc: ChronicleDocument) -> Tuple[ChronicleEntry, ...]:
    """Только канон-записи. LLM_DRAFT не сеется никогда (запрет 1)."""
    return tuple(e for e in doc.entries if e.provenance in _AUTHOR_OK)


def _day_from_age(age: Optional[int], start_age: Optional[int], label: str, *, strict: bool) -> int:
    """Возраст → день от старта (чистая math age_math: birth_epoch
    сокращается → (age − start) × 365). strict=True — собственная хроника:
    якорь без game_start_age = отказ; событие в будущем = отказ (память о
    будущем = порча данных)."""
    if age is None:
        return SENTINEL_DAY
    if start_age is None:
        if strict:
            raise SeederError(f"{label}: возраст-якорь {age} без game_start_age")
        logger.warning(f"[CCH_SEED] {label}: возраст узнавания без game_start_age — {SENTINEL_DAY}")
        return SENTINEL_DAY
    day = day_offset(historical_event_seconds(age, 0), historical_event_seconds(start_age, 0))
    if day > 0:
        raise SeederError(f"{label}: событие в будущем ({age} лет > старт {start_age})")
    return day


def _resolved_npc_id(ref: Any) -> Optional[str]:
    if ref is not None and ref.ref_kind is EntityRefKind.RESOLVED:
        npc_id: Optional[str] = ref.npc_id
        return npc_id
    return None


def _trauma_linked_event_ids(doc: ChronicleDocument) -> Set[str]:
    """EVENT, на которые ссылается trauma-EFFECT → важность ≥0.9 (ТЗ §7.4)."""
    out: Set[str] = set()
    for e in _author_entries(doc):
        if e.kind is EntryKind.EFFECT and e.payload.get(_PL_EFFECT_KIND) == "trauma":
            out.update(c.origin_ref for c in e.causes if c.origin_ref)
    return out


# ── Публичные посевы ─────────────────────────────────────────────────────────


def build_seed_memories(npc_id: str, doc: ChronicleDocument) -> Tuple[Any, ...]:
    """EVENT канона → EventMemory(day<0). Происхождение — тег chronicle:<id>
    (запрет 3 закрыт конструктивно: каждый факт несёт ссылку на запись)."""
    from app.models.npc_state import EventMemory

    start = doc.game_start_age
    anchors = sum(1 for e in _author_entries(doc) if e.historical_age is not None)
    if anchors and start is None:
        raise SeederError(f"{doc.chronicle_id}: {anchors} возраст-якорей без game_start_age")
    trauma_ids = _trauma_linked_event_ids(doc)
    result = []
    for e in _author_entries(doc):
        if e.kind is not EntryKind.EVENT:
            continue
        day = _day_from_age(e.historical_age, start, f"{doc.chronicle_id}:{e.entry_id}", strict=True)
        result.append(
            EventMemory(
                event_type="origin",
                target_id=_resolved_npc_id(e.object_id) or "",
                emotion_tag="neutral",
                day=day,
                importance=(SEED_TRAUMA_EVENT_IMPORTANCE if e.entry_id in trauma_ids else SEED_EVENT_IMPORTANCE),
                clarity=1.0,
                confidence=1.0,
                # S380: повторяющиеся события (is_recurring=True в payload) —
                # пониженный decay_rate. Семантика REPEAT-якоря доходит до памяти.
                decay_rate=(
                    SEED_DECAY_RATE_RECURRING if bool(e.payload.get(_PL_IS_RECURRING, False)) else SEED_DECAY_RATE
                ),
                summary=str(e.payload.get(_PL_SUMMARY, "")),
                npc_id=npc_id,
                tags=(f"chronicle:{e.entry_id}",),
                is_secret=False,
                known_by=(),
                hidden_from=(),
                accessibility=1.0,
                # 4.3/этап-7 (словарь provenance): канон-событие — legacy.
                provenance="legacy",
                secret_id=None,
            )
        )
    logger.info(f"[CCH_SEED] {npc_id}: memories={len(result)}")
    # Л2 (п.4, подшаг 1): проекция памяти авторских желаний и фантазий.
    # DESIRE_SEED → event_type='desire' (давление+рассказ), FANTASY_SEED →
    # 'fantasy' (только рассказ, без поведенческого носителя — вердикт Ж-4).
    # ADR-O-457: универсальная связь «факт жизни ↔ желание» — тег
    # desire:<stable_id>; резолвер решений находит подкрепление желания
    # по тегу, без перечня тем.
    from app.domain.desire import Desire as _Desire

    for e in _author_entries(doc):
        if e.kind is EntryKind.DESIRE_SEED:
            _etype = "desire"
        elif e.kind is EntryKind.FANTASY_SEED:
            _etype = "fantasy"
        else:
            continue
        try:
            _d_day = _day_from_age(
                e.historical_age,
                doc.game_start_age,
                f"{doc.chronicle_id}:{e.entry_id}",
                strict=True,
            )
        except SeederError:
            _d_day = SENTINEL_DAY
        _sub = str((e.payload or {}).get("subject_class") or "").strip()
        _tags = (_etype,) + ((f"desire:{_Desire.stable_id(_sub)}",) if _sub else ())
        result.append(
            EventMemory(
                event_type=_etype,
                target_id="",
                emotion_tag="neutral",
                day=_d_day,
                importance=0.7 if _etype == "desire" else 0.5,
                summary=str((e.payload or {}).get("summary") or ""),
                npc_id=npc_id,
                tags=_tags,
                provenance="chronicle",
            )
        )
    return tuple(result)


def build_seed_knowledge(npc_id: str, docs_by_npc: Dict[str, ChronicleDocument]) -> Tuple[Any, ...]:
    """KNOWLEDGE_LINK (из ВСЕХ канонов, где knower == npc_id) → EventMemory,
    датированная возрастом УЗНАВАНИЯ (ось знания ≠ ось события — П4 ТЗ).
    Кого в знающих нет — записи не получает (изоляция, T-CCH-06).
    Секрет скрыт от игрока (hidden_from=('player',) — прецедент
    _seed_canon_secret_memories:616; запрет телепатии)."""
    from app.models.npc_state import EventMemory

    result = []
    for _src_id, doc in docs_by_npc.items():
        by_id = {e.entry_id: e for e in doc.entries}
        for e in _author_entries(doc):
            if e.kind is not EntryKind.KNOWLEDGE_LINK:
                continue
            knower = e.payload.get(KP_KNOWER)
            if not isinstance(knower, dict) or knower.get("ref_kind") != EntityRefKind.RESOLVED.value:
                continue  # массовка/пятно знание не сеют
            if knower.get("npc_id") != npc_id:
                continue
            ev = by_id.get(cast(str, e.payload.get(KP_EVENT_REF)))
            if ev is None or ev.provenance not in _AUTHOR_OK:
                logger.warning(f"[CCH_SEED] knowledge {e.entry_id}: источник не канон — пропущен")
                continue
            # Возраст узнавания — возраст ЗНАЮЩЕГО: конверсия относительно
            # ЕГО game_start_age (его хроника), НЕ владельца события.
            # Смешение чужих возрастов = порча оси времени (запрет 4).
            _k_doc = docs_by_npc.get(cast(str, knower.get("npc_id")))
            _k_start = None
            if _k_doc is not None:
                _k_start = _k_doc.game_start_age
            _k_day = _day_from_age(
                e.payload.get(KP_LEARNED_AGE), _k_start, f"{doc.chronicle_id}:{e.entry_id}", strict=False
            )
            if _k_day > 0:
                # Знание «из будущего» относительно знающего — странность
                # данных канона: не блокирует загрузку, но не сеется (L4).
                logger.warning(f"[CCH_SEED] knowledge {e.entry_id}: learned_age в будущем знающего — пропущен")
                continue
            result.append(
                EventMemory(
                    event_type="chronicle_knowledge",
                    target_id=_resolved_npc_id(ev.object_id) or "",
                    emotion_tag="neutral",
                    day=_k_day,
                    importance=SEED_EVENT_IMPORTANCE,
                    clarity=1.0,
                    confidence=float(e.payload.get(KP_CERTAINTY, 1.0)),
                    decay_rate=SEED_DECAY_RATE,
                    summary=f"Узнал(а): {ev.payload.get(_PL_SUMMARY, '')}",
                    npc_id=npc_id,
                    tags=(f"chronicle:{ev.entry_id}",),
                    is_secret=True,
                    known_by=(npc_id,),
                    hidden_from=("player",),
                    accessibility=1.0,
                    # 4.3/этап-7: знание из канона — legacy-происхождение.
                    provenance="legacy",
                    secret_id=None,
                )
            )
    if result:
        logger.info(f"[CCH_SEED] {npc_id}: knowledge={len(result)}")
    return tuple(result)


def build_seed_relationships(npc_id: str, doc: ChronicleDocument) -> Dict[str, Dict[str, Any]]:
    """RELATIONSHIP → enrichment-формат relationship_cache. Числа — только из
    знака valence (словарь nature не закрыт — CCH-6); chronicle_origin —
    происхождение скаляра (запрет 3; V2-подъёмник отфильтрует по
    _LEGACY_SCALARS — двойная защита). Неразрешённый адресат — громкий лог,
    не сеется, в каноне остаётся."""
    result: Dict[str, Dict[str, Any]] = {}
    # F5 (USL-2): target_hint fallback через roster — если object_id не резолвнут
    # (WhiteSpot), попробовать target_hint через CanonicalRegistry bridge (USL-1.5).
    # Биографические RELATIONSHIP о Tornin/Orm имеют target_hint="Торнин"/"Орм"
    # но object_id=WHITE_SPOT — без fallback seeder skip'ает их, biography не доходит.
    from app.services.input.intent_compressor import _resolve_npc_by_name

    # F5 (USL-2): fear для negative valence + nature=страх/вражда/зависимость.
    # Биографическое насилие (valence=negative, nature=вражда) должно транслироваться
    # в fear — иначе DecisionHub не видит угрозу от конкретного NPC.
    _FEAR_NATURES = frozenset({"страх", "вражда", "зависимость"})
    for e in _author_entries(doc):
        if e.kind is not EntryKind.RELATIONSHIP:
            continue
        tgt = _resolved_npc_id(e.object_id)
        if tgt is None:
            # F5 fallback: target_hint → roster (USL-1.5 CanonicalRegistry bridge)
            _hint = e.payload.get("target_hint", "")
            if _hint:
                tgt = _resolve_npc_by_name(_hint)
            if tgt is None:
                logger.warning(
                    f"[CCH_SEED] {npc_id}:{e.entry_id}: связь на неразрешённую сущность (hint={_hint!r}) — не сеется"
                )
                continue
        if tgt == npc_id:
            continue
        valence = e.payload.get(_PL_VALENCE)
        if valence == "negative":
            trust = SEED_TRUST_NEGATIVE
        elif valence == "positive":
            trust = SEED_TRUST_POSITIVE
        else:
            logger.warning(f"[CCH_SEED] {npc_id}:{e.entry_id}: valence='{valence}' без числа — не сеется")
            continue
        # F5: fear для negative valence + nature=страх/вражда/зависимость
        nature = e.payload.get("nature", "")
        fear = SEED_FEAR_NEGATIVE if (valence == "negative" and nature in _FEAR_NATURES) else 0.0
        # Канон = актуальный снимок (вердикт S336): перезапись village-статика
        # на уровне загрузки осознанна; работающая кампания защищена
        # V2 existing-RAM-wins + sanitizer sync (кэш в дикте эфемерен,
        # P1 ARCH FIX npc_state:1264 «НЕ восстанавливаем из персистенса»).
        result[tgt] = {"trust": trust, "fear": fear, "chronicle_origin": e.entry_id}
    if result:
        logger.info(f"[CCH_SEED] {npc_id}: relationships={sorted(result)}")
    return result


def build_seed_imprints(doc: ChronicleDocument) -> List[Dict[str, Any]]:
    """trauma-EFFECT → AffectiveImprint (decay_rate=0 — вечная, ТЗ FR-11.1)
    в ДИКТ-носитель (единственный, которым рантайм реально затухает:
    idle_services → decay_affective_imprints; второй носитель — известный
    долг CG-D-05, не расширяется). ТОЛЬКО поля AffectiveImprint: носитель
    восстанавливает объект как AffectiveImprint(**imp) — лишний ключ = краш.
    Происхождение травмы живёт в памяти-событии (тег chronicle:<id>) + лог.
    Триггеры — ТОЛЬКО авторская пометка payload['triggers']: нет пометки →
    импринт не создаётся, громкий лог (ничего не выдумываем)."""
    result: List[Dict[str, Any]] = []
    for e in _author_entries(doc):
        if e.kind is not EntryKind.EFFECT or e.payload.get(_PL_EFFECT_KIND) != "trauma":
            continue
        triggers = e.payload.get(_PL_TRIGGERS)
        if not triggers or not isinstance(triggers, (list, tuple)):
            logger.warning(f"[CCH_SEED] {doc.chronicle_id}:{e.entry_id}: trauma без triggers — импринт не создан")
            continue
        result.append(
            {
                "source_entity_id": _resolved_npc_id(e.object_id) or "unknown",
                "trigger_tags": tuple(str(t) for t in triggers),
                "pain_signature": SEED_TRAUMA_PAIN,
                "fear_signature": SEED_TRAUMA_FEAR,
                "humiliation_signature": SEED_TRAUMA_HUMILIATION,
                "trust_shift": SEED_TRAUMA_TRUST_SHIFT,
                "reinforcement": SEED_TRAUMA_REINFORCEMENT,
                "decay_rate": 0.0,
                "created_at": 0,
                "last_triggered_at": 0,
            }
        )
    if result:
        logger.info(f"[CCH_SEED] {doc.npc_ref}: imprints={len(result)}")
    return result


def build_seed_beliefs(doc: ChronicleDocument) -> Dict[str, List[Any]]:
    """BELIEF_SEED → формат psyche['beliefs'] {type: [value, conf, src, tick]}.
    Только типы закрытого реестра BeliefType; без типа — остаётся в каноне
    (расширение — через сводку убеждений → вердикт владельца, не автоматически)."""
    from app.models.npc.beliefs import BeliefType

    registry = {t.value for t in BeliefType}
    result: Dict[str, List[Any]] = {}
    for e in _author_entries(doc):
        if e.kind is not EntryKind.BELIEF_SEED:
            continue
        btype = e.payload.get(_PL_BELIEF_TYPE)
        if btype not in registry:
            logger.warning(f"[CCH_SEED] {doc.chronicle_id}:{e.entry_id}: belief_type='{btype}' вне реестра — в каноне")
            continue
        result[str(btype)] = [SEED_BELIEF_VALUE, SEED_BELIEF_CONFIDENCE, "chronicle", 0]
    if result:
        logger.info(f"[CCH_SEED] {doc.npc_ref}: beliefs={sorted(result)}")
    return result


def build_seed_desires(npc_id: str, doc: ChronicleDocument) -> List[Dict[str, Any]]:
    """DESIRE_SEED → npc["desires"] (формат Desire.to_dict).

    Условия Мастера (подшаг 1): provenance.source=AUTHOR (происхождение,
    не жизненная сила), origin_ref=chronicle:<entry_id> — ссылка на
    конкретную канонную запись; born_tick=0 (желание действует с первого
    тика симуляции; исторический возраст — в EventMemory). Идемпотентность
    по desire_id обеспечивает вызывающий (npc_loader). FANTASY_SEED сюда
    не попадает (только память, вердикт Ж-4)."""
    from app.domain.desire import Desire, DesireSource, ProvenanceEntry

    result: List[Dict[str, Any]] = []
    for e in _author_entries(doc):
        if e.kind is not EntryKind.DESIRE_SEED:
            continue
        payload = e.payload or {}
        subject = str(payload.get("subject_class") or "").strip()
        if not subject:
            logger.warning(f"[CCH_SEED] {doc.chronicle_id}:{e.entry_id}: DESIRE_SEED без subject_class — в каноне")
            continue
        try:
            urgency = float(payload.get("urgency", 0.5))
        except (TypeError, ValueError):
            urgency = 0.5
        desire = Desire(
            desire_id=Desire.stable_id(subject),
            subject_class=subject,
            urgency=urgency,
            target_class=str(payload.get("target_class") or ""),
            provenance=(
                ProvenanceEntry(
                    source=DesireSource.AUTHOR,
                    weight=1.0,
                    origin_ref=f"chronicle:{e.entry_id}",
                ),
            ),
            born_tick=0,
        )
        result.append(desire.to_dict())
    if result:
        logger.info(f"[CCH_SEED] {doc.npc_ref}: desires={[d["subject_class"] for d in result]}")
    return result



def build_full_seed(npc_id: str) -> Optional[Dict[str, Any]]:
    """Полная посылка посева. None = канона нет (legacy-путь нетронут).
    TRAIT_SEED сознательно отсутствует: черты ждут Character Calibration
    (отдельный ADR, вердикт владельца) — в каноне не теряются."""
    docs = canonical_chronicles()
    doc = docs.get(npc_id)
    if doc is None:
        return None
    _skipped: Dict[str, int] = {}
    for _e in _author_entries(doc):
        if _e.kind not in (
            EntryKind.EVENT,
            EntryKind.KNOWLEDGE_LINK,
            EntryKind.RELATIONSHIP,
            EntryKind.EFFECT,
            EntryKind.BELIEF_SEED,
        ):
            _skipped[_e.kind.value] = _skipped.get(_e.kind.value, 0) + 1
    if _skipped:
        # L4: несеемое (Портрет/Мечта/Черта/…) — не тишина, а ждущий контур
        logger.info(f"[CCH_SEED] {npc_id}: вне seed (ждут Calibration/Desire): {_skipped}")
    return {
        "memories": build_seed_memories(npc_id, doc),
        "knowledge": build_seed_knowledge(npc_id, docs),
        "relationships": build_seed_relationships(npc_id, doc),
        "imprints": build_seed_imprints(doc),
        "beliefs": build_seed_beliefs(doc),
    }


# ── CCH-8 P3: SeedReport (read-only диагностический снимок посева) ────────
# Pure function: не мутирует состояние, не вызывает _apply_chronicle_seed_to_dict
# / _enrich_with_chronicle_relations. Не расширяет реестр BeliefType, не добавляет
# fallback. Существующие сигнатуры build_full_seed/build_seed_* не изменены.
@dataclass(frozen=True)
class SeedEntryReport:
    """Отчёт по одной авторской entry: structural/semantic check + seed result."""

    npc_id: str
    entry_id: str
    source_kind: str  # EntryKind.value
    structural_check: str  # "OK" | "FAIL"
    structural_notes: Tuple[str, ...]
    semantic_check: str  # "OK" | "WARN"
    semantic_notes: Tuple[str, ...]
    seed_result: str  # "SEEDED" | "SKIPPED" | "NOT_APPLICABLE"
    skip_reason: Optional[str]  # "no_object_id" | "self_relation" | ...
    day: Optional[int]  # для EVENT/EFFECT: вычисленный day
    day_anomaly: Optional[str]  # "SENTINEL_DAY" | "DAY_ZERO" | None
    downstream_consumer: Optional[str]  # "EventMemory" | "relationship_cache" | ...
    # A2: структурированная диагностика skip. Заполняется только для self_relation
    # (остальные skip'ы — без detail). None = нет дополнительной информации.
    skip_detail: Optional[Dict[str, Any]] = None


@dataclass(frozen=True)
class SeedReport:
    """Полный отчёт по посеву NPC: агрегаты по 6 категориям + per-entry детали."""

    npc_id: str
    chronicle_id: str
    canon_loaded: bool
    game_start_age: Optional[int]
    entries_total: int
    entries_author: int
    entries_by_kind: Dict[str, int]
    memories_count: int
    knowledge_count: int
    relationships_count: int
    imprints_count: int
    beliefs_count: int
    white_spots_count: int
    entries: Tuple[SeedEntryReport, ...]

    def to_dict(self) -> Dict[str, Any]:
        return {
            "npc_id": self.npc_id,
            "chronicle_id": self.chronicle_id,
            "canon_loaded": self.canon_loaded,
            "game_start_age": self.game_start_age,
            "entries_total": self.entries_total,
            "entries_author": self.entries_author,
            "entries_by_kind": dict(self.entries_by_kind),
            "memories_count": self.memories_count,
            "knowledge_count": self.knowledge_count,
            "relationships_count": self.relationships_count,
            "imprints_count": self.imprints_count,
            "beliefs_count": self.beliefs_count,
            "white_spots_count": self.white_spots_count,
            "entries": [
                {
                    "npc_id": e.npc_id,
                    "entry_id": e.entry_id,
                    "source_kind": e.source_kind,
                    "structural_check": e.structural_check,
                    "structural_notes": list(e.structural_notes),
                    "semantic_check": e.semantic_check,
                    "semantic_notes": list(e.semantic_notes),
                    "seed_result": e.seed_result,
                    "skip_reason": e.skip_reason,
                    "day": e.day,
                    "day_anomaly": e.day_anomaly,
                    "downstream_consumer": e.downstream_consumer,
                }
                for e in self.entries
            ],
        }


# Map: kind → downstream consumer (фиксация контракта, не расширение реестра)
_KIND_CONSUMER: Dict[str, str] = {
    "EVENT": "EventMemory",
    "KNOWLEDGE_LINK": "EventMemory.known_by",
    "RELATIONSHIP": "relationship_cache",
    "EFFECT": "affective_imprints",
    "BELIEF_SEED": "psyche.beliefs",
    "TRAIT_SEED": "NOT_APPLICABLE",
    "PORTRET": "NOT_APPLICABLE",
    "DESIRE_SEED": "desires+memories",
    "FANTASY_SEED": "memories",
    "LOCATION": "NOT_APPLICABLE",
    "OBSERVATION": "NOT_APPLICABLE",
}

_SEEDABLE_KINDS: Tuple[str, ...] = (
    "EVENT",
    "KNOWLEDGE_LINK",
    "RELATIONSHIP",
    "EFFECT",
    "BELIEF_SEED",
    "DESIRE_SEED",
    "FANTASY_SEED",
)


def _classify_seed_entry(
    e: ChronicleEntry,
    doc: ChronicleDocument,
    kind_str: str,
) -> Tuple[str, Optional[str], Optional[int], Optional[str], Optional[Dict[str, Any]]]:
    """Возвращает (seed_result, skip_reason, day, day_anomaly, skip_detail).

    skip_detail заполняется только для self_relation (A2): структурированная
    диагностика для автора — entry_id, subject_id, target_id, summary,
    target_hint, reason. Для остальных skip'ов — None.
    Логика повторяет существующие build_seed_* без мутации состояния."""
    if kind_str not in _SEEDABLE_KINDS:
        return ("NOT_APPLICABLE", None, None, None, None)
    if kind_str == "EVENT":
        try:
            day = _day_from_age(
                e.historical_age,
                doc.game_start_age,
                f"{doc.chronicle_id}:{e.entry_id}",
                strict=True,
            )
            if day == SENTINEL_DAY:
                return ("SEEDED", None, day, "SENTINEL_DAY", None)
            if day == 0:
                return ("SEEDED", None, day, "DAY_ZERO", None)
            return ("SEEDED", None, day, None, None)
        except SeederError as ex:
            # SKIPPED return несёт structured diagnosis в caller (seed-report).
            # Logger.warning добавлен для наблюдаемости на уровне seeder'а
            # (L4 запрет silent failure, INV-SILENT-FAILURE — Pattern 2: except+return
            # без логирования). SeederError = реальная ошибка day-computation.
            logging.getLogger(__name__).warning(
                "chronicle_seeder: day computation failed for chronicle=%s entry=%s age=%s: %s",
                doc.chronicle_id,
                e.entry_id,
                e.historical_age,
                ex,
            )
            return ("SKIPPED", f"SeederError: {ex}", None, None, None)
    if kind_str == "DESIRE_SEED":
        payload = e.payload or {}
        if not str(payload.get("subject_class") or "").strip():
            return ("SKIPPED", "no_subject_class", None, None, None)
        return ("SEEDED", None, None, None, None)
    if kind_str == "FANTASY_SEED":
        payload = e.payload or {}
        if not str(payload.get("summary") or "").strip():
            return ("SKIPPED", "no_summary", None, None, None)
        return ("SEEDED", None, None, None, None)
    if kind_str == "RELATIONSHIP":
        tgt = _resolved_npc_id(e.object_id)
        if tgt is None:
            return ("SKIPPED", "no_object_id", None, None, None)
        if tgt == doc.npc_ref:
            # A2: структурированная диагностика self_relation. Не исправляем target
            # в seeder — это ответственность автора (через UI CCH-3 / ClarificationQuestion).
            payload = e.payload or {}
            return (
                "SKIPPED",
                "self_relation",
                None,
                None,
                {
                    "entry_id": e.entry_id,
                    "subject_id": doc.npc_ref,
                    "target_id": tgt,
                    "summary": payload.get("summary", ""),
                    "target_hint": payload.get("target_hint", ""),
                    "reason": "object_id resolved to subject_id; seeder does not materialize self-referential relationships",
                },
            )
        valence = (e.payload or {}).get(_PL_VALENCE)
        if valence not in ("positive", "negative"):
            return ("SKIPPED", f"valence='{valence}'", None, None, None)
        return ("SEEDED", None, None, None, None)
    if kind_str == "BELIEF_SEED":
        from app.models.npc.beliefs import BeliefType

        registry = {t.value for t in BeliefType}
        bt = (e.payload or {}).get(_PL_BELIEF_TYPE)
        if bt not in registry:
            return ("SKIPPED", f"belief_type='{bt}' outside registry", None, None, None)
        return ("SEEDED", None, None, None, None)
    if kind_str == "EFFECT":
        # build_seed_imprints обрабатывает trauma-linked EFFECTs:
        # effect_kind=="trauma" + непустой triggers → imprint (SEEDED);
        # trauma без triggers → warning + skip (SKIPPED);
        # не-trauma EFFECT → NOT_APPLICABLE (imprint не создаётся намеренно)
        payload = e.payload or {}
        effect_kind = payload.get(_PL_EFFECT_KIND)
        if effect_kind != "trauma":
            return ("NOT_APPLICABLE", None, None, None, None)
        triggers = payload.get(_PL_TRIGGERS)
        if not triggers or not isinstance(triggers, (list, tuple)):
            return ("SKIPPED", "trauma without triggers", None, None, None)
        return ("SEEDED", None, None, None, None)
    if kind_str == "KNOWLEDGE_LINK":
        # build_seed_knowledge skip'ит источник не из канона (L229),
        # но внутри одного канона все KL прошли строгую валидацию store
        return ("SEEDED", None, None, None, None)
    return ("NOT_APPLICABLE", None, None, None, None)


def build_seed_report(npc_id: str) -> Optional[SeedReport]:
    """Read-only диагностический снимок посева для npc_id.

    Pure function: не мутирует состояние. Возвращает None если канон отсутствует.
    Агрегаты берёт из build_full_seed (для консистентности с реальным посевом),
    per-entry детали вычисляет через _classify_seed_entry.
    """
    docs = canonical_chronicles()
    doc = docs.get(npc_id)
    if doc is None:
        return None
    full = build_full_seed(npc_id)
    if full is None:
        return None
    author_entries = _author_entries(doc)
    entries_by_kind: Dict[str, int] = {}
    entry_reports: List[SeedEntryReport] = []

    for e in sorted(author_entries, key=lambda x: x.entry_id):
        kind_str = e.kind.value
        entries_by_kind[kind_str] = entries_by_kind.get(kind_str, 0) + 1

        s_notes: List[str] = []
        if e.historical_age is None and e.kind in (EntryKind.EVENT, EntryKind.EFFECT):
            s_notes.append("historical_age missing")
        if e.kind is EntryKind.RELATIONSHIP and e.object_id is None:
            s_notes.append("object_id null")
        if e.kind is EntryKind.KNOWLEDGE_LINK:
            er = (e.payload or {}).get("event_ref")
            if er is None or er not in {x.entry_id for x in doc.entries}:
                s_notes.append("dangling event_ref")

        m_notes: List[str] = []
        if e.kind is EntryKind.BELIEF_SEED:
            from app.models.npc.beliefs import BeliefType

            registry = {t.value for t in BeliefType}
            bt = (e.payload or {}).get(_PL_BELIEF_TYPE)
            if bt not in registry:
                m_notes.append(f"belief_type='{bt}' outside registry")

        seed_result, skip_reason, day, day_anomaly, skip_detail = _classify_seed_entry(e, doc, kind_str)
        consumer = _KIND_CONSUMER.get(kind_str)

        entry_reports.append(
            SeedEntryReport(
                npc_id=npc_id,
                entry_id=e.entry_id,
                source_kind=kind_str,
                structural_check="OK" if not s_notes else "FAIL",
                structural_notes=tuple(s_notes),
                semantic_check="OK" if not m_notes else "WARN",
                semantic_notes=tuple(m_notes),
                seed_result=seed_result,
                skip_reason=skip_reason,
                day=day,
                day_anomaly=day_anomaly,
                downstream_consumer=consumer,
                skip_detail=skip_detail,
            )
        )

    return SeedReport(
        npc_id=npc_id,
        chronicle_id=doc.chronicle_id,
        canon_loaded=True,
        game_start_age=doc.game_start_age,
        entries_total=len(doc.entries),
        entries_author=len(author_entries),
        entries_by_kind=entries_by_kind,
        memories_count=len(full["memories"]),
        knowledge_count=len(full["knowledge"]),
        relationships_count=len(full["relationships"]),
        imprints_count=len(full["imprints"]),
        beliefs_count=len(full["beliefs"]),
        white_spots_count=len(doc.white_spots),
        entries=tuple(entry_reports),
    )
