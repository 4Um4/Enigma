# C:\DDD\Codex\VSC_Enigma\Enigma\backend\app\core\config.py
# RTX 3070 Ti (8 GB VRAM) + Hermes-3-Llama-3.1-8B Q4_K_M (primary, migrated S374/S380)
#
# Три поддерживаемые модели (S380 — top-3 from probe v2+v3):
#   1. Hermes-3-Llama-3.1-8B Q4_K_M  (~4.6 GB VRAM) — primary (SCORE 82.68, 0 errors)
#   2. Qwen2.5-7B-Instruct-abliterated Q4_K_M (~4.4 GB) — alternative
#   3. Saiga-Llama3-8B Q4_K_M (~4.6 GB) — third (Saiga-Llama3-8B (Q4_K_M).gguf)
# Контекст: 8192 токенов (с flash-attn ~0.5-0.8 GB KV-cache)
# Параметры: Temp 0.9 + Min-P 0.1 + Repeat-Penalty 1.12
# Запуск сервера: llama-server.exe -m ... --flash-attn -ngl 99 -c 8192 --jinja

import sys
from pathlib import Path
from typing import TYPE_CHECKING, Any, Dict, Optional

if TYPE_CHECKING:
    from app.core.content_policy import ContentPolicy

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Железобетонное определение BASE_DIR независимо от того, откуда запущен Python
if getattr(sys, "frozen", False):
    # Если запущено как скомпилированный exe (на будущее)
    BASE_DIR = Path(sys.executable).resolve().parent
else:
    # Если запущено как скрипт (вычисляем на 3 уровня вверх от config.py)
    BASE_DIR = Path(__file__).resolve().parents[3]


class ModelConfig(BaseSettings):
    """Конфигурация модели LLM."""

    name: str
    path: str
    display_name: str
    vram_mb: int = 5000
    context_size: int = 8192
    temperature: float = 0.9
    top_p: float = 0.9
    repeat_penalty: float = 1.12
    n_keep: int = 800
    # Тип провайдера — позволяет переключить модель на mock/openai/vllm без кода
    provider_type: str = "llama_cpp"


class Settings(BaseSettings):
    app_name: str = "Enigma — Dark Fantasy RPG"
    default_model: str = "qwen_7b"
    world_tick_minutes: int = 15
    data_dir: str = str((BASE_DIR / "backend" / "data").resolve())
    saves_dir: str = str(BASE_DIR / "saves")
    min_cpu_physical_cores: int = 4
    min_ram_gb: int = 12
    enforce_system_requirements: bool = False
    orchestrator_workers: int = 2

    # Подсистема 2: Replay System
    # SSOT replay-контура (вердикт Мастера, COV-0): "off" | "passive" | "active".
    # "active" проводкой сейчас не отличается от passive (известное ограничение,
    # регистрируется в flags.yaml). record/playback — runtime-производные ниже.
    replay_mode: str = "passive"
    # Runtime-производная: включается только программно (ReplayPlayer).
    # Ручной env без записанной сессии => каждый LLM-вызов падает
    # RuntimeError cache-miss (by design — детерминизм не деградирует молча).
    replay_playback: bool = False
    # Runtime-производная, НЕ ручной env: game_loop форсирует True при
    # replay_mode != "off". Запись LLM-вызовов в replay-кэш.
    replay_record: bool = False
    # R3 (Phantom fix): единый writer/reader путь replay-хранилища.
    # Вне data_dir: DriftLab изолирует и УНИЧТОЖАЕТ temp data_dir —
    # сессии обязаны переживать прогон. Parent-каталог создаёт ReplayStore.
    replay_store_path: str = str(BASE_DIR / "reports" / "replay_sessions" / "replay.db")
    # D72 (ADR-O-426 §1 II.Д): консервативный replay-бюджет.
    # Кол-во последних unpinned-сессий, которые ReplayStore обязан хранить.
    # Default 0 = OFF — до подтверждения пути/активности ReplayStore
    # ничего не удаляется (вердикт II.Д). Pinned-сессии ADR-O-351 защищены
    # ВСЕГДА. Активация (>0) — отдельный вердикт Мастера, не часть D72.
    # Валидация в GameLoop: prune вызывается только при keep_last > 0.
    replay_budget_keep_last: int = 0

    llama_cpp_server_executable: str = str(BASE_DIR / "Models LLM" / "llama" / "llama-server.exe")
    llama_cpp_executable: str = str(BASE_DIR / "Models LLM" / "llama" / "llama-cli.exe")
    # MIGRATION S374: Qwen2.5-7B Q6_K → Hermes-3-Llama-3.1-8B Q4_K_M
    # Probe v2+v3 winner: SCORE 89.62 (v2) / 82.68 (v3), 0 errors, censorship 1.00
    # Non-breaking: model_id stays "qwen_7b" (17 refs), only file path swapped
    llama_cpp_model_path: str = str(BASE_DIR / "Models LLM" / "Lumimaid-v0.2-8B-Q4_K_M-imat.gguf")

    # Единый источник истины для API и LLM портов
    api_host: str = "127.0.0.1"
    api_port: int = 8000  # FastAPI / uvicorn
    # FIX-K20-4: localhost на Windows резолвится в ::1 ПЕРВЫМ
    # (замер D103a) — если llama-server слушает только IPv4,
    # каждый запрос начинается с молчаливого таймаута IPv6.
    # Явный 127.0.0.1 убирает неоднозначность навсегда.
    llama_cpp_server_url: str = "http://127.0.0.1:8181"
    llama_cpp_port: int = 8181  # C2 FIX: Единый источник истины для порта LLM
    llm_host_port: int = 8182  # Этап 3: LLM Host broker management port (SSOT)
    llama_cpp_max_tokens: int = 1024
    dm_max_tokens: int = 220  # A7-FIX: было хардкожено в 4 местах dm_agent.py
    environment: str = "production"  # B4-FIX: production | development | test
    llama_cpp_timeout_sec: int = 30
    model_load_timeout_sec: int = (
        240  # ТЗ-v5 P2: --no-mmap грузит 4.9 ГБ в RAM (~120-180s холодный старт); 240 = безопасный буфер
    )

    llm_servers: Dict[str, Dict[str, str]] = {}

    llm_health_check_retries: int = 5
    llm_health_check_interval_sec: int = 2
    llm_fallback_enabled: bool = False  # нет fallback — одна модель

    # ─────────────────────────────────────────────────────────────────
    # Content policy
    # ─────────────────────────────────────────────────────────────────
    hardcore_mode: bool = True  # DEPRECATED: заменено на ContentPolicy
    user_settings_path: Path = BASE_DIR / "config" / "user_settings.yaml"

    # Приватные кэши (pydantic private attributes) — типизация для mypy
    _gpu_layers_cache: Optional[int] = None

    @property
    def effective_gpu_layers(self) -> int:
        """Динамически вычисляет ngl из gpu_profile.json (Дополнение А, п. А.4)."""
        if not hasattr(self, "_gpu_layers_cache") or self._gpu_layers_cache is None:
            import json

            _profile_path = BASE_DIR / "config" / "gpu_profile.json"
            if _profile_path.exists():
                try:
                    with open(_profile_path, "r", encoding="utf-8") as f:
                        data = json.load(f)
                        self._gpu_layers_cache = data.get("n_gpu_layers", self.gpu_layers)
                except Exception:
                    self._gpu_layers_cache = self.gpu_layers
            else:
                self._gpu_layers_cache = self.gpu_layers
        return int(self._gpu_layers_cache)

    @property
    def content_policy(self) -> "ContentPolicy":
        """Кэшированная политика контента. Загружается при первом обращении."""
        if not hasattr(self, "_content_policy_cache") or self._content_policy_cache is None:
            from app.core.content_policy import load_content_policy

            self._content_policy_cache: "ContentPolicy" = load_content_policy(self)
        return self._content_policy_cache

    def reload_content_policy(self) -> "ContentPolicy":
        """Принудительный reload. Вызывается из settings screen после изменения игроком."""
        from app.core.content_policy import load_content_policy

        self._content_policy_cache = load_content_policy(self)
        return self._content_policy_cache

    movement_debug: bool = False
    orchestrator_debug: bool = False
    dm_debug: bool = False

    # ─────────────────────────────────────────────────────────────────
    # GPU: RTX 3070 Ti (8 GB VRAM) + Hermes-3-Llama-3.1-8B Q4_K_M (primary)
    # ─────────────────────────────────────────────────────────────────
    # Модель:            ~4600 MB (32 слоя, все в VRAM)
    # KV-cache ctx=8192: ~600 MB (с flash-attn)
    # ОС + CUDA:         ~500 MB
    # Буфер:             ~1492 MB
    # ИТОГО:             ~7192 MB (88% VRAM)
    gpu_layers: int = 99  # Fallback по умолчанию, если профиль не найден
    threads: int = 8
    # FIX-K21-1 (DIAG110/111): 16384 раздувал KV-кэш сверх VRAM 8 ГБ —
    # VMM молча разливал в shared memory, decode клинил с первого запроса
    # (бои 16:57/17:18). 8192 = исторический рабочий контекст, лестница DIAG111.
    ctx_size: int = 8192  # USL-2: промпт декомпозиции 8284 токена > 8192 (CCH-12+CCH-14+CCH-15+USL правки)

    # ─────────────────────────────────────────────────────────────────
    # ТЗ-v5 P2: Deterministic Inference (stddev <0.02 на ALL modules)
    # ─────────────────────────────────────────────────────────────────
    # Флаги детерминизма llama-server. Источник: llama-server --help
    # (подтверждено археологией S427):
    #   -b, --batch-size N (default 2048) → 1 = single-sequence, no interleaving
    #   -cb, --cont-batching / --no-cont-batching → disable dynamic batching
    #   --mmap / --no-mmap → RAM-загрузка вместо mmap (изоляция от FS nondeterminism)
    #   -s, --seed SEED (default -1 random) → fixed seed = воспроизводимость
    #   -ngl 0 → CPU fallback (ngl=0 держит все слои в RAM/CPU, без VRAM nondeterminism)
    # Rollback: revert на дефолты llama-server (2048/True/False/-1/False) одной правкой.
    llm_batch_size: int = 512  # ТЗ-v5 P2: 1 роняет GGML_ASSERT(n_tokens_all <= n_batch) на warmup; 512 = safe minimum, cont-batching off даёт single-sequence-mode
    llm_cont_batching: bool = False  # ТЗ-v5 P2: disable dynamic batching
    llm_no_mmap: bool = True  # ТЗ-v5 P2: RAM-загрузка, изоляция от FS
    llm_seed: Optional[int] = 42  # ТЗ-v5 P2: fixed seed (-1 = random, default llama-server)
    llm_cpu_fallback: bool = False  # ТЗ-v5 P2: True → ngl=0 (CPU изоляция GPU nondeterminism)
    debug_prints: bool = False  # PERF-A: гейт print-зондов (DIAG_*/RECOVERY)
    # AMBIENT-CADENCE (DEF-1 санитизация): PACING-пороги SpeechScheduler (game-сек).
    speech_pacing_latency_game_sec: float = 120.0
    speech_pacing_ambient_latency_game_sec: float = 600.0
    speech_dedup_ttl_game_sec: float = 240.0
    insult_direct_reply: bool = True  # BN-SILENCE: insult/threaten дают direct-reply; False = управляемое молчание
    llm_flash_attn: bool = False  # PERF-B: --flash-attn для llama-server (включение = вердикт Мастера + det-check ТЗ-v5 P2)
    # WORD-THEFT WT-D: True = сырой текст игрока/собеседника в topic (легаси, источник эха);
    # False = content-free topic: слова игрока доходят до LLM только через STM с атрибуцией.
    dialogue_topic_raw_echo: bool = False

    # ─────────────────────────────────────────────────────────────────
    # Генерация (из Before.md — оптимально для Dark Fantasy)
    # ─────────────────────────────────────────────────────────────────
    # Temp 0.9 + Min-P 0.1 = креативный живой текст без бреда
    # Repeat-Penalty 1.12 = защита от зацикливания фраз
    llama_cpp_temperature: float = 0.9
    llama_cpp_top_p: float = 0.9
    llama_cpp_repeat_penalty: float = 1.12
    llama_cpp_min_p: float = 0.1
    llama_cpp_n_keep: int = 800

    # ─────────────────────────────────────────────────────────────────
    # Модели проекта (S380: top-3 from probe v2+v3)
    # ─────────────────────────────────────────────────────────────────
    # S380: qwen_7b = Hermes-3 (primary, default); key unchanged (17 refs non-breaking)
    model_qwen_7b_path: str = str(BASE_DIR / "Models LLM" / "Lumimaid-v0.2-8B-Q4_K_M-imat.gguf")
    # S380: Qwen2.5-7B Q4_K_M (alternative)
    model_qwen_2_5_7b_path: str = str(BASE_DIR / "Models LLM" / "Qwen2.5-7B-Instruct-abliterated-v2.Q4_K_M.gguf")
    # S380: Saiga-Llama3-8B Q4_K_M (third; GGUF metadata: saiga_llama3_8b)
    model_saiga_llama3_8b_path: str = str(BASE_DIR / "Models LLM" / "Saiga-Llama3-8B (Q4_K_M).gguf")

    # Agent → Model mapping (все агенты → одна модель)
    agent_model_map: Dict[str, str] = {
        "dm": "qwen_7b",
        "npc": "qwen_7b",
        "rules": "qwen_7b",
        "memory": "qwen_7b",
        "world": "qwen_7b",
    }

    available_models: Dict[str, ModelConfig] = {}

    log_dir: Path = Field(default_factory=lambda: BASE_DIR / "backend" / "data" / "logs")

    system_prompt_file: str = str(BASE_DIR / "backend" / "prompts" / "dm_system.txt")

    model_config = SettingsConfigDict(
        env_prefix="AIDM_",
        env_file=".env",
        extra="ignore",
        protected_namespaces=("settings_",),
    )

    @model_validator(mode="after")
    def ensure_log_dir(self) -> "Settings":
        self.log_dir.mkdir(parents=True, exist_ok=True)
        # ADR-O-426 D70 / Вердикт В1: диагностика неизвестных AIDM_ env vars.
        # extra="ignore" глотает опечатки молча; мы логируем WARNING —
        # НЕ блокирующий (legacy .env могут содержать устаревшие vars),
        # но и не молчащий. Решение блокировать/нет принимает старт-гейт
        # (app.core.startup_gate) — он же повторяет проверку для полноты.
        _log_unknown_aidm_env(self)
        return self

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(**kwargs)

        # S380: VRAM бюджет для RTX 3070 Ti (8192 MB) — top-3 models:
        #   Hermes-3-8B Q4_K_M:  ~4600 MB (32 слоя, все в VRAM)
        #   Qwen2.5-7B Q4_K_M:   ~4400 MB (28 слоёв)
        #   Saiga-Llama3-8B Q4_K_M: ~4600 MB
        #   KV-cache ctx=8192:     ~600 MB (с flash-attn)
        #   ОС + CUDA runtime:     ~500 MB
        #   Буфер:                ~1492-1692 MB
        self.available_models = {
            "qwen_7b": ModelConfig(
                name="qwen_7b",
                path=self.model_qwen_7b_path,
                display_name="Lumimaid-v0.2-8B Q4_K_M",
                vram_mb=4600,
                context_size=8192,
                temperature=0.9,
                top_p=0.9,
                repeat_penalty=1.12,
                n_keep=800,
                provider_type="llama_cpp",
            ),
            "qwen_2_5_7b": ModelConfig(
                name="qwen_2_5_7b",
                path=self.model_qwen_2_5_7b_path,
                display_name="Qwen2.5-7B-Instruct-abliterated Q4_K_M",
                vram_mb=4400,
                context_size=8192,
                temperature=0.9,
                top_p=0.9,
                repeat_penalty=1.12,
                n_keep=800,
                provider_type="llama_cpp",
            ),
            "saiga_llama3_8b": ModelConfig(
                name="saiga_llama3_8b",
                path=self.model_saiga_llama3_8b_path,
                display_name="Saiga-Llama3-8B (Q4_K_M)",
                vram_mb=4600,
                context_size=8192,
                temperature=0.9,
                top_p=0.9,
                repeat_penalty=1.12,
                n_keep=800,
                provider_type="llama_cpp",
            ),
        }

        # Валидация: логируем отсутствующий файл модели
        import logging as _log

        _logger = _log.getLogger(__name__)
        for key, mcfg in self.available_models.items():
            from pathlib import Path as _Path

            if not _Path(mcfg.path).exists():
                _logger.error(f"[CONFIG] Модель '{key}' ({mcfg.display_name}) не найдена: {mcfg.path}")

    def get_context_for_agent(self, agent_name: str) -> int:
        """Бюджет контекста для агента (не больше ctx_size модели)."""
        ctx_map: Dict[str, int] = {
            "dm": 3072,  # DM: SceneState + python_engines + история
            "npc": 1536,  # NPC: один персонаж, диалог
            "rules": 1024,  # Rules: точность важнее длины
            "memory": 1024,  # Memory: суммаризация
            "world": 1024,  # World: краткие события
        }
        return ctx_map.get(agent_name.lower(), 1024)

    def get_llm_server_url(self, agent_name: Optional[str] = None) -> str:
        from .runtime_config import get_llm_url

        return get_llm_url()

    def get_llm_server_config(self, agent_name: str) -> Dict[str, str]:
        from .runtime_config import get_llm_server_config

        return get_llm_server_config(agent_name)

    def check_llm_servers_health(self) -> Dict[str, bool]:
        import urllib.request

        results: Dict[str, bool] = {}
        checked_ports: set[str] = set()
        for agent_name, cfg in self.llm_servers.items():
            host = cfg.get("host", "localhost")
            port = cfg.get("port", "8080")
            key = f"{host}:{port}"
            if key in checked_ports:
                results[agent_name] = results.get(agent_name, False)
                continue
            checked_ports.add(key)
            url = f"http://{host}:{port}"
            try:
                with urllib.request.urlopen(url, timeout=2) as resp:
                    results[agent_name] = resp.status == 200
            except Exception:
                results[agent_name] = False
        return results


# ─────────────────────────────────────────────────────────────────────────────
# ErrorInterpreter (legacy)
# ─────────────────────────────────────────────────────────────────────────────
class ErrorInterpreter:
    def __init__(self) -> None:
        self.log_file = Path("logs/startup_errors.jsonl")
        self.log_file.parent.mkdir(exist_ok=True, parents=True)

    def log_exception(self, exc: Exception) -> str:
        human_msg = f"{type(exc).__name__}: {exc}"
        with self.log_file.open("a", encoding="utf-8") as f:
            f.write(human_msg + "\n")
        return human_msg

    def simulate_startup_error(self) -> None:
        exc = RuntimeError("Simulated startup error")
        self.log_exception(exc)
        raise exc


def _log_unknown_aidm_env(settings_instance: "Settings") -> None:
    """ADR-O-426 D70 / Вердикт В1: логирует неизвестные AIDM_ env vars.

    Pydantic extra='ignore' глотает опечатки молча (COV-D70). Здесь мы
    читаем os.environ и .env и логируем WARNING для любого AIDM_-префикса,
    не входящего в поля Settings (включая ModelConfig — общий env_prefix).

    НЕ блокирующий: старые .env могут содержать legacy-переменные. Решение
    блокировать принимает старт-гейт (с повторной проверкой для полноты).
    """
    import logging as _log
    import os as _os
    from pathlib import Path as _Path

    _logger = _log.getLogger(__name__)
    known_upper: set[str] = set()
    for name in Settings.model_fields.keys():
        known_upper.add(name.upper())
    from app.core.config import ModelConfig  # noqa: PLC0415

    for name in ModelConfig.model_fields.keys():
        known_upper.add(name.upper())

    seen: set[str] = set()

    # 1. os.environ — переменные процесса
    # known_upper хранит имена БЕЗ префикса (API_PORT, не AIDM_API_PORT);
    # срезаем AIDM_ перед сравнением.
    for key in sorted(_os.environ.keys()):
        if key.startswith("AIDM_") and key[5:].upper() not in known_upper and key not in seen:
            seen.add(key)
            _logger.warning(
                "[CONFIG] Unknown AIDM_ env variable in process: %s "
                "(not in Settings — will be ignored by pydantic extra='ignore')",
                key,
            )

    # 2. .env file (если есть в CWD)
    env_path = _Path(".env")
    if env_path.exists():
        try:
            for line in env_path.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if line.startswith("#") or "=" not in line:
                    continue
                key = line.split("=", 1)[0].strip()
                if key.startswith("AIDM_") and key[5:].upper() not in known_upper and key not in seen:
                    seen.add(key)
                    _logger.warning(
                        "[CONFIG] Unknown AIDM_ variable in .env: %s "
                        "(not in Settings — will be ignored by pydantic extra='ignore')",
                        key,
                    )
        except OSError as e:
            _logger.warning("[CONFIG] .env read error: %s", e)


settings = Settings()

# Константы для обратной совместимости
DATA_DIR = Path(settings.data_dir)
MODEL_PATH = Path(settings.model_qwen_7b_path)  # S380: = Hermes-3 (primary)
