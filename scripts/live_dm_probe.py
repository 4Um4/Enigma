# -*- coding: utf-8 -*-
"""Live-DM replay: прогон реальных DM-инпутов через кандидат-модель.

path: scripts/live_dm_probe.py
Назначение: реплей production DM-вызовов на кандидат-модели (Live-DM протокол).
Зависимости: стандартная библиотека.
Основные сущности: main, load_dm_calls, call_model.

Production-схема вызова (dm_agent -> llama_cpp_provider):
- messages = [system: backend/prompts/dm_system.txt, user: лог *.prompts.txt]
- /v1/chat/completions, temperature 0.9, top_p 0.9, top_k 40, min_p 0.1,
  repeat_penalty 1.12, max_tokens 220 (dm_max_tokens)
- seed детерминирован от текста промпта (в production — KernelRNG(salt=prompt))
"""

from __future__ import annotations

import argparse
import ast
import hashlib
import json
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def md5_seed(text: str) -> int:
    """Детерминированный seed из текста промпта (повторяемость реплея)."""
    return int(hashlib.md5(text.encode("utf-8")).hexdigest()[:8], 16) % (2**31 - 1)


def load_dm_calls(prompts_txt: Path) -> list[str]:
    """Тексты agent=dm из лога *.prompts.txt (repr-строки с \n-эскейпами)."""
    calls: list[str] = []
    current_agent = ""
    for raw in prompts_txt.read_text(encoding="utf-8").splitlines():
        if raw.startswith("agent="):
            current_agent = raw[len("agent="):].strip()
        elif raw.startswith("prompt=") and current_agent == "dm":
            calls.append(ast.literal_eval(raw[len("prompt="):].strip()))
    return calls


def call_model(user_prompt: str, system_prompt: str, port: int, no_thinking: bool = False) -> str:
    """Один вызов /v1/chat/completions (та же схема, что production DM-путь)."""
    payload = {
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        "max_tokens": 220,
        "stream": False,
        "temperature": 0.9,
        "top_p": 0.9,
        "top_k": 40,
        "min_p": 0.1,
        "repeat_penalty": 1.12,
        "n_keep": 800,
        "seed": md5_seed(user_prompt),
    }
    if no_thinking:
        payload["chat_template_kwargs"] = {"enable_thinking": False}
    req = urllib.request.Request(
        f"http://127.0.0.1:{port}/v1/chat/completions",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=300) as resp:
            body = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        hint = ""
        try:
            hint = exc.read().decode("utf-8", "replace")[:600]
        except Exception:
            pass
        raise RuntimeError("HTTP " + str(exc.code) + ": " + hint) from exc
    return str(body["choices"][0]["message"]["content"])


SRV_LOG = ROOT / "lab" / "probe_artifacts" / "live_dm_replay" / "_llama_server.log"


def srv_log_tail(n: int = 15) -> str:
    """Хвост лога llama-server — для диагностики падений."""
    try:
        lines = SRV_LOG.read_text(encoding="utf-8", errors="replace").splitlines()
        return "\n".join(lines[-n:])
    except Exception:
        return "(лог сервера недоступен)"


def wait_health(port: int, server: subprocess.Popen, timeout_s: int = 300) -> None:
    """Ждём готовности: прогресс каждые 30 с, смерть процесса — громкая ошибка."""
    url = f"http://127.0.0.1:{port}/health"
    for sec in range(timeout_s):
        if server.poll() is not None:
            raise RuntimeError(
                "llama-server умер при загрузке (exit code " + str(server.returncode) + "). Хвост лога:\n"
                + srv_log_tail()
            )
        if sec > 0 and sec % 30 == 0:
            print(f"[live-dm] модель грузится... {sec} с")
        try:
            with urllib.request.urlopen(url, timeout=5) as resp:
                if resp.status == 200:
                    return
        except Exception:
            pass
        time.sleep(1.0)
    raise RuntimeError("llama-server не поднялся за " + str(timeout_s) + " с. Хвост лога:\n" + srv_log_tail())


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description="Live-DM replay: реплей DM-инпутов через кандидат-модель")
    ap.add_argument("gguf", help="путь к .gguf файлу модели")
    ap.add_argument("--model-id", default="", help="метка для отчёта (по умолчанию — имя gguf)")
    ap.add_argument("--take", type=int, default=3, help="dm-вызовов на файл (0 = все)")
    ap.add_argument("--port", type=int, default=8184)
    ap.add_argument("--server-exe", default="", help="путь к llama-server.exe (по умолчанию — production)")
    args = ap.parse_args()

    model_path = Path(args.gguf).resolve()
    if not model_path.exists():
        raise SystemExit(f"Модель не найдена: {model_path}")
    model_id = args.model_id or model_path.stem
    no_thinking = "qwen3" in model_path.name.lower()
    if no_thinking:
        print("[live-dm] qwen3-модель: enable_thinking=false (Fix #1 harness)")

    playtest = ROOT / "docs" / "playtests" / "0.5.4.8.9"
    jobs: list[str] = []
    for name in ("live_sc5_live1.prompts.txt", "live_p3_live1.prompts.txt", "live_narr_gate_live.prompts.txt"):
        calls = load_dm_calls(playtest / name)[: args.take if args.take > 0 else None]
        jobs.extend(calls)
    if not jobs:
        raise SystemExit("dm-вызовы не найдены")

    server_exe = (
        Path(args.server_exe) if args.server_exe
        else ROOT / "Models LLM" / "llama" / "llama-server.exe"
    )
    if not server_exe.exists():
        raise SystemExit(f"llama-server.exe не найден: {server_exe}")

    system_prompt = (ROOT / "backend" / "prompts" / "dm_system.txt").read_text(encoding="utf-8")
    print(f"[live-dm] вызовов: {len(jobs)}, порт {args.port}, ctx 16384, ngl 99, reasoning-budget 0")
    SRV_LOG.parent.mkdir(parents=True, exist_ok=True)
    _srv_log_h = open(SRV_LOG, "w", encoding="utf-8", errors="replace")
    server = subprocess.Popen(
        [str(server_exe), "-m", str(model_path), "--port", str(args.port), "-ngl", "99", "-c", "16384", "--reasoning-budget", "0"],
        stdout=_srv_log_h,
        stderr=subprocess.STDOUT,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    try:
        wait_health(args.port, server)
        print("[live-dm] сервер готов, старт реплея")
        answers = []
        for idx, user_prompt in enumerate(jobs, 1):
            t0 = time.time()
            print(f"[live-dm] вызов {idx}/{len(jobs)}: генерация...")
            try:
                text = call_model(user_prompt, system_prompt, args.port, no_thinking)
                err = ""
            except Exception as exc:  # noqa: BLE001 — ошибка одного вызова не валит прогон
                text, err = "", f"{type(exc).__name__}: {exc}"
            answers.append(
                {
                    "md5": hashlib.md5(user_prompt.encode("utf-8")).hexdigest(),
                    "prompt_head": user_prompt[:80],
                    "dm_response": text,
                    "elapsed_s": round(time.time() - t0, 1),
                    "error": err,
                }
            )
            print(f"[live-dm] {idx}/{len(jobs)}: {'OK' if err == '' else 'ОШИБКА: ' + err} ({len(text)} симв.)")
            if text:
                print("    -> " + text[:220].replace("\n", " | "))
    finally:
        server.terminate()
        try:
            server.wait(timeout=10)
        except Exception:
            server.kill()
        _srv_log_h.close()

    report = {
        "model_id": model_id,
        "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "answers": answers,
    }
    out_dir = ROOT / "probe_artifacts" / "live_dm_replay"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"results_{model_id}.json"
    out_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[live-dm] отчёт: {out_path}")


if __name__ == "__main__":
    main()