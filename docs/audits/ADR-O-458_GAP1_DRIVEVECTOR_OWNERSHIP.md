# ADR-O-458 — Gap 1: DriveVector Ownership & Producer Contract (разведка, реализация запрещена)

<!-- doc-drift: historical-snapshot (срез до ETKE Cleanup; motion-файлы удалены 29f7a1f5) -->

> **СТАТУС ПОСЛЕ ВЕРДИКТА МАСТЕРА (2026-12-26): CLOSED BY ARCHITECTURAL DECISION — NO PRODUCER REQUIRED.**
> Самостоятельный producer DriveVector НЕ СОЗДАЁТСЯ; DriveVector — временное внутреннее вычислительное представление будущего Locomotion Controller, не самостоятельное намерение NPC. Архитектура трёх уровней: (1) Decision Intent — DecisionHub/LifeEngine; (2) Locomotion Execution — будущий единый Locomotion Controller; (3) Physical Result — Physical Backend/Book of World (SSM — единственный писатель). Инварианты: контроллер не волит и не конкурирует с хабом; отмена/supersede — только через существующий арбитраж; векторы — не SSOT; нет цели — нет команды; backend определяет фактическое перемещение; невозможность исполнения передаётся наверх как результат, но не даёт контроллеру менять цель; RNG — только изолированный детерминированный механизм (KernelRNG). Gap 1 не считать реализованным физическим контроллером. Locomotion Controller — NOT IMPLEMENTED.

> **Статус:** факты — VERIFIED; рекомендуемая схема — PROPOSED (решение за Мастером). Код не менялся.
> **База:** HEAD `a6909f13` (Step A проекция velocity/exertion — PARTIALLY VERIFIED).

## 1. Разведка (все координаты на HEAD a6909f13)

### 1.1 Определение DriveVector — `app/domain/motion_core.py:70–80`
Frozen dataclass: `direction (dx, dy)`, `intensity (0–1)`, `primitive ∈ {APPROACH, FLEE, RETREAT, SOCIAL_DRIFT}` (`motion_core.py:16–22`). Докстринг: «Вектор давления (замена MovementIntent для микро-уровня). Решение NPC, переведённое в направленный вектор желания. Отсутствие жёсткой цели (target_node) — тело само ищет путь в поле возможностей».

**Семантика — УТВЕРЖДЕНА, не UNVERIFIED:** это **Decision Intent**-уровень (воля-давление), согласован с законом L5.1 DRP (ADR-O-208, ADR-реестр :66–69): `EffectiveDrives = Projection(L0, L1, Context)`, L3-эфемерки «живут 1 тик», табу на персистенцию L3; и с Motion Router (`life_engine.py:66–71`): same-node цель → DriveVector (микро), разные узлы → MovementIntent (макро). Это НЕ Locomotion Command (команду телу отдаёт контроллер) и НЕ Physical State (его владеет SSM).

### 1.2 Все читатели/писатели DriveVector
| Роль | Точка | Статус |
|---|---|---|
| Писатель | **отсутствует (0)** | замысел не реализован нигде |
| Уничтожитель | `life_engine.py:700` (`npc.pop("drive_vector")`, каждый тик) | живой |
| Читатель | `motion.py:50` (ETKE_CONTINUOUS, Фаза 0 после traversals) | живой, всегда видит None → тормоз |
| Конструкторы в тестах | 0 | замысел не тестировался |

Комментарий-отсылка `life_engine.py:697–700`: «если DecisionHub не сгенерировал новый, NPC должен остановиться (нет давления = нет движения, ADR-O-208 L3-P1)» — DecisionHub в коде DriveVector не создаёт (0 вхождений).

### 1.3 Путь решения о перемещении в DecisionHub (тяжёлый тик)
Фаза 5 `run_pipeline` (`tick_orchestrator.py:2761`) → `tick_mutation` → сборка `ctx.movement_intents` (`build_npc_contexts_from_intents`, :2786) → **CAUSAL_BRIDGE** `process_movement_intents` (`movement_bridge.py:73–214`, вызов :2795): резолв семантической цели `SpatialTargetResolver` (`resolve_target_intent` :29–70: NAV_NODE = макро-интент с заполненным `target_node_id`; LOCAL_POSITION = микро-цель → создаётся `LocalSteeringGoal`) → Гейт② `CommitmentArbiter` для макро (:180) → DRF-overlay (:200) → `MovementEngine.process_intents` → SSM.

### 1.4 DecisionHub → LifeEngine → Movement Intent
Фаза 6 post_decision пишет `StateDeltas.intent` → npc-dict `intent` (`npc/tick_pipeline.py:1118`-контур; сцена-SSOT дубль: `scene_state["npc_intents"]`, `simulation.py:143`). LifeEngine следующего тика смешивает персистентное решение с расписанием/потребностями («воля — инерция», L5 ADR-031: потребности 0.8 > schedule 0.6) и порождает `MacroMovementGoal` (`domain/movement.py:37–77`: actor_id, target_intent, intent_type, domain, priority, final_*, body_capabilities, processed-инвариант).

### 1.5 Movement Intent → Locomotion → Physical Backend (текущее состояние)
`MovementEngine.process_intents` (`spatial/movement_engine.py:140+`): арбитраж S139.3 (:154–193 — Reactive(flee/combat) > Schedule > Social; проигравшие микро-инты Social удаляются) → `_spatial_intent_gate` (:198 — Desire→Commitment, ADR-138: единственное место) → лок-гейт B1.5 (:203–219 — MOVING traversal не прерывается без INTERRUPT) → `_process_single_intent` (:759–774):
- **MacroMovementGoal** → `_resolve_macro_relocation` → TraversalProposal → `SceneChange(position, traversal_proposal)` → SSM FSM NEW→MOVING; TES (`traversal_execution_system`) интерполирует `local_position` каждый тик (фактическая локомоция сейчас — TES-интерполяция) → COMPLETED snap.
- **LocalSteeringGoal** → `_resolve_micro_movement` (:776–834): LOD0 мгновенный снап в точку + jitter-обход коллизий (KernelRNG salt="movement_jitter" :789) + body_heading.

### 1.6 Движение в обход DecisionHub (все точки)
| Точка | Что инициирует |
|---|---|
| LifeEngine schedule/need/random/exploration (`simulation.py:105–221`) | MacroMovementGoal → IDLE_SPATIAL, Гейт① |
| Activity lifecycle (`activity_lifecycle_service.py:71`) | деятельность-движение, вытеснение schedule (закон L5) |
| Reactive flee/combat (K24a пины, `movement_bridge.py:120–137`) | макро-бегство, Гейт② |
| FAST_PATH_MOVE (`tick_orchestrator.py:1723–1748`) | игрок-микро-снап (LocalSteeringGoal priority 0.9), в обход хаба — по замыслу |
| ATTENTION_BRIDGE (:2806) | body_heading (не позиция) |
| phase_0_6_sleep (:2088) | сон-мост |
| S186/cross-loc POST-9 | материализация переноса (не воля) |
| ETKE_CONTINUOUS (`simulation.py:227–229`) | мёртв (нет DriveVector) |

Обход DecisionHub LifeEngine-каналом — по замыслу (воля = инерция, ADR-031; рутинное движение не требует хаба). Арбитраж единый: Гейт①/② (один арбитр, два invocation, `simulation.py:106–118`).

### 1.7 Повторные/конкурирующие источники намерения
Активных конкурентов нет: арбитраж S139.3 + Гейт①/② + `_spatial_intent_gate` (ADR-138) + лок B1.5 закрывают «двойное будущее» (инвариант processed, `movement.py:70–72`). **Но ниша микро-намерения уже занята**: `LocalSteeringGoal` — живой микро-канал с полным конвейером. DriveVector — мёртвый параллельный замысел той же ниши: оживление как отдельного канала = второй источник микро-намерения = двойное управление движением.

## 2. Главный архитектурный вопрос — уровень DriveVector
**Decision Intent** (утверждённая семантика; не переопределять). В контракте ADR-O-458 (Intent → Controller → Backend → World State) «вектор давления» вписывается как форма **входа контроллера**: хаб/жизнь волит цель/направление, контроллер переводит давление в команду телу, backend — в факт. Промежуточный смысл «тело само ищет путь» — это работа Locomotion Controller (этап 3), не отдельной фазы рядом с TES.

## 3. Рекомендуемая схема (единственная, PROPOSED)

1. **Владелец решения**: DecisionHub (воля) / LifeEngine (рутина) — как есть; физика не волит (CAN≠WANT, К-1 BUILD_MAP).
2. **Единственный producer вектора давления**: Locomotion Controller внутри единого Movement Backend (этап 3 ADR-O-458). ДО этапа 3 DriveVector не производится никем; мёртвый ETKE-канал (motion.py + компоненты SteeringResolver/CollisionAvoidance/MotionIntegrator/стигмергия) — кандидат на демонтаж отдельным шагом (мёртвый код не оставляем, «ни одной новой системы движения»).
3. **Момент производства**: после арбитража интентов, внутри исполнения движения; для хаб-микро-целей — в сборке CAUSAL_BRIDGE.
4. **Контракт передачи**: через поток объектов `ctx.movement_intents` (аргумент), НЕ через поле npc-dict (`drive_vector`-поле как носитель — второй SSOT, запрещено; эфемерность L3-P1 обеспечивается жизнью объекта в тике, не полем).
5. **Downstream readers**: MovementEngine/Physical Backend — единственный исполнитель; фронт — только через проекцию KinematicProfile (будущее).
6. **Отмена/supersede**: только через существующий арбитраж (Reactive > Schedule > Social, CommitmentArbiter, лок B1.5); новое давление не пишет поверх, а проходит гейты.
7. **Отсутствие решения**: NPC стоит (L3-P1 «нет давления — нет движения»; velocity дефолт (0,0) — Step A проекция).
8. **Детерминизм/replay**: producer без RNG; случайности — только KernelRNG с изолированной солью (прецедент movement_jitter).
9. **Совместимость**: MacroMovementGoal (узлы/транзиты) — макро-рельс без изменений; DriveVector-форма — микро-уровень того же конвейера; сходимость в едином арбитраже и единственном писателе SSM.

### Как исключается двойное управление движением
(1) один арбитраж на NPC (S139.3 + Гейт①/②); (2) один писатель координат/velocity — SSM (этап 2-гейт, доказан); (3) producer вектора — один (контроллер), без второй фазы; (4) поле drive_vector в npc-dict не создаётся (нет второго SSOT); (5) статические grep-гейты в приёмке будущей реализации.

## 4. Writer/Reader Matrix (итог)
| Сущность | Писатель(и) | Читатели | Статус |
|---|---|---|---|
| DriveVector (поле npc-dict) | НЕТ | motion.py:50 | мёртвый канал; producer не нужен как поле — форма входа контроллера |
| LocalSteeringGoal (микро) | hub-сборка (movement_bridge:55–69), FAST_PATH (:1731) | MovementEngine | живой владелец ниши |
| MacroMovementGoal (макро) | LifeEngine/hub-сборка | MovementEngine | живой |
| velocity (SSOT) | ETKE-тормоз → SSM | CollisionAvoidance, snapshot | живой (тормоз) |
| TraversalState | SSM FSM | TES, consumers | живой |

## 5. Риски и тесты приёмки (для будущей реализации)
- Риск: оживить ETKE как отдельную фазу — двойной вычислитель позиции рядом с TES; отклонено вердиктом ADR-O-458 (вариант в).
- Риск: поле drive_vector как SSOT — двойная истина с интентами; запрещено схемой (контракт через объекты).
- Риск: O(N²) avoidance — spatial hash до 100+ NPC (TODO S92).
- Тесты: единственный producer (grep-гейт); арбитраж не обойдён (вектор без гейтов не движется); отсутствие давления → остановка; детерминированный реплей; micro/macro не конфликтуют (лок B1.5); согласованность проекции velocity/exertion (гейты Step A).

## 6. Финальный статус
**PARTIALLY VERIFIED → PROPOSED**: факты разведки — VERIFIED (все координаты проверены); семантика DriveVector — VERIFIED (Decision Intent, ADR-O-208); схема владения — PROPOSED (требует отдельного архитектурного решения Мастера: демонтаж мёртвого канала + право рождения producer только в этапе 3 ADR-O-458).

> **ЗАКРЫТО ВЕРДИКТОМ МАСТЕРА (2026-12-26, см. шапку): CLOSED BY ARCHITECTURAL DECISION — NO PRODUCER REQUIRED.** Схема §3 принята как архитектурный контракт трёх уровней (Decision Intent / Locomotion Execution / Physical Result) с инвариантами §шапки. Разведка ETKE — `ADR-O-458_ETKE_DEPENDENCY_MAP.md`.
