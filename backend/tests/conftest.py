# C:\DDD\Codex\VSC_Enigma\Enigma\backend\tests\conftest.py
"""
conftest.py — общие фикстуры для тестов ENIGMA
"""

import sys
from pathlib import Path

# === ФИКС ИМПОРТОВ ДЛЯ ТЕСТОВ ===
# Добавляем оба возможных пути, чтобы pytest гарантированно видел пакет "app"
root = Path(__file__).resolve().parents[2]  # Enigma/
backend = root / "backend"

if str(root) not in sys.path:
    sys.path.insert(0, str(root))
if str(backend) not in sys.path:
    sys.path.insert(0, str(backend))

# Теперь импорты from app... должны работать
import shutil
import tempfile
from pathlib import Path
from unittest.mock import MagicMock, Mock, patch

import pytest


@pytest.fixture
def game_loop_factory():
    """Возвращает функцию, которая создаёт реальный GameLoop с изолированной persistence и замоканным LLM."""
    from app.core.config import settings
    from app.services.game_loop_builder import build_game_loop

    _temp_dir = tempfile.mkdtemp(prefix="pytest_loop_")
    _real_data_dir = settings.data_dir
    _original_saves_dir = settings.saves_dir

    def _factory():
        settings.saves_dir = Path(_temp_dir)
        loop = build_game_loop(data_dir=_real_data_dir)

        # Замокаем LLM роутер, чтобы избежать блокировок сети/очереди в тестах
        if hasattr(loop, "_task_scheduler") and loop._task_scheduler:
            loop._task_scheduler._router = MagicMock()
            loop._task_scheduler._router.route.return_value = "[Test LLM Mock]"

        return loop

    yield _factory

    settings.saves_dir = _original_saves_dir
    shutil.rmtree(_temp_dir, ignore_errors=True)


from app.domain.identity_events import EffectiveDrives

_MOCK_DRIVES = EffectiveDrives.from_dict({"control": 0.5, "significance": 0.5, "fear": 0.5, "desire": 0.5})

from app.services.llm.provider import LlmProvider, ProviderInfo, ProviderType
from app.services.llm.provider_manager import ModelConfig, get_model_pool, get_provider_manager
from app.services.llm.router import ModelRouter, get_router


@pytest.fixture(scope="session")
def initialized_provider_manager():
    """Initialize ProviderManager with mock providers to avoid real model loads."""
    pm = get_provider_manager()

    # Mock ProviderFactory.create to return dummy provider
    with patch("app.services.llm.factory.create_llama_cpp_provider") as mock_factory:
        mock_provider = Mock(spec=LlmProvider)
        mock_provider.is_available.return_value = True
        mock_provider.get_info.return_value = ProviderInfo(
            name="test_model",
            provider_type=ProviderType.LLAMA_CPP,
            model_name="test_model",
            context_size=4096,
            vram_mb=1000,
            is_available=True,
        )
        mock_provider.complete.return_value = '{"response": "test"}'
        mock_factory.return_value = mock_provider

        # Initialize
        results = pm.initialize_all()

    assert all(results.values()), "Provider init failed"
    assert pm.is_ready

    yield pm

    # Cleanup: unload models
    pass  # ProviderManager has no unload_all; ModelPool does


@pytest.fixture(scope="session")
def initialized_model_pool():
    """Initialize ModelPool with test configs."""
    pool = get_model_pool()

    # Register mock configs (dummy paths)
    test_configs = [
        ModelConfig(
            key="lumimaid_v02_8b",
            name="Test Lumimaid",
            provider_type=ProviderType.LLAMA_CPP,
            path="/test/path/Lumimaid-v0.2-8B-Q4_K_M-imat.gguf",
        ),
    ]

    for config in test_configs:
        pool.register_model_config(config)

    # Mock get_model_async to return dummy provider
    with patch.object(pool, "get_model_async") as mock_get:
        mock_provider = Mock()
        mock_provider.is_available.return_value = True
        mock_provider.provider.complete.return_value = "mock response"
        mock_get.return_value = mock_provider

        yield pool


@pytest.fixture
def mock_model_router(monkeypatch):
    """Mock ModelRouter.request to return deterministic response."""

    def mock_request(self, capability, prompt, params=None, system_prompt=None):
        return {"dm_response": f"Mock narrative for {capability}", "npc_reactions": [], "world_changes": []}

    monkeypatch.setattr(ModelRouter, "request", mock_request)
    monkeypatch.setattr("app.services.llm.router.ModelRouter.request", mock_request)

    router = get_router()
    yield router


@pytest.fixture(autouse=True)
def test_environment(monkeypatch):
    ROOT_DIR = Path(__file__).resolve().parents[2]  # Enigma/backend
    _DATA_DIR = ROOT_DIR / "data"
    MODELS_DIR = ROOT_DIR.parents[0] / "Models LLM"  # Enigma/Models LLM

    monkeypatch.setattr(
        "app.core.config.settings.model_lumimaid_v02_8b_path", MODELS_DIR / "Qwen2.5-7B-Instruct-abliterated-v2.Q5_K_M.gguf"
    )


@pytest.fixture(scope="session")
def llm_runtime():
    """Session-scoped LLM runtime via Host broker.

    Tests explicitly requesting this fixture share one SDK lease.
    Not autouse — only tests that request llm_runtime get a real LLM.
    """
    from app.services.llm.runtime.client import ensure_llm, release_lease

    url = ensure_llm(label="pytest")
    try:
        yield url
    finally:
        release_lease()


# === ИЗОЛЯЦИЯ ЗАПИСЕЙ ТЕСТОВ В РЕАЛЬНЫЕ ДАННЫЕ (урок 2026-12-25, расширен) ===
# Тесты, создающие WorldStateStore с путём ВНУТРЬ реальных каталогов данных
# репозитория (backend/data, backend/test_data) — дефолтным ("data/worlds")
# или явным (self.data_dir / "worlds" и т.п.) — пишут в копию запрошенного
# поддерева во временной папке: реальные данные прогоны не мутируют, чтение
# реальных данных сохранено (копия делается на каждый тест). Явные пути ВНЕ
# repo-данных (tmp_path в самом тесте) — не затронуты.
@pytest.fixture(autouse=True)
def _isolate_world_state_writes(tmp_path, monkeypatch):
    from app.services.world import world_state as _ws_mod

    _backend = Path(__file__).resolve().parents[1]
    _repo_roots = (_backend / "data", _backend / "test_data")
    _iso_root = tmp_path / "isolated_worlds"

    _orig_init = _ws_mod.WorldStateStore.__init__

    def _isolated_init(self, worlds_dir="data/worlds"):
        _wd = Path(worlds_dir)
        if not _wd.is_absolute():
            _wd = _backend / _wd
        _real = _wd.resolve()
        _inside = any(_real == _r or _r in _real.parents for _r in _repo_roots)
        if not _inside:
            _orig_init(self, worlds_dir)
            return
        _rel = _real.relative_to(_backend)
        _tmp_target = _iso_root / _rel
        if _real.exists():
            shutil.copytree(_real, _tmp_target, dirs_exist_ok=True)
        _orig_init(self, _tmp_target)

    monkeypatch.setattr(_ws_mod.WorldStateStore, "__init__", _isolated_init)


# === ENV-ИММУНИТЕТ ВСЕГО ТЕСТОВОГО ДРЕВА (канон Мастера; прецедент
# backend/tests/micro/conftest.py::_d8p_off_by_default) ===
# production включает D8P_ENABLED через main.py setdefault -> ambient-окружение
# наследует ON, и async-экстракция (IntelligenceQueue, ADR-O-382) рвёт
# синхронные ожидания LLM-интеграционных тестов (dialogue_claims, phenomenology
# memory, mvp belief, gc11). Канон: pytest -> чистая известная конфигурация
# -> OFF-контракт тестов; D8P-специфические тесты opt-in через
# monkeypatch.setenv в теле теста (исполняется ПОСЛЕ autouse -> их env
# побеждает). Легально: d8p_enabled() читает os.environ на каждом вызове
# (не кэшируется на импорте — intelligence_queue.py:37-45).
@pytest.fixture(autouse=True)
def _d8p_off_by_default(monkeypatch):
    """Убирает утечку D8P_ENABLED из ambient-окружения (канон micro-конфеста)."""
    monkeypatch.delenv("D8P_ENABLED", raising=False)
    yield


# === БАРЬЕР ГЛОБАЛЬНОГО РЕЕСТРА EPISTEMIC_DISPOSITIONS (урок 2026-12-26) ===
# Тесты-мутаторы (gc05 guard, butterfly maid, r2-диагностика) перезаписывают
# записи EPISTEMIC_DISPOSITIONS на весь pytest-процесс: get_epistemic_disposition
# возвращает живую ссылку, restore в мутаторах не написан (сохранение _orig_guard
# есть, восстановления нет) -> последующие тесты (a19 semantic roles) читают
# порченые веса и падают только в полном прогоне (соло GREEN / полный RED).
# Канон: pytest -> чистая известная конфигурация на каждый тест (тот же паттерн,
# что _isolate_world_state_writes/_d8p_off_by_default): снапшот до теста,
# восстановление после. Мутации внутри теста легальны — утечки наружу нет.
@pytest.fixture(autouse=True)
def _protect_epistemic_dispositions():
    import copy

    from app.domain import epistemic_dispositions as _ed

    _snapshot = copy.deepcopy(_ed.EPISTEMIC_DISPOSITIONS)
    yield
    _ed.EPISTEMIC_DISPOSITIONS.clear()
    _ed.EPISTEMIC_DISPOSITIONS.update(_snapshot)
    # _DEFAULT_DISPOSITION — ссылка на dict commoner; после восстановления
    # объект новый — возвращаем ссылку на восстановленную запись.
    if "commoner" in _ed.EPISTEMIC_DISPOSITIONS:
        _ed._DEFAULT_DISPOSITION = _ed.EPISTEMIC_DISPOSITIONS["commoner"]
