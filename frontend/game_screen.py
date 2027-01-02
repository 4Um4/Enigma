"""
path: /frontend/game_screen.py

Экран игры — связывает player_cognition pipeline с scene_renderer.
Загружает состояние кампании, прогоняет pipeline каждый кадр, рендерит результат.

Назначение: Экран игры — загружает кампанию, прогоняет pipeline, рендерит карту, возвращает управление в меню по ESC
Зависимости: pygame, scene_renderer, player_cognition.pipeline, movement_system, intent_parser, json, pathlib
Основные сущности: GameScreen, _MoveState
"""

import logging
import math
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Optional

import pygame

if TYPE_CHECKING:
    from world_context import ContextResolver, WorldViewContext

logger = logging.getLogger(__name__)


from constants import (  # noqa: E402
    COLOR_DEATH_SUB,
    COLOR_DEATH_TITLE,
    COLOR_MANIFEST_DEFAULT,
    COLOR_TEXT_DEFAULT,
)

# Спринт 31: Локальная физика и парсер интентов удалены. Фронтенд — честный интерполятор.
from game_types import (  # noqa: E402
    Inference,
    InferenceTier,
    PerceivedEntity,
    PerceivedEnvironment,
    PerceivedScene,
    PerceptionConfig,
    PlayerFocus,
)
from i18n import t  # noqa: E402
from iso_projection import (  # ADR-466: SSOT проекции (камера, клик, WASD)
    ISO_AXONOMETRIC_X as ISO_KX,
)
from iso_projection import (
    ISO_AXONOMETRIC_Y as ISO_KY,
)
from iso_projection import (
    screen_dir_to_world,
)
from iso_projection import (
    screen_to_world as screen_to_world_iso,
)
from keybindings import get_key, load_keybinds  # noqa: E402
from scene_renderer import SceneRenderer  # noqa: E402
from text_input import TextInput  # noqa: E402
from ui_workbench.manifests import WindowState  # noqa: E402


def _clean_dm_response(text: str) -> str:
    """Удаляет системные маркеры LLM (whisper, internal, *thought*, и т.д.)."""
    import re

    # Удалить markdown-теги в скобках: (whisper), [internal], etc.
    text = re.sub(
        r"\s*[\(\[]\s*(whisper|shout|internal|narrator|thought|action|ooc|system|idle|approach|flee|combat|description|narration)\s*[\)\]]\s*",
        " ",
        text,
        flags=re.IGNORECASE,
    )
    # Удалить markdown-звёздочки: *текст*
    text = re.sub(r"\*([^*]+)\*", r"\1", text)
    # Удалить двойные кавычки-обёртки
    text = re.sub(r'^["\「](.+?)["\」]$', r"\1", text.strip())
    # Удалить дублирующиеся пустые строки
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _build_perceived_scene(scene_state: dict, config: PerceptionConfig) -> PerceivedScene:
    """Локальная сборка PerceivedScene из scene_state (Закон 1.1: Фронтенд не лезет в бэкенд)."""
    entities: list[PerceivedEntity] = []

    # RUNTIME DATA ARCHEOLOGY: Проверяем совпадение npc_id
    _pp = scene_state.get("player_perception") or {}

    # Конвертируем NPC из scene_state
    for npc_id, npc_data in scene_state.get("npc_positions", {}).items():
        # БАГ D2 FIX: Player не рендерится как NPC
        if npc_id == "player":
            continue
        # ADR-019: Каузальный Lerp. Интерполируем позицию, если NPC в транзите.
        pos = _resolve_visual_xy(npc_id, scene_state)
        x, y = float(pos.get("x", 0)), float(pos.get("y", 0))
        # УБРАНО: render spam (диагностика ADR-0013 завершена, рендерер невиновен)
        # Рендер spam полностью удалён. Трассировка только при изменении позиции (TASK 4).

        # Спринт 30: извлекаем кинематику для непрерывной интерполяции в рендерере
        traversals = scene_state.get("active_traversals", [])
        trav = None
        if isinstance(traversals, list):
            trav = next((t for t in traversals if t.get("npc_id") == npc_id), None)
        elif isinstance(traversals, dict):
            trav = traversals.get(npc_id)

        # S90.4: Извлекаем ETKE-IK кинематику для непрерывного рендера
        _vel = npc_data.get("velocity", (0.0, 0.0))
        if not isinstance(_vel, (list, tuple)) or len(_vel) != 2:
            _vel = (0.0, 0.0)
        _exertion = float(npc_data.get("exertion_level", 0.0))

        # ADR-O-315: Читаем непрерывный угол ориентации тела с бэкенда
        _body_heading = float(npc_data.get("body_heading", 1.5708))

        _inferences = []
        _player_pos = scene_state.get("npc_positions", {}).get("player", {}).get("local_position", {"x": 0.0, "y": 0.0})
        _px, _py = _player_pos.get("x", 0.0), _player_pos.get("y", 0.0)
        if config.player_focus.focus_entity_id == npc_id:
            _inferences.append(
                Inference(
                    inference_type="communication",
                    tier=InferenceTier.BEHAVIORAL,
                    confidence=0.9,
                    source_observations=["взгляд на игроке"],
                )
            )
        else:
            _dist = math.hypot(x - _px, y - _py)
            if _dist < 5.0:
                _inferences.append(
                    Inference(
                        inference_type="communication",
                        tier=InferenceTier.BEHAVIORAL,
                        confidence=0.6,
                        source_observations=["внимание на игрока"],
                    )
                )

        _lp_z = float(npc_data.get("local_position", {}).get("z", 0.0))

        # S168: Проброс VisualDTO (поза, взгляд, размытие)
        _visual_dto = scene_state.get("visual_dto") or {}
        _npc_visuals = _visual_dto.get("npcs", [])
        _current_visual = next((v for v in _npc_visuals if v.get("npc_id") == npc_id), {})
        _pose = _current_visual.get("pose_overlay", {}) or {}
        _gaze = _current_visual.get("gaze_arrow", {}) or {}

        # S172: Expression Projector (Visual Casting System)
        _perceived_narratives = scene_state.get("perceived_narratives") or []
        _narr = next((n for n in _perceived_narratives if n.get("speaker_id") == npc_id), None)
        _delivery = _narr.get("delivery_type", "NORMAL") if _narr else "NORMAL"

        _expression = "neutral"
        if _delivery == "SHOUT":
            _expression = "shouting"
        elif _delivery == "WHISPER":
            _expression = "whispering"
        elif _pose.get("tense_contour", 0.0) > 0.5:
            _expression = "tense"
        elif _gaze.get("avoidance", 0.0) > 0.7:
            _expression = "avoiding_gaze"

        entities.append(
            PerceivedEntity(
                entity_id=npc_id,
                entity_type="npc",
                x=x,
                y=y,
                z=_lp_z,
                visible=True,
                los=True,
                current_expression=_expression,
                # ADR-O-319: Имя берётся строго из RecognitionMemory (display_name).
                # Хардкод npc_id убит (телепатия).
                display_name=npc_data.get("display_name", "Незнакомец"),
                gender=npc_data.get("gender", ""),
                height_m=float(npc_data.get("height_m", 0.0) or 0.0),
                body_heading=_body_heading,
                activity=npc_data.get("activity", "idle"),
                in_transition=bool(npc_data.get("in_transition", False)),
                body_hidden=bool(npc_data.get("body_hidden", False)),
                # П3: тело в снапшоте (канон DTO hp/max_hp; body_state_hp —
                # пробный писец frame_probe). None = не рисуем (честно пусто).
                hp=next(
                    (
                        int(v)
                        for k in ("hp", "body_state_hp")
                        for v in [npc_data.get(k)]
                        if isinstance(v, (int, float))
                    ),
                    None,
                ),
                max_hp=(
                    int(npc_data["max_hp"])
                    if isinstance(npc_data.get("max_hp"), (int, float))
                    else None
                ),
                in_attention=(config.player_focus.focus_entity_id == npc_id),
                inferences=_inferences,
                # Спринт 30: Каузальная презентация. Передаем кинематику в рендерер для непрерывного lerp
                traversal_status=trav.get("status", "IDLE") if trav else "IDLE",
                path_waypoints=trav.get("path_waypoints", []) if trav else [],
                current_waypoint_idx=trav.get("current_waypoint_idx", 0) if trav else 0,
                traversal_progress=float(trav.get("progress", 0.0)) if trav else 0.0,
                traversal_speed=float(trav.get("speed", 1.5)) if trav else 1.5,
                # S90.4: ETKE-IK VelocityRenderer fields
                velocity=tuple(_vel),
                exertion_level=_exertion,
                # Спринт 30: Модель C — когнитивный паралич рвет моторику
                initiative_suppression=float(npc_data.get("initiative_suppression", 0.0)),
                # S168: Поля позы и взгляда
                pose_tense=_pose.get("tense_contour", 0.0),
                pose_tremor=_pose.get("tremor_animation", 0.0),
                gaze_avoidance=_gaze.get("avoidance", 0.0),
                blur_intensity=_current_visual.get("blur_intensity", 0.0),
                delivery_type=_delivery,
                # The Fool v2: Инъекция моторных следов и наблюдений
                is_frozen=next(
                    (
                        t.get("is_frozen", False)
                        for t in (scene_state.get("player_perception") or {}).get("embodied_traces") or []
                        if t.get("npc_id") == npc_id
                    ),
                    False,
                ),
                is_shaking=next(
                    (
                        t.get("is_shaking", False)
                        for t in (scene_state.get("player_perception") or {}).get("embodied_traces") or []
                        if t.get("npc_id") == npc_id
                    ),
                    False,
                ),
                instability=next(
                    (
                        t.get("locomotion_instability", 0.0)
                        for t in (scene_state.get("player_perception") or {}).get("embodied_traces") or []
                        if t.get("npc_id") == npc_id
                    ),
                    0.0,
                ),
                perception_cues=[
                    c
                    for c in (scene_state.get("player_perception") or {}).get("peripheral_cues", [])
                    if c.get("npc_id") == npc_id
                ],
            )
        )

    return PerceivedScene(
        location_id=scene_state.get("location_id", "unknown"),
        entities=entities,
        environment=PerceivedEnvironment(),
        attention_focus_id=config.player_focus.focus_entity_id,
    )


# A2: npc_movement удалён — NPC двигает TransitTracker (backend, 1 шаг/тик)
# Плавная интерполяция между DTO-снимками — отдельная задача
from api_client import ActionQueue, create_game_gateway  # noqa: E402
from constants import DIALOGUE_BULLET_TIME_DIVISOR  # noqa: E402
from constants import SCALE_PIXELS_PER_METER as SCALE  # noqa: E402  # ADR-466
from end_screen_renderer import EndScreenRenderer  # noqa: E402
from i18n import activity_ru, manifest_color  # noqa: E402

_SAVES_DIR = Path(__file__).resolve().parents[1] / "saves"
_CAMPAIGNS_DIR = Path(__file__).parent / "map_editor" / "campaigns"

_MOVE_INTERVAL = 0.08  # секунд между шагами


@dataclass
class _MoveState:
    """Разделение природ: Навигация, Кинетика, Эмбодимент (Устав Мастера Тая)"""

    # --- Навигация (Куда идём) ---
    target_npc_id: Optional[str] = None
    path: Optional[list] = None
    path_index: int = 0
    direction: Optional[str] = None  # Легаси

    # --- Кинетика (Как движемся) ---
    cooldown: float = 0.0
    walk_distance_accumulated: float = 0.0  # Накопленное расстояние (м) для расчёта времени

    # --- Эмбодимент / Внимание (Куда смотрим) ---
    facing_angle: float = -math.pi / 2  # Куда смотрит агент (рад). Изначально — вверх
    facing_mode: str = "VELOCITY"  # "VELOCITY" (по движению), "LOOK_TARGET" (на цель), "FREE" (зафиксирован)


# S85: Функции _load_campaign_state и _load_location_meta удалены.
# Чтение JSON-зеркал запрещено (Frontend Debt Cleanup).


def _player_xy(scene_state: dict) -> tuple[float, float]:
    """Извлекает координаты игрока из единственного источника истины (npc_positions)"""
    lp = scene_state.get("npc_positions", {}).get("player", {}).get("local_position") or {}
    return float(lp.get("x", 5.0)), float(lp.get("y", 5.0))


def _set_player_xy(scene_state: dict, x: float, y: float) -> None:
    """Обновляет координаты игрока в scene_state (внутри npc_positions)"""
    _player_node = scene_state.setdefault("npc_positions", {}).setdefault("player", {})
    _player_node.setdefault("local_position", {})["x"] = x
    _player_node["local_position"]["y"] = y


PLAYER_RADIUS = 0.25  # Радиус коллизии игрока (в метрах)


def _resolve_player_collisions(px: float, py: float, walls: list, obstacles: list) -> tuple[float, float]:
    """Выталкивает игрока из стен и препятствий (Push-out Resolution).
    Возвращает скорректированные координаты. Обеспечивает скольжение вдоль стен.
    Фидбек Мастера 2027-01-02 (продавливание стен при давлении на клавиши):
    push-out выполняется ИТЕРАТИВНО (3 прохода) — выталкивание из одной стены
    не имеет права вдавливать в соседнюю; одиночный проход при углах осциллировал
    и позволял «протиснуться» на скорости."""
    _PASSABLE_TYPES_LOCAL = {"door", "door_transition", "transition", "window"}

    def _push_out_once(x: float, y: float) -> tuple[float, float]:
        # 1. Стены (отрезки)
        for wall in walls:
            x1, y1 = wall.get("x1", 0), wall.get("y1", 0)
            x2, y2 = wall.get("x2", 0), wall.get("y2", 0)
            dx, dy = x2 - x1, y2 - y1
            if dx == 0 and dy == 0:
                proj_x, proj_y = x1, y1
            else:
                t = max(0, min(1, ((x - x1) * dx + (y - y1) * dy) / (dx * dx + dy * dy)))
                proj_x = x1 + t * dx
                proj_y = y1 + t * dy

            diff_x = x - proj_x
            diff_y = y - proj_y
            dist = math.hypot(diff_x, diff_y)

            if dist < PLAYER_RADIUS:
                if dist == 0:
                    # Выталкиваем по перпендикуляру к стене
                    nx, ny = -dy, dx
                    norm = math.hypot(nx, ny)
                    if norm > 0:
                        nx, ny = nx / norm, ny / norm
                    else:
                        nx, ny = 0, 1
                    x += nx * PLAYER_RADIUS
                    y += ny * PLAYER_RADIUS
                else:
                    push = PLAYER_RADIUS - dist
                    x += (diff_x / dist) * push
                    y += (diff_y / dist) * push

        # 2. Препятствия (AABB прямоугольники). Бэкенд отдаёт левый верхний угол (x, y) + (w, h)
        # Проходимые объекты не блокируют движение (data-driven passability.walk)
        for obj in obstacles:
            _passthrough = obj.get("passability", {}).get("walk", None)
            if _passthrough is True:
                continue
            if _passthrough is None and obj.get("type", "") in _PASSABLE_TYPES_LOCAL:
                continue
            left = obj.get("x", 0)
            top = obj.get("y", 0)
            right = left + obj.get("w", 0)
            bottom = top + obj.get("h", 0)

            # Ближайшая точка на прямоугольнике к игроку
            closest_x = max(left, min(x, right))
            closest_y = max(top, min(y, bottom))

            diff_x = x - closest_x
            diff_y = y - closest_y
            dist = math.hypot(diff_x, diff_y)

            if dist < PLAYER_RADIUS:
                if dist == 0:
                    # центр внутри AABB: выталкиваем к ближайшей грани
                    _to_l, _to_r = x - left, right - x
                    _to_t, _to_b = y - top, bottom - y
                    _m = min(_to_l, _to_r, _to_t, _to_b)
                    if _m == _to_l:
                        x = left - PLAYER_RADIUS
                    elif _m == _to_r:
                        x = right + PLAYER_RADIUS
                    elif _m == _to_t:
                        y = top - PLAYER_RADIUS
                    else:
                        y = bottom + PLAYER_RADIUS
                else:
                    push = PLAYER_RADIUS - dist
                    x += (diff_x / dist) * push
                    y += (diff_y / dist) * push
        return x, y

    _x, _y = px, py
    for _ in range(3):
        _nx, _ny = _push_out_once(_x, _y)
        if abs(_nx - _x) < 1e-6 and abs(_ny - _y) < 1e-6:
            break
        _x, _y = _nx, _ny
    return _x, _y

def _nearest_npc_distance(scene_state: dict) -> float:
    """Минимальное расстояние от игрока до ближайшего NPC с координатами."""
    px, py = _player_xy(scene_state)
    min_dist = 999.0
    for npc_data in scene_state.get("npc_positions", {}).values():
        lp = npc_data.get("local_position") or {}
        if not lp:
            continue
        nx, ny = float(lp.get("x", 0)), float(lp.get("y", 0))
        dist = math.hypot(nx - px, ny - py)
        if dist < min_dist:
            min_dist = dist
    return min_dist


def _resolve_visual_xy(npc_id: str, scene_state: dict) -> dict:
    """ADR-019 + ETKE-IK: MotionRenderRouter.
    Выбирает источник интерполяции: VelocityRenderer (ETKE-IK) или WaypointRenderer (FSM).
    """
    traversals = scene_state.get("active_traversals", [])
    trav = None

    if isinstance(traversals, list):
        for _tr in traversals:
            if _tr.get("npc_id") == npc_id:
                trav = _tr
                break
    elif isinstance(traversals, dict):
        trav = traversals.get(npc_id)

    # 1. ETKE-IK VelocityRenderer: если есть velocity — прогнозируем позицию (инерция)
    npc_data = scene_state.get("npc_positions", {}).get(npc_id, {})
    vel = npc_data.get("velocity", (0.0, 0.0))
    if isinstance(vel, (list, tuple)) and (abs(vel[0]) > 0.01 or abs(vel[1]) > 0.01):
        lp = npc_data.get("local_position", {"x": 0.0, "y": 0.0})
        _target_x = lp.get("x", 0.0) + vel[0] * 0.1
        _target_y = lp.get("y", 0.0) + vel[1] * 0.1
        return {"x": _target_x, "y": _target_y}

    # 2. Traversal FSM WaypointRenderer: если есть active_traversals — интерполируем по графу
    if trav and trav.get("status") in ("PENDING", "MOVING"):
        wp = trav.get("path_waypoints", [])
        started_tick = int(trav.get("started_tick", 0))
        duration_ticks = max(1, int(trav.get("duration_ticks", 1)))

        if wp and len(wp) >= 2 and duration_ticks > 0:
            current_tick = int(scene_state.get("tick", 0))
            progress = min(1.0, max(0.0, (current_tick - started_tick) / duration_ticks))
            # CEI-3b: Multi-waypoint интерполяция — маршрут через промежуточные узлы графа
            num_segments = len(wp) - 1
            segment_progress = progress * num_segments
            segment_idx = min(int(segment_progress), num_segments - 1)
            segment_frac = segment_progress - segment_idx
            return _extracted_from__resolve_visual_xy_(segment_idx, wp, segment_frac)

    # 3. Fallback: Каузальная Истина (нет движения)
    lp = npc_data.get("local_position")
    if isinstance(lp, dict) and isinstance(lp.get("x"), (int, float)):
        return lp
    # CEI-3b: Fallback — destination traversal вместо (0,0)
    if trav:
        wp = trav.get("path_waypoints", [])
        if len(wp) >= 1:
            return {"x": float(wp[-1][0]), "y": float(wp[-1][1])}
    return {
        "x": 0,
        "y": 0,
    }  # Абсолютный fallback — не должен достигаться при корректных данных


# TODO Rename this here and in `_resolve_visual_xy`
def _extracted_from__resolve_visual_xy_(idx, wp, progress):
    if idx >= len(wp) - 1:
        return {"x": float(wp[-1][0]), "y": float(wp[-1][1])}

    from_xy = wp[idx]
    to_xy = wp[idx + 1]
    x = float(from_xy[0]) + (float(to_xy[0]) - float(from_xy[0])) * progress
    y = float(from_xy[1]) + (float(to_xy[1]) - float(from_xy[1])) * progress
    return {"x": x, "y": y}


def _check_transition_trigger(scene_state: dict, px: float, py: float, system_log: list) -> None:
    """Проверяет, наступил ли игрок на триггер перехода (door_transition)."""
    for obj_id, obj_data in scene_state.get("objects", {}).items():
        if obj_data.get("type") != "door_transition":
            continue
        pos = obj_data.get("position", {})
        size = obj_data.get("size", {})
        ox, oy = pos.get("x", 0), pos.get("y", 0)
        ow, oh = size.get("w", 1), size.get("h", 1)

        # Проверка попадания в прямоугольник объекта
        if (ox - ow / 2 <= px <= ox + ow / 2) and (oy - oh / 2 <= py <= oy + oh / 2):
            props = obj_data.get("properties", {})
            target_file = props.get("target_file", "")
            target_portal = props.get("target_portal", "")

            if target_file:
                # TODO: будет удалено после: реализации полноценной смены локации через scene_state_manager
                system_log.append(f"> Переход в {target_file} (портал: {target_portal})...")
            elif not system_log or "Привязка" not in system_log[-1]:
                system_log.append("> Дверь никуда не ведёт (не привязана в редакторе)")


class GameScreen:
    """Экран игры — владеет своим циклом, возвращает управление по ESC"""

    def __init__(self, screen: pygame.Surface, clock: pygame.time.Clock):
        self.screen = screen
        self.show_obs_console = False  # легаси-флаг Ё (не используется — окно observations)
        self.show_journal = False  # ADR-JOURNAL: Журнал диалогов (клавиша J / О)
        self.show_inventory = False  # P8: Панель инвентаря (клавиша I)
        # S128: Вкладки журнала (по спикерам)
        self._journal_active_tab = "observations"  # S166: ID активной вкладки расследования
        self._journal_tab_rects = []  # Хитбоксы вкладок для кликов мышью
        # B1.3-FIX: dialog_journal — из backend world_snapshot, не локальный.
        # Раньше: self.dialog_journal = [] → двойное хранение, рассинхрон на Continue.
        # Теперь: читаем из _ws["dialog_journal"] при каждом sync.
        self._dialog_journal_backend: list = []  # cache из backend
        self._journal_seen_keys: dict = {}  # FIX-K19-5: ключи увиденных записей журнала
        self.npc_speech_bubbles = {}  # ADR-SPEECH: Речевые облачка над NPC {name: {text, tick}}
        self.player_speech_bubble = None  # ADR-SPEECH: Облачко над головой игрока
        self.npc_manifest_indicators = {}  # ADR-MANIFEST: Наблюдаемые физические проявления
        self.npc_addressing_indicators = {}  # C3-A2: NPC обращения к игроку (event_id → {npc_id, intent, ...})
        self.clock = clock
        self.renderer = SceneRenderer(screen)
        self._resistance_visual_intensity = 0.0  # B1.2-FIX: визуальный интенсити для тремора
        # MVP Mini-game: состояние финального экрана
        self.show_end_screen = False
        self.end_screen_data = None
        self.exit_prompt_active = False
        self._do_end_game = False
        self.exit_prompt_cooldown = 0
        # FIX(cold start): читатель current_snapshot (вкладка «Мои убеждения»,
        # строка ~2135) не имел ни инициализации, ни писателя — AttributeError
        # на первом кадре с открытым журналом после свежей new_game.
        # None = честное «нет данных» (§ENIGMA-003); guard у читателя уже есть.
        self.current_snapshot: dict | None = None
        # UI Workbench: оверлей окон поверх сцены (F12). game_context=True —
        # живой dialog_journal + пауза мира при активном верстаке.
        from ui_workbench.workbench_screen import WorkbenchScreen

        self._workbench: "WorkbenchScreen" = WorkbenchScreen(self, game_context=True)
        self.workbench_paused: bool = False  # мир стоит, пока верстак открыт
        # R6 (CCH-15 P4): Контроллер автономной симуляции (F10, opt-in).
        from autonomous_simulation_controller import AutonomousSimulationController

        self._autonomous_sim = AutonomousSimulationController(gateway_provider=lambda: getattr(self, "_gateway", None))
        self._autonomous_sim.set_on_state_change(self._on_autonomous_state_change)

    def _on_autonomous_state_change(self, state) -> None:
        """R6: callback обновления индикатора при смене состояния."""
        from autonomous_simulation_controller import AutonomousState

        self._autonomous_indicator_visible = state == AutonomousState.ACTIVE

    def _handle_f10_autonomous(self, campaign_id: str) -> None:
        """R6: F10 — переключатель автономной симуляции (opt-in)."""
        self._autonomous_sim.handle_f10(campaign_id)

    def _confirm_autonomous(self) -> None:
        """R6: подтверждение включения автономной симуляции."""
        self._autonomous_sim.confirm()

    def _cancel_autonomous(self) -> None:
        """R6: отмена включения автономной симуляции."""
        self._autonomous_sim.cancel()

    def _draw_autonomous_warning(self) -> None:
        """R6: предупреждение при первом включении (PENDING state)."""
        from autonomous_simulation_controller import AutonomousState

        if self._autonomous_sim.state != AutonomousState.PENDING:
            return
        _overlay = pygame.Surface(self.screen.get_size(), pygame.SRCALPHA)
        _overlay.fill((0, 0, 0, 180))
        self.screen.blit(_overlay, (0, 0))
        _font = pygame.font.SysFont("Arial", 18)
        _lines = [
            "АВТОНОМНАЯ СИМУЛЯЦИЯ",
            "",
            "Включить фоновую симуляцию мира?",
            "NPC продолжат действовать без вашего участия.",
            "Это увеличивает нагрузку на процессор",
            "и может влиять на энергопотребление.",
            "",
            "ENTER — включить    ESC — отменить    F10 — отменить",
        ]
        _y = self.screen.get_height() // 2 - len(_lines) * 12
        for _line in _lines:
            _surf = _font.render(_line, True, (255, 255, 255))
            _rect = _surf.get_rect(center=(self.screen.get_width() // 2, _y))
            self.screen.blit(_surf, _rect)
            _y += 24

    def _draw_autonomous_indicator(self) -> None:
        """R6: постоянный индикатор активной симуляции (левый верхний угол)."""
        from autonomous_simulation_controller import AutonomousState

        if self._autonomous_sim.state != AutonomousState.ACTIVE:
            return
        _font = pygame.font.SysFont("Arial", 14)
        _text = "● АВТОНОМНАЯ СИМУЛЯЦИЯ"
        _surf = _font.render(_text, True, (100, 255, 100))
        _bg = pygame.Surface((_surf.get_width() + 8, _surf.get_height() + 4), pygame.SRCALPHA)
        _bg.fill((0, 0, 0, 180))
        _bg.blit(_surf, (4, 2))
        self.screen.blit(_bg, (10, 10))

    def run(self, campaign_folder: str, player_name: str = "") -> None:
        """Запускает игровой экран для выбранной кампании"""
        message_log: list = []  # Cinematic Layer: Только NarrativeBeat
        self._dialog_journal_backend = []  # B1.3-FIX: Сброс кэша журнала при новой сессии
        self._journal_seen_keys = {}  # FIX-K19-5: сброс ключей при новой сессии
        self.npc_speech_bubbles = {}  # ADR-SPEECH: Сброс облачек при новой сессии
        self.player_speech_bubble = None  # ADR-SPEECH: Сброс облачка игрока
        self.npc_manifest_indicators = {}  # ADR-MANIFEST: Сброс проявлений
        self.npc_addressing_indicators = {}  # C3-A2-UI-2: Сброс при смене кампании (изоляция)
        system_log: list[str] = []  # Log Layer: Системные сообщения, движение, ошибки

        # Неблокирующая очередь к backend — LLM не замораживает Pygame
        _gateway, action_queue = create_game_gateway()
        # COV-2/D61: фронтенд-контур обязательной LLM (ветка Б)
        from llm_outage_ui import LlmOutageController, draw_outage_modal

        _llm_ctrl = LlmOutageController(_gateway)
        self._llm_ctrl = _llm_ctrl  # ТЗ §3.4-4: гвард submit в _handle_text_input
        _llm_ctrl.start()
        # Старт-гейт (ТЗ §3.5): мир не стартует при доказанном отказе;
        # unconfirmed на старте — без модалки, watcher доберёт пробой 2
        try:
            _d61_out = _gateway.get_llm_outage()
        except Exception as _d61_exc:
            logger.info("[D61] старт-гейт: бэкенд недоступен (%s)", _d61_exc)
            _d61_out = None
        _d61_status = (_d61_out or {}).get("status")
        if _d61_status in ("outage", "unconfirmed"):
            _llm_ctrl._apply_status(_d61_status, (_d61_out or {}).get("reason", ""))
        action_queue.start()
        # Phase 4 Investigation Board: workbench-окну нужен доступ к
        # gateway и кампании (board-запросы) — ранее были локальными.
        self._gateway = _gateway
        self.campaign_folder = campaign_folder

        # Активируем сессию игрока на backend — это ALSO инициализирует сцену из editor JSON
        if player_name:
            try:
                _gateway.create_player_session(campaign_folder, player_name)
            except Exception as e:
                system_log.append(f"[!] Backend session: {e}")

        # S85: Загружаем состояние через API (SSOT — SceneStateManager на бэкенде)
        _session_data = _gateway.get_session_state(campaign_folder)
        scene_state = _session_data.get("scene_state", {})
        logger.debug(
            f"[GAME_SCREEN] scene_state loaded: {bool(scene_state)}, loc={scene_state.get('location_id', 'N/A')}"
        )
        if not scene_state:
            logger.error(
                "[GAME_SCREEN] Отказ запуска экрана: session_state пуст (transport=%s, keys=%s)",
                type(_gateway).__name__,
                sorted(_session_data.keys()),
            )
            system_log.append("[!] Не удалось загрузить состояние сцены — возврат в меню (см. лог)")
            return

        # Игровое время — total_seconds от начала эпохи
        from constants import format_world_date, parse_hhmm

        _gts = scene_state.get("game_time_seconds")
        if _gts is not None and _gts > 0:
            self.game_time_seconds: int = _gts
        else:
            _env_time_str = scene_state.get("environment", {}).get("time_of_day", "07:00")
            self.game_time_seconds: int = parse_hhmm(_env_time_str)

        location_id = scene_state.get("location_id", "unknown")

        # S85: Размеры комнаты берем из SpatialCompilationGateway (а не из JSON)
        scene_w, scene_h = 20.0, 15.0  # Fallback по умолчанию

        # S80.3b: Multi-chunk контекст — стены всех видимых локаций
        _world_ctx = None
        _floor_rects = None
        # S82: Инициализация ДО первого использования (ранее была на строке 499 → UnboundLocalError при доступе в строке 438)
        _last_world_pos: list[float | None] = [None, None]
        try:
            from spatial_compilation_gateway import SpatialCompilationGateway
            from world_context import ContextResolver, SpatialDataLoader

            _resolver = None
            _registry = SpatialCompilationGateway.get_registry(campaign_folder)
            if _registry is not None:
                _loader = SpatialDataLoader()
                _resolver = ContextResolver(_registry, _loader)
                _px, _py = _player_xy(scene_state)
                _world_px, _world_py = _resolver.local_to_world(_px, _py, location_id)
                # S82: Сохраняем мировые координаты для Spatial Oracle (отправляются в API)
                _last_world_pos[0] = _world_px
                _last_world_pos[1] = _world_py
                _world_ctx = _resolver.resolve(_world_px, _world_py, campaign_id=campaign_folder)
                walls = list(_world_ctx.collidable_walls)
                obstacles = list(_world_ctx.collidable_obstacles)
                _floor_rects = [vc.spatial.floor_rect for vc in _world_ctx.visible_chunks]
                # S85: Извлекаем размеры комнаты из первого видимого чанка
                if _floor_rects:
                    _r = _floor_rects[0]
                    scene_w, scene_h = _r[2], _r[3]
                logger.debug(
                    f"[PIPELINE][INPUT] multi-chunk: {len(_world_ctx.visible_chunks)} chunks, {len(walls)} walls"
                )
                logger.debug(
                    f"[WORLD_CTX] location_id={location_id} walls={len(walls)} obstacles={len(obstacles)} visible_chunks={[vc.descriptor.location_id for vc in _world_ctx.visible_chunks]} scene=({scene_w},{scene_h})"
                )
            else:
                walls = scene_state.get("spatial_walls", [])
                obstacles = scene_state.get("spatial_obstacles", [])
        except Exception as e:
            logger.warning(f"[PIPELINE][INPUT] spatial context fallback: {e}")
            walls = scene_state.get("spatial_walls", [])
            obstacles = scene_state.get("spatial_obstacles", [])

        logger.debug(f"[PIPELINE][INPUT] entering main loop, walls={len(walls)}, obstacles={len(obstacles)}")

        # Состояние восприятия
        focus = PlayerFocus()

        # Состояние перемещения
        move = _MoveState()

        # Текстовый ввод — виджет с кириллицей и историей
        sw, sh = self.screen.get_size()
        _kb_game = load_keybinds()  # AUDIT #12: движение уважает переназначение
        _WASD_KEYS = {
            get_key(_kb_game, "move_up"),
            get_key(_kb_game, "move_down"),
            get_key(_kb_game, "move_left"),
            get_key(_kb_game, "move_right"),
        }
        text_input = TextInput(
            rect=pygame.Rect(4, sh - 36, sw - 8, 32),
            font=self.renderer.font_small,
            pass_through_keys=_WASD_KEYS,
        )
        self.text_input = text_input  # ADR-041 FIX: Привязка к self для Embodiment
        self.text_input.focused = False  # По умолчанию фокус на игре, а не на чате
        # S161: Инициализация рендерера Третьего когнитивного слоя
        from analysis_renderer import AnalysisRenderer

        self._analysis_renderer = AnalysisRenderer(self.screen)
        _last_player_input: str = ""  # Надежная память последнего ввода для фильтра эха

        # Инициализация Сценического Рендерера (Устав §10)
        from narrative_renderer import NarrativeRenderer

        narrative_renderer = NarrativeRenderer(
            font_normal=self.renderer.font_small,
            font_bold=self.renderer.font_small,  # Используем font_small как жирный
        )

        # WASD → направляющий вектор (AUDIT #12: клавиши из биндов,
        # потребители ниже используют membership этих объектов)
        _WASD_MAP = {
            get_key(_kb_game, "move_up"): (0.0, -1.0),
            get_key(_kb_game, "move_down"): (0.0, 1.0),
            get_key(_kb_game, "move_left"): (-1.0, 0.0),
            get_key(_kb_game, "move_right"): (1.0, 0.0),
        }
        held_keys: set[int] = set()

        # Idle tick: тикаем мир пока игрок не делает действие
        # 4.0б/S467: distance-интервал удалён (вариант А, фикс 500 мс);
        # резерв варианта Б (IDLE_TICK_*) вычищен — время мира едино всегда
        _last_idle_tick = 0  # Немедленный первый idle_tick — мир стартует сразу
        _idle_tick_result: list = []  # потокобезопасный буфер результата
        _idle_tick_running = [False]  # флаг активного запроса
        _skip_time_active = [False]  # Флаг активной промотки времени (блокирует idle_tick)
        # UI Workbench: мир на паузе, пока верстак открыт (решение Мастера:
        # редактируем окна на замершей сцене, вышли — мир живёт дальше)
        self.workbench_paused = False
        _last_telegraph_ms = 0  # cooldown между телеграфами
        # S82: Мировые координаты для Spatial Oracle. Обновляются каждый кадр.
        # Backend использует как PRIMARY spatial input — вычисляет actual_chunk НЕЗАВИСИМО.
        # _last_world_pos инициализирован выше (перед try-блоком SpatialRegistry)
        _TELEGRAPH_COOLDOWN_MS = 30_000  # 30 сек между телеграфами
        _time_scale = 1  # Множитель скорости симуляции (1, 2, 6, 12)
        self._workbench.hud_time_scale = "▶ 1x"  # M-HUD: канал мини-окна time_scale
        # Маппинг npc_id → имя для телеграфа
        _npc_name_map: dict[str, str] = {}
        # C1-FIX: убран contextlib.suppress(Exception). Ошибки чтения конфигов логируем.
        try:
            import json

            _npc_dir = Path("config/npc/individuals")
            if _npc_dir.exists():
                for _f in _npc_dir.glob("*.json"):
                    _data = json.loads(_f.read_text(encoding="utf-8"))
                    _npc_name_map[_data.get("id", "")] = _data.get("name", "")
        except Exception as e:
            logger.error(f"[NPC_NAMES] Failed to load individuals config: {e}")
        import threading

        def _do_idle_tick():
            try:
                result = _gateway.idle_tick(campaign_folder, _last_world_pos[0], _last_world_pos[1])
                _idle_tick_result.clear()
                _idle_tick_result.append(result)
            except Exception as e:
                import traceback

                logger.debug(f"[IDLE_TICK] ERROR: {e}\n{traceback.format_exc()}")
            _idle_tick_running[0] = False

        def _do_skip_time(ticks: int):
            _idle_tick_running[0] = True
            _skip_time_active[0] = True
            try:
                result = _gateway.skip_time(campaign_folder, ticks)
                _idle_tick_result.clear()
                _idle_tick_result.append(result)
            except Exception as e:
                import traceback

                logger.debug(f"[SKIP_TIME] ERROR: {e}\n{traceback.format_exc()}")
            _idle_tick_running[0] = False
            _skip_time_active[0] = False
            _time_scale_indicator = 0

        logger.debug(f"[PIPELINE][INPUT] entering main loop, walls={len(walls)}, obstacles={len(obstacles)}")
        running = True
        _frame = 0
        while running:
            _frame += 1
            for event in pygame.event.get():
                if event.type == pygame.QUIT:
                    action_queue.stop()
                    try:
                        if "_gateway" in locals() and _gateway:
                            _gateway.save_scene_state(campaign_folder, scene_state)
                    except Exception as e:
                        logger.warning(f"[QUIT] Failed to save scene state: {e}")
                    return

                # Обработка диалога подтверждения выхода
                if getattr(self, "exit_prompt_active", False):
                    if event.type == pygame.KEYDOWN:
                        if event.key == pygame.K_y:
                            self.exit_prompt_active = False
                            self._do_end_game = True
                        elif event.key == pygame.K_n:
                            self.exit_prompt_active = False
                            # Защита от спама: даем 3 секунды, чтобы уйти от двери
                            self.exit_prompt_cooldown = pygame.time.get_ticks() + 3000
                            # Очищаем зажатые клавиши, чтобы игрок не продолжал бежать
                            if "held_keys" in locals():
                                held_keys.clear()
                    continue
                # UI Workbench (F12): оверлей поверх сцены, мир на паузе.
                # Активный Workbench ест ВСЕ события (окна + собственные
                # хоткеи), игровые ветки недостижимы — это и есть пауза ввода.
                if event.type == pygame.KEYDOWN and event.key == pygame.K_F12:
                    self._workbench.active = not self._workbench.active
                    if self._workbench.active:
                        self._workbench.enter()
                    else:
                        self._workbench.exit()
                    continue
                # R6 (CCH-15 P4): F10 — автономная симуляция (opt-in).
                if event.type == pygame.KEYDOWN and event.key == pygame.K_F10:
                    self._handle_f10_autonomous(campaign_folder)
                    continue
                # R6: подтверждение/отмена автономной симуляции в PENDING state.
                from autonomous_simulation_controller import AutonomousState

                if self._autonomous_sim.state == AutonomousState.PENDING:
                    if event.type == pygame.KEYDOWN:
                        if event.key == pygame.K_RETURN:
                            self._confirm_autonomous()
                            continue
                        elif event.key == pygame.K_ESCAPE:
                            self._cancel_autonomous()
                            continue
                # Workbench-окна: события едут в них ВСЕГДА (клики по окнам
                # в обычной игре тоже валидны); consumed=True гасит событие
                # для игровых веток. F12-режим дополнительно активен как
                # модальный перехват (всё в Workbench, в сцену — ничего).
                if self._workbench.active:
                    self._workbench.handle_event(event)
                    continue
                # №9: End-Screen — окна верстака не едят ввод терминального
                # экрана (единственный выход — ENTER)
                if not self.show_end_screen and self._workbench.handle_event_overlay(event):
                    continue
                elif event.type == pygame.KEYDOWN:
                    if event.key == pygame.K_RETURN and (pygame.key.get_mods() & pygame.KMOD_ALT):
                        # S3.16 (вердикт Мастера): Alt+Enter — полный экран,
                        # повторное нажатие возвращает оконный размер
                        pygame.display.toggle_fullscreen()
                    # FIX(диалог-выход): ESC при сфокусированном вводе закрывает
                    # ввод, а не паузу. Раньше PAUSE-ветка перехватывала ESC
                    # раньше TextInput — его собственный ESC-unfocus
                    # (text_input.py:305) был мёртвым кодом из игрового цикла.
                    elif event.key == pygame.K_ESCAPE and text_input.focused:
                        text_input.focused = False
                    elif event.key == get_key(load_keybinds(), "pause"):
                        action_queue.stop()
                        try:
                            if "_gateway" in locals() and _gateway:
                                _gateway.save_scene_state(campaign_folder, scene_state)
                        except Exception as e:
                            logger.warning(f"[PAUSE] Failed to save scene state: {e}")
                        running = False
                        return "PAUSE"
                    # Диалоговое окно ввода: Tab (дефолт) / настраивается в Управлении.
                    # Раньше TextInput вообще не имел клавиши (только клик мышью),
                    # а Tab был дублем журнала.
                    # FIX(toggle): было только открытие — повторный Tab тонул в
                    # TextInput._handle_keydown («прочие клавиши»), и диалог
                    # невозможно было закрыть. Честный toggle: буфер ввода не
                    # очищается — повторная фокусировка вернёт набранный текст.
                    elif event.key == get_key(load_keybinds(), "dialogue_open"):
                        # M5: Tab = toggle видимости полосы (даже с непустым
                        # текстом). Фокус следует за видимостью; буфер
                        # сохраняется — повторный Tab вернёт набранное.
                        text_input.visible = not text_input.visible
                        text_input.focused = text_input.visible
                        # Workbench: авто-открытие журнала на вкладке «Диалог»
                        # при фокусе ввода (решение: фокус = намерение беседовать);
                        # закрыл диалог Tab'ом — лента сворачивается (S3.16)
                        if text_input.focused:
                            self._workbench.open_journal_dialog_tab()
                        else:
                            self._workbench.collapse_journal()
                    # ADR-JOURNAL v2: журнал = JournalWindow (Workbench). Старый
                    # show_journal-рендер удалён (DOUBLE TRUTH). J = toggle окна.
                    elif not text_input.focused and event.key == get_key(load_keybinds(), "open_journal"):
                        self._workbench.toggle_journal()
                    # Phase 4 Investigation Board: B = toggle Доски.
                    # Операции доски вне тик-пайплайна (presentation-persistence,
                    # lock на campaign в store) — пауза мира не требуется.
                    elif not text_input.focused and event.key == get_key(load_keybinds(), "open_board"):
                        self._workbench.toggle_board()
                    # Phase 4: интеракции Доски (N/L/U/X) в обычном режиме —
                    # KEYDOWN вне F12 до handle_event не доходит (S290 smoke).
                    elif not text_input.focused and self._workbench.board_keydown(event):
                        pass  # событие съедено доской
                    # P8: Переключение панели инвентаря — через бинды
                    elif not text_input.focused and event.key == get_key(load_keybinds(), "toggle_inventory"):
                        self._workbench.toggle_inventory()
                    # TIME-SCALE (решение Мастера, Rimworld-style): 1/2/3/4 = 1x/2x/6x/12x.
                    # Мир мотается быстрее: время и потребности xN на бэкенде (Патчи 3а/3б).
                    elif (
                        event.key == get_key(load_keybinds(), "time_scale_1")
                        and not text_input.focused
                        and not _llm_ctrl.llm_paused  # COV-2/D61
                    ):
                        _time_scale = 1
                        self._workbench.hud_time_scale = "▶ 1x"
                        logger.info("[TIME_SCALE] 1x")
                    elif (
                        event.key == get_key(load_keybinds(), "time_scale_2")
                        and not text_input.focused
                        and not _llm_ctrl.llm_paused  # COV-2/D61
                    ):
                        _time_scale = 2
                        self._workbench.hud_time_scale = "▶▶ 2x"
                        logger.info("[TIME_SCALE] 2x")
                    elif (
                        event.key == get_key(load_keybinds(), "time_scale_6")
                        and not text_input.focused
                        and not _llm_ctrl.llm_paused  # COV-2/D61
                    ):
                        _time_scale = 6
                        self._workbench.hud_time_scale = "▶▶▶ 6x"
                        logger.info("[TIME_SCALE] 6x")
                    elif (
                        event.key == get_key(load_keybinds(), "time_scale_12")
                        and not text_input.focused
                        and not _llm_ctrl.llm_paused  # COV-2/D61
                    ):
                        _time_scale = 12
                        self._workbench.hud_time_scale = "▶▶▶▶ 12x"
                        logger.info("[TIME_SCALE] 12x")
                    elif not text_input.focused and (
                        event.key == get_key(load_keybinds(), "observations")
                        # Раскладочный алиас: физическая клавиша бинда на
                        # русской раскладке = Ё (pygame даёт BACKQUOTE, но
                        # unicode несёт букву — ловим оба представления)
                        or getattr(event, "unicode", "") in ("ё", "Ё")
                    ):
                        self._workbench.toggle_observations()
                    # TextInput обрабатывает всё кроме WASD (pass_through)
                    _handled = text_input.handle_event(event)
                    # RETURN обрабатывается отдельно — TextInput намеренно возвращает False
                    if (
                        event.key == pygame.K_RETURN
                        and not text_input.empty
                        and not self._workbench.board_input_active()
                    ):
                        # Игрок успел напечатать — отменяем telegraph
                        action_queue.cancel_telegraph()
                        # ADR-039: Сброс Resistance Medium после успешного ввода
                        text_input.exorcise()
                        logger.debug("[TELEGRAPH] cancelled — player acted first")

                        # Создаем сценическое событие для пузыря игрока (ТЗ 3 + Мастер тай)
                        from narrative_beat import (
                            BeatLifetime,
                            DeliveryType,
                            NarrativeBeat,
                            RecognitionLevel,
                        )

                        # Сохраняем текст для фильтрации эха от LLM
                        _last_player_input = text_input.text.strip()

                        player_beat = NarrativeBeat(
                            speaker=player_name,
                            text=text_input.text.strip(),
                            is_player=True,
                            delivery=DeliveryType.NORMAL,
                            recognition=RecognitionLevel.KNOWN_NAME,
                            is_active=True,
                            creation_tick=pygame.time.get_ticks(),
                        )
                        message_log.append(player_beat)
                        # Автофокус чата (M13/M10): игрок заговорил — журнал
                        # раскрыт на вкладке «Диалог».
                        self._workbench.open_journal_dialog_tab()
                        # B1.3-FIX: НЕ добавляем локально. Backend вернёт обновлённый
                        # journal в следующем world_snapshot.
                        # ADR-SPEECH: Облачко над головой игрока
                        self.player_speech_bubble = {
                            "text": text_input.text.strip(),
                            "tick": pygame.time.get_ticks(),
                        }

                        self._handle_text_input(
                            text_input.text.strip(),
                            scene_state,
                            focus,
                            walls,
                            obstacles,
                            move,
                            message_log,
                            scene_w,
                            scene_h,
                            action_queue,
                            campaign_folder,
                            player_name,
                            last_world_pos=_last_world_pos,
                        )
                        text_input.push_history(text_input.text.strip())
                        text_input.clear()  # Очищаем пузырь ввода после отправки
                    elif event.key in _WASD_MAP:
                        # WASD двигает персонажа только если чат не в фокусе
                        # C1: и не в фокусе инпут Доски (набор гипотезы)
                        if (
                            not text_input.focused
                            and not self.workbench_paused
                            and not self._workbench.board_input_active()
                        ):
                            held_keys.add(event.key)
                            move.target_npc_id = None
                            move.direction = None
                elif event.type == pygame.KEYUP:
                    # Обязательно передаем отпускание клавиш в TextInput,
                    # иначе инерция (зажатие стрелок/backspace) зависает навсегда
                    # C1: KEYUP инпута Доски — стоп физики повтора его клавиш
                    self._workbench.board_input_event(event)
                    text_input.handle_event(event)
                    # Сброс флага зажатия WASD для движения персонажа
                    held_keys.discard(event.key)
                elif event.type == pygame.TEXTINPUT:
                    # C1: кириллица инпута Доски идёт TEXTINPUT-событием —
                    # маршрут ДО WASD-фильтра чата (иначе «ф/ы/в» съедаются)
                    if self._workbench.board_input_event(event):
                        continue
                    # WASD при зажатии генерирует TEXTINPUT с буквой — фильтруем
                    # Фильтрация WASD в обеих раскладках (BUG-P1-11)
                    _WASD_CHARS = {"w", "a", "s", "d", "ц", "ф", "ы", "в"}
                    _skip = False
                    if held_keys and len(event.text) == 1:
                        if event.text.lower() in _WASD_CHARS:
                            _skip = True
                    if not _skip:
                        text_input.handle_event(event)
                elif event.type == pygame.TEXTEDITING:
                    if self._workbench.board_input_event(event):
                        continue
                    text_input.handle_event(event)
                elif event.type == pygame.MOUSEBUTTONDOWN:
                    # S128: Клик по вкладкам журнала (вернули из KEYDOWN-цепочки,
                    # где ветка была мертва: event.type в цепочке event.key всегда False)
                    if event.button in (4, 5) and self.show_journal:
                        # UX-J-01 (Тай): скролл внутри скролла — колесо над
                        # ховеренной записью журнала прокручивает её текст в
                        # собственном облачке (приоритет пузырю всегда —
                        # вердикт Тай №3); вне записей колесо поглощается
                        # без действия (внешний скролл списка — отдельный шаг)
                        self._analysis_renderer.scroll_journal_entry_at(event.pos, 1 if event.button == 5 else -1)
                    elif event.button == 1 and self.show_journal and self._journal_tab_rects:
                        _mx, _my = event.pos
                        _tab_hit = False
                        for _tab_id, _rect in self._journal_tab_rects:
                            if _rect.collidepoint(_mx, _my):
                                self._journal_active_tab = _tab_id
                                _tab_hit = True
                                break
                        if _tab_hit:
                            continue  # клик съеден вкладкой — не проваливать в клик по NPC
                    # №1: пауза (Доска/F12) — клики мимо окон верстака
                    # не выбирают NPC и не двигают игрока
                    clicked_npc = (
                        None
                        if self.workbench_paused
                        else self._handle_click(
                            event.pos,
                            scene_state,
                            focus,
                            walls,
                            resolver=_resolver if "_resolver" in dir() else None,
                            world_ctx=_world_ctx if "_world_ctx" in dir() else None,
                            location_id=location_id if "location_id" in dir() else "unknown",
                        )
                    )
                    if clicked_npc:
                        move.target_npc_id = clicked_npc
                        move.direction = None
                        text_input.clear()
                        # Спринт 30: Запрет локальной симуляции. Путь ищет бэкенд.
                        # Фронтенд только фиксирует цель, локальный pathfinding удален.
                        system_log.append(t("ui:going_to").format(npc=clicked_npc))
                elif event.type == pygame.VIDEORESIZE:
                    self.screen = pygame.display.set_mode((event.w, event.h), pygame.RESIZABLE)
                    self.renderer = SceneRenderer(self.screen)

            # === Перемещение ===
            dt = self.clock.get_time() / 1000.0
            move.cooldown -= dt
            # Обновление физики инерционного повтора курсора в TextInput
            # M20: входящий direct-ответ NPC открывает полосу ввода
            if getattr(self, "dialog_input_requested", False):
                self.dialog_input_requested = False
                text_input.visible = True
                text_input.focused = True
            text_input.update(dt)
            self._workbench.board_input_update(dt)
            _moved = False

            if move.cooldown <= 0:
                # Спринт 31: Elastic Time. Движение — это Intent, подтвержденный бэкендом.
                npc_positions = scene_state.get("npc_positions", {})
                px, py = _player_xy(scene_state)

                # MVP Mini-game: Триггер выхода СТРОГО из таверны
                _now_ms = pygame.time.get_ticks()
                _cur_loc = scene_state.get("current_location", "") or scene_state.get("location_id", "")
                if (
                    _cur_loc == "tavern"
                    and py >= 21.0
                    and not self.show_end_screen
                    and not getattr(self, "exit_prompt_active", False)
                    and not getattr(self, "_do_end_game", False)
                    and _now_ms > getattr(self, "exit_prompt_cooldown", 0)
                ):
                    self.exit_prompt_active = True
                    # Принудительно останавливаем игрока при появлении окна
                    if "held_keys" in locals():
                        held_keys.clear()

                if getattr(self, "_do_end_game", False) and not self.show_end_screen:
                    self._do_end_game = False
                    try:
                        # Сначала финализируем кампанию (сохраняем diff), потом читаем экран
                        if hasattr(_gateway, "finalize_campaign"):
                            _gateway.finalize_campaign(campaign_folder)
                        self.end_screen_data = _gateway.get_end_screen(campaign_folder)
                    except Exception as _mvp_err:
                        print(f"[MVP] popup failed: {_mvp_err}")
                        self.end_screen_data = {"error": str(_mvp_err)}
                        system_log.append(f"[END_SCREEN] API Error: {_mvp_err}")
                    self.show_end_screen = True
                    # ТЕРМИНАЛЬНО: мир остановлен навсегда (finalize свершился).
                    # Основной цикл run() не продолжается — только меню/выход.
                    _es_result = self._end_screen_terminal_loop()
                    return "MENU" if _es_result == "MENU" else None

                # M20: направление автохода (None = нет); вычисляется в ветке
                # target ниже, потребляется в ветке физики. Объявлено до
                # if/elif-цепочки (Pylance flow-analysis).
                _auto_dir = None

                # M20: автоход = локальная физика (WASD-паритет, вердикт Мастера).
                # Текстовая команда «подойти к X» умирает: она требовала LLM-тур,
                # молча терялась и раскрывала имя через NEW-8 (нарушение M17).
                # target_npc_id теперь живёт до прибытия (радиус 2.0).
                if move.target_npc_id and move.target_npc_id in npc_positions:
                    _tgt_lp = npc_positions[move.target_npc_id].get("local_position") or {}
                    _tdx = _tgt_lp.get("x", 0.0) - px
                    _tdy = _tgt_lp.get("y", 0.0) - py
                    _tdist = math.hypot(_tdx, _tdy)
                    if _tdist <= 2.0:
                        # Прибытие: NPC обращает внимание — диалог начинается
                        move.target_npc_id = None
                        text_input.visible = True
                        text_input.focused = True
                        self._workbench.open_journal_dialog_tab()
                    elif _tdist > 0.001:
                        _auto_dir = (_tdx / _tdist, _tdy / _tdist)

                # WASD: транслируем вектор в семантическую команду (SemanticBridge на бэкенде)
                # M20 FIX: else был взаимоисключающим с target-веткой — физика
                # не выполнялась, пока есть цель (замкнутый круг). Блок должен
                # выполняться КАЖДЫЙ кадр: сначала auto-walk, потом WASD.
                # TODO(M19-рефактор): убрать if True ре-индентом на этапе скролла.
                if True:
                    dx, dy = 0.0, 0.0
                    if _auto_dir is not None:
                        dx, dy = _auto_dir
                    else:
                        # WASD-направления читаются как ЭКРАННЫЕ («влево» = влево
                        # на экране, вердикт Мастера 2027-01-02) и переводятся в
                        # мировые оси одним преобразованием проекции.
                        _sx_dir, _sy_dir = 0.0, 0.0
                        for key in held_keys:
                            if key in _WASD_MAP:
                                kx, ky = _WASD_MAP[key]
                                _sx_dir += kx
                                _sy_dir += ky
                        if _sx_dir != 0.0 or _sy_dir != 0.0:
                            dx, dy = screen_dir_to_world(_sx_dir, _sy_dir)
                    self.player_walking = False  # флаг анимации шага (сброс до проверки)
                    if dx != 0 or dy != 0:
                        self.player_walking = True
                        # Нормализация вектора (устранение бага диагонального ускорения)
                        length = math.hypot(dx, dy)
                        if length > 0:
                            dx /= length
                            dy /= length

                        move.facing_angle = math.atan2(dy, dx)
                        move.facing_mode = "VELOCITY"

                        # Физика: скольжение вдоль стен через Push-out Resolution
                        speed = 8.0 * dt

                        # S81-ФИКС: Координатная истина — движение в МИРОВЫХ координатах
                        # walls/obstacles из SpatialDataLoader уже мировые.
                        # Конвертируем локальную позицию в мировую, двигаем, коллизии в мировых,
                        # конвертируем обратно в локальную для хранения.
                        _world_px, _world_py = px, py  # default: local = world
                        if _world_ctx is not None:
                            _world_px, _world_py = _resolver.local_to_world(px, py, location_id)

                        pred_wx = _world_px + dx * speed
                        pred_wy = _world_py + dy * speed

                        # Коллизии в мировых координатах
                        pred_wx, pred_wy = _resolve_player_collisions(pred_wx, pred_wy, walls, obstacles)

                        # S82: Обновляем мировые координаты для Spatial Oracle
                        _last_world_pos[0] = pred_wx
                        _last_world_pos[1] = pred_wy

                        # Конвертируем обратно в локальные для хранения
                        if _world_ctx is not None:
                            pred_lx, pred_ly = _resolver.world_to_local(pred_wx, pred_wy, location_id)
                        else:
                            pred_lx, pred_ly = pred_wx, pred_wy

                        _set_player_xy(scene_state, pred_lx, pred_ly)

                        _DIR_MAP = {
                            (0, -1): t("dir:north"),
                            (0, 1): t("dir:south"),
                            (-1, 0): t("dir:west"),
                            (1, 0): t("dir:east"),
                            (-1, -1): t("dir:northwest"),
                            (1, -1): t("dir:northeast"),
                            (-1, 1): t("dir:southwest"),
                            (1, 1): t("dir:southeast"),
                        }
                        _dir_name = _DIR_MAP.get((int(dx), int(dy)))
                        # WASD — локальная физика игрока. DM не вызывается.
                        # Бэкенд узнаёт о позиции игрока при следующем диалоге/действии.
                        # M20: target_npc_id НЕ сбрасываем — им управляют
                        # клик (установка), прибытие (2.0) и WASD-перебивание (916).

                        move.direction = None
                    move.cooldown = _MOVE_INTERVAL
                    # Накопительное время: 10 сек за каждый полный метр (а не за микро-шаг 0.3)
                    move.walk_distance_accumulated += 0.3  # step_size
                    meters_walked = int(move.walk_distance_accumulated)
                    if meters_walked > 0:
                        # B1.1-FIX: frontend НЕ конструирует время.
                        # Absolute time authority = backend (Устав §3).
                        # Раньше: self.game_time_seconds += ... → dual truth.
                        # Теперь: только backend продвигает время (через advance_game_time).
                        # Frontend отображает значение из world_snapshot.
                        pass  # время обновится из world_snapshot при следующем sync
                        move.walk_distance_accumulated -= meters_walked

            # === Idle tick: применяем результат прошлого idle_tick если готов ===
            _now = pygame.time.get_ticks()
            _tick_data = {}
            _new_positions = {}
            _ws = None
            if _idle_tick_result:
                _tick_data = _idle_tick_result.pop()

                # Обработка результата skip_time (Time Skip)
                if _tick_data.get("stop_reason") or _tick_data.get("ticks_skipped"):
                    _ws_skip = _tick_data.get("world_snapshot")
                    if _ws_skip:
                        _ws_gts = _ws_skip.get("game_time_seconds")
                        if _ws_gts and _ws_gts > 0:
                            self.game_time_seconds = _ws_gts
                            scene_state["game_time_seconds"] = _ws_gts
                            logger.info(f"[SKIP_TIME] time updated to {format_world_date(_ws_gts)}")
                        _skip_positions = _ws_skip.get("npc_positions", {})
                        if _skip_positions:
                            import copy

                            for npc_id, new_data in _skip_positions.items():
                                scene_state.setdefault("npc_positions", {})[npc_id] = copy.deepcopy(new_data)
                    continue  # Пропускаем стандартную обработку idle_tick

                # Канонический источник: world_snapshot.npc_positions (Устав §3, фаза 9)
                _ws = _tick_data.get("world_snapshot")
                if _ws and "npc_positions" in _ws:
                    _new_positions = _ws["npc_positions"]
                else:
                    # Fallback на deprecated поле для совместимости
                    _new_positions = _tick_data.get("npc_positions", {})

                # ADR-O-313: Извлечение реплик NPC для Speech Bubbles (idle_tick)
                if _ws and isinstance(_ws, dict):
                    _narratives = _ws.get("perceived_narratives", [])
                    logger.debug(
                        f"[TRACE][IDLE_WS] perceived_narratives_count={len(_narratives) if _narratives else 0}"
                    )
                    if _narratives:
                        for _narr in _narratives:
                            _spk_id = _narr.get("speaker_id", "")
                            _dlg_text = _narr.get("visible_text", "")
                            if _spk_id and _dlg_text:
                                _existing = self.npc_speech_bubbles.get(_spk_id)
                                if not _existing or _existing.get("text") != _dlg_text:
                                    self.npc_speech_bubbles[_spk_id] = {
                                        "text": _dlg_text,
                                        "tick": pygame.time.get_ticks(),
                                        "auditory_clarity": _narr.get("auditory_clarity", 1.0),
                                        "delivery_type": _narr.get("delivery_type", "NORMAL"),
                                        "attention_weight": _narr.get("attention_weight", 0.0),
                                    }
                                    logger.info(
                                        f"[BUBBLE_INJECT] speaker={_spk_id} clarity={_narr.get('auditory_clarity', 1.0):.1f} text={_dlg_text[:30]}..."
                                    )

                # LC-IMPL-2 (§15): телеграф Ступени А — событие мира
                # доезжает до клиента. Канал events = {cause, target, value}
                # (LC-01 / ADR-O-421); строго read-only (§15.4-8). Событие
                # уже произошло в симуляции; проекция — наблюдаемая суть.
                # UI-индикатор (церемония Б) — отдельная задача LC-IMPL-3.
                # C3-A2: Извлечение NPC обращений (NPC_ADDRESSES_PLAYER delivery)
                _addressing = _tick_data.get("npc_addressing") or []
                if _addressing:
                    for _addr in _addressing:
                        _addr_npc = _addr.get("npc_id", "")
                        _addr_eid = _addr.get("event_id", "")
                        if _addr_npc and _addr_eid:
                            _addr_formed = _addr.get("intent_formed_at")
                            _skip_add = False

                            # C3-A2-UI-2: Stale re-delivery guard — если для этого
                            # NPC уже есть событие с более новым intent_formed_at,
                            # текущее устарело (intent уже изменился повторно).
                            # Не добавляем, но ACK отправляем (чтобы очередь доставки
                            # не пересылала повторно). Производитель (commit_phase:121)
                            # гарантирует: каждое событие = одна смена intent, строго
                            # возрастающий intent_formed_at на NPC.
                            if _addr_formed is not None:
                                _has_newer = any(
                                    _ex.get("npc_id") == _addr_npc
                                    and _ex.get("intent_formed_at") is not None
                                    and _ex.get("intent_formed_at") > _addr_formed
                                    for _ex in self.npc_addressing_indicators.values()
                                )
                                if _has_newer:
                                    _skip_add = True
                                    logger.info(
                                        f"[C3_UI2] stale re-delivery dropped: npc={_addr_npc} event={_addr_eid}"
                                    )

                            if not _skip_add:
                                # C3-A2-UI-2: Intent change detection — удалить
                                # события того же NPC с более старым intent_formed_at
                                # (intent сменился → старое обращение устарело).
                                # События без intent_formed_at НЕ трогаем (неизвестная
                                # актуальность — сохраняем, см. тест #8).
                                if _addr_formed is not None:
                                    _to_remove = [
                                        _old_eid
                                        for _old_eid, _ex in self.npc_addressing_indicators.items()
                                        if _ex.get("npc_id") == _addr_npc
                                        and _old_eid != _addr_eid
                                        and _ex.get("intent_formed_at") is not None
                                        and _ex.get("intent_formed_at") < _addr_formed
                                    ]
                                    for _old_eid in _to_remove:
                                        del self.npc_addressing_indicators[_old_eid]
                                        logger.info(
                                            f"[C3_UI2] stale addressing removed: "
                                            f"npc={_addr_npc} old_event={_old_eid} "
                                            f"new_event={_addr_eid}"
                                        )
                                # C3-A2-ACK: сохраняем до ACK (контракт #9)
                                if _addr_eid not in self.npc_addressing_indicators:
                                    self.npc_addressing_indicators[_addr_eid] = _addr
                                    logger.info(
                                        f"[C3_DELIVERY] addressing received: "
                                        f"npc={_addr_npc} event={_addr_eid} "
                                        f"intent={_addr.get('intent', '')}"
                                    )

                            # C3-A2-ACK: подтверждение получения (не реакция игрока).
                            # Всегда выполняется — даже для stale re-delivery, чтобы
                            # очередь доставки не пересылала повторно.
                            try:
                                _gateway.ack_addressing(campaign_folder, _addr_eid)
                            except Exception as _ack_err:
                                logger.warning(f"[C3_ACK] failed for event={_addr_eid}: {_ack_err}")

                _idle_events = _tick_data.get("events") or []
                if _idle_events:
                    for _evt in _idle_events:
                        _cause = _evt.get("cause", "unknown")
                        _target = _evt.get("target", "unknown")
                        _value = _evt.get("value", "")
                        _target_name = _npc_name_map.get(_target, _target)
                        logger.info(f"[TELEGRAPH] cause={_cause} target={_target_name} value={_value}")
            if _new_positions:
                import copy

                for npc_id, new_data in _new_positions.items():
                    # ADR-019: Frontend — авторитет визуальной позиции игрока.
                    # idle-снапшот собирается до FE-push → позиция игрока в нём
                    # устаревшая на 1 цикл; перезапись давала «магнит» (откат
                    # игрока каждый тик). Позиция player живёт только в FE +
                    # санкционированном push (routes:1246 whitelist).
                    if npc_id == "player":
                        continue
                    # ADR-0014: Атомарная замена вместо shallow merge.
                    # Shallow merge убивал движение: если бэкенд не присылал local_position,
                    # старые координаты оставались навсегда, и рендерер рисовал призраков.
                    scene_state.setdefault("npc_positions", {})[npc_id] = copy.deepcopy(new_data)
                # FIX-RC2-FE: снапшот — полное множество NPC сцены. Без удаления
                # отсутствующих ушедшие в другую локацию оставались на рендере вечно.
                _fe_positions = scene_state.setdefault("npc_positions", {})
                for _stale_id in list(_fe_positions.keys()):
                    # MAGNET-FIX: player отсутствует в idle-снапшоте по
                    # контракту (бэкенд отдаёт npc_positions без player —
                    # доказано merged-логами всех сессий). Deletion стирал
                    # запись каждый тик → _player_xy падал в fallback
                    # (5.0,5.0) → «телепорт к стойке» + «магнит» при ходьбе.
                    # Позиция player живёт только в FE + push (routes:1246).
                    if _stale_id == "player":
                        continue
                    if _stale_id not in _new_positions:
                        del _fe_positions[_stale_id]
                    # TASK 2: Visual Revision Counter — логируем только если координаты реально изменились
                    _old_lp = scene_state.get("npc_positions", {}).get(npc_id, {}).get("local_position", {})
                    _new_lp = new_data.get("local_position", {})
                    if _old_lp != _new_lp:
                        logger.debug(f"[FRAME_RENDER] npc={npc_id} new_xy=({_new_lp.get('x')}, {_new_lp.get('y')})")

            if _new_positions:
                logger.info(f"[IDLE_TICK] merged: {list(_new_positions.keys())}")

            # Синхронизация player_position и environment из world_snapshot
            if _ws:
                # ADR-019: Frontend — авторитет визуальной позиции игрока.
                # Не перезаписываем локальную позицию из world_snapshot при idle_tick,
                # иначе мгновенная телепортация на старые координаты бэкенда убьет плавность.
                # _pp = _ws.get("player_position")
                # if _pp and len(_pp) == 2:
                #     _set_player_xy(scene_state, float(_pp[0]), float(_pp[1]))
                # ЗАКОН: Фронтенд НЕ конструирует время. Absolute time authority = backend.
                _ws_gts = _ws.get("game_time_seconds")
                if _ws_gts is not None and _ws_gts > 0:
                    scene_state["game_time_seconds"] = _ws_gts
                    self.game_time_seconds = _ws_gts
                # ADR-019 FIX: Синхронизация tick для traversal интерполяции.
                # Без этого _resolve_visual_xy всегда видит progress=0 → NPC стоят.
                _ws_tick = _ws.get("tick")
                logger.debug(f"[TICK_SYNC] idle_ws.tick={_ws_tick} scene_tick_before={scene_state.get('tick')}")
                if _ws_tick is not None:
                    scene_state["tick"] = _ws_tick

                # ADR-035: Извлечение феноменологической проекции аватара (Визуальное искажение)
                if "avatar_state" in _ws:
                    scene_state["avatar_state"] = _ws["avatar_state"]

                # Занятость кроватей: каждый снапшот несёт полную карту, поэтому
                # перезаписываем целиком (иначе подпись пережила бы пробуждение).
                scene_state["bed_occupancy"] = dict(_ws.get("bed_occupancy") or {})

                if "player_perception" in _ws:
                    scene_state["player_perception"] = _ws["player_perception"]

                if "player_body_topology" in _ws:
                    scene_state["player_body_topology"] = _ws["player_body_topology"]
                if "embodied_status" in _ws:
                    scene_state["embodied_status"] = _ws["embodied_status"]
                if "visual_dto" in _ws:
                    scene_state["visual_dto"] = _ws["visual_dto"]
                if "audible_dto" in _ws:
                    scene_state["audible_dto"] = _ws["audible_dto"]

                # ADR-O-313: Извлечение реплик NPC для Speech Bubbles (idle_tick)
                _narratives = _ws.get("perceived_narratives", [])
                if _narratives:
                    for _narr in _narratives:
                        _spk_id = _narr.get("speaker_id", "")
                        _dlg_text = _narr.get("visible_text", "")
                        if _spk_id and _dlg_text:
                            _existing = self.npc_speech_bubbles.get(_spk_id)
                            if not _existing or _existing.get("text") != _dlg_text:
                                self.npc_speech_bubbles[_spk_id] = {
                                    "text": _dlg_text,
                                    "tick": pygame.time.get_ticks(),
                                    "auditory_clarity": _narr.get("auditory_clarity", 1.0),
                                    "delivery_type": _narr.get("delivery_type", "NORMAL"),
                                }
                # B1.3-FIX: синхронизируем journal из backend (строгая обработка, без спама логов)
                if "dialog_journal" in _ws:
                    self._sync_dialog_journal(_ws["dialog_journal"])
                else:
                    logger.debug("[GAME_SCREEN] dialog_journal missing in world_snapshot (idle_ws)")
                # time_of_day — только визуальный срез для рендера, не источник истины
                _ws_tod = _ws.get("time_of_day")
                if _ws_tod:
                    scene_state.setdefault("environment", {})["time_of_day"] = _ws_tod
                _ws_weather = _ws.get("weather")
                if _ws_weather:
                    scene_state.setdefault("environment", {})["weather"] = _ws_weather

            # Pressure-driven: если idle_tick принёс proactive события → запускаем телеграф
            _events = _tick_data.get("events") or [] if _tick_data else []
            # Фильтруем только proactive (не life_engine позиционные)
            # CRASH-FIX: significant_events приходит из TickMutation.npc_deltas
            # (List[StateDeltas], legacy-проекция game_loop "events") — не dict.
            # Фронт не знает StateDeltas (DTO-граница §2.3); dict-фильтр
            # отсекает чужие объекты. S328: backend не должен
            # проектировать внутренние дельты в фронт-канал вообще (Rule 11).
            _proactive_events = [e for e in _events if isinstance(e, dict) and e.get("cause") == "idle_pressure"]
            _now_ms = pygame.time.get_ticks()
            if (
                _proactive_events
                and action_queue.pending_count() == 0
                and (_now_ms - _last_telegraph_ms >= _TELEGRAPH_COOLDOWN_MS)
            ):
                # Берём самое приоритетное событие
                _ev = _proactive_events[0]
                _npc_name = ""
                _npc_id = _ev.get("target", "")
                # DEF-KNOW (RM-UI): игроку — display_name (книга имён),
                # настоящее имя мира — последний фолбэк.
                _npc_data = scene_state.get("npc_positions", {}).get(_npc_id, {})
                _npc_name = _npc_data.get("display_name") or _npc_name_map.get(_npc_id, "") or _npc_id
                _last_telegraph_ms = _now_ms
                _ev_desc = _ev.get("value", "")
                # Человекочитаемый текст для DM (без технических деталей)
                _intent_map = {
                    "observe": t("intent:observe"),
                    "talk": t("intent:talk"),
                    "warn": t("intent:warn"),
                    "report": t("intent:report"),
                    "trade": t("intent:trade"),
                    "help": t("intent:help"),
                    "flee": t("intent:flee"),
                }
                _readable = _intent_map.get(_ev_desc, t("intent:default"))
                _telegraph_text = f"{_npc_name} {_readable}"
                _px, _py = _player_xy(scene_state)
                action_queue.submit_telegraph(
                    campaign_folder,
                    player_name,
                    _px,
                    _py,
                    world_x=_last_world_pos[0],
                    world_y=_last_world_pos[1],
                    action_text=_telegraph_text,
                )
                logger.debug(f"[TELEGRAPH] event-driven: {_telegraph_text}")

            # 4.0б (вердикт Мастера): фиксированный интервал 500 мс; при открытом диалоговом вводе — глобальный слоу-мо (UX-DLG-BULLET-TIME, S467)
            _now = pygame.time.get_ticks()
            # TAB Dialogue Focus: режим внимания, НЕ режим симуляции. Базовый
            # 4.0б Вариант А (вердикт Мастера): календарная скорость мира не
            # зависит от расстояния — фиксированный интервал 500 мс во всех
            # режимах; расстояние до NPC влияет только на детализацию симуляции
            # в бэкенде, не на pacing вызовов idle_tick. Ядро, тики, RNG и их
            # последовательность не тронуты (ADR-O-344/§14): FE лишь чаще вызывает
            # idle_tick — реплей-детерминизм инвариантен pacing'у.
            # time_scale — канал до бэкенда (10*ts игр.сек за тик), интервал не
            # меняет: NEAR и раньше клампился floor'ом 500 при любом ts. Скорость
            # календаря = 10*ts/0.5 = 20*ts игр.сек/сек — одинакова NEAR/MID/FAR
            # при любом ts. Вариант Б (кратный тик) — отложен в реестр техдолга.
            _tick_interval = 500
            # UX-DLG-BULLET-TIME (S467, вердикт Мастера): при открытом вводе
            # диалога мир не стоит, а идёт глобальным слоу-мо — тики реже,
            # игровое время за тик прежнее, время едино для всего мира.
            if text_input.visible:
                _tick_interval = 500 * DIALOGUE_BULLET_TIME_DIVISOR
            # Запускаем новый idle_tick если пора и предыдущий завершён
            if _now - _last_idle_tick >= _tick_interval and not _idle_tick_running[0]:
                # B1.4-FIX: убран contextlib.suppress(Exception), который маскировал
                # AttributeError в HttpGameGateway (нет _bridge атрибута).
                # Теперь: явная проверка типа gateway и вызов через интерфейс.
                # TIME-SCALE: канал до бэкенда — сцена несёт множитель каждый тик
                scene_state["time_scale"] = _time_scale
                try:
                    _gateway.save_scene_state(campaign_folder, scene_state)
                except Exception as e:
                    logger.warning(f"[GAME_SCREEN] save_scene_state failed: {e}")
                if (
                    not _skip_time_active[0]
                    and not self.workbench_paused
                    and not _llm_ctrl.llm_paused  # COV-2/D61: мир стоит
                ):
                    _idle_tick_running[0] = True
                    _last_idle_tick = _now
                    logger.info(f"[IDLE_TICK] fired at {_now}ms")
                    threading.Thread(target=_do_idle_tick, daemon=True).start()
                else:
                    # TICK-GATE (RM): мир стоит, хотя пора тикать, —
                    # свидетелем фиксируем, какой стоп-кран держит.
                    # Не чаще раза в 5 сек (лог не захламляем).
                    _gate_last = getattr(self, "_last_gate_log_ms", 0)
                    if _now - _gate_last >= 5000:
                        self._last_gate_log_ms = _now
                        logger.warning(
                            "[TICK-GATE] idle tick blocked: skip_time=%s workbench_paused=%s llm_paused=%s input_visible=%s input_focused=%s overdue_ms=%d",
                            _skip_time_active[0],
                            self.workbench_paused,
                            _llm_ctrl.llm_paused,
                            text_input.visible,
                            text_input.focused,
                            _now - _last_idle_tick,
                        )
            elif _now - _last_idle_tick >= _tick_interval and _idle_tick_running[0] and _now - _last_idle_tick > 30000:
                # TICK-GATE (RM): запрос тика в полёте дольше 30 сек —
                # вероятное зависание HTTP без таймаута (типичная причина
                # «мир стоит навсегда» без единой ошибки в логах).
                _gate_last = getattr(self, "_last_gate_log_ms", 0)
                if _now - _gate_last >= 5000:
                    self._last_gate_log_ms = _now
                    logger.warning(
                        "[TICK-GATE] idle tick in flight >30s (possible hang): overdue_ms=%d",
                        _now - _last_idle_tick,
                    )

            # === COV-2/D61: модалка LLM-отказа (поглощает кадр) ===
            if _llm_ctrl.modal_state is not None:
                if _llm_ctrl.modal_state == "RESTARTING":
                    _llm_ctrl.poll_restart()
                # Модалка владеет кадром: дренаж событий; QUIT не глотаем
                _d61_quit = False
                for _d61_ev in pygame.event.get():
                    if _d61_ev.type == pygame.QUIT:
                        _d61_quit = True
                        break
                if _d61_quit:
                    _d61_act = "exit"
                else:
                    _d61_act = draw_outage_modal(self.screen, _llm_ctrl, None)
                if _d61_act == "restart":
                    _llm_ctrl.begin_restart()
                elif _d61_act == "resume":
                    logger.info(
                        f"[RESUME] Before: location_id={location_id}, scene_state.location_id={scene_state.get('location_id', 'NONE')}"
                    )
                    _resume_player_xy = scene_state.get("player_xy") or scene_state.get("player_position")
                    logger.info(f"[RESUME] player_xy={_resume_player_xy}")
                    _llm_ctrl.confirm_resume()
                    logger.info(f"[RESUME] After confirm_resume, location_id={location_id}")
                elif _d61_act == "exit":
                    _llm_ctrl.stop()
                    action_queue.stop()
                    try:
                        if "_gateway" in locals() and _gateway:
                            _gateway.save_scene_state(campaign_folder, scene_state)
                    except Exception as e:
                        logger.warning(f"[D61] Failed to save scene state: {e}")
                    running = False
                    return "PAUSE"
                pygame.display.flip()
                self.clock.tick(30)  # темп кадра модалки (общий clock)
                continue
            # === Poll backend responses ===
            result = action_queue.poll()
            if result is not None:
                if result.error:
                    system_log.append(f"[Ошибка] {result.error}")
                else:
                    # Обновляем время из ответа backend
                    _gts = result.response.game_time_seconds
                    # Защита от tuple (существующий баг сериализации)
                    if isinstance(_gts, tuple):
                        _gts = _gts[0] if _gts else 0
                    if isinstance(_gts, (int, float)) and _gts > 0:
                        self.game_time_seconds = _gts
                    # Пауза idle tick: NPC не двигаются пока игрок читает ответ
                    _last_idle_tick = pygame.time.get_ticks() + 200
                    from narrative_beat import (
                        BeatLifetime,
                        DeliveryType,
                        NarrativeBeat,
                        RecognitionLevel,
                    )

                    resp = result.response.dm_response
                    # TASK 1: Force Merge — применяем snapshot из player action немедленно (ADR-0014)
                    _action_ws = None
                    if hasattr(result.response, "world_snapshot") and result.response.world_snapshot:
                        _action_ws = result.response.world_snapshot
                    elif isinstance(result.response, dict) and result.response.get("world_snapshot"):
                        _action_ws = result.response.get("world_snapshot")

                    # Шаг C (UX-FB): фидбек промаха — бэкенд подтвердил, атака не достигла цели
                    if isinstance(result.response, dict):
                        _combat_fb = result.response.get("combat_feedback")
                    else:
                        _combat_fb = result.response.combat_feedback
                    if isinstance(_combat_fb, dict):
                        for _fb_npc, _fb in _combat_fb.items():
                            if isinstance(_fb, dict) and _fb.get("miss"):
                                _fb_name = _fb.get("target_name") or _fb_npc
                                self.player_speech_bubble = {
                                    "text": f"{_fb_name} вне досягаемости ({_fb.get('distance', 0.0):.1f} м)",
                                    "tick": pygame.time.get_ticks(),
                                }

                    # Диагностика: что реально пришло в ответе?
                    if isinstance(result.response, dict):
                        logger.debug(
                            f"[TRACE][ACTION_RESP] has_ws={bool(_action_ws)} ws_type={type(_action_ws).__name__} top_keys={list(result.response.keys())[:5]}"
                        )
                    else:
                        logger.debug(
                            f"[TRACE][ACTION_RESP] resp_type={type(result.response).__name__} has_ws={bool(_action_ws)}"
                        )

                    # S82: Spatial Oracle reconciliation.
                    # Backend подтверждает actual_chunk. Если отличается — обновляем location_id.
                    # Backend НИКОГДА не перемещает игрока. Только обновляет simulation scope.
                    _confirmed_loc = getattr(result.response, "confirmed_location_id", None)
                    if _confirmed_loc is None and isinstance(result.response, dict):
                        _confirmed_loc = result.response.get("confirmed_location_id")
                    if _confirmed_loc and _confirmed_loc != location_id:
                        logger.info(f"[SPATIAL_RECONCILE] location_id corrected: {location_id} → {_confirmed_loc}")
                        location_id = _confirmed_loc
                        scene_state["location_id"] = _confirmed_loc
                        logger.info(
                            f"[WORLD_CTX] RECONCILE location_id={location_id} walls={len(walls)} obstacles={len(obstacles)} scene=({scene_w},{scene_h})"
                        )
                        # BUG-P2-09/P2-10: Очистка устаревших позиций и облачков при смене локации
                        self.npc_speech_bubbles.clear()
                        if hasattr(self.renderer, "_prev_npc_positions"):
                            self.renderer._prev_npc_positions.clear()
                        # S82.1: Пересчитываем local_position с новым origin.
                        # Без этого local_position остаётся вычисленным от старого origin,
                        # и на следующем кадре local_to_world даст неверный world_position.
                        if _world_ctx is not None and _last_world_pos[0] is not None and _last_world_pos[1] is not None:
                            new_lx, new_ly = _resolver.world_to_local(
                                _last_world_pos[0], _last_world_pos[1], _confirmed_loc
                            )
                            _set_player_xy(scene_state, new_lx, new_ly)
                            logger.info(
                                f"[SPATIAL_RECONCILE] local_position recalculated: "
                                f"world=({_last_world_pos[0]:.2f},{_last_world_pos[1]:.2f}) "
                                f"→ local=({new_lx:.2f},{new_ly:.2f}) via origin({_confirmed_loc})"
                            )
                        else:
                            logger.warning(
                                f"[SPATIAL_RECONCILE] SKIPPED: world_ctx={_world_ctx is not None}, "
                                f"last_world_pos={_last_world_pos}, confirmed_loc={_confirmed_loc!r}"
                            )

                    # NPC_SPEECH_SILENCE ROOT FIX: perceived_narratives обрабатываются
                    # БЕЗ зависимости от npc_positions. Прежний код был внутри
                    # `if "npc_positions" in _action_ws:` — если world_snapshot не содержал
                    # npc_positions (что бывает при определённых условиях), весь блок
                    # пропускался, включая speech bubbles. Теперь narratives обрабатываются
                    # всегда, когда есть _action_ws.
                    if _action_ws and isinstance(_action_ws, dict):
                        # ADR-O-313: Извлечение реплик NPC для Speech Bubbles (action_tick)
                        _narratives = _action_ws.get("perceived_narratives", [])
                        logger.info(f"[DIAG-NARRATIVES] count={len(_narratives)}")
                        for _n in _narratives[:3]:
                            logger.info(
                                f"  [DIAG-NARRATIVES] speaker={_n.get('speaker_id')} text={str(_n.get('visible_text', ''))[:50]}"
                            )
                        if _narratives:
                            for _narr in _narratives:
                                _spk_id = _narr.get("speaker_id", "")
                                _dlg_text = _narr.get("visible_text", "")
                                if _spk_id and _dlg_text:
                                    _existing = self.npc_speech_bubbles.get(_spk_id)
                                    if not _existing or _existing.get("text") != _dlg_text:
                                        self.npc_speech_bubbles[_spk_id] = {
                                            "text": _dlg_text,
                                            "tick": pygame.time.get_ticks(),
                                            "auditory_clarity": _narr.get("auditory_clarity", 1.0),
                                            "delivery_type": _narr.get("delivery_type", "NORMAL"),
                                            "attention_weight": _narr.get("attention_weight", 0.0),
                                        }

                    if _action_ws and isinstance(_action_ws, dict) and "npc_positions" in _action_ws:
                        import copy

                        _lusya_data = _action_ws["npc_positions"].get("maid_lusya", {})
                        logger.debug(
                            f"[DIAG_MERGE] maid_lusya local_pos={_lusya_data.get('local_position')} vel={_lusya_data.get('velocity')}"
                        )
                        for npc_id, new_data in _action_ws["npc_positions"].items():
                            # ADR-092: Каузальная труба движения. Если NPC в транзите,
                            # не перезаписываем local_position — рендерер интерполирует его через TraversalState.
                            _old_entry = scene_state.get("npc_positions", {}).get(npc_id, {})
                            _old_lp = _old_entry.get("local_position", {})
                            _travs = _action_ws.get("active_traversals", {})
                            _in_transit = npc_id in _travs and _travs[npc_id].get("status") == "MOVING"
                            # CEI-3a SMART MERGE: Overlay вместо replace — partial DTO не убивает старые поля
                            # Атомарность ADR-0014 сохраняется: новые поля перезаписывают старые
                            # Но отсутствующие поля в new_data НЕ удаляют существующие
                            _merged = copy.deepcopy(_old_entry)
                            for _mk, _mv in new_data.items():
                                if _mv is not None:
                                    _merged[_mk] = copy.deepcopy(_mv) if isinstance(_mv, (dict, list)) else _mv
                            # CEI-3a: При транзите или если local_position невалидна — сохраняем старую
                            if not isinstance(_merged.get("local_position", {}).get("x"), (int, float)):
                                if _old_lp and isinstance(_old_lp, dict) and isinstance(_old_lp.get("x"), (int, float)):
                                    _merged["local_position"] = _old_lp
                            scene_state.setdefault("npc_positions", {})[npc_id] = _merged
                            _new_lp = _merged.get("local_position", {})
                            if _old_lp != _new_lp:
                                logger.debug(
                                    f"[FRAME_RENDER][ACTION] npc={npc_id} new_xy=({_new_lp.get('x')}, {_new_lp.get('y')})"
                                )
                        # ADR-019: Сохраняем активные транзиты для визуальной интерполяции (Lerp)
                        if "active_traversals" in _action_ws:
                            scene_state["active_traversals"] = _action_ws["active_traversals"]
                            # CEI-2 FIX: active_traversals теперь всегда Dict[npc_id, data]
                            _trav_data = _action_ws["active_traversals"]
                            if isinstance(_trav_data, dict):
                                _trav_keys = list(_trav_data.keys())
                                logger.debug(
                                    f"[PIPELINE][MOVEMENT] traversals_received: keys={_trav_keys} count={len(_trav_keys)}"
                                )
                                for _tid, _tdata in _trav_data.items():
                                    logger.debug(
                                        f"[PIPELINE][TRAVERSAL] npc={_tid} status={_tdata.get('status')} from={_tdata.get('from_node')} to={_tdata.get('target_node')} wp_count={len(_tdata.get('path_waypoints', []))}"
                                    )
                            elif isinstance(_trav_data, list):
                                # Legacy fallback: list → конвертируем в dict
                                _trav_dict = {t.get("npc_id"): t for t in _trav_data if t.get("npc_id")}
                                scene_state["active_traversals"] = _trav_dict
                                logger.debug(
                                    f"[PIPELINE][MOVEMENT] traversals_received (list→dict): keys={list(_trav_dict.keys())} count={len(_trav_dict)}"
                                )
                            else:
                                logger.debug(
                                    f"[PIPELINE][MOVEMENT] active_traversals unexpected type: {type(_trav_data).__name__}"
                                )
                        else:
                            logger.debug(
                                f"[PIPELINE][MOVEMENT] NO active_traversals in action_ws! keys={list(_action_ws.keys())[:10]}"
                            )
                        # ADR-035: Обновление феноменологической проекции аватара при действии
                        if "avatar_state" in _action_ws:
                            scene_state["avatar_state"] = _action_ws["avatar_state"]

                        scene_state["bed_occupancy"] = dict(_action_ws.get("bed_occupancy") or {})
                        if "player_body_topology" in _action_ws:
                            scene_state["player_body_topology"] = _action_ws["player_body_topology"]
                        if "embodied_status" in _action_ws:
                            scene_state["embodied_status"] = _action_ws["embodied_status"]
                        if "visual_dto" in _action_ws:
                            scene_state["visual_dto"] = _action_ws["visual_dto"]
                        if "audible_dto" in _action_ws:
                            scene_state["audible_dto"] = _action_ws["audible_dto"]
                        # ADR-019 FIX: Синхронизация tick для traversal интерполяции.
                        # Без этого _resolve_visual_xy всегда видит progress=0 → NPC стоят.
                        _ws_tick = _action_ws.get("tick")
                        logger.debug(
                            f"[TICK_SYNC] action_ws.tick={_ws_tick} scene_tick_before={scene_state.get('tick')}"
                        )
                        if _ws_tick is not None:
                            scene_state["tick"] = _ws_tick
                        # ТЗ EMBODIED UI PERCEPTION: Извлечение наблюдений игрока
                        if "player_perception" in _action_ws:
                            scene_state["player_perception"] = _action_ws["player_perception"]
                        # B1.3-FIX: синхронизируем journal из backend (action response path)
                        if "dialog_journal" in _action_ws:
                            self._sync_dialog_journal(_action_ws["dialog_journal"])
                        else:
                            logger.debug("[GAME_SCREEN] dialog_journal missing in action response")
                    elif isinstance(result.response, dict) and "npc_positions" in result.response:
                        # Fallback: deprecated top-level npc_positions
                        import copy

                        for npc_id, new_data in result.response["npc_positions"].items():
                            scene_state.setdefault("npc_positions", {})[npc_id] = copy.deepcopy(new_data)
                        # ADR-019: Сохраняем активные транзиты (fallback)
                        if "active_traversals" in result.response:
                            scene_state["active_traversals"] = result.response["active_traversals"]
                        # B1.3-FIX: синхронизируем journal из backend (fallback path)
                        if "dialog_journal" in result.response:
                            self._sync_dialog_journal(result.response["dialog_journal"])
                        else:
                            logger.debug("[GAME_SCREEN] dialog_journal missing in action response (fallback)")
                        # ADR-035: Обновление феноменологической проекции аватара (fallback)
                        if "avatar_state" in result.response:
                            scene_state["avatar_state"] = result.response["avatar_state"]
                        if "player_body_topology" in result.response:
                            scene_state["player_body_topology"] = result.response["player_body_topology"]
                        if "embodied_status" in result.response:
                            scene_state["embodied_status"] = result.response["embodied_status"]
                        if "visual_dto" in result.response:
                            scene_state["visual_dto"] = result.response["visual_dto"]
                        if "audible_dto" in result.response:
                            scene_state["audible_dto"] = result.response["audible_dto"]
                        # ADR-019 FIX: Синхронизация tick для traversal интерполяции (fallback)
                        _resp_tick = result.response.get("tick")
                        if _resp_tick is not None:
                            scene_state["tick"] = _resp_tick
                        # ТЗ EMBODIED UI PERCEPTION: Извлечение наблюдений игрока (fallback)
                        if "player_perception" in result.response:
                            scene_state["player_perception"] = result.response["player_perception"]

                    if resp and resp != t("ui:nothing_happened"):
                        resp = _clean_dm_response(resp)
                        import re
                        from difflib import SequenceMatcher

                        # Отладка DM ответа
                        logger.debug(f"[ECHO_DEBUG_DM] DMResp: '{resp.strip()[:80]}...'")

                        # Разбиваем ответ на строки и фильтруем каждую от эха
                        raw_lines = resp.strip().split("\n")

                        # Извлекаем имена NPC из scene_state для парсинга спикера
                        from npc_name_resolver import npc_id_to_display

                        known_names = {}
                        for npc_id, npc_data in scene_state.get("npc_positions", {}).items():
                            # DEF-KNOW (RM-UI): атрибуция спикера — по маске
                            # display_name (Рассказчик теперь говорит масками).
                            name = npc_data.get("display_name") or npc_data.get("name") or npc_id_to_display(npc_id)
                            if name:
                                known_names[name.lower()] = name

                        for line in raw_lines:
                            line_stripped = line.strip()
                            if not line_stripped:
                                continue

                            is_echo_line = False
                            if _last_player_input:
                                p_clean = re.sub(r"[^\w\s]", "", _last_player_input).lower()
                                l_clean = re.sub(r"[^\w\s]", "", line_stripped).lower()

                                # Убираем имя игрока в начале строки для корректного comparison
                                if l_clean.startswith(player_name.lower()):
                                    prefix_len = len(player_name)
                                    if prefix_len < len(line_stripped) and line_stripped[prefix_len] in (":", ",", " "):
                                        l_clean = re.sub(
                                            r"[^\w\s]",
                                            "",
                                            line_stripped[prefix_len + 1 :].strip(" ,.-!:;"),
                                        ).lower()

                                similarity = SequenceMatcher(None, p_clean, l_clean).ratio()

                                # Если строка похожа на ввод — это эхо
                                # Защита от ложных срабатываний: не используем in-проверку для коротких фраз (имена NPC)
                                is_short_input = len(p_clean) < 10
                                if similarity > 0.80:  # BUG-P1-09: Порог 0.80 вместо 0.60
                                    is_echo_line = True
                                elif not is_short_input and (p_clean in l_clean or l_clean in p_clean):
                                    is_echo_line = True

                            if not is_echo_line:
                                # Извлечение спикера (Приоритет 0: починка "Системы")
                                speaker = t("ui:sys_system")
                                text = line_stripped
                                recognition = RecognitionLevel.KNOWN_NAME
                                delivery = DeliveryType.NORMAL

                                # P1-07/P1-08: Сортируем по длине имени (убывание), чтобы ловить полные имена первыми
                                sorted_names = sorted(
                                    known_names.items(),
                                    key=lambda x: len(x[0]),
                                    reverse=True,
                                )
                                for name_lower, name_orig in sorted_names:
                                    # 1. Полное совпадение имени
                                    if line_stripped.lower().startswith(name_lower):
                                        rest = line_stripped[len(name_orig) :]
                                        if rest and rest[0] in (":", ",", "-"):
                                            speaker = name_orig
                                            text = rest.lstrip(":, - ").strip()
                                            break
                                    # 2. Совпадение по первому слову (для составных имён)
                                    name_words = name_lower.split()
                                    if name_words and line_stripped.lower().startswith(name_words[0]):
                                        first_word = name_words[0]
                                        rest = line_stripped[len(first_word) :]
                                        if rest and rest[0] in (":", ",", "-"):
                                            speaker = name_orig
                                            text = rest.lstrip(":, - ").strip()
                                            break

                                # Определение RecognitionLevel для неизвестных
                                if speaker in (
                                    t("ui:male_unknown"),
                                    t("ui:female_unknown"),
                                    t("ui:unknown_speaker"),
                                ):
                                    recognition = (
                                        RecognitionLevel.UNKNOWN_FEMALE
                                        if speaker == t("ui:female_unknown")
                                        else RecognitionLevel.UNKNOWN_MALE
                                    )

                                # Определение DeliveryType по маркерам текста (Приоритет 1: Experiential Architecture)
                                text_lower = text.lower()
                                if text_lower.startswith("(") and text_lower.endswith(")"):
                                    delivery = DeliveryType.WHISPER
                                elif text_lower.startswith("*") and text_lower.endswith("*"):
                                    delivery = DeliveryType.INTERNAL
                                elif text.endswith("!!!") or text.isupper():
                                    delivery = DeliveryType.SHOUT

                                message_log.append(
                                    NarrativeBeat(
                                        speaker=speaker,
                                        text=text,
                                        is_player=False,
                                        delivery=delivery,
                                        recognition=recognition,
                                        is_active=False,
                                        creation_tick=pygame.time.get_ticks(),
                                    )
                                )
                                # B1.3-FIX: НЕ добавляем локально. Backend вернёт обновлённый
                                # journal в следующем world_snapshot.
                                pass

                    # ADR-041: Resistance Medium — инфекция поля ввода при конфликте воли
                    _wc_data = getattr(result.response, "will_conflict_data", None)
                    # ADR-039/075: Resistance Medium — замыкание трубы воли в UI
                    logger.debug(f"[PIPELINE][EMBODIMENT] Will Conflict Data: {_wc_data}")
                    if _wc_data:
                        _impulse = _wc_data.get("counter_offer_text") or str(_wc_data.get("embodied_vector", ""))
                        if _impulse and hasattr(self, "text_input") and self.text_input:
                            logger.debug(f"[PIPELINE][EMBODIMENT] Infecting input with: '{_impulse}'")
                            self.text_input.infect(impulse_text=str(_impulse), origin_layer="will_conflict")

                        # ADR-084: Embodiment Vision Suturing. Конфликт воли искажает визуал (тремор, виньетка).
                        _res = _wc_data.get("resistance", 0)
                        # B1.2-FIX: frontend НЕ перезаписывает avatar_state полностью.
                        # Backend avatar_presentation_assembler уже посчитал базовые скаляры.
                        # Но конфликт воли (_res) — это локальный фронтенд-эвент, который бэкенд
                        # может не успеть отразить в motor_disruption. Поэтому мы МЕРДЖИМ
                        # _res в motor_disruption, не перетирая другие поля.
                        if _res > 0:
                            self._resistance_visual_intensity = _res
                            _av = scene_state.get("avatar_state")
                            if not isinstance(_av, dict):
                                _av = {}
                                scene_state["avatar_state"] = _av
                            _base_motor = float(_av.get("motor_disruption", 0.0))
                            _av["motor_disruption"] = max(_base_motor, _res * 5.0)
                            _base_noise = float(_av.get("sensory_noise", 0.0))
                            _av["sensory_noise"] = max(_base_noise, _res * 3.0)
                            logger.debug(
                                f"[PIPELINE][EMBODIMENT] merged will_conflict: res={_res:.2f}, motor={_av['motor_disruption']:.2f}"
                            )
                        else:
                            self._resistance_visual_intensity = 0.0

                    # ТЗ Presentation v2.0: Сохраняем новые DTO из ответа
                    if hasattr(result.response, "player_body_topology") and result.response.player_body_topology:
                        scene_state["player_body_topology"] = result.response.player_body_topology
                    if hasattr(result.response, "visual_dto") and result.response.visual_dto:
                        scene_state["visual_dto"] = result.response.visual_dto
                    if hasattr(result.response, "audible_dto") and result.response.audible_dto:
                        scene_state["audible_dto"] = result.response.audible_dto

                # npc_reactions rendering path УДАЛЁН.
                # NPC speech рендерится только через world_snapshot.perceived_narratives
                # в action_tick path (L1710). Это единое ответственное лицо:
                # backend перестраивает perceived_narratives ПОСЛЕ execute_player_replies_async,
                # frontend читает из одного источника. Прежний npc_reactions path был
                # дублирующим механизмом, который мог перезаписывать bubbles.
                # npc_reactions остаётся в ChatTurnResponse для совместимости/дебага,
                # но не используется для рендеринга bubbles.

                # Telegraph завершился — запускаем следующий если консоль открыта
                # Telegraph завершился — НЕ перезапускаем автоматически
                # Следующий Telegraph запустится при следующем Tab
                if action_queue.is_telegraph_result(result):
                    logger.debug("[TELEGRAPH] completed")

            # === Pipeline ===
            config = PerceptionConfig(
                player_focus=focus,
                player_stress=10.0,
                player_hp=100,
                player_max_hp=100,
            )
            perceived = _build_perceived_scene(scene_state, config)

            # === ADR-037: Феноменологический рендеринг ===
            # Рендерер сам применяет Файрвол и Импульс (sanitize + momentum).
            # GameScreen только инжектит скаляры Воли в сырой dict.
            avatar_state = scene_state.get("avatar_state")

            # === Рендер ===
            px, py = _player_xy(scene_state)
            # ADR-SPEECH: Истечение речевых облачек
            _now_sp = pygame.time.get_ticks()
            # Сортируем для отрисовки, но не отсекаем (чтобы избежать мигания при >2 активных репликах)
            _sorted_bubbles = sorted(self.npc_speech_bubbles.items(), key=lambda item: item[1]["tick"], reverse=True)

            self.npc_speech_bubbles = {
                k: v
                for k, v in _sorted_bubbles
                if _now_sp - v["tick"] < 8000  # Время жизни 8 сек (строго > 6 сек бэкенда, чтобы избежать мигания)
            }
            if self.player_speech_bubble and _now_sp - self.player_speech_bubble["tick"] > 8000:
                self.player_speech_bubble = None

            # ADR-MANIFEST: Читаем наблюдаемые проявления из perception data (бэкенд — источник истины)
            _perc = scene_state.get("player_perception") or {}
            _raw_manifests = _perc.get("manifestations", [])
            _now = pygame.time.get_ticks()
            # Кэшируем проявления, чтобы они не исчезали резко при потере фокуса
            if not hasattr(self, "_manifest_cache"):
                self._manifest_cache = {}
                self._manifest_tick_cache = {}

            _manifest_indicators = {}
            if isinstance(_raw_manifests, list):
                for _m in _raw_manifests:
                    _nid = _m.get("npc_id", "") if isinstance(_m, dict) else getattr(_m, "npc_id", "")
                    _tags = _m.get("tags", []) if isinstance(_m, dict) else getattr(_m, "tags", [])
                    if _nid and _nid != "player" and _tags:
                        _texts = [t(f"manifest:{_tag.replace('MANIFEST_', '').lower()}") for _tag in _tags]
                        _first_key = f"manifest:{_tags[0].replace('MANIFEST_', '').lower()}" if _tags else None
                        _color = manifest_color(_first_key) if _first_key else COLOR_MANIFEST_DEFAULT
                        _data = {
                            "tags": _tags,
                            "text": ", ".join(_texts),
                            "color": _color,
                        }
                        _manifest_indicators[_nid] = _data
                        self._manifest_cache[_nid] = _data
                        self._manifest_tick_cache[_nid] = _now

            # Если бэкенд не прислал данные, проверяем кэш (живём 3 секунды)
            for _nid, _data in list(self._manifest_cache.items()):
                if _nid not in _manifest_indicators:
                    if _now - self._manifest_tick_cache.get(_nid, 0) < 3000:
                        _manifest_indicators[_nid] = _data
                    else:
                        del self._manifest_cache[_nid]
                        del self._manifest_tick_cache[_nid]

            self.npc_manifest_indicators = _manifest_indicators
            self.screen.fill((0, 0, 0))  # Чёрный фон по умолчанию
            # S81-ФИКС: Камера следует за ИГРОКОМ, а не за статичным _world_ctx
            # Конвертируем ТЕКУЩУЮ локальную позицию в мировую для камеры
            _render_px, _render_py = px, py
            if _world_ctx is not None:
                _render_px, _render_py = _resolver.local_to_world(px, py, location_id)

            # S170: Attention System - сдвиг камеры к SLAM-событию
            _attention_target_id = None
            for _spk_id, _bub in self.npc_speech_bubbles.items():
                if _bub.get("attention_weight", 0.0) >= 1.0:
                    _attention_target_id = _spk_id
                    break

            if _attention_target_id:
                _npc_data = scene_state.get("npc_positions", {}).get(_attention_target_id, {})
                _lp = _npc_data.get("local_position", {})
                if _lp:
                    # Сдвигаем камеру на 30% в сторону NPC на основе разницы локальных координат
                    _render_px += (_lp.get("x", 0.0) - px) * 0.3
                    _render_py += (_lp.get("y", 0.0) - py) * 0.3

            _render_coords = self.renderer.render(
                scene=perceived,
                scene_w=scene_w,
                scene_h=scene_h,
                walls=walls,
                obstacles=obstacles,
                player_xy=(_render_px, _render_py),
                player_facing=move.facing_angle,
                dt=dt,
                avatar_state=avatar_state,
                ambient_state=scene_state.get("ambient_phenomenology"),
                bed_occupancy=scene_state.get("bed_occupancy"),
                floor_rects=_floor_rects,
            )

            # S161: Focus Layer (Слой 1) - рисуем поверх мира
            from focus_renderer import FocusRenderer
            from portrait_renderer import PortraitRenderer
            from visual_casting_repository import VisualCastingRepository

            self._focus_renderer = getattr(self, "_focus_renderer", FocusRenderer(self.renderer.font_small))
            # S3.8: пузыри мира — шрифт и палитра из верстака (Журнал);
            # прокси пересоздаётся каждый кадр — смена шрифта/эффектов
            # подхватывается без перезапуска
            if getattr(self, "_workbench", None) is not None:
                self._focus_renderer.style = self._workbench
                self._focus_renderer.font_small = self._workbench.world_font()
                # S3.8: сцена — имена NPC шрифтом/цветом из мирового стиля
                self.renderer.font_small = self._workbench.world_font()
                self.renderer.name_style = self._workbench.world_style()
                # S3.15: у NPC с активным речевым пузырём имя не рисуем
                # (ставится после рендера — действует со след. кадра)
                self.renderer.suppress_names = set(self.npc_speech_bubbles.keys())
            self._portrait_renderer = getattr(self, "_portrait_renderer", PortraitRenderer())
            self._casting_repo = getattr(self, "_casting_repo", VisualCastingRepository())

            self._focus_renderer.draw_manifestations(
                self.screen, _render_coords.get("npcs", {}), self.npc_manifest_indicators
            )

            # C3-A2-UI-1: NPC Addressing indicators (отдельно от manifestations)
            self._focus_renderer.draw_addressing_indicators(
                self.screen, _render_coords.get("npcs", {}), self.npc_addressing_indicators
            )

            # S163: Action Markers (Слой 1) - пиктограммы над NPC
            self._focus_renderer.draw_action_markers(self.screen, _render_coords.get("npcs", {}), perceived.entities)

            self._focus_renderer.draw_bubbles(
                self.screen,
                _render_coords.get("npcs", {}),
                self.npc_speech_bubbles,
                _render_coords.get("player", {}),
                self.player_speech_bubble,
            )

            # S174: Portrait Renderer (Слой 1) - изолирован от файловой системы
            self._portrait_renderer.draw(
                self.screen, perceived.entities, self.npc_speech_bubbles, self.player_speech_bubble, self._casting_repo
            )

            # HUD
            # Пузырь ввода игрока (ТЗ 3) — правый нижний угол
            input_bubble_x = self.screen.get_width() // 2 + 20
            input_bubble_max_w = self.screen.get_width() // 2 - 40
            if text_input.focused or not text_input.empty:
                if text_input.visible:
                    narrative_renderer.draw_input_bubble(
                        self.screen,
                        player_name,
                        text_input.text,
                        text_input._cursor_pos,
                        x=input_bubble_x,
                        y=self.screen.get_height() - 150,
                        max_width=input_bubble_max_w,
                    )
            # Bubble Lifetime: обновление возраста и растворение TRANSIENT (Пункт 4)
            _now = pygame.time.get_ticks()
            for beat in message_log:
                if isinstance(beat, NarrativeBeat) and beat.lifetime == BeatLifetime.TRANSIENT:
                    age_ms = _now - beat.creation_tick
                    if age_ms > 10000:  # Живет 10 секунд, затем начинает таять
                        beat.is_fading = True
                        fade_progress = (age_ms - 10000) / 3000.0  # 3 секунды на фейд-аут
                        beat.alpha = max(0.0, 255.0 * (1.0 - fade_progress))
                        if beat.alpha <= 0:
                            beat.is_active = False
                    else:
                        beat.alpha = 255.0
                        beat.is_fading = False

            # Удаление полностью растворившихся пузырей из памяти
            message_log[:] = [b for b in message_log if b.alpha > 0]

            # S3.16: легаси-панель темпа не рисуется — её заменило мини-окно
            # time_scale верстака (M-HUD); вызов удалён

            # ТЗ EMBODIED UI PERCEPTION: Слои 2-3 (Атмосфера и Центральное внимание)
            # Рендерим активные восприятия по центру экрана с затуханием (intensity -> alpha)
            _perception_data = scene_state.get("player_perception")
            if _perception_data and _perception_data.get("active_perceptions"):
                _center_x = self.screen.get_width() // 2
                _start_y = int(self.screen.get_height() * 0.35)  # Немного выше центра

                for p in _perception_data["active_perceptions"]:
                    _text = p.get("text", "")
                    _intensity = p.get("intensity", 0.0)
                    if not _text or _intensity <= 0.0:
                        continue

                    # Размер шрифта зависит от значимости (крупнее = важнее)
                    _font_size = 36 if _intensity > 0.7 else 28
                    _font = pygame.font.Font(None, _font_size)
                    _alpha = int(max(0, min(255, _intensity * 255)))

                    _text_surf = _font.render(_text, True, COLOR_TEXT_DEFAULT)
                    _text_surf.set_alpha(_alpha)

                    _text_rect = _text_surf.get_rect(center=(_center_x, _start_y))
                    self.screen.blit(_text_surf, _text_rect)
                    _start_y += _text_rect.height + 5  # Сдвиг вниз для следующего восприятия

            # HUD-дата/время перенесены в мини-окна Workbench (world_clock,
            # time_scale). FPS оставлен (диагностический, dev-инструмент).

            # === ADR-127: DEATH OVERLAY (P2) — фронтенд видит смерть ===
            _av = scene_state.get("avatar_state")
            if _av and _av.get("life_status") == "DEAD":
                _death_surf = pygame.Surface(self.screen.get_size(), pygame.SRCALPHA)
                _death_surf.fill((0, 0, 0, 180))
                self.screen.blit(_death_surf, (0, 0))
                _dfont = pygame.font.Font(None, 64)
                _dtxt = _dfont.render(t("ui:death_title"), True, COLOR_DEATH_TITLE)
                _drect = _dtxt.get_rect(center=(self.screen.get_width() // 2, self.screen.get_height() // 2))
                self.screen.blit(_dtxt, _drect)
                _subfont = pygame.font.Font(None, 28)
                _subtxt = _subfont.render(t("ui:death_subtitle"), True, COLOR_DEATH_SUB)
                _subrect = _subtxt.get_rect(
                    center=(
                        self.screen.get_width() // 2,
                        self.screen.get_height() // 2 + 50,
                    )
                )
                self.screen.blit(_subtxt, _subrect)

            # === ADR-JOURNAL: VN-стиль журнал (клавиша J) ===
            if self.show_journal and isinstance(scene_state, dict):
                # S199-restore: писатель current_snapshot утерян при рефакторинге
                # (единственный читатель — ниже, вкладка «Мои убеждения»).
                # scene_state здесь — world-snapshot словарь: источник
                # player_beliefs по комментарию Phase 8.2. Кэш при sync —
                # тот же паттерн, что _dialog_journal_backend (B1.3-FIX).
                self.current_snapshot = scene_state
                # Phase 8.2: Передаём player_beliefs из world_snapshot для вкладки "Мои убеждения"
                _player_beliefs = self.current_snapshot.get("player_beliefs", []) if self.current_snapshot else []
                self._journal_tab_rects = self._analysis_renderer.draw_journal(
                    self._dialog_journal_backend, self._journal_active_tab, self._journal_tab_rects, _player_beliefs
                )

            # HUD аватара: числа-виджеты до-релиза (вердикт Мастера —
            # интегрируемый файл: замена avatar_hud.py меняет отображение).
            # Анализ-рендерер S151 заменён; его embodied-ветка больше не
            # зовётся (AnalysisRenderer остаётся для своих прочих задач).
            if isinstance(scene_state, dict):
                import avatar_hud

                avatar_hud.draw(self.screen, scene_state, self._workbench.theme)

            # UI Workbench: окна поверх всего кадра (после HUD/пузырей, до флипа).
            # Только пока верстак активен (F12): иначе нулевой оверхед.
            # №1 (вердикт М): пауза мира при рабочем режиме — Доска FULL
            # или F12. Журнал БЕЗ паузы (авто-открывается на репликах —
            # пауза заморозила бы игру). Затемнение + подсказка = явный
            # сигнал режима (F12 затемнения не имел — теперь у обоих).
            self.workbench_paused = self._workbench.board_focused()
            if self.workbench_paused:
                _dim = pygame.Surface(self.screen.get_size(), pygame.SRCALPHA)
                _dim.fill((0, 0, 0, 120))
                self.screen.blit(_dim, (0, 0))
                _ps = self.renderer.font_small.render(
                    "ПАУЗА · B закрыть доску · F12 верстак · Ctrl+Shift+L сброс окон", True, (220, 220, 225)
                )
                self.screen.blit(_ps, (self.screen.get_width() - _ps.get_width() - 12, 8))
            # R6: индикатор активной симуляции + предупреждение
            self._draw_autonomous_indicator()
            self._draw_autonomous_warning()

            # №9: End-Screen — терминальный слой, окна не накладываются
            # на статистику (раскладка не портится — рендер-гейт).
            if not self.show_end_screen:
                self._workbench.draw(self.screen, scene_state)

            # MVP Mini-game: End-Screen — ТЕРМИНАЛЬНОЕ состояние (решение
            # Мастера: мир после finalize_campaign не имеет права жить).
            # Ранний контур: рисуем overlay, ждём ТОЛЬКО ENTER. Никаких
            # idle-тиков, движения, рендера мира, событий мира — каузальный
            # поток завершён (finalize уже свершился на триггере).
            if self.show_end_screen and self.end_screen_data:
                from end_screen_renderer import EndScreenRenderer

                _es_renderer = EndScreenRenderer(self.screen)
                _es_renderer.render(self.end_screen_data)
                pygame.display.flip()
                self.clock.tick(60)
                for _es_evt in pygame.event.get():
                    if _es_evt.type == pygame.KEYDOWN and _es_evt.key in (pygame.K_RETURN, pygame.K_SPACE):
                        return "END_SCREEN"
                    if _es_evt.type == pygame.QUIT:
                        return "END_SCREEN"
                return "END_SCREEN_RUNNING"  # sentinel: кадр завершён, симуляция пропущена

            if getattr(self, "exit_prompt_active", False):
                overlay = pygame.Surface((self.screen.get_width(), self.screen.get_height()), pygame.SRCALPHA)
                overlay.fill((0, 0, 0, 180))
                self.screen.blit(overlay, (0, 0))
                font = pygame.font.SysFont("Arial", 32, bold=True)
                text1 = font.render("Вы уверены, что ваше расследование завершено?", True, (255, 255, 255))
                text2 = font.render("Y - Выйти, N - Продолжить", True, (200, 200, 200))
                rect1 = text1.get_rect(center=(self.screen.get_width() // 2, self.screen.get_height() // 2 - 20))
                rect2 = text2.get_rect(center=(self.screen.get_width() // 2, self.screen.get_height() // 2 + 20))
                self.screen.blit(text1, rect1)
                self.screen.blit(text2, rect2)

            pygame.display.flip()
            self.clock.tick(60)

    # ── UI методы ──────────────────────────────────────────────────────

    def _end_screen_terminal_loop(self) -> str:
        """MVP game-over: ТЕРМИНАЛЬНОЕ состояние. Мир после finalize_campaign
        не тикает, не рендерится, не принимает игровой ввод — каузальный
        поток завершён. Живут только: overlay статистики + ENTER/ESC (в меню).
        Вызывается из триггера выхода; run() дальше этого кадра не идёт."""
        _es = EndScreenRenderer(self.screen)
        while True:
            _es.render(self.end_screen_data)
            pygame.display.flip()
            self.clock.tick(60)
            for _evt in pygame.event.get():
                if _evt.type == pygame.QUIT:
                    return "QUIT"
                if _evt.type == pygame.KEYDOWN and _evt.key in (pygame.K_RETURN, pygame.K_SPACE, pygame.K_ESCAPE):
                    return "MENU"

    def _obs_node_label(self, scene_state: dict, node_id: str) -> str:
        """ACTIVITY-TRUTH: человекочитаемое имя узла («Кухня», «Кровать на
        кухне 2»). Источник — editor JSON локации (тот же, что рисует карту).
        Fallback — prettified id (kitchen_bed_2 → kitchen bed 2)."""
        _cid = getattr(self, "campaign_folder", "") or ""
        _loc = scene_state.get("location_id", "") or ""
        try:
            _loader = getattr(self, "_obs_label_loader", None)
            if _loader is None:
                from world_context import SpatialDataLoader

                _loader = SpatialDataLoader()
                self._obs_label_loader = _loader
            return _loader.node_label(_cid, _loc, node_id)
        except Exception:
            return str(node_id or "").split(":")[-1].replace("_", " ")

    def _obs_movement_phrase(self, trav: dict) -> str:
        """ACTIVITY-TRUTH: фраза «идёт к <место>» из факта движения.
        locomotion WALK/JUMP выбирает глагол; цель — target_node.
        Это ТОТ ЖЕ источник, из которого рендерер интерполирует модель
        (scene_renderer: TraversalState) — окно и картинка физически
        не могут разойтись."""
        _loco = str(trav.get("locomotion", "WALK") or "WALK").upper()
        # [TRAV-PHRASE-FIX] PENDING — решение принято, тело ещё не стартовало
        # (контракт traversal_schema: PENDING -> MOVING -> COMPLETED/CANCELLED):
        # честное «направляется к». MOVING — тело реально движется: глагол по locomotion.
        _status = str(trav.get("status", "") or "").upper()
        if _status == "PENDING":
            return t("act:heading_to", "направляется к")
        # Шаг 1.1: режимы локомоции — глагол наблюдения (быстрый бег = бег,
        # SNEAK/CROUCH — крадётся; FAST_WALK честно остаётся «идёт»)
        _verb_key = {
            "RUN": "act:running_to",
            "SPRINT": "act:running_to",
            "SNEAK": "act:sneak_to",
            "CROUCH": "act:sneak_to",
            "JUMP": "act:jumping_to",
        }.get(_loco, "act:walking_to")
        return t(_verb_key, "идёт к")

    def collect_observation_lines(self, scene_state: dict) -> list:
        """M-HUD миграция: сборщик строк панели «Наблюдение» (вынесен из
        Ё-консоли; единственный источник — потребители: workbench-окно
        и (временно) legacy Ё-блит).

        ACTIVITY-TRUTH (починка фальш-репорта): приоритет строк —
        ФИЗИЧЕСКАЯ истина, затем симптомы, затем ярлык деятельности.
        1. NPC в транзите (active_traversals status=PENDING/MOVING) —
           «идёт к <узел>»: тот же факт, что анимирует модель на экране.
           Прежде здесь читался ярлык-намерение npc.activity, который
           пишется в момент РЕШЕНИЯ (расписание/потребность/случайное
           событие) — окно говорило «ест/разговаривает», пока модель
           шла или стояла в другом месте.
        2. Симптомы (peripheral_cues/embodied_traces) — без изменений.
        3. Ярлык activity — только для стоящего NPC; бэкенд-гейты
           ACTIVITY-TRUTH (G1–G4) гарантируют: ярлык = проекция факта
           (гаснет в пути, ставится по прибытии, лечится в steady-state).
        Эпистемика неизменна: только наблюдаемое, никаких внутренних
        состояний (желания/намерения НЕ показываются)."""
        _obs_lines = []
        _obs_npc_pos = scene_state.get("npc_positions", {})
        _obs_perception = scene_state.get("player_perception") or {}
        _obs_cues = _obs_perception.get("peripheral_cues", [])
        _obs_traces = _obs_perception.get("embodied_traces", [])
        _obs_traversals = scene_state.get("active_traversals") or {}
        if not isinstance(_obs_traversals, dict):
            _obs_traversals = {}
        _obs_symptoms = {}
        for _c in _obs_cues:
            _nid = _c.get("npc_id", "???")
            _ck = _c.get("cue_key", "")
            _sym_ru = t(f"sym:{_ck.lower()}", _ck)
            _obs_symptoms.setdefault(_nid, []).append(_sym_ru)
        for _tr in _obs_traces:
            _nid = _tr.get("npc_id", "")
            if _nid and _nid != "player":
                if _tr.get("is_frozen"):
                    _obs_symptoms.setdefault(_nid, []).append(t("sym:frozen"))
                if _tr.get("is_shaking"):
                    _obs_symptoms.setdefault(_nid, []).append(t("sym:shaking"))
                if _tr.get("locomotion_instability", 0) > 0.3:
                    _obs_symptoms.setdefault(_nid, []).append(t("sym:uneven_stance"))
                if _tr.get("posture_rigidity", 0) > 0.4:
                    _obs_symptoms.setdefault(_nid, []).append(t("sym:tense_posture"))
                if _tr.get("action_interruption", 0) > 0.6:
                    _obs_symptoms.setdefault(_nid, []).append(t("sym:abrupt_stop"))
                if _tr.get("micro_pause_density", 0) > 0.5:
                    _obs_symptoms.setdefault(_nid, []).append(t("sym:frequent_pauses"))
        for _nid, _ndata in _obs_npc_pos.items():
            if _nid == "player":
                continue
            _nloc = _ndata.get("location_id") or _ndata.get("location", "")
            _cur_loc = scene_state.get("location_id", "")
            if _nloc and _cur_loc and _nloc != _cur_loc:
                continue
            # DEF-KNOW (RM-PANEL): панель наблюдений — маска книги имён
            # (display_name из снапшота), настоящее имя — последний фолбэк.
            _nname = _ndata.get("display_name") or _ndata.get("name") or _nid
            _nact = _ndata.get("activity", "")
            _sym_str = ", ".join(_obs_symptoms.get(_nid, []))
            _manif_info = self.npc_manifest_indicators.get(_nid)
            _manif_text = ""
            if _manif_info and _manif_info.get("text"):
                _manif_text = f" [{_manif_info.get('text', '')}]"
            # 1. ФИЗИЧЕСКАЯ истина: тело в пути → «идёт к <место>».
            _trav = _obs_traversals.get(_nid)
            _in_transit = bool(isinstance(_trav, dict) and str(_trav.get("status", "")) in ("PENDING", "MOVING"))
            if _in_transit:
                _target = str(_trav.get("target_node", "") or "")
                _where = self._obs_node_label(scene_state, _target) if _target else ""
                _phrase = (
                    f"{self._obs_movement_phrase(_trav)} {_where}".rstrip()
                    if _where
                    else t("act:heading", "направляется")
                )  # [NODE-LABEL-FIX] безымянный узел: честное «направляется»
                _obs_lines.append(f"{_nname}: {_phrase}{_manif_text}")
                continue
            # 2. Симптомы — наблюдаемая моторика (без изменений).
            if _sym_str:
                _obs_lines.append(f"{_nname}: {_sym_str}{_manif_text}")
                continue
            # 3. Ярлык деятельности — только для стоящего NPC (факт-проекция
            #    бэкенда, гейты G1–G4); пустой ярлык = честное «просто имя».
            if _nact:
                _obs_lines.append(f"{_nname}: {activity_ru(_nact)}{_manif_text}")
            else:
                _obs_lines.append(f"{_nname}{_manif_text}")
        return _obs_lines

    def _sync_dialog_journal(self, entries: list) -> None:
        """B1.3-FIX sync + автофокус чата (решение Мастера M13): входящий
        direct-ответ NPC (реплика игроку / обращение к игроку) агрессивно
        раскрывает журнал на вкладке «Диалог» из любого состояния окна.
        Прочие каналы — только обновление данных, без навязчивости."""

        # FIX-K19-5: identity-diff вместо count-диффа. После паузы backend
        # пересобирает список записей — index-срез зажигал старые записи
        # заново (бой 15:1x: тики 5-8 отрисовались в журнале дважды).
        # Считаем вхождения по ключу (tick, channel, speaker, text[:50]):
        # новыми считаются только записи, чьих вхождений стало больше.
        def _jkey(_e):
            return (
                str(_e.get("tick", "")),
                str(_e.get("channel", "")),
                str(_e.get("speaker", "")),
                str(_e.get("text", ""))[:50],
            )

        if len(entries) < len(self._dialog_journal_backend):
            self._journal_seen_keys = {}  # backend сбросил журнал (новая сессия)
        _tally: dict = {}
        new_entries: list = []
        for _e in entries:
            _k = _jkey(_e)
            _tally[_k] = _tally.get(_k, 0) + 1
            if _tally[_k] > self._journal_seen_keys.get(_k, 0):
                new_entries.append(_e)
        self._journal_seen_keys = _tally
        for _dj in new_entries:
            print(
                f"[DIAG_JC2] speaker={_dj.get('speaker', '')!r} channel={_dj.get('channel', '')!r} tick={_dj.get('tick', '')!r} text={_dj.get('text', '')[:45]!r}"
            )
        self._dialog_journal_backend = entries
        # идея-7: нечитанное = записи, пришедшие при свёрнутом журнале.
        # direct уже разворачивает журнал ниже (авто-фокус m13) — копят
        # только narrative/overheard. счётчик сессионный: сессия = живое
        # чтение, fifo-журнал не помечает прочитанность в сейве.
        if self._workbench.registry.state("journal") != WindowState.FULL:
            self._workbench.journal_unread += len(new_entries)
        if any(e.get("channel") == "direct" for e in new_entries):
            self._workbench.open_journal_dialog_tab()
            # M20: прямое обращение NPC — диалог начался, ввод открыт
            # (симметрия с прибытием игрока к NPC).
            self._text_input_visible_on = True

    # ── Обработчики ввода ─────────────────────────────────────────────

    def _handle_text_input(
        self,
        text: str,
        scene_state: dict,
        focus: PlayerFocus,
        walls: list,
        obstacles: list,
        move: _MoveState,
        message_log: list,
        scene_w: float = 20.0,
        scene_h: float = 15.0,
        action_queue: ActionQueue | None = None,
        campaign_folder: str = "",
        player_name: str = "",
        last_world_pos: list | None = None,
    ) -> None:
        """Спринт 31: Все текстовые команды — напрямую в бэкенд через Intent"""
        px, py = _player_xy(scene_state)
        _wx = last_world_pos[0] if last_world_pos else None
        _wy = last_world_pos[1] if last_world_pos else None
        if self._llm_ctrl.llm_paused:  # COV-2/D61: без LLM запрещено
            logger.info("[D61] действие отклонено: LLM-пауза")
            return
        action_queue.submit(campaign_folder, player_name, text, px, py, _wx, _wy, focus.focus_entity_id or "")

    def _handle_click(
        self,
        pos: tuple[int, int],
        scene_state: dict,
        focus: PlayerFocus,
        walls: list,
        resolver: Optional["ContextResolver"] = None,
        world_ctx: Optional["WorldViewContext"] = None,
        location_id: str = "unknown",
    ) -> Optional[str]:
        """Обрабатывает клик. Возвращает npc_id если клик по NPC.

        P2-03 (B-11): клик-камера в мировом фрейме — симметрично с рендер-камерой
        (render L2254-2256). После P1-02 (фрейм-осознанные конверсии) для мирового
        файла local_to_world = identity → 0 изменений поведения; для легаси-файла
        клик-камера становится мировой → совпадает с рендер-камерой (B-11 устранён).
        """
        px, py = _player_xy(scene_state)
        # P2-03: конвертация в мировой фрейм — симметрично с render (L2254-2256).
        # Без resolver/world_ctx (None) — fallback к локальному px,py (как было).
        _world_px, _world_py = px, py
        if resolver is not None and world_ctx is not None:
            _world_px, _world_py = resolver.local_to_world(px, py, location_id)
        # ADR-466: камера и клик — одна изопроекция (симметрия с рендером);
        # клик интерпретируется на плоскости пола (wz=0)
        cam_x = self.screen.get_width() // 2 - int((_world_px - _world_py) * ISO_KX * SCALE)
        cam_y = self.screen.get_height() // 2 - int((_world_px + _world_py) * ISO_KY * SCALE)

        world_x, world_y = screen_to_world_iso(pos[0], pos[1], cam_x, cam_y, SCALE, zoom=1.0, wz=0.0)

        best_npc = None
        best_dist = 1.5

        for npc_id, npc_data in scene_state.get("npc_positions", {}).items():
            if npc_id == "player":
                continue  # клик по себе — не команда «подойти к Player»
            lp = npc_data.get("local_position") or {}
            nx, ny = lp.get("x", 0), lp.get("y", 0)
            dist = ((world_x - nx) ** 2 + (world_y - ny) ** 2) ** 0.5
            if dist < best_dist:
                best_dist = dist
                best_npc = npc_id

        if best_npc and focus.focus_entity_id == best_npc:
            focus.focus_entity_id = None
            return None
        elif best_npc:
            focus.focus_entity_id = best_npc
            return best_npc
        # M20: клик по пустому месту снимает выделение NPC (круг не висит)
        focus.focus_entity_id = None
        return None
