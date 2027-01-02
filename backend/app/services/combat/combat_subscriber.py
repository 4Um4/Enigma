# -*- coding: utf-8 -*-
"""
path: backend/app/services/combat/combat_subscriber.py
Назначение: Phase8Handler — мост между боевыми событиями (EventDTO) и
    физическим интегратором (ImpactEngine).
Зависимости: EventBus, Phase8Context, Phase8Result, ImpactEngine, ImpactIntentDTO
Основные сущности: CombatSubscriber

Мастер Тай: CombatSubscriber НЕ создаёт Physiology напрямую.
Он только транслирует EventDTO → ImpactIntentDTO → ImpactEngine.
Тело — инерционная система, дельты — инъекции энергии.

Порядок в Фазе 8: perception → reaction → social → combat
(насилие применяется после социальных реакций на угрозу).

- В будущем можно расширить ImpactIntentDTO, добавив поля для более сложных взаимодействий (например, area_of_effect для взрывов, или conditional_effects для эффектов, зависящих от состояния цели).
- ContactResult может быть расширен для включения более детальной информации о результатах воздействия,например, какие конкретные травмы были нанесены, или какие статусы были применены к цели. Это позволит нам более точно моделировать последствия физических воздействий и их влияние на NPC state.
- Важно, что эти контракты должны быть достаточно абстрактными, чтобы позволить гибкую реализацию механики насилия в будущем, включая возможность добавления новых типов воздействий, новых зон попадания, и более сложных взаимодействий между атакующими и защищающимися NPC. Это обеспечит нам широкие возможности для развития механики насилия в рамках нашей игры, не требуя постоянного изменения контрактов при добавлении новых фич.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any, List, Optional, cast

from app.core.loud_getattr import loud_getattr as _lg_la
from app.domain.survival_mode import risk_premium_for

if TYPE_CHECKING:
    # ADR-O-373 (вердикт Q7): аннотации контракта снапшота — только типизация;
    # runtime-импорт NPCStateSnapshot остаётся function-local в билдерах
    # Шаг 1.6.2: аннотация результата смещения толчком (runtime-импорт — в методе)
    from app.domain.movement import LocalSteeringGoal
    from app.models.idle_tick import NPCStateSnapshot

from app.domain.constants import ACTION_INTENSITY
from app.domain.events import EventDTO
from app.models.impact import ImpactIntentDTO
from app.models.phase8 import Phase8Context, Phase8Result
from app.services.combat.impact_engine import resolve_physical_impact
from app.services.events.event_bus import EventBus
from app.services.events.event_types import EventType

logger = logging.getLogger(__name__)

# События, порождающие физические воздействия
_COMBAT_EVENT_TYPES: list[EventType] = [
    EventType.PLAYER_ATTACKS,
    EventType.PLAYER_ATTACKED,
    EventType.ACTOR_ATTACKS,  # ADR-O-112: Труба NPC агрессии
    EventType.COMBAT,  # FIX: Добавлена подписка на общий боевой ивент
    # Шаг 1.4.5 (ТЗ Ветвь 1): приземление после прыжка — травма при ударе
    # выше порога (сама скорость в payload; порог проверяется в _extract).
    EventType.LANDING,
    # Шаг 1.6.2 (ТЗ Ветвь 1): толчок — малый урон, большое смещение цели.
    EventType.PLAYER_PUSHED,
]

# Дефолтные параметры воздействия (если payload неполный)
_DEFAULT_DAMAGE_TYPE = "blunt"
_DEFAULT_WEAPON_REACH = 1.0
_DEFAULT_FORCE_SCALE = 30.0  # Базовая сила для action без указанного оружия


class CombatSubscriber:
    """Phase8Handler: транслятор боевых событий → физические воздействия.

    Поток:
      1. EventBus доставляет событие → _on_event() накапливает
      2. Оркестратор → drain_events() снимок + очистка (Фаза 8)
      3. Оркестратор → handle(events, ctx) → Phase8Result (Фаза 8)

    Deltas маршрутизируются через delta_buffer → apply_batch (ADR-002).
    PHYSICS_COMPOSITE: дельты НЕ суммируются в _aggregate_deltas,
    а передаются как инъекции энергии в StateApplicator.
    """

    def __init__(self, event_bus: EventBus) -> None:
        self._event_bus = event_bus
        self._pending_events: list = []
        self._subscribe()

    def _subscribe(self) -> None:
        """Подписывается на типы событий, порождающие физические воздействия."""
        for et in _COMBAT_EVENT_TYPES:
            self._event_bus.subscribe(et, self._on_event)

    def _on_event(self, event: EventDTO) -> Optional[EventDTO]:
        """EventHandler: накапливает событие для обработки на Фазе 8.

        Контракт EventBus (§2.1 Устава): Callable[[EventDTO], Optional[EventDTO]].
        None = событие поглощено, производное на шину не публикуется.
        """
        logger.debug(
            f"[DIAG_COMBAT_ON_EVENT] type={getattr(event, 'type', '?')}, source={getattr(event, 'source', '?')}"
        )
        self._pending_events.append(event)
        return None

    @property
    def name(self) -> str:
        return "combat"

    def drain_events(self) -> List:
        """Снимок накопленных событий + очистка буфера."""
        snapshot = self._pending_events[:]
        self._pending_events.clear()
        return snapshot

    def handle(
        self,
        events: List,
        ctx: Phase8Context,
    ) -> Phase8Result:
        """ФАЗА 8: транслирует боевые события в физические воздействия.

        events — из drain_events(), может быть пустым.
        ctx — READ-ONLY.
        Возвращает Phase8Result(deltas) — оркестратор маршрутизирует
        через delta_buffer → apply_batch.

        PHYSICS_COMPOSITE: дельты обходят _aggregate_deltas merge,

        S91: Эмит стигмергического следа (safety_confidence) при акте насилия.
        """
        # S91: Эмит стигмергического следа (safety_confidence)
        # В будущем будет вызывать DynamicAffordanceField.apply_trace()
        if not events:
            return Phase8Result()

        logger.debug(f"[COMBAT_HANDLE] events={len(events)} types={[getattr(e, 'type', '?') for e in events[:3]]}")

        # Строим dict npc_id → npc_dict для быстрого доступа
        npc_by_id: dict[str, dict] = {}
        _player_dict_for_snapshot = None  # P1: Для передачи в _make_player_snapshot
        for npc in ctx.all_npcs_raw:
            npc_id = npc.get("id") or npc.get("npc_id")
            if npc_id:
                npc_by_id[npc_id] = npc
                # Сохраняем player_dict для боевого снапшота (ADR-128, Rule 60)
                if npc_id == "player":
                    _player_dict_for_snapshot = npc

        # Шаг 1.5.5: read-only проекция пространственной геометрии
        # (npc_positions: local_position, body_heading) для зонального
        # разрешения удара из факта; нет сцены — геометрии нет, legacy-веса.
        _spatial: dict = {}
        try:
            _scene = _lg_la(ctx.tick_ctx, "scene_state", None)
            if isinstance(_scene, dict):
                _spatial = _scene.get("npc_positions") or {}
        except AttributeError:
            _spatial = {}

        deltas = []
        events_processed = 0
        missed_targets: list[dict] = []  # Цели вне досягаемости — для DM: {npc_id, distance, max_range}

        # WV (вердикт Q1): дубль 5.0/2.0 устранён — SSOT досягаемости в dom.constants.
        # reach предмета войдёт, когда tool_reference дойдёт до combat-pipe payload.
        from app.domain.constants import BODY_REACH_M

        _MAX_MELEE_RANGE = BODY_REACH_M

        # A1-FIX: zombie reader → SpatialQueryService (ADR-048 single authority).
        # Раньше: scene_state["player_distances"] — поле не пишется с ADR-048,
        # _distances всегда {} → range gate всегда пропускает атаки сквозь карту.
        # Теперь: SpatialQueryService.player_distances() — canonical source.
        _distances = {}
        if ctx.shared_context and hasattr(ctx.shared_context, "spatial_query"):
            _sq = ctx.shared_context.spatial_query
            if _sq is not None:
                _npc_ids = list(npc_by_id.keys())
                _distances = _sq.player_distances(_npc_ids)
            else:
                logger.debug("[COMBAT_SUB] spatial_query is None — range gate DISABLED")
        else:
            logger.debug("[COMBAT_SUB] shared_context has no spatial_query — range gate DISABLED")

        logger.debug(f"[COMBAT_SUB] npc_by_id keys={list(npc_by_id.keys())[:10]} distances={bool(_distances)}")

        for event in events:
            intent = self._extract_impact_intent(event, npc_by_id)
            if intent is None:
                logger.debug(f"[COMBAT_SUB] intent=None for event type={getattr(event, 'type', '?')}")
                continue

            logger.debug(
                f"[COMBAT_SUB] intent OK: actor={intent.actor_id} target={intent.target_id} force={intent.force:.1f}"
            )

            # Range gate (WV-1, реактивация; MVP-костыль «временно отключено» снят):
            # атака не достигает цели за пределами _MAX_MELEE_RANGE + weapon_reach.
            # Канон дистанции — SpatialQueryService.player_distances() (ADR-048),
            # источник починен. miss уходит в missed_targets → DM-канал отказа (WV-2).
            if intent.actor_id == "player" and _distances:
                _dist_to_target = _distances.get(intent.target_id, 0.0)
                _effective_range = _MAX_MELEE_RANGE + getattr(intent, "weapon_reach", 0.0)
                if _dist_to_target > _effective_range:
                    logger.info(
                        f"[COMBAT_SUB] {intent.target_id} is {_dist_to_target:.1f}m away — "
                        f"out of melee range ({_effective_range:.1f}m). Attack misses."
                    )
                    missed_targets.append(
                        {
                            "npc_id": intent.target_id,
                            "distance": round(_dist_to_target, 1),
                            "max_range": round(_effective_range, 1),
                        }
                    )
                    events_processed += 1
                    continue

            # Получаем снапшоты атакующего и защищающегося
            attacker_snapshot = self._build_snapshot(intent.actor_id, npc_by_id, _spatial)
            defender_snapshot = self._build_snapshot(intent.target_id, npc_by_id, _spatial)

            if defender_snapshot is None:
                # ADR-O-112: Игрок может быть целью. Строим снапшот защиты.
                # P1 FIX: Передаём player_dict с живым body_state (Rule 60)
                if intent.target_id == "player":
                    defender_snapshot = self._make_player_snapshot(_player_dict_for_snapshot, _spatial)
                else:
                    # Нет цели — нет воздействия (но атакующий устаёт)
                    logger.debug(f"[COMBAT_SUB] target {intent.target_id} not found in npc_by_id, skip")
                    continue

            # Если атакующий не найден (игрок), строим снапшот из живого body_state
            # P1 FIX: Передаём player_dict с живым body_state (Rule 60)
            if attacker_snapshot is None:
                attacker_snapshot = self._make_player_snapshot(_player_dict_for_snapshot, _spatial)

            # Вызов физического интегратора (Pure Function)
            # IRON RIVER D-1/P0-3 (F3-2): боевой seed — KernelRNG-деривация
            # sha256(tick:actor:salt), не питоновский hash(uuid4): старый путь
            # был недетерминирован дважды (uuid4 + PYTHONHASHSEED-зависимый
            # hash()). Этап D-3 [TIME-08][ADR-O-449]: каузальная ось тика —
            # АВТОРИТЕТНЫЙ scene_state["tick"] (SSOT, Этап C) через ctx.tick_ctx;
            # event.timestamp (game_time_seconds) осью RNG больше не является
            # (вердикт Мастера, Этап D-3).
            from app.services.npc.kernel_rng import KernelRNG

            _cs_scene = _lg_la(ctx.tick_ctx, "scene_state", None)
            if not isinstance(_cs_scene, dict) or "tick" not in _cs_scene:
                raise ValueError(
                    "[TIME-08][ADR-O-449] combat_subscriber: авторитетный тик "
                    "недоступен (ctx.tick_ctx.scene_state['tick'] отсутствует)"
                )
            _combat_tick = int(_cs_scene["tick"])
            _combat_rng = KernelRNG(tick=_combat_tick, npc_id=intent.actor_id, salt="combat")
            impact_deltas = resolve_physical_impact(
                attacker=attacker_snapshot,
                defender=defender_snapshot,
                intent=intent,
                rng_seed=_combat_rng.seed & 0xFFFFFFFF,
            )

            logger.debug(f"[COMBAT_SUB] impact_deltas count={len(impact_deltas)}")
            deltas.extend(impact_deltas)
            events_processed += 1

            # Шаг 1.6.2: кинематический эффект толчка — смещение цели БЕЗ
            # прямой записи позиции: LocalSteeringGoal в pending → MovementEngine
            # → SSM (единственный писатель; правило «смещение — не мутация»).
            if str(getattr(event, "type", "")).upper() in ("PLAYER_PUSHED", "player_pushed"):
                _push_effect = self._shove_displacement(event, intent, npc_by_id, _spatial)
                if _push_effect is not None:
                    _shared = getattr(ctx, "shared_context", None)
                    if _shared is not None:
                        _pending = getattr(_shared, "pending_movement_intents", None)
                        if _pending is None:
                            _pending = []
                            _shared.pending_movement_intents = _pending
                        _pending.append(_push_effect)
                        logger.info(
                            f"[SHOVE] {intent.target_id} смещается к ({_push_effect.local_target_xy[0]:.2f},{_push_effect.local_target_xy[1]:.2f})"
                        )

        logger.debug(
            f"[COMBAT_SUB_RESULT] events_in={len(events)} processed={events_processed} deltas={len(deltas)} missed={len(missed_targets)}"
        )
        result = Phase8Result(
            deltas=deltas,
            events_processed=events_processed,
        )
        # Добавляем промахи как атрибут — tick_orchestrator прочитает для DM
        result.missed_targets = missed_targets
        return result

    def _shove_displacement(
        self,
        event: Any,
        intent: ImpactIntentDTO,
        npc_by_id: dict[str, dict],
        spatial: dict,
    ) -> Optional["LocalSteeringGoal"]:
        """Шаг 1.6.2: смещение цели толчком — LocalSteeringGoal (≤1.5 м).

        Δv цели = J/m_цели (импульс из кинематики толчка); смещение — та же
        Δv на один тик, cap 1.5 м (ТЗ). Позиции — из сцены (SSOT), направление
        — от толкающего к цели. Нет координат — смещения нет (честно).
        """
        import math

        from app.domain.constants import KNOCK_DOWN_DELTA_V, PUSH_SPEED_M_PER_TICK
        from app.domain.movement import LocalSteeringGoal

        _target = npc_by_id.get(intent.target_id) or {}
        _target_mass = float((_target.get("body_capabilities") or {}).get("mass_kg") or 70.0)
        _pusher = npc_by_id.get(intent.actor_id) or {}
        _pusher_mass = float((_pusher.get("body_capabilities") or {}).get("mass_kg") or 70.0)

        _tp = (spatial.get(intent.target_id) or {}).get("local_position") or {}
        _pp = (spatial.get(intent.actor_id) or {}).get("local_position") or {}
        if not _tp.get("x") or not _tp.get("y") or not _pp.get("x") or not _pp.get("y"):
            logger.debug("[SHOVE] нет координат пары — смещение не строится")
            return None

        _dx, _dy = _tp["x"] - _pp["x"], _tp["y"] - _pp["y"]
        _dist = math.hypot(_dx, _dy)
        if _dist <= 1e-6:
            _ux, _uy = 0.0, 1.0
        else:
            _ux, _uy = _dx / _dist, _dy / _dist

        # импульс толчка: приведённая масса × скорость толкающего (кинематика)
        from app.domain.impact_kinematics import shove_impulse

        _impulse = shove_impulse(_pusher_mass, PUSH_SPEED_M_PER_TICK, _target_mass)
        _delta_v = _impulse / _target_mass  # изменение скорости цели (м/тик)
        _disp = min(1.5, max(0.3, _delta_v))

        # сбит с ног: подножка/повал (knock_down — потеря опоры, валит без
        # порога) или Δv выше порога (очень сильный толчок). Поза лежания —
        # Шаг 5.1 (PostureFSM); событие пишется свидетелям уже сейчас.
        _payload = event.payload if hasattr(event, "payload") else {}
        _knock_down = bool(_payload.get("knock_down", False)) if isinstance(_payload, dict) else False
        if _knock_down or _delta_v >= KNOCK_DOWN_DELTA_V:
            try:
                from app.domain.events import EventDTO
                from app.services.events.event_bus import get_event_bus

                get_event_bus().publish(
                    EventDTO.create(
                        event_type=EventType.NPC_KNOCKED_DOWN.value,
                        source=intent.actor_id,
                        payload={
                            "actor_id": intent.actor_id,
                            "target_id": intent.target_id,
                            "delta_v": round(_delta_v, 4),
                            "event_tick": None,
                        },
                        visibility="public",
                        radius=10.0,
                        persistence_level="working",
                    )
                )
            except Exception as _pub_err:  # noqa: ENIGMA001 — падение нотификации не ломает толчок
                logger.warning("[SHOVE] knock-down событие не опубликовано: %s", _pub_err)

        return LocalSteeringGoal(
            actor_id=intent.target_id,
            local_target_xy=(
                round(_tp["x"] + _ux * _disp, 4),
                round(_tp["y"] + _uy * _disp, 4),
            ),
            reason="shove_displacement",
            priority=0.9,
        )

    def _extract_impact_intent(self, event: Any, npc_by_id: dict[str, dict]) -> Optional[ImpactIntentDTO]:
        """Извлекает ImpactIntentDTO из EventDTO.payload.

        Маппинг:
            payload.actor_id → actor_id (fallback на event.source)
            payload.target_id → target_id (обязателен)
            payload.force → force (вычисляется из intensity * scale)
            payload.damage_type → damage_type (fallback "blunt")
            payload.target_zone → target_zone (None = случайная)
            payload.weapon_reach → weapon_reach (fallback 1.0)
        """
        payload = event.payload if hasattr(event, "payload") else {}
        if not isinstance(payload, dict):
            payload = {}

        # Шаг 1.4.5 (ТЗ Ветвь 1): мягкое приземление — не травма. Порог
        # сравнивается с impact_speed из payload (единая физика вертикали).
        if str(getattr(event, "type", "")).upper() in ("LANDING", "landing"):
            from app.domain.constants import LANDING_DAMAGE_SPEED_THRESHOLD

            _impact = float(payload.get("impact_speed", 0.0) or 0.0)
            if _impact < LANDING_DAMAGE_SPEED_THRESHOLD:
                logger.debug(f"[COMBAT_SUB] landing impact {_impact:.2f} < порога — без травмы")
                return None

        logger.debug(
            f"[COMBAT_EXTRACT] type={getattr(event, 'type', '?')} payload_keys={list(payload.keys())[:10]} target_id={payload.get('target_id')} actor={getattr(event, 'source', '?')}"
        )

        # Определяем участников
        # WOUNDS-TZ FIX: getattr(source) мог вернуть None → actor_id гарантированно str
        # (контракт ImpactIntentDTO требует str, не Optional).
        actor_id = str(payload.get("actor_id") or getattr(event, "source", "") or "player")  # noqa: ENIGMA002
        target_id = payload.get("target_id")

        # ADR-035 FIX: Если Слой 2 не дал ID, пробуем найти по target_reference (имени)
        if not target_id:
            target_ref = payload.get("target_reference")
            if target_ref:
                for npc_id, npc_dict in npc_by_id.items():
                    npc_name = npc_dict.get("name", "").lower()
                    if target_ref in npc_name or npc_name.startswith(target_ref):
                        target_id = npc_id
                        logger.debug(f"[COMBAT_SUB] Resolved target_reference '{target_ref}' to npc_id '{target_id}'")
                        break

        if not target_id:
            logger.warning(
                f"[COMBAT_SUB] event {getattr(event, 'type', '?')} "
                f"has no target_id and target_reference '{payload.get('target_reference')}' not found. Pipeline DEAD."
            )
            return None

        # Шаг 1.6.2 (ТЗ Ветвь 1): толчок — сила из кинематики толкающего
        # (К-9 мост: масса × скорость толчка), не семантическая интенсивность.
        if str(getattr(event, "type", "")).upper() in ("PLAYER_PUSHED", "player_pushed"):
            from app.domain.constants import PUSH_SPEED_M_PER_TICK

            if not target_id:
                logger.warning("[COMBAT_SUB] push без target_id — толкать некого")
                return None
            _pusher = npc_by_id.get(actor_id) or {}
            _pusher_mass = float(
                ((_pusher.get("body_capabilities") or {}).get("mass_kg")) or 70.0
            )
            _push_impulse = _pusher_mass * PUSH_SPEED_M_PER_TICK
            return ImpactIntentDTO(
                actor_id=actor_id,
                target_id=str(target_id),
                damage_type="blunt",
                target_zone=str(payload.get("target_zone") or "torso"),
                force=round(_push_impulse / 10.0, 4),  # К-9: /10 — мост в боевую шкалу
                weapon_reach=float(payload.get("weapon_reach") or 1.0),
            )

        # Вычисляем силу воздействия
        intensity = payload.get("intensity", 0.5)
        force = payload.get("force", intensity * _DEFAULT_FORCE_SCALE)

        # Если intensity не указана, берём из ACTION_INTENSITY
        if "force" not in payload and "intensity" not in payload:
            event_type_str = getattr(event, "type", "").lower()  # noqa: ENIGMA002
            intensity = ACTION_INTENSITY.get(event_type_str, 0.2)
            force = intensity * _DEFAULT_FORCE_SCALE

        return ImpactIntentDTO(
            actor_id=actor_id,
            target_id=target_id,
            damage_type=payload.get("damage_type", _DEFAULT_DAMAGE_TYPE),
            target_zone=payload.get("target_zone"),
            force=force,
            weapon_reach=payload.get("weapon_reach", _DEFAULT_WEAPON_REACH),
        )

    @staticmethod
    def _rig_geometry_fields(
        npc: Optional[dict],
        spatial_entry: Optional[dict],
    ) -> dict:
        """Шаг 1.5.5: read-only проекция геометрии тела для зонального
        разрешения удара из факта.

        Пустой dict = геометрия не калибрована/не спроецирована — combat
        честно падает в legacy-веса зон. Никаких ссылок на живой
        body_state (проекция, не alias).
        """
        caps = ((npc or {}).get("body_capabilities") or {})
        raw_parts = caps.get("body_parts") or []
        if not raw_parts:
            return {}
        try:
            from app.domain.traversal import BodyPart

            parts = tuple(
                BodyPart(
                    zone_id=str(p["zone_id"]),
                    offset_x=float(p["offset_x"]),
                    offset_y=float(p["offset_y"]),
                    offset_z=float(p["offset_z"]),
                    size_w=float(p["size_w"]),
                    size_h=float(p["size_h"]),
                    size_d=float(p["size_d"]),
                    mass_share=float(p.get("mass_share", 0.0)),
                    capsule_axis_x=float(p.get("capsule_axis_x", 0.0)),
                    capsule_axis_y=float(p.get("capsule_axis_y", 0.0)),
                    capsule_axis_z=float(p.get("capsule_axis_z", 1.0)),
                )
                for p in raw_parts
            )
        except (KeyError, TypeError, ValueError) as _geo_err:
            logger.warning("[COMBAT] неполная геометрия рига (%s) — зона из факта не построена", _geo_err)
            return {}  # неполная геометрия — честный fallback

        _entry = spatial_entry or {}
        _lp = _entry.get("local_position") or {}
        if not isinstance(_lp, dict) or _lp.get("x") is None or _lp.get("y") is None:
            return {}  # нет координаты в сцене — зону из факта не построить
        return {
            "local_x": float(_lp["x"]),
            "local_y": float(_lp["y"]),
            "body_heading": float(_entry.get("body_heading", 1.5708)),
            "rig_parts": parts,
        }

    @staticmethod
    def _build_snapshot(
        npc_id: str,
        npc_by_id: dict[str, dict],
        spatial: Optional[dict] = None,
    ) -> Optional["NPCStateSnapshot"]:
        """Строит NPCStateSnapshot из npc_dict.

        Использует ту же логику проекции, что и _build_npc_snapshots
        в TickOrchestrator, но для одного NPC.
        """
        npc = npc_by_id.get(npc_id)
        if npc is None:
            return None

        from app.models.idle_tick import NPCStateSnapshot

        psyche = npc.get("psyche", {})
        body_profile = npc.get("body_profile", {})
        body_state = npc.get("body_state", {})

        _max_hp = float(body_profile.get("max_hp", 100.0))
        _current_hp = float(body_state.get("current_hp", _max_hp))
        _base_abilities = body_profile.get("abilities", {})
        _modifiers = body_state.get("modifiers", {})
        _statuses = body_state.get("statuses", [])

        # Injuries grouped by zone
        _raw_injuries = body_state.get("injuries", [])
        injuries_by_zone: dict[str, list] = {}
        for inj in _raw_injuries:
            zone = inj.get("target_zone", "unknown")
            if zone not in injuries_by_zone:
                injuries_by_zone[zone] = []
            injuries_by_zone[zone].append(inj)

        # SP-4C-C1 (Model C): риск-надбавка — производное режима организма и
        # метки активности; та же проекция, что в tick_utils.build_npc_snapshots.
        _activity = str(npc.get("activity", "") or npc.get("routine", {}).get("current", "") or "")
        _risk_premium = float(risk_premium_for(body_state, _activity))

        snapshot = NPCStateSnapshot(
            npc_id=npc_id,
            # S2B.5 / ADR-O-373: единая плоская проекция контракта снапшота
            velocity=(
                (float(npc["velocity"][0]), float(npc["velocity"][1]))
                if isinstance(npc.get("velocity"), (tuple, list)) and len(npc["velocity"]) >= 2
                else (0.0, 0.0)
            ),
            activity=_activity,
            locomotion="",  # Шаг 1.2: бой — вне транзита
            coupling_mode=str((body_state.get("coupling_profile") or {}).get("coupling_mode", "") or ""),
            body_mass=float(body_state.get("body_mass", 1.0)),
            risk_premium=_risk_premium,
            stress=float(psyche.get("stress", 0.0)),
            relationship_cache=npc.get("relationship_cache", {}),
            base_values=npc.get("base_values", {}),
            faction_affiliations=list(npc.get("status_profile", {}).get("faction_rank", {}).keys()),
            hp=_current_hp,
            max_hp=_max_hp,
            pain=float(body_state.get("pain", 0.0)),
            fatigue=float(body_state.get("fatigue", 0.0)),
            blood_loss=float(body_state.get("blood_loss", 0.0)),
            consciousness=float(body_state.get("consciousness", 1.0)),
            shock_impulse=float(body_state.get("shock_impulse", 0.0)),
            life_status=str(body_state.get("life_status", "ALIVE")),
            # ADR-O-373 (вердикт Q7): единый shape снапшота. life_status /
            # affective_load / emotion — обязательные ключи TypedDict, ранее
            # отсутствовавшие в combat-билдере (pre-existing contract
            # violation, всплыл через Pylance при A3).
            affective_load=float(npc.get("affective_load", 0.0)),
            emotion=str(npc.get("emotion", "neutral") or "neutral"),
            injuries_by_zone=injuries_by_zone,
            base_abilities=_base_abilities,
            modifiers=_modifiers,
            statuses=_statuses,
        )
        # Шаг 1.5.5: геометрия тела защитника — зона удара из факта
        # (optional-ключи TypedDict; отсутствие = legacy-веса зон)
        snapshot.update(
            cast(
                # partial-геометрия: update легален, все ключи SnapshotBodyGeometry optional
                "NPCStateSnapshot",
                CombatSubscriber._rig_geometry_fields(npc, (spatial or {}).get(npc_id)),
            )
        )
        return snapshot

    @staticmethod
    def _make_player_snapshot(
        player_dict: Optional[dict] = None,
        spatial: Optional[dict] = None,
    ) -> "NPCStateSnapshot":
        """Снапшот игрока для Combat Resolution (ADR-O-112, ADR-128).

        P1 FIX: Если player_dict доступен из all_npcs_raw — читаем живой body_state.
        Без этого тяжело раненый игрок трактуется как полностью боеспособный (Rule 60).
        Fallback на дефолты — только если player_dict отсутствует (крайний случай).
        """
        from app.models.idle_tick import NPCStateSnapshot

        # Извлекаем body_state из player_dict, если он есть в all_npcs_raw
        _body = player_dict.get("body_state", {}) if player_dict else {}
        _body_profile = player_dict.get("body_profile", {}) if player_dict else {}

        _max_hp = float(_body_profile.get("max_hp", 100.0))
        _current_hp = float(_body.get("current_hp", _max_hp))
        _base_abilities = _body_profile.get("abilities", {"strength": 15.0, "dexterity": 12.0})
        _modifiers = _body.get("modifiers", {})
        _statuses = _body.get("statuses", [])

        # Injuries grouped by zone (как в _build_snapshot для NPC)
        _raw_injuries = _body.get("injuries", [])
        injuries_by_zone: dict[str, list] = {}
        for inj in _raw_injuries:
            zone = inj.get("target_zone", "unknown")
            if zone not in injuries_by_zone:
                injuries_by_zone[zone] = []
            injuries_by_zone[zone].append(inj)

        # SP-4C-C1 (Model C): риск-надбавка игрока — та же проекция, что в
        # tick_utils.build_npc_snapshots (производное режима + метки активности).
        _player_activity = str(
            (player_dict.get("activity", "") if player_dict else "")
            or (player_dict.get("routine", {}).get("current", "") if player_dict else "")
            or ""
        )
        _risk_premium = float(risk_premium_for(_body, _player_activity))

        snapshot: "NPCStateSnapshot" = NPCStateSnapshot(
            npc_id="player",
            stress=0.0,
            relationship_cache={},
            base_values={},
            faction_affiliations=[],
            hp=_current_hp,
            max_hp=_max_hp,
            pain=float(_body.get("pain", 0.0)),
            fatigue=float(_body.get("fatigue", 0.0)),
            blood_loss=float(_body.get("blood_loss", 0.0)),
            consciousness=float(_body.get("consciousness", 1.0)),
            shock_impulse=float(_body.get("shock_impulse", 0.0)),
            life_status=_body.get("life_status", "ALIVE"),
            # ADR-O-373 (вердикт Q7): обязательные ключи TypedDict, ранее
            # отсутствовавшие в player-билдере (pre-existing).
            affective_load=float(player_dict.get("affective_load", 0.0) if player_dict else 0.0),
            emotion=str((player_dict.get("emotion", "neutral") or "neutral") if player_dict else "neutral"),
            # S2B.5 / ADR-O-373: единая плоская проекция контракта снапшота
            velocity=(
                (float(player_dict["velocity"][0]), float(player_dict["velocity"][1]))
                if player_dict
                and isinstance(player_dict.get("velocity"), (tuple, list))
                and len(player_dict["velocity"]) >= 2
                else (0.0, 0.0)
            ),
            activity=_player_activity,
            coupling_mode=str((_body.get("coupling_profile") or {}).get("coupling_mode", "") or ""),
locomotion="",  # Шаг 1.2: контракт снапшота полон
            body_mass=float(_body.get("body_mass", 1.0)),
            risk_premium=_risk_premium,
            injuries_by_zone=injuries_by_zone,
            base_abilities=_base_abilities,
            modifiers=_modifiers,
            statuses=_statuses,
        )
        # Шаг 1.5.5: геометрия игрока (если есть риг и координата в сцене)
        snapshot.update(
            cast(
                # partial-геометрия: update легален, все ключи SnapshotBodyGeometry optional
                "NPCStateSnapshot",
                CombatSubscriber._rig_geometry_fields(player_dict, (spatial or {}).get("player")),
            )
        )
        return snapshot
