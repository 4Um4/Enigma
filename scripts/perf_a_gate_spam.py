# -*- coding: utf-8 -*-
"""PERF-A (вариант A: Flood OFF): гейт print-зондов на settings.debug_prints.
Спек-драйвен, идемпотентен. Sanity: счётчик замен обязан совпасть, иначе throw БЕЗ ЗАПИСИ."""

from __future__ import annotations

import py_compile
from pathlib import Path

ROOT = Path("backend/app")

# имя файла -> (теги, ожидаемое число print-вызовов)
SPEC = {
    "spatial_query_service.py": (["DIAG_SQ_CREATE", "DIAG_SQ_CTX", "DIAG_SQ_999"], 3),
    "movement_bridge.py": (["DIAG-MV"], 3),
    "tick_utils.py": (["Z-DIAG"], 2),
    "tick_orchestrator.py": (["DIAG-ROOT-FIX"], 2),
    "simulation.py": (["DIAG_D3"], 1),
    "npc_dialogue_subscriber.py": (["DIAG_SUB_READ"], 1),
    "npc_state.py": (["DIAG_OBSERVE"], 3),
    "intent_compressor.py": (["[RECOVERY]", "DIAG-LLM"], 5),
}

IMPORT_LINE = "from app.core.debug_gate import debug_print  # PERF-A: гейт print-зондов"


def find_file(name: str) -> Path:
    hits = sorted(ROOT.rglob(name))
    if len(hits) != 1:
        raise SystemExit(f"[PERF-A] {name}: ожидан 1 файл, найдено {len(hits)}: {[str(h) for h in hits]}")
    return hits[0]


def print_span(lines: list[str], j: int) -> tuple[int, int] | None:
    depth = 0
    for k in range(j, min(j + 15, len(lines))):
        depth += lines[k].count("(") - lines[k].count(")")
        if depth <= 0:
            return (j, k)
    return None


def write(path: Path, lines: list[str]) -> None:
    nl = "\r\n" if "\r\n" in path.read_text(encoding="utf-8-sig") else "\n"
    path.write_text(nl.join(lines) + nl, encoding="utf-8")


def gate_file(name: str, tags: list[str], expected: int) -> Path:
    path = find_file(name)
    text = path.read_text(encoding="utf-8-sig")
    if "debug_print(" in text:
        print(f"[PERF-A] {name}: уже зашпарен, пропуск")
        return path
    lines = text.splitlines()
    replaced = 0
    for j, line in enumerate(lines):
        stripped = line.lstrip()
        if not stripped.startswith("print(") or "debug_print(" in line:
            continue
        span = print_span(lines, j)
        if span is None:
            continue
        block = "\n".join(lines[span[0] : span[1] + 1])
        if not any(t in block for t in tags):
            continue
        lines[j] = line.replace("print(", "debug_print(", 1)
        replaced += 1
    if replaced != expected:
        raise SystemExit(f"[PERF-A] {name}: замен {replaced}, ожидалось {expected} — БЕЗ ЗАПИСИ")
    idx = next(i for i, line in enumerate(lines) if line.startswith(("import ", "from ")) and "__future__" not in line)
    lines.insert(idx, IMPORT_LINE)
    write(path, lines)
    print(f"[PERF-A] {name}: {replaced} print -> debug_print, импорт перед строкой {idx + 1}")
    return path


def main() -> None:
    gate_path = ROOT / "core" / "debug_gate.py"
    if not gate_path.exists():
        gate_path.write_text(
            '"""PERF-A: гейт print-зондов. SSOT флага — core/config.py: settings.debug_prints."""\n'
            "from __future__ import annotations\n"
            "\n"
            "\n"
            'def debug_print(msg: object = "", *args: object) -> None:\n'
            '    """Печатает в stdout только при debug_prints=True (default off)."""\n'
            "    from app.core.config import settings\n"
            "\n"
            '    if getattr(settings, "debug_prints", False):\n'
            "        print(msg, *args)\n",
            encoding="utf-8",
        )
        print(f"[PERF-A] создан {gate_path}")

    cfg = ROOT / "core" / "config.py"
    cfg_text = cfg.read_text(encoding="utf-8-sig")
    anchor = "llm_cpu_fallback: bool = False"
    if cfg_text.count(anchor) != 1:
        raise SystemExit(f"[PERF-A] config.py: якорь count={cfg_text.count(anchor)}")
    if "debug_prints" not in cfg_text:
        lines = cfg_text.splitlines()
        i = next(k for k, line in enumerate(lines) if line.lstrip().startswith(anchor))
        _ind = lines[i][: len(lines[i]) - len(lines[i].lstrip())]
        lines.insert(i + 1, _ind + "debug_prints: bool = False  # PERF-A: гейт print-зондов (DIAG_*/RECOVERY)")
        write(cfg, lines)
        print(f"[PERF-A] config.py: debug_prints добавлен после строки {i + 1}")

    touched = [gate_path, cfg]
    for name, (tags, expected) in SPEC.items():
        touched.append(gate_file(name, tags, expected))

    for p in touched:
        py_compile.compile(str(p), doraise=True)
    print(f"[PERF-A] OK: py_compile {len(touched)} файлов")


if __name__ == "__main__":
    main()
