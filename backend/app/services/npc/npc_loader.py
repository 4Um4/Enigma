from __future__ import annotations

# backend/app/services/npc/npc_loader.py
"""
NPC Profile Loader (Config -> L0 Profile).
Загружает статичные данные NPC из config/npc/ с поддержкой наследования:
  base → archetype → mixins → individual
Приоритет: individual > mixin > archetype > base
Зависимости: app.models.npc_profile, typing, json, pathlib
"""


import json
import logging
from pathlib import Path
from typing import TYPE_CHECKING, Any, Dict, List, Optional, Tuple, cast

if TYPE_CHECKING:
    from app.models.npc.beliefs import BeliefState

from app.models.npc_profile import NPCProfileL0, PsycheBase
from app.models.npc_state import NPCState, WillState, _emotion_from_str, _pk_from_dict

# Путь к статичным конфигам NPC (read-only зона)
_CONFIG_NPC_ROOT = Path(__file__).parent.parent.parent.parent.parent / "config" / "npc"

logger = logging.getLogger(__name__)


# Локализация стандартных предметов инвентаря NPC
_ITEM_DISPLAY_NAMES: Dict[str, str] = {
    "apron": "фартук",
    "keys": "ключи",
    "coin_pouch": "кошелёк",
    "dagger": "кинжал",
    "sword": "меч",
    "bow": "лук",
    "torch": "факел",
    "lantern": "фонарь",
    "rope": "верёвка",
    "lock": "замок",
    "tray": "поднос",
    "maid_dress": "платье служанки",
    "notebook": "записная книжка",
    "scales": "весы",
    "pipe": "трубка",
    "cloak": "плащ",
}


def get_item_display_name(item_id: str) -> str:
    """Возвращает локализованное имя предмета или сам item_id как fallback."""
    return _ITEM_DISPLAY_NAMES.get(item_id, item_id)


# =============================================================================
# СИСТЕМА НАСЛЕДОВАНИЯ КОНФИГОВ
# =============================================================================


def _load_json_file(path: Path) -> Dict[str, Any]:
    """Загружает JSON файл. Падает при ошибке — конфиги критичны."""
    if not path.exists():
        raise FileNotFoundError(f"[NPC_LOADER] Config not found: {path}")
    with open(path, "rb") as bf:
        payload: Dict[str, Any] = json.loads(bf.read().decode("utf-8-sig"))
        return payload


def _deep_merge(base: Dict[str, Any], override: Dict[str, Any]) -> Dict[str, Any]:
    """
    Рекурсивный мерж двух словарей.
    override имеет приоритет над base.
    Списки ЗАМЕНЯЮТСЯ (для visible_markers и т.д. это правильно — individual определяет свой список).
    Ключи с '_' (метаданные) пропускаются.
    """
    result = base.copy()
    for key, value in override.items():
        if key.startswith("_"):
            continue  # _version, _type, _inherits — метаданные, не мержим
        if key in result and isinstance(result[key], dict) and isinstance(value, dict):
            result[key] = _deep_merge(result[key], value)
        else:
            result[key] = value
    return result


def _load_archetype_chain(individual_data: Dict[str, Any]) -> Dict[str, Any]:
    """
    Собирает полную статику NPC по цепочке наследования.
    Порядок мержа определяет приоритет: individual > mixin > archetype > base
    """
    # 1. Базовый гуманоид (фундамент)
    base_path = _CONFIG_NPC_ROOT / "archetypes" / "_base_humanoid.json"
    merged = _load_json_file(base_path)

    # 2. Архетип (профессия)
    archetype_name = individual_data.get("_archetype", "")
    if archetype_name:
        archetype_path = _CONFIG_NPC_ROOT / "archetypes" / f"{archetype_name}.json"
        archetype_data = _load_json_file(archetype_path)
        merged = _deep_merge(merged, archetype_data)

    # 3. Миксины (модификаторы, применяются в порядке объявления)
    for mixin_name in individual_data.get("_mixins", []):
        mixin_path = _CONFIG_NPC_ROOT / "mixins" / f"{mixin_name}.json"
        mixin_data = _load_json_file(mixin_path)
        merged = _deep_merge(merged, mixin_data)

    # 4. Индивидуальные данные (высший приоритет — конкретный NPC)
    merged = _deep_merge(merged, individual_data)

    # v2.2 Spatial Ontology: Сохраняем _archetype для инъекции в NPCProfileL0.
    # _deep_merge пропускает ключи с '_', поэтому инъектируем явно после мержа.
    if "_archetype" in individual_data:
        merged["_archetype"] = individual_data["_archetype"]

    # Шаг 3.1 (ТЗ Ветвь 1): тело NPC — данные архетипа, проверяются на рождении.
    _validate_body_capabilities(merged)

    return merged


# Допустимые ключи = поля BodyCapabilities без body_parts (части рига —
# не архетипная характеристика, живут в профильных данных).
_CAP_FIELDS = {
    "radius",
    "height",
    "can_walk",
    "can_jump",
    "max_jump_height",
    "max_jump_distance",
    "movement_speed",
    "mass_kg",  # Шаг 1.6: К-9 мост силы (толчки/коллизии)
    "gravity_scale",  # вердикт Мастера 2027-01-03: личная тяжесть (ци-путь)
}
_CAP_BOOL_FIELDS = {"can_walk", "can_jump"}
_CAP_RANGES: Dict[str, tuple] = {
    "radius": (0.1, 1.0),
    "height": (0.5, 3.0),
    "max_jump_height": (0.0, 3.0),
    "max_jump_distance": (0.0, 10.0),
    "movement_speed": (0.05, 3.0),
    "mass_kg": (10.0, 400.0),
    "gravity_scale": (0.05, 1.5),
}


def _validate_body_capabilities(merged: Dict[str, Any]) -> None:
    """Валидация блока body_capabilities архетипа (Шаг 3.2, fail-loud).

    Неизвестный ключ или нечисловое значение — ERROR (исключение: битые данные
    молча превращаются в дефолт dataclass и маскируют опечатку);
    значение вне физического диапазона — WARNING (геймдизайн-выбор возможен,
    но подозрителен).
    """
    caps = merged.get("body_capabilities")
    if not caps:
        return
    if not isinstance(caps, dict):
        raise ValueError(
            f"body_capabilities должен быть словарём полей BodyCapabilities, получено: {type(caps).__name__}"
        )
    for key, value in caps.items():
        if key not in _CAP_FIELDS:
            raise ValueError(
                f"body_capabilities.{key} — неизвестное поле (допустимо: {sorted(_CAP_FIELDS)})"
            )
        if key in _CAP_BOOL_FIELDS:
            if not isinstance(value, bool):
                raise ValueError(f"body_capabilities.{key} — ожидался bool, получено: {value!r}")
            continue
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError(f"body_capabilities.{key} — ожидалось число, получено: {value!r}")
        rng = _CAP_RANGES.get(key)
        if rng and not (rng[0] <= float(value) <= rng[1]):
            logger.warning(
                "[NPC_LOADER] body_capabilities.%s=%s вне диапазона %s — проверьте данные архетипа",
                key, value, rng,
            )


def reload_archetype_for(npc_dict: Dict[str, Any], new_archetype: str) -> Dict[str, Any]:
    """Перезагружает schedule + activity_map из нового архетипа, сохраняя runtime-overlay (P2-11).

    ADR-TIFL-003: При кризисе идентичности NPC может сменить архетип.
    Эта функция перезагружает статические данные (schedule, activity_map) из нового архетипа,
    но сохраняет все runtime-поля (stress, relationship_cache, body_state и т.д.).
    """
    # Stage 0: Упразднён whitelist _RUNTIME_TOP_LEVEL_KEYS.
    # Сохраняем ВЕСЬ текущий словарь как overlay, затем накладываем его поверх новой статики.
    _runtime_overlay = npc_dict.copy()

    # Удаляем метаданные, чтобы они не затёрли новые
    _runtime_overlay.pop("_archetype", None)
    _runtime_overlay.pop("_mixins", None)

    npc_dict["_archetype"] = new_archetype
    _new_static = _load_archetype_chain(npc_dict)

    # Глубоко мержим runtime поверх новой статики
    _merged = _deep_merge(_new_static, _runtime_overlay)
    logger.info(f"[NPC_LOADER] Reloaded archetype for {npc_dict.get('id')}: -> {new_archetype}")
    return _merged


def load_npc_profiles_from_config() -> Dict[str, NPCProfileL0]:
    """
    Загружает все NPC из config/npc/individuals/.
    Для каждого: собирает цепочку наследования → парсит в NPCProfileL0.
    Возвращает словарь {npc_id: NPCProfileL0}.
    """
    profiles: Dict[str, NPCProfileL0] = {}
    individuals_dir = _CONFIG_NPC_ROOT / "individuals"

    if not individuals_dir.exists():
        logger.warning(f"[NPC_LOADER] Individuals directory not found: {individuals_dir}")
        return profiles

    for json_file in individuals_dir.glob("*.json"):
        try:
            individual_data = _load_json_file(json_file)
            merged = _load_archetype_chain(individual_data)
            profile = load_profile_from_legacy_json(merged)
            profiles[profile.id] = profile
            logger.debug(f"[NPC_LOADER] Loaded profile: {profile.id} from {json_file.name}")
        except Exception as e:
            logger.error(f"[NPC_LOADER] Failed to load {json_file.name}: {e}")
            raise

    return profiles


def load_social_base() -> Dict[str, Any]:
    """
    Загружает статичные социальные связи из config/npc/social/.
    Runtime-мутации хранятся отдельно в saves/.
    """
    social_dir = _CONFIG_NPC_ROOT / "social"
    relations: Dict[str, Any] = {}

    if not social_dir.exists():
        return relations

    for json_file in social_dir.glob("*.json"):
        data = _load_json_file(json_file)
        relations.update(data.get("relations", {}))

    return relations


def _enrich_with_social_relations(
    npcs: List[Dict[str, Any]],
    relations: Dict[str, Any],
) -> None:
    """Обогащает NPC dict связями из village_relations.json.

    village_relations.json использует шкалу 0-1 (base_trust: 0.3).
    SocialDecayHandler ожидает шкалу 0-100.
    Конвертация: base_trust * 100.

    Формат обогащения:
      relationship_cache[target] = {trust, fear, attraction, base_trust, nature}
      base_values[target] = base_trust * 100

    R8 (ADR-O-398): base_affection [-1..1] → attraction [-100..100] —
    attraction ∈ _LEGACY_SCALARS (заявленный слот V2-контракта,
    relationship_state_store.py:70). До этого патча обогащение роняло
    base_affection: тёплый мир канона (6 пар, включая lusya→borko 0.8)
    был невидим runtime-решениям — находка R8, поймана production-пробом.

    Не перезаписывает существующие записи (runtime мог мутировать).
    Мутирует NPC dicts in-place — вызывается только при загрузке.
    """
    # Индекс NPC по ID для быстрого поиска
    npc_by_id: Dict[str, Dict[str, Any]] = {}
    for npc in npcs:
        if isinstance(npc, dict):
            _id = npc.get("id", "")
            if _id:
                npc_by_id[_id] = npc

    for source_id, targets in relations.items():
        if source_id not in npc_by_id:
            logger.debug(f"[NPC_LOADER] Social relation source '{source_id}' not found in loaded NPCs, skipping")
            continue

        npc = npc_by_id[source_id]

        # Инициализация relationship_cache
        if "relationship_cache" not in npc or not isinstance(npc["relationship_cache"], dict):
            npc["relationship_cache"] = {}
        rc = npc["relationship_cache"]

        # Инициализация base_values
        if "base_values" not in npc or not isinstance(npc["base_values"], dict):
            npc["base_values"] = {}
        bv = npc["base_values"]

        for target_id, rel_data in targets.items():
            if not isinstance(rel_data, dict):
                continue

            base_trust_01 = float(rel_data.get("base_trust", 0.0))
            base_trust_100 = base_trust_01 * 100.0
            # R8: тёплая ось — та же конверсия, что trust (шаг находки:
            # attraction заявлен V2-контрактом, но никогда не наполнялся)
            base_affection_100 = float(rel_data.get("base_affection", 0.0)) * 100.0
            nature = rel_data.get("nature", "unknown")

            # Не перезаписываем существующие (runtime мог мутировать)
            if target_id not in rc:
                rc[target_id] = {
                    "trust": base_trust_100,
                    "fear": 0.0,
                    "attraction": base_affection_100,
                    "base_trust": base_trust_100,
                    "nature": nature,
                }

            if target_id not in bv:
                bv[target_id] = base_trust_100

    logger.debug(f"[NPC_LOADER] Enriched {len(npcs)} NPCs with social relations")


# =============================================================================
# СИСТЕМА МЕРЖА STATIC + RUNTIME (ШАГ 1.5.3b)
# =============================================================================

# Поля, которые являются RUNTIME и перезаписываются из npc_runtime.json
# Static поля (willpower, breakpoint, drives, description и т.д.) НЕ перезаписываются
# Stage 0: Упразднены whitelist'ы _RUNTIME_PSYCHE_KEYS, _RUNTIME_TOP_LEVEL_KEYS,
# _RUNTIME_FLAGS_KEYS, _RUNTIME_ROUTINE_KEYS (ADR-118 DOUBLE TRUTH fix).
# Теперь мерж выполняется рекурсивно через _deep_merge, сохраняя все runtime-поля.


def _apply_runtime_overlay(static_npc: Dict[str, Any], runtime_npc: Dict[str, Any]) -> Dict[str, Any]:
    """
    Глубоко мержит runtime-поля из runtime_npc поверх static_npc.
    Static поля НЕ перезаписываются на верхнем уровне, но runtime-данные
    внутри словарей (psyche, body_state и т.д.) обновляются рекурсивно.
    Stage 0: Упразднён whitelist _RUNTIME_TOP_LEVEL_KEYS (DOUBLE TRUTH fix).
    """
    result = _deep_merge(static_npc, runtime_npc)

    # Возвращаем метаданные static, если они были затёрты runtime-дампом
    if "_archetype" in static_npc:
        result["_archetype"] = static_npc["_archetype"]
    if "_mixins" in static_npc:
        result["_mixins"] = static_npc["_mixins"]

    return result


def load_npcs_merged(runtime_path: Optional[Path] = None) -> List[Dict[str, Any]]:
    """
    Загружает NPC из config/npc/ с наложением runtime из файла сохранения.
    Возвращает List[Dict] в формате совместимом с game_loop.

    Если runtime_path не указан или не существует — возвращается чистый static.
    Это позволяет:
    - Начать новую игру: static из config, runtime пустой
    - Продолжить игру: static из config + runtime из npc_runtime.json
    - Обновить конфиг: static меняется, runtime сохраняется
    """
    # 1. Загружаем static из config/npc/individuals/ с наследованием
    individuals_dir = _CONFIG_NPC_ROOT / "individuals"
    static_npcs: List[Dict[str, Any]] = []

    if not individuals_dir.exists():
        logger.warning(f"[NPC_LOADER] Individuals directory not found: {individuals_dir}")
        return static_npcs

    for json_file in sorted(individuals_dir.glob("*.json")):
        try:
            individual_data = _load_json_file(json_file)
            merged_static = _load_archetype_chain(individual_data)
            static_npcs.append(merged_static)
        except Exception as e:
            logger.error(f"[NPC_LOADER] Failed to load {json_file.name}: {e}")
            raise

    # 1.5 Загружаем социальные связи для обогащения NPC→NPC
    social_base = load_social_base()

    # 2. Если нет runtime — обогащаем и возвращаем static
    if not runtime_path or not runtime_path.exists():
        _enrich_with_social_relations(static_npcs, social_base)
        # CCH-4 P1 FIX: chronicle relations применяются ТОЛЬКО при new game
        # (relationship_cache пуст или не содержит chronicle_origin).
        # На каждом тике не перезаписывать — runtime-изменения теряются.
        _needs_chronicle_relations = any(
            not npc.get("relationship_cache")
            or not any(v.get("chronicle_origin") for v in npc.get("relationship_cache", {}).values())
            for npc in static_npcs
        )
        if _needs_chronicle_relations:
            _enrich_with_chronicle_relations(static_npcs)

        # CCH-4 P2 FIX: chronicle seed (beliefs, imprints, memories) применяется
        # ТОЛЬКО при new game (psyche.beliefs пуст И narrative_cache пуст).
        # Применяется к оригинальному dict, который попадает в LifeEngine cache.
        # На каждом тике не перезаписывать — runtime-изменения теряются.
        for _npc in static_npcs:
            _psyche = _npc.get("psyche", {})
            _narrative = _npc.get("narrative_cache", [])
            if not _psyche.get("beliefs") and not _narrative:
                _npc_id = _npc.get("id") or _npc.get("npc_id")
                if _npc_id:
                    from app.services.chronicle import chronicle_seeder as _cseed

                    _doc = _cseed.canonical_chronicle(_npc_id)
                    if _doc:
                        # 1. Beliefs & Imprints
                        _apply_chronicle_seed_to_dict(_npc, _psyche)
                        # 2. Memories (narrative_cache)
                        _memories = _cseed.build_seed_memories(_npc_id, _doc)
                        if _memories:
                            _cache_list = []
                            for _item in _memories:
                                _d = {**_item.__dict__, "_memory_type": type(_item).__name__}
                                if "tags" in _d and isinstance(_d["tags"], tuple):
                                    _d["tags"] = list(_d["tags"])
                                if "known_by" in _d and isinstance(_d["known_by"], tuple):
                                    _d["known_by"] = list(_d["known_by"])
                                if "hidden_from" in _d and isinstance(_d["hidden_from"], tuple):
                                    _d["hidden_from"] = list(_d["hidden_from"])
                                _cache_list.append(_d)
                            _npc["narrative_cache"] = _cache_list

        # ENTITY BIRTH CONTRACT (дублируется для обоих путей выхода из функции)
        from app.models.npc_state import BODY_STATE_HEALTHY

        for npc in static_npcs:
            if not npc.get("body_state"):
                npc["body_state"] = dict(BODY_STATE_HEALTHY)
            if "npc_id" not in npc and "id" in npc:
                npc["npc_id"] = npc["id"]

        logger.info(f"[NPC_LOADER] No runtime file, loaded {len(static_npcs)} NPCs from config only")
        return static_npcs

    # 3. Загружаем runtime и строим индекс по ID
    try:
        with open(runtime_path, "r", encoding="utf-8") as f:
            runtime_list = json.load(f)
        runtime_by_id: Dict[str, Dict[str, Any]] = {npc["id"]: npc for npc in runtime_list if "id" in npc}
    except Exception as e:
        logger.warning(f"[NPC_LOADER] Failed to load runtime {runtime_path}: {e}, using static only")
        result = list(static_npcs)
    else:
        # 4. Мержим runtime поверх static
        result = []
        for static_npc in static_npcs:
            npc_id = static_npc.get("id")
            if npc_id and npc_id in runtime_by_id:
                merged = _apply_runtime_overlay(static_npc, runtime_by_id[npc_id])
                result.append(merged)
                logger.debug(f"[NPC_LOADER] {npc_id}: static + runtime merged")
            else:
                result.append(static_npc)
                logger.debug(f"[NPC_LOADER] {npc_id}: static only (no runtime data)")

    _enrich_with_social_relations(result, social_base)
    # CCH-4 P1 FIX: chronicle relations применяются ТОЛЬКО при new game
    # (relationship_cache пуст или не содержит chronicle_origin).
    # На каждом тике не перезаписывать — runtime-изменения теряются.
    _needs_chronicle_relations = any(
        not npc.get("relationship_cache")
        or not any(v.get("chronicle_origin") for v in npc.get("relationship_cache", {}).values())
        for npc in result
    )
    if _needs_chronicle_relations:
        _enrich_with_chronicle_relations(result)

    # CCH-4 P2 FIX: chronicle seed (beliefs, imprints, memories) применяется
    # ТОЛЬКО при new game (psyche.beliefs пуст И narrative_cache пуст).
    # Применяется к оригинальному dict, который попадает в LifeEngine cache.
    # На каждом тике не перезаписывать — runtime-изменения теряются.
    for _npc in result:
        _psyche = _npc.get("psyche", {})
        _narrative = _npc.get("narrative_cache", [])
        if not _psyche.get("beliefs") and not _narrative:
            _npc_id = _npc.get("id") or _npc.get("npc_id")
            if _npc_id:
                from app.services.chronicle import chronicle_seeder as _cseed

                _doc = _cseed.canonical_chronicle(_npc_id)
                if _doc:
                    # 1. Beliefs & Imprints
                    _apply_chronicle_seed_to_dict(_npc, _psyche)
                    # 2. Memories (narrative_cache)
                    _memories = _cseed.build_seed_memories(_npc_id, _doc)
                    if _memories:
                        _cache_list = []
                        for _item in _memories:
                            _d = {**_item.__dict__, "_memory_type": type(_item).__name__}
                            if "tags" in _d and isinstance(_d["tags"], tuple):
                                _d["tags"] = list(_d["tags"])
                            if "known_by" in _d and isinstance(_d["known_by"], tuple):
                                _d["known_by"] = list(_d["known_by"])
                            if "hidden_from" in _d and isinstance(_d["hidden_from"], tuple):
                                _d["hidden_from"] = list(_d["hidden_from"])
                            _cache_list.append(_d)
                        _npc["narrative_cache"] = _cache_list

    # ENTITY BIRTH CONTRACT: NPC входит в систему как полностью валидная сущность.
    # Без этого idle path (LifeEngine.tick → load_npcs_merged) получает NPC без body_state
    # → SOMATIC_VETO блокирует когнитивный pipeline → NPC = инертные объекты.
    # GameLoop._load_npcs_with_runtime дублировал эту логику (ADR-O-146) —
    # но idle path обходит GameLoop, вызывая load_npcs_merged напрямую.
    from app.models.npc_state import BODY_STATE_HEALTHY

    for npc in result:
        if not npc.get("body_state"):
            npc["body_state"] = dict(BODY_STATE_HEALTHY)
        # npc_id из "id" — единый инвариант идентичности
        if "npc_id" not in npc and "id" in npc:
            npc["npc_id"] = npc["id"]

    logger.info(f"[NPC_LOADER] Loaded {len(result)} NPCs (config + runtime from {runtime_path.name})")
    return result


def materialize_inventory(raw_npc: Dict[str, Any]) -> Dict[str, int]:
    """
    Материализует физический инвентарь NPC из seed-данных JSON.
    Читает carried_objects — явный список физических предметов роли.
    Валидирует каждый предмет через world_ontology перед регистрацией.
    Вызывается один раз при инициализации новой сцены — не в рантайме.
    """
    from app.services.world.world_ontology import is_physical_object

    result: Dict[str, int] = {}
    for obj_id in raw_npc.get("carried_objects", []):
        if is_physical_object(obj_id):
            result[obj_id] = 1
        else:
            logger.debug(f"[NPC_LOADER] Пропущен non-physical маркер '{obj_id}' у NPC {raw_npc.get('id')}")
    return result


def load_profile_from_legacy_json(raw_data: Dict[str, Any]) -> NPCProfileL0:
    """
    Парсит словарь в строгий NPCProfileL0.
    Работает как с legacy major_npcs.json, так и со смерженным конфигом из config/npc/.

    ПРАВИЛО: Если обязательного поля нет — падаем сразу.
    Ошибки в JSON профиля — это критический сбой кампании.
    """
    try:
        psyche_raw = raw_data.get("psyche", {})

        psyche_base = PsycheBase(
            willpower=int(psyche_raw.get("willpower", 50)),
            breakpoint=int(psyche_raw.get("breakpoint", 80)),
            loyalty_base=int(psyche_raw.get("loyalty_true", psyche_raw.get("loyalty_base", 50))),
        )

        # Извлекаем только базовые драйвы. Динамические веса (social_stats) игнорируются.
        drives_raw = raw_data.get("drives", {})
        drives_base = {
            "control": float(drives_raw.get("control", 0.0)),
            "significance": float(drives_raw.get("significance", 0.0)),
            "fear": float(drives_raw.get("fear", 0.0)),
            "desire": float(drives_raw.get("desire", 0.0)),
        }

        # ADR-O-MEMETIC-002: Загрузка VoiceArchetype из Canon.
        # Если указан voice_archetype_id, он переопределяет voice_profile из JSON.
        _archetype_id = raw_data.get("voice_archetype_id")
        _voice_profile = raw_data.get("voice_profile", "")

        if _archetype_id:
            from app.domain.memetic.voice_archetype import load_voice_archetype

            _archetype_data = load_voice_archetype(_archetype_id)
            if _archetype_data and _archetype_data.voice_profile:
                _voice_profile = _archetype_data.voice_profile

        # CCH-1 / ADR-O-420: возраст (Слой 0 AUTHORING). Отсутствие в legacy
        # JSON = None (Vacuum §ENIGMA-003, а не 0). int() на мусоре → TypeError,
        # ловится внешним except → fail-loud (L4).
        _birth_epoch = raw_data.get("birth_epoch")
        _age_at_start = raw_data.get("age_at_game_start")
        if _birth_epoch is not None:
            _birth_epoch = int(_birth_epoch)
        if _age_at_start is not None:
            _age_at_start = int(_age_at_start)

        profile = NPCProfileL0(
            id=raw_data["id"],
            name=raw_data.get("name", "Unknown"),
            tier=raw_data.get("tier", "minor"),
            gender=raw_data.get("gender", "male"),
            archetype=raw_data.get("_archetype", "commoner"),
            species=raw_data.get("species", ""),
            drives_base=drives_base,
            psyche_base=psyche_base,
            # voice_profile берётся из архетипа (если есть), иначе из JSON.
            voice_profile=_voice_profile,
            backstory=raw_data.get("backstory", raw_data.get("description", "")),
            # DEF-2: приватная часть биографии — грузится в профиль, но ни один
            # промпт-канал её не читает. Раскрытие — только через P5-гейт.
            private_backstory=raw_data.get("private_backstory", ""),
            author_notes=raw_data.get("author_notes", ""),
            core_orientation=raw_data.get("core_orientation", "survival"),
            voice_archetype_id=_archetype_id,
            birth_epoch=_birth_epoch,
            age_at_game_start=_age_at_start,
            # C3 Identity Schema: раздельные поля читаются только в v2-анкетах.
            # Legacy (без маркера) — сырая строка name, occupation/epithet = None,
            # никакой нормализации составного имени (досье C3 §5.3).
            occupation=str(_occ) if (_occ := raw_data.get("occupation")) else None,
            epithet=str(_epi) if (_epi := raw_data.get("epithet")) else None,
            identity_schema=str(raw_data.get("identity_schema", "") or ""),
        )

        return profile

    except (KeyError, ValueError, TypeError) as e:
        logger.error(f"[NPC_LOADER] Failed to parse profile from JSON: {e}. Raw keys: {raw_data.keys()}")
        raise ValueError(f"Invalid NPC profile format for id={raw_data.get('id', 'UNKNOWN')}: {e}")


def _convert_origin_events(origin_list: List[Dict], npc_id: str) -> Tuple[Any, ...]:
    """Конвертирует origin_events из JSON-конфига в кортеж EventMemory.
    Вызывается только при новой игре, когда narrative_cache ещё пуст."""
    if not origin_list:
        return ()
    from app.models.npc_state import EventMemory

    _result = []
    for _d in origin_list:
        # JSON даёт list, модель требует tuple (frozen dataclass)
        _tags = tuple(_d["tags"]) if isinstance(_d.get("tags"), list) else tuple()
        _known = tuple(_d["known_by"]) if isinstance(_d.get("known_by"), list) else tuple()
        _hidden = tuple(_d["hidden_from"]) if isinstance(_d.get("hidden_from"), list) else tuple()
        _mem = EventMemory(
            event_type=_d.get("event_type", "origin"),
            target_id=_d.get("target_id", ""),
            emotion_tag=_d.get("emotion_tag", "neutral"),
            day=_d.get("day", -1000),
            importance=_d.get("importance", 0.5),
            clarity=_d.get("clarity", 1.0),
            confidence=_d.get("confidence", 1.0),
            decay_rate=_d.get("decay_rate", 0.001),  # origin забываются медленно
            summary=_d.get("summary", ""),
            npc_id=npc_id,
            tags=_tags,
            is_secret=_d.get("is_secret", False),
            known_by=_known,
            hidden_from=_hidden,
            accessibility=_d.get("accessibility", 1.0),
            # 4.3/этап-7 (словарь provenance): предыстория из JSON-конфига —
            # легальное legacy; unknown остаётся только невосстановимым.
            provenance="legacy",
            secret_id=_d.get("secret_id"),  # M1/P2 (Q1=MAP): origin — авторитет идентичности факта
        )
        _result.append(_mem)
    return tuple(_result)


_M1_TRUTH_STATE_CACHE: Any = None


def _canon_truth_state() -> Any:
    """M1/P1 (ТЗ «Таверна тайн»): ленивый канон-синглтон для сеялки.
    Прецедент — ActionSemanticResolver._DEFAULT_CANON_PATH. Отказ загрузки =
    пустой канон (сеялка no-op) с громким логом: деградация канала, не тика
    (G2-паттерн). Синглтон уместен: канон кампане-независим (файл один)."""
    global _M1_TRUTH_STATE_CACHE
    if _M1_TRUTH_STATE_CACHE is not None:
        return _M1_TRUTH_STATE_CACHE
    try:
        from app.core.config import BASE_DIR
        from app.services.truth_state_loader import TruthStateLoader

        _M1_TRUTH_STATE_CACHE = TruthStateLoader.load(BASE_DIR / "config" / "canon" / "truth_state_tavern.json")
    except Exception as e:  # noqa: ENIGMA001
        logger.warning(f"[M1_P1] canon load failed — seeding degraded: {e}")
        from app.models.truth_state import TruthState

        _M1_TRUTH_STATE_CACHE = TruthState(secrets={}, relations=())
    return _M1_TRUTH_STATE_CACHE


def _seed_canon_secret_memories(npc_id: str, cache: Tuple[Any, ...]) -> Tuple[Any, ...]:
    """M1/P1 (ТЗ «Таверна тайн»): сеялка канонного знания — секрет канона
    становится EventMemory у каждого initial_holder («кто знает что» —
    машинно проверяемо). Per-NPC инверсия ТЗ-псевдокода seed_canon_knowledge
    (точка гидратации обрабатывает одного NPC; эквивалентность — инверсия
    initial_holders). Дедуп по secret_id — идемпотентность. Формат —
    паттерн _convert_origin_events (day=-1000, decay 0.001). Q1=MAP (Мастер):
    origin-конфиг — авторитетный носитель идентичности факта; сеялка =
    fill-the-gaps. Рассинхроны канон↔конфиг — зона P2."""
    _truth = _canon_truth_state()
    if not _truth or not _truth.secrets:
        return cache
    from app.models.npc_state import EventMemory

    _known = {getattr(_m, "secret_id", None) for _m in cache}  # noqa: ENIGMA002
    _known.discard(None)
    _added = []
    for _secret in _truth.secrets.values():
        if _secret.secret_id in _known:
            continue
        if npc_id not in _secret.initial_holders:
            continue
        _added.append(
            EventMemory(
                event_type="secret_origin",
                target_id="",
                emotion_tag="neutral",
                day=-1000,
                importance=_secret.importance,
                clarity=1.0,
                confidence=1.0,
                decay_rate=0.001,
                summary=_secret.canonical_truth,
                npc_id=npc_id,
                is_secret=True,
                known_by=tuple(_secret.initial_holders),
                hidden_from=("player",),
                accessibility=1.0,
                # 4.3/этап-7: сидовый секрет — legacy-происхождение.
                provenance="legacy",
                secret_id=_secret.secret_id,
            )
        )
    if not _added:
        return cache
    return cache + tuple(_added)


# ── CCH-4 (ADR-O-423): сеялка хроники. Сеялка — чистый транслятор;
#    единственный применяющий — этот файл (легален во всех цензусах:
#    ADR-O-380 npc_loader + NPCState._ALLOWED_WRITERS:687 {"*"}).
#    Расширений цензусов НЕ требуется — сильнее плана O-420.


def _chronicle_seed_memories_for(npc_id: str) -> Optional[Tuple[Any, ...]]:
    """Память+знание из канона. None = канона нет (→ legacy-путь).
    Кортеж (в т.ч. пустой) = канон есть → приоритет канона (FR-11.2,
    «вместо», не «поверх»; вердикт S336: канон = актуальный снимок)."""
    from app.services.chronicle import chronicle_seeder as _cseed

    _docs = _cseed.canonical_chronicles()
    _doc = _docs.get(npc_id)
    if _doc is None:
        return None
    return cast('tuple[Any, ...] | None', _cseed.build_seed_memories(npc_id, _doc) + _cseed.build_seed_knowledge(npc_id, _docs))


def _apply_chronicle_seed_to_dict(raw_data: Dict[str, Any], psyche: Dict[str, Any]) -> None:
    """Beliefs → psyche['beliefs'], imprints → raw_data['affective_imprints']
    (дикт-носитель — единственный, которым рантайм реально затухает;
    восстановление state-носителя = известный долг CG-D-05, не трогается).
    Вызывается ТОЛЬКО при открытом new-game-гейте (L2 пуста везде).
    Мутация in-place — прецедент _enrich_with_social_relations
    («вызывается только при загрузке»); raw_data — deepcopy пайплайна."""
    from app.services.chronicle import chronicle_seeder as _cseed

    _npc_id = raw_data.get("id", "unknown")
    _doc = _cseed.canonical_chronicle(_npc_id)
    if _doc is None:
        return
    _beliefs = _cseed.build_seed_beliefs(_doc)
    if _beliefs:
        if psyche.get("beliefs"):
            logger.warning(f"[CCH_SEED] {_npc_id}: psyche.beliefs вытеснен каноном (снимок)")
        psyche["beliefs"] = _beliefs
    _imprints = _cseed.build_seed_imprints(_doc)
    if _imprints:
        if raw_data.get("affective_imprints"):
            logger.warning(f"[CCH_SEED] {_npc_id}: affective_imprints вытеснен каноном (снимок)")
        raw_data["affective_imprints"] = _imprints
    # Л2 (п.4, подшаг 1): авторские желания → npc["desires"].
    # Идемпотентность (условие Мастера): существующие desire_id не
    # дублируются и не перезаписываются — runtime-изменённое состояние
    # не сбрасывается повторным посевом; канон только дополняет.
    _desires = _cseed.build_seed_desires(_npc_id, _doc)
    if _desires:
        _existing = raw_data.get("desires")
        if isinstance(_existing, list) and _existing:
            _ids = {d.get("desire_id") for d in _existing if isinstance(d, dict)}
            _new = [d for d in _desires if d.get("desire_id") not in _ids]
            if _new:
                logger.info(f"[CCH_SEED] {_npc_id}: desires +{len(_new)} (без перезаписи runtime)")
                raw_data["desires"] = list(_existing) + _new
        else:
            raw_data["desires"] = _desires


def _enrich_with_chronicle_relations(npcs: List[Dict[str, Any]]) -> None:
    """Связи канона → relationship_cache поверх village-статика (канон =
    снимок; рантайм защищён V2 existing-RAM-wins + sanitizer sync —
    кэш в дикте эфемерен, P1 ARCH FIX npc_state:1264)."""
    from app.services.chronicle import chronicle_seeder as _cseed

    _docs = _cseed.canonical_chronicles()
    if not _docs:
        return
    for _npc in npcs:
        if not isinstance(_npc, dict):
            # runtime-гвард: пайплайн загрузки может передать не-dict
            continue
        _src = _npc.get("npc_id") or _npc.get("id")
        if not _src:
            continue
        _doc = _docs.get(_src)
        if _doc is None:
            continue
        _rel = _cseed.build_seed_relationships(_src, _doc)
        if not _rel:
            continue
        if "relationship_cache" not in _npc or not isinstance(_npc["relationship_cache"], dict):
            _npc["relationship_cache"] = {}
        _rc = _npc["relationship_cache"]
        for _tgt, _vals in _rel.items():
            if _tgt in _rc:
                logger.info(f"[CCH_SEED] {_src}→{_tgt}: village-статик вытеснен каноном (снимок)")
            _rc[_tgt] = dict(_vals)


def who_knows(secret_id: str, npc_states: List[Any]) -> List[str]:
    """M1/P1: кто из данных NPCState знает секрет — фильтр по полю
    secret_id поверх narrative_cache (ТЗ: НЕ новая система знаний).
    Read-only; пустой список честен."""
    _out: List[str] = []
    for _st in npc_states:
        _nid = getattr(_st, "npc_id", "") or ""  # noqa: ENIGMA002
        for _m in getattr(_st, "narrative_cache", ()) or ():
            if getattr(_m, "secret_id", None) == secret_id:  # noqa: ENIGMA002
                _out.append(_nid)
                break
    return _out


def known_secrets(npc_id: str, npc_states: List[Any]) -> List[str]:
    """M1/P1: какие канон-секреты знает NPC — фильтр по secret_id."""
    _out: List[str] = []
    for _st in npc_states:
        if (getattr(_st, "npc_id", "") or "") != npc_id:  # noqa: ENIGMA002
            continue
        for _m in getattr(_st, "narrative_cache", ()) or ():
            _sid = getattr(_m, "secret_id", None)  # noqa: ENIGMA002
            if _sid and _sid not in _out:
                _out.append(_sid)
        break
    return _out


def list_individual_ids() -> List[str]:
    """C0.5 (ADR-O-420 CCH-4): ростер NPC для редактора хроник. Единый
    читатель config/npc/individuals (прецедент enrichment: источник
    конфигурации читает один владелец). id — из JSON («maid_lusya»),
    НЕ из stem файла (lusya.json): имя файла не есть идентичность.
    Отказ одного файла — warning + пропуск (ростер — инструмент отображения;
    полный load_npcs_merged роняет битый конфиг громко, как и прежде)."""
    individuals_dir = _CONFIG_NPC_ROOT / "individuals"
    out: List[str] = []
    if not individuals_dir.exists():
        logger.warning(f"[NPC_LOADER] roster: individuals не найдены: {individuals_dir}")
        return out
    for json_file in sorted(individuals_dir.glob("*.json")):
        try:
            data = _load_json_file(json_file)
        except Exception as e:  # noqa: ENIGMA001
            logger.warning(f"[NPC_LOADER] roster: {json_file.name} не читается: {e}")
            continue
        _id = data.get("id")
        if _id:
            out.append(str(_id))
        else:
            logger.warning(f"[NPC_LOADER] roster: {json_file.name} без 'id' — fallback на stem")
            out.append(json_file.stem)
    return out


def get_display_names() -> Dict[str, str]:
    """CCH-4/S345: человеческие имена NPC («Люся», «Орм») для резолвера
    импорта сборника. Источник — config individuals, единый читатель —
    этот модуль. C3: display — производная сборка из канонических полей
    (v2-анкета) или сырая legacy-строка; id-фолбэк сохранён."""
    from app.models.npc_profile import assemble_display_name

    out: Dict[str, str] = {}
    individuals_dir = _CONFIG_NPC_ROOT / "individuals"
    if not individuals_dir.exists():
        return out
    for json_file in sorted(individuals_dir.glob("*.json")):
        try:
            data = _load_json_file(json_file)
        except Exception as e:
            # L4: ростер — инструмент отображения, загрузку не роняет,
            # но отказ НАБЛЮДАЕМ (прецедент list_individual_ids выше)
            logger.warning(f"[NPC_LOADER] display_names: {json_file.name} не читается: {e}")
            continue
        _id = data.get("id")
        if not _id:
            continue
        # C3: v2-анкета → сборка из канонических полей; legacy → сырая строка
        if data.get("identity_schema") == "v2":
            _name = assemble_display_name(
                str(data.get("name") or ""),
                data.get("occupation"),
                data.get("epithet"),
            ) or str(_id)
        else:
            _name = data.get("name") or data.get("display_name") or str(data.get("description", ""))[:40] or str(_id)
        out[str(_id)] = str(_name)
    return out


def _restore_narrative_cache(cache_list: List[Dict]) -> Tuple[Any, ...]:
    """Восстанавливает narrative_cache из JSON в кортеж EventMemory."""
    if not cache_list:
        return ()
    from app.models.npc_state import EventMemory

    _result = []
    for _d in cache_list:
        # §12.2 WARA: адаптер НЕ мутирует вход и НЕ меняет данные.
        # Раньше: pop выедал _memory_type из живого npc_dict (вторая
        # загрузка без write-back теряла ВСЮ narrative_cache), а
        # decayed(1.0) при каждой загрузке (5-8 загрузок за тик) выедал
        # до ~25% важности за тик — память умирала за 3-5 тиков.
        # Распад живёт в игровых механизмах (WorkingMemory.apply_decay),
        # не в десериализации. Честный распад по возрасту — контур памяти.
        _type_name = _d.get("_memory_type")
        if _type_name != "EventMemory":
            continue
        _payload = {k: v for k, v in _d.items() if k != "_memory_type"}
        # JSON даёт list, модель требует tuple (frozen dataclass) —
        # нормализация в копии, не во входном словаре
        for _key in ("tags", "known_by", "hidden_from", "compressed_from"):
            if isinstance(_payload.get(_key), list):
                _payload[_key] = tuple(_payload[_key])
        _mem = EventMemory(**_payload)
        if not _mem.is_forgotten:
            _result.append(_mem)
    return tuple(_result)


def _beliefs_from_persistence(
    raw: Any,
) -> Optional["BeliefState"]:
    """Шаг 8: восстановление BeliefState из psyche["beliefs"].

    Формат зеркален сериализатору to_persistence_dict: {type_str:
    [value, confidence, source, timestamp]}. Повреждённые записи
    пропускаются (не роняют загрузку), ключа нет → None (мягкая миграция).
    """
    if not isinstance(raw, Dict):
        return None
    from app.models.npc.beliefs import BeliefFragment, BeliefState, BeliefType

    result = BeliefState()
    restored = 0
    for _bt_str, _frag_raw in raw.items():
        try:
            _bt = BeliefType(_bt_str)
        except ValueError:
            # L4: тихий пропуск запрещён — повреждённые данные наблюдаемы
            logger.warning(f"[NPC_LOADER] beliefs: неизвестный тип '{_bt_str}' — пропущен")
            continue
        if not isinstance(_frag_raw, (list, tuple)) or len(_frag_raw) != 4:
            continue
        try:
            result.update(
                _bt,
                BeliefFragment(
                    value=float(_frag_raw[0]),
                    confidence=float(_frag_raw[1]),
                    source=str(_frag_raw[2]),
                    timestamp=int(_frag_raw[3]),
                ),
            )
            restored += 1
        except (TypeError, ValueError):
            # L4: тихий пропуск запрещён
            logger.warning(f"[NPC_LOADER] beliefs: повреждённая запись '{_bt_str}' — пропущена")
            continue
    return result if restored else None  # noqa: ENIGMA001


def load_l2_state_from_runtime_dict(
    raw_data: Dict[str, Any],
    narrative_cache_override: Any = None,
) -> NPCState:
    """
    Извлекает ДИНАМИЧЕСКОЕ состояние из runtime-словаря (SceneState / JSON).
    В отличие от L0 (который immutable), это меняется каждый тик.

    ВНИМАНИЕ: Это временный мост. Когда будет реализован R1.8 (Iron-Man Persistence),
    L2 будет загружаться из SQLite/Сохранения, а не из сырого JSON.
    """
    psyche = raw_data.get("psyche", {})
    ss = raw_data.get("social_stats", {})

    # Безопасный маппинг строк из грязного JSON в строгие Enum'ы
    will_str = psyche.get("state", "free")
    try:
        will_enum = WillState(will_str)
    except ValueError:
        will_enum = WillState.FREE

    # [GC-I01-E1] safe-mapping строкового intent из дикта в Enum (прецедент
    # will_str → WillState выше). Незнакомое/отсутствующее значение → None:
    # pre-fix сейвы без блока идут тем же путём, что и сегодня.
    from app.models.npc_state import Intent as _Intent

    _intent_raw = raw_data.get("intent")
    try:
        _intent_enum = _Intent(_intent_raw) if _intent_raw else None  # noqa: ENIGMA001
    except ValueError:
        _intent_enum = None

    # [Этап A / разрыв №3, WARA §12.2] Параллельный загрузчик state'а хаба
    # (npc_tick_pipeline:254/:193) читает resentment/dependency, но НЕ маску:
    # from_legacy (V8-PSY-5) читает psyche[behavior_mask*], этот мост — нет.
    # Маска в dict есть (прогоны №4–5: с тика 3–8), до DecisionHub не доходит
    # (сигнатура множителя в скорах отсутствует). Safe-mapping — прецеденты
    # will_str (:875) и intent (:884); applied_at_day: None = «никогда».
    from app.models.behavior_mask import BehaviorMask as _BehaviorMask
    from app.models.behavior_mask import BehaviorMaskState as _BehaviorMaskState

    _mask_raw = psyche.get("behavior_mask", "none")
    try:
        _mask_enum = _BehaviorMask(_mask_raw)
    except ValueError:
        _mask_enum = _BehaviorMask.NONE
    _mask_day_raw = psyche.get("behavior_mask_applied_at_day")
    _mask_day = None if _mask_day_raw is None else int(_mask_day_raw)

    # L2.7: LifeProject — динамическая проекция L0.
    # P2: Обратная совместимость. Если нет life_project, берём старое life_direction или L0.
    _life_project = psyche.get(
        "life_project", psyche.get("life_direction", raw_data.get("core_orientation", "survival"))
    )
    _life_project_state = psyche.get("life_project_state", "ACTIVE")

    state = NPCState(
        npc_id=raw_data.get("id", "unknown"),
        # N-23 FIX: hp/max_hp удалены из NPCState, читаются только из body_state.
        stress=float(psyche.get("stress", 0.0)),
        will_state=will_enum,
        # [Этап A / разрыв №3] маска переживает dict → state хаба (блок выше)
        behavior_mask=_BehaviorMaskState(
            mask=_mask_enum,
            intensity=float(psyche.get("behavior_mask_intensity", 0.0)),
            applied_at_day=_mask_day,
        ),
        life_project=_life_project,
        life_project_state=_life_project_state,
        # Система слома
        identity_integrity=float(psyche.get("identity_integrity", 1.0)),
        pressure_resistance=float(psyche.get("pressure_resistance", 0.0)),
        resentment=float(psyche.get("resentment", 0.0)),
        dependency=float(psyche.get("dependency", 0.0)),
        trauma_markers=set(psyche.get("trauma_flags", [])),
        relationship_cache={
            "player": {
                "trust": float(ss.get("trust", 0.0)),
                "fear": float(ss.get("fear_of_player", 0.0)),
                "debt": float(ss.get("debt", 0.0)),
            }
        },
        # Роль из статического профиля — нужна для фильтрации интентов
        current_role=raw_data.get("status_profile", {}).get("title", ""),
        # ADR-116: emotion/affective_load/body_state/perceptual_kernel —
        # без этого DecisionHub видит emotion=NEUTRAL каждый тик → utility=0.0
        emotion=_emotion_from_str(raw_data.get("emotion", "neutral")),
        emotion_delta=float(raw_data.get("emotion_delta", 0.0)),
        affective_load=float(raw_data.get("affective_load", 0.0)),
        body_state=dict(raw_data.get("body_state", {})),
        perceptual_kernel=_pk_from_dict(raw_data.get("perceptual_kernel", {})),
    )

    # [GC-I01-E1] round-trip: intent-блок читается зеркально писателю
    # (to_persistence_dict). Прямой set полей — тот же путь записи, что
    # StateApplicator._apply_intent (не ctor-kwargs: сигнатура __init__
    # не входит в контракт этого изменения).
    state.intent = _intent_enum
    state.intent_target = raw_data.get("intent_target") or None
    state.intent_formed_at = int(raw_data.get("intent_formed_at", 0) or 0)
    state.intent_duration = int(raw_data.get("intent_duration", 0) or 0)
    state.intent_progress_ticks = int(raw_data.get("intent_progress_ticks", 0) or 0)
    state.last_intent_change = int(raw_data.get("last_intent_change", 0) or 0)

    # CCH-4 (ADR-O-423): new-game-гейт сеялки — L2-память пуста ВЕЗДЕ
    # (ни JSON narrative_cache, ни SQLite override). При резюме override
    # не None → гейт закрыт: запущенная кампания не обновляется
    # (вердикт S336, FR-11.2). Крайний случай «весь кэш забыт» при
    # новой игре невозможен (забывание живёт в кампании) — гейт честен.
    # CCH-4 P1 FIX: seed применяется ТОЛЬКО при new game.
    # Признак — psyche.beliefs пуст (seed ещё не применён) ИЛИ narrative_cache пуст.
    # На каждом тике (cache miss) не перезаписывать — runtime-изменения теряются.
    _beliefs_already_seeded = bool(psyche.get("beliefs"))
    _narrative_empty = not raw_data.get("narrative_cache") and narrative_cache_override is None
    if _narrative_empty and not _beliefs_already_seeded:
        _apply_chronicle_seed_to_dict(raw_data, psyche)
    # Фаза A Шаг 8: beliefs переживают границу тика (аудит P0 №3).
    # Единственный адаптер — _beliefs_from_persistence (§12: без мутации
    # входа, повреждённые записи логируются и не роняют загрузку).
    # object.__setattr__ — канонический путь persistence-слоя (ADR-WRITE-GUARD).
    _restored_beliefs = _beliefs_from_persistence(psyche.get("beliefs"))
    if _restored_beliefs is not None:
        object.__setattr__(state, "beliefs", _restored_beliefs)
    # Шаг 7 (Фаза A): narrative_cache_override — preloaded SQLite-кэш
    # (Tuple[EventMemory], контракт load_narrative_from_sqlite; None = нет
    # данных → JSON-fallback). Загрузчик — единая точка гидратации L2:
    # пайплайн передаёт данные, но не владеет полем; WRITE-GUARD не трогается.
    _cache = _restore_narrative_cache(raw_data.get("narrative_cache", []))
    if narrative_cache_override is not None:
        _cache = narrative_cache_override
    if not _cache:
        _npc_id = raw_data.get("id", "unknown")
        _ch = _chronicle_seed_memories_for(_npc_id)
        if _ch is not None:
            # ADR-O-423: канон есть → seed вместо legacy (FR-11.2).
            _cache = _ch
        else:
            _cache = _convert_origin_events(raw_data.get("origin_events", []), _npc_id)
    # M1/P1 (ТЗ «Таверна тайн»): канон-сеялка поверх любой ветки — секрет
    # становится EventMemory у каждого initial_holder; дедуп по secret_id
    # делает повторные гидратации идемпотентными (per-tick вызовы).
    _cache = _seed_canon_secret_memories(raw_data.get("id", "unknown"), _cache)
    object.__setattr__(state, "narrative_cache", _cache)

    return state
