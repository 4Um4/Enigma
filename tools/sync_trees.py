"""path: tools/sync_trees.py
Назначение: Ф-6 (вердикт Мастера 2026-12-29) — проверяемый перенос изменённых путей между рабочими деревьями репозитория вместо ручного копирования; закрывает риск потери/смешения результатов при двух деревьях.
Зависимости: стандартная библиотека (argparse, shutil, subprocess, pathlib); git в PATH.
Основные сущности: run_git(), sync_paths(), гейты PRE/POST (существование деревьев, ровно-N staged, запрет чужих файлов в коммите).

Правила (уроки S453c/S449): git add — только явным списком; перед коммитом гейт «staged ⊆ список путей»; push не выполняется никогда.
Пример: python tools/sync_trees.py --from ../Enigma --to ../Enigma_094_publish --paths docs/MUTATIONS.md --message "sync: ..."
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path


def run_git(workdir: Path, args: list[str]) -> str:
    """Выполнить git-команду в дереве; ошибка = ValueError с выводом."""
    result = subprocess.run(
        ["git", "-c", "core.quotepath=off", *args],
        cwd=workdir,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if result.returncode != 0:
        raise ValueError(f"git {' '.join(args)} (в {workdir}) упал: {result.stderr.strip()}")
    return result.stdout.strip()


def verify_tree(path: Path, label: str) -> Path:
    """Гейт PRE: путь существует и является git-деревом; вернуть корень репо."""
    if not path.is_dir():
        raise ValueError(f"{label}: каталог не существует: {path}")
    root = run_git(path, ["rev-parse", "--show-toplevel"])
    return Path(root)


def sync_paths(source_root: Path, target_root: Path, rel_paths: list[str], dry_run: bool) -> list[str]:
    """Копировать пути из источника в цель (байты и метаданные, BOM не трогается).
    Возвращает список путей, где реально есть отличие (или создан файл)."""
    changed: list[str] = []
    for rel in rel_paths:
        src = source_root / rel
        if not src.is_file():
            raise ValueError(f"источник не найден: {rel} (в {source_root})")
        dst = target_root / rel
        if dst.is_file() and src.read_bytes() == dst.read_bytes():
            continue  # идентичен — в перенос не входит
        if dry_run:
            changed.append(rel)
            continue
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
        changed.append(rel)
    return changed


def main() -> int:
    parser = argparse.ArgumentParser(description="Проверяемый перенос путей между git-деревьями (Ф-6)")
    parser.add_argument("--from", dest="src", required=True, help="исходное дерево (каталог)")
    parser.add_argument("--to", dest="dst", required=True, help="целевое дерево (каталог)")
    parser.add_argument("--paths", nargs="+", required=True, help="пути относительно корня репо")
    parser.add_argument("--message", default="", help="сообщение коммита; пусто = перенести без коммита")
    parser.add_argument("--dry-run", action="store_true", help="только показать, что отличалось бы")
    args = parser.parse_args()

    try:
        src_root = verify_tree(Path(args.src), "источник")
        dst_root = verify_tree(Path(args.dst), "цель")

        changed = sync_paths(src_root, dst_root, args.paths, args.dry_run)
        if not changed:
            print("ИТОГ: OK — отличий нет, переносить нечего")
            return 0
        if args.dry_run:
            print("DRY-RUN, отличия: " + ", ".join(changed))
            print("ИТОГ: OK")
            return 0

        # Гейт POST-1: статус цели по нашим путям — ровно len(changed) записей
        status = run_git(dst_root, ["status", "--porcelain", "--", *args.paths])
        status_lines = [line for line in status.splitlines() if line.strip()]
        if len(status_lines) != len(changed):
            raise ValueError(
                f"гейт: в целевом дереве изменилось {len(status_lines)} путей, ожидалось {len(changed)}:\n{status}"
            )

        # Гейт POST-2: в стейдже не должно быть чужого (урок S453c)
        run_git(dst_root, ["add", "--", *args.paths])
        staged = run_git(dst_root, ["diff", "--cached", "--name-only"]).splitlines()
        foreign = [p for p in staged if p not in args.paths]
        if foreign:
            run_git(dst_root, ["restore", "--staged", "--", *args.paths])
            raise ValueError(f"гейт: в стейдже чужие файлы, коммит отменён: {foreign}")

        if args.message:
            run_git(dst_root, ["commit", "-m", args.message])
            print(f"коммит в {dst_root}: {len(staged)} файлов")
        else:
            print("перенесено (без коммита, --message пуст): " + ", ".join(changed))
        print("ИТОГ: OK")
        return 0
    except ValueError as error:
        print(f"ИТОГ: FAIL — {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
