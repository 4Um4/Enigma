# path: backend/app/services/verbalization/lived_recall.py
# Назначение: Шаг 4 (Ориентир-1, ревизия 2026-12-21) — смысловой recall
#   «прожитой жизни»: категория вопроса (classify_recall_question)
#   определяет, какие воспоминания поднимаются в промпт; лексика
#   (токены/основы) — запасной путь; выходная выборка проходит
#   disclosure_policy (вычисляемая секретность, п.3 ревизии). Вынесено
#   из dialogue_executor для тестируемости без LLM; на эталоне rules
#   инертно вне новых категорий (DURATION/PAST).
# Зависимости: app.core.loud_getattr (шаг 2.14); app.domain.recall_query;
#   app.services.verbalization.disclosure_policy.
# Основные сущности: LivedSelection, select_lived_memories, SENTINEL_DAY.

from dataclasses import dataclass
from typing import Any, Final, Iterable

from app.core.loud_getattr import loud_getattr
from app.domain.recall_query import RecallQuestionKind
from app.services.verbalization.disclosure_policy import (
    GUARD_DIRECTIVE,
    disclosure_policy,
)

# S331: «время неизвестно» (осевой sentinel канона) не является фактом
# с датой: давность из него вычислять нельзя — конфабуляция.
SENTINEL_DAY: Final[int] = -1000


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
      PAST     -> эпизод прошлого: day < 0 +1;
      OTHER    -> только лексика (запасной путь, эталон инертен).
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
        score = sum(2 for w in tokens if w in summary) + sum(1 for st in stems if st in summary)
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
                scored.append(
                    (score, float(loud_getattr(mem, "importance", 0.0) or 0.0), summary)
                )
            else:
                suppressed.append(summary)
    scored.sort(key=lambda t: (t[0], t[1]), reverse=True)
    lines = tuple(f"- {s}" for _, _, s in scored[:limit])
    guard = GUARD_DIRECTIVE if suppressed else ""
    return LivedSelection(lines=lines, suppressed=tuple(suppressed), guard_directive=guard)
