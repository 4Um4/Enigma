# path: backend/tests/micro/test_survival_mode_sp4a.py
# Назначение: SP-4A гейты (ADR-O-465 ACCEPTED WITH CONDITIONS): машина режимов
#   — носитель body_state.survival_mode (единый writer), переходы-функция
#   f(previous_mode, physiology, hold) с гистерезисом каждой ступени, CRITICAL
#   вход немедленно / выход по трём независимым фактам (стабилизация + удержание
#   N тиков игрового времени + достаточное состояние; hold переживает Save/Load),
#   детерминизм, single-writer grep-гейт, отсутствие API воли.
# Зависимости: app.domain.survival_mode, app.models.npc_state.
# Основные сущности: Test*.

import sys
from pathlib import Path

_BACKEND = Path(__file__).resolve().parents[2]
if str(_BACKEND) not in sys.path:
    sys.path.insert(0, _BACKEND)

import json  # noqa: E402
import subprocess  # noqa: E402

import pytest  # noqa: E402

from app.domain.survival_mode import (  # noqa: E402
    HOLD_TICKS_FOR_EXIT,
    RESERVE_FLOOR_FOR_EXIT,
    SurvivalModeError,
    SurvivalModeStatus,
    theta_enter,
    viability_constraints,
    survival_mode_step,
)


def _bs(start: float = 1.0) -> dict:
    bs = dict(BODY_STATE_HEALTHY_SRC())
    bs["reserve"] = {"value": start, "history": []}
    return bs


def BODY_STATE_HEALTHY_SRC() -> dict:
    from app.models.npc_state import BODY_STATE_HEALTHY
    return dict(BODY_STATE_HEALTHY)


def _step(bs: dict, *, p: float = 0.0, danger: float = 0.1, blood_loss: float = 0.0,
          reserve: float = 1.0, tick: int = 0, game_time: float = 0.0) -> SurvivalModeStatus:
    return survival_mode_step(bs, p=p, danger=danger, blood_loss=blood_loss, reserve=reserve,
                              tick=tick, game_time=game_time)


class TestTransitions:
    def test_normal_to_strained_at_threshold(self) -> None:
        bs = _bs()
        r = 1.0
        assert _step(bs, p=theta_enter(r) - 0.01, reserve=r) is SurvivalModeStatus.NORMAL
        assert _step(bs, p=theta_enter(r), reserve=r) is SurvivalModeStatus.STRAINED

    def test_strained_to_survival_step_up(self) -> None:
        bs = {"survival_mode": {"mode": "strained", "since_game_time": 0.0, "hold": 0, "history": []}}
        r = 1.0
        assert _step(bs, p=theta_enter(r) + 0.25, reserve=r) is SurvivalModeStatus.SURVIVAL

    def test_fast_degradation_skips_up(self) -> None:
        """Повышение через несколько ступеней легально (резкое ухудшение)."""
        bs = _bs()
        r = 1.0
        assert _step(bs, p=theta_enter(r) + 0.25, reserve=r) is SurvivalModeStatus.SURVIVAL

    def test_down_one_step_only(self) -> None:
        """Понижение — только на одну ступень: SURVIVAL → STRAINED, не сразу NORMAL."""
        bs = {"survival_mode": {"mode": "survival", "since_game_time": 0.0, "hold": 0, "history": []}}
        assert _step(bs, p=0.0, reserve=1.0) is SurvivalModeStatus.STRAINED

    def test_hysteresis_no_jitter_at_boundary(self) -> None:
        """Гистерезис: P около порога — режим не дрожит (выход ниже входа на 0.05)."""
        bs = _bs()
        r = 1.0
        _step(bs, p=theta_enter(r), reserve=r)  # вошли в STRAINED
        assert _step(bs, p=theta_enter(r) - 0.04, reserve=r) is SurvivalModeStatus.STRAINED
        assert _step(bs, p=theta_enter(r) - 0.06, reserve=r) is SurvivalModeStatus.NORMAL

    def test_survival_exit_hysteresis(self) -> None:
        """Выход из SURVIVAL ниже входа (+0.25 вход, +0.20 выход)."""
        bs = {"survival_mode": {"mode": "survival", "since_game_time": 0.0, "hold": 0, "history": []}}
        r = 1.0
        assert _step(bs, p=theta_enter(r) + 0.20, reserve=r) is SurvivalModeStatus.SURVIVAL
        assert _step(bs, p=theta_enter(r) + 0.19, reserve=r) is SurvivalModeStatus.STRAINED


class TestCritical:
    def test_critical_entry_immediate_by_danger(self) -> None:
        """У1: вход в CRITICAL немедленный по Danger ≥ 0.8 из любого режима."""
        bs = _bs()
        assert _step(bs, danger=0.85, reserve=1.0) is SurvivalModeStatus.CRITICAL
        bs = {"survival_mode": {"mode": "survival", "since_game_time": 0.0, "hold": 0, "history": []}}
        assert _step(bs, danger=0.85, reserve=1.0) is SurvivalModeStatus.CRITICAL

    def test_critical_entry_by_blood_loss_50pct(self) -> None:
        """Кровопотеря ≥ 0.5 = потеря 50% расчётного объёма крови → CRITICAL."""
        bs = _bs()
        assert _step(bs, blood_loss=0.5, reserve=1.0) is SurvivalModeStatus.CRITICAL

    def test_critical_exit_requires_hold_and_reserve(self) -> None:
        """Условие 1 вердикта: выход — стабилизация удержана N тиков И достаточное состояние.
        После выхода из CRITICAL машина в SURVIVAL; при продолжении здоровых тиков
        далее понижение идёт по одной ступени (не проверяется здесь)."""
        bs = _bs()
        _step(bs, danger=0.9, reserve=1.0)  # CRITICAL
        r = SurvivalModeStatus.CRITICAL
        for tick in range(1, HOLD_TICKS_FOR_EXIT):
            r = _step(bs, danger=0.1, blood_loss=0.0, reserve=0.3, tick=tick)
            assert r is SurvivalModeStatus.CRITICAL, f"ранний выход на тике удержания {tick}"
        r = _step(bs, danger=0.1, blood_loss=0.0, reserve=0.3, tick=HOLD_TICKS_FOR_EXIT)
        assert r is SurvivalModeStatus.SURVIVAL, f"выход после удержания не состоялся: {r}"

    def test_critical_hold_resets_on_unstable(self) -> None:
        """Стабилизация сбрасывается при повторной опасности (нельзя копить рывками)."""
        bs = _bs()
        _step(bs, danger=0.9, reserve=1.0)
        _step(bs, danger=0.1, blood_loss=0.0, reserve=1.0, tick=1)  # hold=1
        _step(bs, danger=0.9, reserve=1.0, tick=2)  # нестабильно — сброс
        r = _step(bs, danger=0.1, blood_loss=0.0, reserve=1.0, tick=3)
        assert r is SurvivalModeStatus.CRITICAL

    def test_critical_exit_needs_reserve_floor(self) -> None:
        """«Достаточное состояние»: reserve ниже floor — выход не происходит."""
        bs = _bs()
        _step(bs, danger=0.9, reserve=1.0)
        r = SurvivalModeStatus.CRITICAL
        for tick in range(1, HOLD_TICKS_FOR_EXIT + 2):
            r = _step(bs, danger=0.1, blood_loss=0.0, reserve=0.05, tick=tick)
        assert r is SurvivalModeStatus.CRITICAL


class TestPersistenceAndDeterminism:
    def test_hold_survives_save_load(self) -> None:
        """Условие 1: удержание переживает Save/Load (носитель в body_state)."""
        bs = _bs()
        _step(bs, danger=0.9, reserve=1.0)
        _step(bs, danger=0.1, blood_loss=0.0, reserve=0.5, p=0.1, tick=1)  # hold=1
        bs2 = json.loads(json.dumps(bs, ensure_ascii=False))
        r = survival_mode_step(bs2, p=0.1, danger=0.1, blood_loss=0.0, reserve=0.5, tick=2)
        assert bs2["survival_mode"]["hold"] >= 1, "удержание сброшено при загрузке"
        assert r is SurvivalModeStatus.CRITICAL

    def test_mode_survives_save_load_no_recalculation(self) -> None:
        """Режим восстанавливается из Save без пересчёта (гистерезис-память)."""
        bs = _bs()
        _step(bs, p=theta_enter(1.0), reserve=1.0)  # STRAINED
        bs2 = json.loads(json.dumps(bs, ensure_ascii=False))
        assert bs2["survival_mode"]["mode"] == "strained"

    def test_deterministic_replay(self) -> None:
        def _run() -> str:
            bs = _bs()
            for i, (p, danger, bl) in enumerate([(0.1, 0.1, 0.0), (0.9, 0.9, 0.0), (0.2, 0.1, 0.0), (0.4, 0.1, 0.0)]):
                _step(bs, p=p, danger=danger, blood_loss=bl, reserve=0.5, tick=i, game_time=i * 3600)
            return json.dumps(bs, sort_keys=True, ensure_ascii=False)
        assert _run() == _run()

    def test_history_records_transitions(self) -> None:
        bs = _bs()
        _step(bs, p=theta_enter(1.0), reserve=1.0, tick=1)
        h = bs["survival_mode"]["history"]
        assert h[-1]["from"] == "normal" and h[-1]["to"] == "strained" and h[-1]["reason"]


class TestGuards:
    def test_p_out_of_bounds_fails_loud(self) -> None:
        with pytest.raises(SurvivalModeError):
            _step(bs=_bs(), p=1.5, reserve=1.0)

    def test_viability_constraints_levels(self) -> None:
        """Этап C: 4 уровня (impossible — телесные факты; risky — воля может выбрать)."""
        bs = _bs()
        survival_mode_step(bs, p=0.0, danger=0.0, blood_loss=0.0, reserve=1.0)
        c = viability_constraints(bs, physical_impossible=("fly",), risky_actions=("fight_through_pain",), limited_actions=("carry_heavy",))
        assert c.mode is SurvivalModeStatus.NORMAL
        assert "fly" in c.impossible and "fight_through_pain" in c.risky
        assert "carry_heavy" not in c.limited  # NORMAL — доступно без существенных ограничений
        _step(bs, p=theta_enter(1.0), reserve=1.0)  # → STRAINED
        c2 = viability_constraints(bs, limited_actions=("carry_heavy",))
        assert "carry_heavy" in c2.limited
        _step(bs, danger=0.9, reserve=1.0)  # → CRITICAL
        c3 = viability_constraints(bs)
        assert c3.mode is SurvivalModeStatus.CRITICAL

    def test_single_writer_gate(self) -> None:
        out = subprocess.run(
            ["git", "grep", "-l", "survival_mode", "--", "backend/app"],
            cwd=_BACKEND.parent, capture_output=True, text=True,
        ).stdout.splitlines()
        # World Pass вызывает единственного writer, но сам поле режима не пишет.
        # SP-4C-C1: life_engine/tick_utils — READ-ONLY консьюмеры производных
        # (activity_verdict/risk_premium_for); запись поля ими запрещена AST-гейтом ниже.
        allowed = {
            "backend/app/domain/survival_mode.py",
            "backend/app/services/phases/world_pass.py",
            "backend/app/services/npc/life_engine.py",
            "backend/app/services/tick_utils.py",
            # SP-4C-C1: combat-снапшоты — read-only консьюмер risk_premium_for
            # (та же проекция, что tick_utils; запись поля запрещена AST-гейтом).
            "backend/app/services/combat/combat_subscriber.py",
            # causality_manifest — декларация контракта (CONSUMER-GAP), не код.
            "backend/app/models/causality_manifest.py",
        }
        strays = [f for f in out if f not in allowed]
        assert not strays, f"писатели survival_mode ВНЕ механизма: {strays}"
        # Разрешение на вызов writer не разрешает прямую запись из World Pass.
        import ast

        # AST-гейт для всех разрешённых файлов: НИКТО вне domain-модуля не пишет
        # subscript "survival_mode" (Store/Del).
        for rel in allowed - {"backend/app/domain/survival_mode.py"}:
            source = (_BACKEND / rel.removeprefix("backend/").replace("/", "/")).read_text(encoding="utf-8")
            writes = [node for node in ast.walk(ast.parse(source))
                      if isinstance(node, ast.Subscript) and isinstance(node.ctx, (ast.Store, ast.Del))
                      and isinstance(node.slice, ast.Constant) and node.slice.value == "survival_mode"]
            assert not writes, f"{rel} напрямую пишет survival_mode"

    def test_no_will_api(self) -> None:
        """Воля не влияет на режим: нет API принудительного изменения/сброса."""
        from app.domain import survival_mode as mod
        public = [n for n, f in vars(mod).items() if callable(f) and not n.startswith("_")]
        assert not any(any(w in n.lower() for w in ("force", "override", "will", "reset")) for n in public), (
            f"недопустимый API воли: {public}"
        )
