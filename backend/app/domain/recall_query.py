# path: backend/app/domain/recall_query.py
# Назначение: Шаг 4 (Ориентир-1, ревизия 2026-12-21) — классификатор типа
#   вопроса: смысл определяет категорию воспоминания (мечта -> desires,
#   «сколько работаешь» -> факт с датой, прошлое -> эпизод); поиск по словам
#   (леммы) — только запасной путь. Чистый домен: знает слова вопросов,
#   не знает исполнителей.
# Зависимости: app.domain.desire (is_desire_question — та же лексика мечт,
#   без дубля; импорт домен->домен — прецедент life_commitment.py).
# Основные сущности: RecallQuestionKind, classify_recall_question.

from enum import Enum
from typing import Final

from app.domain.desire import is_desire_question


class RecallQuestionKind(Enum):
    """Категория воспоминания, которую ищет вопрос."""

    DESIRE = "desire"      # мечты/желания/планы
    DURATION = "duration"  # факт с датой/длительностью («сколько работаешь»)
    PAST = "past"          # эпизод прошлого («что было», «когда ты...»)
    OTHER = "other"        # категория не определена — работает запасной путь


# Лексика длительности: «сколько/как долго/с каких пор/давно».
_DURATION_ROOTS: Final[tuple[str, ...]] = (
    "сколько",
    "скольк",
    "как долго",
    "как давно",
    "с каких пор",
    "давно",
)

# Субъект длительности: стаж/служба/жительство (без субъекта «сколько лет
# тебе?» — возраст, не стаж — остаётся OTHER).
_DURATION_SUBJECT_ROOTS: Final[tuple[str, ...]] = (
    "работ",
    "служ",
    "торг",
    "труд",
    "живе",
    "живё",
    "находиш",
    "в таверне",
    "в городе",
)

# Лексика эпизода прошлого.
_PAST_ROOTS: Final[tuple[str, ...]] = (
    "что было",
    "было у тебя",
    "случил",
    "произош",
    "вспомни",
    "вспомина",
    "раньше",
    "прежде",
    "прошл",
    "биография",
    "жизнь",
    "прожита",
    "когда ты",
    "когда вы",
)


def classify_recall_question(text: str) -> RecallQuestionKind:
    """Тип вопроса -> категория воспоминания (Шаг 4, ревизия 2026-12-21).

    Контракт: чистая функция; пустой/чужой текст -> OTHER (не бросает);
    DESIRE проверяется первым — «о чём мечтаешь на работе» есть вопрос
    о мечте, а не о стаже.
    """
    lowered = (text or "").lower()
    if not lowered.strip():
        return RecallQuestionKind.OTHER
    if is_desire_question(lowered):
        return RecallQuestionKind.DESIRE
    if any(root in lowered for root in _DURATION_ROOTS) and any(
        root in lowered for root in _DURATION_SUBJECT_ROOTS
    ):
        return RecallQuestionKind.DURATION
    if any(root in lowered for root in _PAST_ROOTS):
        return RecallQuestionKind.PAST
    return RecallQuestionKind.OTHER
