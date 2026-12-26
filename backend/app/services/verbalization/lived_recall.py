# path: backend/app/services/verbalization/lived_recall.py
# Назначение: Шаг 4 (Ориентир-1, ревизия 2026-12-21) — смысловой recall
#   «прожитой жизни»: категория вопроса (classify_recall_question)
#   определяет, какие воспоминания поднимаются в промпт; лексика
#   (токены/основы) — запасной путь; выходная выборка проходит
#   disclosure_policy (вычисляемая секретность, п.3 ревизии). Вынесено
#   из dialogue_executor для тестируемости без LLM; на эталоне rules
#   инертно вне новых категорий (DURATION/PAST).
# Зависимости: app.core.loud_getattr (шаг 2.14); app.domain.recall_query;
#   app.services.verbalization.disclosure_policy; pymorphy3 (леммы запасного
#   пути Ш4.3; при отсутствии — лемма вырождается в само слово с логом).
# Основные сущности: LivedSelection, select_lived_memories, SENTINEL_DAY.

import logging
import re
from dataclasses import dataclass
from functools import lru_cache
from typing import Any, Final, Iterable

from app.core.loud_getattr import loud_getattr
from app.domain.recall_query import RecallQuestionKind
from app.services.verbalization.disclosure_policy import (
    disclosure_policy,
)

logger = logging.getLogger(__name__)

try:
    from pymorphy3 import MorphAnalyzer

    _morph = MorphAnalyzer()

    @lru_cache(maxsize=4096)
    def lemma(word: str) -> str:
        """Лемма слова (запасной путь Ш4.3); кэш — детерминизм сохранён."""
        return _morph.parse(word)[0].normal_form
except ImportError:  # pymorphy отсутствует: лемма = само слово (громко)
    logger.warning("[LIVED-RECALL] pymorphy3 недоступен — леммы вырождены")
    _morph = None

    @lru_cache(maxsize=4096)
    def lemma(word: str) -> str:
        return word


@lru_cache(maxsize=512)
def _summary_lemmas(summary: str) -> frozenset[str]:
    """Леммы слов сводки; кэш по тексту (сид повторяются между репликами)."""
    return frozenset(lemma(w) for w in re.findall(r"[а-яёa-z0-9]+", summary))


# S331: «время неизвестно» (осевой sentinel канона) не является фактом
# с датой: давность из него вычислять нельзя — конфабуляция.
SENTINEL_DAY: Final[int] = -1000

# Урок r11 (live-сценарий 4): перцептивные события тика (перемещение/близость)
# — сырая перцепция встречи, не «прожитая жизнь»; в lived-блоке они съедают
# бюджет K≤5 и вытесняют автобиографию (сид прихода вытеснялся
# proximity/moved-строками). Их место — STM-блок «воспоминания об этой встрече».
_PERCEPTUAL_EVENT_TYPES: Final[frozenset[str]] = frozenset(
    {"npc_moved", "npc_proximity_close", "npc_proximity_leave"}
)


def _year_word(years: int) -> str:
    """Счётная форма «год» (≈N год/года/лет). pymorphy3 — приоритет
    (протокол: морфология через библиотеки); suppletive «лет» (5+)
    словарём не восстанавливается («годов» — родительный, не счётная
    форма), поэтому заменяется канонической; при отсутствии библиотеки —
    правило последней цифры."""
    if _morph is not None and 1 <= years <= 4 and not 11 <= years <= 14:
        try:
            w = _morph.parse("год")[0].make_agree_with_number(years).word
            if w in ("год", "года"):
                return w
        except Exception as _morph_exc:
            # INV-SILENT-FAILURE (L4): отказ морфологии — не тихий pass:
            # лог + переход на детерминированный словарь-фолбэк ниже.
            logger.warning(
                "[LIVED_RECALL] pymorphy3 agree-форма упала (years=%s): %r — фолбэк на правило",
                years,
                _morph_exc,
            )
    last, tens = years % 10, years % 100
    if last == 1 and tens != 11:
        return "год"
    if 2 <= last <= 4 and not 12 <= tens <= 14:
        return "года"
    return "лет"


def _recency_words(day: int) -> str:
    """Детерминированная давность словами из дня записи. Числа приходят
    в реплику только отсюда (из канона), а не из выдумки LLM — урок r11:
    без аннотации модель конфабулировала стаж («три года» вместо
    канонных «с девяти лет / около 5 лет»)."""
    d = abs(int(day))
    if d < 365:
        return "менее года назад"
    years = (d + 182) // 365  # целочисленное округление к ближайшему
    return f"примерно {years} {_year_word(years)} назад"


@dataclass(frozen=True)
class LivedSelection:
    """Результат выборки «прожитой жизни» для промпта.

    lines — готовые строки top-K («- summary»); suppressed — закрытые
    политикой сводки; guard_directive — непуст, если охрана нужна.
    """

    lines: tuple[str, ...] = ()
    suppressed: tuple[str, ...] = ()
    guard_directive: str = ""


def select_lived_memories(
    memories: Iterable[Any],
    tokens: set[str],
    stems: set[str],
    stm_text: str,
    asker_id: str,
    asker_trust: float | None,
    q_kind: RecallQuestionKind,
    limit: int = 5,
) -> LivedSelection:
    """Скоринг воспоминаний по вопросу; политика одна для DM и lived.

    Контракт: чистая функция (без I/O); сортировка стабильна по
    (score, importance); пустые tokens/stems валидны — тогда работают
    только категорийные бусты. Категории (Шаг 4):
      DESIRE   -> desire +3 / fantasy +2 (п.4 подшаг 2, инертен вне мечтаний);
      DURATION -> факт с датой: реальный day < 0 (не SENTINEL) +2,
                  давность >= года ещё +1 («сколько работаешь» -> старт стажа);
                  disclose-записи аннотируются вычисленной давностью
                  («примерно 5 лет назад») — числа в реплику приходят
                  из канона, не из выдумки LLM (урок r11);
      PAST     -> эпизод прошлого: day < 0 +1;
      OTHER    -> только лексика (запасной путь, эталон инертен).
    Вне выборки: verbal-акты игрока (В3) и перцептивные события тика
    (moved/proximity — урок r11).
    """
    scored: list[tuple[int, float, str]] = []
    suppressed: list[str] = []
    seen: set[str] = set()
    stm_low = str(stm_text or "").lower()
    for mem in memories:
        summary = str(loud_getattr(mem, "summary", "") or "").lower()
        if not summary:
            continue
        key = summary[:80]
        if key in seen:
            continue
        if stm_low and summary[:60] in stm_low:
            continue
        seen.add(key)
        # В3 (урок r9, ревизия 2026-12-21): блок «прожитой жизни» — события
        # жизни NPC и его собственная речь. Verbal-акты игрока (реплики,
        # записанные перцептивно) живут в STM-блоке диалога: их дубль в
        # lived провоцирует word-theft и раздувает промпт. Не-verbal акты
        # игрока (атаки/дары/угрозы) остаются — это события жизни NPC.
        _evt = str(loud_getattr(mem, "event_type", "") or "").lower()
        if _evt in ("player_interacts", "player_spoke"):
            continue
        if _evt in _PERCEPTUAL_EVENT_TYPES:
            continue
        score = sum(2 for w in tokens if w in summary) + sum(1 for st in stems if st in summary)
        # Ш4.3: леммы — запасной путь против падежей, где основа [:5] слепа
        # («дням» против «дня»; «торнина» против «торну»); вес как у стема.
        _s_lem = _summary_lemmas(summary)
        score += sum(1 for w in tokens if lemma(w) in _s_lem)
        target_id = str(loud_getattr(mem, "target_id", "") or "")
        if target_id and target_id == asker_id:
            score += 3
        day = int(loud_getattr(mem, "day", 0) or 0)
        if q_kind is RecallQuestionKind.DESIRE:
            etype = str(loud_getattr(mem, "event_type", "") or "").lower()
            if etype == "desire":
                score += 3
            elif etype == "fantasy":
                score += 2
        elif q_kind is RecallQuestionKind.DURATION:
            if day < 0 and day != SENTINEL_DAY:
                score += 2
                if day <= -365:
                    score += 1
        elif q_kind is RecallQuestionKind.PAST:
            if day < 0:
                score += 1
        if score > 0:
            known = {str(loud_getattr(mem, "actor_id", "") or ""), target_id} | {
                str(k) for k in (loud_getattr(mem, "known_by", ()) or ())
            }
            known.discard("")
            verdict = disclosure_policy(
                summary, asker_id=asker_id, known_ids=known, trust=asker_trust
            )
            if verdict == "disclose":
                # Урок r11: при DURATION-вопросе факт с датой заземляется
                # вычисленной давностью — модель цитирует её вместо
                # конфабуляции стажа. Аннотация только у disclose-записей
                # (suppressed содержимое в промпт не попадает вовсе).
                text = summary
                if q_kind is RecallQuestionKind.DURATION and day < 0 and day != SENTINEL_DAY:
                    text = f"{summary} ({_recency_words(day)})"
                scored.append(
                    (score, float(loud_getattr(mem, "importance", 0.0) or 0.0), text)
                )
            else:
                suppressed.append(summary)
    scored.sort(key=lambda t: (t[0], t[1]), reverse=True)
    lines = tuple(f"- {s}" for _, _, s in scored[:limit])
    # ADR-O-454A.1: охрана через каркас (компиляция = прежний текст V1.1)
    from app.services.verbalization.speech_act import spec_for_verdict as _sfv
    from app.services.verbalization.speech_act import spec_to_directive as _std

    guard = _std(_sfv("withhold")) if suppressed else ""
    return LivedSelection(lines=lines, suppressed=tuple(suppressed), guard_directive=guard)
