"""
path: /project/backend/app/services/npc/sleep_lifecycle_service.py
Назначение: Управление жизненным циклом сна NPC (Phase 0.6).
Вынесено из LifeEngine для соблюдения Separation of Concerns и подготовки к Phase E (DreamSignal).
Зависимости: app.domain.events, app.services.npc.sleep_states, app.models.scene
Основные сущности: SleepLifecycleService
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any, Dict, List, Optional

from app.domain.body import DreamSignal, SleepOnsetEligibility
from app.domain.events import EventDTO
from app.services.npc.coupling_resolver import CouplingResolver
from app.services.npc.dream_generation_service import DreamGenerationService
from app.services.npc.sleep_states import is_sleeping
from app.services.scene_change import ChangeType, SceneChange

if TYPE_CHECKING:
    from app.services.events.event_bus import EventBus

logger = logging.getLogger(__name__)

# S2B6-B (вердикт В3; Q3: не калибруются до DUAL-TIME):
# _SLEEP_PRESSURE_WAKE_RATE — существующая скорость (0.005/тик), именована;
# FATIGUE_PRESSURE_MOD_COEFF — НОВЫЙ v1 (на ревью Мастера, закон №13):
# модулятор скорости накопления sleep_pressure от fatigue
# (fatigue=100 → рост ×2.0 при coeff=1.0). НЕ sp += fatigue (В3(i)).
_SLEEP_PRESSURE_WAKE_RATE: float = 0.005
FATIGUE_PRESSURE_MOD_COEFF: float = 1.0


class SleepLifecycleService:
    """Управляет переходами сна, восстановлением и генерацией событий (DreamSignal)."""

    def __init__(self, event_bus: "EventBus") -> None:
        self._event_bus = event_bus
        self._coupling_resolver = CouplingResolver()

    @staticmethod
    def _visibility_change(npc_id: str, tick: int, visible: bool, cause: str) -> SceneChange:
        """SceneChange видимости модели NPC.

        Единая точка создания: onset и все ветки пробуждения пишут видимость
        одинаково, чтобы скрытие и возврат не разъезжались.
        """
        return SceneChange(
            type=ChangeType.NPC_POSITION,
            target=npc_id,
            field="visible",
            value=visible,
            cause=cause,
            tick=tick,
        )

    @staticmethod
    def _body_hidden_change(npc_id: str, tick: int, hidden: bool, cause: str) -> SceneChange:
        """FEAT-01: скрытие/возврат ТЕЛА спящего без снятия видимости.

        visible остаётся True (иначе world_snapshot_builder :279-280
        выбросит NPC из DTO-снапшота). body_hidden гасит на FE только
        отрисовку спрайта; лейбл «спит» и фокус по кровати живут.
        """
        return SceneChange(
            type=ChangeType.NPC_POSITION,
            target=npc_id,
            field="body_hidden",
            value=hidden,
            cause=cause,
            tick=tick,
        )

    def process_sleep_lifecycle(
        self,
        npc: Dict[str, Any],
        tick: int,
        eligibility: Optional["SleepOnsetEligibility"] = None,
        scheduled_activity: Optional[str] = None,
    ) -> List[SceneChange]:
        """Основная точка входа Фазы 0.6. Обрабатывает состояние сна для одного NPC.

        Args:
            npc: Словарь состояния NPC (мутабельный).
            tick: Номер текущего тика.
            scheduled_activity: Публичный лейбл расписания (Шаг 9а-2,
                часы со сдвигом по голоду). None/"" = контракт недоступен.

        Returns:
            Список SceneChange, если произошёл переход (пробуждение). Пустой список, если изменений нет.
        """
        _body = npc.get("body_state")
        if not isinstance(_body, dict):
            _body = npc.setdefault("body_state", {})

        # S2B6-B (вердикт В1): ветвление — по ФИЗИОЛОГИЧЕСКОМУ ФАКТУ
        # body_state["sleep_onset_tick"] (None = сон не начат), НЕ по
        # routine. Закрывает инверсию Phase A: behavioral sleep ≠ сон.
        # Строго is not None: onset на тике 0 — валидный факт (falsy-ловушка).
        if _body.get("sleep_onset_tick") is None:
            # S188 Phase A/D + S2B6-B В3: динамика бодрствования.
            self._process_wake_lifecycle(npc)

            # S2B6-B (В2/B3): решающий переход eligibility → ФАКТ
            # (condition ≠ state; писатель факта — только Phase 0.6).
            if (
                eligibility is not None
                and eligibility.eligible
                and (scheduled_activity is None or scheduled_activity == "sleeping")
            ):
                _body["sleep_onset_tick"] = tick
                _body["wake_duration"] = 0
                # S313 (ADR-O-356 контракт): onset атомарен с coupling —
                # eligible-решение Мастера валидирует режим сразу (тест S2B6
                # ждёт SLEEP-семейство при onset даже при pressure=0).
                self._update_coupling_profile(npc)
                # SLEEP-SLICE (Y-проекция v2): лейбл рождается из ФАКТА onset.
                # Канонический путь projection — SceneChange activity (тот же
                # механизм, что у всех лейблов): routine.current (NPC-dict) +
                # SceneChange (scene_state) синхронно. Возвращаем changes —
                # caller применит штатно.
                npc.setdefault("routine", {})["current"] = "sleeping"
                _label_changes = [
                    SceneChange(
                        type=ChangeType.NPC_POSITION,
                        target=npc.get("id", "unknown"),
                        field="activity",
                        value="sleeping",
                        cause="sleep_onset_projection",
                        tick=tick,
                    ),
                    # FEAT-01 (решение Мастера 2026-12-10): тело спящего не рисуется —
                    # игрок видит кровать + лейбл «Имя — спит» и взаимодействует
                    # с ней как с NPC (фокус/обращение). visible НЕ трогаем:
                    # иначе снапшот-билдер выбросит NPC из DTO (:279-280).
                    self._body_hidden_change(npc.get("id", "unknown"), tick, True, "sleep_onset_projection"),
                    # FIX-E (вердикт Мастера): спящий остаётся видимым и
                    # интерактивным — имя над кроватью/палаткой даёт сама
                    # модель на BED-узле (модель сливается с постелью — это
                    # норма). Скрытие при onset отменено; wake-ветки
                    # visible=True остаются (идемпотентный True легален,
                    # VISIBILITY CONTRACT V-2).
                ]
                logger.info(
                    f"[SLEEP_ONSET] {npc.get('id', 'unknown')}: "
                    f"физиологический сон начат (tick={tick}) — label projected"
                )
                # SLEEP-SLICE: лейбл-проекция доезжает до scene_state штатно
                # (dual-rail через caller tick_orchestrator _apply_with_shadow_observation)
                return _label_changes

            self._update_coupling_profile(npc)
            return []

        # S2B6-B (В4) + SLEEP-SLICE (вердикт Мастера): intent-withdrawal
        # различает ОТМЕНУ интента и PENDING-фазу. going_to_sleep после
        # onset — не отмена сна: need-контур перезаписывает лейбл pending'ом
        # (shelter_urge ещё не насыщена), а физиологический факт
        # (sleep_onset_tick) продолжает действовать до wake-threshold.
        # Withdrawal — только когда интент ушёл вовсе (""/чужая activity).
        _routine = npc.get("routine", {})
        _current = _routine.get("current", "")
        if _current == "going_to_sleep":
            # Pending-фаза поверх живого сна: НЕ withdrawal, НЕ wake.
            # Recovery/wake-threshold продолжают работу (ветки ниже).
            pass
        elif not is_sleeping(_current):
            self._wake_from_sleep(npc, tick)
            self._publish_sleep_event("sleep_end", npc, tick)
            self._update_coupling_profile(npc)
            # Интент сна снят (например, need-контур разбудил): возвращаем модель.
            return [
                self._visibility_change(npc.get("id", "unknown"), tick, True, "sleep_withdrawal"),
                self._body_hidden_change(npc.get("id", "unknown"), tick, False, "sleep_withdrawal"),
            ]

        # SLEEP Шаг 9б: hunger-schedule wake. Публичный контракт расписания
        # (Шаг 9а-2, часы со сдвигом по голоду) больше не держит спящего —
        # пробуждаем по механике arousal-гейта. Тот же контракт в onset-гейте
        # выше не даёт уложить NPC обратно (закрытие relapse-петли без маркера).
        if scheduled_activity and scheduled_activity != "sleeping":
            _nid = npc.get("id", "unknown")
            _routine["current"] = ""
            _routine.pop("_sleep_start_tick", None)
            self._wake_from_sleep(npc, tick)
            self._publish_sleep_event("sleep_end", npc, tick)
            self._update_coupling_profile(npc)
            logger.info(f"[SLEEP_HUNGER_WAKE] {_nid}: расписание (с голод-сдвигом) больше не спит")
            return [
                SceneChange(
                    type=ChangeType.NPC_POSITION,
                    target=_nid,
                    field="activity",
                    value="",
                    cause="sleep_hunger_wake",
                    tick=tick,
                ),
                self._visibility_change(_nid, tick, True, "sleep_lifecycle"),
                self._body_hidden_change(_nid, tick, False, "sleep_lifecycle"),
            ]

        # S189 ARCH-SLEEP Phase D: Динамическая аккумуляция arousal от стимулов (даже во сне).
        self._accumulate_arousal_from_stimuli(npc)

        # 1. Проверка пробуждения (ранее LifeEngine._arousal_gate)
        wake_changes = self._check_wake_up(npc, tick)
        if wake_changes:
            # NPC проснулся — публикуем событие для TimeSkipExecutor и Memory
            self._publish_sleep_event("sleep_end", npc, tick)
            self._update_coupling_profile(npc)
            return wake_changes

        # 2. Восстановление во сне (ранее LifeEngine.recover_stress_tick)
        self._apply_sleep_recovery(npc)
        self._update_coupling_profile(npc)

        # S189 ARCH-SLEEP Phase E: Sensory Incorporation & DreamSignal.
        _dream_signal = DreamGenerationService.generate(npc, tick)
        if _dream_signal:
            self._publish_dream_event(_dream_signal)
            # S189 ARCH-SLEEP Phase F: Сохраняем остаток сна для применения при пробуждении.
            npc["dream_residue"] = {
                "salience": _dream_signal.salience,
                "perception": _dream_signal.distorted_perception,
            }

        return []

    def _update_coupling_profile(self, npc: Dict[str, Any]) -> None:
        """Вычисляет и сохраняет CouplingProfile в body_state как dict (Phase B)."""
        _body = npc.get("body_state")
        if _body:
            _profile = self._coupling_resolver.resolve(_body)
            _body["coupling_profile"] = {
                "external_vision_mult": _profile.external_vision_mult,
                "external_hearing_mult": _profile.external_hearing_mult,
                "motor_output_mult": _profile.motor_output_mult,
                "memory_activation_mult": _profile.memory_activation_mult,
                "imagination_mult": _profile.imagination_mult,
                "coupling_mode": _profile.coupling_mode.value,
            }

    def _check_wake_up(self, npc: Dict[str, Any], tick: int) -> List[SceneChange]:
        """Проверяет, должен ли спящий NPC пробудиться (Arousal Gate)."""
        _routine = npc.get("routine", {})
        _current = _routine.get("current", "")

        # Когнитивный паралич замораживает пробуждение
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

        # Attention Capture замораживает поведенческие переходы
        _rd = (
            _kernel.get("recent_directive")
            if isinstance(_kernel, dict)
            else getattr(_kernel, "recent_directive", None)  # noqa: ENIGMA001, ENIGMA002
            if _kernel
            else None
        )
        if _rd and isinstance(_rd, dict) and _rd.get("interrupts_routine"):
            return []

        # Расчёт wake_pressure
        _threat = 0.0
        _directive_salience = 0.0
        if isinstance(_kernel, dict):
            _threat = _kernel.get("threat_gradient", 0.0)
            _directive_salience = 0.8 if _rd else 0.0
        elif _kernel:
            _threat = getattr(_kernel, "threat_gradient", 0.0)
            _directive_salience = 0.8 if _rd else 0.0

        _body = npc.get("body_state", {})
        if isinstance(_body, dict):
            _fatigue = float(_body.get("fatigue", 0.0)) / 100.0
            # S189 ARCH-SLEEP Phase D: Чистое чтение динамически накопленного arousal.
            _arousal = float(_body.get("arousal", 0.0))
        else:
            _fatigue = 0.0
            _arousal = 0.0

        # S189 ARCH-SLEEP Phase D: wake_pressure теперь полностью опирается на arousal.
        wake_pressure = _arousal

        # Расчёт sleep_resistance
        # S2B6-B: depth — из ФАКТА сна; legacy routine._sleep_start_tick
        # девальвирован (не читается; writer в LifeEngine остаётся до
        # подтверждения мёртвости, затем удаление).
        _onset = _body.get("sleep_onset_tick")
        _depth = min(1.0, max(0.0, (tick - (_onset if _onset is not None else tick)) / 20.0))
        sleep_resistance = _fatigue * 0.4 + 0.05 + _depth * 0.1

        if wake_pressure > sleep_resistance:
            npc_id = npc.get("id", "unknown")
            logger.info(
                f"[SLEEP_LIFECYCLE] {npc_id}: WAKE — "
                f"pressure={wake_pressure:.3f} > resistance={sleep_resistance:.3f} "
                f"(threat={_threat:.2f}, directive={_directive_salience:.2f})"
            )

            # Transition: sleeping -> нет активности
            _routine["current"] = ""
            # BUG-SLEEP-004 FIX: Сброс _sleep_start_tick
            _routine.pop("_sleep_start_tick", None)

            # S189 ARCH-SLEEP Phase F: Конвертация DreamResidue в фоновое аффективное давление.
            self._wake_from_sleep(npc, tick)

            return [
                SceneChange(
                    type=ChangeType.NPC_POSITION,
                    target=npc_id,
                    field="activity",
                    value="",
                    cause="sleep_lifecycle",
                ),
                # Проснувшийся NPC снова виден; без этого скрытие необратимо.
                self._visibility_change(npc_id, tick, True, "sleep_lifecycle"),
                self._body_hidden_change(npc_id, tick, False, "sleep_lifecycle"),
            ]

        return []

    def _wake_from_sleep(self, npc: Dict[str, Any], tick: int) -> None:
        """S2B6-B (В4): общие эффекты обеих wake-причин (arousal-гейт /
        intent withdrawal): очистка ФАКТА сна + сброс wake_duration +
        конвертация DreamResidue (S189 Phase F, дословно). Поведенческая
        часть (routine/SceneChange) — у вызывающих веток; sleep_end
        публикует вызывающая ветка. Никакого sleep_end-SSOT (вердикт §8):
        истории — будущий SleepEpisode в memory, не runtime-истина."""
        _body = npc.setdefault("body_state", {})
        _body.pop("sleep_onset_tick", None)
        _body["wake_duration"] = 0
        # ADR-O-419 (RE G/H, механизм 3): WAKE = граница личного цикла —
        # обновление циклических состояний потребностей. Формы «что сохраняется
        # через сон» НЕ утверждены раундами (Сат4/ставки — плейсхолдеры) →
        # хук = no-op-точка + маркер проводки для F5. Дельты (если появятся)
        # пойдут единственным write-path через delta_buffer.
        from app.services.social.relationship_dynamics import (
            relationship_dynamics_enabled,
            wake_transition_deltas,
        )

        if relationship_dynamics_enabled():
            _wake = wake_transition_deltas(npc, tick)
            if _wake:
                logger.info(f"[RE_WAKE_HOOK] {npc.get('id', '?')}: {_wake}")
            else:
                logger.debug(f"[RE_WAKE_HOOK] {npc.get('id', '?')}: no-op (формы не утверждены)")

        _residue = npc.pop("dream_residue", None)
        if _residue and _residue.get("salience", 0.0) > 0.3:
            _salience = float(_residue["salience"])
            _curr_load = float(npc.get("affective_load", 0.0))
            npc["affective_load"] = min(1.0, _curr_load + _salience * 0.5)
            if _salience > 0.7:
                _kernel = npc.get("perceptual_kernel")
                if isinstance(_kernel, dict):
                    _curr_threat = float(_kernel.get("threat_gradient", 0.0))
                    _kernel["threat_gradient"] = min(1.0, _curr_threat + _salience * 0.3)
            logger.info(
                f"[DREAM_RESIDUE] {npc.get('id', 'unknown')}: Woke up with residue "
                f"(salience={_salience:.2f}, perception={_residue.get('perception')})"
            )

    def _apply_sleep_recovery(self, npc: Dict[str, Any]) -> None:
        """Восстановление стресса и сброс sleep_pressure/arousal во сне
        (fatigue — BodyEngine, ADR-O-373)."""
        from app.core.constants import STRESS_RECOVERY_SLEEPING

        psyche = npc.setdefault("psyche", {})
        current_stress = psyche.get("stress", 0)
        if current_stress > 0:
            psyche["stress"] = max(0, current_stress - STRESS_RECOVERY_SLEEPING)

        _body = npc.setdefault("body_state", {})
        # ADR-O-373: fatigue-восстановление во сне консолидировано в BodyEngine
        # (S2B.5: recovery × SLEEP_RECOVERY_MULTIPLIER через coupling_mode).
        # Прямая запись в body_state мимо StateApplicator устранена (закон №6).

        # S188 ARCH-SLEEP Phase A: Сброс телесных осей во сне.
        # sleep_pressure убывает (50 тиков до полного восстановления), arousal = 0 (глубокий сон).
        _curr_pressure = float(_body.get("sleep_pressure", 0.0))
        _body["sleep_pressure"] = max(0.0, _curr_pressure - 0.02)
        _body["arousal"] = 0.0

    def _process_wake_lifecycle(self, npc: Dict[str, Any]) -> None:
        """S188 ARCH-SLEEP Phase A/D: Физиология бодрствования.

        Накапливает sleep_pressure (потребность во сне) и модулирует arousal (возбуждение).
        arousal затухает в покое, но взлетает при наличии стимулов.
        """
        _body = npc.setdefault("body_state", {})

        # S2B6-B (В3): wake_duration — первичный homeostatic аккумулятор
        # (без clamp: «40 часов без сна» представимы — вердикт Мастера).
        _body["wake_duration"] = float(_body.get("wake_duration", 0.0)) + 1.0

        # 1. Накопление sleep_pressure: base × fatigue-модулятор
        # (В3(i): dSp/dt = base_wake_drive × fatigue_modifier; НЕ sp += fatigue)
        _curr_pressure = float(_body.get("sleep_pressure", 0.0))
        _fatigue = float(_body.get("fatigue", 0.0))
        _mod = 1.0 + (_fatigue / 100.0) * FATIGUE_PRESSURE_MOD_COEFF
        _body["sleep_pressure"] = min(1.0, _curr_pressure + _SLEEP_PRESSURE_WAKE_RATE * _mod)

        # 2. Модуляция arousal
        _curr_arousal = float(_body.get("arousal", 0.0))

        # S189 ARCH-SLEEP Phase D: Аккумуляция от стимулов
        self._accumulate_arousal_from_stimuli(npc)
        _new_arousal = float(_body.get("arousal", 0.0))

        # Если стимулы не вызвали роста, применяем базовое затухание
        if _new_arousal <= _curr_arousal:
            _body["arousal"] = max(0.0, _curr_arousal - 0.05)

    def _accumulate_arousal_from_stimuli(self, npc: Dict[str, Any]) -> None:
        """S189 ARCH-SLEEP Phase D: Динамическая аккумуляция arousal от стимулов CFRM.

        Читает PerceptualKernel (threat, uncertainty, anomaly, directive) и накапливает arousal в body_state.
        Вызывается как во сне, так и при бодрствовании, чтобы тело могло естественно реагировать на стимулы.
        """
        _body = npc.get("body_state")
        if not _body:
            return

        _curr_arousal = float(_body.get("arousal", 0.0))
        _kernel = npc.get("perceptual_kernel")
        _threat = 0.0
        _uncertainty = 0.0
        _anomaly = 0.0
        _directive_salience = 0.0

        if isinstance(_kernel, dict):
            _threat = float(_kernel.get("threat_gradient", 0.0))
            _uncertainty = float(_kernel.get("uncertainty", 0.0))
            _anomaly = float(_kernel.get("anomaly_score", 0.0))
            _rd = _kernel.get("recent_directive")
            if _rd and isinstance(_rd, dict) and _rd.get("interrupts_routine"):
                _directive_salience = 0.8
        elif _kernel:
            _threat = float(getattr(_kernel, "threat_gradient", 0.0))
            _uncertainty = float(getattr(_kernel, "uncertainty", 0.0))
            _anomaly = float(getattr(_kernel, "anomaly_score", 0.0))
            _rd = getattr(_kernel, "recent_directive", None)  # noqa: ENIGMA002
            if _rd and _rd.get("interrupts_routine"):
                _directive_salience = 0.8

        # Внешние стимулы накапливают возбуждение.
        _stimuli_pressure = max(_threat, _uncertainty * 0.5, _anomaly * 0.5, _directive_salience)

        if _stimuli_pressure > 0.1:
            _body["arousal"] = min(1.0, _curr_arousal + _stimuli_pressure * 0.15)

    def _publish_sleep_event(self, event_type: str, npc: Dict[str, Any], tick: int) -> None:
        """Публикует событие сна в EventBus (для TimeSkipExecutor и памяти)."""
        npc_id = npc.get("id", "unknown")
        event = EventDTO.create(
            event_type=event_type,
            source=npc_id,
            payload={"tick": tick},
            timestamp=float(tick),
        )
        self._event_bus.publish(event)

    def _publish_dream_event(self, dream_signal: "DreamSignal") -> None:
        """Публикует событие сна (DREAM/NIGHTMARE) в EventBus (Phase E)."""
        _event_type = "nightmare" if dream_signal.salience > 0.7 else "dream"
        event = EventDTO.create(
            event_type=_event_type,
            source=dream_signal.target_id,
            payload={
                "tick": dream_signal.tick,
                "raw_stimulus": dream_signal.raw_stimulus,
                "distorted_perception": dream_signal.distorted_perception,
                "salience": dream_signal.salience,
            },
            timestamp=float(dream_signal.tick),
        )
        self._event_bus.publish(event)
