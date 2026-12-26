# PHYSICAL AGENCY ARCHITECTURE AUDIT

<!-- doc-drift: historical-snapshot (срез 25.12, V.0.5.4.9.1/7a6eb95; motion/ удалён ETKE Cleanup 29f7a1f5 — координаты motion-файлов — координаты эпохи) -->

**ENIGMA — Physical Agency & Movement Backend: архитектурная археология**

| Параметр | Значение |
|---|---|
| Репозиторий | https://github.com/4Um4/Enigma |
| Ветка / commit | `V.0.5.4.9.1_Сознание_и_секреты` / `7a6eb95` («Playtests r10/r11») |
| Режим работы | READ-ONLY. Код, документация и тесты не изменялись. |
| Исполнитель | GLM |
| Заказчик | ENIGMA / Chief Architect |
| Статусы выводов | VERIFIED / PARTIALLY VERIFIED / PROPOSED / UNVERIFIED / REJECTED |

**Легенда статусов:**
- **VERIFIED** — утверждение прослежено до конкретного файла и строки; наличие класса подтверждено живой цепочкой вызовов (не только декларацией).
- **PARTIALLY VERIFIED** — контур существует и вызывается, но часть заявленной функциональности мертва/не подключена.
- **PROPOSED** — оценка/гипотеза, не подтверждённая измерением; не выдаётся за benchmark.
- **UNVERIFIED** — не удалось установить по коду.
- **REJECTED** — предложение отвергнуто по результатам исследования (с обоснованием).

Все ссылки формата `файл:строка` даны относительно корня репозитория, если не указано иное.

---

## 1. Executive Summary

**Главный вывод аудита.** ENIGMA уже содержит ~70 % архитектурного скелета Physical Agency: единый источник истины координат (`npc_positions` в `scene_state`), авторитетный жизненный цикл перемещения (Traversal FSM с атомарным interrupt), планировщик с честной физикой проходимости (LocalTraversalPlanner), исполнение с Z-параболой прыжка (TraversalExecutionSystem), слои арбитража намерений (CommitmentArbiter, Spatial Intent Gate), детерминированный ГПСЧ (KernelRNG) и физиологический контур (BodyEngine). Путь к 3D Physical Agency — **не новый движок, а достройка недостающих звеньев поверх существующих контрактов**.

**Пять ключевых находок:**

1. **VERIFIED.** Живая система движения — дискретный конвейер `LifeEngine/DecisionHub → MacroMovementGoal → MovementEngine → TraversalProposal → active_traversals → TraversalExecutionSystem → npc_positions`. Параллельная подсистема непрерывной кинематики ETKE-IK (SteeringResolver, MotionIntegrator, CollisionAvoidance, velocity, exertion_level, stamina) — **мёртвая**: продюсер `drive_vector` не существует, контур no-op каждый тик (долг **COV-D27**, `docs/ENIGMA_ROADMAP_v4_12_WPS.md:1330`; единственный код по ключу — `npc.pop("drive_vector")` в `life_engine.py:700`).
2. **VERIFIED.** Тело сегодня — одна капсула (`BodyCapabilities`: radius 0.35, height 1.8, movement_speed 0.5 м/тик; `domain/traversal.py:71–79`). Составных коллайдеров нет, **но** таксономия функциональных зон тела уже существует в боевом контуре (`target_zone`: `leg_l/leg_r/arm_l/arm_r/torso_groin/head_eye_l…`, `domain/vital_state.py:181–182`, `models/delta_payloads.py:89`) — это готовая точка стыковки Humanoid Collider Rig без нарушения контрактов.
3. **VERIFIED.** Детерминизм заложен системно: KernelRNG `sha256(tick:npc_id:salt)` (`npc/kernel_rng.py:49–53`), фиксированный игровой шаг `GAME_TICK_INTERVAL_SECONDS = 10` (`core/constants.py:208`), md5-детерминированные snapshot_id (`models/world_snapshot.py`), AST-линтеры `lint_kernel_rng.py` / `lint_wall_clock.py`, replay с детекцией дрейфа 0.05 м. Физика тика не использует wall-clock. Единственный задокументированный DEBT — `_rng or random` в `combat_math.py` (MATH-8).
4. **PARTIALLY VERIFIED.** Выносливость наполовину построена: BodyEngine живёт и считает energy/hydration/nutrition/fatigue от нагрузки (`body_engine.py:36–58, 106–196`), но канал «движение дорожает» мёртв — `velocity` в `npc_positions` всегда (0,0) (живой писатель только обнуляющий `etke_braking`), поэтому WALK/RUN-детект нагрузки BodyEngine никогда не срабатывает (`body_engine.py:84–91`).
5. **VERIFIED.** Трёхуровневый Simulation LOD уже существует в зачатке: AdaptiveTickLoader (порог 12 NPC, вход — детерминированный `npc_count`, DET-1) переводит неактивные локации в режим «фазы 0–0.5 + персистенция» (`tick_orchestrator.py:1110–1146`). Комментарий кода говорит «пропускаем движение», фактически Phase 0 **включает** MovementEngine — расхождение «док vs код», которое надо легализовать.

**Главный архитектурный конфликт, требующий решения Мастера (§12):** судьба ETKE-IK (COV-D27). Требование «непрерывное физическое перемещение» из ТЗ нельзя удовлетворить, пока контур-претендент на эту роль мёртв, а его поля (velocity, exertion_level) заняты no-op писателями.

**Ограничения, наложенные ТЗ, соблюдены:** второй источник истины координат не вводится, DecisionHub не дублируется, решения в физический движок не переносятся, LLM в физический тик не попадает, новый Movement Engine не предлагается до проверки существующего (проверка выполнена — существующий конвейер признан каркасом целевой архитектуры), ragdoll в план не включён.

---

## 2. Текущее состояние Movement Backend

### 2.1. Две подсистемы движения — одна живая, одна мёртвая

**VERIFIED.** В репозитории сосуществуют два контура движения:

| Контур | Суть | Статус | Доказательство |
|---|---|---|---|
| **Traversal-конвейер** (дискретный, LOD0/LOD1) | Намерение → граф/A*+геометрия → TraversalProposal → FSM-транзит во времени → интерполяция координат | **ЖИВОЙ**, единственный исполнитель перемещений | Полная цепочка ниже; инвариант «LLM не может галлюцинировать движение без TraversalState» (`npc_tick_pipeline.py:1845–1847`) |
| **ETKE-IK** (непрерывная кинематика) | DriveVector → стиринг → интегратор позиций, velocity, exertion_level, стигмергия | **МЁРТВЫЙ** (no-op каждый тик) | Продюсер `drive_vector` отсутствует; `life_engine.py:700` — единственный код по ключу это `pop()`; долг COV-D27 (`docs/ENIGMA_ROADMAP_v4_12_WPS.md:1330`) |

### 2.2. Живая цепочка исполнения движения (VERIFIED)

```
[Фаза 0] LifeEngine.tick (phases/simulation.py:44)
   needs (hunger/shelter_urge/social_urge/fatigue; life_engine.py:1581–1627, порог 0.5)
   ├─ need_driven → MacroMovementGoal (reason="need_driven:hunger=…", prio 0.5→0.8)
   ├─ schedule   → MacroMovementGoal (reason="schedule:…", prio 0.6/0.9 relocation)
   ├─ random     → SpatialTargetIntent ANCHOR (5% шанс, prio 0.3)
   └─ exploration→ frontier (prio 0.45, по сигналу _unknown_route)
        ↓ Гейт ① CommitmentArbiter.enforce_for_intent (phases/simulation.py:124–129)
[Фаза 5] DecisionHub → proactive-интенты (approach/flee/seek_ally…)
   npc_tick_pipeline._resolve_reactive_movement (npc_tick_pipeline.py:1860+) — «хаб решает ЧТО, функция решает КУДА»
        ↓ Гейт ② CommitmentArbiter (phases/movement_bridge.py) + SpatialTargetResolver (ADR-O-330)
        ↓ (игрок: turn_pipeline.py:573–600 — MOVE только при BodyArbiter AUTHORIZED и WV not rejected)
MovementEngine.process_intents (movement_engine.py:140–678)
   1. Total Intent Arbitration: Reactive > Schedule > Social (S139.3, :154–193)
   2. Spatial Intent Gate B1: no-op collapse «уже на цели» (ADR-138, :94–138)
   3. Гейт B1.5: активный MOVING-traversal не прерывается без INTERRUPT-семантики (:203–283)
   4. Cross-location intercept: boundary-узел, boundary_dwell (BOUNDARY_DWELL_TICKS=2), personal route gate (:381–653)
   5. LOD0 микро: _resolve_micro_movement — KernelRNG(salt="movement_jitter") джиттер, collision_radius 0.8 (:731–808)
   6. LOD1 макро: _resolve_macro_relocation (:953–1202)
        ├─ svc.find_path = A* с евклидовой эвристикой и динамической стоимостью рёбер (spatial_service.py:515–610)
        └─ _compile_traversal_plan → LocalTraversalPlanner.compile_plan (local_traversal_planner.py:34–126)
             стены: WALL_CLEARANCE_BLOCKED; препятствия: TransitionTopologySolver.solve_jump_candidates
             (transition_topology_solver.py:21–71) + TraversalTransitionKernel.evaluate_transition
             (traversal_transition_kernel.py:22–69: OBSTACLE_TOO_HIGH / GAP_TOO_WIDE / MISSING_CAPABILITY)
             → TraversalPlan (WALK/JUMP-сегменты)
        ↓ duration_ticks = ceil(distance / movement_speed) (movement_engine.py:927–928)
        ↓ TraversalProposal (frozen, ADR-O-323; traversal_schema.py:114–138)
SceneChange(type=NPC_POSITION, field=position|local_position|body_heading, cause, traversal_proposal)
        ↓ orchestrator._apply_with_shadow_observation (phases/traversal.py:200–298)
   Dual Rail (ADR-O-201):
   1. build_snapshot ДО мутации (frozen, md5-id)
   2. EventCompiler.compile → ThickSceneChange (event_compiler.py:59–141; E1–E20, ghost-интерполяция,
      детерминированный jitter sha256 :926–943, проверка стен :945–972)
   3. ProjectionEngine.apply — тень пишет физику ДО legacy (ADR-O-204, projection_engine.py)
   4. SSM.apply_changes — АВТОРИТЕТ (scene_state_manager.py:964–1282)
      └─ build_traversal_dict(proposal) → transition PENDING→MOVING (fail-fast, traversal_schema.py:300–330)
      └─ active_traversals[npc_id] = traversal_dict (SSM apply_change:1089–1166)
   5. EquivalenceValidator — сравнение shadow vs legacy (классы дрейфа A–E)
        ↓
[Фаза 0.5] TraversalExecutionSystem.advance (tick_orchestrator.py:2863–2873 → TES.advance)
   elapsed ≥ duration → snap на финал, transition_traversal("COMPLETED"), position=node_id,
     boundary arrival → boundary_dwell (TES :87–136)
   иначе → _interpolate_path (TES :199–247): X,Y — линейно по длине пути;
     Z при JUMP-сегменте — парабола z(t) = 4·h·t·(1−t) (:236–239); WALK z=0
   → npc_positions[npc_id]["local_position"] = {x, y, z} (TES :144–152)
        ↓
[Фаза 2] SpatialEventDetector → NPC_MOVED / NPC_PROXIMITY_CLOSE/LEAVE (EventBus)
   (пороги 2.0 м / 3.5 м; spatial_event_detector.py:5–31, вызов tick_orchestrator.py:2196–2211)
        ↓ потребители: SocialSubscriber, CombatSubscriber→ImpactEngine, ReactionSubscriber,
          ObservationSubscriber (убеждения свидетелей через LOS-мембрану)
        ↓
[Фаза 10] SSM.save_scene_state (персистенция; S83.1: persist только в Phase 10)
```

### 2.3. Ключевые компоненты — фактическое назначение (VERIFIED)

| Компонент | Файл | Назначение | Статус |
|---|---|---|---|
| `TraversalExecutionSystem` | `services/spatial/traversal_execution_system.py:14–247` | Проекция TraversalState → local_position (Derived State). ADR-O-315: «движение — процесс во времени, координата — производная». Вызывается из Фазы 0.5 | Живой, ядро исполнения |
| `active_traversals` | `scene_state["active_traversals"]`, контракт `domain/traversal_schema.py:14–106` | FSM-запись транзита: path_waypoints, segment_modes, segment_arc_heights, speed, duration_ticks, status PENDING→MOVING→COMPLETED/CANCELLED | Живой; владелец удаления — SSM GC (ADR-O-363) |
| `npc_positions` | `scene_state["npc_positions"]` | SSOT координат: position (node_id), local_position {x,y,z}, velocity, exertion_level, body_heading, activity, intent… | Живой; игрок и NPC — единое пространство (actor-agnostic, ADR-O-314) |
| `MovementEngine` | `services/spatial/movement_engine.py:63–1208` | Слой 2 Execution: намерение → SceneChange. «Не принимает решений — только выполняет» | Живой |
| `LocalTraversalPlanner` | `services/spatial/local_traversal_planner.py:27–126` | Честная физика проходимости: стены/препятствия/WALK+JUMP. Физический запрет = HARD_REJECT, «A\* не имеет права отменить физический запрет» | Живой (movement_engine.py:904–906) |
| `SpatialService.find_path` | `services/spatial/spatial_service.py:515–610` | A\*, heapq, евклидова эвристика, динамическая стоимость рёбер (crowd×3, risk×4, light×2, blocked +50), LRU-кэш 128 | Живой |
| `EventCompiler` | `services/event_compiler.py` | SceneChange → ThickSceneChange (spatial/motion/boundary/traversal-контракты) | Живой (shadow-rail) |
| `ProjectionEngine` | `services/projection_engine.py` | Shadow-запись физики до legacy-apply (ADR-O-204) | Живой (dual-rail) |
| ETKE-IK (SteeringResolver / MotionIntegrator / CollisionAvoidance) | `services/motion/motion_pipeline.py` | Непрерывная кинематика: desired_v = max_v×intensity; lerp(current, desired, acc×dt); pos += v×dt | **Мёртвый** (COV-D27) |
| `AdaptiveTickLoader` | `services/adaptive_tick_loader.py` | Детерминированный LOD-переключатель (вход npc_count, не wall-clock) | Живой (DET-1) |
| `KernelRNG` | `services/npc/kernel_rng.py` | Детерминированный ГПСЧ sha256(tick:npc:salt), изоляция потоков по salt | Живой |

### 2.4. Исполнение MOVE и FOLLOW

**MOVE игрока — VERIFIED.** Текст → IntentCompressor (fast-path леммы, `phase_1_input.py`) → IntentDTO(MOVE) → `turn_pipeline.py:573–600`: гейт BodyArbiter AUTHORIZED + Windup Validation → `MacroMovementGoal(actor_id="player", reason="player_action:approach", priority=1.0)` → `pending_movement_intents` → Фаза 5 movement_bridge → общий конвейер MovementEngine. Второй путь: FAST_PATH_MOVE микро-снап (`tick_orchestrator.py:1717–1742`). Аватар игрока не двигается автономно (FIX-PLAYER-AGENCY, `npc_tick_pipeline.py:1882–1887`).

**FOLLOW — VERIFIED (отсутствие).** Отдельной системы FOLLOW нет. Единственное упоминание — whitelist вербализации `_movement_intents` (`npc_tick_pipeline.py:1820`). Фактическое «следование» = повторное решение APPROACH каждый тик DecisionHub'ом (без персистентного follower-контракта); глаголы игрока «следовать» маппятся в MOVE→APPROACH (`action_intent_bridge.py:31`). FOLLOW заявлен в роадмапе как W-TRACK паттерн, не реализован.

### 2.5. Тестовое покрытие движения (VERIFIED)

- Traversal-планирование: `backend/tests/sandbox/movement/test_traversal_planner.py` (WALK/JUMP, блокировки стенами/высотой, collision envelope), `test_movement_planner_contract.py`, `test_movement_lock_blocks_schedule_on_active_traversal.py`, pbt `test_spatial_and_traversal.py`, `test_adr_o323_boundary_arrival_traversal_proposal.py`.
- LOD0-коллизии: `test_lod0_collision_avoidance.py` (джиттер исключает stacking, ADR-056).
- Детерминизм: `micro/test_det1_lod_determinism.py`, `test_det2_state_checksum.py`, `test_det3_crash_recovery.py`, инварианты IPT (`inv_kernel_rng`, `inv_trav_zombie`, `inv_position_mutation`, `inv_pbt_spatial`, `inv_pbt_traversal`, `inv_npc_moves`).
- **Пробелы (VERIFIED):** юнит-тесты `motion_pipeline` (MotionIntegrator/SteeringResolver/CollisionAvoidance) отсутствуют; тестов stamina/exertion нет (grep `stamina|exertion` в tests — 0 совпадений). Это консистентно с мёртвостью контура ETKE.

---

## 3. Карта зависимостей

### 3.1. Пишущие и читающие стороны ключевых структур (VERIFIED)

```
npc_positions (SSOT, scene_state)
  ПИШУТ:  SSM.apply_change (NPC_POSITION/NPC_STATE/NPC_METADATA; scene_state_manager.py:1007–1202)
          TES.advance (local_position, :144–152)          ← единственный интерполятор
          S186 INJECT (tick_orchestrator.py:911–984)       ← кросс-локационный перенос
          Equivalence-тень ProjectionEngine (ADR-O-204)
  ЧИТАЮТ: WorldSnapshot (фото в начале тика, world_snapshot.py:110–125)
          BodyEngine (velocity→нагрузка; body_engine.py:84–91)
          SpatialEventDetector, ObservationSubscriber, SpatialQueryService (ADR-048)
          MovementEngine (позиция источника истины, НЕ intent.from_node_id:104)
          Фронтенд (world_snapshot_builder)

active_traversals (scene_state)
  ПИШУТ:  SSM.apply_change — через build_traversal_dict(proposal) ЕДИНСТВЕННЫЙ путь
          (traversal_schema.py:300–330 «Единственный разрешённый способ создания»)
          interrupt_traversal (CANCELLED; traversal_schema.py:192–273)
  GC:     SSM.gc_traversals — ЕДИНСТВЕННЫЙ владелец удаления (ADR-O-363;
          scene_state_manager.py:1284–1310; вызовы tick_orchestrator.py:1123 и после apply_changes)
  ЧИТАЮТ: TES.advance/resolve, EventCompiler (ghost-интерполяция), MovementEngine (гейт B1.5),
          npc_tick_pipeline (is_moving для LLM), WorldSnapshot

MacroMovementGoal / LocalSteeringGoal (Layer 4, интенты)
  ПРОИЗВОДЯТ: LifeEngine (need/schedule/random/exploration), DecisionHub→_resolve_reactive_movement,
          turn_pipeline (игрок), activity_lifecycle_service
  ПОТРЕБЛЯЕТ: MovementEngine.process_intents (инвариант «один Intent → один process_intents → одно
          будущее», processed-flag, movement_engine.py:288–298)

CommitmentRegistry (active_commitments, scene_state)
  ЗЕРКАЛА: mirror_traversal_materialized / interrupted / completed; sweep (orphan-детект)
  FSM: PROPOSED→COMMITTED→EXECUTING→{COMPLETED|FAILED|BLOCKED|INTERRUPTED|EXPIRED|CANCELLED}
          (domain/action_commitment.py:26–56; INTERRUPTED/FAILED требуют reason — №7)

spatial_walls / spatial_obstacles (scene_state)
  ПРОИЗВОДЯТ: graph_compiler._build_spatial_data (ADR-O-324 Single Spatial Authority;
          graph_compiler.py:739–850; двери режут стены, проём +0.5 м; препятствия −0.2 м зазор)
  ЧИТАЮТ:  SpatialService (is_segment_blocked), spatial_runtime (LOS), WorldSnapshot,
          LocalTraversalPlanner (через get_local_geometry)
```

### 3.2. Порядок фаз физического тика (VERIFIED)

`tick_orchestrator._run_core_phases` (`tick_orchestrator.py:896–1198`):

```
S186-инжект переносов → build tick_snapshot (md5) → W3 affordance shadow
→ PRE-TICK снапшот позиций
→ Фаза 0   simulation: LifeEngine → Гейт① → MovementEngine → apply(IDLE_SPATIAL)
            → Фаза 0.75 _process_traversals (completion-факты)
            → ETKE continuous motion (мёртв: no-op)
→ Фаза 0.6 sleep lifecycle
→ Фаза 0.5 idle services: TES.advance (интерполяция) + decay
→ _resolve_cross_location_transfers (PRE-TICK)
→ SSM.gc_traversals + CommitmentRegistry.sweep
→ [tick_fully=False → Фаза 10, return]      ← LOD-ветка
→ Фазы 1…1.1 (input), 4.1 willpower, 2 event bus, 3 memory, 4 pre-decision,
   5 decision (+movement_bridge), 6 post-decision, 7 windup, 8 drain,
   9 integration + 9.1 affective
→ _resolve_cross_location_transfers (POST-9) → Фаза 10 persistence → probes
```

Инкремент тика и продвижение времени — ровно один раз в `execute()` до цикла локаций (S1-FIX / INV-TICK-CARDINALITY / ADR-O-344: `tick_orchestrator.py:2887–2940`); `game_time_seconds` продвигается на `GAME_TICK_INTERVAL_SECONDS × time_scale` (кламп 1..50), инвариант INV-TIME-FREEZE.

---

## 4. Владение состояниями

### 4.1. Таблица владения (VERIFIED)

| Состояние | Единственный владелец (SSOT) | Механизм защиты |
|---|---|---|
| Координаты `position` (node_id) + `local_position` {x,y,z} | `scene_state["npc_positions"]` | Запись только через SceneChange→SSM; ATOMIC_GUARD против torn-write (`scene_state_manager.py:1015–1023`); INV-POSITION-MUTATION |
| Жизненный цикл перемещения | `active_traversals` + Traversal FSM | Создание только через `build_traversal_dict` (ADR-O-323); статусы только через `transition_traversal`; удаление только SSM GC (ADR-O-363) |
| Поведенческое владение | `active_commitments` + Commitment FSM | `build_commitment_dict` единственный способ; INTERRUPTED/FAILED требуют reason (№7); bounded history 10/NPC |
| Инвариант «одно намерение — одно будущее» | `processed`-флаг MacroMovementGoal | RuntimeError при двойной обработке («двойное будущее = телепортация», movement_engine.py:288–298) |
| Геометрия мира | graph_compiler → SpatialService (immutable после сборки, ADR-065) + scene_state-копии | Single Spatial Authority (ADR-O-324); SpatialFactory-кэш SHA-256 |
| Время | `scene_state["game_time_seconds"]` | Единственный инкремент — оркестратор (ADR-O-344); INV-TIME-FREEZE |
| Физиология | `body_state` (NPCState) | Writer-контракт StateApplicator; BodyEngine — pure calculator, никогда не пишет (Mutation Contract #3) |
| Случайность | KernelRNG-потоки per (tick, npc, salt) | AST-линтер `lint_kernel_rng.py` + инвариант inv_kernel_rng |

### 4.2. Важные нюансы владения

- **PARTIALLY VERIFIED.** `local_position` в момент транзита — производная (TES пишет), но между транзитами и для спящих NPC — сток (SSM пишет факты завершения, микро-снапы). Двойного источника нет: TES — единственный интерполятор; SSM применяет только дискретные факты. Контракт ADR-O-315 соблюдён.
- **VERIFIED (патология).** `_topology_version` — мёртвое поле: читается `getattr(svc, "_topology_version", 0)` в `movement_engine.py:844,930` и `event_compiler.py:828`, но **нигде не присваивается** — stale-detection ADR-O-323 фактически не работает. Реальная инвалидация — кэши SpatialFactory (SHA-256/mtime) и `_path_cache` по overlay-хешу.
- **VERIFIED (патология).** `velocity` / `exertion_level` в `npc_positions` — зарезервированный канал с мёртвым писателем (ETKE no-op) и живым обнулятелем (`etke_braking`, `phases/motion.py:54–66`). SSM принимает эти поля (`scene_state_manager.py:1184–1190`) — канал открыт для будущего физического состояния **без изменения контрактов**.

---

## 5. Математическая модель

### 5.1. Что уже реализовано (VERIFIED)

| Элемент ТЗ | Состояние | Доказательство |
|---|---|---|
| Vector3 | **Частично**: Pose(x,y,z) и `local_position {x,y,z}` есть; velocity — 2-кортеж (vx,vy) | `domain/traversal.py:22–25`; `phases/motion.py:158–166` |
| Скорость | Скаляр `movement_speed = 0.5` м/тик; `duration_ticks = ceil(distance/speed)` | `traversal.py:79`; `movement_engine.py:927–928` |
| Ускорение | Только в мёртвом ETKE: lerp-подход `t = acc·grip·dt` | `motion_pipeline.py:184–198` |
| Гравитация | **Нет** | Единственная вертикаль — парабола дуги прыжка `z(t)=4h·t(1−t)` (TES:236–239), она вычисляется аналитически, без интеграции |
| Масса | `body_mass` placeholder 1.0 — читается BodyEngine (`body_engine.py:104`), писателей нет (causality_manifest: «DEBT») | `body_engine.py:97–104` |
| Импульс / момент | **Нет** | grep по impulse: только `shock_impulse` боевого контура |
| Трение | `surface_grip` (0.8 зона / 0.0 вне) — только в мёртвом ETKE | `world_topology_provider.py:125–148`; `motion_pipeline.py:184` |
| Сопротивление | `drag_coefficient` + стигмергический `movement_density`-след — только в мёртвом ETKE | `world_topology_provider.py:162–163` |
| Столкновения | Только **предотвращение** (avoidance): CollisionAvoidance O(N²) (мёртвый), LOD0-джиттер с collision_radius 0.8 (живой), clearance-проверка в планировании (живая). Разрешения пересечений **нет** | `motion_pipeline.py:21–135`; `movement_engine.py:746–776`; `local_traversal_planner.py:41–56` |
| Разрешение пересечений | **Нет** — планирование не запускает транзит, если траектория пересекает стену/препятствие (HARD_REJECT) | `local_traversal_planner.py:44–48` |
| Опорная поверхность | **Нет** — z=0 всегда по завершении; floor не моделируется | TES:95 |
| Вертикальная составляющая | Только парабола прыжка; vertical_velocity отсутствует; `vertical_delta` вычисляется, но **не проверяется** (TODO, `traversal_transition_kernel.py:62`) | `transition_topology_solver.py:63` |
| Фиксированный timestep | **Да**: тик = 10 игровых секунд; ETKE-substep 0.1 с (мёртв); time_scale 1..50 умножает пройденную дистанцию, не dt | `constants.py:208,211`; `phases/motion.py:117–126` |

### 5.2. Масштаб координат (VERIFIED)

`world_distance`: «1 unit = 1 meter» (`spatial_service.py:737–743`). Радиус тела 0.35 м, скорость 0.5 м/тик = 0.05 м/игровую секунду (реальная ходьба ~1.4 м/с — текущая шкала на порядок медленнее, что согласовано с игровой шкалой времени 1 тик = 10 с и time-scale-перемоткой). `Obstacle.height` всегда 1.0 (дефолт), т.к. `graph_compiler` не передаёт `size.d` из карт — **данные о глубине препятствий теряются**, из-за чего проверка `obstacle_height > max_jump_height` вырождается (`spatial_service.py:166`; `traversal_transition_kernel.py:42–49`).

### 5.3. Детерминизм физического расчёта (VERIFIED)

1. **Delta time**: физика не использует wall-clock; единственный вход времени — `GAME_TICK_INTERVAL_SECONDS` (BodyEngine: «sole temporal input; no wall-clock», `body_engine.py:113–121`). Все `time.time/perf_counter` — телеметрия §15.2, AST-линтер `lint_wall_clock.py`.
2. **Порядок обновления систем**: иммутабельный конвейер `_run_core_phases` (A2-FIX v0.2: «NO mode, NO player branching»).
3. **Источники случайности**: в `services/spatial/` — **ноль** вызовов `random.*`. Единственная случайность движения — LOD0-джиттер на KernelRNG(salt="movement_jitter") (`movement_engine.py:742–744`). Jitter в EventCompiler — SHA-256, не RNG (`event_compiler.py:926–943`). Combat-броски: KernelRNG с SSOT-осью `scene_state["tick"]` (ADR-O-449). Осознанный DEBT: `_rng or random` в `combat_math.py` (MATH-8).
4. **Порядок обработки NPC**: TES итерирует `active_traversals` в порядке вставки без сортировки, но физика каждого NPC независима от других → результат не зависит от порядка. Порядок канонизирован там, где влияет: TaskScheduler сортирует по `(submit_tick, task_id)`; digest-тест DET-2 фиксирует независимость от PYTHONHASHSEED.
5. **Воспроизведение**: ReplayPlayer замораживает wall-clock (`time_freezer.py` патчит `time.time`), сбрасывает тик к записанному, сравнивает `local_position` с допуском 0.05 м, бросает `ReplayDriftError`. Ограничение: записанные interventions игрока пока не проигрываются (`replay_player.py:76`).

**Вывод (VERIFIED):** детерминированный физический расчёт возможен на текущем стеке без привлечения внешних библиотек; каркас (KernelRNG, снапшоты, replay, линтеры) уже принуждает к нему.

---

## 6. Humanoid Collider Rig feasibility

### 6.1. Существующие координатные модели NPC (VERIFIED)

1. **Навигационная**: `position` = node_id графа (семантическая истина) + `local_position` {x,y,z} (геометрическая производная).
2. **Кинематическое тело**: одна капсула `BodyCapabilities(radius=0.35, height=1.8, movement_speed=0.5, can_jump, max_jump_height=1.0, max_jump_distance=2.0)` — `domain/traversal.py:71–79`. Используется LocalTraversalPlanner (clearance, прыжки) и переносится внутри `MacroMovementGoal.body_capabilities` (`domain/movement.py:69`).
3. **Боевые зоны**: `InjuryDTO.target_zone` — дискретная таксономия `head_eye_l, head_neck, head_skull, torso_chest, torso_gut, torso_groin, arm_l, arm_r, leg_l, leg_r` (`models/delta_payloads.py:85–92`; веса зон `impact_engine.py:33–42`; функциональные группы `domain/vital_state.py:181–182`). **Форма хранения — по зонам, без координат.**
4. **Инвентарная топология**: `BodyTopology` (hands/belt/pockets/backpack/worn/hidden слоты с body_part-метками) — предметная, не физическая (`services/body/body_topology_service.py`; YAML `architecture/body_topology.yaml`).

### 6.2. Ответы на вопросы исследования

| Вопрос ТЗ | Ответ | Статус |
|---|---|---|
| 1. Существующие модели координат NPC | см. §6.1 — 4 модели, точки стыковки есть | VERIFIED |
| 2. Несколько коллайдеров на одно тело | Сейчас — один AABB/капсула. Препятствий в контрактах **нет**: `BodyCapabilities` — frozen dataclass, расширяется без ломки сигнатур; `get_local_geometry` и `solve_jump_candidates` принимают `body.radius` как единственный параметр огибающей | VERIFIED (отсутствие запрета) |
| 3. Локальные координаты частей тела | Хранения нет. Но есть всё для процедурной деривации: `local_position` + `body_heading` (atan2, пишется в npc_positions, `movement_engine.py:1178–1201`) + `posture` (standing/staggered/prone) + `KinematicProfile.stance_width` (мёртвое поле ETKE, `motion_core.py:92–95`) | PARTIALLY VERIFIED |
| 4. Индивидуальные размеры/параметры | `body_mass` (placeholder), `strength_score` (в BodyTopology), D&D-способности в архетипах (`_base_humanoid.json`), `injuries_by_zone` per NPC. Per-NPC переопределение BodyCapabilities **не используется** (все идут с дефолтом), но канал существует — `npc_state.py:1353–1359` восстанавливает body_capabilities из NPC-дикта | PARTIALLY VERIFIED |
| 5. Общая схема тела игрок+NPC | **Естественна**: игрок уже живёт в том же `npc_positions` (actor-agnostic actor_id, ADR-O-314), та же BodyCapabilities в его MacroMovementGoal, тот же конвейер. Раздельных моделей движения игрока и NPC сегодня нет — они уже едины | VERIFIED |
| 6. Переход к сочленённой физике | Механизма нет. Точки входа для активации по событию: MicroEvent-реакции (`POSTURE_CHANGED, FELL_TO_GROUND` — `reaction/micro_event.py:7–43`) и condition_engine уже умеют ронять тело (prone) | PARTIALLY VERIFIED (точки входа есть, механизма нет) |
| 7. Стоимость при 200+ телах | См. §11 — PROPOSED. Уже есть маркер: TODO «заменить brute-force O(N²) на Spatial Hash / KD-Tree при 100+ NPC» (`motion_pipeline.py:26–27`, долг COV-D30) | PROPOSED |

### 6.3. Режим A — Kinematic Humanoid (PARTIALLY VERIFIED feasibility)

**Вывод: реализуем без нарушения действующих контрактов движения.**

- Расширение `BodyCapabilities` таблицей частей (7 частей: Head/Torso/Pelvis/L-Arm/R-Arm/L-Leg/R-Leg) с per-part локальными смещениями (в системе координат тела: origin = pelvis, ось = body_heading) **не меняет** ни одного существующего вызова: LocalTraversalPlanner продолжает огибать по внешней капсуле (broadphase = текущий radius), части включаются только в narrowphase (боевое прицеливание по зонам, будущее покрытие укрытий).
- Прямая стыковка с боевым контуром: `target_zone` InjuryDTO уже является именованным списком частей — rig даёт зонам геометрию (AABB части в мировых координатах = локальное смещение × поворот heading + local_position), а бой даёт rig-у функциональные последствия (`locomotion_impairment`, `manipulation_impairment`).
- Данные для per-part поз: `local_position` + `body_heading` уже пишутся в SSOT; posture — в NPCState. Продукционная деривация поз частей — чистая функция, детерминированная по построению.

### 6.4. Режим B — Articulated Physics (PROPOSED / откладывается)

- Сочленённого тела в стеке нет; вертикальной динамики нет (§5); ragdoll явно исключён ТЗ (ограничение №9).
- Архитектурно корректная точка активации в будущем: событийная — «потеря равновесия/сильное столкновение» уже моделируется в Reaction-слое (STAGGERED, FELL_TO_GROUND, shock_impulse) без физики суставов. Рекомендация: держать режим B как **дальнюю фазу** за отдельным ADR, не смешивать с Mode A.
- **REJECTED** (в рамках этого исследования): предлагать немедленную интеграцию ragdoll/сочленённых тел — противоречит ограничению №9 ТЗ и требованиям детерминизма до появления фиксированного подшага физики.

---

## 7. Locomotion

### 7.1. Статус 11 целевых действий

| # | Действие | Статус | Доказательство / обоснование |
|---|---|---|---|
| 1 | Walk | **VERIFIED, реализовано** | Единственный живой режим; `TraversalMode.WALK`; `locomotion="WALK"` в traversal-контракте |
| 2 | Fast Walk | Не реализовано | Одна скорость на всех (§7.3) |
| 3 | Run | Не реализовано (каналы-призраки: BodyEngine load 0.9 при \|v\|>0.5 — мёртв из-за velocity=0; BodySchema.max_velocity — мёртвый ETKE) | `body_engine.py:84–91` |
| 4 | Sprint | Не реализовано | — |
| 5 | Sneak | Не реализовано | Dark Corner/освещённость есть (`light_level` в AffordanceVector и edge-cost `(1−light)×2` в A\*), но режима передвижения нет |
| 6 | Crouch | Не реализовано (posture: `standing, crouching, prone` объявлено в `KinematicProfile.posture` (`motion_core.py:92`), но контур мёртв; в живом condition_engine — только staggered/prone) | PARTIALLY VERIFIED (заявлено, мёртво) |
| 7 | Jump | **PARTIALLY VERIFIED**: планирование (JUMP-сегменты с проверкой высоты/дистанции), исполнение (парабола в TES), запись z. Но: vertical_delta не проверяется, obstacle.height всегда 1.0 (вырожденная проверка), прыжок «во время движения» не выделен — JUMP-сегмент может следовать за WALK-сегментом в одном плане, т.е. **кинематически возможен уже сегодня** | `local_traversal_planner.py:99–120`; TES:236–239 |
| 8 | Jump While Moving | Covered #7: multi-segment планы WALK→JUMP→WALK поддержаны контрактом segment_modes/segment_arc_heights (S131/S132.1/S134.1) | VERIFIED (контракт) |
| 9 | Landing | Не реализовано как отдельная фаза: snap z=0 без события приземления; реакции STAGGERED существуют в Reaction-слое как следствия урона | TES:87–98 |
| 10 | Falling | Не реализовано: вертикальной скорости и гравитации нет | §5 |
| 11 | Basic Obstacle Traversal | **VERIFIED, реализовано** для jump_over-препятствий: AABB → entry/exit-позы → JUMP-сегмент. climb_on/crawl_under/vault заявлены в `passability` объектов и `can_vault/can_climb` AffordanceVector, но не потребляются | `local_traversal_planner.py`; `world_topology_provider.py` |

### 7.2. Контракты Layer 4 (VERIFIED)

Действующие контракты Layer 4 для перемещений:
- **MacroMovementGoal / LocalSteeringGoal** (`domain/movement.py:37–111`) — с приоритетами (RANDOM 0.3 / NEEDS 0.5 / SCHEDULE 0.6 / REACTIVE 0.8), доменами (SURVIVAL/SOCIAL/ROUTINE/EXPLORATION), финальной семантической целью `final_location_id/final_node_id` (I-MV2) и `body_capabilities`.
- **TraversalProposal / MovementPlanResult** (ADR-O-323) — иммутабельный паспорт физического исполнения.
- **SpatialTargetIntent** (ADR-O-330) — семантическая цель с резолвом через SpatialTargetResolver.
- **ActionIntentBridge / Windup / CommitmentArbiter** (S203.2–S203.4, ADR-O-365) — приоритетный арбитраж и атомарный interrupt.

### 7.3. Разделение CAN ≠ WANT ≠ INTEND ≠ ATTEMPT ≠ SUCCESS (PARTIALLY VERIFIED)

| Ступень | Где живёт | Статус |
|---|---|---|
| **CAN** (физическая возможность) | BodyCapabilities + LocalGeometry + `is_capable` (Somatic Veto: pain/shock/обе руки) + HARD_REJECT планировщика | VERIFIED — существует и исполняется |
| **WANT** (желание) | LifeEngine needs / DesireSet / DecisionHub — «Desire не мутируется — остаётся immutable record'ом» (ADR-138) | VERIFIED |
| **INTEND** (решение) | MacroMovementGoal после гейтов арбитража + Commitment FSM (PROPOSED→COMMITTED) | VERIFIED |
| **ATTEMPT** (попытка) | TraversalProposal → active_traversals (PENDING→MOVING), commitment EXECUTING | VERIFIED |
| **SUCCESS** | traversal COMPLETED / commitment COMPLETED / FAILED с reason; EquivalenceValidator сверяет оба рельса | VERIFIED |

**Вывод (VERIFIED):** пятиступенчатое разделение фактически выдержано. Физическое исполнение не присваивает NPC желание: MovementEngine «не принимает решений — только выполняет» (`movement_engine.py:64–70`), а гейт B1.5 явно запрещает физике порождать новые намерения у NPC с активным MOVING-транзитом. **Единственная щель** — Spatial Intent Gate B1 «сворачивает» желание (no-op collapse, `movement_engine.py:118–126`): это фильтрация уже принятых интентов по факту «уже на цели», семантически допустимая, но она мутирует состав интентов до арбитра — при расширении locomotion её следует формализовать как часть арбитража, а не физики.

### 7.4. Скорость как архитектурная щель (VERIFIED)

Сегодня в системе **три несогласованных представления скорости**: `BodyCapabilities.movement_speed=0.5` (живое), `TRAVERSAL_DEFAULTS["speed"]=2.0` (`traversal_schema.py:30` — дефолт схемы, живыми писателями не используется), `BodySchema.max_velocity=2.0` (мёртвый ETKE). Введение режимов Walk/FastWalk/Run/Sprint/Sneak требует **одного** канального места: расширение `locomotion`-поля traversal-контракта (уже присутствует, всегда "WALK") + таблица множителей скорости в BodyCapabilities.

---

## 8. Stamina System

### 8.1. Что существует (VERIFIED)

**Физиологический контур BodyEngine — живой** (`services/body/body_engine.py`):
- **Energy** (0–100): расход `0.5 × load × body_mass × injury_cost`, восстановление `0.3 × (1−load)`, сон ×3 (`SLEEP_RECOVERY_MULTIPLIER`), `body_engine.py:36–58, 146–154`.
- **Fatigue** (0–100, инверсия energy, two-way износ): wear `0.25 × load × …`, recovery `0.1 × (1−load)`, `:165–174`.
- **Hydration / Nutrition** (one-way loss, «еда = действие»), `:156–163`.
- Нагрузка `load` из: coupling sleep (0.1) → velocity RUN 0.9 / WALK 0.7 (мёртвая ветка, §5) → строки активности (working 0.5, default 0.3), `:61–95`.
- Применение дельт — StateApplicator (единственный writer body_state), clamp 0–100.

**Сон** — самый проработанный контур: SleepOnsetResolver (intent+BED+settled+threat≤0.3), depth=(tick−onset)/20, пробуждение wake_pressure vs sleep_resistance=(fatigue/100)·0.4+0.05+depth×0.1, `sleep_lifecycle_service.py:39–89, 292–302, 375–413`.

**Травмы**: `injuries_by_zone`, хроническая боль, кровотечение по зонам/типам (`injury_processor.py:88–116`); влияние на движение — через СТОИМОСТЬ: `INJURY_LOCOMOTION_WEAR=1.0`, полное разрушение leg/groin-зон = ×2 стоимость движения (`body_engine.py:139–146`, закон №8 «pressure, не decision»). Это готовая модель «усталость от ран» без veto.

### 8.2. Соответствие целевой модели ТЗ

| Целевой параметр ТЗ | Источник в ENIGMA | Статус |
|---|---|---|
| Energy | `body_state.energy` (BodyEngine) | VERIFIED, живой |
| Fatigue | `body_state.fatigue` (BodyEngine) | VERIFIED, живой |
| Endurance | Отдельного поля нет; частично покрыто связкой energy/fatigue | PARTIALLY VERIFIED |
| Strength | D&D-способности архетипов (`_base_humanoid.json` abilities), `strength_score` BodyTopology (carry_capacity=STR×15) | PARTIALLY VERIFIED (не связано с движением) |
| Recovery | BASE_RECOVERY_RATE / fatigue recovery / сон ×3 | VERIFIED |
| **BodySchema.stamina** | Мёртвое поле: 0 читателей, 0 писателей | VERIFIED (мёртвое) |
| **exertion_level** | Пишется только мёртвым ETKE → всегда 0; потребителей геймплея нет | VERIFIED (мёртвое) |
| Переносимая нагрузка | **Encumbrance-домен полный, но отключён**: BodyTopology.encumbrance_level (NONE/LIGHT/MEDIUM/HEAVY), YAML-правила (15 фунтов/STR; штрафы скорости 10/20 футов) — не читаются никем | PARTIALLY VERIFIED (мёртвые данные) |
| Травмы | injuries_by_zone → cost-мультипликатор движения | VERIFIED, живой |
| Сон | SleepLifecycle + coupling ×3 | VERIFIED, живой |
| Питание | nutrition-stock + activity EAT (`activity_lifecycle_service.py:450–499`) | VERIFIED, живой |
| Поверхность | surface_grip/drag — только мёртвый ETKE | PARTIALLY VERIFIED (мёртвое) |
| Температура | Отсутствует (thermal_mass в AffordanceVector не заполняется; weather — только DTO/презентация) | VERIFIED (отсутствие) |

### 8.3. Вывод (VERIFIED)

Параллельную систему потребностей **создавать не нужно** — она уже есть (needs + body_state + BodyEngine + сон + травмы). Недостающие два моста:
1. **Мост «режим локомоции → нагрузка»**: заменить мёртвый velocity-детект BodyEngine чтением `locomotion`-поля активного traversal (одна точка, сохраняет «pressure через стоимость»).
2. **Мост «exertion/нагрузка → скорость»**: обратная связь stamina→movement_speed (замедление при истощении) — сегодня отсутствует полностью; должна быть реализована в планировщике как модификатор `movement_speed` в BodyCapabilities на входе в `duration_ticks`, чтобы остаться в контракте ADR-O-323.

---

## 9. Physical Interaction

### 9.1. Инвентаризация (VERIFIED)

| Механика ТЗ | Состояние в ENIGMA | Доказательство |
|---|---|---|
| Столкновение с персонажем | Событий НЕТ. Есть только avoidance (джиттер LOD0, CollisionAvoidance мёртв) — столкновения **предотвращаются**, не разрешаются и не публикуются | `movement_engine.py:746–776`; spatial_event_detector генерирует лишь NPC_MOVED/PROXIMITY |
| Толчок | Как механики НЕТ; леммы «толкнуть» → ATTACK (blunt-удар) | `intent_compressor.py:168–169` |
| Блокирование прохода | Интент `BLOCK_PATH` существует (базовый вес 0.15, бусты угрозы/репутации; только боевые роли), исполнение = **физическое стояние в ENTRANCE-узле**, без принудительного запрета прохода | `npc_intent_enum.py:32`; `npc_tick_pipeline.py:79`; вербализация «преградил дорогу» |
| Взаимодействие с дверями | Двери: FSM CLOSED/OPEN/LOCKED/BROKEN (`domain/object_fsms.py:101–116`), режут стены в геометрии, исключены из препятствий; boundary-«двери» между локациями: dwell 2 тика → S186-перенос | `graph_compiler.py:751–808`; `phases/traversal.py:51–155` |
| Падение | Постурные состояния (prone) есть, физики падения НЕТ | `condition_engine.py:120–146` |
| Потеря равновесия | STAGGERED/FELL_TO_GROUND как микрореакции на урон; расчёта баланса НЕТ | `reaction/micro_event.py:7–43` |
| Физическая невозможность действия | **Три живых механизма**: (1) HARD_REJECT планировщика (WALL_CLEARANCE_BLOCKED / OBSTACLE_TOO_HIGH / GAP_TOO_WIDE / JUMP_NOT_ALLOWED); (2) Somatic Veto `is_capable` (pain≥70 / shock≥0.7 / обе руки≥0.95); (3) range-gate боя (BODY_REACH_M+weapon_reach) | `local_traversal_planner.py`; `vital_state.py:229–247`; `combat_subscriber.py:173–193` |

### 9.2. Как физический результат становится причинным событием (VERIFIED)

Единственный путь: `SceneChange(cause=…)` → EventCompiler → **ThickSceneChange** {spatial: SpatialResolution, motion: MotionPlan, boundary: BoundaryResolution, traversal: TraversalContract} → (shadow: ProjectionEngine / validator: EquivalenceValidator) → SSM (авторитет) → Фаза 2: SpatialEventDetector → EventBus {NPC_MOVED, NPC_PROXIMITY_*, SOUND_BLEED} → подписчики (социальные, боевые, реактивные, эпистемические). Причинность строго однонаправлена: Python-движки — единственные писатели мира (`scene_change.py:9–14`).

Боевой контур: `ImpactIntentDTO(force, damage_type, target_zone, weapon_reach)` → ImpactEngine (контакт-модель D&D: margin → SOLID×1.0/PARTIAL×0.6/GLANCING×0.3; зональные модификаторы ×2 голова / ×2.5 пах; slash ×1.5 кровь) → InjuryDTO + PhysiologyPayload → StateDeltas → StateApplicator. **Масса/скорость в силе удара не участвуют** — force из семантики интенсивности действия (`impact_engine.py:122–234`).

### 9.3. Вывод

Контракт «физический результат = причинное событие» для перемещений и урона **работает** (VERIFIED). Для Physical Agency недостаёт **трёх типов событий, которых контур не эмитит**: столкновение (NPC↔NPC/игрок), принудительное смещение (толчок/опрокидывание), приземление. Архитектурно все три ложатся в существующую шину: ThickSceneChange уже несёт spatial+motion-контейнеры, SpatialEventDetector — парный детектор близости; расширяется реестром причин (закон №16 — мини-ADR на каждое расширение), без второго канала.

---

## 10. Simulation LOD

### 10.1. Существующий механизм (VERIFIED)

- **AdaptiveTickLoader** (`services/adaptive_tick_loader.py`): активация LOD при npc_count ≥ 12 в 5 тиках подряд, деактивация после 50 лёгких; вход — **детерминированное состояние мира, не wall-clock** (вердикт DET-1, ADR-O-302/§15; прежний вход duration_ms ломал replay).
- `should_tick_fully(location, active, connected)`: полностью тикают активная локация и её соседи по SpatialRegistry (`:61–71`).
- При `tick_fully=False` (`tick_orchestrator.py:1144–1146`) выполняются: снапшоты, **Фаза 0 (включая MovementEngine-движение расписанием!)**, 0.6 сон, 0.5 TES-интерполяция, кросс-локационные переносы, GC, replay-запись, Фаза 10. Пропускаются фазы 1–9.1 (память, решения, события, интеграция).
- Дополнительно: `MINOR_TICK_INTERVAL=3` — minor-NPC тикаются раз в 3 тика (`constants.py:168`); `boundary_dwell`/S186 — состояние NPC переживает смену локации **целиком** (entry переносится в RAM-очередь `_pending_transfers`, позиция реконструируется при инжекте).

### 10.2. Соответствие трём тирам ТЗ

| Тир ТЗ | Текущее состояние | Статус |
|---|---|---|
| Tier 1: полноценная физика в активной зоне | Да — активная локация и соседи тикают полностью | VERIFIED |
| Tier 2: упрощённая симуляция соседней зоны | Фактически = Tier 1 (соседи тикают полностью); отдельного «упрощённого» тира нет | PARTIALLY VERIFIED |
| Tier 3: абстрактная симуляция удалённых | Фаза-0-режим: движение расписанием/потребностями идёт, но без решений/памяти/событий. Это «абстракция поведения», не физики: физика та же дискретная | PARTIALLY VERIFIED |

### 10.3. Сохранение состояния и скачки при смене уровня (VERIFIED)

Ключевое свойство текущей архитектуры: **LOD не переключает представление состояния** — `npc_positions/active_traversals/body_state` живут в одном scene_state независимо от тира; LOD отсекает только вычислительные фазы. Поэтому «скачков состояния при смене уровня детализации» сегодня не существует по построению: перевод локации в phase-0-режим и обратно не меняет ни одного поля. Асимметрия только в **причинной плотности событий** (NPC_MOVED/PROXIMITY и решения не публикуются в фоновых локациях) — это и есть точка будущего контракта «Tier-3 catch-up» (легализация при возврате в Tier 1).

**Вывод:** трёхтировая модель ТЗ реализуема как **формализация существующего поведения**, а не новая система: Tier 2 = rate-limit физики соседей (сейчас полные тики), Tier 3 = текущий phase-0-режим + контракт догоняющей проекции при активации.

---

## 11. Производительность

**Достоверных benchmark'ов движения/тика НЕ СУЩЕСТВУЕТ.** Прогоны `reports/probe_v2/` — LLM-бенчмарки (latency/VRAM моделей), к физике отношения не имеют. Все числа ниже — **PROPOSED** (аналитическая оценка по сложности алгоритмов из кода; не выдаётся за измерение).

### 11.1. Сложности контуров (VERIFIED — сами алгоритмы)

| Контур | Сложность | Комментарий |
|---|---|---|
| TES.advance | O(T·W) за тик (T — активные транзиты, W — waypoints) | Чистая арифметика; сглаженный путь ~2–6 точек; при T=200 ≈ 1.2k операций интерполяции — пренебрежимо |
| A\* find_path | O(E·log V) на вызов + кэш LRU-128 | Вызывается на каждый **новый** макро-интент, не каждый тик; overlay-хеш инвалидирует кэш только при изменении сцены |
| Локальное планирование | O(G) — стены+препятствия в радиусе 15 м | `get_local_geometry` фильтрует по perception_radius |
| LOD0-джиттер | O(K·N) до 10 попыток × все NPC | при 240 NPC ≤ 2.4k проверок дистанции |
| CollisionAvoidance (ETKE, мёртв) | **O(N²)** — прямой маркер в коде: «заменить на Spatial Hash / KD-Tree при 100+ NPC» | `motion_pipeline.py:26–27`, COV-D30 |
| BodyEngine | O(N) линейный проход | pure calculator, ~10 операций на NPC |
| SpatialEventDetector | O(N²) парные дистанции (пороги близости) | детектор событий Фазы 2 |
| Snapshot-копия | O(N) двухуровневая копия (S268-АТАКА6, deepcopy устранён) | 4 структуры на тик |

### 11.2. Оценка стоимости по сценариям ТЗ (PROPOSED)

Базовые посылки: N NPC в локации, доля движущихся NPC ~30–60% (фиксируется зондом при необходимости), Python/тико-центричная архитектура (один тик = батч, не кадр).

| Сценарий | Физические тела (TES) | Составные коллайдеры (7×N, broadphase-капсула) | Столкновения (pairwise) | Навигация (A\*) | Выносливость | События | Общая оценка |
|---|---|---|---|---|---|---|---|
| 20 NPC | ~20·W | 140 AABB-фейдов, narrowphase по требованию | 190 пар | < 6 новых путей/тик (кэш) | 20 строк | 190 пар детектора | Лёгкая; LOD уже активируется (порог 12) |
| 80 NPC | ~80·W | 560 | 3.2k пар | ~12 путей | 80 строк | 3.2k пар | Умеренная; основной риск — O(N²) парных детекторов, а не физика тел |
| 200 NPC | ~200·W | 1.4k | 19.9k пар | ~30 путей | 200 строк | 19.9k пар | Заметная; **без spatial hash парные O(N²) контуры становятся доминирующими**; TES остаётся дешёвым |
| 240 NPC | ~240·W | 1.7k | 28.7k пар | ~36 путей | 240 строк | 28.7k пар | Верхняя граница; обязательны: spatial hash для парных проверок, LOD Tier-2/3 для неактивных локаций, batch-детектор событий |

**Ключевой вывод (PROPOSED):** масштабирование упирается **не в тела и не в навигацию**, а в три O(N²)-контура (парный детектор близости, avoidance-джиттер в худшем случае, потенциальный narrowphase при попарном применении). Все три имеют одинаковое решение — uniform grid / spatial hash поверх `npc_positions` (единый SSOT делает его тривиальным: один индекс над уже существующими координатами). Режим A Kinematic Humanoid добавляет O(7N) памяти и O(N) фейдов за тик — на порядок дешевле парных контуров; **режим B (Articulated) при 200+ телах без подшага и solver'а не оцениваем — REJECTED для этой фазы**.

### 11.3. Требуемые измерения перед фазой масштабирования (PROPOSED)

1. Зонд тика: разбивка duration_ms по фазам (0/0.5/2/5/10) — телеметрия §15.2 уже пишет длительности, нужен только разрез по фазам.
2. Счётчики: активных traversals, новых A\*-вызовов, cache hit-rate, пар детектора.
3. Нагрузочный прогон 200+ NPC на песочнице `mass_traversal` (drift_laboratory уже умеет сценарий — инфраструктура готова).

---

## 12. Архитектурные конфликты

Зафиксированы как есть — **не исправлялись** (READ-ONLY). Каждому конфликту предложены варианты решения для решения Мастером.

| # | Конфликт | Факты (файл:строка) | Варианты решения (для архитектора) |
|---|---|---|---|
| К-1 | **Мёртвая ETKE-IK vs требование непрерывности.** ТЗ требует «непрерывного физического перемещения», а единственный претендент на непрерывную кинематику — no-op (COV-D27) | `phases/motion.py:50–51` (reader); `life_engine.py:700` (pop); roadmap:1330 | (a) оживить: продюсер drive_vector из TraversalState (интерполяция внутри тика, сэмплы по ETKE_IK_SUBSTEP_DT); (b) захоронить: признать дискретность тика достаточной и строить непрерывность как подшаг внутри TES; (c) гибрид: подшаг-дискретизация TES + ETKE-алгоритмы как библиотека. Решение = мини-ADR, до любых работ |
| К-2 | **Три несогласованных представления скорости** (0.5 / 2.0 / 2.0) | `traversal.py:79`; `traversal_schema.py:30`; `motion_core.py:59` | Один канальный источник: locomotion-enum в traversal-контракте × таблица множителей в BodyCapabilities; TRAVERSAL_DEFAULTS["speed"] вывести из BodyCapabilities |
| К-3 | **Канал velocity/exertion занят мёртвым писателем.** Любая новая физика скорости обязана либо оживить ETKE-писателя, либо заменить его — иначе двойной писатель | `phases/motion.py:54–66, 158–176`; SSM принимает поля (`scene_state_manager.py:1184–1190`) | Решается внутри К-1; до решения новые писатели velocity ЗАПРЕЩЕНЫ (иначе два писателя одного поля) |
| К-4 | **`Obstacle.height` всегда 1.0** — данные глубины size.d из карт не проходят в геометрию; проверка прыжка по высоте вырождена | `spatial_service.py:166`; graph_compiler не передаёт `size.d` | Расширение `_build_spatial_data`: прокинуть size.d → Obstacle.height (обратная совместимость: отсутствие d = 1.0) |
| К-5 | **`_topology_version` мёртв** — stale-detection ADR-O-323 не работает | читается `movement_engine.py:844,930`, не присваивается нигде | (a) инкремент при сборке SpatialFactory + инвалидация кэша; (b) убрать поле и ADR-O-323-контракт (осознанно) |
| К-6 | **Две модели усталости перекрываются**: body_state.fatigue (живая) vs exertion_level в npc_positions (мёртвая) vs BodySchema.stamina (мёртвая) | `body_engine.py:52–53`; `motion_pipeline.py:242–260`; `motion_core.py:64` | Один SSOT: body_state.fatigue; exertion_level — удалить или сделать read-only проекцией для фронта; stamina — захоронить |
| К-7 | **Encumbrance-домен мёртв** при живом BodyEngine — переносимый вес не влияет ни на скорость, ни на стоимость | `domain/body.py:219–232`; YAML :143–152; потребителей 0 | Мост: encumbrance_level → модификатор movement_speed + load-множитель BodyEngine (обе точки уже существуют) |
| К-8 | **Ложный комментарий LOD**: «пропускаем тяжёлые фазы (память, решения, движение)» — фактически движение Фазы 0 в LOD-локациях продолжает работать | `tick_orchestrator.py:1142–1146` vs `phases/simulation.py:18–214` | Легализовать в документации: Tier-3 = физиология+движение расписанием без решений/событий; либо действительно гасить движение (отдельное решение — влияет на дальних NPC) |
| К-9 | **Combat force не физичен**: сила удара из семантики, не из массы/скорости | `impact_engine.py:122–234`; ImpactIntentDTO.force | При Physical Agency: force ← f(body_mass, относительная скорость, зона) — через тот же ImpactIntentDTO, без смены контракта |
| К-10 | **BLOCK_PATH не является физическим барьером** — только поза «стоять во входе» | `npc_tick_pipeline.py:79` | Вариант: spatial-occupancy проверка в планировщике (узел занят блокирующим телом → path_cost+reserved) — инфраструктура резерва узлов в A\* уже есть (`resolve_node` учитывает reserved) |
| К-11 | **`vertical_delta` не проверяется** в прыжковом ядре при живом поле в TransitionCandidate | `traversal_transition_kernel.py:62` (TODO) | Заполнить после К-4 (честные высоты) — одно место, формула уже выбрана (сравнение с max_jump_height/дистанцией) |
| К-12 | **`random.Random` fallback в combat_math** (MATH-8) — единственная дыра детерминизма | `combat_math.py:59+` | Передать KernelRNG из всех вызовов; до этого помечен как DEBT (уже в реестре долгов) |

---

## 13. Рекомендуемая целевая архитектура

**Принцип: ни одной новой системы движения.** Расширяются существующие контракты в точках, которые аудит показал свободными (мёртвые поля, зарезервированные каналы, точки расширения в схемах). Все слои сохраняют действующих владельцев состояния.

```
┌─────────────────────────── COGNITION (не трогаем) ──────────────────────────────────┐
│ LifeEngine needs / DesireSet / DecisionHub / CommitmentArbiter — WANT/INTEND как есть│
└────────────────────────────────────────┬────────────────────────────────────────────┘
                                         ↓ MacroMovementGoal / LocalSteeringGoal (Layer 4; опционально locomotion_request)
┌─────────────────────────── LOCOMOTION KERNEL (расширение) ─────────────────────────┐
│ ① LOCOMOTION MODES: enum {WALK, FAST_WALK, RUN, SPRINT, SNEAK, CROUCH, JUMP}         │
│    в traversal-контракте (поле locomotion уже существует) + таблица множителей        │
│    скорости/нагрузки в BodyCapabilities (per-NPC конфиг — канал уже есть)             │
│ ② KINEMATIC SUBSTEP (решение К-1): TES интерполирует внутри тика с фиксированным     │
│    dt (детерминированный подшаг, сэмпл-позиция для коллизий/фронта)                   │
│ ③ STAMINA BRIDGE: BodyEngine.load ← traversal.locomotion (вместо мёртвого velocity);│
│    energy/fatigue → модификатор movement_speed (pressure через стоимость, закон №8)  │
│ ④ VERTICAL CHANNEL: vertical_velocity + gravity в расширении traversal-контракта;   │
│    z уже течёт через local_position; landing/falling — события Фазы 2                 │
└────────────────────────────────────────┬────────────────────────────────────────────┘
                                         ↓ TraversalProposal (ADR-O-323, без изменений)
┌─────────────────────────── BODY MODEL (режим A) ────────────────────────────────────┐
│ ⑤ HUMANOID RIG (kinematic): BodyCapabilities.body_parts[7] — локальные смещения      │
│    в системе тела (origin=pelvis, ось=body_heading), размеры per-part;                │
│    broadphase = внешняя капсула (совместимо с LocalTraversalPlanner без изменений);   │
│    narrowphase = части (боевые target_zone уже совпадают с именованием rig-у)        │
│ ⑥ Игрок и NPC — одна схема (уже actor-agnostic); per-NPC параметры через NPC-дикт    │
│    (npc_state.py:1353–1359 — канал существует)                                       │
└────────────────────────────────────────┬────────────────────────────────────────────┘
                                         ↓ SceneChange (расширение реестра причин, закон №16)
┌─────────────────────────── PHYSICAL EVENTS (расширение) ───────────────────────────┐
│ ⑦ НОВЫЕ ТИПЫ СОБЫТИЙ (мини-ADR на реестр): COLLISION (NPC↔NPC/игрок), SHOVE            │
│    (принудительное смещение как ImpactIntent), LANDING, BLOCK_OCCUPIED;               │
│    эмиттеры: TES-подшаг (коллизии сэмплов), SpatialEventDetector (парные),            │
│    планировщик (BLOCK_OCCUPIED); потребители — существующие подписчики                │
│ ⑧ FORCE BRIDGE (К-9): ImpactIntentDTO.force ← f(body_mass, Δvelocity, зона)           │
└────────────────────────────────────────┬─────────────────────────────────────────────┘
                                         ↓
┌─────────────────────────── SIMULATION LOD (формализация) ──────────────────────────┐
│ ⑨ Tier 1 (активная локация): полный тик + подшаг физики (①②)                          │
│ ⑩ Tier 2 (соседи): полный тик, физика с пониженной частотой подшага                   │
│    (rate-limit — детерминированный: каждый k-й тик, не wall-clock)                     │
│ ⑪ Tier 3 (удалённые): текущий phase-0-режим + контракт catch-up при активации         │
│    (легализация К-8); состояние — единый scene_state, скачков нет по построению        │
│ ⑫ SPATIAL HASH поверх npc_positions для всех парных O(N²)-контуров (COV-D30)          │
└───────────────────────────────────────────────────────────────────────────────────────┘
```

**Что НЕ входит в целевую архитектуру (REJECTED / вне рамок):**
- Второй источник истины координат, дубль DecisionHub, решения в физике, LLM в физическом тике, независимые модели игрока/NPC, новый Movement Engine, полноценный ragdoll (ограничения №1–9 ТЗ; подтверждено аудитом — существующий конвейер достаточен как каркас).
- Внешний физический движок (Bullet/PyBullet и т.п.) — **REJECTED на этой фазе**: аудит показал, что потребности (2.5D-навигация на графе, детерминизм, тик 10 с, масштаб ≤ 240 тел) покрываются собственными средствами; интеграция стороннего решателя — отдельное исследование после фаз ①–⑤, если возникнут потребности (многосвязные тела, stacked-коллизии), которых текущая модель не осилит.

---

## 14. Поэтапный план реализации

Детальный план с шагами, владельцами, критериями готовности и рисками вынесен в отдельный документ: **`docs/audit/PHYSICAL_AGENCY_BUILD_MAP.md`** (пошаговая карта построения для архитектора). Сводка фаз:

| Фаза | Содержание | Зависимости | Критерий готовности |
|---|---|---|---|
| **Фаза 0** | Архитектурный вердикт К-1 (ETKE: оживить/захоронить) + мини-ADR | — | ADR принят, COV-D27 закрыт |
| **Фаза 1** | Locomotion Modes (①): enum + таблица скоростей/нагрузок, per-NPC конфиг | Ф0 | NPC ходит WALK/FAST_WALK/RUN с разной длительностью транзитов; тест множителей |
| **Фаза 2** | Stamina Bridge (③): load из locomotion, замедление при истощении; захоронение stamina/exertion-дублей (К-6) | Ф1 | BodyEngine получает нагрузку режима; тест «истощённый NPC медленнее»; exertion_level = проекция |
| **Фаза 3** | Кинематический подшаг (②) + spatial hash (⑫): сэмпл-позиции в тике, детерминированный подшаг | Ф0 | Replay-дрейф = 0 на прогоне mass_traversal; пейрвайз O(N) по индексу |
| **Фаза 4** | Vertical Channel (④): vertical_velocity, gravity, landing/falling-события; фикс высот препятствий (К-4, К-11) | Ф3 | Прыжок с проверкой vertical_delta; событие LANDING в шине |
| **Фаза 5** | Humanoid Rig Mode A (⑤⑥): 7 частей, деривация поз, narrowphase, стыковка с target_zone | Ф3 | Попадание по части тела меняет зону InjuryDTO; broadphase не изменился |
| **Фаза 6** | Physical Events (⑦⑧): COLLISION/SHOVE/BLOCK_OCCUPIED; force из массы/скорости | Ф3, Ф5 | Толчок смещает цель и виден наблюдателям; EquivalenceValidator без D/E-дрейфа |
| **Фаза 7** | LOD-формализация (⑨⑩⑪): Tier-2 rate-limit, Tier-3 catch-up, легализация К-8 | Ф3 | Смена тира не меняет поля NPC (инвариант); телеметрия по фазам тика |
| **Фаза 8** | Производительность: зонды, нагрузочные прогоны 20/80/200/240, калибровка NPC_LOAD_THRESHOLD | все | Benchmark-таблица заменяет PROPOSED-оценки §11 |

---

## 15. Риски и нерешённые вопросы

| # | Риск/вопрос | Статус | Комментарий |
|---|---|---|---|
| Р-1 | Судьба ETKE-IK (К-1/COV-D27) — блокирует Фазы 1–4 | UNVERIFIED (требует решения Мастера) | Без вердикта любые работы по «непрерывности» создадут второго писателя velocity |
| Р-2 | Двойной писатель velocity/exertion при неосторожном оживлении | Риск | Писатели «закрыты» pop-веткой ETKE; контракт единственного писателя нужно закрепить в ADR |
| Р-3 | Replay-дрейф от подшага: суммирование float-погрешности | Риск (митигируется) | Округление до 3–4 знаков (прецедент round в BodyEngine), допуск 0.05 м уже в ReplayPlayer |
| Р-4 | Tier-3 NPC «выпадают из причинного поля» наблюдателей | Открытый вопрос | NPC_MOVED не публикуется в фоновых локациях — при catch-up нужен механизм синтеза событий без фабрикации прошлого (кандидат: L1-хроника как источник) |
| Р-5 | Ложность высот препятствий (К-4) делает прыжковую физику номинальной | VERIFIED | Без фикса данных карт Фаза 4 частично декоративна |
| Р-6 | Порог LOD=12 NPC уже достижим текущими кампаниями; поведение при 20+ NPC в одной локации не измерялось | PROPOSED | Нагрузочный прогон (Фаза 8) должен предшествовать финальной калибровке |
| Р-7 | Combat-сила из семантики (К-9) — физизация ломает баланс боев | Открытый вопрос | Требуется калибровочная таблица (прецедент CALIBRATION_CANDIDATE, ADR-O-383) |
| Р-8 | FOLLOW как персистентный контракт отсутствует — «следование» = APPROACH-маятник | VERIFIED | Запланирован W-TRACK; не критичен для Physical Agency, но нужен для «прыжков во время следования» |
| Р-9 | Тестовый пробел: motion_pipeline и stamina не покрыты | VERIFIED | Побочный эффект мёртвости контуров; Фаза 2 обязана принести тесты |
| Р-10 | Расширение реестра причин SceneChange (закон №16) — каждый новый cause = мини-ADR | Процессный | COLLISION/SHOVE/LANDING потребуют мини-ADR; закладывать в планирование |

---

## Приложение А. Сводная таблица VERIFIED-положений

Все позиции ниже проверены по живым цепочкам вызовов (не по наличию классов):

1. Дискретный traversal-конвейер — единственное живое перемещение; TES вызывается в Фазе 0.5 (`tick_orchestrator.py:2863–2873`).
2. `npc_positions`/`active_traversals` — SSOT с защитой от torn-write, единственным интерполятором (TES) и единственным GC (SSM, ADR-O-363).
3. TraversalProposal — единственный путь создания транзита; `build_traversal_dict` — единственный материализатор; FSM-переходы — единственный способ смены статуса.
4. A\* с евклидовой эвристикой и динамическими стоимостями; физический запрет планировщика выше A\* (HARD_REJECT).
5. Прыжок: планирование WALK+JUMP сегментами, параболическое z в исполнении, z пишется в SSOT.
6. KernelRNG sha256(tick:npc:salt) во всех живых контурах; в spatial — ноль `random.*`.
7. ETKE-IK мёртв (COV-D27): velocity/exertion_level/stamina — поля с мёртвыми/нулевыми писателями.
8. BodyEngine жив: energy/hydration/nutrition/fatigue от нагрузки; сон ×3; травмы — через стоимость.
9. Зоны боевых травм — готовая таксономия humanoid-частей без геометрии.
10. LOD: AdaptiveTickLoader с детерминированным входом (npc_count), phase-0-режим для неактивных локаций (движение в нём продолжается — расхождение с комментарием).
11. Dual-rail: shadow-компиляция ThickSceneChange + авторитетный SSM + EquivalenceValidator.
12. Три механизма физической невозможности: HARD_REJECT планировщика, Somatic Veto (is_capable), range-gate.
13. Игрок и NPC — единый конвейер движения (actor-agnostic), аватар без автономного flee.
14. FOLLOW как контракт отсутствует; толчок отсутствует (маппинг в ATTACK).
15. ReplayPlayer: заморозка wall-clock, допуск дрейфа 0.05 м; interventions пока не воспроизводятся.

---

*Аудит выполнен в режиме READ-ONLY по ветке `V.0.5.4.9.1_Сознание_и_секреты` (commit `7a6eb95`). Сопутствующий документ: `docs/audit/PHYSICAL_AGENCY_BUILD_MAP.md` — пошаговая карта построения.*
