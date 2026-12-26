from __future__ import annotations

# backend/app/models/npc_profile.py
"""
Целевая архитектура данных NPC (To-Be).
Разделение на 4 слоя для обеспечения масштабируемости и предсказуемости.

Назначение: Единый источник правды для структуры данных NPC (Целевая архитектура L0-L1-L2).
Зависимости: typing, app.services.npc.npc_state (для Enum'ов)
Основные сущности: NPCProfileL0, SpatialSnapshotR4

L0 (Profile) — Immutable. Шаблон из JSON.
L1 (Identity) — Медленная динамика. Кристаллизованные черты (ResonanceEngine).
L2 (State) — Быстрая динамика. Текущий тик (DecisionHub/StateApplicator).
R4 (Spatial) — Эфемерный срез. Существует только внутри одного тика.
"""


from dataclasses import dataclass, field
from typing import Dict, Optional, Tuple

# Импорты Enum'ов из моделей


# --- СЛОЙ L0: ШАБЛОН (IMMUTABLE) ---

# C3: единый алгоритм сборки производного представления (dossier C3 §4.1).
# Живёт в models, чтобы services (npc_loader) и DTO использовали одну
# реализацию — дублирование логики сборки запрещено.
# Регистр авторский, пустые поля пропускаются, обратного разбора нет.


def assemble_display_name(name: str, occupation: Optional[str], epithet: Optional[str]) -> str:
    """name + (" " + epithet) + (" — " + occupation); legacy name проходит как есть."""
    parts = name
    if epithet:
        parts = f"{parts} {epithet}"
    if occupation:
        parts = f"{parts} — {occupation}"
    return parts


@dataclass(frozen=True)
class InventoryProfile:
    """Правила генерации инвентаря, не конкретный список."""

    possible_items: Dict[str, float] = field(default_factory=dict)  # item_id -> spawn_chance
    min_gold: int = 0
    max_gold: int = 0
    conditional_items: Dict[str, str] = field(default_factory=dict)  # condition -> item_id


@dataclass(frozen=True)
class PsycheBase:
    """Базовые характеристики психики (из JSON)."""

    willpower: int
    breakpoint: int
    loyalty_base: int = 50  # Переименовано из loyalty_true для ясности
    # STUB (TZ_CONTENT_POLICY_FUNDAMENT §2.3) -> ACTIVE (TZ-MEMETIC-02 §5.1)
    linguistic_integrity: float = 1.0
    """Сопротивление языковому дрейфу. 0..1.
    В рамках fundament ТЗ всегда 1.0 (нет дрейфа).
    Memetic ТЗ будет вычислять по формуле: willpower * class_factor * age_factor * identity_attachment.
    """


@dataclass(frozen=True)
class NPCProfileL0:
    """
    L0 Core Profile. Загружается из config/npc/ один раз.
    NEVER CHANGES во время кампании.
    """

    id: str
    name: str
    tier: str  # "mass", "minor", "major"
    drives_base: Dict[str, float]  # control, significance, fear, desire
    psyche_base: PsycheBase
    voice_profile: str
    backstory: str = ""
    # DEF-2: приватная биография (секреты персонажа). В промпты НЕ попадает;
    # SSOT для будущего P5-гейта раскрытия (disclosure.py: «LLM не решает»).
    # Публичный фасад — backstory. Формат редактора: optional в JSON профилей.
    private_backstory: str = ""
    # Режиссёрская подсказка — instructions для LLM
    author_notes: str = ""
    inventory_rules: Optional[InventoryProfile] = None
    gender: str = "male"  # "male", "female", "other" — для гендерных окончаний в narrative
    # v2.2 Spatial Ontology: Архетип профессии. Инъектируется из _archetype при загрузке.
    # L1 Bridge: В будущем заменит _archetype на core.compliance_bias
    archetype: str = "commoner"  # "maid", "guard", "thief", "tavern_keeper" и т.д.
    # Species (онтологический audit CCH-12): биологический вид. SSOT для immutable-
    # атрибута, как gender. "" = UNKNOWN — НЕ превращается в "Человек" (anti-pattern
    # routes.py:1279). Заполняется из config/npc/individuals/*.json при наличии
    # авторского источника. ancestry (родословная/происхождение) — отдельное
    # измерение, не сводится к species: гном с человеческой бабушкой ≠ "half-gnome".
    species: str = ""
    # P1 FIX: Жизненный проект (конкретная цель). Меняется при достижении/провале.
    # P5-03: Поле goal удалено как мёртвый код (DOUBLE TRUTH). DecisionHub использует state.life_project.
    # P1-3 v3.0: Ось идентичности (Core Orientation). Не меняемая базовая жизненная направленность.
    # Меняется только через кризис идентичности (падение confidence ниже 0.2 и перестройка убеждений).
    core_orientation: str = "survival"  # family_builder, wealth_creator, warrior, etc.

    # STUB (TZ_CONTENT_POLICY_FUNDAMENT §2.3) -> ACTIVE (TZ-MEMETIC-02 §5.3)
    voice_archetype_id: Optional[str] = None
    """ID архетипа голоса в config/canon/voice_archetypes/*.yaml.
    Пока не используется (None = default). Memetic ТЗ заполнит."""
    identity_attachment: float = 1.0
    """Насколько NPC дорожит своей речью (0..1). Влияет на linguistic_integrity."""
    # CCH-1 / ADR-O-420: возраст в модели (Слой 0 AUTHORING). None = возраст
    # неизвестен — Vacuum (§ENIGMA-003), а не ноль: 0 означал бы «новорождённый».
    birth_epoch: Optional[int] = None
    """Момент рождения на абсолютной оси Calendar.total_seconds.
    None = не задан хроникой. Единственная конверсия — services/chronicle/age_math."""
    age_at_game_start: Optional[int] = None
    """Возраст NPC (полных лет) на первый тик кампании. None = не задан.
    Задаётся только из канонической хроники (ADR-O-420)."""
    # C3 Identity Schema (docs/audits/C3_IDENTITY_SCHEMA_DECISION.md):
    # каноническая идентичность. occupation — ТЕКУЩАЯ профессия (изменяемое
    # состояние социального профиля; значение в анкете = начальный сид,
    # runtime-смена и история — будущий контур), НЕ социальный слой и НЕ
    # ранг организации. epithet — устойчивое прозвище, дополнительное к имени.
    occupation: Optional[str] = None
    """Текущая профессия автора («Кузнец», «Вор»). None = не задана —
    Vacuum, не пустая заглушка (§ENIGMA-003)."""
    epithet: Optional[str] = None
    """Устойчивый эпитет («Серебряная Луна»). None = отсутствует —
    отсутствие эпитета лучше выдуманного."""
    identity_schema: str = ""
    """Маркер режима анкеты: "v2" = name/occupation/epithet раздельны
    (автор нормализовал); "" = legacy — name читается сырой строкой,
    личность загрузчиком НЕ угадывается."""

    @property
    def display_name(self) -> str:
        """Производное представление (C3 §4): name + epithet + occupation.
        В legacy-режиме — сырая строка name без разреза. Без смены регистра;
        обратное восстановление канона из display запрещено."""
        if self.identity_schema != "v2":
            return self.name
        return assemble_display_name(self.name, self.occupation, self.epithet)


# --- СЛОЙ L1: ИДЕНТИЧНОСТЬ (MEDIAN DYNAMICS) ---


@dataclass
class SpatialSnapshotR4:
    """
    R4 Spatial Snapshot. Существует только в рамках одного тика (SceneState).
    Уничтожается после обработки события.
    """

    location_id: str = "unknown"
    local_position: Tuple[float, float, float] = (0.0, 0.0, 0.0)  # X, Y, Z
    standing_on_object: Optional[str] = None  # "barrel_01"
    environment_mods: Dict[str, float] = field(default_factory=dict)  # stability_mod, visibility_mod
