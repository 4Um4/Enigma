"""
path: /frontend/focus_renderer.py
Назначение: Рендерер Первого когнитивного слоя (Фокус). Рисует поверх мира (Слой 0).
Отвечает за Speech Bubbles, manifestations и input bubble.
Зависимости: pygame, constants
Основные сущности: FocusRenderer
"""

import math
import random
from typing import Optional

import pygame
from constants import COLOR_MANIFEST_DEFAULT
from i18n import activity_ru, t  # noqa: E402  # M4: лейблы состояний; П3: занятия


class FocusRenderer:
    """Рисует элементы фокуса внимания поверх сцены."""

    def __init__(self, font_small: pygame.font.Font):
        self.font_small = font_small
        self._activity_cache = {}  # S165: Кэш для отслеживания смены активности
        self._activity_timers = {}  # S165: Таймеры исчезновения маркеров

    def draw_manifestations(self, screen: pygame.Surface, npc_coords: dict, manifest_indicators: dict) -> None:
        """Отрисовка наблюдаемых физических проявлений (текст под именем)."""
        if not manifest_indicators:
            return

        for npc_id, coords in npc_coords.items():
            _manif = manifest_indicators.get(npc_id)
            if _manif and _manif.get("text"):
                _manif_text = _manif.get("text", "")
                _manif_color = _manif.get("color", COLOR_MANIFEST_DEFAULT)
                _manif_surf = self.font_small.render(_manif_text, True, _manif_color)
                screen.blit(
                    _manif_surf, (coords["sx"] - _manif_surf.get_width() // 2, coords["sy"] + coords["radius"] + 14)
                )

    # C3-A2-UI-1: Intent labels for addressing indicators (reuses i18n pattern)
    _ADDRESSING_INTENT_LABELS = {
        "talk": "хочет поговорить",
        "warn": "хочет предупредить",
        "trade": "хочет предложить сделку",
        "offer_job": "предлагает работу",
        "request_service": "просит об услуге",
        "help": "хочет помочь",
        "report": "хочет сообщить",
        "intimidate": "угрожает",
    }
    _COLOR_ADDRESSING = (100, 200, 255)  # Cyan-blue — distinct from manifest grey

    def draw_addressing_indicators(self, screen: pygame.Surface, npc_coords: dict, addressing_indicators: dict) -> None:
        """C3-A2-UI-1: Отрисовка обращений NPC к игроку.

        Отдельно от manifestations (не смешивать). Поддерживает несколько
        одновременных обращений (разные NPC) и несколько событий одного NPC.
        Не использует речевые пузыри. Не удаляет события при отсутствии NPC.
        """
        if not addressing_indicators:
            return

        # Build reverse lookup: npc_id → list of addressing events
        _npc_addressing: dict = {}
        for _eid, _addr in addressing_indicators.items():
            _npc_id = _addr.get("npc_id", "")
            if _npc_id:
                _npc_addressing.setdefault(_npc_id, []).append(_addr)

        for _npc_id, _coords in npc_coords.items():
            _addrs = _npc_addressing.get(_npc_id)
            if not _addrs:
                continue

            # Render each addressing event as a distinct text indicator
            for _i, _addr in enumerate(_addrs):
                _intent = _addr.get("intent", "")
                _text = self._ADDRESSING_INTENT_LABELS.get(_intent, "обращается")
                _surf = self.font_small.render(_text, True, self._COLOR_ADDRESSING)
                # Above NPC, offset for multiple events on same NPC
                _y_offset = _coords["sy"] - _coords["radius"] - 20 - (_i * 18)
                screen.blit(_surf, (_coords["sx"] - _surf.get_width() // 2, _y_offset))

    def draw_action_markers(self, screen: pygame.Surface, npc_coords: dict, entities: list) -> None:
        """S163/S165: Отрисовка пиктограмм действий над NPC (Закон Локальности и Временности)."""
        _activity_map = {
            "working": (180, 180, 180),
            "eating": (200, 180, 100),
            "talking": (100, 180, 100),
            "walking": (150, 150, 200),
            # M4-b: реальный словарь activity бэкенда (живой замер
            # 2026-12-09: serving_tables/innkeeping/drinking/resting/
            # observing) — без этих ключей S165-вспышки не работают.
            # Иконки — существующие ветки, поведение таймера прежнее.
            "serving_tables": (200, 180, 100),
            "innkeeping": (180, 180, 180),
            "drinking": (100, 180, 200),
            "resting": (150, 160, 170),
            "observing": (150, 150, 200),
            "idle": None,
        }
        _now = pygame.time.get_ticks()

        for entity in entities:
            if entity.entity_type != "npc" or not entity.visible:
                continue

            _coords = npc_coords.get(entity.entity_id)
            if not _coords:
                continue

            # M4: устойчивое состояние сна — постоянный текстовый лейбл,
            # БЕЗ S165-таймера, до смены активности (аудит H.4: sleeping
            # и going_to_sleep; перевод уже есть в i18n).
            _trav_active = getattr(entity, "traversal_status", "IDLE") in (
                "PENDING",
                "MOVING",
            )  # FEAT-01: лейбл сна не едет с интерполяцией
            if getattr(entity, "activity", "idle") in ("sleeping", "going_to_sleep") and not _trav_active:
                _lbl = self.font_small.render(t("act:sleeping"), True, (150, 150, 200))
                screen.blit(_lbl, (_coords["sx"] - _lbl.get_width() // 2, _coords["sy"] - _coords["radius"] - 32))
                continue

            # M3: устойчивое состояние — постоянный маркер БЕЗ S165-таймера.
            # in_transition = NPC стоит в дверном проёме (boundary_dwell).
            # Унификация с M4: устойчивые состояния — постоянные лейблы,
            # моментальные — таймерные.
            if getattr(entity, "in_transition", False):
                _sx = _coords["sx"]
                _sy = _coords["sy"] - _coords["radius"] - 32
                _icon_surf = pygame.Surface((16, 16), pygame.SRCALPHA)
                _phase = (_now % 800) / 800.0 * 2 * math.pi
                _step = int(_phase / math.pi) % 2
                pygame.draw.rect(_icon_surf, (150, 150, 200, 255), (4, 8, 4, 2) if _step == 0 else (10, 8, 4, 2))
                screen.blit(_icon_surf, (_sx - 8, _sy - 8))
                continue

            _activity = getattr(entity, "activity", "idle")

            # П3 (вердикт Мастера 2026-12-29, ТЗ PROBE-01 §17.15): постоянный
            # словесный индикатор занятия в игре — те же слова, что показывал
            # PROBE activity-overlay (закон симметрии: что видно в кадре пробы,
            # видно и в игре). idle не подписываем — «без дела» над каждым
            # свободным NPC превращает лейбл в шум. sleeping/going_to_sleep и
            # in_transition имеют собственные постоянные маркеры выше.
            if (
                _activity not in ("idle", "sleeping", "going_to_sleep")
                and not getattr(entity, "in_transition", False)
            ):
                _act_lbl = self.font_small.render(activity_ru(_activity), True, (150, 150, 170))
                _lbl_y = _coords["sy"] - _coords["radius"] - 46
                screen.blit(_act_lbl, (_coords["sx"] - _act_lbl.get_width() // 2, _lbl_y))

            # S165: Запускаем таймер только при смене активности
            if _activity != self._activity_cache.get(entity.entity_id):
                if _activity in _activity_map and _activity_map[_activity] is not None:
                    self._activity_timers[entity.entity_id] = _now + 1000  # Живёт 1 секунду
                self._activity_cache[entity.entity_id] = _activity

            # Рисуем, если таймер активен
            if _now < self._activity_timers.get(entity.entity_id, 0):
                # Fail-open цвет: None (idle-заглушка в таблице) или неизвестный
                # ключ не должны ронять кадр (TypeError *None). Дефолт — серый.
                _color = _activity_map.get(_activity) or (160, 160, 160)
                _sx = _coords["sx"]
                _sy = _coords["sy"] - _coords["radius"] - 32

                # Плавное исчезновение в последние 0.2 секунды
                _time_left = self._activity_timers[entity.entity_id] - _now
                if _time_left < 200:
                    _alpha = int(255 * (_time_left / 200.0))
                else:
                    _alpha = 255

                # S167: Микро-анимации действий (плавный синусоидальный цикл)
                _anim_phase = (_now % 800) / 800.0 * 2 * math.pi
                _anim_offset = math.sin(_anim_phase) * 4  # Амплитуда 4 пикселя

                _icon_surf = pygame.Surface((16, 16), pygame.SRCALPHA)

                if _activity == "working":
                    # Молоток: черенок + головка, двигается вверх-вниз
                    pygame.draw.line(_icon_surf, (*_color, _alpha), (8, 8), (8, 8 + _anim_offset), 2)
                    pygame.draw.rect(_icon_surf, (*_color, _alpha), (5, 4 + _anim_offset, 6, 4))
                elif _activity == "eating":
                    # Кружка: эллипс + ручка, поднимается ко рту
                    pygame.draw.ellipse(_icon_surf, (*_color, _alpha), (4, 6, 8, 8))
                    pygame.draw.arc(_icon_surf, (*_color, _alpha), (10, 6, 6, 6), 4.7, 7.8, 2)
                    screen.blit(_icon_surf, (_sx - 8, _sy - 8 - _anim_offset))
                    return
                elif _activity == "walking":
                    # Следы: два прямоугольника, пульсирующие по фазе
                    _step = int(_anim_phase / math.pi) % 2
                    pygame.draw.rect(_icon_surf, (*_color, _alpha), (4, 8, 4, 2) if _step == 0 else (10, 8, 4, 2))
                else:
                    # Базовый квадрат (fallback)
                    pygame.draw.rect(_icon_surf, (*_color, _alpha), (5, 5, 6, 6))

                screen.blit(_icon_surf, (_sx - 8, _sy - 8))

    def _wrap_bubble_text(self, text: str, max_w: int, max_lines: int) -> list:
        """Единый перенос текста пузыря по ширине; на лимите строк — многоточие по границе предложения."""
        _words = text.split(" ")
        _lines = []
        _cur = ""
        for _w in _words:
            _test = (_cur + " " + _w).strip()
            if self.font_small.size(_test)[0] <= max_w:
                _cur = _test
            else:
                if _cur:
                    _lines.append(_cur)
                _cur = _w
        if _cur:
            _lines.append(_cur)
        if len(_lines) > max_lines:
            _combined = " ".join(_lines[:max_lines])
            _last_sent = max(_combined.rfind("."), _combined.rfind("!"), _combined.rfind("?"), _combined.rfind("—"))
            if _last_sent > len(_combined) // 2:
                _words2 = _combined[: _last_sent + 1].split(" ")
                _lines = []
                _cur2 = ""
                for _w2 in _words2:
                    _test2 = (_cur2 + " " + _w2).strip()
                    if self.font_small.size(_test2)[0] <= max_w:
                        _cur2 = _test2
                    else:
                        if _cur2:
                            _lines.append(_cur2)
                        _cur2 = _w2
                if _cur2:
                    _lines.append(_cur2)
            else:
                _lines = _lines[:max_lines]
                _lines[-1] = _lines[-1].rstrip(" ,—") + "…"
        return _lines

    def draw_bubbles(
        self,
        screen: pygame.Surface,
        npc_coords: dict,
        speech_bubbles: dict,
        player_coords: dict,
        player_speech: Optional[dict],
    ) -> None:
        """Отрисовка речевых облачков с разрешением коллизий."""
        _pending_bubbles = []

        # NPC Bubbles
        if speech_bubbles:
            for npc_id, coords in npc_coords.items():
                _bubble_data = speech_bubbles.get(npc_id)
                if _bubble_data:
                    _age = pygame.time.get_ticks() - _bubble_data["tick"]
                    if _age < 6000:
                        if _age < 200:
                            _alpha = int(255 * (_age / 200.0))  # Fade-in 0.2 сек
                        elif _age < 5000:
                            _alpha = 255  # Удержание
                        else:
                            _alpha = int(255 * (1.0 - (_age - 5000) / 1000.0))  # Fade-out 1.0 сек
                        _btxt = _bubble_data["text"]
                        _max_w = 180
                        _max_lines = 10
                        _line_h = self.font_small.get_height() + 2
                        _lines = self._wrap_bubble_text(_btxt, _max_w, _max_lines)
                        _bub_h = len(_lines) * _line_h + 10
                        _bub_w = max(self.font_small.size(line)[0] for line in _lines) + 14 if _lines else 40
                        _bub_x = coords["sx"] - _bub_w // 2
                        _bub_y = coords["sy"] - coords["radius"] - 22 - _bub_h
                        # S162: Epistemic Honesty - проброс параметров восприятия
                        _clarity = _bubble_data.get("auditory_clarity", 1.0)
                        _delivery = _bubble_data.get("delivery_type", "NORMAL")
                        # Прозрачность зависит от того, насколько чётко игрок услышал текст
                        _final_alpha = int(_alpha * max(0.2, _clarity))
                        _pending_bubbles.append(
                            {
                                "x": _bub_x,
                                "y": _bub_y,
                                "w": _bub_w,
                                "h": _bub_h,
                                "lines": _lines,
                                "alpha": _final_alpha,
                                "delivery_type": _delivery,
                                "is_player": False,
                                "auditory_clarity": _clarity,
                                "is_slam": _bubble_data.get("attention_weight", 0.0) >= 1.0,
                            }
                        )

        # Player Bubble
        if player_speech:
            _age = pygame.time.get_ticks() - player_speech["tick"]
            if _age < 4000:
                if _age < 200:
                    _alpha = int(255 * (_age / 200.0))  # Fade-in 0.2 сек
                elif _age < 3000:
                    _alpha = 255  # Удержание
                else:
                    _alpha = int(255 * (1.0 - (_age - 3000) / 1000.0))  # Fade-out 1.0 сек
                _btxt = player_speech["text"]
                _max_w = 180
                _max_lines = 2
                _line_h = self.font_small.get_height() + 2
                _lines = self._wrap_bubble_text(_btxt, _max_w, _max_lines)
                _bub_h = len(_lines) * _line_h + 10
                _bub_w = max(self.font_small.size(line)[0] for line in _lines) + 14 if _lines else 40
                _bub_x = player_coords["sx"] - _bub_w // 2
                _bub_y = player_coords["sy"] - 28 - _bub_h
                # Игрок всегда слышит себя чётко
                _pending_bubbles.append(
                    {
                        "x": _bub_x,
                        "y": _bub_y,
                        "w": _bub_w,
                        "h": _bub_h,
                        "lines": _lines,
                        "alpha": _alpha,
                        "delivery_type": "NORMAL",
                        "is_player": True,
                    }
                )

        if _pending_bubbles:
            self._resolve_and_draw_bubbles(screen, _pending_bubbles)

    def _resolve_and_draw_bubbles(self, screen: pygame.Surface, bubbles: list) -> None:
        """Алгоритм Relaxation для расталкивания речевых облачков (AABB collision)."""
        for _ in range(5):
            for i in range(len(bubbles)):
                for j in range(i + 1, len(bubbles)):
                    b1 = bubbles[i]
                    b2 = bubbles[j]
                    overlap_x = min(b1["x"] + b1["w"], b2["x"] + b2["w"]) - max(b1["x"], b2["x"])
                    overlap_y = min(b1["y"] + b1["h"], b2["y"] + b2["h"]) - max(b1["y"], b2["y"])

                    if overlap_x > 0 and overlap_y > 0:
                        if overlap_x < overlap_y:
                            push = overlap_x / 2 + 1
                            if b1["x"] < b2["x"]:
                                b1["x"] -= push
                                b2["x"] += push
                            else:
                                b1["x"] += push
                                b2["x"] -= push
                        else:
                            push = overlap_y / 2 + 1
                            if b1["y"] < b2["y"]:
                                b1["y"] -= push
                                b2["y"] += push
                            else:
                                b1["y"] += push
                                b2["y"] -= push

        _line_h = self.font_small.get_height() + 2
        # S3.8: мировой стиль (верстак, окно Журнала); None = литералы
        _sty = getattr(self, "style", None)
        _ws = _sty.world_style() if _sty is not None else None

        def _tok(name: str, fallback):
            return _ws.token(name) if _ws is not None else fallback

        for bub in bubbles:
            _bub_x = int(bub["x"])
            _bub_y = int(bub["y"])
            _bub_w = int(bub["w"])
            _bub_h = int(bub["h"])
            _alpha = int(bub["alpha"])
            _is_player = bub.get("is_player", False)
            _delivery = bub.get("delivery_type", "NORMAL")
            _clarity = bub.get("auditory_clarity", 1.0)

            _is_slam = bub.get("is_slam", False)

            _bg = pygame.Surface((_bub_w, _bub_h), pygame.SRCALPHA)
            # S3.8: цвета пузырей — мировой стиль (вердикт Мастера:
            # «копируют общий стиль»). SHOUT-красный и SLAM-белый —
            # семантика восприятия, литералы сохранены намеренно.
            if _is_player:
                if _ws is not None:
                    _prgb, _pa = _sty.world_cta("player_bubble", (15, 30, 50))
                else:
                    _prgb, _pa = (15, 30, 50), 210
                _bg.fill((*_prgb, int(_alpha * _pa / 255)))
                _border_color = (*_tok("border_accent", (80, 160, 240)), _alpha)
                _text_color = _tok("text_primary", (200, 230, 255))
            else:
                if _ws is not None:
                    _brgb, _ba = _sty.world_backdrop()
                else:
                    _brgb, _ba = (25, 25, 45), 210
                _bg.fill((*_brgb, int(_alpha * _ba / 255)))
                _border_color = (*_tok("border", (160, 170, 220)), _alpha)
                if _delivery == "SHOUT":
                    _text_color = (255, 80, 80)  # семантика крика
                    _border_color = (255, 50, 50, _alpha)
                elif _delivery == "WHISPER":
                    _text_color = _tok("text_muted", (160, 160, 160))
                else:
                    _text_color = _tok("text_primary", (255, 255, 255))
            # S3.14: штукатурка на мировых пузырях (все подложки текста)
            if _sty is not None:
                _sty.apply_texture(_bg, _bg.get_width(), _bg.get_height())

            # S170: SLAM-события масштабируются на 1.2x и получают жёсткую рамку
            if _is_slam:
                _border_color = (255, 255, 255, _alpha)
                pygame.draw.rect(_bg, _border_color, _bg.get_rect(), 3, border_radius=4)
            else:
                pygame.draw.rect(_bg, _border_color, _bg.get_rect(), 1, border_radius=4)

            screen.blit(_bg, (_bub_x, _bub_y))
            for _li, _ll in enumerate(bub["lines"]):
                # S169: Epistemic Honesty - рваный текст при плохой слышимости
                if not _is_player and _clarity < 0.5:
                    _ragged_ll = "".join([c if random.random() < (_clarity + 0.2) else "." for c in _ll])
                else:
                    _ragged_ll = _ll

                _ls = self.font_small.render(_ragged_ll, True, _text_color)
                _la = _ls.copy()
                _la.set_alpha(_alpha)
                # S3.17: центровка — строка по горизонтали пузыря и по
                # середине своего межстрочного слота (leading/2 вниз)
                _lead = getattr(self.font_small, "leading", lambda: 0)()
                screen.blit(
                    _la, (_bub_x + (_bub_w - _la.get_width()) // 2, _bub_y + 5 + _li * _line_h + max(0, _lead) // 2)
                )
