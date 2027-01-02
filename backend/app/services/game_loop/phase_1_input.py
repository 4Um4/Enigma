# path: backend/app/services/game_loop/phase_1_input.py
"""
ФАЗА 1: Input — игрок → EventBus.

Устав 5.1: EventBus.publish() — единственная точка входа событий.
Все действия игрока публикуются здесь, нигде больше.

Назначение: ФАЗА 1 — публикация событий игрока на EventBus (Устав 5.1) + Phase 1 Boundary Adapter (ADR-032)
Зависимости: logging, app.domain.events.EventDTO, app.services.events.event_types.EventType, app.services.events.event_bus.get_event_bus, app.services.will
Основные сущности: resolve_player_intent, publish_player_action, publish_player_speech
"""

import logging
from difflib import get_close_matches
from typing import Any, Dict, Optional

from app.core.loud_getattr import loud_getattr as _lg_la

# P1-07: Лемматизация для Fuzzy Matching (уменьшает ложные срабатывания падежей)
try:
    from pymorphy3 import MorphAnalyzer

    _morph = MorphAnalyzer()
except ImportError:
    _morph = None


def _lemmatize(text: str) -> str:
    """Возвращает нормальную форму слова, если доступен pymorphy3."""
    if not _morph or not text:
        return text
    return str(_morph.parse(text)[0].normal_form)


import re  # S-UE Блок 2: токенизация _content_words (регекс; пункт «не»-детектора — Блок 3)

from app.domain.events import EventDTO
from app.domain.intent import IntentDTO, IntentParametersDTO
from app.domain.intent_profile import ActionType, IntentSemanticField, TargetZone
from app.domain.movement import MovementRequest
from app.models.will import IntentResolution
from app.services.events.event_bus import get_event_bus
from app.services.events.event_types import EventType
from app.services.will import resolve_intent_pressure

logger = logging.getLogger(__name__)


def _resolve_target_reference(field: IntentSemanticField, scene_context: Any) -> str:
    """Слой 2: Target Resolution. Fuzzy matching по списку NPC в сцене."""
    if not field.target_reference or not scene_context:
        return ""

    ref = _lemmatize(field.target_reference.lower())

    # R14 bridge: LLM-слой резолвит цель в canonical id ('maid_lusya'),
    # fuzzy-словарь ниже знает только русские имена → id отлетал в "".
    # Точное совпадение по id решается ДО fuzzy. Raw lower, не lemmatize:
    # pymorphy искажает латиницу.
    if isinstance(scene_context, dict):
        _ref_raw = field.target_reference.lower()
        _npc_ids = {str(k).lower() for k in scene_context.get("npc_positions", {})}
        for _npc in scene_context.get("all_npcs_raw", []) or []:
            if isinstance(_npc, dict) and _npc.get("npc_id"):
                _npc_ids.add(str(_npc["npc_id"]).lower())
        if _ref_raw in _npc_ids:
            logger.warning(f"[TARGET_RESOLVE] R14 exact-id hit: {_ref_raw}")
            return _ref_raw
        # R14b: LLM иногда «вербализует» id английскими словами — сравниваем
        # с id, где '_' заменены пробелами (tavern_keeper_tornin ↔ 'tavern keeper tornin')
        _ref_norm = " ".join(_ref_raw.split())
        for _nid in _npc_ids:
            if _ref_norm == _nid.replace("_", " "):
                logger.warning(f"[TARGET_RESOLVE] R14b verbalized-id hit: {_ref_raw!r} -> {_nid}")
                return _nid

    # Извлекаем словарь {npc_name.lower(): npc_id} из контекста сцены
    # Ожидаем, что scene_context содержит all_npcs_raw или npc_positions с именами
    npc_name_map = {}
    if isinstance(scene_context, dict):
        # Вариант 1: all_npcs_raw
        for npc in scene_context.get("all_npcs_raw", []):
            if isinstance(npc, dict) and npc.get("name") and npc.get("npc_id"):
                npc_name_map[npc["name"].lower()] = npc["npc_id"]
        # Вариант 2: npc_positions
        if not npc_name_map:
            for npc_id, pos_data in scene_context.get("npc_positions", {}).items():
                if isinstance(pos_data, dict):
                    # Поддержка обоих ключей: display_name (DTO) и name (scene_state)
                    if _name := pos_data.get("display_name") or pos_data.get("name"):
                        npc_name_map[_lemmatize(_name.lower())] = npc_id

    # ADR-046: Диагностика Fuzzy Matching (Слой 2)
    logger.warning(f"[TARGET_RESOLVE] ref='{ref}', map_size={len(npc_name_map)}, keys={list(npc_name_map.keys())[:5]}")

    if not npc_name_map:
        return ""

    # P1-07: Fuzzy matching (порог 0.75 — строгий, лемматизация убирает падежи)
    matches = get_close_matches(ref, npc_name_map.keys(), n=1, cutoff=0.75)
    return npc_name_map[matches[0]] if matches else ""


def _content_words(text: str, keep_short: bool = False) -> set:
    """S-UE Блок 2: леммы значимых слов для сверки имён NPC с сырой
    репликой. Зонд-эмпирика: строчная _lemmatize ненадёжна на
    многословных строках — пунктуация отравляет разбор целиком
    ('Спроси трактирщика…' не лемматизировался вовсе). Поэтому:
    (1) регекс-токены без пунктуации; (2) лемматизация ПОСЛОВНО через
    _lemmatize (одиночный токен — её корректный режим).
    keep_short=True — режим мини-fix №3: сохранять 1-2-символьные
    токены («не»/«ни» — отрезались len>2-фильтром, задуманным против
    предлогов сверки имён; догма-зонд: 'Не бей его.' → {'бить','он'},
    частица потеряна). Существующие вызовы (сверка имён) — без
    параметра, поведение байт-неизменно."""
    _out: set = set()
    for _tok in re.findall(r"[а-яёa-z0-9]+", str(text).lower()):
        if len(_tok) > 2 or keep_short:
            _out.add(_lemmatize(_tok))
    return _out


from app.services.input.intent_compressor import (
    _NEGATION_PARTICLES as _UNRESOLVED_NEGATION_LEMMAS,  # noqa: E402  # S-UE 5.2: единый источник частиц
)


def compute_intent_readiness(
    field: IntentSemanticField,
    resolved_target_id: str,
    reference_candidates: list,
) -> str:
    """S-UE Блок 3 (поеапный GO): готовность НАМЕРЕНИЯ к исполнению —
    вычисляется ПОСЛЕ резолва ссылок (поправка №1 Мастера; компрессор не
    решает на данных, которых у него нет). Пять значений IntentReadiness;
    семантическая неоднозначность ≠ PARTIAL. Fail-closed без регрессии боя:
    'Ударь его' (без 'не') = RESOLVED; 'Не бей его' при negated=None
    (признак появится в Блоке 4) = PARTIAL — исполнение закрыто, PLAYER_SPOKE
    остаётся (наблюдение живо). Детектор негации — лемма-частица в raw_text
    без per-act negated: до Блока 4 честно консервативен ('бей, не
    промахнись' блокируется; цена fail-closed документирована)."""
    _facts = field.comprehension_facts or {}
    _action = str(getattr(field.action, "value", field.action) or "")
    _acts = field.semantic_acts or []

    if _action == "UNCERTAIN" and not _facts.get("llm_status") == "OK":
        return "FAILED"
    if reference_candidates:
        return "REFERENCE_AMBIGUOUS"
    if str(getattr(field.ambiguity, "value", "CLEAR")) == "AMBIGUOUS":
        return "SEMANTIC_AMBIGUOUS"

    _world_changing = _action in ("ATTACK", "STEAL", "THREATEN", "MOVE", "GIVE")
    if _world_changing:
        # U-9: решение по структуре, не по самооценке модели
        if not resolved_target_id:
            return "PARTIAL"
    # S-UE мини-fix №3 (вердикт Мастера): неразобранная негация закрывает
    # исполнение не только world-changing-классов, но и ORDER-актов
    # (диалоговый приказ «Не говори ему…» был RESOLVED — противоречие
    # контракту безопасности; спасение акты=[] было случайным). Источник
    # признака — лемма-частица в raw_text (детерминированный, единый с
    # эскалацией 5.2 и world-changing-детектором); negated=None ничего не
    # доказывает: частица ЕСТЬ ∧ ни один акт не разобрал negated → не
    # RESOLVED. Позитивный приказ без частицы («Ударь его») — RESOLVED
    # (пункт 3 контракта) по построению. LLM negated=False на не-реплике
    # разблокирует (мост test_matrix_negated_known_unblocks).
    _has_order = any(str(a.get("type", "")).upper() == "ORDER" for a in _acts)
    if _world_changing or _has_order:
        _negated_known = any(a.get("negated") is not None for a in _acts)
        if not _negated_known and any(
            w in _UNRESOLVED_NEGATION_LEMMAS for w in _content_words(field.raw_text, keep_short=True)
        ):
            return "PARTIAL"
    return "RESOLVED"


def resolve_target_with_candidates(field: IntentSemanticField, scene_context: Any) -> tuple[str, list]:
    """S-UE Блок 2 (поеапный GO): запрет молчаливого автопика цели.

    Эмпирика baseline: REF-01/NEG-05 — LLM сама возвращала id ОДНОГО из
    двух стражников (R14 exact-id «валидировал» выбор; fuzzy не работал:
    порог 0.75 режет родовые термины). Поэтому защита детерминирована по
    СЫРОМУ тексту игрока против имён сцены (Python владеет
    идентификацией сущностей — U-2, «LLM не источник истины»):
      full  — все значимые слова имени NPC присутствуют в реплике;
      partial — хотя бы одно (родовой термин «стражник»).
    Правила: >1 full → неоднозначность; 1 full → выбор (коррекция LLM
    допустима); 0 full и >1 partial → НЕОДНОЗНАЧНОСТЬ: target="" +
    кандидаты, выбор LLM ОТБРАСЫВАЕТСЯ; 1 partial → легитимный родовой
    референс уникального NPC → выбор; 0 упоминаний (анафора «его») →
    прежние пути R14/R14b/fuzzy по target_reference — задокументированное
    ограничение Блока 2 (анафора — Блок 5). Возвращает (target_id|"",
    candidates).
    """
    entries: list = []
    if isinstance(scene_context, dict):
        for npc in scene_context.get("all_npcs_raw", []) or []:
            if isinstance(npc, dict) and npc.get("name") and npc.get("npc_id"):
                entries.append((str(npc["npc_id"]), _content_words(npc["name"])))
        if not entries:
            for npc_id, pos_data in scene_context.get("npc_positions", {}).items():
                if isinstance(pos_data, dict):
                    if _name := pos_data.get("display_name") or pos_data.get("name"):
                        entries.append((str(npc_id), _content_words(_name)))

    if not entries or not field.raw_text:
        return _resolve_target_reference(field, scene_context), []

    # s-ue-b2-ремонт: r14b (verbalized-id: 'tavern keeper tornin') был
    # замещён обёрткой блока 2 — восстановлен как пре-чек fallback-пути
    # (та же механика, что в _resolve_target_reference l62-68)
    if isinstance(scene_context, dict) and field.target_reference:
        _ref_norm = " ".join(field.target_reference.lower().split())
        _npc_ids = {str(k).lower() for k in scene_context.get("npc_positions", {})}
        for _npc in scene_context.get("all_npcs_raw", []) or []:
            if isinstance(_npc, dict) and _npc.get("npc_id"):
                _npc_ids.add(str(_npc["npc_id"]).lower())
        for _nid in _npc_ids:
            if _ref_norm == _nid.replace("_", " "):
                return _nid, []

    raw_words = _content_words(field.raw_text)
    # D2 (3.0): падежи — pymorphy3. Леммы слов реплики и слов имён сводятся
    # в один набор сравнения: «Горану» → «горан» матчится в имя «Горан».
    # Без этого падежная форма проваливалась в анафорный fallback, где
    # LLM-референс («player») перебивал структурного адресата.
    raw_words = raw_words | {lm for lm in ({_lemmatize(w) for w in raw_words}) if lm}
    entries = [(nid, w | {lm for lm in ({_lemmatize(x) for x in w}) if lm}) for nid, w in entries]
    full = [nid for nid, w in entries if w and w.issubset(raw_words)]
    partial = [nid for nid, w in entries if w and (w & raw_words)]

    if len(full) > 1:
        logger.warning(f"[TARGET_RESOLVE] S-UE ambiguous(full): {full}")
        return "", full
    if len(full) == 1:
        return full[0], []
    if len(partial) > 1:
        logger.warning(f"[TARGET_RESOLVE] S-UE ambiguous(partial): {partial}")
        return "", partial
    if len(partial) == 1:
        return partial[0], []

    # 0 текстовых упоминаний: анафора/LLM-резолв — прежние пути
    return _resolve_target_reference(field, scene_context), []


def _resolve_actor_reference(field: IntentSemanticField, scene_context: Any) -> str:
    """ADR-O-315: Разрешение актора (Кто идёт?).
    Возвращает ID актора ("player", "tornin") или пустую строку.
    """
    if not field.actor_reference:
        return "player"  # По умолчанию действие совершает игрок

    ref = _lemmatize(field.actor_reference.lower())

    # Проверяем алиасы игрока
    _player_aliases = {"я", "меня", "мне", "мы", "нас", "нам", "player"}
    if ref in _player_aliases:
        return "player"

    # Если это не игрок, используем fuzzy matching по NPC (как в _resolve_target_reference)
    npc_name_map = {}
    if isinstance(scene_context, dict):
        for npc in scene_context.get("all_npcs_raw", []):
            if isinstance(npc, dict) and npc.get("name") and npc.get("npc_id"):
                npc_name_map[_lemmatize(npc["name"].lower())] = npc["npc_id"]
        if not npc_name_map:
            for npc_id, pos_data in scene_context.get("npc_positions", {}).items():
                if isinstance(pos_data, dict):
                    if _name := pos_data.get("display_name") or pos_data.get("name"):
                        npc_name_map[_name.lower()] = npc_id

    if not npc_name_map:
        return ""

    # P1-07: Fuzzy matching (порог 0.75)
    matches = get_close_matches(ref, npc_name_map.keys(), n=1, cutoff=0.75)
    return npc_name_map[matches[0]] if matches else ""


def resolve_player_intent(
    raw_action: str,
    action_type: str,
    target: str,
    player_dict: Optional[Dict[str, Any]] = None,
    scene_context: Optional[Any] = None,
    semantic_field: Optional[IntentSemanticField] = None,
) -> IntentResolution:
    """Phase 1 Boundary Adapter (ADR-031 Fix).

    Содержит Слой 2 (Target Resolution).
    LLM-парсинг (slow_path/await) КАТЕГОРИЧЕСКИ ЗАПРЕЩЕН в каузальном солвере.
    Семантическое поле передаётся из оркестратора (GameLoop).
    """
    # S118 FIX: LLM Slow-Path вынесен в GameLoop. Ядро только потребляет готовое поле.
    if semantic_field is None:
        logger.debug("[ARCHAE-FASTPATH-FALLBACK] semantic_field is None → UNCERTAIN")
        semantic_field = IntentSemanticField(raw_text=raw_action, action=ActionType.UNCERTAIN)
    else:
        logger.debug(
            f"[ARCHAE-FASTPATH] raw={raw_action!r} result={semantic_field.action_type} target_ref={semantic_field.target_reference}"
        )

    # 2. Слой 2: Разрешение цели (Строка -> ID). S-UE Блок 2: обёртка с
    # кандидатами — молчаливый автопик при неточном матче >1 запрещён
    # (baseline REF-01); readiness по кандидатам — Блок 3.
    resolved_target_id, _ref_candidates = resolve_target_with_candidates(semantic_field, scene_context)
    # ADR-O-315: Разрешение актора (Кто действует?)
    resolved_actor_id = _resolve_actor_reference(semantic_field, scene_context)

    # Формируем канонический IntentDTO
    final_action = semantic_field.action_type.value
    if final_action == "UNCERTAIN" and action_type:
        final_action = action_type

    # ADR-035: Строгая типизация семантики (Убийство Dict[str, Any])
    # ЗАПРЕЩЕНО превращать UNCERTAIN в None — это убивает S28 Gate и Трубу Воли.
    # Система должна знать, что действие неопределено, а не считать, что его нет.
    # D2 (3.0, новая постановка): адресат = структурный dialogue_partner
    # (F-D1b), имена в тексте — тема. Текстовый резолв не перебивает
    # структурного адресата: «Что я вчера сказал Горану?» при partner
    # maid_lusya не должен резолвиться в «player» (анафора) и терять
    # адресата. Конфликт логируется громко (ТЗ: «не гасится молча»).
    # Нет структурного адресата — прежнее поведение (текст-резолв).
    _structural_target = (target or "").strip()
    if _structural_target and resolved_target_id and resolved_target_id != _structural_target:
        logger.warning(
            f"[D2_ADDRESSEE] structural partner {_structural_target!r} overrides text-resolve {resolved_target_id!r} (имя в тексте — тема)"
        )
    _final_target_id = _structural_target or resolved_target_id

    _intent_params = IntentParametersDTO(
        semantic_action=semantic_field.action_type.value,
        actor_id=resolved_actor_id,  # ADR-O-315: Инъекция ID актора
        target_reference=semantic_field.target_reference,
        target_id=resolved_target_id,  # Инъекция ID из Слоя 2 (deprecated; канон — original_intent.target, D2)
        physical_force=semantic_field.physical_force,
        emotional_charge=semantic_field.emotional_charge,
        social_pressure=semantic_field.social_pressure,
        # C4: переносим классификацию акта из SemanticField без переинтерпретации.
        speech_act=(semantic_field.speech_act.value if semantic_field.speech_act else None),
        commitment_level=semantic_field.commitment_level,
        # UnderstandingSchema: прямое отображение SemanticField → DTO
        # (инвариант «понятое не умирает»; UNKNOWN=None, §ENIGMA-003).
        # addressee не заполняется: источника ещё нет, догадка запрещена.
        condition=semantic_field.condition,
        addressee=semantic_field.addressee,
        tool_reference=semantic_field.tool_reference,
        # UNDEFINED = «зоны нет» (дефолт enum) → None: конвенция
        # «нет информации → None» едина с проекцией B-блока (§ENIGMA-003).
        target_zone=(semantic_field.target_zone.value if semantic_field.target_zone != TargetZone.UNDEFINED else None),  # noqa: ENIGMA001
        zone_raw=semantic_field.zone_raw,
        semantic_acts=[dict(a) for a in (semantic_field.semantic_acts or [])],  # копии — не живые ссылки
        proposition_subject=(semantic_field.proposition.subject_id if semantic_field.proposition else None),  # noqa: ENIGMA001
        proposition_predicate=(semantic_field.proposition.predicate.value if semantic_field.proposition else None),  # noqa: ENIGMA001
        proposition_object_id=(semantic_field.proposition.object_id if semantic_field.proposition else None),  # noqa: ENIGMA001
        proposition_polarity=(semantic_field.proposition.polarity if semantic_field.proposition else None),  # noqa: ENIGMA001
        # S-UE Блок 2: кандидаты неоднозначной ссылки доезжают до потребителей
        reference_candidates=(_ref_candidates if _ref_candidates else None),  # noqa: ENIGMA001
        # S-UE Блок 3: readiness — после резолва (поправка №1); гейт
        # исполнения в publish_classified_player_event
        intent_readiness=compute_intent_readiness(semantic_field, resolved_target_id, _ref_candidates),
    )

    intent = IntentDTO(
        action=final_action,
        target=_final_target_id,
        parameters=_intent_params,
        text=raw_action,
    )

    # ADR-O: УБИТ SEMANTIC MOVE BRIDGE. Игрок говорит → NPC решает.
    # Фаза ввода не имеет права генерировать imperative movement.
    # Приказ пробрасывается через Pressure Pipeline → DecisionHub.

    # Если аватара нет в симуляции — давление не вычисляется
    if not player_dict:
        return IntentResolution(original_intent=intent)

    # 3. Слой 3: Вычисление вектора давления (ADR-031)
    # TODO: В будущем resolve_intent_pressure должен принимать IntentSemanticField,
    # а не IntentDTO, чтобы использовать physical_force и emotional_charge.
    pressure = resolve_intent_pressure(intent)

    # ADR-O-315: Сборка готового контракта движения для Симуляции
    _movement_req = None
    if semantic_field.action_type == ActionType.MOVE and resolved_actor_id and resolved_target_id:
        _movement_req = MovementRequest(actor_id=resolved_actor_id, target_actor_id=resolved_target_id)

    return IntentResolution(
        original_intent=intent,
        pressure_profile=pressure,
        movement_request=_movement_req,
    )


def build_intent_projection(
    resolution: Optional[IntentResolution],
) -> Optional[Dict[str, Any]]:
    """G1: observation-only проекция фактического состояния intent-пайплайна.

    Читает frozen IntentResolution (создаётся в resolve_player_intent ДО
    WillpowerGate; мутаций не существует — frozen dataclass, grep-аудит).
    Возвращает ТОЛЬКО фактически существующие поля; отсутствие резолва →
    None («интен не резолвился» ≠ «резолвился в пустоту», §ENIGMA-003).
    Не SSOT, не пишет в эпистемику, обработку не меняет (read-only, копии
    скалярных значений — живых ссылок на pipeline-объекты нет).
    """
    if resolution is None:
        return None
    intent = resolution.original_intent
    params = intent.parameters
    projection: Dict[str, Any] = {
        "action": intent.action,
        "target": intent.target,
        "target_id": intent.target,
    }
    if params.semantic_action is not None:
        projection["semantic_action"] = params.semantic_action
    if params.target_reference is not None:
        projection["target_reference"] = params.target_reference
    if params.actor_id is not None:
        projection["actor_id"] = params.actor_id
    # UnderstandingSchema: новые поля проекции → SP-метрика измерима с B-блока
    if params.condition is not None:
        projection["condition"] = params.condition
    if params.addressee is not None:
        projection["addressee"] = params.addressee
    if params.semantic_acts:
        projection["semantic_acts"] = [dict(a) for a in params.semantic_acts]
    if params.tool_reference is not None:
        projection["tool_reference"] = params.tool_reference
    if params.target_zone is not None:
        projection["target_zone"] = params.target_zone
    if params.zone_raw is not None:
        projection["zone_raw"] = params.zone_raw
    if params.proposition_predicate is not None:
        projection["proposition"] = {
            "subject": params.proposition_subject,
            "predicate": params.proposition_predicate,
            "object": params.proposition_object_id,
            "polarity": params.proposition_polarity,
        }
    return projection


def project_intent_to_hub_event(
    hub_event: Any,
    resolution: Optional[IntentResolution],
) -> Any:
    """Project the resolved player intent onto the NPC decision event.

    The intent's top-level target is canonical; parameters.target_id is
    deprecated and must not be used as a fallback.
    """
    if hub_event is None or resolution is None:
        return hub_event

    from dataclasses import replace

    intent = resolution.original_intent
    params = intent.parameters
    target_id = intent.target.strip() or None
    semantic_action = params.semantic_action
    payload = dict(_lg_la(hub_event, "payload", {}) or {})
    payload.pop("target_id", None)
    payload.pop("semantic_action", None)
    payload.pop("target_reference", None)
    if target_id:
        payload["target_id"] = target_id
    if semantic_action:
        payload["semantic_action"] = semantic_action
    if params.target_reference:
        payload["target_reference"] = params.target_reference.lower()

    return replace(
        hub_event,
        target_id=target_id,
        semantic_action=semantic_action,
        payload=payload,
    )


# --- LEGACY PUBLISHERS (оставлены для совместимости) ---


def _publish_raw_action(
    player_name: str,
    player_text: str,
    action_type: str,
    location: str,
) -> None:
    """Публикация сырого действия игрока — PLAYER_INTERACTS."""
    if player_text.startswith("[TELEGRAPH"):
        return
    try:
        get_event_bus().publish(
            EventDTO.create(
                event_type=EventType.PLAYER_INTERACTS,
                source=player_name,
                payload={
                    "content": player_text,
                    "action_type": action_type,
                    "location": location,
                },
                persistence_level="working",
            )
        )
    except Exception as _bus_err:
        logger.debug(f"[EVENT_BUS] player_action publish skipped: {_bus_err}")


def publish_player_speech(
    player_name: str,
    action_text: str,
    classified_type: str,
    semantic_action: Optional[str] = None,
    target_reference: Optional[str] = None,
) -> None:
    """Публикация вербального действия — PLAYER_SPOKE."""
    if not action_text:
        return
    try:
        _payload = {
            "content": action_text[:120],
            "action_type": classified_type,
        }
        # ADR-035: Проброс семантического вектора от Слоя 1 в каузальную шину
        if semantic_action:
            _payload["semantic_action"] = semantic_action
        if target_reference:
            _payload["target_reference"] = target_reference.lower()  # Нормализация для маппинга

        get_event_bus().publish(
            EventDTO.create(
                event_type=EventType.PLAYER_SPOKE,
                source=player_name or "Игрок",
                payload=_payload,
                persistence_level="working",
            )
        )
    except Exception as _bus_err:
        logger.debug(f"[EVENT_BUS] player_speech publish skipped: {_bus_err}")


# Интенсивность по типу действия — единый источник для EventDTO.payload
from app.domain.constants import ACTION_INTENSITY, action_perception_radius


def publish_classified_player_event(
    shared_context: Any,
    location: str,
    campaign_id: str,
    raw_input: str,
) -> None:
    """Публикация классифицированного события игрока после DM-обработки."""
    _evt_map = {
        "dialogue": EventType.PLAYER_SPOKE,
        "player_interacts": EventType.PLAYER_SPOKE,
        "attack": EventType.PLAYER_ATTACKED,
        "player_attacks": EventType.PLAYER_ATTACKED,
        "player_threatens": EventType.PLAYER_THREATENS,
        "player_insults": EventType.PLAYER_INSULTS,
        # K26-S2: семантический захват (цель ADR-091 override player_grapples).
        "player_grapples": EventType.PLAYER_GRAPPLED,
        # Шаг 1.6.2 (ТЗ Ветвь 1): толчок — отдельная физика (не удар).
        "player_pushes": EventType.PLAYER_PUSHED,
        "push": EventType.PLAYER_PUSHED,
        "player_steals": EventType.THEFT,
        "theft": EventType.THEFT,
        "intimidation": EventType.INTIMIDATION,
        "betrayal": EventType.BETRAYAL,
        "help": EventType.HELP,
        "saved_life": EventType.SAVED_LIFE,
        "move": EventType.PLAYER_MOVED,
        "stealth": EventType.PLAYER_MOVED,
        "player_flees": EventType.PLAYER_MOVED,  # BUG-DLG-004 FIX: NPC реагируют на бегство игрока
        "player_moves": EventType.PLAYER_MOVED,  # П3: «подойти к X» — событие движения (замах из ≤2.0 м достижим)
    }
    _raw_type = shared_context.action_type or "dialogue"

    # S122 FIX: Жёсткий лексический перехват боевых команд (Fast-Path).
    # LLM (DM Router) часто классифицирует "ударить" как dialogue, из-за чего CombatSubscriber не вызывается.
    # Если в тексте есть глаголы агрессии — принудительно выставляем ATTACK.
    _raw_lower = raw_input.lower()
    if any(verb in _raw_lower for verb in ["удар", "бей", "атак", "вреж", "убей", "калеч"]):
        _raw_type = "attack"
        shared_context.action_type = "attack"
        logger.warning(f"[FAST_PATH_ATTACK] Lexical override triggered for input: '{raw_input}'")
    # Шаг 1.6.2: лексический перехват толчка (SHOVE-семейство) — до MOVE-перехвата.
    elif any(verb in _raw_lower for verb in ["толкн", "толка", "пихн", "пиха", "пни", "пина", "поднож", "повал", "свал", "столкн"]):
        _raw_type = "push"
        shared_context.action_type = "push"
        logger.warning(f"[FAST_PATH_PUSH] Lexical override triggered for input: '{raw_input}'")
    # S122 FIX: Лексический перехват команды выхода (Fast-Path).
    # LLM может не распознать "выйти", что приведёт к UNCERTAIN.
    elif any(verb in _raw_lower for verb in ["выйти", "выйд", "покинуть", "дверь", "на выход"]):
        _raw_type = "move"
        shared_context.action_type = "move"
        logger.warning(f"[FAST_PATH_MOVE] Lexical override triggered for input: '{raw_input}'")

    # ADR-082: Case-Insensitive Routing. NLP возвращает 'ATTACK', маппинг ждет 'attack'.
    # Без .lower() удар уходит в PLAYER_SPOKE, минуя CombatSubscriber и ImpactEngine.
    _resolved_type = _evt_map.get(_raw_type.lower(), EventType.PLAYER_SPOKE)
    # S210 (слой 2): честная мембрана действия — из SSOT-таблицы (ADR-148:
    # гигантский радиус пробивает слуховые мембраны). Кража игрока тиха, как кража NPC.
    _evt_radius = action_perception_radius(_raw_type)
    _intensity = ACTION_INTENSITY.get(_raw_type, 0.2)
    # ADR-035: Извлекаем строгую семантику из IntentParametersDTO
    _semantic_action = None
    _target_reference = None
    _target_id = None
    _physical_force = 0.1
    _social_pressure = 0.0
    _classified_speech_act = None
    _semantic_acts: list = []
    _params = None  # S-UE Блок 3: гейт читает readiness — гвард отсутствия DTO (UnboundLocal-урок)
    if hasattr(shared_context, "intent_resolution") and shared_context.intent_resolution:
        _params = shared_context.intent_resolution.original_intent.parameters
        if isinstance(_params, IntentParametersDTO):
            _semantic_action = _params.semantic_action
            _target_reference = _params.target_reference
            _physical_force = _params.physical_force
            _social_pressure = _params.social_pressure
            # C4: тот же распознанный акт переносится в PLAYER_SPOKE;
            # повторной классификации на границе события нет.
            _classified_speech_act = _params.speech_act
            # Consumption v0: акты едут с событием (копии, не живые ссылки).
            _semantic_acts = [dict(a) for a in (_params.semantic_acts or [])]
        else:
            logger.error(f"[SEMANTIC_BRIDGE] Legacy dict parameters detected: {_params}")

        # Л2 (Б-2): фолбэк доставки актов. Comprehension построил акты
        # ([RECONCILE] enriched), но на шве resolve→DTO до публикации они
        # потерялись (live 12:44:38: enriched, PSA молчит). Поле проброшено
        # turn_pipeline в shared_context; здесь восстанавливаем доставку
        # уже построенного понимания (не новое распознавание).
        if not _semantic_acts:
            _sf_field = _lg_la(shared_context, "semantic_field", None)
            if _sf_field is not None:
                _semantic_acts = [dict(a) for a in (_lg_la(_sf_field, "semantic_acts", None) or [])]
                if _semantic_acts:
                    logger.warning(f"[SEMANTIC_BRIDGE] acts fallback from semantic_field: {len(_semantic_acts)}")

        _original_intent = shared_context.intent_resolution.original_intent
        _target_id = _lg_la(_original_intent, "target", None)
        if not _semantic_action:
            logger.debug("[SEMANTIC_BRIDGE] No semantic_action in DTO")
        else:
            logger.warning(
                f"[SEMANTIC_BRIDGE] Extracted: action={_semantic_action}, target={_target_reference}, id={_target_id}, acts={len(_semantic_acts)}"
            )

    # ADR-091: IntentCompressor Priority Override
    # IntentCompressor (50+ ATTACK глаголов) — авторитет классификации.
    # DM Router (16 глаголов) перезаписывает "укусить/толкнуть/душить" → player_interacts.
    # Без override: ATTACK → PLAYER_SPOKE → CombatSubscriber не вызывается → нет крови/боли.
    # ADR-091 diagnostics removed — override logic confirmed working
    if _semantic_action:
        _IC_PRIORITY_MAP = {
            "ATTACK": "attack",
            "THREATEN": "player_threatens",
            "STEAL": "player_steals",
            "MOVE": "move",
            "FLEE": "player_flees",  # BUG-DLG-004 FIX: Маппинг FLEE для IntentCompressor
            # K26-S2: смысловой класс захвата из LLM-компрессора (не лексика).
            "GRAPPLE": "player_grapples",
            # Шаг 1.6.2: толчок/подножка из компрессора — физика толчка.
            "PUSH": "player_pushes",
            "KNOCK_DOWN": "player_pushes",
        }
        _ic_override = _IC_PRIORITY_MAP.get(_semantic_action)
        if _ic_override and _ic_override != _raw_type:
            logger.debug(f"[ADR-091] IntentCompressor override: DM_Router='{_raw_type}' → IC='{_ic_override}'")
            _raw_type = _ic_override
            _resolved_type = _evt_map.get(_raw_type.lower(), EventType.PLAYER_SPOKE)
            _evt_radius = action_perception_radius(_raw_type)

    # S-UE Блок 3: fail-closed гейт исполнения. Не-RESOLVED намерение не
    # материализуется как игровое событие — деградирует до PLAYER_SPOKE
    # (наблюдение живо, исполнение закрыто; прецедент WV-вердикта L761:
    # «попытка ≠ событие»). Перекрывает И S122-лексический перехват, И
    # ADR-091 IC-override: даже переклассифицированный 'attack' не
    # становится PLAYER_ATTACKED при не-RESOLVED. Readiness вычислена в
    # resolve_player_intent (после резолва ссылок).
    _readiness = (
        _lg_la(_params, "intent_readiness", None)  # noqa: ENIGMA001  # None = валидное отсутствие данных, не failure
        # noqa: ENIGMA001,ENIGMA002
        if (_params is not None and isinstance(_params, IntentParametersDTO))
        else None
    )
    if _readiness and _readiness != "RESOLVED" and _resolved_type != EventType.PLAYER_SPOKE:
        logger.warning(
            f"[UE-GATE] intent_readiness={_readiness}: '{_raw_type}' деградирует до PLAYER_SPOKE "
            f"(исполнение закрыто; raw='{raw_input[:60]}')"
        )
        _raw_type = "dialogue"
        _resolved_type = EventType.PLAYER_SPOKE
        _evt_radius = action_perception_radius("dialogue")

    _payload = {
        "location": location,
        "campaign_id": campaign_id,
        "target_id": _target_id or "",
        "raw_input": raw_input,
        # 4.3/ЭТАП-5 (мост, live-fix): content = реплика (усечка как в
        # publish_player_speech) — без него free-ASSERT-минт клейма в
        # ClaimEventSubscriber.on_player_spoke не срабатывает (payload без
        # content = no-op), мост related_claim_ids в бою мёртв.
        "content": raw_input[:120],
        "action_type": _raw_type,
        "intensity": _intensity,
        # C4 provenance: игровое время речи (ClaimEvent использует event_tick).
        "event_tick": int(_lg_la(shared_context, "current_tick", 0) or 0),
    }
    if _classified_speech_act:
        _payload["speech_act"] = _classified_speech_act
    # Проброс семантического вектора Слоя 1 для NPC-рефлексов (ADR-035)
    if _semantic_action:
        _payload["semantic_action"] = _semantic_action
        _payload["physical_force"] = _physical_force
        _payload["social_pressure"] = _social_pressure
        # Шаг 1.6.2: подножка/повал — потеря опоры (валит без порога Δv);
        # простой толчок — только импульсное смещение.
        if _semantic_action in ("KNOCK_DOWN",):
            _payload["knock_down"] = True
    if _target_reference:
        _payload["target_reference"] = _target_reference.lower()
    # Consumption v0 (вердикт Мастера): semantic_acts доезжают до шины —
    # инвариант «понятое не умирает на SemanticField→DTO→payload границе».
    # Потребитель: PlayerSpeechActSubscriber (SELF_INTRODUCTION → Claim).
    if _semantic_acts:
        _payload["semantic_acts"] = _semantic_acts
    # G3-C FIX (кардинальность): PLAYER_ATTACKED публикует ЕДИНСТВЕННЫЙ
    # владелец — INPUT_MERGE боевая труба (tick_orchestrator, rng_seed
    # детерминизм F3-1, payload дополнен semantic_action). Здесь публикация
    # ATTACK подавлена (иначе дубль: двойной ImpactEngine/VITAL_EVAL/
    # SOCIAL_EMA — подтверждено логом injuries 1→2). Классификация и
    # intent_resolution ниже по потоку сохранены.
    if _resolved_type == EventType.PLAYER_ATTACKED:
        logger.info(
            "[G3C] PLAYER_ATTACKED publication deferred to INPUT_MERGE combat pipe "
            f"(target={_payload.get('target_id')}, semantic={_payload.get('semantic_action')})"
        )
        return
    # K26-S2f: попытка ≠ событие — захват, отклонённый WV, не публикуется.
    if _resolved_type == EventType.PLAYER_GRAPPLED and getattr(shared_context, "action_rejected", False):
        logger.warning(
            f"[WV] player_grappled publication suppressed "
            f"(action_rejected: {_lg_la(shared_context, 'rejection_reason', '')})"
        )
        return
    _game_evt = EventDTO.create(
        event_type=_resolved_type.value,
        source="player",
        payload=_payload,
        radius=_evt_radius,
    )
    get_event_bus().publish(_game_evt)
    logger.warning(
        f"[EVENT_BUS] Published: {_game_evt.type}, target={_game_evt.payload.get('target_id')}, action_type={_raw_type}"
    )
    # L1 Фиксация перенесена в npc_orchestration.py (единая точка каузальной эмиссии).
