import json
import subprocess
import sys
import time
import urllib.request

BIN = r"C:\DDD\Codex\VSC_Enigma\Enigma\Models LLM\llama\llama-server.exe"
MODEL = r"C:\DDD\Codex\VSC_Enigma\Enigma\Models LLM\Lumimaid-v0.2-8B-Q4_K_M-imat.gguf"
PORT = 8194
BASE = "http://127.0.0.1:%d" % PORT

_PAR = ("Старый трактир стоит у края торгового пути. "
        "За его стенами хранят зерно, соль и северное вино. ")
_SYS = "[SYSTEM] " + (_PAR * 120)[:11000] + " Отвечай строго одним JSON-объектом."
_U1 = ("Ввод игрока: Ты слуга? Что здесь происходит? Кто хозяин этой хранилки?\n"
       "Сцена: таверна, вечер, очаг.\n"
       "Верни JSON: action_type, semantic_action, target, acts.")
PL = {"messages": [{"role": "system", "content": _SYS}, {"role": "user", "content": _U1}],
      "temperature": 0.0, "seed": 42, "max_tokens": 256, "cache_prompt": True}

cmd = [BIN, "-m", MODEL, "--port", str(PORT), "-c", "16384", "-t", "8", "--jinja",
       "-ngl", "99", "-b", "512", "--no-cont-batching", "--no-mmap", "-s", "42"]
logf = open("scripts/_llama_bench_auto.log", "w")
proc = subprocess.Popen(cmd, stdout=logf, stderr=subprocess.STDOUT)

def req():
    body = json.dumps(PL).encode("utf-8")
    r = urllib.request.Request(BASE + "/v1/chat/completions", data=body,
                               headers={"Content-Type": "application/json"})
    t0 = time.time()
    with urllib.request.urlopen(r, timeout=120) as f:
        d = json.loads(f.read().decode("utf-8"))
    return d, (time.time() - t0) * 1000.0

t0 = time.time()
ok = False
while time.time() - t0 < 180:
    if proc.poll() is not None:
        sys.exit("server exited rc=%s" % proc.returncode)
    try:
        with urllib.request.urlopen(BASE + "/health", timeout=2) as f:
            if b"ok" in f.read():
                ok = True
                break
    except Exception:
        time.sleep(1.0)
if not ok:
    proc.kill()
    sys.exit("health timeout")

try:
    for i in range(4):
        d, dt = req()
        t = d.get("timings", {}) or {}
        txt = d["choices"][0]["message"]["content"]
        print("#%d dt=%.0fms gen=%.0f tok/s out_tok=%s" % (
            i + 1, dt, float(t.get("predicted_per_second", 0) or 0),
            d.get("usage", {}).get("completion_tokens")))
        if i == 0:
            print("TEXT: %r" % txt)
finally:
    proc.terminate()
    try:
        proc.wait(10)
    except Exception:
        proc.kill()

with open("scripts/_llama_bench_auto.log", encoding="utf-8", errors="replace") as f:
    for line in f:
        if "flash" in line.lower():
            print("LOG:", line.strip())
print("done")