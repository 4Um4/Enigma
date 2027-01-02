# path: backend/tests/gameplay/test_substep_spatial_hash.py
# Назначение: Шаг 1.3 (BUILD_MAP Ф3) — гейты подшага TES и spatial hash:
#     DET-1 (подшаг не зависит от wall-clock), детерминизм пар, O(N+P)
#     кандидаты (алгебраический критерий), семантика близости без потерь.
# Зависимости: app.services.spatial.spatial_hash, traversal_execution_system,
#     spatial_event_detector
# Запуск: cd backend; python -m pytest tests/gameplay/test_substep_spatial_hash.py -q

import math
import random

from app.services.spatial.spatial_event_detector import _merged_pair_distances
from app.services.spatial.spatial_hash import SpatialHash
from app.services.spatial.traversal_execution_system import TraversalExecutionSystem


def _trav(start, end, started, duration, status="MOVING"):
    return {
        "npc_id": "n",
        "path_waypoints": [list(start), list(end)],
        "segment_modes": ["WALK"],
        "segment_arc_heights": [0.0],
        "started_tick": started,
        "duration_ticks": duration,
        "status": status,
    }


def test_hash_pairs_equal_bruteforce():
    """Кандидаты hash = честные пары в радиусе (брутфорс-эталон, 60 NPC)."""
    rng = random.Random(42)
    positions = {f"npc_{i:02d}": (rng.uniform(0, 30), rng.uniform(0, 30)) for i in range(60)}
    h = SpatialHash(cell_size=2.0)
    h.rebuild(positions)
    got = {(a, b): d for a, b, d in h.query_pairs(3.5)}
    # эталон
    ids = sorted(positions)
    expected = {}
    for i, a in enumerate(ids):
        for b in ids[i + 1 :]:
            d = math.hypot(positions[b][0] - positions[a][0], positions[b][1] - positions[a][1])
            if d <= 3.5:
                expected[(a, b)] = d
    assert set(got) == set(expected)
    for k, v in expected.items():
        assert abs(got[k] - v) < 1e-9, k


def test_hash_query_pairs_count_sublinear():
    """O(N + P): редкое поселение — кандидатов много меньше N²/2."""
    positions = {f"npc_{i:03d}": (float(i * 10), float(i % 7 * 10)) for i in range(200)}
    h = SpatialHash(cell_size=2.0)
    h.rebuild(positions)
    pairs = h.query_pairs(3.5)
    bruteforce_pairs = (200 * 199) // 2
    assert len(pairs) < bruteforce_pairs / 10  # гейт: кандидаты << полного перебора


def test_hash_determinism():
    """Одинаковый снимок → одинаковый список пар (порядок сортирован по id)."""
    positions = {"b": (1.0, 1.0), "a": (1.5, 1.2), "c": (1.1, 1.3)}
    r1 = SpatialHash(2.0).query_pairs.__self__  # noqa: F841 — заглушка типа
    h1, h2 = SpatialHash(2.0), SpatialHash(2.0)
    h1.rebuild(positions)
    h2.rebuild(dict(reversed(list(positions.items()))))
    assert h1.query_pairs(3.0) == h2.query_pairs(3.0)


def test_substep_samples_deterministic_and_det1():
    """DET-1: сэмплы — функция тика ядра, не wall-clock; одинаковый снимок →
    одинаковые сэмплы; K позиций внутри тика монотонны вдоль пути."""
    scene = {"active_traversals": {"npc_1": _trav((0.0, 0.0), (8.0, 0.0), started=10, duration=4)}}
    s1 = TraversalExecutionSystem.sample_positions(scene, current_tick=12, substeps_k=4)
    s2 = TraversalExecutionSystem.sample_positions(scene, current_tick=12, substeps_k=4)
    assert s1 == s2
    samples = s1["npc_1"]
    assert len(samples) == 4
    xs = [p[0] for p in samples]
    assert xs == sorted(xs)  # монотонное движение вдоль пути
    assert all(abs(p[1]) < 1e-9 and abs(p[2]) < 1e-9 for p in samples)


def test_substep_reaches_target_at_completion():
    """Последний подшаг финального тика — целевая точка пути."""
    scene = {"active_traversals": {"npc_1": _trav((0.0, 0.0), (8.0, 6.0), started=10, duration=4)}}
    samples = TraversalExecutionSystem.sample_positions(scene, current_tick=13, substeps_k=4)["npc_1"]
    last = samples[-1]
    assert abs(last[0] - 8.0) < 0.01 and abs(last[1] - 6.0) < 0.01


def test_substep_no_wallclock():
    """Одинаковый тик ядра в разное «время» — одинаковые сэмплы (DET-1)."""
    scene = {"active_traversals": {"npc_1": _trav((0.0, 0.0), (5.0, 5.0), started=0, duration=10)}}
    a = TraversalExecutionSystem.sample_positions(scene, current_tick=5, substeps_k=4)
    b = TraversalExecutionSystem.sample_positions(scene, current_tick=5, substeps_k=4)
    assert a == b  # никакой зависимости от времени вызова


def test_proximity_semantics_preserved_with_hash():
    """Семантика близости без потерь: сближение издалека и расхождение
    ловятся (merged-кандидаты), пары дальше радиуса не матчатся."""
    # сближение издалека: old далеко (10м), new близко (1м)
    old_pos = {"a": (0.0, 0.0, "n1"), "b": (10.0, 0.0, "n2")}
    new_pos = {"a": (0.0, 0.0, "n1"), "b": (1.0, 0.0, "n2")}
    old_pairs, new_pairs = _merged_pair_distances(old_pos, new_pos)
    assert new_pairs[("a", "b")] < 2.0
    assert old_pairs[("a", "b")] > 3.5  # close: old >= 2.0 выполнен

    # расхождение: old близко (1м), new далеко (9м) — leave
    old_close = {"a": (0.0, 0.0, "n1"), "b": (1.0, 0.0, "n2")}
    new_far = {"a": (0.0, 0.0, "n1"), "b": (9.0, 0.0, "n2")}
    op, np_ = _merged_pair_distances(old_close, new_far)
    assert op[("a", "b")] < 2.0 and np_[("a", "b")] > 3.5  # leave: диапазон 2..3.5 честен

    # далёкая пара в обеих позициях — не кандидат вовсе
    distant = _merged_pair_distances(old_pos, new_far)
    assert ("a", "b") not in distant[0] and ("a", "b") not in distant[1]
