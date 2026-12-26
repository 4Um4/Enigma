r"""
sandbox_config.py — Часть 1/5 пакета NPC-сэндбокса.

Контракты данных: SandboxConfig, TickSnapshot, пресеты длительности.
Вынесено из npc_sandbox.py (реорганизация, этап 3 ТЗ V0.5.4.8.1.1).

Соседи пакета:
  gest_loaders.py  - загрузка NPC и экономических профилей
  gest_tick.py     - тик-конвейер (решения, аффекты, стресс)
  gest_economy.py  - экономический мин-контур
  gest_report.py   - отчётность (таблица, CSV, графики)
  GLOBAL_Economix_Sandbox_scenario.py - оркестратор (GEST, точка входа для run.py)
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List


@dataclass
class SandboxConfig:
    """Настройки симуляции."""

    campaign_id: str = "Open_road"
    location: str = "tavern_silver_wolf"
    tick_count: int = 8760  # 1 год (24 часа × 365 дней)
    snapshot_interval: int = 24  # слепок каждый "день"
    actions_per_day: int = 24  # 1 тик = 1 час

    # Переопределения для конкретных NPC
    # {npc_id: {field: value}}
    npc_overrides: Dict[str, Dict[str, Any]] = field(default_factory=dict)

    # Фильтр: только эти NPC (пусто = все по tier)
    only_npcs: List[str] = field(default_factory=list)

    # Какие tier включать (пусто = все)
    include_tiers: List[str] = field(default_factory=lambda: ["major", "minor"])

    # Запереть сцену (NPC не могут покинуть)
    locked: bool = True


@dataclass
class TickSnapshot:
    """Состояние NPC в один момент времени."""

    tick: int
    npc_id: str
    hp: int
    max_hp: int
    stress: float
    resentment: float
    identity_integrity: float
    intent: str
    intent_score: float
    emotion: str
    gold: float = 0.0
    # Дельты с прошлого слепка
    delta_stress: float = 0.0
    delta_gold: float = 0.0
    delta_hp: int = 0
    # Потребности
    max_urgency: float = 0.0
    active_drives: List[str] = field(default_factory=list)
    # Экономический модификатор
    eco_modifiers: Dict[str, float] = field(default_factory=dict)


# Пресеты длительности симуляции (в тиках). 1 тик = 1 час.
TICK_PRESETS: Dict[str, int] = {
    "quick_debug": 168,  # 1 неделя (24 часа × 7 дней)
    "full_test": 1800,  # 75 дней (~2.5 месяца)
}
