"""
ФАЗА 0: STM (кратковременная память диалога).
Хранится в RAM, не персистится. Ключ — campaign_id:npc_id:session.

path: /backend/app/services/memory/dialogue_session.py
Назначение: Кратковременная память диалога (STM) — буфер последних реплик в RAM
    + DLG-2 (DLG-L2): состояние беседы (устойчивое знакомство, гвардия
    повторного представления, continuation target для своей мысли, якоря
    анафоры). Не источник истины о мире — проекция хода разговора.
Зависимости: нет (чистый dataclass)
Основные сущности: DialogueTurn, DialogueSession, Claim, OpenQuestion
"""

import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

# DLG-2: единственная константа уверенности самопредставления (subscribers импортируют)
INTRO_CONFIDENCE = 0.9
_INTRO_CLAIM_RE = re.compile(r"^представился как «(.+)»$")
_THOUGHT_EXCERPT_LEN = 160

# DLG-L2: маркеры активной беседы в промпт-блоке. Потребители (DialogueExecutor)
# определяют по ним «беседа уже идёт» без чтения внутренностей сессии.
MARKER_ONGOING = "Беседа уже идёт"
MARKER_CONTINUATION = "Твоя последняя реплика"

# Ф-4-класс, локальный минимум (до LLM-экстрактора): тема по ЦЕЛЫМ словам,
# не по подстроке — «ход» находил «basement» в «приходят» (трасса V-LUCY-01).
_TOPIC_KEYWORDS = {
    "подвал": "basement",
    "тайник": "basement",
    "ход": "basement",
    "гильдия": "guild",
    "воры": "guild",
    "торговля": "trade",
    "купить": "trade",
    "продать": "trade",
    "метель": "weather",
    "погода": "weather",
    "снег": "weather",
    "дождь": "weather",
    "ветер": "weather",
    "холод": "weather",
    "борко": "guard_borko",
    "страж": "guard",
    "торнин": "tavern_keeper",
    "кузнец": "blacksmith",
    "орм": "blacksmith",
}
_TOPIC_PATTERNS = {w: re.compile(rf"\b{re.escape(w)}\b", re.IGNORECASE) for w in _TOPIC_KEYWORDS}


@dataclass
class Claim:
    """Утверждение, сделанное в диалоге.
    Claim Bridge (ADR-O-404-наследие): event_id — сквозная идентичность
    шинного события-источника (NPC_SPOKE); "" для legacy/без события —
    ephemeral claim. Мост соединяет provenance, НЕ меняя lifecycle:
    STM Claim остаётся эфемерным RAM-материалом."""

    text: str
    speaker: str
    confidence: float
    timestamp_tick: int
    status: str = "open"  # "open" | "contested" | "confirmed" | "withdrawn"
    contested_by: Optional[str] = None
    event_id: str = ""


@dataclass
class OpenQuestion:
    """Вопрос, на который нет ответа."""

    text: str
    asked_by: str
    addressed_to: str
    timestamp_tick: int
    answered: bool = False
    answer_text: str = ""
    answered_by: Optional[str] = None
    answer_tick: Optional[int] = None


@dataclass
class DialogueTurn:
    """Расширенная реплика — с target/intent/tone/tick."""

    speaker: str
    text: str
    target_id: str = ""
    intent: str = ""
    tone: str = ""
    tick: int = 0


@dataclass
class DialogueSession:
    """Сессия диалога с structured thread memory."""

    npc_id: str
    partner_id: str = "player"
    thread_id: str = ""

    buffer: List[DialogueTurn] = field(default_factory=list)
    max_size: int = 8  # bump с 5 до 8

    topic: Optional[str] = None
    topic_confidence: float = 0.0
    topic_history: List[Tuple[str, int]] = field(default_factory=list)

    # Structured thread memory
    claims: List[Claim] = field(default_factory=list)
    open_questions: List[OpenQuestion] = field(default_factory=list)

    # Legacy / Этап 5
    _pressure_by_topic: dict[str, int] = field(default_factory=dict)
    last_pressure_type: str = ""
    emotional_markers: List[str] = field(default_factory=list)

    # DLG-2 (DLG-L2): устойчивое состояние знакомства (speaker → имя).
    # Переживает clear() между беседами/тиками, чтобы новая беседа через
    # 50 тиков не начиналась с повторного знакомства. SSOT факта знакомства;
    # Claim — его событийная проекция для cognition.
    known_names: Dict[str, str] = field(default_factory=dict)
    # DLG-2: состояние мысли владельца сессии — текст его последней реплики,
    # который нужно продолжить или уточнить в ответ на реплику партнёра.
    thought_state: str = ""

    # Lifecycle
    started_tick: int = 0
    last_activity_tick: int = 0
    ended: bool = False

    def add_turn(
        self, speaker: str, text: str, target_id: str = "", intent: str = "", tone: str = "", tick: int = 0
    ) -> None:
        """Добавляет реплику в буфер. Старые вытесняются."""
        self.buffer.append(
            DialogueTurn(speaker=speaker, text=text, target_id=target_id, intent=intent, tone=tone, tick=tick)
        )
        if len(self.buffer) > self.max_size:
            self.buffer.pop(0)
        self.last_activity_tick = tick
        # DLG-2: мысль владельца сессии привязана к его последней реплике
        # и сохраняется, когда партнёр отвечает (связь «я сказал → отвечаю»).
        if speaker == self.npc_id:
            self.thought_state = text
        self._detect_topic(text)

    def add(self, speaker: str, text: str) -> None:
        """Legacy-обёртка для совместимости со старым кодом."""
        self.add_turn(speaker=speaker, text=text)

    def _detect_topic(self, text: str) -> None:
        """Детекция темы по целым словам (временная, до LLM-экстрактора).
        Прежняя подстрока ловила «ход» внутри «приходят» (ложный basement)."""
        for _word, _pattern in _TOPIC_PATTERNS.items():
            if _pattern.search(text):
                self.topic = _TOPIC_KEYWORDS[_word]
                self.topic_confidence = 0.6  # Базовая уверенность для keyword-match
                self._pressure_by_topic[self.topic] = self._pressure_by_topic.get(self.topic, 0) + 1
                return

    def get_pressure(self, topic: str | None) -> int:
        if topic is None:
            return 0
        return self._pressure_by_topic.get(topic, 0)

    def add_claim(self, text: str, speaker: str, confidence: float, tick: int, event_id: str = "") -> None:
        self.claims.append(
            Claim(text=text, speaker=speaker, confidence=confidence, timestamp_tick=tick, event_id=event_id)
        )
        open_claims = [c for c in self.claims if c.status == "open"]
        if len(open_claims) > 10:
            for c in open_claims[:-10]:
                c.status = "withdrawn"

    def add_self_introduction(self, speaker: str, name: str, tick: int, event_id: str = "") -> bool:
        """DLG-L2: регистрирует самопредставление не более одного раза на speaker.

        Контракт:Speaker + name (не event_id только) — гвардия повторного
        знакомства при разных event_id; смена имени отзывает прежний
        intro-claim (коррекция). Возвращает True, если запись новая/обновлена, False для
        повтора того же имени или дубля event_id.
        """
        clean_name = str(name or "").strip()
        if not clean_name:
            return False
        if event_id and any(c.event_id == event_id for c in self.claims):
            return False
        previous = self.known_names.get(speaker)
        if previous is not None and previous.casefold() == clean_name.casefold():
            return False
        if previous is not None:
            # Коррекция имени: старый intro-claim больше не активен.
            for claim in self.claims:
                if claim.speaker == speaker and _INTRO_CLAIM_RE.match(claim.text):
                    claim.status = "withdrawn"
        self.known_names[speaker] = clean_name
        self.add_claim(
            text=f"представился как «{clean_name}»",
            speaker=speaker,
            confidence=INTRO_CONFIDENCE,
            tick=tick,
            event_id=event_id,
        )
        return True

    def add_open_question(self, text: str, asked_by: str, addressed_to: str, tick: int) -> None:
        self.open_questions.append(
            OpenQuestion(text=text, asked_by=asked_by, addressed_to=addressed_to, timestamp_tick=tick)
        )

    def answer_question(self, idx: int, answer_text: str, answered_by: str, tick: int) -> None:
        if 0 <= idx < len(self.open_questions):
            q = self.open_questions[idx]
            q.answered = True
            q.answer_text = answer_text
            q.answered_by = answered_by
            q.answer_tick = tick

    def to_prompt_block(self) -> str:
        """Текстуализация для LLM-промпта (расширенная).
        Consumption v0: claims/вопросы рендерятся и при пустом буфере —
        реплики игрока не пишут turn'ы в сессию NPC, и без этого гарда
        Claim от SELF_INTRODUCTION не доезжает до cognition NPC."""
        if not self.buffer and not self.claims and not self.open_questions and not self.known_names:
            return ""
        lines = ["[Краткая память — текущий разговор]"]
        if self.partner_id:
            lines.append(f"Партнёр: {self.partner_id}")
        if self.topic:
            lines.append(f"Тема разговора: {self.topic}")
        lines.append("Последние реплики:")
        for turn in self.buffer[-5:]:
            target_marker = f" → {turn.target_id}" if turn.target_id else ""
            intent_marker = f" [{turn.intent}]" if turn.intent else ""
            # R-1 FIX (NPC_LONGFORM E1): атрибуция говорящего в парной сессии NPC↔NPC.
            # До фикса не-игрок печатался как self.npc_id (владелец сессии) — LLM не мог
            # различить «я сказал»/«мне сказали». Теперь печатается фактический говорящий
            # (turn.speaker — NPC ID). Display name resolver — опциональный параметр
            # для будущей улучшения (прецедент name_gate ADR-O-409).
            speaker_name = "Игрок" if turn.speaker == "player" else turn.speaker
            lines.append(f"  {speaker_name}{target_marker}{intent_marker}: {turn.text}")
        if self.claims:
            open_claims = [c for c in self.claims if c.status == "open"][-5:]
            if open_claims:
                lines.append("Активные утверждения (claims):")
                for c in open_claims:
                    lines.append(f"  • {c.text} (от {c.speaker}, confidence {c.confidence:.2f})")
        if self.open_questions:
            unanswered = [q for q in self.open_questions if not q.answered][-3:]
            if unanswered:
                lines.append("Открытые вопросы:")
                for q in unanswered:
                    lines.append(f"  ? {q.text} (спросил {q.asked_by} → {q.addressed_to})")
        state_lines = self._continuity_lines()
        if state_lines:
            lines.append("[Состояние беседы]")
            lines.extend(state_lines)
        return "\n".join(lines)

    def _continuity_lines(self) -> List[str]:
        """DLG-2: детерминированная проекция состояния беседы в промпт.

        Анафора не угадывается LLM: модель получает реальные якоря текущей
        сессии (имя партнёра, тема, открытый вопрос), по которым разрешать
        «это/тот/она». Continuation target помечает свою последнюю реплику,
        чтобы ответ продолжал мысль, а не начинался с нового приветствия.
        Ограничение partner_id == "player": трек DLG-L2 «ИГРОК=НПС»; в общей
        сессии NPC↔NPC нет единственного «я» для маркера продолжения.
        """
        lines: List[str] = []
        if self.known_names:
            intro = ", ".join(f"{s} → «{n}»" for s, n in sorted(self.known_names.items()))
            lines.append(f"  Уже представились: {intro}. Не повторяй представление и не переспрашивай имя.")
        if self.partner_id == "player":
            if self.thought_state:
                excerpt = self.thought_state[:_THOUGHT_EXCERPT_LEN]
                lines.append(
                    f"  {MARKER_CONTINUATION}: «{excerpt}» — продолжай эту мысль "
                    "или реагируй на ответ; при активной беседе не повторяй приветствие."
                )
            elif self.buffer:
                lines.append(f"  {MARKER_ONGOING} — не повторяй приветствие и представление.")
        if self.buffer:
            partner = self.known_names.get(self.partner_id) or self.partner_id
            anchors = [f"собеседник — {partner}", f"тема — {self.topic or 'не задана'}"]
            unanswered = [q for q in self.open_questions if not q.answered]
            if unanswered:
                anchors.append(f"последний открытый вопрос — «{unanswered[-1].text}»")
            lines.append("  Разрешай местоимения («это», «тот», «она») по контексту: " + "; ".join(anchors) + ".")
        return lines

    def consolidate_to_event_memory_summary(self) -> str:
        """Для EventMemory на завершении диалога."""
        summary_parts = [f"Диалог с {self.partner_id} ({len(self.buffer)} реплик)"]
        if self.topic:
            summary_parts.append(f"Тема: {self.topic}")

        # Включаем последние 2-3 реплики в summary для контекста
        if self.buffer:
            _recent_turns = self.buffer[-3:]
            _turns_text = "; ".join(f"{t.speaker}: {t.text}" for t in _recent_turns)
            summary_parts.append(f"Последние реплики: {_turns_text}")

        if self.claims:
            open = [c for c in self.claims if c.status == "open"]
            if open:
                summary_parts.append("Утверждения: " + "; ".join(c.text for c in open[:3]))
        if self.open_questions:
            unanswered = [q for q in self.open_questions if not q.answered]
            if unanswered:
                summary_parts.append("Без ответа: " + "; ".join(q.text for q in unanswered[:2]))
        return ". ".join(summary_parts) + "."

    def clear(self) -> None:
        """Очистить ход беседы (при завершении диалога).

        DLG-L2: claims и known_names сохраняются — факт знакомства и
        утверждения переживают смену сцены/тиков, чтобы новая беседа не
        начиналась с повторного представления. Полное стирание — только
        purge-путь reset_campaign_state (новая игра).
        """
        self.buffer.clear()
        self.topic = None
        self.topic_confidence = 0.0
        self.emotional_markers.clear()
        self._pressure_by_topic.clear()
        self.last_pressure_type = ""
        self.thought_state = ""
        self.open_questions.clear()
        self.topic_history.clear()

    @property
    def is_empty(self) -> bool:
        return len(self.buffer) == 0
