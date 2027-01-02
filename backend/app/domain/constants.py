# Единый источник истины для базовой интенсивности действий
# TODO v2: context-aware intensity = f(event_type, context, npc_state, personality)
"""
path: backend/app/domain/constants.py
Назначение: Единый источник истины для базовой интенсивности действий (Устав §2, Единый язык)
Зависимости: os (для env-флагов — AMBIENT_SIMS_INGAME), typing
Основные сущности: ACTION_INTENSITY, AMBIENT_SIMS_INGAME

- в будущем можно расширить до более сложной модели, которая учитывает не только тип действия, но и контекст, состояние NPC и его личность. Например, если NPC уже находится в состоянии стресса, даже менее интенсивные действия могут вызвать сильную реакцию. Или если NPC имеет определенные черты личности (например, трусливый или агрессивный), это может влиять на его реакцию на те же действия. Но для начала, базовая модель с фиксированными коэффициентами для каждого типа действия будет хорошим стартом для оценки интенсивности и реакции NPC.
- также можно добавить дополнительные типы действий и соответствующие коэффициенты по мере необходимости, чтобы сделать модель более полной и реалистичной.
"""

import os

ACTION_INTENSITY: dict[str, float] = {
    "player_attacks": 1.0,
    "player_threatens": 0.7,
    "player_threatens_indirect": 0.6,  # ниже чем прямая угроза, выше чем болтовня
    "player_steals": 0.6,
    "player_flees": 0.5,
    "player_insults": 0.65,
    "player_grapples": 0.5,  # K26-S2e: телесный захват — ощутимее болтовни, слабее удара
    "player_interacts": 0.2,
    "dialogue": 0.2,
    "attack": 1.0,
    "move": 0.1,
    "stealth": 0.1,
}

# S210 (Vertical Slice, слой 2 — Perception Topology): радиус восприятия
# ДЕЙСТВИЙ игрока (мембрана события на шине). SSOT: единая таблица рядом с
# ACTION_INTENSITY — интенсивность и слышимость суть свойства одного действия.
# Семантика симметрична NPC-стороне (ADR-O-362: кража Shadow — whisper):
# кража игрока так же тиха, как кража NPC. Радиусы калибруемы (Calibration
# Laboratory, ADR-O-361 — преcеты).
ACTION_PERCEPTION_RADIUS: dict[str, float] = {
    "player_attacks": 15.0,  # бой слышен (базовый уровень, как и был)
    "attack": 15.0,
    "player_steals": 3.0,  # кража ТИХАЯ: заметить может только тот, кто рядом (LOS решает perception_filter)
    "theft": 3.0,
    "player_threatens": 10.0,  # громкая фраза
    "player_insults": 10.0,
    "player_flees": 8.0,  # топот
    "player_grapples": 3.0,  # K26-S2e: физический контакт — слышат только рядом стоящие
    "player_interacts": 6.0,
    "dialogue": 6.0,  # разговорная громкость
    "move": 4.0,
    "stealth": 2.0,  # крадущийся игрок почти беззвучен
}

# Потолок для незарегистрированных действий: 999.0 ЗАПРЕЩЁН (ADR-L9.1/ADR-148 —
# пробивает слуховые мембраны). Неизвестное действие слышно как обычное (major).
_DEFAULT_ACTION_RADIUS: float = 15.0

# W2 (ADR-O-372): порог смежности объектных affordances (IS_ADJACENT_TO).
# Евклидова дистанция NPC↔объект, метры. Calibration v1 (прецедент S2B.4 —
# константа калибровки, не физический закон). Смежность вычисляется ТОЛЬКО
# в CarrierMode.FREE: в HELD/CONTAINED/ATTACHED позиция объекта
# неавторитетна (ADR-O-371) → предикат честно False (§ENIGMA-003).
AFFORDANCE_ADJACENCY_RADIUS_M: float = 1.5

# AMBIENT-SIMS-SEAL (вердикт Мастера 2026-12-30): детерминированные ambient-реплики
# (Sims-слой execution/npc_conversation.py — «Монахиня убежала с наёмником» и др.)
# В ИГРУ БОЛЬШЕ НЕ ИДУТ: доступ к файлу фраз перекрыт на исполнении
# (task_scheduler гейтится этим флагом). Слой остаётся как сборник фраз /
# учебный материал для будущих НПС-моделей; вход в игру — только явно:
# env AMBIENT_SIMS_INGAME=1 (тесты канала ставят флаг сами — помечено там).
# NPC→NPC живая речь — канонический LLM-канал (DialogueExecutor), не Sims.
AMBIENT_SIMS_INGAME: bool = os.getenv("AMBIENT_SIMS_INGAME", "0").lower() not in ("0", "false", "")

# ── WV: World Validation — физическая досягаемость (вердикт Мастера Q1).
# Игровая модель: тело + reach предмета. Не биомеханика; числа калибруются.
# Калибровка Q2 (вердикт Мастера): единственный механизм сближения игрока —
# клик-автоподход, останавливающий аватар на ~1.9 м (stand-off планировщика
# пути 1.5 м + радиусы тел). Рука бойца достаёт до дистанции подхода, иначе
# melee-бой недостижим в принципе. CANDIDATE: число калибровочное, ПЕРВЫЙ
# кандидат на пересмотр при появлении ручного управления шагами, стоек боя
# или изменении stand-off подхода.
BODY_REACH_M: float = 2.0
WEAPON_REACH_M: dict[str, float] = {"нож": 0.6, "палка": 0.9}

# Шаг 1.4.5 (ТЗ Ветвь 1): порог травмы при приземлении — вертикальная скорость
# удара о землю (м/тик по единой физике traversal_schema.jump_impact_speed).
# Выше порога — травма (blunt, ноги); ниже — приземление без последствий.
# CANDIDATE: калибровка по вердикту Мастера (ТЗ Шаг 1.4: «калибровка порога
# травмы — вердикт Мастера»); пересчёт — Шаг 1.8 (замеры).
LANDING_DAMAGE_SPEED_THRESHOLD: float = 6.0
# К-9 (мост силы): force для ImpactIntent из скорости удара — линейный
# перевод скорость → сила боевого контура. CANDIDATE: калибровка Шага 1.8.
LANDING_FORCE_PER_SPEED: float = 10.0

# Шаг 1.6.2 (ТЗ Ветвь 1): скорость толчка (м/тик) — руки толкающего;
# сила толчка = масса толкающего × эта скорость (К-9 мост в _extract).
# CANDIDATE: калибровка Шага 1.8.
PUSH_SPEED_M_PER_TICK: float = 2.0
# Порог сбивания с ног: изменение скорости цели (м/тик) выше порога —
# цель падает (событие KNOCKED_DOWN; поза лежания — Шаг 5.1 PostureFSM).
# CANDIDATE: калибровка Шага 1.8.
KNOCK_DOWN_DELTA_V: float = 2.5

# Вердикт Мастера (2027-01-03): тяжесть мира — 0.8 земной (планета ENIGMA —
# «как Земля, но чуть легче»; GTA-принцип: физика ощущается настоящей, но
# чуть щедрее — прыжки читаются глазом, падения травмируют, но не казнят).
# ЕДИНЫЙ множитель всей мировой силы: прыжки, падения, толчки, баллистика —
# одна рука (мир внутренне честен). Магия в будущем меняет локально этот
# множитель (заклинание лёгкости = временный scale), а не заводит вторую
# физику. Второй множитель — ЛИЧНЫЙ (тело персонажа): BodyCapabilities.
# gravity_scale — ступень ци-пути (мурим-вердикт, тот же день): смертный 1.0,
# адепт 0.8, мастер 0.5, грандмастер 0.2; физика одна, пределы — у тела.
EARTH_GRAVITY_M_PER_TICK2: float = 9.8
WORLD_GRAVITY_SCALE: float = 0.8
WORLD_GRAVITY_M_PER_TICK2: float = EARTH_GRAVITY_M_PER_TICK2 * WORLD_GRAVITY_SCALE  # 7.84

# WV-3: части тела как «инструмент» (вердикт Мастера Q2). Компрессор честно
# называет чем бьёт — «кулак», «нога», «зубы». Тело всегда при игроке,
# tool-check по player_body_topology к нему не применяется, reach = тело.
# Формы словоизменения включены явно: лемматизатор не гарантирует все падежи.
# CANDIDATE: расширять по мере игровых кейсов (рог, копыто, хвост — не только
# человеческое).
BODY_PART_LEMMAS: frozenset[str] = frozenset(
    {
        "кулак", "кулаки", "кулаком", "кулаками",
        "нога", "ноги", "ногой", "ногами",
        "колено", "колени", "коленом", "коленями",
        "локоть", "локти", "локтем", "локтями",
        "плечо", "плечи", "плечом", "плечами",
        "ладонь", "ладони", "ладонью", "ладонями",
        "кисть", "кисти", "кистью",
        "палец", "пальцы", "пальцем", "пальцами",
        "ступня", "ступни", "ступнёй", "ступней",
        "пятка", "пятки", "пяткой",
        "голова", "головы", "головой",
        "лоб", "лбом",
        "зуб", "зубы", "зубом", "зубами",
        "челюсть", "челюстью",
        "борода", "бородой",
    }
)


def action_perception_radius(action_type: str) -> float:
    """S210: единая точка резолва радиуса действия. Неизвестное → дефолт."""
    return ACTION_PERCEPTION_RADIUS.get(
        action_type, ACTION_PERCEPTION_RADIUS.get(action_type.lower(), _DEFAULT_ACTION_RADIUS)
    )


# BN-SILENCE FIX (тик 25/26 «Торнин молчит»): event_type-классы DM-классификатора,
# при адресации которых NPC получает direct-reply. SSOT для tick_orchestrator
# (response_targets) и npc_tick_pipeline (_ensure_direct_player_reply).
DIRECT_REPLY_NEUTRAL_EVENT_TYPES = frozenset({"player_interacts", "player_spoke", "dialogue"})
DIRECT_REPLY_AGGRESSIVE_EVENT_TYPES = frozenset({"player_insults", "player_threatens", "player_threatens_indirect"})


def direct_reply_event_types() -> frozenset[str]:
    """Активный набор классов direct-reply. Флаг insult_direct_reply (core/config.py,
    default True) отключает aggressive-классы — поведенческий пресет «NPC молчит
    в ответ на оскорбление» без правок кода."""
    from app.core.config import settings

    if getattr(settings, "insult_direct_reply", True):
        return DIRECT_REPLY_NEUTRAL_EVENT_TYPES | DIRECT_REPLY_AGGRESSIVE_EVENT_TYPES
    return DIRECT_REPLY_NEUTRAL_EVENT_TYPES
