# path: /backend/tests/micro/test_speech_pair_pacing.py
# Назначение: Страж парного пейсинга SpeechScheduler (стык ADR-O-343/ADR-470).
# Гонка 2026-12-30 (IPT INV-DIALOGUE-E2E, флак ~1/3): окно пейсинга актора
# открывалось в тот же тик, что окно агенды (болтовня с «unknown»), агендная
# задача всплывала из очереди первой и обновляла last_speech актора — прямой
# разговор NPC→NPC с другим адресатом голодал десятки кругов по 300 game-сек.
# Фикс: для NPC→NPC canonical гейт идёт по ПАРЕ (_pair_last_speech_ts),
# не по актору. Пейсинг игрока (120) и ambient (600) не тронуты.
# Времена в тестах крупные (1000+), т.к. дефолтный last=0 честно душит
# первые 300 game-сек мира (легаси-поведение, см. docstring admit).
# Зависимости: pytest, app.services.game_loop.speech_scheduler.SpeechScheduler
# Основные сущности: test_pair_independent_from_agenda, test_pair_pace_tempo,
# test_player_pacing_untouched.

import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

from app.services.game_loop.speech_scheduler import SpeechScheduler


def _task(speaker: str, target: str, intent: str = "talk", topic: str = "тема") -> dict:
    return {
        "owner_id": speaker,
        "kind": "dialogue",
        "payload": {"target_id": target, "intent_type": intent, "topic": topic},
    }


def test_pair_independent_from_agenda() -> None:
    """Агенда A→C не перехватывает окно разговора A→B (корень флака 2026-12-30)."""
    s = SpeechScheduler()
    admitted, reason = s.admit(_task("A", "B"), game_time_seconds=1000.0)
    assert admitted, f"первая реплика пары должна быть допущена: {reason}"

    # КЛЮЧЕВАЯ проверка гонки: раньше actor-pacing (101-1000 < 120) душил
    # агенду, а агенда в очереди перехватывала окно у пары A→B — вечное
    # голодание. Теперь агенда к другому адресу оценивается по СВОЕЙ паре.
    admitted, reason = s.admit(_task("A", "C", topic="болтовня"), game_time_seconds=1001.0)
    assert admitted, f"агенда к другому адресу задушена: {reason}"

    # Повтор в пару A→B без паузы — душится ПАРОЙ (не актором).
    ok, _ = s.admit(_task("A", "B"), game_time_seconds=1002.0)
    assert not ok, "повтор в пару через 2 game-сек должен душиться парой"


def test_pair_pace_tempo() -> None:
    """Темп разговора задаёт пара: <300 game-сек — DENY, ≥300 — ADMIT."""
    s = SpeechScheduler()
    assert s.admit(_task("A", "B"), game_time_seconds=1000.0)[0]
    ok, _ = s.admit(_task("A", "B"), game_time_seconds=1100.0)
    assert not ok, "повтор в пару через 100 game-сек должен душиться парой"
    ok, reason = s.admit(_task("A", "B"), game_time_seconds=1301.0)
    assert ok, f"пара остыла (t=1301: 301 ≥ 300): {reason}"


def test_player_pacing_untouched() -> None:
    """Реплики игроку гейтятся по актору (120), pair-логика их не касается."""
    s = SpeechScheduler()
    assert s.admit(_task("A", "player"), game_time_seconds=1000.0)[0]
    ok, _ = s.admit(_task("A", "player"), game_time_seconds=1050.0)
    assert not ok, "повтор спикеру через 50 game-сек (<120) — PACING"
    ok, reason = s.admit(_task("A", "player", topic="другая тема"), game_time_seconds=1200.0)
    assert ok, f"актор остыл (200 ≥ 120 при t=1200): {reason}"


if __name__ == "__main__":
    test_pair_independent_from_agenda()
    test_pair_pace_tempo()
    test_player_pacing_untouched()
    print("OK: pair pacing guards passed")
