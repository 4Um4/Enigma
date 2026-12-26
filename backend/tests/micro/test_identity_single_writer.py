# path: backend/tests/micro/test_identity_single_writer.py
# Назначение: ADR-O-461 (T1 поглощение + V-4) — инвариант «один write-path» черт:
#   (1) все записи в _identity_cache и save_state("identity_cache") живут ТОЛЬКО
#   внутри commit_identity_deltas (AST-гейт исходников memory_manager.py);
#   (2) вызывающие единой точки — только разрешённые поставщики (резонанс,
#   promotion, мёртвый legacy-путь) — новое место вызова роняет тест (fail-loud,
#   осознанное включение в реестр поставщиков);
#   (3) provenance обязателен и журналируется (наблюдаемость CDS).
# Зависимости: ast, subprocess (grep-гейт по app/), memory_manager.
# Основные сущности: test_*.

import sys
from pathlib import Path

_BACKEND = Path(__file__).resolve().parents[2]
for _p in (str(_BACKEND), str(_BACKEND / "tests")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import ast  # noqa: E402
import subprocess  # noqa: E402

from app.services.memory.memory_manager import MemoryManager  # noqa: E402

_MM = _BACKEND / "app" / "services" / "memory" / "memory_manager.py"
_ALLOWED_CALLERS = {
    "backend/app/services/memory/memory_manager.py",   # определение + promotion
    "backend/app/services/phases/memory.py",           # резонанс (Блок 4)
    "backend/app/services/memory/working_memory_tick.py",  # legacy-путь (мёртв, консистентен)
    "backend/app/services/memory/promotion_engine.py",  # докстринги-упоминания, не вызовы
    "backend/app/domain/trait_registry.py",            # writer-имена в записях реестра
    "backend/app/services/phases/integration.py",      # поставщик pe_disposition (C.4b, Фаза 9)
    "backend/app/services/npc/trait_disposition_engine.py",  # докстринг-упоминание контракта записи
}


def test_write_inside_commit_only():
    """Все записи носителя — внутри commit_identity_deltas (единственный write-path)."""
    src = _MM.read_text(encoding="utf-8")
    tree = ast.parse(src)
    commit_span = None
    excluded = []  # __init__ (пустой контейнер) + reset_campaign_state (стирание кампании)
    writes = []
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef):
            if node.name == "commit_identity_deltas":
                commit_span = (node.lineno, node.end_lineno)
            if node.name in ("__init__", "reset_campaign_state"):
                excluded.append((node.lineno, node.end_lineno))
        # любые присваивания/чтения-модификации _identity_cache
        if isinstance(node, (ast.Assign, ast.AugAssign, ast.For)):
            for sub in ast.walk(node):
                if isinstance(sub, ast.Attribute) and sub.attr == "_identity_cache":
                    writes.append(node.lineno)
        # персистенция носителей (оба — V-4: единый владелец эволюции)
        if isinstance(node, ast.Call):
            for sub in ast.walk(node):
                if (
                    isinstance(sub, ast.Constant)
                    and isinstance(sub.value, str)
                    and sub.value in ("identity_cache", "identity_dispositions")
                ):
                    writes.append(node.lineno)
        if isinstance(node, (ast.Assign, ast.AugAssign, ast.For)):
            for sub in ast.walk(node):
                if isinstance(sub, ast.Attribute) and sub.attr in ("_identity_cache", "_dispositions_cache"):
                    if node.lineno not in writes:
                        writes.append(node.lineno)
    assert commit_span is not None, "commit_identity_deltas не найден — переименование сломано"
    lo, hi = commit_span

    def is_excluded(ln: int) -> bool:
        return any(a <= ln <= b for a, b in excluded)

    strays = [ln for ln in set(writes) if not (lo <= ln <= hi) and not is_excluded(ln)]
    assert not strays, f"записи носителя ВНЕ единственной точки (T1 нарушен): строки {strays}"


def test_callers_are_declared_suppliers():
    """Вызовы единой точки — только из объявленных поставщиков (резонанс/promotion)."""
    out = subprocess.run(
        ["git", "grep", "-l", "commit_identity_deltas", "--", "backend/app"],
        capture_output=True, text=True, cwd=str(_BACKEND.parent),
    )
    files = set(f for f in out.stdout.strip().splitlines() if f)
    assert files, "grep не нашёл точку записи — переименование не применено?"
    unexpected = files - _ALLOWED_CALLERS
    assert not unexpected, (
        f"НОВЫЙ вызов write-path черт: {sorted(unexpected)} — включите поставщика "
        "в _ALLOWED_CALLERS осознанно (T1/V-4: одна точка записи личности)"
    )


def test_provenance_param_present_and_logged():
    """Provenance — параметр единой точки; применение журналируется (история формирования)."""
    src = _MM.read_text(encoding="utf-8")
    tree = ast.parse(src)
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == "commit_identity_deltas":
            names = [a.arg for a in node.args.args]
            assert "provenance" in names, "параметр provenance отсутствует (V-4: история формирования)"
            has_log = any(
                isinstance(n, ast.Call)
                and isinstance(n.func, ast.Attribute)
                and n.func.attr.startswith(("info", "debug", "warning"))
                for n in ast.walk(node)
            )
            assert has_log, "применение дельт не журналируется (CDS-наблюдаемость)"
            return
    raise AssertionError("commit_identity_deltas не найден")


def test_manager_api_present():
    """Менеджер реально имеет единую точку (не только текст)."""
    assert hasattr(MemoryManager, "commit_identity_deltas")
    assert not hasattr(MemoryManager, "apply_identity_weights"), (
        "старое имя живо — мёртвый alias запрещён (протокол: мёртвый код не оставлять)"
    )
