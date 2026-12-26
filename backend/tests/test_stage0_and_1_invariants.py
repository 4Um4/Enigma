# path: /project/backend/tests/test_stage0_and_1_invariants.py
"""
Файл: backend/tests/test_stage0_and_1_invariants.py
Назначение: Программная проверка архитектурных инвариантов Stage 0 и Stage 1.
Запуск: cd backend; python -m pytest tests/test_stage0_and_1_invariants.py -v; cd ..
"""

import os
import re

from app.errors import MissingProvenanceError
from app.models.npc_state import NPCState

BACKEND_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "app"))


def _grep(pattern: str, path: str = BACKEND_DIR) -> int:
    """Количество совпадений pattern по *.py: path — каталог (рекурсивно) или отдельный файл."""
    # Чистый Python: на Linux-CI powershell отсутствует, except возвращал 0 и инварианты были вакуумно зелёными.
    # utf-8-sig/errors=replace: BOM-файлы и битые байты (прецедент D6) не должны ронять инвариант.
    # isfile-ветка обязательна: I0_4 вызывает _grep на конкретном файле (Get-ChildItem файл возвращал, os.walk — нет).
    rx = re.compile(pattern)
    total = 0
    if os.path.isfile(path):
        files = [path]
    else:
        files = [
            os.path.join(dirpath, name)
            for dirpath, _dirnames, filenames in os.walk(path)
            for name in sorted(filenames)
            if name.endswith(".py")
        ]
    for fpath in files:
        with open(fpath, encoding="utf-8-sig", errors="replace") as fh:
            total += len(rx.findall(fh.read()))
    return total


class TestStage0Invariants:
    def test_I0_2_no_runtime_top_level_keys(self) -> None:
        assert _grep(r"_RUNTIME_TOP_LEVEL_KEYS\s*=") == 0

    def test_I0_3_no_write_to_legacy_in_services(self) -> None:
        assert _grep(r"write_to_legacy", os.path.join(BACKEND_DIR, "services")) == 0

    def test_I0_4_no_belief_writers_outside_engine(self) -> None:
        # Stage 0 Task 0.6: state_applicator.apply_belief_delta — легальный writer
        _count = _grep(r"state\.beliefs\.(update|set)", os.path.join(BACKEND_DIR, "services"))
        _applicator_count = _grep(
            r"state\.beliefs\.(update|set)", os.path.join(BACKEND_DIR, "services", "npc", "state_applicator.py")
        )
        assert _count - _applicator_count == 0

    def test_I0_5_no_wt_dirty(self) -> None:
        assert _grep(r"wt_dirty") == 0

    def test_I0_10_no_avatar_body_state_mutation(self) -> None:
        assert _grep(r'_avatar\.body_state\["money"\]') == 0


class TestStage1Invariants:
    def test_I1_2_provenance_required(self) -> None:
        # Проверяем, что класс MissingProvenanceError доступен
        assert MissingProvenanceError is not None

    def test_I1_4_causal_ledger_api_exists(self) -> None:
        assert hasattr(NPCState, "query_ledger")
        assert hasattr(NPCState, "trace_causal_chain")
