# path: backend/app/services/verbalization/speaker_binding.py
# Назначение: механическая привязка говорящего (п.1 ревизии 2026-12-21,
#   Ориентир-1). Ответ игроку в диалоговом ходе обязан быть репликой
#   адресата. Вселенная имён — DMFrame (focus+background, доказано
#   детектированием 5/5) + npc_positions сцены (§21.1); адресат с
#   fallback npc_id_to_display. Захват другим NPC при наличии реальной
#   реплики адресата заменяется ею; все исходы логируются — тихих
#   пропусков нет (урок wrong_addressee x5, D82b).
# Зависимости: app.services.scene_state_manager.npc_id_to_display (§21.1).
# Основные сущности: enforce_speaker_binding() — чистая функция:
#   (текст, реакции, адресат, имена фрейма, позиции сцены) -> текст.

import logging
import re
from typing import Any, Dict, List

from app.services.scene_state_manager import npc_id_to_display

logger = logging.getLogger(__name__)

_SILENCE_BODIES = ("", "…", "...")
_PREFIX_RE = re.compile(r"^\s*(?P<name>[А-ЯЁA-Z][^:\n]{1,40}?):\s")
_REACTION_RE = re.compile(r"^\s*([^:\n]{1,40}):\s*(.*)$", re.S)


def _forms_of(display_name: str) -> List[str]:
    """Формы имени для поиска: полное имя, первое слово, 4-символьный стем."""
    base = [display_name]
    words = display_name.split()
    if words:
        base.append(words[0])
        if len(words[0]) >= 5:
            base.append(words[0][:4])
    return list(dict.fromkeys(base))


def enforce_speaker_binding(
    dm_text: str,
    reactions: List[str],
    partner_id: str,
    frame_names: Dict[str, str],
    scene_positions: Dict[str, Any],
) -> str:
    """Привязка говорящего dm-ответа (п.1 ревизии 2026-12-21).

    Жанровое различение (урок r4): повествование ≠ реплика.
      - Префикс «Имя: …» и Имя — известный NPC, Имя != адресат → захват:
        подменяем реальной репликой адресата из reactions (если непустая).
      - Нет префикса → повествование рассказчика: имена NPC внутри легитимны,
        НЕ трогаем.
      - Имя == адресат → легитимная реплика адресата, не трогаем.
    Контракт: входы не мутируются; сторож не роняет ответ.
    """
    try:
        if not partner_id or not dm_text.strip():
            if partner_id:
                logger.warning("[SPEAKER_BIND] пустой текст ответа — не трогаем")
            return dm_text

        # Вселенная имён: DMFrame + npc_positions сцены (§21.1).
        names: Dict[str, str] = dict(frame_names or {})
        for npc_id, entry in (scene_positions or {}).items():
            if not isinstance(entry, dict):
                continue
            nm = str(entry.get("name", "") or "")
            if nm and nm != str(npc_id):
                names.setdefault(str(npc_id), nm)
        partner_name = names.get(partner_id, "")
        if not partner_name:
            resolved = str(npc_id_to_display(partner_id) or "")
            if resolved and resolved != partner_id:
                names[partner_id] = resolved
                partner_name = resolved
        if not partner_name:
            logger.warning("[SPEAKER_BIND] имя адресата '%s' не найдено — не трогаем", partner_id)
            return dm_text


        # Формы имён (урок r7: строка потерялась при переписывании —
        # NameError глушил гейт захвата через сторожа).
        forms = {npc_id: _forms_of(nm) for npc_id, nm in names.items()}
        # Жанр 1: явная реплика «Имя: …» — говорящий опознан по префиксу.
        # Голова до двоеточия обязана ТОЧНО совпасть с формой имени известного
        # NPC: иначе это повествование, где имена NPC легитимны.
        m = _PREFIX_RE.match(dm_text)
        if m:
            claimed = m.group("name").strip()
            hijack_author = ""
            for npc_id, npc_forms in forms.items():
                if any(f == claimed or claimed.startswith(f + " ") for f in npc_forms):
                    hijack_author = npc_id
                    break
            if hijack_author and hijack_author != partner_id:
                # Захват подтверждён: ищем реальную реплику адресата.
                for item in reactions:
                    mm = _REACTION_RE.match(str(item))
                    if not mm:
                        continue
                    body = mm.group(2).strip()
                    if partner_name in mm.group(1) and body not in _SILENCE_BODIES:
                        logger.warning(
                            "[SPEAKER_BIND] dm_response говорил '%s', адресат '%s' — заменено реальной репликой адресата",
                            hijack_author,
                            partner_id,
                        )
                        return str(item).strip()
                logger.warning(
                    "[SPEAKER_BIND] захват '%s' подтверждён, реплики адресата '%s' нет (%d реакций) — оставлено как есть",
                    hijack_author,
                    partner_id,
                    len(reactions),
                )
        # Жанр 2: повествование рассказчика (имена NPC внутри легитимны)
        # и жанр 3: легитимная реплика адресата — не трогаем.
        return dm_text
    except Exception as bind_err:  # сторож не роняет ответ
        logger.warning("[SPEAKER_BIND] гейт упал, ответ не тронут: %s", bind_err)
        return dm_text
