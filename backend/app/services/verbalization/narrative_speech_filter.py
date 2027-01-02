# path: backend/app/services/verbalization/narrative_speech_filter.py
# Назначение: «Один голос на персонажа» (критика №3 аудита, вердикт Мастера):
#     Рассказчик (DM) описывает мир и НИКОГДА не говорит репликами NPC.
#     Мелкие модели вписывают в прозу строки «Имя: реплика» — при публикации
#     DM_NARRATED такие строки изымаются: прямой голос NPC — только канал
#     исполнителя реплик (dialogue_executor); нарратив — только описание.
# Зависимости: re (чистая функция, без LLM)
# Основные сущности: strip_npc_direct_speech()
# Инварианты: INV-LLM-NOT-SSOT (вырезание по вселенной имён сцены, не по
#     словарю запретов); эпистемика не меняется — изъятая строка не становится
#     знанием или речью NPC, она просто не публикуется голосом Рассказчика.

import re
from typing import Dict, List, Tuple

# Лид строки: пробелы/тире перед именем
_LEAD_RE = re.compile(r"^\s*(?:[-—–*]\s*)?")


def _name_forms(names: List[str]) -> List[str]:
    """Формы имени для префикс-матча: полное имя + первое слово (>= 4 симв.).

    Стем-формы сознательно не матчатся: «Кузнечный молот» — не «Кузнец»
    (прецедент speaker_binding._forms_of).
    """
    forms: List[str] = []
    for n in names:
        n = str(n or "").strip()
        if not n:
            continue
        forms.append(n)
        first = n.split()[0] if n.split() else ""
        if first and len(first) >= 4:
            forms.append(first)
    return list(dict.fromkeys(forms))


def strip_npc_direct_speech(text: str, names: List[str]) -> Tuple[str, List[str]]:
    """Изымает из нарратива строки с прямым голосом NPC («Имя: реплика»).

    Args:
        text: dm_response (проза «Мастера»).
        names: имена NPC вселенной сцены (name + display_name из npc_positions).

    Returns:
        (очищенный текст, список изъятых строк) — изъятое НЕ публикуется
        и НЕ превращается в реплику: у NPC один владелец речи.
    """
    if not text:
        return text, []
    forms = _name_forms(names)
    if not forms:
        return text, []
    kept: List[str] = []
    removed: List[str] = []
    for line in text.splitlines():
        head = _LEAD_RE.sub("", line, count=1)
        hit = False
        for f in forms:
            if head.startswith(f + ":") or head.startswith(f.lower() + ":"):
                hit = True
                break
        if hit:
            removed.append(line.strip())
        else:
            kept.append(line)
    if not removed:
        return text, []
    return "\n".join(kept).strip(), removed
