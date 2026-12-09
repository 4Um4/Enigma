import json
import socket
import subprocess
import sys
import time
import urllib.request

BIN = r"C:\DDD\Codex\VSC_Enigma\Enigma\Models LLM\llama\llama-server.exe"
MODEL = r"C:\DDD\Codex\VSC_Enigma\Enigma\Models LLM\Lumimaid-v0.2-8B-Q4_K_M-imat.gguf"
PORT = 8191
BASE = "http://127.0.0.1:%d" % PORT
REPEATS = 4  # request #1 = warmup, discarded

_ctx, _ngl = 16384, 99
try:
    sys.path.insert(0, "backend")
    from app.core.config import settings as _s
    _ctx = int(getattr(_s, "ctx_size", 16384))
    _ngl = int(getattr(_s, "effective_gpu_layers", 99) or 99)
except Exception as _e:
    print("[BENCH] settings import failed (%s) — fallback ctx=16384 ngl=99" % _e)

_PAR = ("Старый трактир стоит у края торгового пути. "
        "За его стенами хранят зерно, соль и северное вино. ")
_SYS = "[SYSTEM] " + (_PAR * 120)[:11000] + " Отвечай строго одним JSON-объектом."
_U1 = ("Ввод игрока: Ты слуга? Что здесь происходит? Кто хозяин этой хранилки?\n"
       "Сцена: таверна, вечер, очаг.\n"
       "Верни JSON: action_type, semantic_action, target, acts.")
_U2 = ("Ввод игрока: Мудень! Ты трактирщик или нет? Какой нахрен бункер? "
       "Я думал, я зашёл в таверну. Где это добро? В каком углу оно хранится? "
       "И почему стража ходит по залу, будто это крепость?\n"
       "Сцена: таверна, вечер, очаг, стражник у двери.\n"
       "Верни JSON: action_type, semantic_action, target, acts, emotion.")

def payload(user, maxtok):
    return {
        "messages": [
            {"role": "system", "content": _SYS},
            {"role": "user", "content": user},
        ],
        "temperature": 0.0,
        "seed": 42,
        "max_tokens": maxtok,
        "cache_prompt": True,
    }

PAYLOADS = [("STD", payload(_U1, 256)), ("SLOW", payload(_U2, 320))]

def free(port):
    s = socket.socket()
    try:
        s.bind(("127.0.0.1", port))
        return True
    except OSError:
        return False
    finally:
        s.close()

def one_request(pl):
    body = json.dumps(pl).encode("utf-8")
    req = urllib.request.Request(BASE + "/v1/chat/completions", data=body,
                                 headers={"Content-Type": "application/json"})
    t0 = time.time()
    with urllib.request.urlopen(req, timeout=120) as r:
        data = json.loads(r.read().decode("utf-8"))
    return {
        "dt_ms": (time.time() - t0) * 1000.0,
        "text": data["choices"][0]["message"]["content"],
        "usage": data.get("usage", {}),
        "timings": data.get("timings", {}) or {},
    }

def _log_dump(tag, lines_n=0):
    try:
        with open("scripts/_llama_bench_%s.log" % tag, encoding="utf-8", errors="replace") as f:
            ls = [line.rstrip() for line in f]
        hits = [line for line in ls if "flash" in line.lower()]
        print("[BENCH] %s flash-lines: %s" % (tag, hits[:3] if hits else "none"))
        if lines_n:
            print("[BENCH] %s tail: %s" % (tag, ls[-lines_n:]))
    except Exception as _e:
        print("[BENCH] log read failed: %s" % _e)

def start_server(extra):
    cmd = [BIN, "-m", MODEL, "--port", str(PORT), "-c", str(_ctx), "-t", "8",
           "--jinja", "-ngl", str(_ngl), "-b", "512",
           "--no-cont-batching", "--no-mmap", "-s", "42"] + extra
    tag = "fa_on" if ("on" in extra and "off" not in extra) else "fa_off"
    logf = open("scripts/_llama_bench_%s.log" % tag, "w")
    proc = subprocess.Popen(cmd, stdout=logf, stderr=subprocess.STDOUT)
    t0 = time.time()
    while time.time() - t0 < 180:
        if proc.poll() is not None:
            logf.close()
            _log_dump(tag, 8)
            raise RuntimeError("server exited rc=%s flags=%s" % (proc.returncode, extra))
        try:
            with urllib.request.urlopen(BASE + "/health", timeout=2) as r:
                if b"ok" in r.read():
                    _log_dump(tag)
                    return proc
        except Exception:
            time.sleep(1.0)
    proc.kill()
    raise RuntimeError("health timeout flags=%s" % extra)

def leg(extra):
    proc = start_server(extra)
    out = {}
    try:
        for pname, pl in PAYLOADS:
            res = []
            for i in range(REPEATS):
                r = one_request(pl)
                if i > 0:
                    res.append(r)
            out[pname] = res
    finally:
        proc.terminate()
        try:
            proc.wait(15)
        except Exception:
            proc.kill()
    return out

def report(name, legout):
    for pname, res in legout.items():
        for i, r in enumerate(res):
            t = r["timings"]
            print("%s %s #%d dt=%.0fms prefill=%.0f tok/s gen=%.0f tok/s out_tok=%s" % (
                name, pname, i + 2, r["dt_ms"],
                float(t.get("prompt_per_second", 0) or 0),
                float(t.get("predicted_per_second", 0) or 0),
                r.get("usage", {}).get("completion_tokens")))
        same = all(r["text"] == res[0]["text"] for r in res)
        print("%s %s reproducible: %s" % (name, pname, same))

def cmp_legs(off, on, pname):
    a, b = off[pname], on[pname]
    ident = all(x["text"] == a[0]["text"] for x in b)
    print("OFF vs ON [%s]: texts identical = %s" % (pname, ident))
    if not ident:
        for i, r in enumerate(b):
            if r["text"] != a[0]["text"]:
                print("  OFF[0]: %r" % a[0]["text"][:300])
                print("  ON[%d] : %r" % (i + 2, r["text"][:300]))
                break

def main():
    if "--kill" in sys.argv:
        subprocess.run(["taskkill", "/F", "/IM", "llama-server.exe"], capture_output=True)
        time.sleep(3)
        print("[BENCH] leftover llama-server killed (broker respawn at next game launch)")
    tl = subprocess.run(["tasklist", "/FI", "IMAGENAME eq llama-server.exe"],
                        capture_output=True, text=True).stdout
    if "llama-server.exe" in tl:
        sys.exit("[BENCH] llama-server.exe still running — VRAM conflict, abort")
    if not free(PORT):
        sys.exit("[BENCH] port %d busy" % PORT)
    print("[BENCH] ctx=%d ngl=%d repeats=%d(+1 warmup) payloads=%s" % (
        _ctx, _ngl, REPEATS, [p[0] for p in PAYLOADS]))

    off = leg(["--flash-attn", "off"])
    report("OFF", off)
    try:
        on = leg(["--flash-attn", "on"])
    except RuntimeError:
        try:
            on = leg(["-fa", "on"])
        except RuntimeError:
            _log_dump("fa_on", 8)
            print("[VERDICT] flash-attn start failed -> B closed, OFF stays")
            return
    report("ON ", on)
    for pname, _ in PAYLOADS:
        cmp_legs(off, on, pname)
    print("[VERDICT] apply Master matrix (OFF/OFF stable? OFF/ON identical? speed delta?)")
    print("[BENCH] done")

main()