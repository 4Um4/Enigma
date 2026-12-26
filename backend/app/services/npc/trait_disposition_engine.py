# path: backend/app/services/npc/trait_disposition_engine.py
# Назначение: ADR-O-461 Этап 4 (вердикты V-4..V-8) — вторая ступень конвейера:
#   события L1-хроники (с axes) → диспозиции D_j ∈ [−1, +1].
#   Насыщение: D' = D + η·P_j·G_j·(1−F_j)·(T_j − D), T_j = sign(E_j) при |E_j| > ε_j.
#   Работает только по числам (axes × effect × weight × матрица r_kj) — ярлыки
#   запрещены (Hard Guard ADR-O-305A). Единственный владелец ВЫЧИСЛЕНИЯ D;
#   запись — через commit_identity_deltas (V-4: единый владелец эволюции).
#   Упрощения среза (слоты C.5, честно): w_k = observation_weight, q_k = 1.0
#   (собственный опыт NPC; свидетельская достоверность — после MEM-provenance),
#   F_j = 0.0 (закрепление из истории подтверждений — после журнала D-дельт),
#   разнообразие КОНТЕКСТОВ (локации) — слот после MEM-хроники с контекстами.
# Зависимости: identity_events (TraitDriftEvent), yaml (матрица + реестр), pathlib.
# Основные сущности: TraitDispositionEngine, compute_next.

from pathlib import Path
from typing import Any, Dict, List, Optional

from app.domain.identity_events import TraitDriftEvent

_PROJECT_ROOT = Path(__file__).resolve().parents[4]
_MATRIX_PATH = _PROJECT_ROOT / "config" / "npc" / "disposition_matrix.yaml"
_DISPOS_PATH = _PROJECT_ROOT / "config" / "npc" / "dispositions.yaml"

# Исследовательские константы среза — КАЛИБРОВКА C.5 ОБЯЗАТЕЛЬНА (верdict V-3/V-7)
_G_PATTERN_CAP = 10.0   # 10 событий паттерна → повторяемость-множитель = 1
_G_SOURCE_CAP = 3.0     # 3 независимых источника → разнообразие = 1
_ETA_DEFAULT = 0.02     # базовая скорость (исследовательская; не 0.005/тик — V-3)
_K_RIGIDITY = 0.5       # вклад identity_rigidity в пластичность (исследовательская)
_EPSILON_DEFAULT = 0.10  # мёртвая зона по умолчанию (per-диспозиция — из yaml)


_APPRAISAL_K = 0.3  # сила appraisal-модуляции (исследовательская; калибровка C.5)


def appraise_threat(threat_level: float, threat_reactivity: float) -> float:
    """Appraisal-срез (V-5, первый потребитель): ЛИЧНОСТЬ модулирует оценку угрозы.
    Избегательная реактивность (D → −1) усиливает оценку угрозы; противостояние
    (D → +1) гасит. §ENIGMA-S72: движок передаёт сигнал как есть — смысл возникает
    во взаимодействии личности и сигнала; движок оценку не назначает. Clamp [0, 1]."""
    modulated = float(threat_level) * (1.0 - _APPRAISAL_K * float(threat_reactivity))
    return max(0.0, min(1.0, modulated))


class TraitDispositionEngine:
    """Вторая ступень конвейера (T3-лестница, ветвящаяся): обобщение per-source
    паттернов ПО ВСЕМ источникам в диспозиции. Только числа (формулы по axes ×
    effect × weight × r_kj) — условных ветвлений на ярлыки нет (ADR-O-305A).
    Читает только события с непустыми axes: legacy-строки (без расклада,
    Этап 3) в диспозиции не участвуют."""

    def __init__(
        self,
        matrix_path: Optional[Path] = None,
        dispositions_path: Optional[Path] = None,
    ) -> None:
        import yaml

        mp = Path(matrix_path) if matrix_path else _MATRIX_PATH
        dp = Path(dispositions_path) if dispositions_path else _DISPOS_PATH
        self._matrix: Dict[str, Dict[str, float]] = yaml.safe_load(
            mp.read_text(encoding="utf-8")
        )["matrix"]
        self._meta: Dict[str, Any] = yaml.safe_load(dp.read_text(encoding="utf-8"))["dispositions"]
        self._epsilon: Dict[str, float] = {
            name: float(meta.get("epsilon", _EPSILON_DEFAULT)) for name, meta in self._meta.items()
        }
        self._eta: Dict[str, float] = {
            name: float(meta.get("eta", _ETA_DEFAULT)) for name, meta in self._meta.items()
        }

    def compute_next(
        self,
        events: List[TraitDriftEvent],
        prev: Dict[str, float],
        *,
        age_years: Optional[int] = None,
        identity_rigidity: Optional[float] = None,
    ) -> Dict[str, float]:
        """События хроники → следующие значения диспозиций.

        Чистая функция: персистенцию решает потребитель (запись — через
        commit_identity_deltas, V-4). События без axes (legacy/без расклада)
        не участвуют (Этап 3). Противоречащий опыт взаимно вычитается в E_j
        (знак вклада), а не копится бесконечно (V-6).
        """
        result = dict(prev)

        # 1. Сила свидетельств по осям: contribution_axis = effect × share × weight
        axis_force: Dict[str, float] = {}
        relevant_events = 0
        distinct_sources = set()
        for ev in events:
            if not ev.axes:
                continue
            relevant_events += 1
            distinct_sources.add(ev.source_id)
            for axis, share in ev.axes.items():
                contribution = float(ev.effect_value) * float(share) * float(ev.observation_weight)
                axis_force[axis] = axis_force.get(axis, 0.0) + contribution
        if relevant_events == 0:
            return result

        # 2. G_j — качество паттерна: повторяемость × разнообразие независимых источников
        #    (устойчивость паттерна ≠ устойчивость личности — вердикт Мастера)
        g_common = min(1.0, relevant_events / _G_PATTERN_CAP) * min(1.0, len(distinct_sources) / _G_SOURCE_CAP)

        # 3. P_j — пластичность (возрастная кривая диспозиций × rigidity; исследовательски, C.5)
        p_rig = 1.0 if identity_rigidity is None else max(0.1, 1.0 - _K_RIGIDITY * float(identity_rigidity))
        p_age = self._age_plasticity(age_years)

        # 4. Диспозиции: E_j → мёртвая зона → T_j → насыщение
        for name, meta in self._meta.items():
            affected = meta.get("affected_by", [])
            e_j = sum(
                axis_force.get(axis, 0.0) * float(self._matrix.get(axis, {}).get(name, 0.0))
                for axis in affected
            )
            epsilon = self._epsilon.get(name, _EPSILON_DEFAULT)
            if abs(e_j) <= epsilon:
                continue  # мёртвая зона: единичное/слабое событие не меняет характер
            t_j = 1.0 if e_j > 0 else -1.0
            d_t = float(result.get(name, 0.0))
            eta = self._eta.get(name, _ETA_DEFAULT)
            f_j = 0.0  # слот закрепления (C.5: из истории подтверждений provenance-журнала)
            d_new = d_t + eta * p_rig * p_age * g_common * (1.0 - f_j) * (t_j - d_t)
            result[name] = round(max(-1.0, min(1.0, d_new)), 4)
        return result

    @staticmethod
    def _age_plasticity(age_years: Optional[int]) -> float:
        """Возрастная кривая пластичности ДИСПОЗИЦИЙ (V-7: per-диспозиция и
        не кривая речи Леннеберга; срез — общая ступенчатая; per-диспозиция —
        данными в C.5). Старость — устойчивее, но не неподвижна."""
        if age_years is None:
            return 1.0
        if age_years < 12:
            return 1.15
        if age_years < 20:
            return 1.1
        if age_years < 50:
            return 1.0
        return 0.85
