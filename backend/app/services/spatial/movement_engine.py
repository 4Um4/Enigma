"""
backend/app/services/spatial/movement_engine.py
Назначение: Слой 2 Execution. MovementIntent → SceneChange с {x, y}.
Получает целевой узел графа, резолвит в координаты, генерирует SceneChange.
"""

from __future__ import annotations

import logging

from app.core.loud_getattr import loud_getattr as _lg_la

logger = logging.getLogger(__name__)

import math
import os
from typing import Any, Dict, List, Optional, Tuple, cast

from app.domain.movement import LocalSteeringGoal, MacroMovementGoal, MovementIntent
from app.domain.movement_contract import (
    MovementFailure,
    MovementTrace,
    PathStatus,
)
from app.domain.traversal import (
    LocalGeometry,
    Pose,
    TraversalMode,
    TraversalPlan,
    TraversalQuery,
)

# S203.3 (Stage 2A): lifecycle-correct interrupt vs legacy pop (A/B-флаг,
# default OFF; прецедент ARBITER_ENFORCEMENT S203.2).
TRAVERSAL_OWNERSHIP_ENFORCEMENT: bool = os.environ.get("TRAVERSAL_OWNERSHIP_ENFORCEMENT", "").strip().lower() in (
    "1",
    "true",
    "yes",
)

# FIX-6c: мгновенный кросс-локационный перенос отключён (перенос делает S186
# через boundary_dwell). Флаг-выключатель оставлен осознанно; именованная
# константа вместо «if False:» — тот же semantics, но mypy не считает ветку мёртвой.
CROSS_LOC_MATERIALIZE_ENABLED: bool = False

from app.domain.traversal_schema import (
    MovementPlanResult,
    MovementPlanStatus,
    TraversalProposal,
    locomotion_speed_mult,
    traversal_duration_ticks,
)
from app.domain.vital_state import stamina_speed_modifier
from app.models.spatial_contracts import NodeRole
from app.services.scene_change import ChangeType, SceneChange
from app.services.spatial.local_traversal_planner import LocalTraversalPlanner

logger = logging.getLogger(__name__)


# S131: Радиус восприятия для локальной геометрии.
# В будущем должен браться из BodyCapabilities или PerceptionKernel.
_DEFAULT_PERCEPTION_RADIUS = 15.0


class MovementEngine:
    """Слой 2: Execution. Конвертирует намерения в изменения позиции.

    Не принимает решений — только выполняет:
    1. Берёт MovementIntent (target_node_id)
    2. Резолвит через LocationGraph → {x, y}
    3. Генерирует SceneChange(field="local_position")
    """

    def __init__(self) -> None:
        # SpatialService v1.2 — инъекция извне (DI)
        self._spatial_service: Optional[Any] = None
        # S131: LocalTraversalPlanner — честная физика проходимости (Embodied Traversal)
        self._planner = LocalTraversalPlanner()
        # Phase C: персональный эпистемический store (DI, как spatial_service)
        self._epistemic_store: Optional[Any] = None

    def set_spatial_service(self, svc: Any) -> None:
        """Инъекция SpatialService для A* с учётом оверлея."""
        self._spatial_service = svc

    def set_epistemic_store(self, store: Any) -> None:
        """Phase C: персональные пространственные знания актора."""
        self._epistemic_store = store

    # ── Spatial Intent Gate: единый пространственный арбитр ────────────
    # ADR-138: Spatial eligibility logic ЗАПРЕЩЕНА нигде кроме этого метода.
    # Все источники MovementIntent (schedule, decision, approach, flee, random)
    # проходят через этот фильтр. ONE gate to rule them all.
    # Желание (Desire) не мутируется — остаётся immutable record.

    def _spatial_intent_gate(
        self,
        intents: List,
        npc_positions: Optional[Dict],
    ) -> List:
        """Spatial Arbitration Layer: конвертация Desire → Spatial Commitment.

        Отклоняет intent'ы где NPC уже на целевом узле (spatial no-op collapse).
        НЕ мутирует intent — desire остаётся неизменным record'ом.
        Источник истины: npc_positions из scene_state (авторитетная реальность).
        НЕ использует intent.from_node_id (может быть stale от npc dict).
        """
        if not npc_positions:
            return intents  # нет данных для арбитража — пропускаем всё

        validated = []
        for intent in intents:
            # Gate применяется только к макро-перемещениям (Semantic Relocation)
            if isinstance(intent, MacroMovementGoal):
                npc_id = intent.actor_id
                # Авторитетная позиция из scene_state, НЕ из intent.from_node_id
                current_pos = npc_positions.get(npc_id, {}).get("position", "")
                target_pos = intent.target_node_id

                if current_pos and current_pos == target_pos:
                    logger.debug(
                        f"[GATE_B1_COLLAPSE] npc={npc_id} current={current_pos} target={target_pos} loc={getattr(intent, 'location_id', '?')}"
                    )
                    logger.debug(
                        f"[SPATIAL_GATE] COLLAPSE: npc={npc_id} already at {target_pos} "
                        f"reason={getattr(intent, 'reason', '?')}"
                    )
                    continue  # spatial no-op — desire сворачивается

            validated.append(intent)
            if isinstance(intent, MacroMovementGoal):
                logger.debug(
                    f"[GATE_B1_ACCEPT] npc={intent.actor_id} current={npc_positions.get(intent.actor_id, {}).get('position', '')} target={intent.target_node_id} loc={getattr(intent, 'location_id', '?')}"
                )

        _skipped = len(intents) - len(validated)
        if _skipped > 0:
            logger.info(f"[SPATIAL_GATE] {len(intents)} intents → {len(validated)} validated ({_skipped} collapsed)")

        return validated

    def process_intents(
        self,
        intents: List[MacroMovementGoal | LocalSteeringGoal],
        tick: int,
        npc_positions: Optional[Dict] = None,  # ADR-056: Collision Avoidance для LOD0
        campaign_id: Optional[str] = None,  # Для динамической сборки графа чужой локации
        scene_state: Optional[Dict[str, Any]] = None,  # Для SpatialService.build_for_location
        # Шаг 1.2: телесное состояние планирования {npc_id: {energy, fatigue,
        # injuries}} — SSOT body_state; None = мостики стамины не работают
        # (легаси-вызовы — прежняя скорость)
        npc_bodies: Optional[Dict[str, Dict[str, Any]]] = None,
    ) -> List[SceneChange]:
        # Проброс телесного состояния в глубину планирования (тик
        # однопоточен; прецедент set_spatial_service/set_epistemic_store)
        self._planning_bodies = npc_bodies or {}
        """Обрабатывает список намерений → список SceneChange.

        Для каждого intent:
        - Если целевой узел найден в графе → SceneChange с {x, y}
        - Если не найден → логируем warning, пропускаем
        """
        # S139.3: Total Intent Arbitration. Schedule (spatial commitment) beats Social (desire), but loses to Reactive (flee/combat).
        # Если MacroMovementGoal расписания выигрывает, мы должны УДАЛИТЬ LocalSteeringGoal (социальные микро-движения), чтобы они не перетягивали NPC.
        _best_macro_intents: Dict[str, MacroMovementGoal] = {}
        _micro_intents: List[LocalSteeringGoal] = []

        for intent in intents:
            if isinstance(intent, MacroMovementGoal):
                _npc_id = intent.actor_id
                _reason = getattr(intent, "reason", "")  # noqa: ENIGMA002
                _is_schedule = "schedule" in _reason
                _is_reactive = "flee" in _reason or "combat" in _reason or "reactive" in _reason

                if _npc_id not in _best_macro_intents:
                    _best_macro_intents[_npc_id] = intent
                else:
                    _existing = _best_macro_intents[_npc_id]
                    _existing_reason = getattr(_existing, "reason", "")  # noqa: ENIGMA002
                    _existing_is_schedule = "schedule" in _existing_reason
                    _existing_is_reactive = (
                        "flee" in _existing_reason or "combat" in _existing_reason or "reactive" in _existing_reason
                    )

                    # Reactive (flee/combat) always wins
                    if _is_reactive and not _existing_is_reactive:
                        _best_macro_intents[_npc_id] = intent
                    # Schedule beats Social (if existing is not reactive and not schedule)
                    elif _is_schedule and not _existing_is_reactive and not _existing_is_schedule:
                        _best_macro_intents[_npc_id] = intent
            elif isinstance(intent, LocalSteeringGoal):
                _micro_intents.append(intent)

        # Фильтруем микро-интенты: если у NPC есть выигравший MacroMovementGoal (Schedule/Reactive), микро-интенты (Social) удаляются.
        _winning_actors = set(_best_macro_intents.keys())
        _filtered_micro_intents = [
            intent
            for intent in _micro_intents
            if getattr(intent, "actor_id", "") not in _winning_actors  # noqa: ENIGMA002
        ]

        intents = list(_best_macro_intents.values()) + _filtered_micro_intents

        # Spatial Intent Gate: Desire → Commitment конверсия.
        # ЗАПРЕТ (ADR-138): spatial eligibility logic НЕ существует нигде кроме _spatial_intent_gate.
        _pre_gate_count = len(intents)
        intents = self._spatial_intent_gate(intents, npc_positions)
        logger.debug(
            f"[GATE_B1] total_intents={_pre_gate_count} accepted={len(intents)} rejected={_pre_gate_count - len(intents)}"
        )

        # MOVEMENT-V2 Гейт B1.5 (мандат Phase A): traversal не прерывается
        # без INTERRUPT-семантики. NPC с активным MOVING traversal:
        # макро-инты ДРУГИХ производителей отбрасываются (дошёл до цели —
        # рождён следующий тактом); исключение — INTERRUPT/priority supersede
        # (reason-маркер "interrupt"), обрабатывается существующим конвейером.
        # Forensic RCB: бесконечный перезапуск движения proactive/need-интентами
        # не давал schedule-traversal дожить до boundary (2-3 тика пути).
        if scene_state:
            _active_travs_pre = scene_state.get("active_traversals", {})
            if isinstance(_active_travs_pre, dict) and _active_travs_pre:
                _filtered: list = []
                for _it in intents:
                    if not isinstance(_it, MacroMovementGoal):
                        _filtered.append(_it)
                        continue
                    # P5-G Phase 1: для intents с intent_type, CommitmentArbiter
                    # уже принял решение в movement_bridge (единый verdict).
                    # B1.5 следует verdict'у — не повторяет арбитраж.
                    # Traversal либо не существует (VERDICT_PASS), либо уже
                    # прерван (VERDICT_INTERRUPT). REJECT блокирует intent в
                    # movement_bridge (enforce_for_intent returns False) —
                    # intent не доходит до B1.5.
                    if _lg_la(_it, "intent_type", ""):
                        _filtered.append(_it)
                        continue
                    # Legacy intents (без intent_type): существующий string-based
                    # check (LifeEngine schedule, +relocation, etc.)
                    _trav = _active_travs_pre.get(_it.actor_id)
                    if (
                        isinstance(_trav, dict)
                        and _trav.get("status") == "MOVING"
                        and "interrupt" not in getattr(_it, "reason", "")  # noqa: ENIGMA002
                        and "+relocation" not in getattr(_it, "reason", "")  # noqa: ENIGMA002
                    ):
                        logger.debug(
                            f"[GATE_B1_5] npc={_it.actor_id} traversal MOVING "
                            f"(target={_trav.get('target_node')}) — intent "
                            f"'{getattr(_it, 'reason', '')}' отклонён (no-interrupt)"  # noqa: ENIGMA002
                        )
                        continue
                    # S273 (Phase-C-DEBT, relocation-supersede): relocation при
                    # живом MOVING = supersede-кандидат (вердикт Мастера).
                    # Инкумбент прерывается атомарно (два рельса, S203.3) —
                    # иначе SSM-гвард ADR-130.1 (:1360-1366) молча уничтожит
                    # новый traversal_proposal при живом MOVING (маятник
                    # сменил бы этаж, GREEN не наступил). Природа инкумбента
                    # из записи нечитаема (build_traversal_dict: cause-поля
                    # нет) → supersede безусловный; churn = CALIBRATION-
                    # метрика (ADR-O-365), измеряется RCB v3, не дизайним.
                    if (
                        isinstance(_trav, dict)
                        and _trav.get("status") == "MOVING"
                        and "+relocation" in getattr(_it, "reason", "")  # noqa: ENIGMA002
                    ):
                        # C2/RECONCILIATION (Дефект №3, этап C2): решение по СТРОГОЙ ПАРЕ
                        # финала маршрута (ADR-410: final_location_id, final_node_id).
                        # target_node сравнивать запрещено — это точка текущего лега.
                        _trav_floc = str(_trav.get("final_location_id", "") or "")
                        _trav_fnode = str(_trav.get("final_node_id", "") or "")
                        if not _trav_floc and not _trav_fnode:
                            # TARGET_UNKNOWN: legacy-записи/неустановленная цель —
                            # инкумбент не прерывается по reason (ADR-410 Taboo)
                            logger.debug(
                                f"[GATE_B1_5][RECONCILE] npc={_it.actor_id} TARGET_UNKNOWN "
                                f"(legacy traversal без final_*) — транзит живёт, intent отклонён"
                            )
                            continue
                        _it_floc = (
                            getattr(_it, "final_location_id", "")
                            or (getattr(_it, "location_id", "") or "")
                            or (str(_it.target_node_id).split(":")[0] if ":" in str(_it.target_node_id) else "")
                        )
                        _it_fnode = getattr(_it, "final_node_id", "") or str(_it.target_node_id).split(":")[-1]
                        if _trav_floc == _it_floc and _trav_fnode == _it_fnode:
                            # CONTINUE: та же пара финала — дубликат эмиссии отклоняется,
                            # транзит живёт (лечение Дефекта №3: переэмиссия relocation
                            # убивала собственный транзит каждый тик)
                            logger.debug(
                                f"[GATE_B1_5][RECONCILE] npc={_it.actor_id} CONTINUE: дубликат финала "
                                f"({_it_floc}:{_it_fnode}) — транзит живёт, intent отклонён"
                            )
                            continue
                        # RECONCILE: пары различаются — смена цели; supersede
                        # (interrupt двух рельсов, S203.3), intent продолжает обработку
                        logger.debug(
                            f"[GATE_B1_5][RECONCILE] npc={_it.actor_id} RECONCILE: "
                            f"({_trav_floc}:{_trav_fnode}) -> ({_it_floc}:{_it_fnode}) — supersede"
                        )
                        if TRAVERSAL_OWNERSHIP_ENFORCEMENT:
                            from app.domain.action_commitment import (
                                INTERRUPT_PRIORITY_SUPERSEDE,
                            )
                            from app.domain.traversal_schema import interrupt_traversal

                            interrupt_traversal(
                                scene_state,
                                _it.actor_id,
                                INTERRUPT_PRIORITY_SUPERSEDE,
                                tick,
                            )
                        else:
                            # Legacy: тихий pop + mirror (A/B-база, прецедент Н-46a :458-468)
                            _active_travs_pre.pop(_it.actor_id, None)
                            from app.services.action.commitment_registry import (
                                CommitmentRegistry,
                            )

                            CommitmentRegistry.mirror_traversal_interrupted(
                                scene_state,
                                _it.actor_id,
                                tick,
                                "PRIORITY_SUPERSEDE",
                            )
                    _filtered.append(_it)
                intents = _filtered

        changes: List[SceneChange] = []

        # ADR-060: Строгое разделение физик. LOD0 не требует графа локации.
        by_location: dict[str, List[MacroMovementGoal]] = {}
        for intent in intents:
            # ADR-XXXX: Инвариант — один Intent обрабатывается ровно один раз
            if getattr(intent, "processed", False):
                raise RuntimeError(
                    f"[ARCHITECTURE_VIOLATION] MovementIntent для {getattr(intent, 'npc_id', '?')} "
                    f"уже обработан '{getattr(intent, 'processor', '?')}'. "
                    f"Двойная обработка = двойное будущее = телепортация."
                )
            intent.processed = True
            intent.processor = "MovementEngine"
            logger.debug(
                f"[PIPELINE][MOVEMENT] "
                f"npc={intent.actor_id} "
                f"reason={intent.reason} "
                f"local_xy={getattr(intent, 'target_local_xy', 'N/A')}"
            )
            if isinstance(intent, LocalSteeringGoal):
                # LOD0: Микро-перемещение обрабатывается напрямую, без SpatialService
                changes.extend(self._resolve_micro_movement(intent, tick, npc_positions))
            elif isinstance(intent, MacroMovementGoal):
                # ADR-O-323: MovementPlanner — единый автор TraversalState.
                # Вычисляет waypoints и distance ДО создания SceneChange.
                # SceneStateManager и EventCompiler становятся чистыми потребителями.
                # S91.1: Cross-location routing intercept (ДОЛГ 6.2)
                # Если цель в другом чанке, направляем NPC в boundary node текущего чанка.
                # S267 (типизация/граница): npc_positions — Optional; при
                # scene_state truthy и npc_positions None старое выражение
                # падало .get() на None (Pylance reportOptionalMemberAccess).
                _npc_pos_data = ((npc_positions or {}).get(intent.actor_id) or {}) if scene_state else {}
                _pos_str = str(_npc_pos_data.get("position") or "")
                current_loc = _npc_pos_data.get("location_id")
                if current_loc is None:
                    current_loc = scene_state.get("location_id", "") if scene_state else ""
                # S-145 FIX: Если position содержит префикс локации (напр. "city_gate:entrance"),
                # а location_id устарел (DOUBLE TRUTH), доверяем position.
                if ":" in _pos_str:
                    _pos_loc = _pos_str.split(":")[0]
                    if _pos_loc != current_loc:
                        logger.debug(
                            f"[CROSS_LOC_SYNC] npc={intent.actor_id} syncing current_loc='{current_loc}' to pos_loc='{_pos_loc}'"
                        )
                        current_loc = _pos_loc
                # ADR-FIX: Надёжно определяем целевую локацию из префикса target_node_id (напр. "city_gate:exit_west")
                # S268: дефолт-инициализация — все ветки ниже перезаписывают; страховка
                target_loc = intent.location_id or current_loc
                if ":" in intent.target_node_id:
                    # S272 (N-1, PHASE-C-DEBT): экстракция target_loc — одна
                    # точка для обеих форм (префикс target ИЛИ location_id).
                    _intent_target_loc = intent.target_node_id.split(":")[0]
                    # prefix-authoritative target_loc: вычисленное
                    # из префикса назначение ОБЯЗАНО стать target_loc. Раньше
                    # переменная-сирота терялась: cross-loc intent с
                    # location_id текущей локации обходил PERSONAL_ROUTE gate
                    # (target_loc == current_loc) и умирал молчаливым
                    # NO_TARGET-дропом в чужом графе — вечное липание NPC на
                    # boundary (trassa r24: merchant_goran city_gate →
                    # tavern:bar_area ×∞). Префикс цели — авторитет (§13.5:
                    # данные авторитетнее предположений).
                    target_loc = _intent_target_loc
                else:
                    # BUG-SPATIAL-035 FIX: Если target_node_id не имеет префикса (напр. "tent_1"),
                    # ищем узел в текущей и смежных локациях для корректного определения target_loc.
                    # Без этого cross_loc_intercept не срабатывает, и NPC застревает на boundary-узле.
                    _short_target = intent.target_node_id
                    _cur_svc = (
                        self._resolve_spatial_service(current_loc, campaign_id, scene_state) if scene_state else None  # noqa: ENIGMA001
)
                    if _cur_svc and _cur_svc.get_node(_short_target):
                        target_loc = current_loc
                    elif scene_state:
                        # WORLD-ADJACENCY-01 (Ф1): мёртвый scene-канал удалён —
                        # соседи из авторской adjacency через SpatialRegistry
                        # (canonical У4; scene_state — проекция, И-3).
                        _neighbors = self._authored_neighbor_locations(current_loc, campaign_id)
                        _found = False
                        for _n_loc in _neighbors:
                            if not _n_loc or _n_loc == current_loc:
                                continue
                            _n_svc = self._resolve_spatial_service(_n_loc, campaign_id, scene_state)
                            if _n_svc and (
                                _n_svc.get_node(_short_target) or _n_svc.get_node(f"{_n_loc}:{_short_target}")
                            ):
                                target_loc = _n_loc
                                intent.location_id = _n_loc
                                logger.info(
                                    f"[CROSS_LOC_LOOKUP] npc={intent.actor_id} target={_short_target} found in adjacent loc={_n_loc}"
                                )
                                _found = True
                                break
                        if not _found:
                            target_loc = intent.location_id or current_loc
                    else:
                        target_loc = intent.location_id or current_loc

                if scene_state and current_loc and target_loc != current_loc:
                    # S272 PERSONAL-ROUTE GATE (единая точка, вердикт Мастера):
                    # ЛЮБАЯ форма cross-loc intent (префикс target, location_id,
                    # adjacency-lookup) проходит персональный гейт РОВНО ОДИН
                    # РАЗ здесь. Н-1 закрыт (else-рельс больше не обход),
                    # Н-2 закрыт (resolve ONCE), Н-3 закрыт (честный offscreen-
                    # skip вместо мёртвой ветки). UNKNOWN — причинный сигнал
                    # для Phase D Exploration.
                    if intent.actor_id not in (npc_positions or {}):
                        logger.debug(f"[PERSONAL_ROUTE] npc={intent.actor_id} offscreen — gate skipped")
                        # D3-FIX: без личного маршрута лег = прямая цель (прежнее поведение)
                        _leg_target = target_loc
                    else:
                        from app.services.npc.personal_route_resolver import (
                            resolve_personal_route,
                        )

                        _route = resolve_personal_route(
                            intent.actor_id,
                            self._epistemic_store,
                            current_loc,
                            target_loc,
                        )
                        if _route.status != "KNOWN_ROUTE":
                            logger.info(
                                f"[UNKNOWN_ROUTE] npc={intent.actor_id} "
                                f"from={current_loc} to={target_loc} "
                                f"known_edges={_route.known_edges} "
                                f"reason=no_personal_route"
                            )
                            # Phase D Э-1: причинный сигнал route-failure для
                            # следующего decision cycle. Транзиент-носитель в
                            # записи актора (прецедент _via_boundary). Единственный
                            # писатель — эта ветка: UNKNOWN остаётся единственной
                            # точкой истины о факте route failure.
                            _sig_entry = (npc_positions or {}).get(intent.actor_id)
                            if isinstance(_sig_entry, dict):
                                _sig_entry["_unknown_route"] = {
                                    "from": current_loc,
                                    "to": target_loc,
                                    "known_edges": [[_f, _t] for _f, _t in _route.known_edges],
                                    "tick": tick,
                                }
                            continue
                        logger.info(
                            f"[PERSONAL_ROUTE] npc={intent.actor_id} KNOWN "
                            f"{current_loc}→{target_loc} via={_route.path} "
                            f"conf={_route.min_confidence:.2f}"
                        )
                        # Phase D Э-3 (вердикт A): гейт — полный владелец
                        # сигнала. KNOWN = правда изменилась: устаревшее
                        # давление неизвестности гасится здесь, а не
                        # потребителем (осциллятор pop/conversion оплачен
                        # прогонами d3 #13-14: explore-traversal прерывался
                        # relocation'ом в окне после pop).
                        _sig_entry = (npc_positions or {}).get(intent.actor_id)
                        if isinstance(_sig_entry, dict):
                            _sig_entry.pop("_unknown_route", None)
                        # D3-FIX (маршрутная семантика, Дефект №3): cross-loc движение
                        # идёт ПО МАРШРУТУ — цель ЭТОГО шага = следующий хоп личного
                        # графа, не финал. Раньше boundary искалась напрямик к цели:
                        # маршрут из 2+ рёбер (цель через промежуточную локацию) давал
                        # «No boundary node» и вечную переэмиссию без перемещения.
                        # Одиночное ребро: path[1] == target_loc — поведение прежнее.
                        # Финал сохранён отдельно: final_* (I-MV2) + target_loc гейта.
                        _leg_target = _route.path[1] if len(_route.path) > 1 else target_loc
                    current_svc = self._resolve_spatial_service(current_loc, campaign_id, scene_state)
                    if current_svc:
                        logger.debug(
                            f"[DIAG_BOUNDARY] npc={intent.actor_id} current_loc={current_loc} "
                            f"target_loc={target_loc} leg={_leg_target}"
                        )
                        boundary_node = current_svc.get_boundary_to_neighbor(_leg_target)

                        logger.debug(f"[DIAG_BOUNDARY] result={boundary_node}")
                        if boundary_node:
                            if not _leg_target:
                                logger.error(
                                    f"[CROSS_LOC_MATERIALIZE] leg target is empty for {intent.actor_id}! Skipping."
                                )
                                continue
                            # S-04: Проверяем, не стоит ли NPC уже на boundary node.
                            # Используем XY-дистанцию, так как position (node_id) ещё не обновлён до Фазы 8.
                            _npc_data = npc_positions.get(intent.actor_id, {}) if npc_positions else {}
                            _lp = _npc_data.get("local_position", {})
                            _cur_x = _lp.get("x", 0.0) if isinstance(_lp, dict) else 0.0
                            _cur_y = _lp.get("y", 0.0) if isinstance(_lp, dict) else 0.0

                            _dist_to_boundary = math.hypot(boundary_node.x - _cur_x, boundary_node.y - _cur_y)

                            # S-145 FIX: Материализация если NPC стоит на boundary node ИЛИ очень близко к ней.
                            _is_at_boundary = _npc_pos_data.get("position", "") == boundary_node.node_id
                            if _is_at_boundary:
                                # FIX-6c: стоит В двери → пауза BOUNDARY_DWELL_TICKS,
                                # перенос делает S186 по boundary_dwell (tick_orchestrator).
                                from app.core.constants import BOUNDARY_DWELL_TICKS

                                _dwell_map = scene_state.setdefault("boundary_dwell", {}) if scene_state else {}
                                # FIX-6g: гасим intent и здесь (симметрично dist-ветке),
                                # иначе block_path каждый тик возрождается и гоняет
                                # NPC маятником через boundary (borko tavern↔city_gate).
                                (npc_positions or {})[intent.actor_id].pop("intent", None)
                                (npc_positions or {})[intent.actor_id].pop("intent_target", None)
                                if intent.actor_id not in _dwell_map:
                                    _dwell_map[intent.actor_id] = {
                                        "ready_tick": tick + BOUNDARY_DWELL_TICKS,
                                        "neighbor": _leg_target,
                                        "via": boundary_node.node_id,
                                    }
                                    logger.info(
                                        f"[BOUNDARY_DWELL] npc={intent.actor_id} at {boundary_node.node_id}; transfer at tick {tick + BOUNDARY_DWELL_TICKS}"
                                    )
                                continue
                            if _dist_to_boundary < 1.5:
                                # FIX-6c+6e: «почти у двери» → пауза в проёме.
                                # КЛЮЧЕВОЕ: intent гасится (иначе каждый тик
                                # пересоздаёт dwell с новым ready_tick —
                                # вечная пауза, доказано логами tick 22→27).
                                from app.core.constants import BOUNDARY_DWELL_TICKS

                                _dwell_near = scene_state.setdefault("boundary_dwell", {}) if scene_state else {}
                                if intent.actor_id not in _dwell_near:
                                    _dwell_near[intent.actor_id] = {
                                        "ready_tick": tick + BOUNDARY_DWELL_TICKS,
                                        "neighbor": _leg_target,
                                        "via": boundary_node.node_id,
                                    }
                                    logger.info(
                                        f"[BOUNDARY_DWELL] npc={intent.actor_id} near {boundary_node.node_id} (dist={_dist_to_boundary:.2f}); transfer at tick {tick + BOUNDARY_DWELL_TICKS}"
                                    )
                                (npc_positions or {})[intent.actor_id].pop("intent", None)
                                (npc_positions or {})[intent.actor_id].pop("intent_target", None)
                                continue
                            if (
                                CROSS_LOC_MATERIALIZE_ENABLED
                            ):  # FIX-6c: мгновенный перенос отключён (см. boundary_dwell выше)
                                logger.info(
                                    f"[CROSS_LOC_MATERIALIZE] npc={intent.actor_id} crossing {current_loc} → {target_loc}"
                                )
                                target_svc = self._resolve_spatial_service(target_loc, campaign_id, scene_state)

                                # V8-SP-5 FIX: Проверка target_svc на None (защита от AttributeError)
                                if not target_svc:
                                    logger.warning(
                                        f"[CROSS_LOC_INTERCEPT] target_svc is None for {target_loc}, skipping materialize for {intent.actor_id}"
                                    )
                                    continue

                                # MOVEMENT-V2 (I-MV2): semantic destination — из
                                # final_*; fallback на legacy original_target.
                                _fin_loc = getattr(intent, "final_location_id", "") or ""  # noqa: ENIGMA002
                                _fin_node = getattr(intent, "final_node_id", "") or ""  # noqa: ENIGMA002
                                if _fin_loc and _fin_node:
                                    _original_target = f"{_fin_loc}:{_fin_node}"
                                else:
                                    _original_target = getattr(intent, "original_target_node_id", intent.target_node_id)
                                _target_node_id_short = _original_target.split(":")[-1]
                                target_node_obj = target_svc.get_node(_target_node_id_short) or target_svc.get_node(
                                    f"{target_loc}:{_target_node_id_short}"
                                )

                                if not target_node_obj:
                                    # V8-SP-16.3 FIX: Если целевой узел не найден, используем entry_node_hint (напр. exit_west)
                                    _b_info = current_svc.get_boundary_info(boundary_node.node_id) or {}
                                    _entry_hint = _b_info.get("entry_node_hint", "")
                                    if _entry_hint:
                                        target_node_obj = target_svc.get_node(
                                            _entry_hint.split(":")[-1]
                                        ) or target_svc.get_node(_entry_hint)

                                if not target_node_obj:
                                    # S-04: Topology Violation. Целевой узел отсутствует в новой локации.
                                    # Silent fallback убит (S134.1). Игра должна упасть громко.
                                    from app.errors import SimulationIntegrityError

                                    raise SimulationIntegrityError(
                                        invariant_id="INV-CROSS-LOC-TARGET",
                                        message=f"Materialize failed: target node '{_target_node_id_short}' not found in loc '{target_loc}'",
                                        suspect_files=["frontend/map_editor/campaigns/Open_road/locations/"],
                                        file=__file__,
                                        line=188,
                                    )

                                # V8-SP-4 FIX: active_traversals — это dict, а не list.
                                # Итерация по dict выдаёт ключи (строки), а .remove() ломает everything.
                                _active_traversals = scene_state.get("active_traversals", {})
                                _traversal_items = (
                                    _active_traversals.values()
                                    if isinstance(_active_traversals, dict)
                                    else _active_traversals
                                )
                                _entry = next(
                                    (
                                        e
                                        for e in _traversal_items
                                        if isinstance(e, dict) and e.get("npc_id") == intent.actor_id
                                    ),
                                    None,
                                )
                                if _entry:
                                    # S203.3 (Stage 2A, ADR-O-363): Н-46a легализован.
                                    # interrupt_traversal: атомарный interrupt ДВУХ рельсов
                                    # (traversal CANCELLED + commitment INTERRUPTED), запись
                                    # живёт до SSM-GC; частичный успех запрещён.
                                    if TRAVERSAL_OWNERSHIP_ENFORCEMENT:
                                        from app.domain.traversal_schema import interrupt_traversal

                                        interrupt_traversal(
                                            scene_state,
                                            intent.actor_id,
                                            "CROSS_LOCATION_MATERIALIZE",
                                            tick,
                                        )
                                    else:
                                        # Legacy: тихий pop + mirror (A/B-база)
                                        if isinstance(_active_traversals, dict):
                                            _active_traversals.pop(intent.actor_id, None)
                                        else:
                                            _active_traversals.remove(_entry)
                                        logger.debug(f"Cleared traversal for {intent.actor_id} after materialize")
                                        from app.services.action.commitment_registry import CommitmentRegistry

                                        CommitmentRegistry.mirror_traversal_interrupted(
                                            scene_state,
                                            intent.actor_id,
                                            tick,
                                            "CROSS_LOCATION_MATERIALIZE",
                                        )

                                changes.extend(
                                    [
                                        SceneChange(
                                            type=ChangeType.NPC_POSITION,
                                            target=intent.actor_id,
                                            field="position",
                                            value=target_node_obj.node_id,
                                            cause=f"cross_loc_materialize:{intent.reason}",
                                            tick=tick,
                                            target_location_id=target_loc,
                                            target_local_xy=(target_node_obj.x, target_node_obj.y),
                                            traversal_proposal=None,  # Мгновенный перенос (портал), контракт не требуется
                                        )
                                    ]
                                )
                                continue  # Переходим к следующему NPC, этот уже материализован

                            logger.info(
                                f"[CROSS_LOC_INTERCEPT] npc={intent.actor_id} target={target_loc} rerouted to boundary {boundary_node.node_id} in {current_loc}"
                            )
                            # Перенаправляем интент на boundary node текущей локации
                            # BUG-SPATIAL-001 FIX: Сохраняем оригинальный target перед перезаписью.
                            # Иначе materialize lookup не найдёт кровать в target loc.
                            if not hasattr(intent, "original_target_node_id"):
                                setattr(intent, "original_target_node_id", intent.target_node_id)
                            intent.target_node_id = boundary_node.node_id.split(":")[-1]
                            # MOVEMENT-V2 (I-MV2): semantic destination фиксируется
                            # ПРИ ПЕРВОМ intercept (final_* пуст = target ещё не
                            # резолвился cross-loc). Waypoint-перезаписи далее
                            # не трогают final_*.
                            if (
                                not getattr(intent, "final_location_id", "")  # noqa: ENIGMA002
                                and hasattr(intent, "original_target_node_id")
                            ):
                                _orig = intent.original_target_node_id
                                if ":" in _orig:
                                    intent.final_location_id, intent.final_node_id = _orig.split(":", 1)
                                else:
                                    intent.final_location_id = target_loc
                                    intent.final_node_id = _orig
                            # Возвращаем intent.location_id = current_loc, чтобы интент обработался в контексте текущей локации.
                            # S186_TRANSFER использует npc_positions["location_id"], а не intent.location_id.
                            intent.location_id = current_loc
                            target_loc = current_loc
                        else:
                            logger.warning(
                                f"[CROSS_LOC_INTERCEPT] No boundary node in {current_loc} to {_leg_target} (final: {target_loc}) for {intent.actor_id}"
                            )
                            # ADR-O-314: Нет boundary node — кросс-локационный роутинг невозможен.
                            # Дропаем интент, чтобы предотвратить невалидный SceneChange (SHADOW_COMPILER FAILED).
                            continue
                    else:
                        logger.warning(f"[CROSS_LOC_INTERCEPT] No SpatialService for current_loc={current_loc}")
                        # Нет SpatialService — нет валидации маршрута. Дропаем интент.
                        continue

                by_location.setdefault(target_loc, []).append(intent)

        # LOD1: Макро-навигация требует SpatialService (граф локации)
        for location_id, loc_intents in by_location.items():
            svc = self._resolve_spatial_service(location_id, campaign_id, scene_state)
            if not svc:
                for intent in loc_intents:
                    logger.error(
                        f"[MOVEMENT_ENGINE] Нет SpatialService для {intent.actor_id} → {intent.target_node_id} в {location_id}"
                    )
                continue

            for intent in loc_intents:
                _npc_id = intent.actor_id
                _npc_data = npc_positions.get(_npc_id, {}) if npc_positions else {}
                _current_pos = _npc_data.get("position", intent.from_node_id)
                _current_xy = _npc_data.get("local_position", {})
                changes.extend(
                    self._resolve_macro_relocation(
                        intent, svc, location_id, tick, npc_positions, campaign_id, scene_state
                    )
                )

        return changes

    def _authored_neighbor_locations(self, location_id: str, campaign_id: Optional[str]) -> List[str]:
        """WORLD-ADJACENCY-01 (Ф1): соседи локации из авторской adjacency
        (canonical У4) через SpatialRegistry. Отказ registry = пустой список
        (кросс-локационный lookup деградирует, тик живёт) — прежний
        scene-канал был мёртв всегда, поведение не хуже прежнего."""
        if not campaign_id or not location_id:
            return []
        try:
            from app.services.spatial.spatial_registry import SpatialRegistry

            _reg = SpatialRegistry.get_or_load(campaign_id)
            if _reg is None:
                return []
            return [a.neighbor for a in _reg.get_authored_adjacency(location_id) if a.neighbor]
        except Exception as e:  # noqa: ENIGMA001 — деградация lookup, не движения
            logger.warning(f"[MOVEMENT_ENGINE] authored adjacency lookup failed for {location_id}: {e}")
            return []

    def _resolve_spatial_service(
        self,
        location_id: str,
        campaign_id: Optional[str],
        scene_state: Optional[Dict[str, Any]],
    ) -> Optional[Any]:
        """Динамически резолвит SpatialService для запрошенной локации."""
        svc = self._spatial_service
        needs_dynamic = location_id and getattr(svc, "_location_id", "") != location_id  # noqa: ENIGMA002

        # Если сервиса нет или локация чужая — пытаемся собрать на лету
        if not svc or needs_dynamic:
            if campaign_id and location_id and scene_state is not None:
                from app.services.spatial.spatial_factory import SpatialFactory

                svc = SpatialFactory.build_for_campaign(campaign_id, location_id, scene_state)
                if svc:
                    # IPT-CLEANUP: WARNING → DEBUG. Пересборка графа — нормальное поведение.
                    # При real failure (svc is None) ниже идёт logger.error, он останется.
                    logger.debug(
                        f"[MOVEMENT_ENGINE] Пересобрал SpatialService для {location_id} (needs_dynamic={needs_dynamic})"
                    )
                else:
                    logger.error(f"[MOVEMENT_ENGINE] build_for_location вернул None для {location_id}!")
            elif needs_dynamic:
                # Нет данных для сборки чужой локации — запрещаем использование текущего графа
                logger.error(
                    f"[MOVEMENT_ENGINE] Невозможно собрать граф для '{location_id}': "
                    f"нет campaign_id или scene_state. Текущий граф '{getattr(svc, '_location_id', '')}' отклонён."  # noqa: ENIGMA002
                )
                return None

        return svc

    def _process_single_intent(
        self,
        intent: MacroMovementGoal | LocalSteeringGoal,
        svc: Any,
        location_id: str,
        tick: int,
        npc_positions: Optional[Dict],
        campaign_id: Optional[str] = None,
        scene_state: Optional[Dict[str, Any]] = None,
    ) -> List[SceneChange]:
        """Обрабатывает один MovementIntent, возвращая список SceneChange."""
        # ADR-060: Строгое разделение физик. Полиморфизм вместо проверки атрибутов.
        if isinstance(intent, LocalSteeringGoal):
            return self._resolve_micro_movement(intent, tick, npc_positions)

        return self._resolve_macro_relocation(intent, svc, location_id, tick, npc_positions, campaign_id, scene_state)

    def _resolve_micro_movement(
        self,
        intent: LocalSteeringGoal,
        tick: int,
        npc_positions: Optional[Dict],
    ) -> List[SceneChange]:
        """ADR-056/060: LOD0 микро-перемещение с Collision Avoidance (jitter).

        KERNEL-ISOLATION: Использует KernelRNG с salt="movement_jitter" для
        независимого потока случайностей, изолированного от DecisionHub и событий.
        """
        from app.services.npc.kernel_rng import KernelRNG

        rng = KernelRNG(tick=tick, npc_id=intent.actor_id, salt="movement_jitter")
        tx, ty = intent.local_target_xy
        collision_radius = 0.8
        best_x, best_y = tx, ty

        if npc_positions:
            import math

            for _ in range(10):  # Увеличено с 5 для стабильности обхода коллизий
                # ADR-056: Генерация точки в круге радиуса 1.5 (полярные координаты),
                # чтобы гарантированно найти свободную точку и не нарушать dist_to_target <= 1.5.
                angle = rng.uniform(0, 2 * math.pi)
                radius = rng.uniform(collision_radius, 1.5)
                cx = tx + radius * math.cos(angle)
                cy = ty + radius * math.sin(angle)
                is_colliding = any(
                    (
                        (cx - other_data.get("local_position", {}).get("x", 0.0)) ** 2
                        + (cy - other_data.get("local_position", {}).get("y", 0.0)) ** 2
                    )
                    ** 0.5
                    < collision_radius
                    for other_id, other_data in npc_positions.items()
                    if other_id != intent.actor_id
                )
                if not is_colliding:
                    best_x, best_y = cx, cy
                    break
        else:
            best_x = tx + rng.uniform(-1.5, 1.5)
            best_y = ty + rng.uniform(-1.5, 1.5)

        tx, ty = best_x, best_y
        logger.debug(f"[TRACE][SCENE_CHANGE_CREATED] actor={intent.actor_id} x={tx:.1f} y={ty:.1f}")
        logger.info(f"[PIPELINE][MOVEMENT][MICRO_SNAP] actor={intent.actor_id} → xy=({tx:.1f}, {ty:.1f})")

        # ADR-O-315: Вычисление body_heading на основе вектора движения (intent -> target)
        import math

        _curr_pos = (
            npc_positions.get(intent.actor_id, {}).get("local_position", {"x": tx, "y": ty})
            if npc_positions
            else {"x": tx, "y": ty}
        )
        _cx, _cy = _curr_pos.get("x", tx), _curr_pos.get("y", ty)
        _heading = math.atan2(ty - _cy, tx - _cx) if (tx != _cx or ty != _cy) else 1.5708

        return [
            SceneChange(
                type=ChangeType.NPC_POSITION,
                target=intent.actor_id,
                field="local_position",
                value={"x": tx, "y": ty},
                cause=f"micro_snap:{intent.reason}",
                tick=tick,
            ),
            SceneChange(
                type=ChangeType.NPC_POSITION,
                target=intent.actor_id,
                field="body_heading",
                value=_heading,
                cause=f"heading_snap:{intent.reason}",
                tick=tick,
            ),
        ]

    def _fallback_to_astar(
        self,
        svc: Any,
        intent: MacroMovementGoal,
        current_pos: str,
        tick: int,
        source_xy: tuple,
        target_xy: tuple,
        target_node_obj: Any,
    ) -> MovementPlanResult:
        """S131.1: Fallback на A* ТОЛЬКО если локальная геометрия недоступна.
        Если геометрия была доступна, но план отклонён (физический запрет) — этот метод не вызывается.
        """
        # N4 FIX: defensive default для segment_arc_heights, чтобы избежать NameError
        segment_arc_heights: List[float] = []
        path = svc.find_path(source_xy, target_node_obj) if hasattr(svc, "find_path") else None  # noqa: ENIGMA001
        if not path or len(path) < 2:
            return MovementPlanResult(status=MovementPlanStatus.REJECTED, reason="NO_GEOMETRY_AND_NO_A_STAR_PATH")

        waypoints: List[List[float]] = [[source_xy[0], source_xy[1]]]
        segment_modes: List[str] = []
        distance = 0.0
        prev_xy = source_xy

        for node in path[1:]:
            wp = [node.x, node.y]
            if math.hypot(wp[0] - prev_xy[0], wp[1] - prev_xy[1]) > 0.01:
                waypoints.append(wp)
                segment_modes.append(TraversalMode.WALK.value)
                distance += math.hypot(wp[0] - prev_xy[0], wp[1] - prev_xy[1])
                prev_xy = (wp[0], wp[1])

        _locomotion = getattr(intent, "locomotion_request", "WALK")
        # Шаг 1.2: скорость = база × режим × стамина (истощение/травмы —
        # стоимость, не veto; SSOT body_state через npc_bodies)
        _body = (getattr(self, "_planning_bodies", None) or {}).get(
            str(getattr(intent, "actor_id", "")) or ""
        )
        _stamina_mod = (
            stamina_speed_modifier(
                float(_body.get("energy", 100.0)),
                float(_body.get("fatigue", 0.0)),
                _body.get("injuries"),
            )
            if isinstance(_body, dict)
            else 1.0
        )
        speed = intent.body_capabilities.movement_speed * locomotion_speed_mult(_locomotion) * _stamina_mod
        duration_ticks = traversal_duration_ticks(
            distance, intent.body_capabilities.movement_speed, _locomotion, stamina_mult=_stamina_mod
        )
        topology_version = getattr(svc, "_topology_version", 0)

        proposal = TraversalProposal(
            npc_id=intent.actor_id,
            source_node=current_pos,
            target_node=target_node_obj.node_id,
            path_waypoints=tuple(cast(Tuple[float, float], tuple(wp)) for wp in waypoints),
            distance=distance,
            speed=speed,
            duration_ticks=duration_ticks,
            locomotion=_locomotion,
            source_intent_id=getattr(intent, "intent_id", f"{intent.actor_id}:{intent.reason}"),
            planned_tick=tick,
            topology_version=topology_version,
            segment_modes=tuple(segment_modes) if segment_modes else ("WALK",),
            planning_source="ASTAR_FALLBACK",
            segment_arc_heights=tuple(segment_arc_heights) if segment_arc_heights else (0.0,),
            # C1: финал маршрута из намерения (I-MV2 final_*; fallback — цель интента)
            final_location_id=getattr(intent, "final_location_id", "") or (getattr(intent, "location_id", "") or ""),
            final_node_id=getattr(intent, "final_node_id", "") or intent.target_node_id.split(":")[-1],
        )

        return MovementPlanResult(
            status=MovementPlanStatus.ACCEPTED,
            proposal=proposal,
        )

    def _compile_traversal_plan(
        self,
        intent: MacroMovementGoal,
        svc: Any,
        current_pos: str,
        tick: int,
        source_xy: tuple,
        target_xy: tuple,
        target_node_obj: Any,
    ) -> MovementPlanResult:
        """S131: Компилирует TraversalPlan (от LocalTraversalPlanner) в TraversalProposal.
        Если локальная физика блокирована стеной, fallback на A* (все сегменты WALK).
        """
        # S131.1: Traversal Failure Semantics & Fallback Gate.
        # 1. Получаем локальную геометрию. Если сервис не предоставляет геометрию — fallback на A*.
        try:
            geometry: LocalGeometry = svc.get_local_geometry(source_xy, perception_radius=_DEFAULT_PERCEPTION_RADIUS)
        except (AttributeError, NotImplementedError) as e:
            logger.debug(f"Geometry not implemented, falling back to A*: {e}")
            return self._fallback_to_astar(svc, intent, current_pos, tick, source_xy, target_xy, target_node_obj)

        # S131 FIX (советник): allowed_modes зависит от body.can_jump
        allowed_modes = [TraversalMode.WALK]
        if intent.body_capabilities.can_jump:
            allowed_modes.append(TraversalMode.JUMP)

        # 2. Собираем запрос к планировщику
        query = TraversalQuery(
            source_pose=Pose(source_xy[0], source_xy[1]),
            target_pose=Pose(target_xy[0], target_xy[1]),
            body=intent.body_capabilities,
            allowed_modes=tuple(allowed_modes),
        )

        # 3. Выполняем локальное планирование (честная физика)
        plan: TraversalPlan = self._planner.compile_plan(query, geometry)

        # S131.1: Если физика запрещает — это HARD_REJECT. A* не имеет права отменить физический запрет.
        if not plan.possible:
            return MovementPlanResult(status=MovementPlanStatus.REJECTED, reason=plan.reason or "TRAVERSAL_IMPOSSIBLE")

        # 4. Компилируем сегменты из TraversalPlan (с сохранением JUMP)
        waypoints: List[List[float]] = [[source_xy[0], source_xy[1]]]
        segment_modes: List[str] = []
        segment_arc_heights: List[float] = []
        distance = 0.0
        prev_xy = source_xy

        for seg in plan.segments:
            wp = [seg.end_pose.x, seg.end_pose.y]
            if math.hypot(wp[0] - prev_xy[0], wp[1] - prev_xy[1]) > 0.01:
                waypoints.append(wp)
                segment_modes.append(seg.mode.value)
                # S132.1: Если JUMP, используем max_jump_height из BodyCapabilities, иначе 0.0
                arc_h = intent.body_capabilities.max_jump_height if seg.mode == TraversalMode.JUMP else 0.0
                segment_arc_heights.append(arc_h)
                distance += math.hypot(wp[0] - prev_xy[0], wp[1] - prev_xy[1])
                prev_xy = (wp[0], wp[1])

        # 5. Вычисляем длительность
        _locomotion = getattr(intent, "locomotion_request", "WALK")
        # Шаг 1.2: скорость = база × режим × стамина (истощение/травмы —
        # стоимость, не veto; SSOT body_state через npc_bodies)
        _body = (getattr(self, "_planning_bodies", None) or {}).get(
            str(getattr(intent, "actor_id", "")) or ""
        )
        _stamina_mod = (
            stamina_speed_modifier(
                float(_body.get("energy", 100.0)),
                float(_body.get("fatigue", 0.0)),
                _body.get("injuries"),
            )
            if isinstance(_body, dict)
            else 1.0
        )
        speed = intent.body_capabilities.movement_speed * locomotion_speed_mult(_locomotion) * _stamina_mod
        duration_ticks = traversal_duration_ticks(
            distance, intent.body_capabilities.movement_speed, _locomotion, stamina_mult=_stamina_mod
        )

        topology_version = getattr(svc, "_topology_version", 0)

        proposal = TraversalProposal(
            npc_id=intent.actor_id,
            source_node=current_pos,
            target_node=target_node_obj.node_id,
            path_waypoints=tuple(cast(Tuple[float, float], tuple(wp)) for wp in waypoints),
            distance=distance,
            speed=speed,
            duration_ticks=duration_ticks,
            locomotion=_locomotion,
            source_intent_id=getattr(intent, "intent_id", f"{intent.actor_id}:{intent.reason}"),
            planned_tick=tick,
            topology_version=topology_version,
            segment_modes=tuple(segment_modes) if segment_modes else ("WALK",),  # S131: Сохраняем семантику
            planning_source="LOCAL_TRAVERSAL",
            # C1: финал маршрута из намерения (I-MV2 final_*; fallback — цель интента)
            final_location_id=getattr(intent, "final_location_id", "") or (getattr(intent, "location_id", "") or ""),
            final_node_id=getattr(intent, "final_node_id", "") or intent.target_node_id.split(":")[-1],
            segment_arc_heights=tuple(segment_arc_heights) if segment_arc_heights else (0.0,),
        )

        return MovementPlanResult(
            status=MovementPlanStatus.ACCEPTED,
            proposal=proposal,
        )

    def _resolve_macro_relocation(
        self,
        intent: MacroMovementGoal,
        svc: Any,
        location_id: str,
        tick: int,
        npc_positions: Optional[Dict] = None,
        campaign_id: Optional[str] = None,
        scene_state: Optional[Dict[str, Any]] = None,
    ) -> List[SceneChange]:
        """S131: LOD1 макро-перемещение. Делегирует планирование LocalTraversalPlanner'у."""
        # Получаем текущий узел и координаты NPC из авторитетного состояния
        _npc_id = intent.actor_id
        _npc_data = npc_positions.get(_npc_id, {}) if npc_positions else {}
        current_pos = _npc_data.get("position", "")
        current_xy = _npc_data.get("local_position", {})

        # Защита micro-position: если NPC уже в целевом узле — пропускаем
        if current_pos and current_pos == intent.target_node_id:
            logger.debug(f"[GATE_B3] npc={intent.actor_id} reason=SAME_NODE node={intent.target_node_id}")
            logger.debug(f"[MOVEMENT_ENGINE] Skip macro: {intent.actor_id} уже в {intent.target_node_id}")
            return []

        # S140: Route-Aware Traversal Planning.
        # Сначала строим маршрут через граф (A*), затем берём первый шаг (waypoint)
        # и проверяем его физическую проходимость через LocalTraversalPlanner.
        # BUG-SPATIAL-032 FIX: Нормализуем target_node_id, отрезая префикс локации, чтобы избежать двойного префикса.
        _target_node_id_short = intent.target_node_id.split(":")[-1]
        target_node_obj = (
            svc.get_node(_target_node_id_short)
            or svc.get_node(intent.target_node_id)
            or svc.get_node(f"{intent.location_id}:{_target_node_id_short}")
        )

        # BUG-SPATIAL-035 FIX: Если узел не найден в текущей локации, ищем в смежных (adjacency).
        # Это позволяет NPC ходить спать/работать в соседние чанки (напр. guard_borko -> city_gate).
        # WORLD-ADJACENCY-01 (Ф1): соседи — из авторской adjacency через
        # SpatialRegistry (canonical У4); мёртвый scene-канал удалён (И-3).
        if not target_node_obj:
            for _neighbor_loc in self._authored_neighbor_locations(location_id, campaign_id):
                if not _neighbor_loc or _neighbor_loc == location_id:
                    continue
                _neighbor_svc = self._resolve_spatial_service(_neighbor_loc, campaign_id, scene_state)
                if _neighbor_svc:
                    _neighbor_node = _neighbor_svc.get_node(_target_node_id_short) or _neighbor_svc.get_node(
                        f"{_neighbor_loc}:{_target_node_id_short}"
                    )
                    if _neighbor_node:
                        target_node_obj = _neighbor_node
                        intent.location_id = (
                            _neighbor_loc  # Обновляем локацию интента, чтобы CROSS_LOC_INTERCEPT сработал корректно
                        )
                        logger.info(
                            f"[CROSS_LOC_LOOKUP] npc={intent.actor_id} target={_target_node_id_short} found in adjacent loc={_neighbor_loc}"
                        )
                        break

        source_node_obj = svc.get_node(current_pos)
        if not target_node_obj:
            # Н-55 (ТЗДНЯ): временный print-зонд снят (Э-3 завершена, S215).
            # Диагностическая ценность сохранена через logger.warning (L4):
            # молчаливый дроп цели остаётся наблюдаемым в CDS-логах.
            # D3-PROBE: reason+target_intent в диагностике — источник пустых
            # целей (93/прогон) без этого поля неопределим (5 создателей
            # MacroMovementGoal; подозреваемый — target_intent-интенты
            # LifeEngine, минующие резолв Гейта ②).
            logger.warning(
                f"[MOVEMENT][DIAG] SILENT_DROP npc={intent.actor_id} reason=NO_TARGET "
                f"target={intent.target_node_id!r} short={_target_node_id_short!r} "
                f"cur_pos={current_pos!r} intent_reason={getattr(intent, 'reason', '')!r} "
                f"has_target_intent={bool(getattr(intent, 'target_intent', None))}"
            )
            return []

        # S131 FIX (советник): current_xy — авторитетная позиция тела, а не графового узла.
        if isinstance(current_xy, dict) and "x" in current_xy and "y" in current_xy:
            _cx = float(current_xy["x"])
            _cy = float(current_xy["y"])
        elif source_node_obj:
            _cx = source_node_obj.x
            _cy = source_node_obj.y
        else:
            return []

        source_xy = (_cx, _cy)

        # S140: Ищем топологический маршрут через A*
        path_nodes = svc.find_path(source_xy, target_node_obj)

        # S-141: Инициализируем MovementTrace для диагностики
        _trace = MovementTrace(
            actor_id=intent.actor_id,
            source_position=source_xy,
            source_node=source_node_obj,
            target_node=target_node_obj,
        )

        # S140.1 FIX: Если A* вернул ровно 1 узел — NPC уже стоит на цели.
        if path_nodes and len(path_nodes) == 1:
            # Точная подводка (2027-01-02): узел достигнут, но цель — точка
            # (target_local_xy, lp цели): добираем последние метры одним
            # шагом через обычный конвейер (next_node = текущий узел = финал).
            _exact_xy = getattr(intent, "target_local_xy", None)
            if _exact_xy is None or (
                math.hypot(float(_exact_xy[0]) - source_xy[0], float(_exact_xy[1]) - source_xy[1]) <= 0.1
            ):
                _trace.path_status = PathStatus.ALREADY_AT_TARGET
                logger.debug(
                    f"[MOVEMENT_TRACE] npc={intent.actor_id} status=ALREADY_AT_TARGET node={path_nodes[0].node_id}"
                )
                return []
            next_node = path_nodes[0]
        else:
            if not path_nodes or len(path_nodes) < 2:
                _trace.path_status = PathStatus.NO_PATH
                _trace.failure = MovementFailure.NO_PATH
                _trace.reason = f"A* no path to {intent.target_node_id}"
                logger.warning(
                    f"[MOVEMENT_TRACE] npc={intent.actor_id} failure={_trace.failure.value} reason={_trace.reason}"
                )
                return []

            # Берём первый шаг маршрута (следующий waypoint)
            next_node = path_nodes[1]

        _trace.path_status = PathStatus.VALID_PATH
        _trace.path_nodes = path_nodes

        # V8-SP-16.1 FIX: Убрано случайное смещение (_offset_x/_offset_y).
        # Оно уводило NPC за стены (CLEARANCE_FAIL) при движении к boundary nodes.
        target_xy = (next_node.x, next_node.y)
        # Точная подводка (2027-01-02, проба Б PROBE-01): на ФИНАЛЬНОМ шаге
        # маршрута целью является точка цели (intent.target_local_xy —
        # ADR-065 «для подхода к игроку»), не узловая точка: «подошёл, а
        # удар из 2.8 м» при reach 2.0. Путь из 1 узла (доводка на месте)
        # тоже финальный — применяется.
        _tlxy = getattr(intent, "target_local_xy", None)
        if _tlxy is not None and path_nodes and next_node.node_id == path_nodes[-1].node_id:
            target_xy = (float(_tlxy[0]), float(_tlxy[1]))

        _dist = math.hypot(target_xy[0] - source_xy[0], target_xy[1] - source_xy[1])

        # V8-SP-24 FIX: Boundary node micro_snap deadlock
        # FIX-6b-1 (walk-to-door): материализация только если boundary
        # РЕАЛЬНО близко. Раньше следующий waypoint=boundary давал мгновенный
        # портал из любой точки (borko: 10.8 м от exit_east → «ниндзя»).
        # Иначе — обычный шаг вниз: NPC доходит пешком, портал срабатывает
        # в главной ветке (_dist_to_boundary < 1.5) у самого проёма.
        if getattr(next_node, "role", None) == NodeRole.BOUNDARY and _dist < 1.5:  # noqa: ENIGMA002
            _b_info = svc.get_boundary_info(next_node.node_id) or {}
            _materialize_target_loc = _b_info.get("neighbor_chunk", "")
            _entry_hint = _b_info.get("entry_node_hint", "") or f"{_materialize_target_loc}:entrance"
            _target_svc = (
                self._resolve_spatial_service(_materialize_target_loc, campaign_id, scene_state)  # noqa: ENIGMA001
                if scene_state
                else None
)
            if _target_svc:
                _target_node_obj = _target_svc.get_node(_entry_hint.split(":")[-1]) or _target_svc.get_node(_entry_hint)
                if _target_node_obj:
                    _active_travs = scene_state.get("active_traversals", {}) if scene_state else {}
                    if isinstance(_active_travs, dict) and intent.actor_id in _active_travs:
                        del _active_travs[intent.actor_id]
                    # FIX-6c: встаём в boundary-узел и ждём BOUNDARY_DWELL_TICKS
                    # (перенос делает S186); визуально NPC стоит в двери.
                    from app.core.constants import BOUNDARY_DWELL_TICKS

                    _dwell_map_ms = scene_state.setdefault("boundary_dwell", {}) if scene_state else {}
                    _dwell_map_ms[intent.actor_id] = {
                        "ready_tick": tick + BOUNDARY_DWELL_TICKS,
                        "neighbor": _materialize_target_loc,
                        "via": next_node.node_id,  # Phase D: канон payload'а —
                        # без via transfer-ветка не пишет direct EXITS_TO
                        # (оплачено d3: borko crossing без знания)
                    }
                    logger.info(
                        f"[TRANSITION_DWELL_STARTED] npc={intent.actor_id} "
                        f"from={scene_state.get('location_id', '') if scene_state else ''} "
                        f"to={_materialize_target_loc} via={next_node.node_id} tick={tick}"
                    )
                    # ADR-O-323 FIX-01: boundary_arrival — это завершение traversal
                    # (NPC дошёл до boundary-узла), не начало нового. Cause
                    # должен быть traversal_complete (whitelist SSM), что
                    # корректно снимает требование proposal для snap-позиции.
                    # MovementPlanner — единственный автор proposal для
                    # macro relocation: boundary_arrival им не является
                    # (это фиксация завершённого перехода, не его планирование).
                    return [
                        SceneChange(
                            type=ChangeType.NPC_POSITION,
                            target=intent.actor_id,
                            field="position",
                            value=next_node.node_id,
                            cause="traversal_complete",
                            tick=tick,
                            traversal_proposal=None,
                        ),
                        SceneChange(
                            type=ChangeType.NPC_POSITION,
                            target=intent.actor_id,
                            field="local_position",
                            value={"x": next_node.x, "y": next_node.y},
                            cause="traversal_complete",
                            tick=tick,
                            traversal_proposal=None,
                        ),
                    ]
            logger.error(f"[MICRO_SNAP_BOUNDARY_DEADLOCK] npc={intent.actor_id} next_node={next_node.node_id}")
            return []

        if _dist < 0.1:
            # V8-SP-16 FIX: Обновляем node_id (position), чтобы A* продвигался по маршруту.
            return [
                SceneChange(
                    type=ChangeType.NPC_POSITION,
                    target=intent.actor_id,
                    field="position",
                    value=next_node.node_id,
                    cause=f"micro_snap:{intent.reason}",
                    tick=tick,
                    target_location_id=location_id,
                    target_local_xy=(next_node.x, next_node.y),
                )
            ]

        plan_result = self._compile_traversal_plan(intent, svc, current_pos, tick, source_xy, target_xy, next_node)

        if plan_result.status == MovementPlanStatus.REJECTED:
            logger.debug(f"[GATE_B3] npc={intent.actor_id} reason=PLAN_REJECTED reason={plan_result.reason}")
            return []

        if plan_result.status != MovementPlanStatus.ACCEPTED or plan_result.proposal is None:
            logger.error(f"[GATE_B3] npc={intent.actor_id} reason=ACCEPTED_NULL_PROPOSAL (Kernel Violation)")
            return []

        # S131: Извлекаем целевые координаты из proposal для логирования и SceneChange.target_local_xy.
        target_xy = plan_result.proposal.path_waypoints[-1]

        logger.info(
            f"[PIPELINE][MOVEMENT][RELOCATE] npc={intent.actor_id} → zone={next_node.node_id} reason={intent.reason} exact_xy={target_xy} dist={plan_result.proposal.distance:.2f} ticks={plan_result.proposal.duration_ticks}"
        )
        logger.debug(f"[GATE_B3] npc={intent.actor_id} reason=SUCCESS target={next_node.node_id} loc={location_id}")
        _trace.traversal_created = True
        logger.info(
            f"[MOVEMENT_TRACE] npc={intent.actor_id} status=VALID_PATH path_len={len(path_nodes)} traversal=CREATED"
        )

        # NEW-ORIENT-001 FIX: Вычисляем угол поворота тела к цели и добавляем SceneChange.
        _heading = math.atan2(target_xy[1] - source_xy[1], target_xy[0] - source_xy[0])

        return [
            SceneChange(
                type=ChangeType.NPC_POSITION,
                target=intent.actor_id,
                field="position",
                value=next_node.node_id,  # S140: Следующий waypoint маршрута A*
                cause=f"semantic_relocation:{intent.reason}",
                tick=tick,
                target_location_id=location_id,
                target_local_xy=target_xy,  # ADR-065: Точные координаты цели
                traversal_proposal=plan_result.proposal,  # ADR-O-323: Авторизованный паспорт
            ),
            SceneChange(
                type=ChangeType.NPC_POSITION,
                target=intent.actor_id,
                field="body_heading",
                value=_heading,
                cause="semantic_relocation_heading",
                tick=tick,
                target_location_id=location_id,
            ),
        ]

    @staticmethod
    def _extract_location(intent: MovementIntent) -> str:
        """Берёт location_id напрямую из intent."""
        return intent.location_id
