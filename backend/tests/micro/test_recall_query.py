# path: backend/tests/micro/test_recall_query.py
# Назначение: Шаг 4 (Ориентир-1) — классификатор типа вопроса определяет
#   категорию воспоминания: «мечтаешь» -> DESIRE, «сколько работаешь» ->
#   DURATION (факт с датой), прошлое -> PAST-эпизод; нейтральное -> OTHER.
# Зависимости: app.domain.recall_query (чистый домен).
# Основные сущности: test_desire, test_duration, test_past, test_other.

from app.domain.recall_query import RecallQuestionKind, classify_recall_question


def test_dream_question_is_desire() -> None:
    # «мечтаешь» находит мечту (п.4 подшаг 2 — та же лексика, без дубля)
    for q in ("Люся, о чём ты мечтаешь?", "Есть мысли о будущем?", "Чего хочешь?"):
        assert classify_recall_question(q) is RecallQuestionKind.DESIRE, q


def test_duration_question() -> None:
    # «сколько ты работаешь» -> факт с датой («около 5 лет» ищется отсюда)
    for q in (
        "Сколько ты уже работаешь у Торнина?",
        "Сколько лет ты здесь работаешь?",
        "С каких пор ты в таверне?",
        "Давно ты служишь в страже?",
    ):
        assert classify_recall_question(q) is RecallQuestionKind.DURATION, q


def test_past_question() -> None:
    for q in (
        "Что было у тебя до города?",
        "Вспомни, как ты пришла сюда.",
        "Расскажи о своём прошлом.",
        "Когда ты впервые встретила Орма?",
    ):
        assert classify_recall_question(q) is RecallQuestionKind.PAST, q


def test_other_inert() -> None:
    # нейтральное и эталонное не открывает категорию
    for q in ("Сколько тебе лет?", "Как тебя зовут?", "Дежурство спокойное?", "", "   "):
        assert classify_recall_question(q) is RecallQuestionKind.OTHER, q
