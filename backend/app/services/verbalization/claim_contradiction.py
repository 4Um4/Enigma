# path: backend/app/services/verbalization/claim_contradiction.py
# Назначение: ADR-O-454B V1 — детектор прямого противоречия клеймам.
#   Валидный черновик реплики NPC проверяется против клейма имени игрока
#   (Predicate.NAME, polarity=True) в эпистемике САМОГО адресата
#   (epistemic_context_resolver: канал about_self; чужие store не читаются — §17).
#   Уровень 1 (детект): отрицание знания имени; запрос имени при известном.
#   Уровень 3 (не флагуется): неуверенность/доверие, «кто ты такой?»,
#   положительное употребление имени. Уровень 2 (конфабуляция) — вне V1.
#   LLM-судьи и сравнения «по совпадению слов» нет (ЗАКОНЫ §7.20/§25.5).
# Зависимости: pymorphy3 (леммы; при отсутствии — слова целиком, громко).
# Основные сущности: resolve_known_name, detect_claim_contradiction,
#   fallback_name_reply, _FALLBACK_POOL.

from __future__ import annotations

import hashlib
import logging
import re
from functools import lru_cache
from typing import Any, Iterable, Optional

logger = logging.getLogger(__name__)

try:
    from pymorphy3 import MorphAnalyzer

    _morph = MorphAnalyzer()

    @lru_cache(maxsize=4096)
    def _lemma(word: str) -> str:
        """Лемма слова (кэш — детерминизм сохранён)."""
        return _morph.parse(word)[0].normal_form
except ImportError:
    logger.warning("[CLAIM-CONTRADICTION] pymorphy3 недоступен — леммы вырождены")
    _morph = None

    @lru_cache(maxsize=4096)
    def _lemma(word: str) -> str:
        return word


def _lemmatize(text: str) -> str:
    """Леммированная строка в нижнем регистре (порядок слов сохранён)."""
    words = re.findall(r"[а-яёa-z0-9]+", str(text or "").lower())
    return " ".join(_lemma(w) for w in words)


# Уровень 3 — НЕ флагуется (проверяются первыми; знание имени ≠ знание человека).
_NOT_FLAGGED_PATTERNS = (
    re.compile(r"кто [\w ]{0,10}(?:ты|вы)[\w ]{0,10}так(?:ой|ая)"),
    re.compile(r"не уверенный"),
    re.compile(r"(?:трудно|страшно) доверять"),
)

# Уровень 1 — отрицание знания ИМЕНИ (на леммированном тексте).
# Lookahead отсекает «своего/моего имени» — отрицание СВОЕГО имени не
# противоречит знанию имени игрока.
_NEG_NAME_PATTERNS = (
    re.compile(r"не (?:называть|сказать|говорить)(?! (?:свой|мой))[\w ]{0,20}(?:имя|звать)"),
    re.compile(r"не (?:знать|помнить|слышать)[\w ]{0,20}(?:имя|звать)"),
    re.compile(r"(?:имя|звать)[\w ]{0,20}не (?:знать|помнить|слышать|называть)"),
)

# Уровень 1 — запрос имени при известном имени («зовут» леммуется в «звать»).
_NAME_QUERY_PATTERNS = (
    re.compile(r"как [\w ]{0,16}звать"),
    re.compile(r"(?:какое|какая|как) [\w ]{0,10}имя"),
)


def resolve_known_name(records: Iterable[Any], player_id: str = "player") -> Optional[str]:
    """Имя игрока из NAME-клеймов (polarity=True) в store АДРЕСАТА.

    Контракт: чистая функция; читает только переданные записи (§17 —
    чужие store не открываются); возвращает имя с наибольшим
    last_updated_tick (при равенстве — confidence); None — клейма нет.
    """
    best: Optional[str] = None
    best_key: Optional[tuple] = None
    for r in records:
        prop = getattr(r, "proposition", None)
        if prop is None:
            continue
        pred = getattr(prop, "predicate", None)
        pred_value = getattr(pred, "value", str(pred))
        if str(pred_value) != "name":
            continue
        if str(getattr(prop, "subject_id", "") or "") != str(player_id):
            continue
        if not getattr(prop, "polarity", True):
            continue
        name = str(getattr(prop, "object_id", "") or "").strip()
        if not name:
            continue
        key = (int(getattr(r, "last_updated_tick", 0) or 0), float(getattr(r, "confidence", 0) or 0))
        if best_key is None or key > best_key:
            best, best_key = name, key
    return best


def detect_claim_contradiction(text: str, known_name: Optional[str]) -> Optional[str]:
    """Прямое противоречие клейму имени? None = pass.

    Возвращает тип нарушения: "negation_of_knowledge" | "name_query".
    Имя известно — обязательное условие (клейма нет — проверять нечего).
    """
    if not known_name:
        return None
    lem = _lemmatize(text)
    if not lem:
        return None
    for p in _NOT_FLAGGED_PATTERNS:
        if p.search(lem):
            return None
    for p in _NEG_NAME_PATTERNS:
        if p.search(lem):
            return "negation_of_knowledge"
    for p in _NAME_QUERY_PATTERNS:
        if p.search(lem):
            return "name_query"
    return None


_FALLBACK_POOL: tuple = (
    "{name}… если я верно помню. Ты и есть {name}?",
    "Постой. Тебя же зовут {name} — или я путаю?",
    "Я же знаю, как тебя зовут. {name}, верно?",
)


def fallback_name_reply(campaign_id: str, npc_id: str, name: str) -> str:
    """Детерминированная безопасная клауза неопределённости (пул из §4 ТЗ).

    Выбор — воспроизводимый ключ (кампания, NPC, клейм): md5, не random.
    Клауза признаёт знание имени мягко (уровень 3), тайн не раскрывает.
    """
    idx = int(hashlib.md5(f"{campaign_id}:{npc_id}:{name}".encode("utf-8")).hexdigest(), 16) % len(_FALLBACK_POOL)
    return _FALLBACK_POOL[idx].format(name=name)
