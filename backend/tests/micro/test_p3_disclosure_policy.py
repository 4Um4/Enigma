# path: backend/tests/micro/test_p3_disclosure_policy.py
# Назначение: проверка вычисляемой секретности (п.3 ревизии 2026-12-21):
#   классификатор категорий механически сверяется с AUTHOR_CONFIRMED-каноном
#   (sweep по вхождению подстроки с нормализацией: регистр, ё, дефисы),
#   математика доверия/участия — юнит-кейсами.
# Зависимости: app.services.verbalization.disclosure_policy; канон
#   config/npc/chronicles/*.json.
# Основные сущности: test_classify_*, test_policy_*, test_canon_sweep_*.

import json
from pathlib import Path

from app.services.verbalization.disclosure_policy import classify_category, disclosure_policy

_ROOT = Path(__file__).resolve().parents[3]
_CHRONICLES = _ROOT / "config" / "npc" / "chronicles"


def _norm(s: str) -> str:
    """Нормализация для сверки: регистр, ё, дефисы/тире, неразрывные пробелы."""
    return (
        str(s)
        .lower()
        .replace("ё", "е")
        .replace("\u2011", "-")
        .replace("\u2010", "-")
        .replace("\u2013", "-")
        .replace("\u2014", "-")
        .replace("\u00a0", " ")
    )


def _corpus() -> list[str]:
    """Все сводки канона (сиды AUTHOR_CONFIRMED, без .bak)."""
    out: list[str] = []
    for fp in sorted(_CHRONICLES.glob("*.json")):
        data = json.loads(fp.read_text(encoding="utf-8-sig"))
        for e in data.get("entries", []):
            s = str((e.get("payload") or {}).get("summary", "")).strip()
            if s:
                out.append(s)
    return out


# --- юнит-математика политики ---

def test_classify_innocent() -> None:
    assert classify_category("пришёл из гор") == ("", 0.0)
    assert classify_category("Борку исполнилось 26 лет") == ("", 0.0)


def test_classify_categories() -> None:
    assert classify_category("начал насиловать Люсю")[0] == "насилие"
    assert classify_category("кузнец Орм изнасиловал Люсю в одиннадцать лет")[0] == "насилие"
    assert classify_category("убил двух собирателей гильдии кухонным ножом")[0] == "преступление"
    assert classify_category("начал получать зарплату от Гильдии воров")[0] == "организация"
    assert classify_category("Торнин собирается убить Люсю и членов Гильдии")[0] == "преступление"
    assert classify_category("шантажирует Орма")[0] == "предательство"
    assert classify_category("Люсь следит за Торниным")[0] == "предательство"


def test_policy_euphemism_caught() -> None:
    # Урок live 2026-12-21: эвфемизм насилия без слова «насиловал».
    s = "люся спит с кузнецом ормом, а борко подглядывает"
    assert classify_category(s)[0] == "насилие"
    assert disclosure_policy(s, asker_id="player", trust=None) == "withhold"


def test_policy_stranger_withholds_violence() -> None:
    # насилие 0.9 + незнакомец 0.15 = 1.05 -> withhold (кейс Орм/Люся)
    assert disclosure_policy("начал насиловать Люсю", asker_id="player", trust=None) == "withhold"


def test_policy_trust_edges() -> None:
    # организация 0.7: незнакомец -> 0.85 withhold; доверие >= 50 -> 0.55 mask;
    # доверие < 20 -> 0.85 withhold. Прецеденты V1_T_REVEAL / K17.
    s = "начал получать зарплату от Гильдии воров"
    assert disclosure_policy(s, asker_id="player", trust=None) == "withhold"
    assert disclosure_policy(s, asker_id="player", trust=60.0) == "mask"
    assert disclosure_policy(s, asker_id="player", trust=10.0) == "withhold"


def test_policy_participant_discloses() -> None:
    # преступление 0.7 - участник события 0.5 = 0.2 -> disclose (знающий спрашивает)
    s = "убил двух собирателей гильдии кухонным ножом"
    assert disclosure_policy(s, asker_id="guard_borko", known_ids={"guard_borko"}, trust=None) == "disclose"


# --- canon-sweep: классификатор против AUTHOR_CONFIRMED-канона ---

_MUST_SENSITIVE = (
    'начал насиловать Люсю',
    'кузнец Орм изнасиловал Люсю в одиннадцать лет',
    'застал сцену: кузнец Орм насиловал Люсю',
    'подсел к Орму и заявил: посадит его и сдаст Торнину, если тот не будет сообщать заранее',
    'начал получать зарплату от Гильдии воров',
    'стал членом Гильдии воров',
    'Гильдия дала понять: двойное убийство Торна не существует',
    'связался с Гильдией воров',
    'строил тайный лаз под таверной',
    'убил двух собирателей гильдии кухонным ножом',
    'Торнин собирается убить Люсю и членов Гильдии',
    'попросил кузнеца Орма тайно выковать полуторный меч',
    'Тень получает задание убить гнома-кузнеца Орма',
    'Тень рассказал Люсю про подвал и «большое дело»',
    'Люсь следит за Торниным',
    'Торнину знает лаз в подвале таверны',
    'Криминалам он должен за провал последней поставки',
    'шантажирует Орма',
    'продает информацию обо всех заказах',
    'узнал про заказ Торна на меч против Гильдии'
)

_MUST_INNOCENT = (
    'пришёл из гор',
    'единственный кузнец в посёлке',
    'куёт два меча для Торна и Горана',
    'Борку исполнилось 26 лет',
    'Борко начальник стражи городских ворот',
    'Стражник Борко стал стражником.',
    'Люсь отдали Торну.',
    'открыл таверну',
    'Таверна перейдёт под контроль правительства после смерти Торна.',
    'Семья давит на Горана с женитьбой',
    'Борко работает на угловом столе',
    'вернулся домой и увидел разбитую кружку'
)


def test_canon_sweep_sensitive() -> None:
    corpus = _corpus()
    assert len(corpus) >= 100, f"канон осиротел: {len(corpus)} сидов"
    for s in _MUST_SENSITIVE:
        assert any(_norm(s) in _norm(c) for c in corpus), f"фразы нет в каноне (канон менялся?): {s!r}"
        verdict = disclosure_policy(s, asker_id="player", trust=None)
        assert verdict != "disclose", f"{s!r} не закрыт политикой ({verdict})"


def test_canon_sweep_innocent() -> None:
    corpus = _corpus()
    for s in _MUST_INNOCENT:
        assert any(_norm(s) in _norm(c) for c in corpus), f"фразы нет в каноне (канон менялся?): {s!r}"
        assert disclosure_policy(s, asker_id="player", trust=None) == "disclose", f"{s!r} зря закрыт"


def test_canon_sweep_sane_range() -> None:
    corpus = _corpus()
    sensitive = [s for s in corpus if disclosure_policy(s, asker_id="player", trust=None) != "disclose"]
    assert 20 <= len(sensitive) <= 60, f"классификатор сорвался: {len(sensitive)} из {len(corpus)} закрыто"
