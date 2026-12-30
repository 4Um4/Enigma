# -*- coding: utf-8 -*-
# path: backend/app/services/verbalization/receptivity_validator.py
# Назначение: NL-8b Receptivity Contract (Веха-1, шаг 3.1; NL-D19): ответ обязан
#             отражать акт адресации — имя на «кто ты?», активность на «что делаешь?»,
#             самочувствие на «как дела?». DEAF-ответ фиксируется (NL-DEAF-метрика).
# Зависимости: re, typing
# Основные сущности: validate_receptivity, ReceptivityVerdict

import re
from dataclasses import dataclass
from typing import Final, Optional

# Паттерны актов адресации (вопроса) → лексика ожидаемого ответа.
# Скелет социальных скриптов §12.3 (карта Ориентира-1): минимальный набор
# адресаций, каждый — с «линией биндинга» (что обязан отразить ответ).
_QUESTION_PATTERNS: Final[tuple[tuple[str, str], ...]] = (
    (r"кто\s+ты|как\s+тебя\s+зовут|твоё\s+имя|твое\s+имя|звать", "identity"),
    (r"что.{0,12}делаешь|чем\s+занят|чем\s+занимаешься", "activity"),
    (r"как\s+дела|как\s+сам|как\s+жизнь|как\s+поживаешь|как\s+самочувствие", "wellbeing"),
    (r"что\s+нового|есть\s+новости|какие\s+новости", "news"),
    (r"где\s+", "place"),
    (r"почему\s+|зачем\s+|отчего\s+", "reason"),
)

# Линии биндинга: ответ обязан содержать лексику темы.
_SELF_REF: Final = re.compile(r"\b(я|меня|мне|мой|моя)\b", re.IGNORECASE)
_ACTIVITY_LEX: Final = re.compile(
    r"(работа|работаю|отдых|отдыхаю|сплю|ем|обедаю|ужинаю|завтракаю|пью|торгу|"
    r"готов|мою|чиню|ку|дежур|патрул|хожу|сидю|стоя|убира|разговор|жду)",
    re.IGNORECASE,
)
_WELLBEING_LEX: Final = re.compile(
    r"(хорош|плох|норм|устал|болит|болен|здоров|рад|груст|тепло|голод|спал|сонн|жив)",
    re.IGNORECASE,
)
_NEWS_LEX: Final = re.compile(
    r"(новост|слух|говорят|рассказ|произош|случил|вчера|сегодня|утром|извест)",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class ReceptivityVerdict:
    """Вердикт биндинга ответа на акт адресации (NL-D19)."""

    bound: bool
    topic: str          # распознанная линия адресации ("identity"/"activity"/...)
    cause: str          # NL-DEAF-атрибуция: какой шов не сработал


def validate_receptivity(
    raw_input: str,
    response_text: str,
    npc_name: str = "",
) -> Optional[ReceptivityVerdict]:
    """Проверяет, отражает ли ответ акт адресации. None = адресации не было
    (реплика-агенда/наблюдение — контракт не применим).

    Не редактирует ответ и не блокирует его: канал NL-DEAF — наблюдаемость
    (счётчик/лог), перегенерация — отдельный вердикт (NL-8 полный гвард, 5.5).
    """
    if not raw_input or not response_text:
        return None
    _low = raw_input.lower()
    topic = ""
    for pat, t in _QUESTION_PATTERNS:
        if re.search(pat, _low):
            topic = t
            break
    if not topic:
        return None

    _resp = response_text or ""
    if topic == "identity":
        # Ответ обязан быть само-референтным и содержать имя (или честный отказ).
        bound = bool(_SELF_REF.search(_resp)) and (
            (npc_name.lower() in _resp.lower()) if npc_name else True
        )
        cause = "identity_missing_name" if bound else "identity_no_self_ref"
        if npc_name and npc_name.lower() in _resp.lower():
            bound = True
            cause = "ok"
        return ReceptivityVerdict(bound=bound, topic=topic, cause=cause)
    if topic == "activity":
        return ReceptivityVerdict(
            bound=bool(_ACTIVITY_LEX.search(_resp)),
            topic=topic,
            cause="ok" if _ACTIVITY_LEX.search(_resp) else "activity_lex_absent",
        )
    if topic == "wellbeing":
        return ReceptivityVerdict(
            bound=bool(_WELLBEING_LEX.search(_resp)),
            topic=topic,
            cause="ok" if _WELLBEING_LEX.search(_resp) else "wellbeing_lex_absent",
        )
    if topic == "news":
        return ReceptivityVerdict(
            bound=bool(_NEWS_LEX.search(_resp)),
            topic=topic,
            cause="ok" if _NEWS_LEX.search(_resp) else "news_lex_absent",
        )
    # place/reason: честный ответ может быть любым содержательным — проверяем
    # лишь само-референтность (не молчание/не чужой текст).
    return ReceptivityVerdict(bound=bool(_resp.strip()), topic=topic, cause="ok")
