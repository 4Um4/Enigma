# path: tools/llm_reaper.py
# Назначение: Ф-хвост (просьба Мастера 2026-12-29) + ужесточение 2026-12-30:
#   чистка llama-server «сирот» и простаивающих «работяг» — источник накопления
#   RAM на ПК (прецедент 2026-12-29: сирота 5 ч / 573 МБ; прецедент 2026-12-30:
#   работяг 7.5 ГБ висел часами без единого lease — старая классификация
#   считала «активным» сервер в состоянии ready, из-за чего --kill-idle
#   не срабатывал никогда; готовность ≠ активность).
#   Классификация:
#   - РАБОТЯГА: llama-server, слушающий :8181, при живых lease — оставляем.
#   - ПРОСТАИВАЮЩИЙ РАБОТЯГА: слушает :8181, lease=0. Убивается при
#     --kill-idle (разово) или в watch-режиме после --idle-kill подряд
#     простых проверок (по умолчанию 2 = ~1 ч тишины при watch 30).
#     Брокер (:8182) не трогаем — мелкий, умеет пересобирать рабочую точку.
#   - СИРОТА: llama-server без прослушиваемого порта — убивается всегда.
#   - СИРОТА-БРОКЕР: uvicorn-хост без порта — убивается.
# Зависимости: psutil, urllib, argparse, stdlib.
# Основные сущности: _broker_active_leases, _sweep, main.
# Запуск из корня репо:
#   python tools/llm_reaper.py                                  # отчёт
#   python tools/llm_reaper.py --clean                          # убить сирот
#   python tools/llm_reaper.py --clean --kill-idle              # + простаивающих работяг
#   pythonw tools/llm_reaper.py --watch 30 --clean --idle-kill 2  # страж (HKCU Run)

import argparse
import json
import sys
import time
import urllib.request
from pathlib import Path

try:
    import psutil
except ImportError:
    print("[LLM-REAPER] FAIL: psutil недоступен (pip install psutil)")
    sys.exit(2)

REPO_ROOT = Path(__file__).resolve().parents[1]
LLAMA_PORT = 8181
HOST_PORT = 8182

# Счётчик подряд-простоя по pid работяг: pid -> число «пустых» проверок.
# Живёт только в watch-цикле (перезапуск стража сбрасывает — не страшно).
_IDLE_STREAK: dict[int, int] = {}


def _port_listeners(port: int) -> set[int]:
    """Множество PID, слушающих TCP-порт."""
    out: set[int] = set()
    for c in psutil.net_connections(kind="tcp"):
        if c.laddr and c.laddr.port == port and c.status == psutil.CONN_LISTEN and c.pid:
            out.add(c.pid)
    return out


def _is_ours(p: psutil.Process) -> bool:
    """Процесс принадлежит проекту (путь/командная строка из репо)."""
    try:
        needle = str(REPO_ROOT).lower()
        exe = (p.exe() or "").lower()
        if exe and needle in exe:
            return True
        cmd = " ".join(p.cmdline() or []).lower()
        return needle in cmd and ("llama" in cmd or "llm.runtime.host" in cmd or "uvicorn" in cmd)
    except (psutil.NoSuchProcess, psutil.AccessDenied):
        return False


def _broker_active_leases() -> tuple[int, str]:
    """(живых lease, статус llama) из брокера; (-1, '') — брокер мёртв."""
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(f"http://127.0.0.1:{HOST_PORT}/status", timeout=3) as r:
            data = json.loads(r.read().decode("utf-8"))
        now = time.time()
        alive = [ls for ls in data.get("leases", []) if float(ls.get("expires_at", 0)) > now]
        return len(alive), ("ready" if data.get("llama_ready") else "not_ready")
    except Exception:
        return -1, ""


def main() -> int:
    ap = argparse.ArgumentParser(description="Чистка llama-сирот и простаивающих работяг")
    ap.add_argument("--clean", action="store_true", help="убивать найденных кандидатов")
    ap.add_argument("--kill-idle", action="store_true", help="убивать простаивающих работяг (lease=0) сразу")
    ap.add_argument(
        "--idle-kill",
        type=int,
        default=0,
        metavar="N",
        help="watch-режим: гасить работягу после N подряд простых проверок (0 = никогда)",
    )
    ap.add_argument("--watch", type=int, default=0, metavar="MIN", help="страж: проверка каждые MIN минут")
    ns = ap.parse_args()

    while True:
        _sweep(ns)
        if ns.watch <= 0:
            return 0
        time.sleep(ns.watch * 60)


def _should_kill_idle(ns: argparse.Namespace, pid: int) -> bool:
    """Решение о гашении простаивающего работяги: разово (--kill-idle)
    либо накопленным простоем в watch-режиме (--idle-kill N)."""
    if ns.kill_idle:
        return True
    if ns.watch > 0 and ns.idle_kill > 0:
        _IDLE_STREAK[pid] = _IDLE_STREAK.get(pid, 0) + 1
        return _IDLE_STREAK[pid] >= ns.idle_kill
    return False


def _sweep(ns: argparse.Namespace) -> int:
    llama_pids = _port_listeners(LLAMA_PORT)
    host_pids = _port_listeners(HOST_PORT)
    leases, llama_status = _broker_active_leases()
    report: list[str] = []
    to_kill: list[psutil.Process] = []

    # Чужие/мёртвые pid вычищаем из счётчика простоя.
    for pid in list(_IDLE_STREAK):
        if pid not in llama_pids:
            del _IDLE_STREAK[pid]

    for p in psutil.process_iter(attrs=["name", "exe", "cmdline"]):
        try:
            name = str(p.info.get("name") or "")
            if "llama" not in name.lower():
                continue
            if not _is_ours(p):
                continue  # чужой процесс не трогаем
            if p.pid in llama_pids:
                if leases > 0:
                    _IDLE_STREAK.pop(p.pid, None)
                    report.append(f"РАБОТЯГА pid={p.pid}: слушает :{LLAMA_PORT}, lease={leases} — оставлен")
                elif _should_kill_idle(ns, p.pid):
                    waited = _IDLE_STREAK.get(p.pid, 0)
                    to_kill.append(p)
                    suffix = f" (простой {waited} проверок)" if not ns.kill_idle else ""
                    report.append(f"ПРОСТОЙ РАБОТЯГИ pid={p.pid}: lease=0{suffix} — УБИТ")
                else:
                    _IDLE_STREAK.setdefault(p.pid, 0)
                    left = max(0, ns.idle_kill - _IDLE_STREAK.get(p.pid, 0)) if ns.idle_kill else 0
                    tail = f", до гашения {left} пров." if ns.watch and ns.idle_kill else "(горячий; --kill-idle для гашения)"
                    report.append(f"ПРОСТОЙ РАБОТЯГИ pid={p.pid}: lease=0, llama={llama_status} — оставлен {tail}")
            else:
                to_kill.append(p)
                rss = p.memory_info().rss / (1 << 20)
                report.append(f"СИРОТА pid={p.pid}: llama без порта, {rss:.0f} МБ — УБИТ")
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue

    # Осиротевший брокер: uvicorn-хост без порта.
    for p in psutil.process_iter(attrs=["cmdline"]):
        try:
            cmd = " ".join(p.info.get("cmdline") or []).lower()
            if "llm.runtime.host" not in cmd or p.pid in host_pids:
                continue
            if not _is_ours(p):
                continue
            to_kill.append(p)
            report.append(f"СИРОТА-БРОКЕР pid={p.pid}: host без порта :{HOST_PORT} — УБИТ")
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue

    print(f"[{time.strftime('%H:%M:%S')}] [LLM-REAPER] lease={leases} llama={llama_status or 'мёртв'}")
    for line in report:
        print("  " + line)
    if not report:
        print("  llama-процессов проекта не найдено")

    if ns.clean and to_kill:
        killed = 0
        for p in to_kill:
            try:
                p.kill()
                p.wait(timeout=5)
                killed += 1
            except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.TimeoutExpired) as e:
                print(f"  (не убит pid={p.pid}: {e})")
        if killed:
            print(f"[LLM-REAPER] убито: {killed}")
    elif to_kill:
        print(f"[LLM-REAPER] к чистке: {len(to_kill)} (запуск с --clean)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
