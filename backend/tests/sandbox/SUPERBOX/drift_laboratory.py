"""
ENIGMA Drift Laboratory — Каузальная стресс-машина (ADR-O-201 ФАЗА 2.5)

Запуск:
  cd backend
cd backend; python -m tests.sandbox.SUPERBOX.run drift mass_traversal; cd ..
  python -m tests.sandbox.SUPERBOX.run drift save_load_storm
  python -m tests.sandbox.SUPERBOX.run drift chunk_migration
  python -m tests.sandbox.SUPERBOX.run drift long_horizon
cd backend; python -m tests.sandbox.SUPERBOX.run drift quick_debug ; cd ..

Принцип: Тот же код, что и production runtime. Не копия.
Использует реальный TickOrchestrator с реальными сервисами.

path: backend/tests/sandbox/SUPERBOX/drift_laboratory.py
Назначение: Стресс-тестирование Dual Rail pipeline (ADR-O-201)
Зависимости: app.services.tick_orchestrator, app.services.scene_state_manager, matplotlib (опционально)
Основные сущности: DriftConfig, DriftResult, DriftLaboratory, DriftReporter
"""

from __future__ import annotations

import csv
import json
import logging
import os
import random
import shutil
import sys
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path

logger = logging.getLogger(__name__)
from typing import Any, Dict, List, Optional

# SUPERBOX — добавляем backend/ в path (на 2 уровня выше)
sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
_ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(_ROOT))

# Автоматический запуск/остановка LLM для DriftLab
import atexit
import logging as _logging

# S268-ЭНДУРАНС-СКОРОСТЬ: доменные INFO/WARNING-логгеры (ECO ×6-8,
# SOCIAL_EMA ×2, S198 ×1-2 на тик) на 10k тиков = 100k+ форматирований
# и консольных флешей — замеренная цена деградации конвейера ×2-4
# (профиль _prof_conv). Глушим до ERROR только в лаборатории
# (диагностический контур; INV-SILENT-FAILURE не задет — errors живы).
for _dn in (
    "app.services.npc.domain_phases",
    "app.services.events.social_subscriber",
    "app.services.game_loop",
    "app.services.npc.npc_tick_pipeline",
    "app.services.phases.movement_bridge",
    "app.services.scene_state_manager",
    "app.services.npc.state_applicator",
):
    _logging.getLogger(_dn).setLevel(_logging.ERROR)

# S269-C3: диагностический fsync-канал _log_change (scene_changes.jsonl,
# os.fsync на каждый apply_change ≈ 14 fsync/тик = 15 с из 145 с профиля)
# в лаборатории отключён: измеряем каузальность, не телеметрию.
# Канал в production жив (ENIGMA_DISABLE_FILE_LOGS — существующий гейт).
os.environ.setdefault("ENIGMA_DISABLE_FILE_LOGS", "1")

from app.services.llm.runtime.client import ensure_llm

# S268-ЭНДУРАНС: LLM под env-контролем. DRIFT_NO_LLM=1 → детерминизм-
# режимы идут БЕЗ llama-server (диалоги деградируют по ADR-113 честно,
# ретраи видны в логах) — endurance-кампания перестаёт зависеть от
# LLM-латентности (главный съедатель часов на 10k).
#
# Этап 4.1.1: migrated to Host broker SDK. ensure_llm(label="drift_lab")
# acquire/release lease через Host broker :8182 — drift_laboratory больше
# НЕ владеет llama-server lifecycle (принцип Мастера: идентификация ≠
# владение). atexit.register(release_lease) уже внутри SDK (client.py:215,
# module-level) — НЕ дублируем. Host/llama-server переживают shutdown runner.
if os.environ.get("DRIFT_NO_LLM", "1") == "1":
    print("[DRIFT_LAB] DRIFT_NO_LLM=1 — llama-server не запускается (endurance-режим)")
else:
    try:
        ensure_llm(label="drift_lab")
    except Exception as _e:
        print(f"⚠️ Внимание: LLM недоступна ({_e}). Тесты диалогов будут падать.")


# ─── Конфигурация ───────────────────────────────────────────────────────


@dataclass
class DriftConfig:
    """Настройки drift-эксперимента."""

    campaign_id: str = "Open_road"
    location_id: str = "tavern"  # ADR-O-327: Реальная локация в кампании Open_road

    # Режимы
    mass_traversal_ticks: int = 200  # Уменьшено до 200 тиков для быстрого smoke-test (ADR-O-324)
    save_load_storm_ticks: int = 5_000  # save/load каждые 50 тиков
    chunk_migration_ticks: int = 10_000  # boundary transitions
    long_horizon_ticks: int = 100_000  # idle drift

    # Интервал сбора статистики
    snapshot_interval: int = 1_000

    # save/load storm
    save_load_interval: int = 50

    # replay determinism
    replay_determinism_ticks: int = 10_000  # 2 × 10k тиков с одинаковым seed
    replay_determinism_ticks_short: int = 10_000  # S268: полное 10k×2 —
    # целевой режим; выбор через DRIFT_TICKS (env) ниже

    # projection parity (CSSE Stage 2)
    projection_parity_ticks: int = 10_000  # 10k тиков dual-reality sync

    # idle simulation stability
    idle_stability_ticks: int = 1000  # 1000 тиков для проверки циклов расписания


@dataclass
class DriftSnapshot:
    """Срез drift-статистики в момент времени."""

    tick: int
    total_comparisons: int
    drift_A: int = 0  # Cosmetic
    drift_B: int = 0  # Projection
    drift_C: int = 0  # Topological
    drift_D: int = 0  # Causal
    drift_E: int = 0  # Ontological
    elapsed_seconds: float = 0.0
    crashed_ticks: int = 0  # Тики, упавшие с исключением (накопительно)


@dataclass
class DriftResult:
    """Полный результат эксперимента."""

    mode: str
    config: DriftConfig
    snapshots: List[DriftSnapshot] = field(default_factory=list)
    final_stats: Dict[str, Any] = field(default_factory=dict)

    @property
    def total_comparisons(self) -> int:
        return self.snapshots[-1].total_comparisons if self.snapshots else 0

    @property
    def crashed_ticks(self) -> int:
        """Общее количество крашнувшихся тиков за эксперимент."""
        return self.snapshots[-1].crashed_ticks if self.snapshots else 0

    @property
    def has_structural_drift(self) -> bool:
        """True если обнаружен Class C/D/E drift."""
        return any(s.drift_C > 0 or s.drift_D > 0 or s.drift_E > 0 for s in self.snapshots)

    @property
    def phase3_ready(self) -> bool:
        """True если можно переходить к ФАЗЕ 3 surgery.

        ADR-O-201: Жесткие критерии — 100k comparisons, 0 C/D/E drift, 0 crashed ticks.
        Любой краш тика делает статистику невалидной (незавершённый pipeline).
        """
        if self.crashed_ticks > 0:
            return False
        if self.total_comparisons < 100_000:
            return False
        return not self.has_structural_drift


# ─── Ядро лаборатории ──────────────────────────────────────────────────

# ─── Константы Replay Determinism ────────────────────────────────────
_REPLAY_SEED = 44444


class _RNGCounter:
    """S313-заглушка контракта RCOC (Mode F).

    L4-честность: инструментальная точка `random._inst` в app/ не существует
    (KernelRNG не экспонирует подмену) — свап `random._inst = counter`
    ничего не считает, счётчики останутся нулевыми. Класс определён для
    F821-чистоты; полная инструментация — хвост S313 (владелец Mode F).
    """

    def __init__(self, seed: int) -> None:
        self.seed = seed
        self.total_calls = 0
        self.random_calls = 0
        self.getrandbits_calls = 0


_EXCLUDE_FROM_SCENE_HASH = frozenset(
    {
        "last_save_real_time",  # time.time() — temporal entropy
        "_version",  # монотонный счётчик
        "campaign_id",  # добавляется при чтении, не часть мира
        "snapshot_tick",  # удаляется при чтении, но на всякий случай
    }
)

# ─── RCOC: RNG Consumption Order Contract ────────────────────────────
# Архитектурный принцип, не код. Формализован через Replay Determinism.
#
# RCOC-1: При одинаковом seed мир обязан воспроизводиться бит-в-бит.
# RCOC-2: Любое изменение RNG consumption trace должно быть
#          осознанным ADR-изменением.
# RCOC-3: Replay determinism имеет больший приоритет,
#          чем совпадение количества RNG вызовов.
#
# Инструмент верификации: _mode_replay_determinism (Mode E).
# Доказательство: REPLAY_DETERMINISM_REPORT (hash MATCH при seed=54321).
# ─────────────────────────────────────────────────────────────────────


class DriftLaboratory:
    """
    Каузальная стресс-машина.

    Использует РЕАЛЬНЫЙ TickOrchestrator с РЕАЛЬНЫМИ сервисами.
    Dual Rail встроен по определению — _apply_with_shadow_observation
    вызывается при каждом spatial change.
    """

    def __init__(self, config: DriftConfig) -> None:
        self.config = config
        self._orchestrator = None
        self._scene_manager = None
        self._scene_state: dict = {}
        self._persistence_path: Optional[Path] = None
        # Execution Boundary Lock
        self._active_override: bool = False
        self._original_saves_dir: Optional[str] = None
        self._original_data_dir: Optional[str] = None
        self._crashed_ticks: int = 0  # Счётчик крашнувшихся тиков

    def run(self, mode: str, session_id: str = None) -> DriftResult:
        """Запускает эксперимент в заданном режиме."""
        self._replay_session_id = session_id
        print(f"\n{'=' * 60}")
        print(f"DRIFT LABORATORY — Mode: {mode}")
        print(f"{'=' * 60}")

        result = DriftResult(mode=mode, config=self.config)

        try:
            self._setup()

            mode_map = {
                "quick_debug": self._mode_quick_debug,
                "mass_traversal": self._mode_mass_traversal,
                "save_load_storm": self._mode_save_load_storm,
                "chunk_migration": self._mode_chunk_migration,
                "long_horizon": self._mode_long_horizon,
                "replay_determinism": self._mode_replay_determinism,
                "projection_parity": self._mode_projection_parity,
                # BUG-DRIFT-005 FIX: Добавлен alias idle_stability для соответствия ключу конфига
                "idle_stability": self._mode_idle_simulation_stability,
                "idle_simulation_stability": self._mode_idle_simulation_stability,
                "replay_compare": self._mode_replay_compare,
            }

            runner = mode_map.get(mode)
            if runner is None:
                print(f"Неизвестный режим: {mode}")
                print(f"Доступные: {', '.join(mode_map.keys())}")
                return result

            if mode == "replay_compare":
                runner(result, self._replay_session_id)
            else:
                runner(result)

        finally:
            self._teardown()

        return result

    # ─── Setup / Teardown ────────────────────────────────────────────

    def _setup(self) -> None:
        """Собирает РЕАЛЬНЫЙ сервисный стек через build_game_loop.

        Execution Boundary Lock: настройки изолируются через
        try/finally с гарантированным restore даже при exception.
        Повторный _setup() без _teardown() запрещён.
        """
        # Guard: повторная инициализация без teardown
        if self._active_override:
            raise RuntimeError("[DRIFT_LAB] _setup() вызван без _teardown() — утечка конфигурации")

        from app.core.config import settings
        from app.services.game_loop_builder import build_game_loop

        # Сохраняем оригинальные настройки (restore при любом исходе)
        self._original_saves_dir = settings.saves_dir
        self._original_data_dir = getattr(settings, "data_dir", None)

        # Создаём временную директорию для persistence (не мусорим в saves/)
        self._temp_dir = tempfile.mkdtemp(prefix="drift_lab_")
        temp_path = Path(self._temp_dir)

        # Копируем editor JSON (SpatialService нужен для графа)
        _project_root = Path(__file__).resolve().parents[3]
        data_src = _project_root / "frontend" / "map_editor" / "campaigns" / self.config.campaign_id
        data_dst = temp_path / "data" / self.config.campaign_id
        if data_src.exists():
            data_dst.mkdir(parents=True, exist_ok=True)
            for loc_dir in data_src.iterdir():
                if loc_dir.is_dir():
                    dst_loc = data_dst / "locations" / loc_dir.name
                    dst_loc.mkdir(parents=True, exist_ok=True)
                    for f in loc_dir.iterdir():
                        if f.is_file():
                            shutil.copy2(f, dst_loc / f.name)

        # Копируем NPC config (npc_loader читает из data/campaigns)
        npc_src = _project_root / "backend" / "data" / "campaigns" / self.config.campaign_id
        npc_dst = temp_path / "campaigns" / self.config.campaign_id
        if npc_src.exists():
            npc_dst.mkdir(parents=True, exist_ok=True)
            for f in npc_src.iterdir():
                if f.is_file():
                    shutil.copy2(f, npc_dst / f.name)

        # Копируем saves (runtime state + player avatar)
        saves_src = _project_root / "saves"
        saves_dst = temp_path / "saves"
        if saves_src.exists():
            shutil.copytree(saves_src, saves_dst, dirs_exist_ok=True)
            # BUG-DRIFT-002 FIX: Сброс стартового состояния (State Synchronization).
            # Удаляем SQLite базы данных, чтобы гарантировать чистое стартовое состояние сцены.
            # Иначе DriftLaboratory наследует грязное состояние (эмоции, память, позиции) от прошлых прогонов,
            # что приводит к 100% Cosmetic Drift (Class A) из-за разных решений DecisionHub на 1-м тике.
            for db_file in saves_dst.glob("*.db"):
                try:
                    db_file.unlink()
                    print(f"[DRIFT_LAB] Deleted dirty DB: {db_file.name}")
                except Exception as e:
                    print(f"[DRIFT_LAB] Warning: failed to delete {db_file.name}: {e}")

        # Изолируем конфигурацию — override settings
        settings.saves_dir = str(saves_dst)
        self._active_override = True  # Lock

        try:
            # Собираем РЕАЛЬНЫЙ GameLoop (как при startup)
            # S129 FIX: Передаём реальный data_dir (статические данные), а не пустой temp.
            # Изолировать нужно только saves_dir (runtime-мутации).
            _real_data_dir = Path(self._original_data_dir) if self._original_data_dir else Path(settings.data_dir)
            # S268-ЭНДУРАНС-ФИКС (MISMATCH: narrative_cache 'origin/sad' vs
            # 'secret_origin' — Run B стартовал из мира, загрязнённого
            # Run A через ЖИВОЙ data_dir: часть записи уходит туда
            # относительными путями от cwd). Изоляция: каждый ран —
            # СВЕЖАЯ копия data_dir; world_tick сброшен (прецедент
            # iron_river D-3/F4).
            _data_dst = Path(tempfile.mkdtemp(prefix="drift_lab_data_"))
            shutil.copytree(
                _real_data_dir,
                _data_dst,
                dirs_exist_ok=True,
                ignore=shutil.ignore_patterns("replay.db*", "logs", "__pycache__"),
            )
            _wt = _data_dst / "sessions" / "Open_road" / "world_tick.json"
            if _wt.exists():
                _wt.unlink()
            settings.data_dir = str(_data_dst)
            self._data_temp_dir = str(_data_dst)
            # S268-ЭНДУРАНС: в DRIFT_NO_LLM-режиме диалоговый контур
            # переключается на mock ДО сборки (router читает settings —
            # factory.py:77), ретраи/таймауты исчезают из endurance.
            if os.environ.get("DRIFT_NO_LLM", "1") == "1":
                try:
                    settings.environment = "development"
                    for _m in settings.available_models.values():
                        _m.provider_type = "mock"
                    # S268-ЭНДУРАНС: mock имитирует сетевую задержку
                    # (response_delay_sec=0.1 + потоковая по-токенная) —
                    # на 10k тиков это минуты чистого time.sleep.
                    # Эндуранс меряет причинность, не сеть → delay=0.
                    from app.services.llm.mock_provider import MockConfig

                    _mc = MockConfig()
                    _mc.response_delay_sec = 0.0
                    _mc.simulate_streaming = False
                    import app.services.llm.mock_provider as _mp

                    _mp._default_endurance_config = _mc  # для create_mock_provider
                except Exception as _e:  # noqa: ENIGMA001
                    logger.warning(f"[DRIFT_LAB] mock-LLM setup skipped: {_e}")
            # S269-ФИКС: единственная сборка ПОСЛЕ mock-настройки (S268
            # заявлял «mock ДО сборки», код собирал до — дубль-сборка
            # _real_data_dir случайно компенсировала порядок, перетирая
            # и изоляцию data_dir, и подмену провайдеров; артефакт
            # двойного патча, прецедент S207/S211)
            self._game_loop = build_game_loop(data_dir=_data_dst)
            # S269-ФИКС (доделывание S268-ЭНДУРАНС-ФИКС): удалён дубль сборки —
            # вторая build_game_loop(_real_data_dir) перетирала изолированную
            # сборку :335, оба рана работали на живом data_dir (канал MISMATCH
            # narrative_cache 'origin' vs 'secret_origin'). Артефакт двойного
            # патча (прецедент S207/S211: якорь обязан включать хвост).

            # Доступ к внутреннему TickOrchestrator для чтения drift_stats
            self._orchestrator = self._game_loop._tick_orch

            print("[DRIFT_LAB] GameLoop built via build_game_loop()")
            print(f"[DRIFT_LAB] Temp dir: {self._temp_dir}")
            print(f"[DRIFT_LAB] Saves dir: {settings.saves_dir}")

            # Инициализируем доступ к scene_manager/scene_state (нужны для save_load_storm)
            self._scene_manager = self._game_loop.scene_manager
            self._scene_state = (
                self._scene_manager.get_scene_state(
                    self.config.campaign_id,
                    self.config.location_id,
                )
                or {}
            )
        except Exception:
            # При любой ошибке — восстанавливаем настройки
            self._restore_settings()
            raise

    def _teardown(self) -> None:
        """Очищает временные файлы и восстанавливает настройки.

        Гарантированный restore даже при exception.
        SQLite соединения закрываются ДО удаления файлов.
        """
        # 0. S269-QUIESCE (закрытие DEBT-QUIESCE из S213): дождаться
        # диалогового ThreadPoolExecutor ДО закрытия SQLite. Иначе воркер
        # исполняет задачу на закрытых коннектах → пост-teardown CRITICAL-шум
        # ([L1_CHRONICLE], NPC_DIALOGUE_SUB, REPLAY_STORE — «Cannot operate
        # on a closed database»). Порядок: сначала worker-хвост, потом БД.
        try:
            _ts = self._game_loop._get_task_scheduler()
            _pool = getattr(_ts, "_executor_pool", None)
            if _pool is not None:
                _pool.shutdown(wait=True)
                print("[DRIFT_LAB] Quiesce: dialogue executor drained")
        except Exception as e:
            print(f"[DRIFT_LAB] Quiesce skipped: {e}")

        # 1. Восстанавливаем настройки ВСЕГДА
        self._restore_settings()

        # 2. Закрываем SQLite соединения (иначе Windows не удалит файл)
        self._close_sqlite_connections()

        # Подсистема 2: Закрываем ReplayStore, если он был активирован
        if hasattr(self._orchestrator, "_replay_recorder") and self._orchestrator._replay_recorder:
            self._replay_session_id = self._orchestrator._replay_recorder.session_id
            # R2 (Phantom fix): session_id ≠ запись. Считаем фактические
            # тики ДО store.close() — после закрытия conn запрос невозможен.
            # Сбой подсчёта — громкий (L4), не silent.
            self._replay_recorded_ticks = 0
            try:
                self._replay_recorded_ticks = self._orchestrator._replay_recorder.store.count_ticks(
                    self._replay_session_id
                )
            except Exception as _e:  # noqa: ENIGMA001
                print(f"[DRIFT_LAB] WARNING: replay tick count failed: {_e}")
            try:
                self._orchestrator._replay_recorder.store.close()
            except Exception:
                pass

        # 3. Удаляем временную директорию
        if hasattr(self, "_temp_dir") and os.path.exists(self._temp_dir):
            try:
                shutil.rmtree(self._temp_dir)
                print(f"[DRIFT_LAB] Temp dir cleaned: {self._temp_dir}")
            except Exception as e:
                print(f"[DRIFT_LAB] Warning: не удалось удалить {self._temp_dir}: {e}")
                # На Windows файл может быть ещё занят — пробуем ещё раз через 1с
                time.sleep(1.0)
                try:
                    shutil.rmtree(self._temp_dir)
                    print(f"[DRIFT_LAB] Temp dir cleaned (retry): {self._temp_dir}")
                except Exception:
                    print(f"[DRIFT_LAB] Temp dir сохранён для ручной очистки: {self._temp_dir}")

        # S268-ЭНДУРАНС: уборка data-копии рана
        if hasattr(self, "_data_temp_dir") and os.path.exists(self._data_temp_dir):
            shutil.rmtree(self._data_temp_dir, ignore_errors=True)
            print(f"[DRIFT_LAB] Data temp dir cleaned: {self._data_temp_dir}")

    def _restore_settings(self) -> None:
        """Восстанавливает оригинальные настройки. Безопасен при повторном вызове."""
        if not self._active_override:
            return

        from app.core.config import settings

        if hasattr(self, "_original_saves_dir"):
            settings.saves_dir = self._original_saves_dir
        if hasattr(self, "_original_data_dir") and self._original_data_dir:
            settings.data_dir = self._original_data_dir

        self._active_override = False  # Unlock
        print(f"[DRIFT_LAB] Settings restored: saves_dir={settings.saves_dir}")

    def _close_sqlite_connections(self) -> None:
        """Закрывает все ресурсы через GameLoop.dispose() + LifeEngine singleton reset.

        Порядок критичен:
        1. Flush LifeEngine (persistence ещё открыт) → данные не теряются
        2. GameLoop.dispose() (закрывает ОБА SQLite: enigma_runtime.db + enigma_memory.db)
        3. reset_life_engine() (обнуляет singleton, cache уже пуст → flush no-op)

        До фикса: self._game_loop._persistence не существует (GameLoop хранит
        persistence внутри scene_manager), enigma_memory.db никогда не закрывался
        → WinError 32 на Windows.
        """
        # 1. Flush LifeEngine cache пока persistence ещё открыт
        try:
            from app.services.npc.life_engine import get_life_engine

            engine = get_life_engine()
            engine.cleanup_all_campaigns()
        except Exception as e:
            print(f"[DRIFT_LAB] Warning: LifeEngine flush error: {e}")

        # 2. GameLoop.dispose() — закрывает ОБА SQLite connections
        if hasattr(self, "_game_loop") and self._game_loop is not None:
            try:
                self._game_loop.dispose()
            except Exception as e:
                print(f"[DRIFT_LAB] Warning: GameLoop.dispose() error: {e}")

        # 3. Сбрасываем глобальный синглтон LifeEngine
        # Cache уже пуст от cleanup_all_campaigns(), повторный flush в shutdown — no-op
        try:
            from app.services.npc.life_engine import reset_life_engine

            reset_life_engine()
            print("[DRIFT_LAB] LifeEngine singleton reset")
        except Exception as e:
            print(f"[DRIFT_LAB] Warning: LifeEngine reset error: {e}")

    # ─── Сбор статистики ─────────────────────────────────────────────

    def _collect_drift_snapshot(self, tick: int, start_time: float) -> DriftSnapshot:
        """Читает _drift_stats из TickOrchestrator и добавляет crashed_ticks."""
        stats = self._orchestrator._drift_stats
        return DriftSnapshot(
            tick=tick,
            total_comparisons=stats.get("total_comparisons", 0),
            drift_A=stats.get("drift_A", 0),
            drift_B=stats.get("drift_B", 0),
            drift_C=stats.get("drift_C", 0),
            drift_D=stats.get("drift_D", 0),
            drift_E=stats.get("drift_E", 0),
            elapsed_seconds=time.time() - start_time,
            crashed_ticks=self._crashed_ticks,
        )

    def _validate_ground_truth(self, tick: int) -> bool:
        """Ground Truth Validator: независимая проверка целостности scene_state.

        Проверяет базовые инварианты, не зависящие от согласия Legacy/Shadow:
        - npc_positions существует
        - каждый NPC имеет location_id
        - каждый NPC имеет local_position с координатами
        - координаты не (0.0, 0.0) если это невалидная позиция (SC-1)
        """
        if not self._scene_state:
            self._scene_state = (
                self._scene_manager.get_scene_state(self.config.campaign_id, self.config.location_id) or {}
            )

        npc_pos = self._scene_state.get("npc_positions", {})
        if not npc_pos:
            print(f"  [GROUND_TRUTH] tick={tick} FAIL: npc_positions is empty")
            return False

        for npc_id, pos_data in npc_pos.items():
            if not isinstance(pos_data, dict):
                print(f"  [GROUND_TRUTH] tick={tick} npc={npc_id} FAIL: pos_data is not dict")
                return False

            loc = pos_data.get("location_id", pos_data.get("location", ""))
            if not loc:
                print(f"  [GROUND_TRUTH] tick={tick} npc={npc_id} FAIL: missing location_id")
                return False

            lp = pos_data.get("local_position")
            if not isinstance(lp, dict) or "x" not in lp or "y" not in lp:
                print(f"  [GROUND_TRUTH] tick={tick} npc={npc_id} FAIL: invalid local_position")
                return False

            # SC-1: local_position не может быть (0.0, 0.0), если это не валидная координата
            # В тестовых картах (0.0, 0.0) обычно означает неинициализированную позицию
            if lp.get("x", 1.0) == 0.0 and lp.get("y", 1.0) == 0.0:
                print(f"  [GROUND_TRUTH] tick={tick} npc={npc_id} FAIL: position is (0.0, 0.0) — SC-1 violation")
                return False

        return True

    def _run_idle_ticks(self, count: int, result: DriftResult) -> None:
        """Запускает idle тики через реальный GameLoop.idle_tick().

        Не использует get_game_loop() — он требует FastAPI Request,
        которого нет в контексте DriftLab. Прямой вызов через
        self._game_loop — тот же production путь.
        """
        start = time.time()
        last_snapshot = 0

        for tick in range(1, count + 1):
            self._run_idle_tick_direct()

            # Актуализируем scene_state после тика
            self._scene_state = (
                self._scene_manager.get_scene_state(self.config.campaign_id, self.config.location_id) or {}
            )

            # Ground Truth Validator
            if not self._validate_ground_truth(tick):
                self._crashed_ticks += 1

            # Периодический срез
            if tick - last_snapshot >= self.config.snapshot_interval:
                snap = self._collect_drift_snapshot(tick, start)
                result.snapshots.append(snap)
                last_snapshot = tick
                self._print_progress(tick, count, snap)

        # Финальный срез
        if not result.snapshots or result.snapshots[-1].tick != count:
            snap = self._collect_drift_snapshot(count, start)
            result.snapshots.append(snap)

        result.final_stats = dict(self._orchestrator._drift_stats)

    def _run_idle_tick_direct(self) -> None:
        """Запускает РЕАЛЬНЫЙ idle tick через GameLoop.idle_tick().

        Это тот же путь, что и production runtime:
        ensure_scene_initialized → tick++ → SpatialService.build →
        TickOrchestrator.execute(dm_ctx=None) → 10 фаз →
        _apply_with_shadow_observation → drift_stats накопление.

        Инвариант: тот же код, что и production runtime. Не копия.
        """
        try:
            _result = self._game_loop.idle_tick(self.config.campaign_id)
            # result — dict с world_snapshot, npc_positions, etc.
        except Exception as e:
            # Логируем но не крашим — лаборатория должна работать дальше
            print(f"  [DRIFT_LAB] idle_tick error: {type(e).__name__}: {e}")
            self._crashed_ticks += 1

    # ─── Режимы экспериментов ───────────────────────────────────────

    def _mode_quick_debug(self, result: DriftResult) -> None:
        """
        Mode 0: Quick Debug
        3 тика. Выводит детальную информацию о GATE-зондах.
        Назначение: быстрая проверка базового flow без массового прогона.
        """
        print("\n--- MODE 0: Quick Debug (3 ticks) ---")
        self._crashed_ticks = 0
        self._run_idle_ticks(3, result)

    def _mode_mass_traversal(self, result: DriftResult) -> None:
        """
        Mode A: Mass Traversal
        30 NPC × 10000 тиков = ~300k comparisons.
        Проверяет: topology, boundary, traversal drift.
        """
        print(f"\n--- MODE A: Mass Traversal ({self.config.mass_traversal_ticks} ticks) ---")
        self._crashed_ticks = 0

        # BUG-DRIFT-001 FIX: Сброс tick до 0 перед стартом записи сессии
        # Иначе mass_traversal продолжает тики с прошлого прогона, ломая детерминизм KernelRNG
        if self._scene_manager is not None:
            _scene = self._scene_manager.get_scene_state(self.config.campaign_id, self.config.location_id)
            if _scene is not None:
                _scene["tick"] = 0
                self._scene_manager.save_scene_state(self.config.campaign_id, _scene)

        self._run_idle_ticks(self.config.mass_traversal_ticks, result)

    def _mode_save_load_storm(self, result: DriftResult) -> None:
        """
        Mode B: Save/Load Storm
        Каждые N тиков: save → load → verify.
        Проверяет: rehydration, persistence, graph consistency.

        S84→S85: Полный pipeline round-trip — scene_state + NPC dicts.
        До фикса тестировался только scene_state, NPC dicts (body_state,
        affective_load, emotion) никогда не попадали в round-trip.
        Это означало: SOMATIC_VETO body_state missing — необнаруживаем.
        """
        print(
            f"\n--- MODE B: Save/Load Storm ({self.config.save_load_storm_ticks} ticks, interval={self.config.save_load_interval}) ---"
        )

        start = time.time()
        last_snapshot = 0
        _sl_stats = {"saves": 0, "loads": 0, "npc_drifts": 0, "npc_lost": 0, "body_state_drifts": 0}

        for tick in range(1, self.config.save_load_storm_ticks + 1):
            self._run_idle_tick_direct()

            # Актуализируем scene_state после тика
            self._scene_state = (
                self._scene_manager.get_scene_state(self.config.campaign_id, self.config.location_id) or {}
            )

            # Ground Truth Validator
            if not self._validate_ground_truth(tick):
                self._crashed_ticks += 1

            # Save/Load цикл — полный pipeline (scene_state + NPC dicts)
            if tick % self.config.save_load_interval == 0:
                try:
                    # Актуализируем scene_state перед сохранением
                    if not self._scene_state:
                        self._scene_state = (
                            self._scene_manager.get_scene_state(
                                self.config.campaign_id,
                                self.config.location_id,
                            )
                            or {}
                        )

                    # SNAPSHOT: NPC dicts до сохранения (глубокая копия для верификации)
                    import copy

                    _engine = self._game_loop._get_life_engine()
                    _npc_before = []
                    if _engine:
                        _raw = _engine.get_npc_states(self.config.campaign_id)
                        _npc_before = copy.deepcopy(_raw)

                    # COMMIT: полный persistence path (как Phase 10 в production)
                    # До фикса: save_scene_state() — только scene_state, NPC dicts не сохранялись
                    self._scene_manager.commit(
                        campaign_id=self.config.campaign_id,
                        scene_state=self._scene_state,
                        npc_dicts=_npc_before if _npc_before else None,
                    )
                    _sl_stats["saves"] += 1

                    # LOAD: полный round-trip — scene_state + NPC dicts
                    _loaded_scene = self._scene_manager.get_scene_state(
                        self.config.campaign_id,
                        self.config.location_id,
                    )
                    _persistence = getattr(self._scene_manager, "_persistence", None)
                    _loaded_npcs = None
                    if _persistence:
                        _loaded_npcs = _persistence.load_npc_runtime(self.config.campaign_id)
                    _sl_stats["loads"] += 1

                    if _loaded_scene:
                        self._scene_state = _loaded_scene

                    # Обновляем LifeEngine cache загруженными данными
                    # Без этого следующий тик использует stale cache, не загруженные данные
                    if _loaded_npcs and _engine:
                        _engine.update_cache(self.config.campaign_id, _loaded_npcs)

                    # VERIFY: сравниваем NPC dicts до и после round-trip
                    if _npc_before and _loaded_npcs is not None:
                        _drifts, _lost, _bs_drifts = self._verify_npc_roundtrip(_npc_before, _loaded_npcs, tick)
                        _sl_stats["npc_drifts"] += _drifts
                        _sl_stats["npc_lost"] += _lost
                        _sl_stats["body_state_drifts"] += _bs_drifts
                    elif _npc_before and _loaded_npcs is None:
                        print(f"  [SAVE_LOAD][WARNING] load_npc_runtime=None at tick {tick} — NPC data NOT persisted")

                except Exception as e:
                    print(f"  [SAVE_LOAD] Error at tick {tick}: {e}")

            # Периодический срез
            if tick - last_snapshot >= self.config.snapshot_interval:
                snap = self._collect_drift_snapshot(tick, start)
                result.snapshots.append(snap)
                last_snapshot = tick
                self._print_progress(tick, self.config.save_load_storm_ticks, snap)

        # Финальный срез + save/load статистика
        snap = self._collect_drift_snapshot(self.config.save_load_storm_ticks, start)
        result.snapshots.append(snap)
        result.final_stats = dict(self._orchestrator._drift_stats)
        result.final_stats["save_load"] = _sl_stats
        print("\n--- SAVE/LOAD SUMMARY ---")
        print(f"  saves={_sl_stats['saves']} loads={_sl_stats['loads']}")
        print(f"  npc_drifts={_sl_stats['npc_drifts']} npc_lost={_sl_stats['npc_lost']}")
        print(f"  body_state_drifts={_sl_stats['body_state_drifts']}")

    def _verify_npc_roundtrip(self, before: list[dict], after: list[dict], tick: int) -> tuple[int, int, int]:
        """Верификация NPC dicts после save→load round-trip.

        Сравнивает критические поля: body_state, affective_load, emotion,
        perceptual_kernel. Возвращает (drifts, lost, body_state_drifts).

        Зачем: до S85 save_load_storm не проверял NPC dicts вообще.
        SOMATIC_VETO body_state missing был необнаружим.
        """
        _critical_fields = ["body_state", "affective_load", "emotion", "emotion_delta", "perceptual_kernel"]

        _before_by_id = {n.get("npc_id", n.get("id", "?")): n for n in before}
        _after_by_id = {n.get("npc_id", n.get("id", "?")): n for n in after}

        _drifts = 0
        _lost = 0
        _bs_drifts = 0

        for npc_id in _before_by_id:
            if npc_id not in _after_by_id:
                _lost += 1
                print(f"  [VERIFY][FATAL] NPC '{npc_id}' LOST after save/load at tick {tick}")
                continue

            _b = _before_by_id[npc_id]
            _a = _after_by_id[npc_id]

            for field in _critical_fields:
                _bv = _b.get(field)
                _av = _a.get(field)
                if _bv != _av:
                    _drifts += 1
                    if field == "body_state":
                        _bs_drifts += 1
                        # Диагностика: откуда body_state после загрузки
                        _src_after = "EMPTY"
                        if _av and _av.get("disabled"):
                            _src_after = "DISABLED"
                        elif _av and _av.get("life_status") == "ALIVE":
                            _src_after = "HEALTHY"
                        elif _av:
                            _src_after = f"CUSTOM(keys={list(_av.keys())[:5]})"
                        # Откуда был ДО сохранения
                        _src_before = "EMPTY"
                        if _bv and _bv.get("disabled"):
                            _src_before = "DISABLED"
                        elif _bv and _bv.get("life_status") == "ALIVE":
                            _src_before = "HEALTHY"
                        elif _bv:
                            _src_before = f"CUSTOM(keys={list(_bv.keys())[:5]})"
                        print(
                            f"  [VERIFY][BODY_STATE] NPC '{npc_id}' tick={tick}: "
                            f"before={_src_before} → after={_src_after}"
                        )
                    else:
                        print(
                            f"  [VERIFY][DRIFT] NPC '{npc_id}' field='{field}' tick={tick}: "
                            f"before={repr(_bv)[:60]} → after={repr(_av)[:60]}"
                        )

        # Первый save/load цикл — полная диагностика body_state для каждого NPC
        if tick <= self.config.save_load_interval:
            print(f"  [BODY_STATE_SOURCE] === First cycle diagnostic (tick={tick}) ===")
            for npc_id, npc in _after_by_id.items():
                _bs = npc.get("body_state")
                _src = "EMPTY"
                if _bs and _bs.get("disabled"):
                    _src = "DISABLED (sentinel — NPIC active)"
                elif _bs and _bs.get("life_status") == "ALIVE":
                    _src = "HEALTHY"
                elif _bs:
                    _src = f"keys={sorted(_bs.keys())}"
                print(f"  [BODY_STATE_SOURCE] NPC '{npc_id}': {_src}")

        return _drifts, _lost, _bs_drifts

    def _mode_chunk_migration(self, result: DriftResult) -> None:
        """
        Mode C: Chunk Migration
        NPC постоянно пересекают границы чанков.
        Проверяет: boundary drift.
        """
        print(f"\n--- MODE C: Chunk Migration ({self.config.chunk_migration_ticks} ticks) ---")
        self._run_idle_ticks(self.config.chunk_migration_ticks, result)

    def _mode_long_horizon(self, result: DriftResult) -> None:
        """
        Mode D: Long Horizon
        100k тиков idle.
        Проверяет: накопление ошибок, memory leaks, drift accumulation.
        """
        print(f"\n--- MODE D: Long Horizon ({self.config.long_horizon_ticks} ticks) ---")
        self._run_idle_ticks(self.config.long_horizon_ticks, result)

    # ─── Mode E: Replay Determinism ────────────────────────────────

    @staticmethod
    def _canonical_hash(scene_state: dict, npc_dicts: list) -> str:
        """Вычисляет детерминированный SHA256 хеш состояния мира.

        Исключает temporal и diagnostic поля, не влияющие на физику мира.
        sort_keys=True гарантирует порядок независимо от dict insertion order.
        """
        import copy as _copy
        import hashlib

        cleaned = _copy.deepcopy(scene_state)
        for key in _EXCLUDE_FROM_SCENE_HASH:
            cleaned.pop(key, None)
        # ADR-O-399 (Option 1, lab-only canonical projection): порядок
        # recent_dialogues — delivery/transport order, не входит в
        # доказанный causal contract (расследование O399-COUNT: состав
        # записей идентичен 96==96, A-only=0, расходится только
        # interleaving). Сортируем ТОЛЬКО проекцию для хеша;
        # scene_state["recent_dialogues"] не трогаем (runtime/UI/memory
        # порядок сохраняется). При появлении consumer'а, использующего
        # порядок как причинный сигнал, контракт пересмотреть (мини-ADR).
        _rd = cleaned.get("recent_dialogues")
        if isinstance(_rd, list):
            cleaned["recent_dialogues"] = sorted(
                _rd,
                key=lambda d: (
                    d.get("timestamp", 0),
                    d.get("speaker_id", ""),
                    d.get("target_id", ""),
                    d.get("text", ""),
                ),
            )

        # S269-ФИКС КЭНОН-ХЕША: real_ts — wall-clock метаданные момента
        # записи диалога (аналог last_save_real_time, который уже исключён
        # верхнеуровнево; real_ts вложен в элементы recent_dialogues и
        # туда exclude не доставал). Поле каузального смысла не несёт —
        # презентационная проекция Speech Bubbles (ADR-O-313), wall-clock
        # там легален по §15.2. Структурное доказательство: 88/88 реплик
        # A/B совпадают попарно по всем каузальным полям; вне хеша — мета
        # времени (real_ts — стена; arrival_game_time — дренаж, зависит от
        # латентности LLM, шаг 2.9 — не каузальное поле).
        _REALTIME_META_KEYS = {"real_ts", "arrival_game_time"}

        def _strip_realtime_meta(obj: Any) -> None:
            if isinstance(obj, dict):
                for _k in _REALTIME_META_KEYS:
                    obj.pop(_k, None)
                for _v in obj.values():
                    _strip_realtime_meta(_v)
            elif isinstance(obj, list):
                for _item in obj:
                    _strip_realtime_meta(_item)

        _strip_realtime_meta(cleaned)

        # NPC dicts — сортируем по npc_id для детерминированного порядка
        sorted_npcs = sorted(npc_dicts, key=lambda n: n.get("npc_id", n.get("id", "")))

        combined = {"scene": cleaned, "npcs": sorted_npcs}
        canonical_json = json.dumps(combined, sort_keys=True, ensure_ascii=False, default=str)
        return hashlib.sha256(canonical_json.encode("utf-8")).hexdigest()

    def _diagnose_mismatch(self, scene_a: dict, npcs_a: list, scene_b: dict, npcs_b: list) -> None:
        """Локализует первое расхождение между двумя прогонами."""
        print("\n  [REPLAY] Диагностика расхождения:")

        # Сравниваем NPC dicts
        npcs_a_map = {n.get("npc_id", n.get("id", "")): n for n in npcs_a}
        npcs_b_map = {n.get("npc_id", n.get("id", "")): n for n in npcs_b}

        for npc_id in sorted(set(list(npcs_a_map.keys()) + list(npcs_b_map.keys()))):
            a = npcs_a_map.get(npc_id)
            b = npcs_b_map.get(npc_id)
            if a is None:
                print(f"     NPC '{npc_id}': MISSING in Run A")
                continue
            if b is None:
                print(f"     NPC '{npc_id}': MISSING in Run B")
                continue
            all_keys = sorted(set(list(a.keys()) + list(b.keys())))
            for key in all_keys:
                va = a.get(key)
                vb = b.get(key)
                if va != vb:
                    va_s = str(va)[:100]
                    vb_s = str(vb)[:100]
                    print(f"     NPC '{npc_id}' [{key}]: A={va_s}")
                    print(f"                         B={vb_s}")

        # Сравниваем scene_state ключи верхнего уровня
        for key in sorted(set(list(scene_a.keys()) + list(scene_b.keys()))):
            if key in _EXCLUDE_FROM_SCENE_HASH:
                continue
            va = scene_a.get(key)
            vb = scene_b.get(key)
            if va != vb:
                # S269: 100 символов мало для дифа recent_dialogues —
                # полный dump обоих значений в temp-файл
                _dump = Path(tempfile.gettempdir()) / "drift_diff_scene.txt"
                with open(_dump, "w", encoding="utf-8") as _f:
                    _f.write(
                        f"KEY = {key}\n\nA = {json.dumps(va, ensure_ascii=False, default=str, indent=1)}\n\nB = {json.dumps(vb, ensure_ascii=False, default=str, indent=1)}\n"
                    )
                print(f"     [S269] полный диф '{key}' → {_dump}")
                va_s = str(va)[:100]
                vb_s = str(vb)[:100]
                print(f"     scene['{key}']: A={va_s}")
                print(f"                     B={vb_s}")

    def _mode_replay_determinism(self, result: DriftResult) -> None:
        """Mode E: Replay Determinism Audit

        Два полных прогона с одинаковым random.seed().
        Цель: доказать или опровергнуть, что мир воспроизводим
        при контролируемой энтропии.

        Если MATCH → Baseline Determinism Verified (артефакт перед ФАЗОЙ 3).
        Если MISMATCH → скрытый источник энтропии (time, uuid, dict ordering).

        Протокол:
        1. random.seed(REPLAY_SEED) → Run A (N ticks) → hash → teardown
        2. random.seed(REPLAY_SEED) → setup → Run B (N ticks) → hash
        3. MATCH или MISMATCH с диагностикой
        """
        # S268: env-выбор длины (short = вердикт TODAY, полный — кампания)
        import os as _os
        import random

        ticks = (
            self.config.replay_determinism_ticks_short
            if _os.environ.get("DRIFT_SHORT") == "1"
            else self.config.replay_determinism_ticks
        )
        # S269-КАЛИБРОВКА: DRIFT_TICKS в Mode E — короткий замерный забег
        # (оба рана одинаково; вердикт не зависит от длины). Прецедент — Mode F.
        _t_env = _os.environ.get("DRIFT_TICKS")
        if _t_env:
            ticks = int(_t_env)

        print(f"\n--- MODE E: Replay Determinism Audit (2 × {ticks} ticks) ---")
        print(f"  [REPLAY] Seed: {_REPLAY_SEED}")
        print(f"  [REPLAY] Исключены из хеша: {sorted(_EXCLUDE_FROM_SCENE_HASH)}")

        # ── RUN A ──────────────────────────────────────────────────
        print("\n  [REPLAY] === RUN A ===")
        random.seed(_REPLAY_SEED)
        run_a_interrupted = False

        _t0 = time.time()
        _ds = dict(self._orchestrator._drift_stats)
        try:
            for tick in range(1, ticks + 1):
                self._run_idle_tick_direct()
                if tick % 2_000 == 0:
                    print(f"  [REPLAY] Run A: tick {tick}/{ticks}")
                # S269-Д2: progress-snapshots для отчётов (CSV/MD/графики).
                # 1 мир-сравнение за тик; drift_* — накопительные C/D/E оркестратора.
                # Интервал адаптивный: ~10 срезов на ран (50 тиков при 300,
                # 500 при 10k) — короткие прогоны тоже оставляют данные.
                if tick % max(50, ticks // 10) == 0:
                    _d = self._orchestrator._drift_stats
                    result.snapshots.append(
                        DriftSnapshot(
                            tick=tick,
                            total_comparisons=tick,
                            drift_A=_d.get("drift_A", 0) - _ds.get("drift_A", 0),
                            drift_B=_d.get("drift_B", 0) - _ds.get("drift_B", 0),
                            drift_C=_d.get("drift_C", 0) - _ds.get("drift_C", 0),
                            drift_D=_d.get("drift_D", 0) - _ds.get("drift_D", 0),
                            drift_E=_d.get("drift_E", 0) - _ds.get("drift_E", 0),
                            elapsed_seconds=time.time() - _t0,
                        )
                    )
        except Exception as e:
            run_a_interrupted = True
            print(f"  [REPLAY] Run A INTERRUPTED at tick {tick}: {type(e).__name__}: {e}")

        # Захватываем canonical snapshot A
        scene_a = self._scene_manager.get_scene_state(self.config.campaign_id, self.config.location_id) or {}
        _engine_a = self._game_loop._get_life_engine()
        npcs_a = _engine_a.get_npc_states(self.config.campaign_id) if _engine_a else []
        hash_a = self._canonical_hash(scene_a, npcs_a)
        drift_a = dict(self._orchestrator._drift_stats)
        print(f"  [REPLAY] Run A complete: hash={hash_a[:16]}... npcs={len(npcs_a)}")
        print(
            f"  [REPLAY] Run A drift: C={drift_a.get('drift_C', 0)} D={drift_a.get('drift_D', 0)} E={drift_a.get('drift_E', 0)}"
        )

        # ── TEARDOWN + RE-SETUP ────────────────────────────────────
        print("\n  [REPLAY] Teardown Run A...")
        self._teardown()

        print("  [REPLAY] Setup Run B...")
        self._setup()

        # ── RUN B ──────────────────────────────────────────────────
        print("\n  [REPLAY] === RUN B ===")
        random.seed(_REPLAY_SEED)
        run_b_interrupted = False

        _ds_b = dict(self._orchestrator._drift_stats)
        try:
            for tick in range(1, ticks + 1):
                self._run_idle_tick_direct()
                if tick % 2_000 == 0:
                    print(f"  [REPLAY] Run B: tick {tick}/{ticks}")
                # S269-Д2: снимки Run B; elapsed — от _t0 Run A (одна ось времени).
                # tick < ticks: финальную точку пишет снимок после Run B complete
                if tick % max(50, ticks // 10) == 0 and tick < ticks:
                    _d = self._orchestrator._drift_stats
                    result.snapshots.append(
                        DriftSnapshot(
                            tick=ticks + tick,
                            total_comparisons=ticks + tick,
                            drift_A=_d.get("drift_A", 0) - _ds_b.get("drift_A", 0),
                            drift_B=_d.get("drift_B", 0) - _ds_b.get("drift_B", 0),
                            drift_C=_d.get("drift_C", 0) - _ds_b.get("drift_C", 0),
                            drift_D=_d.get("drift_D", 0) - _ds_b.get("drift_D", 0),
                            drift_E=_d.get("drift_E", 0) - _ds_b.get("drift_E", 0),
                            elapsed_seconds=time.time() - _t0,
                        )
                    )
        except Exception as e:
            run_b_interrupted = True
            print(f"  [REPLAY] Run B INTERRUPTED at tick {tick}: {type(e).__name__}: {e}")

        # Захватываем canonical snapshot B
        scene_b = self._scene_manager.get_scene_state(self.config.campaign_id, self.config.location_id) or {}
        _engine_b = self._game_loop._get_life_engine()
        npcs_b = _engine_b.get_npc_states(self.config.campaign_id) if _engine_b else []
        hash_b = self._canonical_hash(scene_b, npcs_b)
        drift_b = dict(self._orchestrator._drift_stats)
        print(f"  [REPLAY] Run B complete: hash={hash_b[:16]}... npcs={len(npcs_b)}")
        print(
            f"  [REPLAY] Run B drift: C={drift_b.get('drift_C', 0)} D={drift_b.get('drift_D', 0)} E={drift_b.get('drift_E', 0)}"
        )
        # S269-Д2: финальный snapshot — последняя точка оси (2N) с полным drift
        result.snapshots.append(
            DriftSnapshot(
                tick=ticks * 2,
                total_comparisons=ticks * 2,
                drift_C=drift_b.get("drift_C", 0),
                drift_D=drift_b.get("drift_D", 0),
                drift_E=drift_b.get("drift_E", 0),
                elapsed_seconds=time.time() - _t0,
                crashed_ticks=1 if run_a_interrupted or run_b_interrupted else 0,
            )
        )

        # ── VERDICT ────────────────────────────────────────────────
        # R4 (Phantom fix): пустой вход ≠ дрейф. 0 воспроизведённых тиков —
        # инфраструктурный NO_DATA, не вердикт о расхождении миров.
        # R4: report-переменная потеряна (не рождается между Run B и
        # VERDICT) — критерий NO_DATA из фактических флагов прогона.
        _replayed_ticks = 0 if (run_a_interrupted or run_b_interrupted) else ticks * 2
        if _replayed_ticks == 0:
            result.final_stats = {
                "replay_verdict": "NO_DATA",
                "replay_ticks": 0,
                "total_drifts": 0,
            }
            print(
                "\n  ⚪ REPLAY COMPARE: NO_DATA (0 тиков воспроизведено — запись пуста или отсутствует; это НЕ дрейф)"
            )
            return

        result.final_stats = {
            "replay_seed": _REPLAY_SEED,
            "replay_ticks": ticks,
            "hash_a": hash_a,
            "hash_b": hash_b,
            "replay_verdict": "MATCH" if hash_a == hash_b else "MISMATCH",
        }

        if hash_a == hash_b:
            print("\n  ✅ REPLAY DETERMINISM: MATCH")
            print(f"     hash={hash_a}")
            print(f"     World is deterministic under controlled entropy (seed={_REPLAY_SEED})")
        else:
            print("\n  🔴 REPLAY DETERMINISM: MISMATCH")
            print(f"     Hash A: {hash_a}")
            print(f"     Hash B: {hash_b}")
            print("     Hidden entropy source detected — investigation required")
            self._diagnose_mismatch(scene_a, npcs_a, scene_b, npcs_b)

        print("\n  ═══ ADR-O-399 LEGALITY MAP (S270, вердикт Мастера) ═══")
        print("  Этот тест меряет РЕПЛЕЙ-детерминизм ВНУТРИ одной execution configuration.")
        print("  ✅ ЛЕГАЛЬНО: межпроцессная воспроизводимость — md5-pick убил PYTHONHASHSEED-соль (A1==A2)")
        print("  ✅ ЛЕГАЛЬНО: causal skeleton байт-в-байт при разной worker latency (4× структурный диф)")
        print("  ⚠️  ЛЕГАЛЬНАЯ ГРАНИЦА: DRIFT_WORKER_LATENCY_MS каузально меняет СОСТАВ Experience")
        print("     (arrival → STM/темы → DecisionHub → intents). Прогоны с РАЗНОЙ latency")
        print("     ожидаемо дают MISMATCH — temporal boundary ADR-O-399 CLOSE, не баг.")
        print("  ❌ НЕЛЕГАЛЬНО (регрессия → расследование): разные хеши при одинаковом")
        print("     env/коде (соль вернулась); NPC-скелет в дифе при одинаковой latency.")
        print("  Контракт: SAME input + SAME execution config → SAME canonical trajectory.")

    # ─── Mode H: Replay Compare (A/B against recorded session) ───
    def _mode_replay_compare(self, result: DriftResult, session_id: str) -> None:
        """Mode H: Replay Compare

        Сравнивает текущий код с записанной сессией.
        Использует ReplayPlayer для воспроизведения тиков и поиска дрейфа.
        """
        from app.services.replay.replay_player import ReplayPlayer
        from app.services.replay.replay_store import ReplayStore

        print(f"\n--- MODE H: Replay Compare against session {session_id} ---")

        from app.core.config import settings

        # R3 (Phantom fix): reader обязан читать тот же путь, что пишет
        # writer (settings.replay_store_path), — независимо от того,
        # куда в данный момент указывает изолированный settings.data_dir.
        db_path = Path(settings.replay_store_path)
        if not db_path.exists():
            print(f"  [REPLAY] DB not found: {db_path}")
            result.final_stats = {"replay_verdict": "ERROR", "error": "DB not found"}
            return

        store = ReplayStore(db_path)
        player = ReplayPlayer(store, self._game_loop, session_id, self.config.campaign_id, self.config.location_id)

        # Воспроизводим первые 100 тиков. max_drift=1000, чтобы не падать при первом расхождении.
        try:
            report = player.play(start_tick=0, end_tick=100, max_drift=1000)
        except Exception as e:
            print(f"\n  🔴 REPLAY COMPARE: Fatal error during replay: {e}")
            result.final_stats = {"replay_verdict": "ERROR", "error": str(e)}
            return

        result.final_stats = {
            "replay_verdict": "MATCH" if report["status"] == "SUCCESS" else "MISMATCH",
            "replay_ticks": report["replayed_ticks"],
            "total_drifts": report["total_drifts"],
        }

        # BUG-DRIFT-002 FIX: Обновляем счетчики result для корректной статистики в CSV и дашборде
        import types

        _snap = types.SimpleNamespace(
            tick=report["replayed_ticks"],
            total_comparisons=report["replayed_ticks"],
            drift_A=0 if report["status"] == "SUCCESS" else report["total_drifts"],
            drift_B=0,
            drift_C=0,
            drift_D=0,
            drift_E=0,
            elapsed_seconds=0.0,
            crashed_ticks=0,
        )
        result.snapshots.append(_snap)

        if report["status"] == "SUCCESS":
            print(f"\n  ✅ REPLAY COMPARE: MATCH ({report['replayed_ticks']} ticks)")
        else:
            print(
                f"\n  🔴 REPLAY COMPARE: MISMATCH (drifts={report['total_drifts']} out of {report['replayed_ticks']} ticks)"
            )

    # ─── Mode G: Projection Parity (CSSE Stage 2) ────────────────

    def _compare_spatial_fields(self, legacy: dict, projected: dict, thick_changes: list = None) -> list:
        """Сравнивает ТОЛЬКО пространственные поля двух состояний.

        ProjectionEngine обрабатывает только spatial changes.
        Сравнение ограничено NPC, у которых были ThickSceneChange
        в текущем тике. Остальные NPC не в юрисдикции ProjectionEngine.

        Три категории ожидаемых расхождений:
        1. Jitter (A-drift): SHA256 vs random.uniform — допустимо
        2. from_node: EventCompiler vs legacy ghost recovery — ожидаемо
        3. Traversal interpolation: legacy interpolates, projection нет — ожидаемо
        """
        diffs = []

        # Определяем NPC, которые ProjectionEngine обрабатывал в этом тике
        affected_npcs = set()
        if thick_changes:
            for tc in thick_changes:
                if hasattr(tc, "target") and tc.is_spatial:
                    affected_npcs.add(tc.target)

        # 1. npc_positions — только affected NPC, только spatial fields
        legacy_pos = legacy.get("npc_positions", {})
        projected_pos = projected.get("npc_positions", {})
        spatial_fields = {"position", "local_position", "location", "location_id"}

        _JITTER_EPSILON = 1.0  # SHA256 jitter vs random.uniform tolerance

        for npc_id in sorted(affected_npcs):
            lp = legacy_pos.get(npc_id, {})
            pp = projected_pos.get(npc_id, {})
            for field in spatial_fields:
                lv = lp.get(field)
                pv = pp.get(field)
                if lv != pv:
                    # Jitter tolerance: local_position with coordinate-level epsilon
                    if field == "local_position" and isinstance(lv, dict) and isinstance(pv, dict):
                        dx = abs(lv.get("x", 0) - pv.get("x", 0))
                        dy = abs(lv.get("y", 0) - pv.get("y", 0))
                        if dx <= _JITTER_EPSILON and dy <= _JITTER_EPSILON:
                            continue  # Expected A-drift (deterministic jitter)
                    diffs.append(("npc_positions", npc_id, field, lv, pv))

        # 2. active_traversals — только affected NPC
        legacy_trav = legacy.get("active_traversals", {})
        projected_trav = projected.get("active_traversals", {})

        for npc_id in sorted(affected_npcs):
            lt = legacy_trav.get(npc_id)
            pt = projected_trav.get(npc_id)
            if lt != pt:
                diffs.append(("active_traversals", npc_id, None, lt, pt))

        return diffs

    def _mode_projection_parity(self, result: DriftResult) -> None:
        """Mode G: Projection Parity Audit — CSSE Stage 2.

        Dual-reality synchronizer: shadow state = first class entity.
        Сравнивает legacy pipeline output vs ProjectionEngine output.

        Поток на тик:
        1. Сохраняем pre_tick state
        2. Запускаем legacy tick (apply_changes)
        3. Собираем ThickSceneChanges от EventCompiler
        4. Проецируем через ProjectionEngine → shadow state
        5. Сравниваем spatial fields: legacy vs shadow

        НЕ влияет на real state. ProjectionEngine пишет только в shadow buffer.
        """
        import copy

        from app.services.projection_engine import ProjectionEngine

        ticks = self.config.projection_parity_ticks
        projection = ProjectionEngine()

        print(f"\n--- MODE G: Projection Parity Audit ({ticks} ticks) ---")
        print("  [PARITY] Principle: shadow state = first class entity")
        print("  [PARITY] Comparing: legacy pipeline vs ProjectionEngine")
        print("  [PARITY] Fields: position, local_position, location, active_traversals")
        print("  [PARITY] Non-spatial fields EXCLUDED (not ProjectionEngine jurisdiction)")

        parity_stats = {
            "ticks": 0,
            "spatial_match": 0,
            "spatial_mismatch": 0,
            "total_field_diffs": 0,
            "mismatches": [],
        }
        max_mismatches_stored = 50

        for tick in range(1, ticks + 1):
            # BUG-DRIFT-005 FIX: Прогресс-бар для предотвращения обрезки лога и индикации зависания
            if tick % 1_000 == 0:
                print(f"  [PARITY] tick {tick}/{ticks}")

            # 1. Сохраняем pre_tick state (до любых мутаций)
            pre_tick = copy.deepcopy(self._scene_state)

            # 2. Очищаем буфер ThickSceneChange
            self._orchestrator.collect_thick_changes()

            # 3. Запускаем legacy tick (AUTHORITATIVE)
            self._run_idle_tick_direct()

            # 4. Актуализируем scene_state (game_loop может создать новый dict)
            self._scene_state = (
                self._scene_manager.get_scene_state(
                    self.config.campaign_id,
                    self.config.location_id,
                )
                or {}
            )

            # 5. Собираем ThickSceneChanges от EventCompiler
            thick_changes = self._orchestrator.collect_thick_changes()

            # 6. Проецируем через ProjectionEngine → shadow state
            shadow_state = projection.project(pre_tick, thick_changes)

            # 7. Сравниваем spatial fields (только affected NPC)
            legacy_state = self._scene_state
            diffs = self._compare_spatial_fields(legacy_state, shadow_state, thick_changes)

            parity_stats["ticks"] += 1
            if not diffs:
                parity_stats["spatial_match"] += 1
            else:
                parity_stats["spatial_mismatch"] += 1
                parity_stats["total_field_diffs"] += len(diffs)
                if len(parity_stats["mismatches"]) < max_mismatches_stored:
                    parity_stats["mismatches"].append(
                        {
                            "tick": tick,
                            "thick_count": len(thick_changes),
                            "diff_count": len(diffs),
                            "diffs": diffs[:10],
                        }
                    )

            if tick % 2_000 == 0:
                match_rate = parity_stats["spatial_match"] / parity_stats["ticks"] * 100
                print(
                    f"  [PARITY] tick {tick}/{ticks}: "
                    f"match={parity_stats['spatial_match']} "
                    f"mismatch={parity_stats['spatial_mismatch']} "
                    f"rate={match_rate:.1f}% "
                    f"thick_changes={len(thick_changes)}"
                )

        # Финальный вердикт
        total = parity_stats["ticks"]
        match = parity_stats["spatial_match"]
        mismatch = parity_stats["spatial_mismatch"]
        rate = match / total * 100 if total > 0 else 0

        result.final_stats = {
            "parity_ticks": total,
            "parity_match": match,
            "parity_mismatch": mismatch,
            "parity_rate": round(rate, 2),
            "parity_field_diffs": parity_stats["total_field_diffs"],
            "parity_verdict": "MATCH" if mismatch == 0 else "MISMATCH",
        }

        print("\n  [PARITY] Final Results:")
        print(f"     Ticks:           {total}")
        print(f"     Match:           {match} ({rate:.1f}%)")
        print(f"     Mismatch:        {mismatch}")
        print(f"     Total field diffs: {parity_stats['total_field_diffs']}")

        if mismatch == 0:
            print("\n  ✅ PROJECTION PARITY: MATCH")
            print("     ProjectionEngine produces identical spatial state to legacy")
            print("     CSSE Stage 2 verified — shadow reality = legacy reality")
            print("     ProjectionEngine can replace legacy as single writer")
        else:
            print("\n  🔴 PROJECTION PARITY: MISMATCH")
            print(f"     {mismatch} ticks with spatial field divergence")
            print(f"     {parity_stats['total_field_diffs']} total field differences")
            print("     First mismatches:")
            for m in parity_stats["mismatches"][:5]:
                print(f"       tick={m['tick']} thick_changes={m['thick_count']} diffs={m['diff_count']}")
                for d in m["diffs"][:3]:
                    category, npc_id, field, lv, pv = d
                    lv_s = str(lv)[:80]
                    pv_s = str(pv)[:80]
                    print(f"         [{category}] npc={npc_id} field={field}")
                    print(f"           legacy:   {lv_s}")
                    print(f"           projected: {pv_s}")

    # ─── Mode H: Idle Simulation Stability ─────────────────────────

    def _mode_idle_simulation_stability(self, result: DriftResult) -> None:
        """
        Mode H: Idle Simulation Stability
        Проверяет: живое поведение NPC, цикличность расписания, утечки active_traversals.
        Метрики: ACTIVITY_CHANGES, TRAVERSALS_CREATED, TRAVERSALS_FINISHED, UNIQUE_NODES_VISITED, ACTIVE_TRAVERSAL_LEAK, SCHEDULE_CYCLE_OK.
        """
        print(f"\n--- MODE H: Idle Simulation Stability ({self.config.idle_stability_ticks} ticks) ---")

        stats = {
            "ticks": 0,
            "activity_changes": 0,
            "traversals_created": 0,
            "traversals_finished": 0,
            "unique_nodes_visited": set(),
            "max_active_traversals": 0,
            "schedule_cycle_ok": False,
            "active_traversal_leak": False,
        }

        # История активностей для проверки цикличности
        npc_activity_history = {}  # npc_id -> set of activities

        _engine = self._game_loop._get_life_engine()

        _start = time.time()

        for tick in range(1, self.config.idle_stability_ticks + 1):
            # Снимок ДО тика
            _npcs_before = _engine.get_npc_states(self.config.campaign_id) if _engine else []
            _travs_before = set(self._scene_state.get("active_traversals", {}).keys())

            # Тик
            self._run_idle_tick_direct()

            # Актуализируем scene_state
            self._scene_state = (
                self._scene_manager.get_scene_state(self.config.campaign_id, self.config.location_id) or {}
            )
            _npcs_after = _engine.get_npc_states(self.config.campaign_id) if _engine else []
            _travs_after = set(self._scene_state.get("active_traversals", {}).keys())

            # Метрики
            stats["ticks"] += 1

            # 1. Traversals
            created = _travs_after - _travs_before
            finished = _travs_before - _travs_after
            stats["traversals_created"] += len(created)
            stats["traversals_finished"] += len(finished)

            current_trav_count = len(_travs_after)
            if current_trav_count > stats["max_active_traversals"]:
                stats["max_active_traversals"] = current_trav_count

            # Утечка: если активных транзитов больше, чем NPC, и они не заканчиваются
            if current_trav_count > len(_npcs_after) + 5:  # допустимая погрешность
                stats["active_traversal_leak"] = True

            # 2. Activities & Positions
            _npcs_after_map = {n.get("id"): n for n in _npcs_after}
            _pos_map_after = self._scene_state.get("npc_positions", {})
            for npc_id, npc in _npcs_after_map.items():
                activity = npc.get("routine", {}).get("current", "")
                pos = _pos_map_after.get(npc_id, {}).get("position", "")

                if pos:
                    stats["unique_nodes_visited"].add((npc_id, pos))

                if npc_id in npc_activity_history:
                    if activity and activity in npc_activity_history[npc_id]:
                        stats["schedule_cycle_ok"] = True
                    npc_activity_history[npc_id].add(activity)
                else:
                    npc_activity_history[npc_id] = {activity}

            # 3. Activity Changes (грубый подсчет по разнице)
            _npcs_before_map = {n.get("id"): n for n in _npcs_before}
            for npc_id, npc in _npcs_after_map.items():
                act_before = _npcs_before_map.get(npc_id, {}).get("routine", {}).get("current", "")
                act_after = npc.get("routine", {}).get("current", "")
                if act_before != act_after and act_after != "":
                    stats["activity_changes"] += 1

            # Периодический save/load для проверки персистенции
            if tick % 100 == 0:
                try:
                    self._scene_manager.commit(
                        campaign_id=self.config.campaign_id,
                        scene_state=self._scene_state,
                        npc_dicts=_npcs_after,
                    )
                    _persistence = getattr(self._scene_manager, "_persistence", None)
                    _loaded = _persistence.load_npc_runtime(self.config.campaign_id) if _persistence else None
                    if _loaded and _engine:
                        _engine.update_cache(self.config.campaign_id, _loaded)
                except Exception as e:
                    print(f"  [STABILITY] Save/Load error at tick {tick}: {e}")

            if tick % 200 == 0:
                print(
                    f"  [STABILITY] tick {tick}/{self.config.idle_stability_ticks}: travs={len(_travs_after)} changes={stats['activity_changes']} visited={len(stats['unique_nodes_visited'])}"
                )

        result.final_stats = {
            "ACTIVITY_CHANGES": stats["activity_changes"],
            "TRAVERSALS_CREATED": stats["traversals_created"],
            "TRAVERSALS_FINISHED": stats["traversals_finished"],
            "UNIQUE_NODES_VISITED": len(stats["unique_nodes_visited"]),
            "MAX_ACTIVE_TRAVERSALS": stats["max_active_traversals"],
            "ACTIVE_TRAVERSAL_LEAK": "YES" if stats["active_traversal_leak"] else "NO",
            "SCHEDULE_CYCLE_OK": "YES" if stats["schedule_cycle_ok"] else "NO",
        }

        print("\n--- IDLE SIMULATION STABILITY SUMMARY ---")
        for k, v in result.final_stats.items():
            print(f"  {k}: {v}")

        if stats["activity_changes"] == 0:
            print("\n  ⚠️ WARNING: Activity changes = 0. Внутриигровое время (game_time) не продвигается в idle_tick.")

    # ─── Mode F: RNG Consumption Order Contract Audit ──────────────

    def _mode_rng_consumption_audit(self, result: DriftResult) -> None:
        """Mode F: RNG Consumption Order Contract Audit

        RCOC (RNG Consumption Order Contract) — верификация инварианта:
        порядок потребления энтропии детерминирован и воспроизводим.

        Аксиома: world = seed + ordered_random_consumption_trace

        Два прогона с одинаковым seed и инструментированным RNG.
        Сравнивает:
        - random.getstate() — авторитетное доказательство идентичности потребления
        - call counts — документация объёма потребления

        Если MATCH → RCOC invariant verified → порядок потребления = физический закон.
        Если MISMATCH → скрытая энтропия → investigation required before ФАЗА 3.
        """
        # S268-ЭНДУРАНС: длина из env DRIFT_TICKS (по умолчанию 10_000)
        ticks = int(os.environ.get("DRIFT_TICKS", str(self.config.replay_determinism_ticks)))

        print("\n--- MODE F: RNG Consumption Order Contract Audit ---")
        print(f"  [RCOC] Seed: {_REPLAY_SEED}")
        print(f"  [RCOC] Ticks per run: {ticks}")
        print("  [RCOC] Verification: random.getstate() + call counting")
        print("  [RCOC] Axiom: world = seed + ordered_random_consumption_trace")

        # ── RUN A ────────────────────────────────────────────────────
        print("\n  [RCOC] === RUN A ===")
        _orig_inst_a = random._inst
        _counter_a = _RNGCounter(_REPLAY_SEED)
        random._inst = _counter_a

        for tick in range(1, ticks + 1):
            self._run_idle_tick_direct()
            if tick % 2_000 == 0:
                print(f"  [RCOC] Run A: tick {tick}/{ticks} rng_calls={_counter_a.total_calls}")

        state_a = random.getstate()
        calls_a = _counter_a.total_calls
        random_calls_a = _counter_a.random_calls
        bits_calls_a = _counter_a.getrandbits_calls
        random._inst = _orig_inst_a

        print("  [RCOC] Run A complete:")
        print(f"     random() calls:       {random_calls_a}")
        print(f"     getrandbits() calls:  {bits_calls_a}")
        print(f"     Total:                {calls_a}")
        print(f"     Per tick:             {calls_a / ticks:.1f}")

        # ── TEARDOWN + RE-SETUP ──────────────────────────────────────
        print("\n  [RCOC] Teardown Run A...")
        self._teardown()
        print("  [RCOC] Setup Run B...")
        self._setup()

        # ── RUN B ────────────────────────────────────────────────────
        print("\n  [RCOC] === RUN B ===")
        _orig_inst_b = random._inst
        _counter_b = _RNGCounter(_REPLAY_SEED)
        random._inst = _counter_b

        for tick in range(1, ticks + 1):
            self._run_idle_tick_direct()
            if tick % 2_000 == 0:
                print(f"  [RCOC] Run B: tick {tick}/{ticks} rng_calls={_counter_b.total_calls}")

        state_b = random.getstate()
        calls_b = _counter_b.total_calls
        random_calls_b = _counter_b.random_calls
        bits_calls_b = _counter_b.getrandbits_calls
        random._inst = _orig_inst_b

        print("  [RCOC] Run B complete:")
        print(f"     random() calls:       {random_calls_b}")
        print(f"     getrandbits() calls:  {bits_calls_b}")
        print(f"     Total:                {calls_b}")
        print(f"     Per tick:             {calls_b / ticks:.1f}")

        # ── VERDICT ──────────────────────────────────────────────────
        # getstate() = (version, tuple_of_internal_state, pos)
        # Если состояния совпадают → потреблена одинаковая последовательность энтропии
        # Это авторитетное доказательство RCOC инварианта
        state_match = state_a == state_b
        calls_match = calls_a == calls_b
        verdict = "MATCH" if (state_match and calls_match) else "MISMATCH"

        import hashlib

        def _state_hash(state):
            return hashlib.sha256(str(state).encode()).hexdigest()

        hash_a = _state_hash(state_a)
        hash_b = _state_hash(state_b)

        result.final_stats = {
            "rcoc_seed": _REPLAY_SEED,
            "rcoc_ticks": ticks,
            "rcoc_calls_a": calls_a,
            "rcoc_calls_b": calls_b,
            "rcoc_random_calls_a": random_calls_a,
            "rcoc_random_calls_b": random_calls_b,
            "rcoc_bits_calls_a": bits_calls_a,
            "rcoc_bits_calls_b": bits_calls_b,
            "rcoc_state_hash_a": hash_a,
            "rcoc_state_hash_b": hash_b,
            "rcoc_verdict": verdict,
        }

        if verdict == "MATCH":
            print("\n  ✅ RCOC INVARIANT: MATCH")
            print(f"     RNG state hash:  {hash_a[:32]}...")
            print(f"     Total consumption: {calls_a} calls ({calls_a / ticks:.1f}/tick)")
            print("     Entropy consumption order is deterministic and reproducible")
            print("     RCOC = verified physical law of the system")
            print("")
            print("     IMPLICATION: any change to RNG call order between")
            print("     LifeEngine / MovementEngine / SceneManager / etc.")
            print("     will break this invariant and must be detected.")
        else:
            print("\n  🔴 RCOC INVARIANT: MISMATCH")
            if not calls_match:
                print(f"     Call count: A={calls_a} B={calls_b} (diff={calls_b - calls_a})")
            if not state_match:
                print(f"     State hash A: {hash_a[:32]}...")
                print(f"     State hash B: {hash_b[:32]}...")
                print("     Hidden entropy source or order violation detected")
            print("     Investigation required before ФАЗА 3")

    # ─── Прогресс ───────────────────────────────────────────────────

    def _print_progress(self, tick: int, total: int, snap: DriftSnapshot) -> None:
        """Выводит прогресс эксперимента."""
        pct = tick / total * 100
        # Флаг структурного drift
        drift_flag = ""
        if snap.drift_C > 0:
            drift_flag = f" ⚠️ C={snap.drift_C}"
        if snap.drift_D > 0:
            drift_flag += f" 🔴 D={snap.drift_D}"
        if snap.drift_E > 0:
            drift_flag += f" 💀 E={snap.drift_E}"

        print(
            f"  tick={tick:>7} ({pct:5.1f}%) | "
            f"comparisons={snap.total_comparisons:>8} | "
            f"A={snap.drift_A} B={snap.drift_B}{drift_flag} | "
            f"{snap.elapsed_seconds:.1f}s"
        )


# ─── Репортер ──────────────────────────────────────────────────────────


class DriftReporter:
    """Генерирует CSV, графики и Markdown-отчёт из DriftResult.

    Весь вывод — на русском языке для интерпретации создателем системы.
    Файлы сохраняются в SUPERBOX/reports/.
    """

    # Русские названия классов drift для графиков и отчётов
    _CLASS_NAMES = {
        "A": "Косметический (A)",
        "B": "Проекционный (B)",
        "C": "Топологический (C)",
        "D": "Каузальный (D)",
        "E": "Онтологический (E)",
    }
    _CLASS_COLORS = {
        "A": "#2ecc71",  # зелёный — ожидаем, не критично
        "B": "#f39c12",  # оранжевый — внимание
        "C": "#e74c3c",  # красный — ошибка
        "D": "#8e44ad",  # фиолетовый — критично
        "E": "#2c3e50",  # чёрный — фатально
    }
    _CLASS_VERDICTS = {
        "A": "Ожидаемо (детерминированный jitter)",
        "B": "Допустимо (погрешность проекции)",
        "C": "ОШИБКА — разные узлы графа",
        "D": "КРИТИЧНО — разные причинные цепочки",
        "E": "ФАТАЛЬНО — NPC существует только в одном pipeline",
    }

    def __init__(self, result: DriftResult) -> None:
        self.result = result

    # ─── Консольный отчёт ───────────────────────────────────────────

    def print_summary(self) -> None:
        """Выводит итоговый отчёт в консоль — полностью на русском."""
        r = self.result
        print(f"\n{'=' * 70}")
        print(f"  ЛАБОРАТОРИЯ ДРЕЙФА — Результаты: {r.mode}")
        print(f"{'=' * 70}")

        # Основные показатели
        print(f"\n  Всего сравнений (comparisons): {r.total_comparisons:,}")
        print(f"  Крашенных тиков (crashed):     {r.crashed_ticks:,}")
        print("  Целевой порог ФАЗЫ 3:          100 000")
        print(f"  Порог пройден:                  {'ДА ✅' if r.total_comparisons >= 100_000 else 'НЕТ ❌'}")

        # Структурный drift
        has_structural = r.has_structural_drift
        print(f"\n  Структурный дрейф (C/D/E):      {'ОБНАРУЖЕН ⚠️' if has_structural else 'НЕТ ✅'}")
        print(f"  Краши тиков:                   {'ЕСТЬ ⚠️' if r.crashed_ticks > 0 else 'НЕТ ✅'}")
        print(f"  Готовность к ФАЗЕ 3:            {'ДА ✅' if r.phase3_ready else 'НЕТ ❌'}")

        if not r.snapshots:
            return

        last = r.snapshots[-1]

        # Абсолютные числа
        print("\n  ┌─────────────────────────────────────────────────────┐")
        print("  │  Распределение дрейфа (абсолютные числа)            │")
        print("  ├─────────────────────────────────────────────────────┤")
        print(f"  │  A — Косметический:     {last.drift_A:>10,}                    │")
        print(f"  │  B — Проекционный:      {last.drift_B:>10,}                    │")
        print(f"  │  C — Топологический:    {last.drift_C:>10,}                    │")
        print(f"  │  D — Каузальный:        {last.drift_D:>10,}                    │")
        print(f"  │  E — Онтологический:    {last.drift_E:>10,}                    │")
        print("  └─────────────────────────────────────────────────────┘")

        # Проценты (drift rate)
        if last.total_comparisons > 0:
            print("\n  ┌─────────────────────────────────────────────────────┐")
            print("  │  Частота дрейфа (drift rate)                       │")
            print("  ├─────────────────────────────────────────────────────┤")
            for cls in ["A", "B", "C", "D", "E"]:
                count = getattr(last, f"drift_{cls}")
                rate = count / last.total_comparisons * 100
                name = self._CLASS_NAMES[cls].split("(")[0].strip()
                print(f"  │  {cls} — {name:<14}: {rate:>10.4f}%                   │")
            print("  └─────────────────────────────────────────────────────┘")

        # Вердикт по каждому классу
        print("\n  Интерпретация:")
        for cls in ["A", "B", "C", "D", "E"]:
            count = getattr(last, f"drift_{cls}")
            icon = "✅" if count == 0 else ("⚠️" if cls in ("A", "B") else "🔴")
            print(f"    {icon} Класс {cls}: {self._CLASS_VERDICTS[cls]}")
            if count > 0:
                name = self._CLASS_NAMES[cls]
                print(f"       → Обнаружено {count:,} случаев ({name})")

        # Время
        elapsed = last.elapsed_seconds
        if elapsed < 60:
            time_str = f"{elapsed:.1f} сек"
        elif elapsed < 3600:
            time_str = f"{elapsed / 60:.1f} мин"
        else:
            time_str = f"{elapsed / 3600:.2f} час"
        print(f"\n  Время эксперимента: {time_str}")

        # Скорость
        if elapsed > 0:
            cps = last.total_comparisons / elapsed
            tps = r.snapshots[-1].tick / elapsed if r.snapshots else 0
            print(f"  Скорость: {cps:,.0f} сравнений/сек, {tps:,.1f} тиков/сек")

    # ─── CSV ────────────────────────────────────────────────────────

    def save_csv(self, path: str = "drift_results.csv") -> None:
        """Сохраняет snapshots в CSV с русскими заголовками."""
        with open(path, "w", newline="", encoding="utf-8-sig") as f:
            writer = csv.writer(f)
            writer.writerow(
                [
                    "Тик",
                    "Всего_сравнений",
                    "Дрейф_A_Косметический",
                    "Дрейф_B_Проекционный",
                    "Дрейф_C_Топологический",
                    "Дрейф_D_Каузальный",
                    "Дрейф_E_Онтологический",
                    "Секунд_прошло",
                ]
            )
            for s in self.result.snapshots:
                writer.writerow(
                    [
                        s.tick,
                        s.total_comparisons,
                        s.drift_A,
                        s.drift_B,
                        s.drift_C,
                        s.drift_D,
                        s.drift_E,
                        f"{s.elapsed_seconds:.2f}",
                    ]
                )
            # S269-Д2: вердиктная строка — CSV остаётся самодостаточным
            # даже при пустых snapshots (требование: инструмент сохраняет
            # выводы, а не только сырые числа)
            _rv = self.result.final_stats.get("replay_verdict")
            if _rv:
                writer.writerow(
                    [
                        "VERDICT",
                        _rv,
                        "",
                        "",
                        "",
                        "",
                        "",
                        "",
                    ]
                )
        print(f"  📊 CSV сохранён: {path}")

    # ─── Markdown-отчёт ────────────────────────────────────────────

    def save_markdown(self, path: str = "drift_report.md") -> None:
        """Генерирует человекочитаемый Markdown-отчёт на русском."""
        r = self.result
        last = r.snapshots[-1] if r.snapshots else None
        if last is None and not r.final_stats.get("replay_verdict"):
            return
        lines = []
        _rv = r.final_stats.get("replay_verdict")
        if _rv:
            # S269-Д2: replay-режимы раньше не оставляли ничего в MD
            # (snapshots пуст → ранний return). Вердикт + автотекст-вывод:
            # «выводы, а не цифры» — требование Мастера к инструменту.
            # S299: Mode H (replay_compare) имеет ТОЛЬКО replay_verdict —
            # hash_a/b и seed принадлежат Mode E. Раньше общий шаблон рисовал
            # Mode E-таблицу с плейсхолдерами «?» и ложным выводом «скрытая
            # энтропия» (S299-эскалация №4: «печать не привязана к факту»).
            _is_mode_h = "hash_a" not in r.final_stats
            if _is_mode_h:
                _h_ticks = r.final_stats.get("replay_ticks", "?")
                _h_drifts = r.final_stats.get("total_drifts", "?")
                lines.append("# Лаборатория Дрейфа — Вердикт Реплея (Mode H: Replay Compare)")
                lines.append("")
                lines.append(f"**Дата:** {time.strftime('%Y-%m-%d %H:%M:%S')}")
                lines.append(f"**Вердикт:** {_rv}")
                lines.append("")
                lines.append("| Параметр | Значение |")
                lines.append("|---|---|")
                lines.append(f"| Воспроизведено тиков | {_h_ticks} |")
                lines.append(f"| Дрейфов | {_h_drifts} |")
                lines.append("")
                if _rv == "MATCH":
                    lines.append("**Вывод:** Воспроизведение совпало с записью на сравнённых тиках.")
                elif _rv == "NO_DATA":
                    lines.append(
                        "**Вывод:** Запись пуста или не содержит тиков — вердикт о дрейфе невозможен (инфраструктурный NO_DATA, S299 P7)."
                    )
                else:
                    lines.append(
                        "**Вывод:** Расхождение между записью и воспроизведением. ВНИМАНИЕ (S299): текущий ReplayPlayer — упрощённый (не восстанавливает tick_state/interventions), сравнивает два независимых прогона; MISMATCH сам по себе НЕ доказывает нарушение детерминизма. Полноценный replay — кампания ReplayPlayer v2 (вердикт Мастера, Опция B)."
                    )
                lines.append("")
                lines.append("---")
                lines.append("*Авто-сгенерировано Лабораторией Дрейфа ENIGMA*")
                with open(path, "w", encoding="utf-8") as f:
                    f.write("\n".join(lines))
                print(f"  📝 Markdown-отчёт (Mode H) сохранён: {path}")
                return
            _ha = str(r.final_stats.get("hash_a", "?"))
            _hb = str(r.final_stats.get("hash_b", "?"))
            _tk = r.final_stats.get("replay_ticks", "?")
            _sd = r.final_stats.get("replay_seed", "?")
            _ms = ""
            _et = r.snapshots[-1].elapsed_seconds if r.snapshots else 0.0
            if r.snapshots and _tk:
                _ms = f", {float(_et) / (2 * int(_tk)) * 1000:.1f} мс/тик"
            lines.append("# Лаборатория Дрейфа — Вердикт Реплея")
            lines.append("")
            lines.append(f"**Дата:** {time.strftime('%Y-%m-%d %H:%M:%S')}")
            lines.append(
                f"**Вердикт:** {'✅ MATCH — мир детерминирован' if _rv == 'MATCH' else '🔴 MISMATCH — скрытая энтропия'}"
            )
            lines.append("")
            lines.append("| Параметр | Значение |")
            lines.append("|---|---|")
            lines.append(f"| Тики (A+B) | 2 × {_tk} |")
            lines.append(f"| Seed | {_sd} |")
            lines.append(f"| Hash Run A | `{_ha}` |")
            lines.append(f"| Hash Run B | `{_hb}` |")
            lines.append(f"| Время | {_et:.1f} сек{_ms} |")
            lines.append("")
            if _rv == "MATCH":
                lines.append(
                    "**Вывод:** Мир воспроизводим при контролируемой энтропии на данной нагрузке. Артефакт валиден как baseline детерминизма; долгосрочный дрейф не обнаружен на прогоне."
                )
            else:
                lines.append(
                    "**Вывод:** Обнаружен скрытый источник энтропии (time/uuid/ordering/поздний writer). Прогон НЕ может считаться baseline. Обязателен каузальный разбор: первый divergent tick → состояние → writer → причина. Повторный полный прогон — только после фикса."
                )
            lines.append("")
            lines.append("---")
            lines.append("*Авто-сгенерировано Лабораторией Дрейфа ENIGMA*")
            with open(path, "w", encoding="utf-8") as f:
                f.write("\n".join(lines))
            print(f"  📝 Markdown-отчёт (вердикт реплея) сохранён: {path}")
            return

        lines = []
        lines.append("# Лаборатория Дрейфа — Отчёт")
        lines.append("")
        lines.append(f"**Режим:** {r.mode}")
        lines.append(f"**Дата:** {time.strftime('%Y-%m-%d %H:%M:%S')}")
        lines.append(f"**Конфигурация:** campaign_id={r.config.campaign_id}, location_id={r.config.location_id}")
        lines.append("")

        # Сводка
        lines.append("## Сводка")
        lines.append("")
        lines.append("| Показатель | Значение |")
        lines.append("|---|---|")
        lines.append(f"| Всего сравнений | {r.total_comparisons:,} |")
        lines.append(f"| Порог ФАЗЫ 3 (100k) | {'ПРОЙДЕН ✅' if r.total_comparisons >= 100_000 else 'НЕ ПРОЙДЕН ❌'} |")
        lines.append(f"| Структурный дрейф (C/D/E) | {'ОБНАРУЖЕН ⚠️' if r.has_structural_drift else 'НЕТ ✅'} |")
        lines.append(f"| Готовность к ФАЗЕ 3 | {'ДА ✅' if r.phase3_ready else 'НЕТ ❌'} |")
        elapsed = last.elapsed_seconds
        if elapsed < 60:
            time_str = f"{elapsed:.1f} сек"
        elif elapsed < 3600:
            time_str = f"{elapsed / 60:.1f} мин"
        else:
            time_str = f"{elapsed / 3600:.2f} час"
        lines.append(f"| Время эксперимента | {time_str} |")
        lines.append("")

        # Распределение дрейфа
        lines.append("## Распределение дрейфа")
        lines.append("")
        lines.append("| Класс | Название | Кол-во | Частота | Вердикт |")
        lines.append("|---|---|---|---|---|")
        for cls in ["A", "B", "C", "D", "E"]:
            count = getattr(last, f"drift_{cls}")
            rate = f"{count / last.total_comparisons * 100:.4f}%" if last.total_comparisons > 0 else "N/A"
            name = self._CLASS_NAMES[cls]
            verdict = self._CLASS_VERDICTS[cls]
            lines.append(f"| {cls} | {name} | {count:,} | {rate} | {verdict} |")
        lines.append("")

        # Динамика по срезам
        if len(r.snapshots) > 1:
            lines.append("## Динамика по срезам")
            lines.append("")
            lines.append("| Тик | Сравнений | A | B | C | D | E | Время (сек) |")
            lines.append("|---|---|---|---|---|---|---|---|")
            for s in r.snapshots:
                lines.append(
                    f"| {s.tick:,} | {s.total_comparisons:,} | {s.drift_A} | {s.drift_B} "
                    f"| {s.drift_C} | {s.drift_D} | {s.drift_E} | {s.elapsed_seconds:.1f} |"
                )
            lines.append("")

        # Интерпретация
        lines.append("## Интерпретация")
        lines.append("")
        lines.append("**Что измеряется:** Расхождение между двумя pipeline вычисления позиции NPC.")
        lines.append("- **Legacy pipeline** (apply_changes) — текущий авторитетный путь, содержит 6 мутаций")
        lines.append("- **Shadow pipeline** (EventCompiler) — целевой ФАЗЫ 3, чистая функция")
        lines.append("")
        lines.append("**Классы дрейфа:**")
        lines.append(
            "- **A (Косметический):** Разница < 0.5 единиц координат. Ожидаема из-за детерминированного jitter"
        )
        lines.append("- **B (Проекционный):** Тот же узел графа, но разные координаты. Допустимая погрешность")
        lines.append("- **C (Топологический):** Разные узлы графа. ОШИБКА — pipeline расходятся в навигации")
        lines.append("- **D (Каузальный):** Разные причинные цепочки (boundary, transition). КРИТИЧНО")
        lines.append("- **E (Онтологический):** NPC существует только в одном pipeline. ФАТАЛЬНО")
        lines.append("")

        if r.phase3_ready:
            lines.append("## ✅ ВЕРДИКТ: ФАЗА 3 ГОТОВА")
            lines.append("")
            lines.append(f"Накоплено {r.total_comparisons:,} сравнений без структурного дрейфа.")
            lines.append("Можно переключать apply_changes на потребление ThickSceneChange.")
        elif r.has_structural_drift:
            lines.append("## 🔴 ВЕРДИКТ: СТРУКТУРНЫЙ ДРЕЙФ ОБНАРУЖЕН")
            lines.append("")
            lines.append("Требуется расследование Class C/D/E drift перед переходом к ФАЗЕ 3.")
            for cls in ["C", "D", "E"]:
                count = getattr(last, f"drift_{cls}")
                if count > 0:
                    lines.append(f"- **Класс {cls}:** {count:,} случаев — {self._CLASS_VERDICTS[cls]}")
        else:
            lines.append("## ⏳ ВЕРДИКТ: НЕДОСТАТОЧНО ДАННЫХ")
            lines.append("")
            lines.append(f"Сравнений: {r.total_comparisons:,} / 100 000 необходимых.")
            lines.append("Структурный дрейф не обнаружен, но выборка мала для статистической значимости.")

        lines.append("")
        lines.append("---")
        lines.append("*Авто-сгенерировано Лабораторией Дрейфа ENIGMA*")

        with open(path, "w", encoding="utf-8") as f:
            f.write("\n".join(lines))
        print(f"  📝 Markdown-отчёт сохранён: {path}")

    # ─── Графики ────────────────────────────────────────────────────

    def plot_charts(self, path_prefix: str = "drift_chart") -> None:
        """Рисует 3 графика на русском через matplotlib."""
        try:
            import matplotlib

            matplotlib.use("Agg")  # без GUI
            import matplotlib.pyplot as plt
        except ImportError:
            print("  ⚠️ matplotlib не установлен — графики пропущены")
            print("     Установка: pip install matplotlib")
            return

        if not self.result.snapshots:
            print("  ⚠️ Нет данных для графиков")
            return

        ticks = [s.tick for s in self.result.snapshots]
        comparisons = [s.total_comparisons for s in self.result.snapshots]

        # ── График 1: Покрытие сравнений ──────────────────────────
        fig, ax = plt.subplots(figsize=(14, 6))
        ax.plot(ticks, comparisons, label="Всего сравнений", color="#3498db", linewidth=2.5)
        ax.axhline(y=100_000, color="#27ae60", linestyle="--", linewidth=1.5, label="Порог ФАЗЫ 3 (100 000)")
        ax.fill_between(ticks, 0, comparisons, alpha=0.1, color="#3498db")
        ax.set_xlabel("Тик", fontsize=12)
        ax.set_ylabel("Количество сравнений", fontsize=12)
        ax.set_title(f"Покрытие сравнений — режим: {self.result.mode}", fontsize=14, fontweight="bold")
        ax.legend(fontsize=11)
        ax.grid(True, alpha=0.3)
        ax.yaxis.set_major_formatter(plt.FuncFormatter(lambda x, _: f"{int(x):,}"))
        fig.tight_layout()
        fig.savefig(f"{path_prefix}_покрытие.png", dpi=150)
        plt.close(fig)

        # ── График 2: Классы дрейфа (абсолютные числа) ────────────
        fig, ax = plt.subplots(figsize=(14, 6))
        any_data = False
        for cls in ["A", "B", "C", "D", "E"]:
            values = [getattr(s, f"drift_{cls}") for s in self.result.snapshots]
            if any(v > 0 for v in values):
                any_data = True
                name = self._CLASS_NAMES[cls]
                ax.plot(ticks, values, label=name, color=self._CLASS_COLORS[cls], linewidth=2)
        if not any_data:
            # Нет дрейфа — показываем нулевую линию (ASCII — DejaVu Sans не содержит Unicode emoji)
            ax.axhline(y=0, color="#2ecc71", linewidth=2, label="Дрейф отсутствует")
        ax.set_xlabel("Тик", fontsize=12)
        ax.set_ylabel("Количество случаев", fontsize=12)
        ax.set_title(f"Классы дрейфа — режим: {self.result.mode}", fontsize=14, fontweight="bold")
        ax.legend(fontsize=10, loc="upper left")
        ax.grid(True, alpha=0.3)
        fig.tight_layout()
        fig.savefig(f"{path_prefix}_классы.png", dpi=150)
        plt.close(fig)

        # ── График 3: Частота дрейфа (проценты) ───────────────────
        fig, ax = plt.subplots(figsize=(14, 6))
        any_rate = False
        for cls in ["A", "B", "C", "D", "E"]:
            rates = []
            for s in self.result.snapshots:
                if s.total_comparisons > 0:
                    rates.append(getattr(s, f"drift_{cls}") / s.total_comparisons * 100)
                else:
                    rates.append(0.0)
            if any(v > 0 for v in rates):
                any_rate = True
                name = self._CLASS_NAMES[cls]
                ax.plot(ticks, rates, label=name, color=self._CLASS_COLORS[cls], linewidth=2)
        if not any_rate:
            ax.axhline(y=0, color="#2ecc71", linewidth=2, label="Дрейф отсутствует")
        ax.set_xlabel("Тик", fontsize=12)
        ax.set_ylabel("Частота дрейфа (%)", fontsize=12)
        ax.set_title(f"Частота дрейфа по классам — режим: {self.result.mode}", fontsize=14, fontweight="bold")
        ax.legend(fontsize=10, loc="upper left")
        ax.grid(True, alpha=0.3)
        ax.yaxis.set_major_formatter(plt.FuncFormatter(lambda x, _: f"{x:.3f}%"))
        fig.tight_layout()
        fig.savefig(f"{path_prefix}_частота.png", dpi=150)
        plt.close(fig)

        print(f"  📈 Графики сохранены: {path_prefix}_*.png (3 файла)")


# ─── Точка входа ──────────────────────────────────────────────────────

_MODE_NAMES = {
    "mass_traversal": "Массовые переходы (A)",
    "save_load_storm": "Шторм сохранений (B)",
    "chunk_migration": "Миграция чанков (C)",
    "long_horizon": "Длинный горизонт (D)",
    "replay_determinism": "Детерминизм воспроизведения (E)",
    "projection_parity": "Чёткость проекции (G)",
    "replay_compare": "Сравнение записей (H)",
}


class _Tee:
    """Перенаправляет вывод в консоль и в файл одновременно."""

    def __init__(self, *files):
        self.files = files

    def write(self, obj):
        for f in self.files:
            f.write(obj)
            f.flush()

    def flush(self) -> None:
        for f in self.files:
            f.flush()


def main(mode: str = "long_horizon", session_id: str = None) -> None:
    # BUG-DRIFT-004 FIX: Auto-detection рабочей директории
    if not os.path.basename(os.getcwd()) == "backend":
        print("⚠️ DriftLab должен запускаться из директории backend/. Текущая директория:", os.getcwd())
        print("   Используйте: cd backend; python -m tests.sandbox.SUPERBOX.run drift <mode>")
        sys.exit(1)

    mode_name = _MODE_NAMES.get(mode, mode)
    print("\n🧪 ЛАБОРАТОРИЯ ДРЕЙФА ENIGMA")
    print(f"   Режим: {mode_name}")
    print("   ADR-O-201 ФАЗА 2.5 — наблюдение за дрейфом в runtime")
    print()

    config = DriftConfig()
    lab = DriftLaboratory(config)

    # Директория для отчётов
    output_dir = Path(__file__).parent / "reports"
    output_dir.mkdir(exist_ok=True)

    # Настройка логирования в файл с датой
    timestamp = time.strftime("%Y-%m-%d_%H-%M-%S")
    log_path = output_dir / f"дрейф_{mode}_{timestamp}.log"
    log_file = open(log_path, "w", encoding="utf-8")

    # Перенаправляем вывод
    original_stdout = sys.stdout
    sys.stdout = _Tee(original_stdout, log_file)

    result = lab.run(mode, session_id=session_id)

    reporter = DriftReporter(result)
    reporter.print_summary()

    # Возвращаем стандартный вывод
    sys.stdout = original_stdout
    log_file.close()

    # Сохраняем все форматы отчётов
    print(f"\n  Сохранение отчётов в: {output_dir}")
    reporter.save_csv(str(output_dir / f"дрейф_{mode}.csv"))
    reporter.save_markdown(str(output_dir / f"дрейф_{mode}.md"))
    reporter.plot_charts(str(output_dir / f"дрейф_{mode}"))

    print(f"  📄 Лог работы сохранён: {log_path}")

    # Вердикт
    _verd = (
        result.final_stats.get("replay_verdict")
        or result.final_stats.get("rcoc_verdict")
        or result.final_stats.get("parity_verdict")
    )
    if _verd:
        # Replay / RCOC / Parity — вердикт уже напечатан в режиме
        sys.exit(0 if _verd == "MATCH" else 1)
    if result.has_structural_drift:
        print("\n  🔴 СТРУКТУРНЫЙ ДРЕЙФ ОБНАРУЖЕН — требуется расследование")
        print(f"     Подробности в: {output_dir / f'дрейф_{mode}.md'}")
        sys.exit(1)
    elif result.phase3_ready:
        print(f"\n  ✅ ФАЗА 3 ГОТОВА — структурный дрейф не обнаружен за {result.total_comparisons:,} сравнений")
        print(f"     Отчёт: {output_dir / f'дрейф_{mode}.md'}")
        sys.exit(0)
    else:
        # Если был записан Replay Session, выводим ID в конце лога
        if hasattr(lab, "_replay_session_id"):
            # R2 (Phantom fix): RECORDED печатается ТОЛЬКО при ≥1 тике.
            _rec_ticks = getattr(lab, "_replay_recorded_ticks", 0)
            if _rec_ticks >= 1:
                print("\n" + "=" * 60)
                print("📁 REPLAY SESSION RECORDED")
                print(f"   Session ID: {lab._replay_session_id}")
                print(f"   Recorded ticks: {_rec_ticks}")
                print("   Команда для сравнения:")
                print(f"   python -m tests.sandbox.SUPERBOX.run drift replay_compare {lab._replay_session_id}")
                print("=" * 60 + "\n")
            else:
                print("\n" + "=" * 60)
                print("🔴 REPLAY SESSION NOT RECORDED (0 ticks)")
                print(f"   Session ID (пустая запись): {lab._replay_session_id}")
                print("   Фантомный успех запрещён (L4) — проверь replay_mode/gate записи")
                print("=" * 60 + "\n")
            print("\n" + "=" * 60)
            print("📁 REPLAY SESSION RECORDED")
            print(f"   Session ID: {lab._replay_session_id}")
            print("   Команда для сравнения:")
            print(f"   python -m tests.sandbox.SUPERBOX.run drift replay_compare {lab._replay_session_id}")
            print("=" * 60 + "\n")
        needed = 100_000 - result.total_comparisons
        print(f"\n  ⏳ Недостаточно данных — нужно ещё ~{needed:,} сравнений")
        print(f"     Текущий прогресс: {result.total_comparisons:,} / 100 000")
        sys.exit(0)


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else "long_horizon"
    main(mode)
