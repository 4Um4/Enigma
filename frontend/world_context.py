"""
frontend/world_context.py
Назначение: Когнитивный слой мира — проекция world position → visible world facts
Зависимости: spatial_registry.py (backend), editor JSON (frontend)
Основные сущности: ChunkSpatialData, VisibleChunk, WorldViewContext,
                   SpatialDataLoader, ContextResolver

Не рендерит. Не двигает NPC. Не загружает локации.
Не принимает решений. Предоставляет факты.

Два подслоя:
- perception layer (visible_*) — что видит камера/рендерер
- physics layer (collidable_*) — с чем взаимодействует симуляция

Сейчас они идентичны, но архитектура позволяет им разойтись:
- fog of war → visible ⊂ collidable
- performance culling → visible ⊂ collidable
- NPC perception → разный radius для разных NPC
"""

import json
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)

# Радиус видимости по умолчанию (метры)
DEFAULT_VIEW_RADIUS = 30.0
# Радиус физического взаимодействия по умолчанию (метры)
DEFAULT_PHYSICS_RADIUS = 30.0


@dataclass(frozen=True)
class ChunkSpatialData:
    """Пространственные данные одного чанка в мировых координатах.

    Стены и объекты уже сдвинуты на origin (global_coords=true).
    Floor rect = (origin_x, origin_y, width, height).
    """

    location_id: str
    floor_rect: Tuple[float, float, float, float]
    walls: Tuple[dict, ...]
    obstacles: Tuple[dict, ...]


@dataclass(frozen=True)
class VisibleChunk:
    """Один видимый чанк с его пространственными данными."""

    descriptor: object  # ChunkDescriptor из spatial_registry
    spatial: ChunkSpatialData
    is_primary: bool


@dataclass(frozen=True)
class WorldViewContext:
    """Когнитивный слой мира — что система "видит" в данный момент.

    НЕ мутируется. Каждый кадр = новый WorldViewContext.

    Два подслоя:
    - perception layer (visible_*) — для рендерера
    - physics layer (collidable_*) — для симуляции/коллизий

    Сейчас они идентичны, но архитектура позволяет им разойтись.
    """

    visible_chunks: Tuple[VisibleChunk, ...]
    primary_chunk: Optional[VisibleChunk]
    world_player_x: float
    world_player_y: float
    visible_bounds: Tuple[float, float, float, float]

    # Perception layer (рендер)
    visible_walls: Tuple[dict, ...]
    visible_obstacles: Tuple[dict, ...]

    # Physics layer (симуляция/коллизии)
    collidable_walls: Tuple[dict, ...]
    collidable_obstacles: Tuple[dict, ...]


from map_editor.render.geometry_builder import build_geometry


class SpatialDataLoader:
    """Загружает пространственные данные чанка из editor JSON.

    Чистый I/O слой. Не знает про:
    - visible radius
    - adjacency
    - chunk selection
    - player position

    Кеширует результат — стены не меняются в рантайме.
    Координаты в файлах уже мировые (global_coords=true).
    """

    def __init__(self) -> None:
        self._cache: Dict[str, ChunkSpatialData] = {}
        self._node_label_cache: Dict[str, Dict[str, str]] = {}

    def load(self, campaign_id: str, location_id: str) -> Optional[ChunkSpatialData]:
        """Загрузить пространственные данные чанка по location_id. Кешируется."""
        cache_key = f"{campaign_id}:{location_id}"

        if cache_key in self._cache:
            return self._cache[cache_key]

        editor_data = self._find_editor_json(campaign_id, location_id)
        if editor_data is None:
            return None

        spatial = self._build_spatial_data(location_id, editor_data)
        self._cache[cache_key] = spatial
        return spatial

    def load_for_descriptor(self, campaign_id: str, descriptor) -> Optional[ChunkSpatialData]:
        """Загрузить по ChunkDescriptor (использует filename напрямую)."""
        cache_key = f"{campaign_id}:{descriptor.location_id}"

        if cache_key in self._cache:
            return self._cache[cache_key]

        editor_data = self._find_editor_json_by_filename(campaign_id, descriptor.filename)
        if editor_data is None:
            return None

        spatial = self._build_spatial_data(descriptor.location_id, editor_data)
        self._cache[cache_key] = spatial
        return spatial

    def invalidate(self, campaign_id: str, location_id: str) -> None:
        """Сбросить кеш для чанка (после редактирования)."""
        cache_key = f"{campaign_id}:{location_id}"
        self._cache.pop(cache_key, None)

    def invalidate_all(self) -> None:
        """Сбросить весь кеш."""
        self._cache.clear()
        self._node_label_cache.clear()

    # ACTIVITY-TRUTH (окно «Наблюдение», Ё): человекочитаемая метка узла.
    # Читает editor JSON локации (nodes: id → label). Кеш — по (campaign, location).
    def node_labels(self, campaign_id: str, location_id: str) -> Dict[str, str]:
        """Словарь {node_id: label} для локации (без префикса локации в ключах)."""
        _key = f"{campaign_id}:{location_id}"
        if _key in self._node_label_cache:
            return self._node_label_cache[_key]
        labels: Dict[str, str] = {}
        editor_data = self._find_editor_json(campaign_id, location_id)
        if editor_data:
            nodes = editor_data.get("nodes", {})
            if isinstance(nodes, dict):
                # [NODE-LABEL-FIX] дефолтная метка редактора «Узел» — не имя:
                # такой узел остаётся безымянным и идёт по fallback-пути.
                for _nid, _ndata in nodes.items():
                    if isinstance(_ndata, dict) and _ndata.get("label"):
                        _label = str(_ndata["label"]).strip()
                        if _label and _label != "Узел":
                            labels[str(_nid)] = _label
        self._node_label_cache[_key] = labels
        return labels

    def node_label(self, campaign_id: str, location_id: str, node_id: str) -> str:
        """Человекочитаемое имя узла; без имени в JSON — пустая строка
        (UI покажет честное «направляется», а не мусор «node 16»)."""
        _bare = str(node_id or "").split(":")[-1]
        _lbl = self.node_labels(campaign_id, location_id).get(_bare, "")
        if _lbl:
            return _lbl
        return ""

    # === Внутренние методы ===

    @staticmethod
    def _find_project_root() -> Path:
        """Найти корень проекта."""
        try:
            return Path(__file__).resolve().parents[1]
        except (IndexError, ValueError):
            return Path(".")

    def _find_editor_json(self, campaign_id: str, location_id: str) -> Optional[dict]:
        """Найти editor JSON по location_id."""
        root = self._find_project_root()
        locations_dir = root / "frontend" / "map_editor" / "campaigns" / campaign_id / "locations"

        if not locations_dir.exists():
            return None

        for json_file in locations_dir.glob("*.json"):
            try:
                with open(json_file, "r", encoding="utf-8-sig") as f:
                    data = json.load(f)
                lid = data.get("location_id", "")
                label = data.get("label", "")
                if lid == location_id or label == location_id:
                    return data
            except (json.JSONDecodeError, OSError):
                continue

        return None

    def _find_editor_json_by_filename(self, campaign_id: str, filename: str) -> Optional[dict]:
        """Найти editor JSON по имени файла."""
        root = self._find_project_root()
        file_path = root / "frontend" / "map_editor" / "campaigns" / campaign_id / "locations" / filename

        if not file_path.exists():
            return None

        try:
            with open(file_path, "r", encoding="utf-8-sig") as f:
                return json.load(f)
        except (json.JSONDecodeError, OSError):
            return None

    @staticmethod
    def _build_spatial_data(location_id: str, editor_data: dict) -> ChunkSpatialData:
        """Построить пространственные данные из editor JSON.

        Координаты уже мировые (global_coords=true после миграции).
        Не нужна конвертация — стены в файлах уже сдвинуты на origin.
        """
        origin = editor_data.get("origin", {"x": 0.0, "y": 0.0})
        size = editor_data.get("size", {})
        origin_x = float(origin.get("x", 0.0))
        origin_y = float(origin.get("y", 0.0))
        width = float(size.get("w", 0.0))
        height = float(size.get("h", 0.0))

        # GAME-PREVIEW-IMPLEMENTATION-1 / S81-ФИКС: Каноническое преобразование
        # вынесено в map_editor.render.geometry_builder.build_geometry — единый
        # источник истины для SpatialDataLoader (game runtime) и scene_bridge
        # (Map Editor Game Preview). Стены разрезаются проёмами, объекты
        # конвертируются center -> top-left. S143 FIX §1: 3-stage lookup.
        walls, obstacles = build_geometry(editor_data)

        return ChunkSpatialData(
            location_id=location_id,
            floor_rect=(origin_x, origin_y, width, height),
            walls=tuple(walls),
            obstacles=tuple(obstacles),
        )


class ContextResolver:
    """Строит WorldViewContext из позиции игрока и SpatialRegistry.

    Не рендерит. Не двигает NPC. Не загружает локации.
    Только проекция: world position → visible world context.

    Единственный источник world_position (local + origin → world).
    """

    def __init__(self, registry, data_loader: SpatialDataLoader) -> None:
        self._registry = registry
        self._loader = data_loader

    def resolve(
        self,
        world_x: float,
        world_y: float,
        campaign_id: str = "",
        view_radius: float = DEFAULT_VIEW_RADIUS,
        physics_radius: float = DEFAULT_PHYSICS_RADIUS,
    ) -> WorldViewContext:
        """Построить контекст мира из мировой позиции игрока.

        world_x, world_y — уже в мировых координатах.
        """
        # 1. Найти primary chunk (где игрок) — P2-01 (D.2): детерминированный
        # владелец границы вместо [0] (минимальная площадь → лекс. меньший id).
        primary_descriptor = self._registry.resolve_primary(world_x, world_y)

        # 2. Найти видимые чанки (perception layer)
        visible_descriptors = self._registry.find_nearby(world_x, world_y, view_radius)

        # 3. Найти физические чанки (physics layer)
        physics_descriptors = self._registry.find_nearby(world_x, world_y, physics_radius)

        # 4. Загрузить пространственные данные для visible
        visible_chunks_list: List[VisibleChunk] = []
        primary_chunk: Optional[VisibleChunk] = None

        for desc in visible_descriptors:
            spatial = self._loader.load_for_descriptor(campaign_id, desc)
            if spatial is None:
                continue

            is_primary = desc == primary_descriptor
            vc = VisibleChunk(
                descriptor=desc,
                spatial=spatial,
                is_primary=is_primary,
            )
            visible_chunks_list.append(vc)

            if is_primary:
                primary_chunk = vc

        # Fallback: primary не в visible (view_radius слишком мал)
        if primary_chunk is None and primary_descriptor is not None:
            spatial = self._loader.load_for_descriptor(campaign_id, primary_descriptor)
            if spatial is not None:
                primary_chunk = VisibleChunk(
                    descriptor=primary_descriptor,
                    spatial=spatial,
                    is_primary=True,
                )
                visible_chunks_list.insert(0, primary_chunk)

        # Fallback: игрок вне всех чанков
        if primary_chunk is None:
            return WorldViewContext(
                visible_chunks=(),
                primary_chunk=None,
                world_player_x=world_x,
                world_player_y=world_y,
                visible_bounds=(world_x - 1, world_y - 1, world_x + 1, world_y + 1),
                visible_walls=(),
                visible_obstacles=(),
                collidable_walls=(),
                collidable_obstacles=(),
            )

        # 5. Perception layer — стены/объекты из visible чанков
        visible_walls: List[dict] = []
        visible_obstacles: List[dict] = []
        for vc in visible_chunks_list:
            visible_walls.extend(vc.spatial.walls)
            visible_obstacles.extend(vc.spatial.obstacles)

        # 6. Physics layer — visible + дополнительные чанки из physics_radius
        collidable_walls: List[dict] = list(visible_walls)
        collidable_obstacles: List[dict] = list(visible_obstacles)

        visible_ids = {vc.descriptor.location_id for vc in visible_chunks_list}
        for desc in physics_descriptors:
            if desc.location_id in visible_ids:
                continue
            spatial = self._loader.load_for_descriptor(campaign_id, desc)
            if spatial is not None:
                collidable_walls.extend(spatial.walls)
                collidable_obstacles.extend(spatial.obstacles)

        # 7. Visible bounds
        min_x = min(vc.spatial.floor_rect[0] for vc in visible_chunks_list)
        min_y = min(vc.spatial.floor_rect[1] for vc in visible_chunks_list)
        max_x = max(vc.spatial.floor_rect[0] + vc.spatial.floor_rect[2] for vc in visible_chunks_list)
        max_y = max(vc.spatial.floor_rect[1] + vc.spatial.floor_rect[3] for vc in visible_chunks_list)

        # S80.3b-guard: Инвариант 2 — visible ⊆ collidable
        assert len(visible_walls) <= len(collidable_walls), (
            f"INVARIANT VIOLATION: visible_walls({len(visible_walls)}) > collidable_walls({len(collidable_walls)})"
        )
        assert len(visible_obstacles) <= len(collidable_obstacles), (
            f"INVARIANT VIOLATION: visible_obstacles({len(visible_obstacles)}) > "
            f"collidable_obstacles({len(collidable_obstacles)})"
        )

        return WorldViewContext(
            visible_chunks=tuple(visible_chunks_list),
            primary_chunk=primary_chunk,
            world_player_x=world_x,
            world_player_y=world_y,
            visible_bounds=(min_x, min_y, max_x, max_y),
            visible_walls=tuple(visible_walls),
            visible_obstacles=tuple(visible_obstacles),
            collidable_walls=tuple(collidable_walls),
            collidable_obstacles=tuple(collidable_obstacles),
        )

    def local_to_world(
        self,
        local_x: float,
        local_y: float,
        location_id: str,
    ) -> Tuple[float, float]:
        """Конвертировать локальные координаты чанка в мировые.

        Единственный источник world_position.
        Не делается в game_screen. Не делается в loader.
        """
        chunk = self._registry.get_chunk(location_id)
        if chunk is None:
            return local_x, local_y
        if getattr(chunk, "global_coords", True):
            # P1-02 (ADR-O-439 W3): файл мировой — identity
            return local_x, local_y
        # Легаси: файл локальный — сдвиг на origin
        return local_x + chunk.origin_x, local_y + chunk.origin_y

    def world_to_local(
        self,
        world_x: float,
        world_y: float,
        location_id: str,
    ) -> Tuple[float, float]:
        """Конвертировать мировые координаты в локальные чанка."""
        chunk = self._registry.get_chunk(location_id)
        if chunk is None:
            return world_x, world_y
        if getattr(chunk, "global_coords", True):
            # P1-02 (ADR-O-439 W3): файл мировой — identity
            return world_x, world_y
        # Легаси: файл локальный — сдвиг -origin
        return world_x - chunk.origin_x, world_y - chunk.origin_y
