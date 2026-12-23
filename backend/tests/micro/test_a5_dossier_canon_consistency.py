# path: /project/backend/tests/micro/test_a5_dossier_canon_consistency.py
# Назначение: гвард А5 «единство прошлого» — досье NPC не противоречат канону (Все.md — вершина).
# Зависимости: pytest; config/npc/individuals/*.json; docs/Автобиографии персонажей/Все.md.
# Основные сущности: test_dossier_json_valid, test_canon_markers_present,
#   test_contradiction_markers_absent, test_secret_fields_discipline, test_vse_md_shadow_age.

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
DOSSIERS = ROOT / "config" / "npc" / "individuals"
VSE = ROOT / "docs" / "Автобиографии персонажей" / "Все.md"
NPCS = {
    "borko": "guard_borko",
    "goran": "merchant_goran",
    "lusya": "maid_lusya",
    "orm": "blacksmith_orm",
    "shadow": "thief_shadow",
    "tornin": "tavern_keeper_tornin",
}


def _dossier(npc_id: str) -> dict:
    return json.loads((DOSSIERS / (npc_id + ".json")).read_text(encoding="utf-8"))


def _all_text(d: dict) -> str:
    parts = [d.get("backstory", ""), d.get("private_backstory", "")]
    parts += [str(e.get("summary", "")) for e in d.get("origin_events", [])]
    return "\n".join(parts)


def test_dossier_json_valid() -> None:
    for file_name, npc_id in NPCS.items():
        d = _dossier(file_name)
        assert d.get("id") == npc_id
        assert d.get("backstory")


def test_canon_markers_present() -> None:
    # ключевые канон-факты (проекция Все.md) присутствуют в досье
    assert "девяти лет" in _dossier("lusya")["backstory"]
    assert "Не женился" in _dossier("borko")["backstory"]
    assert "третьего ранга" in _dossier("goran")["backstory"]
    assert "Лейтенант" in _dossier("shadow")["backstory"]
    assert "двадцать лет назад" in _dossier("orm")["backstory"]
    assert "на сбережения" in _dossier("tornin")["backstory"]


def test_contradiction_markers_absent() -> None:
    # маркеры устаревших черновиков запрещены (реестр А6; вердикты Мастера 2026-12-24)
    banned = {
        "lusya": ["три года"],
        "tornin": ["драка три года назад", "занял у гильдии воров 500"],
        "orm": ["изменял", "Год назад Торнин", "десять лет назад"],
        "borko": ["5 золотых в месяц"],
        "goran": ["подкупал стражника"],
    }
    for npc, markers in banned.items():
        text = _all_text(_dossier(npc))
        for marker in markers:
            assert marker not in text, npc + ": противоречие канону: " + marker


def test_secret_fields_discipline() -> None:
    # DEF-2: у секретных origin_events заполнены known_by/hidden_from
    for npc in NPCS:
        for e in _dossier(npc).get("origin_events", []):
            if e.get("is_secret"):
                assert e.get("known_by"), npc + ": known_by пуст"
                assert "hidden_from" in e, npc + ": hidden_from нет"


def test_vse_md_shadow_age() -> None:
    # вердикт Мастера 2026-12-24: Тень 35, не 60
    shadow = VSE.read_text(encoding="utf-8").split("## ТЕНЬ")[1].split("## КАРТА ПРАВДЫ")[0]
    assert "35 лет" in shadow
    assert "60 лет" not in shadow
