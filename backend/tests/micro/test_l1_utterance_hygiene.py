# path: backend/tests/micro/test_l1_utterance_hygiene.py
# Назначение: проверка гигиены реплики (Л1): срез эха директив и рамки
#   протокола, сохранение чистой речи, честная пустота на мусорном входе.
# Зависимости: app.services.verbalization.utterance_hygiene.
# Основные сущности: sanitize_utterance.

from app.services.verbalization.utterance_hygiene import sanitize_utterance


def test_directive_echo_stripped() -> None:
    # Б-3: ретрай секрет-гейта скопировал директиву в реплику.
    raw = "[СТРОГО: предыдущая попытка раскрывала чужую тайну. НИ СЛОВА.]\nНе знаю, о чём ты."
    assert sanitize_utterance(raw) == "Не знаю, о чём ты."


def test_frame_stripped() -> None:
    # Б-4: рамка протокола в нарративе.
    raw = "Действие игрока: взаимодействие с Купец Горан\nКупец Горан повёрнут к игроку и улыбается."
    assert sanitize_utterance(raw) == "Купец Горан повёрнут к игроку и улыбается."


def test_clean_text_intact() -> None:
    raw = "Кузнец Орм молчит по-прежнему, не отводя взгляд от кузнечного огня."
    assert sanitize_utterance(raw) == raw


def test_all_tags_input_is_empty() -> None:
    assert sanitize_utterance("[ТАЙНА — ПРАВИЛО ЭТОЙ РЕПЛИКИ] ...") == ""
    assert sanitize_utterance("") == ""
    assert sanitize_utterance(None) == ""


def test_mid_text_tags_stripped() -> None:
    raw = "Первая строка.\n[СЕКРЕТ — НЕ РАСКРЫВАТЬ] у тебя есть тайна\nВторая строка."
    assert sanitize_utterance(raw) == "Первая строка.\nВторая строка."
