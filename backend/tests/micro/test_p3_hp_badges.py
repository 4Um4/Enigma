# path: backend/tests/micro/test_p3_hp_badges.py
# Назначение: страж П3 «полоска ОЗ + слово» (ТЗ PROBE-01 §17.15, вердикт
#   Мастера 2026-12-29 «всё одобряю»). (1) NPCPositionDTO несёт hp/max_hp —
#   проекция SSOT body_state (ADR-HP-UNIFICATION); None = данные не дошли —
#   фронт не рисует (неизвестность не маскируется здоровьем). (2) Писец
#   world_snapshot_builder берёт hp из all_npcs_raw (живые NPC с body_state).
#   (3) Шкала слов — данные (i18n.HEALTH_SCALE), слова: Здоров/Плохо/Ранен/
#   Херово/Полуобморок; нет данных → пусто, не «Здоров».
# Зависимости: pytest; frontend/i18n (словарь — чистый python, без pygame).
# Основные сущности: test_dto_hp_fields, test_writer_projects_body_state,
#   test_health_word_scale, test_health_word_missing_data.

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Dict, List

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[3]


def test_dto_hp_fields() -> None:
    """NPCPositionDTO: hp/max_hp — Optional[int], дефолт None (frozen-расширение:
    старый код, не читающий поля, не ломается)."""
    sys.path.insert(0, str(_REPO_ROOT / "backend"))
    try:
        from app.domain.snapshot import NPCPositionDTO

        dto = NPCPositionDTO(
            npc_id="thief_shadow",
            local_position={"x": 1.0, "y": 2.0},
            location_id="tavern",
        )
        assert dto.hp is None and dto.max_hp is None  # дефолт: неизвестность
        dto2 = NPCPositionDTO(
            npc_id="maid_lusya",
            local_position={"x": 0.0, "y": 0.0},
            location_id="tavern",
            hp=75,
            max_hp=100,
        )
        assert dto2.hp == 75 and dto2.max_hp == 100
    finally:
        sys.path.remove(str(_REPO_ROOT / "backend"))


def test_writer_projects_body_state() -> None:
    """Писец: hp/max_hp в DTO ← body_state из all_npcs_raw; NPC без body_state
    → None (не 100-магия); мёртвый (0 hp) → 0, не None."""
    sys.path.insert(0, str(_REPO_ROOT / "backend"))
    try:
        from app.services.integration.world_snapshot_builder import WorldSnapshotBuilder

        scene_state: Dict[str, Any] = {
            "location_id": "tavern",
            "npc_positions": {
                "thief_shadow": {
                    "local_position": {"x": 1.0, "y": 1.0},
                    "name": "Тень",
                    "display_name": "Тень",
                },
                "maid_lusya": {
                    "local_position": {"x": 2.0, "y": 2.0},
                    "name": "Люся",
                    "display_name": "Люся",
                },
            },
        }
        all_npcs: List[Dict[str, Any]] = [
            {
                "npc_id": "thief_shadow",
                "body_state": {"current_hp": 40, "max_hp": 100},
            },
            # Люся без body_state (страховка не сработала) → None
            {"npc_id": "maid_lusya"},
        ]
        snapshot = WorldSnapshotBuilder().build(scene_state=scene_state, tick=1, all_npcs_raw=all_npcs)
        shadow = snapshot.npc_positions["thief_shadow"]
        lusya = snapshot.npc_positions["maid_lusya"]
        assert shadow.hp == 40 and shadow.max_hp == 100
        assert lusya.hp is None and lusya.max_hp is None
    finally:
        sys.path.remove(str(_REPO_ROOT / "backend"))


def test_health_word_scale() -> None:
    """Шкала слов — данные: 100% → Здоров, 61% → Плохо, 31% → Ранен,
    6% → Херово, 1% → Полуобморок. Слова — вердикт Мастера 2026-12-28."""
    sys.path.insert(0, str(_REPO_ROOT / "frontend"))
    try:
        from i18n import health_word

        assert health_word(100, 100) == "Здоров"
        assert health_word(95, 100) == "Здоров"
        assert health_word(61, 100) == "Плохо"
        assert health_word(31, 100) == "Ранен"
        assert health_word(6, 100) == "Херово"
        assert health_word(1, 100) == "Полуобморок"
        assert health_word(0, 100) == "Полуобморок"
    finally:
        sys.path.remove(str(_REPO_ROOT / "frontend"))


def test_health_word_missing_data() -> None:
    """Нет данных (None / max 0) → пусто: неизвестность не маскируется
    «Здоров» (§17.15: эпистемическая честность)."""
    sys.path.insert(0, str(_REPO_ROOT / "frontend"))
    try:
        from i18n import health_word

        assert health_word(None, 100) == ""
        assert health_word(50, None) == ""
        assert health_word(50, 0) == ""
    finally:
        sys.path.remove(str(_REPO_ROOT / "frontend"))


@pytest.mark.parametrize(
    "hp,max_hp,word",
    [
        (100, 100, "Здоров"),
        (59, 100, "Ранен"),  # граница 0.60: 59/100 → Ранен
        (60, 100, "Плохо"),  # ровно 0.60 → Плохо (доля > 0.60 ложь, ≥ следующего)
    ],
)
def test_health_word_thresholds(hp: int, max_hp: int, word: str) -> None:
    """Пороги шкалы: доля > 0.60 → Плохо; доля = 0.60 → падает в следующий
    (строгое неравенство в HEALTH_SCALE)."""
    sys.path.insert(0, str(_REPO_ROOT / "frontend"))
    try:
        from i18n import health_word

        assert health_word(hp, max_hp) == word
    finally:
        sys.path.remove(str(_REPO_ROOT / "frontend"))
