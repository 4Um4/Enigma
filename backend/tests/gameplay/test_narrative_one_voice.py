# path: backend/tests/gameplay/test_narrative_one_voice.py
# Назначение: «Один голос на персонажа» (критика №3 аудита; плейтест
#     2027-01-02: Рассказчик публиковал «Горан: Друг мой!...», «Люся: Я Кайн
#     — путешественник»). Гейт: строки прямого голоса NPC изымаются из
#     нарратива; проза и неизвестные префиксы остаются; пустой вход честен.
# Зависимости: app.services.verbalization.narrative_speech_filter
# Запуск: cd backend; python -m pytest tests/gameplay/test_narrative_one_voice.py -q

from app.services.verbalization.narrative_speech_filter import strip_npc_direct_speech

_NAMES = ["Горан", "Люся", "Кузнец Орм", "Тень"]


def test_prefixed_line_removed():
    text = "Горан поднимает взгляд от расстегнутого пейджера.\nГоран: Друг мой! Какой нелегкий день сегодня.\nВ углу тень шевелится."
    cleaned, removed = strip_npc_direct_speech(text, _NAMES)
    assert "Друг мой" not in cleaned
    assert "Горан поднимает взгляд" in cleaned
    assert "тень шевелится" in cleaned
    assert len(removed) == 1


def test_player_echo_as_npc_removed():
    """Эхо-клон: DM повторил вопрос игрока от имени NPC («Люся: Я Кайн...»)."""
    text = "Люся: Я Кайн — путешественник. Вы кто?\nСвеча трещит."
    cleaned, removed = strip_npc_direct_speech(text, _NAMES)
    assert "Я Кайн" not in cleaned
    assert removed and "Люся" in removed[0]


def test_first_word_form_matches():
    """Первое слово полного имени — тоже захват («Кузнец Орм: ...»)."""
    text = "Кузнец Орм: Работа важнее.\n"
    cleaned, removed = strip_npc_direct_speech(text, _NAMES)
    assert cleaned == "" and removed


def test_prose_and_unknown_prefix_kept():
    text = "Горан повёрнут к игроку и внимательно слушает.\nНезнакомец: Кто это?\nТорнину отдали заказ."
    cleaned, removed = strip_npc_direct_speech(text, _NAMES)
    assert "внимательно слушает" in cleaned
    assert "Незнакомец: Кто это?" in cleaned  # не имя вселенной — не трогаем
    assert "отдали заказ" in cleaned
    assert removed == []


def test_dash_lead_removed():
    text = "— Горан: Подходи, не бойся.\nОгонь потрескивает."
    cleaned, removed = strip_npc_direct_speech(text, _NAMES)
    assert "Подходи" not in cleaned and removed


def test_empty_and_no_names():
    assert strip_npc_direct_speech("", _NAMES) == ("", [])
    text = "Тишина."
    assert strip_npc_direct_speech(text, []) == (text, [])
