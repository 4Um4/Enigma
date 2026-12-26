"""
response_validator.py — валидация ответа LLM + fallback.

Принцип: LLM — ненадёжный компонент. Каждый ответ проверяется.
При нарушении контракта — мгновенный fallback, никаких retry.

ЗАЧЕМ:
- Стабильность на 7B моделях
- Гарантия что NPC не скажет то, что не должен
- Предсказуемый output для game loop

Путь: backend/app/services/verbalization/response_validator.py
Назначение: Проверка и исправление ответа LLM согласно контракту
Зависимости: contract_base (NarrativeContractProtocol)
Основные сущности: ValidationResult, ResponseValidator
"""

import logging
import re

logger = logging.getLogger(__name__)

from dataclasses import dataclass
from typing import Optional

from app.services.verbalization.contract_base import NarrativeContractProtocol


@dataclass
class ValidationResult:
    """Результат валидации."""

    text: str
    is_fallback: bool
    violation: Optional[str] = None  # описание нарушения


class ResponseValidator:
    """
    Валидирует ответ LLM по контракту.

    Инварианты:
    1. Пустой ответ → fallback
    2. Превышен лимит предложений → обрезать
    3. can_speak=False + диалог → превратить в действие
    4. can_move=False + движение → превратить в статичную реакцию
    5. Повтор → fallback
    """

    def __init__(self, contract: NarrativeContractProtocol) -> None:
        self._contract = contract
        self._max_chars = contract.max_sentences * 120  # ~120 симв/предложение

    def validate(
        self,
        raw_response: str,
        can_speak: bool = True,
        can_move: bool = True,
        recent_text: Optional[str] = None,
        player_prefix: Optional[str] = None,
        allowed_moving_npcs: Optional[set] = None,
        addressee: Optional[str] = None,
        forbidden_stems: Optional[frozenset] = None,
        direct_address: bool = False,
        injected_directive: Optional[str] = None,
    ) -> ValidationResult:
        """Основной метод валидации.

        injected_directive: текст служебной вставки, добавленной в промпт
        этого вызова (retry-директива). Инвариант Мастера «невалидная
        генерация не является игровым событием»: ответ, копирующий/мими-
        кирующий служебную вставку, — не реплика и в мир не публикуется.
        """
        text = raw_response.strip() if raw_response else ""

        # 1. Пустой ответ
        if not text:
            return self._fallback("empty")

        # 2. Не-русский текст (китайские иероглифы, мусор)
        if self._contains_non_russian(text):
            return self._fallback("non_russian")

        # 2.1 Мета-речь: ответ обращён к валидатору/генератору/правилам
        # генерации, а не к игровому собеседнику (P0: директива в речи
        # Горана, live hits7). До прочих проверок: протечка протокола
        # не должна доживать до жанровых гейтов.
        if self._is_meta_speech(text, injected_directive):
            return self._fallback("meta_speech")

        # FIX-K18 (DEF-NOTATION): модель 8B списывает формат журнала
        # («Игрок → thief_shadow [dialogue]:», «- Торнин Серебряная Луна →
        # незнакомец: Выпейте чая...», D80b). Нотация вырезается ДО прочих
        # проверок: она и в речь просачивалась, и SELF_INTRO (RM-INTRO-MATCH)
        # по полному имени из нотации подтверждала знакомство — журнал
        # показывал «Торнин Серебряная Луна» игроку, который имени не знал.
        text = self._strip_journal_notation(text)
        if not text:
            return self._fallback("empty")

        # FIX-K18 (DEF-NARRATION): авторская ремарка в канале прямой речи
        # («Что ждешь? - тихо произнёс я и посмотрел в его глаза», D80b).
        # Гейт только для прямой речи: executor зовёт validate БЕЗ addressee,
        # Рассказчик (dm_agent) передаёт addressee — его третье лицо не трогаем.
        if addressee is None and self._contains_narration(text):
            return self._fallback("narration")

        # FIX-K19-2 (РЕШЕТО): запретные основы слов из секретных бирок —
        # словесный наказ гейт дублирует решетом на выходе (директива
        # работала через раз: тики 8 и 11 боя 14:42 проскочили мимо).
        if forbidden_stems:
            _leak = self._leaks_secret(text, forbidden_stems, recent_text)
            if _leak:
                return self._fallback(_leak)

        # FIX-K19-3 (НАПРАВЛЕННОСТЬ): прямой ответ игроку — речь К кому-то,
        # а не размышления о нём в третьем лице («С чего бы ОН решил подойти
        # к моему столу?», бой 15:0x).
        # FIX-K19-9: капкан ослаблен — бьём только когда нет «ты/вы» И есть
        # третьеличное указание (он/она/незнакомец/гость). Философская
        # «Кто знает... Многое в жизни непонятно...» без «ты» — легитимная
        # речь (бой 16:1x: 4 живых ответа ушли в «…» по старому правилу).
        if direct_address and not self._DIRECT_ADDR_RE.search(text):
            if self._THIRD_PERSON_RE.search(text):
                return self._fallback("not_addressed")

        # Л2 (Б-1, WORD-THEFT): дословный перенос фразы игрока в реплику NPC
        # бракуется ДО колеи — кража точнее «похожести».
        if recent_text and self._is_player_echo(text, recent_text, player_prefix):
            return self._fallback("player_echo")

        # FIX-K19-2 (КОЛЕЯ): «Ах да?» трижды подряд — не дословный repeat,
        # а застрявшее начало. Сравниваем нормализованное начало реплики
        # с началами строк недавнего контекста.
        if recent_text and self._is_groove(text, recent_text):
            return self._fallback("repeat")

        # 3. Повтор недавнего текста
        if recent_text and self._is_repeat(text, recent_text):
            return self._fallback("repeat")

        # 3.5 4-я стена (Hardcoded Invariant)
        if self._breaks_fourth_wall(text):
            return self._fallback("fourth_wall")

        # 3. Слишком длинно
        if len(text) > self._max_chars:
            text = self._truncate(text)

        # 4. EMB-1 E1.1 (SPEAK-GATE): тело не может говорить — ЛЮБАЯ реплика
        # невалидна (ТЗ EMB-1 §6 E1.1 п.3): честное молчание вместо
        # «превратить диалог в действие» (прецедент FIX-K15: слова не
        # произносятся телом, которое молчит).
        if not can_speak and text:
            return self._fallback("cannot_speak")

        # 5. can_move=False но есть движение
        if not can_move and self._contains_movement(text):
            # B5-FIX: Вызов _force_static удалён, так как метод deprecated (no-op).
            if not text:
                return self._fallback("cannot_move")

        # 5.5 Инвариант 2: Движение без подтверждения (Hallucination Guard)
        # Применяем только если есть список двигавшихся NPC. Иначе мы не можем верифицировать.
        if allowed_moving_npcs:
            text = self._filter_unauthorized_movement(text, allowed_moving_npcs)
            if not text:
                return self._fallback("unauthorized_movement_only")

        # 6. Проверка forbidden actions
        violation = self._check_forbidden(text)
        if violation:
            return self._fallback(violation)

        # 6.5 Question to player (TZ priority 3: DM-контракт "Без вопросов" dm_system.txt)
        # NPC_SPEECH_SILENCE FIX: question_to_player — НЕ нарушение.
        # NPC может задавать вопросы игроку в естественном диалоге
        # («Чего изволите?», «Как тебя зовут?», «Что желаешь?»).
        # Прежний код отклонял ВСЕ вопросы от NPC → fallback «Ничего не произошло»
        # → NPC молчал, хотя LLM сгенерировал валидный ответ.
        # Правило убрано: вопросы в NPC speech разрешены.

        # 6.6 Addressee present (TZ priority 3: правильный NPC отвечает)
        if addressee and not self._addressee_present(text, addressee):
            return self._fallback("wrong_addressee")

        # 6.7 Player action result (TZ priority 3: модель не определяет результат действий игрока)
        _player_result = self._check_player_action_result(text)
        if _player_result:
            return self._fallback(_player_result)

        # 7. Очистка системных маркеров (whisper, [internal], *thought*)
        # Frontend определяет DeliveryType по ним, но сами маркеры не должны попадать в текст реплики.
        text = self._strip_delivery_markers(text)

        return ValidationResult(
            text=text,
            is_fallback=False,
        )

    _CJK_PATTERN = re.compile(r"[\u4e00-\u9fff\u3400-\u4dbf\uff00-\uffef]")

    # ── Мета-речь (P0: инвариант «невалидная генерация ≠ игровое событие») ──
    # Технические реестры (разрешены Мастером): маркеры объекта-генерации и
    # императива к генератору. Это грамматический класс задачи, не словарь
    # готовых фраз; нормальная речь NPC («Игнорируй его слова») не матчится:
    # её объект — мир/чужие слова, а не сама реплика/попытка/правила.
    _GEN_OBJECT_RE = re.compile(
        r"\b(реплик\w*|ответ\w*|попытк\w*|правил\w*|контекст\w*|протокол\w*|"
        r"формат\w*|инструкц\w*|валидатор\w*|генерац\w*|систем\w*|директив\w*)\b",
        re.IGNORECASE,
    )
    _GEN_IMPERATIVE_RE = re.compile(
        r"\b(выбирай\w*|игнорир\w*|не\s+(?:повторяй\w*|пересказывай\w*|воспроизводи\w*)|"
        r"двига\w*|напиши\w*|перепиши\w*|соблюдай\w*|считаться\s+нарушением)\b",
        re.IGNORECASE,
    )
    _SELF_NPC_RE = re.compile(r"\b(я|мне|меня|мой|моя|моё|мои)\b", re.IGNORECASE)

    @staticmethod
    def _word_ngrams(text: str, n: int = 3) -> set:
        import re as _re_n

        words = _re_n.findall(r"[а-яёa-z0-9]+", text.lower())
        return {tuple(words[i : i + n]) for i in range(len(words) - n + 1)}

    def _is_meta_speech(self, text: str, injected_directive: Optional[str] = None) -> bool:
        """Ответ обращён к системе/генератору, а не к игровому собеседнику.

        Два структурных признака (сигналы, не окончательный критерий —
        вердикт Мастера; комбинация грамматики, не буквальные фразы):
        (а) ответ пересказывает служебную вставку этого вызова — высокий
            пересловный overlap с injected_directive (модель эхом вернула
            директиву как «реплику», live hits7 шаг 9);
        (б) императив к генератору + лексика процесса генерации как объект
            («твоя реплика», «правила», «попытка») при полном отсутствии
            1-го лица персонажа — разговор ведут С моделью, не персонаж.
        Нормальная речь с императивом («Игнорируй его слова») не матчится:
        объекта-генерации в ней нет.
        """
        if injected_directive:
            common = self._word_ngrams(injected_directive) & self._word_ngrams(text)
            if len(common) >= 2:
                return True
        gen_objects = self._GEN_OBJECT_RE.findall(text)
        imperatives = self._GEN_IMPERATIVE_RE.findall(text)
        if self._SELF_NPC_RE.search(text):
            # персонаж говорит от 1-го лица — это его речь, даже если он
            # упоминает «правила» или «ответ» (жалобы/реплики о мире)
            return False
        # (б) три независимых условия — любое достаточна; пороги настроены
        # минимизацией ложных срабатываний (вердикт Мастера: «Опять эти
        # ваши правила!» — жалоба, не мета; «Игнорируй его слова» — речь;
        # объект императива здесь мир, а не генерация).
        if len(set(gen_objects)) >= 2:  # лексика генерации переполняет текст
            return True
        if gen_objects and imperatives:  # императив К ГЕНЕРАЦИИ + её объект
            return True
        return False

    # BUG-DLG-018 FIX: Убраны "игрок", "игроки". DM-агент легально использует их в нарративе.
    _FOURTH_WALL_WORDS = [
        "симуляция",
        "система",
        "механика",
        "интерфейс",
    ]
    _DELIVERY_MARKERS_RE = re.compile(
        r"^\s*[\(\[\*]\s*(whisper|internal|thought|шёпот|шепотом|шепчет|мысль|бормочет|тихо)\s*[\)\]\*]\s*[:\-]?\s*",
        re.IGNORECASE,
    )
    # BUG-P1-10: Word boundaries, чтобы не резать "игроков" или "системой"
    _FOURTH_WALL_RE = re.compile(r"\b(?:" + "|".join(_FOURTH_WALL_WORDS) + r")\b", re.IGNORECASE)

    def _strip_delivery_markers(self, text: str) -> str:
        """Удаляет маркеры доставки (whisper, [internal], *thought*) из начала текста."""
        return self._DELIVERY_MARKERS_RE.sub("", text).strip()

    def _breaks_fourth_wall(self, text: str) -> bool:
        """Жёсткий запрет на упоминание игровой механики (4-я стена)."""
        return bool(self._FOURTH_WALL_RE.search(text))

    def _contains_non_russian(self, text: str) -> bool:
        """A6-FIX: Отклоняет CJK, Mock-утечки и некириллический мусор."""
        if self._CJK_PATTERN.search(text):
            return True
        if "[Mock]" in text or "[mock]" in text:
            return True

        alpha_total = sum(1 for c in text if c.isalpha())
        if alpha_total <= 10:
            return False

        cyrillic_chars = sum(1 for c in text if "\u0400" <= c <= "\u04ff")
        ascii_chars = sum(1 for c in text if c.isascii() and c.isalpha())

        # BUG-FB-008 FIX: Ослаблена проверка. Текст считается не-русским ТОЛЬКО если:
        # кириллицы меньше 30% И ASCII-букв больше 50%.
        # Ранее порог был 50%, из-за чего одно английское слово могло забраковать текст.
        if (cyrillic_chars / alpha_total < 0.3) and (ascii_chars / alpha_total > 0.5):
            return True

        return False

    def _is_repeat(self, text: str, recent: str) -> bool:
        """DEF-REPEAT (FIX-K11): повтор = высокая схожесть с любой из
        недавних реплик. Прежний код сравнивал только первые 50 символов
        и получал на вход пустоту (executor звал validate без recent_text)
        — класс repeat был мёртв в диалоговом пути. Теперь: точное начало
        ИЛИ переслово (токены >=4 букв) с порогом 0.6 и минимум 2 общих
        слова. Ловит и дословный повтор, и эхо чужих слов."""
        import re as _re_rep

        def _tok(s: str) -> set:
            return {w for w in _re_rep.findall(r"[а-яёa-z0-9]{4,}", s.lower())}

        t_first = text.lower().strip()[:50]
        t_tok = _tok(text)
        for line in recent.splitlines():
            line = line.strip()
            if not line or line.startswith("["):
                continue
            if line.lower()[:50] == t_first:
                return True
            r_tok = _tok(line)
            if not r_tok or not t_tok:
                continue
            common = r_tok & t_tok
            # FIX-K22-2b (DIAG126a/124d): короткие строки журнала (2-4 токена)
            # давали ratio >= 0.6 всего на 2 общих словах и хоронили живые
            # ответы на смежную тему. Пол: минимум 5 токенов с короткой
            # стороны; дословные повторы ловятся точным началом ниже.
            if (
                len(common) >= 2
                and min(len(r_tok), len(t_tok)) >= 5
                and len(common) / min(len(r_tok), len(t_tok)) >= 0.6
            ):
                return True
        return False

    def _truncate(self, text: str) -> str:
        """Обрезает до лимита предложений."""
        max_sent = self._contract.max_sentences
        sentences = text.replace("!", ".").replace("?", ".").split(".")
        truncated = ". ".join(s.strip() for s in sentences[:max_sent] if s.strip())
        return truncated + "." if not truncated.endswith(".") else truncated

    def _contains_dialog(self, text: str) -> bool:
        """A5-FIX: убрано ложное срабатывание на тире (DM-нарратив)."""
        return '"' in text or "«" in text

    def _force_action(self, text: str) -> str:
        """Убирает диалог, превращает в действие."""
        # Убираем кавычки и прямую речь
        result = text
        for char in ['"', "«", "»"]:
            result = result.replace(char, "")
        # Убираем паттерн "— Слова"
        if "—" in result[:15]:
            result = result[result.index("—") + 1 :].strip()
        # Если после очистки ничего нет — fallback
        if len(result) < 10:
            return ""
        return result

    def _contains_movement(self, text: str) -> bool:
        """Проверяет наличие описания движения."""
        movement_words = (
            "подходит",
            "отходит",
            "бегает",
            "убегает",
            "идёт",
            "идет",
            "подошёл",
            "подошел",
            "отошёл",
            "отошел",
            "побежал",
            "встаёт",
            "встает",
            "садится",
            "присел",
            "наклонился",
            "поднялся",
            "направился",
            "пошел",
            "пошёл",
            "двинулся",
            "шагнул",
        )
        lower = text.lower()
        return any(w in lower for w in movement_words)

    def _filter_unauthorized_movement(self, text: str, allowed_npcs: set) -> str:
        """Инвариант 2: Вырезает предложения с движением NPC, если их нет в allowed_npcs."""
        import re

        sentences = re.split(r"(?<=[.!?])\s+", text)
        valid_sentences = []

        for sent in sentences:
            lower_sent = sent.lower()
            if self._contains_movement(lower_sent):
                # Проверяем, есть ли в предложении имя разрешённого NPC
                is_allowed = any(npc_name.lower() in lower_sent for npc_name in allowed_npcs)
                if not is_allowed:
                    # Если NPC не разрешён, вырезаем предложение (переводим в намерение)
                    # Пока просто вырезаем, чтобы не ломать грамматику
                    continue
            valid_sentences.append(sent)

        return " ".join(valid_sentences).strip()

    def _force_static(self, text: str) -> str:
        """B5-FIX: DEPRECATED. Убраны replacements — они ломают Инвариант 2.

        Раньше: заменял 'подходит' → 'смотрит на', если can_move=False.
        Проблема: DM-контракт содержит РЕАЛЬНЫЕ перемещения NPC (через SceneChange).
        Замена маскировала реальное движение.

        Теперь: no-op. Если NPC не может двигаться, SceneChange не создаётся,
        и DM-контракт не содержит информации о движении.
        """
        return text

    # TZ priority 3: World-State Integrity checks (S424)
    _PLAYER_RESULT_PATTERNS = (
        "ты попал",
        "ты промахнулся",
        "ты ранил",
        "ты убил",
        "ты ударил",
        "ты преодолел",
        "ты не смог",
        "тебе удалось",
        "тебе не удалось",
        "проверка пройдена",
        "проверка провалена",
        "проверка успешна",
        "проверка не удалась",
    )

    # RT-LLM-02 (ТЗ §2.A, _QUESTION_2A): вопрос ИГРОКУ = '?' + обращение к игроку.
    _PLAYER_PRONOUN_RE = re.compile(
        r"\b(?:тебя|тебе|тобой|твой|твоя|твоё|вы|вас|вам|вами|ваш|ваша)\b",
        re.IGNORECASE,
    )

    def _contains_question_to_player(self, text: str) -> bool:
        """TZ priority 3 (_QUESTION_2A): вопрос ИГРОКУ = '?' И обращение.
        Вопрос в реплике NPC без обращения к игроку — легитимен."""
        for sentence in re.split(r"(?<=[.!?])\s+", text):
            if "?" not in sentence:
                continue
            if self._PLAYER_PRONOUN_RE.search(sentence):
                return True
        return False

    # FIX-K18: журнальная нотация, которую модель копирует в речь.
    # FIX-K19-4: терминатор [.:] — модель писала «Тень → Игрок.» с точкой
    # и просачивалась мимо двоеточия (бой тик 6-7, 15:1x).
    _NOTATION_PREFIX_RE = re.compile(r"^\s*[-—–]?\s*[^→:\n]{0,80}→[^:.\n]{0,60}[.:]\s*")
    _NOTATION_TAG_RE = re.compile(r"\s*\[[a-z_]+\]\s*")
    _NOTATION_STAR_RE = re.compile(r"\*[^*\n]{0,60}\*")
    # FIX-K19-3: признаки обращения К собеседнику (не О нём).
    _DIRECT_ADDR_RE = re.compile(r"\b(?:ты|тебя|тебе|тобой|тво[йяё]|вы|вас|вам|вами|ваш[аи]?)\b", re.IGNORECASE)
    # FIX-K19-9: третьеличное указание на собеседника — для
    # ослабленного капкана направленности (бить только когда
    # нет «ты/вы» И модель говорит О собеседнике со стороны).
    _THIRD_PERSON_RE = re.compile(r"\b(?:он|она|незнаком\w+|гость|гостья)\b", re.IGNORECASE)

    def _strip_journal_notation(self, text: str) -> str:
        """FIX-K18: срезает журнальную нотацию с реплики (до 3 слоёв префикса).
        «- Торнин Серебряная Луна → незнакомец: Выпейте чая...» → «Выпейте чая...»."""
        for _ in range(3):
            _new = self._NOTATION_PREFIX_RE.sub("", text, count=1)
            # FIX-K19-2: звёздочные ремарки (*смотрю на тебя*) и стопка
            # дефисов («- - - Итак...») — тетрадные огрызки, в речь не идут.
            _new = self._NOTATION_STAR_RE.sub(" ", _new)
            _new = self._NOTATION_TAG_RE.sub(" ", _new)
            _new = re.sub(r"^(?:[-—–]\s*)+", "", _new)
            # FIX-K22-1 (DIAG124d/126c): ремарка "*шепотом*: Ах да..." после
            # срезанной звёздочки оставляла висячее ": " - заноза в начале
            # реплики (бой 18:2x, direct-канал).
            _new = re.sub(r"^[\s:;,]+", "", _new)
            _new = re.sub(r"\s{2,}", " ", _new).strip()
            if _new == text:
                break
            text = _new
        return text

    # FIX-K18: авторская ремарка в прямой речи — реплика должна быть
    # только словами NPC, без «- тихо произнёс я и посмотрел в его глаза».
    _NARRATION_PATTERNS = (
        "произнёс я",
        "произнес я",
        "промолвил я",
        "молвил я",
        "сказал я",
        "спросил я",
        "ответил я",
        "произнёс он",
        "произнёс она",
        "промолвил он",
        "промолвила она",
        "сказал он",
        "сказала она",
    )

    def _contains_narration(self, text: str) -> bool:
        """FIX-K18: реплика содержит авторскую ремарку вместо чистой речи?"""
        import re as _re_nar

        _low = text.lower()
        if any(p in _low for p in self._NARRATION_PATTERNS):
            return True
        # FIX-K19-7 (УЧЕБНИК): «- переспрашивает незнакомец... Я молча
        # поднимаю бровь» (бой 15:2x) просочился, вмуровался в примеры
        # и кормил модель — она продолжала рассказывать. Ловим класс:
        # дефисная ремарка с глаголом речи, действие от первого лица,
        # рассказ про незнакомца.
        if _re_nar.search(r"[-—–]\s*(?:переспрашивает|переспросил|кивает|хмыкает|отвечает)\b", _low):
            return True
        if _re_nar.search(r"\bя\s+(?:молча|поднимаю|пожимаю|киваю|хмурюсь)\b", _low):
            return True
        if _re_nar.search(r"\bнезнакомец\w*\s+(?:кивает|молчит|смотрит|переспрашивает)\b", _low):
            return True
        return False

    # Л2 (Б-1, WORD-THEFT): NPC ворует слова игрока — «Я Дав12 если что
    # народ» прозвучало из уст Орма (live 12:44:42). Кража = ВСЕ значимые
    # токены фразы игрока (строки «Игрок: …» в STM-блоке) есть в реплике
    # при нормализованной длине фразы >= 15; короткие переспросы
    # («Гильдия воров?») короче порога и не бракуются.
    def _is_player_echo(self, text: str, recent_text: str, player_prefix: Optional[str] = None) -> bool:
        import re as _re_pe

        _t_tok = {_w for _w in _re_pe.findall(r"[а-яёa-z0-9]{2,}", text.lower())}
        for line in recent_text.splitlines():
            _low = line.strip().lower()
            prefixes = ("игрок", player_prefix) if player_prefix else ("игрок",)
            if not _low.startswith(prefixes):
                continue
            _idx = _low.find(": ")
            if _idx < 0:
                continue
            _p_text = _low[_idx + 2 :]
            _p_tok = {_w for _w in _re_pe.findall(r"[а-яёa-z0-9]{2,}", _p_text)}
            if not _p_tok:
                continue
            _norm_len = sum(len(_w) for _w in _p_tok) + max(0, len(_p_tok) - 1)
            if _norm_len >= 15 and _p_tok.issubset(_t_tok):
                return True
        return False


    def _is_groove(self, text: str, recent_text: str) -> bool:
        """FIX-K19-2: застрявшая колея — начало новой реплики совпадает
        с началом недавней (24 нормализованных символа). Ловит «Ах да?» x3
        при разных продолжениях (бой 14:51-14:56)."""
        import re as _re_gr

        def _norm(s: str) -> str:
            # FIX-K22-2a (DIAG126b/124d): 24 симв. браковали живые ответы,
            # начинающиеся с адреса собеседника ("Дэв12... Так это вы?")
            # при разном продолжении. 32 симв. всё ещё ловит колею
            # "Ах да?" x3, но не душит вежливое открытие реплики.
            return _re_gr.sub(r"[\s\-—–*«».,!?;:]+", "", s.lower())[:32]

        _head = _norm(text)
        if len(_head) < 8:
            return False
        for _ln in recent_text.splitlines():
            _ln_n = _norm(_ln)
            if len(_ln_n) < 8:
                continue
            if _ln_n.startswith(_head) or _head.startswith(_ln_n):
                return True
        return False

    def _leaks_secret(
        self, text: str, forbidden_stems: frozenset[str], recent_text: Optional[str] = None
    ) -> Optional[str]:
        """FIX-K19-2/K19-8: реплика содержит ЗАПРЕТНУЮ ЛЕММУ секрета?

        Обе стороны — леммы pymorphy3 (fallback: слово целиком): точное
      совпадение вместо подстроки обрубка [:5], ловившей нейтральные
      слова. forbidden_stems несёт леммы (имя параметра историческое).
        """
        from app.services.verbalization.lived_recall import _summary_lemmas

        _stems = _summary_lemmas(text.lower())
        # FIX-K21-9 (DIAG128a): эхо-исключение. Если основа уже звучала в
        # недавнем контексте разговора (игрок сам назвал тему), это эхо,
        # а не утечка: НПС вправе отвечать на тему, поднятую гостем.
        # Убитые реплики в STM не попадают (fallback -> "..."), поэтому
        # самоподдерживающейся утечки нет.
        _echo_stems: frozenset = frozenset()
        if recent_text:
            _echo_stems = _summary_lemmas(recent_text.lower())
        for _fs in forbidden_stems:
            if _fs and _fs in _stems and _fs not in _echo_stems:
                return "secret_leak:" + str(_fs)
        return None

    def _addressee_present(self, text: str, addressee: str) -> bool:
        """TZ priority 3: если игрок адресовал NPC, этот NPC должен присутствовать в ответе.
        DLG-01: игрок адресовал Устина, ответил Торнин — violation.
        FIX-K13: нарратив легально склоняет и сокращает имя («Борко» вместо
        «Стражник Борко», «тени» вместо «тень»). Прежняя проверка требовала
        точную подстроку полного имени — живые ответы Рассказчика резались
        (wrong_addressee x4, сессия 2026-12-06 -> «Ничего не произошло» в
        нарративе). Теперь: полное имя ИЛИ совпадение усечённых основ
        (последние 2 буквы-флексии отбрасываются) любого слова имени."""
        _low = text.lower()
        _add = (addressee or "").lower().strip()
        if not _add:
            return True
        # FIX-K18.7: маска незнания — не имя. «Незнакомец» это ярлык того,
        # что ИГРОК не знает спикера; требовать его в реплике = отклонять
        # живые ответы (5 wrong_addressee за бой 14:42-14:46, D82b).
        if _add in ("незнакомец", "незнакомка", "незнакомцы", "stranger", "unknown"):
            return True
        if _add in _low:
            return True
        import re as _re_ad

        def _stem(_w: str) -> str:
            return _w[: max(3, len(_w) - 2)]

        _text_stems = {_stem(_t) for _t in _re_ad.findall(r"[а-яёa-z]{4,}", _low)}
        for _tok in _re_ad.findall(r"[а-яёa-z]{4,}", _add):
            if _stem(_tok) in _text_stems:
                return True
        return False

    def _check_player_action_result(self, text: str) -> Optional[str]:
        """TZ priority 3: DM не определяет результат действий игрока.
        Механики (hit/miss, success/failure) — прерогатива game system, не LLM.
        LLM описывает реакции мира, не исходы действий."""
        lower = text.lower()
        for pattern in self._PLAYER_RESULT_PATTERNS:
            if pattern in lower:
                return f"player_action_result:{pattern}"
        return None

    def _check_forbidden(self, text: str) -> Optional[str]:
        """Проверка forbidden-правил по violation_markers контракта.

        Шаг 2.5 ТЗ Ориентир-1 (хвост F8): правила-инструкции живут только
        в промпте; кодом проверяется только то, что контракт явно пометил
        маркерами (что именно в реплике — нарушение). Правило без маркеров
        кодом не проверяется. Основа маркера — усечение по прецеденту
        _addressee_present (FIX-K13); маркер из нескольких слов требует
        всех своих основ."""
        import re as _re_fb

        _words = _re_fb.findall(r"[а-яёa-z]{4,}", text.lower())
        for forbidden, markers in self._contract.violation_markers.items():
            for _marker in markers:
                _marker_words = _re_fb.findall(r"[а-яёa-z]{4,}", (_marker or "").lower())
                if not _marker_words:
                    continue
                # Каждый маркер: все его слова должны найтись в реплике по
                # префиксу основы (симуляци→симуля ⊂ симуляции→симуляц).
                if all(
                    any(_w.startswith(_mw[: max(3, len(_mw) - 2)]) for _w in _words)
                    for _mw in _marker_words
                ):
                    return f"forbidden:{forbidden}"
        return None

    def _fallback(self, reason: str) -> ValidationResult:
        """Возвращает fallback результат."""
        logger.warning(f"[DM_VALIDATOR] fallback reason={reason}")  # _DM_VALIDATOR_LOG
        # Универсальный fallback — можно переопределить через наследование
        fallback_text = self._get_fallback_text(reason)
        return ValidationResult(
            text=fallback_text,
            is_fallback=True,
            violation=reason,
        )

    def _get_fallback_text(self, reason: str = "empty") -> str:
        """BUG-FB-008 FIX: Дифференцированный fallback по классу нарушения.
        Ранее всегда возвращал "Ничего не произошло." для 8 разных классов."""
        _FALLBACK_MAP = {
            "empty": "Тишина.",
            "non_russian": "Ничего не произошло.",
            "repeat": "Мир замирает в ожидании.",
            "fourth_wall": "Ничего не произошло.",
            "cannot_speak": "Ничего не произошло.",
            "cannot_move": "Ничего не произошло.",
            "unauthorized_movement_only": "Ничего не произошло.",
            "question_to_player": "Ничего не произошло.",
            "wrong_addressee": "Ничего не произошло.",
            "narration": "Ничего не произошло.",
        }
        return _FALLBACK_MAP.get(reason, "Ничего не произошло.")
