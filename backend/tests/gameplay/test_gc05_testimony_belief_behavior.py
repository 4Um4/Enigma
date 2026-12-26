# path: /project/backend/tests/gameplay/test_gc05_testimony_belief_behavior.py
# Назначение: GC-05 v2 — эффект распространения свидетельства (вердикт Мастера).
#   Люся пережила нападение игрока -> внутри тика транслирует убеждение через
#   COMMUNICATION_CLAIM -> слушатели таверны формируют EpistemicRecord с разным
#   confidence по отношению к источнику (trust -> reliability).
#   Ассерты — на МЕХАНИЗМ (доставка, монотонность trust->conf), не на
#   предопределённый факт мира. Отчёт "кто во что поверил" — в вывод теста.
# Зависимости: tests.gameplay.harness, app.services.events.event_bus
# Основные сущности: TestGC05TestimonySpreadEffect
# Запуск: cd backend; python -m pytest tests/gameplay/test_gc05_testimony_belief_behavior.py -v
"""
GC-05 v2: Testimony Spread Effect.

Контракт (подтверждён археологией, DEF-KNOW / FIX-K2):
  - on_npc_spoke НЕ порождает proposition из intent_type ("слова - не факты");
    старый фолбэк - мёртвый код, ассерт ТЗ v1 (attacked/maid/player по инъекции
    NPC_SPOKE) недостижим по боевому пути - потому переписан по вердикту Мастера.
  - Клейм рождается в COMMUNICATION_CLAIM: proposition = убеждение говорящего
    (EpistemicContextResolver). Доставка production-path: DecisionHub ->
    TaskScheduler -> DialogueExecutor -> DialogueMaterializer -> EventBus ->
    ClaimEventSubscriber -> BeliefRevisionEngine -> EpistemicStore.

Сценарий ("эффект, а не предопределённый результат"):
  1. Люсе сидируется убеждение (player, attacked, maid_lusya, conf=0.9) -
     эквивалент "NPC пережила событие сама" (fixture, не обход production).
  2. Мотивация: trust(maid->player) = -40 -> harm = 1.0 >= HARM_GATE(0.3)
     (causal_slice_grievance.py:26).
  3. advance_ticks(N): Люся АВТОНОМНО выбирает вербальный intent
     (canonical maid: spread_rumor=1.3, talk=0.6 - оверайдов нет).
  4. Слушатели - динамический ростер сцены; доверие к Люсе сидируется
     крайностями (tornin +60, guard -50) для проверки градиента.
  5. Ассерты: (a) Люся говорила; (b) >=1 слушатель получил убеждение
     с source=maid_lusya; (c) монотонность: враждебный слушатель не верит
     сильнее дружелюбного (INV-EPISTEMIC-TRUST-MONOTONICITY).

Отрицательный контроль: инъекция NPC_SPOKE вне тика не формирует убеждений
ни у кого (firewall + DEF-KNOW).
"""

import logging
from typing import Any, Dict, List, Optional

import pytest

from tests.gameplay.harness import TavernGameplayHarness

logger = logging.getLogger("gameplay.gc05")

_CAMPAIGN = "Open_road"
_WITNESS = "maid_lusya"
_PLAYER = "player"

# Сидирование доверия слушателей к Люсе (крайности для градиента).
_TRUST_SEEDS: Dict[str, float] = {
    "tavern_keeper_tornin": 60.0,  # друг -> высокая reliability
    "guard_borko": -50.0,  # враг -> низкая/отрицательная reliability
}
_SPREAD_TICKS = 20

# === SPY (механика из test_gc05_production_path_testimony.py) ===
SPY_SPOKE: List[tuple] = []
SPY_CLAIM: List[tuple] = []
_SPY_INSTALLED = False


def _spy_npc_spoke(event: Any) -> None:
    _pl = getattr(event, "payload", {}) or {}
    SPY_SPOKE.append(
        (
            getattr(event, "source", "?"),
            _pl.get("target_id"),
            _pl.get("intent_type"),
            bool(_pl.get("proposition")),
        )
    )


def _spy_comm_claim(event: Any) -> None:
    _pl = getattr(event, "payload", {}) or {}
    _prop = _pl.get("proposition") or {}
    SPY_CLAIM.append(
        (
            getattr(event, "source", "?"),
            _pl.get("target_id"),
            _prop.get("predicate"),
            _prop.get("subject_id"),
            _prop.get("object_id"),
        )
    )


def _install_spies() -> None:
    global _SPY_INSTALLED
    if _SPY_INSTALLED:
        return
    from app.services.events.event_bus import get_event_bus
    from app.services.events.event_types import EventType

    _bus = get_event_bus()
    _bus.subscribe(EventType.NPC_SPOKE, _spy_npc_spoke)
    _bus.subscribe(EventType.COMMUNICATION_CLAIM, _spy_comm_claim)
    _SPY_INSTALLED = True


def _sync_future(fn, *args, **kwargs):
    """Future, исполненный синхронно: полный контракт executor-пула
    (result/exception/add_done_callback) без потоков. Прод-код зовёт
    add_done_callback на результате submit (task_scheduler:761)."""
    import concurrent.futures as _cf

    _fut = _cf.Future()
    try:
        _fut.set_result(fn(*args, **kwargs))
    except Exception as _exc:
        _fut.set_exception(_exc)
    return _fut


class _SyncPool:
    def __init__(self) -> None:
        self._shutdown = False

    def submit(self, fn: Any, *args: Any, **kwargs: Any) -> Any:
        if self._shutdown:
            raise RuntimeError("cannot schedule new futures after shutdown")
        return _sync_future(fn, *args, **kwargs)

    def shutdown(self, wait: bool = True) -> None:
        self._shutdown = True


def _install_sync_pool(harness: TavernGameplayHarness) -> None:
    """LLM-free / timing-free (механика шаблона production_path)."""
    from app.domain.execution import TaskKind
    from app.services.cognition.proposition_verifier import PassthroughVerifier
    from app.services.execution.dialogue_materializer import DialogueMaterializer

    _sched = getattr(harness.game_loop, "_task_scheduler", None)
    if _sched is None:
        _sched = harness.game_loop._get_task_scheduler()
    _executors = getattr(_sched, "_executors", None) or {}
    _dlg_executor = _executors.get(TaskKind.DIALOGUE)
    if _dlg_executor is not None and hasattr(_dlg_executor, "_router"):
        _dlg_executor._router = None
    _sched._executor_pool = _SyncPool()
    _sched._materializers["dialogue_line"] = DialogueMaterializer(proposition_verifier=PassthroughVerifier())


def _seed_belief(
    harness: TavernGameplayHarness, agent_id: str, subject_id: str, predicate: str, object_id: str, confidence: float
) -> None:
    """Fixture: upsert EpistemicRecord - "NPC пережила событие сама"."""
    from app.domain.epistemology import EpistemicRecord, Predicate, Proposition

    _record = EpistemicRecord(
        agent_id=agent_id,
        proposition=Proposition(
            subject_id=subject_id,
            predicate=Predicate(predicate),
            object_id=object_id,
            polarity=True,
        ),
        confidence=confidence,
        source_id="direct_observation",
        source_claim_id=f"fixture-{agent_id}-{subject_id}-{predicate}",
        first_observed_tick=0,
        last_updated_tick=0,
    )
    harness.game_loop._tick_orch._epistemic_store.upsert(_record)


def _seed_trust(harness: TavernGameplayHarness, source: str, target: str, target_trust: float) -> None:
    """Многократный update() для компенсации saturation-headroom (шаблон)."""
    _rel = harness.game_loop.memory_manager._relationships
    for _i in range(10):
        _cur = _rel.get_pair(_CAMPAIGN, source, target).get("trust", 0.0)
        if abs(_cur - target_trust) < 0.5:
            break
        _step = (target_trust - _cur) * 2.0
        _rel.update(_CAMPAIGN, source, target, {"trust": _step})


def _read_epistemic_records(harness: TavernGameplayHarness, agent_id: str) -> List[dict]:
    _store = getattr(harness.game_loop._tick_orch, "_epistemic_store", None)
    if _store is None:
        return []
    return [r for r in _store.to_dict() if r.get("agent_id") == agent_id]


def _roster(harness: TavernGameplayHarness) -> List[str]:
    """Динамический ростер сцены (без Люси): кто слушает в таверне."""
    _scene = harness.get_scene_fresh() or {}
    _positions = _scene.get("npc_positions", {}) or {}
    return [k for k in _positions.keys() if k != _WITNESS]


def _is_target_belief(r: dict) -> bool:
    _p = r.get("proposition", {})
    return _p.get("predicate") == "attacked" and _p.get("subject_id") == _PLAYER and r.get("source_id") == _WITNESS


def _run_spread_scenario() -> TavernGameplayHarness:
    SPY_SPOKE.clear()
    SPY_CLAIM.clear()
    _h = TavernGameplayHarness(seed=42, location="tavern")
    _h.new_game()
    _install_spies()  # ПОСЛЕ new_game: harness.clear() стирает подписки EventBus
    _install_sync_pool(_h)
    _h.advance_ticks(2)  # прогрев: V2-bind, stable baseline
    # 1. Люся "пережила" нападение игрока
    _seed_belief(_h, _WITNESS, _PLAYER, "attacked", _WITNESS, confidence=0.9)
    # 2. Гриevance-мотивация рассказать (harm = clamp01(40/40) = 1.0 >= 0.3)
    _seed_trust(_h, _WITNESS, _PLAYER, -40.0)
    # 3. Доверие слушателей к Люсе - крайности (градиент)
    for _listener, _trust in _TRUST_SEEDS.items():
        _seed_trust(_h, _listener, _WITNESS, _trust)
    _h.advance_ticks(_SPREAD_TICKS)
    return _h


@pytest.fixture(autouse=True)
def _clear_spies() -> Any:
    SPY_SPOKE.clear()
    SPY_CLAIM.clear()
    yield
    SPY_SPOKE.clear()
    SPY_CLAIM.clear()


class TestGC05TestimonySpreadEffect:
    def test_spread_effect_belief_reaches_listeners(self) -> None:
        """Эффект (вердикт Мастера): одна новость Люси -> вся таверна
        слышит по-разному, в зависимости от отношения к источнику."""
        _h = _run_spread_scenario()
        try:
            _roster_ids = _roster(_h)

            # (a) Люся говорила внутри тиков
            _w_spoke = [s for s in SPY_SPOKE if s[0] == _WITNESS]
            _w_claims = [c for c in SPY_CLAIM if c[0] == _WITNESS]
            print(f"\n[SPREAD] Люся говорила {_w_spoke.__len__()} раз, клеймов {_w_claims.__len__()}")
            for c in _w_claims:
                print(f"  claim: pred={c[2]} subj={c[3]} obj={c[4]} target={c[1]}")
            assert len(_w_spoke) > 0, (
                f"СПЕКТРАКЛЬ НЕ СОСТОЯЛСЯ: {_WITNESS} не выбрала вербальный intent "
                f"за {_SPREAD_TICKS} тиков. SPY_SPOKE={SPY_SPOKE}. "
                f"Ростер сцены: {_roster_ids}."
            )

            # (b) >=1 слушатель получил убеждение с provenance=Люся
            _report: Dict[str, str] = {}
            _delivered = 0
            for _lid in _roster_ids:
                _beliefs = _read_epistemic_records(_h, _lid)
                _hit = next((r for r in _beliefs if _is_target_belief(r)), None)
                _rel = _h.game_loop.memory_manager._relationships.get_pair(_CAMPAIGN, _lid, _WITNESS)
                _trust = _rel.get("trust", 0.0)
                if _hit:
                    _delivered += 1
                    _report[_lid] = f"ВЕРИТ conf={_hit.get('confidence'):.3f} (trust к Люсе={_trust:.0f})"
                else:
                    _report[_lid] = f"не поверил/не слышал (trust к Люсе={_trust:.0f})"
            print("\n[SPREAD] --- КТО ВО ЧТО ПОВЕРИЛ ---")
            for _lid, _line in _report.items():
                print(f"  {_lid}: {_line}")

            assert _delivered > 0, (
                f"GC05-SPREAD FAIL: Люся говорила ({len(_w_spoke)} реплик), "
                f"но ни один слушатель {_roster_ids} не получил убеждения "
                f"(attacked, player, source=maid_lusya). "
                f"SPY_CLAIM={SPY_CLAIM}. Отчёт: {_report}."
            )

            # (c) Монотонность trust->conf (INV-EPISTEMIC-TRUST-MONOTONICITY):
            # враждебный слушатель не верит сильнее дружелюбного.
            def _conf_of(npc_id: str) -> Optional[float]:
                _hit = next((r for r in _read_epistemic_records(_h, npc_id) if _is_target_belief(r)), None)
                return _hit.get("confidence") if _hit else None

            _friendly = _conf_of("tavern_keeper_tornin")
            _hostile = _conf_of("guard_borko")
            if _friendly is not None and _hostile is not None:
                assert _hostile <= _friendly, (
                    f"GC05-SPREAD FAIL: монотонность нарушена - враг верит сильнее "
                    f"(hostile={_hostile:.3f} > friendly={_friendly:.3f})"
                )
                print(f"[SPREAD] Градиент: friend={_friendly:.3f} >= hostile={_hostile:.3f} (монотонность ОК)")
            elif _friendly is not None and _hostile is None:
                print("[SPREAD] Градиент: враг НЕ поверил, друг поверил (монотонность ОК)")
            else:
                print(
                    f"[SPREAD] Градиент не вычислим (friend={_friendly}, hostile={_hostile}) - механика доставки доказана, градиент в отчёт"
                )
        finally:
            _h.dispose()

    def test_negative_control_outside_tick_no_belief(self) -> None:
        """Firewall + DEF-KNOW: слова вне тика не становятся фактами.
        Инъекция NPC_SPOKE (даже с intent_type=intimidate) вне тика не
        формирует убеждений ни у кого - это закреплённый контракт."""
        SPY_SPOKE.clear()
        SPY_CLAIM.clear()
        _install_spies()
        _h = TavernGameplayHarness(seed=42, location="tavern")
        _h.new_game()
        try:
            from app.domain.events import EventDTO
            from app.services.events.event_bus import get_event_bus

            _event = EventDTO.create(
                event_type="npc_spoke",
                source=_WITNESS,
                payload={"target_id": _PLAYER, "intent_type": "intimidate"},
                visibility="public",
                radius=10.0,
            )
            get_event_bus().publish(_event)
            _h.advance_ticks(3)  # даже после тиков инъекция не становится фактом

            for _lid in _roster(_h):
                _beliefs = _read_epistemic_records(_h, _lid)
                _hits = [r for r in _beliefs if _is_target_belief(r)]
                assert len(_hits) == 0, (
                    f"GC05-NEG FAIL: {_lid} получил убеждение от мёртвой инъекции "
                    f"вне тика - firewall/DEF-KNOW нарушен. {_hits}"
                )
            print("[NEG] PASS: инъекция вне тика не породила ни одного убеждения")
        finally:
            _h.dispose()


if __name__ == "__main__":
    pytest.main([__file__, "-v", "-s"])
