# backend/tests/micro/test_commitment_resolver.py
"""
path: /project/backend/tests/micro/test_commitment_resolver.py
Назначение: LIFE-1 ADR-O-457 — универсальный резолвер: решение рождается из
    ЛЮБОГО устоявшегося желания + фактов жизни (тег/лексикон), NO-VACUUM,
    идемпотентность (подкрепление), противоречие тика (avoid: соц-событие
    домена; approach: более сильное конкурентное желание), гейт-формы,
    читатель из записи (effect), флаг OFF = no-op.
Зависимости: app.services.npc.commitment_resolver, app.domain.life_commitment.
Основные сущности: detect_life_commitment, apply_commitment_proposal,
    apply_life_contradiction, run_commitment_formation_guarded, CommitmentGate.
"""

from types import SimpleNamespace

import pytest

from app.domain.desire import ProvenanceEntry
from app.domain.life_commitment import GlobalLifeCommitment, build_glc_id
from app.services.npc.commitment_gate import validate_life_commitment_dict, validate_proposal
from app.services.npc.commitment_resolver import (
    CommitmentProposal,
    apply_commitment_proposal,
    apply_life_contradiction,
    commitment_utility_modifiers,
    detect_life_commitment,
    life_commitments_enabled,
    run_commitment_formation_guarded,
)


def _desire(desire_id="d:solitude", subject_class="solitude", born_tick=0, urgency=0.6, lexicon=None) -> dict:
    """Сид-формат желания (как строит chronicle_seeder): текста цели нет —
    связь с фактами жизни через теги записей (desire:<id>); goal_lexicon —
    запасной путь лексикона (основы слов цели), факультативен."""
    d = {
        "desire_id": desire_id,
        "subject_class": subject_class,
        "urgency": urgency,
        "target_class": "lifestyle",
        "provenance": [
            {"source": "author", "weight": 0.8, "origin_ref": "chronicle:m-01"},
        ],
        "born_tick": born_tick,
        "last_fulfilled_tick": -1,
        "weight": 1.0,
        "learned_from": [],
    }
    if lexicon:
        d["goal_lexicon"] = list(lexicon)
    return d


def _memory(text="жила в уединении", tick=50, confidence=0.9, tags=("desire:d:solitude",)) -> dict:
    return {
        "event_type": "origin",
        "summary": text,
        "tick": tick,
        "day": -5,
        "confidence": confidence,
        "importance": 0.6,
        "tags": list(tags),
    }


def _npc(desires=None, memories=None) -> dict:
    return {
        "npc_id": "maid_lusya",
        "desires": desires if desires is not None else [_desire()],
        "narrative_cache": memories or [],
    }


def _event(npc_id="maid_lusya", text="ищет уединения", t="npc_moved", tags=("desire:d:solitude",)) -> SimpleNamespace:
    return SimpleNamespace(type=t, source=npc_id, target_id="", payload={"content": text, "tags": list(tags)})


@pytest.fixture()
def flag_on(monkeypatch):
    monkeypatch.setenv("LIFE_COMMITMENTS_ENABLED", "1")


def test_flag_default_off() -> None:
    """Default OFF = полный no-op (INV-GLC-NOOP)."""
    import os

    saved = os.environ.pop("LIFE_COMMITMENTS_ENABLED", None)
    try:
        assert life_commitments_enabled() is False
    finally:
        if saved is not None:
            os.environ["LIFE_COMMITMENTS_ENABLED"] = saved


def test_birth_any_desire_universal(flag_on):
    """Рождение из ЛЮБОГО желания: solitude — avoid-профиль с эффектом;
    триггер — fresh-факт тика (learned), почва — авторское желание."""
    npc = _npc(
        memories=[
            _memory("жила в уединении в горах", tick=5),
            _memory("уединение у моря", tick=40),
            _memory("снова ушла в уединение", tick=50),
        ]
    )
    proposal = detect_life_commitment(npc, [], tick=50)
    assert proposal is not None
    assert proposal.focus == "solitude" and proposal.stance == "avoid"
    sources = [p.source for p in proposal.provenance]
    assert "author" in sources and "learned" in sources

    glc_id = apply_commitment_proposal(npc, proposal)
    assert glc_id and glc_id.startswith("glc_")
    commitments = npc["commitments"]
    assert len(commitments) == 1
    validate_life_commitment_dict(commitments[0])  # гейт-форма
    assert commitments[0]["state"] == "ACTIVE"
    assert commitments[0]["born_tick"] == 50
    assert commitments[0]["effect"]["talk"] == -0.4  # профиль класса в записи


def test_birth_desire_without_profile_is_biography(flag_on):
    """Универсальность «любого желания»: класс вне профиля рождает
    решение-биографию БЕЗ utility-веса (пустой effect — валидно)."""
    npc = _npc(
        desires=[_desire(desire_id="d:wealth", subject_class="wealth")],
        memories=[
            _memory("нажила денег", tick=5, tags=("desire:d:wealth",)),
            _memory("опять выгода", tick=40, tags=("desire:d:wealth",)),
            _memory("снова выгодная сделка", tick=50, tags=("desire:d:wealth",)),
        ],
    )
    proposal = detect_life_commitment(npc, [], tick=50)
    assert proposal is not None and proposal.focus == "wealth"
    assert proposal.effect == ()  # биография без веса
    glc_id = apply_commitment_proposal(npc, proposal)
    assert glc_id and npc["commitments"][0]["effect"] == {}


def test_birth_by_lexicon_without_tags(flag_on):
    """Матч лексиконом: желание несёт основы слов цели — факты без тегов
    тоже подкрепляют (запасной путь тега). Свеж-факт обязан нести маркер
    темы (NO-VACUUM), иначе решение не рождается — и это правильно."""
    npc = _npc(
        desires=[_desire(lexicon=("уедин",))],
        memories=[
            _memory("жила в уединении в горах", tick=5, tags=()),
            _memory("уединение у моря", tick=40, tags=()),
            _memory("снова ушла в уединение", tick=50, tags=()),
        ],
    )
    proposal = detect_life_commitment(npc, [], tick=50)
    assert proposal is not None and proposal.focus == "solitude"


def test_no_vacuum_without_fresh_facts(flag_on):
    """NO-VACUUM: без новых фактов тика решение не рождается (0/0/0)."""
    npc = _npc(memories=[_memory("жила в уединении", tick=5), _memory("уединение у моря", tick=6)])
    proposal = detect_life_commitment(npc, [_event(npc_id="other", text="торговля")], tick=50)
    assert proposal is None
    assert "commitments" not in npc


def test_no_birth_without_desire(flag_on):
    """Нет желания-основания — нет решения (пустая почва)."""
    npc = _npc(desires=[], memories=[_memory("уединение", tick=50), _memory("уединение", tick=49)])
    assert detect_life_commitment(npc, [], 50) is None


def test_no_birth_young_desire(flag_on):
    """Желание моложе порога — не основание (устойчивость)."""
    npc = _npc(desires=[_desire(born_tick=45)], memories=[_memory("уединение", tick=50), _memory("уединение", tick=49)])
    assert detect_life_commitment(npc, [], 50) is None


def test_no_birth_single_episode(flag_on):
    """Один эпизод без событий тика — не образ жизни (нужны >=2 или событие)."""
    npc = _npc(memories=[_memory("уединение", tick=50)])
    assert detect_life_commitment(npc, [], 50) is None


def test_contradiction_avoid_social_event(flag_on):
    """Avoid-решение (известный профиль): социальное событие тика по NPC —
    противоречащий факт, рождения нет (структура мира, не леммы)."""
    npc = _npc(memories=[_memory("жила в уединении", tick=5), _memory("уединение у моря", tick=40)])
    proposal = detect_life_commitment(npc, [_event(t="npc_spoke", text="весёлая беседа")], tick=50)
    assert proposal is None


def test_contradiction_approach_stronger_desire(flag_on):
    """Approach-решение: fresh-факт тика подкрепляет ДРУГОЕ желание с
    urgency выше — жизнь пошла в более сильную сторону, рождения нет."""
    npc = _npc(
        desires=[_desire(desire_id="d:safety", subject_class="safety", urgency=0.5)],
        memories=[
            _memory("убежала от беды", tick=10, tags=("desire:d:safety",)),
            _memory("снова была в безопасности", tick=20, tags=("desire:d:safety",)),
            _memory("была в безопасности", tick=50, tags=("desire:d:safety",)),
            _memory("нажила денег", tick=50, tags=("desire:d:wealth",)),
        ],
    )
    npc["desires"].append(_desire(desire_id="d:wealth", subject_class="wealth", urgency=0.9))
    assert detect_life_commitment(npc, [], tick=50) is None


def test_idempotent_reinforcement(flag_on):
    """Повторное применение — подкрепление существующего, не дубль."""
    npc = _npc(memories=[_memory("жила в уединении", tick=5), _memory("уединение у моря", tick=40)])
    first_id = apply_commitment_proposal(npc, detect_life_commitment(npc, [_event()], tick=50))
    second_id = apply_commitment_proposal(npc, detect_life_commitment(npc, [_event()], tick=51))
    assert first_id == second_id
    assert len(npc["commitments"]) == 1
    assert npc["commitments"][0]["last_reinforced_tick"] == 51


def test_contradiction_counts_not_kills(flag_on):
    """Активный GLC + противоречие: счётчик растёт, решение держится."""
    npc = _npc(memories=[_memory("жила в уединении", tick=5), _memory("уединение у моря", tick=40)])
    apply_commitment_proposal(npc, detect_life_commitment(npc, [_event()], tick=50))
    assert apply_life_contradiction(npc, "solitude", 60) is True
    assert npc["commitments"][0]["contradiction_count"] == 1
    assert npc["commitments"][0]["state"] == "ACTIVE"
    empty = _npc()
    assert apply_life_contradiction(empty, "solitude", 1) is False


def test_guarded_off_is_noop(monkeypatch):
    """OFF: guarded-вызов не делает ничего (даже при валидных данных)."""
    monkeypatch.delenv("LIFE_COMMITMENTS_ENABLED", raising=False)
    npc = _npc(memories=[_memory("жила в уединении", tick=5), _memory("уединение у моря", tick=40)])
    ctx = SimpleNamespace(all_npcs_raw=[npc], phase_2_events=[_event()], tick_number=50)
    run_commitment_formation_guarded(ctx=ctx)
    assert "commitments" not in npc


def test_guarded_on_creates(flag_on):
    """ON: guarded-вызов полного цикла — рождение через ctx."""
    npc = _npc(memories=[_memory("жила в уединении", tick=5), _memory("уединение у моря", tick=40)])
    ctx = SimpleNamespace(all_npcs_raw=[npc], phase_2_events=[_event()], tick_number=50)
    run_commitment_formation_guarded(ctx=ctx)
    assert len(npc["commitments"]) == 1


def test_guarded_swallows_errors(monkeypatch, flag_on):
    """D5: ошибка резолвера — деградация канала (лог), не падение тика."""
    npc = {"npc_id": "x"}  # без desires/narrative_cache — структуры нет
    ctx = SimpleNamespace(all_npcs_raw=[npc], phase_2_events=[], tick_number=1)
    run_commitment_formation_guarded(ctx=ctx)  # не должно упасть


def test_gate_validates_form_not_topic() -> None:
    """Гейт = аудит ФОРМЫ: любая тема проходит, форма — fail-loud."""
    ok = CommitmentProposal(
        npc_id="x",
        focus="wealth",  # любая тема легальна (вердикт Мастера)
        stance="approach",
        tick=1,
        goal_lexicon=("богат",),
        effect=(),
        provenance=(ProvenanceEntry(source="author", weight=1.0, origin_ref="desire:d"),),
        trigger="t",
    )
    validate_proposal(ok)
    with pytest.raises(ValueError, match="фокус"):
        validate_proposal(
            CommitmentProposal(
                npc_id="x", focus="мирная жизнь", stance="approach", tick=1,
                goal_lexicon=(), effect=(), provenance=ok.provenance, trigger="t",
            )
        )
    with pytest.raises(ValueError, match="provenance"):
        validate_proposal(
            CommitmentProposal(
                npc_id="x", focus="wealth", stance="approach", tick=1,
                goal_lexicon=(), effect=(), provenance=(), trigger="t",
            )
        )
    with pytest.raises(ValueError, match="stance"):
        validate_proposal(
            CommitmentProposal(
                npc_id="x", focus="wealth", stance="sideways", tick=1,
                goal_lexicon=(), effect=(), provenance=ok.provenance, trigger="t",
            )
        )


def test_gate_rejects_bad_dict() -> None:
    with pytest.raises(ValueError, match="glc_"):
        validate_life_commitment_dict({"life_commitment_id": "xx", "npc_id": "x", "focus": "solitude", "provenance": [1]})
    with pytest.raises(ValueError, match="фокус"):
        validate_life_commitment_dict({"life_commitment_id": "glc_a", "npc_id": "x", "focus": "", "provenance": [1]})
    with pytest.raises(ValueError, match="effect-дельта"):
        validate_life_commitment_dict(
            {
                "life_commitment_id": build_glc_id(1, "x", "solitude", 1),
                "npc_id": "x",
                "focus": "solitude",
                "provenance": [ProvenanceEntry(source="author").to_dict()],
                "effect": {"talk": -1.5},
            }
        )
    good = GlobalLifeCommitment(
        life_commitment_id=build_glc_id(1, "x", "solitude", 1),
        npc_id="x",
        focus="solitude",
        provenance=(ProvenanceEntry(source="author", weight=1.0, origin_ref="d"),),
    ).to_dict()
    validate_life_commitment_dict(good)


# ── Читатель: вес слова из записи (effect), универсально ──


def _glc_record(focus="solitude", effect=None, state="ACTIVE") -> dict:
    return {
        "life_commitment_id": build_glc_id(1, "x", focus, 1),
        "npc_id": "x",
        "focus": focus,
        "stance": "avoid" if focus == "solitude" else "approach",
        "state": state,
        "born_tick": 1,
        "last_reinforced_tick": 1,
        "contradiction_count": 0,
        "superseded_by": None,
        "goal_lexicon": [],
        "effect": dict(effect or {}),
        "provenance": [ProvenanceEntry(source="author", weight=1.0, origin_ref="d").to_dict()],
    }


def test_reader_uses_record_effect(flag_on):
    """Эффект веса — из ЗАПИСИ решения (не реестр при чтении): универсально."""
    npc = {"npc_id": "x", "commitments": [_glc_record(effect={"talk": -0.4, "approach": -0.4})]}
    mods = commitment_utility_modifiers(npc)
    assert mods is not None
    assert mods["talk"] == -0.4 and mods["approach"] == -0.4
    assert "warn" not in mods and "help" not in mods


def test_reader_no_effect_is_none(flag_on):
    """Биография без веса (класс вне профиля) — модификаторов нет (None)."""
    npc = {"npc_id": "x", "commitments": [_glc_record(focus="wealth", effect={})]}
    assert commitment_utility_modifiers(npc) is None


def test_reader_superseded_ignored(flag_on):
    """SUPERSEDED-решение не действует; активный — один (не суммируется)."""
    npc = {
        "npc_id": "x",
        "commitments": [
            _glc_record(state="SUPERSEDED"),
            _glc_record(effect={"talk": -0.4}),
        ],
    }
    mods = commitment_utility_modifiers(npc)
    assert mods is not None
    assert mods["talk"] == -0.4


def test_reader_broken_record_skipped(flag_on):
    """Битая запись — лог + skip, не падение (L4)."""
    npc = {
        "npc_id": "x",
        "commitments": [
            {"life_commitment_id": "broken", "focus": "solitude"},
            _glc_record(effect={"talk": -0.4}),
        ],
    }
    mods = commitment_utility_modifiers(npc)
    assert mods is not None and mods["talk"] == -0.4


def test_reader_off_returns_none(monkeypatch):
    """OFF = None — байт-идентичный no-op (модификаторы не собираются)."""
    monkeypatch.delenv("LIFE_COMMITMENTS_ENABLED", raising=False)
    npc = {"npc_id": "x", "commitments": [_glc_record(effect={"talk": -0.4})]}
    assert commitment_utility_modifiers(npc) is None


def test_apply_modifiers_contract_with_commitment() -> None:
    """Modifier Contract (Этап 3): commitment_modifiers аддитивны, вход не мутируется."""
    from app.services.npc.decision_hub import DecisionHub

    scores = {"talk": 1.0, "flee": 2.0}
    result = DecisionHub.apply_modifiers(scores, commitment_modifiers={"talk": -0.4})
    assert result["talk"] == 0.6 and result["flee"] == 2.0 and scores["talk"] == 1.0


# ── Гейт Этапа 3: диф-тест argmax (вес слова меняет решение) ──


def _hub_npc() -> tuple:
    from app.domain.identity_events import EffectiveDrives
    from app.models.npc_state import EmotionTag, NPCPersonality, NPCState, NPCTier, WillState
    from app.services.npc.decision_hub import EventContext

    state = NPCState(npc_id="tavern_keeper_tornin", stress=20.0, will_state=WillState.FREE, emotion=EmotionTag.NEUTRAL)
    personality = NPCPersonality(
        npc_id="tavern_keeper_tornin",
        tier=NPCTier.MAJOR,
        drives_base={"control": 0.5, "significance": 0.3, "fear": 0.1, "desire": 0.1},
        willpower=60.0,
        breakpoint=80.0,
        loyalty_base=50.0,
    )
    drives = EffectiveDrives.from_dict({"control": 0.5, "significance": 0.5, "fear": 0.5, "desire": 0.5})
    event = EventContext(event_type="player_interacts", actor_id="player")
    return state, personality, drives, event


def test_stage3_glc_flips_argmax(flag_on):
    """Вес слова (commitment_modifiers) меняет argmax решения: контроль
    talk; treatment (тот же вход + talk −0.4) — talk теряет вершину."""
    from app.services.npc.decision_hub import DecisionHub

    state, personality, drives, event = _hub_npc()
    # §7.19/Kernel-ISOLATION: DecisionHub() без rng/seed — недетерминированный
    # debug-путь (шум uniform на скорах :1299) — флак при малом отрыве talk.
    # Фиксированный seed в control+treatment: шум идентичен, диф чистый.
    control = DecisionHub(seed=42).compute(
        state=state, personality=personality, effective_drives=drives, event=event,
        pending_response_target="player", topic="ответить: привет",
    )
    assert control.intent.value == "talk"

    state2, personality2, drives2, event2 = _hub_npc()
    treatment = DecisionHub(seed=42).compute(
        state=state2, personality=personality2, effective_drives=drives2, event=event2,
        pending_response_target="player", topic="ответить: привет",
        commitment_modifiers={"talk": -0.4},
    )
    assert treatment.intent.value != "talk"


def test_stage3_no_flag_no_flip(monkeypatch):
    """OFF: те же входы без commitment-штрафа — talk остаётся (no-op)."""
    from app.services.npc.decision_hub import DecisionHub

    monkeypatch.delenv("LIFE_COMMITMENTS_ENABLED", raising=False)
    state, personality, drives, event = _hub_npc()
    result = DecisionHub().compute(
        state=state, personality=personality, effective_drives=drives, event=event,
        pending_response_target="player", topic="ответить: привет",
    )
    assert result.intent.value == "talk"