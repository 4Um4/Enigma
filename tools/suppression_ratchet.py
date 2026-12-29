# path: tools/suppression_ratchet.py
# Назначение: Ф-9 «храповик на noqa/skip/xfail» (внешний аудит Мастера
#   2026-12-29, roadmap §0.2-а Ф0). Храповик (ratchet): baseline фиксирует
#   текущее число подавлений; проверка проваливается, если suppressions
#   СТАЛИ больше baseline (подавления могут только убывать без вердикта
#   Мастера; повышение — явный --update-baseline с обоснованием в
#   docs/MUTATIONS.md). Новый подавляющий комментарий/маркер по умолчанию
#   = FAIL: сначала доказать нужность, потом записать в baseline.
# Что считается:
#   noqa:      комментарий noqa / noqa с кодами (split по кодам — счёт подавлений, не строк);
#   pytest:    @pytest.mark.skip, @pytest.mark.skipif, @pytest.mark.xfail,
#              pytest.skip(...), pytest.xfail(...) — только .py в tests;
#   mypy/ruff: `type: ignore`, `mypy: ignore-errors` (строки).
# Зависимости: стандартная библиотека (re, sys, json, pathlib).
# Основные сущности: SUPPRESSION_PATTERNS, count_suppressions(), main().
# Запуск: из корня репозитория (локально или в CI static-analysis).
#   python tools/suppression_ratchet.py                  → проверка (exit 1 при росте)
#   python tools/suppression_ratchet.py --update-baseline → перезаписать baseline
#     (легально только при снижении или по вердикту Мастера — повышению
#      обязана предшествовать запись в MUTATIONS с обоснованием).

import json
import re
import sys
from collections import Counter
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
BASELINE_PATH = Path(__file__).resolve().parent / "suppression_baseline.json"

# Каталоги скана: код + тесты (доки/аудиты не код).
SCAN_DIRS = ("backend", "frontend", "tools")

# noqa: считаем ПО КОДАМ: `# noqa` без кодов = 1 подавление; `# noqa: A123, B456` = 2.
_NOQA_RE = re.compile(r"#\s*noqa\b(?::\s*(?P<codes>[A-Z][0-9]+(?:\s*,\s*[A-Z][0-9]+)*))?")
# pytest-маркеры подавления (строчные имена после mark.).
_PYTEST_MARK_RE = re.compile(r"@pytest\.mark\.(skip|skipif|xfail)\b")
_PYTEST_CALL_RE = re.compile(r"\bpytest\.(skip|xfail)\(")
# mypy/ruff-подавления.
_TYPE_IGNORE_RE = re.compile(r"#\s*type:\s*ignore")
_MYPY_IGNORE_RE = re.compile(r"#\s*mypy:\s*ignore-errors")

_FILE_SKIP = ("__pycache__", ".hypothesis", ".mypy_cache", ".pytest_cache", ".ruff_cache", "node_modules")
_EXT = {".py", ".pyi"}


def _iter_py_files():
    for base in SCAN_DIRS:
        root = REPO_ROOT / base
        if not root.exists():
            continue
        for path in root.rglob("*"):
            if path.suffix not in _EXT or not path.is_file():
                continue
            if any(part in path.parts for part in _FILE_SKIP):
                continue
            # Self-exclusion: сам храповик содержит примеры подавлений в
            # докстринге/регэкспах — не считаем (инструмент не статистика сам себе).
            if path.resolve() == Path(__file__).resolve():
                continue
            yield path


def count_suppressions() -> Counter:
    """Считает подавления по всему коду: noqa (по кодам), pytest-маркеры,
    type: ignore, mypy ignore-errors. Возвращает Counter по категориям."""
    counts: Counter = Counter()
    for path in _iter_py_files():
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for m in _NOQA_RE.finditer(text):
            codes = m.group("codes")
            if codes:
                counts["noqa"] += len(codes.split(","))
            else:
                counts["noqa"] += 1
        counts["pytest_skip_xfail"] += len(_PYTEST_MARK_RE.findall(text))
        counts["pytest_skip_xfail"] += len(_PYTEST_CALL_RE.findall(text))
        counts["type_ignore"] += len(_TYPE_IGNORE_RE.findall(text))
        counts["mypy_ignore"] += len(_MYPY_IGNORE_RE.findall(text))
    return counts


def _load_baseline() -> dict:
    if not BASELINE_PATH.exists():
        raise SystemExit(
            f"[SUPPRESSION-RATCHET] FAIL: baseline не найден: {BASELINE_PATH}. "
            "Сгенерируй: python tools/suppression_ratchet.py --update-baseline"
        )
    return json.loads(BASELINE_PATH.read_text(encoding="utf-8"))


def main() -> int:
    actual = count_suppressions()

    if "--update-baseline" in sys.argv:
        old = _load_baseline()["counts"] if BASELINE_PATH.exists() else {}
        diffs = {
            k: (actual.get(k, 0) - int(old.get(k, 0)))
            for k in set(actual) | set(old)
            if actual.get(k, 0) != int(old.get(k, 0))
        }
        BASELINE_PATH.write_text(
            json.dumps({"counts": dict(actual)}, ensure_ascii=False, indent=1, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        direction = "СНИЖЕНИЕ/рост без вердикта — проверь обоснование" if any(v > 0 for v in diffs.values()) else "снижение/без изменений"
        print(f"[SUPPRESSION-RATCHET] baseline обновлён ({direction}): {diffs or 'нет изменений'}")
        return 0

    baseline = _load_baseline()["counts"]
    violations = []
    for key, limit in sorted(baseline.items()):
        n = actual.get(key, 0)
        if n > int(limit):
            violations.append(f"{key}: {n} > baseline {int(limit)} (+{n - int(limit)})")
    if violations:
        print("[SUPPRESSION-RATCHET] FAIL: подавлений стало больше (храповик):")
        for v in violations:
            print(f"  {v}")
        print("  Повышение baseline — только по вердикту Мастера (обоснование в docs/MUTATIONS.md);")
        print("  иначе убери новые подавления.")
        return 1

    total_now = sum(actual.values())
    total_base = sum(int(v) for v in baseline.values())
    if total_now < total_base:
        print(
            f"[SUPPRESSION-RATCHET] OK: {total_now} < baseline {total_base} — "
            "снижение; обнови baseline: python tools/suppression_ratchet.py --update-baseline"
        )
    else:
        print(f"[SUPPRESSION-RATCHET] OK: {total_now} = baseline {total_base}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
