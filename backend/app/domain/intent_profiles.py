"""path: /backend/app/domain/intent_profiles.py
Назначение: Семантическая классификация интентов (S199.2) + полный реестр
    материализации (LLM-MATERIALIZATION-001, вердикт Мастера 2026-12-31):
    отделить необходимость языковой материализации от факта игрового интента.
    Не интент определяет необходимость LLM — её определяет класс когнитивной
    операции, которую NPC должен выполнить.
Зависимости: typing (stdlib)
Основные сущности: INTENT_PROFILES, normalize_intent_key, materialization_route,
    requires_llm_materialization, produces_claim, requires_dialogue_context,
    get_materialization_class, is_known_intent
"""

from typing import Any, Dict

# ── Классы материализации (LLM-MATERIALIZATION-001) ──────────────────────────
# silent     — смысл полностью в теле/движении/состоянии мира; речь не нужна
#              (исполняется детерминированным S199.2-путём, fast-path без пула)
# cheap      — простая реакция, выразимая детерминированным текстом/контрактом
#              без LLM (шаблонный вербальный слой — P6, будущий)
# contextual — индивидуальная интерпретация, LLM по необходимости
# deep       — полноценная генерация: переосмысление убеждений, планы, ложь
#              (резерв будущих уровней когнитивной архитектуры)
MATERIALIZATION_CLASSES = ("silent", "cheap", "contextual", "deep")

# Ключи профилей — голые значения интентов (см. normalize_intent_key).
# Поля профиля:
#   requires_dialogue_context — нужен ли STM-контекст диалога
#   requires_llm              — нужна ли LLM-генерация текста
#   produces_claim            — порождает ли EpistemicClaim (причинный груз)
#   cls                       — класс материализации (см. MATERIALIZATION_CLASSES)
INTENT_PROFILES: Dict[str, Dict[str, Any]] = {
    # ── contextual: LLM-материализация осознанна ────────────────────────────
    "talk": {"requires_dialogue_context": True, "requires_llm": True, "produces_claim": False, "cls": "contextual"},
    # A direct response to a player utterance is self-contained and may be the
    # first exchange with this NPC, so it does not require existing STM.
    "player_reply": {"requires_dialogue_context": False, "requires_llm": True, "produces_claim": False, "cls": "contextual"},
    # Прямой ответ «почему» на вопрос игрока (npc_tick_pipeline: Intent.EXPLAIN).
    "explain": {"requires_dialogue_context": True, "requires_llm": True, "produces_claim": False, "cls": "contextual"},
    "call_for_help": {"requires_dialogue_context": False, "requires_llm": True, "produces_claim": False, "cls": "contextual"},
    "offer_job": {"requires_dialogue_context": False, "requires_llm": True, "produces_claim": False, "cls": "contextual"},
    "request_service": {"requires_dialogue_context": False, "requires_llm": True, "produces_claim": False, "cls": "contextual"},
    "trade": {"requires_dialogue_context": False, "requires_llm": True, "produces_claim": False, "cls": "contextual"},
    # Приветствие: пока LLM-канал (первый ход диалога, dialogue_executor);
    # перевод в cheap — только после появления шаблонного слоя (P6, вердикт Мастера).
    "greeting": {"requires_dialogue_context": False, "requires_llm": True, "produces_claim": False, "cls": "cheap"},
    # ── cheap: причинно нагружены (claim), текст детерминированный ──────────
    "warn": {"requires_dialogue_context": False, "requires_llm": False, "produces_claim": True, "cls": "cheap"},
    "intimidate": {"requires_dialogue_context": False, "requires_llm": False, "produces_claim": True, "cls": "cheap"},
    "threaten": {"requires_dialogue_context": False, "requires_llm": False, "produces_claim": True, "cls": "cheap"},
    "report": {"requires_dialogue_context": False, "requires_llm": False, "produces_claim": True, "cls": "cheap"},
    "spread_rumor": {"requires_dialogue_context": False, "requires_llm": False, "produces_claim": True, "cls": "cheap"},
    # ── silent: действие тела; немо (S199.2-путь без LLM и без очереди) ─────
    # S209: кража не говорит и не создаёт Claim — эпистемика идёт через
    # ObservationSubscriber (THEFT, ADR-O-360).
    "steal": {"requires_dialogue_context": False, "requires_llm": False, "produces_claim": False, "cls": "silent"},
    "idle": {"requires_dialogue_context": False, "requires_llm": False, "produces_claim": False, "cls": "silent"},
    # flee/attack/observe — телесные действия; слова при них — отдельные интенты
    # (call_for_help / threaten / talk), а не часть движения.
    "flee": {"requires_dialogue_context": False, "requires_llm": False, "produces_claim": False, "cls": "silent"},
    "attack": {"requires_dialogue_context": False, "requires_llm": False, "produces_claim": False, "cls": "silent"},
    "observe": {"requires_dialogue_context": False, "requires_llm": False, "produces_claim": False, "cls": "silent"},
    "approach": {"requires_dialogue_context": False, "requires_llm": False, "produces_claim": False, "cls": "silent"},
    "block_path": {"requires_dialogue_context": False, "requires_llm": False, "produces_claim": False, "cls": "silent"},
    "ambush": {"requires_dialogue_context": False, "requires_llm": False, "produces_claim": False, "cls": "silent"},
    # seek_ally — движение к союзнику; сам разговор — talk/call_for_help.
    "seek_ally": {"requires_dialogue_context": False, "requires_llm": False, "produces_claim": False, "cls": "silent"},
    # change_role — смена занятия: видна позой/бейджем активности, не репликой.
    "change_role": {"requires_dialogue_context": False, "requires_llm": False, "produces_claim": False, "cls": "silent"},
    # help — телесная помощь; реплика «я помогу» — будущий cheap-слой (P6).
    "help": {"requires_dialogue_context": False, "requires_llm": False, "produces_claim": False, "cls": "silent"},
}

# Ключи, для которых карантинный WARN уже выпущен (не спамим лог на каждый тик).
_QUARANTINE_WARNED: set[str] = set()


def normalize_intent_key(intent_type: Any) -> str:
    """LLM-MATERIALIZATION-001 (P2): нормализация ключа интента.

    Python 3.14: str() для (str, Enum) даёт 'Intent.TALK' — любая сериализация
    через str()/f-string производит префиксную форму, которую сырой реестр
    не узнаёт (дефолт-ловушка). Нормализация срезает префикс и приводит к
    нижнему регистру; для enum-объектов берётся .value напрямую.
    """
    if not isinstance(intent_type, str):
        # str() вокруг getattr: getattr возвращает Any (mypy no-any-return)
        intent_type = str(getattr(intent_type, "value", str(intent_type)))
    key = str(intent_type).strip().lower()
    if key.startswith("intent."):
        key = key[len("intent.") :]
    return key


def is_known_intent(intent_type: Any) -> bool:
    """True, если нормализованный ключ присутствует в реестре профилей."""
    return normalize_intent_key(intent_type) in INTENT_PROFILES


def get_materialization_class(intent_type: Any) -> str:
    """Класс материализации известного интента; 'unknown' — для карантина."""
    return str(INTENT_PROFILES.get(normalize_intent_key(intent_type), {}).get("cls", "unknown"))


def materialization_route(intent_type: Any, has_proposition: bool = False) -> str:
    """Маршрут задачи: 'llm' | 'deterministic' | 'quarantine'.

    Правило причинности (вердикт Мастера, P3): неизвестный интент с
    proposition уходит в LLM (причинный груз не теряется); без proposition —
    в карантин (не молча в LLM и не молча отключён).
    """
    key = normalize_intent_key(intent_type)
    if key in INTENT_PROFILES:
        return "llm" if bool(INTENT_PROFILES[key].get("requires_llm", True)) else "deterministic"
    if has_proposition:
        return "llm"
    if key not in _QUARANTINE_WARNED:
        _QUARANTINE_WARNED.add(key)
        # TODO: временная диагностическая пометка карантина; удалить, когда
        # реестр расширяемых интентов будет закрывать все новые ключи.
        print(f"[INTENT_QUARANTINE] unknown intent {key!r} → quarantine (зарегистрируйте профиль в intent_profiles)")
    return "quarantine"


def requires_dialogue_context(intent_type: Any) -> bool:
    return bool(INTENT_PROFILES.get(normalize_intent_key(intent_type), {}).get("requires_dialogue_context", True))


def requires_llm_materialization(intent_type: Any) -> bool:
    """True — нужна LLM-генерация.

    Для известных интентов — по профилю. Для неизвестных — True (прежнее
    поведение сохранено: не отключаем молча); решение о карантине принимает
    materialization_route на гейте входа в очередь (task_scheduler).
    """
    key = normalize_intent_key(intent_type)
    return bool(INTENT_PROFILES.get(key, {}).get("requires_llm", True))


def produces_claim(intent_type: Any) -> bool:
    """S216 (027.1): Возвращает True, если интент порождает EpistemicClaim (canonical)."""
    return bool(INTENT_PROFILES.get(normalize_intent_key(intent_type), {}).get("produces_claim", False))
