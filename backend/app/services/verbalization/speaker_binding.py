# path: backend/app/services/verbalization/speaker_binding.py
# Назначение: механическая привязка говорящего (п.1 ревизии 2026-12-21,
#   Ориентир-1; усиление C2 — контракт Мастера 2026-12-26). Ответ игроку в
#   диалоговом ходе обязан быть репликой адресата. Захват чужим NPC не
#   проходит ни в жанре префикса («Торнин: …»), ни в жанре повествования
#   («Торнин поднялся со стула и сказал…»): чужой субъект в начале ответа
#   при заданном адресате — перехват микрофона. Деградация без фабрикации
#   слов: реальная реплика адресата из реакций; если её нет — структурное
#   молчание (канон «…», статус partner_silent у вызывающего — прецедент
#   no_valid_response C1), не выдуманная реплика и не чужой монолог.
#   Чужие реакции остаются в npc_reactions — свидетель реагирует в своём
#   канале и не подменяет ответ адресата. Без словарей запрещённых
#   конструкций: только принадлежность субъекта/префикса вселенной имён
#   (DMFrame + npc_positions сцены + config-кэш §21.1).
# Зависимости: app.services.scene_state_manager.npc_id_to_display (§21.1).
# Основные сущности: SpeakerBindingOutcome (text/status/reason —
#   машиночитаемый исход); enforce_speaker_binding() — чистая функция:
#   (текст, реакции, адресат, имена фрейма, позиции сцены) -> outcome.

import logging
import re
from dataclasses import dataclass
from typing import Any, Dict, List

from app.services.scene_state_manager import npc_id_to_display

logger = logging.getLogger(__name__)

# Статусы исхода (машинные идентификаторы, не словесные клетки).
STATUS_PASSTHROUGH = "passthrough"  # текст не тронут
STATUS_REPLACED = "replaced"  # чужой захват заменён репликой адресата
STATUS_SILENCE = "silence"  # адресат молчит: структурное отсутствие ответа

# Канон молчания (BN-SILENCE / FIX-K15): слова НПС не фабрикуются.
SILENCE_TEXT = "…"
# Канонические нотации молчания (мини-реестр служебных нотаций, не
# словесная клетка): «…» — отсутствие реплики, не её содержание.
SILENCE_TEXTS = frozenset({"…", "..."})


def is_silence_text(text: str) -> bool:
    """True = текст является канонической нотацией молчания, не репликой.

    Молчание не подлежит обработке как речь: не публикуется NPC_SPOKE,
    не пишется в память как слова NPC (инвариант: невалидная генерация и
    отсутствие реплики — не игровые события речи).
    """
    return str(text or "").strip() in SILENCE_TEXTS

_SILENCE_BODIES = ("", "…", "...")
_PREFIX_RE = re.compile(r"^\s*(?P<name>[А-ЯЁA-Z][^:\n]{1,40}?):\s")
_REACTION_RE = re.compile(r"^\s*([^:\n]{1,40}):\s*(.*)$", re.S)
# Открытие повествования: пробелы/тире перед субъектом.
_NARRATION_LEAD_RE = re.compile(r"^\s*(?:[-—–]\s*)?")


@dataclass(frozen=True)
class SpeakerBindingOutcome:
    """Исход привязки говорящего.

    text — итоговый dm_response; status — passthrough|replaced|silence;
    reason — машинное основание решения (лог, тесты, публикация-гейт
    вызывающего). Структура вместо голой строки: молчание адресата —
    структурированный результат, а не текст-заглушка без контракта.
    """

    text: str
    status: str
    reason: str


def _forms_of(display_name: str) -> List[str]:
    """Формы имени для поиска: полное имя, первое слово, последнее слово
    (короткое обращение «Орм» при display «Кузнец Орм»), 4-символьный стем.
    Стем и последнее слово не участвуют в начале повествования
    (_narration_stranger берёт только [полное, первое]) — «Кузнечный молот»
    и «Луна взошла» не захваты."""
    base = [display_name]
    words = display_name.split()
    if words:
        base.append(words[0])
        if len(words) >= 2 and words[-1] != words[0]:
            base.append(words[-1])
        if len(words[0]) >= 5:
            base.append(words[0][:4])
    return list(dict.fromkeys(base))


def _head_matches_form(head: str, forms: List[str]) -> bool:
    """Голова (текст до двоеточия) — форма имени говорящего.

    Точное совпадение, префикс полного имени («Кузнец Орм поднимается…:»),
    хвостовое слово («Орм» при display «Кузнец Орм») или отдельное слово
    головы. Стем-формы здесь сознательно не матчат целые слова: «Кузнечный
    молот» — не про кузнеца.
    """
    head_words = head.split()
    for f in forms:
        if not f:
            continue
        if head == f or head.startswith(f + " ") or head.endswith(" " + f) or f in head_words:
            return True
    return False


def _narration_stranger(text: str, forms: Dict[str, List[str]], partner_id: str) -> str:
    """Субъект-чужой в начале повествования (усиление C2).

    Текст диалогового хода открывается формой имени чужого NPC (полное имя
    или первое слово, отдельным словом) → чужой взял микрофон. Стем-формы
    тут не участвуют: повествование «Кузнечный молот лежит на наковальне» —
    не захват. Падежные формы в начале («Торнина дёрнуло») — зона C3
    (морфология имён), здесь сознательно не ловятся.
    """
    head = _NARRATION_LEAD_RE.sub("", text, count=1)
    for npc_id, npc_forms in forms.items():
        if npc_id == partner_id:
            continue
        for f in npc_forms[:2]:  # полное имя + первое слово; стем — только жанр префикса
            if not f:
                continue
            if head.startswith(f):
                tail_pos = len(f)
                if tail_pos >= len(head) or not (head[tail_pos].isalnum() or head[tail_pos] == "-"):
                    return npc_id
    return ""


def _degrade_hijack(
    reactions: List[str],
    partner_id: str,
    partner_forms: List[str],
    base_reason: str,
) -> SpeakerBindingOutcome:
    """Деградация подтверждённого перехвата (C2, без фабрикации слов).

    Реальная реплика адресата из реакций → replaced; реплик нет (или только
    молчание) → структурное отсутствие ответа. Реакции не мутируются:
    чужая реплика остаётся в своём канале (свидетель легитимен).
    """
    for item in reactions:
        mm = _REACTION_RE.match(str(item))
        if not mm:
            continue
        head, body = mm.group(1).strip(), mm.group(2).strip()
        if body in _SILENCE_BODIES:
            continue  # молчание адресата — не реплика, не подставляем
        if _head_matches_form(head, partner_forms):
            logger.warning(
                "[SPEAKER_BIND] перехват (%s) адресата '%s' — заменено реальной репликой адресата",
                base_reason,
                partner_id,
            )
            return SpeakerBindingOutcome(str(item).strip(), STATUS_REPLACED, base_reason + "_replaced")
    logger.warning(
        "[SPEAKER_BIND] перехват (%s) подтверждён, адресат '%s' молчит (%d реакций) — структурное отсутствие ответа",
        base_reason,
        partner_id,
        len(reactions),
    )
    return SpeakerBindingOutcome(SILENCE_TEXT, STATUS_SILENCE, "partner_silent")


def enforce_speaker_binding(
    dm_text: str,
    reactions: List[str],
    partner_id: str,
    frame_names: Dict[str, str],
    scene_positions: Dict[str, Any],
) -> SpeakerBindingOutcome:
    """Привязка говорящего dm-ответа (п.1 ревизии 2026-12-21; C2 2026-12-26).

    Контракт Мастера: указанный адресат остаётся говорящим; чужой NPC не
    подменяет его ни репликой, ни повествовательной формой; чужие реакции —
    отдельный канал; молчание адресата — структурированное отсутствие
    ответа; никакой выдуманной реплики ради заполнения диалога.

    Жанры при НЕзаданном адресате: повествование с именами NPC легитимно
    (урок r4) — не трогаем. При заданном адресате:
      - префикс «Имя: …» с головой-формой адресата → own_reply;
      - префикс с головой-формой чужого NPC → перехват → деградация;
      - повествование, открывающееся именем чужого NPC → перехват;
      - повествование о адресате/игроке/сцене → не трогаем.
    Входы не мутируются; сторож не роняет ответ (fail-open, все исходы
    логируются — тихих пропусков нет, урок wrong_addressee x5, D82b).
    """
    try:
        if not partner_id or not dm_text.strip():
            if partner_id:
                logger.warning("[SPEAKER_BIND] пустой текст ответа — не трогаем")
            return SpeakerBindingOutcome(
                dm_text, STATUS_PASSTHROUGH, "no_partner" if not partner_id else "empty_text"
            )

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
            return SpeakerBindingOutcome(dm_text, STATUS_PASSTHROUGH, "no_partner_name")

        # Формы имён (урок r7: NameError глушил гейт захвата через сторожа).
        forms = {npc_id: _forms_of(nm) for npc_id, nm in names.items()}

        # Жанр 1: явная реплика «Имя: …» — говорящий опознан по префиксу.
        m = _PREFIX_RE.match(dm_text)
        if m:
            claimed = m.group("name").strip()
            author = ""
            for npc_id, npc_forms in forms.items():
                if _head_matches_form(claimed, npc_forms):
                    author = npc_id
                    break
            if author == partner_id:
                # Реплика адресата: тело-молчание унифицируем в структурный
                # результат (префикс без слов — «реплики не было»).
                body = dm_text[m.end():].strip()
                if body in _SILENCE_BODIES:
                    logger.warning(
                        "[SPEAKER_BIND] префикс адресата '%s' с телом-молчанием — структурное отсутствие ответа",
                        partner_id,
                    )
                    return SpeakerBindingOutcome(SILENCE_TEXT, STATUS_SILENCE, "partner_silent")
                return SpeakerBindingOutcome(dm_text, STATUS_PASSTHROUGH, "own_reply")
            if author:
                # Захват подтверждён по префиксу: «Торнин: …» при адресате Орме.
                return _degrade_hijack(reactions, partner_id, forms[partner_id], "hijack_prefix")

        # Жанр 2 (усиление C2): повествование, открывающееся чужим именем —
        # «Торнин Серебряная Луна поднимается с кресла и сказал…» (live
        # шаг 5 hits7). Субъект повествования ≠ адресат → перехват микрофона.
        stranger = _narration_stranger(dm_text, forms, partner_id)
        if stranger:
            return _degrade_hijack(reactions, partner_id, forms[partner_id], "hijack_narration")

        # Легитимные жанры: реплика адресата без префикс-головы не опознана,
        # повествование о адресате/игроке/сцене («Кузнец Орм молчит…») —
        # не трогаем: молчание словами рассказчика — не фабрикация.
        return SpeakerBindingOutcome(dm_text, STATUS_PASSTHROUGH, "narration")
    except Exception as bind_err:  # сторож не роняет ответ
        logger.warning("[SPEAKER_BIND] гейт упал, ответ не тронут: %s", bind_err)
        return SpeakerBindingOutcome(dm_text, STATUS_PASSTHROUGH, "gate_error")
