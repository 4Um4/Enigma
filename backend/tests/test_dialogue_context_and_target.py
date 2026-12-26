# backend/tests/test_dialogue_context_and_target.py
"""
cd backend
python -m pytest tests/test_dialogue_context_and_target.py -v
"""

from unittest.mock import MagicMock

import pytest
from app.domain.communication import DialogueRequest, ExposureLevel
from app.domain.execution import QueuedTask, TaskKind, TaskPriority
from app.services.execution.dialogue_executor import DialogueExecutor


@pytest.fixture
def mock_router():
    router = MagicMock()
    router.request_for_agent.return_value = "Привет."
    return router


@pytest.fixture
def mock_context_provider():
    # Возвращаем богатый контекст с voice_profile и backstory
    def _provider(camp_id, npc_id):
        if npc_id == "maid_lusya":
            return {
                "name": "Люся",
                "description": "Служанка",
                "voice_profile": "Тихо, запинаясь",
                "backstory": "Работает у Торнина 3 года",
                "author_notes": "Никогда не признаётся в связях с ворами",
            }
        if npc_id == "guard_borko":
            return {"name": "Борко", "description": "Стражник"}
        return {"name": npc_id, "description": ""}

    return _provider


def _make_task(target_id="guard_borko", owner_id="maid_lusya"):
    req = DialogueRequest(topic="работа", target_id=target_id, exposure=ExposureLevel.from_semantic("normal"))
    return QueuedTask(
        task_id="t1",
        tick=1,
        counter=1,
        kind=TaskKind.DIALOGUE,
        owner_id=owner_id,
        campaign_id="c1",
        priority=TaskPriority.NORMAL,
        payload=req,
    )


def test_dialogue_executor_uses_voice_profile_and_resolves_target_name(mock_router, mock_context_provider):
    # NAME-GATE (ADR-O-409/DEF-KNOW): имя цели в промпте — только если viewer
    # знает entity. Канон знания: seed-граф отношений (village-relations).
    # Для L-05-проверки резолва viewer знает Борко; mm-мок покрывает прочие
    # каналы executor'а (pressure/stm/narrative) нейтральными значениями.
    mm = MagicMock()
    mm.get_relationships.return_value = {"maid_lusya": {"guard_borko": {"w": 1}}}
    mm.get_dialogue_pressure.return_value = 0.0
    mm.get_dialogue_session_pair.return_value = None
    mm.get_stm_prompt_block_pair.return_value = ""
    mm.load_narrative_from_sqlite.return_value = []
    executor = DialogueExecutor(router=mock_router, context_provider=mock_context_provider, memory_manager=mm)
    task = _make_task()

    list(executor.execute(task))

    # Проверяем, что роутер был вызван с правильным промптом
    args, kwargs = mock_router.request_for_agent.call_args
    user_prompt = kwargs.get("prompt", "")

    # L-03: voice_profile и backstory должны быть в промпте
    assert "Тихо, запинаясь" in user_prompt, f"voice_profile не попал в промпт: {user_prompt}"
    assert "Работает у Торнина 3 года" in user_prompt, f"backstory не попал в промпт: {user_prompt}"

    # L-05: target_id резолвится в имя через NAME-GATE (знает → «Борко»)
    assert "Борко" in user_prompt, f"Имя цели не резолвнулось: {user_prompt}"
    assert "guard_borko" not in user_prompt, f"ID цели утёк в промпт: {user_prompt}"


def test_dialogue_executor_name_gate_masks_unknown(mock_router, mock_context_provider):
    # DEF-KNOW: viewer без знания entity (пустой seed-граф, нет клеймов/нарратива)
    # → fail-closed маска «незнакомец» в промпте; ID не утекает.
    mm = MagicMock()
    mm.get_relationships.return_value = {}
    mm.get_dialogue_pressure.return_value = 0.0
    mm.get_dialogue_session_pair.return_value = None
    mm.get_stm_prompt_block_pair.return_value = ""
    mm.load_narrative_from_sqlite.return_value = []
    executor = DialogueExecutor(router=mock_router, context_provider=mock_context_provider, memory_manager=mm)
    task = _make_task()

    list(executor.execute(task))

    args, kwargs = mock_router.request_for_agent.call_args
    user_prompt = kwargs.get("prompt", "")
    assert "незнакомец" in user_prompt, f"Маска незнания не в промпте: {user_prompt}"
    assert "guard_borko" not in user_prompt, f"ID цели утёк в промпт: {user_prompt}"
    assert "Борко" not in user_prompt, f"Имя известно без знания (нарушение DEF-KNOW): {user_prompt}"
