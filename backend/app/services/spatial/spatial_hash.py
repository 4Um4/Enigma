# path: backend/app/services/spatial/spatial_hash.py
# Назначение: Шаг 1.3 (BUILD_MAP Ф3.2) — uniform spatial hash для парной
#     близости: O(N) пересборка за тик (индекс — производная тика, не второй
#     SSOT), query_pairs(radius) за O(N + P) вместо O(N²) детектора.
# Зависимости: math, typing (детерминизм: порядок пар — по npc_id)
# Основные сущности: SpatialHash

import math
from typing import Dict, List, Tuple


class SpatialHash:
    """Uniform grid: позиции {id: (x, y)} → ячейки cell_size; кандидаты пар.

    Индекс пересобирается каждый тик (производная состояния, не хранение).
    Детерминизм: кандидаты и пары отсортированы по id — одинаковый снимок
    даёт одинаковый результат (DET-инвариант ядра).
    """

    def __init__(self, cell_size: float = 2.0) -> None:
        assert cell_size > 0.0
        self._cell = float(cell_size)
        self._cells: Dict[Tuple[int, int], List[str]] = {}
        self._pos: Dict[str, Tuple[float, float]] = {}

    def rebuild(self, positions: Dict[str, Tuple[float, float]]) -> None:
        """O(N): пересборка индекса из текущих позиций."""
        self._cells = {}
        self._pos = dict(positions)
        for npc_id, (x, y) in positions.items():
            key = (int(math.floor(x / self._cell)), int(math.floor(y / self._cell)))
            self._cells.setdefault(key, []).append(npc_id)
        # детерминизм: id внутри ячейки отсортированы
        for ids in self._cells.values():
            ids.sort()

    def query_pairs(self, radius: float) -> List[Tuple[str, str, float]]:
        """Кандидаты пар в радиусе radius: O(N + P); дистанция — факт.

        Соседние ячейки: радиус покрытия ceil(radius / cell) — пары дальше
        radius не возвращаются (экономия дистанций).
        """
        if radius <= 0.0 or not self._pos:
            return []
        _k = int(math.ceil(radius / self._cell))
        seen: set[Tuple[str, str]] = set()
        out: List[Tuple[str, str, float]] = []
        for npc_id, (x, y) in self._pos.items():
            cx, cy = int(math.floor(x / self._cell)), int(math.floor(y / self._cell))
            for dxc in range(-_k, _k + 1):
                for dyc in range(-_k, _k + 1):
                    for other in self._cells.get((cx + dxc, cy + dyc), ()):
                        if other == npc_id:
                            continue
                        pair = (npc_id, other) if npc_id < other else (other, npc_id)
                        if pair in seen:
                            continue
                        _ox, _oy = self._pos[other]
                        dist = math.hypot(_ox - x, _oy - y)
                        if dist <= radius:
                            seen.add(pair)
                            out.append((pair[0], pair[1], dist))
        out.sort(key=lambda p: (p[0], p[1]))
        return out
