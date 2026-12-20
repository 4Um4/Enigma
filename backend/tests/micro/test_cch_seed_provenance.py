# path: backend/tests/micro/test_cch_seed_provenance.py
# Назначение: Ш2 Фазы 2 приёмника — контракт происхождения сидовых воспоминаний:
#   сеются только авторские записи (AUTHOR_OK): жизненные сиды несут
#   provenance="legacy" + тег chronicle:<entry_id> (словарь 4.3/этап-7);
#   авторские desire/fantasy несут provenance="chronicle" + тег типа
#   (п.4 подшаг 1, мини-ADR DesireSource.AUTHOR); LLM_DRAFT не сеется (запрет 1);
#   day <= 0 (прошлое; SENTINEL_DAY=-1000 легален как «дата неизвестна», вердикт S331).
# Зависимости: app.services.chronicle.chronicle_seeder, app.domain.chronicle
# Основные сущности: test_seed_provenance_contract

from app.domain.chronicle import EntryProvenance
from app.services.chronicle.chronicle_seeder import build_seed_memories, canonical_chronicle

_AUTHOR_OK = (EntryProvenance.AUTHOR_CONFIRMED, EntryProvenance.AUTHOR_AUTHORED)


def test_seed_provenance_contract() -> None:
    doc = canonical_chronicle("maid_lusya")
    assert doc is not None, "канон Люси обязан существовать в данных репозитория"
    mems = build_seed_memories("maid_lusya", doc)
    assert mems, "сеялка обязана дать воспоминания из канона Люси"

    author_ids = {e.entry_id for e in doc.entries if e.provenance in _AUTHOR_OK}
    assert author_ids, "в каноне Люси должны быть авторские записи"

    _AUTHOR_TYPES = ("desire", "fantasy")
    for m in mems:
        etype = str(getattr(m, "event_type", "") or "").lower()
        tags = getattr(m, "tags", ()) or ()
        day = getattr(m, "day", 0)
        assert day <= 0, f"сид прошлого обязан иметь day<=0, получено {day}"
        if etype in _AUTHOR_TYPES:
            # п.4 подшаг 1: авторские желания/фантазии — происхождение
            # 'chronicle' (мини-ADR DesireSource.AUTHOR); ссылка на канонную
            # запись живёт в npc["desires"].provenance, не в тегах памяти.
            assert getattr(m, "provenance", None) == "chronicle", (
                f"авторский сид обязан быть provenance='chronicle': {m!r}"
            )
            assert etype in {str(t) for t in tags}, (
                f"авторский сид обязан нести тег '{etype}': {m!r}"
            )
        else:
            assert getattr(m, "provenance", None) == "legacy", (
                f"жизненный сид обязан быть provenance='legacy': {m!r}"
            )
            refs = [str(t) for t in tags if str(t).startswith("chronicle:")]
            assert refs, f"сид обязан нести тег chronicle:<id>: {m!r}"
            for ref in refs:
                entry_id = ref.split(":", 1)[1]
                assert entry_id in author_ids, (
                    f"тег {ref} ссылается не на авторскую запись — LLM_DRAFT просочился"
                )