# ADR-O-450 — Реестр техдолга: per-tick системы (очередь варианта Б, 4.0б)

## Контекст
4.0б, вариант А (вердикт Мастера, коммит 4c84f33d, ветка V.0.5.4.8.7_Детерминизм_2):
фиксированный idle-tick интервал 500 мс во всех режимах. Календарная скорость мира
не зависит от расстояния: 10·ts игр.сек за тик / 0.5 с = 20·ts игр.сек/сек —
одинакова NEAR/MID/FAR. Вариант Б (кратный тик: реже тикать вдали при сохранении
календарной скорости за счёт укрупнения шага тика) отложен как отдельная
оптимизация производительности.

## Правило варианта Б
Любая система классов 1–2 ломается или дрейфует, если тики вдали укрупняются без
перевода ставок на игровое время. До перевода ставок вариант Б не реализовывать.

## Класс 1 — жёсткая привязка к тикам (ломаются при Б)
- backend/app/services/body/body_engine.py:121 — Δt = GAME_TICK_INTERVAL_SECONDS
  (константа ядра), физиология считается за тик.
- backend/app/services/npc/life_engine.py:120 — _NEED_GROWTH_PER_TICK =
  (1/57600)·10; полный цикл потребности = 16 игровых часов.
- backend/app/services/npc/life_engine.py:513 — мост REAL_TIME→TICK_TIME:
  elapsed/GAME_TICK_INTERVAL_SECONDS (ADR-O-302).
- backend/app/services/affect.py:272 — decay_affective_imprints; единицы
  delta_time требуют проверки caller'а перед любым переносом.
- backend/app/services/game_loop/speech_scheduler.py:24 и task_scheduler.py:416 —
  калибровка «1 тик = 10 игр.сек».

## Класс 2 — ставки «за тик» (дрейфуют от календаря)
- backend/app/services/npc/decision_hub.py:1917–1971 — INTENT_SATURATION_TICKS /
  INTENT_DECAY_RATE (стойлы и срыв инерции считаются тиками).
- backend/app/services/npc/state_applicator.py:33,1310 — TRAIT_DECAY_RATE,
  TRAIT_ACTIVATION_DECAY.
- backend/app/services/npc/npc_tick_pipeline.py:1232 — IDLE_PRESSURE_DECAY_RATE /
  IDLE_PRESSURE_ACCUM_RATE.
- backend/app/services/npc/break_progress_engine.py:144 — BREAK_RESISTANCE_DECAY /
  BREAK_RESISTANCE_GAIN.
- backend/app/services/affective/affective_decay_handler.py — затухание
  affective_load за тик (S74).
- backend/app/services/economy/need_engine.py — neglected_ticks (обновление
  каждый мирный тик).
- SocialDecayHandler (~1%/тик), ReputationDecayHandler (~0.005/тик).

## Класс 3 — per-tick калибровки
- backend/app/services/calibration/profile.py:67,73 — intent_decay_rate = 0.03,
  idle_pressure_decay_rate = 0.05; канал: calibration/config_overlay.py:233,239.

## Санкционированные потребители GAME_TICK_INTERVAL_SECONDS (вне классов)
- backend/app/services/tick_orchestrator.py:2752–2806 — продвижение календаря
  (Calendar.advance, ADR-002: время не останавливается).

## План при реализации варианта Б
1. Перевести ставки классов 1–2 с «за тик» на игровое время (per-second), Δt —
   из фактического шага тика, а не из константы.
2. Единицы delta_time в affect.py:272 зафиксировать контрактом.
3. Калибровки класса 3 перенести в профиль калибровки (per-second).
4. Детерминизм: порядок систем по тикам не менять (ADR-O-344/§14).