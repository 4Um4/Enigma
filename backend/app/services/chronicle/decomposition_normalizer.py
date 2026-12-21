"""
Нормализатор декомпозиции хроники (ADR-O-420, CCH-2).

Файл: backend/app/services/chronicle/decomposition_normalizer.py
Назначение: сырой ответ LLM → валидированный BiographyDecomposition.
            Прецедент DMResponseNormalizer (снятие markdown, depth-1 decode).
            ЗАПРЕТ silent fallback (DTO Registry, поток 1): невалидный ответ —
            DecompositionError, не "пустой разбор".
Зависимости: app.domain.chronicle
Основные сущности: ChronicleDecompositionNormalizer, DecompositionError
"""

from __future__ import annotations

import json
import logging
import re
from typing import Any, Dict, Final, List, Mapping, Optional

from app.core.loud_getattr import loud_getattr as _lg_la
from app.domain.chronicle import (
    ClarificationOption,
    ClarificationQuestion,
    DecompositionItem,
    EntityRef,
    EntityRefKind,
    EntryKind,
)

logger = logging.getLogger(__name__)

_MD_JSON: Final[re.Pattern] = re.compile(r"```(?:json)?\s*(\{.*?\})\s*```", re.DOTALL)
_BARE_JSON: Final[re.Pattern] = re.compile(r"\{.*\}", re.DOTALL)

_ALLOWED_KEYS: Final[frozenset] = frozenset({"items", "schema_version", "chronicle_id", "fragment_ord"})

# Закрытый реестр маркеров неточной связи (ADR-O-420): модель, уверенная в
# расплывчатой связи, переоценивает себя — мембрана требует решения автора.
# Расширение реестра = ревизия ADR (не молча).
_VAGUE_RELATION_MARKERS: Final[tuple] = (
    "дальний родственник",
    "дальняя родственница",
    "какой-то человек",
    "некий человек",
    "знакомый семьи",
    "знакомая семьи",
    "какой-то знакомый",
    "человек со стороны",
)


# COV-12 p.3a: реестр фракций для распознавания организаций в roster backstop.
# Источник: config/world/factions.json (единственный SSOT фракций).
# Кэшируется на уровне модуля (фракции статичны в рамках сессии).
_FACTION_CACHE: Optional[Dict[str, str]] = None  # normalized_name -> faction_id

# A2: кэш CanonicalRegistry.alias_to_npc — единственный источник, где name_forms
# (орм, орма, орму...) резолвятся в npc_id. roster (display_name «Кузнец Орм») этого
# не делает. Без registry self-ref backstop не срабатывает на инфлектированных формах.
_REGISTRY_CACHE: Optional[Dict[str, str]] = None  # alias (lower) -> npc_id


def _load_alias_registry() -> Dict[str, str]:
    """Загружает alias_to_npc из CanonicalRegistry (registry_builder).

    Возвращает mapping: normalized alias (lower) -> npc_id.
    Кэшируется на уровне модуля (NPC-конфиги статичны в рамках сессии).
    При ошибке загрузки возвращает {} (backstop отключается, не падает)."""
    global _REGISTRY_CACHE
    if _REGISTRY_CACHE is not None:
        return _REGISTRY_CACHE
    try:
        from app.services.chronicle.registry_builder import build_canonical_registry

        reg = build_canonical_registry()
        _REGISTRY_CACHE = dict(reg.alias_to_npc)
    except Exception as e:
        logger.warning(f"[NORMALIZER] alias registry load failed: {e}")
        _REGISTRY_CACHE = {}
    return _REGISTRY_CACHE


def _resolve_to_subject(hint: Any, subject_id: Optional[str]) -> bool:
    """A2: True если hint резолвится в subject_id через alias registry (name_forms).

    Использует _load_alias_registry (name_forms: орм/орма/орму/...), а не roster
    (display_name: «Кузнец Орм»). roster exact-match не находит «Орм», потому что
    display_name содержит приставку «Кузнец ». name_forms — единственный источник
    падежных форм и коротких имён."""
    if not isinstance(hint, str) or not subject_id:
        return False
    alias = _load_alias_registry()
    resolved = alias.get(hint.strip().lower())
    return resolved == subject_id


def _load_faction_registry() -> Dict[str, str]:
    """Загружает реестр фракций из config/world/factions.json.

    Возвращает mapping: normalized_name -> faction_id.
    Кэшируется на уровне модуля (фракции статичны).
    Пустой dict если файл недоступен — backstop работает без фракций (backward-compat).
    """
    global _FACTION_CACHE
    if _FACTION_CACHE is not None:
        return _FACTION_CACHE
    try:
        from app.core.config import BASE_DIR

        path = BASE_DIR / "config" / "world" / "factions.json"
        if not path.exists():
            _FACTION_CACHE = {}
            return _FACTION_CACHE
        data = json.loads(path.read_text(encoding="utf-8"))
        result: Dict[str, str] = {}
        for fid, fdata in data.get("factions", {}).items():
            name = fdata.get("name", fid)
            # Нормализуем: lowercase, _ -> space, strip
            norm_name = name.strip().lower().replace("_", " ").strip()
            norm_id = fid.strip().lower().replace("_", " ").strip()
            result[norm_name] = fid
            result[norm_id] = fid
        _FACTION_CACHE = result
        return result
    except Exception as e:
        logger.warning(f"[NORMALIZER] faction registry load failed: {e}")
        _FACTION_CACHE = {}
        return _FACTION_CACHE


def _normalize_hint(hint: str) -> str:
    """Нормализация для сравнения: lowercase, _ -> space, strip."""
    return hint.strip().lower().replace("_", " ").strip()


def _matches_faction(hint: Any, factions: Optional[Dict[str, str]] = None) -> bool:
    """COV-12 p.3a: True если hint — известная фракция (organization), не персона.

    Exact match (case-insensitive, _ normalized to space) против faction names и IDs.
    Также: word-boundary substring match для multi-word faction names (>= 2 слова
    и >= 10 символов) внутри более длинного hint — контролируемое совпадение.

    Защита от коротких ID: однословные faction names или < 10 символов —
    только exact match, не substring.

    При неоднозначном совпадении (две фракции в одном hint) → False
    (не молчаливый выбор, автор должен уточнить).
    """
    if not isinstance(hint, str):
        return False
    if not factions:
        return False
    h = _normalize_hint(hint)
    if not h:
        return False
    # Exact match
    if h in factions:
        return True
    # Word-boundary substring для multi-word factions (>= 2 слова, >= 10 символов)
    matches: List[str] = []
    for norm_name in factions:
        words = norm_name.split()
        if len(words) < 2 or len(norm_name) < 10:
            continue
        pattern = r"\b" + re.escape(norm_name) + r"\b"
        if re.search(pattern, h):
            matches.append(norm_name)
    if len(matches) == 1:
        return True
    if len(matches) > 1:
        logger.info(f"[NORMALIZER] faction match ambiguous: hint={h!r} matches={matches}")
        return False
    return False


# S367: identity-resolution options. LEAVE_WHITE_SPOT присутствует в каждом
# вопросе (инвариант ClarificationQuestion.__post_init__), поэтому подпроверка
# identity-options сейчас вакуумно True — защитная на будущие типы вопросов с
# другими опциями. Эффективная логика — exact target_span==hint.
_IDENTITY_OPTIONS: Final[frozenset] = frozenset(
    {
        ClarificationOption.SELECT_EXISTING_NPC,
        ClarificationOption.CREATE_NEW_NPC,
        ClarificationOption.UNKNOWN_PERSON,
        ClarificationOption.LEAVE_WHITE_SPOT,
    }
)


def _matches_roster_exact(hint: Any, roster: Mapping[str, str]) -> bool:
    """S367: exact case-insensitive match hint против roster display names + ids.
    Type-guarded: non-str hint/name/id -> False (НЕ mismatch, а skip).
    Exact (не fuzzy, не падежная морфология) — заявленное ограничение."""
    if not isinstance(hint, str):
        return False
    h = hint.strip().lower()
    if not h:
        return False
    for npc_id, name in roster.items():
        if isinstance(name, str) and h == name.strip().lower():
            return True
        if isinstance(npc_id, str) and h == npc_id.strip().lower():
            return True
    return False


def _is_identity_question_for(question: Any, hint: Any) -> bool:
    """S367: True если question уже спрашивает об идентичности hint-сущности.
    Подпроверка identity-options сейчас вакуумно True (LEAVE_WHITE_SPOT-инвариант);
    защитная на будущие не-identity типы. Эффективная логика — exact span==hint.
    ОГРАНИЧЕНИЕ: инфлектированный/форматный span от LLM не совпадёт -> возможен
    дубль-вопрос (не катастрофично — автор резолвит оба)."""
    if question is None:
        return False
    opts = _lg_la(question, "options", None) or ()
    if not any(o in _IDENTITY_OPTIONS for o in opts):
        return False
    span = _lg_la(question, "target_span", None)
    if not isinstance(span, str) or not isinstance(hint, str):
        return False
    return span.strip().lower() == hint.strip().lower()


def resolve_object_ref_from_roster(hint: Any, roster: Mapping[str, str]) -> Optional[EntityRef]:
    """COV-10.4: Exact-match resolution of target_hint → EntityRef(RESOLVED, npc_id).

    Когда _matches_roster_exact возвращает True, normalizer не создаёт
    ClarificationQuestion. Без object_id запись оставалась бы «застрявшей» —
    без object_id И без open_questions (seeder skip'ает, resolver не может
    разрешить, так как нечего разрешать).

    Возвращает EntityRef(ref_kind=RESOLVED, npc_id=<matched>) если hint
    точно совпадает (case-insensitive) с roster display name или npc_id.
    None в остальных случаях (non-string, пустой, нет совпадения).

    Type-guarded, exact match (не fuzzy) — зеркалит _matches_roster_exact.
    """
    if not isinstance(hint, str):
        return None
    h = hint.strip().lower()
    if not h:
        return None
    for npc_id, name in roster.items():
        if isinstance(name, str) and h == name.strip().lower():
            return EntityRef(ref_kind=EntityRefKind.RESOLVED, npc_id=npc_id)
        if isinstance(npc_id, str) and h == npc_id.strip().lower():
            return EntityRef(ref_kind=EntityRefKind.RESOLVED, npc_id=npc_id)
    return None


class DecompositionError(ValueError):
    """Невалидный ответ LLM-декомпозитора. Retry-политика — вызывающий (API)."""


class ChronicleDecompositionNormalizer:
    """Чистый трансформер: str|dict → BiographyDecomposition. Без LLM, без I/O."""

    @staticmethod
    def normalize(
        raw: Any,
        *,
        chronicle_id: str,
        fragment_ord: int,
        roster: Optional[Mapping[str, str]] = None,
        subject_id: Optional[str] = None,
    ) -> List[DecompositionItem]:
        """
        Возвращает список DecompositionItem. Бросает DecompositionError:
        - non-JSON / пустой ответ;
        - items отсутствует / не список / пуст;
        - kind вне EntryKind-реестра;
        - draft_payload не dict;
        - confidence вне [0,1] (None → 0.0 не допускается — модель обязана оценить).
        """
        data = ChronicleDecompositionNormalizer._extract_json(raw)

        if not isinstance(data, dict):
            raise DecompositionError(f"Ответ не объект: {type(data).__name__}")
        unknown = set(data.keys()) - _ALLOWED_KEYS
        if unknown:
            raise DecompositionError(f"Неизвестные ключи ответа: {sorted(unknown)}")

        items_raw = data.get("items")
        if not isinstance(items_raw, list):
            raise DecompositionError("items не список")
        if not items_raw:
            # COV-12 (п.1): право на ноль — пустой items легален для шапки и
            # нефактовых пунктов. Раньше enforced правило 7 промпта "1..6 items"
            # заставляло модель выдумывать BELIEF_SEED из шапки "кузнец Орм: гном".
            return []

        items: List[DecompositionItem] = []
        for idx, it in enumerate(items_raw):
            if not isinstance(it, dict):
                raise DecompositionError(f"items[{idx}]: не объект")
            kind_raw = it.get("kind")
            try:
                kind = EntryKind(kind_raw)
            except ValueError:
                raise DecompositionError(
                    f"items[{idx}]: kind '{kind_raw}' вне реестра {sorted(k.value for k in EntryKind)}"
                ) from None
            payload = it.get("draft_payload", {})
            if not isinstance(payload, dict):
                raise DecompositionError(f"items[{idx}]: draft_payload не dict")
            conf = it.get("confidence")
            if conf is None:
                # LLM забыл поле → честная деградация: 0.5 + подтверждение
                # автора (needs_confirmation форсирует вопрос). Не silent:
                # автор увидит флаг.
                conf = 0.5
                it["needs_confirmation"] = True
            elif not isinstance(conf, (int, float)) or isinstance(conf, bool) or not (0.0 <= conf <= 1.0):
                # Число вне диапазона = нарушение схемы → fail-loud (иначе)
                raise DecompositionError(f"items[{idx}]: confidence {conf!r} вне [0,1]")
            question_raw = it.get("question")
            # Явный if вместо тернарника (§1.1)
            if question_raw is not None:
                try:
                    question = ChronicleDecompositionNormalizer._normalize_question(question_raw, idx)
                except DecompositionError as qe:
                    # S365: bad question (пустой question_id, пустые options) НЕ убивает item.
                    # Урок прогона: LLM иногда фантазирует вопрос без question_id — это
                    # не повод терять весь факт. Логируем, выбрасываем вопрос.
                    logger.warning("normalize[%s]: вопрос невалиден (%s) — отброшен, item сохранён", idx, qe)
                    question = None
            else:
                question = None
            # Мембрана неточной связи (INV-LLM-NOT-SSOT): маркер в target_hint/
            # summary при model-confidence=1.0 → понижение до 0.4 + канонический
            # вопрос о связи (4 опции, П3), если модель его не задала.
            blob = " ".join(str(v) for v in (payload.get("target_hint"), payload.get("summary")) if v).lower()
            if not question and any(m in blob for m in _VAGUE_RELATION_MARKERS):
                conf = min(float(conf), 0.4)
                question = ClarificationQuestion(
                    question_id=f"vague_relation_{idx}",
                    target_span=payload.get("target_hint") or payload.get("summary") or "",
                    options=(
                        ClarificationOption.SELECT_EXISTING_NPC,
                        ClarificationOption.CREATE_NEW_NPC,
                        ClarificationOption.UNKNOWN_PERSON,
                        ClarificationOption.LEAVE_WHITE_SPOT,
                    ),
                )
            # S367: roster backstop — contract-gated, type-guarded.
            # Только RELATIONSHIP.target_hint (всегда NPC) и EFFECT.target_hint
            # при non-null (контракт "null|<имя>"). name_hint=place, observed_hint=
            # "имя/явление", about_hint=тема — НЕ обрабатываются (LLM rule 3).
            # roster=None -> backstop отключён (backward-compat).
            # Exact target_span==hint — ЗАЯВЛЕННОЕ ОГРАНИЧЕНИЕ (не fuzzy):
            # инфлектированный span от LLM может дать дубль-вопрос — не катастрофично.
            if roster is not None:
                hint = None
                if kind is EntryKind.RELATIONSHIP:
                    hint = payload.get("target_hint")
                elif kind is EntryKind.EFFECT:
                    h = payload.get("target_hint")
                    if isinstance(h, str) and h.strip():
                        hint = h
                # A2: self-reference backstop — ПЕРЕД roster_mismatch (более конкретный
                # случай). LLM часто ошибается в семантической цели («Гильдия терпит
                # Орма» → target_hint="Орм" вместо «Гильдия»). Использует alias registry
                # (name_forms: орм/орма/орму/...), а не roster (display_name «Кузнец Орм»),
                # потому что roster exact-match не находит инфлектированные/короткие формы.
                # Не любая self-reference — ошибка (явные «Орм ненавидит себя» валидны),
                # поэтому backstop создаёт вопрос, не отбрасывает запись. Автор решает
                # через 4 опции:
                #   SELECT_EXISTING_NPC + subject → явное self (сохранить);
                #   SELECT_EXISTING_NPC + другой NPC → исправить target;
                #   CREATE_NEW_NPC / UNKNOWN_PERSON / LEAVE_WHITE_SPOT → неоднозначно.
                # target_span=target_hint (не summary): /resolve matcher ищет по name_hint,
                # placeholder EntityRef в routes_chronicle.py:425 имеет name_hint=target_hint.
                # Полный авторский фрагмент UI собирает из author_text по ordinal.
                if (
                    subject_id is not None
                    and not question
                    and isinstance(hint, str)
                    and hint.strip()
                    and _resolve_to_subject(hint, subject_id)
                    and not _matches_faction(hint, _load_faction_registry())
                ):
                    conf = min(float(conf), 0.4)
                    question = ClarificationQuestion(
                        question_id=f"self_reference_{idx}",
                        target_span=hint.strip(),
                        options=(
                            ClarificationOption.SELECT_EXISTING_NPC,
                            ClarificationOption.CREATE_NEW_NPC,
                            ClarificationOption.UNKNOWN_PERSON,
                            ClarificationOption.LEAVE_WHITE_SPOT,
                        ),
                    )
                if (
                    not question
                    and isinstance(hint, str)
                    and hint.strip()
                    and not _matches_roster_exact(hint, roster)
                    and not _matches_faction(hint, _load_faction_registry())
                    and not _is_identity_question_for(question, hint)
                    and not _resolve_to_subject(hint, subject_id)
                ):
                    conf = min(float(conf), 0.4)
                    question = ClarificationQuestion(
                        question_id=f"roster_mismatch_{idx}",
                        target_span=hint,
                        options=(
                            ClarificationOption.SELECT_EXISTING_NPC,
                            ClarificationOption.CREATE_NEW_NPC,
                            ClarificationOption.UNKNOWN_PERSON,
                            ClarificationOption.LEAVE_WHITE_SPOT,
                        ),
                    )
            # CCH-12: drop KNOWLEDGE_LINK без event_ref — store валидатор падает
            # (KP_EVENT_REF обязателен), но prompt не предписывает LLM его
            # эмитить. Drop item целиком — не молча: логируем для трассировки.
            if kind is EntryKind.KNOWLEDGE_LINK:
                _event_ref = payload.get("event_ref")
                if not _event_ref:
                    logger.warning(
                        "normalize[%s]: KNOWLEDGE_LINK без event_ref — "
                        "отброшен (store валидатор требует event_ref); "
                        "payload: %r",
                        idx,
                        payload,
                    )
                    continue
            needs_conf = bool(it.get("needs_confirmation") or question is not None)
            items.append(
                DecompositionItem(
                    kind=kind,
                    draft_payload=payload,
                    confidence=float(conf),
                    needs_confirmation=needs_conf,
                    question=question,
                )
            )
        return items

    @staticmethod
    def _normalize_question(question_raw: Any, idx: int) -> ClarificationQuestion:
        if not isinstance(question_raw, dict):
            raise DecompositionError(f"items[{idx}].question: не объект")
        qid = question_raw.get("question_id")
        if not isinstance(qid, str) or not qid:
            raise DecompositionError(f"items[{idx}].question: question_id пуст")
        span = question_raw.get("target_span", "")
        if not isinstance(span, str):
            raise DecompositionError(f"items[{idx}].question: target_span не строка")
        opts_raw = question_raw.get("options")
        if not isinstance(opts_raw, list) or not opts_raw:
            raise DecompositionError(f"items[{idx}].question: options пусты")
        # Деградация вместо смерти item (калибровка S336): мусорная опция LLM
        # ('guardianship', 'tavern') выбрасывается ПОИМЕННО; реестровые опции +
        # обязательное LEAVE_WHITE_SPOT (П3) сохраняют вопрос живым. Полная
        # потеря опций → DecompositionError (fail-loud сохранён).
        options = []
        for o in opts_raw:
            try:
                opt = ClarificationOption(o)
            except ValueError:
                # L4: деградация видима — мусорная опция LLM не глотается молча
                logger.warning(
                    "normalize[%s]: мусорная опция вопроса отброшена: %r",
                    idx,
                    o,
                )
                continue
            options.append(opt)
        if ClarificationOption.LEAVE_WHITE_SPOT not in options:
            options.append(ClarificationOption.LEAVE_WHITE_SPOT)
        return ClarificationQuestion(
            question_id=qid,
            target_span=span,
            options=tuple(options),
        )

    @staticmethod
    def _extract_json(raw: Any) -> Any:
        if isinstance(raw, Mapping):
            return dict(raw)  # уже распарсено провайдером-тестом
        if not isinstance(raw, str):
            raise DecompositionError(f"Ответ LLM не строка и не объект: {type(raw).__name__}")
        text = raw.strip()
        if not text:
            raise DecompositionError("Пустой ответ LLM")
        m = _MD_JSON.search(text)
        if m:
            text = m.group(1)
        else:
            m2 = _BARE_JSON.search(text)
            if m2:
                text = m2.group(0)
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            # CCH-12 A: auto-repair truncated JSON.
            # LLM (Hermes-3-Llama-3.1-8B) иногда обрывает генерацию после
            # «confidence»: 1.0, — без следующего поля и без закрытия массива.
            # Диагностика: stop_reason=None, tokens_predicted << n_predict.
            repaired = ChronicleDecompositionNormalizer._repair_truncated_json(text)
            if repaired == text:
                # Восстановление не изменило строку — повторная ошибка
                raise DecompositionError(f"JSON-парсинг: не восстановимо; фрагмент: {text[:120]!r}") from None
            try:
                data = json.loads(repaired)
                logger.warning(
                    "[NORMALIZER] JSON восстановлен после truncation: "
                    "original=%d chars, repaired=%d chars; фрагмент: %r",
                    len(text),
                    len(repaired),
                    text[:120],
                )
                return data
            except json.JSONDecodeError as e2:
                raise DecompositionError(f"JSON-парсинг: {e2}; фрагмент: {text[:120]!r}") from e2

    @staticmethod
    def _repair_truncated_json(text: str) -> str:
        """CCH-12 A: попытка восстановить truncated JSON.

        LLM иногда обрывает генерацию:
        - на ',' без следующего поля — удаляем висячую запятую
        - на ':' без значения (key без value) — вставляем null
        Затем закрываем открытые массивы/объекты.

        Не делает: восстановление semantically broken JSON, удаление
        полей, любые правки payload. Только структурное закрытие.
        """
        t = text.rstrip()
        if not t:
            return text
        # Удалить висячую запятую в конце
        if t.endswith(","):
            t = t[:-1]
        # CCH-14: если заканчивается на ':' без значения (LLM обрезала после
        # ключа, например "confidence":) — вставить null, иначе ]} даст
        # невалидный "confidence":]}
        if t.endswith(":"):
            t = t + "null"
        # Подсчитать открытые { и [
        open_braces = t.count("{") - t.count("}")
        open_brackets = t.count("[") - t.count("]")
        # Закрыть в обратном порядке (массив внутри объекта → сначала ])
        t = t + "]" * max(0, open_brackets) + "}" * max(0, open_braces)
        return t
