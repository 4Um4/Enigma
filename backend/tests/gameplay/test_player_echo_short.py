# path: backend/tests/gameplay/test_player_echo_short.py
# Назначение: плейтест 2027-01-02 — «попугай»: дословный повтор короткой
#     реплики игрока («Вы кто?») проходил порог 15 символов и публиковался
#     как реплика NPC. Гейт: дословное вхождение реплики игрока — эхо при
#     любой длине >= 4 симв.; естественный ответ на тему — не эхо.
# Зависимости: app.services.verbalization.response_validator
# Основные сущности: test_verbatim_short_echo, test_topic_answer_not_echo
# Запуск: cd backend; python -m pytest tests/gameplay/test_player_echo_short.py -q

from dataclasses import dataclass, field
from uuid import uuid4

from app.services.verbalization.response_validator import ResponseValidator


@dataclass
class _Contract:
    """Минимальный NPC-контракт (форма dialogue_executor.NpcContract)."""

    system_prompt: str = ""
    user_prompt: str = ""
    max_sentences: int = 4
    contract_id: str = field(default_factory=lambda: uuid4().hex[:8])
    _forbidden_tuple: tuple = ()

    @property
    def forbidden_actions(self) -> list:
        return list(self._forbidden_tuple)

    @property
    def violation_markers(self) -> dict:
        return {}


def _v():
    return ResponseValidator(_Contract())


def test_verbatim_short_echo():
    v = _v()
    recent = "Игрок: Вы кто?\nОрм: Итак... Ты кто?"
    assert v._is_player_echo("Вы кто?", recent), "дословный повтор короткой реплики не пойман"


def test_verbatim_echo_inside_answer():
    v = _v()
    recent = "Игрок: А как вас зовут?\n"
    assert v._is_player_echo("А как вас зовут? — переспросил кузнец", recent)


def test_topic_answer_not_echo():
    """Ответ на тему вопроса — не эхо (NPC вправе отвечать на поднятую тему)."""
    v = _v()
    recent = "Игрок: А как вас зовут?\n"
    assert not v._is_player_echo("Я Люся, официантка этой таверны", recent)


def test_tiny_reply_not_echo():
    """Реплики короче 4 символов («Да», «А») не считаются эхом — слишком легко поймать честный ответ."""
    v = _v()
    recent = "Игрок: Да\n"
    assert not v._is_player_echo("Да, конечно", recent)


def test_normal_answer_not_echo():
    v = _v()
    recent = "Игрок: Ты чего молчишь?\nОрм: Работа важнее разговоров.\n"
    assert not v._is_player_echo("Работа важнее разговоров, друг мой", recent)
