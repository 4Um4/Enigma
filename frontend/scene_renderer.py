"""
path: /frontend/scene_renderer.py

Рендер карты — переводит PerceivedScene в пиксели.
Координаты в метрах, SCALE = пикселей на метр.
Рисует только воспринимаемое (visible entities, audio как текст).

Назначение: Отрисовывает PerceivedScene на pygame.Surface — только то, что персонаж воспринимает
Зависимости: pygame, player_cognition.types
Основные сущности: SceneRenderer
"""

import logging

logger = logging.getLogger(__name__)
import math  # noqa: E402
import random  # noqa: E402
from typing import Dict, List, Optional, Tuple  # noqa: E402

import pygame  # noqa: E402
from constants import (
    AGGRESSION_COLORS,
    COLOR_TEXT_DIM,
    FONT_NAME_MAIN,
    FONT_NAME_UI,
    FONT_SIZE_AUDIO,
    FONT_SIZE_BODY,
    FONT_SIZE_SMALL,
    FONT_SIZE_TOOLTIP,
)
from constants import (  # noqa: E402
    RENDER_COLORS as _COLORS,
)
from constants import (
    SCALE_PIXELS_PER_METER as SCALE,
)
from game_types import (  # noqa: E402
    PerceivedEntity,
    PerceivedScene,
)
from i18n import health_word  # noqa: E402  # П3: слово шкалы здоровья (данные)
from iso_projection import (  # noqa: E402  # ADR-466: SSOT проекции (игра и редактор)
    ISO_AXONOMETRIC_X as ISO_KX,
)
from iso_projection import (
    ISO_AXONOMETRIC_Y as ISO_KY,
)
from iso_projection import (
    iso_box_faces,
    world_polygon,
)
from iso_projection import (
    world_to_screen as _iso_w2s,
)
from map_editor.sprite_registry import sprite_registry  # noqa: E401,F401  # ADR: единый реестр спрайтов игра=редактор; потребители вернутся с ART PIPELINE (спрайты за «театром теней»)
from perceptual_momentum import ManifestationProfile, PerceptualMomentum  # noqa: E402
from presentation_firewall import sanitize_perceptual_input  # noqa: E402


class SceneRenderer:
    """Отрисовывает PerceivedScene на Surface с камерой, центрированной на игроке"""

    def __init__(self, screen: pygame.Surface):
        self.screen = screen
        self._prev_npc_positions: Dict[
            str, Tuple[float, float, float]
        ] = {}  # ADR-037: Для Temporal Assembly Delay (x, y, z)
        self._hover_npc_id: Optional[str] = None  # The Fool v2: Для тултипов наблюдений

        self.font_small = pygame.font.SysFont(FONT_NAME_MAIN, FONT_SIZE_SMALL)
        self.font_audio = pygame.font.SysFont(FONT_NAME_MAIN, FONT_SIZE_AUDIO, italic=True)
        self.font_body = pygame.font.SysFont(FONT_NAME_MAIN, FONT_SIZE_BODY)
        self.font_tooltip = pygame.font.SysFont(FONT_NAME_UI, FONT_SIZE_TOOLTIP)
        # Lerp для угла поворота (Приоритет 0)
        self._visual_facing_angle = -1.5708  # -pi/2 (смотрит вверх)
        # NEW-SPATIAL-003 FIX: Кэш для LERP сглаживания body_heading NPC
        self._prev_npc_headings: Dict[str, float] = {}
        # Темпоральная инерция восприятия (S-curve, гистерезис, стохастика)
        self.momentum = PerceptualMomentum()
        # Фаза шага анимации ходьбы (накопитель dt; детерминизм не нужен —
        # это SurfaceVisual, решения на нём не стоят)
        self._anim_t = 0.0

    def render(
        self,
        scene: PerceivedScene,
        scene_w: float,
        scene_h: float,
        walls: List[dict],
        obstacles: List[dict],
        player_xy: Tuple[float, float],
        player_facing: float = -1.5708,  # -pi/2 по умолчанию (смотрит вверх)
        dt: float = 0.016,  # Дельта времени для Lerp (Приоритет 0)
        avatar_state: Optional[dict] = None,  # ADR-035: Феноменологическая проекция
        ambient_state: Optional[dict] = None,  # ADR-037: Средовое давление
        speech_bubbles: Optional[dict] = None,  # ADR-SPEECH: Облачка над NPC
        player_speech: Optional[dict] = None,  # ADR-SPEECH: Облачко над игроком
        mood_indicators: Optional[dict] = None,  # ADR-MANIFEST: Наблюдаемые физические проявления
        floor_rects: Optional[List[tuple]] = None,  # S80.3b: Multi-chunk floors [(ox,oy,w,h), ...]
        bed_occupancy: Optional[Dict[str, str]] = None,  # SLEEP: занятость спальных мест {object_id: имя}
    ) -> None:
        """
        Отрисовывает полный кадр.

        Args:
            scene: PerceivedScene из pipeline
            scene_w, scene_h: размер локации в метрах
            walls: spatial_walls из SceneState (рисуем всегда — геометрия комнаты)
            obstacles: spatial_obstacles (рисуем только воспринятые)
            player_xy: (x, y) игрока в метрах
        """
        self.screen.fill(_COLORS["bg_dark"])

        # ADR-037: Вычисляем профиль деформации ДО отрисовки, чтобы влиять на камеру и позиции
        profile = ManifestationProfile()
        if avatar_state:
            sanitized = sanitize_perceptual_input(avatar_state, ambient_state)
            self.momentum.update(dt, sanitized)
            profile = self.momentum.current
            # ADR-084: Визуальный след убран из консоли (60 фпс спам). Диагностика через CDS.
            # if profile.blood_visibility > 0.01 or profile.attention_tunneling > 0.01:
            #     logger.debug(f"[RENDER_TRACE] blood={profile.blood_visibility:.2f}, tunnel={profile.attention_tunneling:.2f}, noise={profile.visual_instability:.2f}")

        # Камера центрирована на игроке + Motion Bias (мир "давит" на игрока)
        # ADR-466: центровка в изопроекции — игрок проецируется в центр экрана
        cam_x = self.screen.get_width() // 2 - int((player_xy[0] - player_xy[1]) * ISO_KX * SCALE)
        cam_y = self.screen.get_height() // 2 - int((player_xy[0] + player_xy[1]) * ISO_KY * SCALE)
        self._anim_t += dt
        # ADR-037: Motion Bias — снос камеры давлением среды
        cam_x -= int(profile.motion_bias[0] * SCALE * 2)
        cam_y -= int(profile.motion_bias[1] * SCALE * 2)

        # 1. Пол — все видимые чанки (S80.3b: бесшовный мир)
        if floor_rects:
            self._draw_floors(floor_rects, cam_x, cam_y)
        else:
            self._draw_floor(scene_w, scene_h, cam_x, cam_y)

        # 2. Стены — геометрия комнаты (видны всегда, но ярче если в LOS)
        self._draw_walls(walls, cam_x, cam_y, scene)

        # 3. Препятствия/объекты — только воспринимаемые
        self._draw_entities(scene.entities, cam_x, cam_y)
        self._draw_obstacles(obstacles, cam_x, cam_y, bed_occupancy or {})

        # 4. NPC — только воспринимаемые (с Temporal Delay)
        _npc_coords = self._draw_npcs(
            scene.entities,
            cam_x,
            cam_y,
            scene.attention_focus_id,
            player_xy,
            profile,
            dt=dt,
        )

        # 5. Игрок — всегда виден
        # Lerp сглаживание поворота (Приоритет 0)
        import math  # noqa: E402

        diff = player_facing - self._visual_facing_angle
        diff = (diff + math.pi) % (2 * math.pi) - math.pi
        self._visual_facing_angle += diff * min(1.0, 10.0 * dt)

        _player_coords = self._draw_player(
            player_xy,
            cam_x,
            cam_y,
            self._visual_facing_angle,
        )

        # 6. HUD поверх карты — audio events, body state, environment
        self._draw_hud(scene)

        # 7. Embodied Perception Interface — искажение рендера от состояния аватара и среды (ADR-035, ADR-037)
        if avatar_state:
            self._apply_avatar_perception_overlay(profile)

        return {"npcs": _npc_coords, "player": _player_coords}

    def _apply_avatar_perception_overlay(self, profile: "ManifestationProfile") -> None:
        """Накладывает визуальные искажения на основе Темпоральной Феноменологии.
        Работает ТОЛЬКО с ManifestationProfile (инерция, S-кривая, стохастика уже применены).
        """
        w, h = self.screen.get_size()
        overlay = pygame.Surface((w, h), pygame.SRCALPHA)

        # 1. Кровавая виньетка (с инерцией из ManifestationProfile)
        blood_vis = profile.blood_visibility
        if blood_vis > 0.01:
            alpha = int(min(150, blood_vis * 200))
            border_thickness = int(w * 0.15 * blood_vis)
            pygame.draw.rect(overlay, (180, 0, 0, alpha), (0, 0, w, border_thickness))  # Верх
            pygame.draw.rect(
                overlay,
                (180, 0, 0, alpha),
                (0, h - border_thickness, w, border_thickness),
            )  # Низ
            pygame.draw.rect(overlay, (180, 0, 0, alpha), (0, 0, border_thickness, h))  # Лево
            pygame.draw.rect(
                overlay,
                (180, 0, 0, alpha),
                (w - border_thickness, 0, border_thickness, h),
            )  # Право

        # 2. Туннельное зрение / Помутнение (с инерцией из ManifestationProfile)
        tunnel_factor = profile.attention_tunneling
        if tunnel_factor > 0.01:  # Порог проявления (гистерезис)
            alpha = int(min(200, tunnel_factor * 220))
            vignette_thickness = int(w * 0.25 * tunnel_factor)
            pygame.draw.rect(overlay, (0, 0, 0, alpha), (0, 0, w, vignette_thickness))  # Верх
            pygame.draw.rect(
                overlay,
                (0, 0, 0, alpha),
                (0, h - vignette_thickness, w, vignette_thickness),
            )  # Низ
            pygame.draw.rect(overlay, (0, 0, 0, alpha), (0, 0, vignette_thickness, h))  # Лево
            pygame.draw.rect(
                overlay,
                (0, 0, 0, alpha),
                (w - vignette_thickness, 0, vignette_thickness, h),
            )  # Право

        # 3. Визуальная нестабильность (тремор экрана) — новый слой оптики
        if profile.visual_instability > 0.05:
            shake_x = int(random.gauss(0, profile.visual_instability * 3))
            shake_y = int(random.gauss(0, profile.visual_instability * 3))
            self.screen.scroll(shake_x, shake_y)

        # ADR-037: Contrast Instability — пульсация контраста (мир "дышит")
        if profile.contrast_instability > 0.05:
            alpha = int(random.gauss(0, profile.contrast_instability * 50))
            alpha = max(0, min(120, alpha))  # Ограничиваем, чтобы не засветить/затемнить полностью
            contrast_overlay = pygame.Surface((w, h), pygame.SRCALPHA)
            # Легкая сине-серая пульсация (холодок диссоциации/энтропии)
            contrast_overlay.fill((100, 100, 140, alpha))
            self.screen.blit(contrast_overlay, (0, 0))

        # Накладываем финальный оверлей
        if blood_vis > 0.01 or tunnel_factor > 0.01:
            self.screen.blit(overlay, (0, 0))

    def _w2s(self, wx: float, wy: float, cam_x: float, cam_y: float, wz: float = 0.0) -> Tuple[int, int]:
        """Мировые метры → экран: изометрия ADR-466 (iso_projection — SSOT)"""
        return _iso_w2s(wx, wy, wz, cam_x, cam_y, SCALE)

    def _draw_figure(
        self,
        sx: int,
        sy: int,
        heading: float,
        color_body: tuple,
        color_trim: tuple,
        height_m: float = 1.7,
        gender: str = "",
        shadow_radius: int = 16,
        pose_tense: float = 0.0,
        walking: bool = False,
        walk_phase: float = 0.0,
    ) -> None:
        """Манекен из частей: тень, ноги, торс, руки, голова (ADR-466).

        Рост height_m — честная шкала метров; пол задаёт силуэт: женский —
        платье-трапеция, мужской — плечи шире. Цвет/обводка от вызывающего.
        (sx, sy) — точка ПОЛА под фигурой (уже с учётом z платформы).
        Нейтральная анатомия: объёмные признаки — силуэт, не деталь.
        """
        _S = SCALE
        _h = max(1.2, height_m if height_m > 0.1 else 1.7) * _S
        _leg_h = int(_h * 0.34)  # фидбек Мастера: ноги короче (было 0.42)
        _torso_h = int(_h * 0.46)
        _head_r = max(4, int(_h * 0.12))
        _is_female = gender == "female"
        _torso_w = int(_h * (0.16 if _is_female else 0.26))

        # тень-основание (пятно контакта с полом)
        _shadow = pygame.Surface((shadow_radius * 2, max(6, shadow_radius)), pygame.SRCALPHA)
        pygame.draw.ellipse(_shadow, (0, 0, 0, 90), _shadow.get_rect())
        self.screen.blit(_shadow, (sx - shadow_radius, sy - shadow_radius // 2))

        _dx = int(_h * 0.06 * (1 if -1.57 < heading < 1.57 else -1))  # лёгкий разворот
        # Ходьба: конечности качаются противофазно (фаза шага от времени);
        # покой — конечности опущены (фидбек Мастера: «ноги ходят, руки
        # берут и работают» — анимация ноги/руки только в движении).
        _swing = math.sin(walk_phase) * (int(_h * 0.10) if walking else 0)
        _swing_arms = -_swing if walking else 0
        # ноги (две капсулы-линии)
        _foot_dy = max(2, int(_h * 0.02))
        _step_dx = int(_swing * math.cos(heading))
        _step_dy = int(_swing * math.sin(heading))
        pygame.draw.line(
            self.screen, color_body,
            (sx - _torso_w // 4, sy - _leg_h - _foot_dy),
            (sx - _torso_w // 4 + _dx + _step_dx, sy - _foot_dy + _step_dy),
            max(3, _leg_h // 4),
        )
        pygame.draw.line(
            self.screen, color_body,
            (sx + _torso_w // 4, sy - _leg_h - _foot_dy),
            (sx + _torso_w // 4 + _dx - _step_dx, sy - _foot_dy - _step_dy),
            max(3, _leg_h // 4),
        )

        # торс: женский — платье-трапеция от плеч к полу; мужской — капсула
        if _is_female:
            _hem_w = int(_torso_w * 2.1)
            _shoulder_y = sy - _leg_h - _torso_h
            pygame.draw.polygon(
                self.screen,
                color_body,
                [
                    (sx - _torso_w // 2, _shoulder_y),
                    (sx + _torso_w // 2, _shoulder_y),
                    (sx + _hem_w // 2, sy - max(2, _leg_h // 5)),
                    (sx - _hem_w // 2, sy - max(2, _leg_h // 5)),
                ],
            )
            # грудь — силуэтное расширение талии (нейтрально, без деталей)
            _bust_y = _shoulder_y + int(_torso_h * 0.28)
            pygame.draw.line(self.screen, color_trim, (sx - _hem_w // 3, _bust_y), (sx + _hem_w // 3, _bust_y), 1)
        else:
            _torso_rect = pygame.Rect(sx - _torso_w // 2, sy - _leg_h - _torso_h, _torso_w, _torso_h)
            pygame.draw.ellipse(self.screen, color_body, _torso_rect)
            pygame.draw.ellipse(self.screen, color_trim, _torso_rect, 1)

        # руки: от плеч вниз, лёгкий наклон по heading
        _shoulder_y = sy - _leg_h - _torso_h
        _arm_len = int(_torso_h * 0.95)
        _arm_dx = int(_h * 0.05 * math.cos(heading)) + _torso_w // 2 + 2
        _arm_swing_dy = int(_swing_arms * abs(math.sin(heading)))
        _arm_swing_dx = int(_swing_arms * math.cos(heading))
        pygame.draw.line(
            self.screen, color_body,
            (sx - _arm_dx, _shoulder_y + 2),
            (sx - _arm_dx - _dx + _arm_swing_dx, _shoulder_y + _arm_len + _arm_swing_dy),
            max(3, _torso_w // 5),
        )
        pygame.draw.line(
            self.screen, color_body,
            (sx + _arm_dx, _shoulder_y + 2),
            (sx + _arm_dx - _dx - _arm_swing_dx, _shoulder_y + _arm_len - _arm_swing_dy),
            max(3, _torso_w // 5),
        )

        # голова (смещается в сторону взгляда)
        _head_c = (sx + int(_h * 0.05 * math.cos(heading)), _shoulder_y - _head_r - 1)
        pygame.draw.circle(self.screen, color_body, _head_c, _head_r)
        if pose_tense > 0.5:
            pygame.draw.circle(self.screen, (200, 50, 50), _head_c, _head_r + 2, 1)
        # Куда смотрит: явный клин-взгляд от лица по heading (фидбек
        # Мастера: «не понятно куда мой персонаж смотрит»)
        _gx = _head_c[0] + int((_head_r + 7) * math.cos(heading))
        _gy = _head_c[1] + int((_head_r + 7) * math.sin(heading))
        _g_left = (
            _head_c[0] + int(_head_r * math.cos(heading - 0.5)),
            _head_c[1] + int(_head_r * math.sin(heading - 0.5)),
        )
        _g_right = (
            _head_c[0] + int(_head_r * math.cos(heading + 0.5)),
            _head_c[1] + int(_head_r * math.sin(heading + 0.5)),
        )
        pygame.draw.polygon(self.screen, color_trim, [_g_left, (_gx, _gy), _g_right])

    def _draw_floor(self, w: float, h: float, cam_x: float, cam_y: float) -> None:
        """Single-chunk floor: ромб изометрии (ADR-466)."""
        diamond = world_polygon([(0, 0, 0), (w, 0, 0), (w, h, 0), (0, h, 0)], cam_x, cam_y, SCALE)
        pygame.draw.polygon(self.screen, _COLORS["floor_dim"], diamond)

    def _draw_floors(self, floor_rects: list, cam_x: float, cam_y: float) -> None:
        """Multi-chunk floors (S80.3b): ромбы изометрии для каждого чанка."""
        for rect in floor_rects:
            ox, oy, w, h = rect[0], rect[1], rect[2], rect[3]
            diamond = world_polygon(
                [(ox, oy, 0), (ox + w, oy, 0), (ox + w, oy + h, 0), (ox, oy + h, 0)],
                cam_x,
                cam_y,
                SCALE,
            )
            pygame.draw.polygon(self.screen, _COLORS["floor_dim"], diamond)

    def _draw_walls(
        self,
        walls: List[dict],
        cam_x: float,
        cam_y: float,
        scene: PerceivedScene,
    ) -> None:
        # ADR-466: стена — проволочный объём теневого театра (низ, верх, стойки);
        # данные (x1,y1)-(x2,y2) не меняются, высота — CANDIDATE до Шага 3.2.
        for wall in walls:
            x1, y1 = self._w2s(wall["x1"], wall["y1"], cam_x, cam_y, wz=0.0)
            x2, y2 = self._w2s(wall["x2"], wall["y2"], cam_x, cam_y, wz=0.0)
            x1t, y1t = self._w2s(wall["x1"], wall["y1"], cam_x, cam_y, wz=self.WALL_HEIGHT)
            x2t, y2t = self._w2s(wall["x2"], wall["y2"], cam_x, cam_y, wz=self.WALL_HEIGHT)
            color = _COLORS["wall_visible"]
            pygame.draw.line(self.screen, color, (x1, y1), (x2, y2), 2)
            pygame.draw.line(self.screen, color, (x1t, y1t), (x2t, y2t), 2)
            pygame.draw.line(self.screen, color, (x1, y1), (x1t, y1t), 2)
            pygame.draw.line(self.screen, color, (x2, y2), (x2t, y2t), 2)

    def _draw_entities(
        self,
        entities: List[PerceivedEntity],
        cam_x: float,
        cam_y: float,
    ) -> None:
        # S81-ФИКС: Объекты рендерятся ТОЛЬКО через _draw_obstacles (top-left координаты).
        # _draw_entities использовал center-based offset (ox - ow/2), что давало
        # двойной рендер + смещение + растягивание объектов.
        # Подписи и attention-выделение перенесены в _draw_obstacles.
        pass

    # ADR-466: высота стены в метрах (CANDIDATE до авторских данных Шага 3.2)
    WALL_HEIGHT = 2.5
    # Высоты объектов (CANDIDATE): честный псевдообъём мебели; авторское
    # size.d (Шаг 3.2) приоритетнее таблицы.
    _OBJECT_HEIGHTS = {"bed": 0.6, "table": 0.75, "chair": 0.45, "bench": 0.45, "door": 2.0, "window": 1.2}
    # S81: Типы объектов, которые проходимы (не блокируют движение)
    _PASSABLE_TYPES = {"door", "door_transition", "transition", "window"}

    def _draw_obstacles(
        self,
        obstacles: List[dict],
        cam_x: float,
        cam_y: float,
        bed_occupancy: Dict[str, str],
    ) -> None:
        """Мебель — объекты с псевдообъёмом (ADR-466; Мастер 2027-01-02).
        Высота: size.d из карт, фолбэк — таблица по типу (Шаг 3.2 уточнит)."""
        # Painter's algorithm: дальние (меньше x+y) рисуются раньше ближних,
        # иначе стул «перекрывает» стол и геометрия читается перевёрнутой.
        obstacles = sorted(obstacles, key=lambda o: (o.get("x", 0) + o.get("y", 0)))
        for obj in obstacles:
            ox = obj.get("x", 0)
            oy = obj.get("y", 0)
            ow = obj.get("w", 1)
            oh = obj.get("h", 1)
            obj_type = obj.get("type", "")
            is_passable = obj.get("passability", {}).get("walk", False) or obj_type in self._PASSABLE_TYPES
            _obj_h = float(obj.get("d") or self._OBJECT_HEIGHTS.get(obj_type, 0.5))
            _faces = iso_box_faces(ox, oy, 0.0, ow, oh, _obj_h, cam_x, cam_y, SCALE)
            if is_passable:
                _c = AGGRESSION_COLORS["peaceful_interaction"]
                if obj_type in ("door", "door_transition"):
                    # Фидбек Мастера: двери выглядели странно рядом со
                    # стенами. Дверь — полотно проёма: панель высотой
                    # стены, полупрозрачная (проём читается, дверь видна).
                    _door_faces = iso_box_faces(
                        ox, oy, 0.0, max(ow, 0.6), max(oh, 0.2), self.WALL_HEIGHT * 0.92, cam_x, cam_y, SCALE
                    )
                    _surf = pygame.Surface(self.screen.get_size(), pygame.SRCALPHA)
                    for _poly in _door_faces.values():
                        pygame.draw.polygon(_surf, (*_c, 80), _poly)
                        pygame.draw.polygon(_surf, (*_c, 200), _poly, 1)
                    self.screen.blit(_surf, (0, 0))
                else:
                    for _poly in _faces.values():
                        pygame.draw.polygon(self.screen, _c, _poly, 1)
            else:
                _c_top = _COLORS["obstacle_visible"]
                _c_side = tuple(max(0, ch - 45) for ch in _c_top)
                pygame.draw.polygon(self.screen, _c_side, _faces["left"])
                pygame.draw.polygon(self.screen, _c_side, _faces["right"])
                pygame.draw.polygon(self.screen, _c_top, _faces["top"])
                pygame.draw.polygon(self.screen, _c_side, _faces["top"], 1)

            # Подпись спящего: над верхней гранью, по центру (стиль имени NPC)
            _sleeper = bed_occupancy.get(obj.get("id", ""))
            if _sleeper:
                _ns = getattr(self, "name_style", None)
                _color = _ns.token("text_muted") if _ns is not None else COLOR_TEXT_DIM
                _label = self.font_small.render(_sleeper, True, _color)
                _sx2, _sy2 = self._w2s(ox, oy, cam_x, cam_y)
                _sw2 = int(ow * SCALE)
                self.screen.blit(
                    _label,
                    (
                        _sx2 + _sw2 // 2 - _label.get_width() // 2,
                        _sy2 - int(_obj_h * SCALE) - _label.get_height() - 2,
                    ),
                )

    def _draw_npcs(
        self,
        entities: List[PerceivedEntity],
        cam_x: float,
        cam_y: float,
        focus_id: Optional[str],
        player_xy: Tuple[float, float],
        profile: ManifestationProfile = ManifestationProfile(),  # ADR-037
        dt: float = 0.016,
    ) -> dict:
        _npc_coords = {}
        # S3.15: имена NPC с активным речевым пузырём сцена НЕ рисует —
        # пузырь несёт имя сам (дубль исключён в корне, без заплаток)
        _sup = getattr(self, "suppress_names", None) or set()

        for entity in entities:
            if entity.entity_type != "npc":
                continue
            if not entity.visible:
                continue

            prev_x, prev_y, prev_z = self._prev_npc_positions.get(entity.entity_id, (entity.x, entity.y, entity.z))

            # ADR-ETKE-RENDER: Два режима интерполяции
            # 1. Macro (TraversalState): PENDING/MOVING с traversal_speed — старая логика
            # 2. Micro (ETKE-IK velocity): entity.velocity от _process_continuous_motion —
            #    предсказание позиции между idle_tick'ами (без этого DriveVector микродвижения
            #    невооружённым глазом не видны, т.к. SUBSTEP_DT крошечный)
            if entity.traversal_status in ("PENDING", "MOVING") and entity.traversal_speed > 0:
                # Macro: интерполяция к цели по скорости traversal'а
                dx, dy = entity.x - prev_x, entity.y - prev_y
                dist = (dx**2 + dy**2) ** 0.5
                step = entity.traversal_speed * dt
                if dist <= step or dist < 0.01:
                    render_x, render_y = entity.x, entity.y
                else:
                    ratio = step / dist
                    render_x, render_y = prev_x + dx * ratio, prev_y + dy * ratio
            elif entity.velocity is not None and (abs(entity.velocity[0]) > 0.01 or abs(entity.velocity[1]) > 0.01):
                # Micro: ETKE-IK velocity-based prediction.
                # Backend пишет new position + velocity каждый idle_tick.
                # Frontend экстраполирует: pos_render = pos_backend + velocity * time_since_last_tick
                # Это даёт плавное движение между idle_tick'ами.
                _vx, _vy = entity.velocity
                render_x = entity.x + _vx * dt
                render_y = entity.y + _vy * dt
            else:
                # Режим 3: LERP к целевой позиции (унификация с игроком)
                _NPC_LERP_SPEED = 1.2  # Скорость ходьбы (м/сек)
                # Отключаем порог телепортации: бэкенд может менять позицию скачком,
                # но фронтенд всегда должен плавно интерполировать к ней.
                dx, dy = entity.x - prev_x, entity.y - prev_y
                dist = (dx**2 + dy**2) ** 0.5
                if dist > 0.01:
                    step = _NPC_LERP_SPEED * dt
                    if step >= dist:
                        render_x, render_y = entity.x, entity.y
                    else:
                        ratio = step / dist
                        render_x = prev_x + dx * ratio
                        render_y = prev_y + dy * ratio
                else:
                    render_x, render_y = entity.x, entity.y

            self._prev_npc_positions[entity.entity_id] = (render_x, render_y, entity.z)
            sx, ground_sy = self._w2s(render_x, render_y, cam_x, cam_y)

            # S133: Z-projection. Спрайт и облачко смещаются вверх, земля (ground_sy) остается.
            # Z не изменяет мировую XY-позицию. Z берётся как snapshot value до аудита Temporal Pose.
            z_offset = int(entity.z * SCALE)
            sy = ground_sy - z_offset

            # The Fool v2: Моторный рендер (тупой, без эмоций)
            if entity.is_frozen:
                # ADR-141: Окаменелость — лёгкий визуальный замедлитель (пока без tint)
                pass
            if entity.is_shaking:
                _amp = int(entity.instability * 7)  # ADR-141: Радикальное усиление дрожи (было 6)
                sx += random.randint(-_amp, _amp)
                sy += random.randint(-_amp, _amp)

            # ADR-141: Stagger — пошатывание при боли/шоке (вертикальная просадка позы)
            if entity.instability > 0.5:
                sy += int(entity.instability * 4)  # Проседание корпуса вниз

            is_focused = entity.entity_id == focus_id

            # S176 FIX: Базовый размер NPC уменьшен на 20% для баланса
            npc_size = 90 if is_focused else 76
            radius = npc_size // 2
            # FEAT-01 (решение Мастера 2026-12-10): тело спящего не рисуется —
            # игрок видит кровать + лейбл «Имя — спит» (M4/focus_renderer) и
            # может фокусироваться/кликать как по NPC. Спрайт/heading/gaze
            # пропускаются, координаты регистрируются штатно (лейблы/фокус).
            if getattr(entity, "body_hidden", False):
                # FEAT-01 (доп. решение Мастера): белый контур выделения — и по скрытому телу
                if is_focused:
                    pygame.draw.circle(self.screen, (255, 255, 255), (sx, sy), npc_size // 2 + 2, 2)
                _npc_coords[entity.entity_id] = {"sx": sx, "sy": sy, "radius": radius}
                continue

            # NEW-SPATIAL-003 FIX: LERP сглаживание для body_heading (убирает дёрганье спрайтов)
            _target_heading = getattr(entity, "body_heading", 1.5708)
            _prev_heading = self._prev_npc_headings.get(entity.entity_id, _target_heading)
            _diff = (_target_heading - _prev_heading + math.pi) % (2 * math.pi) - math.pi
            _heading = _prev_heading + _diff * 0.15
            self._prev_npc_headings[entity.entity_id] = _heading

            # S168: Pose Tense - визуализация напряжения тела
            _pose_tense = getattr(entity, "pose_tense", 0.0)

            # ADR-466 + вердикт Мастера (2027-01-02): фигура из частей —
            # голова/торс/руки/ноги, свой рост (height_m) и пол (силуэт).
            if _pose_tense > 0.5 or is_focused:
                _body_color = _COLORS["npc_focused"] if is_focused else (200, 50, 50)
            else:
                _body_color = _COLORS["npc_body"]
            _walking = (
                entity.traversal_status in ("PENDING", "MOVING")
                or bool(entity.velocity and (abs(entity.velocity[0]) > 0.01 or abs(entity.velocity[1]) > 0.01))
            )
            self._draw_figure(
                sx,
                sy,
                _heading,
                _body_color,
                _COLORS["npc_focused"],
                height_m=getattr(entity, "height_m", 0.0) or 1.7,
                gender=getattr(entity, "gender", ""),
                shadow_radius=radius,
                pose_tense=_pose_tense,
                walking=_walking,
                walk_phase=self._anim_t * 9.0,
            )
            if is_focused:
                pygame.draw.ellipse(
                    self.screen,
                    (255, 255, 255),
                    pygame.Rect(sx - radius, sy - int(1.8 * SCALE), radius * 2, int(1.8 * SCALE)),
                    1,
                )

            # Имя по confidence; S3.8: цвет — из мирового стиля верстака
            # (name_style), фоллбэк — прежние семантические литералы;
            # S3.15: подавление при активном пузыре
            if entity.display_name and entity.display_name not in _sup:
                _blur = getattr(entity, "blur_intensity", 0.0)
                _ns = getattr(self, "name_style", None)
                # S169: Эффект "незнакомца" - приглушённое имя
                if _blur > 0.4:
                    name_color = _ns.token("text_muted") if _ns else (150, 150, 150)
                    label = self.font_small.render(entity.display_name, True, name_color)
                    label.set_alpha(150)
                else:
                    if _ns is not None:
                        name_color = _ns.token("text_primary") if is_focused else _ns.token("text_muted")
                    else:
                        name_color = (255, 255, 255) if is_focused else COLOR_TEXT_DIM
                    label = self.font_small.render(entity.display_name, True, name_color)

                self.screen.blit(label, (sx - label.get_width() // 2, sy - radius - 16))

            _npc_coords[entity.entity_id] = {"sx": sx, "sy": sy, "radius": radius}

            # Inference badges — маленькие индикаторы
            self._draw_inference_badges(entity, sx, sy + radius + 4)

            # П3 (вердикт Мастера 2026-12-29 «всё одобряю», ТЗ PROBE-01 §17.15):
            # полоска ОЗ под НПС + слово шкалы. hp None = данные не дошли —
            # не рисуем (неизвестность не маскируется «Здоров»); body_hidden
            # (спящий на кровати) — тела нет, бейджа нет. Смещение — ниже
            # манифест-зоны (focus_renderer.draw_manifestations рисует текст
            # на sy+radius+14; полоска не должна под ним прятаться).
            if getattr(entity, "hp", None) is not None and not getattr(entity, "body_hidden", False):
                _hp_y = sy + radius + 14 + self.font_small.get_height() + 2
                self._draw_hp_bar(entity, sx, _hp_y)

            # BUG-S120.3: Текст проявлений рисуется выше (ADR-MANIFEST), квадраты убраны
            # BUG-P1-01: Рисуем конус взгляда (сектор) по body_heading
            if hasattr(entity, "body_heading"):
                _gaze_avoidance = getattr(entity, "gaze_avoidance", 0.0)

                # S168: Gaze Avoidance - конус взгляда отворачивается от игрока
                if _gaze_avoidance > 0.5:
                    _angle_to_player = math.atan2(player_xy[1] - entity.y, player_xy[0] - entity.x)
                    _heading = _angle_to_player + math.pi  # Смотрим строго в противоположную сторону
                    gaze_color = (150, 150, 150, 60)  # Серый отворот
                else:
                    # NEW-SPATIAL-003 FIX: Используем LERP-сглаженный _heading вместо сырого entity.body_heading
                    _heading = _heading
                    gaze_color = (255, 255, 80, 60)  # Полупрозрачный жёлтый

                gaze_surface = pygame.Surface((100, 100), pygame.SRCALPHA)
                _cone_radius = 40
                _cone_width = math.pi / 4  # 45 градусов
                _points = [(50, 50)]  # центр
                _start_a = _heading - _cone_width / 2
                _step = _cone_width / 10
                for i in range(11):
                    _a = _start_a + i * _step
                    _points.append(
                        (
                            50 + math.cos(_a) * _cone_radius,
                            50 + math.sin(_a) * _cone_radius,
                        )
                    )
                pygame.draw.polygon(gaze_surface, gaze_color, _points)
                self.screen.blit(gaze_surface, (sx - 50, sy - 50))

            # Спринт 30: Сохраняем визуальную позицию (после интерполяции), а не сырую позицию тика,
            # чтобы на следующем кадре непрерывное движение продолжилось, а не началось с начала
            # S134.3: Сохраняем Z (0.0 для игрока/объектов без Z), чтобы избежать ValueError.
            _ent_z = getattr(entity, "z", 0.0)
            self._prev_npc_positions[entity.entity_id] = (render_x, render_y, _ent_z)

            # Отслеживание наведения мыши (для тултипов) — используем экранные координаты
            _mouse_x, _mouse_y = pygame.mouse.get_pos()
            if abs(_mouse_x - sx) < 25 and abs(_mouse_y - sy) < 25:
                self._hover_npc_id = entity.entity_id

            # Рисуем тултип наблюдения при наведении (hover_text уже на русском из API)
            if self._hover_npc_id == entity.entity_id and entity.perception_cues:
                for _cue in entity.perception_cues:
                    _txt = _cue.get("hover_text") or _cue.get("cue_key", "...")
                    _font = self.font_tooltip
                    _surf = _font.render(_txt, True, (255, 255, 230))  # Тёплый белый для тултипов
                    self.screen.blit(_surf, (sx - _surf.get_width() // 2, sy - 30))
                    break  # Показываем только первый (самый важный) cue

        return _npc_coords

    def _draw_mood_icons(self, tags: list, sx: int, sy: int) -> None:
        """Рисует иконки наблюдаемых физических проявлений (ADR-MANIFEST).
        tags: список строк вида 'manifest:tense', 'manifest:rigid' и т.д.
        """
        # Смещение по X, чтобы иконки не накладывались на inference_badges
        # inference_badges рисуются от sx с шагом 8.
        # Допустим, максимум 5 бейджей. Тогда стартовая X для иконок = sx + 40.
        _x_offset = 40

        _icon_map = {
            "manifest:tense": self._draw_tense_icon,
            "manifest:rigid": self._draw_rigid_icon,
            "manifest:unstable": self._draw_unstable_icon,
            "manifest:restless": self._draw_restless_icon,
            "manifest:suffering": self._draw_suffering_icon,
            "manifest:alert": self._draw_alert_icon,
        }

        for tag in tags:
            # Нормализуем тег: 'MANIFEST_TENSE' -> 'manifest:tense'
            _norm_tag = f"manifest:{tag.replace('MANIFEST_', '').lower()}" if tag.startswith("MANIFEST_") else tag
            draw_fn = _icon_map.get(_norm_tag)
            if draw_fn:
                draw_fn(sx + _x_offset, sy)
                _x_offset += 12  # Шаг между иконками

    def _draw_tense_icon(self, x: int, y: int) -> None:
        """Напряжение: маленький квадрат."""
        pygame.draw.rect(self.screen, (180, 180, 130), (x, y, 6, 6))

    def _draw_rigid_icon(self, x: int, y: int) -> None:
        """Окаменелость: прямоугольник."""
        pygame.draw.rect(self.screen, (140, 155, 185), (x, y, 4, 8))

    def _draw_unstable_icon(self, x: int, y: int) -> None:
        """Дрожь: зигзаг."""
        points = [(x, y + 4), (x + 2, y), (x + 4, y + 8), (x + 6, y + 2)]
        pygame.draw.lines(self.screen, (160, 150, 140), False, points, 1)

    def _draw_restless_icon(self, x: int, y: int) -> None:
        """Суета: два кружка."""
        pygame.draw.circle(self.screen, (185, 160, 120), (x, y), 2)
        pygame.draw.circle(self.screen, (185, 160, 120), (x + 4, y + 4), 2)

    def _draw_suffering_icon(self, x: int, y: int) -> None:
        """Страдание: крестик."""
        pygame.draw.line(self.screen, (130, 110, 100), (x, y), (x + 6, y + 6), 1)
        pygame.draw.line(self.screen, (130, 110, 100), (x + 6, y), (x, y + 6), 1)

    def _draw_alert_icon(self, x: int, y: int) -> None:
        """Внимание: треугольник."""
        points = [(x + 3, y), (x, y + 6), (x + 6, y + 6)]
        pygame.draw.polygon(self.screen, (200, 200, 160), points)

    def _draw_inference_badges(self, entity: PerceivedEntity, sx: int, sy: int) -> None:
        """Рисует маленькие цветные точки для поведенческих выводов"""
        badge_map = {
            "combat": AGGRESSION_COLORS["combat"],
            "armed": AGGRESSION_COLORS["armed"],
            "active_aggression": AGGRESSION_COLORS["active_aggression"],
            "potential_aggression": AGGRESSION_COLORS["potential_aggression"],
            "potentially_hostile": AGGRESSION_COLORS["potentially_hostile"],
            "communication": AGGRESSION_COLORS["communication"],
            "peaceful_interaction": AGGRESSION_COLORS["peaceful_interaction"],
            "friendly_action": AGGRESSION_COLORS["friendly_action"],
        }

        x_offset = 0
        for inf in entity.inferences:
            color = badge_map.get(inf.inference_type)
            if color and inf.confidence > 0.4:
                pygame.draw.circle(self.screen, color, (sx + x_offset, sy), 3)
                x_offset += 8

    # П3: геометрия полоски ОЗ (константы — стиль окрестности имён/бейджей)
    _HP_BAR_W = 36
    _HP_BAR_H = 4

    def _draw_hp_bar(self, entity: PerceivedEntity, sx: int, sy: int) -> None:
        """П3 (ТЗ PROBE-01 §17.15): полоска ОЗ под НПС + слово шкалы рядом.

        Шкала слов — данные (i18n.HEALTH_SCALE), одна для UI и ответов НПС;
        цифры игроку не показываются (вердикт Мастера 2026-12-28: слова вместо
        цифр; цифры — только симуляция/PROBE state_diff). Полоска — пропорция
        hp/max_hp; нет max_hp (None) — слово без полоски (доля не вычислима).
        """
        hp = float(entity.hp or 0)
        max_hp = getattr(entity, "max_hp", None)
        word = health_word(entity.hp, max_hp)
        if not word:
            return

        _w, _h = self._HP_BAR_W, self._HP_BAR_H
        _x = sx - _w // 2
        if max_hp and max_hp > 0:
            # Подложка + доля: тёмная база, тело полоски — приглушённый бордовый
            # (без «весёлых» зелёных/красных — стиль серо-приглушённой игры).
            pygame.draw.rect(self.screen, (40, 36, 34), (_x, sy, _w, _h), border_radius=2)
            _frac = max(0.0, min(1.0, hp / float(max_hp)))
            _fill_w = max(2, int(_w * _frac)) if _frac > 0 else 0
            if _fill_w:
                pygame.draw.rect(self.screen, (150, 60, 50), (_x, sy, _fill_w, _h), border_radius=2)

        _label = self.font_tooltip.render(word, True, (170, 160, 155))
        self.screen.blit(_label, (sx - _label.get_width() // 2, sy + _h + 2))

    def _draw_player(
        self,
        xy: Tuple[float, float],
        cam_x: float,
        cam_y: float,
        facing: float,
    ) -> dict:
        # ADR-466 + вердикт Мастера: игрок — та же фигура из частей
        # (симметрия онтологии: игрок и NPC — одно тело).
        sx, sy = self._w2s(xy[0], xy[1], cam_x, cam_y, wz=0.0)
        _avatar_g = str(getattr(self, "player_gender", "") or "")
        _avatar_h = float(getattr(self, "player_height_m", 0.0) or 0.0)
        self._draw_figure(
            sx,
            sy,
            facing,
            _COLORS["player_body"],
            (200, 230, 255),
            height_m=_avatar_h if _avatar_h > 0.1 else 1.7,
            gender=_avatar_g,
            shadow_radius=16,
            walking=getattr(self, "player_walking", False),
            walk_phase=self._anim_t * 9.0,
        )
        return {"sx": sx, "sy": sy, "radius": 16}

    def _draw_hud(self, scene: PerceivedScene) -> None:
        """Отрисовывает текстовый HUD поверх карты"""
        y = 10
        sw = self.screen.get_width()

        # Audio events — верхний левый
        for audio in scene.audio_events:
            text = f"[{audio.description}]"
            if audio.direction:
                text += f" ({audio.direction})"
            surf = self.font_audio.render(text, True, _COLORS["text_audio"])
            self.screen.blit(surf, (10, y))
            y += 18

        # Body state — нижний левый
        sh = self.screen.get_height()
        y = sh - 10 - len(scene.player_body_state) * 18 - 20
        for state in scene.player_body_state:
            surf = self.font_body.render(state, True, _COLORS["text_body"])
            self.screen.blit(surf, (10, y))
            y += 18

        # Environment — нижний правый
        env_parts = []
        if scene.environment.light_perceived:
            env_parts.append(scene.environment.light_perceived)
        if scene.environment.noise_perceived:
            env_parts.append(scene.environment.noise_perceived)
        if scene.environment.smell_perceived:
            env_parts.append(scene.environment.smell_perceived)
        if env_parts:
            env_text = " | ".join(env_parts)
            surf = self.font_small.render(env_text, True, _COLORS["text_environment"])
            self.screen.blit(surf, (sw - surf.get_width() - 10, sh - 24))
