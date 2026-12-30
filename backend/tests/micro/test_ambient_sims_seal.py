# -*- coding: utf-8 -*-
# path: backend/tests/micro/test_ambient_sims_seal.py
# Назначение: страж AMBIENT-SIMS-SEAL (вердикт Мастера 2026-12-30): детерминированные
#             ambient-реплики (Sims-слой «Монахиня убежала с наёмником») в игру не идут —
#             входы в файл фраз обрублены на исполнении (task_scheduler); слой остаётся
#             сборником/учебным материалом. Поведенческая проверка (без reload-трюков):
#             задачи подаются прямо в ambient-очередь (истинный путь канала).
# Зависимости: pytest, TaskScheduler, constants
# Основные сущности: TestAmbientSimsSeal

import pytest

import app.domain.constants as constants
from app.services.game_loop.task_scheduler import TaskScheduler


def _scene(tick: int, tasks: list) -> dict:
    # PACING-порог: game_time >= 600 (см. test_task_scheduler_ambient_determinism)
    return {"tick": tick, "game_time_seconds": 1000.0 + float(tick) * 10.0, "pending_tasks": tasks}


def _ambient_task(speaker: str, target: str, tick: int = 1, counter: int = 0) -> dict:
    return {
        "kind": "dialogue",
        "task_id": f"task-{tick}-{speaker}-{counter}-dlg",
        "tick": tick,
        "counter": counter,
        "owner_id": speaker,
        "target_ids": [target],
        "priority": 3,
        "payload": {
            "intent_type": "offer_job",
            "target_id": target,
            "emotional_state": "нейтрально",
            "exposure_semantic": "normal",
        },
    }


def _enqueue_ambient(s: TaskScheduler, speaker: str, target: str, game_time: float) -> None:
    """Прямая подача в ambient-очередь (истинный путь канала, минуя
    submit-классификацию, которая теперь ведёт LLM-интеры в canonical)."""
    s._dialogue_queue.enqueue(
        task_type="ambient",
        payload={"speaker_id": speaker, "task_dict": _ambient_task(speaker, target)},
        priority=3,
        game_time_seconds=game_time,
    )


class TestAmbientSimsSeal:
    def test_sealed_by_default_no_replica_in_game(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Запечатанный слой: ambient-задача из очереди НЕ даёт реплики в игре.
        Специально — вердикт Мастера (входы в файл фраз обрублены)."""
        monkeypatch.setattr(constants, "AMBIENT_SIMS_INGAME", False)
        ts = TaskScheduler()
        ss = _scene(1, [])
        _enqueue_ambient(ts, "merchant_goran", "maid_lusya", 1010.0)
        ts.execute_pending(ss, "Open_road")
        ts.drain_task_worker_outbox(ss)
        assert ss.get("recent_dialogues", []) == [], (
            "запечатанный Sims-слой не должен публиковать реплики в игру"
        )

    def test_flag_open_channel_works(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Открытый флагом канал (только тесты) исполняется как прежде."""
        monkeypatch.setattr(constants, "AMBIENT_SIMS_INGAME", True)
        ts = TaskScheduler()
        ss = _scene(1, [])
        _enqueue_ambient(ts, "merchant_goran", "maid_lusya", 1010.0)
        ts.execute_pending(ss, "Open_road")
        ts.drain_task_worker_outbox(ss)
        assert len(ss.get("recent_dialogues", [])) == 1
