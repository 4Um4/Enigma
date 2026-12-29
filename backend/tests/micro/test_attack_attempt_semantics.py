# path: backend/tests/micro/test_attack_attempt_semantics.py
# Назначение: страж П3-фикса двухистинности «замах-промах» (вердикт Мастера
#   2026-12-29, ТЗ PROBE-01 §17.17-2). Замах (WV-отклонённая атака, событие
#   player_attack_attempted) ≠ факт (player_attacks):
#   (1) ЦЕЛЬ замаха получает право на самооборону (провокация — «ударить в
#       ответ» вердикта);
#   (2) СВИДЕТЕЛЬ замаха НЕ получает конверсию страха в ярость (его спектр:
#       заорать WARN / убежать FLEE; ATTACK без привилегии — при прочих
#       равных ниже, чем при факте атаки);
#   (3) ФАКТ атаки (player_attacks) для свидетеля — конверсия страха в ярость
#       (ADR-O-112, прежний канон).
#   Диаг-основание: pamyat_ovespas v1/v3 — 4×ATTACK на промахе (8.9 м > 2.0),
#   combat честен (miss=True) — двухистинность физика↔социалка.
# Зависимости: pytest, decision_hub (чистая функция), EffectiveDrives.
# Основные сущности: test_target_self_defense_on_attempt,
#   test_witness_spectrum_on_attempt, test_witness_fury_on_fact.

from __future__ import annotations

import sys
from pathlib import Path

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_REPO_ROOT / "backend"))

from app.domain.identity_events import EffectiveDrives  # noqa: E402
from app.models.npc_profile import NPCProfileL0, PsycheBase  # noqa: E402
from app.models.npc_state import NPCState, WillState  # noqa: E402
from app.services.npc.decision_hub import DecisionHub, EventContext  # noqa: E402
from app.services.events.event_types import EventType  # noqa: E402


def _drives() -> EffectiveDrives:
    """Нейтральный горожанин: страх заметен, ярости нет."""
    return EffectiveDrives.from_dict({"control": 0.25, "significance": 0.25, "fear": 0.45, "desire": 0.25})


def _personality(npc_id: str) -> NPCProfileL0:
    return NPCProfileL0(
        id=npc_id,
        name=npc_id,
        tier="major",
        archetype="civilian",
        drives_base={"control": 0.25, "significance": 0.25, "fear": 0.45, "desire": 0.25},
        psyche_base=PsycheBase(willpower=50, breakpoint=75),
        voice_profile="нейтральный",
    )


def _state(npc_id: str) -> NPCState:
    return NPCState(npc_id=npc_id, will_state=WillState.COMPLY)


def _attack_event(event_type: EventType, target_id: str) -> EventContext:
    """Атака/замах игрока по target_id, близко (3 м — в зоне релевантности)."""
    return EventContext(
        event_type=event_type,
        actor_id="player",
        target_id=target_id,
        distance=3.0,
        intensity=0.8,
    )


def _attack_score(res) -> float:
    return res.scores_trace.get("ATTACK", res.scores_trace.get("attack", 0.0))


class TestAttackAttemptSemantics:
    def test_target_self_defense_on_attempt(self) -> None:
        """Цель замаха: право на самооборону — ATTACK-скор при замахе не ниже,
        чем при факте атаки (провокация действует и там и там)."""
        _res_fact = DecisionHub(seed=7).compute(
            _state("maid_lusya"), _personality("maid_lusya"), _attack_event(EventType.PLAYER_ATTACKS, "maid_lusya"),
            effective_drives=_drives(),
        )
        _res_attempt = DecisionHub(seed=7).compute(
            _state("maid_lusya"), _personality("maid_lusya"), _attack_event(EventType.PLAYER_ATTACK_ATTEMPTED, "maid_lusya"),
            effective_drives=_drives(),
        )
        assert _attack_score(_res_attempt) >= _attack_score(_res_fact) - 0.01, (
            f"цель замаха потеряла самооборону: attempt={_attack_score(_res_attempt)} < fact={_attack_score(_res_fact)}"
        )

    def test_witness_spectrum_on_attempt(self) -> None:
        """Свидетель замаха: ATTACK НИЖЕ, чем при факте (конверсия страха в
        ярость — привилегия факта); WARN или FLEE не ниже ATTACK — спектр
        реакции («заорать/убежать»), не автоАТТАК."""
        _res_fact = DecisionHub(seed=7).compute(
            _state("blacksmith_orm"), _personality("blacksmith_orm"), _attack_event(EventType.PLAYER_ATTACKS, "maid_lusya"),
            effective_drives=_drives(),
        )
        _res_attempt = DecisionHub(seed=7).compute(
            _state("blacksmith_orm"), _personality("blacksmith_orm"), _attack_event(EventType.PLAYER_ATTACK_ATTEMPTED, "maid_lusya"),
            effective_drives=_drives(),
        )
        assert _attack_score(_res_attempt) < _attack_score(_res_fact), (
            f"свидетель: замах конвертирует страх в ярость как факт "
            f"(attempt={_attack_score(_res_attempt)} >= fact={_attack_score(_res_fact)}) — двухистинность не закрыта"
        )
        _warn = _res_attempt.scores_trace.get("WARN", _res_attempt.scores_trace.get("warn", 0.0))
        _flee = _res_attempt.scores_trace.get("FLEE", _res_attempt.scores_trace.get("flee", 0.0))
        _attack = _attack_score(_res_attempt)
        assert max(_warn, _flee) >= _attack - 0.01, (
            f"спектр замаха нарушен: WARN={_warn}, FLEE={_flee} < ATTACK={_attack}"
        )

    def test_target_fury_on_fact(self) -> None:
        """Факт атаки для ЦЕЛИ — канон ADR-O-112: конверсия страха в ярость
        (self-defense: ATTACK бустится ×(1+intensity), FLEE ослабляется ×0.6).
        Свидетели при факте — GAP10 (боятся/кричат), их FLEE>ATTACK верен."""
        _res_fact = DecisionHub(seed=7).compute(
            _state("maid_lusya"), _personality("maid_lusya"), _attack_event(EventType.PLAYER_ATTACKS, "maid_lusya"),
            effective_drives=_drives(),
        )
        _attack = _attack_score(_res_fact)
        _flee = _res_fact.scores_trace.get("FLEE", _res_fact.scores_trace.get("flee", 0.0))
        assert _attack > 0.0, "факт атаки: ATTACK-скор цели нулевой — регрессия ADR-O-112"
        assert _attack >= _flee - 0.01, (
            f"цель при факте: ярость не конкурентоспособна с бегством (ATTACK={_attack} < FLEE={_flee}) — регрессия self-defense"
        )
