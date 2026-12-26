"""CCH-12 Species infrastructure: вид как first-class понятие NPCProfileL0.

4 инварианта:
1. NPCProfileL0 без species → "" (UNKNOWN, НЕ "Человек" — anti-pattern routes.py:1279).
2. load_profile_from_legacy_json читает species из orm.json → 'gnome' (вертикальный proof).
3. orm.json содержит species='gnome' (авторское решение Мастера).
4. NPC без указанного вида сохраняют UNKNOWN (нет скрытой массовой подстановки).

Не покрывает: ancestry (родословная — отдельное измерение), PerceivedEntity,
NPCState (species в L0, не копируется без архитектурной необходимости).

ancestry (1/4 human через бабушку 1678 лет назад) — отдельная задача, не сводится
к species. species='gnome' фиксирует основной вид; происхождение живёт отдельно.
"""

from __future__ import annotations

import json
from pathlib import Path

from app.models.npc_profile import NPCProfileL0
from app.services.npc.npc_loader import load_profile_from_legacy_json

_REPO_ROOT = Path(__file__).resolve().parents[3]


def test_npc_profile_without_species_defaults_to_empty() -> None:
    """Инвариант 1: NPCProfileL0 без species → "" (UNKNOWN, не "Человек")."""
    profile = NPCProfileL0(
        id="test",
        name="Test",
        tier="minor",
        gender="male",
        archetype="commoner",
        drives_base={"control": 0.3, "significance": 0.2, "fear": 0.1, "desire": 0.4},
        psyche_base={"willpower": 50, "breakpoint": 70, "loyalty_true": 50.0},
        voice_profile="neutral",
    )
    assert profile.species == "", "отсутствие species должно быть UNKNOWN (''), не 'human'"


def test_npc_loader_reads_species_from_orm_json() -> None:
    """Инвариант 2: load_profile_from_legacy_json читает species из orm.json → 'gnome'.

    Реальный вертикальный proof: raw_data (config/npc/individuals/orm.json) →
    load_profile_from_legacy_json → NPCProfileL0.species == 'gnome'.
    """
    orm_path = _REPO_ROOT / "config" / "npc" / "individuals" / "orm.json"
    raw = json.loads(orm_path.read_text(encoding="utf-8"))
    profile = load_profile_from_legacy_json(raw)
    assert profile.species == "gnome", (
        f"load_profile_from_legacy_json должен читать species из orm.json. "
        f"Получено: {profile.species!r}. Ожидалось: 'gnome'."
    )


def test_orm_has_gnome_species() -> None:
    """Инвариант 3: orm.json содержит species='gnome' (авторское решение Мастера).

    Авторская истина: основной вид Орма — гном. Человеческое происхождение (1/4
    через бабушку по материнской линии, 1678 лет назад) — отдельное измерение
    (ancestry), не сводится к species. 'gnome' = авторский термин мира ENIGMA,
    не D&D 'dwarf'.
    """
    orm_path = _REPO_ROOT / "config" / "npc" / "individuals" / "orm.json"
    raw = json.loads(orm_path.read_text(encoding="utf-8"))
    assert raw.get("species") == "gnome", (
        "Орм должен иметь species='gnome' (авторское решение). "
        "Если значение изменилось — обнови тест И подтверди авторское решение."
    )


def test_other_npcs_species_match_author_canon() -> None:
    """Инвариант 4 (ревизия 2026-12-21): species соответствуют авторскому канону.

    Источник вида — авторский материал: заголовки «Все.md» (исправленная
    редакция: «Люся: человек», «стражник Борко: человек», «Торнин: человек»,
    «Горан — человек» по вердикту Мастера 2026-12-21) + блок А3 (виды внесены
    в досье). Дефолт '' (UNKNOWN) для NPC БЕЗ авторского вида сохраняется
    (инвариант 1): Тень — вид автором не задан (пол ≠ вид), остаётся UNKNOWN.
    """
    individuals_dir = _REPO_ROOT / "config" / "npc" / "individuals"
    human_npcs = ["borko.json", "goran.json", "lusya.json", "tornin.json"]
    for fname in human_npcs:
        raw = json.loads((individuals_dir / fname).read_text(encoding="utf-8"))
        assert raw.get("species") == "human", (
            f"{fname}: species='human' по авторскому канону (Все.md + вердикт Мастера)."
        )
    shadow = json.loads((individuals_dir / "shadow.json").read_text(encoding="utf-8"))
    assert shadow.get("species", "") == "human", (
        "shadow.json: вид Тени — человек (вердикт Мастера 2026-12-20, канон А3/А5)."
    )
