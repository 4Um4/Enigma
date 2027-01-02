from __future__ import annotations

# backend/app/services/events/event_types.py
#
# Phase 3B.1 — Event Foundation
#
# EventType описывает что произошло в мире (не намерение игрока).
# PLAYER_ATTACKED — не PLAYER_CHOSE_ATTACK.
#
# Совместимость с существующим scene_change.py:
#   Старый SceneChange (ChangeType) — атомарные изменения полей объектов.
#   Новый EventDTO (EventType.value) — событие в мире, видимое NPC и системам.
#   Они дополняют друг друга:
#     sandbox_handler создаёт list[SceneChange] (как раньше)
#     action/processor.py оборачивает их в EventDTO и публикует в EventBus
#   Старый код продолжает работать без изменений.
from enum import Enum


class EventType(str, Enum):
    DREAM = "dream"
    NIGHTMARE = "nightmare"
    SLEEPWALK = "sleepwalk"
    PROPHECY_VISION = "prophecy_vision"
    # ── Эпистемический слой ──────────────────
    COMMUNICATION_CLAIM = "communication_claim"  # S188: Передача Proposition (ClaimEvent)
    # Фаза 3.1 (ADR-O-404-наследие): observation-only — «Игра предъявила
    # игроку этот narrative-текст», НЕ утверждение истинности содержимого.
    # НЕ Intent→Event mapping: в _INTENT_EVENT_MAP отсутствует легально
    # (ADR-O-349 регулирует только Intent-производные события).
    DM_NARRATED = "dm_narrated"

    # ── Физический мир ────────────────────────────────────────────────────
    OBJECT_MOVED = "object_moved"
    OBJECT_DESTROYED = "object_destroyed"
    OBJECT_CHANGED = "object_changed"
    LIGHT_CHANGED = "light_changed"
    SOUND_EMITTED = "sound_emitted"
    SMELL_EMITTED = "smell_emitted"

    # ── Игрок ─────────────────────────────────────────────────────────────
    PLAYER_MOVED = "player_moved"
    PLAYER_ATTACKED = "PLAYER_ATTACKED"  # сохранено для совместимости со старыми строками
    PLAYER_SPOKE = "PLAYER_SPOKE"  # сохранено для совместимости со старыми строками
    PLAYER_USED_ITEM = "player_used_item"
    PLAYER_CAST_SPELL = "player_cast_spell"
    # K26-S2: телесный захват/обездвиживание без удара (семантика GRAPPLE).
    PLAYER_GRAPPLED = "player_grappled"
    # Шаг 1.6.2 (BUILD_MAP Ф6, ТЗ Ветвь 1): толчок игрока — малый урон,
    # большое смещение цели (потребители: CombatSubscriber — урон/травма,
    # микросмещение цели — MovementEngine через pending).
    PLAYER_PUSHED = "player_pushed"
    # Сбит с ног (толчок/подножка с высокой Δv); поза лежания — Шаг 5.1.
    NPC_KNOCKED_DOWN = "npc_knocked_down"

    # ── NPC ───────────────────────────────────────────────────────────────
    NPC_STATE_CHANGED = "npc_state_changed"
    NPC_MOVED = "npc_moved"
    NPC_SPOKE = "npc_spoke"
    # Шаг 1.4.5 (ТЗ Ветвь 1): приземление после прыжка/падения — физическое
    # событие с impact-скоростью; потребитель — CombatSubscriber (травма).
    LANDING = "landing"
    # Шаг 1.6 (BUILD_MAP Ф6, ТЗ Ветвь 1): столкновение капсул тел — событие-факт
    # с импульсом сближения; силового разрешения нет (push-apart — отдельный
    # вердикт после Ф8); свидетели видят столкновение.
    NPC_COLLIDED = "npc_collided"

    # ── Мир ───────────────────────────────────────────────────────────────
    TIME_PASSED = "time_passed"
    TICK_COMPLETED = "tick_completed"  # N2 FIX: Событие завершения тика для подписки трекеров (M-03)
    # EMRL E2.0-b: трасса причинного изменения состояния — потребляется
    # Chronicaler'ом (cross-cutting); observation-only (Закон XI)
    EXPERIENCE_DELTA_COMMITTED = "experience_delta_committed"
    # BC-1/ADR-O-381: трасса сформированного вывода — observation-only
    # (Закон XI); эмиттер conclusion_gate.apply. Семантически ≠ delta:
    # EXPERIENCE_DELTA_COMMITTED (вход опыта) ≠ CONCLUSION_FORMED (вывод).
    CONCLUSION_FORMED = "conclusion_formed"
    WEATHER_CHANGED = "weather_changed"
    FACTION_EVENT = "faction_event"
    WORLD_TICK = "world_tick"  # проактивный тик мира (Фаза 3.4)

    # ── NPC-NPC взаимодействия (Фаза 3.4) ───────────────────────────────
    NPC_PROXIMITY_CLOSE = "npc_proximity_close"  # NPC подошёл к другому NPC
    NPC_PROXIMITY_LEAVE = "npc_proximity_leave"  # NPC отошёл от другого NPC
    NPC_INTERACTS_NPC = "npc_interacts_npc"  # NPC инициирует контакт с NPC

    # ── Легаси-события (из EventContext и старых JSON) ────────────────────
    # Унифицированы здесь для устранения разрывов (R1.6)
    THEFT = "theft"
    COMBAT = "combat"
    HELP = "help"
    IDLE = "idle"
    ACTOR_ATTACKS = "actor_attacks"  # ADR-O-112: Универсальная атака (NPC→Player, NPC→NPC)
    INTIMIDATION = "intimidation"
    DIALOGUE = "dialogue"
    BETRAYAL = "betrayal"
    SAVED_LIFE = "saved_life"
    MOVEMENT = "movement"
    PLAYER_ASKS_WHY = "player_asks_why"
    PLAYER_INTERACTS = "player_interacts"
    PLAYER_ATTACKS = "player_attacks"
    # П3-фикс двухистинности (вердикт Мастера 2026-12-29, ТЗ PROBE-01 §17.17-2):
    # замах с промахом (WV-отклонение: цель вне досягаемости) — НЕ факт атаки
    # (player_attacks публикуется за WV-гейтом), но и НЕ невидимость:
    # свидетели с LOS видят замах и реагируют спектром (заорать/ответить/
    # убежать — по оценке ситуации; attack-скор привилегии НЕ получает,
    # цель замаха получает право на самооборону).
    PLAYER_ATTACK_ATTEMPTED = "player_attack_attempted"

    # ── S4: Semantic Pipeline — социальные/экономические интенты ──────────
    OFFER_JOB = "offer_job"
    REQUEST_SERVICE = "request_service"
    SPREAD_RUMOR = "spread_rumor"
    CALL_FOR_HELP = "call_for_help"
    CHANGE_ROLE = "change_role"
    WARN = "warn"
    TRADE = "trade"
    REPORT = "report"
    # ── Траектория (Внешний анализ для DM/Мира) ─────────────────────────
    FATE_EVENT = "fate_event"  # Классификация жизненного пути NPC (Rising/Stable/Declining/Collapsed)
    WILL_CONFLICT = "will_conflict"
    PLAYER_ATTACK = "player_attack"
    PLAYER_INSULTS = "player_insults"
    PLAYER_TALKS = "player_talks"
    PLAYER_THREATENS = "player_threatens"
    PLAYER_HELPERS = "player_helpers"
    PROXIMITY_CLOSE = "proximity_close"
    PROXIMITY_LEAVE = "proximity_leave"
    UNKNOWN = "unknown"

    # ── S201: Social Act Materialization ─────────────────────────────────
    SOCIAL_ACTION = "social_action"  # Канонический канал социальных событий

    # ── Living Activity (мини-ADR #3, класс ADR-O-349): исход деятельности —
    # observation-only; эмиттер activity_lifecycle_service._publish_outcome.
    # Проводка в память NPC (подписка MemoryManager) — открытый пункт среза.
    ACTIVITY_OUTCOME = "activity_outcome"

    # ── ADR-O-418 (RE M2/D): событийная семантика Relationship Engine ──
    # Только needs-touching подмножество §5.5 (вердикт Мастера F2: без мёртвых
    # enum-значений). Полный реестр 21 — RELATIONSHIP_EVENT_REGISTRY в domain.
    FLIRT_ACCEPTED = "flirt_accepted"
    FLIRT_REJECTED = "flirt_rejected"
    INTIMATE_ENCOUNTER = "intimate_encounter"
    INTIMATE_REJECTION = "intimate_rejection"
    NPC_ADDRESSES_PLAYER = (
        "npc_addresses_player"  # ADR-O-436: NPC инициирует обращение к игроку (whisper, LC-IMPL-3 Ступень A)
    )
