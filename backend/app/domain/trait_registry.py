# path: backend/app/domain/trait_registry.py
# Назначение: ADR-O-461 (T4, вердикт Мастера 2026-12-26) — единый реестр имён черт:
#   имя → носитель, писатель, читатели, семантика, статус. Единственный источник
#   имён: мисматчи писателей/читателей и phantom-связи правятся отдельными шагами
#   ПОСЛЕ записи в реестр (вердикт T4); до записи — изменение имён запрещено.
#   Пространства разведены (вердикт V-1/V-2): attitude-черты (identity_cache,
#   0..1) ≠ диспозиции (identity_dispositions, −1..+1 — отдельный реестр-данные
#   config/npc/dispositions.yaml) ≠ оси воздействия событий (TraitDriftEvent.axes).
# Зависимости: stdlib (dataclasses, enum, typing) — domain-слой, чистые данные.
# Основные сущности: TraitGroup, TraitStatus, TraitInfo, TRAIT_REGISTRY, get_trait.

from dataclasses import dataclass
from enum import Enum
from typing import Dict, Tuple


class TraitGroup(Enum):
    """Группа имён: attitude — социальные черты-отношения (резонанс, V-2);
    promotion — имена promotion-правил (ADR-S86.7); disposition — диспозиции
    (отдельный реестр-данные, V-4/V-8: в этом код-реестре НЕ перечисляются)."""

    ATTITUDE = "attitude"
    PROMOTION = "promotion"


class TraitStatus(Enum):
    """Живость связи имени (аудит условия 8, §3): ALIVE — писатель и живой
    читатель есть; PHANTOM — читатель есть, писателя нет (письмо в песок);
    GHOST — писатель есть, живого читателя нет; MISMATCH — пишут и читают
    разные имена; DEFERRED — связь откладывается вердиктом (B2/Worldview)."""

    ALIVE = "alive"
    PHANTOM = "phantom"
    GHOST = "ghost"
    MISMATCH = "mismatch"
    DEFERRED = "deferred"


@dataclass(frozen=True)
class TraitInfo:
    """Карта имени черты. writer/readers — точки кода (файл:строка, срез f8345760)."""

    name: str
    group: TraitGroup
    writer: str                  # файл:строка; "" — имени никто не пишет
    readers: Tuple[str, ...]     # точки чтения
    semantics: str               # значение черты человеческим языком
    status: TraitStatus
    note: str = ""               # вердикт-заметка (классификация V-2, мисматчи)


TRAIT_REGISTRY: Dict[str, TraitInfo] = {
    # — attitude-черты: писатель резонанс (memory_manager.commit_identity_deltas,
    #   через phases/memory.py Блок 4, каждый тик, actor="player" — V-2: отношение к игроку,
    #   в оси диспозиций не уложится) —
    "distrust_player": TraitInfo(
        "distrust_player", TraitGroup.ATTITUDE, "memory_manager.commit_identity_deltas",
        ("decision_hub.py:1892",), "недоверие к игроку", TraitStatus.ALIVE),
    "paranoid": TraitInfo(
        "paranoid", TraitGroup.ATTITUDE, "memory_manager.commit_identity_deltas",
        ("decision_hub.py:1892",), "подозрительность к окружению", TraitStatus.ALIVE),
    "vindictive": TraitInfo(
        "vindictive", TraitGroup.ATTITUDE, "memory_manager.commit_identity_deltas",
        (), "мстительность", TraitStatus.GHOST,
        "живого читателя нет — запись в песок; читатель по вердикту (Шаг C/C.5)"),
    "trust_bias": TraitInfo(
        "trust_bias", TraitGroup.ATTITUDE, "memory_manager.commit_identity_deltas",
        ("decision_hub.py:1892", "promotion_engine.py:68"),
        "предрасположенность доверять", TraitStatus.ALIVE,
        "единственный живой поведенческий эффект L1 (OBSERVE/TRADE) + promotion-правило"),
    "dependent": TraitInfo(
        "dependent", TraitGroup.ATTITUDE, "memory_manager.commit_identity_deltas",
        (), "зависимость от игрока", TraitStatus.GHOST,
        "читателя нет; promotion-правило читает ДРУГОЕ имя 'dependency' — мисматч (T4)"),
    "obligated": TraitInfo(
        "obligated", TraitGroup.ATTITUDE, "memory_manager.commit_identity_deltas",
        (), "чувство обязанности перед игроком", TraitStatus.GHOST,
        "читателя нет — запись в песок; потребители по вердикту (Шаг C.2 классификация)"),
    "suspicious": TraitInfo(
        "suspicious", TraitGroup.ATTITUDE, "memory_manager.commit_identity_deltas",
        ("decision_hub.py:1892",), "настороженность к незнакомцам", TraitStatus.ALIVE),
    "hypervigilant": TraitInfo(
        "hypervigilant", TraitGroup.ATTITUDE, "memory_manager.commit_identity_deltas",
        (), "гипербдительность", TraitStatus.GHOST,
        "читателя нет — запись в песок; читатель по вердикту (Шаг C.2 классификация)"),
    "grateful": TraitInfo(
        "grateful", TraitGroup.ATTITUDE, "",
        ("verbalization_context.py:143",), "благодарность", TraitStatus.PHANTOM,
        "phantom-read: вербализация читает, писателя нет"),
    # — promotion-имена: писатель promotion (каждые 50 тиков, GREEN GATE ADR-S86.7) —
    "distrusts_strangers": TraitInfo(
        "distrusts_strangers", TraitGroup.PROMOTION, "memory_manager.py:962",
        (), "недоверие к незнакомцам (стабилизированная)", TraitStatus.GHOST,
        "читателя нет — стабилизированные черты ждут потребителя (Шаг C.4 диспозиция-срез)"),
    "eager_to_please": TraitInfo(
        "eager_to_please", TraitGroup.PROMOTION, "memory_manager.py:962",
        (), "стремление угождать (стабилизированное)", TraitStatus.GHOST,
        "читателя нет — ждёт потребителя (Шаг C.4 диспозиция-срез)"),
    "hostile_disposition": TraitInfo(
        "hostile_disposition", TraitGroup.PROMOTION, "memory_manager.py:962",
        (), "враждебная диспозиция (стабилизированная)", TraitStatus.GHOST,
        "читателя нет — ждёт потребителя (Шаг C.4 диспозиция-срез)"),
    "loyal_to_player": TraitInfo(
        "loyal_to_player", TraitGroup.PROMOTION, "memory_manager.py:962",
        (), "верность игроку (стабилизированная)", TraitStatus.ALIVE,
        "живое правило promotion: trust_bias ≥ 0.5"),
    "dependency": TraitInfo(
        "dependency", TraitGroup.PROMOTION, "",
        ("promotion_engine.py:76",), "зависимость (имя promotion-правила)",
        TraitStatus.MISMATCH,
        "MISМАТЧ: писатель пишет 'dependent' (T4) — правило не срабатывает никогда"),
    "resentment": TraitInfo(
        "resentment", TraitGroup.PROMOTION, "",
        ("promotion_engine.py:76",), "склонность накапливать обиды (L1)",
        TraitStatus.DEFERRED,
        "Решение 1 ADR-O-461: L2 resentment (State) — единственный владелец текущей обиды; "
        "L1-одноимённость не вводится до подтверждения семантики"),
    # — phantom-связка порога выживания (B2: DEFERRED до Шага C) —
    "traumatized": TraitInfo(
        "traumatized", TraitGroup.ATTITUDE, "",
        ("life_engine.py:1980",), "травматическая черта", TraitStatus.DEFERRED,
        "порог выживания ADR-O-209-фантом: возврат в Шаге C.5 поверх живого конвейера"),
}


def get_trait(name: str) -> TraitInfo:
    """Карта имени → карта черты; неизвестное имя — KeyError (fail-loud)."""
    return TRAIT_REGISTRY[name]
