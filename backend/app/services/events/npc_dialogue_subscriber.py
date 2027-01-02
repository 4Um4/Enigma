"""
path: /project/backend/app/services/events/npc_dialogue_subscriber.py
Назначение: Слушает NPC_SPOKE события, замыкая цикл восприятия для NPC-NPC диалогов
    (эмоции, память, отношения).
Зависимости: app.services.events.event_bus, app.services.memory.memory_manager,
    app.services.memory.relationship_store, app.services.affective.affective_integrator
Основные сущности: NpcDialogueSubscriber
"""

from __future__ import annotations

import hashlib
import logging
from typing import Any, Dict, Optional, Tuple

from app.core.debug_gate import debug_print  # PERF-A: гейт print-зондов
from app.core.loud_getattr import loud_getattr as _loud_getattr  # шаг 2.14: единый хелпер §1.2
from app.domain.communication import SELF_TALK_SENTINEL
from app.domain.player_epistemics import SurfaceEvent, SurfaceKind
from app.services.memory.intelligence_queue import (
    d8p_enabled,
    get_intelligence_queue,
)
from app.services.verbalization.speaker_binding import is_silence_text

logger = logging.getLogger(__name__)

# ADR-O-409: writer-gate имён журнала (default ON — вердикт Мастера:
# ROLLOUT-ON, контур S306/S308 закрыт, включаем и смотрим живое поведение;
# import-time чтение — смена требует перезапуска процесса). OFF = байтовый
# паритет прежнего резолва speaker из npc_positions). Прецедент env-
# флагов: d8p_enabled выше; ARBITER_ENFORCEMENT/COGNITION_V0.
import os as _os
import re as _re


def _levenshtein(a: str, b: str) -> int:
    """Расстояние редактирования (инлайн, только для _name_in_text; стандартная
    библиотека избыточна для одного вызова, внешний dep запрещён)."""
    if len(a) < len(b):
        a, b = b, a
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


# Ленивый морфологический анализатор и флаг предупреждения — модульный кэш
# (раньше вешались атрибутами на функцию — mypy такое не пропускает).
_MORPH_CACHE: "Any | None" = None
_MORPH_WARNED: bool = False


def _name_in_text(name: str, text: str) -> bool:
    """Имя NPC прозвучало в тексте реплики? (плейтест 2027-01-02)

    Три ступени, от строгой к терпимой:
    1. точное вхождение (прежний контракт, регистр сохранён);
    2. регистронезависимое вхождение с ё→е нормализацией (LLM любит КАПС:
       «Я — ЛЮСЯ» — то же самопредставление);
    3. падежные формы через pymorphy3 («Люсю позвали» — тоже имя; морфология
       имён по закону: формы слов вручную не прописываются) и опечатки модели
       («ЛЮСЬА»): слово-кандидат длиной >= 4 с тем же первым звуком, похожесть
       SequenceMatcher >= 0.85 (CANDIDATE-порог; «Люсьен»/«люстра» не проходят).
    """
    if not name or not text:
        return False
    if name in text:
        return True

    _norm = lambda s: s.lower().replace("ё", "е")
    _n = _norm(name)
    _t = _norm(text)
    if _n in _t:
        return True

    try:
        import pymorphy3

        global _MORPH_CACHE
        _morph = _MORPH_CACHE
        if _morph is None:
            _morph = pymorphy3.MorphAnalyzer()
            _MORPH_CACHE = _morph
        _n_norm_forms = {p.normal_form for p in _morph.parse(name)}
        for word in _re.findall(r"[а-яёa-zА-ЯЁA-Z]{3,}", text):
            if _norm(word)[0] != _n[0]:
                continue
            w_forms = {p.normal_form for p in _morph.parse(word)}
            if w_forms & _n_norm_forms:
                return True
            if len(_norm(word)) >= 5 and _norm(word)[0] == _n[0]:
                # Опечатка модели («ЛЮСЬА»): Левенштейн <= 2 при слове >= 5 симв.
                # («гора» из «гора дров» отсечена длиной, «люстра» — дистанцией 3)
                if _levenshtein(_norm(word), _n) <= 2:
                    return True
    except Exception as _morph_err:  # §1.2: отказ морфологии виден, ступени 1-2 остаются
        global _MORPH_WARNED
        if not _MORPH_WARNED:
            logging.getLogger(__name__).warning(
                "[NAME-MATCH] морфология недоступна (%s) — имя распознаётся только по точному/регистронезависимому вхождению",
                _morph_err,
            )
            _MORPH_WARNED = True
    return False



_NAME_GATE_ENABLED = _os.environ.get("NAME_GATE_ENABLED", "1") == "1"

# [JOURNAL-B4-FIX] допустимое отставание SQ-снимка от канонического тика.
# 1 тик — артефакт порядка сборки SQ в turn-пайплайне (снимок собирается
# до инкремента тика); больше — снимок из чужого/умершего контекста реестра.
_JOURNAL_SQ_STALE_TICKS = 1


class NpcDialogueSubscriber:
    """Слушает NPC_SPOKE события и замыкает цикл восприятия для NPC-NPC диалогов.

    Для canonical реплик — полная обработка:
        AffectiveIntegrator → WorkingMemory (с текстом) → RelationshipStore

    Для ambient реплик — упрощённая:
        WorkingMemory (абстрактно) → RelationshipStore
    """

    def __init__(
        self,
        memory_manager: Any,
        relationship_store: Any,
        npc_states_provider: Any = None,
        campaign_id_provider: Any = None,  # NEW — callable() -> str
        avatar_service: Any = None,
        spatial_query_provider: Any = None,
        l1_chronicle: Any = None,
        discovery_bridge_provider: Any = None,  # E2 (S256): канал EAVESDROP
        tick_provider: Any = None,  # H-01 FIX: callable() -> int (симуляционный тик)
        dialogue_update_extractor: Any = None,  # BUG-DL-09: Для извлечения claims/questions
        subject_resolver: Any = None,  # P7-B: Callable[[topic], SubjectRef] (симметрия E1)
    ) -> None:
        self.memory = memory_manager
        self.relationships = relationship_store
        # Р-Б1 (M1b.2.4-паритет): седьмой write-маршрут замкнут на единый гейт
        # (D2-инвариант «ALL RELATIONSHIP WRITES → GATE → STORE»). Паттерн
        # StateApplicator:95-96 — wrap-own-gate над инжектированным бекендом;
        # cutover M1b.4 меняет бекенд централизованно, писатель не мигрирует.
        from app.services.social.relationship_write_gate import RelationshipWriteGate

        self._rel_write_gate = RelationshipWriteGate(relationship_store)
        self._get_npc_state = npc_states_provider
        self._get_campaign_id = campaign_id_provider or (lambda: "Open_road")
        self._avatar_service = avatar_service
        # M17 этап 2: pending-буфер подслушанных обращений (адресат → tentative).
        # Прецедент: add_pending_dialogue_memory (применение в drain-границе).
        # NPC_SPOKE публикуется только в drain (ADR-O-399) → подписчик
        # выполняется в main thread → буфер без гонок.
        self._pending_recognition: list = []
        self._get_spatial_query = spatial_query_provider
        self._l1_chronicle = l1_chronicle
        self._get_tick = tick_provider or (lambda: 0)
        self._extractor = dialogue_update_extractor
        self._get_discovery_bridge = discovery_bridge_provider
        self._subject_resolver = subject_resolver

    def _resolve_eavesdrop_label(
        self, speaker: str, topic: str, payload: dict
    ) -> Optional[Tuple[Optional[str], Optional[str]]]:
        """P7-B: провенанс-метка EAVESDROP — знание спикера, не текст
        реплики (PROVENANCE, NOT STRINGS). FULL ⇔ приватная громкость
        {secret, whisper} (единый whisper-класс по materializer:32);
        иначе CLUE; без проводки/знания/при ошибке — (None, None):
        поведение E2 (observation only) сохраняется (fail-open)."""
        if self._subject_resolver is None or self._get_npc_state is None:
            return None, None
        try:
            from app.services.npc.knowledge_retrieval import retrieve_knowledge
            from app.services.npc.npc_loader import load_l2_state_from_runtime_dict

            _states = self._get_npc_state() or []
            _speaker_raw = next(
                (n for n in _states if isinstance(n, dict) and (n.get("npc_id") or n.get("id")) == speaker),
                None,
            )
            if _speaker_raw is None:
                return None, None
            _speaker_state = load_l2_state_from_runtime_dict(_speaker_raw)
            _subject = self._subject_resolver(topic or "")
            _items = retrieve_knowledge(_speaker_state, _subject)
            if not _items:
                return None, None
            _secret_id = _items[0].secret_id
            _content_class = None
            if payload.get("exposure") in ("secret", "whisper"):
                from app.domain.player_epistemics import CONTENT_EAVESDROP_FULL

                _content_class = CONTENT_EAVESDROP_FULL
            return _secret_id, _content_class
        except Exception as _e:
            logger.warning(f"[NPC_DIALOGUE_SUB] eavesdrop label failed ({speaker}): {_e}")
            return None, None

    def _refresh_name_gate(self, scene_state: dict) -> None:
        """ADR-O-409: scene_state["name_gate"] = {npc_id: display_name}
        для всех NPC с recognition-записью (кандидаты видимости над
        головой). Имена мира — из _npc_positions (SSOT, тот же источник,
        что и writer-резолв); NAME-ось — avatar_service. Builder читает
        готовое поле — остаётся чистой проекцией (ноль сервисов)."""
        _campaign_id = self._get_campaign_id()
        _recog = scene_state.get("player_recognition", {})
        if not _campaign_id or not _recog:
            # но атрибут обязан существовать, чтобы журнал не ушёл в паритет.
            self._name_gate_cache = {}
            return
        _positions: Dict[str, Any] = {}
        if self._get_spatial_query:
            _sq = self._get_spatial_query()
            _positions = _loud_getattr(_sq, "_npc_positions", None) or {} if _sq else {}
        _gate = scene_state.setdefault("name_gate", {})
        for _nid, _rent in _recog.items():
            _pdata = _positions.get(_nid)
            _tname = (
                (_pdata.get("name") if isinstance(_pdata, dict) else _loud_getattr(_pdata, "name", None))
                or self._avatar_service.get_known_name(_campaign_id, _nid)
                or _nid
            )
            _gate[_nid] = self._avatar_service.get_name_display(
                _campaign_id, _nid, _tname, _rent.get("status") == "confirmed"
            )
        # on_npc_spoke не имеет scene_state и читает последний drain-снимок.
        self._name_gate_cache = dict(_gate)

    def drain_pending_recognition(self, scene_state: dict) -> None:
        """M17 этап 2: применение pending tentative-записей в drain-границе
        (прецедент drain_commitment_outbox, те же точки вызова).
        confirmed НЕ понижается — предположение никогда не затирает знание."""
        # ADR-O-409 (шаг 6, тот же флаг): пересборка name_gate ДО
        # early-return — NAME-знание (SELF_INTRO/NPC_MENTION) меняется
        # в writer-гейте без pending-recognition, гейт головы обязан
        # это видеть. Поле — runtime-мост (та же модель, что
        # player_recognition), SSOT — player_avatar.json.
        if _NAME_GATE_ENABLED and scene_state:
            self._refresh_name_gate(scene_state)
        if not self._pending_recognition or not scene_state:
            return
        _recog = scene_state.setdefault("player_recognition", {})
        _batch, self._pending_recognition = self._pending_recognition, []
        for _item in _batch:
            # Элемент: str (tentative, подслышанное обращение) или
            # tuple(npc_id, status) — confirmed из факта прямого диалога.
            if isinstance(_item, tuple):
                _addr_id, _status = _item
            else:
                _addr_id, _status = _item, "tentative"
            _entry = _recog.setdefault(_addr_id, {})
            if _entry.get("status") == "confirmed" and _status != "confirmed":
                continue  # предположение не затирает знание
            _entry["status"] = _status
            if _status == "confirmed":
                _entry["confidence"] = 1.0
            else:
                _entry["confidence"] = max(_entry.get("confidence", 0.0), 0.6)

    def on_npc_spoke(self, event: Any) -> None:
        # Поддержка как EventDTO, так и dict (для тестов)
        if hasattr(event, "payload"):
            speaker = getattr(event, "source", "")  # noqa: ENIGMA002
            payload = getattr(event, "payload", {}) or {}  # noqa: ENIGMA002
        else:
            speaker = event.get("source", "")
            payload = event.get("payload", {})

        # H-01 FIX: Используем каноничный симуляционный тик (ctx.tick_number / scene_state["tick"])
        # вместо event.timestamp (wall-clock time), чтобы удовлетворить контракт L1Chronicle (INTEGER).
        tick = int(self._get_tick())
        # ADR-O-399 Iter1: event_tick — событийное время, назначенное в
        # submit (main thread), приезжает в payload при drain. Fallback на
        # arrival-тик — fail-open (прецедент Р-Б2/S198: dict-события тестов
        # без штампа сохраняют прежнее поведение).
        _event_tick = int(payload.get("event_tick", 0) or 0)
        # 4.3/этап-5 (мост): линия утверждения переносится в память
        # слушателя (related_claim_ids). В2: слой только переносит.
        _claim_id = str(payload.get("claim_id") or "")

        listener = payload.get("target_id")
        text = payload.get("text", "")
        tone = payload.get("tone", "NEUTRAL")
        topic = payload.get("topic", "")
        # V8-SOC-11 FIX: Распознаём русскую заглушку "[Заглушка]" как ambient
        is_canonical = "Stub LLM" not in text and "[Заглушка]" not in text and text != ""
        # STUB-JOURNAL (RM): болванка детерминированной материализации
        # (dialogue_executor S199.2, машинный формат с topic-словом) —
        # НЕ прямая речь. В журнал игрока не пишем: эпистемика (Claim)
        # живёт в COMMUNICATION_CLAIM и от этого флага не зависит.
        # Fail-open: без поля (легаси-издатели, dict-события тестов) —
        # прежнее поведение.
        _is_stub_text = str(payload.get("text_source", "") or "") == "deterministic"
        # Рассказчиком в прозе. Это не реплика NPC из executor'а: она не
        # проходила ResponseValidator (sieve, направленность, повторы)
        # и не попала в capture. Проза Рассказчика уже в журнале
        # (channel="narrative") — прямая запись такого текста = дубль.
        # Прецедент: STUB-JOURNAL (болванка — не прямая речь).
        _is_rce_text = str(payload.get("text_source", "") or "") == "rce_extracted"
        if _is_rce_text:
            logger.info(
                "[K20-RCE] narrated speech (RCE): journal suppressed as direct, speaker=%s listener=%s text=%r",
                speaker,
                listener,
                str(text)[:60],
            )
        if _is_stub_text:
            logger.info(
                "[STUB-JOURNAL] deterministic stub: journal suppressed, speaker=%s target=%s intent=%s",
                speaker,
                listener,
                payload.get("intent_type", "?"),
            )

        if not speaker or not listener or listener == "all":
            return

        # F2 (S292): не-актор не слушает. Адресат-узел графа/объект
        # (напр. 'tavern:exit_south' из WARN-цели) не актор: раньше он
        # проходил гард и заводил STM-сессию + запись в RelationshipStore
        # с ключом-дверью (мусор в соц-слое). player и сентинел — легальны.
        # Fail-open: без провайдера/позиций (dict-события тестов) — паритет.
        if listener != "player" and listener != SELF_TALK_SENTINEL:
            if self._get_spatial_query is None:
                # §1.1 (шаг 2.8): fail-open паритета остаётся, но громко
                logger.warning("[SILENT-GATE] F2: провайдер SQ отсутствует — гейт слуха пропущен")
                _sq_f2 = None
            else:
                _sq_f2 = self._get_spatial_query()
            _pos_f2 = _loud_getattr(_sq_f2, "_npc_positions", None) or {}
            if _pos_f2 and listener not in _pos_f2:
                # DEF-1 (NPC-NPC dialogue): SQ-снимок — НЕ SSOT акторов.
                # SQ строится из снапшотов (idle: lock_for_tick-сцена), которые
                # наблюдались без НПС-слушателей (лог 2026-12-04: skip НПС при
                # живом SNAPSHOT_BUILD с теми же id). Акторность слушателя
                # проверяем по реестру NPC-стейтов — источник DialogueMemory-
                # Subscriber (его НПС-НПС память работает корректно). Провал
                # обоих реестров = мусорный адресат (tavern:exit_south) —
                # skip остаётся. Правило для новых подписчиков: «актор ли X»
                # решает реестр акторов, не пространственный снимок.
                # Провайдер может отсутствовать (конструктор без npc_states_provider):
                # контракт fail-open выше — без реестра акторов ветка skip просто
                # не сработает, но и краша быть не должно (паттерн :417).
                _states_f2 = (self._get_npc_state() if callable(self._get_npc_state) else []) or []
                _is_actor_f2 = any(
                    isinstance(_n, dict) and listener in (_n.get("npc_id"), _n.get("id")) for _n in _states_f2
                )
                if not _is_actor_f2:
                    logger.info(
                        f"[NPC_DIALOGUE_SUB] non-actor listener {listener!r} — skip "
                        f"(адресат не актор мира, STM/relationships не заводятся)"
                    )
                    return
                logger.info(
                    f"[NPC_DIALOGUE_SUB] DEF-1 rescue: listener {listener!r} не в SQ-снимке "
                    f"(n={len(_pos_f2)}, keys={sorted(_pos_f2.keys())[:8]}), "
                    f"подтверждён реестром акторов — конвейер продолжен"
                )

        # M17 этап 3 (прямой факт адресации): listener == "player" — разговор
        # состоялся по определению канала. SQ-телеметрия (dist=999.0 — известный
        # дефект player_distances; tick-gate — лаг SQ-снимка на 1 тик) не может
        # отрицать прямой факт: реплика была адресована игроку. FACE-ось
        # подтверждается здесь; NAME-ось линкуется в drain из SSOT мира.
        if listener == "player" and speaker != "player" and is_canonical:
            self._pending_recognition.append((speaker, "confirmed"))

        # S128: Eavesdrop — если игрок рядом, он подслушивает реплику
        if self._avatar_service and self._get_spatial_query:
            _campaign_id = self._get_campaign_id()
            _spatial_query = self._get_spatial_query()
            if _spatial_query:
                # P1-07 FIX: Совместимость с SpatialService и SpatialQueryService
                _dist_to_player = 999.0
                if hasattr(_spatial_query, "player_distances"):
                    _dist_to_player = _spatial_query.player_distances([speaker]).get(speaker, 999.0)
                elif hasattr(_spatial_query, "_npc_positions"):
                    _player_pos = _spatial_query._npc_positions.get("player", {}).get("local_position", {})
                    _speaker_pos = _spatial_query._npc_positions.get(speaker, {}).get("local_position", {})
                    if _player_pos and _speaker_pos:
                        import math

                        _dist_to_player = math.hypot(
                            _player_pos.get("x", 0.0) - _speaker_pos.get("x", 0.0),
                            _player_pos.get("y", 0.0) - _speaker_pos.get("y", 0.0),
                        )
                debug_print(
                    f"[DIAG_SUB_READ] speaker={speaker!r} listener={listener!r} event_tick={_event_tick} sq_tick={_loud_getattr(_spatial_query, 'tick_id', None)} dist={_dist_to_player} radius={_loud_getattr(event, 'radius', None)} vis={_loud_getattr(event, 'visibility', None)} has_player={'player' in (_loud_getattr(_spatial_query, '_npc_positions', {}) or {})} keys={list((_loud_getattr(_spatial_query, '_npc_positions', {}) or {}).keys())[:12]}"
                )
                # Р-Г (GC-DIALOGUE-01): порог журнала игрока — из event.radius
                # (SpeechExposure SSOT, Р-В): whisper 3 / normal 6 / loud 10 /
                # shout 15 / private 0 — вместо хардкода 8.0 (S128). Фоллбек 8.0
                # сохранён как fail-open-паритет с Р-Б2: dict-события без radius
                # и битые значения (999-дефолт ADR-148, NaN, вне лестницы) не
                # меняют сегодняшнее поведение и не раздувают журнал на сцену.
                # Локальный импорт — прецедент файла (math, PerceptualKernel).
                from app.domain.communication import exposure_radius

                _evt_radius = _loud_getattr(event, "radius", None)
                _journal_threshold = 8.0  # легаси-порог S128 (fail-open)
                if isinstance(_evt_radius, (int, float)) and 0.0 <= float(_evt_radius) <= exposure_radius("shout"):
                    _journal_threshold = float(_evt_radius)
                # SPATIAL-UNIFICATION (B4): тик-гейт прованса. Отказ — диагностируемый
                # WARN (détectируемая запись-отказ), синтетики нет; событие без event_tick
                # (легаси dict-события тестов) не гейтится — паритет fail-open Р-Б2.
                # [JOURNAL-B4-FIX] гейт свежести SQ-снимка. Прежнее сравнение
                # event_tick != SQ.tick_id было невыполнимым контрактом:
                # event_tick — submit-время задачи (task_scheduler:306,
                # ADR-O-399), а реплика дренится позже на LLM-латенси
                # (прогон 2026-12-03: 6 потерянных реплик, лаги 5/-1/-1/+2/+2/5).
                # Свежесть снимка меряем против канонического «сейчас»
                # (tick_provider, H-01): снимок старше мира более чем на
                # _JOURNAL_SQ_STALE_TICKS — чужой/умерший контекст реестра.
                _sq_tick = getattr(_spatial_query, "tick_id", None)  # noqa: ENIGMA002
                _cur_tick = int(self._get_tick() or 0)
                if _sq_tick is not None and _cur_tick and (_cur_tick - _sq_tick) > _JOURNAL_SQ_STALE_TICKS:
                    logger.warning(
                        f"[NPC_DIALOGUE_SUB] journal SKIP (stale SQ, B4): cur_tick={_cur_tick} SQ.tick_id={_sq_tick} event_tick={_event_tick} speaker={speaker!r} dist={_dist_to_player}"
                    )
                elif (
                    (listener == "player" or _dist_to_player < _journal_threshold)
                    and is_canonical
                    and not _is_stub_text
                    and not _is_rce_text
                ):  # STUB-JOURNAL: болванка — не прямая речь (RM)
                    # проза Рассказчика уже в журнале, дубль не пишем.
                    # пишется в журнал БЕЗ SQ-телеметрии — та же семантика,
                    # что у FACE-оси M17 (:252-258): «разговор состоялся по
                    # определению канала», dist её отрицать не может.
                    # Прежний гейт молча ронял ответы НПС в async-пути
                    # player_reply (дефект player_distances 999.0 + DEF-1
                    # fallback SQ чужой локации; прогон 2026-12-05: реплика
                    # Торнина «услышана» по логу, но dist=999 -> SKIP без
                    # следа). Свидетель-лог — чтобы потери больше не были
                    # молчаливыми.
                    if listener == "player" and not (_dist_to_player < _journal_threshold):
                        logger.info(
                            "[JOURNAL-DIRECT] direct reply journaled, SQ dist bypass (M17): speaker=%s dist=%s",
                            speaker,
                            _dist_to_player,
                        )
                    # INV-NPC-NAME: журнал игрока хранит наблюдаемое имя, не machine-id.
                    # Резолв через SSOT имён (npc_positions["name"], CAUSAL CONTRACT §2.1).
                    # Источник — тот же _spatial_query, что и для дистанции (прецедент
                    # P1-07 выше). Fail-open: без позиций — speaker как есть (parity).
                    _speaker_name = speaker
                    # ADR-O-409 (ROLLOUT-ON): _resolved объявляется ЗДЕСЬ, а не
                    # только внутри `speaker in _npc_positions` — иначе NAME_GATE-ветка
                    # (note_name_intro/get_name_display ниже) падала UnboundLocalError,
                    # когда спикера нет в npc_positions. Fail-open паритет: None →
                    # имя остаётся speaker ( INV-NPC-NAME drift логируется ниже ).
                    _resolved = None
                    _npc_positions = _loud_getattr(_spatial_query, "_npc_positions", None) or {}
                    # ВСЕГДА, а не только в легаси-ветке (elif ниже выполняется
                    # лишь при ПУСТОМ name_gate-кеше). Прежде: при включённом
                    # кеше _resolved оставался None и SELF_INTRO ниже не
                    # срабатывал никогда — представление НПС не записывалось
                    # в книгу имён (прогон 2026-12-05: Торнин представился
                    # живым именем, книга осталась пуста, overhead — Незнакомец).
                    if speaker in _npc_positions:
                        _sp_data0 = _npc_positions[speaker]
                        _resolved = (
                            _sp_data0.get("name") if isinstance(_sp_data0, dict) else _loud_getattr(_sp_data0, "name", None)
                        ) or (
                            _sp_data0.get("display_name")
                            if isinstance(_sp_data0, dict)
                            else _loud_getattr(_sp_data0, "display_name", None)
                        )
                        if _resolved:
                            logger.info(
                                "[RM-FIX-INTRO] resolved candidate name: speaker=%s name=%r",
                                speaker,
                                _resolved,
                            )
                    else:
                        # отстаёт на тик / не содержит спикера в момент
                        # журналирования). Прямая реплика игроку — факт
                        # разговора; имя спикера берём из реестра состояний
                        # НПС (тот же machine-name SSOT, что в npc_positions).
                        # Без этого _resolved = None и SELF_INTRO не срабатывал
                        # для прямых реплик никогда (прогон: книга имён пуста,
                        _ns = None
                        try:
                            if callable(self._get_npc_state):
                                try:
                                    _ns_cand = self._get_npc_state(speaker)
                                except TypeError:
                                    _ns_cand = self._get_npc_state()
                                if isinstance(_ns_cand, dict) and speaker in _ns_cand:
                                    _ns = _ns_cand.get(speaker)
                                elif isinstance(_ns_cand, (list, tuple)):
                                    # СПИСОК состояний (прецеденты :103/:249 — вызов
                                    # без аргументов, результат "or []"). Ищем элемент
                                    # спикера по npc_id/id (dict и объект). Голый список
                                    # в _ns не попадает — иначе .get() ниже падал бы
                                    # AttributeError вне try и убивал обработчик.
                                    for _ns_it in _ns_cand:
                                        _ns_id = (
                                            (_ns_it.get("npc_id") or _ns_it.get("id"))
                                            if isinstance(_ns_it, dict)
                                            else (_loud_getattr(_ns_it, "npc_id", None) or _loud_getattr(_ns_it, "id", None))
                                        )
                                        if _ns_id == speaker:
                                            _ns = _ns_it
                                            break
                                elif _ns_cand is not None:
                                    _ns = _ns_cand
                        except Exception as _ns_err:
                            logger.warning(
                                "[NAME-RESOLVE] npc_states fallback failed: speaker=%s err=%s",
                                speaker,
                                _ns_err,
                            )
                        if _ns is not None:
                            _resolved = (_ns.get("name") if isinstance(_ns, dict) else _loud_getattr(_ns, "name", None)) or (
                                _ns.get("display_name") if isinstance(_ns, dict) else _loud_getattr(_ns, "display_name", None)
                            )
                        if _resolved:
                            logger.info(
                                "[NAME-RESOLVE] fallback npc_states: speaker=%s name=%r",
                                speaker,
                                _resolved,
                            )
                        else:
                            logger.info(
                                "[NAME-RESOLVE] fallback miss: speaker=%s ns_type=%s",
                                speaker,
                                type(_ns).__name__ if _ns is not None else "none",
                            )
                    # имён игрока (name_gate, ADR-O-409): Незнакомец / Имя (?)
                    # / Имя. Прямое обращение подтверждает ЛИЦО, но не имя
                    # (вердикт Мастера). Пустой кеш (флаг off / до первого
                    # drain) — прежнее поведение (паритет).
                    _rm_gate = _loud_getattr(self, "_name_gate_cache", {}) or {}
                    if _rm_gate:
                        _speaker_name = str(_rm_gate.get(speaker) or "Незнакомец")
                    elif speaker in _npc_positions:
                        _sp_data = _npc_positions[speaker]
                        _resolved = (
                            _sp_data.get("name") if isinstance(_sp_data, dict) else _loud_getattr(_sp_data, "name", None)
                        ) or (
                            _sp_data.get("display_name")
                            if isinstance(_sp_data, dict)
                            else _loud_getattr(_sp_data, "display_name", None)
                        )
                        if _resolved:
                            _speaker_name = _resolved
                        else:
                            logger.warning(
                                f"[NPC_DIALOGUE_SUB] speaker '{speaker}' без name в "
                                f"npc_positions — journal хранит npc_id (INV-NPC-NAME drift)"
                            )
                    # Эпистемическая метка канала: игрок-адресат (direct) vs
                    # подслушанное (overheard) — известна в момент записи,
                    # проекция слышанного, не новая истина.
                    _channel = "direct" if listener == "player" else "overheard"
                    # Event Identity (ADR-O-404): сквозная идентичность —
                    # journal-запись наследует финальный event.id NPC_SPOKE
                    # (тот же, что получили все подписчики шины) + событийное
                    # время payload["event_tick"] (ADR-O-399).
                    # INV-PLAYER-AUTHORSHIP (ADR-O-406, защитный слой): speaker='player'
                    # в NPC_SPOKE запрещён на источнике (4 слоя, S292); этот гард —
                    # последняя линия против БУДУЩИХ писателей speaker='player':
                    # авторская реплика уже записана channel="self" (game_loop
                    # append_journal) — повтор = DOUBLE TRUTH журнала с ложным
                    # каналом overheard. Остаётся НАВСЕГДА (вердикт Мастера, S292).
                    # M17-recognition ниже НЕ гардим: tentative-распознавание
                    # адресата легально и для player-спикера.
                    if speaker != "player":
                        # ADR-O-409 writer-gate (флаг, default ON — ROLLOUT-ON, 84a83767):
                        # журнал хранит display_name по NAME-оси — имя
                        # появляется, когда заработано. OFF = прежний
                        # резолв из npc_positions (байтовый паритет).
                        if _NAME_GATE_ENABLED:
                            # FACE-проекция канала = M17-семантика
                            # (direct: разговор состоялся — тот же факт,
                            # по которому drain_pending_recognition
                            # пишет confirmed). Не второй SSOT.
                            _face = _channel == "direct"
                            # SELF_INTRO: спикер произнёс собственное имя.
                            # confirmed (note_name_intro). Частичное — один токен
                            # имени («Я Торнин» при полном «Торнин Серебряная
                            # Луна») -> tentative (note_name_heard): имя услышано
                            # от носителя, но не в канонической форме; решётка
                            # поднимет до confirmed при полной форме. Токен >= 3
                            # знаков, сверка с учётом регистра (роль «кузнец»
                            # в речи НЕ считается именем).
                            if _resolved:
                                if _name_in_text(_resolved, text):
                                    self._avatar_service.note_name_intro(_campaign_id, speaker, _resolved)
                                    logger.info(
                                        "[NAME-NOTE] intro confirmed: speaker=%s name=%r",
                                        speaker,
                                        _resolved,
                                    )
                                else:
                                    _intro_tokens = [_tk for _tk in _resolved.split() if len(_tk) >= 3 and _name_in_text(_tk, text)]
                                    if _intro_tokens:
                                        self._avatar_service.note_name_heard(_campaign_id, speaker, _resolved)
                                        logger.info(
                                            "[NAME-NOTE] heard tentative: speaker=%s name=%r tokens=%r",
                                            speaker,
                                            _resolved,
                                            _intro_tokens,
                                        )
                                    else:
                                        logger.info(
                                            "[NAME-NOTE] tokens miss, skip: speaker=%s resolved=%r text_head=%r",
                                            speaker,
                                            _resolved,
                                            text[:80],
                                        )
                            # NPC_MENTION (ADR-O-409, STOP-вердикт):
                            # чужие имена, услышанные в тексте → tentative
                            # ТОЛЬКО. Identity-link НЕ создаётся: услышать
                            # «Торнин видел Горана» не значит связать имя
                            # Горана с лицом. Кормит NAME-ось, не FACE.
                            for _oid, _odata in _npc_positions.items():
                                if _oid == speaker or _oid == "player":
                                    continue
                                _oname = (
                                    _odata.get("name") if isinstance(_odata, dict) else _loud_getattr(_odata, "name", None)
                                )
                                if _oname and _name_in_text(_oname, text):
                                    self._avatar_service.note_name_heard(_campaign_id, _oid, _oname)
                            _speaker_name = (
                                self._avatar_service.get_name_display(_campaign_id, speaker, _resolved, _face)
                                if _resolved
                                else _speaker_name
                            )
                        self._avatar_service.append_journal(
                            campaign_id=_campaign_id,
                            speaker=(_speaker_name if _speaker_name and _speaker_name != speaker else "Незнакомец"),  # D6-C: raw id скрыт (ADR-O-409)
                            text=text,
                            channel=_channel,
                            event_id=str(_loud_getattr(event, "id", "") or ""),
                            tick=int(_event_tick or tick or 0),
                            npc_id=speaker,  # ADR-O-409: провенанс (машина знает ≠ игрок знает)
                        )
                    # M17 этап 2 (вердикт Мастера: «всё согласовано с логикой
                    # слышимости и видимости»): tentative адресата — ТОЛЬКО здесь,
                    # внутри блока, где уже пройдены порог слышимости
                    # (_dist_to_player < _journal_threshold) и is_canonical.
                    # Адресат структурный (target_id интента), не парсинг текста.
                    if _channel == "direct":
                        # M17 этап 3: NPC адресует речь игроку — спикер
                        # подтверждён ФАКТОМ разговора (не целеполаганием).
                        self._pending_recognition.append((speaker, "confirmed"))
                    elif _channel == "overheard":
                        _addr_id = listener
                        if _addr_id and _addr_id != speaker and _addr_id in _npc_positions:
                            self._pending_recognition.append(_addr_id)
                    # E2 (S256, mini-ADR E2-1..E2-4): реплика ДОСТАВЛЕНА —
                    # мембрана S128/Р-Г пройдена, журнал игрока записан.
                    # Канал EAVESDROP: игрок не адресат (суверенитет E1) и
                    # не говорящий. P7-B (S259): метка по провенансу знания
                    # спикера (secret_id/FULL при приватной громкости);
                    # без проводки/знания -> observation only (E2-наследие).
                    # mark_discovered недостижим вне Bridge (Р1).
                    if listener != "player" and speaker != "player":
                        try:
                            if self._get_discovery_bridge is None:
                                # §1.1 (шаг 2.8): отключение канала громко, поведение прежнее
                                logger.warning("[SILENT-GATE] discovery_bridge отсутствует — EAVESDROP отключён")
                                _bridge = None
                            else:
                                _bridge = self._get_discovery_bridge()
                            if _bridge is not None:
                                # P7-B: метка по провенансу знания спикера
                                _label = self._resolve_eavesdrop_label(speaker, topic, payload) or (None, None)
                                _secret_id, _content_class = _label
                                _bridge.process(
                                    SurfaceEvent(
                                        kind=SurfaceKind.EAVESDROP,
                                        tick=tick,
                                        source_id=speaker,
                                        secret_id=_secret_id,
                                        content_class=_content_class,
                                        subject_hint=(topic or None),
                                    )
                                )
                        except Exception as _e2_err:
                            logger.warning(f"[NPC_DIALOGUE_SUB] eavesdrop emit failed ({speaker}): {_e2_err}")

        # Р-А: SELF_TALK_SENTINEL — внешне слышимое бормотание без агента-адресата.
        # Журнал выше СОХРАНЁН: реплика экстернализована, игрок подслушивает легально.
        # Агентная обработка (STM / отношения / L1) для фантома запрещена: адресат
        # не является субъектом. Лог "X heard Y" для фантома не порождается.
        if listener == SELF_TALK_SENTINEL:
            logger.debug(f"[NPC_DIALOGUE_SUB] self-talk {speaker}: агентная обработка пропущена (journal-only)")
            return

        # Р-Б2: Мембрана адресата (S192-паритет с ClaimEventSubscriber). Агентная
        # обработка (STM / отношения / L1) — только если адресат физически способен
        # воспринять реплику. ПОСЛЕ журнала игрока (Р-Г — отдельный шаг) и ПОСЛЕ
        # sentinel-гарда Р-А. Fail-open по S198-прецеденту (детерминизм важнее
        # молчания): dict-события (тестовый контракт), адресат без позиции,
        # ошибка дистанции — адресат слышит.
        if hasattr(event, "visibility") and self._get_spatial_query:
            _sq_m = self._get_spatial_query()
            if _sq_m is not None and hasattr(_sq_m, "distance"):
                _positions_m = _loud_getattr(_sq_m, "_npc_positions", {})
                if listener in _positions_m:
                    try:
                        _dist_m = _sq_m.distance(speaker, listener)
                        from app.models.npc_state import PerceptualKernel

                        if not PerceptualKernel.can_observe(event, _dist_m, listener, listener):
                            logger.info(
                                f"[NPC_DIALOGUE_SUB] membrane: {listener} не воспринимает "
                                f"реплику {speaker} (dist={_dist_m:.1f}, "
                                f"visibility={getattr(event, 'visibility', '?')})"
                            )
                            return
                    except Exception as _membrane_err:
                        logger.warning(
                            f"[NPC_DIALOGUE_SUB] membrane check failed ({listener}/{speaker}): {_membrane_err}"
                        )

        logger.info(
            f"[NPC_DIALOGUE_SUB] {listener} heard {speaker} (tone={tone}, topic={topic!r}, canonical={is_canonical})"
        )

        try:
            # C1 (инвариант «невалидная генерация не является игровым
            # событием»): реплика-отказ не подлежит агентной обработке —
            # в память/свидетельства/отношения не попадает. Журнал игрока
            # (выше) остаётся отображением молчания. Легаси-издатели без
            # флага — прежнее поведение (fail-open).
            if payload.get("no_valid_response") in (True, "True", "true"):
                logger.info(
                    "[NO_VALID_RESPONSE] агентная обработка пропущена (не событие): "
                    f"speaker={speaker} listener={listener}"
                )
                return
            # C2 (канон молчания BN-SILENCE): «…» — отсутствие реплики, не
            # слова. Журнал игрока выше — отображение молчания (легитимно);
            # агентная обработка (память/свидетельства/отношения) молчанию
            # не подлежит. Страховой слой против любых издателей — прецедент
            # C1 (факт live: summary='…' в памяти как слова NPC).
            if is_silence_text(str(text or "")):
                logger.info(
                    f"[SILENCE] молчание без агентной обработки: speaker={speaker} listener={listener}"
                )
                return
            if is_canonical:
                # AG1-D8p Шаг 3.2 (ADR-O-382): event.id (UUID EventDTO) —
                # ключ Q5-идемпотентности очереди; для dict-событий (тесты)
                # пусто — _process_canonical возьмёт content-hash fallback.
                _event_id = str(_loud_getattr(event, "id", "") or "")
                self._process_canonical(
                    speaker,
                    listener,
                    text,
                    tone,
                    topic,
                    tick,
                    event_id=_event_id,
                    event_tick=_event_tick,
                    claim_id=_claim_id,
                )
            else:
                self._process_ambient(speaker, listener, tone, topic, tick, event_tick=_event_tick)
        except Exception as e:
            logger.exception(f"[NPC_DIALOGUE_SUB] failed for {listener} hearing {speaker}: {e}")

    def _process_canonical(
        self,
        speaker: str,
        listener: str,
        text: str,
        tone: str,
        topic: str,
        tick: int,
        event_id: str = "",
        event_tick: int = 0,
        claim_id: str = "",
    ) -> None:
        """Полная обработка canonical реплики (с текстом от LLM)."""
        _campaign_id = self._get_campaign_id()

        # 1. STM (Short-Term Memory) — добавляем реплику (BUG-DL-05: симметричная запись)
        try:
            # BUG-DL-09: Извлекаем structured update (claims, questions) из реплики
            _stm_before = ""
            _update = None
            # AG1-D8p Шаг 3.2 (ADR-O-382): при D8P_ENABLED экстракция НЕ
            # исполняется в потоке публикатора — enqueue IntelligenceTask
            # (неблокирующе), placeholder-ход ниже пишется немедленно
            # (intent="dialogue" — существующая семантика деградации);
            # смысл доедает позже: очередь → STALE-гейт → MemoryManager.
            # Гонка enqueue→placeholder безопасна: ход пишется тем же
            # потоком через микросекунды, LLM-экстракция длится секунды.
            # OFF (default) = elif-ветка дословно прежний inline-путь
            # (INV-D8P-NOOP). Dubl event.id → enqueue=False, повторная
            # экстракция запрещена (Q5).
            if d8p_enabled():
                _session = self.memory.get_dialogue_session(_campaign_id, listener, partner_id=speaker)
                _stm_before = _session.to_prompt_block()
                _queue = get_intelligence_queue()
                _ev_id = (
                    event_id
                    or hashlib.md5(f"{_campaign_id}:{speaker}:{listener}:{text}:{tick}".encode("utf-8")).hexdigest()
                )
                if _queue is not None:
                    _queue.enqueue(
                        event_id=_ev_id,
                        campaign_id=_campaign_id,
                        speaker=speaker,
                        listener=listener,
                        text=text,
                        stm_before=_stm_before,
                        parent_tick=tick,
                    )
                else:
                    # INV-LLM-LOOP-EXILE by construction: при ON LLM никогда
                    # не зовётся из потока публикатора — даже при сломанной
                    # проводке (громко, не молча; wiring-баг ловится здесь).
                    logger.warning(
                        "[D8P] D8P_ENABLED=1, IntelligenceQueue не wired — "
                        "экстракция пропущена (placeholder-ход записан)"
                    )
            elif self._extractor:
                _session = self.memory.get_dialogue_session(_campaign_id, listener, partner_id=speaker)
                _stm_before = _session.to_prompt_block()
                _update = self._extractor.extract(_stm_before, text, speaker)

            self.memory.add_dialogue_turn(
                campaign_id=_campaign_id,
                npc_id=listener,
                speaker=speaker,
                text=text,
                target_id=listener,
                intent=_update.last_speaker_intent if _update else "dialogue",
                tick=tick,
                partner_id=speaker,  # BUG-DL-05: Per-pair session
            )
            # BUG-DL-09: Применяем обновления темы, claims и open_questions к per-pair сессии
            # (BUG-DLG-007 FIX: симметричный ключ означает, что listener и speaker делят одну сессию)
            if _update:
                _session = self.memory.get_dialogue_session(_campaign_id, listener, partner_id=speaker)
                # СХЕМУ JSON вместо значения («string», «string|null») —
                # раньше она записывалась в память как тема (46 «Тема: string»
                # в промптах, D79b). Артефакт не записывается вовсе.
                _k16_topic = str(_update.topic or "").strip()
                if (
                    _k16_topic.lower() in ("", "string", "string|null", "null", "none", "str")
                    or "string" in _k16_topic.lower()
                ):
                    _k16_topic = ""
                if _k16_topic:
                    _session.topic = _k16_topic
                    _session.topic_confidence = _update.topic_confidence
                for claim in _update.new_claims or []:
                    # Claim Bridge: claims наследуют сквозной event.id
                    # (параметр event_id этой функции — тот же, что у
                    # NPC_SPOKE и journal-записи — позвоночник
                    # provenance, ADR-O-404)
                    _session.add_claim(
                        text=claim.get("text", ""),
                        speaker=speaker,
                        confidence=claim.get("confidence", 0.5),
                        tick=tick,
                        event_id=event_id,
                    )
                for q in _update.raised_questions or []:
                    _session.add_open_question(
                        text=q.get("text", ""),
                        asked_by=speaker,
                        addressed_to=q.get("addressed_to", listener),
                        tick=tick,
                    )
                for q_idx in _update.answered_questions or []:
                    _session.answer_question(q_idx, text, speaker, tick)
        except Exception as mem_err:
            logger.warning(f"[NPC_DIALOGUE_SUB] add_dialogue_turn failed for {listener}/{speaker}: {mem_err}")

            # BUG-DL-06: Отложенная запись в L2 (narrative_cache) через буфер MemoryManager.
            # Фаза 3 следующего тика применит это событие к свежему NPCState.
            # 4.3/ЭТАП-2 (A8/A13): identity dialogue_line наследует позвоночник
            # реплики — event_id это сквозной id NPC_SPOKE (ADR-O-404), рождённый
            # провайдером event_ordinals. Новая нумерация НЕ создаётся.
            # Прежний provisional-seed EventDTO.create ("dialogue_line:{speaker}:0:0")
            # схлопывал ВСЕ реплики спикера в один id (A8-нарушение: разные
            # реплики обязаны давать разные event_id даже в один тик).
            from uuid import UUID as _DlgUUID

            from app.domain.events import EventDTO

            try:
                _dlg_event_id = _DlgUUID(event_id) if event_id else None  # noqa: ENIGMA001  # None = валидное отсутствие данных, не failure
            except ValueError:
                _dlg_event_id = None
            if _dlg_event_id is None:
                # Legacy без позвоночника: детерминированный хэш акта речи
                # (speaker+tick+text) — одна реплика = один id у всех слушателей,
                # разные реплики = разные id, replay-стабильно.
                _dlg_event_id = _DlgUUID(
                    hex=hashlib.md5(f"dialogue_line:{speaker}:{int(tick)}:{text}".encode("utf-8")).hexdigest()
                )
            _dialogue_event = EventDTO.create(
                event_type="dialogue_line",
                source=speaker,
                payload={
                    "npc_id": listener,  # Тот, кто слышит (для записи в его narrative_cache)
                    "text": text,
                    "topic": topic,
                    "tone": tone,
                    "speaker_id": speaker,
                    "scene_state": {},  # Пустой контекст, apply() использует дефолты
                    # 4.3/этап-5 (исправление этапа-4): событийное время
                    # ИСТОЧНИКА (ADR-O-399), не время обработки — fallback
                    # исполняется позже, arrival-tick уже уехал от события.
                    # Fail-open: без штампа источника — arrival-тик
                    # (прецедент Р-Б2), иначе fail-loud apply отбросил бы
                    # отложенную запись.
                    "event_tick": int(event_tick or tick),
                    # 4.3/этап-5 (мост): линия наследуется синтетикой —
                    # отложенная запись памяти слушателя ссылается на ту
                    # же линию, что и оригинал NPC_SPOKE.
                    "claim_id": claim_id,
                    "npc_stress": 0.0,
                },
                visibility="public",
                radius=10.0,
                persistence_level="session",
                event_id=_dlg_event_id,  # 4.3/ЭТАП-2: identity позвоночника (A8/A13)
            )
            self.memory.add_pending_dialogue_memory(_dialogue_event)

        # 3. RelationshipStore
        # NEW-2: Маппим tone на event_type из P2-05 (get_base_delta).
        # Если тон не замапплен (напр. NEUTRAL), дельты равны 0 (предотвращает Double Truth со старой шкалой).
        _TONE_TO_NPC_EVENT = {
            "ANGRY": "npc_insults",
            "MANIPULATIVE": "npc_threatens",
            "FRIENDLY": "npc_helps",
            "FEARFUL": "npc_threatens",
            "FLIRTY": "npc_helps",
        }
        _npc_event_type = _TONE_TO_NPC_EVENT.get(tone)
        if _npc_event_type:
            from app.services.npc.decision.social_deltas import get_base_delta

            delta_trust, delta_fear, _ = get_base_delta(_npc_event_type)
        else:
            delta_trust, delta_fear = 0.0, 0.0
        try:
            # Р-Б1: через RelationshipWriteGate (whitelist/NaN-валидация +
            # provenance cause). Гейт делегирует backend.update() — паритет
            # D3: сатурация/clamp в бекенде, поведение идентично прежнему.
            self._rel_write_gate.apply(
                _campaign_id,
                listener,
                speaker,
                {"trust": delta_trust, "fear": delta_fear},
                cause=f"npc_dialogue_sub:{tone.lower()}",
            )
            logger.info(
                f"[NPC_DIALOGUE_SUB] {listener} rel update: {speaker} trust={delta_trust:+.1f} fear={delta_fear:+.1f}"
            )

            # NEW-3: Bridge 2 — пишем NPC-NPC диалог в L1Chronicle для BeliefCrystallizationEngine
            if self._l1_chronicle:
                from app.domain.identity_events import TraitDriftEvent

                # ADR-O-461 (PE Этап 3): семантика диалога — расклад давления по
                # осям (доверие → привязанность, страх → настороженность),
                # нормированный по сумме абсолютов; масштаб — effect_value.
                _sum_abs = abs(delta_trust) + abs(delta_fear)
                _axes = (
                    {"desire": delta_trust / _sum_abs, "fear": delta_fear / _sum_abs}
                    if _sum_abs > 0
                    else {}
                )
                _drift_event = TraitDriftEvent(
                    tick_id=tick,
                    target_id=listener,
                    source_id=speaker,
                    effect_value=delta_trust,
                    observation_weight=1.0,
                    event_type=f"social_dialogue:{tone}",
                    axes=_axes,
                )
                # ADR-O-399 Iter1: L1 — event-time (submit), не arrival
                self._l1_chronicle.commit_tick_buffer([_drift_event], event_tick or tick)

        except Exception as rel_err:
            logger.warning(f"[NPC_DIALOGUE_SUB] relationship update failed: {rel_err}")

    def _process_ambient(
        self,
        speaker: str,
        listener: str,
        tone: str,
        topic: str,
        tick: int,
        event_tick: int = 0,
    ) -> None:
        """Упрощённая обработка ambient реплики (без LLM-конкретики)."""
        _campaign_id = self._get_campaign_id()

        # Ambient — дельты в 5 раз меньше, без записи в STM
        # NEW-2: Маппим tone на event_type из P2-05 (get_base_delta) с множителем 0.2 для ambient.
        # Если тон не замапплен, дельты равны 0.
        _TONE_TO_NPC_EVENT = {
            "ANGRY": "npc_insults",
            "MANIPULATIVE": "npc_threatens",
            "FRIENDLY": "npc_helps",
            "FEARFUL": "npc_threatens",
            "FLIRTY": "npc_helps",
        }
        _npc_event_type = _TONE_TO_NPC_EVENT.get(tone)
        if _npc_event_type:
            from app.services.npc.decision.social_deltas import get_base_delta

            _bt, _bf, _ = get_base_delta(_npc_event_type)
            delta_trust, delta_fear = _bt * 0.2, _bf * 0.2
        else:
            delta_trust, delta_fear = 0.0, 0.0

        try:
            # Р-Б1: через RelationshipWriteGate — аналогично canonical-ветке.
            self._rel_write_gate.apply(
                _campaign_id,
                listener,
                speaker,
                {"trust": delta_trust, "fear": delta_fear},
                cause=f"npc_dialogue_sub:ambient_{tone.lower()}",
            )
            logger.info(
                f"[NPC_DIALOGUE_SUB] {listener} rel update (ambient): "
                f"{speaker} trust={delta_trust:+.1f} fear={delta_fear:+.1f} (event={_npc_event_type or 'fallback'})"
            )
        except Exception as rel_err:
            logger.warning(f"[NPC_DIALOGUE_SUB] relationship update failed: {rel_err}")

        # NEW-3: Bridge 2 — пишем NPC-NPC диалог в L1Chronicle для BeliefCrystallizationEngine
        try:
            if self._l1_chronicle:
                from app.domain.identity_events import TraitDriftEvent

                # ADR-O-461 (PE Этап 3): расклад давления по осям — как в прямом пути.
                _sum_abs = abs(delta_trust) + abs(delta_fear)
                _axes = (
                    {"desire": delta_trust / _sum_abs, "fear": delta_fear / _sum_abs}
                    if _sum_abs > 0
                    else {}
                )
                _drift_event = TraitDriftEvent(
                    tick_id=tick,
                    target_id=listener,
                    source_id=speaker,
                    effect_value=delta_trust,
                    observation_weight=1.0,
                    event_type=f"social_dialogue:{tone}",
                    axes=_axes,
                )
                # ADR-O-399 Iter1: L1 — event-time (submit), не arrival
                self._l1_chronicle.commit_tick_buffer([_drift_event], event_tick or tick)
        except Exception as chron_err:
            logger.warning(f"[NPC_DIALOGUE_SUB] L1Chronicle append failed: {chron_err}")

    def _build_interpretation(self, tone: str, text: str, topic: str) -> dict:
        """Строит упрощённую интерпретацию реплики для AffectiveIntegrator.

        AffectiveIntegrator обычно получает интерпретацию из InterpretationEngine,
        но для NPC-NPC диалогов мы строим её напрямую из tone — без отдельного
        LLM-вызова для интерпретации.
        """
        _TONE_TO_AFFECT = {
            "ANGRY": {"anger": 0.3, "fear": 0.1, "sadness": 0.0},
            "FRIENDLY": {"joy": 0.2, "trust": 0.1},
            "FLIRTY": {"joy": 0.15, "embarrassment": 0.2},
            "VENTING": {"sadness": 0.2, "empathy": 0.2},
            "MANIPULATIVE": {"suspicion": 0.2, "fear": 0.1},
            "FEARFUL": {"fear": 0.2, "sympathy": 0.1},
            "NEUTRAL": {},
        }
        return {
            "affect_deltas": _TONE_TO_AFFECT.get(tone, {}),
            "source": f"dialogue:{tone}",
            "text": text,
            "topic": topic,
        }

    def _compute_rel_delta(self, tone: str) -> tuple[float, float]:
        """Конвертирует tone в изменения trust/fear."""
        _BASE = {
            "ANGRY": (-0.10, 0.05),
            "FRIENDLY": (0.05, 0.0),
            "FLIRTY": (0.03, 0.0),
            "VENTING": (0.02, 0.0),
            "MANIPULATIVE": (-0.05, 0.02),
            "FEARFUL": (0.0, 0.03),
            "NEUTRAL": (0.005, 0.0),  # Шкала 0..1: привыкание очень медленное
            "PANIC": (-0.02, 0.08),
            "CURIOUS": (0.01, 0.0),
            "SAD": (-0.01, 0.01),
            "SUSPICIOUS": (-0.03, 0.01),
        }
        return _BASE.get(tone, (0.0, 0.0))
