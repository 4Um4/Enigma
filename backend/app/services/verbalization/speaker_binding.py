# path: backend/app/services/verbalization/speaker_binding.py
# Назначение: механическая привязка говорящего (п.1 ревизии 2026-12-21,
#   Ориентир-1). Ответ игроку в диалоговом ходе обязан быть репликой
#   адресата. Автор показанного текста определяется по атрибуции имён
#   (ретро-калибровка на логах live2 7/8 и final 3/8 — совпало с
#   человеческой оценкой): явный префикс «Имя:», иначе имя NPC сцены,
#   встреченное раньше всех. Захват другим NPC при наличии реальной
#   реплики адресата заменяется ею; без уверенности текст не трогается
#   (урок wrong_addressee x5, D82b: сторож не режет живой нарратив).
# Зависимости: app.services.scene_state_manager.npc_id_to_display (§21.1).
# Основные сущности: enforce_speaker_binding() — чистая функция:
#   (текст, реакции, адресат, позиции сцены) -> итоговый текст; мутаций нет.

import logging
import re
from typing import Any, Dict, List

from app.services.scene_state_manager import npc_id_to_display

logger = logging.getLogger(__name__)

_SILENCE_BODIES = ("", "…", "...")
_PREFIX_RE = re.compile(r"^\s*([А-ЯЁA-Z][^:\n]{1,40}):\s")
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


def _collect_names(scene_positions: Dict[str, Any], partner_id: str) -> Dict[str, str]:
    """npc_id -> display name из npc_positions сцены (§21.1); адресат —
    с fallback на npc_id_to_display."""
    names: Dict[str, str] = {}
    for npc_id, entry in (scene_positions or {}).items():
        if not isinstance(entry, dict):
            continue
        nm = str(entry.get("name", "") or "")
        if nm and nm != str(npc_id):
            names[str(npc_id)] = nm
    if partner_id and partner_id not in names:
        resolved = str(npc_id_to_display(partner_id) or "")
        if resolved and resolved != partner_id:
            names[partner_id] = resolved
    return names


def enforce_speaker_binding(
    dm_text: str,
    reactions: List[str],
    partner_id: str,
    scene_positions: Dict[str, Any],
) -> str:
    """Возвращает текст ответа игроку с привязкой говорящего к адресату.

    Контракт: входы — строка/списки, не мутируются; выход — строка;
    при любой внутренней ошибке возвращается исходный текст: сторож
    не имеет права ронять ответ.
    """
    try:
        if not partner_id or not dm_text.strip():
            return dm_text
        names = _collect_names(scene_positions, partner_id)
        partner_name = names.get(partner_id, "")
        if not partner_name:
            return dm_text  # имени адресата нет — не уверены, не трогаем

        forms = {npc_id: _forms_of(nm) for npc_id, nm in names.items()}

        author = ""
        m = _PREFIX_RE.match(dm_text)
        if m:
            head = m.group(1)
            for npc_id, npc_forms in forms.items():
                if any(f in head for f in npc_forms):
                    author = npc_id
                    break
        if not author:
            best, best_pos = "", len(dm_text)
            for npc_id, npc_forms in forms.items():
                for f in npc_forms:
                    pos = dm_text.find(f)
                    if pos != -1 and pos < best_pos:
                        best, best_pos = npc_id, pos
            author = best
        if not author or author == partner_id:
            return dm_text

        # Захват подтверждён: ищем реальную реплику адресата.
        for item in reactions:
            mm = _REACTION_RE.match(str(item))
            if not mm:
                continue
            body = mm.group(2).strip()
            if partner_name in mm.group(1) and body not in _SILENCE_BODIES:
                logger.warning(
                    "[SPEAKER_BIND] dm_response говорил '%s', адресат '%s' — заменено реальной репликой адресата",
                    author,
                    partner_id,
                )
                return str(item).strip()
        logger.warning(
            "[SPEAKER_BIND] захват '%s' подтверждён, реплики адресата '%s' нет — ответ оставлен как есть",
            author,
            partner_id,
        )
        return dm_text
    except Exception as bind_err:  # сторож не роняет ответ
        logger.warning("[SPEAKER_BIND] гейт упал, ответ не тронут: %s", bind_err)
        return dm_text
