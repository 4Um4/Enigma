# path: backend/tests/micro/test_a5_backstory_canon_guard.py
# Назначение: гвард А5 «единство прошлого» — backstory в досье является
#   проекцией канона: канонические якоря присутствуют, А6-маркеры
#   (противоречащие канону факты) запрещены. Основание — вердикт Мастера
#   2026-12-21 (проекция утверждена автором; долг Горана — Гильдии воров).
# Зависимости: json, pathlib (данные config/npc/individuals).
# Основные сущности: таблица «NPC -> якоря / маркеры» из AUTHOR_CONFIRMED-канона.

import json
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[3]
_INDIVIDUALS = _ROOT / "config" / "npc" / "individuals"

# Якоря и маркеры — из AUTHOR_CONFIRMED канона (config/npc/chronicles/*.json,
# config/npc/autobiographies/*.md) и вердиктов Мастера.
# Ревизия 2026-12-24 (LIFE-1 сессия): канон-вердикт b4bc06da (2026-12-21) —
# «жена Орма умерла 20 лет назад; ночь кружки; лаз Торнина; правило
# деньги-улика у Борко/Горана» — реализован в анкетах; гвард отстал от
# канона (писался 2026-11-15 под старую редакцию): «двадцать лет назад» —
# теперь ЯКОРЬ канона, «десять лет назад» — старый А6-маркер (противоречие).
_EXPECTED = {
    "lusya.json": ["девяти лет", "пять"],
    "borko.json": ["шестнадцати лет", "начальник", "Не женился"],
    "goran.json": ["телеги", "третьего ранга", "обход налогов", "Гильдии воров"],
    "orm.json": ["четвертью", "давно", "двадцать лет назад"],
    "shadow.json": ["Лейтенант", "большое дело", "Борко"],
    "tornin.json": ["штурме", "сбережения", "процентами"],
}
_FORBIDDEN = {
    "lusya.json": ["Три года работает", "три года работает"],
    "borko.json": ["Жена недовольна", "жена недовольна", "ни одного повышения"],
    "goran.json": ["криминалам"],
    "orm.json": ["1678", "десять лет назад"],
    "shadow.json": ["гильдмастер"],
    "tornin.json": ["охраняют"],
}


def _load(npc_file: str) -> dict:
    path = _INDIVIDUALS / npc_file
    assert path.exists(), f"ABORT: досье не найдено: {path}"
    return json.loads(path.read_text(encoding="utf-8-sig"))


def test_a5_dossiers_exist() -> None:
    for npc_file in _EXPECTED:
        assert (_INDIVIDUALS / npc_file).exists(), npc_file


def test_a5_backstory_anchors_present() -> None:
    for npc_file, anchors in _EXPECTED.items():
        backstory = _load(npc_file).get("backstory", "")
        assert backstory, f"{npc_file}: пустой backstory"
        for anchor in anchors:
            assert anchor in backstory, f"{npc_file}: нет якоря канона {anchor!r} в {backstory!r}"


def test_a6_markers_absent() -> None:
    for npc_file, markers in _FORBIDDEN.items():
        backstory = _load(npc_file).get("backstory", "")
        for marker in markers:
            assert marker not in backstory, f"{npc_file}: А6-маркер {marker!r} в {backstory!r}"


def test_a5_backstory_length() -> None:
    for npc_file in _EXPECTED:
        backstory = _load(npc_file).get("backstory", "")
        assert len(backstory) <= 200, f"{npc_file}: backstory длиннее 200 ({len(backstory)})"


def test_a5_shadow_species_human() -> None:
    # Вердикт А1 (2026-12-21): species human x5; Тень — male/human.
    assert _load("shadow.json").get("species") == "human"
