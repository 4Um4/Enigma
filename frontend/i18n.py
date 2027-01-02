"""
path: /frontend/i18n.py
Назначение: Единый файл локализации (i18n). Все пользовательские строки — здесь.
Зависимости: нет
Основные сущности: L (словарь локализации)
"""

# Ключ = внутренний идентификатор, значение = русский текст
# Для перевода: заменить значения на другой язык

L = {
    # ── Активности (schedule keys → наблюдаемое действие) ──
    "act:sleeping": "спит",
    "act:working": "работает",
    "act:haggling": "торгуется",
    "act:serving_tables": "обслуживает столы",
    "act:guarding_gate": "охраняет вход",
    "act:market_trading": "торгует на рынке",
    "act:cleaning_tables": "убирает столы",
    "act:idle": "без дела",
    "act:social_drift": "осматривается",
    "act:eating": "ест",
    "act:drinking": "пьёт",
    "act:resting": "отдыхает",
    "act:talking": "разговаривает",
    "act:walking": "гуляет",
    "act:reading": "читает",
    "act:cooking": "готовит",
    "act:smithing": "куёт",
    "act:sweeping": "подметает",
    "act:mopping": "моет пол",
    "act:chatting": "болтает",
    "act:standing": "стоит",
    "act:sitting": "сидит",
    "act:watching": "наблюдает",
    "act:inspecting": "осматривает",
    "act:fleeing": "убегает",
    "act:approaching": "приближается",
    "act:talking_at_bar": "разговаривает у бара",
    "act:observing": "наблюдает",
    "act:innkeeping": "работает за стойкой",
    # ── Окно «Наблюдение» (Ё): физическая истина из active_traversals ──
    # ACTIVITY-TRUTH: строка про идущего NPC строится из факта движения
    # (тот же источник, что анимирует модель), а не из ярлыка-намерения.
    "act:walking_to": "идёт к",
    "act:running_to": "бежит к",
    "act:jumping_to": "перепрыгивает к",
    "act:sneak_to": "крадётся к",
    "act:heading_to": "направляется к",
    "act:heading": "направляется",  # [NODE-LABEL-FIX]
    # ── Наблюдаемые симптомы (motor traces → что видит аватар) ──
    "sym:frozen": "окаменел",
    "sym:shaking": "дрожит",
    "sym:swaying": "покачивается",
    "sym:uneven_stance": "шатается",
    "sym:abrupt_stop": "резко замер",
    "sym:frequent_pauses": "частые паузы",
    "sym:wincing": "морщится от боли",
    "sym:holding_side": "придерживает бок",
    "sym:bleeding": "кровоточит",
    "sym:staggered": "шатается",
    "sym:tense_posture": "напряжён",
    "sym:limping": "хромает",
    "sym:arm_guarding": "бережёт руку",
    "sym:pale": "бледен",
    "sym:short_of_breath": "тяжело дышит",
    # ── Наблюдаемые физические проявления (НЕ эмоции! тип моторики, не значение) ──
    "manifest:tense": "напряжён",
    "manifest:rigid": "скован",
    "manifest:unstable": "неуверен",
    "manifest:restless": "суетлив",
    "manifest:suffering": "страдает",
    "manifest:alert": "насторожен",
    # ── UI: Консоль наблюдений (Ё) ──
    "ui:obs_title": "── Наблюдение ──",
    # ── UI: Журнал (J) ──
    "ui:journal_title": "── Журнал Диалогов (J) ──",
    # ── UI: Смерть ──
    "ui:death_title": "ВЫ МЕРТВЫ",  # noqa: F601
    "ui:death_subtitle": "Смерть необратима. Мир продолжает жить без вас.",  # noqa: F601
    # ── UI: Прочее ──
    "ui:narrator": "Рассказчик",  # noqa: F601
    # ── UI: Меню (ТЗ-6 C2) ──
    "ui:menu_new_game": "Новая игра",
    "ui:menu_continue": "Продолжить",
    "ui:menu_editor": "Редактор карт",
    "ui:menu_chronicle": "Редактор хроник",
    "ui:menu_settings": "Настройки",
    "ui:menu_exit": "Выход",
    "ui:toggle_continuity_off": "Мир: Чистый (C)",
    "ui:toggle_continuity_on": "Мир: Наследие (C)",
    "ui:end_screen_title": "Эпистемическая Оценка",
    "ui:end_screen_score": "Счёт",
    "ui:end_screen_secrets_found": "Секретов найдено",
    "ui:end_screen_wrong_guesses": "Ошибочных догадок",
    "ui:end_screen_missed": "Пропущено",
    "ui:end_screen_methods_used": "Использованные методы",
    "ui:end_screen_fates": "Итоги судеб",
    "ui:end_screen_relationships": "Социальный граф",
    "ui:end_screen_return_hint": "Нажмите ENTER для возврата в меню",
    "ui:scale_1x": "▶ 1x",
    "ui:scale_4x": "▶▶ 4x",
    "ui:scale_10x": "▶▶▶ 10x",
    "ui:scale_50x": " 50x⏩",
    # ── UI: Экраны выбора (ТЗ-6 C2) ──
    "ui:campaign_select_title": "Выбор кампании",
    "ui:campaign_not_found": "Кампании не найдены. Создайте кампанию в редакторе карт.",
    "ui:btn_back": "Назад",
    "ui:btn_play": "Играть",
    "ui:char_select_title": "Выбор персонажа",
    "ui:char_not_found": "Персонажи не найдены.",
    "ui:btn_create_char": "Создать персонажа",
    "ui:btn_select": "Выбрать",
    "ui:new_char_title": "Новый персонаж",
    "ui:field_name": "Имя",
    "ui:field_archetype": "Архетип",
    "ui:field_temperament": "Темперамент",
    "ui:btn_create": "Создать",
    "ui:btn_cancel": "Отмена",
    "ui:char_level": "Ур.",
    # ── UI: Игровой экран (ТЗ-6 C2) ──
    "ui:sys_binding": "Привязка",
    "ui:sys_system": "Система",
    "ui:male_unknown": "Мужчина",
    "ui:female_unknown": "Женщина",
    "ui:unknown_speaker": "???",
    "ui:death_title": "ВЫ МЕРТВЫ",  # noqa: F601
    "ui:death_subtitle": "Смерть необратима. Мир продолжает жить без вас.",  # noqa: F601
    "ui:journal_title": "--- Журнал Диалогов (J) ---",  # noqa: F601
    "ui:journal_empty": "(Журнал пуст. Сначала поговорите с NPC)",
    "ui:narrator": "Рассказчик",  # noqa: F601
    "ui:npc_label": "NPC",
    "ui:nothing_happened": "Ничего не произошло.",
    "ui:going_to": "Идёшь к {npc}",
    "ui:journal_open": "Журнал открыт",
    # ── UI: Интенты NPC ──
    "intent:observe": "присматривается",
    "intent:talk": "хочет поговорить",
    "intent:warn": "хочет предупредить",
    "intent:report": "хочет что-то сообщить",
    "intent:trade": "хочет предложить сделку",
    "intent:help": "хочет помочь",
    "intent:flee": "пытается уйти",
    "intent:default": "проявляет инициативу",
    # ── UI: Стороны света ──
    "dir:north": "север",
    "dir:south": "юг",
    "dir:west": "запад",
    "dir:east": "восток",
    "dir:northwest": "северо-запад",
    "dir:northeast": "северо-восток",
    "dir:southwest": "юго-запад",
    "dir:southeast": "юго-восток",
}


def t(key: str, fallback: str = "") -> str:
    """Получить локализованную строку по ключу. Fallback — если ключ отсутствует."""
    return L.get(key, fallback or key)


def activity_ru(activity_key: str) -> str:
    """Перевести внутренний ключ активности в наблюдаемый русский."""
    # Фоллбек: без перевода — человекочитаемая замена underscore вместо утечки
    # внутреннего ключа (talking_at_bar → "talking at bar"). Словарь дополняется
    # ключами по мере появления новых активностей.
    return t(f"act:{activity_key}", activity_key.replace("_", " "))


# П3 (вердикт Мастера 2026-12-28 «слова вместо цифр»): шкала здоровья —
# ДАННЫЕ (правятся здесь, не в рендере), одна для UI и для ответов НПС о
# самочувствии (эпистемика §17: персонаж знает слово, не цифру).
# Калибровочные пороги доли hp/max_hp (ТЗ PROBE-01 §17.15): НИЖНИЕ границы
# диапазонов, порядок строго убывающий; слово = первый порог ≤ доля.
HEALTH_SCALE: list[tuple[float, str]] = [
    (0.90, "health:healthy"),    # ≥ 90% — Здоров
    (0.60, "health:bad"),        # ≥ 60% — Плохо (видны следы побоев)
    (0.30, "health:wounded"),    # ≥ 30% — Ранен
    (0.05, "health:terrible"),   # ≥ 5% — Херово
    (0.0, "health:half_faint"),  # < 5% — Полуобморок (стык consciousness — TODO: отдельный канал)
]

L["health:healthy"] = "Здоров"
L["health:bad"] = "Плохо"
L["health:wounded"] = "Ранен"
L["health:terrible"] = "Херово"
L["health:half_faint"] = "Полуобморок"


def health_word(hp: float | None, max_hp: float | None) -> str:
    """Доля hp → слово шкалы (ЕДИНАЯ точка для UI и симуляции)."""
    if hp is None or not max_hp:
        return ""  # нет данных — честно пусто (не «Здоров»)
    fraction = float(hp) / float(max_hp)
    for threshold, key in HEALTH_SCALE:
        if fraction >= threshold:
            return t(key)
    return t(HEALTH_SCALE[-1][1])


def manifest_color(manifest_key: str):
    """Цвет по типу физического проявления (НЕ эмоция!).
    Холодные = застывание. Серые = потеря координации. Тёплые = избыточная моторика. Тёмные = деградация."""
    _colors = {
        "manifest:tense": (180, 180, 130),  # серо-жёлтый — мышечный тонус
        "manifest:rigid": (140, 155, 185),  # холодный серо-синий — застывание
        "manifest:unstable": (160, 150, 140),  # рваный серый — потеря координации
        "manifest:restless": (185, 160, 120),  # шумный тёплый — избыточная моторика
        "manifest:suffering": (130, 110, 100),  # тёмный грязный — деградация состояния
        "manifest:alert": (200, 200, 160),  # резкий жёлто-белый — реактивность
    }
    return _colors.get(manifest_key, (160, 160, 160))
