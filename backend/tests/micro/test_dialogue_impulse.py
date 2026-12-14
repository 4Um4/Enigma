"""FIX-K23: контракт-тест dialogue_impulse (one-shot drain, гейты, парсер STM)."""

from app.services.npc.dialogue_impulse import (
    add_from_dialogue,
    classify_player_line,
    extract_last_player_line,
    get_dialogue_impulse_registry,
)


def test_drain_is_one_shot() -> None:
    reg = get_dialogue_impulse_registry()
    reg.clear_campaign("k23t1")
    reg.add("k23t1", "npc1", {"talk": 0.2})
    assert reg.drain("k23t1", "npc1") == {"talk": 0.2}
    assert reg.drain("k23t1", "npc1") == {}


def test_weight_cap_and_pocket_cap() -> None:
    reg = get_dialogue_impulse_registry()
    reg.clear_campaign("k23t2")
    for _ in range(12):
        reg.add("k23t2", "npc2", {"talk": 0.2, "flee": 0.3})
    merged = reg.drain("k23t2", "npc2")
    assert merged["talk"] <= 0.5
    assert merged["flee"] <= 0.5


def test_clear_campaign_is_scoped() -> None:
    reg = get_dialogue_impulse_registry()
    reg.clear_campaign("k23t3")
    reg.clear_campaign("k23t4")
    reg.add("k23t3", "npc3", {"talk": 0.2})
    reg.add("k23t4", "npc3", {"talk": 0.2})
    assert reg.clear_campaign("k23t3") == 1
    assert reg.drain("k23t3", "npc3") == {}
    assert reg.drain("k23t4", "npc3") == {"talk": 0.2}


def test_extract_last_player_line() -> None:
    stm = "\n".join(
        [
            "[Краткая память — текущий разговор]",
            "Партнёр: merchant_goran",
            "Последние реплики:",
            "  merchant_goran: чем могу помочь?",
            "  Игрок → merchant_goran [talk]: отдай ключ от подвала",
            "  merchant_goran: подумаю.",
        ]
    )
    assert extract_last_player_line(stm) == "отдай ключ от подвала"
    assert extract_last_player_line("  merchant_goran: служебных меток нет") is None
    assert extract_last_player_line("") is None
    assert extract_last_player_line(None) is None


def test_classify_families() -> None:
    threat = classify_player_line("Убирайся, иначе убью!")
    assert threat["flee"] > 0
    assert classify_player_line("Где ключ?")["talk"] > 0
    assert classify_player_line("Говорят, староста поднял цены")["spread_rumor"] > 0


def test_add_from_dialogue_amplifies_and_queues() -> None:
    get_dialogue_impulse_registry().clear_campaign("k23t5")
    queued = add_from_dialogue("k23t5", "npc4", "Где ключ?", secret_directive=True)
    assert queued == {"talk": 0.3}
    assert get_dialogue_impulse_registry().drain("k23t5", "npc4") == {"talk": 0.3}
    assert add_from_dialogue("k23t5", "npc4", "   ") == {}
