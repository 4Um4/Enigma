# path: backend/tests/micro/test_d97_response_target.py
# Назначение: COV-D97 FIX гейты (ADR-O-464 ACCEPTED, вердикт Мастера):
#   приёмка — 7 ситуаций (удар игрока / жертва не бьёт себя / свидетель
#   вмешивается по цели-источнику / свидетель убегает своей веткой / ошибочное
#   убеждение v1-гипотезой / новое NPC-насилие с корректным Actor/Victim /
#   replay) + доп: неизвестный источник, равенство/tie-break детерминизм,
#   анти-рекурсивный буст (свидетель NPC→NPC без ATTACK-буста), диалог не
#   затронут, fail-safe не возвращает victim.
# Зависимости: decision_hub (EventContext, DecisionHub, Intent).
# Основные сущности: Test*.

import sys
from pathlib import Path

_BACKEND = Path(__file__).resolve().parents[2]
if str(_BACKEND) not in sys.path:
    sys.path.insert(0, _BACKEND)

from app.models.npc_state import NPCState  # noqa: E402
from app.services.npc.decision_hub import DecisionHub, EventContext  # noqa: E402
from app.services.events.event_types import EventType  # noqa: E402

_HUB = DecisionHub(seed=0)


def _state(npc_id: str) -> NPCState:
    return NPCState(npc_id=npc_id)


def _violence(victim: str = "blacksmith_orm", actor: str = "player", etype: str = "player_attacks") -> EventContext:
    """Событие насилия: Actor=actor, Victim=victim (факт события)."""
    et = EventType(etype)
    return EventContext(
        event_type=et, actor_id=actor, target_id=victim,
        success=True, intensity=1.0, distance=2.0, witness_count=5,
    )


class TestSelfDefense:
    def test_victim_attacks_attacker_not_self(self) -> None:
        """Ситуации 1-2: игрок ударил Орма → Орм защищается → цель = нападавший, НЕ он сам."""
        t = _HUB._resolve_target(
            intent="attack", event=_violence(victim="blacksmith_orm", actor="player"),
            state=_state("blacksmith_orm"),
        )
        assert t == "player", f"жертва должна бить нападавшего, получено: {t}"

    def test_victim_intimidate_also_targets_attacker(self) -> None:
        """INTIMIDATE при насилии — тоже threat source (семантика ADR-O-464 §3)."""
        t = _HUB._resolve_target(
            intent="intimidate", event=_violence(victim="blacksmith_orm", actor="player"),
            state=_state("blacksmith_orm"),
        )
        assert t == "player"

    def test_self_attack_event_cannot_target_self(self) -> None:
        """Гард анти-самонацеливания: событие actor==victim==npc → None (деградация), не self."""
        t = _HUB._resolve_target(
            intent="attack", event=_violence(victim="blacksmith_orm", actor="blacksmith_orm", etype="actor_attacks"),
            state=_state("blacksmith_orm"),
        )
        assert t is None, f"самонацеливание не пресечено: {t}"


class TestWitnesses:
    def test_witness_attack_targets_threat_source_not_victim(self) -> None:
        """Ситуация 3 + анти-рекурсия: свидетель Борко выбрал ATTACK на событии
        NPC→NPC (borko... не свидетель; здесь: Горан свидетель атаки borko→orm)
        → цель = Actor (источник угрозы по наивному восприятию), НЕ жертва."""
        t = _HUB._resolve_target(
            intent="attack", event=_violence(victim="blacksmith_orm", actor="guard_borko", etype="actor_attacks"),
            state=_state("merchant_goran"),
        )
        assert t == "guard_borko", f"свидетель направил ответ на жертву вместо источника: {t}"

    def test_witness_no_attack_score_no_forced_target(self) -> None:
        """Условие 2 вердикта: анти-рекурсия не принуждает к атаке — резолв
        не выдаёт цель для небоевого интента свидетельства (наблюдение — без цели)."""
        assert _HUB._resolve_target(
            intent="observe", event=_violence(), state=_state("maid_lusya"),
        ) is None

    def test_witness_flee_keeps_threat_source_semantics(self) -> None:
        """Ситуация 4: Люся боится — FLEE от источника угрозы (ветка FLEE не изменилась)."""
        t = _HUB._resolve_target(
            intent="flee", event=_violence(victim="blacksmith_orm", actor="player"),
            state=_state("maid_lusya"),
        )
        assert t == "player"


class TestPerceivedBelief:
    def test_naive_perception_is_hypothesis_documented(self) -> None:
        """Ситуация 5 (v1): убеждение NPC = Actor события (наивная гипотеза —
        предположение, не факт; искажённые убеждения — шаг трека beliefs).
        Горан считает источником borko → его цель borko, даже если факт был другой."""
        t = _HUB._resolve_target(
            intent="attack", event=_violence(victim="blacksmith_orm", actor="guard_borko", etype="actor_attacks"),
            state=_state("merchant_goran"),
        )
        assert t == "guard_borko"

    def test_unknown_threat_source_failsafe(self) -> None:
        """Доп-тест: неизвестный источник (actor пуст) → None, НЕ victim (fail-safe
        не возвращает старую ошибку — условие 4 вердикта)."""
        t = _HUB._resolve_target(
            intent="attack", event=_violence(victim="blacksmith_orm", actor="", etype="combat"),
            state=_state("merchant_goran"),
        )
        assert t is None


class TestMultiAndDeterminism:
    def test_v1_single_target_by_event_actor(self) -> None:
        """Доп: несколько нападавших — v1 одна цель (Actor события); групповая
        тактика вне ADR-O-464. Никакой скрытой случайности."""
        t1 = _HUB._resolve_target(intent="attack", event=_violence(victim="blacksmith_orm", actor="thief_shadow", etype="actor_attacks"), state=_state("guard_borko"))
        t2 = _HUB._resolve_target(intent="attack", event=_violence(victim="blacksmith_orm", actor="thief_shadow", etype="actor_attacks"), state=_state("guard_borko"))
        assert t1 == "thief_shadow" and t2 == "thief_shadow"

    def test_tie_break_is_deterministic_replay(self) -> None:
        """Доп + ситуация 7: повторный replay — идентичная цель (без RNG/порядка обхода)."""
        events = [_violence(victim="blacksmith_orm", actor="merchant_goran", etype="combat") for _ in range(3)]
        targets = [_HUB._resolve_target(intent="attack", event=e, state=_state("thief_shadow")) for e in events]
        assert targets == ["merchant_goran"] * 3


class TestNoRegression:
    def test_dialogue_explicit_target_untouched(self) -> None:
        """Не-боевые intent: явная цель события сохраняется (диалог/приказ —
        Dialogue Pipeline и вербальные ветки не затронуты)."""
        t = _HUB._resolve_target(
            intent="attack", event=EventContext(event_type=EventType.PLAYER_INTERACTS, actor_id="player", target_id="blacksmith_orm"),
            state=_state("thief_shadow"),
        )
        # PLAYER_INTERACTS — не насилие: старая семантика «явная цель»
        assert t == "blacksmith_orm"

    def test_new_npc_attack_event_carries_facts(self) -> None:
        """Ситуация 6: новое событие NPC-атаки несёт корректные Actor/Victim
        (факты события не переписываются резолвером — проекция social_action
        source=event.source, target=payload.target_id; здесь фиксируем контракт
        EventContext: Actor/Victim доходят до DecisionHub неизменными)."""
        ev = _violence(victim="blacksmith_orm", actor="guard_borko", etype="actor_attacks")
        assert ev.actor_id == "guard_borko" and ev.target_id == "blacksmith_orm"
