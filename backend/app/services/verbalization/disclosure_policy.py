# path: backend/app/services/verbalization/disclosure_policy.py
# Назначение: вычисляемая секретность (п.3 ревизии 2026-12-21, вердикт
#   Мастера «знание × цена раскрытия»): чувствительность определяется по
#   тексту записи (категория), доверию к спрашивающему и участию
#   спрашивающего в событии. Одна политика для DM-канала и lived-канала;
#   результат не хранится. Флажок is_secret остаётся fast-path частным
#   случаем, источником истины больше не является.
# Зависимости: typing (без внешних).
# Основные сущности: classify_category(), disclosure_policy(),
#   GUARD_DIRECTIVE (единый текст директивы охраны, K22-7).

from typing import Collection, Optional

# Категории: (имя, базовая цена, стемы для lowered-текста).
# Таблица сверена с сидами AUTHOR_CONFIRMED-канона (canon-sweep тест).
_CATEGORY_KEYWORDS: tuple[tuple[str, float, tuple[str, ...]], ...] = (
    # «спит с»/«подглядыва» — эвфемистическая формулировка насилия (урок
    # live-проверки 2026-12-21: сид А7-канона без слова «насиловал»).
    ("насилие", 0.9, ("насилova".replace("ova", "ова"), "изнасилова", "насилие", "спит с", "подглядыва")),
    (
        "преступление",
        0.7,
        ("убил", "убит", "убить", "убийств", "украл", "краден", "воровств", "контрабанд", "криминал"),
    ),
    ("предательство", 0.7, ("предал", "сдал", "сдаст", "шантаж", "следит")),
    ("организация", 0.7, ("гильди", "тайн", "подвал", "лаз", "продает информаци")),
    ("стыд", 0.6, ("стыд", "не говорит", "не рассказывает")),
)

# Пороги цены: <0.5 disclose; 0.5-0.8 mask; >=0.8 withhold.
_T_DISCLOSE = 0.5
_T_WITHHOLD = 0.8
# Прецеденты существующих порогов: V1_T_REVEAL=50.0 (P6), K17=20.0.
_TRUST_REVEAL = 50.0
_TRUST_STRANGER = 20.0
_STRANGER_STEP = 0.15
_KNOWN_DISCOUNT = 0.5

GUARD_DIRECTIVE = (
    "[ТАЙНА — ПРАВИЛО ЭТОЙ РЕПЛИКИ] Собеседник — посторонний, ты ему не доверяешь. "
    "Твои тайные дела (гильдии, преступное, дела мастеров) и членство в организациях — "
    "это то, что ты скрываешь: если спросят о них прямо или намёком — не подтверждай "
    "и не отрицай в лоб; отшутись, соври правдоподобно или мягко уведи тему. Выдав "
    "тайну постороннему, ты ставишь под удар самого себя. "
    "ВСЁ ОСТАЛЬНОЕ — не тайна: на обычные вопросы (кто здесь кто, где человек, что "
    "ты тут делаешь, что происходит вокруг) отвечай прямо, по существу и живо — как "
    "человек отвечает гостю в таверне. Отвечать невпопад, игнорировать вопрос или "
    "уходить в болтовню о погоде — НЕЛЬЗЯ: тебе задали вопрос — дай на него ответ.\n"
)


def classify_category(summary: str) -> tuple[str, float]:
    """(категория, базовая цена) по тексту записи; ("", 0.0) — обычное."""
    s = str(summary or "").lower()
    for name, price, words in _CATEGORY_KEYWORDS:
        for w in words:
            if w in s:
                return name, price
    return "", 0.0


def disclosure_policy(
    summary: str,
    asker_id: str = "",
    known_ids: Collection[str] = frozenset(),
    trust: Optional[float] = None,
) -> str:
    """Решение раскрытия: "disclose" | "mask" | "withhold".

    Контракт: чистая функция; входы не мутируются; результат не хранится.
    trust — 0..100 (RelationshipStore) или None (данных нет).
    """
    category, price = classify_category(summary)
    if not category:
        return "disclose"
    if asker_id and asker_id in {str(k) for k in known_ids}:
        price -= _KNOWN_DISCOUNT
    if trust is None:
        price += _STRANGER_STEP
    elif trust >= _TRUST_REVEAL:
        price -= _STRANGER_STEP
    elif trust < _TRUST_STRANGER:
        price += _STRANGER_STEP
    if price < _T_DISCLOSE:
        return "disclose"
    if price < _T_WITHHOLD:
        return "mask"
    return "withhold"
