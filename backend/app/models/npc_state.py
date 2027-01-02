from __future__ import annotations

# backend/app/models/npc_state.py
"""
Единый источник типов NPC. Жёсткие write-контракты:
  L0 NPCPersonality   — write: NEVER (frozen dataclass)
  L1 NPCIdentityL1    — write: ONLY ResonanceEngine
  L2 NPCState         — write: ONLY StateApplicator
  EventMemory         — write: ONLY MemoryManager

Файл: backend/app/models/npc_state.py
Назначение: Единый источник типов NPC (L0-L2, Enums, Memory)
Зависимости: app.models.behavior_mask (BehaviorMaskState)
Основные сущности: Intent, WillState, EmotionTag, NPCTier, EventMemory, NPCPersonality, NPCIdentityL1, NPCState, DecisionView

R2.1 — NPCState: единый источник правды о динамическом состоянии NPC.
NPCState — центральный узел всей психики.

Принципы:
  - NPCPersonality (frozen) — static, загружается из JSON один раз
  - NPCState (mutable) — dynamic, меняется через StateApplicator
  - DecisionHub читает оба объекта, но пишет только через StateApplicator
  - LLM получает только VerbalizationContext — не сам NPCState

"""


import math

from app.core.debug_gate import debug_print  # PERF-A: гейт print-зондов
from app.models.affect import AffectiveImprint

_math = math
from dataclasses import dataclass, field
from enum import Enum
from typing import TYPE_CHECKING, Any, Dict, List, Optional, Set, Tuple
from uuid import UUID

from app.domain.npc_intent_enum import Intent as Intent  # enum перенесён в домен (INV-DOMAIN-PURITY)
from app.models.behavior_mask import BehaviorMask, BehaviorMaskState

if TYPE_CHECKING:
    from app.models.physical import Condition, Wound
    from app.models.psychological import CausalChain
import logging

from app.domain.traversal import BodyCapabilities, BodyPart
from app.models.npc.beliefs import BeliefState
from app.models.physical import ThreatAccumulator
from app.models.psychological import CausalEntry

logger = logging.getLogger(__name__)


# NPIC Sentinel: Отсутствие данных ≠ нейтральное состояние (§ENIGMA-003).
# Если body_state утерян при холодном старте, NPC переходит в DISABLED состояние.
# Это физический инвариант: агент существует как инертная материя, а не как логический призрак.
# ADR-O-146: IMMUTABLE sentinel — dict() копия обязательна при присвоении.
# Прямое присвоение _npc["body_state"] = BODY_STATE_DISABLED ЗАПРЕЩЕНО —
# shared reference мутируется StateApplicator, заражая ВСЕХ NPC.
BODY_STATE_DISABLED: Any = dict  # 陷阱 guard, используйте dict(BODY_STATE_DISABLED_DATA)
BODY_STATE_DISABLED_DATA = {
    "disabled": True,
    "shock_impulse": 1.0,
    "pain": 100.0,
    "blood_loss": 1.0,
    "consciousness": 0.0,
    "current_hp": 0,
    "fatigue": 100.0,
    # S188 ARCH-SLEEP Phase A: Непрерывные оси телесного режима
    "sleep_pressure": 0.0,  # Накопленная потребность сна (0.0-1.0)
    "arousal": 1.0,  # Физиологическое возбуждение (у отключенного тела максимум)
}

# Здоровое тело — инжектируется при New Game для NPC из static config.
# Отсутствие body_state ≠ нейтральное состояние (§ENIGMA-003),
# но New Game = свежий мир, где все NPC живы и здоровы.
BODY_STATE_HEALTHY = {
    "current_hp": 100,
    # S2B.1: energy — искусственный variable для pipeline proof-of-concept.
    "energy": 100.0,  # 0-100; расход от activity, восстановление от rest
    "hydration": 100.0,  # S2B.3: 0-100; потеря от activity + baseline
    "nutrition": 100.0,  # S2B.4: 0-100; one-way loss (eating = action, future); stock ≠ hunger (S2B.10)
    "max_hp": 100,
    "pain": 0.0,
    "fatigue": 0.0,
    "blood_loss": 0.0,
    "consciousness": 1.0,
    "shock_impulse": 0.0,
    "injuries": [],
    "modifiers": {},
    "statuses": [],
    "life_status": "ALIVE",
    # S188 ARCH-SLEEP Phase A: Непрерывные оси телесного режима
    "sleep_pressure": 0.0,  # Накопленная потребность сна (0.0-1.0)
    "arousal": 0.0,  # Физиологическое возбуждение (покой = 0.0)
}


# ─────────────────────────────────────────────────────────────────────────────
# Enums
# ─────────────────────────────────────────────────────────────────────────────


# Intent enum перенесён в app/domain/npc_intent_enum.py (INV-DOMAIN-PURITY).
# Реэкспортируется в начале файла для обратной совместимости.


class WillState(str, Enum):
    """Единое состояние воли NPC. Объединяет базовые состояния и стадии слома."""

    # Базовые состояния
    FREE = "free"
    COERCED = "coerced"
    DECEPTIVE = "deceptive"
    LOYAL = "loyal"

    # Стадии слома и сопротивления (из app.models.will)
    COMPLY = "comply"
    RELUCTANT = "reluctant"
    DELAY = "delay"
    MISINTERPRET = "misinterpret"
    NEGOTIATE = "negotiate"
    PARTIAL_COMPLY = "partial_comply"
    DISTRESSED = "distressed"
    PANICKED = "panicked"
    DISSOCIATING = "dissociating"
    BROKEN = "broken"
    CONDITIONED = "conditioned"
    COUNTER_OFFER = "counter_offer"  # Аватар предлагает альтернативу выживания
    REFUSE = "refuse"  # Жесткий отказ, готовность к последствиям


class EmotionTag(str, Enum):
    """Текущая эмоция NPC — передаётся в VerbalizationContext."""

    NEUTRAL = "neutral"
    ANGRY = "angry"
    FEARFUL = "fearful"
    HAPPY = "happy"
    SUSPICIOUS = "suspicious"
    GRATEFUL = "grateful"
    DISGUSTED = "disgusted"
    SAD = "sad"


class NPCTier(str, Enum):
    """
    Статический уровень симуляции NPC.
    Назначается при создании кампании — не меняется в runtime.
    MASS  → только флаги присутствия
    MINOR → расписание + редкие события
    MAJOR → полная симуляция DecisionHub
    """

    MASS = "mass"
    MINOR = "minor"
    MAJOR = "major"


# ─────────────────────────────────────────────────────────────────────────────
# EventMemory — L2: смысловая память NPC (из Память.md R5.1)
# Lifecycle: Fresh → Detailed → Compressed → Abstract → Forgotten
# Не участвует в формуле score() — только для вербализации и EXPLAIN.
# ─────────────────────────────────────────────────────────────────────────────


class MemoryStage(str, Enum):
    """Стадия жизненного цикла события в памяти."""

    FRESH = "fresh"  # только что произошло — детальная
    DETAILED = "detailed"  # несколько тиков — ещё точная
    COMPRESSED = "compressed"  # сжатая — детали теряются
    ABSTRACT = "abstract"  # только смысл — уходит в L3 traits
    FORGOTTEN = "forgotten"  # importance < threshold — удаляется


class DiscoveryCrack(str, Enum):
    """Уровень трещины в секрете под давлением (Этап 5).
    NONE — NPC держится. CRACK — запинается. PARTIAL — часть правды. BROKEN — сломлен.
    """

    NONE = "none"
    CRACK = "crack"
    PARTIAL = "partial"
    BROKEN = "broken"


@dataclass(frozen=True)
class EventMemory:
    """
    R5.1 — L2: смысловая память о событии.
    Хранит clarity (чёткость восприятия) и confidence (уверенность в деталях).
    Decay переводит из Fresh → Forgotten через промежуточные стадии.
    """

    event_type: str
    target_id: str
    emotion_tag: str
    day: int
    importance: float  # 0.0–1.0, затухает со временем
    clarity: float = 1.0  # насколько чётко NPC воспринял событие
    confidence: float = 1.0  # уверенность в деталях (снижается при drift)
    decay_rate: float = 0.05  # потеря importance за тик
    stage: MemoryStage = MemoryStage.FRESH
    sequence_id: int = 0
    summary: str = ""  # R1: текст "игрок избил Люсю кулаками"
    npc_id: str = ""  # R1: какой NPC это запоминает

    # Фаза 0: Theatre — поля для origin_events и секретов
    tags: Tuple[str, ...] = ()  # для триггерного поиска (immutable для frozen)
    is_secret: bool = False
    known_by: Tuple[str, ...] = ()  # кто знает (immutable для frozen)
    hidden_from: Tuple[str, ...] = ()  # от кого скрыто (immutable для frozen)
    accessibility: float = 1.0  # 0..1, падает со временем отдельно от importance
    secret_id: Optional[str] = (
        None  # M1/P1+P2: идентичность ФАКТА канона (не экземпляра памяти); (npc_id, secret_id) = отношение «знает»; один факт живёт во многих памятях (holders/поколения/хроника)
    )

    # Этап 6: контракты и обязательства
    fulfilled: bool = False  # обещание выполнено / долг погашен
    contract_ref: str = ""  # ID связанного события (promise_given ↔ fulfilled)

    # Этап 9: сжатие
    is_compressed: bool = False  # это сжатая абстракция
    compressed_from: Tuple[str, ...] = ()  # ID исходных событий (immutable для frozen)

    # 4.3 (мост, этап 3): related_claim_ids — ссылки на ЛИНИИ утверждений
    # (EpistemicRecord), БЕЗ копирования эпистемического содержимого;
    # исходный источник — только через EpistemicStore.
    related_claim_ids: Tuple[str, ...] = ()

    # 4.3/этап-4 (A1-A3): событийное время и происхождение записи.
    # tick = payload["event_tick"] (ADR-O-399, штамп источника/шины);
    # НОЛЬ легален (мир стартует с 0), отсутствие времени = fail-loud.
    # Колонка БД tick legacy — не переименовывается, семантика в контракте.
    tick: int = 0
    # 4.3/этап-4 (словарь provenance): direct_observation | direct_dialogue |
    # chronicle | legacy | unknown; unknown — только невосстановимое.
    provenance: str = "unknown"
    # 3.2/MEM-1 (пerspective записи): роль записывающего относительно события.
    # "actor" — сам совершил (свою реплику/действие); "hearer" — прямой
    # адресат (слышал напрямую); "witness" — свидетель со стороны; "" —
    # легаси/невосстановимо. Канал восприятия (видел/слышал/рассказали)
    # кодируется provenance + clarity; здесь — КТО записывает.
    perspective: str = ""
    # EventBus identity исходного события; пустая строка — legacy/производная память.
    event_id: str = ""
    # Последний игровой день, уже включённый в decay; None для легаси = day записи.
    last_decay_day: Optional[int] = None

    # R8: субъект действия — онтологическая полнота наблюдения (кто совершил)
    actor_id: str = ""  # event.source при создании; "" если неизвестен

    # EMRL E1.0: ссылка на ExperienceTrace вычисляется динамически из
    # mem_id (см. memory_manager.apply: _mem_id = f"{event.id}:{npc_id}:{digest}")
    # и НЕ хранится в NPCState: трейс — проекция интерпретации над памятью,
    # не состояние. Существование трейса — вопрос E2-резолвера.

    def __post_init__(self) -> None:
        # 4.3/этап-7 (A6, словарь ТЗ): «compressed» — операционное значение
        # provenance, легальное ТОЛЬКО у сжатых записей (is_compressed=True);
        # иначе fail-loud — невосстановимое происхождение не маскируем.
        if self.provenance == "compressed" and not self.is_compressed:
            raise ValueError(
                "EventMemory: provenance='compressed' без is_compressed — невалидно (A6)"
            )
        # Защита от невалидных значений при загрузке из JSON
        object.__setattr__(self, "importance", max(0.0, min(1.0, self.importance)))
        object.__setattr__(self, "clarity", max(0.0, min(1.0, self.clarity)))
        object.__setattr__(self, "confidence", max(0.0, min(1.0, self.confidence)))
        object.__setattr__(self, "decay_rate", max(0.0, min(1.0, self.decay_rate)))
        object.__setattr__(self, "accessibility", max(0.0, min(1.0, self.accessibility)))

    def decayed(self, game_days: float = 1.0, mode: str = "episodic") -> "EventMemory":
        """
        Возвращает новый EventMemory с применённым decay по игровым дням.
        Используется WorkingMemory.apply_decay() — не мутирует оригинал.
        Формула (Этап 8): importance × exp(-decay_rate × game_days)

        EMRL E1.1 — режимы распада:
        episodic — доступность деталей. Инвариант «был разговор» не умирает:
                   ниже floor к эпизоду прикрепляется минимальная
                   доступность (ABSTRACT остаётся в recall как факт встречи).
        semantic — используется MemoryCrystal.decayed (не здесь): confidence
                   снижается, знание не удаляется (см. e1.2 контракт).
        """
        # EMRL E1.1: episodic-режим — распад доступности, не знания
        if mode != "episodic":
            # fallback: старое поведение (совместимость; semantic обрабатывается
            # кристаллом, сюда не должен попадать)
            mode = "episodic"
        # Экспоненциальное затухание важности
        new_importance = self.importance * (_math.exp(-self.decay_rate * game_days))
        # Уверенность снижается медленнее — детали теряются постепенно
        new_confidence = self.confidence * (_math.exp(-self.decay_rate * 0.5 * game_days))
        # Accessibility падает медленнее importance — вспомнить легче чем оценить значимость
        new_accessibility = self.accessibility * (_math.exp(-self.decay_rate * 0.3 * game_days))
        new_stage = _resolve_stage(new_importance)

        return EventMemory(
            event_type=self.event_type,
            target_id=self.target_id,
            emotion_tag=self.emotion_tag,
            day=self.day,
            importance=round(new_importance, 4),
            clarity=self.clarity,  # clarity фиксируется в момент восприятия
            confidence=round(new_confidence, 4),
            decay_rate=self.decay_rate,
            stage=new_stage,
            sequence_id=self.sequence_id,
            summary=self.summary,
            npc_id=self.npc_id,
            tags=self.tags,
            is_secret=self.is_secret,
            known_by=self.known_by,
            hidden_from=self.hidden_from,
            accessibility=round(new_accessibility, 4),
            fulfilled=self.fulfilled,
            contract_ref=self.contract_ref,
            is_compressed=self.is_compressed,
            compressed_from=self.compressed_from,
            # 4.3/этап-7: событийное время/происхождение/линии утверждений
            # переживают decay — иначе распад молча обнулял бы контракт
            # этапа 4 (tick=0, provenance="unknown") и мост этапа 5.
            tick=self.tick,
            provenance=self.provenance,
            event_id=self.event_id,
            last_decay_day=(self.last_decay_day if self.last_decay_day is not None else self.day),
            related_claim_ids=self.related_claim_ids,
            actor_id=self.actor_id,
        )

    def to_identity_weight(self) -> Optional[tuple[str, float]]:
        """
        R5.3/R6 — конвертирует ABSTRACT память в вес для L3 Identity.
        Вызывается WorkingMemory при вытеснении события.
        Возвращает (trait_name, delta) или None если не конвертируется.
        """
        if self.stage != MemoryStage.ABSTRACT:
            return None
        # ADR-O-206: Черты кристаллизуются из семантики события (tags) и его важности (importance).
        # EmotionTag изолирован от мутации идентичности.
        #
        # AG1-D4 (сшивка словарей): продюсер тегов — EventSemanticTagger
        # (R8-цепочка, memory_manager.apply) — пишет префиксные social:*-теги;
        # прежний список ждал bare-слова (hostile/gift/...) из другой эпохи —
        # словари не пересекались ни одной лексемой, L3-каскад был мёртв
        # в проде с рождения (замки тестировали фикстуры с ручными тегами).
        # Сшивка здесь, у потребителя: теггер каноничен для R8, не трогаем.
        _HOSTILE_ANY = (
            "hostile",
            "theft",
            "vandalism",
            "combat",  # легаси-слова
            "social:aggression",
            "social:physical_harm",
            "social:intimidation",
            "social:property_harm",
            "social:unknown_threat",
            "social:extreme_harm",
        )
        _AFFILIATIVE_ANY = (
            "gift",
            "trade",
            "alliance",
            "help",  # легаси-слова
            "social:benevolence",
            "social:transaction",
        )
        if any(tag in self.tags for tag in _HOSTILE_ANY):
            return ("resentment", round(self.importance * 0.1, 4))
        if any(tag in self.tags for tag in _AFFILIATIVE_ANY):
            return ("dependency", round(self.importance * 0.1, 4))
        return None

    @property
    def is_forgotten(self) -> bool:
        """Событие можно удалить из памяти."""
        return self.stage == MemoryStage.FORGOTTEN


def _resolve_stage(importance: float) -> MemoryStage:
    """
    Определяет стадию памяти по текущей важности.
    Пороги откалиброваны под decay_rate=0.05.
    """
    if importance >= 0.80:
        return MemoryStage.FRESH
    if importance >= 0.55:
        return MemoryStage.DETAILED
    if importance >= 0.30:
        return MemoryStage.COMPRESSED
    if importance >= 0.10:
        return MemoryStage.ABSTRACT
    return MemoryStage.FORGOTTEN


# ─────────────────────────────────────────────────────────────────────────────
# NPCPersonality — static, из JSON, не меняется в сессии
# ─────────────────────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class NPCPersonality:
    """
    Неизменяемая личность NPC. Загружается из config/npc/ один раз.
    DecisionHub использует как контекст, но не мутирует.
    drives_base — веса для формулы score().
    """

    npc_id: str
    tier: NPCTier
    drives_base: Dict[str, float]  # control, significance, fear, desire
    willpower: float  # 0–100, сопротивление принуждению
    breakpoint: float  # порог стресса для слома воли
    loyalty_base: float  # базовая лояльность (не текущая)
    can_awaken: bool = False  # может ли Minor стать Major через snapshot

    # Голос персонажа — static из JSON. Не меняется в сессии.
    # Пример: "Говоришь грубо, коротко. Называешь всех 'парень'. Материшься."
    voice_profile: str = ""

    # Биография / backstory — короткие ключевые факты из жизни NPC.
    # Пример: "Жена умерла в войну. Учился у старого кузнеца. Боится собак."
    # Не длинная история, а факты. LLM получает как есть.
    backstory: str = ""  # ≤ 200 символов

    # Режиссёрская подсказка — instructions для LLM, не показывается NPC.
    # Пример: "Ты не осознаёшь себя жертвой. Думаешь, что контролируешь ситуацию."
    author_notes: str = ""

    # V8-PSY-1 FIX: Пластичность личности (0.0 - текучая, 1.0 - монолит)
    identity_rigidity: float = 0.5
    # V8-PSY-11 FIX: Социальный гомеостаз (0.0 - отшельник, 1.0 - экстраверт)
    gregariousness: float = 0.5

    def __post_init__(self) -> None:
        total = sum(self.drives_base.values())
        if not (0.98 <= total <= 1.02):
            raise ValueError(
                f"NPCPersonality '{self.npc_id}': "
                f"drives_base сумма должна быть 1.0, получено {total:.4f}. "
                f"Проверь JSON конфигурацию NPC."
            )


# ═════════════════════════════════════════════════════════
# L1 — IDENTITY (semi-stable, пишет ТОЛЬКО ResonanceEngine)
# ═════════════════════════════════════════════════════════


@dataclass
class NPCIdentityL1:
    """
    L1: Кристаллизованные черты личности из паттернов памяти.
    Накапливается через ResonanceEngine — не изменяется напрямую.
    Overlay поверх NPCPersonality.drives_base — не замена.
    """

    npc_id: str
    # Накопленные черты: ключ = trait_name, значение = накопленный вес
    # Пример: {"resentment": 0.34, "dependency": 0.12}
    # WRITE: только ResonanceEngine.apply_resonance()
    active_traits: Dict[str, float] = field(default_factory=dict)

    def overlay_drives(self, base: Dict[str, float]) -> Dict[str, float]:
        """
        Возвращает drives с наложенными trait-весами.
        Читается DecisionHub через DecisionView — не напрямую.
        """
        result = dict(base)
        for trait, weight in self.active_traits.items():
            if trait in result:
                result[trait] = max(0.0, min(1.0, result[trait] + weight))
        return result


# ═════════════════════════════════════════════════════════
# L2 — STATE (volatile, пишет ТОЛЬКО StateApplicator)
# ═════════════════════════════════════════════════════════


# ───────────────────────────────────────────────────────
# RoleChangeEntry — запись о смене профессии (ФАЗА 4-ROLE)
# ─────────────────────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class RoleChangeEntry:
    """Запись о смене роли NPC. Используется в role_history NPCState."""

    from_role: str
    to_role: str
    tick: int
    reason: str


# ───────────────────────────────────────────────────────
# TemporaryDrive — временная цель из эмоционального удара (ФАЗА 4-ROLE.2)
# ─────────────────────────────────────────────────────────────────────────────


@dataclass
class TemporaryDrive:
    """
    Временная цель NPC, порождённая сильным эмоциональным событием.
    Генерируется когда CausalEntry.emotional_impact > 0.7.
    Cap: 3 активных drives (старый удаляется по FIFO).
    Затухает по tick_age > MAX_DRIVE_AGE.
    """

    drive_type: str  # "vengeance", "greed", "desperation", "loyalty_surge"
    urgency: float  # сила мотивации [0..1], затухает со временем
    reason: str  # человекочитаемая причина ("Торнин избил Люсю")
    source_npc_id: str  # кто вызвал (игрок или NPC)
    tick_born: int  # тик создания
    tick_age: int = 0  # тиков с создания (инкрементируется в LifeEngine/WorldTick)

    # Маппинг drive_type → модификаторы intent (для DecisionHub)
    # vengeance → ATTACK+0.3, OBSERVE+0.1
    # greed → TRADE+0.3, REQUEST_SERVICE+0.2
    # desperation → TRADE+0.2, FLEE+0.1
    # loyalty_surge → HELP+0.3, CALL_FOR_HELP+0.2


MAX_ACTIVE_DRIVES: int = 3
MAX_DRIVE_AGE: int = 50  # тиков до автоматического удаления

# Маппинг drive_type → {intent: modifier} (множится на urgency)
DRIVE_INTENT_MODIFIERS: Dict[str, Dict[str, float]] = {
    "vengeance": {
        "attack": 0.30,
        "intimidate": 0.20,
        "observe": 0.10,
        "block_path": 0.15,
    },
    "greed": {
        "trade": 0.30,
        "request_service": 0.20,
        "offer_job": 0.10,
    },
    "desperation": {
        "trade": 0.20,
        "flee": 0.15,
        "seek_ally": 0.15,
    },
    "loyalty_surge": {
        "help": 0.30,
        "call_for_help": 0.20,
        "warn": 0.10,
    },
}


def compute_drive_modifiers(drives: List[TemporaryDrive]) -> Dict[str, float]:
    """
    Вычисляет итоговые модификаторы для DecisionHub из активных драйвов.
    Каждый modifier = base_modifier × drive.urgency.
    Если несколько drives модифицируют один intent — суммируются.
    """
    mods: Dict[str, float] = {}
    for drive in drives:
        if drive.tick_age >= MAX_DRIVE_AGE:
            continue
        intent_map = DRIVE_INTENT_MODIFIERS.get(drive.drive_type, {})
        decay = max(0.0, 1.0 - drive.tick_age / MAX_DRIVE_AGE)
        for intent, base_mod in intent_map.items():
            effective = base_mod * drive.urgency * decay
            mods[intent] = round(mods.get(intent, 0.0) + effective, 4)
    return mods


def age_drives(drives: List[TemporaryDrive]) -> List[TemporaryDrive]:
    """
    Инкрементирует tick_age для всех drives.
    Удаляет просроченные (tick_age >= MAX_DRIVE_AGE).
    Вызывается каждый тик из game_loop.
    """
    surviving: List[TemporaryDrive] = []
    for drive in drives:
        aged = TemporaryDrive(
            drive_type=drive.drive_type,
            urgency=drive.urgency,
            reason=drive.reason,
            source_npc_id=drive.source_npc_id,
            tick_born=drive.tick_born,
            tick_age=drive.tick_age + 1,
        )
        if aged.tick_age < MAX_DRIVE_AGE:
            surviving.append(aged)
    return surviving


# ───────────────────────────────────────────────────────
# NPCState — dynamic, единственный изменяемый объект
# ─────────────────────────────────────────────────────────────────────────────


@dataclass
class PerceptualKernel:
    """Субъективная модель восприятия NPC. Геометрия пространства решений.

    E2.0-c/D2 (DEBT-R9/AUD-D4): guard подполей — PK мутабелен и вложен в
    NPCState, guard хозяина не перехватывает присваивания на подполях
    (экзамен доказал молчаливое принятие прямой записи threat_gradient).
    """

    # Разрешённые писатели: сам модуль (dataclass __init__ + _pk_from_dict)
    # и StateApplicator (единый L2-writer, state_applicator.py:1187-1219).
    # Всё остальное (сценарии/тесты/LLM-обвязки) → ArchitecturalViolationError:
    # снаружи DeltaGate пути в психику нет (INV-LLM-NOT-SSOT).
    _PK_ALLOWED_WRITERS = {
        "app.models.npc_state": {"*"},
        "app.services.npc.state_applicator": {"*"},
        # Тестовые исключения (цензус E2.0-c). ВНИМАНИЕ: causal_state_scenario
        # сюда НЕ вносить — его D2-атака обязана поднимать
        # ArchitecturalViolationError (замок экзамена).
        "tests.sandbox.SUPERBOX.GLOBAL_Economix_Sandbox_scenario": {"*"},
        "tests.sandbox.system.test_t06_belief_pipeline": {"*"},
        # sandbox-стресс-тесты эмулируют давление напрямую в ядре
        # (import как "sandbox.*" — без префикса "tests.", см. conftest)
        "sandbox.stress.test_authority_erosion": {"*"},
        "tests.sandbox.stress.test_authority_erosion": {"*"},
        # Системные sandbox-тесты (класс E2.0-c, прецедент выше) эмулируют
        # давление через PK напрямую. Расширение цензуса = mini-ADR,
        # зафиксировано в отчёте сессии. D-группа сюда НЕ вносится.
        # Двойная форма (conftest кладёт backend/ в sys.path — caller виден
        # и как "sandbox.*"; прецедент test_authority_erosion выше).
    }

    def __setattr__(self, name: str, value: Any) -> None:
        import sys

        _caller = sys._getframe(1).f_globals.get("__name__", "")
        for _mod, _fields in self._PK_ALLOWED_WRITERS.items():
            if _caller == _mod or _caller.startswith(_mod + "."):
                if "*" in _fields or name in _fields:
                    object.__setattr__(self, name, value)
                    return
        from app.errors import ArchitecturalViolationError

        raise ArchitecturalViolationError(f"perceptual_kernel.{name}", _caller)

    threat_gradient: float = 0.0
    trust_gradient: float = 0.0
    uncertainty: float = 0.0
    anomaly_score: float = 0.0
    last_hostile_direction: Optional[str] = None
    dominant_emotion: Optional[str] = None
    # S28: Топология деформации utility-space (накопленное давление)
    aggression_inhibition: float = 0.0  # Сдерживание агрессивных векторов
    initiative_suppression: float = 0.0  # Подавление активных действий (паралич)
    compliance_bias: float = 0.0  # Смещение в сторону подчинения/approach
    # ADR-O-143: Somatic Axis — воспринимаемый телесный дистресс (§ENIGMA-S72).
    # НЕ raw pain/shock, а их проекция через PerceptualKernel.
    # Модулируется личностью (willpower → somatic_resistance) в affective_integrator.
    # Пересчитывается каждый тик из body_state (производное поле, не аккумулируемое).
    somatic_urgency: float = 0.0  # (pain_norm + shock_norm) / 2.0
    # ADR-055: Attention Capture — прерывание когнитивной инерции бытовухи.
    # Не mind-control, а фокус внимания. DecisionHub решает, как реагировать.
    recent_directive: Optional[Dict[str, Any]] = None  # {"source": str, "salience": float, "interrupts_routine": bool}

    @staticmethod
    def can_observe(event: Any, distance: float, observer_id: str, target_id: Optional[str] = None) -> bool:
        """Stage 1 Task 1.5: Event Visibility filter.
        Проверяет, может ли NPC воспринять событие.
        """
        if event.visibility == "private":
            debug_print(
                f"[DIAG_OBSERVE] vis=private obs={observer_id} src={event.source} tgt={target_id} dist={distance} -> {bool(observer_id == event.source)}"
            )
            return bool(observer_id == event.source)
        if event.visibility == "whisper":
            debug_print(
                f"[DIAG_OBSERVE] vis=whisper obs={observer_id} src={event.source} tgt={target_id} dist={distance} -> {bool(observer_id == event.source or observer_id == target_id)}"
            )
            return bool(observer_id == event.source or observer_id == target_id)
        # public
        debug_print(
            f"[DIAG_OBSERVE] vis=public obs={observer_id} src={event.source} tgt={target_id} dist={distance} radius={event.radius} -> {bool(distance <= event.radius)}"
        )
        return bool(distance <= event.radius)


@dataclass
class NPCState:
    """
    Динамическое состояние NPC. Источник правды для DecisionHub.
    Изменяется только через StateApplicator — не напрямую.
    """

    # Stage 0 Task 0.4: Write Guard
    # Разрешённые модули для прямой записи в поля NPCState.
    _ALLOWED_WRITERS = {
        # Системные sandbox-тесты (класс E2.0-c, прецедент
        # test_cross_layer_consistency ниже): эмулируют давление через PK
        # напрямую — field-scoped "perceptual_kernel", не "*". Двойная форма
        # имён (conftest кладёт backend/ в sys.path → caller виден и как
        # "sandbox.*"). Расширение цензуса = mini-ADR, зафиксировано в отчёте
        # сессии. D-группа экзамена сюда НЕ вносится.
        "sandbox.system.test_causal_closure": {"perceptual_kernel"},
        "tests.sandbox.system.test_causal_closure": {"perceptual_kernel"},
        "sandbox.system.test_life_direction_crisis": {"perceptual_kernel"},
        "tests.sandbox.system.test_life_direction_crisis": {"perceptual_kernel"},
        "app.models.npc_state": {"*"},  # __init__ и внутренние методы
        "app.services.npc.state_applicator": {"*"},  # Единственный L2 writer
        "app.services.npc.belief_transition_engine": {"beliefs"},  # Epistemic SSOT
        "app.services.memory.memory_manager": {"narrative_cache", "affective_imprints"},  # Memory SSOT
        "app.services.npc.npc_loader": {"*"},  # TODO: Убрать после Task 0.9 (миграция на StateApplicator)
        "app.services.phases.decision": {"*"},  # TODO: Убрать после Task 0.9
        "app.services.phases.memory": {"*"},  # TODO: Убрать после Task 0.9
        "app.services.npc.life_engine": {"*"},  # TODO: Убрать после Task 0.9
        # S208 (P0-B): канонический владелец runtime-мутаций аватара игрока.
        # Узко, по полям; без "*" и без TODO — это постоянный контракт,
        # а не временная поблажка (см. ADR-запись сессии).
        "app.services.avatar_state_applicator": {"body_state", "stress", "emotion"},

        # GEST (GLOBAL_Economix_Sandbox_scenario): автономная экономическая симуляция
        # без pygame/LLM. Пишет только те дельты, которые в проде применяет
        # StateApplicator (break-дельты BreakProgressEngine, аффективные load/memory
        # интегратора, стресс, emotion, body_state-HP по ADR-HP-UNIFICATION).
        # Узко по полям — постоянный контракт песочницы, НЕ "*" (прецедент
        # avatar_state_applicator выше). Mini-ADR: этап 3 ТЗ V0.5.4.8.1.1, реорганизация
        # npc_sandbox -> GEST; старый npc_sandbox против этого замка был мёртв.
        "tests.sandbox.SUPERBOX.GLOBAL_Economix_Sandbox_scenario": {
            "identity_integrity",
            "pressure_resistance",
            "recent_failures",
            "affective_load",
            "affective_memory",
            "stress",
            "emotion",
            "body_state",
        },
        # P5-03 smoke-тест: сцена сравнивает DecisionHub-скор с/без
        # жизненного проекта — запись поля-входа узко по полям.
        # Имя модуля без префикса "tests." — фактический __name__ под pytest.
        "test_decision_hub_goal_boost": {"life_project", "life_project_state"},
        "tests.test_decision_hub_goal_boost": {"life_project", "life_project_state"},
        # ADR-HP-UNIFICATION инвариант: тест эмулирует dual-write
        # StateApplicator'а (hp + body_state), затем проверяет зеркальность —
        # иммунный контроль, узко по полям (два варианта __name__ под pytest).
        "sandbox.invariants.test_cross_layer_consistency": {"hp", "body_state"},
        "tests.sandbox.invariants.test_cross_layer_consistency": {"hp", "body_state"},
    }

    def __setattr__(self, name: str, value: Any) -> None:
        import sys

        _caller = sys._getframe(1).f_globals.get("__name__", "")

        for mod, fields in self._ALLOWED_WRITERS.items():
            if _caller == mod or _caller.startswith(mod + "."):
                if "*" in fields or name in fields:
                    object.__setattr__(self, name, value)
                    return

        from app.errors import ArchitecturalViolationError

        raise ArchitecturalViolationError(name, _caller)

    npc_id: str
    gender: str = "male"  # "male", "female", "other" — копируется из NPCProfileL0

    # ── Психика ──────────────────────────────────────────────

    stress: float = 0.0  # WRITE: only StateApplicator.apply_tick_recovery

    # ADR-049: Интеграл аффективного давления среды (0.0 – 1.5+).
    # Накапливает threat/uncertainty с течением времени. Вызывает эмоциональный коллапс при превышении порога.
    affective_load: float = 0.0  # WRITE: only StateApplicator._apply_affective_deltas
    # SEL Trace State: Ожидание угрозы (Baseline). Пишется только через sel_trace_commit.
    affective_memory: float = 0.0

    # Социальное давление (EMA): скользящее среднее социального входа (0.0 - нет входа, 1.0 - перегруз).
    social_input_ema: float = 0.0

    # R6.1 — накопленная скрытая агрессия к источнику давления.
    # Используется при выборе FAKE_SUBMISSION и BETRAYAL.
    resentment: float = 0.0

    # R6.1 — психологическая зависимость от источника давления.
    # Растёт при помощи, спасении и формировании привязки.
    dependency: float = 0.0

    # R6.1 — целостность личности (нормализованная шкала 0.0–1.0).
    # Уменьшается ТОЛЬКО через BreakProgressEngine (R6.4).
    identity_integrity: float = 1.0

    # R6.4 — динамическое сопротивление давлению (Anti-abuse).
    pressure_resistance: float = 0.0

    # L2.7: Счётчик недавних неудач (для BreakProgressEngine).
    # Растёт при высоком affective_load, затухает при спокойствии.
    recent_failures: int = 0

    will_state: WillState = WillState.FREE

    # R6.2 — внешний поведенческий паттерн поверх will_state.
    # Читается OpportunityEngine и EmotionalNuanceEngine.
    # NONE = маска отсутствует, поведение соответствует will_state.
    behavior_mask: BehaviorMaskState = field(default_factory=BehaviorMaskState)

    trauma_markers: Set[str] = field(default_factory=set)

    # R7: Эпистемический слой — что NPC считает истиной о мире.
    # WRITE: только BeliefTransitionEngine.commit -> StateApplicator.apply_belief_delta
    # READ: DecisionHub.compute() через beliefs.as_modifiers().
    beliefs: "BeliefState" = field(default_factory=BeliefState)

    # L2.7: LifeDirection (Жизненный проект).
    # Динамическая проекция CoreOrientation (L0), модулированная убеждениями (L2.5).
    # Инициализируется из L0 при спавне. Меняется при кризисе идентичности.
    life_project: str = "survival"
    life_project_state: str = "ACTIVE"  # ADR-O-317: FSM (ACTIVE, COLLAPSING, LOST, SEARCHING, COMMITTED)

    # ── Физиология (Physiology Domain / Body LOD Macro) ────────────────────
    # Мастер Тай: body_state — рантайм контейнер ВСЕЙ физиологии (HP, pain, fatigue, injuries, modifiers).
    # Инициализируется из body_profile при загрузке.
    # WRITE: only StateApplicator.apply_physical
    body_state: Dict[str, Any] = field(default_factory=dict)
    # P2: Субъективная каузальная модель NPC (CFRM)
    perceptual_kernel: PerceptualKernel = field(default_factory=PerceptualKernel)
    # Аффективная память (history-shaped entity). Универсально для NPC и Avatar.
    affective_imprints: Tuple["AffectiveImprint", ...] = ()

    # ── Роль (runtime, ФАЗА 4-ROLE) ──────────────────────────────────────────
    # Текущая профессия NPC. Изначально = archetype из config.
    # Может меняться через RoleTransition при определённых условиях.
    current_role: str = ""

    # История смен ролей для отладки и CausalLedger.
    role_history: List["RoleChangeEntry"] = field(default_factory=list)

    # ── Драйвы личности — runtime canonical (ADR-139: Single Write Authority) ──
    # ЕДИНСТВЕННЫЙ write-path для mutation engine.
    # Инициализируется из npc_dict["drives"] при from_legacy (Layer 2 → runtime).
    # NPCPersonality.drives_base = seed (Layer 1, read-only, used once at spawn).
    # npc_dict["drives"] = serialization mirror (written by to_persistence_dict).
    # ADR-139 TABOO: drives_runtime НЕ читается из personality после spawn.
    drives_runtime: Dict[str, float] = field(default_factory=dict)
    # ADR-O-304: Накопленная энергия деформации для CalibrationEngine (физика фазового перехода)
    strain_memory: Dict[str, float] = field(default_factory=dict)

    # ── Временные драйвы (ФАЗА 4-ROLE.2) ────────────────────────────────────
    # Порождены сильными эмоциональными ударами (emotional_impact > 0.7).
    # Cap: MAX_ACTIVE_DRIVES (3). Затухание по tick_age > MAX_DRIVE_AGE.
    # Модификаторы для DecisionHub вычисляются из drive_type + urgency.
    temporary_drives: List["TemporaryDrive"] = field(default_factory=list)

    # ── Физика (runtime, ШАГ 4 Причинный Слой) ──────────────────────────────
    # НЕОБРАТИМЫЕ изменения: wounds — формируют идентичность NPC.
    # ПОЛУОБРАТИМЫЕ: conditions — затухают, но влияют на решения.
    # ОБРАТИМЫЕ: hp, threat — меняются каждый тик.
    #
    # ADR-HP-UNIFICATION: hp/max_hp — deprecated. Canonical source = body_state["current_hp"]
    # и body_state["max_hp"]. Поля оставлены для обратной совместимости со старым
    # N-23 FIX: Поля hp/max_hp удалены. Единственный источник истины — body_state.
    # ADR-O-333: Embodied Traversal Architecture. Контракт физического тела.
    body_capabilities: BodyCapabilities = field(default_factory=BodyCapabilities)
    conditions: Dict[str, "Condition"] = field(default_factory=dict)
    wounds: List["Wound"] = field(default_factory=list)
    threat_accumulator: "ThreatAccumulator" = field(default_factory=lambda: ThreatAccumulator())
    posture: str = "standing"  # standing, staggered, prone

    @property
    def effective_hp(self) -> float:
        """Canonical HP: читает из body_state. ADR-HP-UNIFICATION."""
        if self.body_state and "current_hp" in self.body_state:
            return float(self.body_state["current_hp"])
        return 0.0  # Fallback на 0.0, если body_state не инициализирован

    @property
    def effective_max_hp(self) -> float:
        """Canonical max HP: читает из body_state."""
        if self.body_state and "max_hp" in self.body_state:
            return float(self.body_state["max_hp"])
        return 0.0  # Fallback на 0.0

    # ── Эмоция (накопительная) ────────────────────────────────────────────────
    emotion: EmotionTag = EmotionTag.NEUTRAL
    emotion_delta: float = 0.0

    # volatile-модификаторы состояния: пишутся StateApplicator, затухают по тикам
    state_modifiers: Dict[str, float] = field(default_factory=dict)

    # ADR-O-304: Trait Dynamics — энергия активации черт (гистерезис).
    # Накапливается при получении trait_updates, затухает каждый тик.
    # Если превышает THETA_UP — черта активируется в state_modifiers.
    # Если падает ниже THETA_DOWN — черта начинает обычный decay.
    trait_activation: Dict[str, float] = field(default_factory=dict)

    # ── Intent ────────────────────────────────────────────────────────────────
    intent: Optional[Intent] = None
    intent_target: Optional[str] = None
    intent_formed_at: int = 0
    intent_duration: int = 0  # тиков держится текущий intent
    intent_progress_ticks: int = 0  # тиков с реальным прогрессом (значимые дельты)
    last_intent_change: int = 0  # тик последней смены intent
    pressure_accumulator: Dict[Tuple[str, str], float] = field(
        default_factory=dict
    )  # (from, to) → накопленное давление

    # ── Кэш отношений ────────────────────────────────────────────────────────
    relationship_cache: Dict[str, Dict[str, float]] = field(default_factory=dict)
    cache_timestamp: int = 0

    # ── Narrative facts (max 2 для LLM) ──────────────────────────────────────
    # Только EventMemory — NarrativeFact удалён в Этапе 2.4.
    # verbalization_context использует getattr для доступа к clarity/confidence.
    narrative_cache: Tuple["EventMemory", ...] = field(default_factory=tuple)

    # ── Causal Ledger — паспорт изменений состояния (Шаг 3) ──────────────────
    # Хранит последние N записей CausalEntry для отладки и Social Propagation.
    # Не сохраняется в JSON — только runtime.
    causal_ledger: List["CausalEntry"] = field(default_factory=list)

    # ── Позиция (кэш из SceneState) ───────────────────────────────────────────
    # Удалено: cached_position (ADR-0015 призрачный кэш)
    # Удалено: position_valid (ADR-0015)

    def __post_init__(self) -> None:
        """Защита от повреждённых данных на входе."""
        self.stress = max(0.0, min(100.0, self.stress))

        # R6.1/R6.4 — защита диапазонов параметров личности и сопротивления
        self.resentment = max(0.0, min(100.0, self.resentment))
        self.dependency = max(0.0, min(100.0, self.dependency))
        self.identity_integrity = max(0.0, min(1.0, self.identity_integrity))
        self.pressure_resistance = max(0.0, min(100.0, self.pressure_resistance))

        self.emotion_delta = max(-100.0, min(100.0, self.emotion_delta))
        if self.intent is not None and self.intent_target is None:
            if self.intent not in (
                Intent.IDLE,
                Intent.OBSERVE,
                Intent.FLEE,
                Intent.EXPLAIN,
                # S262 (idle-краш guard_borko): broadcast-интенты не требуют
                # персонального адресата — их семантика 'all' (S254:
                # SPREAD_RUMOR→'all' — живой production-прецедент; P6-зонды
                # S256). Резолвер на idle возвращает None (actor=сам NPC),
                # валидатор крашил тик пустой комнаты. Target-обязательные
                # (TALK/WARN/TRADE/...) — по-прежнему строгие.
                Intent.SPREAD_RUMOR,
                Intent.CALL_FOR_HELP,
                # Аудит релиза (BUG-01): REQUEST_SERVICE при краше резолвера
                # цели приходит без target — семантика broadcast ('all'),
                # аналогично S262. Target-обязательные (TALK/WARN/TRADE) —
                # по-прежнему строгие. Слой 2 из двух: слой 1 (DecisionHub
                # деградация при target=None) — отдельным шагом.
                Intent.REQUEST_SERVICE,
            ):
                raise ValueError(f"NPC {self.npc_id} has intent {self.intent.name} without target")

    def set_life_project_state(self, value: str) -> None:
        """Владелец поля: FSM-переход life_project_state (значения —
        ровно то, что пишет LifeProjectResolver.resolve: :42/53/59/63/70/78/82).
        COMMITTED — записываемое значение (SEARCHING→COMMITTED :78), не только
        источник перехода. Вне множества — ValueError, не тихий сдвиг."""
        _states = frozenset({"ACTIVE", "COMPLETED", "COLLAPSING", "LOST", "SEARCHING", "COMMITTED"})
        if value not in _states:
            raise ValueError(f"NPC {self.npc_id}: life_project_state={value!r} вне FSM {_states}")
        self.life_project_state = value

    def apply_stress_delta(self, delta: float) -> None:
        """Владелец поля: стресс 0..100 (паттерн __post_init__:858, avatar_state_applicator:62)."""
        self.stress = max(0.0, min(100.0, self.stress + delta))

    def set_life_project(self, value: str) -> None:
        """Владелец поля: тег life_project (не FSM; значение из _CRISIS_TRANSITIONS.get — домен из кода не извлекается)."""
        self.life_project = value

    # ── Stage 1 Task 1.4: Causal Ledger API ────────────────────────────────
    def query_ledger(
        self, field: Optional[str] = None, tick_range: Optional[Tuple[int, int]] = None
    ) -> List["CausalEntry"]:
        """Возвращает отфильтрованные записи из causal_ledger."""
        results = []
        for entry in self.causal_ledger:
            if field and entry.field != field:
                continue
            if tick_range:
                t_start, t_end = tick_range
                if not (t_start <= entry.tick <= t_end):
                    continue
            results.append(entry)
        return results

    def trace_causal_chain(self, state_delta_id: UUID) -> Optional["CausalChain"]:
        """Строит полную причинную цепочку (8 шагов) для конкретной дельты.
        В текущей реализации возвращает CausalChain только с state_delta.
        Для полного замыкания (8 из 8) требуется интеграция с EventCompiler/MemoryManager.
        """
        from app.models.psychological import CausalChain

        # Пока ищем только саму дельту. Остальные шаги будут добавлены в Stage 1.
        _delta = None
        for entry in self.causal_ledger:
            if entry.cause and entry.cause.source_event_id == state_delta_id:
                _delta = entry
                break
            # Фоллбэк: если cause нет, ищем по tick (упрощённая трассировка)
            if entry.tick == int(state_delta_id.int & 0xFFFFFFFF):
                _delta = entry
                break

        if not _delta:
            return None

        return CausalChain(
            state_delta=_delta,
        )

    # Удалено: _cached_distance_to (ADR-0015)

    def get_top_narrative_facts(self, n: int = 2) -> Tuple[Any, ...]:
        """Top-N фактов по importance."""
        return tuple(sorted(self.narrative_cache, key=lambda f: f.importance, reverse=True)[:n])

    def snapshot(self) -> Dict[str, Any]:
        """
        Сериализуемый снимок — для логов калибровки R4.2 и сохранений.
        Только данные, без методов.
        """
        return {
            "npc_id": self.npc_id,
            "stress": self.stress,
            # R6.1 — состояние накопленного давления личности
            "resentment": self.resentment,
            "dependency": self.dependency,
            "identity_integrity": self.identity_integrity,
            "pressure_resistance": self.pressure_resistance,
            "will_state": self.will_state.value,
            # R6.2 — поведенческая маска
            "behavior_mask": self.behavior_mask.mask.value,
            "behavior_mask_intensity": self.behavior_mask.intensity,
            "behavior_mask_applied_at_day": self.behavior_mask.applied_at_day,
            "emotion": self.emotion.value,
            "emotion_delta": self.emotion_delta,
            "state_modifiers": dict(self.state_modifiers),
            "trait_activation": dict(self.trait_activation),
            "life_project": self.life_project,
            "life_project_state": self.life_project_state,
            "trauma_markers": list(self.trauma_markers),
            "intent": self.intent.value if self.intent else None,  # noqa: ENIGMA001
            "intent_target": self.intent_target,
            "intent_duration": self.intent_duration,
            "intent_progress_ticks": self.intent_progress_ticks,
            "last_intent_change": self.last_intent_change,
            # P1 ARCH: relationship_cache — эфемерный read-cache. НЕ сериализуется.
            # SSOT = RelationshipStore. Персистенция кэша = DOUBLE TRUTH.
        }

    @staticmethod
    def to_persistence_dict(state: "NPCState", npc_dict: Dict[str, Any]) -> None:
        """
        Сериализует NPCState в runtime dict (npc_runtime.json / SQLite).
        Вызывается ПОСЛЕ StateApplicator.apply() — единственная точка записи.
        Мутирует npc_dict (вызывающий должен сохранить через _save_npcs).
        """
        psyche = npc_dict.setdefault("psyche", {})
        ss = npc_dict.setdefault("social_stats", {})

        # Идентичность — без этого from_legacy в следующем тике получит "unknown"
        npc_dict["npc_id"] = state.npc_id
        npc_dict["id"] = state.npc_id
        # Living Activity (R1): роль переживает round-trip (§12.2 WARA —
        # from_legacy читает, to_persistence_dict обязан писать)
        if state.current_role:
            npc_dict["current_role"] = state.current_role

        # [GC-I01-E1] DEBT-INTENT-SOURCE closure: intent-блок переживает
        # round-trip — по прецеденту current_role/WARA §12.2 (from_legacy
        # читает, to_persistence_dict обязан писать). NPCState.intent = SSOT;
        # npc_dict = проекция (второй writer запрещён). Полный блок из 6 полей:
        # частичная проекция (intent без formed_at/duration) создаёт ложную
        # семантику «вечно только что сменился» — инерция DecisionHub живёт на
        # счётчиках (StateApplicator._apply_intent).
        npc_dict["intent"] = state.intent.value if state.intent else None  # noqa: ENIGMA001
        npc_dict["intent_target"] = state.intent_target
        npc_dict["intent_formed_at"] = state.intent_formed_at
        npc_dict["intent_duration"] = state.intent_duration
        npc_dict["intent_progress_ticks"] = state.intent_progress_ticks
        npc_dict["last_intent_change"] = state.last_intent_change

        # [A2/D-A02 / WARA §12.2] pressure_accumulator round-trip.
        # causality_manifest.py:141 — DEBT, organ=relationship, terminal=decision,
        # authority=CG-D-B1: персистенция обязательна (иначе каждый тик начинается
        # с accumulated=0.0 — гистерезис DecisionHub мёртв). Tuple-key → "from|to".
        npc_dict["pressure_accumulator"] = {
            f"{_pk[0]}|{_pk[1]}": float(_pv) for _pk, _pv in (state.pressure_accumulator or {}).items()
        }

        # ADR-139: drives_runtime → npc_dict["drives"] (serialization mirror).
        # Write authority = state.drives_runtime. npc_dict = projection only.
        # Без этого mutation engine теряет результаты между тиками.
        if state.drives_runtime:
            npc_dict["drives"] = dict(state.drives_runtime)
        # ADR-O-304: Сериализация энергии деформации (TSHL state)
        if state.strain_memory:
            npc_dict["strain_memory"] = dict(state.strain_memory)

        # N-23 FIX: Прекращаем писать hp/max_hp в npc_dict. Внешний код должен читать только из body_state.
        # Психика
        psyche["stress"] = state.stress
        psyche["state"] = state.will_state.value
        psyche["identity_integrity"] = state.identity_integrity
        psyche["pressure_resistance"] = state.pressure_resistance
        psyche["recent_failures"] = state.recent_failures
        # [Этап A / WARA §12.2] BehaviorMask round-trip: from_legacy (блок
        # V8-PSY-5 ниже) читает psyche[behavior_mask*] — писатель обязан писать
        # (прецедент GC-I01-E1 intent-блока). applied_at_day — None-able:
        # None = «никогда не накладывалась» (0-sentinel запрещён, F15).
        psyche["behavior_mask"] = state.behavior_mask.mask.value
        psyche["behavior_mask_intensity"] = state.behavior_mask.intensity
        psyche["behavior_mask_applied_at_day"] = state.behavior_mask.applied_at_day
        # L2.7: LifeDirection — персистенция динамического жизненного проекта
        psyche["life_project"] = state.life_project
        psyche["life_project_state"] = state.life_project_state
        psyche["trauma_flags"] = (
            list(state.trauma_markers) if isinstance(state.trauma_markers, (set, list, tuple)) else []
        )
        # Фаза A Шаг 8 (аудит P0 №3): beliefs не пережив границу тика, инерция
        # (0.70/0.75) работала с old=0 каждый тик. Сериализация: тип (значение
        # str-Enum) → [value, confidence, source, timestamp].
        # P2 FIX (USL-2): round-trip safety. to_persistence_dict вызывается
        # многократно за тик (pipeline_runner × 2, domain_phases, state_applicator,
        # phases/memory × 2). Первый вызов с пустым state.beliefs (BeliefState(),
        # ещё не гидратированным) перезаписывал psyche["beliefs"] = {} в shared
        # npc_dict из LifeEngine cache, убивая beliefs для всех последующих
        # вызовов load_l2_state_from_runtime_dict (psyche.get("beliefs") → {}).
        # Защита: НЕ перезаписывать psyche["beliefs"] пустым, если там уже есть
        # beliefs (канонический seed). Round-trip соблюдён: непустое → пишется;
        # пустое + psyche уже пустое → остаётся пустым; пустое + psyche
        # непустое → сохраняем psyche (защита от ложной перезаписи).
        if state.beliefs is not None:
            _beliefs_out: Dict[str, List[Any]] = {}
            for _bt, _frag in state.beliefs.all().items():
                _beliefs_out[_bt.value] = [
                    _frag.value,
                    _frag.confidence,
                    _frag.source,
                    _frag.timestamp,
                ]
            _existing_beliefs = psyche.get("beliefs")
            if _beliefs_out:
                psyche["beliefs"] = _beliefs_out
            elif not _existing_beliefs:
                psyche["beliefs"] = _beliefs_out
            # else: _beliefs_out пуст, _existing_beliefs непуст — сохраняем
            # существующий psyche["beliefs"] (защита seed от перезаписи пустым)

        # Социальные статы (из relationship_cache → player entry)
        rc = state.relationship_cache
        _player_rc = rc.get("player", {})
        ss["trust"] = _player_rc.get("trust", 0.0)
        ss["fear_of_player"] = _player_rc.get("fear", 0.0)
        ss["debt"] = _player_rc.get("debt", 0.0)

        # P1 ARCH FIX: НЕ пишем relationship_cache в to_persistence_dict.
        # SSOT = RelationshipStore. Персистенция кэша = DOUBLE TRUTH.
        # Социальные статы (trust/fear) сохраняются через StateApplicator → RelationshipStore.update()

        # narrative_cache — сериализация в список dict для JSON
        if state.narrative_cache:
            _cache_list = []
            for _item in state.narrative_cache:
                _d = {**_item.__dict__, "_memory_type": type(_item).__name__}
                # tuple не сериализуется в JSON — конвертируем
                if "tags" in _d and isinstance(_d["tags"], tuple):
                    _d["tags"] = list(_d["tags"])
                if "known_by" in _d and isinstance(_d["known_by"], tuple):
                    _d["known_by"] = list(_d["known_by"])
                if "hidden_from" in _d and isinstance(_d["hidden_from"], tuple):
                    _d["hidden_from"] = list(_d["hidden_from"])
                _cache_list.append(_d)
            npc_dict["narrative_cache"] = _cache_list

        # causal_ledger — сериализация для God Mode и persistence
        if state.causal_ledger:
            npc_dict["causal_ledger"] = [entry.to_dict() for entry in state.causal_ledger]

        # body_state — ВСЯ физиология (pain, blood_loss, shock_impulse, injuries, statuses)
        # ADR-124 / Rule 44: Пишем ВСЕГДА когда body_state не None.
        # Пустой dict {} = здоровое тело, не "нет тела".
        # `if state.body_state:` убито — falsy check на dict = молчаливая потеря данных.
        if state.body_state is not None:
            npc_dict["body_state"] = state.body_state

        # ADR-O-333: Сериализация контракта тела (BodyCapabilities)
        if state.body_capabilities:
            _caps = state.body_capabilities
            npc_dict["body_capabilities"] = {
                "radius": _caps.radius,
                "height": _caps.height,
                "can_walk": _caps.can_walk,
                "can_jump": _caps.can_jump,
                "max_jump_height": _caps.max_jump_height,
                "max_jump_distance": _caps.max_jump_distance,
                "movement_speed": _caps.movement_speed,
                # Шаг 1.6 / вердикт Мастера 2027-01-03: масса (К-9) и личная
                # тяжесть (ци-путь) — зеркало контракта тела в persistence.
                "mass_kg": _caps.mass_kg,
                "gravity_scale": _caps.gravity_scale,
                "body_parts": [
                    {
                        "zone_id": part.zone_id,
                        "offset_x": part.offset_x,
                        "offset_y": part.offset_y,
                        "offset_z": part.offset_z,
                        "size_w": part.size_w,
                        "size_h": part.size_h,
                        "size_d": part.size_d,
                        "mass_share": part.mass_share,
                        "capsule_axis_x": part.capsule_axis_x,
                        "capsule_axis_y": part.capsule_axis_y,
                        "capsule_axis_z": part.capsule_axis_z,
                    }
                    for part in _caps.body_parts
                ],
            }

        # perceptual_kernel — субъективная модель восприятия (ADR-O)
        # Без этого threat_gradient/initiative_suppression теряются между тиками → DOUBLE TRUTH
        if state.perceptual_kernel:
            pk = state.perceptual_kernel
            npc_dict["perceptual_kernel"] = {
                "threat_gradient": pk.threat_gradient,
                "trust_gradient": pk.trust_gradient,
                "uncertainty": pk.uncertainty,
                "anomaly_score": pk.anomaly_score,
                "last_hostile_direction": pk.last_hostile_direction,
                "dominant_emotion": pk.dominant_emotion,
                "aggression_inhibition": pk.aggression_inhibition,
                "initiative_suppression": pk.initiative_suppression,
                "compliance_bias": pk.compliance_bias,
                "somatic_urgency": pk.somatic_urgency,  # ADR-O-143: воспринимаемый телесный дистресс
                "recent_directive": pk.recent_directive,
            }

        # affective_load — интеграл давления (ADR-049)
        npc_dict["affective_load"] = state.affective_load
        # affective_memory — ожидание угрозы (SEL Baseline)
        npc_dict["affective_memory"] = state.affective_memory
        # social_input_ema — поле континуального социального давления
        npc_dict["social_input_ema"] = state.social_input_ema

        # emotion — текущая эмоция (ADR-116)
        # Без этого emotion сбрасывается в NEUTRAL каждый тик → DOUBLE TRUTH → _emotion_modifier() = 0.0
        # ADR-O-331: Round-Trip Safety. emotion может быть строкой после загрузки из JSON.
        _emo = state.emotion
        npc_dict["emotion"] = _emo.value if hasattr(_emo, "value") else _emo
        npc_dict["emotion_delta"] = state.emotion_delta


# ─────────────────────────────────────────────────────────────────────────────
# NPCStateAdapter — миграция без большого взрыва
# ─────────────────────────────────────────────────────────────────────────────


def _pk_from_dict(pk_dict: Dict[str, Any]) -> PerceptualKernel:
    """Создаёт PerceptualKernel из сериализованного dict.

    Без этого from_legacy() создаёт ядро с нулями → DOUBLE TRUTH.
    """
    if not pk_dict:
        return PerceptualKernel()
    return PerceptualKernel(
        threat_gradient=float(pk_dict.get("threat_gradient", 0.0)),
        trust_gradient=float(pk_dict.get("trust_gradient", 0.0)),
        uncertainty=float(pk_dict.get("uncertainty", 0.0)),
        anomaly_score=float(pk_dict.get("anomaly_score", 0.0)),
        last_hostile_direction=pk_dict.get("last_hostile_direction"),
        dominant_emotion=pk_dict.get("dominant_emotion"),
        aggression_inhibition=float(pk_dict.get("aggression_inhibition", 0.0)),
        initiative_suppression=float(pk_dict.get("initiative_suppression", 0.0)),
        compliance_bias=float(pk_dict.get("compliance_bias", 0.0)),
        somatic_urgency=float(pk_dict.get("somatic_urgency", 0.0)),  # ADR-O-143
        recent_directive=pk_dict.get("recent_directive"),
    )


def _emotion_from_str(tag_str: str) -> EmotionTag:
    """Безопасная конвертация строки в EmotionTag.

    Маппит теги из affective pipeline ("fear", "panic", "rage", "anxious", "confusion")
    в canonical EmotionTag values ("fearful", "angry", "suspicious").
    Без этого строковые теги ломают _emotion_modifier() — str не имеет .value.
    """
    _PIPELINE_TO_CANONICAL = {
        "fear": "fearful",
        "panic": "fearful",
        "anxious": "suspicious",
        "confusion": "suspicious",
        "rage": "angry",
    }
    canonical = _PIPELINE_TO_CANONICAL.get(tag_str, tag_str)
    try:
        return EmotionTag(canonical)
    except ValueError as e:
        logger.debug(f"Invalid EmotionTag, returning NEUTRAL: {e}")
        return EmotionTag.NEUTRAL


class NPCStateAdapter:
    """
    R2.1 — Переходный адаптер от legacy npc dict к NPCState.
    Позволяет мигрировать life_engine и npc_cognition инкрементально.
    Удалить после полного перехода на NPCState.
    """

    @staticmethod
    def from_legacy(npc_dict: Dict[str, Any]) -> NPCState:
        """Создаёт NPCState из legacy npc dict."""
        psyche = npc_dict.get("psyche", {})

        # ADR-139: drives_runtime — Restore Gate (Single Write Authority).
        # Вычисляем ДО return — нельзя присваивать внутри аргументов вызова.
        # Spawn: npc_dict["drives"] → state.drives_runtime.
        # Если drives отсутствуют — fallback на defaults (как personality_from_legacy).
        import math as _math

        _drives_raw = dict(
            npc_dict.get(
                "drives",
                {
                    "control": 0.25,
                    "significance": 0.25,
                    "fear": 0.25,
                    "desire": 0.25,
                },
            )
        )
        # Restore Gate: нормализация при загрузке из persistence
        if _drives_raw:
            _total = sum(_drives_raw.values())
            if _total > 0 and abs(_total - 1.0) > 1e-6:
                for _dk in _drives_raw:
                    _drives_raw[_dk] /= _total
            for _dk, _dv in list(_drives_raw.items()):
                if _math.isnan(_dv) or _math.isinf(_dv):
                    _drives_raw[_dk] = 0.25
                elif not (0.0 <= _dv <= 1.0):
                    _drives_raw[_dk] = max(0.01, min(1.0, _dv))

        # L2.7: LifeDirection — динамическая проекция L0.
        # P2: Обратная совместимость. Если нет life_project, берём старое life_direction или L0.
        _life_project = psyche.get(
            "life_project", psyche.get("life_direction", npc_dict.get("core_orientation", "survival"))
        )
        _life_project_state = psyche.get("life_project_state", "ACTIVE")

        # [Этап A] Контракт applied_at_day: None = «никогда не накладывалась».
        # Старые состояния без ключа → None (маски в них не было — семантически
        # истинно, обратная совместимость без миграции). Guard обязателен:
        # int(None) — краш.
        _mask_day_raw = psyche.get("behavior_mask_applied_at_day")
        _mask_day = None if _mask_day_raw is None else int(_mask_day_raw)

        return NPCState(
            npc_id=npc_dict.get("npc_id", npc_dict.get("id", "unknown")),
            stress=float(psyche.get("stress", 0)),
            drives_runtime=_drives_raw,
            life_project=_life_project,
            life_project_state=_life_project_state,
            # R6.1/R6.4 — новые параметры личности (если отсутствуют — дефолты)
            resentment=float(psyche.get("resentment", 0.0)),
            dependency=float(psyche.get("dependency", 0.0)),
            identity_integrity=float(psyche.get("identity_integrity", 1.0)),
            pressure_resistance=float(psyche.get("pressure_resistance", 0.0)),
            recent_failures=int(psyche.get("recent_failures", 0)),
            will_state=WillState(psyche.get("state", "free")),
            trauma_markers=set(psyche.get("trauma_flags", [])),
            # P1 ARCH FIX: relationship_cache — эфемерный read-cache.
            # НЕ восстанавливаем из персистенса. SSOT = RelationshipStore.
            # Заполняется на этапе обогащения в tick_orchestrator / npc_tick_pipeline.
            relationship_cache={},
            causal_ledger=[CausalEntry.from_dict(e) for e in npc_dict.get("causal_ledger", [])],
            # body_state — физиология (pain, blood_loss, shock_impulse, injuries, statuses)
            # Без этого state.body_state всегда пустой → StateApplicator пересоздаёт его каждый раз
            body_state=dict(npc_dict.get("body_state", {})),
            # ADR-O-333: Восстановление контракта тела (BodyCapabilities)
            body_capabilities=BodyCapabilities(
                **{
                    k: v
                    for k, v in npc_dict.get("body_capabilities", {}).items()
                    if k in BodyCapabilities.__dataclass_fields__
                    and k != "body_parts"
                },
                body_parts=tuple(
                    BodyPart(
                        **{
                            field: value
                            for field, value in part.items()
                            if field in BodyPart.__dataclass_fields__
                        }
                    )
                    for part in npc_dict.get("body_capabilities", {}).get("body_parts", [])
                    if isinstance(part, dict) and part.get("zone_id")
                ),
            ),
            # perceptual_kernel — восстановление из dict (ADR-O)
            # Без этого threat_gradient/initiative_suppression = 0.0 каждый тик
            perceptual_kernel=_pk_from_dict(npc_dict.get("perceptual_kernel", {})),
            # affective_load — восстановление интеграла давления (ADR-049)
            affective_load=float(npc_dict.get("affective_load", 0.0)),
            # affective_memory — восстановление ожидания угрозы (SEL Baseline)
            affective_memory=float(npc_dict.get("affective_memory", 0.0)),
            # social_input_ema — восстановление поля социального давления
            social_input_ema=float(npc_dict.get("social_input_ema", 0.0)),
            # V8-PSY-5 FIX: Восстановление behavior_mask из psyche sub-dict
            behavior_mask=BehaviorMaskState(
                mask=BehaviorMask(psyche.get("behavior_mask", "none")),
                intensity=float(psyche.get("behavior_mask_intensity", 0.0)),
                applied_at_day=_mask_day,
            ),
            emotion=_emotion_from_str(npc_dict.get("emotion", "neutral")),
            emotion_delta=float(npc_dict.get("emotion_delta", 0.0)),
            # [GC-I01-E1b] intent-блок: round-trip from_legacy (гасит
            # перезатиратель decision.py: persist без чтения стирал блок).
            # Safe-map по прецеденту load_l2_state_from_runtime_dict:
            # мусор/отсутствие -> None/дефолты (pre-fix сейвы — тот же путь).
            intent=(
                Intent(npc_dict["intent"])  # noqa: ENIGMA001
                if npc_dict.get("intent")
                else None
            ),
            intent_target=npc_dict.get("intent_target") or None,
            intent_formed_at=int(npc_dict.get("intent_formed_at", 0) or 0),
            intent_duration=int(npc_dict.get("intent_duration", 0) or 0),
            intent_progress_ticks=int(npc_dict.get("intent_progress_ticks", 0) or 0),
            last_intent_change=int(npc_dict.get("last_intent_change", 0) or 0),
            # [A2/D-A02 / WARA §12.2] pressure_accumulator round-trip (см. writer
            # в to_persistence_dict). Десериализация "from|to"-ключа обратно в tuple.
            pressure_accumulator={
                tuple(_k.split("|", 1)): float(_v)
                for _k, _v in (npc_dict.get("pressure_accumulator") or {}).items()
                if "|" in _k
            },
            # Living Activity (R1-фикс, инвариант ROLE_AUTHORITATIVE):
            # рантайм-роль первая (RoleTransition пишет при смене),
            # status_profile.title — фолбэк рождения. Без этого гейт
            # COMBAT_CAPABLE_ROLES всегда видел пустую роль («пустая =
            # не блокируем») — 62 ambush Торнина за сессию.
            current_role=str(
                npc_dict.get("current_role", "") or (npc_dict.get("status_profile") or {}).get("title", "") or ""
            ),
        )


# ─────────────────────────────────────────────────────────────────────────────
# NPCPersonality builder — из legacy dict
# ─────────────────────────────────────────────────────────────────────────────


def personality_from_legacy(npc_dict: Dict[str, Any]) -> NPCPersonality:
    """Создаёт frozen NPCPersonality из legacy npc dict."""
    psyche = npc_dict.get("psyche", {})
    tier_str = npc_dict.get("tier", "major")
    try:
        tier = NPCTier(tier_str)
    except ValueError:
        tier = NPCTier.MAJOR

    return NPCPersonality(
        npc_id=npc_dict.get("npc_id", npc_dict.get("id", "unknown")),
        tier=tier,
        drives_base=dict(
            npc_dict.get(
                "drives",
                {
                    "control": 0.25,
                    "significance": 0.25,
                    "fear": 0.25,
                    "desire": 0.25,
                },
            )
        ),
        willpower=float(psyche.get("willpower", 50)),
        breakpoint=float(psyche.get("breakpoint", 80)),
        loyalty_base=float(psyche.get("loyalty_true", 50)),
        # W-IR (S208): калибруемый параметр личности из psyche; default = default
        # dataclass (0.5) — нулевой дифф для конфигов без ключа. Ранее поле было
        # жёстко некалибруемым (всегда 0.5) — см. лабораторию калибровки (ADR-O-361).
        identity_rigidity=float(psyche.get("identity_rigidity", 0.5)),
        can_awaken=bool(npc_dict.get("can_awaken", False)),
        voice_profile=npc_dict.get("voice_profile", ""),
        backstory=npc_dict.get("backstory", ""),
        author_notes=npc_dict.get("author_notes", ""),
    )


# ═════════════════════════════════════════════════════════
# DecisionView — read-only контракт для DecisionHub
# Только этот объект передаётся в compute() — не сырые L0/L1/L2
# ═════════════════════════════════════════════════════════


@dataclass(frozen=True)
class DecisionView:
    """
    Контракт чтения для DecisionHub.
    Изолирует ядро решений от прямого доступа к L0/L1/L2.
    Создаётся в game_loop / dm_orchestrator перед вызовом compute().
    """

    profile: NPCPersonality  # L0 — неизменяемая личность
    identity: NPCIdentityL1  # L1 — накопленные черты
    state: NPCState  # L2 — текущее состояние
    # ADR-O-461 Этап 4 (V-4/V-5): диспозиции — отдельный носитель
    # identity_dispositions (D ∈ [−1, +1]); Decision-потребитель (срез 2).
    # Default пусто — создатели без диспозиц-контура работают как прежде.
    dispositions: Dict[str, float] = field(default_factory=dict)


# ═════════════════════════════════════════════════════════
