# path: docs/audits/WORLD_CENTRIC_PHASE4_PHASE5_RECON.md
# Назначение: READ-ONLY разведка Ф4/Ф5 WORLD-CENTRIC Этап 2 — перепроверка якорей [WT]
#   на HEAD f66d477d (правило §13.8 ТЗ: «устаревание якорей к моменту внедрения —
#   перепроверка на HEAD перед каждой фазой») + карта shadow-инфраструктуры.
# Зависимости: ТЗ WORLD-CENTRIC Этап 2 (§6.3, §7.2, §7.3, §10.2, §10.4), И-8.
# Основные сущности: писцы scene_state, _apply_with_shadow_observation, WorldStateStore.

**Статус: READ-ONLY разведка. Реализация Ф4 не начата — старт требует вердикта Мастера
(§10.2 v1.2: enforcement не включается автоматически; выбор «какие поля мировые» —
решение владельца). Этот документ — материал для того вердикта.**

## 1. Перепроверка якорей [WT] на HEAD f66d477d

ТЗ §7.2 фиксировало «9 прямых писцов scene_state в TickOrchestrator». На HEAD — **13**:

| # | Координата | Ключ | Что пишет |
|---|---|---|---|
| 1 | tick_orchestrator.py:833 | `epistemic_records` | EpistemicStore.to_dict() |
| 2 | :840 | `conclusions` | ConclusionStore.to_dict() |
| 3 | :846 | `expectations` | ExpectationStore.to_dict() |
| 4 | :957 | `npc_positions` (setdefault) | инициализация карты позиций |
| 5 | :462 | `npc_positions[npc_id]` | восстановление NPC (CFRM ClusterOccupancy) |
| 6 | :1030 | `npc_positions[npc_id]` | S186-инъекция transferred NPC (локальный snap) |
| 7 | :2015 | `identity_uuids` | UUID-реестр |
| 8 | :2848 | `attention_states` (setdefault) | attention-карта — **новый писец (нет в ТЗ)** |
| 9 | :2868 | `npc_intents` (setdefault) | intent-карта — **новый писец (нет в ТЗ)** |
| 10 | :2953 | `tick` | номер тика |
| 11 | :2984 | `_prev_game_time_seconds` | предыдущее игровое время |
| 12 | :2987 | `game_time_seconds` | игровое время |
| 13 | :2989 | `environment.time_of_day` | время суток — **новый писец (нет в ТЗ)** |

Вне orchestrator: `scene_factory.py:91/106/122/132` — npc_positions при
материализации сцены (легальный писец при построении проекции, §6.3).

Разница с ТЗ: +3 писца (attention_states, npc_intents, environment.time_of_day)
— Этап-3 шкала времени и attention/intent-бриджи появились после написания якорей.
**Вывод §13.8: Ф4/Ф5 планировать по этой таблице, не по списку ТЗ.**

## 2. Shadow-инфраструктура (§7.2 «готовый прецедент») — состояние на HEAD

- `_apply_with_shadow_observation` (tick_orchestrator.py:2156) — делегат в
  `phases/traversal.py::apply_with_shadow_observation`.
- `_validate_shadow_vs_legacy` (:2164) — делегат в `phases/validation.py`.
- Прод-фазы уже идут через dual-rail: FAST_PATH_MOVE (:1793), phase_0_6_sleep
  (:2133), ATTENTION_BRIDGE (:2846), IDLE_COGNITIVE (phases/simulation.py:61),
  IDLE_SPATIAL (:218), CAUSAL_BRIDGE (movement_bridge.py:214),
  ACTIVITY_LIFECYCLE (activity_lifecycle_service.py:71).
- Физическая инъекция transferred NPC (S186, :1030) идёт МИМО dual-rail
  (прямая запись) — кандидат на перенос в механизм мутаций в Ф6.

## 3. Что уже в World state (Ф3 enforcement, живо)

- Позиции: `scene_state_manager._enforce_world_positions` (:593) — мир =
  истина позиций (FIX-6/8), сцена = проекция; перенос из сцен в
  `WorldStateStore` (:718–725).
- Время: TemporalEngine интегрирован с WorldStateStore
  (temporal_engine.py:192).
- Диспозиции личности: tick_orchestrator:3020–3031 (ADR-O-461 C.4b).

## 4. Gap-анализ для Ф4/Ф5 (решения Мастера, не LLM)

| Группа полей | Кандидат в World state | Открытый вопрос |
|---|---|---|
| Время (tick, game_time_seconds, _prev, time_of_day) | да (§6.2 world_time) | time_of_day — производная от секунд: хранить или вычислять? |
| Эпистемические сторы (epistemic_records/conclusions/expectations) | владелец сторов — World state или отдельный store-owner? | это состояния NPC, не мира: возможно, остаются per-NPC, но переезжают в мировое хранение (§9.3) |
| identity_uuids | да/нет | UUID-реестр — мировая идентичность или персистентная проекция NPCState? |
| npc_positions | уже мигрированы (Ф3) | точки 5/6 — восстановление/инъекция: перейти на WorldApplicator-механизм в Ф6 |
| attention_states / npc_intents | нет в ТЗ | новый скоуп: мировое или сценическое? вердикт |
| transitions (_pending_transfers, active_traversals) | да (§6.2) | Ф6 |

## 5. Рекомендация порядка (на вердикт)

1. **Ф4-shadow**: без изменения поведения — параллельная проекция
   World-state-снапшота тика + диф-лог (детерминированные расхождения в CDS).
   Поле за полем, начиная с времени (самое детерминированное).
2. **Критерии допуска enforcement** (§10.2 v1.2) — сформулировать и утвердить
   ДО Ф5: нулевой дрейф на репрезентативных трейсах (DriftLab), отсутствие
   потери событий, ревью накопленных расхождений, сохранение отката.
3. **Ф5**: перенос писцов по группам (время → сторы → identity → attention/intents),
   каждая группа — отдельный шаг с чекпойнтом И-8.
4. **Ф6**: S186 как операция над transitions World state (в shadow), включение
   dual-rail для точки :1030.

Ф4 не начинается без вердикта по разделу 4 этого документа.

## 6. Разведка §9.6 — дубль записи личной памяти (B'-005) на HEAD

Два писателя личной памяти в `npc_tick_pipeline.py` (прод-путь Фазы 5):

| Писатель | Координаты | Вызовы | Семантика |
|---|---|---|---|
| `apply_perception_memory` | :1589 | :375 (hearing-only), :493 (LOS/sound восприятие) | «NPC воспринял событие»; importance фиксированная по типу; summary «actor → target: текст» |
| `create_memory_event` | :1647 | :1502 (после decision) | «NPC решил действовать по событию»; importance = BASE_IMPORTANCE + emotion_boost |

Оба создают `EventDTO.create` (provisional id, event_tick от источника — A10) →
`memory_events` → `pipeline_runner.apply` (:252/:285).

**Дубль одного факта**: NPC, видевший взаимодействие, получает запись
восприятия (:493) И запись решения (:1502) с одинаковым event_type/source —
две строки памяти об одном hub_event (summary различается → mem_id различается →
обе живут в recall). Подтверждает B'-005: один факт — два писателя.

Дополнительно найден **дефект кодировки**: `npc_tick_pipeline.py:370–371`
(комментарий-кракозябры) и `:381` — runtime-литерал summary
`"(??????? ???????)"` вместо русского текста — испорченные строки попадают в
память NPC ( hearing-only ветка). Чинится отдельным микрошагом (не в этом
документе).

**Кандидат-унификация (§9.6)**: одна точка записи «NPC воспринял/решил» с
единым importance — дизайн на вердикт Мастера в пакете Ф8 (после Ф4–Ф7).
Минимальное промежуточное лечение (дедупликация по (npc_id, hub_event.id,
event_tick) на границе memory_events) — тоже вердикт: меняет recall-состав.
