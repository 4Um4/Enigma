# path: backend/tests/micro/test_p4_desire_seed.py
# Назначение: п.4 подшаг 1 — авторский посев DESIRE_SEED: AUTHOR-provenance,
#   origin_ref на канонную запись, идемпотентность, FANTASY_SEED только в памяти.
# Зависимости: domain.desire, domain.chronicle, chronicle_seeder, npc_loader, BASE_DIR.
# Основные сущности: DesireSource.AUTHOR, EntryKind.FANTASY_SEED,
#                    build_seed_desires, _apply_chronicle_seed_to_dict.

import io
import json
import os

from app.core.config import BASE_DIR
from app.domain.chronicle import EntryKind
from app.domain.desire import Desire, DesireSource
from app.services.chronicle import chronicle_seeder as cseed


def test_author_source_exists() -> None:
    assert DesireSource.AUTHOR.value == "author"


def test_fantasy_seed_kind_exists() -> None:
    assert EntryKind.FANTASY_SEED.value == "FANTASY_SEED"


def _desires(npc):
    doc = cseed.canonical_chronicle(npc)
    return cseed.build_seed_desires(npc, doc)


def test_lusya_three_desires() -> None:
    ds = _desires("maid_lusya")
    subjects = {d["subject_class"]: d for d in ds}
    assert set(subjects) == {"escape", "safety", "career"}
    assert abs(subjects["escape"]["urgency"] - 0.6) < 1e-6
    assert abs(subjects["safety"]["urgency"] - 0.5) < 1e-6
    assert abs(subjects["career"]["urgency"] - 0.4) < 1e-6


def test_author_provenance_with_origin_ref() -> None:
    ds = _desires("maid_lusya")
    for d in ds:
        pv = d["provenance"]
        assert len(pv) == 1
        assert pv[0]["source"] == "author"
        assert pv[0]["origin_ref"].startswith("chronicle:")
        assert len(pv[0]["origin_ref"]) > len("chronicle:")


def test_desire_roundtrip() -> None:
    d = _desires("maid_lusya")[0]
    obj = Desire.from_dict(d)
    assert obj.subject_class == d["subject_class"]
    assert obj.provenance[0].source is DesireSource.AUTHOR


def test_fantasy_never_in_desires() -> None:
    # Вердикт Ж-4: фантазия Борко не создаёт поведенческого носителя.
    assert _desires("guard_borko") == []


def test_fantasy_in_memories() -> None:
    doc = cseed.canonical_chronicle("guard_borko")
    mems = cseed.build_seed_memories("guard_borko", doc)
    kinds = [m.event_type for m in mems]
    assert "fantasy" in kinds
    assert "desire" not in kinds


def test_desire_memories_present() -> None:
    doc = cseed.canonical_chronicle("maid_lusya")
    mems = cseed.build_seed_memories("maid_lusya", doc)
    kinds = [m.event_type for m in mems]
    assert kinds.count("desire") == 3
    assert "fantasy" not in kinds
    for m in mems:
        if m.event_type == "desire":
            assert m.provenance == "chronicle"
            assert "desire" in m.tags


def test_idempotent_apply() -> None:
    from app.services.npc.npc_loader import _apply_chronicle_seed_to_dict

    raw = {
        "id": "maid_lusya",
        "desires": [
            {
                "desire_id": "d:escape",
                "subject_class": "escape",
                "urgency": 0.95,
                "target_class": "south_place",
                "provenance": [{"source": "author", "weight": 1.0, "origin_ref": "chronicle:x"}],
                "born_tick": 0,
                "last_fulfilled_tick": -1,
                "weight": 1.0,
                "learned_from": [],
            }
        ],
    }
    psyche = {}
    _apply_chronicle_seed_to_dict(raw, psyche)
    ids = [d["desire_id"] for d in raw["desires"]]
    assert ids.count("d:escape") == 1
    esc = next(d for d in raw["desires"] if d["desire_id"] == "d:escape")
    assert abs(esc["urgency"] - 0.95) < 1e-6  # runtime-состояние не сброшено
    assert "d:career" in ids  # недостающее добавлено
    _apply_chronicle_seed_to_dict(raw, psyche)
    assert len(raw["desires"]) == 3  # повтор — без дублей


def _canon_path(npc):
    # pytest работает из backend/: каноны — от корня проекта (BASE_DIR
    # или его родитель — прецедент N1 FIX game_loop).
    for root in (str(BASE_DIR), str(BASE_DIR.parent)):
        cand = os.path.join(root, "config", "npc", "chronicles", "%s.json" % npc)
        if os.path.exists(cand):
            return cand
    raise AssertionError("канон %s не найден от BASE_DIR=%s" % (npc, BASE_DIR))


def test_canon_files_valid() -> None:
    for npc in ("maid_lusya", "guard_borko"):
        data = json.load(io.open(_canon_path(npc), encoding="utf-8-sig"))
        entries = data["entries"]
        ids = [e["entry_id"] for e in entries]
        assert len(ids) == len(set(ids))
        for e in entries:
            assert e["kind"] in {k.value for k in EntryKind}
