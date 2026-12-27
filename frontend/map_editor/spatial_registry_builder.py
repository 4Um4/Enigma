"""
frontend/map_editor/spatial_registry_builder.py
Назначение: Компилирует location JSONs → spatial_registry.json (SSOT пространства)
Зависимости: location JSONs из campaigns/<id>/locations/
Основные сущности: SpatialRegistryBuilder, ChunkDescriptor, AdjacencyEntry, WorldBounds

Единственная система, которая знает как строить реестр пространства.
Не рендерит. Не двигает NPC. Не загружает локации.
Не принимает решений. Предоставляет факты.
"""

import hashlib
import json
import logging
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Dict, List

logger = logging.getLogger(__name__)

# Допуск для определения смежности (метры)
ADJACENCY_TOLERANCE = 0.5
# Минимальное перекрытие по перпендикулярной оси для смежности (метры)
MIN_OVERLAP = 0.5
# Версия формата артефакта
ARTIFACT_VERSION = 1


@dataclass(frozen=True)
class ChunkDescriptor:
    """Описание одного чанка мира."""

    location_id: str
    filename: str
    origin_x: float
    origin_y: float
    width: float
    height: float
    is_outdoor: bool
    label: str
    content_hash: str
    # P1-02 (ADR-O-439 W3): фрейм файла.
    global_coords: bool = True


@dataclass(frozen=True)
class AdjacencyEntry:
    """Факт геометрической смежности двух чанков.
    Direction — производная, вычисляется функцией, не хранится."""

    location_a: str
    location_b: str
    contact_axis: str  # "x" | "y"
    contact_coord: float  # координата линии контакта
    overlap_start: float  # начало перекрытия по перпендикулярной оси
    overlap_end: float  # конец перекрытия
    connection_type: str  # "contiguous" | "doorway" | "stairs" | "portal" | "road" | "river_crossing"


@dataclass(frozen=True)
class WorldBounds:
    """Границы мира. Сдвигаются при расширении карты."""

    min_x: float
    min_y: float
    max_x: float
    max_y: float


@dataclass(frozen=True)
class AuthoredAdjacencyEntry:
    """Авторская направленная связь соседства (WORLD-CENTRIC §5.2: У4 —
    единственный автор adjacency). Пишется в location.json редактором,
    в артефакт попадает as-is. Derived-контакты registry — производные
    и валидируются против этого списка (Compile = Contract, §12.1)."""

    location_id: str  # автор связи (откуда выходит направление)
    direction: str  # "north" | "south" | "east" | "west"
    neighbor: str  # id соседней локации


@dataclass
class SpatialRegistryArtifact:
    """Скомпилированный пространственный реестр мира."""

    version: int
    campaign_id: str
    compiled_at: str
    chunks: List[ChunkDescriptor]
    adjacency: List[AdjacencyEntry]
    world_bounds: WorldBounds
    # WORLD-ADJACENCY-01 (Ф2): авторские направленные связи — canonical.
    # Пусто для артефактов, скомпилированных до Ф2 (легаси-совместимость).
    authored_adjacency: List[AuthoredAdjacencyEntry] = None  # type: ignore[assignment]
    # Результат валидации Compile=Contract: авторская связь без геометрического
    # основания — ошибка (мир не компилируется), касание без авторской —
    # предупреждение (возможна стена). Формат: {"errors": [...], "warnings": [...]}.
    adjacency_validation: Dict[str, List[str]] = None  # type: ignore[assignment]


class SpatialRegistryBuilder:
    """Единственная система, которая знает как строить реестр пространства.

    Запускается:
    - При сохранении локации в Map Editor
    - При загрузке кампании, если артефакт устарел

    O(N²) adjacency — только при компиляции, не в рантайме.
    """

    def build(self, campaign_path: Path) -> SpatialRegistryArtifact:
        """Компилирует все локации кампании в пространственный реестр."""
        campaign_id = campaign_path.name
        chunks = self._collect_chunks(campaign_path)
        adjacency = self._compute_adjacency(chunks)
        world_bounds = self._compute_world_bounds(chunks)
        # WORLD-ADJACENCY-01 (Ф2): авторская adjacency (У4) — canonical;
        # геометрические контакты — производная, валидируется против авторской.
        authored = self._collect_authored_adjacency(campaign_path)
        validation = self._validate_adjacency(chunks, authored, adjacency)
        if validation["errors"]:
            # Compile = Contract (§12.1): противоречие уровней — ошибка
            # компиляции, не предупреждение. Скомпилированный мир обязан
            # быть глобально играбельным.
            raise ValueError(
                "[SPATIAL_REGISTRY] Compile=Contract: авторская adjacency без "
                f"геометрического основания (касание/Opening): {validation['errors']}"
            )
        for _w in validation["warnings"]:
            logger.warning(f"[SPATIAL_REGISTRY] {_w}")

        artifact = SpatialRegistryArtifact(
            version=ARTIFACT_VERSION,
            campaign_id=campaign_id,
            compiled_at=datetime.now().isoformat(),
            chunks=chunks,
            adjacency=adjacency,
            world_bounds=world_bounds,
            authored_adjacency=authored,
            adjacency_validation=validation,
        )

        logger.info(
            f"[SPATIAL_REGISTRY] Скомпилирован: "
            f"{len(chunks)} чанков, {len(adjacency)} связей, "
            f"bounds=({world_bounds.min_x:.1f},{world_bounds.min_y:.1f})"
            f"-({world_bounds.max_x:.1f},{world_bounds.max_y:.1f})"
        )

        return artifact

    def build_and_save(self, campaign_path: Path) -> SpatialRegistryArtifact:
        """Компилирует и сохраняет артефакт."""
        artifact = self.build(campaign_path)
        self.save(artifact, campaign_path)
        return artifact

    def needs_rebuild(self, campaign_path: Path) -> bool:
        """Проверяет, нужно ли перекомпилировать реестр.
        Сравнивает content_hash чанков в артефакте с текущими файлами."""
        registry_path = campaign_path / "compiled" / "spatial_registry.json"
        if not registry_path.exists():
            return True

        try:
            with open(registry_path, "r", encoding="utf-8") as f:
                existing = json.load(f)
        except (json.JSONDecodeError, OSError):
            return True

        # Проверяем версию формата
        if existing.get("version") != ARTIFACT_VERSION:
            return True

        # Собираем текущие хэши
        existing_hashes = {c["location_id"]: c["content_hash"] for c in existing.get("chunks", [])}

        locations_dir = campaign_path / "locations"
        if not locations_dir.exists():
            return len(existing_hashes) > 0

        current_files = {}
        for loc_file in locations_dir.glob("*.json"):
            try:
                with open(loc_file, "r", encoding="utf-8-sig") as f:
                    data = json.load(f)
                lid = data.get("location_id", loc_file.stem)
                current_files[lid] = self._hash_file(loc_file)
            except (json.JSONDecodeError, OSError):
                continue

        # Количество чанков изменилось
        if set(existing_hashes.keys()) != set(current_files.keys()):
            return True

        # Хэш хотя бы одного чанка изменился
        for lid, current_hash in current_files.items():
            if existing_hashes.get(lid) != current_hash:
                return True

        return False

    def save(self, artifact: SpatialRegistryArtifact, campaign_path: Path) -> None:
        """Сохраняет артефакт в compiled/spatial_registry.json"""
        compiled_dir = campaign_path / "compiled"
        compiled_dir.mkdir(exist_ok=True)

        output_path = compiled_dir / "spatial_registry.json"

        data = {
            "version": artifact.version,
            "campaign_id": artifact.campaign_id,
            "compiled_at": artifact.compiled_at,
            "chunks": [asdict(c) for c in artifact.chunks],
            "adjacency": [asdict(a) for a in artifact.adjacency],
            "world_bounds": asdict(artifact.world_bounds),
            # WORLD-ADJACENCY-01 (Ф2): canonical авторские связи + отчёт валидации
            "authored_adjacency": [asdict(a) for a in (artifact.authored_adjacency or [])],
            "adjacency_validation": artifact.adjacency_validation or {"errors": [], "warnings": []},
        }

        with open(output_path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)

        logger.info(f"[SPATIAL_REGISTRY] Артефакт сохранён: {output_path}")

    # === Внутренние методы ===

    def _collect_chunks(self, campaign_path: Path) -> List[ChunkDescriptor]:
        """Собирает описания всех чанков из editor JSON."""
        chunks = []
        locations_dir = campaign_path / "locations"

        if not locations_dir.exists():
            logger.warning(f"[SPATIAL_REGISTRY] Нет директории локаций: {locations_dir}")
            return chunks

        for loc_file in sorted(locations_dir.glob("*.json")):
            try:
                with open(loc_file, "r", encoding="utf-8-sig") as f:
                    data = json.load(f)
            except (json.JSONDecodeError, OSError) as e:
                logger.warning(f"[SPATIAL_REGISTRY] Пропуск {loc_file.name}: {e}")
                continue

            # Миграция: world_pos → origin (как в data_manager)
            if "world_pos" in data:
                data["origin"] = data.pop("world_pos")
            data.setdefault("origin", {"x": 0.0, "y": 0.0})

            origin = data.get("origin", {})
            size = data.get("size", {})

            chunk = ChunkDescriptor(
                location_id=data.get("location_id", loc_file.stem),
                filename=loc_file.name,
                origin_x=float(origin.get("x", 0.0)),
                origin_y=float(origin.get("y", 0.0)),
                width=float(size.get("w", 0.0)),
                height=float(size.get("h", 0.0)),
                is_outdoor=bool(data.get("is_outdoor", False)),
                label=data.get("label", loc_file.stem),
                content_hash=self._hash_file(loc_file),
                # P1-02 (ADR-O-439 W3): флаг фрейма из editor JSON.
                global_coords=bool(data.get("global_coords", True)),
            )

            if chunk.width > 0 and chunk.height > 0:
                chunks.append(chunk)
            else:
                logger.warning(
                    f"[SPATIAL_REGISTRY] Пропуск {chunk.location_id}: нулевой размер ({chunk.width}x{chunk.height})"
                )

        return chunks

    def _compute_adjacency(self, chunks: List[ChunkDescriptor]) -> List[AdjacencyEntry]:
        """Вычисляет смежность между чанками. O(N²) — только при компиляции."""
        adjacency = []
        n = len(chunks)

        for i in range(n):
            for j in range(i + 1, n):
                entries = self._check_adjacent(chunks[i], chunks[j])
                adjacency.extend(entries)

        return adjacency

    def _check_adjacent(self, a: ChunkDescriptor, b: ChunkDescriptor) -> List[AdjacencyEntry]:
        """Проверяет смежность двух чанков по осям X и Y."""
        entries = []

        # Bounding boxes
        ax1, ay1 = a.origin_x, a.origin_y
        ax2, ay2 = ax1 + a.width, ay1 + a.height
        bx1, by1 = b.origin_x, b.origin_y
        bx2, by2 = bx1 + b.width, by1 + b.height

        # X-контакт: вертикальная линия соприкосновения (восток-запад)
        x_contact_coord = None
        if abs(ax2 - bx1) < ADJACENCY_TOLERANCE:
            x_contact_coord = (ax2 + bx1) / 2.0
        elif abs(bx2 - ax1) < ADJACENCY_TOLERANCE:
            x_contact_coord = (bx2 + ax1) / 2.0

        if x_contact_coord is not None:
            # Перекрытие по Y
            overlap_start = max(ay1, by1)
            overlap_end = min(ay2, by2)
            if overlap_end - overlap_start >= MIN_OVERLAP:
                entries.append(
                    AdjacencyEntry(
                        location_a=a.location_id,
                        location_b=b.location_id,
                        contact_axis="x",
                        contact_coord=round(x_contact_coord, 2),
                        overlap_start=round(overlap_start, 2),
                        overlap_end=round(overlap_end, 2),
                        connection_type="contiguous",
                    )
                )

        # Y-контакт: горизонтальная линия соприкосновения (север-юг)
        y_contact_coord = None
        if abs(ay2 - by1) < ADJACENCY_TOLERANCE:
            y_contact_coord = (ay2 + by1) / 2.0
        elif abs(by2 - ay1) < ADJACENCY_TOLERANCE:
            y_contact_coord = (by2 + ay1) / 2.0

        if y_contact_coord is not None:
            # Перекрытие по X
            overlap_start = max(ax1, bx1)
            overlap_end = min(ax2, bx2)
            if overlap_end - overlap_start >= MIN_OVERLAP:
                entries.append(
                    AdjacencyEntry(
                        location_a=a.location_id,
                        location_b=b.location_id,
                        contact_axis="y",
                        contact_coord=round(y_contact_coord, 2),
                        overlap_start=round(overlap_start, 2),
                        overlap_end=round(overlap_end, 2),
                        connection_type="contiguous",
                    )
                )

        return entries

    # === WORLD-ADJACENCY-01 (Ф2): авторская adjacency — canonical (У4) ===

    # Направления и встречные к ним (для двусторонней геометрической сверки)
    _OPPOSITE: Dict[str, str] = {"north": "south", "south": "north", "east": "west", "west": "east"}

    def _collect_authored_adjacency(self, campaign_path: Path) -> List[AuthoredAdjacencyEntry]:
        """Собирает авторские направленные связи из location.json (У4 —
        единственный автор adjacency, WORLD-CENTRIC §5.2). Файл читается
        как-есть: автор JSON — редактор, компилятор — только читатель."""
        authored: List[AuthoredAdjacencyEntry] = []
        locations_dir = campaign_path / "locations"
        if not locations_dir.exists():
            return authored

        for loc_file in sorted(locations_dir.glob("*.json")):
            try:
                with open(loc_file, "r", encoding="utf-8-sig") as f:
                    data = json.load(f)
            except (json.JSONDecodeError, OSError) as e:
                logger.warning(f"[SPATIAL_REGISTRY] Пропуск {loc_file.name}: {e}")
                continue

            location_id = str(data.get("location_id", loc_file.stem))
            raw = data.get("adjacency")
            if not isinstance(raw, dict):
                continue  # авторской adjacency нет — легальная пустота
            for direction, neighbor in raw.items():
                if not isinstance(neighbor, str) or not neighbor:
                    continue
                authored.append(
                    AuthoredAdjacencyEntry(location_id=location_id, direction=str(direction), neighbor=neighbor)
                )
        return authored

    def _validate_adjacency(
        self,
        chunks: List[ChunkDescriptor],
        authored: List[AuthoredAdjacencyEntry],
        derived: List[AdjacencyEntry],
    ) -> Dict[str, List[str]]:
        """Compile = Contract (WORLD-CENTRIC §5.2, §12.1): сверяет авторскую
        adjacency (У4) с геометрическими касаниями (У1-производная registry).

        Авторская связь без касания — ОШИБКА (уровни противоречат; игрок
        по такой связи не пройдёт: boundary не примкнёт к соседу).
        Касание без авторской связи — ПРЕДУПРЕЖДЕНИЕ (возможна стена:
        геометрический контакт не обязан быть проходимым).

        Допуск «Opening»: автор может связать далёкие области (портал),
        поэтому ошибка — только когда связь не подтверждена касанием.
        Пока Opening-сущности в редакторе нет, автор обязан размещать
        связанные локации вплотную (что Open_road и делает).
        """
        errors: List[str] = []
        warnings: List[str] = []

        chunk_ids = {c.location_id for c in chunks}
        derived_pairs = {(e.location_a, e.location_b) for e in derived}
        # Пары фиксированы в builder-порядке (i<j по списку chunks);
        # для проверки симметризуем множество.
        derived_pairs |= {(b, a) for a, b in derived_pairs}

        for entry in authored:
            if entry.location_id not in chunk_ids:
                errors.append(
                    f"авторская связь из '{entry.location_id}' (нет такого чанка) "
                    f"{entry.direction} -> '{entry.neighbor}'"
                )
                continue
            if entry.neighbor not in chunk_ids:
                errors.append(
                    f"авторская связь '{entry.location_id}' {entry.direction} -> "
                    f"'{entry.neighbor}': чанк соседа не существует"
                )
                continue
            pair = (entry.location_id, entry.neighbor)
            if pair not in derived_pairs:
                errors.append(
                    f"авторская связь '{entry.location_id}' {entry.direction} -> "
                    f"'{entry.neighbor}' не имеет геометрического касания чанков "
                    "(размести локации вплотную или убери связь)"
                )

        for e in derived:
            if (e.location_a, e.location_b) in derived_pairs and not any(
                (a.location_id, a.neighbor) in {(e.location_a, e.location_b), (e.location_b, e.location_a)}
                for a in authored
            ):
                warnings.append(
                    f"касание {e.location_a} <-> {e.location_b} без авторской связи "
                    "(возможна стена; для прохода добавь adjacency в location.json)"
                )

        return {"errors": errors, "warnings": warnings}

    def _compute_world_bounds(self, chunks: List[ChunkDescriptor]) -> WorldBounds:
        """Вычисляет границы мира. Сдвигаются при расширении карты."""
        if not chunks:
            return WorldBounds(min_x=0.0, min_y=0.0, max_x=0.0, max_y=0.0)

        min_x = min(c.origin_x for c in chunks)
        min_y = min(c.origin_y for c in chunks)
        max_x = max(c.origin_x + c.width for c in chunks)
        max_y = max(c.origin_y + c.height for c in chunks)

        return WorldBounds(
            min_x=round(min_x, 2),
            min_y=round(min_y, 2),
            max_x=round(max_x, 2),
            max_y=round(max_y, 2),
        )

    @staticmethod
    def _hash_file(path: Path) -> str:
        """MD5 хэш содержимого файла для определения изменений."""
        content = path.read_bytes()
        return hashlib.md5(content).hexdigest()
