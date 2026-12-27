# path: backend/tests/micro/test_sp4cc1b_risk_cycle.py
# Назначение: SP-4C-C1-B длинный цикл Model C — истощённый NPC выбирает
#   рискованную работу; риск поднимает РЕАЛЬНУЮ стоимость через СУЩЕСТВУЮЩИЙ
#   канал BodyEngine (риск-надбавка в плоском снапшоте), лёгкая работа
#   остаётся доступной; режим и выбор переживают save/load.
# Зависимости: TickOrchestrator + production SQLite (по образцу B0-persistence).
# Основные сущности: test_risk_premium_flows_through_snapshots,
#   test_exhausted_npc_risk_cycle_survives_save_load,
#   TestRiskAddressing (адресность A1–A5),
#   test_npc_choice_full_causal_chain (acceptance B: выбор NPC → нагрузка →
#   save/load → следующее решение на обновлённом состоянии).

from typing import Any, Dict
import tempfile
from pathlib import Path
from unittest.mock import MagicMock

from app.domain.movement import IntentDomain
from app.domain.survival_mode import activity_verdict, physical_impossible_from_body, risk_premium_for
from app.services.body.body_engine import BodyEngine
from app.services.events.event_bus import EventBus
from app.services.memory.memory_manager import MemoryManager
from app.services.memory.relationship_store import RelationshipStore
from app.services.npc.state_applicator import StateApplicator
from app.services.scene_state_manager import SceneStateManager
from app.services.state.sqlite_persistence_adapter import SqlitePersistenceAdapter
from app.services.tick_orchestrator import TickOrchestrator
from app.services.tick_utils import build_npc_snapshots


def _survival_body(energy: float = 40.0, fatigue: float = 70.0) -> Dict[str, Any]:
    return {
        "life_status": "ALIVE", "current_hp": 100, "max_hp": 100,
        "energy": energy, "fatigue": fatigue, "hydration": 100.0, "nutrition": 100.0,
        "pain": 20.0, "blood_loss": 0.0, "shock_impulse": 0.0, "consciousness": 1.0,
        "injuries": [], "modifiers": {}, "statuses": [],
        # Режим уже в SURVIVAL (прошлые тики Wellbeing Projection): режим персистентен.
        "survival_mode": {"mode": "survival", "since_game_time": 0.0, "hold": 0, "history": []},
    }


def test_risk_premium_flows_through_snapshots() -> None:
    """build_npc_snapshots → risk_premium → BodyEngine: надбавка поднимает
    реальную нагрузку рискованной работы; лёгкая — без надбавки."""
    npc = {
        "id": "npc", "npc_id": "npc", "location_id": "loc_0", "tier": "major",
        "life_status": "ALIVE", "body_mass": 1.0, "velocity": (0.0, 0.0),
        "body_state": _survival_body(),
    }
    scenes = {"loc_0": {"npc_positions": {"npc": {"activity": "working"}}}}
    snap = build_npc_snapshots([npc], campaign_id="c", scene_states=scenes)[0]
    # Режим SURVIVAL + тяжёлая работа → risky, надбавка 0.2.
    assert snap["risk_premium"] == risk_premium_for(npc["body_state"], "working")
    assert abs(snap["risk_premium"] - 0.2) < 1e-9

    base = BodyEngine().handle([{**snap, "risk_premium": 0.0}], "c", 1)[0].payload
    risky = BodyEngine().handle([snap], "c", 1)[0].payload
    assert risky.energy_delta < base.energy_delta - 0.001
    assert risky.fatigue_delta > base.fatigue_delta + 0.001

    # Лёгкая работа остаётся доступной (Model C) и надбавки не несёт.
    assert activity_verdict(npc["body_state"], "resting") == "available"
    snap_rest = build_npc_snapshots(
        [npc], campaign_id="c",
        scene_states={"loc_0": {"npc_positions": {"npc": {"activity": "resting"}}}},
    )[0]
    assert snap_rest["risk_premium"] == 0.0


def test_exhausted_npc_risk_cycle_survives_save_load() -> None:
    """Полный цикл: истощённый NPC работает (рискованно) → BodyEngine списывает
    ДОРАБОТУ риск-надбавки (load 0.5+0.2=0.7) → save/load → режим и ухудшенное
    состояние восстанавливаются из SQLite; выбор остаётся за сознанием."""
    with tempfile.TemporaryDirectory() as td:
        td_path = Path(td)
        adapter = SqlitePersistenceAdapter(td_path / "state.db")
        try:
            sm = SceneStateManager(persistence=adapter)
            adapter.atomic_commit_all(
                campaign_id="sp4cc1b",
                all_scenes={"loc_0": {"location_id": "loc_0", "tick": 0, "game_time_seconds": 0,
                                      "npc_positions": {"npc": {"location_id": "loc_0", "position": "loc_0:node",
                                                                 "activity": "working"}}}},
                npc_states=[],
            )
            sm.lock_all_for_tick("sp4cc1b", ["loc_0"])

            npc = {
                "id": "npc", "npc_id": "npc", "location_id": "loc_0", "tier": "major",
                "life_status": "ALIVE", "activity": "working", "body_mass": 1.0,
                "velocity": (0.0, 0.0), "coupling_mode": "", "psyche": {"stress": 10.0},
                "body_state": _survival_body(),
                "routine": {"current": "resting"},  # план отдыха; факт сцены — работа
            }
            memory_manager = MemoryManager(layered_memory=MagicMock(), data_dir=str(td_path / "mem"))
            orch = TickOrchestrator(scene_manager=sm, memory_manager=memory_manager, event_bus=EventBus())
            orch._state_applicator = StateApplicator(relationship_store=RelationshipStore(data_dir=str(td_path / "rel")))
            orch._snapshot_builder = MagicMock()
            orch._snapshot_builder.build.return_value = {}
            life = MagicMock()
            life.tick.return_value = ([], [])
            life.tick_decisions.return_value = ([], [], [])
            life.get_idle_pressure_map.return_value = {}
            life.get_npc_states.return_value = [npc]
            life.get_current_tick.return_value = 1
            orch._life_engine = life
            orch.add_idle_handler(BodyEngine())

            result = orch.execute(
                campaign_id="sp4cc1b", scene_state=sm.get_scene_state("sp4cc1b", "loc_0"),
                tick_number=1, all_npcs_raw=[npc], active_location_id="loc_0", location_ids=["loc_0"],
            )
            assert result.status == "ok", result.error

            # load 0.7 (0.5 работа + 0.2 риск): exp=0.35, rec=0.09 → energy −0.26;
            # wear=0.175, rec=0.03 → fatigue +0.145.
            cache_bs = next(n for n in result.all_npcs_raw if n.get("npc_id") == "npc")["body_state"]
            assert abs(float(cache_bs["energy"]) - 39.74) < 0.001, cache_bs["energy"]
            assert abs(float(cache_bs["fatigue"]) - 70.145) < 0.001, cache_bs["fatigue"]

            sm.unlock_tick("sp4cc1b")
            adapter2 = SqlitePersistenceAdapter(td_path / "state.db")
            loaded = adapter2.load_npc_runtime("sp4cc1b")
            loaded_bs = next(n for n in loaded if n.get("npc_id") == "npc")["body_state"]
            # 1. Режим пережил round-trip; переход машины (например SURVIVAL→
            #    STRAINED при снижении p) легален — важна согласованность с кэшем.
            cache_mode = cache_bs.get("survival_mode", {}).get("mode")
            assert cache_mode in {"strained", "survival", "critical"}, cache_mode
            assert loaded_bs.get("survival_mode", {}).get("mode") == cache_mode
            # 2. Ухудшенное состояние (риск поднимает реальную стоимость) в SQLite.
            assert abs(float(loaded_bs["energy"]) - 39.74) < 0.001, loaded_bs["energy"]
            assert abs(float(loaded_bs["fatigue"]) - 70.145) < 0.001, loaded_bs["fatigue"]
            # 3. На загруженном носителе выбор пересчитывается без восстановителя:
            #    тяжёлая работа остаётся допустимой (не запрещена; надбавка по
            #    фактическому режиму), лёгкая доступна.
            assert activity_verdict(loaded_bs, "working") in {"limited", "risky"}
            # Надбавка пересчитывается из загруженного режима согласованно.
            assert risk_premium_for(loaded_bs, "working") == risk_premium_for(cache_bs, "working")
            assert activity_verdict(loaded_bs, "resting") == "available"
            adapter2.close()
        finally:
            adapter.close()


# ── A. Адресность risk_premium (условия приёмки SP-4C-C1) ──────────────
# Архитектурная заметка: надбавка живёт на ПЛОСКОМ снапшоте NPC, но она
# activity-level по происхождению: вычисляется чистой функцией из
# (режим, ТЕКУЩАЯ метка активности scene-факта) на КАЖДУЮ сборку снапшота.
# Снапшот — одноразовая проекция, не хранилище: NPC-level носитель не
# создаёт смешивания активностей (доказывает A5) и побочных эффектов нет.

import pytest

from app.services.tick_utils import build_npc_snapshots  # noqa: E402  (после sys.path вставок выше нет — импорт уже сверху)


def _mk_npc(mode: str) -> Dict[str, Any]:
    body = _survival_body()
    body["survival_mode"]["mode"] = mode
    return {
        "id": "orm", "npc_id": "orm", "location_id": "loc_0", "tier": "major",
        "life_status": "ALIVE", "body_mass": 1.0, "velocity": (0.0, 0.0),
        "body_state": body,
    }


class TestRiskAddressing:
    """Полная цепочка: label → activity_verdict → risk_premium_for →
    NPCStateSnapshot.risk_premium → BodyEngine (надбавка в нагрузке)."""

    def test_a1_heavy_premium_follows_mode(self) -> None:
        """A1: тяжёлая деятельность — надбавка согласно режиму."""
        for label in ("working", "guarding_gate", "serving"):
            assert risk_premium_for({"survival_mode": {"mode": "normal"}}, label) == 0.0
            assert risk_premium_for({"survival_mode": {"mode": "strained"}}, label) == pytest.approx(0.1)
            assert risk_premium_for({"survival_mode": {"mode": "survival"}}, label) == pytest.approx(0.2)
            assert risk_premium_for({"survival_mode": {"mode": "critical"}}, label) == pytest.approx(0.3)

    def test_a2_light_never_gets_heavy_premium(self) -> None:
        """A2: лёгкая деятельность не получает надбавку тяжёлой ни в одном режиме."""
        for label in ("eating", "Обедает за столом", "light_help"):
            for mode in ("strained", "survival", "critical"):
                assert risk_premium_for({"survival_mode": {"mode": mode}}, label) == 0.0

    def test_a3_rest_never_premium(self) -> None:
        """A3: отдых не получает надбавку за тяжёлую деятельность."""
        for label in ("resting", "sleeping", ""):
            assert risk_premium_for({"survival_mode": {"mode": "critical"}}, label) == 0.0
            assert activity_verdict({"survival_mode": {"mode": "critical"}}, label) == "available"

    def test_a4_missing_field_keeps_legacy_numbers(self) -> None:
        """A4: отсутствие risk_premium — все прежние числа BodyEngine."""
        payload = BodyEngine().handle([{"npc_id": "orm", "activity": "working",
                                        "body_mass": 1.0, "life_status": "ALIVE"}], "test", 1)[0].payload
        # Эталон B0: нагрузка 0.5, масса 1.0 → energy −0.1, fatigue +0.075.
        assert abs(payload.energy_delta - (-0.1)) < 0.001
        assert abs(payload.fatigue_delta - 0.075) < 0.001
        # И снапшот билдера при NORMAL не несёт поля-надбавки.
        npc = _mk_npc("normal")
        snap = build_npc_snapshots(
            [npc], campaign_id="c",
            scene_states={"loc_0": {"npc_positions": {"orm": {"activity": "working"}}}},
        )[0]
        assert snap["risk_premium"] == 0.0

    def test_a5_activities_do_not_mix(self) -> None:
        """A5: разные активности одного NPC не смешивают надбавки — чистая
        функция от (режим, текущая метка), нет памяти между сборками."""
        npc = _mk_npc("survival")
        seq = [("working", 0.2), ("resting", 0.0), ("serving", 0.2), ("eating", 0.0), ("working", 0.2)]
        for label, expected in seq:
            snap = build_npc_snapshots(
                [npc], campaign_id="c",
                scene_states={"loc_0": {"npc_positions": {"orm": {"activity": label}}}},
            )[0]
            assert snap["activity"] == label
            assert snap["risk_premium"] == pytest.approx(expected), label
        # И в одном батче два NPC с разными активностями изолированы.
        other = _mk_npc("survival")
        other["npc_id"] = other["id"] = "lusya"
        batch = build_npc_snapshots(
            [npc, other], campaign_id="c",
            scene_states={"loc_0": {"npc_positions": {"orm": {"activity": "working"},
                                                      "lusya": {"activity": "resting"}}}},
        )
        assert batch[0]["risk_premium"] == pytest.approx(0.2)
        assert batch[1]["risk_premium"] == 0.0


# ── B. Acceptance причинной цепочки (NPC-centric) ───────────────────────

def _choice_npc(mode: str, schedule_label: str) -> Dict[str, Any]:
    """NPC, который САМ выбирает деятельность расписанием (не scene-подмена)."""
    body = _survival_body()
    body["survival_mode"] = {"mode": mode, "since_game_time": 0.0, "hold": 0, "history": []}
    return {
        "id": "orm", "npc_id": "orm", "location_id": "loc_0", "tier": "major",
        "life_status": "ALIVE", "activity": "", "body_mass": 1.0,
        "velocity": (0.0, 0.0), "coupling_mode": "",
        "psyche": {"stress": 10.0, "life_project": "craft"},  # craft ≠ survival-набор: расписание не глушится
        "position": "loc_0:door",  # не на месте работы → intent вернётся
        "routine": {"schedule": {"00:00-24:00": schedule_label}, "current": ""},
        "activity_map": {
            schedule_label: {"location": "loc_0", "position": "loc_0:anvil", "display": schedule_label},
        },
        "body_state": body,
    }


def test_npc_choice_full_causal_chain() -> None:
    """Acceptance B: NPC в STRAINED сам выбирает тяжёлую работу → intent
    генерируется (Model C: не запрещено) → world pass списывает повышенную
    нагрузку (надбавка STRAINED 0.1 → load 0.6) → save/load → на следующем
    решении видно обновлённое состояние; лёгкая деятельность доступна."""
    from app.models.npc_state import EmotionTag, Intent, NPCPersonality, NPCState, NPCTier, WillState
    from app.domain.identity_events import EffectiveDrives
    from app.domain.decision_context import ActionSpaceCompression, DecisionContext
    from app.services.npc.decision_hub import DecisionHub, EventContext
    from app.services.npc.life_engine import LifeEngine

    # Шаг 1. ВЫБОР: LifeEngine.update_routine на STRAINED выбирает тяжёлую работу.
    life = LifeEngine()
    npc = _choice_npc("strained", "working")
    _, intent = life.update_routine(npc, "12:00", 1)
    assert intent is not None and intent.reason == "schedule:working"
    assert intent.domain is IntentDomain.ROUTINE  # ROUTINE не убит режимом (Model C)

    # Шаг 2. ИСПОЛНЕНИЕ + ПОВЫШЕННАЯ НАГРУЗКА: production world pass.
    with tempfile.TemporaryDirectory() as td:
        td_path = Path(td)
        adapter = SqlitePersistenceAdapter(td_path / "state.db")
        try:
            sm = SceneStateManager(persistence=adapter)
            adapter.atomic_commit_all(
                campaign_id="sp4cc1b2",
                all_scenes={"loc_0": {"location_id": "loc_0", "tick": 0, "game_time_seconds": 0,
                                      "npc_positions": {"orm": {"location_id": "loc_0",
                                                                 "position": "loc_0:anvil",
                                                                 "activity": "working"}}}},
                npc_states=[],
            )
            sm.lock_all_for_tick("sp4cc1b2", ["loc_0"])
            memory_manager = MemoryManager(layered_memory=MagicMock(), data_dir=str(td_path / "mem"))
            orch = TickOrchestrator(scene_manager=sm, memory_manager=memory_manager, event_bus=EventBus())
            orch._state_applicator = StateApplicator(relationship_store=RelationshipStore(data_dir=str(td_path / "rel")))
            orch._snapshot_builder = MagicMock()
            orch._snapshot_builder.build.return_value = {}
            life_m = MagicMock()
            life_m.tick.return_value = ([], [])
            life_m.tick_decisions.return_value = ([], [], [])
            life_m.get_idle_pressure_map.return_value = {}
            life_m.get_npc_states.return_value = [npc]
            life_m.get_current_tick.return_value = 1
            orch._life_engine = life_m
            orch.add_idle_handler(BodyEngine())

            result = orch.execute(
                campaign_id="sp4cc1b2", scene_state=sm.get_scene_state("sp4cc1b2", "loc_0"),
                tick_number=1, all_npcs_raw=[npc], active_location_id="loc_0", location_ids=["loc_0"],
            )
            assert result.status == "ok", result.error
            # load 0.6 (0.5 работа + 0.1 STRAINED): exp=0.30, rec=0.12 → energy −0.18;
            # wear=0.15, rec=0.04 → fatigue +0.11.
            cache_bs = next(n for n in result.all_npcs_raw if n.get("npc_id") == "orm")["body_state"]
            assert abs(float(cache_bs["energy"]) - 39.82) < 0.001, cache_bs["energy"]
            assert abs(float(cache_bs["fatigue"]) - 70.11) < 0.001, cache_bs["fatigue"]

            # Шаг 3. SAVE/LOAD: состояние переживает SQLite round-trip.
            sm.unlock_tick("sp4cc1b2")
            adapter2 = SqlitePersistenceAdapter(td_path / "state.db")
            loaded = adapter2.load_npc_runtime("sp4cc1b2")
            loaded_npc = next(n for n in loaded if n.get("npc_id") == "orm")
            lb = loaded_npc["body_state"]
            assert abs(float(lb["energy"]) - 39.82) < 0.001, lb["energy"]
            assert abs(float(lb["fatigue"]) - 70.11) < 0.001, lb["fatigue"]
            assert lb.get("survival_mode", {}).get("mode") == cache_bs.get("survival_mode", {}).get("mode"), (
                "режим cache≠SQLite"
            )

            # Шаг 4. СЛЕДУЮЩЕЕ РЕШЕНИЕ ВИДИТ ОБНОВЛЁННОЕ СОСТОЯНИЕ.
            # 4a. DecisionHub на загруженном теле: решение валидно, сознание
            #     сохранено (усталость не ветирует решение — Model C).
            def _hub_decision(bs: Dict[str, Any]):
                drives = {"control": 0.25, "significance": 0.25, "fear": 0.25, "desire": 0.25}
                state = NPCState(
                    npc_id="orm", stress=10, will_state=WillState.FREE, emotion=EmotionTag.NEUTRAL,
                    body_state=dict(bs), posture="standing", intent=Intent.IDLE,
                )
                personality = NPCPersonality(
                    npc_id="orm", tier=NPCTier.MAJOR, drives_base=drives,
                    willpower=50, breakpoint=80, loyalty_base=50,
                )
                event = EventContext(event_type="combat", actor_id="player", success=True,
                                     intensity=0.5, distance=2.5, witness_count=2,
                                     visible_threat_markers=["weapon_melee"])
                return DecisionHub(seed=7).compute(
                    state, personality, event,
                    effective_drives=EffectiveDrives.from_dict(drives),
                    decision_ctx=DecisionContext(compression=ActionSpaceCompression()),
                ).decision

            d_loaded = _hub_decision(lb)
            assert d_loaded.intent is not Intent.IDLE, d_loaded.scores_trace

            # 4b. Физиология доезжает до следующего цикла: снапшот из
            #     ЗАГРУЖЕННОГО состояния несёт fatigue 70.11 / energy 39.82,
            #     и следующий BodyEngine-проход продолжает с них (не сбрасывается).
            loaded_npc["velocity"] = (0.0, 0.0)
            snap2 = build_npc_snapshots(
                [loaded_npc], campaign_id="sp4cc1b2",
                scene_states={"loc_0": {"npc_positions": {"orm": {"activity": "working"}}}},
            )[0]
            assert abs(float(snap2["fatigue"]) - 70.11) < 0.001
            next_pass = BodyEngine().handle([snap2], "sp4cc1b2", 2)[0].payload
            assert next_pass.energy_delta < 0.0  # истощение продолжается с загруженного состояния

            # 4c. Следующая генерация деятельности на загруженном состоянии:
            #     лёгкая остаётся доступной и выбираемой; тяжёлая не запрещена.
            loaded_npc["routine"] = {"schedule": {"00:00-24:00": "resting"}, "current": ""}
            loaded_npc["activity_map"] = {"resting": {"location": "loc_0", "position": "loc_0:bed", "display": "resting"}}
            loaded_npc["position"] = "loc_0:door"
            _, rest_intent = LifeEngine().update_routine(loaded_npc, "12:00", 2)
            assert rest_intent is not None and rest_intent.reason == "schedule:resting"
            assert activity_verdict(lb, "resting") == "available"
            # Вердикт тяжёлой на загруженном состоянии согласован с кэшем
            # (какой бы легальный переход машины ни произошёл на проходе).
            assert activity_verdict(lb, "working") == activity_verdict(cache_bs, "working")
            adapter2.close()
        finally:
            adapter.close()


# ── C1.2: physical_impossible — только из фактов тела ───────────────────

def test_physically_impossible_from_body_facts() -> None:
    """Model C: режим не создаёт невозможность; тело — создаёт.
    Шок ≥0.7 и потеря ОБЕИХ рук блокируют тяжёлую работу; CRITICAL-режим
    сам по себе — нет (критический ≠ невозможный). Лёгкая всегда легальна."""
    bs = _survival_body()
    assert physical_impossible_from_body(bs, "working") is False  # режим ≠ невозможность

    bs_shock = dict(_survival_body(), shock_impulse=0.75)
    assert physical_impossible_from_body(bs_shock, "working") is True
    # Лёгкая не блокируется даже при шоке (инвариант тяжёлая ≠ лёгкая).
    assert physical_impossible_from_body(bs_shock, "resting") is False

    both_arms = [
        {"target_zone": "arm_l", "functional_loss": 0.96, "structural_damage": 0.1},
        {"target_zone": "arm_r", "functional_loss": 0.96, "structural_damage": 0.1},
    ]
    bs_arms = dict(_survival_body(), injuries=both_arms)
    assert physical_impossible_from_body(bs_arms, "working") is True
    # Одна здоровая рука сохраняет объектные действия (S2B.7-5).
    one_arm = [dict(both_arms[0])]
    assert physical_impossible_from_body(dict(_survival_body(), injuries=one_arm), "working") is False

    bs_critical = dict(_survival_body())
    bs_critical["survival_mode"] = {"mode": "critical", "since_game_time": 0.0, "hold": 0, "history": []}
    assert physical_impossible_from_body(bs_critical, "working") is False


def test_generation_falls_back_to_light_when_impossible() -> None:
    """Генерация не пустеет: физически невозможная тяжёлая работа деградирует
    к лёгкой (resting) — NPC остаётся с legal-действием (Model C)."""
    from app.services.npc.life_engine import LifeEngine

    life = LifeEngine()
    npc = _choice_npc("normal", "working")
    npc["body_state"]["shock_impulse"] = 0.75  # факт тела: моторика заблокирована
    npc["activity_map"]["resting"] = {"location": "loc_0", "position": "loc_0:bed", "display": "resting"}
    _, intent = life.update_routine(npc, "12:00", 1)
    assert intent is not None and intent.reason == "schedule:resting"
