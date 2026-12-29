# path: tools/llm_reaper.py
# Назначение: Ф-хвост (просьба Мастера 2026-12-29): чистка llama-server
#   «сирот» и неиспользуемых «работяг» — источник накопления RAM на ПК
#   (прецедент 2026-12-29: сирота 5 часов / 573 МБ без прослушиваемого
#   порта рядом с рабочим). Классификация:
#   - РАБОТЯГА: llama-server, слушающий порт llama-server (:8181) — активный
#     инстанс, к которому идёт трафик;
#   - СИРОТА: llama-server, НЕ слушающий порт (родитель-брокер умер, процесс
#     остался) — убивается всегда;
#   - НЕИСПОЛЬЗУЕМЫЙ РАБОТЯГА: слушает порт, но брокер сообщает 0 активных
#     lease (никто не держит; по замыслу сервер «горячий» навсегда — потому
#     уборка только с явным --kill-idle);
#   Также чистит осиротевших uvicorn-брокеров (порт 8182 не слушают, но
#   процесс жив — редкий случай, убирается тем же правилом).
# Зависимости: psutil (есть в проекте), urllib, argparse, stdlib.
# Основные сущности: classify(), main(). Запуск из корня репо:
#   python tools/llm_reaper.py            → отчёт (ничего не убивает)
#   python tools/llm_reaper.py --clean    → убить сирот
#   python tools/llm_reaper.py --clean --kill-idle → убить и неиспользуемых работяг
# Лимит: трогает ТОЛЬКО процессы с именем llama-server/uvicorn из каталога
#   проекта (Models LLM/llama, app.services.llm.runtime.host) — чужие не трогаем.

import argparse
import json
import sys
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
_MARKER = ("llama-server", "llama_cpp_server")


def _port_listeners(port: int) -> set[int]:
    """PID-множество процессов, СЛУШАЮЩИХ порт."""
    out = set()
    for c in psutil.net_connections(kind="tcp"):
        if c.laddr and c.laddr.port == port and c.status == psutil.CONN_LISTEN and c.pid:
            out.add(c.pid)
    return out


def _is_ours(p: psutil.Process) -> bool:
    """Процесс — наш llama-server/брокер (путь/командная строка из проекта)."""
    try:
        needle = str(REPO_ROOT).lower()
        exe = (p.exe() or "").lower()
        if exe and needle in exe:
            return True
        cmd = " ".join(p.cmdline() or []).lower()
        return (needle in cmd) and any(
            m in cmd for m in ("llama-server", "llm.runtime.host", "uvicorn")
        )
    except (psutil.NoSuchProcess, psutil.AccessDenied):
        return False


def _broker_active_leases() -> tuple[int, str]:
    """(активных lease, llama_status) из брокера; (-1, '') = брокер мёртв."""
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(f"http://127.0.0.1:{HOST_PORT}/status", timeout=3) as r:
            data = json.loads(r.read().decode("utf-8"))
        now = __import__("time").time()
        alive = [ls for ls in data.get("leases", []) if float(ls.get("expires_at", 0)) > now]
        return len(alive), ("ready" if data.get("llama_ready") else "not_ready")
    except Exception:
        return -1, ""


def main() -> int:
    ap = argparse.ArgumentParser(description="Чистка llama-сирот и неиспользуемых работяг")
    ap.add_argument("--clean", action="store_true", help="убить сирот (и неиспользуемых при --kill-idle)")
    ap.add_argument("--kill-idle", action="store_true", help="убить также работягу без активных lease")
    ap.add_argument("--watch", type=int, default=0, metavar="MIN",
                    help="невидимый страж: проверка сирот каждые MIN минут (автозапуск HKCU Run)")
    ns = ap.parse_args()

    while True:
        _sweep(ns)
        if ns.watch <= 0:
            return 0
        # Невидимый страж: pythonw без окна; тихий сон между проходами.
        __import__("time").sleep(ns.watch * 60)


def _sweep(ns: argparse.Namespace) -> None:

    llama_pids = _port_listeners(LLAMA_PORT)
    host_pids = _port_listeners(HOST_PORT)
    leases, llama_status = _broker_active_leases()
    report: list[str] = []
    to_kill: list[psutil.Process] = []

    for p in psutil.process_iter(attrs=["name"]):
        try:
            if p.info["name"] and "llama" not in str(p.info["name"]).lower():
                continue
            if not _is_ours(p):
                continue  # чужой процесс — не трогаем
            if p.pid in llama_pids:
                # Работяг: слушает порт. Активен ли?
                if leases > 0 or llama_status == "ready":
                    report.append(f"РАБОТЯГА pid={p.pid}: слушает :{LLAMA_PORT}, lease={leases} — оставлен")
                elif ns.kill_idle and ns.clean:
                    to_kill.append(p)
                    report.append(f"НЕИСПОЛЬЗУЕМЫЙ РАБОТЯГА pid={p.pid}: слушает :{LLAMA_PORT}, lease=0 — УБИТ (--kill-idle)")
                else:
                    report.append(
                        f"НЕИСПОЛЬЗУЕМЫЙ РАБОТЯГА pid={p.pid}: слушает :{LLAMA_PORT}, lease=0 — оставлен "
                        "(горячий инстанс; чистка: --clean --kill-idle)"
                    )
            else:
                to_kill.append(p)
                rss = p.memory_info().rss / (1 << 20)
                report.append(f"СИРОТА pid={p.pid}: llama-server без прослушиваемого порта, {rss:.0f} МБ — УБИТ")
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue

    # Осиротевшие брокеры (uvicorn host не слушает порт) — по тому же правилу.
    for p in psutil.process_iter(attrs=["name", "cmdline"]):
        try:
            cmd = " ".join(p.cmdline() or []).lower()
            if "llm.runtime.host" not in cmd or p.pid in host_pids:
                continue
            if not _is_ours(p):
                continue
            to_kill.append(p)
            report.append(f"СИРОТА-БРОКЕР pid={p.pid}: host-процесс без порта :{HOST_PORT} — УБИТ")
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue

    print(f"[LLM-REAPER] брокер: lease={leases}, llama={llama_status or 'мёртв'}")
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
        print(f"[LLM-REAPER] убито: {killed}")
    elif to_kill:
        print(f"[LLM-REAPER] к чистке: {len(to_kill)} (запусти с --clean)")

    return 0


if __name__ == "__main__":
    sys.exit(main())
