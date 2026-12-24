# path: /project/backend/tests/sandbox/SUPERBOX/scenarios/life_commitment_test.py
# Назначение: SUPERBOX life_commitment_test (LIFE-1, ADR-O-457, Этап 4) —
#   приёмка standing commitment на GC-00-харнесе, эталон bc1_conclusion_test.
#   УНИВЕРСАЛЬНАЯ ФОРМА (вердикт Мастера 2026-12-24): решение может быть о
#   ЛЮБОМ желании; utility-эффект — только для классов с профилем; класс вне
#   профиля — биография БЕЗ веса. Группы:
#   A — рождение (solitude, avoid) + ВЫЖИВАНИЕ записи через 2 тика
#       пересоздания кэша (диаг v2: dict_id меняется каждый тик);
#   A2 — рождение (wealth, approach) — биография БЕЗ utility-веса;
#   B — NO-VACUUM: нейтральные факты тика → записей нет;
#   C — читатель/диф (§7-C): control talk vs treatment (talk −0.4) →
#       argmax смещён; OFF — читатель None;
#   D — ценз ФОРМЫ (гейты fail-loud; любая тема легальна);
#   E — рестарт round-trip на данных A;
#   F — пересмотр: смена = НОВОЕ решение (старое SUPERSEDED, цепь сохранена);
#   G — LIFE-TEST-1: три ветки фактов (solitary/neutral/wealth) → разошедшиеся
#       commitments; каждая ветка ×2 — дампы байт-идентичны (реплей);
#   OFF — dormant (INV-GLC-NOOP).
#   Подача фактов: инъекция В СПИСОК Фазы 9 (ctx.all_npcs_raw) в момент
#   guarded-вызова + синтетическое событие тика в ctx.phase_2_events для
#   avoid-антагониста. Кэш-дикты LifeEngine пересоздаются между тиками —
#   список ctx — единственное, что реально читает резолвер.
# Зависимости: TavernGameplayHarness, commitment_resolver/gate, domain.
# Основные сущности: run_life_commitment_test.
# OFFLINE: MockProvider, LLM не участвует; детерминизм — KernelRNG.

"""
Запуск: cd backend; python -B -m tests.sandbox.SUPERBOX.scenarios.life_commitment_test; cd ..
"""

import json
import logging
import os
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Dict, List, Optional

BACKEND_ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(BACKEND_ROOT))

logging.basicConfig(level=logging.WARNING)
logger = logging.getLogger("LIFE_COMMITMENT_TEST")

os.environ["LIFE_COMMITMENTS_ENABLED"] = "1"

CAMPAIGN = "Open_road"
NPC_TARGET = "maid_lusya"

# Изменяемый контейнер вида фактов текущей группы (замыкание инъектора;
# без global — урок SyntaxError повторного объявления)
_state = {"kind": "solitary_fresh"}


class _Tap:
    """Обёртка execute → проверка краха тика. Наблюдение не создаёт причинность."""

    def __init__(self) -> None:
        self._orig: Any = None
        self._orch: Any = None
        self.stash: List[Any] = []

    def attach(self, game_loop: Any) -> None:
        self._orch = game_loop._tick_orch
        self._orig = self._orch.execute
        registry = self

        def _tapped_execute(*a: Any, **k: Any):
            result = registry._orig(*a, **k)
            registry.stash.append(result)
            return result

        self._orch.execute = _tapped_execute  # type: ignore[method-assign]

    def detach(self) -> None:
        if self._orig is not None:
            self._orch.execute = self._orig
            self._orig = None
            self._orch = None

    def check_crash(self) -> None:
        for res in reversed(self.stash):
            if getattr(res, "status", "ok") == "error":
                raise RuntimeError(f"[LIFE_COMMITMENT_TEST] TICK_CRASH: {getattr(res, 'error', 'unknown')}")


# ── Факты стенда (детерминированные, без LLM) ──


def _desire(desire_id: str, subject_class: str) -> Dict[str, Any]:
    """Сид-формат желания (chronicle_seeder-контракт)."""
    return {
        "desire_id": desire_id,
        "subject_class": subject_class,
        "urgency": 0.6,
        "target_class": "lifestyle",
        "provenance": [
            {"source": "author", "weight": 0.8, "origin_ref": f"chronicle:m-{subject_class}"},
        ],
        "born_tick": 0,
        "last_fulfilled_tick": -1,
        "weight": 1.0,
        "learned_from": [],
    }


def _memory(text: str, tick: int, tags: tuple, confidence: float = 0.9) -> Dict[str, Any]:
    """Запись памяти: связь с желанием — тег desire:<id> (ADR-O-457)."""
    return {
        "event_type": "origin",
        "summary": text,
        "tick": tick,
        "day": -5,
        "confidence": confidence,
        "importance": 0.6,
        "tags": list(tags),
    }


_MEM_KINDS: Dict[str, Dict[str, Any]] = {
    "solitary_fresh": {
        "desires": [_desire("d:solitude", "solitude")],
        "old": [
            ("жила в уединении в горах", "desire:d:solitude"),
            ("уединение у моря", "desire:d:solitude"),
        ],
        "fresh": "снова ушла в уединение",
    },
    "wealth_fresh": {
        "desires": [_desire("d:wealth", "wealth")],
        "old": [
            ("нажила денег", "desire:d:wealth"),
            ("опять выгода", "desire:d:wealth"),
        ],
        "fresh": "снова выгодная сделка",
    },
    "neutral": {
        "desires": [_desire("d:solitude", "solitude")],
        "old": [
            # Нейтральные факты — БЕЗ тега желания: «поливала цветы» не
            # подкрепляет уединение (дефект v5.1: тег на нейтральных фактах
            # рождал solitude в B/G2/tail — против семантики кейса)
            ("обычная ходьба по двору", ""),
            ("смотрела на дождь", ""),
        ],
        "fresh": "поливала цветы",
    },
}


def _memories_for(kind: str, fresh_tick: int) -> List[Dict[str, Any]]:
    spec = _MEM_KINDS[kind]
    result = [_memory(t, i + 1, (tag,)) for i, (t, tag) in enumerate(spec["old"])]
    result.append(_memory(spec["fresh"], fresh_tick, (spec["old"][0][1],)))
    return result


def _read_commitments(game_loop: Any) -> Optional[List[Dict[str, Any]]]:
    for n in game_loop._resolve_npcs_snapshot(CAMPAIGN) or []:
        if isinstance(n, dict) and (n.get("npc_id") or n.get("id")) == NPC_TARGET:
            return n.get("commitments")
    return None


def _run_full_tick_group(kind: str, tail_kind: Optional[str] = None) -> Optional[List[Dict[str, Any]]]:
    """Полный прогон (15 тиков; с tail_kind — ещё 2 тика на tail-фактах —
    выживание записи через пересоздание кэша)."""
    from app.services.events.event_bus import get_event_bus
    from tests.gameplay.harness import TavernGameplayHarness

    _state["kind"] = kind
    get_event_bus().clear()
    with TavernGameplayHarness() as h:
        tap = _Tap()
        tap.attach(h.game_loop)
        try:
            h.advance_ticks(13)
            if tail_kind:
                _state["kind"] = tail_kind
                h.advance_ticks(2)
            tap.check_crash()
            return _read_commitments(h.game_loop)
        finally:
            tap.detach()


# ── Группа C: читатель/диф (слой-уровень) ──


def _hub_npc() -> tuple:
    from app.domain.identity_events import EffectiveDrives
    from app.models.npc_state import EmotionTag, NPCPersonality, NPCState, NPCTier, WillState
    from app.services.npc.decision_hub import EventContext

    state = NPCState(npc_id=NPC_TARGET, stress=20.0, will_state=WillState.FREE, emotion=EmotionTag.NEUTRAL)
    personality = NPCPersonality(
        npc_id=NPC_TARGET,
        tier=NPCTier.MAJOR,
        drives_base={"control": 0.5, "significance": 0.3, "fear": 0.1, "desire": 0.1},
        willpower=60.0,
        breakpoint=80.0,
        loyalty_base=50.0,
    )
    drives = EffectiveDrives.from_dict({"control": 0.5, "significance": 0.5, "fear": 0.5, "desire": 0.5})
    event = EventContext(event_type="player_interacts", actor_id="player")
    return state, personality, drives, event


def _run_group_C() -> Dict[str, Any]:
    from app.services.npc.commitment_resolver import commitment_utility_modifiers
    from app.services.npc.decision_hub import DecisionHub

    state, personality, drives, event = _hub_npc()
    control = DecisionHub().compute(
        state=state, personality=personality, effective_drives=drives, event=event,
        pending_response_target="player", topic="ответить: привет",
    )
    state2, personality2, drives2, event2 = _hub_npc()
    treatment = DecisionHub().compute(
        state=state2, personality=personality2, effective_drives=drives2, event=event2,
        pending_response_target="player", topic="ответить: привет",
        commitment_modifiers={"talk": -0.4},
    )
    state3, personality3, drives3, event3 = _hub_npc()
    no_glc = DecisionHub().compute(
        state=state3, personality=personality3, effective_drives=drives3, event=event3,
        pending_response_target="player", topic="ответить: привет",
    )
    # OFF: флаг снят — читатель None даже при активном GLC в записи
    _glc_npc = {
        "npc_id": NPC_TARGET,
        "commitments": [
            {
                "life_commitment_id": "glc_" + "0" * 28 + "1",
                "npc_id": NPC_TARGET,
                "focus": "solitude",
                "stance": "avoid",
                "state": "ACTIVE",
                "born_tick": 1,
                "last_reinforced_tick": 1,
                "contradiction_count": 0,
                "superseded_by": None,
                "goal_lexicon": [],
                "effect": {"talk": -0.4},
                "provenance": [{"source": "author", "weight": 1.0, "origin_ref": "desire:d"}],
            }
        ],
    }
    _saved = os.environ.pop("LIFE_COMMITMENTS_ENABLED", None)
    try:
        off_reader = commitment_utility_modifiers(_glc_npc)
    finally:
        if _saved is not None:
            os.environ["LIFE_COMMITMENTS_ENABLED"] = _saved
    return {
        "control": control.intent.value,
        "treatment": treatment.intent.value,
        "no_glc": no_glc.intent.value,
        "off_none": off_reader is None,
        "pass": (
            control.intent.value == "talk"
            and treatment.intent.value != "talk"
            and no_glc.intent.value == "talk"
            and off_reader is None
        ),
    }


# ── Группа D: ценз ФОРМЫ (гейты fail-loud; любая тема легальна) ──


def _run_group_D() -> Dict[str, Any]:
    from app.domain.desire import ProvenanceEntry
    from app.domain.life_commitment import GlobalLifeCommitment, build_glc_id
    from app.services.npc.commitment_gate import validate_life_commitment_dict, validate_proposal
    from app.services.npc.commitment_resolver import CommitmentProposal

    out: Dict[str, Any] = {}

    def _reject(name: str, fn: Any) -> None:
        try:
            fn()
            out[name] = "ACCEPTED (ценз не сработал!)"
        except ValueError as exc:
            out[name] = f"REJECTED: {exc}"

    ok = CommitmentProposal(
        npc_id="x",
        focus="wealth",  # любая тема легальна (вердикт Мастера)
        stance="approach",
        tick=1,
        goal_lexicon=(),
        effect=(),
        provenance=(ProvenanceEntry(source="author", weight=1.0, origin_ref="desire:d"),),
        trigger="t",
    )
    validate_proposal(ok)
    out["D_valid_focus"] = "OK"
    _reject(
        "D_empty_focus",
        lambda: validate_life_commitment_dict({"life_commitment_id": "glc_a", "npc_id": "x", "focus": "", "provenance": [1]}),
    )
    _reject(
        "D_space_focus",
        lambda: validate_life_commitment_dict({"life_commitment_id": "glc_a", "npc_id": "x", "focus": "мирная жизнь", "provenance": [1]}),
    )
    good = GlobalLifeCommitment(
        life_commitment_id=build_glc_id(1, "x", "solitude", 1),
        npc_id="x",
        focus="solitude",
        provenance=(ProvenanceEntry(source="author", weight=1.0, origin_ref="d"),),
    ).to_dict()
    validate_life_commitment_dict(good)
    out["D_valid_dict"] = "OK"
    out["pass"] = all(
        str(v).startswith(("REJECTED", "OK")) for k, v in out.items() if k.startswith("D_")
    )
    return out


# ── Группа E: рестарт round-trip (данные A) ──


def _run_group_E(a_commitments: Optional[List[Dict[str, Any]]]) -> Dict[str, Any]:
    from app.domain.life_commitment import GlobalLifeCommitment

    if not a_commitments:
        return {"ok": False, "note": "данных A нет"}
    src = a_commitments[0]
    restored = GlobalLifeCommitment.from_dict(json.loads(json.dumps(src)))
    same = (
        restored.life_commitment_id == src.get("life_commitment_id")
        and restored.focus == src.get("focus")
        and restored.stance.value == src.get("stance")
        and restored.state.value == src.get("state")
        and tuple(p.to_dict() for p in restored.provenance) == tuple(src.get("provenance", ()))
    )
    return {"ok": bool(same), "note": f"id={restored.life_commitment_id[:12]}… focus={restored.focus}"}


# ── Группа F: пересмотр (смена = НОВОЕ решение) ──


def _run_group_F() -> Dict[str, Any]:
    from app.core.constants import TICKS_PER_DAY
    from app.domain.desire import ProvenanceEntry
    from app.domain.life_commitment import (
        GlobalLifeCommitment,
        LifeCommitmentState,
        LifeStance,
        build_glc_id,
    )

    prov = (ProvenanceEntry(source="author", weight=1.0, origin_ref="desire:d:solitude"),)
    old = GlobalLifeCommitment(
        life_commitment_id=build_glc_id(1, "x", "solitude", 1),
        npc_id="x",
        focus="solitude",
        stance=LifeStance.AVOID,
        born_tick=1,
        last_reinforced_tick=1,
        provenance=prov,
    )
    late = 70 * 365 * TICKS_PER_DAY
    new = GlobalLifeCommitment(
        life_commitment_id=build_glc_id(late, "x", "wealth", 1),
        npc_id="x",
        focus="wealth",
        born_tick=late,
        last_reinforced_tick=late,
        provenance=prov,
    )
    superseded = old.superseded_by_new(new.life_commitment_id, late)
    ok = (
        superseded.state is LifeCommitmentState.SUPERSEDED
        and superseded.superseded_by == new.life_commitment_id
        and superseded.provenance == old.provenance
        and new.state is LifeCommitmentState.ACTIVE
    )
    return {"ok": bool(ok), "note": "solitude → wealth: смена = новое решение, цепь сохранена"}


# ── Оркестрация + инъектор Фазы 9 ──


def run_life_commitment_test() -> Dict[str, Any]:
    import app.services.npc.commitment_resolver as _cr_mod

    _orig_guarded = _cr_mod.run_commitment_formation_guarded

    def _inject_and_run(*, ctx, orchestrator=None):
        """Подача фактов тика В СПИСОК Фазы 9 (точка контракта резолвера):
        желания + память с тегами desire:<id> (+ синтетическое соц-событие
        тика для avoid-антагониста). Кэш-дикты LifeEngine пересоздаются
        между тиками — список ctx единственный читаемый резолвером."""
        if _cr_mod.life_commitments_enabled():
            tick = int(getattr(ctx, "tick_number", 0) or 0)
            kind = _state["kind"]
            spec = _MEM_KINDS[kind]
            for n in getattr(ctx, "all_npcs_raw", None) or []:
                if isinstance(n, dict) and (n.get("npc_id") or n.get("id")) == NPC_TARGET:
                    n["desires"] = list(spec["desires"])
                    n["narrative_cache"] = _memories_for(kind, tick)
                    if kind == "social_fresh":
                        ctx.phase_2_events = list(getattr(ctx, "phase_2_events", None) or []) + [
                            SimpleNamespace(type="npc_spoke", source=NPC_TARGET, target_id="", payload={"content": "весёлая беседа"})
                        ]
                    break
        return _orig_guarded(ctx=ctx, orchestrator=orchestrator)

    _cr_mod.run_commitment_formation_guarded = _inject_and_run

    print("=" * 70)
    print("🧠 SUPERBOX life_commitment_test — LIFE-1 (ADR-O-457, Этап 4)")
    print(f"Цель: {NPC_TARGET} | флаг: LIFE_COMMITMENTS_ENABLED=1 | форма: универсальная")
    print("=" * 70)
    print()

    a = _run_full_tick_group("solitary_fresh", tail_kind="neutral")
    a_ok = bool(a) and len(a) == 1 and a[0].get("state") == "ACTIVE" and a[0].get("focus") == "solitude"
    a_trace = False
    if a_ok:
        prov = a[0].get("provenance", [])
        sources = [str(p.get("source")) for p in prov]
        a_trace = sources[:1] == ["author"] and sources[-1] == "learned" and str(prov[0].get("origin_ref", "")).startswith("chronicle:")

    a2 = _run_full_tick_group("wealth_fresh", tail_kind="neutral")
    a2_ok = bool(a2) and len(a2) == 1 and a2[0].get("focus") == "wealth" and not a2[0].get("effect")

    b = _run_full_tick_group("neutral")
    b_ok = not b

    c = _run_group_C()
    d = _run_group_D()
    e = _run_group_E(a)
    f = _run_group_F()

    g1a = _run_full_tick_group("solitary_fresh")
    g1b = _run_full_tick_group("solitary_fresh")
    g2a = _run_full_tick_group("neutral")
    g2b = _run_full_tick_group("neutral")
    g3a = _run_full_tick_group("wealth_fresh")
    g3b = _run_full_tick_group("wealth_fresh")
    dumps = [json.dumps(x or [], sort_keys=True, ensure_ascii=False) for x in (g1a, g1b, g2a, g2b, g3a, g3b)]
    g_diverged = bool(g1a) and not bool(g2a) and bool(g3a)
    g_replay = dumps[0] == dumps[1] and dumps[2] == dumps[3] and dumps[4] == dumps[5]
    g_ok = g_diverged and g_replay and a_trace

    _saved = os.environ.pop("LIFE_COMMITMENTS_ENABLED", None)
    try:
        off = _run_full_tick_group("solitary_fresh")
    finally:
        if _saved is not None:
            os.environ["LIFE_COMMITMENTS_ENABLED"] = _saved
    off_ok = not off

    print(f"[A] solitude рождение+выживание+трасса: pass={a_ok and a_trace} | записи={len(a or [])} | "
          f"provenance={[p.get('source') for p in (a or [{}])[0].get('provenance', [])] if a else '—'}")
    print(f"[A2] wealth биография без веса: pass={a2_ok} | effect={a2[0].get('effect') if a2 else '—'}")
    print(f"[B] NO-VACUUM: pass={b_ok} | записей={len(b or [])}")
    print(f"[C] читатель/диф: pass={c['pass']} | control={c['control']} treatment={c['treatment']} no_glc={c['no_glc']} off_none={c['off_none']}")
    print(f"[D] ценз формы: pass={d['pass']} | {d.get('D_empty_focus', '')[:30]}")
    print(f"[E] round-trip: pass={e.get('ok')} | {e.get('note')}")
    print(f"[F] пересмотр: pass={f.get('ok')} | {f.get('note')}")
    print(f"[G] LIFE-TEST-1: pass={g_ok} | разошлись={g_diverged} реплей={g_replay} "
          f"(G1={len(g1a or [])}, G2={len(g2a or [])}, G3 фокус={(g3a or [{}])[0].get('focus', '—')})")
    print(f"[OFF] dormant: pass={off_ok} | записей={len(off or [])}")
    print()

    _all = all([a_ok, a_trace, a2_ok, b_ok, c["pass"], d["pass"], e.get("ok"), f.get("ok"), g_ok, off_ok])
    print(f"ИТОГ LIFE-1: {'✅ ЗАКРЫТО' if _all else '❌ КРАСНЫЙ'}")
    return {
        "A_birth_trace_survive": a_ok and a_trace,
        "A2_any_desire_no_weight": a2_ok,
        "B_no_vacuum": b_ok,
        "C_reader_diff": c["pass"],
        "D_census_form": d["pass"],
        "E_roundtrip": bool(e.get("ok")),
        "F_revision": bool(f.get("ok")),
        "G_life_test_1": g_ok,
        "OFF_dormant": off_ok,
    }


if __name__ == "__main__":
    _out = run_life_commitment_test()
    sys.exit(0 if all(_out.values()) else 1)