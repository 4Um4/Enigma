"""path: /project/backend/tests/micro/test_dlg2_conversation_continuity.py

Назначение: DLG-GC-02 — состояния беседы 5+ ходов без повторного greeting,
    гвардия повторного самопредставления, якоря анафоры из контекста сессии,
    продолжение собственной мысли и сохранение знакомства через 50 тиков
    (§3.6 DLG-L2, §9.3i). PLL-free, детерминированный.
Зависимости: app.services.memory.dialogue_session,
    app.services.memory.memory_manager,
    app.services.events.player_speech_act_subscriber,
    app.services.events.npc_speech_act_subscriber,
    app.services.npc.dialogue_impulse,
    tests.sandbox.scenarios.dlg0_golden_corpus.
Основные сущности: тестыDLG-2 continuity.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any, List
from unittest.mock import MagicMock

from app.domain.events import EventDTO
from app.services.events.event_types import EventType
from app.services.events.npc_speech_act_subscriber import NpcSpeechActSubscriber
from app.services.events.player_speech_act_subscriber import PlayerSpeechActSubscriber
from app.services.memory.memory_manager import MemoryManager
from app.services.npc.dialogue_impulse import extract_last_player_line
from tests.sandbox.scenarios.dlg0_golden_corpus import CORPUS, _run_scenario

CAMPAIGN = "dlg2_test"
NPC = "tavern_keeper_tornin"


def _manager() -> MemoryManager:
    return MemoryManager(MagicMock(), data_dir="dlg2_test_data")


def _spoke_event(acts: List[dict], event_id: str, *, source: str, target_id: str) -> EventDTO:
    return EventDTO.create(
        event_type=EventType.PLAYER_SPOKE.value if source == "player" else EventType.NPC_SPOKE.value,
        source=source,
        payload={"target_id": target_id, "semantic_acts": acts},
        event_id=event_id,
    )


def test_five_plus_turns_mark_continuation_target_without_repeated_greeting() -> None:
    """5+ ходов: промпт помечает свою последнюю реплику и запрещает повтор greeting."""
    mm = _manager()
    turns = [
        ("player", "Здравствуйте, я Мю."),
        (NPC, "Добрый день. Что прикажете?"),
        ("player", "Расскажи про метель."),
        (NPC, "Метель в прошлом году была страшная, крышу сорвало."),
        ("player", "А что случилось потом?"),
        (NPC, "Потом мы заделали крышу, но следы в подвале остались."),
    ]
    for tick, (speaker, text) in enumerate(turns, start=1):
        mm.add_dialogue_turn(CAMPAIGN, NPC, speaker, text, target_id=NPC, tick=tick)

    block = mm.get_stm_prompt_block(CAMPAIGN, NPC)
    assert "Твоя последняя реплика" in block
    assert "Потом мы заделали крышу" in block
    assert "не повторяй приветствие" in block
    assert "[Состояние беседы]" in block
    # Маркер продолжения добавлен отдельной строкой: извлечение реплики игрока не сломано.
    assert extract_last_player_line(block) == "А что случилось потом?"
    session = mm.get_dialogue_session(CAMPAIGN, NPC)
    assert session.thought_state == turns[-1][1]


def test_player_self_introduction_once_across_distinct_event_ids() -> None:
    """DLG-L2: два SELF_INTRO с разными event_id → 1 claim, знакомство в промпте."""
    mm = _manager()
    sub = PlayerSpeechActSubscriber(
        memory_manager=mm,
        campaign_id_provider=lambda: CAMPAIGN,
        tick_provider=lambda: 3,
    )
    for event_id in ("evt-intro-1", "evt-intro-2"):
        sub.on_player_spoke(
            _spoke_event(
                [{"type": "SELF_INTRODUCTION", "params": {"name": "Мю"}}],
                event_id,
                source="player",
                target_id=NPC,
            )
        )
    session = mm.get_dialogue_session(CAMPAIGN, NPC)
    assert len(session.claims) == 1
    assert session.known_names == {"player": "Мю"}
    block = mm.get_stm_prompt_block(CAMPAIGN, NPC)
    assert "Уже представились: player → «Мю»" in block
    assert "не переспрашивай имя" in block


def test_npc_self_introduction_repeat_guard_symmetric() -> None:
    """DLG-L1/L2: NPC-путь дедуплицирует повторное представление так же, как PLAYER."""
    mm = _manager()
    sub = NpcSpeechActSubscriber(
        memory_manager=mm,
        campaign_id_provider=lambda: CAMPAIGN,
        tick_provider=lambda: 4,
    )
    for event_id in ("evt-npc-1", "evt-npc-2"):
        sub.on_npc_spoke(
            _spoke_event(
                [{"type": "SELF_INTRODUCTION", "params": {"name": "Торнин"}}],
                event_id,
                source=NPC,
                target_id="player",
            )
        )
    session = mm.get_dialogue_session(CAMPAIGN, NPC, partner_id="player")
    assert len(session.claims) == 1
    assert session.known_names == {NPC: "Торнин"}
    assert "Уже представились" in session.to_prompt_block()


def test_name_correction_withdraws_previous_intro() -> None:
    """Смена имени тем же speaker отзывает прежний intro-claim и обновляет якорь."""
    mm = _manager()
    sub = PlayerSpeechActSubscriber(
        memory_manager=mm,
        campaign_id_provider=lambda: CAMPAIGN,
        tick_provider=lambda: 5,
    )
    for event_id, name in (("evt-a", "Мю"), ("evt-b", "Люся")):
        sub.on_player_spoke(
            _spoke_event(
                [{"type": "SELF_INTRODUCTION", "params": {"name": name}}],
                event_id,
                source="player",
                target_id=NPC,
            )
        )
    session = mm.get_dialogue_session(CAMPAIGN, NPC)
    assert session.known_names == {"player": "Люся"}
    assert sum(c.status == "open" for c in session.claims) == 1
    assert sum(c.status == "withdrawn" for c in session.claims) == 1
    assert "«Люся»" in session.to_prompt_block()
    assert "«Мю»" not in session.to_prompt_block()


def test_anaphora_anchors_addressed_followup_and_return_to_topic() -> None:
    """Анафора разрешается по якорям сессии: тема, собеседник, открытый вопрос."""
    mm = _manager()
    session = mm.get_dialogue_session(CAMPAIGN, NPC)
    session.add_self_introduction("player", "Мю", tick=1, event_id="evt-1")
    mm.add_dialogue_turn(CAMPAIGN, NPC, "player", "расскажи о метели", tick=2)
    mm.add_dialogue_turn(CAMPAIGN, NPC, NPC, "Метель? Да, в прошлом году была страшная.", tick=3)
    session.add_open_question("где ключ от подвала?", "player", NPC, tick=3)
    for tick in range(4, 14):
        mm.add_dialogue_turn(CAMPAIGN, NPC, "player", "какая погода?", tick=tick)
        mm.add_dialogue_turn(CAMPAIGN, NPC, NPC, "Снег идёт.", tick=tick)
    mm.add_dialogue_turn(CAMPAIGN, NPC, "player", "так что насчёт той метели?", tick=14)

    block = mm.get_stm_prompt_block(CAMPAIGN, NPC)
    assert "метел" in block.lower(), "возврат к теме не сохранился в блоке"
    assert "Разрешай местоимения" in block
    assert "собеседник — Мю" in block
    assert "тема — weather" in block
    assert "где ключ от подвала?" in block


def test_acquaintance_survives_clear_50_ticks_and_purge_on_new_game() -> None:
    """Через 50 тиков новая беседа не начинается с повторного знакомства."""
    mm = _manager()
    sub = PlayerSpeechActSubscriber(
        memory_manager=mm,
        campaign_id_provider=lambda: CAMPAIGN,
        tick_provider=lambda: 1,
    )
    sub.on_player_spoke(
        _spoke_event(
            [{"type": "SELF_INTRODUCTION", "params": {"name": "Мю"}}],
            "evt-intro",
            source="player",
            target_id=NPC,
        )
    )
    mm.add_dialogue_turn(CAMPAIGN, NPC, "player", "Привет", tick=1)
    mm.add_dialogue_turn(CAMPAIGN, NPC, NPC, "Здравствуйте", tick=2)

    mm.clear_dialogue_session(CAMPAIGN, NPC)
    session = mm.get_dialogue_session(CAMPAIGN, NPC)
    assert session.is_empty, "ход беседы должен очиститься"
    assert session.known_names == {"player": "Мю"}
    assert len(session.claims) == 1
    assert not session.add_self_introduction("player", "Мю", tick=51, event_id="evt-intro-again")

    # Новый разговор на тике 51: знакомство в блоке, продолжения старой мысли нет.
    mm.add_dialogue_turn(CAMPAIGN, NPC, "player", "Я вернулся", tick=51)
    block = mm.get_stm_prompt_block(CAMPAIGN, NPC)
    assert "Уже представились: player → «Мю»" in block
    assert "Твоя последняя реплика" not in block
    assert "Беседа уже идёт — не повторяй приветствие" in block

    # Новая игра (reset_campaign_state) стирает и устойчивое знакомство.
    mm.reset_campaign_state(CAMPAIGN)
    after_reset = mm.get_dialogue_session(CAMPAIGN, NPC)
    assert after_reset.known_names == {}
    assert after_reset.claims == []
    assert after_reset.is_empty


def test_dlg0_corpus_repeat_guard_scenario_stays_green() -> None:
    """DLG-GC-00: dlg-016 (2× SELF_INTRO) теперь PASS, US-базовый не деградировал."""
    scenario = next(s for s in CORPUS if s.scenario_id == "dlg-016")
    result = _run_scenario(scenario)
    assert all(c.passed for c in result.checks if c.applicable), (
        f"dlg-016 должен быть PASS: {[(c.check_id, c.detail) for c in result.checks]}"
    )


# ── DLG-2 этап 2: жёсткий гвард повторного greeting (DialogueExecutor) ───────


def _greeting_executor(mm: MemoryManager):
    from app.services.execution.dialogue_executor import DialogueExecutor

    mock_router = MagicMock()
    mock_router.request_for_agent.return_value = "Привет!"
    executor = DialogueExecutor(router=mock_router, memory_manager=mm)
    mock_validation = MagicMock()
    mock_validation.is_fallback = False
    mock_validation.text = "Привет!"
    executor._validator = MagicMock()
    executor._validator.validate.return_value = mock_validation
    return executor


def _greeting_task(intent_type: str):
    from app.domain.communication import DialogueRequest, ExposureLevel
    from app.domain.execution import QueuedTask

    req = DialogueRequest(
        topic="greeting", target_id="player", exposure=ExposureLevel.from_semantic("normal"), intent_type=intent_type
    )
    return QueuedTask(
        task_id="t-dlg2",
        tick=10,
        counter=1,
        kind="dialogue",
        priority=1,
        state="pending",
        creator_system="test",
        owner_id=NPC,
        target_ids=["player"],
        payload=req,
        created_tick=10,
        campaign_id=CAMPAIGN,
    )


def test_active_conversation_greeting_demoted_to_talk(caplog) -> None:
    """DLG-GC-02: greeting при живой беседе (buffer непуст) понижается до talk."""
    import logging

    mm = _manager()
    mm.add_dialogue_turn(CAMPAIGN, NPC, "player", "Привет, я Мю", tick=1)
    mm.add_dialogue_turn(CAMPAIGN, NPC, NPC, "Здравствуйте", tick=2)
    executor = _greeting_executor(mm)
    with caplog.at_level(logging.WARNING, logger="app.services.execution.dialogue_executor"):
        text = executor._generate_with_router(_greeting_task("greeting"), _greeting_task("greeting").payload)
    assert text == "Привет!"
    assert any("[DLG-L2]" in r.message for r in caplog.records), "greeting не понижен при активной беседе"


def test_new_conversation_after_clear_keeps_greeting(caplog) -> None:
    """Новая беседа после clear (знакомство пережито, буфер пуст) — greeting остаётся."""
    import logging

    mm = _manager()
    mm.get_dialogue_session(CAMPAIGN, NPC).add_self_introduction("player", "Мю", tick=1, event_id="evt-1")
    mm.add_dialogue_turn(CAMPAIGN, NPC, "player", "Привет", tick=1)
    mm.add_dialogue_turn(CAMPAIGN, NPC, NPC, "Здравствуйте", tick=2)
    mm.clear_dialogue_session(CAMPAIGN, NPC)
    executor = _greeting_executor(mm)
    with caplog.at_level(logging.WARNING, logger="app.services.execution.dialogue_executor"):
        task = _greeting_task("greeting")
        text = executor._generate_with_router(task, task.payload)
    assert text == "Привет!"
    assert not any("[DLG-L2]" in r.message for r in caplog.records), "новая беседа ложно сочтена активной"
