# path: tools/validate_mutations_counter.py
# Назначение: проверка «проверяемого» МЕТА-счётчика записей в docs/MUTATIONS.md
#   (A-12 DOCS_REVIEW; вердикт Мастера 2026-12-22: сначала семантика, затем линт).
#   Запись = реестровая строка сессии одного из трёх форматов:
#     "- **S###** …" (эпохи), "## S### …" (многострочные), "## YYYY-MM-DD — …" (датированные).
#   Ноты коллизий, разделы-заголовки ("## 0. …", "## МЕТА", "## 3. Живые хвосты") записями не считаются.
# Зависимости: стандартная библиотека (re, sys, pathlib).
# Основные сущности: RE_RECORD / HEADER_RECORD / DATED_RECORD (регэкспы), count_records(), main().
# Ограничения: только MUTATIONS.md в корне docs/ проекта; запускается из корня репозитория
#   (локально или в CI static-analysis); расхождение счётчика с фактом → exit 1.

import re
import sys
from pathlib import Path

MUTATIONS_PATH = Path("docs/MUTATIONS.md")
META_PATTERN = re.compile(r"Записей:\s*(\d+)")
RECORD_PATTERNS = (
    re.compile(r"^\s*-\s*\*\*S\d+\*\*"),      # реестровые строки эпох ("- **S359** …")
    re.compile(r"^##\s+S\d+\b"),              # заголовки многострочных сессий ("## S380 — …")
    re.compile(r"^##\s+\d{4}-\d{2}-\d{2}\s"), # датированные записи ("## 2026-12-21 — …")
)


def count_records(text: str) -> int:
    """Считает реестровые записи сессий по трём форматам (см. шапку)."""
    total = 0
    for line in text.splitlines():
        if any(p.match(line) for p in RECORD_PATTERNS):
            total += 1
    return total


def declared_count(text: str) -> int:
    """Извлекает заявленное значение из строки МЕТА; отсутствие — ошибка формата."""
    match = META_PATTERN.search(text)
    if match is None:
        raise ValueError("МЕТА-счётчик не найден (ожидается 'Записей: N' в docs/MUTATIONS.md)")
    return int(match.group(1))


def main() -> int:
    if not MUTATIONS_PATH.exists():
        print(f"[MUTATIONS-COUNTER] FAIL: {MUTATIONS_PATH} не найден (запуск из корня репо)")
        return 1

    text = MUTATIONS_PATH.read_text(encoding="utf-8")
    actual = count_records(text)
    declared = declared_count(text)

    if actual != declared:
        print(f"[MUTATIONS-COUNTER] FAIL: МЕТА заявляет {declared}, фактически {actual} "
              f"(семантика: реестровые строки сессий — S##/датированные; ноты и разделы не считаются)")
        return 1

    print(f"[MUTATIONS-COUNTER] OK: МЕТА {declared} = факт {actual}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
