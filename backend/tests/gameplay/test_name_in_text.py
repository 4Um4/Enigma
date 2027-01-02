# path: backend/tests/gameplay/test_name_in_text.py
# Назначение: плейтест 2027-01-02 — самопредставление «Я — ЛЮСЬА» не узналось
#     (регистр + падежи + опечатка модели) и NPC остался «Незнакомцем» в
#     журнале. Гейт: _name_in_text ловит имя в капсе, падежах и с опечаткой;
#     не ловит случайные слова («люстра», «гора дров»).
# Зависимости: app.services.events.npc_dialogue_subscriber._name_in_text
# Запуск: cd backend; python -m pytest tests/gameplay/test_name_in_text.py -q

import pytest

from app.services.events.npc_dialogue_subscriber import _name_in_text


@pytest.mark.parametrize(
    "name,text,want",
    [
        # точное вхождение (старый контракт)
        ("Люся", "Меня зовут Люся", True),
        # капс (LLM любит КАПС в самопредставлении)
        ("Люся", "Я — ЛЮСЯ, официантка", True),
        # опечатка модели (ЛЮСЬА вместо ЛЮСЯ) — Левенштейн <= 2, слово >= 5
        ("Люся", "Я — ЛЮСЬА, официантка", True),
        # падеж (pymorphy3, формы не прописываются вручную)
        ("Люся", "Люсю вы видели?", True),
        ("Торнин", "торнина спроси", True),
        ("Торнин", "Торнин? Не знаю", True),
        # ложные срабатывания запрещены
        ("Люся", "люстра висит над столом", False),
        ("Горан", "гора дров у камина", False),
        ("Орм", "Ома рядом", False),
        ("Люся", "Работа важнее разговоров", False),
        # пустые входы
        ("", "текст", False),
        ("Люся", "", False),
    ],
)
def test_name_in_text(name, text, want):
    assert _name_in_text(name, text) is want, (name, text)
