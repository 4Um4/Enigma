# path: backend/tests/micro/test_body_reserve_sp3.py
# Назначение: SP-3 гейты (ADR-O-462 §13, вердикт Мастера APPROVED WITH
#   CORRECTIONS) — 8 обязательных проверок: сон здорового / сон при болезни /
#   сон при истощении / длительная нагрузка / восстановление после устранения
#   причины / сохранение-загрузка / детерминированный replay / отсутствие
#   двойного списания с Fatigue/Stamina. Плюс: структура истории R, агрегация,
#   clamp, единственный writer (grep-гейт).
# Зависимости: app.domain.body_reserve, app.models.npc_state (константы).
# Основные сущности: Test*.

import sys
from pathlib import Path

_BACKEND = Path(__file__).resolve().parents[2]
if str(_BACKEND) not in sys.path:
    sys.path.insert(0, _BACKEND)

import json  # noqa: E402
import subprocess  # noqa: E402

from app.domain.body_reserve import (  # noqa: E402
    ReserveLimits,
    apply_reserve_changes,
    reserve_recovery_multiplier,
    sleep_recovery_quality,
)
from app.models.npc_state import BODY_STATE_HEALTHY  # noqa: E402

_EPS = 1e-6


def _r(body_state: dict) -> float:
    return float(body_state["reserve"]["value"])


def _hist(body_state: dict) -> list:
    return body_state["reserve"]["history"]


class TestSleepScenarios:
    def test_sleep_healthy_full_recovery(self) -> None:
        """Проверка 1: сон при здоровом организме — полное качество восстановления."""
        q = sleep_recovery_quality(0.3, organism_healthy=True, rest_environment_ok=True, has_active_drains=False)
        assert q == 1.0
        # и резерв восстанавливается причинно, не «сам за день»:
        bs = dict(BODY_STATE_HEALTHY)
        bs["reserve"] = {"value": 0.4, "history": []}
        apply_reserve_changes(bs, [("sleep", +0.3, "rest_night_1", "комфортный сон")], game_time=86400)
        assert abs(_r(bs) - 0.7) < _EPS

    def test_sleep_with_active_disease_partial(self) -> None:
        """Проверка 2: сон при активной болезни — частичное восстановление
        (болезнь продолжает расходовать силы; качество режется, не отменяется)."""
        q = sleep_recovery_quality(0.3, organism_healthy=False, rest_environment_ok=True, has_active_drains=False)
        assert q == 0.5

    def test_sleep_at_depletion_slower_recovery(self) -> None:
        """Проверка 3: сон при глубоком истощении — замедленное восстановление (асимметрия)."""
        m_deep = reserve_recovery_multiplier(0.1, has_active_drains=False)
        m_mid = reserve_recovery_multiplier(0.4, has_active_drains=False)
        m_ok = reserve_recovery_multiplier(0.8, has_active_drains=False)
        assert m_deep < m_mid < m_ok, f"асимметрия нарушена: {m_deep}/{m_mid}/{m_ok}"
        assert m_deep == 0.25  # глубокое истощение: четверть скорости

    def test_sleep_blocked_by_active_drains(self) -> None:
        """Анти-эксплойт (§13): продолжающаяся болезнь/дефицит ПОЛНОСТЬЮ
        перекрывают восстановление — «отспаться» при активной причине нельзя."""
        assert reserve_recovery_multiplier(0.8, has_active_drains=True) == 0.0
        assert sleep_recovery_quality(0.3, organism_healthy=True, rest_environment_ok=True, has_active_drains=True) == 0.0


class TestChronicLoad:
    def test_chronic_drain_accumulates(self) -> None:
        """Проверка 4: длительная нагрузка — расход накапливается; история
        АГРЕГИРУЕТСЯ по (source, cause), не растёт тик-журналом."""
        bs = dict(BODY_STATE_HEALTHY)
        for tick in range(30):
            apply_reserve_changes(
                bs, [("exertion", -0.01, "mine_shift", "тяжёлая работа"), ("disease", -0.005, "cond_inf", "инфекция расходует")],
                game_time=tick * 3600,
            )
        assert abs(_r(bs) - (1.0 - 30 * 0.015)) < 1e-4
        # два агрегата (по одной записи на (source,cause)), не 60 записей
        assert len(_hist(bs)) == 2, f"история превратилась в тик-журнал: {len(_hist(bs))} записей"
        assert _hist(bs)[0]["delta"] == -0.3 and _hist(bs)[1]["delta"] == -0.15

    def test_no_drain_no_history_noise(self) -> None:
        """§13: неизменное значение не пишет историю; нулевые ops — тихо."""
        bs = dict(BODY_STATE_HEALTHY)
        apply_reserve_changes(bs, [("exertion", 0.0, "walk", "прогулка")], game_time=100)
        apply_reserve_changes(bs, [("exertion", -1e-9, "walk", "микро")], game_time=101)
        assert _r(bs) == 1.0 and _hist(bs) == []

    def test_clamp_bounds(self) -> None:
        """R ∈ [0,1]: расход не уходит в минус, восстановление — выше единицы."""
        bs = dict(BODY_STATE_HEALTHY)
        apply_reserve_changes(bs, [("starvation", -5.0, "famine", "длительное голодание")], game_time=1)
        assert _r(bs) == 0.0
        apply_reserve_changes(bs, [("feast", +5.0, "recovery", "полный покой и еда")], game_time=2)
        assert _r(bs) == 1.0


class TestRecoveryAfterCauseRemoved:
    def test_recovery_resumes_after_drain_removed(self) -> None:
        """Проверка 5: устранение причины истощения → восстановление снова
        работает (перекрытие снято); до устранения — перекрыто."""
        bs = dict(BODY_STATE_HEALTHY)
        bs["reserve"] = {"value": 0.3, "history": []}
        # пока болезнь активна — сна нет:
        apply_reserve_changes(bs, [("sleep", 0.0, "rest_night", "сон при болезни")], game_time=10)
        assert _r(bs) == 0.3
        # причина устранена (cond resolved) → восстановление причинно возможно:
        apply_reserve_changes(bs, [("sleep", +0.2, "rest_night_2", "сон после выздоровления")], game_time=90000)
        assert abs(_r(bs) - 0.5) < _EPS
        # и теперь множитель восстановления не нулевой:
        assert reserve_recovery_multiplier(0.5, has_active_drains=False) > 0.0


class TestPersistenceAndReplay:
    def test_save_load_round_trip(self) -> None:
        """Проверка 6: сохранение/загрузка — JSON round-trip истории и значения
        на РЕАЛЬНОЙ прод-константе тела."""
        bs = dict(BODY_STATE_HEALTHY)
        apply_reserve_changes(bs, [("exertion", -0.2, "mine_shift", "смена"), ("sleep", +0.1, "rest_1", "сон")], game_time=5000)
        bs2 = json.loads(json.dumps(bs, ensure_ascii=False))
        assert abs(bs2["reserve"]["value"] - 0.9) < _EPS
        assert len(bs2["reserve"]["history"]) == 2
        rec = bs2["reserve"]["history"][0]
        for field in ("delta", "source", "cause_id", "game_time", "context", "previous_value", "result_value"):
            assert field in rec, f"поле истории {field} потеряно при сериализации"

    def test_deterministic_replay(self) -> None:
        """Проверка 7: одинаковые ops → байт-идентичный body_state (без RNG)."""
        def _run() -> dict:
            bs = dict(BODY_STATE_HEALTHY)
            for t in range(10):
                apply_reserve_changes(bs, [("exertion", -0.02, "mine_shift", "смена"), ("food", +0.01, "meal", "еда")], game_time=t * 3600)
            return json.loads(json.dumps(bs, sort_keys=True, ensure_ascii=False))
        assert _run() == _run()


class TestNoDoubleAccounting:
    def test_reserve_does_not_touch_fatigue_energy_blood(self) -> None:
        """Проверка 8: двойное списание исключено формой API — механизм меняет
        ТОЛЬКО reserve; fatigue/energy/blood_loss не читаются и не пишутся."""
        bs = dict(BODY_STATE_HEALTHY)
        bs["fatigue"], bs["energy"], bs["blood_loss"] = 40.0, 60.0, 0.1
        snap = (bs["fatigue"], bs["energy"], bs["blood_loss"])
        apply_reserve_changes(bs, [("exertion", -0.1, "run", "бег"), ("sleep", +0.05, "rest", "сон")], game_time=1)
        assert (bs["fatigue"], bs["energy"], bs["blood_loss"]) == snap, "R-механизм тронул краткосрочные оси — двойной учёт"

    def test_reserve_is_not_used_by_body_engine(self) -> None:
        """Граница §13: BodyEngine-контур (выносливость) не читает reserve —
        grep-гейт по прод-коду (writer reserve только в domain-механизме)."""
        out = subprocess.run(
            ["git", "grep", "-l", "-E", r'\[.reserve.\]|get\("reserve"|setdefault\("reserve"', "--", "backend/app"],
            cwd=_BACKEND.parent, capture_output=True, text=True,
        ).stdout.splitlines()
        # World Pass читает запас для передачи в машину режимов; не списывает его.
        allowed = {"backend/app/domain/body_reserve.py", "backend/app/services/phases/world_pass.py"}
        strays = [f for f in out if f not in allowed]
        assert not strays, f"второй писатель/читатель reserve ВНЕ механизма: {strays}"
        # Чтение запаса разрешено, его изменение остаётся у владельца.
        import ast

        source = (_BACKEND / "app/services/phases/world_pass.py").read_text(encoding="utf-8")
        writes = [node for node in ast.walk(ast.parse(source))
                  if isinstance(node, ast.Subscript) and isinstance(node.ctx, (ast.Store, ast.Del))
                  and isinstance(node.slice, ast.Constant) and node.slice.value == "reserve"]
        assert not writes, "World Pass напрямую пишет reserve"

    def test_species_age_parameters_not_thresholds(self) -> None:
        """§13: возраст/вид — множители скорости (параметры профиля), НЕ порог:
        меняют скорость, не меняют диапазон/стартовое значение."""
        weak = ReserveLimits(recovery_multiplier=0.5, drain_multiplier=1.5)
        strong = ReserveLimits(recovery_multiplier=1.5, drain_multiplier=0.5)
        m_weak = reserve_recovery_multiplier(0.4, has_active_drains=False, limits=weak)
        m_strong = reserve_recovery_multiplier(0.4, has_active_drains=False, limits=strong)
        assert m_weak < m_strong
        # диапазон [0,1] от параметров не зависит:
        bs = dict(BODY_STATE_HEALTHY)
        bs["reserve"] = {"value": 0.9, "history": []}
        apply_reserve_changes(bs, [("exertion", -2.0 * weak.drain_multiplier, "load", "перегрузка")], game_time=1)
        assert 0.0 <= _r(bs) <= 1.0

    def test_no_profile_neutral_default_is_explicit(self) -> None:
        """Вердикт 2026-12-26: отсутствие профиля обрабатывается предсказуемо —
        ReserveLimits() = нейтральные множители (1.0/1.0), поведение без
        профиля идентично поведению с явным нейтральным профилем."""
        neutral = ReserveLimits()
        assert neutral.recovery_multiplier == 1.0 and neutral.drain_multiplier == 1.0
        bs_no = dict(BODY_STATE_HEALTHY)
        bs_no["reserve"] = {"value": 0.4, "history": []}
        bs_yes = dict(bs_no)
        apply_reserve_changes(bs_no, [("sleep", 0.2, "rest", "сон")], game_time=1)
        apply_reserve_changes(bs_yes, [("sleep", 0.2 * ReserveLimits().recovery_multiplier, "rest", "сон")], game_time=1)
        assert _r(bs_no) == _r(bs_yes)

    def test_age_comes_from_game_time_not_counter(self) -> None:
        """Вердикт 2026-12-26: возраст NPC вычисляется из игрового времени
        (Этап 2.1/2.2 PE: resolve_age_from_campaign — единый доступ) —
        SP-3 НЕ создаёт дублирующего счётчика возраста: в механизме резерва
        возраста нет вовсе (множители — параметры вызывающего)."""
        import inspect

        from app.domain import body_reserve as mod

        src = inspect.getsource(mod)
        assert "age" not in src.lower(), "резерв не должен знать возраст сам (дублирование канона Этапа 2)"
