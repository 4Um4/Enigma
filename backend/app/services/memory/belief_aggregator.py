from __future__ import annotations

# backend/app/services/memory/belief_aggregator.py
"""
BeliefAggregator: Evidence[] → BeliefFragment[].

Инвариант:
  Убеждение рождается из накопленного паттерна доказательств,
  а не из отдельного события.

Protocol: интерфейс стабилен.
CoherenceBeliefAggregator: первая реализация (заменяема).
"""


from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    pass


# ============================================================================
# Protocol — архитектурный инвариант
# ============================================================================


class BeliefAggregator(Protocol):
    """
    Превращает накопленные доказательства в убеждения.
    Не знает про EventMemory, EventType или pipeline.
    """

# ============================================================================
# CoherenceBeliefAggregator — первая реализация
# ============================================================================


# WRITE PATH 2/2: CoherenceBeliefAggregator → BeliefState
# Pattern-based (R8): обновляет убеждения из накопленных воспоминаний.
# Первый writer — BeliefTransitionEngine (R7).
# Без правила мёрджа между ними. См. BeliefState docstring.
class CoherenceBeliefAggregator:
    """
    belief_strength = support / (support + |contradiction|)
    Убеждение формируется когда:
      support > MINIMUM_SUPPORT
      belief_strength > COHERENCE_THRESHOLD
    """

    # Пороги (настраиваются, не архитектурный закон)
    MINIMUM_SUPPORT: float = 1.5  # минимальная сумма весов поддержки
    COHERENCE_THRESHOLD: float = 0.60  # минимальная согласованность
