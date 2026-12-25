# path: backend/tests/micro/test_refusal_builder.py
# Назначение: ADR-O-454A.2 (шаг Д) — перебор-тест резервного конструктора
#   отказа. Три независимых свойства (уточнение Мастера): (1) грамматическое
#   покрытие gender; (2) семантическая совместимость — слот выбирается
#   функцией от SpeechActSpec, а не случаем; (3) безопасность текста —
#   клаузы без лемм секретов и имён канона (они возвращаются при
#   secret_leak напрямую, минуя повторную валидацию). Плюс: детерминизм
#   md5-ключа, реальное разнообразие сборок (перебором, не декларацией),
#   закрытость ключей слотов (опечатка ключа не должна молча уводить
#   фразу в архетип).
# Зависимости: refusal_builder, speech_act, lived_recall._summary_lemmas,
#   config/npc/voice_clauses.json, config/npc/individuals/*.json.
# Основные сущности: test_*.

import json
import re
import sys
from pathlib import Path

_BACKEND = Path(__file__).resolve().parents[2]
for _p in (str(_BACKEND), str(_BACKEND / "tests")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from app.core.config import BASE_DIR
from app.services.verbalization.refusal_builder import (
    build_refusal,
    enumerate_refusals,
    load_clauses,
)
from app.services.verbalization.speech_act import SpeechActSpec, spec_for_verdict

DATA = load_clauses()
NPC_IDS = sorted(k for k in DATA if not k.startswith("_"))

# Допустимые ключи слотов — в точности значения осей SpeechActSpec (Г.2).
_CORE_KEYS = {"холод", "страх", "раздражение", "смущение"}
_REASON_KEYS = {"не моё дело", "не могу говорить", "страх последствий", "не знаю"}
_ADDRESS_KEYS = {"чужой", "настороженный", "свой"}


def _all_clauses() -> list:
    """Все строки-клаузы данных (листья; ключи словарей — не реплики)."""
    out: list = []

    def _collect(node: object) -> None:
        if isinstance(node, dict):
            for v in node.values():
                _collect(v)
        elif isinstance(node, list):
            for v in node:
                _collect(v)
        elif isinstance(node, str):
            out.append(node)

    for key, node in DATA.items():
        if key == "_meta":
            continue
        _collect(node)
    return out


# --- (1) грамматическое покрытие: перебор всех сборок каждого NPC ---


def test_every_build_is_wellformed_for_both_genders() -> None:
    for npc in NPC_IDS:
        for gender in ("male", "female"):
            for text in enumerate_refusals(npc, gender, data=DATA):
                assert text, (npc, gender)
                assert text[0].isupper(), (npc, text)
                assert text[-1] in ".!?", (npc, text)
                assert "  " not in text, (npc, text)
                assert " ," not in text and " ." not in text, (npc, text)
                assert ",," not in text, (npc, text)
                # «...» (запинки) разрешены, случайные «..» — нет
                assert not re.search(r"(?<!\.)\.\.(?!\.)", text), (npc, text)
                assert text.count("«") == text.count("»"), (npc, text)


def test_gender_pair_selection() -> None:
    data = {
        "_archetype": {
            "core": {"холод": [{"m": "Я бы не сказал.", "f": "Я бы не сказала."}]},
        }
    }
    spec = spec_for_verdict("withhold")
    assert build_refusal(spec, "x", "male", "k1", data=data) == "Я бы не сказал."
    assert build_refusal(spec, "x", "female", "k1", data=data) == "Я бы не сказала."


def test_pymorphy_parses_all_clause_words() -> None:
    """Орфография-лайт (Р3b): каждое слово разбирается словарём; исключения —
    междометия из авторских манер ( перечислены явно, не «на всякий случай»)."""
    try:
        import pymorphy3
    except ImportError:
        import pytest

        pytest.skip("pymorphy3 недоступен")
    morph = pymorphy3.MorphAnalyzer()
    allowed = {"ааа", "кхм", "э-э-э", "э", "ой", "ох", "ах"}
    for clause in _all_clauses():
        for raw in re.findall(r"[а-яё-]+", clause.lower()):
            word = raw.strip("-")
            if not word or word in allowed:
                continue
            if not morph.parse(word):
                raise AssertionError(f"слово не разбирается: {word!r} в {clause!r}")


# --- (2) семантическая совместимость: слот — функция от spec ---


def test_core_follows_emotion_not_chance() -> None:
    data = {"_archetype": {"core": {"холод": ["ХОЛОДНАЯ."], "страх": ["СТРАШНАЯ."]}}}
    cold = SpeechActSpec(act="withhold", emotion="холод")
    fear = SpeechActSpec(act="withhold", emotion="страх")
    assert build_refusal(cold, "x", "male", "k", data=data) == "ХОЛОДНАЯ."
    assert build_refusal(fear, "x", "male", "k", data=data) == "СТРАШНАЯ."


def test_reason_and_address_follow_spec() -> None:
    data = {
        "_archetype": {
            "core": {"холод": ["Ядро."]},
            "reason": {"не моё дело": ["НЕМОЁ."], "не могу говорить": ["НЕМОГУ."]},
            "address": {"чужой": ["ЧУЖОЙ"], "свой": ["СВОЙ"]},
            "close": ["Финал."],
        }
    }
    a = build_refusal(
        SpeechActSpec(act="withhold", emotion="холод", basis="не моё дело", address_form="чужой"),
        "x",
        "male",
        "k",
        data=data,
    )
    b = build_refusal(
        SpeechActSpec(act="withhold", emotion="холод", basis="не могу говорить", address_form="свой"),
        "x",
        "male",
        "k",
        data=data,
    )
    assert a == "ЧУЖОЙ, Ядро. НЕМОЁ. Финал."
    assert b == "СВОЙ, Ядро. НЕМОГУ. Финал."


def test_data_keys_are_from_closed_sets() -> None:
    """Опечатка ключа («страх последсивий») не должна молча уходить в архетип."""
    for npc in NPC_IDS:
        prof = DATA[npc]
        for k in prof.get("core", {}):
            assert k in _CORE_KEYS, (npc, k)
        for k in prof.get("reason", {}):
            assert k in _REASON_KEYS, (npc, k)
        for k in prof.get("address", {}):
            assert k in _ADDRESS_KEYS, (npc, k)


def test_archetype_is_complete() -> None:
    """Архетип полный: без него «пустая сборка» стала бы возможной."""
    arch = DATA["_archetype"]
    assert set(arch["core"]) == _CORE_KEYS
    assert set(arch["reason"]) == _REASON_KEYS
    assert arch["close"]


# --- (3) безопасность: клаузы не несут секретов и имён канона ---


def test_clauses_leak_nothing() -> None:
    from app.services.verbalization.lived_recall import _summary_lemmas

    secrets_texts: list = []
    names: set = set()
    indiv = BASE_DIR / "config" / "npc" / "individuals"
    for path in sorted(indiv.glob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        for field in ("private_backstory", "hidden_truth", "author_notes"):
            v = data.get(field)
            if isinstance(v, str):
                secrets_texts.append(v)
            elif isinstance(v, list):
                secrets_texts.extend(str(x) for x in v)
        if data.get("name"):
            names.add(str(data["name"]).lower())
        for f in data.get("name_forms", []) or []:
            names.add(str(f).lower())

    forbidden: set = set()
    for t in secrets_texts:
        forbidden |= {l for l in _summary_lemmas(t.lower()) if len(l) >= 6}
    # Секретно = есть в закрытых полях и НЕ звучит в публичных полях ни
    # одного NPC (description/backstory/voice_profile произносятся в игре
    # легально): слово из публичного слоя не может быть утечкой.
    public_texts: list = []
    for path in sorted(indiv.glob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        for field in ("description", "backstory", "voice_profile"):
            v = data.get(field)
            if isinstance(v, str):
                public_texts.append(v)
            elif isinstance(v, list):
                public_texts.extend(str(x) for x in v)
    public: set = set()
    for t in public_texts:
        public |= _summary_lemmas(t.lower())
    forbidden -= public
    # Общие слова речевого обмена — не секреты: без этого стоп-листа решето
    # запрещало бы сам акт отказа («я не могу об этом говорить»).
    forbidden -= {
        "говорить",
        "сказать",
        "рассказать",
        "спрашивать",
        "спросить",
        "знать",
        "вопрос",
        "отвечать",
        "ответить",
        "молчать",
        "хотеть",
        "делать",
    }

    for clause in _all_clauses():
        low = clause.lower()
        for w in names:
            if w and w in low:
                raise AssertionError(f"имя персонажа в клаузе: {w!r} -> {clause!r}")
        for l in forbidden:
            if l in low:
                raise AssertionError(f"лемма секрета в клаузе: {l!r} -> {clause!r}")


# --- детерминизм и реальное разнообразие (перебором) ---


def test_same_key_same_refusal() -> None:
    spec = SpeechActSpec(act="withhold", emotion="страх", basis="не могу говорить", address_form="чужой")
    for npc in NPC_IDS:
        assert build_refusal(spec, npc, "male", "K", data=DATA) == build_refusal(
            spec, npc, "male", "K", data=DATA
        )


def test_variety_is_real_for_every_npc() -> None:
    """Разные ключи дают разные сборки; порог — минимальная честная планка,
    фактическое число уникальных сборок считается перебором (см. отчёт)."""
    spec = SpeechActSpec(act="withhold", emotion="страх", basis="не могу говорить", address_form="чужой")
    for npc in NPC_IDS:
        variants = {build_refusal(spec, npc, "male", f"k{i}", data=DATA) for i in range(100)}
        assert len(variants) >= 3, (npc, len(variants))


def test_build_stays_within_enumerated_combinations() -> None:
    """Замкнутость: любая сборка конструктора — из перебора допустимых."""
    import itertools

    emotions = ["холод", "страх", "раздражение", "смущение", None]
    bases = ["не моё дело", "не могу говорить", "страх последствий", "не знаю", None]
    forms = ["чужой", "настороженный", "свой", None]
    for npc in NPC_IDS:
        allowed = set(enumerate_refusals(npc, "male", data=DATA))
        for em, bs, fm in itertools.product(emotions, bases, forms):
            spec = SpeechActSpec(act="withhold", emotion=em, basis=bs, address_form=fm)
            for i in range(20):
                text = build_refusal(spec, npc, "male", f"{npc}:{i}", data=DATA)
                assert text in allowed, (npc, text)


def test_generic_voice_fallback_works() -> None:
    """Новый NPC без персонального профиля — архетипный пул (инвариант 5:
    без ручного наполнения библиотек), сборка валидна."""
    spec = SpeechActSpec(act="withhold", emotion="страх", basis="не могу говорить")
    text = build_refusal(spec, "somebody_new", "female", "k1")
    assert text and text[-1] in ".!?"
    assert text in set(enumerate_refusals("somebody_new", "female"))
