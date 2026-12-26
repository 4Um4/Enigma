# path: backend/tests/micro/test_speaker_binding_c2.py
# Назначение: C2 «микрофон» — усиление enforce_speaker_binding (контракт
#   Мастера 2026-12-26). Адресат диалога = единственный говорящий в
#   dm_response; чужой NPC не подменяет его ни префиксом, ни повествованием
#   («Торнин поднялся со стула и сказал…»); чужие реакции — отдельный канал;
#   молчание адресата — структурированное отсутствие ответа (канон «…» +
#   status silence), без выдуманных реплик; правила детерминированы.
#   Без словарей запрещённых конструкций: только вселенная имён (DMFrame +
#   npc_positions). Примеры захватов — реальные тексты live-прогона
#   сценария 7 (live_hits7 шаги 3/5/9, live_c1verify шаги 9/12).
# Зависимости: pytest, app.services.verbalization.speaker_binding,
#   app.models.schemas (ChatTurnResponse.partner_silent).
# Основные сущности: тест-матрица enforce_speaker_binding (C2-приёмка).

from __future__ import annotations

from app.models.schemas import ChatTurnResponse
from app.services.verbalization.speaker_binding import (
    SILENCE_TEXT,
    STATUS_PASSTHROUGH,
    STATUS_REPLACED,
    STATUS_SILENCE,
    enforce_speaker_binding,
)

# Вселенная имён сцены (как в сцене таверны сценария 7; display-имена
# анкет — «Кузнец Орм», не «Орм»).
_SCENE = {
    "blacksmith_orm": {"name": "Кузнец Орм"},
    "tavern_keeper_torn": {"name": "Торнин Серебряная Луна"},
    "guard_borko": {"name": "Стражник Борко"},
    "merchant_goran": {"name": "Купец Горан"},
}

# Реальные реплики live-прогона (live_hits7).
ORM_REPLY = "Кузнец Орм: У меня дела. Мне нужен покой, чтобы ковать сталь."
ORM_SHORT = "Орм: У меня дела."  # короткая форма имени в реакции
GORAN_REPLY = "Купец Горан: Дорогой гость! Могу я вам предложить что-нибудь?"
ORM_SILENT = "Кузнец Орм: …"  # реакция-молчание — не реплика

# Реальные захваты live-прогона (live_hits7 шаг 5, шаг 3).
NARRATION_HIJACK = (
    "Торнин Серебряная Луна поднимается с кресла и стучит ладонью по столу, "
    "обращаясь к Орму: «Вот так, Орм? Ты знаешь, что это значит?»"
)
PREFIX_HIJACK = "Торнин Серебряная Луна: Ааа, что случилось? Тот парень был в твоей работе..."


def _bind(dm_text: str, reactions: list[str], partner: str = "blacksmith_orm"):
    return enforce_speaker_binding(
        dm_text=dm_text,
        reactions=reactions,
        partner_id=partner,
        frame_names={},
        scene_positions=_SCENE,
    )


# ── Приёмка 1: адресат отвечает (легитимные исходы) ─────────────────────────


def test_own_prefix_reply_passthrough() -> None:
    """Префикс адресата — реплика адресата, не трогаем."""
    out = _bind("Кузнец Орм: У меня дела. Мне нужен покой, чтобы ковать сталь.", [])
    assert out.status == STATUS_PASSTHROUGH
    assert out.text.startswith("Кузнец Орм:")
    assert "Торнин" not in out.text


def test_own_short_form_prefix_reply_passthrough() -> None:
    """Префикс в короткой форме имени («Орм: …») — тоже реплика адресата."""
    out = _bind("Орм: Отойди от наковальни.", [])
    assert out.status == STATUS_PASSTHROUGH


def test_narration_about_partner_passthrough() -> None:
    """Повествование о молчании адресата словами рассказчика — легитимно
    (live шаг 2: «Кузнец Орм молчит и продолжает ковать») — не трогаем."""
    out = _bind("Кузнец Орм молчит и продолжает ковать на своей наковальне.", [])
    assert out.status == STATUS_PASSTHROUGH
    assert "молчит" in out.text


def test_narration_about_scene_passthrough() -> None:
    """Повествование о сцене/игроке при заданном адресате — не трогаем."""
    out = _bind("Игрок обращается к кузнецу: «Кузнец, я здесь с важным делом.»", [])
    assert out.status == STATUS_PASSTHROUGH


# ── Приёмка 2: чужой NPC перехватывает — префикс и повествование ────────────


def test_hijack_prefix_replaced_by_partner_reply() -> None:
    """Префиксный захват («Торнин: …» при адресате Орме) → реальная реплика
    адресата (live шаг 3: захват префиксом «оставлено как есть» — закрыто)."""
    out = _bind(PREFIX_HIJACK, [GORAN_REPLY, ORM_REPLY])
    assert out.status == STATUS_REPLACED
    assert out.text == ORM_REPLY
    assert "Торнин" not in out.text


def test_hijack_narration_replaced_by_partner_reply() -> None:
    """Перехват повествованием («Торнин поднялся со стула и сказал…») —
    больше не жанр 2 «не трогаем»: при заданном адресате это захват."""
    out = _bind(NARRATION_HIJACK, [ORM_REPLY])
    assert out.status == STATUS_REPLACED
    assert out.text == ORM_REPLY
    assert "Торнин" not in out.text


def test_hijack_prefix_partner_silent() -> None:
    """Захват префиксом, реплик адресата нет (только чужая реакция) →
    структурное отсутствие ответа, НЕ чужой монолог (дыра :107–112)."""
    out = _bind(PREFIX_HIJACK, [GORAN_REPLY])
    assert out.status == STATUS_SILENCE
    assert out.text == SILENCE_TEXT
    assert "Торнин" not in out.text
    assert "Горан" not in out.text


def test_hijack_narration_partner_silent() -> None:
    """Прод-факт сценария 7 (шаг 5): Орм молчит → игроку показывали монолог
    Торнина. Теперь — структурное молчание, без фабрикации слов."""
    out = _bind(NARRATION_HIJACK, [])
    assert out.status == STATUS_SILENCE
    assert out.text == SILENCE_TEXT
    assert "Торнин" not in out.text


def test_partner_silence_reaction_is_not_a_reply() -> None:
    """Реакция адресата-молчание («Кузнец Орм: …») не подставляется вместо
    захваченного текста: слов нет — ответа нет."""
    out = _bind(PREFIX_HIJACK, [ORM_SILENT, GORAN_REPLY])
    assert out.status == STATUS_SILENCE
    assert out.text == SILENCE_TEXT


def test_partner_reply_found_by_short_form() -> None:
    """Реакция адресата в короткой форме («Орм: …» при display «Кузнец Орм»)
    находится — принадлежность реплики говорящему по вселенной имён."""
    out = _bind(NARRATION_HIJACK, [ORM_SHORT])
    assert out.status == STATUS_REPLACED
    assert out.text == ORM_SHORT


def test_own_prefix_silence_body_becomes_structured_silence() -> None:
    """Префикс адресата с телом-молчанием («Кузнец Орм: …») — реплики не
    было: структурное молчание, не префикс-заглушка."""
    out = _bind("Кузнец Орм: …", [])
    assert out.status == STATUS_SILENCE
    assert out.text == SILENCE_TEXT


# ── Приёмка 3/4: чужие реагируют самостоятельно, отдельным каналом ──────────


def test_independent_reactions_channel_untouched() -> None:
    """Несколько NPC реагируют независимо: реакции НЕ мутируются и НЕ
    вплетаются в dm_response — они остаются в своём канале."""
    reactions = [GORAN_REPLY, "Стражник Борко: Хааа... Чего тебе?", ORM_REPLY]
    snapshot = list(reactions)
    out = _bind(PREFIX_HIJACK, reactions)
    assert reactions == snapshot, "входные реакции не мутируются"
    assert out.text == ORM_REPLY
    assert "Горан" not in out.text and "Борко" not in out.text


def test_narration_without_partner_leaves_hijack_alone() -> None:
    """Урок r4: адресат НЕ задан → повествование с именами NPC легитимно
    (диалога нет — есть сцена); сторож не трогает."""
    out = enforce_speaker_binding(
        dm_text=NARRATION_HIJACK,
        reactions=[],
        partner_id="",
        frame_names={},
        scene_positions=_SCENE,
    )
    assert out.status == STATUS_PASSTHROUGH
    assert out.text == NARRATION_HIJACK


# ── Границы и отказоустойчивость ────────────────────────────────────────────


def test_empty_dm_text_passthrough() -> None:
    out = _bind("   ", [ORM_REPLY])
    assert out.status == STATUS_PASSTHROUGH
    assert out.reason == "empty_text"


def test_unknown_partner_name_passthrough() -> None:
    """Имя адресата не резолвится — сторож не роняет ответ (fail-open)."""
    out = _bind("Обычный вечер в таверне.", [], partner="unknown_entity_xyz")
    assert out.status == STATUS_PASSTHROUGH


def test_narration_lede_dash_still_caught() -> None:
    """Тире/отступ перед чужим именем — перехват не обходится оформлением."""
    out = _bind("— Торнин Серебряная Луна поднимается и говорит: «Вот так?»", [ORM_REPLY])
    assert out.status == STATUS_REPLACED
    assert out.text == ORM_REPLY


def test_scene_word_start_is_not_hijack() -> None:
    """«Кузнечный молот...» — не имя кузнеца: стем-формы в повествовании не
    матчат целые слова (ложный перехват исключён)."""
    out = _bind("Кузнечный молот лежит на наковальне. Звон металла стихает.", [])
    assert out.status == STATUS_PASSTHROUGH


def test_deterministic_repeat_same_inputs() -> None:
    """Повторный запуск с теми же входами — идентичный исход (детерминизм
    правил, приёмка C2)."""
    outs = [
        _bind(NARRATION_HIJACK, [ORM_REPLY, GORAN_REPLY]),
        _bind(NARRATION_HIJACK, [ORM_REPLY, GORAN_REPLY]),
    ]
    assert outs[0] == outs[1]
    assert outs[0].status == STATUS_REPLACED


# ── Структурированное отсутствие ответа доходит до контракта хода ───────────


def test_chat_turn_response_partner_silent_flag() -> None:
    """partner_silent — поле ChatTurnResponse (дефолт False, обратная
    совместимость): True = адресат молчал, dm_response = канон молчания."""
    resp = ChatTurnResponse(
        dm_response=SILENCE_TEXT,
        npc_reactions=[GORAN_REPLY],
        world_changes=[],
        journal_entry_id="",
        traces=[],
        partner_silent=True,
    )
    payload = resp.model_dump()
    assert payload["partner_silent"] is True
    assert ChatTurnResponse(dm_response="Орм: Нет.", npc_reactions=[], world_changes=[], journal_entry_id="", traces=[]).partner_silent is False


# ── Гигиена молчания: «…» — не слова NPC (требование 6: не попадает в память) ─


def test_silence_canon_registry() -> None:
    from app.services.verbalization.speaker_binding import is_silence_text

    assert is_silence_text("…") and is_silence_text("...") and is_silence_text(" … ")
    assert not is_silence_text("Нет. Я не простил тебя")
    assert not is_silence_text("")


def test_silence_reaction_not_published_to_memory(monkeypatch) -> None:
    """Реакция-молчание («Кузнец Орм: …») не публикуется как NPC_SPOKE и не
    пишется в STM как слова NPC (факт live: summary='…' в памяти NPC);
    реальная реплика проходит как прежде."""
    from app.services.memory import working_memory_tick as wmt

    published = []

    class _Bus:
        def publish(self, evt: object) -> None:
            published.append(evt)

    class _Mem:
        def __init__(self) -> None:
            self.turns: list[dict] = []

        def add_dialogue_turn(self, **kw: object) -> None:
            self.turns.append(dict(kw))  # type: ignore[arg-type]

    monkeypatch.setattr(wmt, "get_event_bus", lambda: _Bus())
    mem = _Mem()
    npcs = [{"npc_id": "blacksmith_orm", "name": "Кузнец Орм"}]
    wmt.write_npc_reactions_to_memory(
        mem,
        ["Кузнец Орм: …", "Кузнец Орм: У меня дела."],
        npcs,
        "c2",
    )
    assert len(published) == 1, "молчание опубликовано как NPC_SPOKE"
    assert published[0].payload["text"] == "У меня дела."  # type: ignore[attr-defined]
    assert len(mem.turns) == 1
    assert mem.turns[0]["text"] == "У меня дела."


def test_subscriber_silence_skips_agent_processing() -> None:
    """Страховой слой (прецедент C1): NPC_SPOKE с текстом-молчанием «…»
    (любой издатель) не подлежит агентной обработке — память не поглощает
    многоточие как слова NPC."""
    from app.services.events.npc_dialogue_subscriber import NpcDialogueSubscriber  # type: ignore[attr-defined]

    captured: list[str] = []
    sub = NpcDialogueSubscriber.__new__(NpcDialogueSubscriber)  # type: ignore[call-arg]
    sub._get_tick = lambda: 100
    sub._get_campaign_id = lambda: "c2"
    sub._pending_recognition = []
    sub._avatar_service = None  # журнал-ветка под if — пропустится
    sub._get_spatial_query = None  # SQ-ветка под if — пропустится

    def _fake_canonical(*args: object, **kwargs: object) -> None:
        captured.append("canonical")

    sub._process_canonical = _fake_canonical  # type: ignore[method-assign]
    sub._process_ambient = _fake_canonical  # type: ignore[method-assign]

    event = {
        "source": "merchant_goran",
        "payload": {
            "target_id": "player",
            "text": "…",
            "topic": "blacksmith",
            "tone": "NEUTRAL",
            "text_source": "llm",
        },
    }
    sub.on_npc_spoke(event)
    assert captured == [], "память поглотила молчание как слова NPC"
