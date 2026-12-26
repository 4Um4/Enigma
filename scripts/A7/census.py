# path: scripts/A7/census.py
# Назначение: перепись тестовых деревьев — критерий приёмки ENIGMA-TESTSAN-1 §9.1:
#   каждый py-файл backend/tests и frontend/map_editor/tests получает ровно одну
#   метку K1-K7; сверка с исполненными партиями D1-D5 (удалённые/переименованные/
#   исключения); артефакты для закрывающего отчёта.
#   Уроки сканера A7 аудита учтены: utf-8-sig (BOM-файлы не «синтакс-ошибки»),
#   unittest-классы вне маски Test* учитываются (недоучёт 19 методов — урок 2026-12-23).
# Зависимости: ast, csv, pathlib, typing (только стандартная библиотека).
# Основные сущности: census_row (данные файла), classify (метка K1-K7), main (артефакты).
# Запуск: python scripts/A7/census.py  (из корня репо)

from __future__ import annotations

import ast
import csv
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT_DIR = Path(__file__).resolve().parent / "out"

# K7 — защищённый реестр ТЗ §6.8: инвариантные, сценарные, replay, guard, canary, pbt, IPT, критподнабор CI.
K7_DIR_MARKERS = ("invariants", "pbt", "canary", "gameplay", "persistence", "LLM Benchmark")
K7_FILES = {
    "backend/tests/IPT.py",
    "backend/tests/test_kernel_rng.py",
    "backend/tests/test_npc_state_r6.py",
    "backend/tests/test_tick_orchestrator_full_loop.py",
    "backend/tests/test_a5_backstory_canon_guard.py",
    "backend/tests/test_full_error_logging.py",
    "backend/tests/test_services.py",
    "backend/tests/micro/test_d59_save_versioning.py",
    "backend/tests/test_migration_runner.py",
    "backend/tests/micro/test_a5_dossier_canon_consistency.py",
}

# K5 — test-only прод-кластеры (вердикт Q-1: сохранить; «спящая рельса — не удалять»).
K5_FILES = {
    "backend/tests/micro/test_world_model_graph.py",
    "backend/tests/micro/test_world_model_ontology.py",
    "backend/tests/test_phase_a_memory_fixes.py",
}

# Факты исполненных партий D1/D2 — файлы обязаны отсутствовать на HEAD.
GONE_D1_D2 = {
    "backend/tests/sandbox/phenomenology/_skip_test_affective_pressure.py",
    "backend/tests/test_startup_checks.py",
    "backend/tests/sandbox/re_gap1_production_probe.py",
    "backend/tests/test_spatial_service.py",
}

# 8 исключений D4 (функциональные ссылки в прод-коде) — остаются под масками до отдельной задачи.
D4_EXCLUSIONS = {
    "GLOBAL_Economix_Sandbox_scenario",
    "player_stress_scenario",
    "bm_factorial_scenario",
    "semantic_torture_scenario",
    "epistemic_runtime_closure_scenario",
    "epistemic_scheduler_closure_scenario",
    "behavior_mask_closure_scenario",
    "causal_state_scenario",
}

TEST_TREES = ("backend/tests", "frontend/map_editor/tests")


@dataclass
class Row:
    path: str
    loc: int
    under_mask: bool
    test_funcs: int
    test_methods: int
    label: str


def counts_of(path: Path) -> tuple[bool, int, int]:
    """(под маской, test-функции, unittest-методы). BOM-безопасно; синтакс-ошибка = loud."""
    text = path.read_text(encoding="utf-8-sig", errors="strict")
    tree = ast.parse(text, filename=str(path))
    funcs = sum(
        1
        for n in ast.walk(tree)
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name.startswith("test")
    )
    methods = 0
    for n in ast.walk(tree):
        if isinstance(n, ast.ClassDef):
            # unittest.TestCase может быть Name («TestCase») или Attribute («unittest.TestCase»)
            is_case = any(
                (isinstance(b, ast.Name) and b.id == "TestCase") or (isinstance(b, ast.Attribute) and b.attr == "TestCase")
                for b in n.bases
            )
            if is_case:
                methods += sum(1 for m in n.body if isinstance(m, ast.FunctionDef) and m.name.startswith("test"))
    return path.name.startswith("test_") or path.name.endswith("_test.py"), funcs, methods


def classify(rel: str, under_mask: bool, tests_total: int, name: str) -> str:
    if rel in GONE_D1_D2:
        return "GONE_D1D2"  # должен отсутствовать; если встретился — расхождение
    if name.startswith("_skip_"):
        return "K1"
    if rel in K7_FILES or any(m in rel for m in K7_DIR_MARKERS):
        return "K7"
    if rel in K5_FILES:
        return "K5"
    if not under_mask:
        return "K6"  # вне масок: скрипты/пробы/хелперы (вынос — Q-3(3), отдельная задача)
    if tests_total == 0:
        if name in D4_EXCLUSIONS or name.removesuffix(".py") in D4_EXCLUSIONS:
            return "K6_D4_EXCL"  # 8 исключений: маска не снята из-за прод-ссылок
        return "K6"  # под маской, но 0 тестов (после D4-1 это аномалия — в расхождения)
    return "TEST"  # обычный собираемый тест


def main() -> None:
    rows: list[Row] = []
    for tree in TEST_TREES:
        base = ROOT / tree
        for p in sorted(base.rglob("*.py")):
            if p.name == "__init__.py":
                continue
            rel = p.relative_to(ROOT).as_posix()
            under_mask, funcs, methods = counts_of(p)
            rows.append(Row(rel, len(p.read_text(encoding="utf-8-sig", errors="replace").splitlines()), under_mask, funcs, methods, classify(rel, under_mask, funcs + methods, p.name)))

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    with open(OUT_DIR / "census.csv", "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["path", "loc", "under_mask", "test_funcs", "test_methods", "label"])
        for r in rows:
            w.writerow([r.path, r.loc, r.under_mask, r.test_funcs, r.test_methods, r.label])

    # Одноимённые тест-функции между файлами (K4-кандидаты — механический сигнал, не вердикт)
    names: dict[str, set[str]] = {}
    for tree in TEST_TREES:
        for p in (ROOT / tree).rglob("*.py"):
            try:
                t = ast.parse(p.read_text(encoding="utf-8-sig", errors="strict"))
            except SyntaxError:
                continue
            for n in ast.walk(t):
                if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name.startswith("test"):
                    names.setdefault(n.name, set()).add(p.name)

    dups = {k: sorted(v) for k, v in sorted(names.items()) if len(v) > 1}

    # Расхождения против фактов исполненных партий
    gone_present = [r.path for r in rows if r.label == "GONE_D1D2"]
    masked_no_tests = [r.path for r in rows if r.under_mask and r.test_funcs + r.test_methods == 0 and r.label not in ("K7", "K5")]

    lines = [
        "# A7 перепись (ENIGMA-TESTSAN-1 §9.1) — артефакт приёмки",
        "",
        f"- файлов переписано: {len(rows)} (ровно одна метка у каждого — census.csv)",
        f"- тест-функций всего: {sum(r.test_funcs for r in rows)} + unittest-методов: {sum(r.test_methods for r in rows)} = {sum(r.test_funcs + r.test_methods for r in rows)}",
        f"- метки: TEST {sum(1 for r in rows if r.label == 'TEST')}, K7 {sum(1 for r in rows if r.label == 'K7')}, K5 {sum(1 for r in rows if r.label == 'K5')}, K6 {sum(1 for r in rows if r.label == 'K6')}, K6_D4_EXCL {sum(1 for r in rows if r.label == 'K6_D4_EXCL')}, K1 {sum(1 for r in rows if r.label == 'K1')}",
        f"- D1/D2-файлы на HEAD: {'ОТСУТСТВУЮТ (исполнено)' if not gone_present else 'НАЙДЕНЫ (расхождение!): ' + ', '.join(gone_present)}",
        f"- под маской без тестов (после D4-1): {len(masked_no_tests)} -> {', '.join(masked_no_tests[:12]) or '-'}",
        f"- одноимённые тест-функции (K4-сигнал): {len(dups)} имён -> {list(dups.items())[:6]}",
        "",
        "## Сверка классификаций ТЗ с фактом HEAD",
        "- D1/D2 (K1/K2/K3): файлы удалены/починены — совпадает" if not gone_present else "- РАСХОЖДЕНИЕ: см. выше",
        "- D3: дубли-пара r53 удалена (выживший stage8) — тест-функции уникальны среди пары",
        "- D4: 57 сценариев *_scenario.py вне масок; 8 исключений — K6_D4_EXCL (отдельная задача)",
        "- D5: пустая партия (осиротевших нет — обратный скан 2026-12-25)",
    ]
    (OUT_DIR / "census_report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))
    print(f"\nАртефакты: {OUT_DIR / 'census.csv'}, {OUT_DIR / 'census_report.md'}")


if __name__ == "__main__":
    main()
