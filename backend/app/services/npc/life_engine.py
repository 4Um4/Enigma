# -*- coding: utf-8 -*-
"""
LifeEngine — движок симуляции жизни NPC.
backend/app/services/npc/life_engine.py

Фаза 3B.1 (ROADMAP v5.1)

ПРИНЦИПЫ:
  - LifeEngine — чистый Python, НИКАКИХ LLM-вызовов
  - Python считает → SceneChange → SceneStateManager применяет
  - Мир живёт без участия игрока: каждый тик обновляет NPC по расписанию
  - Все изменения логируются через SceneStateManager (JSONL)

ТИРЫ СИМУЛЯЦИИ:
  Major → полная симуляция каждый тик (позиция + случайные события + стресс)
  Minor → расписание + случайные события раз в 3 тика
  Mass  → только флаги присутствия (instantaneous, не грузит CPU)

ВХОДНЫЕ ДАННЫЕ:
  major_npcs.json  — список Major NPC с расписанием (routine.schedule)
  scene_state      — текущее состояние сцены (откуда берём time_of_day)

ВЫХОДНЫЕ ДАННЫЕ:
  list[SceneChange] — изменения для применения через SceneStateManager.apply_changes()
  + обновляет NPC в памяти (caller сохраняет через _save_npcs)

ИНТЕГРАЦИЯ:
  orchestrator._run_python_engines() → LifeEngine.tick() → apply_changes()
  WorldScheduler.maybe_tick() вызывается отдельно (LLM-события — не наша зона)

TICK ARCHITECTURE (Блок 1):
  - sim_tick: persisted counter (JSON), сколько тиков РЕАЛЬНО обработано
  - НЕ привязан к wall-clock времени — tick ≠ время
  - macro_simulate(): state(t+Δ) = f(state(t), Δ) для долгого отсутствия
  - HOT (RAM): npc_cache, tick_cache — быстрые копии
  - COLD (JSON): world_tick.json, major_npcs.json — персистентное
  - LRU: HOT очищается по TTL (1ч) и лимиту (100 кампаний)
  - Hybrid persistence: JSON пишется раз в N тиков, не каждый
"""

from __future__ import annotations

import json
import logging
from collections import OrderedDict
from pathlib import Path
from typing import TYPE_CHECKING, Any, Dict, List, Optional, Tuple

from app.core.loud_getattr import loud_getattr as _lg_la

if TYPE_CHECKING:
    pass

from app.core.config import settings
from app.domain.movement import PRIORITY_RANDOM, IntentDomain, MacroMovementGoal
from app.domain.survival_mode import activity_verdict, physical_impossible_from_body
from app.services.drf_bus import DRFBus
from app.services.npc.kernel_rng import KernelRNG
from app.services.scene_change import (
    ChangeType,
    SceneChange,
)
from app.services.spatial.movement_engine import MovementEngine

logger = logging.getLogger(__name__)

# ── Motion Routing: порог микро/макро перемещения ──
# NPC и цель в одном узле графа → DriveVector (ETKE-IK, непрерывная кинематика).
# NPC и цель в разных узлах → MovementIntent (Traversal FSM, дискретный граф).
# Порог не влияет на маршрутизацию (решение = same_node vs different_node),
# но используется для логирования и будущей адаптивной интенсивности.
MOTION_ROUTING_THRESHOLD = 5.0  # единиц координат (для logging / future use)

# ──────────────────────────────────────────────────────────────────────────────
# Константы и маппинги
# ──────────────────────────────────────────────────────────────────────────────

from app.core.constants import (
    DEFAULT_LOCATION_ID,
    MACRO_SIM_THRESHOLD_SECONDS,
    MAX_CACHED_CAMPAIGNS,
    MINOR_TICK_INTERVAL,
    RANDOM_EVENT_CHANCE,
    STRESS_RECOVERY_SAFE,
    STRESS_RECOVERY_SLEEPING,
)
from app.services.npc.sleep_states import is_sleeping

# ── Need-driven movement: простой прокси потребностей ──────────────────
# Не зависит от NeedEngine/EconomicProfile — живёт в словаре NPC
# Позже можно заменить на интеграцию с NeedEngine через DTO

# Маппинг: имя потребности → активность в activity_map
_NEED_TO_ACTIVITY = {
    "hunger": "eating",
    "shelter_urge": "sleeping",  # Фикс C: shelter_urge должен вести в кровать, а не к камину
    "social_urge": "socializing",
    "fatigue": "sleeping",
}

# Порог: если value >= threshold → NPC идёт удовлетворять потребность
_NEED_THRESHOLD: float = 0.5

# S-КАУЗ FIX-2: сонные метки жизненного цикла сна. Legacy-сброс по подстроке
# из _NEED_TO_ACTIVITY не покрывает going_to_sleep ("sleeping" в ней не содержится).
_SLEEPISH_LABELS = ("sleeping", "going_to_sleep", "falling_asleep", "sleep")
_SLEEP_RESET_NEEDS = ("shelter_urge", "fatigue")


def _label_satisfies_need(need_name: str, activity_name: str, current_activity: str) -> bool:
    if need_name in _SLEEP_RESET_NEEDS:
        return any(s in current_activity for s in _SLEEPISH_LABELS)
    return activity_name in current_activity


# Прирост за тик, если активность не удовлетворяет потребность
_NEED_DECAY_PER_TICK: float = 0.08  # LEGACY-HUNGER (catch-up ниже по файлу) — не трогать (ADR-S96.3/S264)
# S-КАУЗ FIX-2: рост потребностей привязан к игровому времени.
# БЫЛО: 0.08/тик = сатурация за ~130 игровых секунд (замер seed=42: порог 0.5 на тике 7).
# СТАЛО: полный цикл потребности = 16 игровых часов (57600 с), темп от GAME_TICK_INTERVAL_SECONDS.
from app.core.constants import GAME_TICK_INTERVAL_SECONDS as _GAME_TICK_SECONDS

_NEED_GROWTH_PER_TICK: float = (1.0 / 57600.0) * _GAME_TICK_SECONDS

# SLEEP-HUNGER (Шаг 9): доля обычного темпа роста голода во сне (вердикт
# Мастера: сон не замораживает голод — энергосбережение; ~+0.1 за ночь
# при GAME_TICK_INTERVAL_SECONDS=10).
_SLEEP_HUNGER_RATE: float = 0.2


def _living_activity_owns_needs() -> bool:
    """Living Activity (шаг 5): контур деятельностей владеет насыщением.
    Ленивый импорт — life_engine не зависит от activity-модуля на загрузке."""
    try:
        from app.services.npc.activity_lifecycle_service import (
            living_activity_owns_needs,
        )

        return living_activity_owns_needs()
    except ImportError as exc:
        # Модуль контура отсутствует → легаси-поведение; наблюдаемо (L4)
        logger.debug(f"[LIFE_ENGINE] activity module unavailable: {exc}")
        return False


def _legacy_suppressed(need_name: str) -> bool:
    """Living Activity: потребность забрана каталогом → легаси-движения нет."""
    try:
        from app.services.npc.activity_lifecycle_service import (
            legacy_need_suppressed,
        )

        return legacy_need_suppressed(need_name)
    except ImportError as exc:
        # Модуль контура отсутствует → легаси-поведение; наблюдаемо (L4)
        logger.debug(f"[LIFE_ENGINE] activity module unavailable: {exc}")
        return False


# Восстановление стресса за тик
# ── Tick Architecture (Блок 1) ──────────────────────────────────────────────

# Hybrid persistence: сохранять tick в JSON раз в N тиков

# LRU защита для HOT кэша

# Порог для макро-симуляции (в секундах реального времени)

# Fallback для неизвестных NPC
# ADR-0011: Расписание удалено. Движение теперь — следствие социальных потребностей (Social Motility).
# NPC не телепортируются по расписанию. Макро-перемещение (LOD1) только для редких нужд (кухня, выход).
# DEBT-S85.1.1: _DEFAULT_ACTIVITY_MAP удалён (мёртвый код). ADR-S85.2 запрещает хардкод позиций в архетипах.

# ──────────────────────────────────────────────────────────────────────────────
# Случайные события
# Формат: (event_id, описание_для_лога, генератор SceneChange)
# Генератор получает npc dict и возвращает list[SceneChange]
# ──────────────────────────────────────────────────────────────────────────────


# ──────────────────────────────────────────────────────────────────────────────
# Вспомогательные функции времени
# ──────────────────────────────────────────────────────────────────────────────


def _time_to_minutes(time_str: str) -> int:
    """
    Конвертирует строку времени "HH:MM" в минуты от полуночи.
    Возвращает 0 при ошибке парсинга.
    """
    try:
        h, m = map(int, time_str.strip().split(":"))
        return h * 60 + m
    except (ValueError, AttributeError) as e:
        logger.debug(f"Time parse error in _parse_time_to_minutes: {e}")
        return 0


def _in_time_range(time_range: str, current_minutes: int) -> bool:
    """
    Проверяет попадает ли current_minutes в диапазон "HH:MM-HH:MM".
    Поддерживает ночные диапазоны пересекающие полночь (22:00-06:00).
    """
    try:
        start_str, end_str = time_range.split("-")
        start = _time_to_minutes(start_str)
        end = _time_to_minutes(end_str)
        # Ночной диапазон: start > end означает переход через полночь
        if start > end:
            return current_minutes >= start or current_minutes < end
        return start <= current_minutes < end
    except (ValueError, AttributeError) as e:
        logger.debug(f"Time range parse error: {e}")
        return False


def _parse_game_time(scene_state: Optional[Dict[str, Any]]) -> str:
    """
    Извлекает текущее игровое время из SceneState.
    Возвращает строку "HH:MM". Fallback: "12:00".
    """
    if not scene_state:
        return "12:00"
    gts = scene_state.get("game_time_seconds")
    if isinstance(gts, (int, float)) and gts > 0:
        from app.core.calendar import Calendar

        return Calendar.format_time(int(gts))
    env = scene_state.get("environment", {})
    tod = env.get("time_of_day", "12:00")
    # Нормализуем: "вечер" → "20:00", "ночь" → "02:00" и т.д.
    _verbal_map = {
        "утро": "08:00",
        "день": "14:00",
        "вечер": "20:00",
        "ночь": "02:00",
        "рассвет": "06:00",
        "полдень": "12:00",
        "полночь": "00:00",
        "рано утром": "07:00",
    }
    if tod in _verbal_map:
        return _verbal_map[tod]
    # Если уже "HH:MM" формат — возвращаем как есть
    return str(tod) if ":" in str(tod) else "12:00"


# ──────────────────────────────────────────────────────────────────────────────
# LifeEngine
# ──────────────────────────────────────────────────────────────────────────────


class LifeEngine:
    """
    Движок жизни NPC — симулирует расписание и случайные события без LLM.

    Использование:
        engine = LifeEngine(data_dir=settings.data_dir)

        # При входе игрока — решить как симулировать
        changes = engine.macro_simulate(campaign_id, scene_state)
        # (внутри решает: обычный tick или макро-аппроксимация)

        # Или явный одиночный тик
        changes = engine.tick(campaign_id, scene_state)

        scene_manager.apply_changes(campaign_id, changes, scene_state)
        engine.save_npcs(campaign_id)

    Tick Architecture:
        - sim_tick: persisted counter, сколько тиков РЕАЛЬНО обработано
        - tick ≠ время: инкрементируется только при реальной обработке
        - macro_simulate(): для долгого отсутствия — state(t+Δ) = f(state(t), Δ)
        - hybrid persistence: JSON пишется раз в TICK_SAVE_INTERVAL тиков
    """

    def __init__(self, data_dir: Optional[str] = None):
        self.data_dir = Path(data_dir or settings.data_dir)
        self.npcs_dir = self.data_dir / "npcs"
        self.sessions_dir = self.data_dir / "sessions"

        # ── HOT кэш (RAM) ──────────────────────────────────────────────────
        # Кэш NPC для быстрого доступа между тиками
        # ключ: campaign_id → list[dict]
        self._npc_cache: dict[str, list] = {}

        # LRU tracking для HOT кэша
        # ключ: campaign_id → timestamp последнего доступа
        self._last_access: OrderedDict[str, float] = OrderedDict()

        # Фаза 2.2 — in-memory давление NPC (не персистентно, сбрасывается при рестарте)
        # ключ: (campaign_id, npc_id) → float
        self._idle_pressure: dict[tuple[str, str], float] = {}

        # TemporalEngine — единая точка времени/decay (перенесено из LifeEngine)
        from app.services.temporal.temporal_engine import TemporalEngine

        self._temporal = TemporalEngine(sessions_dir=self.sessions_dir)

        # Слой 2: MovementEngine — конвертирует MovementIntent → SceneChange с {x, y}
        self._movement_engine = MovementEngine()

        # BUG-CORE-004 FIX: Атрибуты инъекции перенесены в __init__.
        # Ранее они находились внутри update_idle_pressure, что приводило
        # к обнулению сервисов каждый тик (S-3: NPC теряли маршрут).
        # Слой 3: SpatialService v1.2 — семантическая навигация (инжекция извне)
        self._spatial_service: Optional[Any] = None

        # ADR-128: PersistencePort для read-back при cache miss.
        # Без этого body_state (injuries, blood_loss, shock_impulse) теряется
        # после TTL/LRU eviction — SQLite пишется, но никогда не читается.
        self._persistence: Optional[Any] = None

        # Phase D Э-3: персональное знание для frontier-выбора exploration
        # (чтение EXITS_TO — паттерн personal_route_resolver; писатели —
        # production dwell-ветка/S186, резолвер store НЕ пишет).
        self._epistemic_store: Optional[Any] = None

        self._claim_bus: Optional["DRFBus"] = None  # DRF Causal Bus

    def get_idle_pressure_map(self) -> dict:
        """V8-SOC-5 FIX: Возвращает текущее давление разговоров для TickState."""
        return self._idle_pressure.copy()

    def update_idle_pressure(self, updates: dict) -> None:
        """V8-SOC-5 FIX: Обновляет давление разговоров из TickMutation."""
        self._idle_pressure.update(updates)

    def set_claim_bus(self, bus: "DRFBus") -> None:
        """DRF: Инъекция единой причинной шины из TickOrchestrator."""
        self._claim_bus = bus

    def set_spatial_service(self, svc: Any) -> None:
        """Инжекция SpatialService для резолва NodeRole вместо хардкода."""
        self._spatial_service = svc
        # Пробрасываем в MovementEngine для A* с учётом оверлея
        if hasattr(self, "_movement_engine") and self._movement_engine:
            self._movement_engine.set_spatial_service(svc)

    def set_epistemic_store(self, store: Any) -> None:
        """Phase D Э-3: инъекция EpistemicStore (только чтение резолвером
        frontier; writer'ы знания — production-контур dwell/S186, не здесь)."""
        self._epistemic_store = store

    def set_persistence(self, persistence: Any) -> None:
        """ADR-128: Инъекция PersistencePort для read-back при cache miss.

        Без этого SQLite runtime пишется (atomic_commit), но никогда не
        читается обратно. После TTL/LRU eviction injuries, blood_loss,
        affective_load и прочие runtime-поля теряются навсегда.
        """
        self._persistence = persistence
        logger.info("[LIFE_ENGINE] PersistencePort инжектирован — SQLite read-back активен")

    def macro_simulate(
        self,
        campaign_id: str,
        scene_state: Optional[Dict[str, Any]] = None,
        runtime_path: Optional[Path] = None,
    ) -> tuple[list[SceneChange], list["MacroMovementGoal"]]:
        """
        Аппроксимация долгого отсутствия игрока.

        Вместо: for _ in range(500): tick()
        Делает: state(t+Δ) = f(state(t), Δ)

        Что аппроксимирует:
        - Расписание: прыгает к текущему слоту
        - Стресс: нормализуется к baseline
        - События: агрегированная вероятность
        """
        # ADR-O-302: get_idle_seconds удалён. Ретросимуляция запрещена.
        # macro_simulate вырождена в tick() до полной ликвидации мёртвого кода.
        idle_seconds = 0.0

        if idle_seconds < MACRO_SIM_THRESHOLD_SECONDS:
            # Короткое отсутствие — обычный тик (или несколько)
            return self.tick(campaign_id, scene_state, runtime_path=runtime_path)

        logger.info(f"[LIFE_ENGINE] macro_simulate для '{campaign_id}': idle={idle_seconds:.0f}s")

        from app.services.npc.npc_loader import load_npcs_merged

        npcs = load_npcs_merged(runtime_path=runtime_path)
        all_changes: list[SceneChange] = []
        current_time = _parse_game_time(scene_state)

        for npc in npcs:
            tier = npc.get("tier", "major")
            npc_id = npc.get("id", "?")

            if tier == "mass":
                continue

            try:
                # 1. Расписание — прыгаем к текущему слоту
                routine_changes, routine_intent = self.update_routine(npc, current_time)
                all_changes.extend(routine_changes)
                # 2. Стресс — нормализация к baseline
                psyche = npc.setdefault("psyche", {})
                current_stress = psyche.get("stress", 0)
                if current_stress > 20:
                    # Долгое отсутствие → стресс снижается к baseline
                    # Формула: stress = baseline + (current - baseline) * decay
                    baseline = 10  # нормальный фоновый стресс
                    decay = 0.3  # за долгое отсутствие сбросить на 70%
                    psyche["stress"] = round(baseline + (current_stress - baseline) * decay)

                # 3. Агрегированные события — вероятность * время
                # 5% за тик, но мы не считаем тики — используем эвристику
                # KERNEL-ISOLATION: deterministic RNG вместо global random.
                # ADR-O-449 Этап C: авторитетный тик вместо фальшивых часов
                # (ветка macro-аппроксимации; сид RNG — только авторитетный тик).
                if scene_state is None or "tick" not in scene_state:
                    raise ValueError(
                        f"[TIME-08][ADR-O-449] LifeEngine.macro_simulate({campaign_id}): scene_state['tick'] отсутствует"
                    )
                _tick = int(scene_state["tick"])

                _rng = KernelRNG(tick=_tick, npc_id=npc_id, salt="life_engine_random_events")
                if tier == "major" and _rng.random() < 0.4:  # 40% шанс, deterministic
                    event_changes, _ = self.check_random_events(npc, _tick, rng=_rng)
                    all_changes.extend(event_changes)

            except Exception as e:
                logger.error(f"[LIFE_ENGINE] macro_simulate error for '{npc_id}': {e}")

        # Обновляем кэш и tick
        self._npc_cache[campaign_id] = npcs
        self._increment_tick(campaign_id)  # Один тик за всю макро-симуляцию

        logger.info(f"[LIFE_ENGINE] macro_simulate завершена: {len(all_changes)} changes")
        return (
            all_changes,
            [],
        )  # ADR-049: macro_simulate не генерирует intents (только tick)

    # ─────────────────────────────────────────────────────────────────────────
    # LRU защита для HOT кэша
    # ─────────────────────────────────────────────────────────────────────────

    def _touch(self, campaign_id: str) -> None:
        """Обновляет время последнего доступа (LRU)."""
        if not hasattr(self, "_touch_counter"):
            self._touch_counter = 0
        self._touch_counter += 1
        self._last_access[campaign_id] = float(self._touch_counter)
        self._last_access.move_to_end(campaign_id)

    def _evict_stale(self) -> list[str]:
        """
        Вызывает очистку неактивных кампаний.
        Удаляет: (1) просроченные по TTL, (2) лишние по LRU.
        Возвращает список evicted campaign_id.
        """
        if not hasattr(self, "_touch_counter"):
            self._touch_counter = 0
        current_counter = self._touch_counter
        evicted = []

        # Слой 1: TTL eviction (по количеству операций, а не wall-clock)
        stale = [cid for cid, ts in self._last_access.items() if current_counter - ts > 1000]
        for cid in stale:
            self.cleanup_campaign(cid)
            evicted.append(f"{cid}(TTL)")

        # Слой 2: LRU eviction (если всё ещё слишком много)
        while len(self._last_access) > MAX_CACHED_CAMPAIGNS:
            oldest_cid, _ = self._last_access.popitem(last=False)
            self.cleanup_campaign(oldest_cid)
            evicted.append(f"{oldest_cid}(LRU)")

        if evicted:
            logger.debug(f"[LIFE_ENGINE] evicted: {evicted}")
        return evicted

    def cleanup_campaign(self, campaign_id: str) -> None:
        """
        Очистка HOT кэша + flush tick перед удалением.
        COLD storage (JSON) сохраняется, но не удаляется.
        """
        self.flush_ticks(campaign_id)
        self._npc_cache.pop(campaign_id, None)
        self._temporal.cleanup_campaign(campaign_id)
        self._last_access.pop(campaign_id, None)

    def cleanup_all_campaigns(self) -> int:
        """
        Очистка всего HOT + flush всех ticks.
        COLD storage (JSON) сохраняется, но не удаляется.
        """
        self.flush_ticks()  # Сначала сохраняем
        count = len(self._npc_cache)
        self._npc_cache.clear()
        self._temporal.cleanup_all()
        self._last_access.clear()
        logger.info(f"[LIFE_ENGINE] cleared all HOT cache: {count} campaigns")
        return count

    # ─────────────────────────────────────────────────────────────────────────
    # Публичный API
    # ─────────────────────────────────────────────────────────────────────────

    def reconcile_state(self, campaign_id: str, elapsed_seconds: float) -> None:
        """
        ADR-047 / ADR-O-302: REAL_TIME_BRIDGE.
        Аналитическое согласование состояния при загрузке сцены (после простоя).
        Без ретро-симуляции (TICK_CATCHUP убит). Переводит REAL_TIME (секунды) в TICK_TIME.
        """
        if elapsed_seconds <= 0:
            return

        npcs = self._npc_cache.get(campaign_id, [])
        # ADR-O-302: Явный мост REAL_TIME -> TICK_TIME. 1 тик = 60 секунд (GAME_TICK_INTERVAL_SECONDS).
        # Магическое число 10.0 убито. Согласование идёт строго по константе ядра.
        from app.core.constants import GAME_TICK_INTERVAL_SECONDS

        ticks_equivalent = elapsed_seconds / float(GAME_TICK_INTERVAL_SECONDS)

        for npc in npcs:
            psyche = npc.get("psyche", {})
            body_state = npc.get("body_state", {})

            # 1. Стресс: экспоненциальный декэй к базовой линии
            current_stress = psyche.get("stress", 0)
            if current_stress > 0:
                baseline = 0.0
                decay_rate = 0.05  # Примерно 5% восстановления за тик
                # Формула: S_t = baseline + (S_0 - baseline) * (1 - decay_rate)^T
                decayed_stress = baseline + (current_stress - baseline) * ((1 - decay_rate) ** ticks_equivalent)
                psyche["stress"] = max(0.0, round(decayed_stress, 2))

            # 2. Голод и Усталость: линейный рост (если были в пути)
            # ADR-S96.3: Унификация скорости роста потребностей. _NEED_DECAY_PER_TICK = 0.08 (шкала 0.0-1.0).
            # Для body_state (шкала 0-100) умножаем на 100.
            # S264 (выравнивание темпов): 8.0/тик = заполнение за ~12
            # тиков — голод рос быстрее любой еды (EAT-осциллятор
            # hunger=0.56, ТЗ-диагноз «не потребность, а осциллятор»).
            # Реал-темп: заметный голод за ~половину дня (60 тиков):
            hunger_rate = _NEED_DECAY_PER_TICK * 12.5  # ~1.0/тик
            # ADR-O-373: fatigue-reconcile DORMANT — skip-семантика усталости
            # уходит в BodyEngine-контур; catch-up физиологии = S2B.6/S2B.8.

            if "hunger" in body_state:
                body_state["hunger"] = min(
                    100.0,
                    body_state.get("hunger", 0.0) + hunger_rate * ticks_equivalent,
                )
            # ADR-O-373: блок fatigue-reconcile удалён (см. комментарий выше);
            # hunger-строка жива до S2B.10 (LEGACY-HUNGER, не трогать).

        logger.info(
            f"[LIFE_ENGINE] Аналитическое согласование для '{campaign_id}': {elapsed_seconds:.1f}s ({ticks_equivalent:.1f} тиков)"
        )

    def tick(
        self,
        campaign_id: str,
        scene_state: Optional[Dict[str, Any]] = None,
        runtime_path: Optional[Path] = None,
    ) -> tuple[list[SceneChange], list["MacroMovementGoal"]]:
        """
        Главная точка входа — один тик движка жизни.

        Обрабатывает всех NPC:
          - обновляет позицию по расписанию
          - need-driven movement при критических потребностях
          - восстанавливает стресс
          - с 5% шансом генерирует случайное событие

        Возвращает list[SceneChange] для применения через apply_changes().
        """
        from app.services.npc.npc_loader import load_npcs_merged

        # LRU: автоочистка перед доступом
        self._evict_stale()
        self._touch(campaign_id)

        # ADR-O-449 Этап C: авторитетный тик — из scene_state (писатель —
        # TickOrchestrator._advance_idle_time, ADR-O-344). Process-scoped
        # счётчик TemporalEngine больше НЕ сидит KernelRNG (TIME-02/03/05):
        # устранён корень межпроцессного недетерминизма S435.
        if scene_state is None or "tick" not in scene_state:
            raise ValueError(
                f"[TIME-08][ADR-O-449] LifeEngine.tick({campaign_id}): scene_state['tick'] отсутствует — "
                "авторитетный тик обязателен, локальный fallback запрещён"
            )
        current_tick = int(scene_state["tick"])
        self._increment_tick(campaign_id)  # технический счётчик (персистенция), вне сида RNG

        current_time = _parse_game_time(scene_state)

        logger.info(f"[LIFE_ENGINE] Тик #{current_tick} для '{campaign_id}' (время: {current_time})")

        # ADR-123/127: Мёртвые NPC не генерируют интенты и не двигаются.
        _alive_npcs = []
        for _npc in self._npc_cache.get(campaign_id) or load_npcs_merged(runtime_path=runtime_path):
            _life_status = _npc.get("body_state", {}).get("life_status", "ALIVE")
            if _life_status == "ALIVE":
                _alive_npcs.append(_npc)
        npcs = _alive_npcs
        logger.debug(f"[LIFE_SET] tick={current_tick} npcs={sorted([n.get('id', '?') for n in npcs]) if npcs else []}")
        all_changes: list[SceneChange] = []
        all_intents: list["MacroMovementGoal"] = []  # ADR-049: Сборка намерений
        npcs_updated = False

        # S-145 FIX: Синхронизация location_id и position из scene_state в _npc_cache.
        # Это исправляет DOUBLE TRUTH, когда position уже "city_gate:...", а location_id="tavern".
        _ss_positions = scene_state.get("npc_positions", {}) if scene_state else {}
        for npc in npcs:
            npc_id = npc.get("id", "?")
            _ss_data = _ss_positions.get(npc_id)
            if isinstance(_ss_data, dict):
                _ss_pos = _ss_data.get("position")
                _ss_loc = _ss_data.get("location_id")
                # V8-SP-19 FIX: Синхронизируем position и location_id из scene_state (SSOT).
                # Если position содержит префикс (loc:node), извлекаем локацию из него.
                # Иначе доверяем location_id из scene_state.
                _resolved_loc = _ss_loc
                if _ss_pos and ":" in _ss_pos:
                    _pos_loc = _ss_pos.split(":")[0]
                    # V8-SP-19 FIX: boundary nodes (exit_*) не определяют location_id
                    if "exit_" not in _ss_pos and _ss_loc != _pos_loc:
                        _resolved_loc = _pos_loc
                    elif _ss_loc:
                        _resolved_loc = _ss_loc
                # S267 (ADR-O-347 для писателя): запись в npc_positions чужой
                # сцены не владеет NPC, если его позиция префиксована другой
                # локацией (editor-JSON может числить NPC на нескольких
                # картах — EATDIAG-SYNC: пустая stale-запись market_square
                # отравляла кампан-кэш на каждом проходе, перезаписывая
                # 'tavern:node_16' → 'market_square'). Префикс живой
                # позиции = авторитет (V8-SP-19-семантика, применённая
                # к писателю, а не только к читателю).
                if (
                    _resolved_loc
                    and _ss_pos
                    and ":" in _ss_pos
                    and _resolved_loc != _ss_pos.split(":")[0]
                    and "exit_" not in _ss_pos
                ):
                    _resolved_loc = _ss_pos.split(":")[0]
                # S267 (ADR-O-347 для писателя): сцена N владеет записью NPC
                # только если её позиция префиксована ЭТОЙ локацией или пуста-
                # без-конкурирующего префикса. Сцене market_square запрещено
                # перезаписывать location_id NPC, чья живая позиция гласит
                # 'tavern:...' (факт EATDIAG-SYNC: пустая stale-запись в чужой
                # сцене отравляла кампан-кэш на каждом проходе).
                if (
                    _resolved_loc
                    and _ss_pos
                    and ":" in _ss_pos
                    and _resolved_loc != _ss_pos.split(":")[0]
                    and "exit_" not in _ss_pos
                ):
                    _resolved_loc = _ss_pos.split(":")[0]

                if _resolved_loc:
                    if npc.get("location_id") != _resolved_loc:
                        npc["location_id"] = _resolved_loc
                        npc["location"] = _resolved_loc
                if _ss_pos and npc.get("position") != _ss_pos:
                    npc.update({"position": _ss_pos})

                # STEP-A (ADR-O-458 «Physical State Projection Integrity»):
                # проекция физического состояния тела из SSOT сцены в npc-dict.
                # npc-dict — проекция, не второй SSOT: значения копируются
                # как есть; дефолт (0.0, 0.0) при отсутствии носителя — канон
                # читателей scene_state (tick_utils:151, world_snapshot_builder:324),
                # не вымышленное значение. Без этого BodyEngine (нагрузка
                # WALK/RUN, S2B.5) и NPCStateSnapshot всегда видели нулевой
                # дефолт — физиология движения не получала факт скорости.
                # exertion_level: носитель SSOT существует (SSM-ветка,
                # scene_state_manager:1190–1196); живого источника НЕТ
                # (ETKE-писатель мёртв до отдельного архитектурного решения —
                # BUILD_MAP Фаза 2, разрыв 4) — проекция честно переносит
                # фактическое значение носителя, ничего не генерируя.
                _ss_vel = _ss_data.get("velocity", (0.0, 0.0))
                if isinstance(_ss_vel, (tuple, list)) and len(_ss_vel) >= 2:
                    _vel_proj = (float(_ss_vel[0]), float(_ss_vel[1]))
                else:
                    _vel_proj = (0.0, 0.0)
                if npc.get("velocity") != _vel_proj:
                    npc["velocity"] = _vel_proj
                _ss_exertion = float(_ss_data.get("exertion_level", 0.0) or 0.0)
                if npc.get("exertion_level") != _ss_exertion:
                    npc["exertion_level"] = _ss_exertion

        for npc in npcs:
            tier = npc.get("tier", "major")
            npc_id = npc.get("id", "?")

            # ADR-OFFSCREEN-SKIP: NPC не в текущей локации не симулируются.
            # S112 FIX: Восстановление location_id из legacy location или scene_state, если он потерян.
            if not npc.get("location_id") and npc.get("location"):
                npc["location_id"] = npc["location"]

            assert scene_state is not None, "scene_state is required for tick"
            _current_loc = scene_state.get("location_id", "")
            _npc_loc = npc.get("location_id") or npc.get("location", "")

            # S112 FIX: Если NPC нет в scene_state (npc_positions), значит он оффскрин.
            # LifeEngine не должен симулировать его, так как у него нет актуальной позиции.
            _in_scene = npc_id in scene_state.get("npc_positions", {})
            if not _in_scene and _current_loc:
                logger.debug(f"[LIFE_ENGINE][OFFSCREEN] npc={npc_id} not in scene_state (loc={_npc_loc}) — skipped")
                continue

            # S144 FIX: Нормализация локации. "tavern" в конфиге NPC и "tavern_silver_wolf" в scene_state
            # должны считаться одной локацией, иначе NPC будут пропущены как оффскрин.
            _loc_match = _npc_loc == _current_loc or _npc_loc in _current_loc or _current_loc in _npc_loc
            if _current_loc and _npc_loc and not _loc_match:
                logger.debug(
                    f"[LIFE_ENGINE][OFFSCREEN] npc={npc_id} loc={_npc_loc} != scene_loc={_current_loc} — skipped"
                )
                continue

            # KERNEL-ISOLATION: Единый deterministic RNG для LifeEngine на этом тике.
            # Изолирован от MovementEngine и DecisionHub через salt="life_events".
            _rng = KernelRNG(tick=current_tick, npc_id=npc_id, salt="life_events")

            # Motion Router: очистка устаревшего DriveVector от предыдущего тика.
            # DriveVector эфемерен — если DecisionHub не сгенерировал новый,
            # NPC должен остановиться (нет давления = нет движения, ADR-O-208 L3-P1).
            npc.pop("drive_vector", None)

            # Phase D Э-3 (Mechanism A): consume причинного сигнала route-failure.
            # Носитель — запись npc_positions ЖИВОГО scene_state (writer —
            # UNKNOWN-ветка PERSONAL_ROUTE gate, единственный). Read+pop атомарно
            # внутри тика: сигнал валиден один decision cycle (урок Э-1: вне
            # tick-lock pop бьёт по persistence-копии). Сигнал НЕ второй канал
            # решений: только transient pressure/source — intent уходит в общий
            # кандид-контур (winner-выбор / арбитраж как есть).
            _ss_entry = (scene_state or {}).get("npc_positions", {}).get(npc_id)
            # Phase D (вердикт): offscreen → не consume/не resolve. Сигнал
            # ПЕРЕЖИВАЕТ transfer (не удалять!): при появлении актора в живом
            # контуре новой локации неизвестность будет обработана с
            # актуальным current_loc (multi-hop семантика).
            if _ss_entry is None:
                _unknown_sig = None
                _exploration_intent = None
            # Phase D Э-3 (инерция сигнала): чтение НЕ гасит носитель — сигнал
            # живёт до конверсии в движение (погашение только при рождении
            # exploration). S139.3-дуэль иначе съедает exploration каждый тик:
            # relocation-победитель заведомо умирает в UNKNOWN-гейте.
            _unknown_sig = (
                _ss_entry.get("_unknown_route", None)  # noqa: ENIGMA001
                if isinstance(_ss_entry, dict)
                else None
            )
            _exploration_intent = None
            # S-КАУЗ FIX-3: аватар не бродит по frontier — позицию аватара
            # меняет только ввод игрока (BUG-3: exploration → city_gate).
            if _unknown_sig is not None and npc_id != "player":
                from app.services.npc.exploration_target_resolver import (
                    resolve_exploration_target,
                )

                _cur_loc = (_ss_entry.get("location_id") if isinstance(_ss_entry, dict) else "") or scene_state.get(
                    "location_id", ""
                )
                _lp = _ss_entry.get("local_position") if isinstance(_ss_entry, dict) else None  # noqa: ENIGMA001
                _nx = float(_lp.get("x", 0.0)) if isinstance(_lp, dict) else 0.0
                _ny = float(_lp.get("y", 0.0)) if isinstance(_lp, dict) else 0.0
                # D-2 (вердикт): сервис по ФАКТИЧЕСКОЙ локации записи, не
                # per-tick инжект тикающейся сцены (оплачено d3: в
                # market_square frontier показывал tavern-двери). Прецедент
                # резолва — movement_engine:617-621. Пересборка только при
                # живом сигнале — редкий путь, кэш не заводим (стейл-риск).
                _loc_svc = self._spatial_service
                if _cur_loc and getattr(_loc_svc, "_location_id", "") != _cur_loc:  # noqa: ENIGMA002
                    from app.services.spatial.spatial_factory import SpatialFactory

                    _loc_svc = SpatialFactory.build_for_campaign(campaign_id, _cur_loc, scene_state) or _loc_svc
                _target = resolve_exploration_target(
                    npc_id,
                    self._epistemic_store,
                    _loc_svc,
                    _cur_loc,
                    (_nx, _ny),
                )
                logger.info(
                    f"[EXPLORATION] npc={npc_id} consumed _unknown_route "
                    f"from={_unknown_sig.get('from')} to={_unknown_sig.get('to')} "
                    f"-> target={_target}"
                )
                if _target:
                    _exploration_intent = MacroMovementGoal(
                        actor_id=npc_id,
                        target_node_id=_target,
                        from_node_id=npc.get("position", ""),
                        location_id=_cur_loc,
                        reason="exploration:frontier",
                        domain=IntentDomain.EXPLORATION,
                        # Ниже relocation (0.9): при появлении знания мигрантский
                        # relocation вытесняет exploration внутренним winner-выбором.
                        # Выше random-wander'а LifeEngine — осмысленный сигнал.
                        priority=0.45,
                    )

            try:
                # ── MAJOR: полная симуляция каждый тик ──────────────────────
                if tier == "major":
                    changes, intents = self._simulate_major(npc, current_time, current_tick, scene_state, rng=_rng)
                    # Phase D Э-3: подавление обречённого relocation. Сигнал —
                    # факт дропа прошлого тика (гейт = единственная точка
                    # истины UNKNOWN; здесь НЕТ предвычисления маршрута).
                    # Пока маршрут неизвестен, cross-loc relocation того же
                    # вектора не рождается — освобождает тик exploration'у.
                    if _unknown_sig is not None:
                        # Reconciliation (вердикт Мастера, не K-timer): сигнал
                        # мог стать ложным иным каналом (сид/claim без
                        # crossing). Проверяем АКТУАЛЬНОЕ персональное знание
                        # ребра from→to — паттерн personal_route_resolver:44-58,
                        # БЕЗ WorldGraph. KNOWN → stale: не подавлять + clear
                        # (гейт сам пройдёт KNOWN-путь). UNKNOWN → как было.
                        _recon_known = False
                        _ep_recon = getattr(self, "_epistemic_store", None)  # noqa: ENIGMA002
                        if _ep_recon is not None:
                            try:
                                for _r in _ep_recon.get_all_for_agent(npc_id) or []:
                                    _p = getattr(_r, "proposition", None)  # noqa: ENIGMA002
                                    if _p is None:
                                        continue
                                    if str(getattr(_p.predicate, "value", "")) != "exits_to":  # noqa: ENIGMA002
                                        continue
                                    _subj = str(getattr(_p, "subject_id", "") or "")  # noqa: ENIGMA002
                                    if _subj.split(":", 1)[0] == _unknown_sig.get("from", "") and str(
                                        _lg_la(_p, "object_id", "")
                                    ) == _unknown_sig.get("to"):  # noqa: ENIGMA002
                                        _recon_known = True
                                        break
                            except Exception:
                                _recon_known = False
                        if _recon_known:
                            if isinstance(_ss_entry, dict):
                                _ss_entry.pop("_unknown_route", None)
                            logger.info(
                                f"[EXPLORATION] npc={npc_id}: reconciliation — ребро "
                                f"{_unknown_sig.get('from')}→{_unknown_sig.get('to')} уже KNOWN "
                                f"(иным каналом), stale сигнал погашен, relocation разрешён"
                            )
                        else:
                            _kept = [
                                _i
                                for _i in intents
                                if not (
                                    "+relocation" in getattr(_i, "reason", "")  # noqa: ENIGMA002
                                    and getattr(_i, "location_id", "") == _unknown_sig.get("to")  # noqa: ENIGMA002
                                )
                            ]
                            _sup = len(intents) - len(_kept)
                            if _sup:
                                logger.info(
                                    f"[EXPLORATION] npc={npc_id}: подавлено relocation-интентов={_sup} "
                                    f"(маршрут к {_unknown_sig.get('to')} неизвестен — сигнал инертен)"
                                )
                            intents = _kept
                    all_changes.extend(changes)
                    all_intents.extend(intents)
                    npcs_updated = True

                elif tier == "minor":
                    last_minor = npc.get("routine", {}).get("_last_life_tick", 0)
                    if (current_tick - last_minor) >= MINOR_TICK_INTERVAL:
                        changes, intents = self._simulate_minor(npc, current_time, current_tick, scene_state, rng=_rng)
                        all_changes.extend(changes)
                        all_intents.extend(intents)
                        npc.setdefault("routine", {})["_last_life_tick"] = current_tick
                        npcs_updated = True

            except Exception as e:
                logger.error(f"[LIFE_ENGINE] Ошибка при обработке NPC '{npc_id}': {e}")

            # Phase D Э-3 (вердикт): погашение сигнала ТОЛЬКО при конверсии
            # давления в намерение. Если frontier пуст или тик дал исключение —
            # сигнал переживает тик (давление неизвестности сохраняется).
            # Вставка ВПЕРЕДИ интентов тика: S139.3 при равных правилах берёт
            # первый — фоновый wander не должен вытеснять осмысленный
            # exploration-факт (дважды оплачено трассой d3: wander выигрывал
            # дуэль порядком в списке, explore выбрасывался молча).
            if _exploration_intent is not None:
                all_intents.insert(0, _exploration_intent)
                # Вердикт A: сигнал НЕ гасится при конверсии — неизвестность
                # маршрута реальна до crossing. Гасит только гейт (KNOWN)
                # — единственная точка истины.

        # Кэш уже обновлён in-place (NPC — словари, изменения применились)
        if npcs_updated:
            self._npc_cache[campaign_id] = npcs

        logger.info(
            f"[LIFE_ENGINE] Тик #{current_tick} завершён: "
            f"{len(all_changes)} SceneChange, {len(all_intents)} MovementIntent"
        )
        return all_changes, all_intents  # ADR-049: Возвращаем намерения в оркестратор

    # BUG-CORE-016/017 FIX: Метод tick_decisions удалён как мёртвый код.
    # Логика принятия решений перенесена в NpcTickPipeline (pure reducer, ADR-TZ09-1).

    def save_npcs(self, campaign_id: str) -> None:
        """
        Сохраняет обновлённые NPC обратно в major_npcs.json.
        Вызывается после apply_changes() в orchestrator.
        """
        npcs = self._npc_cache.get(campaign_id)
        if not npcs:
            return
        path = self._npcs_file()
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            path.write_text(json.dumps(npcs, ensure_ascii=False, indent=2), encoding="utf-8")
            logger.debug(f"[LIFE_ENGINE] NPC сохранены: {path}")
        except OSError as e:
            logger.error(f"[LIFE_ENGINE] Ошибка сохранения NPC: {e}")

    def get_activity_description(self, npc: Dict[str, Any]) -> str:
        """
        Возвращает читаемое описание текущей активности NPC.
        Используется DM для описания сцены и LifeEngine для логов.

        Пример: "Торнин стоит за стойкой, протирает кружки"
        """
        name = npc.get("name", npc.get("id", "NPC"))
        activity = npc.get("routine", {}).get("current", "")
        _location = npc.get("location", "")

        _activity_phrases = {
            "sleeping": "спит",
            "cleaning_tables": "протирает столы",
            "serving_tables": "разносит еду и напитки",
            "guarding_gate": "несёт стражу у ворот",
            "haggling": "торгуется с покупателями",
            "observing": "наблюдает за посетителями",
            "resting": "отдыхает",
            "eating": "ест",
            "drinking": "пьёт",
            "working": "работает",
            "on_duty": "на дежурстве",
            "off_duty": "отдыхает после смены",
            "talking_at_bar": "разговаривает у стойки",
            "hiding": "прячется в тени",
        }
        phrase = _activity_phrases.get(activity, activity or "находится здесь")
        return f"{name} {phrase}"

    # ─────────────────────────────────────────────────────────────────────────
    # Tick management (persistent)
    # ─────────────────────────────────────────────────────────────────────────

    def _increment_tick(self, campaign_id: str) -> int:
        """
        Делегирует инкремент тика в TemporalEngine.
        Возвращает новый tick.
        """
        ctx = self._temporal.advance_tick(campaign_id)
        return ctx.current_tick

    def flush_ticks(self, campaign_id: Optional[str] = None) -> None:
        """Делегирует принудительную запись tick(s) в TemporalEngine."""
        self._temporal.flush_ticks(campaign_id)

    def get_current_tick(self, campaign_id: str) -> int:
        """Делегирует чтение текущего тика в TemporalEngine."""
        return self._temporal.get_current_tick(campaign_id)

    def get_temporal_context(self, campaign_id: str) -> Any:
        """Возвращает TemporalContext для подсистем, которым нужно больше чем просто тик."""
        return self._temporal.get_temporal_context(campaign_id)

    # ADR-O-302 / DEBT-TIME-3: get_idle_seconds и get_world_ticks_elapsed УДАЛЕНЫ.
    # Они нарушали §14 (Law of Singular Time) и §15.1 (Law of Wall-Clock Isolation).
    # TICK_CATCHUP мёртв с ADR-047.

    def mark_decay_executed(self, campaign_id: str) -> None:
        """Фиксирует, что memory decay был запущен на текущем тике."""
        self._temporal.mark_decay_executed(campaign_id)

    def invalidate_cache(self, campaign_id: str) -> None:
        """
        Сбрасывает HOT кэш NPC для campaign_id.
        Вызвать если major_npcs.json был изменён извне (например, SandboxHandler).
        """
        self._npc_cache.pop(campaign_id, None)
        self._temporal.invalidate_cache(campaign_id)

    def clear_runtime_caches(self, campaign_id: str) -> int:
        """Очищает runtime-эфемеры NPC в кэше кампании (narrative_cache/wounds/conditions)
        и обновляет кэш (DEGOD Phase3B.0-Seam6; ранее new_game лез в _npc_cache напрямую).
        Возвращает количество затронутых NPC."""
        cached_npcs = self._npc_cache.get(campaign_id, [])
        for npc in cached_npcs:
            npc.pop("narrative_cache", None)
            npc.pop("wounds", None)
            npc.pop("conditions", None)
        if cached_npcs:
            self.update_cache(campaign_id, cached_npcs)
        return len(cached_npcs)

    def reset_campaign(self, campaign_id: str) -> list[dict]:
        """Сброс NPC кампании к чистому static config с healthy body_state.
        Вызывается из new_game() ПОСЛЕ очистки persistence.
        1. Очищает кэш
        2. Загружает NPC из static config (fallback в _load_npcs)
        3. Инжектит BODY_STATE_HEALTHY для NPC без body_state
        4. Сохраняет в persistence для следующих загрузок
        5. Обновляет кэш"""
        from app.models.npc_state import BODY_STATE_HEALTHY

        # Очистка кэша
        self._npc_cache.pop(campaign_id, None)
        self._last_access.pop(campaign_id, None)
        # Загрузка из static (persistence уже очищен, будет fallback)
        npcs = self._load_npcs(campaign_id)
        # ADR-O-146: Принудительный сброс ВСЕГО runtime состояния.
        # Новая игра = чистый лист. Старый body_state с pain=95 — не "disabled",
        # но должен быть перезаписан. Аналогично affective_load, emotion, PK.
        for npc in npcs:
            npc["body_state"] = dict(BODY_STATE_HEALTHY)
            npc["affective_load"] = 0.0
            npc["emotion"] = "neutral"
            npc["emotion_delta"] = 0.0
            npc["perceptual_kernel"] = {}
            npc["narrative_cache"] = []
            npc.pop("wounds", None)
            npc.pop("conditions", None)
            # П.4-приёмка live2 (вердикт Мастера 2026-12-20): новая игра = чистый
            # лист ВКЛЮЧАЯ psyche.beliefs и desires (ADR-O-146), иначе посев-гейт
            # ("beliefs пуст И narrative_cache пуст") остаётся закрыт живыми
            # beliefs прошлой сессии — канон не сеется, NPC отвечают «Незнакомец».
            npc["psyche"] = {}
            npc.pop("desires", None)
        # BUG-AUDIT-13 (Atomic Commit): Не сохраняем здесь!
        # Сохранение будет атомарным в GameLoop.new_game() через atomic_commit.
        # Обновление кэша
        self._npc_cache[campaign_id] = npcs
        logger.info(f"[LIFE_ENGINE] Campaign '{campaign_id}' reset: {len(npcs)} NPCs with healthy body_state")
        return npcs

    def update_cache(self, campaign_id: str, npc_dicts: list[dict]) -> None:
        """Обновляет HOT кэш NPC мутированными данными после apply_batch.

        Без этого affective_load, emotion, body_state и другие runtime-поля
        теряются между тиками — каждый player turn загружает свежий статический конфиг.
        """
        if npc_dicts:
            self._npc_cache[campaign_id] = list(npc_dicts)

    # ─────────────────────────────────────────────────────────────────────────
    # Внутренние методы загрузки NPC
    # ─────────────────────────────────────────────────────────────────────────

    def _npcs_file(self) -> Path:
        """Путь к файлу NPC (для совместимости с legacy кодом)."""
        return self.npcs_dir / "major_npcs.json"

    def _load_npcs(self, campaign_id: str) -> List[Any]:
        """
        Загружает NPC из кэша или файла.
        Для campaign-specific файлов путь: sessions/{campaign_id}/major_npcs.json
        """
        # HOT cache hit
        if campaign_id in self._npc_cache:
            return self._npc_cache[campaign_id]

        # ADR-128: COLD-1 — SQLite runtime (authoritative runtime truth).
        # atomic_commit пишет полный npc_dict с body_state в SQLite.
        # Без этого read-back'а injuries, blood_loss, affective_load
        # теряются после TTL/LRU eviction.
        if self._persistence is not None:
            try:
                runtime_npcs = self._persistence.load_npc_runtime(campaign_id)
                if runtime_npcs is not None:
                    runtime_npcs = self._normalize_runtime_npcs(runtime_npcs)
                    runtime_npcs = self._apply_cch4_seed(runtime_npcs)
                    self._npc_cache[campaign_id] = runtime_npcs
                    # BUG-DRIFT-009 FIX: Используем единый монотонный счётчик _touch_counter,
                    # как в _touch(). Раньше тут был float(len(self._last_access)) + 1.0,
                    # что сбрасывало таймер при пустом кэше и вызывало мгновенный re-eviction.
                    if not hasattr(self, "_touch_counter"):
                        self._touch_counter = 0
                    self._touch_counter += 1
                    self._last_access[campaign_id] = float(self._touch_counter)
                    self._last_access.move_to_end(campaign_id)
                    logger.info(f"[LIFE_ENGINE] Восстановлен из SQLite: {campaign_id} ({len(runtime_npcs)} NPC)")
                    return runtime_npcs
            except Exception as e:
                logger.warning(f"[LIFE_ENGINE] Ошибка чтения SQLite runtime для '{campaign_id}': {e}")

        # COLD-2: campaign-specific JSON файл (bootstrap для новых игр)
        campaign_file = self.sessions_dir / campaign_id / "major_npcs.json"
        if campaign_file.exists():
            try:
                return self._extracted_from__load_npcs_14(campaign_file, campaign_id)
            except (json.JSONDecodeError, OSError) as e:
                logger.warning(f"[LIFE_ENGINE] Ошибка чтения campaign NPC: {e}")

        # Fallback: глобальный файл
        global_file = self._npcs_file()
        if global_file.exists():
            try:
                return self._extracted_from__load_npcs_14(global_file, campaign_id)
            except (json.JSONDecodeError, OSError) as e:
                logger.warning(f"[LIFE_ENGINE] Ошибка чтения global NPC: {e}")

        return []

    @staticmethod
    def _normalize_runtime_npcs(npcs: List[Any]) -> List[Any]:
        """Migration Boundary: приводит загруженные NPC dicts к runtime-контракту.

        Все источники (SQLite, JSON, cache) проходят эту нормализацию
        при холодной загрузке. Горячий путь (cache hit) пропускается —
        данные уже нормализованы при первом заходе.

        Инвариант: после этого метода каждый NPC dict гарантированно имеет
        npc_id, body_state, location_id.
        """
        from app.core.constants import DEFAULT_LOCATION_ID
        from app.models.npc_state import BODY_STATE_HEALTHY

        for npc in npcs:
            if "npc_id" not in npc and "id" in npc:
                npc["npc_id"] = npc["id"]
            if not npc.get("body_state"):
                npc["body_state"] = dict(BODY_STATE_HEALTHY)
            if "location_id" not in npc:
                npc["location_id"] = npc.get("location", DEFAULT_LOCATION_ID)
        return npcs

    @staticmethod
    def _apply_cch4_seed(npcs: List[Any]) -> List[Any]:
        """P2 FIX (USL-2): CCH-4 chronicle seed для LifeEngine cache populate.

        LifeEngine._load_npcs имеет ТРИ COLD paths (SQLite, campaign JSON,
        global JSON) и ОДИН HOT path (cache). До этого фикса только
        GameLoop._load_npcs_with_runtime применял CCH-4 seed (через
        load_npcs_merged). Альтернативные paths (через loop._load_npcs()
        из scene_init.py:51, npc_provider=lambda в game_loop:145) заполняли
        cache БЕЗ seed → psyche["beliefs"] отсутствовал → первый
        _load_npcs_with_runtime получал cache HIT и пропускал seed →
        beliefs терялись в runtime (P2 баг).

        Локальный фикс: применить seed ПОСЛЕ _normalize_runtime_npcs, перед
        self._npc_cache[campaign_id] = ... — общая точка для всех COLD paths.
        New-game gate: not _psyche.get("beliefs") and not _narrative —
        повторяет логику load_npcs_merged (npc_loader.py:358-368) и
        load_l2_state_from_runtime_dict (npc_loader.py:1039-1045).
        Не дублирует логику seeder — делегирует в _apply_chronicle_seed_to_dict.

        S415.1 FIX: narrative_cache seeding (mirror load_npcs_merged L370-382).
        До этого фикса _apply_cch4_seed сеял ТОЛЬКО beliefs + imprints,
        но НЕ narrative_cache. life_engine path (harness.new_game) никогда
        не получал memories → narrative_cache=0 в обоих вариантах A/B v8.
        """
        from app.services.chronicle import chronicle_seeder as _cseed
        from app.services.npc.npc_loader import _apply_chronicle_seed_to_dict

        for _npc in npcs:
            _psyche = _npc.get("psyche", {})
            if not _psyche.get("beliefs") and not _npc.get("narrative_cache"):
                _npc_id = _npc.get("id") or _npc.get("npc_id")
                if _npc_id:
                    _apply_chronicle_seed_to_dict(_npc, _psyche)
                    # S415.1: narrative_cache seeding (mirror load_npcs_merged L370-382)
                    _doc = _cseed.canonical_chronicle(_npc_id)
                    if _doc:
                        _memories = _cseed.build_seed_memories(_npc_id, _doc)
                        if _memories:
                            _cache_list = []
                            for _item in _memories:
                                _d = {**_item.__dict__, "_memory_type": type(_item).__name__}
                                if "tags" in _d and isinstance(_d["tags"], tuple):
                                    _d["tags"] = list(_d["tags"])
                                if "known_by" in _d and isinstance(_d["known_by"], tuple):
                                    _d["known_by"] = list(_d["known_by"])
                                if "hidden_from" in _d and isinstance(_d["hidden_from"], tuple):
                                    _d["hidden_from"] = list(_d["hidden_from"])
                                _cache_list.append(_d)
                            _npc["narrative_cache"] = _cache_list
        return npcs

    def _extracted_from__load_npcs_14(self, arg0: Path, campaign_id: str) -> List[Any]:
        npcs = json.loads(arg0.read_text(encoding="utf-8-sig"))
        npcs = self._normalize_runtime_npcs(npcs)
        npcs = self._apply_cch4_seed(npcs)
        self._npc_cache[campaign_id] = npcs
        return npcs

    def get_npc_observed_state(self, campaign_id: str, npc_id: str) -> Dict[str, Any]:
        """Возвращает безопасный наблюдаемый слепок NPC для LLM (Эпистемический Барьер ADR-TZ08-6).
        L-03 FIX: Возвращает voice_profile, backstory, author_notes для уникального голоса NPC.
        """
        cached = self._npc_cache.get(campaign_id, [])
        for n in cached:
            if n.get("npc_id") == npc_id or n.get("id") == npc_id:
                return {
                    "name": n.get("name", npc_id),
                    # C3: профессия для fallback-промпта (раздельно от имени)
                    "occupation": n.get("occupation", ""),
                    "description": n.get("description", ""),
                    "voice_profile": n.get("voice_profile", ""),
                    "backstory": n.get("backstory", ""),
                    "author_notes": n.get("author_notes", ""),
                }
        return {"name": npc_id, "description": ""}

    def get_npc_light_states(self, campaign_id: str) -> list[dict]:
        """Возвращает лёгкий срез NPC states для детекторов Time Skip.
        Извлекает только npc_id, life_status, identity_integrity и drives без deepcopy.
        """
        cached = self._npc_cache.get(campaign_id, [])
        light_snap = []
        for n in cached:
            light_snap.append(
                {
                    "npc_id": n.get("npc_id"),
                    "body_state": {"life_status": n.get("body_state", {}).get("life_status", "ALIVE")},
                    "psyche": {"identity_integrity": n.get("psyche", {}).get("identity_integrity", 1.0)},
                    "drives": n.get("drives", {}).copy(),
                }
            )
        return light_snap

    def get_npc_states(self, campaign_id: str) -> list[dict]:
        """Возвращает кэшированные NPC states после мутации в tick().

        ADR-128: При cache miss пытается восстановить из SQLite (COLD-1),
        затем из static config (COLD-2). Без этого body_state (injuries,
        blood_loss, shock_impulse) теряется после TTL/LRU eviction.
        """
        if cached := self._npc_cache.get(campaign_id):
            return cached

        # COLD RECOVERY: Возвращаем пустой список, если кэш пуст.
        # Загрузка из БД будет выполнена при следующем вызове _load_npcs.
        return []

    # ─────────────────────────────────────────────────────────────────────────
    # Симуляция по тирам
    # ─────────────────────────────────────────────────────────────────────────

    def _make_random_events(self, npc: Dict[str, Any], tick: int) -> List[Any]:
        """Таблица случайных событий для Major NPC.

        5% шанс одного события за тик.
        Возвращает список (event_id, changes, intent_or_none).
        """
        npc_id = npc.get("id", "unknown")
        location = npc.get("location_id", DEFAULT_LOCATION_ID)

        from app.domain.spatial_target import SpatialTargetIntent, SpatialTargetType

        # ADR-O-330: LifeEngine формирует только семантическое намерение (SA-1).
        # Поиск физического узла делегирован SpatialTargetResolver.
        bar_intent = SpatialTargetIntent(
            target_type=SpatialTargetType.ANCHOR, target_id="bar", reason="random:wanders_to_bar", confidence=0.8
        )

        events = [
            # NPC переходит к стойке поговорить с кем-то.
            # ACTIVITY-TRUTH (гейт G4): ярлык "talking_at_bar" НЕ пишем в
            # момент события — тело ещё не у стойки (план мог быть отвергнут
            # движком: PLAN_REJECTED), а ярлык жил бы вечно. Движение есть —
            # окно Ё покажет «идёт к …»; сам разговор — observable-канал
            # (player_perception / speech bubbles), не этот ярлык.
            (
                "wanders_to_bar",
                [],
                MacroMovementGoal(
                    actor_id=npc_id,
                    target_intent=bar_intent,
                    from_node_id=npc.get("position", ""),
                    location_id=location,
                    reason="random:wanders_to_bar",
                    domain=IntentDomain.EXPLORATION,
                    priority=PRIORITY_RANDOM,
                ),
            ),
            # NPC становится более бдительным (заметил что-то)
            (
                "notices_something",
                [
                    SceneChange(
                        type=ChangeType.NPC_STATE,
                        target=npc_id,
                        field="psyche_state",
                        value="alert",
                        cause="life_engine_random",
                        tick=tick,
                    ),
                ],
                None,
            ),
            # Небольшой стресс — ссора с кем-то
            (
                "minor_argument",
                [
                    SceneChange(
                        type=ChangeType.NPC_STATE,
                        target=npc_id,
                        field="stress_delta",
                        value=10,
                        cause="life_engine_argument",
                        tick=tick,
                    ),
                ],
                None,
            ),
            # V-3a (вердикт Мастера, k0t8yr): brief_exit удалён целиком.
            # Activity transition ≠ physical disappearance: False здесь был
            # внеправов (позиция не меняется, sleeping+BED нет), обратного
            # писателя не имел — 39 однотиковых миганий orm (SDF baseline).,
        ]
        # Событие wanders_to_bar только в таверне — иначе MovementEngine не найдёт узел
        if location != DEFAULT_LOCATION_ID:
            events = [e for e in events if e[0] != "wanders_to_bar"]
        return events

    def _simulate_major(
        self,
        npc: Dict[str, Any],
        current_time: str,
        tick: int,
        scene_state: Optional[Dict[str, Any]] = None,
        rng: Optional[KernelRNG] = None,
    ) -> tuple[list[SceneChange], list["MacroMovementGoal"]]:
        """
        Полная симуляция Major NPC за один тик.
        Порядок: need-driven → расписание → стресс → случайные события.
        Need-driven имеет приоритет: если потребность критична — schedule пропускается.
        ADR-049: Возвращает list["MacroMovementGoal"] вместо прямого исполнения.
        ДОЛГ 4.3: Viability Pre-Generation Gate — ROUTINE не генерируется при SURVIVAL давлении.
        """
        npc_id = npc.get("id", "unknown")

        # S112 FIX: Синхронизация пространственных данных из scene_state (SSOT) в npc_dict (cache).
        # LifeEngine ожидает position и location_id в npc_dict, но авторитетный источник — scene_state.
        # Без этого NPC теряет позицию между тиками и генерирует NO_POSITION / DUPLICATE_POSITION_CHANGE.
        if scene_state:
            _pos_data = scene_state.get("npc_positions", {}).get(npc_id, {})
            if _pos_data:
                if "position" in _pos_data:
                    npc.update({"position": _pos_data["position"]})
                if "location_id" not in npc or not npc["location_id"]:
                    npc["location_id"] = _pos_data.get("location_id", scene_state.get("location_id", ""))
                if "local_position" in _pos_data:
                    npc.update({"local_position": _pos_data["local_position"]})
            else:
                # S112 DIAG: Если NPC нет в scene_state, значит он offscreen.
                # LifeEngine не должен генерировать для него интенты, так как он не в этой локации.
                if npc_id == "guard_borko":
                    logger.debug(
                        f"[DIAG_BORKO] npc_id={npc_id} NOT in scene_state! npc_loc={npc.get('location_id')} scene_loc={scene_state.get('location_id')} npc_pos={npc.get('position')}"
                    )

        # BUG-SLEEP-007 FIX: Логика пробуждения перенесена в SleepLifecycleService (Phase 0.6)
        # LifeEngine теперь отвечает только за генерацию интентов (пойти спать), а не за lifecycle.

        # ── ДОЛГ 4.3: Viability Pre-Generation Gate ──
        # Вычисляем допустимые домены ДО генерации кандидатов.
        # Viability — не предпочтение (priority), а физика возможностей.
        # SURVIVAL давление (threat > 0.3) исключает ROUTINE из пространства генерации.
        # NPC не может «выбрать» работу при угрозе — это не вопрос priority, а вопрос существования.
        # Источник: PerceptualKernel (персистентен между тиками, доступен в Phase 0).
        _viable = self._compute_viability_mask(npc)

        # ADR-052: Cognitive Override Guard. Паралич воли блокирует любую активность.
        _kernel = npc.get("perceptual_kernel")
        _init_sup = (
            _kernel.get("initiative_suppression", 0.0)
            if isinstance(_kernel, dict)
            else getattr(_kernel, "initiative_suppression", 0.0)
            if _kernel
            else 0.0
        )
        _recent_dir = (
            _kernel.get("recent_directive")
            if isinstance(_kernel, dict)
            else getattr(_kernel, "recent_directive", None)  # noqa: ENIGMA001, ENIGMA002
            if _kernel
            else None
        )
        if _init_sup > 0.7:
            logger.debug(f"[LIFE_ENGINE] {npc_id}: Major cycle bypassed due to initiative_suppression={_init_sup:.2f}")
            return [], []

        # ADR-130: Movement Lock. Если NPC уже в активном транзите —
        # LifeEngine не генерирует новые интенты (ни schedule, ни need-driven).
        # Это предотвращает "бесконечный бег" и топологические дрейфы.
        # S272 (вердикт Мастера): ИСКЛЮЧЕНИЕ — cross-loc relocation.
        # Малый proactive-traversal не блокирует relocation навсегда
        # (RCB-маятник: relocation перезапускается, но режется bypass'ом
        # при живом 2-тиковом чурн-traversal). Семантика — reason-маркер
        # "+relocation" (X-форма), не магическое число. Relocation-интент
        # при живом traversal проходит B1.5 как supersede-кандидат.
        _movement_lock_active = False
        if scene_state:
            _active_travs = scene_state.get("active_traversals", {})
            _my_trav = _active_travs.get(npc_id)
            if _my_trav and _my_trav.get("status") == "MOVING":
                _movement_lock_active = True

        changes: list[SceneChange] = []
        intents: list["MacroMovementGoal"] = []

        # ── D6: сбор всех intent-ов с приоритетами ──
        candidates: list["MacroMovementGoal"] = []

        # TIME-SCALE (решение Мастера, Rimworld-style): потребности растут xN.
        # Гвард: не-число/вне 1..50 -> 1.0. Сонный голод ниже тоже xN.
        _raw_scale = scene_state.get("time_scale", 1) if isinstance(scene_state, dict) else 1
        _needs_scale = (
            float(_raw_scale) if isinstance(_raw_scale, (int, float)) and 1 <= float(_raw_scale) <= 50 else 1.0
        )

        # 1. Need-driven: только если ROUTINE жизнеспособен
        # Фикс A: Sleep schedule non-interruptible. Если по расписанию NPC должен спать,
        # потребности (shelter_urge, social_urge) его не прерывают.
        # IRON RIVER Phase B / Н-18-фикс: ЖИВАЯ activity_state владеет доменом
        # движения NPC — легаси-треки (need-driven И schedule) молчат, пока
        # конвертер ведёт деятельность; иначе двойной трек = вечный
        # арбитражный конфликт (eatlog-диагноз: Люсья ходила kitchen↔
        # kitchen_bed_1 по расписанию, step=0 навечно, timeout). Сон —
        # исключение (Phase 0.6 владеет отдельно, его график легален).
        _routine_dict = npc.get("routine", {})
        _scheduled_activity = self._get_current_activity(_routine_dict.get("schedule", {}), current_time)
        _has_activity = isinstance(npc.get("activity_state"), dict)
        # SLEEP-SLICE: физиологический сон не перебивается need-driven
        # (wake — исключительная компетенция wake-threshold Phase 0.6).
        _physiologically_asleep = (npc.get("body_state") or {}).get("sleep_onset_tick") is not None
        # S-КАУЗ FIX-3 (BUG-3): аватар (ADR-031) — не автономный NPC.
        # Физиология аватара принадлежит avatar/body-слою, не LifeEngine:
        # без гейта player рос до 1.0 и получал need-driven 'going_to_sleep'.
        # SLEEP-HUNGER (Шаг 9): голод растёт и во сне, но очень медленно
        # (энергосбережение, вердикт Мастера). Сонные потребности
        # (shelter_urge, fatigue) заморожены; need-driven wake во сне
        # по-прежнему запрещён (SLEEP-SLICE) — рост чисто физиологический.
        if (
            IntentDomain.ROUTINE in _viable
            and npc_id != "player"
            and (_physiologically_asleep or _scheduled_activity == "sleeping")
        ):
            _sleep_needs = self._ensure_needs_state(npc)
            _sleep_needs["hunger"] = min(
                1.0,
                _sleep_needs.get("hunger", 0.0) + _NEED_GROWTH_PER_TICK * _SLEEP_HUNGER_RATE * _needs_scale,
            )

        if (
            IntentDomain.ROUTINE in _viable
            and _scheduled_activity != "sleeping"
            and not _physiologically_asleep
            and not _has_activity
            and npc_id != "player"
        ):
            self._tick_needs(npc, time_scale=_needs_scale)
            need_intent, need_wake_changes = self._check_need_driven_movement(npc, tick)
            if need_intent:
                need_intent.domain = IntentDomain.ROUTINE
                # S89: Need-driven OVERRIDE — критическая потребность перезаписывает schedule
                # Модель: schedule = constitution, needs = emergency signals
                # Когда потребность > threshold → schedule пропускается (не конкурирует)
                need_intent.priority = 0.8  # PRIORITY_REACTIVE level — выше schedule
                candidates.append(need_intent)
                # VISIBILITY CONTRACT (V-2): wake-edge need-пути — парные SceneChange
                changes.extend(need_wake_changes)

        # 2. Расписание: только если ROUTINE жизнеспособен И нет критической потребности
        # S89: Need override — если need_intent уже в кандидатах, schedule не генерируется
        # Модель: голодный кузнец не идёт на работу, он идёт есть
        # IRON RIVER Phase B / Н-18-фикс (ветка 2): та же защита домена —
        # живая activity_state глушит schedule-трек (eatlog: Люсью водило
        # именно расписание kitchen↔kitchen_bed_1 при живой eat-цели).
        _has_critical_need = any(c.reason.startswith("need_driven:") for c in candidates)
        if IntentDomain.ROUTINE in _viable and not _has_critical_need and not _has_activity:
            routine_changes, routine_intent = self.update_routine(npc, current_time, tick, scene_state=scene_state)
            changes.extend(routine_changes)
            if routine_intent:
                routine_intent.domain = IntentDomain.ROUTINE
                candidates.append(routine_intent)

        # 3. Случайные события: только если EXPLORATION жизнеспособен
        # S-КАУЗ FIX-3: wanders_to_bar — автономное движение; аватару нельзя
        # (приёмка ТЗ: local_position аватара меняется только от ввода).
        if IntentDomain.EXPLORATION in _viable and npc_id != "player":
            if rng is None:
                raise ValueError("KERNEL-ISOLATION: check_random_events требует rng (replay determinism)")
            event_changes, event_intent = self.check_random_events(npc, tick, rng=rng)
            changes.extend(event_changes)
            if event_intent:
                event_intent.domain = IntentDomain.EXPLORATION
                candidates.append(event_intent)

        # S188 ARCH-SLEEP: recover_stress_tick перенесён в SleepLifecycleService (Phase 0.6).
        # Оставление вызова здесь нарушает ADR-O-353 (двойное применение восстановления).

        # ── Viability логирование ──
        if IntentDomain.ROUTINE not in _viable:
            logger.info(f"[VIABILITY] npc={npc_id}: ROUTINE pruned (threat) — viable={[d.value for d in _viable]}")

        # ── D6: выбираем лучший intent по priority ──
        if candidates:
            candidates.sort(key=lambda i: i.priority, reverse=True)
            winner = candidates[0]
            # S273 (Phase-C-DEBT, relocation-supersede): ADR-130 lock теперь
            # фильтрует WINNER, а не глушит весь цикл. NPC в MOVING и победитель
            # НЕ cross-loc relocation (reason-маркер "+relocation", X-форма
            # schedule:2004 / need_driven:1534) → bypass, изоморфный ADR-130.
            # Врезка ДО INTENT_SCHEDULE-лога и DRF-эмита: подавленный winner
            # не публикует давление. Domain-предикат непригоден: caller
            # перезаписывает SURVIVAL→ROUTINE (:1197/:1225) — единственный
            # честный маркер = reason (факт, не выбор).
            if _movement_lock_active and "+relocation" not in winner.reason:
                logger.debug(
                    f"[LIFE_ENGINE] {npc_id}: Major cycle bypassed — active traversal (target={_my_trav.get('target_node', '?')})"
                )
                return [], []
            # S-КАУЗ FIX-2b: дедуп need-driven relocation. При живом MOVING-
            # traversal к той же цели повторный relocation-winner — шум:
            # SSM и так режет дубль-materialization (SLEEP_FIX #1), а
            # перетикание интента даёт спам Need-driven/INTENT_SCHEDULE/DRF.
            # Скоуп — только need_driven: schedule-перезапуски не трогаем.
            # Сравнение целей — голый ID узла с обеих сторон (intent-форма и
            # proposal-форма могут отличаться префиксом локации).
            if (
                _movement_lock_active
                and winner.reason.startswith("need_driven:")
                and "+relocation" in winner.reason
                and _my_trav.get("target_node", "").split(":")[-1] == winner.target_node_id.split(":")[-1]
            ):
                logger.debug(
                    f"[LIFE_ENGINE] {npc_id}: need-driven relocation dedup — traversal уже идёт к {_my_trav.get('target_node', '?')}"
                )
                return [], []
            # ADR-049: LifeEngine больше не диктатор. Он не исполняет намерения сам.
            # Намерение передается в TickOrchestrator для прохождения каузального конвейера.
            logger.info(
                f"[PIPELINE][MOVEMENT][INTENT_SCHEDULE] npc={winner.npc_id} target={winner.target_node_id} reason={winner.reason}"
            )

            # DRF Side-Channel Bus: Пишем давление напрямую в шину, минуя Intent DTO
            # ДОЛГ 4.3: pressure_type из домена победителя, не хардкод
            _winner_domain = getattr(winner, "domain", IntentDomain.ROUTINE)
            _claim = {
                "source": "life_engine_intent",
                "target_npc": winner.npc_id,
                "pressure_type": _winner_domain.value,
                "vector": winner.reason,
                "energy": 0.5,
                "target_node": winner.target_node_id,
                "half_life": 5.0,
            }
            if self._claim_bus is not None:
                self._claim_bus.emit(_claim)
                logger.debug(
                    f"[DRF_EMIT] source=life_engine npc={winner.npc_id} vector={winner.reason} bus_id={id(self._claim_bus)} stream_size={len(self._claim_bus.stream)}"
                )

            intents.append(winner)
            # Обновляем activity в scene_state
            if winner.reason.startswith("need_driven:"):
                if target_activity := _NEED_TO_ACTIVITY.get(winner.reason.split(":")[1].split("=")[0], ""):
                    # SLEEP-SLICE (вердикт Мастера): sleeping — не команда,
                    # а факт физиологии. Need-driven sleep-лейбл НЕ пишется
                    # при intent — иначе лейбл на не-BED позиции → resolver
                    # no_bed → onset невозможен (ownership proof: fireplace
                    # ×527). «going_to_sleep» — pending-статус в пути; лейбл
                    # встанет проекцией после onset (Phase 0.6). Не-sleep
                    # активности — как прежде (лейбл+current немедленно,
                    # их позиции не обязаны предшествовать лейблу).
                    if is_sleeping(target_activity):
                        _routine = npc.setdefault("routine", {})
                        if _routine.get("current") != "going_to_sleep":
                            _routine["current"] = "going_to_sleep"
                        # activity-SceneChange не пишем: активность для
                        # наблюдателя останется прежней до arrival — честно.
                    else:
                        # ACTIVITY-TRUTH (гейт G3): need-driven ярлык НЕ пишем
                        # в момент победы интента — тело ещё в пути, ярлык
                        # опережал бы факт («ест», стоя посреди зала). Гасим
                        # прежний ярлык: до прибытия окно Ё честно покажет
                        # «идёт», после — ярлык из факта (heal-проекция
                        # расписания / activity_lifecycle на onset, Phase 0.7).
                        _need_clear = self._label_projection_change(scene_state, winner.npc_id, "", tick)
                        if _need_clear is not None:
                            _need_clear.cause = f"life_engine_need_driven:{winner.reason}"
                            changes.append(_need_clear)
                        # BUG SC FIX: Обновление routine.current при победе need-driven
                        # Без этого routine.current остаётся на schedule activity, пока NPC
                        # физически на need-driven позиции → DOUBLE TRUTH → Schedule Freeze
                        # Голодный NPC решил есть → routine.current = "eating" →
                        # _tick_needs сбросит hunger → schedule вернёт NPC на работу
                        _routine = npc.setdefault("routine", {})
                        _routine["current"] = target_activity
                        _routine["mood"] = self._mood_for_activity(target_activity)
            logger.debug(
                f"[LIFE_ENGINE] {npc.get('id', '?')}: "
                f"{len(candidates)} intents, winner={winner.reason} (p={winner.priority})"
            )

        return changes, intents

    # ─────────────────────────────────────────────────────────────────────
    # Need-driven movement — перемещение по потребностям
    # ─────────────────────────────────────────────────────────────────────

    def _ensure_needs_state(self, npc: Dict[str, Any]) -> Dict[str, Any]:
        """Инициализирует словарь потребностей в NPC dict.
        Дополняет недостающие ключи если dict уже существует.
        """
        if "needs" not in npc:
            npc["needs"] = {}
        needs: Dict[str, Any] = npc["needs"]
        # Гарантируем что все потребности из маппинга присутствуют
        for need_name in _NEED_TO_ACTIVITY:
            if need_name not in needs:
                needs[need_name] = 0.0
        return needs

    def _tick_needs(self, npc: Dict[str, Any], time_scale: float = 1.0) -> None:
        """
        Увеличивает потребности за тик.

        Living Activity (шаг 5, NO_LABEL_SATISFACTION): при живом контуре
        деятельностей насыщение пишет ТОЛЬКО терминал конвертера
        (activity terminal → needs=0.0) — ярлык больше не обнуляет
        (смерть осциллятора hunger=0.56). При OFF — легаси-подстрока,
        байт-идентично (откат = флаги).
        """
        needs = self._ensure_needs_state(npc)
        current_activity = npc.get("routine", {}).get("current", "")

        _outcome_mode = _living_activity_owns_needs()

        for need_name, activity_name in _NEED_TO_ACTIVITY.items():
            if _outcome_mode:
                # S264 (владение, физиология-слой): при ЖИВОЙ деятельности
                # потребность НЕ растёт — конвертер владеет доменом (её
                # гасит терминал; рост во время еды = «ешь, а голод
                # крепнет» — e7-зонд: +0.78 за путь к стойке). Третий слой
                # владения: движение (Н-18) → реплики (post_decision) →
                # физиология (здесь). OFF-путь не тронут.
                _act_state = npc.get("activity_state")
                _busy = isinstance(_act_state, dict) and bool(_act_state)
                if not _busy:
                    needs[need_name] = min(1.0, needs[need_name] + _NEED_GROWTH_PER_TICK * time_scale)
            elif _label_satisfies_need(need_name, activity_name, current_activity):
                # Легаси: ярлык обнуляет. FIX-2: сонные потребности гасятся и
                # меткой going_to_sleep (до этого не сбрасывались никогда).
                needs[need_name] = 0.0
            else:
                # Потребность растёт (FIX-2: темп от игрового времени)
                needs[need_name] = min(1.0, needs[need_name] + _NEED_GROWTH_PER_TICK * time_scale)

    def _check_need_driven_movement(
        self,
        npc: Dict[str, Any],
        tick: int,
    ) -> Tuple[Optional["MacroMovementGoal"], List[SceneChange]]:
        """
        Если потребность выше порога — возвращает (MovementIntent, wake_changes).
        Приоритет: самая критичная потребность.
        Конвертация в SceneChange — ответственность MovementEngine (Слой 2).

        VISIBILITY CONTRACT (мандат k0t8yr, V-2): need-driven OVERRIDE срывает
        сон — wake-edge того же класса, что arousal_gate. Выход из
        sleeping/resting → парный SceneChange(visible=True,
        cause="need_driven_wake"). Идемпотентный True легален.
        """
        needs = npc.get("needs", {})
        if not needs:
            return None, []

        activity_map = npc.get("activity_map", {})
        npc_id = npc.get("id", "unknown")
        current_position = npc.get("position", "")

        # Находим самую критичную потребность
        urgent_needs = [
            (name, val) for name, val in needs.items() if val >= _NEED_THRESHOLD and not _legacy_suppressed(name)
        ]

        if not urgent_needs:
            return None, []

        # Самая срочной первой
        urgent_needs.sort(key=lambda x: x[1], reverse=True)
        need_name, need_value = urgent_needs[0]

        target_activity = _NEED_TO_ACTIVITY.get(need_name)
        if not target_activity:
            return None, []

        # S89: Диагностика need-driven
        _has_am = target_activity in activity_map
        logger.debug(
            f"[NEED_TRACE] npc={npc_id} need={need_name}:{need_value:.2f} activity={target_activity} has_am={_has_am}"
        )

        target_entry = activity_map.get(target_activity)

        # S89: Semantic spatial binding fallback для need-driven
        # Если activity_map не имеет нужной активности (напр. "socializing"),
        # резолвим через SpatialService по роли — как в _resolve_position
        if not target_entry and self._spatial_service:
            from app.models.spatial_contracts import NodeRole

            _NEED_ROLE_MAP = {
                "eating": NodeRole.TABLE,
                "sleeping": NodeRole.BED,
                "resting": NodeRole.BED,
                "working": NodeRole.WORKBENCH,
                "socializing": NodeRole.BAR,
                "drinking": NodeRole.BAR,
                "haggling": NodeRole.MARKET,
                "guarding_gate": NodeRole.ENTRANCE,
            }
            _role = _NEED_ROLE_MAP.get(target_activity)
            if _role:
                # ADR-O-330: Affordance Compatibility Adapter для сна
                _npc_xy = npc.get("local_position", {})
                _origin_xy = (_npc_xy.get("x", 0.0), _npc_xy.get("y", 0.0))
                if _role == NodeRole.BED and hasattr(self._spatial_service, "resolve_affordance"):
                    _ref = self._spatial_service.resolve_affordance(
                        affordance_type="sleep",
                        origin_xy=_origin_xy,
                        origin_zone=npc.get("location_id"),
                        owner=npc.get("id"),  # пока передаём ID, чтобы在未来 фильтровать палатки
                    )
                    # S-146 FIX: Фоллбэк на роль BED, если в карте нет affordance_objects
                    if not _ref:
                        # BUG-SPATIAL-033 FIX: Не ограничиваем поиск кровати текущей зоной NPC.
                        # NPC может спать в любой зоне локации (например, kitchen_bed в зоне kitchen).
                        _ref = self._spatial_service.resolve_node(
                            role=NodeRole.BED,
                            origin_xy=(npc.get("local_position", {}).get("x"), npc.get("local_position", {}).get("y")),
                        )
                else:
                    _ref = self._spatial_service.resolve_node(role=_role, origin_zone=npc.get("location_id"))
                if _ref:
                    target_entry = {
                        "location": _ref.zone_id,
                        "position": _ref.node_id,
                        "display": target_activity,
                    }
                elif target_activity in ("resting", "sleeping"):
                    # Fallback: BED не найден → отдых на любом доступном узле (скамейка, земля)
                    # sleeping требует BED строго, resting — нет
                    if target_activity == "resting":
                        _ref = self._spatial_service.resolve_node(
                            role=NodeRole.DEFAULT, origin_zone=npc.get("location_id")
                        )
                        if _ref:
                            target_entry = {
                                "location": _ref.zone_id,
                                "position": _ref.node_id,
                                "display": target_activity,
                            }
                            logger.debug(
                                f"[NEED_TRACE] npc={npc_id} BED not found, resting fallback to DEFAULT node {_ref.node_id}"
                            )

        if not target_entry:
            return None, []

        target_node = target_entry.get("position", "")
        target_location = target_entry.get("location", "")

        # SHI-FIX: No-op guard. Нормализуем ID узла, чтобы избежать mismatch.
        _loc = target_location or npc.get("location_id", "")
        _norm_target = target_node if ":" in target_node else f"{_loc}:{target_node}"
        _norm_current = current_position if ":" in current_position else f"{_loc}:{current_position}"
        if _norm_target == _norm_current:
            return None, []

        logger.info(f"[LIFE_ENGINE] Need-driven: {npc_id} → {target_activity} (need={need_name}={need_value:.2f})")

        # ADR-049: Запрещена прямая мутация позиции. LifeEngine — генератор намерений, не диктатор.
        # Движение реализуется через MovementIntent → MovementEngine → TraversalState.
        # npc["position"] = target_node
        # if target_location:
        #     npc["location"] = target_location
        # SLEEP-SLICE (X, латентный writer): routine.current=sleeping здесь
        # воскрешал лейбл-до-факта в обход caller-фикса (:1270-зона). Лейбл —
        # проекция onset (Phase 0.6). Pending-статус ставит caller.
        if not is_sleeping(target_activity):
            npc.get("routine", {})["current"] = target_activity

        from app.domain.movement import PRIORITY_NEEDS

        # SLEEP-SLICE (X, вердикт Мастера): cross-loc need-driven использует
        # ЕДИНУЮ relocation-форму schedule-рельса (:1970-1986) — иначе
        # голый intent с чужим графом молча умирает в process_intents
        # (ownership proof: goran 40+ intent'ов без RELOCATE/DWELL/S186).
        _actual_loc = npc.get("location_id") or npc.get("location", "")
        if target_location and _actual_loc and target_location != _actual_loc:
            goal = MacroMovementGoal(
                actor_id=npc_id,
                from_node_id=npc.get("position", "") or f"{_actual_loc}:entrance",
                target_node_id=target_node,
                target_local_xy=None,
                location_id=target_location,
                reason=f"need_driven:{need_name}={need_value:.2f}+relocation",
                domain=IntentDomain.SURVIVAL,
                priority=0.9,
                final_location_id=target_location,
                final_node_id=target_node,
            )
        else:
            # ADR-0010: movement_mode удалён. Макро-перемещение — Semantic Relocation.
            goal = MacroMovementGoal(
                actor_id=npc_id,
                target_node_id=target_node,
                from_node_id=npc.get("position", ""),
                location_id=target_location,
                reason=f"need_driven:{need_name}={need_value:.2f}",
                domain=IntentDomain.ROUTINE,
                priority=PRIORITY_NEEDS,
            )

        # VISIBILITY CONTRACT (V-2, wake-edge): need-driven OVERRIDE срывает сон.
        # Тот же класс перехода, что arousal_gate-wake — НЕ новый источник
        # истины. Idемпотентный True легален (materialization-писатели пишут
        # True так же). False здесь не пишем никогда — только wake.
        _current_activity = npc.get("routine", {}).get("current", "")
        if "sleeping" in _current_activity or "resting" in _current_activity:
            return goal, [
                SceneChange(
                    type=ChangeType.NPC_POSITION,
                    target=npc_id,
                    field="visible",
                    value=True,
                    cause="need_driven_wake",
                    tick=tick,
                )
            ]
        return goal, []

    def _arousal_gate(self, npc: Dict[str, Any], tick: int) -> list[SceneChange]:
        """ADR-O-142A: Behavior transition gate — missing wake edge.

        Arousal Gate определяет, должен ли спящий NPC пробудиться.
        Это behavior transition gate, НЕ consciousness transition.
        Не трогает body_state["consciousness"].

        Формула (скорректирована по результатам сценарного анализа):
          wake_pressure  = threat*0.35 + (pain/100)*0.25 + directive_salience*0.3 + acoustic*0.1
          sleep_resistance = (fatigue/100)*0.4 + 0.05 + depth*0.1

        Ключевые сценарии:
          fatigue=0.1, threat=0.5      → pressure=0.175 > resist=0.09  → WAKE ✓
          fatigue=0.5, directive=0.8   → pressure=0.24  > resist=0.25  → спит (устал)
          fatigue=0.5, dir=0.8+thr=0.5 → pressure=0.415 > resist=0.25  → WAKE ✓
          fatigue=0.8, no stimuli      → pressure=0     < resist=0.37  → спит ✓
          fatigue=0.8, thr=0.8+pain=0.5→ pressure=0.405 > resist=0.37  → WAKE ✓

        Переход: sleeping/resting → idle (через SceneChange pipeline)
        Побочный эффект: routine["current"] = "" (нет активности)

        Returns:
            Список SceneChange если NPC пробуждён, [] если нет.
        """
        _routine = npc.get("routine", {})
        _current = _routine.get("current", "")

        # Gate применяется только к спящим NPC
        if "sleeping" not in _current and "resting" not in _current:
            return []

        # Когнитивный паралич (initiative_suppression > 0.7) замораживает ВСЁ,
        # включая пробуждение. NPC не может действовать — не может и проснуться.
        _kernel = npc.get("perceptual_kernel")
        _init_sup = (
            _kernel.get("initiative_suppression", 0.0)
            if isinstance(_kernel, dict)
            else getattr(_kernel, "initiative_suppression", 0.0)
            if _kernel
            else 0.0
        )
        if _init_sup > 0.7:
            return []

        # Attention Capture (recent_directive.interrupts_routine=True) замораживает
        # поведенческие переходы. Arousal Gate не должен перекрывать когнитивный захват.
        _rd = (
            _kernel.get("recent_directive")
            if isinstance(_kernel, dict)
            else getattr(_kernel, "recent_directive", None)  # noqa: ENIGMA001, ENIGMA002
            if _kernel
            else None
        )
        if _rd and isinstance(_rd, dict) and _rd.get("interrupts_routine"):
            return []

        # ── Wake pressure ──────────────────────────────────────────────
        _threat = 0.0
        _directive_salience = 0.0
        if isinstance(_kernel, dict):
            _threat = _kernel.get("threat_gradient", 0.0)
            # Приказ от игрока — сильный сигнал пробуждения (но НЕ если interrupts_routine=True —
            # это уже обработано guard'ом выше)
            _directive_salience = 0.8 if _rd else 0.0
        elif _kernel:
            _threat = getattr(_kernel, "threat_gradient", 0.0)
            _directive_salience = 0.8 if _rd else 0.0

        _body = npc.get("body_state", {})
        if isinstance(_body, dict):
            # MSOC: pain/fatigue хранятся в 0-100, нормализуем к 0-1 (ADR-094)
            _pain = float(_body.get("pain", 0.0)) / 100.0
            _fatigue = float(_body.get("fatigue", 0.0)) / 100.0
        else:
            _pain = 0.0
            _fatigue = 0.0

        # BUG-SLEEP-008 FIX: Читаем acoustic_stimulus из npc (если инжектирован оркестратором).
        # По умолчанию 0.0, если событий громкого звука (крик, взрыв) поблизости нет.
        _acoustic = npc.get("acoustic_stimulus", 0.0)

        wake_pressure = _threat * 0.35 + _pain * 0.25 + _directive_salience * 0.3 + _acoustic * 0.1

        # ── Sleep resistance ───────────────────────────────────────────
        # SLEEP_FIX #6b: depth вычисляется из _sleep_start_tick, который
        # теперь записывается в update_routine (см. SLEEP_FIX #6a).
        # 20 тиков до полного depth (1.0). До этого NPC спит «поверхностно»
        # и легко пробуждается.
        _sleep_start = _routine.get("_sleep_start_tick", tick)
        _depth = min(1.0, max(0.0, (tick - _sleep_start) / 20.0))
        sleep_resistance = _fatigue * 0.4 + 0.05 + _depth * 0.1

        if wake_pressure > sleep_resistance:
            npc_id = npc.get("id", "unknown")
            logger.info(
                f"[AROUSAL_GATE] {npc_id}: WAKE — "
                f"pressure={wake_pressure:.3f} > resistance={sleep_resistance:.3f} "
                f"(threat={_threat:.2f}, pain={_pain:.2f}, directive={_directive_salience:.2f})"
            )

            # Transition: sleeping/resting → нет активности
            # НЕ вводим "awake" как состояние мира (ADR-O-142A constraint)
            _routine["current"] = ""
            # BUG-SLEEP-004 FIX: Сбрасываем _sleep_start_tick при пробуждении,
            # чтобы при следующем засыпании depth считался с нуля.
            _routine.pop("_sleep_start_tick", None)

            changes = [
                SceneChange(
                    type=ChangeType.NPC_POSITION,
                    target=npc_id,
                    field="activity",
                    value="",
                    cause="arousal_gate",
                    tick=tick,
                ),
                SceneChange(
                    type=ChangeType.NPC_POSITION,
                    target=npc_id,
                    field="visible",
                    value=True,
                    cause="arousal_gate",
                    tick=tick,
                ),
            ]

            return changes

        return []

    @staticmethod
    def _compute_viability_mask(npc: Dict[str, Any]) -> set[IntentDomain]:
        """ДОЛГ 4.3: Viability Projection — какие домены действий допустимы для NPC.

        Viability — не предпочтение, а физика возможностей.
        SURVIVAL давление (threat_gradient > 0.3) исключает ROUTINE из пространства генерации.
        NPC не может «выбрать» работу при угрозе — это не вопрос priority, а вопрос существования.

        Источник: PerceptualKernel (персистентен между тиками, доступен в Phase 0).
        НЕ использует DRF claims — viability локальна, claims для кросс-NPC давления.

        Returns:
            Множество ДОПУСТИМЫХ доменов. Отсутствие домена = действие невозможно.
        """
        _kernel = npc.get("perceptual_kernel")
        _threat = 0.0
        _init_sup = 0.0
        if isinstance(_kernel, dict):
            _threat = _kernel.get("threat_gradient", 0.0)
            _init_sup = _kernel.get("initiative_suppression", 0.0)
        elif _kernel:
            _threat = getattr(_kernel, "threat_gradient", 0.0)
            _init_sup = getattr(_kernel, "initiative_suppression", 0.0)

        _viable: set[IntentDomain] = {
            IntentDomain.SURVIVAL,
            IntentDomain.SOCIAL,
            IntentDomain.ROUTINE,
            IntentDomain.EXPLORATION,
        }

        # ADR-O-209: Trait-driven viability modulation.
        # Traumatized NPC входит в SURVIVAL режим при более низкой угрозе.
        _identity = npc.get("identity") or {}
        _active_traits = (
            _identity.active_traits if hasattr(_identity, "active_traits") else _identity.get("active_traits", {})
        )
        _trauma_mod = _active_traits.get("traumatized", 0.0) * 0.25  # Макс эффект: снижение порога с 0.3 до 0.05
        _survival_threshold = 0.3 - _trauma_mod

        # SURVIVAL ⟂ ROUTINE: угроза сжимает пространство — рутина невозможна
        if _threat > _survival_threshold:
            _viable.discard(IntentDomain.ROUTINE)

        # Паралич воли: подавление инициативы сжимает всё до SURVIVAL
        if _init_sup > 0.7:
            _viable.discard(IntentDomain.ROUTINE)
            _viable.discard(IntentDomain.EXPLORATION)
            _viable.discard(IntentDomain.SOCIAL)

        return _viable

    def _simulate_minor(
        self,
        npc: Dict[str, Any],
        current_time: str,
        tick: int,
        scene_state: Optional[Dict[str, Any]] = None,
        rng: Optional[KernelRNG] = None,
    ) -> tuple[list[SceneChange], list["MacroMovementGoal"]]:
        """
        Симуляция Minor NPC раз в MINOR_TICK_INTERVAL тиков.
        Только расписание + случайные события (без полного стресс-расчёта).
        ADR-049: Возвращает list["MacroMovementGoal"] вместо прямого исполнения.
        ДОЛГ 4.3: Viability Pre-Generation Gate — ROUTINE не генерируется при SURVIVAL давлении.
        """
        # S188 ARCH-SLEEP: Arousal Gate перенесён в SleepLifecycleService (Phase 0.6).
        # Оставление вызова здесь нарушает ADR-O-353 (двойное срабатывание пробуждения).

        _viable = self._compute_viability_mask(npc)
        changes: list[SceneChange] = []
        intents: list["MacroMovementGoal"] = []

        if IntentDomain.ROUTINE in _viable:
            routine_changes, routine_intent = self.update_routine(npc, current_time, tick, scene_state=scene_state)
            changes.extend(routine_changes)
            if routine_intent:
                routine_intent.domain = IntentDomain.ROUTINE
                intents.append(routine_intent)

        if IntentDomain.EXPLORATION in _viable:
            if rng is None:
                raise ValueError("KERNEL-ISOLATION: check_random_events требует rng (replay determinism)")
            event_changes, event_intent = self.check_random_events(npc, tick, rng=rng)
            changes.extend(event_changes)
            if event_intent:
                event_intent.domain = IntentDomain.EXPLORATION
                intents.append(event_intent)

        return changes, intents

    # ─────────────────────────────────────────────────────────────────────────
    # update_routine — обновление по расписанию
    # ─────────────────────────────────────────────────────────────────────────

    def update_routine(
        self,
        npc: Dict[str, Any],
        current_time: str,
        tick: int = 0,
        scene_state: Optional[Dict[str, Any]] = None,
    ) -> tuple[list[SceneChange], Optional["MacroMovementGoal"]]:
        """
        Обновляет позицию NPC согласно расписанию и текущему времени.

        Алгоритм:
          1. Определяет текущую активность из routine.schedule
          2. Сравнивает с предыдущей (routine.current)
          3. Если изменилась → обновляет npc dict и генерирует SceneChange

        SceneChange:
          - NPC_POSITION.location  — если NPC перешёл в другую локацию
          - NPC_POSITION.position  — позиция внутри сцены
          - NPC_POSITION.activity  — текущая деятельность

        Возвращает пустой список если активность не изменилась.
        """
        npc_id = npc.get("id", "unknown")
        # S-КАУЗ FIX-3: у аватара нет расписаний — любая schedule/relocation
        # цель для него ошибка (ТЗ FIX-3 п.3). Позиция аватара — только ввод.
        if npc_id == "player":
            return [], None
        _routine = npc.get("routine") or {}
        logger.debug(f"[DIAG_ROUTINE] npc={npc_id} routine={_routine}")
        schedule = _routine.get("schedule", {})

        # ADR-123: Мёртвые NPC не обновляют расписание. Зомби-NPC запрещены.
        if npc.get("body_state", {}).get("life_status") == "DEAD":
            return [], None

        if not schedule:
            return [], None

        # ADR-052: Cognitive Override Guard. Расписание игнорируется при параличе воли.
        # NPC не идет спать или на работу, если инициатива подавлена давлением (initiative_suppression > 0.7).
        _kernel = npc.get("perceptual_kernel")
        _recent_dir = (
            _kernel.get("recent_directive")
            if isinstance(_kernel, dict)
            else getattr(_kernel, "recent_directive", None)  # noqa: ENIGMA001, ENIGMA002
            if _kernel
            else None
        )
        if _recent_dir and _recent_dir.get("interrupts_routine"):
            logger.debug(
                f"[LIFE_ENGINE] {npc_id}: Schedule bypassed due to Attention Capture from {_recent_dir.get('source')}"
            )
            # GAP9 FIX: Не сжигаем директиву мгновенно! Иначе на следующем тике LifeEngine снова уложит NPC спать,
            # перезаписав реактивный транзит (reactive:approach). Сон прерывается до снижения угрозы.
            return [], None

        # ADR-081: Physical Urgency Wake. Угроза пробуждает NPC из сна.
        # Скалярная оценка: если угроза рядом и велика — расписание ломается.
        _threat = (
            _kernel.get("threat_gradient", 0.0)
            if isinstance(_kernel, dict)
            else getattr(_kernel, "threat_gradient", 0.0)
            if _kernel
            else 0.0
        )
        if _threat > 0.7:
            logger.debug(f"[LIFE_ENGINE] {npc_id}: Schedule bypassed due to proximate physical threat ({_threat:.2f})")
            return [], None

        # S139: Interruptibility Contract. Если NPC в активном транзите,
        # расписание может его прервать, ТОЛЬКО если это не боевой/критический транзит.
        if scene_state:
            _active_travs = scene_state.get("active_traversals", {})
            _my_trav = _active_travs.get(npc_id)
            if _my_trav and _my_trav.get("status") == "MOVING":
                _trav_reason = _my_trav.get("reason", "")
                # Non-interruptible: flee, combat, reactive threats.
                # K25a: симметрия FIX-8 — proactive-транзиты (2-3 тика)
                # тоже не рвутся расписанием; очередь доиграется после.
                if "flee" in _trav_reason or "combat" in _trav_reason or "proactive_" in _trav_reason:
                    logger.debug(
                        f"[LIFE_ENGINE] {npc_id}: Schedule bypassed — non-interruptible traversal ({_trav_reason})"
                    )
                    return [], None
                # Social traversals (approach, seek_ally) are interruptible by schedule.
                # BUG-SPATIAL-037 FIX: Транзиты расписания не должны прерывать сами себя!
                if "schedule:" in _trav_reason:
                    return [], None

        new_activity = self._get_current_activity(schedule, current_time)
        if not new_activity:
            return [], None

        # SLEEP-SLICE (вердикт Мастера, vertical slice): после
        # физиологического onset (sleep_onset_tick is not None) сон
        # владеет NPC до wake-threshold Phase 0.6. Schedule/need-контуры
        # НЕ перезаписывают routine.current спящего — иначе S2B6-B
        # withdrawal убивает физиологию на следующем тике («спал пару
        # тиков и вышел»). Лейбл — проекция факта, не authority.
        if (npc.get("body_state") or {}).get("sleep_onset_tick") is not None:
            return [], None

        # Bridge 6: LifeProject → schedule mutation
        # ADR-O-317: В состоянии LOST или SEARCHING NPC игнорирует расписание (кризис идентичности).
        _psyche = npc.get("psyche", {})
        _life_project_state = _psyche.get("life_project_state", "ACTIVE")
        if _life_project_state in ("LOST", "SEARCHING"):
            logger.debug(f"[LIFE_ENGINE] {npc_id}: Schedule bypassed due to LifeProject crisis ({_life_project_state})")
            return [], None

        # Bridge 6: Если жизненный проект сменился на кризисный (isolation, hermit, revenge),
        # NPC не ходит на работу, даже если FSM вернулся в ACTIVE. Fallback to resting.
        _life_project = _psyche.get("life_project", npc.get("core_orientation", "survival"))
        if _life_project in ("isolation", "hermit", "revenge", "survival") and new_activity == "working":
            new_activity = "resting"

        # SP-4C-C1 (Model C, вердикт Мастера): организм определяет физическую
        # невозможность, сознание выбирает из остального. Режим НЕ запрещает
        # активность и не удаляет домен ROUTINE: тяжёлая работа деградирует
        # до limited/risky, лёгкая остаётся available. Вердикт — производное
        # (survival_mode.activity_verdict); генерация продолжается, а выбор
        # рискованного поднимает РЕАЛЬНУЮ стоимость через риск-надбавку
        # BodyEngine (risk_premium в снапшоте — tick_utils.build_npc_snapshots).
        _c_verdict = activity_verdict(npc.get("body_state") or {}, new_activity)
        if _c_verdict != "available":
            logger.info(
                f"[VIABILITY] npc={npc_id}: activity '{new_activity}' → {_c_verdict} "
                f"(генерация продолжается — Model C; стоимость через риск-надбавку BodyEngine)"
            )

        # SP-4C-C1.2: физическая невозможность — ТОЛЬКО из фактов тела
        # (vital_state.is_capable: шок ≥0.7, структурная потеря обеих рук);
        # режим невозможность не создаёт. Воля не ломает физику — но
        # инвариант «невозможна тяжёлая ≠ невозможна лёгкая» держим
        # деградацией к лёгкой активности (прецедент life_project fallback),
        # не пустотой: NPC не остаётся без legal-действия.
        if physical_impossible_from_body(npc.get("body_state") or {}, new_activity):
            logger.warning(
                f"[VIABILITY] npc={npc_id}: activity '{new_activity}' физически невозможна "
                f"(факты тела, не режим) → fallback 'resting'"
            )
            new_activity = "resting"

        prev_activity = npc.get("routine", {}).get("current", "")

        # S89: Диагностика Schedule Freeze — отслеживание переходов активности
        if new_activity != prev_activity:
            logger.info(f"[SCHED_TRACE] npc={npc_id} prev={prev_activity!r} new={new_activity!r} CHANGE")

        if new_activity == prev_activity:
            logger.debug(f"[DIAG_S140] {npc_id}: new={new_activity} == prev={prev_activity}")
            # S140: Spatial Verification. Если активность не сменилась, но NPC не на месте —
            # продолжаем генерировать MacroMovementGoal, пока он не дойдёт.
            _resolved = self._resolve_position(npc, new_activity)
            if not _resolved:
                logger.debug(f"[DIAG_S140] {npc_id}: _resolve_position returned None (1)")
                return [], None

            _exp_loc, _exp_pos, _exp_display = _resolved
            _cur_loc = npc.get("location_id", npc.get("location", ""))
            _cur_pos = npc.get("position", "")

            # Нормализуем для сравнения
            _norm_exp_pos = _exp_pos if ":" in _exp_pos else f"{_exp_loc}:{_exp_pos}"
            _norm_cur_pos = _cur_pos if ":" in _cur_pos else f"{_cur_loc}:{_cur_pos}"
            logger.debug(f"[DIAG_S140] {npc_id}: exp_pos={_norm_exp_pos} cur_pos={_norm_cur_pos}")

            if _norm_exp_pos == _norm_cur_pos:
                logger.debug(f"[LIFE_ENGINE] {npc_id}: already at {_exp_pos} for {new_activity}.")
                # ACTIVITY-TRUTH (гейт G2, heal): NPC стоит на месте слота, а
                # ярлык сцены потерян/устарел (сброшенный батч, прерванный
                # транзит, reload) — проектируем ярлык из ФАКТА позиции.
                # Идемпотентно: пишем только при расхождении — шум нулевой.
                _heal = self._label_projection_change(scene_state, npc_id, _exp_display or new_activity, tick)
                return ([_heal], None) if _heal is not None else ([], None)

        # GAP9 FIX: Реалистичное Пробуждение. Если NPC напуган — он не может уснуть.
        # FIX-C (анти-лайвлок): стресс-часть гейта снята (было: `or _stress > 50`).
        # Лайвлок доказан (probe3c_v2/probe4b): стресс >50 → сон заблокирован, а
        # единственный сток стресса — сам сон (STRESS_RECOVERY_SLEEPING=15.0/тик,
        # sleep_lifecycle_service._apply_sleep_recovery) → вечный SLEEP BYPASSED.
        # Сон сам лечит стресс.
        if is_sleeping(new_activity):
            _threat = (
                _kernel.get("threat_gradient", 0.0)
                if isinstance(_kernel, dict)
                else getattr(_kernel, "threat_gradient", 0.0)
                if _kernel
                else 0.0
            )
            _stress = npc.get("psyche", {}).get("stress", 0.0)  # V8-PSY-10 FIX
            logger.debug(f"[DIAG_GAP9] {npc_id}: threat={_threat:.2f} stress={_stress:.2f}")
            if _threat > 0.3:
                logger.debug(f"[DIAG_GAP9] {npc_id}: SLEEP BYPASSED!")
                logger.debug(f"[LIFE_ENGINE] {npc_id}: Sleep bypassed — threat={_threat:.2f}, stress={_stress}")
                # SLEEP-SLICE (вердикт Мастера): лейбл = проекция факта.
                # Сон заблокирован (threat) → «спит» писать нельзя — лейбл
                # будет лгать физиологии. DecisionHub-подавление и recovery
                # остаются на существующих контурах (threat-driven домены,
                # body_engine) — без лжелейбла.
                return [], None

        resolved = self._resolve_position(npc, new_activity)
        if resolved is None:
            # ADR-S85.1: не удалось резолвить позицию — пропускаем movement intent,
            # NPC остаётся на месте. Лог уже записан в _resolve_position.
            return [], None
        new_location, new_position, activity_display = resolved

        # FIX-SCENE (atomicity, bsf-forensic): activity/visible пишутся ТОЛЬКО
        # когда NPC фактически в целевой локации. Расписание, указывающее в
        # чужую локацию, обслуживает relocation-канал (RELOCATE → ходьба →
        # дверь → dwell → S186). Прямая запись в чужую сцену рождала
        # torn-state и WORLD_VANISH (thief_shadow, tick 30→33).
        _actual_loc = npc.get("location_id") or npc.get("location", "")
        if new_location and _actual_loc and new_location != _actual_loc:
            # SPATIAL-KNOWLEDGE-01 P2: cross-loc schedule ≠ «ничего не делать» —
            # это relocation через МАКРО-канал: MacroMovementGoal к boundary
            # (ходьба до двери, dwell, S186), затем на следующем такте
            # активность применится уже на месте. Никаких activity/visible
            # в чужую сцену.
            logger.info(
                f"[LIFE_ENGINE] {npc_id}: schedule '{new_activity}' требует {new_location}, "
                f"NPC физически в {_actual_loc} → cross-loc relocation intent"
            )
            _target_node = new_position if new_position else f"{new_location}:entrance"
            # SHADOW-RELOCATION (мандат, RCB-forensic): домен SURVIVAL —
            # ходьба до двери (2-3 тика) не прерывается потребностями
            # (L5: needs 0.8 > routine 0.6 рвали путь на полдороге).
            # reason несёт schedule-семантику для арбитра/CROSS_LOC_INTERCEPT.
            intent = MacroMovementGoal(
                actor_id=npc_id,
                from_node_id=npc.get("position", "") or f"{_actual_loc}:{npc.get('current_node', 'entrance')}",
                target_node_id=_target_node,
                target_local_xy=None,
                location_id=new_location,
                reason=f"schedule:{new_activity}+relocation",
                domain=IntentDomain.SURVIVAL,
                # SPATIAL-KNOWLEDGE: relocation должен ВЫИГРЫВАть внутренний
                # winner-выбор LifeEngine (было p=0.5 — проигрывал needs/other
                # intent'ам того же актора, RCB: winner=p=0.5) и доводить NPC
                # до двери за 2-3 тика.
                priority=0.9,
                # MOVEMENT-V2: semantic destination_immutable по I-MV2.
                final_location_id=new_location,
                final_node_id=new_position,
            )
            return [], intent

        # BUG-DRIFT-010 FIX: Нормализуем target_node_id, добавляя префикс локации.
        # Без этого movement_engine в исходной локации не может однозначно определить target_loc
        # и гоняет NPC по boundary-узлам бесконечно ("батут" S186_TRANSFER).
        if new_position and ":" not in new_position and new_location:
            new_position = f"{new_location}:{new_position}"

        prev_location = npc.get("location", new_location)
        # ACTIVITY-TRUTH (гейт G2): ярлык = проекция ФАКТА (вердикт
        # SLEEP-SLICE, обобщённый на ВСЕ активности). Дальше ветвление:
        #   — NPC уже на целевом узле → ярлык = display (факт);
        #   — NPCу идти → ярлык гаснет (""), восстановится heal-проекцией
        #     no-op/S140-веткой по факту прибытия. До фикса здесь лежал
        #     безусловный activity=display: окно Ё рассказывало про «ест»/
        #     «спит» в момент решения, пока модель ещё шла — расхождение,
        #     видимое игроком (фальш-репорт s. repro_obs_window).
        _base_label_value: str = ""
        _norm_helper_loc = new_location or npc.get("location", "")
        _norm_helper_new = new_position if ":" in new_position else f"{_norm_helper_loc}:{new_position}"
        _norm_helper_cur = (
            npc.get("position", "")
            if ":" in npc.get("position", "")
            else f"{_norm_helper_loc}:{npc.get('position', '')}"
        )
        _at_target_now = _norm_helper_new == _norm_helper_cur
        if _at_target_now:
            # ФАКТ: NPC уже на месте слота — ярлык = display.
            _base_label_value = activity_display or new_activity
        # else: ярлык гаснет ("") — тело в пути; восстановится heal-проекцией
        # по факту прибытия (no-op-guard/S140 ниже) или SSM-гейтом G1.
        _label_change = self._label_projection_change(scene_state, npc_id, _base_label_value, tick)
        changes: list[SceneChange] = []
        if _label_change is not None:
            changes.append(_label_change)

        # VISIBILITY CONTRACT (обновлён): расписание НЕ скрывает модель NPC.
        # Скрытие — только ФАКТ сна (Фаза 0.6, SleepLifecycleService:
        # onset → visible=False, wake → visible=True).
        # Почему не здесь: этот блок срабатывает в момент ВЫХОДА к кровати,
        # а не прибытия, и раньше полагался на resolve_affordance(owner=...) —
        # тег owner отсутствует у всех кроватей, поэтому NPC не скрывался вовсе.
        # Для активностей, не относящихся ко сну, видимость восстанавливается
        # сразу (прежнее поведение без изменений).
        if not is_sleeping(new_activity):
            changes.append(
                SceneChange(
                    type=ChangeType.NPC_POSITION,
                    target=npc_id,
                    field="visible",
                    value=True,
                    cause="life_engine_schedule",
                    tick=tick,
                )
            )

        # ADR-049: Запрещена генерация SceneChange для смены location.
        # Смена локации — физический процесс, реализуемый через MovementIntent → TraversalState.
        # if new_location != prev_location:
        #     changes.append(SceneChange(
        #         type=ChangeType.NPC_POSITION,
        #         target=npc_id,
        #         field="location",
        #         value=new_location,
        #         cause="life_engine_schedule",
        #         tick=tick,
        #     ))
        #     logger.info(
        #         f"[LIFE_ENGINE] {npc_id}: {prev_location} → {new_location} "
        #         f"(активность: {prev_activity} → {new_activity})"
        #     )

        # SHI-FIX: No-op guard. Если NPC уже на целевом узле — не генерируем MovementIntent.
        # Нормализуем ID узла, чтобы избежать mismatch (bar_area vs tavern_silver_wolf:bar_area).
        _loc = new_location or prev_location
        _norm_new_pos = new_position if ":" in new_position else f"{_loc}:{new_position}"
        _norm_curr_pos = (
            npc.get("position", "") if ":" in npc.get("position", "") else f"{_loc}:{npc.get('position', '')}"
        )
        if _norm_new_pos == _norm_curr_pos:
            logger.debug(f"[LIFE_ENGINE] {npc_id}: no-op movement (уже на {new_position}).")
            # SLEEP-SLICE: прибытие на место sleep-активности — ставим
            # отложенный лейбл (проекция факта позиции). Resolver Phase 0.6
            # на этом же тике увидит sleep-intent + bed_ok + settled → onset.
            if is_sleeping(new_activity):
                routine = npc.setdefault("routine", {})
                if routine.get("current") != new_activity:
                    routine["current"] = new_activity
                    routine["mood"] = self._mood_for_activity(new_activity)
                    routine["interrupted"] = False
                    routine["_sleep_start_tick"] = tick
                    logger.info(f"[SLEEP_SLICE] {npc_id}: arrival on BED-node {new_position} — sleep label projected")
            return changes, None

        # ── MovementIntent для MovementEngine (Слой 2) ────────────────────
        from app.domain.movement import PRIORITY_SCHEDULE

        # ADR-0010: movement_mode удалён. Макро-перемещение — Semantic Relocation.
        intent = MacroMovementGoal(
            actor_id=npc_id,
            target_node_id=new_position,
            from_node_id=npc.get("position", ""),
            location_id=new_location,
            reason=f"schedule:{new_activity}",
            domain=IntentDomain.ROUTINE,  # ДОЛГ 4.3: Расписание = рутина
            priority=PRIORITY_SCHEDULE,
        )

        # ── Обновляем NPC dict в памяти ────────────────────────────────────
        routine = npc.setdefault("routine", {})
        # SLEEP-SLICE (вердикт Мастера, Разрыв №0): лейбл = проекция факта.
        # Sleep-лейбл НЕ ставится до прибытия на BED-узел: NPC «едет спать»,
        # а не «спит». По прибытии no-op-guard выше вернёт сюда на следующем
        # тике — и лейбл встанет уже на факте (ACTIVITY-TRUTH G2 обобщил это
        # на все активности: ярлык гаснет в пути, возвращается по факту).
        _sleep_label_pending = is_sleeping(new_activity) and _norm_new_pos != _norm_curr_pos
        if _sleep_label_pending:
            # SLEEP-SLICE (ownership proof шторма): пустой routine.current
            # делал prev='' каждый тик → SCHED_TRACE-шторм + random-events
            # на «спящем» (sleep-исключение :2342 не срабатывал на пустоте).
            # «going_to_sleep» — фактический статус в пути к BED: не
            # is_sleeping (resolver не увидит intent до arrival — гейты
            # no_intent/travelling дублируют), не пустота (идемпотентность
            # schedule сохранена: prev='going_to_sleep' == new → no CHANGE).
            routine["current"] = "going_to_sleep"
            routine["mood"] = self._mood_for_activity(new_activity)
            if "interrupted" not in routine:
                routine["interrupted"] = False
            routine.pop("_sleep_start_tick", None)
        else:
            routine["current"] = new_activity
            routine["mood"] = self._mood_for_activity(new_activity)
            if "interrupted" not in routine:
                routine["interrupted"] = False
            # SLEEP_FIX #6a: записываем _sleep_start_tick для расчёта depth сна
            # в _arousal_gate. Без этого depth всегда 0.0 (TODO автора кода).
            if new_activity == "sleeping":
                routine["_sleep_start_tick"] = tick
            else:
                routine.pop("_sleep_start_tick", None)
        # ADR-049: Запрещена прямая мутация пространства из расписания.
        # NPC принял решение сменить активность (когнитивный слой),
        # но физическое перемещение к новой локации — задача MovementEngine.
        # npc["location"] = new_location
        # npc["position"] = new_position

        logger.debug(f"[LIFE_ENGINE] {npc_id}: активность {prev_activity!r} → {new_activity!r} в {current_time}")
        return changes, intent

    def _label_projection_change(
        self,
        scene_state: Optional[Dict[str, Any]],
        npc_id: str,
        desired_label: str,
        tick: int,
    ) -> Optional[SceneChange]:
        """ACTIVITY-TRUTH (гейт G2): SceneChange ярлыка деятельности ТОЛЬКО
        при расхождении с фактом сцены. Идемпотентен — не плодит шум.

        Контракт: ярлык = проекция ФАКТА (вердикт SLEEP-SLICE, обобщённый
        на все активности). desired_label="" — гашение (тело в пути или
        факт недостижим); desired_label=display — проекция по прибытии.
        scene_state=None (легаси-вызов без сцены) → консервативный
        fallback старого поведения: пишем ярлык без проверки.
        """
        if scene_state is None:
            # Легаси-путь без сцены: сохраняем прежнюю семантику записи,
            # но значение — уже честное (пустое в пути, display на месте).
            return SceneChange(
                type=ChangeType.NPC_POSITION,
                target=npc_id,
                field="activity",
                value=desired_label,
                cause="life_engine_schedule",
                tick=tick,
            )
        _scene_label = (
            ((scene_state.get("npc_positions", {}).get(npc_id, {}) or {}).get("activity", ""))
            if isinstance(scene_state.get("npc_positions"), dict)
            else ""
        )
        if _scene_label == desired_label:
            return None  # факт и ярлык совпадают — шум не нужен
        return SceneChange(
            type=ChangeType.NPC_POSITION,
            target=npc_id,
            field="activity",
            value=desired_label,
            cause="life_engine_schedule",
            tick=tick,
        )

    def get_scheduled_activity(self, npc: Dict[str, Any], scene_state: Optional[Dict[str, Any]] = None) -> str:
        """SLEEP Шаг 9а-2: публичный контракт расписания для Фазы 0.6 (ТЗ :756-760).

        Обёртка routine.schedule + _parse_game_time + _get_current_activity
        с голод-сдвигом часов (вердикт Мастера, немонотонная формула):
        сытость (часы -45 мин) и чрезмерный голод (-90) будят ПОЗЖЕ конца
        сонного интервала, умеренный (+30) и сильный (+60) голод — РАНЬШЕ,
        голод >= 0.98 — немедленно (гвард «вечной спячки», +721 мин).
        Часы сдвигаются только пока расписание держит спящего: конец
        интервала вычисляет само расписание, чужие интервалы не задеваются.
        """
        _routine = npc.get("routine", {})
        _schedule: Dict[str, Any] = _routine.get("schedule", {}) if isinstance(_routine, dict) else {}
        if not _schedule:
            return ""
        _current_time = _parse_game_time(scene_state)
        _label = self._get_current_activity(_schedule, _current_time)
        if _label != "sleeping":
            return _label

        _hunger = float((npc.get("needs") or {}).get("hunger", 0.0))
        if _hunger >= 0.98:
            _shift = 721
        elif _hunger > 0.80:
            _shift = -90
        elif _hunger >= 0.55:
            _shift = 60
        elif _hunger >= 0.25:
            _shift = 30
        else:
            _shift = -45
        return self._get_current_activity(_schedule, self._shift_game_time(_current_time, _shift))

    @staticmethod
    def _shift_game_time(current_time: str, shift_minutes: int) -> str:
        """Сдвиг игровых часов на N минут с суточным заворотом ("HH:MM")."""
        _minutes = (_time_to_minutes(current_time) + shift_minutes) % 1440
        return f"{_minutes // 60:02d}:{_minutes % 60:02d}"

    def _get_current_activity(self, schedule: Dict[str, Any], current_time: str) -> str:
        """
        Определяет текущую активность NPC по расписанию и времени.
        Возвращает строку активности или '' если ничего не совпало.

        schedule: {"06:00-22:00": "working", "22:00-06:00": "sleeping"}
        """
        current_minutes = _time_to_minutes(current_time)
        return next(
            (activity for time_range, activity in schedule.items() if _in_time_range(time_range, current_minutes)),
            "",
        )

    def _resolve_position(
        self,
        npc: Dict[str, Any],
        activity: str,
    ) -> Optional[tuple[str, str, str]]:
        """Возвращает (location_id, position_in_scene, activity_display) или None.

        ADR-S85.1: позиция NPC резолвится ТОЛЬКО через:
          1. npc.activity_map[activity] (data-driven, приоритет)
          2. SpatialService.resolve_node(role, origin_zone) (семантический биндинг)
          3. SpatialService.resolve_node(NodeRole.DEFAULT, origin_zone) (последний шанс)
          4. Текущая позиция NPC (no-op fallback — остаться на месте)

        Хардкод "common_area" удалён (BUG-3: NODE_NOT_FOUND, нарушение §13).
        Если ни один источник не дал позицию — возвращается None,
        вызывающий код обрабатывает как no-op movement (без intent).
        """
        npc_map: Dict[str, Any] = npc.get("activity_map", {})

        # SPATIAL-KNOWLEDGE-01 P2 (восстановление приоритета-1, ADR-S85.1):
        # data-driven запись activity_map[activity] = {location, position,
        # display} — ЕДИНСТВЕННЫЙ источник cross-loc привязки активности
        # (sleeping→city_gate, guarding_gate→city_gate). Без неё role-резолв
        # зажимает NPC в текущей локации → relocation недостижим.
        if activity in npc_map:
            entry = npc_map[activity]
            _loc = entry.get("location") or ""
            _pos = entry.get("position") or ""
            if _loc and _pos:
                return (_loc, _pos, entry.get("display") or activity)

        # 1. Точное совпадение в activity_map (data-driven)

        if activity in npc_map:
            entry = npc_map[activity]
            return (entry["location"], entry["position"], entry["display"])

        # 2. S85: Semantic Spatial Binding — резолв через SpatialService по роли
        if self._spatial_service:
            from app.models.spatial_contracts import NodeRole

            _ACTIVITY_TO_ROLE_MAP = {
                # Питьё/еда — социальные точки
                "drinking": NodeRole.BAR,
                "eating": NodeRole.TABLE,
                # Рабочие точки (конкретные)
                "serving_tables": NodeRole.SERVING_STATION,
                "cleaning_tables": NodeRole.TABLE,
                "guarding_gate": NodeRole.GUARD_POST,
                "observing": NodeRole.DARK_CORNER,
                "innkeeping": NodeRole.INN_DESK,
                # Базовые
                "sleeping": NodeRole.BED,
                "resting": NodeRole.BED,
                "working": NodeRole.WORKBENCH,
                "idle": NodeRole.DEFAULT,
                "active": NodeRole.TABLE,
                "planning": NodeRole.TABLE,
                "socializing": NodeRole.BAR,
                "haggling": NodeRole.MARKET,
            }
            role = _ACTIVITY_TO_ROLE_MAP.get(activity)
            if role:
                # ADR-O-326: Ищем персональное рабочее место NPC по тегу
                _npc_id = npc.get("id", "")
                _workplace_tag = f"workplace:{_npc_id}"

                # ADR-O-330: Affordance Compatibility Adapter для сна
                _npc_xy = npc.get("local_position", {})
                _origin_xy = (_npc_xy.get("x", 0.0), _npc_xy.get("y", 0.0))
                if role == NodeRole.BED and hasattr(self._spatial_service, "resolve_affordance"):
                    ref = self._spatial_service.resolve_affordance(
                        affordance_type="sleep",
                        origin_xy=_origin_xy,
                        origin_zone=npc.get("location_id"),
                        owner=npc.get("id"),
                    )
                else:
                    ref = self._spatial_service.resolve_node(
                        role=role,
                        origin_zone=npc.get("location_id"),
                        filters=[_workplace_tag] if _workplace_tag else None,  # noqa: ENIGMA001
                    )
                # Fallback: Если персонального места нет, ищем любое по роли
                if not ref:
                    ref = self._spatial_service.resolve_node(role=role, origin_zone=npc.get("location_id"))
                if ref:
                    return (ref.zone_id, ref.node_id, activity)

            # 3. Fallback: NodeRole.DEFAULT в текущей локации NPC
            #    Паттерн уже используется в life_engine (см. _NEED_ROLE_MAP).
            origin_zone = npc.get("location_id")
            if origin_zone:
                default_ref = self._spatial_service.resolve_node(
                    role=NodeRole.DEFAULT,
                    origin_zone=origin_zone,
                )
                if default_ref:
                    logger.debug(
                        f"[LIFE_ENGINE][DEFAULT_NODE] npc={npc.get('id')} "
                        f"activity={activity!r} -> default node {default_ref.node_id} "
                        f"in zone={origin_zone}"
                    )
                    return (default_ref.zone_id, default_ref.node_id, activity)

        # 4. Last-resort: NPC остаётся на текущей позиции (no-op movement)
        #    НЕ выдумываем node_id — это и есть фикс ADR-S85.1 + §13.
        current_location = npc.get("location_id")
        current_position = npc.get("position")

        # ADR-GUARD: position recovery must be deterministic
        # SpatialService is allowed ONLY if mapping table exists or confidence == 1.0
        if not current_position or not isinstance(current_position, str):
            _lp = npc.get("local_position", {})
            if isinstance(_lp, dict) and isinstance(_lp.get("x"), (int, float)) and self._spatial_service:
                origin_zone = current_location
                if origin_zone:
                    _ref = self._spatial_service.get_nearest(zone_id=origin_zone, origin_xy=(_lp["x"], _lp["y"]))
                    if _ref:
                        current_position = getattr(_ref, "node_id", str(_ref))
                        assert isinstance(current_position, str)
                        if current_position.startswith(f"{origin_zone}:"):
                            current_position = current_position.split(":")[-1]
                        if getattr(_ref, "confidence", 1.0) < 1.0:
                            logger.warning(
                                f"[POSITION_RECOVERY][LOW_CONFIDENCE] npc={npc.get('id')} "
                                f"node={current_position} confidence={getattr(_ref, 'confidence', None)}"  # noqa: ENIGMA002
                            )
                        else:
                            logger.info(
                                f"[LIFE_ENGINE][POSITION_RECOVERY] npc={npc.get('id')} recovered position={current_position} from local_position={_lp}"
                            )

        if current_location and current_position and isinstance(current_position, str):
            logger.warning(
                f"[LIFE_ENGINE][NO_RESOLVE] npc={npc.get('id')} activity={activity!r} "
                f"unresolved by activity_map/SpatialService; staying at "
                f"location={current_location} position={current_position}"
            )
            return (current_location, current_position, activity)

        # 5. Нет ни location, ни position — критическая аномалия данных
        logger.error(
            f"[LIFE_ENGINE][NO_POSITION] npc={npc.get('id')} has no location AND no position. "
            f"Activity={activity!r}. Data integrity bug — investigate npc_state. "
            f"Returning None; caller must skip movement intent."
        )
        return None

    @staticmethod
    def _mood_for_activity(activity: str) -> str:
        """Определяет настроение NPC по активности."""
        _mood_map = {
            "sleeping": "neutral",
            "resting": "neutral",
            "working": "focused",
            "on_duty": "alert",
            "eating": "content",
            "drinking": "relaxed",
            "haggling": "focused",
            "hiding": "tense",
        }
        return _mood_map.get(activity, "neutral")

    # ─────────────────────────────────────────────────────────────────────────
    # check_random_events — случайные события
    # ─────────────────────────────────────────────────────────────────────────

    def check_random_events(
        self,
        npc: Dict[str, Any],
        tick: int,
        rng: KernelRNG,
    ) -> tuple[list[SceneChange], Optional["MacroMovementGoal"]]:
        """
        С вероятностью RANDOM_EVENT_CHANCE (5%) генерирует случайное событие.
        Возвращает список SceneChange или пустой список.

        Спящие NPC не получают случайных событий.

        KERNEL-ISOLATION: rng must be provided for replay determinism.
        """
        npc_id = npc.get("id", "unknown")
        # ADR-O-449 Этап D-2: fail-loud (TIME-05) — rng и tick обязательны.
        # Фоллбэк KernelRNG удалён: забытый тик молча давал tick=0.
        activity = npc.get("routine", {}).get("current", "")

        if is_sleeping(activity):
            return [], None

        # ADR-052: Парализованный страхом NPC не инициирует случайные события
        _kernel = npc.get("perceptual_kernel")
        _init_sup = (
            _kernel.get("initiative_suppression", 0.0)
            if isinstance(_kernel, dict)
            else getattr(_kernel, "initiative_suppression", 0.0)
            if _kernel
            else 0.0
        )
        _recent_dir = (
            _kernel.get("recent_directive")
            if isinstance(_kernel, dict)
            else getattr(_kernel, "recent_directive", None)  # noqa: ENIGMA001, ENIGMA002
            if _kernel
            else None
        )
        if _init_sup > 0.7:
            return [], None

        # KERNEL-ISOLATION: deterministic RNG.
        if rng.random() > RANDOM_EVENT_CHANCE:
            return [], None

        events = self._make_random_events(npc, tick)
        event_id, changes, movement_intent = rng.choice(events)

        if event_id == "minor_argument":
            psyche = npc.setdefault("psyche", {})
            psyche["stress"] = min(100, psyche.get("stress", 0) + 10)

        logger.info(f"[LIFE_ENGINE] {npc_id}: случайное событие '{event_id}'")

        # ADR-049: LifeEngine не исполняет движение напрямую. Возвращаем Intent.
        # Если событие требует перемещения — намерение передается в оркестратор.

        return changes, movement_intent

    # ─────────────────────────────────────────────────────────────────────────
    # Stress recovery (без SceneChange — только данные NPC)
    # ─────────────────────────────────────────────────────────────────────────

    def recover_stress_tick(self, npc: Dict[str, Any]) -> None:
        """
        Восстанавливает стресс NPC за один тик.
        Спящие восстанавливаются быстрее.
        """
        activity = npc.get("routine", {}).get("current", "")
        _is_sleeping = is_sleeping(activity)

        psyche = npc.setdefault("psyche", {})
        current_stress = psyche.get("stress", 0)

        if current_stress <= 0:
            return

        recovery = STRESS_RECOVERY_SLEEPING if _is_sleeping else STRESS_RECOVERY_SAFE
        psyche["stress"] = max(0, current_stress - recovery)

        # BUG-SLEEP-002 FIX: Sleep restores fatigue 7x faster than waking rest.
        # Без этого сон бесполезен функционально — усталость убывает одинаково быстро и днём, и ночью.
        _fatigue_rate = 0.20 if _is_sleeping else 0.03
        _drives = npc.setdefault("drives_runtime", {})
        _curr_fatigue = _drives.get("fatigue", 0.0)
        if _curr_fatigue > 0:
            _drives["fatigue"] = max(0.0, _curr_fatigue - _fatigue_rate)


# ──────────────────────────────────────────────────────────────────────────────
# Глобальный синглтон
# ──────────────────────────────────────────────────────────────────────────────

_life_engine_instance: LifeEngine | None = None


def get_life_engine() -> LifeEngine:
    """
    Возвращает глобальный синглтон LifeEngine.
    Используется в orchestrator и world_scheduler.
    """
    global _life_engine_instance
    if _life_engine_instance is None:
        _life_engine_instance = LifeEngine()
    return _life_engine_instance


def shutdown_life_engine() -> None:
    """
    Graceful shutdown: flush all ticks, clear HOT cache.
    Вызывать в app shutdown hook.
    """
    global _life_engine_instance
    if _life_engine_instance is not None:
        _life_engine_instance.cleanup_all_campaigns()
    _life_engine_instance = None


def reset_life_engine() -> None:
    """
    Сбрасывает синглтон. Для тестов.
    """
    shutdown_life_engine()
