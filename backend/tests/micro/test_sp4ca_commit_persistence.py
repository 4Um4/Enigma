# path: backend/tests/micro/test_sp4ca_commit_persistence.py
# Назначение: SP-4C-A тесты C1–C3 + ре-вход CRITICAL — сохранение режима
#   через ПРОИЗВОДСТВЕННЫЙ путь коммита (SceneManager.commit → deepcopy
#   → unlock_tick → atomic_commit_all → SQLite → load_npc_runtime), без
#   самодельной сериализации.
#   Требование корректности шва (находка B6): запись survival_mode идёт в
#   АКТУАЛЬНЫЙ npc["body_state"] ПОСЛЕ apply_batch; commit снимает deepcopy —
#   последующие мутации ссылки не влияют на сохранённое.
#   C-доп (вердикт): повторный вход в CRITICAL с hold=N не даёт мгновенного
#   выхода — счётчик жизненного цикла не наследует прошлое удержание.
# Зависимости: app.services.scene_state_manager.SceneStateManager,
#   SqlitePersistenceAdapter (временная БД), production-механизмы B-этапа.
# Основные сущности: TestCommitPersistence (C1–C3), TestCriticalRelapse.

from __future__ import annotations

import tempfile
from pathlib import Path
from typing import Any, Dict, List

import pytest

from app.domain.survival_mode import (
    HOLD_TICKS_FOR_EXIT,
    SurvivalModeStatus,
    survival_mode_step,
)
from app.models.npc_state import BODY_STATE_HEALTHY
from app.services.body.body_engine import BodyEngine
from app.services.npc.state_applicator import StateApplicator
from app.services.scene_state_manager import SceneStateManager
from app.services.state.sqlite_persistence_adapter import SqlitePersistenceAdapter


# ── Фикстуры ──────────────────────────────────────────────────────────────


def _npc(
    npc_id: str,
    *,
    activity: str = "working",
    alive: bool = True,
    **body_overrides: Any,
) -> Dict[str, Any]:
    bs = dict(BODY_STATE_HEALTHY)
    bs.update(body_overrides)
    return {
        "npc_id": npc_id,
        "id": npc_id,
        "tier": "major",
        "life_status": "ALIVE" if alive else "DEAD",
        "activity": activity,
        "body_mass": 1.0,
        "velocity": (0.0, 0.0),
        "coupling_mode": "",
        "body_state": bs,
        "location_id": "tavern",
    }


def _snapshot_from(npc: Dict[str, Any]) -> Dict[str, Any]:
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


def _make_scene_manager(tmpdir: Path) -> SceneStateManager:
    """SceneStateManager + SQLite persistence во временной директории (production-путь)."""
    adapter = SqlitePersistenceAdapter(tmpdir / "state.db")
    return SceneStateManager(persistence=adapter)


def _ensure_scene(sm: SceneStateManager, campaign_id: str) -> None:
    """Создаёт сцену в persistence: lock_for_tick требует существующую сцену
    (get_scene_state_uncached → None при отсутствии → тик-лок не встанет,
    unlock_tick не персистит). Production-путь инициализации: первый
    atomic_commit_all создаёт scene-ключ, дальнейшие тики идут через lock."""
    sm._persistence.atomic_commit_all(
        campaign_id=campaign_id,
        all_scenes={"tavern": {"location_id": "tavern", "tick": 0, "game_time_seconds": 0.0}},
        npc_states=[],
    )


def _commit_npc(sm: SceneStateManager, campaign_id: str, npc: Dict[str, Any]) -> None:
    """Production-путь коммита одного NPC: lock_for_tick → commit (deepcopy
    в тик-кэш) → unlock_tick (atomic_commit_all → SQLite).
    Повторяет порядок commit_phase.py:163–198 для одного NPC без полного тика."""
    scene_state = {"location_id": "tavern", "tick": 1, "game_time_seconds": 60.0}
    sm.lock_for_tick(campaign_id, "tavern")
    try:
        saved = sm.commit(campaign_id, scene_state, npc_dicts=[npc])
        assert saved == 2, f"commit вернул {saved} — persistence отсутствует"
    finally:
        sm.unlock_tick(campaign_id)


def _close(sm: SceneStateManager) -> None:
    """Закрывает SQLite-соединение до удаления tmpdir (WinError 32: файл занят)."""
    if getattr(sm, "_persistence", None) is not None:
        sm._persistence.close()


def _load_npc_runtime(sm: SceneStateManager, campaign_id: str) -> List[Dict[str, Any]]:
    """Production-путь загрузки: unlock_tick → atomic_commit_all → load_npc_runtime."""
    adapter = sm._persistence
    loaded = adapter.load_npc_runtime(campaign_id)
    assert loaded is not None, "runtime NPC не сохранён в SQLite"
    return loaded


# ── C-тесты ───────────────────────────────────────────────────────────────


class TestCommitPersistence:
    """C1–C3: survival_mode сохраняется production-путём коммита и загрузки."""

    def test_C1_mode_in_same_commit_as_body(self) -> None:
        """C1: survival_mode, записанный ПОСЛЕ apply_batch в актуальный
        body_state, попадает в тот же SQLite-коммит, что остальные поля тела."""
        with tempfile.TemporaryDirectory() as td:
            sm = _make_scene_manager(Path(td))
            campaign = "sp4ca_c1"
            _ensure_scene(sm, campaign)
            npc = _npc("c1_npc", activity="working")
            # Полный physio-порядок шва (находка B6):
            deltas = BodyEngine().handle([_snapshot_from(npc)], campaign, 1)
            if deltas:
                StateApplicator.apply_batch(object.__new__(StateApplicator), deltas, [npc], campaign)
            bs = npc["body_state"]  # ПЕРЕЧИТКА после apply_batch (находка B6)
            survival_mode_step(bs, p=0.5, danger=0.9, blood_loss=0.0, reserve=1.0)  # CRITICAL
            assert bs["survival_mode"]["mode"] == "critical"
            _commit_npc(sm, campaign, npc)
            try:
                loaded = _load_npc_runtime(sm, campaign)
                loaded_npc = next(n for n in loaded if n.get("npc_id") == "c1_npc")
                lb = loaded_npc["body_state"]
                assert lb["survival_mode"]["mode"] == "critical", "режим не попал в коммит"
                # Тело и режим в ОДНОЙ записи (тот же коммит)
                assert lb["energy"] == npc["body_state"]["energy"], "тело и режим в разных состояниях"
            finally:
                _close(sm)

    def test_C2_full_mode_carrier_round_trip(self) -> None:
        """C2: mode/hold/since_game_time/history переживают production save/load
        без потери данных (весь носитель, не только mode)."""
        with tempfile.TemporaryDirectory() as td:
            sm = _make_scene_manager(Path(td))
            campaign = "sp4ca_c2"
            _ensure_scene(sm, campaign)
            npc = _npc("c2_npc", activity="")
            bs = npc["body_state"]
            survival_mode_step(bs, p=0.6, danger=0.0, blood_loss=0.0, reserve=0.3)  # STRAINED
            survival_mode_step(bs, p=0.9, danger=0.0, blood_loss=0.0, reserve=0.3)  # SURVIVAL
            before = dict(bs["survival_mode"])
            _commit_npc(sm, campaign, npc)
            try:
                loaded = _load_npc_runtime(sm, campaign)
                loaded_bs = next(n for n in loaded if n.get("npc_id") == "c2_npc")["body_state"]
                after = loaded_bs["survival_mode"]
                assert after["mode"] == before["mode"], "mode потерян"
                assert after["hold"] == before["hold"], "hold потерян"
                assert after["since_game_time"] == before["since_game_time"], "since_game_time потерян"
                assert after["history"] == before["history"], "история переходов потеряна"
            finally:
                _close(sm)

    def test_C3_hold_continues_after_load_no_recalc(self) -> None:
        """C3: после загрузки hold продолжается с сохранённого значения;
        загрузка НЕ пересчитывает режим самовольно (режим восстановлен,
        следующий шаг добавляет hold, не сбрасывает)."""
        with tempfile.TemporaryDirectory() as td:
            sm = _make_scene_manager(Path(td))
            campaign = "sp4ca_c3"
            _ensure_scene(sm, campaign)
            npc = _npc("c3_npc", activity="")
            bs = npc["body_state"]
            survival_mode_step(bs, p=0.0, danger=0.9, blood_loss=0.0, reserve=1.0)  # CRITICAL
            survival_mode_step(bs, p=0.0, danger=0.1, blood_loss=0.0, reserve=0.5)  # hold=1
            hold_before = bs["survival_mode"]["hold"]
            _commit_npc(sm, campaign, npc)
            try:
                loaded = _load_npc_runtime(sm, campaign)
                lb = next(n for n in loaded if n.get("npc_id") == "c3_npc")["body_state"]
                # Загрузка НЕ пересчитывает: режим восстановлен как сохранённый
                assert lb["survival_mode"]["mode"] == "critical", "режим пересчитан при загрузке"
                assert lb["survival_mode"]["hold"] == hold_before, "hold сброшен при загрузке"
                # Продолжение удержания после load
                result = survival_mode_step(lb, p=0.0, danger=0.1, blood_loss=0.0, reserve=0.5)
                assert result is SurvivalModeStatus.CRITICAL
                assert lb["survival_mode"]["hold"] == hold_before + 1, "hold не продолжился после load"
            finally:
                _close(sm)


class TestCriticalRelapse:
    """C-доп: повторный вход в CRITICAL не наследует прошлое удержание."""

    def test_reentry_critical_hold_does_not_inherit(self) -> None:
        """NPC вышел из CRITICAL (hold=N), снова вошёл — мгновенный выход
        запрещён: свежий вход начинается с hold=0 (свежий отсчёт)."""
        bs = dict(BODY_STATE_HEALTHY)
        # Первый эпизод: CRITICAL → выход по N тикам
        survival_mode_step(bs, p=0.0, danger=0.9, blood_loss=0.0, reserve=1.0)
        result = None
        guard = 0
        while result is not SurvivalModeStatus.SURVIVAL and guard < 10:
            result = survival_mode_step(bs, p=0.0, danger=0.1, blood_loss=0.0, reserve=1.0)
            guard += 1
        assert result is SurvivalModeStatus.SURVIVAL
        # Повторный вход в CRITICAL (новая катастрофа)
        result = survival_mode_step(bs, p=0.0, danger=0.9, blood_loss=0.0, reserve=1.0)
        assert result is SurvivalModeStatus.CRITICAL
        # Свежий вход: hold сброшен — прошлый hold НЕ наследуется
        assert bs["survival_mode"]["hold"] == 0, (
            f"повторный вход унаследовал hold={bs['survival_mode']['hold']} — "
            f"мгновенный выход после первого же стабилизационного тика"
        )
        # Доказательство: первый стабилизационный тик НЕ даёт выхода
        result = survival_mode_step(bs, p=0.0, danger=0.1, blood_loss=0.0, reserve=1.0)
        assert result is SurvivalModeStatus.CRITICAL, "мгновенный выход по унаследованному hold"
        # Полный отсчёт заново: после tick1 (hold=1) остаются N-2 тика CRITICAL
        # и выход на N-м мировом тике (hold=N → SURVIVAL)
        for _ in range(HOLD_TICKS_FOR_EXIT - 2):
            result = survival_mode_step(bs, p=0.0, danger=0.1, blood_loss=0.0, reserve=1.0)
            assert result is SurvivalModeStatus.CRITICAL, (
                f"преждевременный выход: mode={bs['survival_mode']['mode']} hold={bs['survival_mode']['hold']}"
            )
        result = survival_mode_step(bs, p=0.0, danger=0.1, blood_loss=0.0, reserve=1.0)
        assert result is SurvivalModeStatus.SURVIVAL, "честный повторный выход не произошёл"
