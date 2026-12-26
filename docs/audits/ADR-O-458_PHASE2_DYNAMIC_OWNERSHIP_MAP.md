# ADR-O-458 — Фаза 2 BUILD_MAP: карта владения физическими величинами (динамика)

<!-- doc-drift: historical-snapshot (срез до ETKE Cleanup; motion-файлы удалены 29f7a1f5) -->

> **Статус:** read-only карта владения (2026-12-26). Реализация Physical Substeps — ЗАПРЕЩЕНА до вердикта Мастера на эту таблицу (вердикт: «BUILD_MAP — разрешён; IMPLEMENTATION — пока запрещена»).
> **База:** HEAD `0462a270` (этап 2-гейт: dual-rail PE-запись устранена, SSM — единственный писатель факта движения). Координаты строк верифицированы на этом HEAD.
> **Основание:** ADR-O-458 п.2 Правил («двойная запись координат отсутствует» — доказана гейтом `test_single_writer_position.py`); указание Мастера: «позиционная single-writer граница ещё не доказывает отсутствие двойного владения velocity / acceleration / exertion / fatigue / фактическим перемещением за физический подшаг».

## 0. Разделение семантики (по требованию Мастера)

| Понятие | Семантика | Где живёт сейчас |
|---|---|---|
| Intent / Projection | куда NPC собирается двигаться | `MacroMovementGoal` (domain/movement.py), `TraversalProposal` (ADR-O-323), SceneChange с `traversal_proposal` |
| Physical state | что фактически происходит с телом | `npc_positions[id]`: `position` (узел), `local_position` (м/к), `velocity` (0,0), `body_state` (соматика) |
| Exertion / Fatigue | как движение нагружает организм | `exertion_level` (npc_positions — изолированное поле) и `fatigue` (body_state, StateApplicator SSOT) |

## 1. Ответы на 7 вопросов BUILD_MAP

### Q1. Кто читает и записывает velocity?

**Единственный писатель — ETKE-ТОРМОЗ**: `phases/motion.py:52–65` — при отсутствии `drive_vector` эмитит `SceneChange(NPC_STATE, field="velocity", value=(0.0,0.0), cause="etke_braking")` → SSM (`scene_state_manager.py:1190–1196`, branch velocity/exertion_level/body_heading). Ускоряющего писателя **не существует**.

Разрыв контура 1 — **DriveVector не имеет ни одного писателя**:
- замысел: Motion Router (`life_engine.py:66–71`) — «NPC и цель в одном узле → DriveVector (ETKE-IK)»; комментарий писателя `motion.py:44` — «генерируется LifeEngine», `life_engine.py:697–700` — «если DecisionHub не сгенерировал новый, NPC должен остановиться»;
- факт: grep `drive_vector` по backend/app — 4 вхождения: чтение (`motion.py:50`), два комментария (`scene_state_manager.py:422,549`), `pop` (`life_engine.py:700`). Ни LifeEngine, ни DecisionHub (`decision_hub.py` — 0 вхождений) его не создают. DecisionHub работает в Фазе 5 — после ETKE-фазы (Фаза 0) — и в любом случае не имеет канала записи в npc-dict текущего тика.

Читатели `velocity`:
- из `scene_state["npc_positions"]`: `CollisionAvoidance` (`motion_pipeline.py:67,128` — velocity-aware избегание), `world_snapshot_builder.py:324` (WorldSnapshot);
- из **npc-dict** (`all_npcs_raw`): `BodyEngine._get_activity_load` (`body_engine.py:85` — нагрузка WALK/RUN), `tick_utils.py:151,190` (NPCStateSnapshot.velocity).

Разрыв контура 2 — **velocity не синхронизируется в npc-dict**: LifeEngine-синхронизация из scene_state (`life_engine.py:648–662`) переносит только `location_id`/`location`/`position`. Даже если бы ETKE-контур работал, BodyEngine и снапшот-билдер всегда видели бы дефолт `(0.0, 0.0)` — физиология движения (WALK/RUN-нагрузка, fatigue-wear) не получает факт движения.

### Q2. Кто рассчитывает acceleration?

Поля-носителя в состоянии **нет**. Ускорение — локальная константа формулы: `SteeringResolver.resolve` (`motion_pipeline.py:138–200`): `desired = normalize(direction) × max_velocity × intensity`; `effective_acc = body.acceleration × surface_grip` (:184); drag ограничивает `effective_max_v` (:186); `actual = lerp(current, desired, min(1, effective_acc × dt))` (:196–198). Тело — `BodySchema()` **жёсткий дефолт** (`motion.py:81`): `max_velocity=2.0, acceleration=5.0, braking_force=8.0, stamina=100.0` (`motion_core.py:52–67`) — реальный `body_state` NPC к кинематике не подключён (разрыв 3). `braking_force` из schema в коде торможения не используется (тормоз — мгновенный `return (0.0, 0.0)`, `motion_pipeline.py:168–170`).

### Q3. Где и кем изменяется exertion?

**Писатель — только ETKE**: `MotionIntegrator.compute_exertion` (`motion_pipeline.py:242–260`, рост ~`(speed/max_v)×0.1×dt`, покой `−0.05×dt`) → `SceneChange(NPC_STATE, exertion_level)` (`motion.py:168–177`) → SSM. Так как ETKE-движение мертво (нет DriveVector), поле фактически всегда 0.0.
**Читатель — один**: `world_snapshot_builder.py:325` (проекция в WorldSnapshot). BodyEngine exertion **не читает** (нагрузка — из velocity+activity, Q1/Q2); DecisionHub не читает. Поле изолировано (разрыв 4): записывается никем не читаемым писателем-призраком.

### Q4. Кто обновляет fatigue после движения?

Живой контур — **BodyEngine (S2B.5, ADR-O-373)**: «единственная per-tick fatigue-проекция» (`body_engine.py:28–29,165–190`): `fatigue_delta = BASE_FATIGUE_RATE × load × body_modifier × injury_cost − BASE_FATIGUE_RECOVERY × (1−load)` (+ SLEEP_RECOVERY_MULTIPLIER); результат — `StateDeltas(PhysiologyPayload(fatigue_delta))` → **StateApplicator — единственный мутатор** (применение в `commit_phase.py:67`, `integration.py:95`), SSOT — `body_state.fatigue` (`npc_state.py:807`).
Второй event-продюсер — **combat**: `ImpactEngine` (`impact_engine.py:149,214,229` — PhysiologyPayload с fatigue_delta) через CombatSubscriber (Фаза 8).
**Третьего быть не может**: `physiology_decay_handler.py:40,136–140` — fatigue-ветка DORMANT (`fatigue_delta = 0.0`, «вторая per-tick fatigue-проекция = нарушение закона №6»).
Связь «движение → fatigue» — через `load` (coupling > velocity > activity, `body_engine.py:73–95`). Из-за разрыва 2 velocity в npc-dict всегда (0,0) → нагрузка фактически определяется activity-строкой (ярлык-проекция), не телесной скоростью.

### Q5. Какие ETKE-формулы используются, какие мертвы?

| Компонент | Формулы | Статус в проде |
|---|---|---|
| Тормоз (нет давления → нет движения) | velocity→(0,0) | **ЖИВОЙ** — единственный работающий ETKE-путь (`motion.py:52–65`, ADR-ETKE-ACT1); гасит velocity после любого движения |
| SteeringResolver | lerp-ускорение, grip, drag, max_v clamp | **МЁРТВ** — вход `DriveVector` никогда не существует (`motion.py:50→dv_raw=None`) |
| CollisionAvoidance | look-ahead 1.5, NPC-radius 0.8, velocity-aware sides | **МЁРТВ** — срабатывает только при `intensity>0` (нет DriveVector); O(N²) — TODO S92 spatial hash |
| MotionIntegrator.integrate | `pos += vel×dt` | **МЁРТВ** — не вызывается (dv_raw=None → continue) |
| MotionIntegrator.compute_exertion | рост/восстановление | **МЁРТВ** (см. Q3) |
| WorldTopologyProvider.query_affordance_field | AffordanceVector (can_pass, grip, drag) | ЖИВОЙ (вызывается), но результат потребляется только мёртвыми компонентами — фактически no-op |
| Стигмергический след | TracePayload movement_density ttl=50 | МЁРТВ (внутри ETKE-движения) |
| TIME-SCALE | смещение позиции ×N (кламп 1..50, `motion.py:117–126`) | МЁРТВ (внутри ETKE); паритет-формула в traversals — живая (SSM/PE) |

Аудит К-3 (`PHYSICAL_AGENCY_ARCHITECTURE_AUDIT.md:487`) подтверждён и уточнён: канал velocity/exertion занят не просто «мёртвым писателем» — писателем-тормозом, который и есть единственный живой писатель этих полей.

### Q6. Порядок физических подшагов относительно GameLoop / SSM / DecisionHub

Тяжёлый тик (`tick_orchestrator.py:1111–1199`):
```
Фаза 0  simulation (run_phase_0_simulation, simulation.py):
          LifeEngine.tick (drive_vector pop:700 → изменения → IDLE_COGNITIVE apply)
          desires → work_orders → activity_lifecycle → Гейт① (арбитр) →
          MovementEngine.process_intents (Traversal FSM NEW/MOVING) → IDLE_SPATIAL apply
          Фаза 0.75: _process_traversals (TES: интерполяция local_position, COMPLETED snap)
          ETKE: _process_continuous_motion (тормоз velocity) — simulation.py:227–229
Фаза 0.6 sleep lifecycle → Фаза 0.5 idle services
Фаза 1 normalize / 1.1 input merge → Фаза 2 event bus → Фаза 3 memory → Фаза 4 pre-decision
Фаза 5 DecisionHub (решения) → Фаза 6 post-decision → Фаза 7 windup (Execution Gate)
Фаза 8 drain secondary (CombatSubscriber → ImpactEngine: combat fatigue_delta)
Фаза 9 integration (StateApplicator: apply_batch)
POST-9 cross-location transfers → Фаза 10 persistence (SSM deepcopy/save → FIX-6 mirror → WorldStateStore)
```
Все записи координат/velocity/exertion идут через `apply_with_shadow_observation` → **SSM** (после этапа 2 — единственный писатель). Физика сегодня — **один шаг за тик** (dt=ETKE_IK_SUBSTEP_DT=0.1 с, `constants.py:211`): «подшагов» в смысле вердикта ADR-O-458 (обновление скорости/позиции/столкновений на каждом подшаге) — нет, есть один цикл resolver→integrator в Фазе 0. Тот же dt=0.1 зашит в compute_exertion (`motion.py:129` — константой, не параметром контура).

### Q7. Что сохраняется между тиками, что — вычисление подшага

| Значение | Носитель | Жизнь |
|---|---|---|
| `position`, `local_position` | `npc_positions[id]` (scene_state) | персистентны (Фаза 10 → campaign_state.json; FIX-6 → WorldStateStore) |
| `velocity` | `npc_positions[id]` | персистентен по записи, но всегда (0,0) (единственный писатель — тормоз); TimeScale не масштабирует скорость (диспаритет с позицией —latent, сейчас не наблюдается) |
| `exertion_level` | `npc_positions[id]` | персистентен, фактически 0.0 |
| `fatigue` | `body_state` (StateApplicator SSOT) | персистентен, живой |
| `drive_vector` | npc-dict (эфемерный) | **живёт < 1 фазы**: pop в начале LifeEngine-тика; продюсера нет |
| BodySchema/AffordanceVector/current_vel/new_vel/new_pos | локальные переменные ETKE | вычисления подшага, не сохраняются |
| стигмергический след | DynamicAffordanceField | свой TTL (50 тиков) — сейчас не наполняется |

## 2. ТАБЛИЦА ВЛАДЕНИЯ (заполнена доказательствами из кода)

| Физическая величина | Носитель | Единственный writer | Читатели | Момент обновления |
|---|---|---|---|---|
| Position (узел) | `npc_positions[id].position` | **SSM.apply_change** (NPC_POSITION; этап 2-гейт доказан) | LifeEngine-sync, validation, фронт, все consumers | Фаза 0 (IDLE_SPATIAL), 0.75 (TES COMPLETED), POST-9 (S186/cross-loc materialize) |
| Local position (м/к) | `npc_positions[id].local_position` | **SSM.apply_change** (снап узла/`target_local_xy`) + **TES напрямую** во время MOVING (интерполяция `traversal_execution_system.py:144–154`; COMPLETED snap :90–108 — задокументированный владелец производной координаты во время движения, GAP12/DEGOD S17) | фронт LERP, CollisionAvoidance, SteeringResolver, snapshot | каждый тик MOVING; момент завершения транзита |
| Velocity | `npc_positions[id].velocity` | **ETKE-тормоз** (`motion.py:56–65` → SSM NPC_STATE) — единственный; ускоряющего писателя НЕТ | CollisionAvoidance, world_snapshot_builder (scene_state); BodyEngine, tick_utils (npc-dict — **всегда дефолт**, разрыв 2) | Фаза 0 (ETKE), каждый тик |
| Acceleration | поля-носителя НЕТ (константа `BodySchema().acceleration=5.0`) | — (внутри SteeringResolver lerp) | SteeringResolver (внутренний) | вычисление подшага |
| Exertion | `npc_positions[id].exertion_level` | **ETKE compute_exertion** (мёртв — нет DriveVector) → SSM | только world_snapshot_builder:325 | Фаза 0 |
| Fatigue | `body_state.fatigue` (StateApplicator SSOT) | **BodyEngine** (S2B.5, единственная per-tick проекция) + **ImpactEngine** (combat, event-продюсер); decay-handler DORMANT (delta=0) | pressure_translator, avatar_presentation, combat_subscriber, player_cognition, tick_utils | Фаза 0 (BodyEngine→StateDeltas), Фаза 8 (combat), применение — Фаза 9 (StateApplicator) |

## 3. Разрывы контура (5) — вход вердикта Мастера

1. **Нет продюсера DriveVector**: Motion Router — замысел без реализации (`life_engine.py:66–71` комментарий; `:700` только pop). ETKE-движение недостижимо, формулы — мёртвый код; тормоз — единственный живой писатель velocity.
2. **velocity/exertion не синхронизируются в npc-dict** (`life_engine.py:648–662` — только location/position): BodyEngine и NPCStateSnapshot никогда не видят скорость → физиология движения не работает даже при оживлении ETKE-писателя (двойная истина носителей: scene_state vs npc-dict).
3. **Кинематика не связана с телом**: `BodySchema()` жёсткий дефолт (`motion.py:81`) — max_velocity/acceleration/stamina тела из body_state не потребляются; `braking_force` объявлен, не используется.
4. **exertion_level — изолированное поле**: писатель-призрак, один читатель-снапшот; BodyEngine нагрузку берёт из velocity+activity, а не из exertion.
5. **Физика = 1 шаг/тик**, до DecisionHub; подшаговая петля (скорость→позиция→столкновения×N) отсутствует; compute_exertion получает dt=0.1 константой; TIME-SCALE масштабирует позицию без скорости.

## 4. Вывод для вердикта (не реализация)

Позиционная single-writer граница (этап 2-гейт) не переносится на динамику автоматически: velocity имеет живого писателя-тормоза без ускоряющего пути, exertion — призрака, acceleration — константу вместо state, fatigue — корректный живой контур (BodyEngine/StateApplicator/ImpactEngine), но не получающий телесной скорости из-за разрыва носителей (scene_state ↔ npc-dict). Оживление ETKE (Фаза 3 BUILD_MAP: Locomotion) без закрытия разрывов 1–2 породит ту же двойную запись, перенесённую с координат на динамику: ETKE писал бы velocity в scene_state, а BodyEngine продолжал бы вычислять нагрузку из activity-строки. Предлагаемые к вердикту решения (по уровню, от меньшего к большему): (а) синхронизация velocity/exertion в npc-dict вместе с position (закрытие разрыва 2 — предусловие любой физики); (б) продюсер DriveVector в DecisionHub-контуре same-node (разрыв 1) — но это уже выбор владельца решения, вердикт Мастера; (в) тело-параметры из body_state → BodySchema (разрыв 3) — мост соматики, по ADR-O-462 канон «физиология — параметры профиля».
