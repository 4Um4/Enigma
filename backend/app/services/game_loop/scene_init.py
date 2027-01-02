"""
path: backend/app/services/game_loop/scene_init.py
Назначение: Инициализация состояния сцены на старте тика.
Зависимости: SceneManager, LifeEngine, EconomyTracker, Calendar
Основные сущности: init_scene_state, ensure_scene_initialized
"""

import logging
import math
import time as _time
from pathlib import Path
from typing import Any, Optional, cast

from app.core.calendar import Calendar

logger = logging.getLogger(__name__)


# ── Подфункции init_scene_state ───────────────────────────────────────


def _resolve_initial_time(preserved_game_time: float | None, campaign_state: Any) -> str:
    """Определяет время суток для новой сцены.
    Приоритет: preserved_game_time (аккумулирует дни) > campaign_state > 07:00.
    """
    if preserved_game_time is not None:
        return Calendar.format_time(int(preserved_game_time))
    if campaign_state:
        return str(campaign_state.metadata.get("time_of_day", "07:00"))
    return "07:00"


def _extract_preserved_time(shared_context: Any) -> float | None:
    """БАГ H: Извлекает абсолютное время из shared_context до реинициализации.
    S139 FIX: 0.0 означает новую игру или сброс — игнорируем, чтобы использовать metadata."""
    if (
        shared_context
        and hasattr(shared_context, "game_time_seconds")
        and shared_context.game_time_seconds is not None
        and shared_context.game_time_seconds > 0
    ):
        return float(shared_context.game_time_seconds)
    return None


def _materialize_npc_inventory(loop: Any, scene_state: dict) -> None:
    """Материализует инвентарь NPC из вероятностных правил L0 (только для новой сцены)."""
    from app.services.npc.npc_loader import get_item_display_name, materialize_inventory

    npc_scene_ids = set(scene_state.get("npc_positions", {}).keys())
    for raw_npc in loop._load_npcs():
        npc_id = raw_npc.get("id") or raw_npc.get("npc_id")
        if npc_id not in npc_scene_ids or not raw_npc.get("carried_objects"):
            continue
        try:
            for item_id, qty in materialize_inventory(raw_npc).items():
                obj_key = f"{item_id}_owned_by_{npc_id}"
                if obj_key not in scene_state["objects"]:
                    scene_state["objects"][obj_key] = {
                        "name": get_item_display_name(item_id),
                        "state": "present",
                        "interactable": True,
                        "owner": npc_id,
                        "count": qty,
                    }
        except Exception as e:
            logger.warning(f"[GAME_LOOP] Ошибка материализации инвентаря {npc_id}: {e}")


def _resolve_player_position_fallback(
    campaign_id: str | None,
    location: str | None,
    editor_root: Path | None = None,
) -> tuple[float, float] | None:
    """2.21 (D10): позиция игрока, когда фронт не прислал координату.

    Детерминированные источники по приоритету:
    1) campaign_meta.json metadata player_world_x/y — S85-NEW-GAME init
       (campaign_lifecycle:263) и персист idle-оракула (game_loop:1551);
    2) player_spawn из editor JSON локации (frontend/map_editor) — тот же
       источник, что читает S85; фронт не требуется.
    None = зарегистрировать не из чего (прежнее поведение + CRITICAL-лог).
    """
    if campaign_id:
        try:
            from app.services.campaign_state_service import get_campaign_state_service

            _svc = get_campaign_state_service()
            _cs = _svc.get_campaign_state(campaign_id) if _svc else None  # noqa: ENIGMA001  # None = валидное отсутствие данных, не failure
            if _cs is not None:
                _wx = _cs.metadata.get("player_world_x")
                _wy = _cs.metadata.get("player_world_y")
                if _wx is not None and _wy is not None:
                    return (float(_wx), float(_wy))
        except Exception as _cs_err:
            logger.debug(f"[SCENE_INIT] metadata spawn fallback failed: {_cs_err}")
    if editor_root is None and campaign_id and location:
        editor_root = (
            Path(__file__).resolve().parents[4]
            / "frontend"
            / "map_editor"
            / "campaigns"
            / campaign_id
            / "locations"
        )
    if editor_root is not None and location:
        try:
            import json as _json

            _spawn_file = Path(editor_root) / f"{location}.json"
            if _spawn_file.exists():
                _spawn = _json.loads(_spawn_file.read_text(encoding="utf-8")).get("player_spawn")
                if isinstance(_spawn, dict):
                    return (float(_spawn.get("x", 0.0)), float(_spawn.get("y", 0.0)))
        except Exception as _spawn_err:
            logger.debug(f"[SCENE_INIT] editor spawn fallback failed: {_spawn_err}")
    return None


def _update_player_position(
    scene_state: dict,
    player_position: tuple[float, float] | None,
    campaign_id: str | None = None,
    location: str | None = None,
    editor_root: Path | None = None,
) -> None:
    """ADR-048 Phase 3: Позиция игрока пишется ТОЛЬКО в npc_positions.player.

    2.21 (D10): при player_position=None (фронт не прислал координату —
    стенд/REST-клиенты) позиция резолвится детерминированным fallback'ом
    (_resolve_player_position_fallback), чтобы игрок стал полноправным
    узлом npc_positions — от этого зависят слышимость и адресация.
    """
    node = scene_state.setdefault("npc_positions", {}).setdefault("player", {})
    if player_position is None and not node.get("local_position"):
        player_position = _resolve_player_position_fallback(campaign_id, location, editor_root)
    if player_position is None:
        # ENIGMA SELF-HEALING (Level 0): Логируем, если координат нет, но не крашим init (игрок может заспавниться позже).
        if not node.get("local_position"):
            logger.error("[SCENE_INIT] CRITICAL: player_position is None and no existing local_position found.")
        return
    node["local_position"] = {"x": player_position[0], "y": player_position[1]}
    # ADR-048: Player как полноправный агент npc_positions. _resolve_reactive_movement ищет position.
    # BUG-SPATIAL-033 FIX: Удалён legacy фоллбэк player_spatial. Чтение позиции только из npc_positions[player].
    if not node.get("position"):
        # Диагностика 2027-01-02 (проба Б PROBE-01): пустой узел игрока делал
        # текстовый «подойти» немым — MovementEngine строит путь ОТ УЗЛА
        # (GATE_B1 читает npc_positions[id].position), пусто = путь не строится.
        # Резолвим узел из координаты тем же источником, что spawn в
        # scene_factory (_nearest_node_to_xy по editor JSON локации).
        try:
            _ed_root = (
                Path(__file__).resolve().parents[4]
                / "frontend"
                / "map_editor"
                / "campaigns"
                / str(campaign_id or "")
                / "locations"
            )
            _ed_file = _ed_root / f"{location}.json"
            if location and _ed_file.exists():
                import json as _json

                _ed = _json.loads(_ed_file.read_text(encoding="utf-8"))
                from app.services.scene_state.editor_locator import _nearest_node_to_xy

                node["position"] = _nearest_node_to_xy(_ed, player_position[0], player_position[1])
                logger.info(f"[SCENE_INIT] player node resolved: {node['position']}")
        except Exception as _node_err:
            logger.debug(f"[SCENE_INIT] player node resolve failed: {_node_err}")
        if not node.get("position"):
            node["position"] = ""


def _sync_game_time(scene_state: dict, shared_context: Any) -> None:
    """Синхронизирует game_time_seconds: scene_state (SSOT) → shared_context (Mirror).

    §14.1 Law of Singular Time: scene_state — единственный авторитет.
    shared_context выступает строго как downstream projection (§15).
    Обратное заражение scene_state из shared_context — DOUBLE TRUTH.
    """
    _scene_time = scene_state.get("game_time_seconds")

    # Если в scene_state нет валидного времени (> 0), восстанавливаем из legacy time_of_day
    if not _scene_time or _scene_time <= 0:
        env_time = scene_state.get("environment", {}).get("time_of_day", "07:00")
        _scene_time = Calendar.parse_hhmm(env_time)
        scene_state["game_time_seconds"] = _scene_time

    # shared_context — строго downstream mirror, всегда перезаписывается значением из scene_state
    if shared_context is not None:
        shared_context.game_time_seconds = _scene_time


def _inject_spatial_service(life_engine: Any, campaign_id: str, scene_state: dict) -> None:
    """Инжектирует SpatialService в LifeEngine для семантической навигации."""

    loc_id = scene_state.get("location_id", "")
    if not loc_id:
        return
    from app.services.spatial.spatial_factory import SpatialFactory

    svc = SpatialFactory.build_for_campaign(
        campaign_id=campaign_id,
        location_id=loc_id,
        scene_state=scene_state,
    )
    if svc:
        life_engine.set_spatial_service(svc)


def _reconcile_elapsed_time(life_engine: Any, campaign_id: str, scene_state: dict) -> None:
    """ADR-047: Аналитический декэй вместо TICK_CATCHUP (если >60с реального времени)."""
    last_save_ts = scene_state.get("last_save_real_time", 0)
    elapsed_real = _time.time() - last_save_ts if last_save_ts else 0  # §15.2: REAL_TIME_BRIDGE (ADR-047)
    if elapsed_real > 60:
        life_engine.reconcile_state(campaign_id, elapsed_real)
        logger.info(f"[SCENE_INIT] Reconciled state for {elapsed_real:.0f}s elapsed")


def _apply_life_changes(
    loop: Any,
    campaign_id: str,
    location: str,
    scene_state: dict,
    shared_context: Any,
    life_changes: list,
    life_intents: list,
) -> None:
    """Применяет изменения LifeEngine: сцена, координаты, прибытия NPC."""
    if not life_changes:
        return
    loop.scene_manager.apply_changes(campaign_id, life_changes, scene_state)
    logger.warning(f"[LIFE_ENGINE] {len(life_changes)} изменений применено")

    if life_intents:
        logger.info(f"[SCENE_INIT] {len(life_intents)} MovementIntents (deferred)")
        loop.scene_manager._enrich_local_positions(campaign_id, scene_state)

    arrivals = list(
        {
            c.target
            for c in life_changes
            if c.type.value == "npc_position" and c.field == "location" and c.value == location
        }
    )
    if arrivals:
        shared_context.npc_arrivals = arrivals
        logger.warning(f"[LIFE_ENGINE] Прибыли в сцену: {arrivals}")


def _run_life_engine_tick(
    loop: Any,
    campaign_id: str,
    location: str,
    scene_state: dict,
    shared_context: Any,
) -> None:
    """LifeEngine: аналитическое согласование + 1 тик расписания."""
    from app.services.npc.life_engine import get_life_engine

    engine = get_life_engine()
    _inject_spatial_service(engine, campaign_id, scene_state)
    _reconcile_elapsed_time(engine, campaign_id, scene_state)

    from app.services.tick_utils import get_npc_runtime_path

    _runtime_path = get_npc_runtime_path(campaign_id)

    life_changes, life_intents = engine.tick(
        campaign_id,
        scene_state,
        runtime_path=_runtime_path,
    )
    _apply_life_changes(
        loop,
        campaign_id,
        location,
        scene_state,
        shared_context,
        life_changes,
        life_intents,
    )


def _check_economy_tracker(loop: Any, campaign_id: str, scene_state: dict) -> None:
    """EconomyTracker: дневная проверка INCOME/SOCIAL (раз в TICKS_PER_DAY)."""
    from app.core.constants import TICKS_PER_DAY

    # ADR-O-449 Этап C: авторитетный тик из scene_state (писатель — TickOrchestrator).
    # 0 = сцена ещё не тикала (до первого коммита) — дневная проверка пропускается
    # существующим гвардом current_tick <= 0.
    current_tick = int(scene_state.get("tick", 0))

    if current_tick <= 0 or current_tick % TICKS_PER_DAY != 0:
        return

    eco_profiles = loop._svc.get_or_create_economic_profiles(campaign_id)
    base_drives = loop._svc.collect_base_drives(campaign_id)
    inc_sat, soc_sat = loop._svc.economy_tracker.check_daily_needs(
        profiles=eco_profiles,
        npc_drives=base_drives,
        tick=current_tick,
        location_locked=False,
    )
    loop._svc.economy_tracker.reset_daily()
    if inc_sat or soc_sat:
        logger.warning(f"[ECO_TRACKER] day_end: income={inc_sat} social={soc_sat} satisfied")


def _load_or_create_scene(
    loop: Any,
    campaign_id: str,
    location: str,
    preserved_game_time: float | None,
    campaign_state: Any,
) -> dict:
    """Загружает scene_state или создаёт новую сцену с сохранением времени."""
    scene_state = loop.scene_manager.get_scene_state(campaign_id, location)
    if scene_state is not None:
        _migrate_and_bind_v2_relationships(loop, campaign_id, scene_state)
        return cast(dict, scene_state)

    # Новая сцена — не сбрасываем время (БАГ H FIX)
    time_of_day = _resolve_initial_time(preserved_game_time, campaign_state)
    scene_state = loop.scene_manager.initialize_scene(campaign_id, location, time_of_day)

    # S139 FIX: Если preserved_game_time == 0 (новая игра), не перетираем время,
    # которое могло быть установлено из shared_context (43200) в initialize_scene.
    if preserved_game_time is not None and preserved_game_time > 0:
        scene_state["game_time_seconds"] = preserved_game_time

    # ADR-0XX: Сохраняем монотонный тик при перезагрузке сцены
    if hasattr(loop, "_preserved_tick") and loop._preserved_tick:
        scene_state["tick"] = loop._preserved_tick

    _materialize_npc_inventory(loop, scene_state)

    # S-КАУЗ FIX-5 (п.2): ресток — новая сцена восстанавливает стартовый
    # запас продавца по роли (движковая механика, без привязки к кампании).
    loop._svc.restock_role_starting_stock(campaign_id)

    loop.scene_manager.save_scene_state(campaign_id, scene_state)
    logger.info(f"[GAME_LOOP] Новая сцена: {location}")
    _migrate_and_bind_v2_relationships(loop, campaign_id, scene_state)
    return cast(dict, scene_state)


def _migrate_and_bind_v2_relationships(loop: Any, campaign_id: str, scene_state: dict) -> None:
    """M1b.4.2: bind v2-адаптера к кампании + однократный transform legacy JSON
    → scene_state.directed. Маркер .migrated НЕ здесь — только после первого
    успешного atomic_commit_all (confirm_migration в commit_tick_result).
    Порядок ратифицирован: load scene → migrate → atomic persist → mount."""
    from app.services.social.relationship_state_store import RelationshipStateStore

    _mm = getattr(loop, "memory_manager", None)  # noqa: ENIGMA002
    _rel = getattr(_mm, "_relationships", None) if _mm else None  # noqa: ENIGMA001, ENIGMA002
    if _rel is None or not hasattr(_rel, "bind"):
        return  # легаси-инстанс (не v2) — миграция не применима, M1b.1-режим
    try:
        # RAM-GO: bind с hydrate (сцена→RAM при пустом RAM; пред-сценовые
        # записи RAM приоритетны — не затираются)
        _rel.bind(campaign_id, scene_state=scene_state)
    except ValueError as e:
        logger.warning(f"[M1b.4.2] bind отклонён: {e}")
        return
    # provider-источник: сцена этого тика (обновляется при каждой смене
    # локации; ЖИВОЙ sync-тракт — S322: НЕ vestigial, удаление = потеря
    # проекции отношений при save; тест-enforced location_change)
    if _mm is not None and isinstance(getattr(_mm, "_v2_scene_ref", None), dict):  # noqa: ENIGMA002
        _mm._v2_scene_ref["scene"] = scene_state
    # Однократный transform (идемпотентен; маркер — отдельно, после коммита)
    _saves_dir = str(getattr(loop, "_saves_dir", ""))  # noqa: ENIGMA002
    if _saves_dir:
        try:
            _report = RelationshipStateStore.migrate_legacy_relationships(scene_state, campaign_id, _saves_dir)
            if not _report.get("skipped") and _report.get("migrated_pairs"):
                logger.info(f"[M1b.4.2] legacy→v2 transform: {_report}")
                # RAM-GO: transform лёг в сцену — поднимаем в RAM-носитель
                # (merge: v2-RAM-пары приоритетнее legacy)
                _rs = scene_state.get("relationship_state", {})
                _d = _rs.get("directed", {}) if isinstance(_rs, dict) else {}
                for _k, _v in _d.items():
                    _rel._directed_ram.setdefault(_k, dict(_v))
                _rel.sync_into_scene()
        except Exception as e:
            logger.warning(f"[M1b.4.2] migrate transform failed: {e}")
    # M1b.3.2 (β): bootstrap из enriched NPC-диктов (кэш-проекция → RAM).
    # Источник: npc_loader уже обогатил дикты (load_npcs_merged в loop);
    # V2 поднимает результат, не читая village_relations.json сам.
    try:
        _npcs = loop._load_npcs() if hasattr(loop, "_load_npcs") else []
        if _npcs:
            _lifted = _rel.bootstrap_from_npc_dicts(_npcs)
            if _lifted:
                logger.info(f"[M1b.3.2] bootstrap → RAM: {_lifted} пар")
    except Exception as e:
        logger.warning(f"[M1b.3.2] bootstrap failed: {e}")


# ── Публичные функции ─────────────────────────────────────────────────


def init_scene_state(
    loop: Any,
    campaign_id: str,
    location: str,
    shared_context: Any,
    campaign_state: Any = None,
    player_position: tuple[float, float] | None = None,
) -> dict:
    """Фаза 1: загрузка/инициализация сцены, LifeEngine, EconomyTracker.

    Возвращает scene_state dict — центральный state для всего пайплайна.
    """
    preserved_game_time = _extract_preserved_time(shared_context)

    # 1. Загрузка или создание сцены
    try:
        scene_state = _load_or_create_scene(
            loop,
            campaign_id,
            location,
            preserved_game_time,
            campaign_state,
        )
    except Exception as e:
        logger.warning(f"[GAME_LOOP] SceneState error: {e}")
        return {}

    # 2. Позиция игрока + синхронизация времени
    _update_player_position(scene_state, player_position, campaign_id=campaign_id, location=location)
    _sync_game_time(scene_state, shared_context)

    # 3. LifeEngine: согласование + тик расписания
    try:
        _run_life_engine_tick(loop, campaign_id, location, scene_state, shared_context)
    except Exception as e:
        logger.warning(f"[LIFE_ENGINE] Ошибка тика: {e}")

    # 4. EconomyTracker: дневная проверка
    try:
        _check_economy_tracker(loop, campaign_id, scene_state)
    except Exception as e:
        logger.warning(f"[ECO_TRACKER] Error (non-blocking): {e}")

    return scene_state


def _resolve_location_from_save(loop: Any, campaign_id: str) -> str:
    """Определяет текущую локацию из сохранения, fallback — DEFAULT_LOCATION_ID.

    FIX: Читаем из авторитетного источника (SQLite), а не из JSON-зеркала,
    чтобы избежать рассинхрона и постоянного пересоздания сцены с дефолтным временем.
    """
    # при живых мульти-локациях он возвращал случайную сцену → ротация активной
    # локации → фронтенд получал снапшот чужой локации («NPC сквозь стену»).
    # Приоритет: metadata.current_location (пишется игрок-ходами, routes:927)
    # → find_starting_location (детерминированная) → DEFAULT_LOCATION_ID.
    from app.services.campaign_state_service import get_campaign_state_service

    try:
        _cs = get_campaign_state_service().get_campaign_state(campaign_id)
        _player_loc = _cs.metadata.get("current_location") if _cs else None  # noqa: ENIGMA001
        if _player_loc:
            return str(_player_loc)
    except Exception as e:
        logger.warning(f"[GAME_LOOP] current_location lookup failed: {e}")

    try:
        return cast(str, loop.scene_manager.find_starting_location(campaign_id))
    except Exception as e:
        logger.warning(f"[GAME_LOOP] find_starting_location failed: {e}")

    from app.core.constants import DEFAULT_LOCATION_ID

    return DEFAULT_LOCATION_ID


def _enrich_walls_from_editor(scene_state: dict, editor_data: dict) -> list:
    """Извлекает стены и объекты из editor JSON, возвращает список стен."""
    walls = [{"x1": w["x1"], "y1": w["y1"], "x2": w["x2"], "y2": w["y2"]} for w in editor_data.get("walls", [])]
    for i, obj in enumerate(editor_data.get("objects", [])):
        obj_id = obj.get("id", f"obj_{i}")
        if obj_id not in scene_state.get("objects", {}):
            scene_state.setdefault("objects", {})[obj_id] = {
                "name": obj.get("name", obj.get("type", "объект")),
                "type": obj.get("type", ""),
                "state": obj.get("properties", {}).get("open", True) and "intact" or "closed",
                "position": obj.get("position", {}),
                "size": obj.get("size", {}),
                "interactable": True,
            }
    return walls


def _ensure_player_topology(loop: Any, campaign_id: str, scene_state: dict) -> dict:
    """F3 (S292): идемпотентный self-heal топологии тела аватара — точка 2
    lifecycle (birth = reset_campaign секция 6.5, load/continue = здесь,
    repair = turn_pipeline). Старые сейвы/фабричные сцены несут None →
    idle-снапшот до первого действия рисовал заглушку «Топология недоступна».
    Источник един — BodyTopologyService; запись только при None (пустые
    слоты легальны, перезапись живых данных запрещена)."""
    if not isinstance(scene_state, dict) or scene_state.get("player_body_topology"):
        return scene_state
    try:
        from app.services.body.body_topology_service import BodyTopologyService

        scene_state["player_body_topology"] = BodyTopologyService.serialize(
            BodyTopologyService.create_topology("player")
        )
        loop.scene_manager.save_scene_state(campaign_id, scene_state)
        logger.info("[SCENE_INIT] player_body_topology healed (F3)")
    except Exception as _topo_err:
        logger.warning(f"[SCENE_INIT] topology heal failed: {_topo_err}")
    return scene_state


def ensure_scene_initialized(loop: Any, campaign_id: str) -> dict:
    """Гарантирует что scene_state существует и содержит стены из editor JSON.
    Если сцена есть но стены пустые — только добавляет стены, не трогает NPC и location_id.
    """
    from app.services.campaign_state_service import get_campaign_state_service

    campaign_state = get_campaign_state_service().get_campaign_state(campaign_id)
    location = _resolve_location_from_save(loop, campaign_id)
    scene_state = loop.scene_manager.get_scene_state(campaign_id, location)

    # Сцена не существует — полная инициализация
    if scene_state is None:
        time_of_day = _resolve_initial_time(None, campaign_state)
        # S-КАУЗ FIX-1: metadata может быть не сеяна (ленивый путь) —
        # тогда стартовое время берём из editor JSON локации
        # (Open_road/tavern: 19:00). Приоритет: preserved > metadata > editor.
        if not campaign_state or not campaign_state.metadata.get("time_of_day"):
            _editor_tod = loop.scene_manager.get_editor_time_of_day(campaign_id, location)
            if _editor_tod:
                time_of_day = _editor_tod
        _fresh = cast(dict, loop.scene_manager.initialize_scene(campaign_id, location, time_of_day))
        # F3 (S292): фабрика рождает None — heal до первого idle-тика
        return _ensure_player_topology(loop, campaign_id, _fresh)

    # F3 (S292): точка 2 lifecycle — heal топологии до стен-веток
    scene_state = _ensure_player_topology(loop, campaign_id, scene_state)

    # Стены уже есть — проверяем perception_caps (вычислимая перцепция,
    # вердикт Мастера 2026-12-30: радиусы — из метража комнаты по человеческим
    # нормам, не magic-числа).
    if scene_state.get("spatial_walls"):
        _ensure_perception_caps(loop, campaign_id, location, scene_state)
        loop.scene_manager.save_scene_state(campaign_id, scene_state)
        return scene_state

    # Стены пустые — обогащаем из editor JSON
    editor_data = loop.scene_manager._find_editor_location(
        campaign_id, location
    ) or loop.scene_manager._find_first_editor_location(campaign_id)
    if editor_data:
        walls = _enrich_walls_from_editor(scene_state, editor_data)
        if walls:
            scene_state["spatial_walls"] = walls
        _ensure_perception_caps(loop, campaign_id, location, scene_state, editor_data=editor_data)
        loop.scene_manager.save_scene_state(campaign_id, scene_state)

    return scene_state


def _ensure_perception_caps(
    loop: Any,
    campaign_id: str,
    location: str,
    scene_state: dict,
    editor_data: Optional[dict] = None,
) -> None:
    """Писец вычислимой перцепции: метраж комнат → CAPы слышимости/видимости.

    Вердинакт Мастера 2026-12-30: «радиус — согласно человеческим нормам;
    вычисли метраж комнаты, по ней определи размер области видимости и
    слышимости людей». Метраж — статическое свойство локации: вычисляется
    один раз из editor JSON (rooms x/y/w/h → диагонали), кладётся в
    scene_state["perception_caps"] и потребляется мембранами
    (sound_reach / perception_filter._can_see) как CAP. Идемпотентен.
    """
    if scene_state.get("perception_caps"):
        return
    from app.domain.space_perception import (
        HEARING_SHOUT_M,
        HEARING_SPEECH_M,
        SIGHT_NOTICE_M,
        bounded_by_room,
    )

    _editor = editor_data
    if _editor is None:
        _editor = loop.scene_manager._find_editor_location(campaign_id, location) or (
            loop.scene_manager._find_first_editor_location(campaign_id)
        )
    if not _editor:
        return
    _diag = 0.0
    for _room in (_editor.get("rooms") or []):
        _w = float(_room.get("width") or _room.get("w") or 0.0)
        _h = float(_room.get("height") or _room.get("h") or 0.0)
        if _w > 0 and _h > 0:
            _d = math.hypot(_w, _h)
            if _d > _diag:
                _diag = _d
    if _diag <= 0.0:
        return
    scene_state["perception_caps"] = {
        "room_diag_m": round(_diag, 2),
        # CAPы по человеческим нормам (domain/space_perception) × метраж:
        "sight_m": bounded_by_room(SIGHT_NOTICE_M, _diag),
        "hearing_shout_m": bounded_by_room(HEARING_SHOUT_M, _diag),
        "hearing_speech_m": bounded_by_room(HEARING_SPEECH_M, _diag),
    }
    logger.info(
        f"[PERCEPTION_CAPS] {campaign_id}/{location}: room_diag={_diag:.1f} м, "
        f"sight={scene_state['perception_caps']['sight_m']} м, "
        f"hearing_shout={scene_state['perception_caps']['hearing_shout_m']} м, "
        f"hearing_speech={scene_state['perception_caps']['hearing_speech_m']} м"
    )
