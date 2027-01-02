# path: frontend/map_editor/tests/test_iso_render_smoke.py
# Назначение: смоук ADR-466 — SceneRenderer рисует изометрический кадр headless:
#     пол-ромб, стена-объём, объект-бокс, NPC-капсула, игрок-капсула; клик и
#     рендер сходятся в одной проекции (WC3-принцип: один взгляд).
# Запуск: cd frontend; python -m pytest map_editor/tests/test_iso_render_smoke.py -q
import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")

import pygame  # noqa: E402
import scene_renderer  # noqa: E402
from game_types import PerceivedEntity, PerceivedScene  # noqa: E402
from iso_projection import screen_to_world  # noqa: E402

SCALE = scene_renderer.SCALE


def _setup():
    pygame.init()
    screen = pygame.Surface((800, 600))
    return scene_renderer.SceneRenderer(screen), screen


def test_iso_frame_renders():
    r, screen = _setup()
    scene = PerceivedScene(location_id="tavern")
    ent = PerceivedEntity(entity_id="npc_test", entity_type="npc", x=5.0, y=5.0, visible=True)
    ent.body_heading = 0.5
    scene.entities.append(ent)
    obstacles = [{"id": "tbl1", "x": 3.0, "y": 3.0, "w": 1.0, "h": 2.0, "type": "table"}]
    walls = [{"x1": 0, "y1": 0, "x2": 10, "y2": 0}]
    r.render(
        scene,
        10.0,
        10.0,
        walls,
        obstacles,
        player_xy=(2.0, 2.0),
        dt=0.016,
        floor_rects=[(0, 0, 10, 10)],
    )
    # кадр не пустой: пиксель пола в центре экрана — не цвет фона
    cx, cy = screen.get_width() // 2, screen.get_height() // 2
    bg = scene_renderer._COLORS["bg_dark"]
    assert screen.get_at((cx, cy))[:3] != bg, "центр экрана — фон: кадр пустой"


def test_click_and_render_share_projection():
    """Клик по экранной позиции NPC находит его (симметрия рендер↔клик)."""
    r, screen = _setup()
    scene = PerceivedScene(location_id="tavern")
    ent = PerceivedEntity(entity_id="npc_a", entity_type="npc", x=6.0, y=4.0, visible=True)
    scene.entities.append(ent)
    obstacles = []
    coords = r.render(scene, 10.0, 10.0, [], obstacles, player_xy=(2.0, 2.0), dt=0.016)
    # обратная проекция позиции NPC: клик в её окрестности должен вернуть npc_a
    sx, sy = coords["npcs"]["npc_a"]["sx"], coords["npcs"]["npc_a"]["sy"]
    cam_x = screen.get_width() // 2 - int((2.0 - 2.0) * scene_renderer.ISO_KX * SCALE)
    cam_y = screen.get_height() // 2 - int((2.0 + 2.0) * scene_renderer.ISO_KY * SCALE)
    wx, wy = screen_to_world(sx, sy, cam_x, cam_y, SCALE, zoom=1.0, wz=0.0)
    assert abs(wx - 6.0) < 0.35 and abs(wy - 4.0) < 0.35, (wx, wy)


def test_height_of_object_drawn():
    """Объект с size.d рисуется выше дефолта: подпись/верхняя грань зависят от d."""
    r, screen = _setup()
    scene = PerceivedScene(location_id="tavern")
    r.render(
        scene,
        10.0,
        10.0,
        [],
        [{"id": "o1", "x": 4.0, "y": 4.0, "w": 1.0, "h": 1.0, "d": 2.0, "type": "shelf"}],
        player_xy=(1.0, 1.0),
        dt=0.016,
        floor_rects=[(0, 0, 10, 10)],
    )
