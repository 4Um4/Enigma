# path: backend/tests/micro/test_p4_desire_recall.py
# Назначение: п.4 подшаг 2 — семантический recall желаний: классификатор
#   вопроса о мечтах is_desire_question — единственная дверь desire/fantasy
#   в lived-блок; вне вопроса о мечтах авторские желания не конкурируют
#   с прожитой жизнью (инертность эталона rules_p4_base_a).
# Зависимости: app.domain.desire (чистый домен).
# Основные сущности: is_desire_question, _DESIRE_Q_ROOTS.

from app.domain.desire import _DESIRE_Q_ROOTS, is_desire_question


def test_positive_dream_forms() -> None:
    for q in (
        "Люся, о чём ты мечтаешь?",
        "А какие у тебя мечты?",
        "Ты грезишь о чём-нибудь?",
        "К чему стремишься?",
        "Что планируешь дальше?",
        "Есть мысли о будущем?",
    ):
        assert is_desire_question(q), q


def test_wish_question_forms() -> None:
    # Живой язык: прямые вопросы желания открывают ту же дверь.
    assert is_desire_question("Чего ты хочешь на самом деле?")
    assert is_desire_question("Ты хочешь отсюда уехать?")


def test_negative_forms_inert() -> None:
    # Эталонные вопросы (rules_p4_base_a): дверь закрыта — буст не срабатывает.
    for q in (
        "Люся, кем тебе приходился Торнин?",
        "Что стражник Борко делал у кухни, когда Орм приходил?",
        "Сколько ты уже работаешь у Торнина?",
        "Дежурство сегодня спокойное?",
        "",
    ):
        assert not is_desire_question(q), q


def test_roots_are_lowercase_stems() -> None:
    for root in _DESIRE_Q_ROOTS:
        assert root == root.lower()
        assert len(root) >= 4
