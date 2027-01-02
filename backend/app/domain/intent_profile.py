"""
Файл: backend/app/domain/intent_profile.py
Назначение: DTO для Слоя 1 (Вероятностная реконструкция намерения до разрешения цели и давления).
Зависимости: pydantic
Основные сущности: ActionType, TargetZone, SemanticAmbiguity, EmotionalVector, ConfidenceVector, IntentSemanticField

TODO: В будущем может потребоваться расширить IntentSemanticField для поддержки сложных интентов, мультицелевых действий (например, "атаковать и угрожать одновременно") и более богатой семантики (например, социальные интенты, скрытые мотивы).

"""

from enum import Enum
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field


class ActionType(str, Enum):
    MOVE = "MOVE"
    OBSERVE = "OBSERVE"
    INTERACT = "INTERACT"
    ATTACK = "ATTACK"
    THREATEN = "THREATEN"
    PERSUADE = "PERSUADE"
    FLIRT = "FLIRT"
    STEAL = "STEAL"
    GIVE = "GIVE"
    DIALOGUE = "DIALOGUE"
    # K26-S1b-2: семантический захват/обездвиживание (LLM-класс GRAPPLE).
    # Это ВТОРОЙ enum ActionType — тип поля action в IntentSemanticField,
    # его сверяет _safe_enum (intent_compressor:1089). Без значения здесь
    # raw="GRAPPLE" деградировал в UNCERTAIN (прогон №2, тики 17/18).
    GRAPPLE = "GRAPPLE"
    # Шаг 1.6.2 (BUILD_MAP Ф6, ТЗ Ветвь 1): физический толчок (SHOVE) —
    # толкнуть/подножка/повалить. Малый урон, большой кинематический эффект.
    PUSH = "PUSH"
    # Подножка/повал: потеря опоры (валит независимо от соотношения масс).
    KNOCK_DOWN = "KNOCK_DOWN"
    UNCERTAIN = "UNCERTAIN"


class TargetZone(str, Enum):
    HEAD = "HEAD"
    TORSO = "TORSO"
    ARMS = "ARMS"
    LEGS = "LEGS"
    GROIN = "GROIN"
    UNDEFINED = "UNDEFINED"


class SemanticAmbiguity(str, Enum):
    CLEAR = "CLEAR"
    PARTIAL = "PARTIAL"
    AMBIGUOUS = "AMBIGUOUS"


class IntentReadiness(str, Enum):
    """S-UE Блок 1 (поеапный GO Мастера): готовность НАМЕРЕНИЯ к исполнению.
    Вычисляется ТОЛЬКО на границе resolve_player_intent — ПОСЛЕ резолва ссылок
    (компрессор не решает на данных, которых у него нет). Пять значений;
    SEMANTIC_AMBIGUOUS ≠ PARTIAL: неоднозначность смысла и недостаток данных —
    РАЗНЫЕ причины отказа. Правила Блоков 3–4: для world-changing актов
    negated=None = недостаточная информация (не False); modality=None НЕ
    означает REALIS; quoted=True запрещает материализацию акта при
    легальности хранения в плоском semantic_acts (запрет — исполнение,
    не хранение)."""

    RESOLVED = "RESOLVED"
    REFERENCE_AMBIGUOUS = "REFERENCE_AMBIGUOUS"
    SEMANTIC_AMBIGUOUS = "SEMANTIC_AMBIGUOUS"
    PARTIAL = "PARTIAL"
    FAILED = "FAILED"


class EmotionalVector(BaseModel):
    aggression: float = Field(default=0.0, ge=0.0, le=1.0)
    fear: float = Field(default=0.0, ge=0.0, le=1.0)
    shame: float = Field(default=0.0, ge=0.0, le=1.0)
    confidence: float = Field(default=0.5, ge=0.0, le=1.0)
    desperation: float = Field(default=0.0, ge=0.0, le=1.0)


class ConfidenceVector(BaseModel):
    parse: float = Field(default=1.0, ge=0.0, le=1.0)
    target: float = Field(default=0.0, ge=0.0, le=1.0)
    emotion: float = Field(default=0.8, ge=0.0, le=1.0)
    action: float = Field(default=1.0, ge=0.0, le=1.0)


class SocialSignal(str, Enum):
    """Социальный сигнал. Что видят наблюдатели в поведении."""

    NONE = "none"
    DISCOMFORT = "discomfort"
    FEAR = "fear"
    VIOLENCE = "violence"
    PREDATOR_ALERT = "predator_alert"


class CrowdThreatLevel(float, Enum):
    """Уровень угрозы для поля CFRM. Насколько это опасно для толпы."""

    NONE = 0.0
    LOW = 0.2
    MEDIUM = 0.5
    HIGH = 0.8


from app.domain.epistemology import Proposition, SocialIntent, SpeechAct


class IntentSemanticField(BaseModel):
    """Слой 1: Вероятностная реконструкция намерения. Не команда, а поле.
    S199: Расширенный семантический контракт. Frozen=True (Pure Reducer, ADR-TZ10-1).
    """

    class Config:
        frozen = True

    # ── Канонические поля (S199) ─────────────────────────────────────────
    action: ActionType
    actor: Optional[str] = Field(default=None, description="Resolved actor (player / npc_id)")
    target: Optional[str] = Field(default=None, description="Resolved target (npc_id / object_id / zone)")

    speech_act: Optional[SpeechAct] = Field(default=None)
    proposition: Optional[Proposition] = Field(default=None, description="Semantic content")
    # M1/P3 (коррекция Мастера): предмет вопроса — ось, ортогональная акту;
    # unknown легален (N2); extractor best-effort, non-authoritative.
    subject_kind: Optional[str] = Field(default=None, description="SubjectKind.value; None = не вопрос/нет предмета")
    subject_id: Optional[str] = Field(default=None, description="npc_id / canon topic_key / secret_id")
    subject_hint: Optional[str] = Field(default=None, description="сырая NP; переживает нерезолв")
    social_intent: Optional[SocialIntent] = Field(default=None)
    addressee: Optional[str] = Field(
        default=None,
        description="Кому адресована фраза (обращение); ≠ target/actor (доктрина телесной семантики §12-1)",
    )
    # Multi-Act Understanding (вердикт Мастера): одна фраза = несколько
    # семантических актов. LLM ПРЕДЛАГАЕТ, Python валидирует (тип+параметры).
    # semantic_acts — канонический акт; верхнеуровневые поля (action/speech_act)
    # остаются главным актом (первым/самым значимым) для обратной совместимости.
    # S-UE Блок 1: per-act ключи (опциональны; плоский список — единый вариант
    # Мастера; запись о цитате ХРАНИТСЯ здесь с quoted=True, но НЕ материализуется):
    #   negated: bool|None — отрицание ИЛЛЮКЦИИ акта («не говори»); содержание
    #     отрицается отдельно (proposition.polarity); None = неизвестно.
    #   modality: "REALIS"|"HYPOTHETICAL"|"CONDITIONAL"|"DESIRED"|None; None
    #     НЕ трактуется как REALIS.
    #   quoted: bool|None — акт внутри чужой речи; True = запрет исполнения.
    #   quoted_speaker_hint: str|None — предполагаемый автор цитаты.
    semantic_acts: List[Dict[str, Any]] = Field(
        default_factory=list,
        description="[{type: GREETING|ASK_NAME|SELF_INTRODUCTION|ASK_IDENTITY|ASK_LOCATION|ASSERT|ORDER|THREAT|COMPLIMENT|QUESTION|FAREWELL, params: {...}, negated: bool|None, modality: str|None, quoted: bool|None, quoted_speaker_hint: str|None}]",
    )
    # S-UE Блок 1: машинные факты полноты разбора — НЕ самооценка LLM (U-9).
    # Состав: {has_acts, action_class, llm_status: OK|UNAVAILABLE|INVALID,
    # ambiguity_flag, act_completeness, temporal_marker_on_action}. Пишет
    # компрессор (Блок 4); None = факты не собраны (легальный дефолт; для
    # world-changing актов обрабатывается как недостаточная информация).
    comprehension_facts: Optional[Dict[str, Any]] = Field(default=None)
    requested_outcome: Optional[str] = Field(default=None, description="Что игрок хочет получить")
    offered_outcome: Optional[str] = Field(default=None, description="Что игрок предлагает")
    condition: Optional[str] = Field(default=None, description="Условие («если будешь хорошо вести»)")

    references: list[str] = Field(default_factory=list, description="Анафора, coreference («он», «это»)")
    conversation_continuation: Optional[str] = Field(
        default=None, description="CONTINUE / NEW_TOPIC / RETURN_TO / CLARIFY"
    )
    dialogue_thread: Optional[str] = Field(default=None, description="ID активного thread из DialogueSession")

    # ── Сохраняемые поля (физика/эмоции) ───────────────────────────────────
    physical_force: float = Field(default=0.1, ge=0.0, le=1.0)
    emotional_charge: float = Field(default=0.1, ge=0.0, le=1.0)
    social_pressure: float = Field(default=0.0, ge=0.0, le=1.0)
    confidence: ConfidenceVector = Field(default_factory=ConfidenceVector)

    # ── Утилитарные / Legacy поля ─────────────────────────────────────────
    target_zone: TargetZone = Field(default=TargetZone.UNDEFINED)
    zone_raw: Optional[str] = Field(
        default=None,
        description="Сырая зона LLM до нормализации (латеральность: EYE_LEFT/EAR/NOSE); доктрина телесной семантики §2",
    )
    tool_reference: Optional[str] = Field(default=None)
    semantic: EmotionalVector = Field(default_factory=EmotionalVector)
    raw_text: str
    ambiguity: SemanticAmbiguity = Field(default=SemanticAmbiguity.CLEAR)

    # ── Deprecated Aliases (обратная совместимость, удалить в Эпохе 7) ──────
    @property
    def action_type(self) -> ActionType:
        return self.action

    @property
    def actor_reference(self) -> Optional[str]:
        return self.actor

    @property
    def target_reference(self) -> Optional[str]:
        return self.target

    @property
    def commitment_level(self) -> float:
        return 0.8  # Legacy stub
