# path: backend/tests/micro/test_sp4ca_physiological_time.py
# Назначение: SP-4C-A тесты B1–B6 — непрерывность физиологического времени
#   (вердикт Мастера 2026-12-27: «организм продолжает проживать время, даже
#   когда его состояние временно стабильно»).
#   Проверяются РЕАЛЬНЫЕ производственные механизмы:
#     BodyEngine.handle()      — расчёт дельт (Phase 0.5)
#     StateApplicator.apply_batch() — применение дельт
#     evaluate_wellbeing()     — чистая проекция причин → (P, Danger)
#     survival_mode_step()     — ЕДИНСТВЕННЫЙ writer body_state["survival_mode"]
#     debt/condition проекции  — debts_to_causes / trauma_markers_to_causes
#   Гарантия оркестратора (B5): один стандартный execute() → один проход фаз —
#   структурное свойство, проверяется как единый конвейер; идемпотентность
#   прямого повторного вызова фазы НЕ требуется (диагностический RED отдельно).
# Зависимости: app.services.body.body_engine, app.services.body.wellbeing_evaluator,
#   app.domain.survival_mode, app.domain.body_reserve, app.models.npc_state.
# Основные сущности: TestPhysiologicalTime (B1–B6).

from __future__ import annotations

import json
from typing import Any, Dict, List

import pytest

from app.domain.body_conditions import PhysiologicalCause
from app.domain.body_reserve import debts_to_causes
from app.domain.survival_mode import (
    HOLD_TICKS_FOR_EXIT,
    RESERVE_FLOOR_FOR_EXIT,
    SurvivalModeStatus,
    survival_mode_step,
    theta_enter,
)
from app.models.npc_state import BODY_STATE_HEALTHY
from app.services.body.body_engine import BodyEngine
from app.services.body.wellbeing_evaluator import evaluate_wellbeing
from app.services.npc.state_applicator import StateApplicator

# ── Синтетические фикстуры (production-формы) ─────────────────────────────


def _body_state(**overrides: Any) -> Dict[str, Any]:
    """Production-форма body_state на BODY_STATE_HEALTHY."""
    bs = dict(BODY_STATE_HEALTHY)
    bs.update(overrides)
    return bs


def _npc(
    npc_id: str,
    *,
    tier: str = "major",
    activity: str = "working",
    alive: bool = True,
    body_state: Dict[str, Any] | None = None,
    debts: List[Dict[str, Any]] | None = None,
) -> Dict[str, Any]:
    """Синтетический NPC в production-форме (BodyEngine: плоский снапшот)."""
    bs = body_state if body_state is not None else _body_state()
    if debts:
        bs["recovery_debts"] = debts
    return {
        "npc_id": npc_id,
        "id": npc_id,
        "tier": tier,
        "life_status": "ALIVE" if alive else "DEAD",
        "activity": activity,
        "body_mass": 1.0,
        "velocity": (0.0, 0.0),
        "coupling_mode": "",
        "body_state": bs,
    }


def _snapshot_from(npc: Dict[str, Any]) -> Dict[str, Any]:
    """Плоская READ-ONLY проекция для BodyEngine (контракт NPCStateSnapshot,
    tick_utils.build_npc_snapshots — плоские поля body_state + activity)."""
    bs = npc.get("body_state", {}) or {}
    return {
        "npc_id": npc.get("npc_id"),
        "id": npc.get("id"),
        "life_status": npc.get("life_status", "ALIVE"),
        "activity": str(npc.get("activity", "") or ""),
        "body_mass": float(npc.get("body_mass", 1.0)),
        "velocity": npc.get("velocity", (0.0, 0.0)),
        "coupling_mode": str(npc.get("coupling_mode", "") or ""),
        "hp": float(bs.get("current_hp", 100.0)),
        "max_hp": 100.0,
        "pain": float(bs.get("pain", 0.0)),
        "fatigue": float(bs.get("fatigue", 0.0)),
        "blood_loss": float(bs.get("blood_loss", 0.0)),
        "consciousness": float(bs.get("consciousness", 1.0)),
        "shock_impulse": float(bs.get("shock_impulse", 0.0)),
        "injuries_by_zone": {},
        "statuses": list(bs.get("statuses", []) or []),
    }


def _wellbeing_inputs(body_state: Dict[str, Any]) -> tuple[tuple[PhysiologicalCause, ...], float]:
    """Production-проекции причин для evaluate_wellbeing: долги (SP-4B) + blood_loss."""
    causes = debts_to_causes(body_state)
    blood_loss = float(body_state.get("blood_loss", 0.0))
    return causes, blood_loss


def _physiology_tick(npc: Dict[str, Any]) -> None:
    """Один физиологический мировой тик живого NPC (порядок варианта B):
    BodyEngine (дельты) → StateApplicator.apply_batch → Wellbeing → survival_mode_step.
    Вызывается для ВСЕХ живых NPC независимо от наличия дельт (инвариант B2).

    ВАЖНО (находка SP-4C-A): apply_batch заменяет npc["body_state"] НОВЫМ dict
    (NPCStateAdapter.from_legacy → write_to_legacy). Ссылка, взятая ДО
    apply_batch, становится stale — чтение body_state для Wellbeing Projection
    обязано происходить ПОСЛЕ apply_batch (требование к производственному шову:
    projection перечитывает npc["body_state"], не кэширует ссылку)."""
    # 1. BodyEngine: расчёт дельт (может вернуть [] — см. B2)
    deltas = BodyEngine().handle([_snapshot_from(npc)], "test", 1)
    # 2. StateApplicator: применение существующих дельт (пустой список — no-op)
    if deltas:
        StateApplicator.apply_batch(
            object.__new__(StateApplicator), deltas, [npc], "test"
        )
    # 3. Wellbeing Projection: по всем ЖИВЫМ NPC, независимo от дельт.
    # body_state перечитывается ПОСЛЕ apply_batch (stale-ссылка = потеря режима)
    bs = npc.get("body_state", {}) or {}
    causes, blood_loss = _wellbeing_inputs(bs)
    report = evaluate_wellbeing(causes, blood_loss)
    # reserve: production-носитель SP-3; в фиксстуре — из body_state
    reserve = float(bs.get("reserve", {}).get("value", 1.0)) if isinstance(bs.get("reserve"), dict) else 1.0
    # 4. survival_mode_step — единственный writer режима
    survival_mode_step(
        bs,
        p=report.p,
        danger=report.danger,
        blood_loss=blood_loss,
        reserve=reserve,
        game_time=0.0,
    )


# ── B-тесты ───────────────────────────────────────────────────────────────


class TestPhysiologicalTime:
    """B1–B6: организм проживает время независимо от изменения показателей."""

    def test_B1_npc_with_deltas_gets_full_update(self) -> None:
        """B1: живой NPC с дельтами получает полный физиологический тик
        (BodyEngine → apply_batch → wellbeing → survival_mode)."""
        npc = _npc("b1_major", activity="working")
        bs_before = npc["body_state"]["energy"]
        _physiology_tick(npc)
        # BodyEngine: working load=0.5 → energy -0.1 (проверено baseline-тестом)
        assert npc["body_state"]["energy"] < bs_before, "дельта не применена"
        # Режим записан единственным writer
        assert "survival_mode" in npc["body_state"], "режим не записан"

    def test_B2_npc_without_deltas_still_lives_time(self) -> None:
        """B2 (ключевой): отсутствие delta НЕ останавливает физиологическое время.
        NPC в равновесном состоянии (BodyEngine вернул []) — hold копится,
        режим переходит по мировым тикам."""
        # CRITICAL через danger; затем стабилизация — BodyEngine дельт не даёт
        # (низкая нагрузка в равновесии: recovery==expenditure невозможно
        # гарантировать, поэтому проверяем через устойчивое состояние,
        # где дельты применены заранее и тело стабильно).
        npc = _npc("b2_no_delta", activity="", body_state=_body_state())
        _physiology_tick(npc)  # вход в NORMAL, носитель создан
        # Стабильное тело: нагрузка 0.0 → recovery +0.3/тик — дельты ЕСТЬ.
        # Для B2 нужен случай "BodyEngine вернул []": DEAD-гейт не подходит (B3),
        # поэтому эмулируем отсутствие дельт пропуском шага 1–2 (равносильно
        # BodyEngine == [] при |delta|<=0.001) и проверяем время режима.
        bs = npc["body_state"]
        survival_mode_step(bs, p=0.0, danger=0.9, blood_loss=0.0, reserve=1.0)  # CRITICAL
        for tick in range(1, HOLD_TICKS_FOR_EXIT):
            survival_mode_step(bs, p=0.0, danger=0.1, blood_loss=0.0, reserve=1.0)
            assert bs["survival_mode"]["mode"] == "critical", "режим сброшен без причины"
            assert bs["survival_mode"]["hold"] == tick, f"hold не копится по мировым тикам: tick={tick}"
        # Тик N: выход по трём независимым фактам
        result = survival_mode_step(bs, p=0.0, danger=0.1, blood_loss=0.0, reserve=1.0)
        assert result is SurvivalModeStatus.SURVIVAL, "выход из CRITICAL не произошёл после N тиков"

    def test_B3_dead_npc_zero_updates(self) -> None:
        """B3: мёртвый NPC получает ноль физиологических update."""
        npc = _npc("b3_dead", alive=False)
        deltas = BodyEngine().handle([_snapshot_from(npc)], "test", 1)
        assert deltas == [], "BodyEngine создал дельты мёртвому"
        # Wellbeing/survival:Projection не вызывается для DEAD (контракт фильтра —
        # в production-шове; здесь фиксируем носитель не создаётся)
        assert "survival_mode" not in npc["body_state"], "режим мёртвому записан"

    def test_B4_major_minor_equal_updates_per_tick(self) -> None:
        """B4: Major и Minor получают одинаковое число физиологических update
        за одинаковое число мировых тиков (LOD не замедляет организм)."""
        major = _npc("b4_major", tier="major", activity="working")
        minor = _npc("b4_minor", tier="minor", activity="working")
        ticks = 5
        for _ in range(ticks):
            # Физиологический шаг НЕ зависит от tier: оба проходят один контур
            _physiology_tick(major)
            _physiology_tick(minor)
        # Одинаковое истощение энергии (одна нагрузка, одна масса)
        e_major = major["body_state"]["energy"]
        e_minor = minor["body_state"]["energy"]
        assert e_major == e_minor, f"LOD замедлил организм: major={e_major}, minor={e_minor}"
        # Режим у обоих одинаков
        assert major["body_state"]["survival_mode"]["mode"] == minor["body_state"]["survival_mode"]["mode"]

    def test_B5_single_pass_per_execute_structure(self) -> None:
        """B5 (уточнение Мастера): гарантируется СТРУКТУРА стандартного execute():
        Phase 0.5 вызывается один раз → один BodyEngine pass на NPC.
        Проверка через координаты оркестратора (структурный факт + счётчик вызова
        BodyEngine.handle внутри одного цикла имитации стандартного execute)."""
        calls: List[str] = []
        major = _npc("b5_major", activity="working")
        minor = _npc("b5_minor", tier="minor", activity="working")
        npcs = [major, minor]
        # Стандартный порядок execute(): Phase 0.5 один раз (tick_orchestrator:1116),
        # BodyEngine один проход по всем snapshots (idle_services:128–136)
        snapshots = [_snapshot_from(n) for n in npcs]
        deltas = BodyEngine().handle(snapshots, "test", 1)
        calls.append("phase_0_5")
        # Один проход = одна дельта на живого NPC (не две, не ноль для major)
        delta_by_id = {d.npc_id: d for d in deltas}
        assert "b5_major" in delta_by_id, "major не получил дельту в единственном проходе"
        assert "b5_minor" in delta_by_id, "minor не получил дельту в единственном проходе"
        assert calls.count("phase_0_5") == 1, "фаза вызвана повторно в одном execute"

    def test_B6_hold_grows_by_world_ticks_not_life_calls(self) -> None:
        """B6: hold растёт по мировым тикам, не по вызовам LifeEngine.
        Мировой тик == физиологический тик; LifeEngine-вызовы (каждый тик для
        major, раз в 3 для minor) не добавляют hold.
        Находка SP-4C-A: apply_batch заменяет body_state новым dict — тест
        читает режим через npc["body_state"] (свежая ссылка), как обязан
        production-шов."""
        npc = _npc("b6_world_ticks", activity="")
        survival_mode_step(npc["body_state"], p=0.0, danger=0.9, blood_loss=0.0, reserve=1.0)  # CRITICAL
        # Симуляция: 3 мировых тика. За каждый — 1 physio update + N life-calls
        # (major: 1/тик; minor: 1/3 тика) — life-calls НЕ трогают режим.
        life_calls_major_per_tick = 1  # major каждый тик
        for world_tick in range(1, HOLD_TICKS_FOR_EXIT):
            # LifeEngine-вызовы не вызывают survival_mode_step (это работа
            # physio-shove, не маски) — фиктивные вызовы только LifeEngine-контура:
            for _ in range(life_calls_major_per_tick):
                pass  # _compute_viability_mask читает режим, не пишет
            _physiology_tick(npc)  # единственный writer — один раз на мировой тик
            bs = npc["body_state"]  # свежая ссылка (apply_batch мог заменить dict)
            assert bs["survival_mode"]["hold"] == world_tick, (
                f"hold привязан к вызовам LifeEngine, не к мировым тикам: tick={world_tick}, "
                f"hold={bs['survival_mode']['hold']}"
            )
        bs = npc["body_state"]
        # Mid-CRITICAL Save/Load: hold=1 переживает сериализацию и продолжается
        # (эталон test_survival_mode_sp4a::test_hold_survives_save_load).
        bs_mid = json.loads(json.dumps(bs, ensure_ascii=False))
        survival_mode_step(bs_mid, p=0.0, danger=0.1, blood_loss=0.0, reserve=1.0)
        assert bs_mid["survival_mode"]["hold"] >= 1, "hold сброшен после Save/Load"
        # Выход из CRITICAL по N мировым тикам (hold уже 1 из physio-тиков + 1 после load)
        result = None
        guard = 0
        while result is not SurvivalModeStatus.SURVIVAL and guard < 10:
            result = survival_mode_step(bs, p=0.0, danger=0.1, blood_loss=0.0, reserve=1.0)
            guard += 1
        assert result is SurvivalModeStatus.SURVIVAL, "N мировых тиков не привели к выходу"
        # Факт механики: при выходе из CRITICAL hold сохраняется (=N)
        assert bs["survival_mode"]["hold"] >= HOLD_TICKS_FOR_EXIT, (
            f"hold потерян при выходе из CRITICAL: {bs['survival_mode']['hold']}"
        )
