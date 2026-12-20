#!/usr/bin/env python3
"""
path: /game_launcher.py
Назначение: Главная точка входа — управляет жизненным циклом pygame и диспетчеризирует между меню, редактором и игрой
Зависимости: pygame, game_menu, campaign_select, map_editor.editor_core
Основные сущности: main()

Запуск: python game_launcher.py

backend/game_launcher.py
Главная точка входа — игровое меню, запускающее редактор или игру.
Управляет жизненным циклом pygame единообразно для всех подсистем.
"""

import logging
import os
import subprocess
import sys
import time
import uuid
from datetime import datetime
from pathlib import Path
from typing import Optional

# Центрируем окно игры на экране (должно быть до импорта pygame)
os.environ["SDL_VIDEO_CENTERED"] = "1"

# Локальные серверы (uvicorn, llama-server) никогда не ходят через прокси:
# без этого urllib на машинах с системным прокси/WPAD платит до ~4с на КАЖДЫЙ
# health-запрос (десятки запросов за старт) — наблюдено на PowerShell-замерах,
# Python-клиент читает те же настройки реестра. Страховка дистрибутива.
os.environ["NO_PROXY"] = "localhost,127.0.0.1"
os.environ["no_proxy"] = "localhost,127.0.0.1"

# Два пути нужны из-за голых импортов внутри map_editor (sprite_registry и т.д.)
# TODO: временное решение — после миграции map_editor на относительные импорты убрать второй путь
_ROOT = os.path.dirname(os.path.abspath(__file__))
_BACKEND_DIR = os.path.join(_ROOT, "backend")
_FRONTEND_DIR = os.path.join(_ROOT, "frontend")
sys.path.insert(0, _BACKEND_DIR)
sys.path.insert(0, _FRONTEND_DIR)
sys.path.insert(0, os.path.join(_FRONTEND_DIR, "map_editor"))
sys.path.insert(0, _ROOT)  # нужен для импорта пакета diagnostics/ из корня

# FIX-G-DIAG (DEF-G): vremennyj file-log frontend — TICK-GATE/IDLE_TICK/D61
logging.basicConfig(
    level=logging.DEBUG,
    filename=os.path.join(_BACKEND_DIR, "data", "logs", "frontend_diag.log"),
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
import pygame  # noqa: E402
from campaign_select import CampaignSelectScreen  # type: ignore  # noqa: E402
from character_select import CharacterSelectScreen  # type: ignore  # noqa: E402
from game_menu import GameMenu, MenuAction  # type: ignore  # noqa: E402
from game_screen import GameScreen  # type: ignore  # noqa: E402
from settings_screen import SettingsScreen  # type: ignore  # noqa: E402

WINDOW_WIDTH = 1400
WINDOW_HEIGHT = 900

# Backend URL — загружается из конфига внутри main() и _ensure_backend_running()
_BACKEND_URL = "http://localhost:8000"
_BACKEND_STARTUP_TIMEOUT = 120  # seconds to wait for backend health
_BACKEND_DIAG = {
    "ready": False,
    "reason": "",
    "detail": "",
    "exit_code": None,
    "log_path": "",
}

# ─── LOG-GATE-UI: диагноз «почему AI не работает» ────────────────────────────
# Причина заполняется в _ensure_llm_running (exe/модель не найдены) и в цикле
# ожидания (_ensure_servers_running), когда llama-server умер: свежий вывод
# его логов классифицируется в понятную игроку причину и показывается прямо
# на экране загрузки + финальной карточке. Игрок может сфотографировать
# экран и прислать — логи не нужны.
_LLM_DIAG = {"reason": "", "detail": "", "log_offset": 0}

_LLM_REASONS = {
    "exe_missing": (
        "Не найден llama-server.exe — движок AI отсутствует. Переустановите игру (компонент «Движок llama.cpp»)."
    ),
    "model_missing": "Файл AI-модели не найден. Скачайте модель: Настройки → LLM Модели.",
    "cuda": "Видеокарта или её драйвер не поддерживают CUDA. Нужна видеокарта NVIDIA и свежий драйвер.",
    "vram": "Недостаточно видеопамяти (VRAM) для этой модели. Выберите модель поменьше: Настройки → LLM Модели.",
    "blocked": "llama-server.exe заблокирован системой или антивирусом. Разрешите запуск этого файла.",
    "port": "Порт LLM занят другим процессом. Перезагрузите компьютер и запустите игру снова.",
    "model_bad": "Файл модели повреждён (обрыв при скачивании). Настройки → LLM Модели → «Скачать заново».",
    "unknown": "LLM-сервер завершился с ошибкой.",
}


def _llm_classify(text: str):
    """Свежий вывод llama-server → (ключ причины, строка-деталь для игрока)."""
    if not text or not text.strip():
        return "unknown", ""
    _low = text.lower()
    # Дефинитивные признаки отсутствия/неработающего CUDA — важнее VRAM-правил:
    # «failed to allocate» на машине без NVIDIA не должен уводить в неверную
    # причину («недостаточно видеопамяти»).
    if any(
        _n in _low
        for _n in (
            "no cuda-capable",
            "cuda driver version is insufficient",
            "failed to initialize cuda",
            "cuda error",
            "no devices",
        )
    ):
        return "cuda", _first_detail(text)
    _rules = [
        ("vram", ("out of memory", "oom", "failed to allocate", "not enough memory", "vram")),
        (
            "cuda",
            (
                "ggml_backend_cuda",
                "cudamalloc",
                "cublas",
                "cudart",
                "cudnn",
            ),
        ),
        ("model_missing", ("no such file", "does not exist", "file not found", "unable to open")),
        (
            "model_bad",
            (
                "unable to load model",
                "failed to load model",
                "error loading model",
                "invalid magic",
                "corrupt",
            ),
        ),
        ("blocked", ("winerror 5", "access is denied", "permission denied", "0x80070005")),
        ("port", ("address already in use", "error while binding", "failed to bind", "only one usage of each socket")),
    ]
    # Первая содержательная строка вывода — кандидат в «деталь» для скриншота.
    _detail = _first_detail(text)
    for _key, _needles in _rules:
        if any(_n in _low for _n in _needles):
            return _key, _detail
    return "unknown", _detail


def _first_detail(text: str) -> str:
    """Первая содержательная строка вывода llama-server — «деталь» для скриншота."""
    for _line in text.splitlines():
        _s = _line.strip()
        if len(_s) > 20 and not _s.startswith(("srv ", "main:", "slot", "print_timing", "prompt ")):
            return _s[:160]
    return ""


def _llm_read_new_output() -> str:
    """Свежий (с момента текущего запуска) вывод llama-server из логов.
    llama_server.log читается с запомненного смещения — ошибки прошлых
    запусков не смешиваются с текущими; llama_server_stderr.log — хвост
    60 строк (его пишет backend-путь запуска)."""
    _parts = []
    _p_main = Path(_ROOT) / "backend" / "logs" / "llama_server.log"
    try:
        if _p_main.exists():
            _size = _p_main.stat().st_size
            _off = min(int(_LLM_DIAG.get("log_offset", 0)), _size)
            with open(_p_main, "r", encoding="utf-8", errors="replace") as _f:
                if _off:
                    _f.seek(_off)
                _parts.append(_f.read())
    except Exception:
        pass
    _p_err = Path(_ROOT) / "backend" / "logs" / "llama_server_stderr.log"
    try:
        if _p_err.exists():
            _lines = _p_err.read_text(encoding="utf-8", errors="replace").splitlines()
            _parts.append("\n".join(_lines[-60:]))
    except Exception:
        pass
    return "\n".join(_parts)


def _wrap_ru(text: str, width: int = 68):
    """Перенос длинных русских строк по словам (для pygame-рендера)."""
    _out = []
    for _para in text.splitlines():
        _cur = ""
        for _word in _para.split():
            _cand = (_cur + " " + _word).strip()
            if len(_cand) <= width:
                _cur = _cand
            else:
                if _cur:
                    _out.append(_cur)
                _cur = _word
        if _cur:
            _out.append(_cur)
    return _out


def _draw_llm_diag_screen(seconds: float = 10.0) -> None:
    """Полноэкранная карточка «почему AI не работает»: игрок фотографирует
    и присылает разработчику — логи не нужны. Ждёт клавишу/клик или seconds."""
    _screen = pygame.display.get_surface()
    if not _screen:
        return
    pygame.font.init()  # страховка: шрифтовая подсистема может быть не инициализирована
    _font = pygame.font.SysFont("Arial", 22)
    _font_big = pygame.font.SysFont("Arial", 30, bold=True)
    _reason = _LLM_REASONS.get(_LLM_DIAG.get("reason", ""), _LLM_REASONS["unknown"])
    _detail = str(_LLM_DIAG.get("detail", "")).strip()
    _lines = ["NPC не смогут говорить с игроком."]
    _lines += _wrap_ru(_reason)
    if _detail:
        _lines += ["", "Техническая деталь (пришлите её разработчику):"]
        _lines += _wrap_ru(_detail, 80)
    _lines += [
        "",
        "Игра продолжится без AI-диалогов NPC.",
        "Управление моделями: Настройки → LLM Модели.",
        "",
        "Нажмите любую клавишу, чтобы продолжить...",
    ]
    _clock = pygame.time.Clock()
    _end = pygame.time.get_ticks() + int(seconds * 1000)
    while pygame.time.get_ticks() < _end:
        for _ev in pygame.event.get():
            if _ev.type == pygame.QUIT:
                pygame.quit()
                sys.exit(0)
            if _ev.type in (pygame.KEYDOWN, pygame.MOUSEBUTTONDOWN):
                return
        _screen.fill((20, 20, 20))
        _y = 50
        _screen.blit(_font_big.render("AI не запущен", True, (255, 170, 60)), (50, _y))
        _y += 56
        for _ln in _lines:
            if _ln:
                _color = (255, 170, 60) if _ln.startswith("NPC") else (220, 220, 220)
                _screen.blit(_font.render(_ln, True, _color), (50, _y))
            _y += 28
        pygame.display.flip()
        _clock.tick(30)


# ─── конец LOG-GATE-UI ───────────────────────────────────────────────────────


def _d61_refusal_modal(detail: str) -> str:
    """Модаль D61 при отказе LLM на старте (шаг 2.2 ТЗ Ориентир-1, F7).

    Доктрина D61: отказа без паузы не существует; два выбора —
    «Перезапустить LLM» (retry ensure_llm) или «Выйти». Переиспользует
    draw_outage_modal/LlmOutageController из frontend/llm_outage_ui.py
    со стаб-гейтвеем (watcher не запускается). Возвращает 'restart'|'exit'.
    """
    import importlib

    import pygame

    _frontend = os.path.join(_ROOT, "frontend")
    if _frontend not in sys.path:
        sys.path.insert(0, _frontend)
    _ui = importlib.import_module("llm_outage_ui")

    if not pygame.get_init():
        pygame.init()
    screen = pygame.display.get_surface()
    if screen is None:
        screen = pygame.display.set_mode((1024, 640))
    pygame.display.set_caption("ENIGMA — LLM недоступна")

    class _StubGateway:
        """Watcher не запускается: заглушка под контракт D61."""

        def get_llm_outage(self) -> dict:
            return {"status": "outage", "reason": "LLM-контур недоступен на старте"}

        def restart_llm(self) -> dict:
            return {"restarted": False, "reason": "рестарт выполняет лаунчер"}

    ctrl = _ui.LlmOutageController(_StubGateway())
    ctrl.llm_paused = True
    ctrl.modal_state = _ui.M_OUTAGE
    ctrl.modal_reason = f"Не удалось обеспечить LLM: {detail}"

    _clock = pygame.time.Clock()
    while True:
        for _event in pygame.event.get():
            if _event.type == pygame.QUIT:
                return "exit"
            if _event.type == pygame.KEYDOWN and _event.key == pygame.K_ESCAPE:
                return "exit"
        _action = _ui.draw_outage_modal(screen, ctrl)
        pygame.display.flip()
        if _action in ("restart", "exit"):
            return _action
        _clock.tick(30)


def _ensure_llm_running() -> Optional[subprocess.Popen]:
    # None = легальные исходы: сервер уже запущен (reuse-lock), exe/модель
    # не найдены (_LLM_DIAG заполнен). Потребители обязаны проверять is None.
    """Запускает llama-server.exe локально, если он ещё не запущен.

    ИНЦИДЕНТ 2026-08-30: спавн через канонический процессный лок
    acquire_llama_server_lock — health-проверка одна не отличает
    «сервер грузится» (порт занят) от «сервера нет»; дубль на порт =
    два процесса, VRAM-голод, 503 на NARRATIVE."""

    # Этап 5: migrated to Host broker SDK. ensure_llm handles lock + spawn + health.
    # Принцип Мастера: идентификация ≠ владение.
    from app.core.config import settings as _enigma_settings  # type: ignore
    from app.services.llm.runtime.client import ensure_llm

    # Ищем исполняемый файл llama-server
    _llm_exe = os.path.join(_ROOT, "Models LLM", "llama", "llama-server.exe")
    if not os.path.exists(_llm_exe):
        _llm_exe = os.path.join(_ROOT, "Models LLM", "llama", "main.exe")
    # Шаг 2.13 ТЗ Ориентир-1: exe_missing — тоже D61 («отказа без паузы
    # не существует»); тихий старт только при ENIGMA_ALLOW_NO_LLM=1.
    _allow_no_llm = os.environ.get("ENIGMA_ALLOW_NO_LLM") == "1"
    while not os.path.exists(_llm_exe):
        print("  ✗ llama-server.exe не найден. LLM не будет запущен.")
        # LOG-GATE-UI: показываем причину игроку на экране загрузки.
        _LLM_DIAG["reason"] = "exe_missing"
        _LLM_DIAG["detail"] = _llm_exe
        if _allow_no_llm:
            print("  ⚠ ENIGMA_ALLOW_NO_LLM=1 — легальный тихий старт без LLM")
            return None
        if _d61_refusal_modal(f"llama-server.exe не найден: {_llm_exe}") == "exit":
            print("  ✗ Выход по решению игрока: движок AI отсутствует (D61)")
            sys.exit(1)
        # «Перезапустить» = повторный поиск (игрок мог установить файл)

    # Берем путь к модели из настроек бэкенда
    _model_path = getattr(
        _enigma_settings,
        "llama_cpp_model_path",
        os.path.join(_ROOT, "Models LLM", "Lumimaid-v0.2-8B-Q4_K_M-imat.gguf"),
    )
    _file_exists = os.path.exists(_model_path)
    _file_size = os.path.getsize(_model_path) if _file_exists else 0
    print(f"  [DIAG_LAUNCH] Проверка модели: {_model_path} (exists={_file_exists}, size={_file_size} bytes)")
    if not _file_exists or _file_size < 1024 * 1024:  # Файл должен быть больше 1 МБ
        print(f"  ✗ Файл модели не найден или повреждён (размер < 1МБ): {_model_path}.")
        # LOG-GATE-UI: причина видна игроку; после экрана загрузки main()
        # сам откроет принудительный экран Настройки → LLM Модели.
        _LLM_DIAG["reason"] = "model_missing"
        _LLM_DIAG["detail"] = _model_path
        return None

    # Этап 5: ensure_llm через Host broker SDK (pinned lease для game session).
    # Брокер владеет spawn + lock + health + log. Launcher отпускает lease при выходе
    # (release_lease регистрируется ВНУТРИ SDK via atexit).
    _allow_no_llm = os.environ.get("ENIGMA_ALLOW_NO_LLM") == "1"
    while True:
        try:
            ensure_llm(label="game", pinned=True)
            print("  ✓ LLM сервер обеспечен через Host broker (pinned lease)")
            return None
        except Exception as e:
            print(f"  ✗ LLM недоступна: {e}")
            _LLM_DIAG["reason"] = "broker_error"
            _LLM_DIAG["detail"] = str(e)
            # Шаг 2.2 ТЗ Ориентир-1 (F7): тихий старт без LLM запрещён.
            # Единственный легальный тихий исход — ENIGMA_ALLOW_NO_LLM=1.
            if _allow_no_llm:
                print("  ⚠ ENIGMA_ALLOW_NO_LLM=1 — легальный тихий старт без LLM")
                return None
            # Доктрина D61: отказа без паузы не существует — модаль
            # «Перезапустить LLM» / «Выйти»; после «Перезапустить» — retry.
            if _d61_refusal_modal(str(e)) == "exit":
                print("  ✗ Выход по решению игрока: LLM недоступна (D61)")
                sys.exit(1)


def _record_backend_startup_failure(reason: str, detail: str, exit_code: int | None, log_path: str) -> None:
    _BACKEND_DIAG.update(
        ready=False,
        reason=reason,
        detail=detail,
        exit_code=exit_code,
        log_path=log_path,
    )
    try:
        with open(log_path, "a", encoding="utf-8") as log_file:
            log_file.write(f"\n[LAUNCHER] reason={reason}; exit_code={exit_code}; detail={detail}\n")
    except OSError as error:
        print(f"[LAUNCHER] Could not append startup diagnosis to log: {error}")
    print(f"\n  ✗ {detail}. Лог: {log_path}")


def _shutdown_owned_processes(*processes: Optional[subprocess.Popen]) -> None:
    """Stop only child processes represented by Popen handles owned by this launcher."""
    for process in processes:
        if process is None or process.poll() is not None:
            continue
        try:
            process.terminate()
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            try:
                process.kill()
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                print(f"[CLEANUP] Owned process {process.pid} did not stop after kill")
            except OSError as error:
                print(f"[CLEANUP] Could not kill owned process {process.pid}: {error}")
        except OSError as error:
            print(f"[CLEANUP] Could not stop owned process {process.pid}: {error}")


def _ensure_servers_running() -> tuple:
    """Запускает LLM и FastAPI, рисует экран загрузки и ждёт готовности обоих."""
    import urllib.request

    import pygame
    from app.core.config import settings as _enigma_settings  # type: ignore

    _api_host = _enigma_settings.api_host
    _api_port = _enigma_settings.api_port
    _llm_port = getattr(_enigma_settings, "llama_cpp_port", 8181)
    global _BACKEND_URL
    # 127.0.0.1, не localhost: config.py биндит api_host=127.0.0.1, а резолв
    # localhost на части машин (IPv6 ::1 -> IPv4 фолбэк) добавляет секунды
    # к КАЖДОМУ health-запросу — наблюдено замерами (refused за 4с вместо мс).
    # Единый хост с биндом — заодно честнее.
    _BACKEND_URL = f"http://127.0.0.1:{_api_port}"
    import os as _os_cfg  # AUDIT #13: LLM-вкладка читает тот же адрес

    _os_cfg.environ.setdefault("ENIGMA_BACKEND_URL", _BACKEND_URL)

    # ЕДИНАЯ шкала прогресса на весь _ensure_servers_running (окно уже создано
    # в main()). Раньше бар существовал только в цикле ожидания готовности и
    # стоял на нуле ~4-5с, пока zombie-kill + LLM health + backend spawn
    # выполнялись молча. Теперь: бар + статус одним вызовом, доли шкалы
    # подобраны из фактических таймингов лога.
    _status_screen = pygame.display.get_surface()
    _status_font = pygame.font.SysFont("Arial", 24)

    def _draw_progress(text: str, fraction: float) -> None:
        """Рисует окно загрузки: заголовок, статус этапа, бар (0..1).
        fraction может уточняться внутри этапа (LLM wait передаёт свой прогресс)."""
        if not _status_screen:
            return
        _status_screen.fill((20, 20, 20))
        _title = _status_font.render("Идёт загрузка мира...", True, (200, 200, 200))
        _status_screen.blit(_title, (50, 50))
        _status_screen.blit(_status_font.render(text, True, (150, 150, 150)), (50, 130))
        # Бар в том же стиле, что и цикл ожидания ниже (единый вид экрана)
        pygame.draw.rect(_status_screen, (50, 50, 50), (50, 100, 700, 20))
        _fill = int(700 * max(0.0, min(1.0, fraction)))
        if _fill > 0:
            pygame.draw.rect(_status_screen, (0, 120, 200), (50, 100, _fill, 20))
        # LOG-GATE-UI: живой диагноз «почему AI не работает» — виден игроку
        # весь прогон ожидания, логи не нужны.
        if _LLM_DIAG.get("reason"):
            _diag_y = 150
            _diag_text = "⚠ AI не запущен: " + _LLM_REASONS.get(_LLM_DIAG["reason"], _LLM_REASONS["unknown"])
            for _ln in _wrap_ru(_diag_text)[:4]:
                _status_screen.blit(_status_font.render(_ln, True, (255, 170, 60)), (50, _diag_y))
                _diag_y += 26
        pygame.display.flip()

    # Этап 1/5: проверка занятых портов через netstat — без завершения процессов.
    _draw_progress("Проверка фоновых процессов...", 0.10)

    # Этап 2/5: LLM health check (timeout=2) + Popen
    _draw_progress("Подготовка AI-модели...", 0.30)

    # 1. Запускаем LLM в фоне (Popen не блокирует поток)
    llm_proc = _ensure_llm_running()

    # Этап 3/5: спавн backend
    _draw_progress("Запуск игрового сервера...", 0.50)

    # 2. Проверяем — уже запущен ли Backend?
    backend_proc = None
    _backend_ok = False
    _backend_log_path = ""
    _BACKEND_DIAG.update(ready=False, reason="", detail="", exit_code=None, log_path="")
    # A backend is already available only when its health endpoint answers 200.
    try:
        with urllib.request.urlopen(f"{_BACKEND_URL}/api/health", timeout=0.5) as resp:
            if resp.status == 200:
                print("  ✓ Backend уже запущен")
                _backend_ok = True
                _BACKEND_DIAG["ready"] = True
    except Exception:
        pass

    if not _backend_ok:
        # A unique, exclusive file preserves every prior launch's output.
        _backend_log_dir = Path(_BACKEND_DIR) / "logs"
        _backend_log_dir.mkdir(parents=True, exist_ok=True)
        _backend_log_path = str(_backend_log_dir / f"cds_backend_launch_{uuid.uuid4().hex}.log")
        _BACKEND_DIAG["log_path"] = _backend_log_path
        _creation_flags = 0
        if sys.platform == "win32":
            _creation_flags = 0x08000000  # CREATE_NO_WINDOW

        _env = os.environ.copy()
        _env["PYTHONIOENCODING"] = "utf-8"
        _env["PYTHONUTF8"] = "1"
        # ROLLOUT-ON (S377 / architecture/flags.yaml): queue LLM_RESILIENCE_V1 default ON.
        # OFF rollback: explicit LLM_RESILIENCE_V1=0 in parent env is preserved.
        # Schema D: empty/absent -> ON; only explicit "0" -> OFF (cross-platform).
        if not _env.get("LLM_RESILIENCE_V1"):
            _env["LLM_RESILIENCE_V1"] = "1"

            # П.5 (вердикт Мастера 2026-12-20): оба контура сразу —
            # пара (ADR-O-384 Taboo: частичное включение = спираль голода).
            _env["DESIRES_ENABLED"] = "1"
            _env["ACTIVITY_LIFECYCLE_ENABLED"] = "1"

        with open(_backend_log_path, "x", encoding="utf-8") as _subprocess_log:
            backend_proc = subprocess.Popen(
                [
                    sys.executable,
                    "-m",
                    "uvicorn",
                    "app.main:app",
                    "--host",
                    _api_host,
                    "--port",
                    str(_api_port),
                ],
                cwd=_BACKEND_DIR,
                stdout=_subprocess_log,
                stderr=_subprocess_log,
                creationflags=_creation_flags,
                env=_env,
            )
        print(f"  ○ Запуск backend ({_BACKEND_URL})...")
        _dt("backend Popen issued")
        _backend_deadline = time.monotonic() + _BACKEND_STARTUP_TIMEOUT
    else:
        _backend_deadline = None

    # 3. Инициализируем экран загрузки
    screen = pygame.display.get_surface()
    if not screen:
        screen = pygame.display.set_mode((800, 600))
        pygame.display.set_caption("Загрузка Bloodloom...")

    # FIX-K12 (DEF-WARM): ждём РЕАЛЬНОЙ готовности LLM независимо от того,
    # кто заспавнил сервер. ИНЦИДЕНТ 2026-12-06: брокерский сервер считался
    # готовым сразу; запросы игры прилетали в модель, читающую 4.9 ГБ с
    # диска (--no-mmap) — каскад 30с-таймаутов, dm превышал лимит 35с.
    # llama-server держит /health=503 во время загрузки — по переходу на
    # 200 и ждём. Дедлайн fail-open: 900с, потом предупреждение и старт.
    _llm_ok = False
    _llm_deadline = time.monotonic() + 900
    _backend_failed = False

    # LLM can take minutes when VRAM is busy, so it remains independently
    # polled; backend startup has its own health deadline below.
    _attempt = 0
    while True:
        _attempt += 1
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                _shutdown_owned_processes(backend_proc, llm_proc)
                pygame.quit()
                sys.exit(0)

        # Общая шкала: ожидание готовности — последние 50% (0.50 → 1.0),
        # делённые между LLM и backend по факту их готовности
        _stage_fraction = 0.50
        if _llm_ok:
            _stage_fraction += 0.25
        if _backend_ok:
            _stage_fraction += 0.25
        # Внутри этапа — плавный подтProgress; после лимита — медленный ползунок
        # (ожидание LLM при занятой VRAM может длиться минуты — полоса живая,
        # но не «дозревает» до лжи о скором завершении)
        _attempt_frac = min(_attempt / _BACKEND_STARTUP_TIMEOUT, 5.0) * 0.20
        _status_text = "Ожидание AI-модели..." if not _llm_ok else "Ожидание Backend..."
        _draw_progress(_status_text, _stage_fraction + _attempt_frac * (0.5 if _llm_ok or _backend_ok else 1.0))

        if not _backend_ok and backend_proc is not None:
            _backend_exit_code = backend_proc.poll()
            if _backend_exit_code is not None:
                try:
                    _backend_output = Path(_backend_log_path).read_text(encoding="utf-8", errors="replace").lower()
                except OSError:
                    _backend_output = ""
                if any(
                    _marker in _backend_output
                    for _marker in (
                        "address already in use",
                        "error while binding",
                        "failed to bind",
                        "only one usage of each socket",
                        "eaddrinuse",
                        "10048",
                    )
                ):
                    _failure_reason = "port_conflict"
                    _failure_detail = f"Backend port conflict; process exited with code {_backend_exit_code}"
                else:
                    _failure_reason = "process_exited"
                    _failure_detail = f"Backend process exited with code {_backend_exit_code}"
                _record_backend_startup_failure(
                    _failure_reason,
                    _failure_detail,
                    _backend_exit_code,
                    _backend_log_path,
                )
                _backend_failed = True

        if llm_proc is not None and llm_proc.poll() is not None:
            print(f"\n  ✗ LLM процесс упал с кодом {llm_proc.returncode}.")
            # LOG-GATE-UI: классифицируем свежий вывод llama-server в понятную
            # игроку причину; ждать умерший процесс оставшиеся попытки смысла
            # нет — продолжаем без LLM (диагноз останется на экране загрузки).
            _reason, _detail = _llm_classify(_llm_read_new_output())
            _LLM_DIAG["reason"] = _reason
            _LLM_DIAG["detail"] = _detail or f"exit code {llm_proc.returncode}"
            llm_proc = None
            _llm_ok = True

        if _backend_failed:
            break

        # Опрос выживших: timeout=0.3 — живой localhost отвечает <100мс;
        # закрытый порт даёт ConnectionRefused мгновенно (не таймаут).
        # Прежние timeout=2 на каждый чек удлиняли цикл: 2 невыполненных
        # запроса = до 4с за проход при шаге кадра 1/30с.
        if not _backend_ok and backend_proc is not None:
            try:
                with urllib.request.urlopen(f"{_BACKEND_URL}/api/health", timeout=0.3) as resp:
                    if resp.status == 200:
                        _backend_ok = True
                        _BACKEND_DIAG["ready"] = True
                        print("\n  ✓ Backend готов к работе")
                        _dt("backend health OK")
            except Exception:
                pass

        if not _backend_ok and _backend_deadline is not None and time.monotonic() >= _backend_deadline:
            _failure_detail = f"Backend health endpoint did not return 200 within {_BACKEND_STARTUP_TIMEOUT} seconds"
            _record_backend_startup_failure(
                "health_timeout",
                _failure_detail,
                None,
                _backend_log_path,
            )
            _backend_failed = True

        # FIX-K12: ждём всех — и брокерских серверов тоже (см. инцидент выше).
        if not _llm_ok:
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{_llm_port}/health", timeout=0.3) as resp:
                    if resp.status == 200:
                        _llm_ok = True
                        print("\n  ✓ LLM готов к работе")
                        _dt("llm health OK")
            except Exception:
                pass
            if not _llm_ok and time.monotonic() >= _llm_deadline:
                print("\n  ! LLM не готова за 900с — продолжаем без ожидания (fail-open).")
                _LLM_DIAG["reason"] = _LLM_DIAG.get("reason") or "warmup_timeout"
                _LLM_DIAG["detail"] = "/health не вернул 200 за 900с (холодная загрузка или занятый порт)"
                _llm_ok = True

        if _backend_failed or (_backend_ok and _llm_ok):
            break

    # Report incomplete startup without converting a missing process into readiness.
    if not (_backend_ok and _llm_ok):
        _parts = []
        if not _backend_ok:
            if backend_proc is None:
                _backend_state = "не запущен"
            elif backend_proc.poll() is not None:
                _backend_state = "упал"
            else:
                _backend_state = "жив"
            _parts.append(f"Backend не отвечает (процесс {_backend_state})")
        if not _llm_ok:
            _parts.append("LLM не отвечает (процесс " + ("упал" if llm_proc is None else "жив") + ")")
        print(f"\n  ⚠ Выход ожидания: {'; '.join(_parts)}")

    # LOG-GATE-UI: финальная карточка с причиной («AI не запущен — потому
    # что…»). Для model_missing не показываем: сразу после возврата main()
    # сам откроет принудительный экран Настройки → LLM Модели.
    if _LLM_DIAG.get("reason") and _LLM_DIAG["reason"] != "model_missing":
        _draw_llm_diag_screen()

    _dt(f"wait loop done (backend_ok={_backend_ok}, llm_ok={_llm_ok})")
    return backend_proc, llm_proc


def _launch_chronicle_editor() -> None:
    """Shift+F7 (вердикт владельца): хроника — авторский инструмент, из
    видимого списка меню пункт убран; вход — скрытая клавиша. Прецедент
    _launch_editor: блокирующий запуск, управление возвращается в меню."""
    from chronicle_editor.chronicle_app import ChronicleEditorApp

    ChronicleEditorApp().run()


def _launch_editor() -> None:
    """Запускает редактор карт и возвращает управление после его закрытия"""
    from map_editor.editor_core import EditorCore

    editor = EditorCore(WINDOW_WIDTH, WINDOW_HEIGHT)
    editor.run()
    # EditorCore больше не вызывает pygame.quit()/sys.exit() — управление возвращается сюда


def _init_menu_display():
    """Пересоздаёт поверхность и меню при старте и после выхода из подсистем"""
    from display_manager import create_window

    screen = create_window()
    pygame.display.set_caption("Bloodloom")
    clock = pygame.time.Clock()
    menu = GameMenu(screen, clock)
    return screen, clock, menu


def _kill_zombies():
    """Диагностика конфликтов портов перед стартом (Устав §19, Этап 0).

    Функция больше НЕ убивает процессы. Убийство по порту/имени без
    доказанного владения — нарушение §19 (LAW OF SINGULAR LLM RUNTIME AUTHORITY).
    Идентификация процесса (имя/cmdline) ≠ владение процессом.

    Чужой процесс на порту — сообщить о конфликте, не трогать.
    Ownership-aware остановка — будущий Host/Broker (Этап 3+).
    """
    import subprocess

    from app.core.config import settings as _enigma_settings

    _no_window = 0x08000000 if sys.platform == "win32" else 0  # CREATE_NO_WINDOW
    for port in [_enigma_settings.api_port, getattr(_enigma_settings, "llama_cpp_port", 8181)]:
        try:
            res = subprocess.run(
                f"netstat -ano | findstr :{port}",
                shell=True,
                capture_output=True,
                text=True,
                creationflags=_no_window,
            )
            for line in res.stdout.splitlines():
                parts = line.split()
                if len(parts) > 4 and parts[-2] == "LISTENING":
                    pid = parts[-1]
                    print(
                        f"  ⚠ Порт {port} занят PID {pid}. "
                        f"Автоматическое убийство отключено (Устав §19). "
                        f"Если это конфликт — остановите процесс вручную."
                    )
        except Exception:
            pass


def _wait_backend_ready(max_attempts: int = 5, timeout: float = 2.0) -> bool:
    """Быстрая проверка живости backend перед сбросом/инициализацией мира.
    НЕ запускает процесс (это делает _ensure_servers_running один раз при старте) —
    лишь подтверждает HTTP-готовность. Молчит при успехе с первой попытки:
    визуально в логе не должно быть 'второго ожидания'."""
    import time as _t
    import urllib.request

    for _attempt in range(max_attempts):
        try:
            with urllib.request.urlopen(f"{_BACKEND_URL}/api/health", timeout=timeout) as _hr:
                if _hr.status == 200:
                    if _attempt > 0:
                        print(f"\n  ✓ Backend готов (попытка {_attempt + 1})")
                    return True
        except Exception:
            pass
        print(".", end="", flush=True)
        _t.sleep(1)
    print()
    return False


_T0 = None


def _dt(msg: str) -> None:
    """Диагностическая метка elapsed от старта main(): раскладка секунд запуска.
    Пишет в ОТДЕЛЬНЫЙ startup_timing.log: cds_backend.log непригоден —
    CDS-инициализация ниже по main() перезаписывает его режимом "w" и
    стирает все метки, записанные до неё (наблюдено: пустой Select-String)."""
    import time as _t

    global _T0
    if _T0 is None:
        _T0 = _t.monotonic()
    try:
        _log = Path(_BACKEND_DIR) / "logs" / "startup_timing.log"
        _log.parent.mkdir(parents=True, exist_ok=True)
        with open(_log, "a", encoding="utf-8") as _f:
            _f.write(f"[TIMING] +{_t.monotonic() - _T0:6.2f}с  {msg}\n")
    except Exception:
        pass  # диагностика не должна ронять запуск


def _kill_ports(*ports: int) -> list[int]:
    """Убивает процессы, занимающие указанные порты. Возвращает список убитых PID."""
    killed: list[int] = []
    try:
        import subprocess

        out = subprocess.run(
            [
                "powershell",
                "-NoProfile",
                "-Command",
                f"Get-NetTCPConnection -LocalPort {','.join(map(str, ports))} -ErrorAction SilentlyContinue | "
                "Select-Object -ExpandProperty OwningProcess -Unique",
            ],
            capture_output=True,
            text=True,
            timeout=10,
        )
        for line in out.stdout.splitlines():
            pid_str = line.strip()
            if not pid_str.isdigit():
                continue
            pid = int(pid_str)
            if pid in (0, os.getpid()):
                continue
            try:
                os.kill(pid, 9)
                killed.append(pid)
            except Exception:
                pass
    except Exception as _e:
        print(f"  ⚠ Port cleanup failed: {_e}")
    return killed


def main() -> None:
    # Авто-убийство портов при старте (исполнение обещания о портах).
    _killed = _kill_ports(8000, 8181, 8182)
    if _killed:
        print(f"  ✓ Убиты старые процессы на портах 8000/8181/8182: PIDs {_killed}")
    """Главная функция — запускает backend, инициализирует pygame, запускает цикл меню"""
    # Окно загрузки — ПЕРВОЕ действие main(): игрок видит отклик мгновенно,
    # пока идёт тяжёлая подготовка (zombie-kill ~1с, LLM health timeout ~2с,
    # backend spawn ~2с). Раньше окно создавалось внутри
    # _ensure_servers_running ПОСЛЕ обоих Popen — 4-5 сек без окна = «завис».
    # _ensure_servers_running подхватит эту поверхность через get_surface().
    print("=== Pygame Init ===")
    pygame.init()
    _boot_screen = pygame.display.set_mode((800, 600))
    pygame.display.set_caption("Загрузка Bloodloom...")
    _boot_screen.fill((20, 20, 20))
    _boot_font = pygame.font.SysFont("Arial", 24)
    _boot_text = _boot_font.render("Идёт загрузка мира...", True, (200, 200, 200))
    _boot_screen.blit(_boot_text, (50, 50))
    pygame.display.flip()

    print("\n=== Enigma Startup ===")
    _dt("main() start")
    _kill_zombies()
    _dt("zombie-kill done")

    backend_proc, llm_proc = _ensure_servers_running()
    if not _BACKEND_DIAG["ready"]:
        _detail = _BACKEND_DIAG["detail"] or "Backend health check did not succeed"
        print(f"\n[STARTUP_ABORT] {_detail}")
        if _BACKEND_DIAG["log_path"]:
            print(f"[STARTUP_ABORT] Backend log: {_BACKEND_DIAG['log_path']}")
        _shutdown_owned_processes(backend_proc, llm_proc)
        try:
            from app.services.llm.runtime.client import release_lease

            release_lease()
        except Exception as _cleanup_error:
            print(f"[STARTUP_ABORT] Could not release LLM lease: {_cleanup_error}")
        pygame.quit()
        raise SystemExit(1)
    _dt("servers ready")

    # Проверка наличия модели LLM перед стартом меню
    import importlib
    from pathlib import Path

    _enigma_settings = importlib.import_module("app.core.config").settings
    if not Path(_enigma_settings.llama_cpp_model_path).exists():
        print("  ⚠ Файл модели не найден! Открытие экрана скачивания...")
        screen, clock, menu = _init_menu_display()
        settings_screen = SettingsScreen(screen, clock)
        settings_screen.run(initial_tab="llm")
        # После закрытия настроек — продолжаем работу (бэкенд уже запущен)

    screen, clock, menu = _init_menu_display()
    _dt("menu display created — START-TO-MENU TOTAL")

    # --- CDS: Causal Diagnostic System ---
    _observer = None
    _cds_log_path = None
    try:
        _logs_dir = Path(_BACKEND_DIR) / "logs"
        _logs_dir.mkdir(parents=True, exist_ok=True)
        _cds_log_path = _logs_dir / "cds_backend.log"
        # Очищаем лог при старте новой сессии
        with open(_cds_log_path, "w", encoding="utf-8") as f:
            f.write(f"=== ENIGMA SESSION STARTED {datetime.now()} ===\n")

        _cds_handler = logging.FileHandler(str(_cds_log_path), encoding="utf-8")
        _cds_handler.setLevel(logging.DEBUG)
        _cds_handler.setFormatter(logging.Formatter("%(asctime)s %(name)s %(levelname)s: %(message)s"))

        _root_logger = logging.getLogger()
        _root_logger.setLevel(logging.INFO)

        _root_logger.addHandler(_cds_handler)

        from diagnostics.causal_observer import CausalObserver

        _observer = CausalObserver(log_path=str(_cds_log_path))
        _observer.start()
    except Exception as _cds_err:
        print(f"[CDS] Не удалось запустить наблюдатель (игра продолжится): {_cds_err}")
    _dt("CDS observer init done")

    try:
        while True:
            action = menu.run()

            if action == MenuAction.EDITOR:
                _launch_editor()
                # После выхода из редактора — пересоздаём поверхность и возвращаемся в меню
                screen, clock, menu = _init_menu_display()

            elif action == MenuAction.CHRONICLE_EDITOR:
                _launch_chronicle_editor()
                screen, clock, menu = _init_menu_display()

            elif action == MenuAction.NEW_GAME:
                screen = pygame.display.get_surface()
                select_screen = CampaignSelectScreen(screen, clock)
                selected_folder = select_screen.run()
                if selected_folder is not None:
                    screen = pygame.display.get_surface()
                    char_screen = CharacterSelectScreen(screen, clock, selected_folder)
                    selected_data = char_screen.run()
                    if selected_data is not None:
                        # ADR-O-146: New Game = сброс runtime мира через шлюз.
                        # Быстрая страховка живости (не запуск!): backend поднят
                        # в _ensure_servers_running; здесь ловим только падение
                        # за время, пока игрок был в меню. Тишина = успех.
                        _backend_ok = _wait_backend_ready(5)
                        print(f"  [DIAG_LAUNCH] Backend OK: {_backend_ok}", flush=True)

                        _reset_ok = False
                        if _backend_ok:
                            import os as _os

                            _os.environ.setdefault("ENIGMA_BACKEND_URL", _BACKEND_URL)
                            try:
                                from api_client import create_game_gateway

                                _gateway, _ = create_game_gateway(base_url=_BACKEND_URL)

                                _result = _gateway.new_game(
                                    campaign_id=selected_folder,
                                    continuity_mode=selected_data.get("continuity_mode", "isolated"),
                                    source_campaign_id=selected_folder,  # MVP: source = self
                                )
                                if not isinstance(_result, dict):
                                    raise RuntimeError(f"Gateway returned non-dict: {_result}")
                                _reset_ok = bool(_result.get("reset"))
                                if _reset_ok:
                                    print(f"  ✓ Runtime сброшен для '{selected_folder}'")
                                else:
                                    print(f"  ⚠ New game reset failed: {_result.get('error', 'Unknown')}")
                            except Exception as e:
                                print(f"  ⚠ Gateway initialization failed: {e}")
                        else:
                            print(f"  ⚠ Backend не отвечает {_BACKEND_STARTUP_TIMEOUT}с, сброс пропущен")

                        # Запускаем игру только если сброс мира прошёл успешно
                        if _reset_ok:
                            screen = pygame.display.get_surface()
                            game_screen = GameScreen(screen, clock)
                            game_result = game_screen.run(selected_folder, selected_data["character_id"])
                            # Обработка паузы (ESC открывает настройки, затем продолжаем)
                            while game_result == "PAUSE":
                                screen = pygame.display.get_surface()
                                settings_screen = SettingsScreen(screen, clock)
                                settings_screen.run(initial_tab="graphics")
                                # Пересоздаём поверхность и продолжаем игру
                                screen = pygame.display.get_surface()
                                game_screen = GameScreen(screen, clock)
                                game_result = game_screen.run(selected_folder, selected_data["character_id"])
                                print(f"[DIAG_PAUSE] resume result={game_result!r}")
                        else:
                            print("  ✖ Запуск игры отменён из-за ошибки сброса мира.")
                # Возвращаемся в меню — пересоздаём поверхность и меню
                screen, clock, menu = _init_menu_display()

            elif action == MenuAction.CONTINUE:
                # ADR-O-146: Continue = загрузка существующего сохранения (без сброса)
                screen = pygame.display.get_surface()
                select_screen = CampaignSelectScreen(screen, clock)
                selected_folder = select_screen.run()
                # БАГ-4 (S292): защита в глубину — завершённая кампания не грузится.
                # UI-грейтинг — в CampaignSelectScreen (серые finished); этот гард —
                # страховка, если грейтинг не сработал/обойдён.
                if selected_folder is not None:
                    import time as _time_g
                    import urllib.request as _ur_fin

                    _gate_ready = False
                    for _attempt_g in range(6):
                        try:
                            with _ur_fin.urlopen(f"{_BACKEND_URL}/api/health", timeout=1) as _hg:
                                if getattr(_hg, "status", 200) == 200:
                                    _gate_ready = True
                                    break
                        except Exception:
                            _time_g.sleep(0.5)
                    if _gate_ready:
                        try:
                            with _ur_fin.urlopen(f"{_BACKEND_URL}/api/game/status/{selected_folder}", timeout=3) as _st:
                                import json as _json

                                if _json.loads(_st.read().decode()).get("finished"):
                                    print("  ✔ Кампания завершена — продолжение недоступно (начните новую игру).")
                                    selected_folder = None
                        except Exception as _st_err:
                            print(f"  [CONTINUE_GATE] status check skipped: {_st_err}")
                    else:
                        print("  [CONTINUE_GATE] backend не готов — гейт пропущен (fail-open)")
                if selected_folder is not None:
                    screen = pygame.display.get_surface()
                    char_screen = CharacterSelectScreen(screen, clock, selected_folder)
                    selected_data = char_screen.run()
                    if selected_data is not None:
                        # NEW-MVP-002 FIX: Ждём готовности backend и инициализируем кампанию (без сброса).
                        import time as _time
                        import urllib.request as _ur

                        _backend_ok = False
                        for _attempt in range(10):
                            try:
                                with _ur.urlopen(f"{_BACKEND_URL}/api/health", timeout=2) as _hr:
                                    if _hr.status == 200:
                                        _backend_ok = True
                                        break
                            except Exception:
                                _time.sleep(0.5)

                        if _backend_ok:
                            import os as _os

                            _os.environ.setdefault("ENIGMA_BACKEND_URL", _BACKEND_URL)
                            # M16 (вердикт Мастера): Continue = true resume БЕЗ
                            # new_game. Вызов new_game(continuous) делал полный
                            # reset_campaign — стирал campaign_meta.json
                            # (current_location) и телепортировал игрока на
                            # стартовую локацию. Сцены поднимаются из SQLite
                            # в create_player_session → ensure_scene_initialized,
                            # локация резолвится из metadata (Esc-фикс).

                        screen = pygame.display.get_surface()
                        game_screen = GameScreen(screen, clock)
                        # M21 FIX: return-значение выбрасывалось — Esc (PAUSE)
                        # из Continue падал в главное меню. Паритет с NEW GAME:
                        # ловим "PAUSE" и крутим ту же петлю настроек.
                        game_result = game_screen.run(selected_folder, selected_data["character_id"])
                        while game_result == "PAUSE":
                            screen = pygame.display.get_surface()
                            settings_screen = SettingsScreen(screen, clock)
                            settings_screen.run(initial_tab="graphics")
                            screen = pygame.display.get_surface()
                            game_screen = GameScreen(screen, clock)
                            game_result = game_screen.run(selected_folder, selected_data["character_id"])
                            print(f"[DIAG_PAUSE] resume result={game_result!r}")
                # Возвращаемся в меню — пересоздаём поверхность и меню
                screen, clock, menu = _init_menu_display()

            elif action == MenuAction.SETTINGS:
                settings_screen = SettingsScreen(screen, clock)
                settings_screen.run()
                # Возвращаемся в меню — пересоздаём поверхность и меню
                screen, clock, menu = _init_menu_display()

            elif action == MenuAction.EXIT:
                break

    finally:
        # CDS: Сбрасываем буфер логов на диск перед чтением
        logging.shutdown()

        # CDS: записываем отчёт при любом завершении (EXIT, исключение, крэш)
        if _observer is not None:
            try:
                _observer.stop()
                _observer.export("reports/LAST_SESSION.md")
            except Exception as _cds_err:
                print(f"[CDS] Ошибка экспорта: {_cds_err}")

        pass  # лог-файл не используется

    pygame.quit()

    # Stop only child processes represented by launcher-owned Popen handles.
    print("\n[CLEANUP] Завершение процессов backend и LLM...")
    _shutdown_owned_processes(backend_proc, llm_proc)

    # Этап 5: release LLM lease before hard exit (os._exit bypasses atexit).
    try:
        from app.services.llm.runtime.client import release_lease

        release_lease()
    except Exception:
        pass
    # Принудительно убиваем процесс игры, чтобы не было зомби (Фикс PyInstaller/Windows)
    import os

    os._exit(0)


if __name__ == "__main__":
    main()
