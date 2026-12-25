# path: backend/tests/micro/test_lived_recall.py
# Назначение: Шаг 4 — смысловой recall «прожитой жизни»: «мечтаешь» находит
#   мечту (DESIRE-буст), «сколько ты работаешь» находит факт с датой
#   («около 5 лет» — давность day сидового прихода), прошлое -> эпизод;
#   OTHER инертен (лексика — запасной путь); закрытое политикой -> охрана.
# Зависимости: app.models.npc_state.EventMemory; lived_recall; recall_query.
# Основные сущности: test_duration_around_5_years, test_desire_boost,
#   test_past_boost, test_other_lexical_only, test_suppressed_guard,
#   test_lemma_bridge_case.

from app.domain.recall_query import RecallQuestionKind
from app.models.npc_state import EventMemory
from app.services.verbalization.lived_recall import select_lived_memories

# Сиды канона Люси (Все.md — вершина): приход к Торнину в 9 лет, сейчас 14
# -> day = -(14-9)*365 = -1825; кружка — SENTINEL_DAY (дата не задана автором).
# Сид прихода: «Люсю отдали Торнину» (форма имён — вердикт Мастера 2026-12-24;
# сид канона «Люсь…/Торну» — дефект декомпозитора A7, перегон CCH за Мастером;
# вариант «Гильдия навязала…» закрыт disclosure_policy для постороннего:
# «гильд» -> организация -> withhold).
_M_INDUCT = dict(
    event_type="dialogue", target_id="", emotion_tag="neutral",
    day=-1825, importance=0.8, summary="Люсю отдали Торнину",
)
_M_BEAT = dict(
    event_type="dialogue", target_id="", emotion_tag="negative",
    day=-1000, importance=0.7, summary="Торнин ударил Люсю за разбитую кружку",
)
_M_DREAM = dict(
    event_type="desire", target_id="", emotion_tag="neutral",
    day=-1000, importance=0.7, summary="Мечта: сбежать на юг, где никто её не найдёт.",
)


def _mem(**kw):
    return EventMemory(**kw)


def test_duration_around_5_years() -> None:
    # «сколько ты работаешь» находит «около 5 лет»: top-1 — факт с датой
    # прихода (day=-1825, давность 1825/365 = 5.0); сентинел-запись фактом
    # с датой не является и буст не получает — она проигрывает даже при
    # лексическом совпадении («торни»). Урок r11: давность заземлена в
    # строке («примерно 5 лет назад») — модель цитирует число из канона.
    sel = select_lived_memories(
        (_mem(**_M_INDUCT), _mem(**_M_BEAT)),
        {"сколько", "работаешь", "торнина"},
        {"сколь", "работ", "торни"},
        "", "player", None, RecallQuestionKind.DURATION,
    )
    assert sel.lines, sel
    assert "отдали" in sel.lines[0], sel.lines
    assert "примерно 5 лет назад" in sel.lines[0], sel.lines
    assert round(1825 / 365) == 5


def test_duration_recency_forms() -> None:
    # Счётная форма «год/года/лет» и под-годовая давность.
    from app.services.verbalization.lived_recall import _recency_words

    assert _recency_words(-365) == "примерно 1 год назад"
    assert _recency_words(-730) == "примерно 2 года назад"
    assert _recency_words(-1825) == "примерно 5 лет назад"
    assert _recency_words(-11) == "менее года назад"
    assert _recency_words(-400) == "примерно 1 год назад"


def test_perceptual_tick_events_excluded() -> None:
    # Урок r11: перцептивные события тика (moved/proximity) — сырая
    # перцепция встречи, не «прожитая жизнь»; в lived-блоке они вытесняли
    # автобиографию (сид прихода). Совпадение токенов не тянет их в
    # выборку, даже когда их лексика поднимает score.
    sel = select_lived_memories(
        (
            _mem(
                event_type="npc_proximity_close", target_id="", emotion_tag="neutral",
                day=0, importance=0.5, summary="[npc_proximity_close] maid_lusya",
            ),
            _mem(
                event_type="npc_moved", target_id="", emotion_tag="neutral",
                day=0, importance=0.5, summary="[npc_moved] maid_lusya",
            ),
            _mem(**_M_INDUCT),
        ),
        {"сколько", "работаешь", "торнина", "lusya"},
        {"сколь", "работ", "торни"},
        "", "player", None, RecallQuestionKind.DURATION,
    )
    assert sel.lines, sel
    assert all("npc_proximity" not in ln and "npc_moved" not in ln for ln in sel.lines), sel.lines
    assert "отдали" in sel.lines[0], sel.lines


def test_desire_boost() -> None:
    # «мечтаешь» находит мечту: desire-запись поднимается даже без
    # лексических совпадений с текстом записи.
    sel = select_lived_memories(
        (_mem(**_M_BEAT), _mem(**_M_DREAM)),
        {"мечта", "южн"},
        {"мечт", "южн"},
        "", "player", None, RecallQuestionKind.DESIRE,
    )
    assert sel.lines, sel
    assert "мечта" in sel.lines[0], sel.lines


def test_past_boost() -> None:
    # «что было» поднимает эпизод прошлого (day<0) без лексики.
    sel = select_lived_memories(
        (_mem(**_M_BEAT),), set(), set(), "", "player", None, RecallQuestionKind.PAST
    )
    assert sel.lines and "кружку" in sel.lines[0], sel.lines


def test_other_lexical_only() -> None:
    # вне категорий — только лексика (запасной путь); старая запись без
    # совпадений не поднимается (инертность эталона rules).
    sel = select_lived_memories(
        (_mem(**_M_INDUCT),), set(), set(), "", "player", None, RecallQuestionKind.OTHER
    )
    assert sel.lines == () and sel.suppressed == ()


def test_suppressed_guard() -> None:
    # насилие постороннему: запись закрыта, охрана встаёт (п.3 ревизии)
    sel = select_lived_memories(
        (
            _mem(
                event_type="dialogue", target_id="", emotion_tag="negative",
                day=-365, importance=0.9,
                summary="кузнец Орм изнасиловал Люсю в одиннадцать лет",
            ),
        ),
        {"орма"},
        set(),
        "", "player", None, RecallQuestionKind.PAST,
    )
    assert sel.lines == ()
    assert sel.suppressed and sel.guard_directive.strip()


def test_lemma_bridge_case() -> None:
    # Ш4.3: леммы бьют там, где стем [:5] слеп («дням» против «дня»).
    sel = select_lived_memories(
        (
            _mem(
                event_type="dialogue", target_id="", emotion_tag="neutral",
                day=-1000, importance=0.6, summary="три дня назад была ярмарка у ворот",
            ),
        ),
        {"дням"},
        set(),
        "", "player", None, RecallQuestionKind.OTHER,
    )
    assert sel.lines, "лемма не сработала"


def test_player_verbal_acts_excluded() -> None:
    # В3 (урок r9): реплики игрока (перцептивные копии player_interacts) —
    # не «прожитая жизнь» NPC: они живут в STM-блоке диалога. Совпадение
    # токенов не тянет их в выборку; не-verbal акты игрока (атаки) остаются.
    sel = select_lived_memories(
        (
            _mem(
                event_type="player_interacts", target_id="", emotion_tag="neutral",
                day=-2, importance=0.5, summary="player → guard_borko: где ты работаешь",
            ),
            _mem(
                event_type="player_attacks", target_id="", emotion_tag="negative",
                day=-3, importance=0.9, summary="игрок избил Люсю кулаками",
            ),
        ),
        {"избил", "работаешь"},
        set(),
        "", "player", None, RecallQuestionKind.OTHER,
    )
    assert sel.lines, "не-verbal акт игрока должен остаться в выборке"
    assert "избил" in sel.lines[0], sel.lines
    assert all("работаешь" not in ln for ln in sel.lines), sel.lines
