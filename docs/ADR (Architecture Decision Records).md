# ENIGMA ADR MASTER INDEX (Canonical Laws)

> **Статус:** ACTIVE | **Сессия:** S310 | **Инвариантов:** 59 (IPT 59/0, факт прогона 2026-12-08)
> **Формат:** `L{N}: {Name}` = Immutable Law. Нарушение = архитектурный баг.
> **Детальные импакт-аудиты:** `docs/audits/ADR-*_IMPACT.md`
> **Path Alias Map:** `svc/`=backend/app/services/ | `dom/`=backend/app/domain/ | `mod/`=backend/app/models/

---

## 📌 ENIGMA ONTOLOGY (Context Anchor)
*   **Psyche Layers:** `L0`=Physics/Body, `L1`=Chronicle (append-only SQLite facts), `L2`=Identity/Beliefs (crystalized), `L3`=Drives (ephemeral, per-tick).
*   **Epistemic Boundary:** NPCs know ONLY what they physically perceive (radius/LOS). No telepathy.
*   **Triple Membrane:** Filters L1 facts into L2 beliefs (Physics, Personality, Social).
*   **Pure Reducer:** Tick pipeline MUST NOT mutate global state; it yields `TickMutation` (deltas).
*   **Projection Engine:** `apply_changes` = pure projection (zero computation). All physics computed by `EventCompiler`.

---

## DOM-01: FOUNDATION (Core Pipeline, Time, State)

**L1: State Mutation Law** (ADR-001, 013, 117)
Единственный путь мутации: `Phase8Result → delta_buffer → StateApplicator.apply_batch()`. Сериализация Round-Trip (`from_legacy ↔ write_to_legacy`).
- ❌ **Taboo:** Прямая мутация `all_npcs_raw`; Конструктор `NPCState(...)` в тестах.
     Runtime-мутация аватара игрока — только `AvatarStateApplicator` (whitelist: body_state/stress/emotion, S208); GameLoop — оркестратор, не писатель.
- 📁 `svc/state/delta_buffer.py`, `svc/state/state_applicator.py`, `mod/npc_state.py`

**L2: Runtime Purity Law** (ADR-O-302, TZ09-1, S83.1)
Тик — чистая функция (`TickState → TickMutation`). Ядро не знает 'player'/'dm_ctx'. Время (`game_time_seconds`) — единственный авторитет. `random.*` запрещён → `KernelRNG(tick, npc_id, salt)`.
- ❌ **Taboo:** `if dm_ctx` в ядре; `time.time()` в симуляции; `svc: Any` в `NpcTickPipeline`.
- 📁 `svc/tick_orchestrator.py`, `svc/npc/npc_tick_pipeline.py`, `svc/kernel_rng.py`

**L2.1: Causal Kernel & Projection Engine Law** (ADR-O-201, S80-S85)
`apply_changes` — чистая проекция (zero computation). Вся физика (pathfinding, RNG, geometry, traversal creation) вычисляется ЗАРАНЕЕ в `EventCompiler` и упаковывается в `ThickSceneChange`. `WorldSnapshot` immutable.
- ❌ **Taboo:** SpatialService query / RNG / Pathfinding / Traversal creation / Geometry compute внутри `apply_changes`.
- 📁 `svc/event_compiler.py`, `mod/thick_scene_change.py`, `svc/scene_state_manager.py`

**L2.2: Entity Birth Contract** (ADR-O-201, S85)
NPC ВСЕГДА рождается с `body_state` и `npc_id`. Все точки входа (`load_npcs_merged` × 3) нормализуют dict.
- ❌ **Taboo:** NPC dict без `body_state`/`npc_id`; Чтение JSON минуя нормализацию.
- 📁 `svc/npc/npc_loader.py`, `svc/npc/life_engine.py`

**L3: No Retro-Simulation Law** (ADR-047, 311)
Пропущенное время вычисляется через `reconcile_state()`. Ядро возвращает `final_scene_state` для коммита.
- ❌ **Taboo:** Циклы `tick()` для нагона времени; Коммит устаревшего `scene_state`.
- 📁 `svc/npc/life_engine.py`, `svc/tick_orchestrator.py`

**L4: Silent Failure Prohibition** (ADR-O-308)
Скрытые баги (`except Exception: pass`) — нарушение контракта. Падение симуляции = `SimulationIntegrityError`.
- ❌ **Taboo:** Пустые `except`; Тихий `None` на границе API; `# noqa` без причины.
- 📁 `svc/llm/dm_router.py`, `svc/errors.py`, `scripts/lint_enigma_ast.py`

**L4.1: Async Intent Compression Law** (ADR-159, S118)
`IntentCompressor` (async) вызывает LLM ДО ядра. Возвращает `IntentSemanticField`. Ядро не парсит текст.
- ❌ **Taboo:** Синхронный LLM в `phase_1_input.py`; `IntentCompressor(llm_client=None)` в prod.
- 📁 `svc/game_loop/input/intent_compressor.py`

---

## DOM-02: WILL, PRESSURE & DECISION

**L5: Will & Pressure Law** (ADR-031, O-146, 149)
Воля — инерция. `WillpowerGate` вызывается 1 раз за цикл. Решения = Utility Deformation. Needs (0.8) перезаписывают Schedule (0.6).
- ❌ **Taboo:** `WillpowerGate` >1 раза; RPG-матрицы `action × temperament`.
- 📁 `svc/will.py`, `svc/npc/decision_hub.py`

**L5.1: Drive Resolution Pipeline (DRP)** (ADR-O-208)
`EffectiveDrives = Projection(L0_Archetype, L1_Scars, Context)`. L3 эфемерны (живут 1 тик). `npc_raw["drives"]` уничтожен как SSOT.
- ❌ **Taboo:** Персистенция L3; Фоллбэк на L0 (`drives_base`) в `InterpretationEngine`.
- 📁 `svc/npc/drive_resolver.py`, `svc/npc/decision_hub.py`

**L5.2: Temporal Identity Formation (TIFL)** (ADR-TIFL-001)
Непрерывный дрейф `drives_base` на основе `prediction_error`. Мир постоянно неожидан → драйв растёт. Успех → привыкание.
- ❌ **Taboo:** Скалярная мутация личности; Игнорирование `prediction_error`.
- 📁 `svc/npc/break_progress_engine.py`, `svc/tick_orchestrator.py`

**L5.3: Feasibility Enforcement Law** (ADR-O-R2, S314)
Feasibility-контракт ActionSpaceCompression исполняется: кейс-нормализация translator→Intent.values + множитель 0<feas<1 к utility (удаление при 0.0 — прежний текст ФАЗЫ 1). SOMATIC_VETO/ActiveCommitment/chronic-cap оживают по замыслу своих ADR.
- ❌ **Taboo:** UPPERCASE-ключи constraints без нормализации; игнор 0<feas<1 (мёртвая Semantics); деградация feasibility → deformation.
- 📁 `svc/npc/decision_hub.py` (ФАЗА 1), `svc/cfrm/pressure_translator.py`, `tests/gameplay/test_gc09_body_causality.py

**L6: Cognitive Contour Law (PE Active Inference)** (ADR-S93.2, TZ08-3)
Ожидания (T-1) → `drive_modifiers` (T0) через `tanh` + `Clamp(0.25)`. PE не доминирует над DRF.
- ❌ **Taboo:** EMA вне `StateApplicator`; Асинхронный LLM до применения состояния.
- 📁 `svc/memory/expectation_store.py`, `svc/npc/pe_modifier_resolver.py`

**L7: LLM & Narrative Exile Law** (ADR-TZ05-1, O-313)
Тяжёлые I/O в `TaskScheduler`. Ядро не формирует промпты. DM читает `observed_state`, не сырые поля (`stress`, `fear`).
- ❌ **Taboo:** LLM внутри `TickOrchestrator`; Чтение `psyche` в вербализации.
- 📁 `svc/game_loop/task_scheduler.py`, `agents/dm_agent.py`

**L7.1: Proactive Intent & Aggression Triggers** (ADR-163, 165)
NPC инициируют `TALK` в idle_tick. `threat_gradient > 0.5` → превентивный `ATTACK`.
- ❌ **Taboo:** Хардкод запрета на ATTACK в idle; Игнорирование `threat_gradient`.
- 📁 `svc/npc/decision_hub.py`, `svc/npc/life_engine.py`

---

## DOM-03: PERCEPTION & PHENOMENOLOGY (CFRM)

**L8: CFRM & Somatic Gate Law** (ADR-025, O-139, O-147)
Объективных фактов нет — есть `FieldDisturbance`. Тело = фильтр. Боль/шок через `PerceptualKernel.somatic_urgency` ДО семантики. Эмоции → только `ManifestationDTO.tags`.
- ❌ **Taboo:** `EventDTO` в `EventBuffer`; Инъекция `pain` в psyche; Скрытые эмоции в UI.
- 📁 `svc/perception/local_causal_solver.py`, `svc/perception/perceptual_kernel.py`

**L8.1: Emotional Residue Isolation** (ADR-O-206)
`EmotionTag` убит как причина. Память/вес = `surprise_delta` (`abs(affective_load - prev)`). Скорость забывания = каузальная глубина.
- ❌ **Taboo:** `EmotionTag` в `ImportanceEngine` или `MemoryManager`; Влияние тега на `decay_rate`.
- 📁 `svc/memory/importance_engine.py`, `svc/memory/memory_manager.py`

**L8.2: PerceptualKernel Write Guard** (ADR-O-379, S243)
Caller-based замок субъективного состояния восприятия: prod-писатель ЕДИНСТВЕННЫЙ — `StateApplicator` (применение perception-дельт/директив, клампы [0..1], state_applicator.py:1186-1236) + сам модуль (`__init__`, `_pk_from_dict`); тест-исключения по цензусу E2.0-c (npc_sandbox, t06, authority_erosion ×2 `__name__`-варианта). Всё остальное → `ArchitecturalViolationError` — снаружи DeltaGate пути в психику нет (INV-LLM-NOT-SSOT). Рождён D2-атакой экзамена B0 (молчаливый DEBT-R9). Дубль `__setattr__` (артефакт двойного патча) устранён до терминального коммита. IMPACT: `docs/audits/ADR-O-379_IMPACT.md`.
- ❌ **Taboo:** Прямое присваивание PK-полей вне цензуса; расширение `_PK_ALLOWED_WRITERS` без цензуса писателей; внесение causal_state_test в исключения (D2 обязан падать).
- 📁 `mod/npc_state.py` (PerceptualKernel: `_PK_ALLOWED_WRITERS`, `__setattr__`), `svc/npc/state_applicator.py`

---

## DOM-04: SPATIAL & LOCOMOTION

**L9: Spatial SSOT & Factory Law** (ADR-008, O-314)
`SpatialFactory.build_for_campaign()` — единственный сборщик. Чтение позиций через `SpatialQueryService`. `player_spatial` мёртв → `npc_positions["player"]`.
- ❌ **Taboo:** Прямая сборка `SpatialService`; Чтение `player_distances` из `scene_state`.
- 📁 `svc/spatial/spatial_factory.py`, `svc/spatial/spatial_query_service.py`

**L9.1: EventDTO Default Radius Sentinel** (ADR-148)
Дефолтный `radius=999.0` в `EventDTO.create` пробивает слуховые мембраны (`_can_hear`). Замена на `PERCEPTION_RADIUS["major"]` только при runtime-баге.
- ❌ **Taboo:** Слепое использование `radius=999.0` для аудио-событий.
- 📁 `dom/events.py`, `svc/npc/perception_filter.py`

**L10: Traversal FSM Law** (ADR-TRAV-FSM, 130.1)
`SceneStateManager` — единственный владелец lifecycle. Движение = результат решения. Фронтенд рендерит `velocity` или `active_traversals`.
- ❌ **Taboo:** Перезапись `status="MOVING"`; Создание `TraversalState` при `traversal_complete`.
- 📁 `svc/scene_state_manager.py`, `svc/spatial/movement_engine.py`

**L11: Spatial Agency Law** (ADR-O-330)
NPC формирует `SpatialTargetIntent`. `SpatialTargetResolver` разрешает в `NAV_NODE` или `LOCAL_POSITION`. Decision Layer НЕ генерирует `target_node_id`.
- ❌ **Taboo:** `spatial_service.resolve_node()` из `LifeEngine`; Передача координат в `SpatialTargetIntent`.
- 📁 `dom/spatial_target.py`, `svc/spatial/spatial_target_resolver.py`

**L11.1: Hybrid Geometry & Stigmergy Law** (ADR-S90.1, O-324)
Микро = `DriveVector` (ETKE-IK), макро = `MovementIntent`. `DynamicAffordanceField` хранит деформации. Маршрутизация валидирует сегменты.
- ❌ **Taboo:** `MovementIntent` для микро; Очистка стигмергии при смене локации.
- 📁 `svc/spatial/motion_pipeline.py`, `svc/spatial/world_topology_provider.py`

---

---

**L439: Coordinate Frame Contract W** (ADR-O-439, P1-01 ROADMAP)
Единый мировой фрейм файла: все координатные поля (walls, objects, nodes, rooms, passages, labels, npcs, player_spawn) хранятся в ОДНОМ фрейме — мировом при global_coords=true (единственный допустимый валидатором). Backend фрейм-агностичен (frame(scene_state.entities) == frame(файла)). Фронтенд-конверсии (local_to_world/world_to_local) — фрейм-осознанные: при global_coords=true → identity; при false → ±origin (легаси). Рендер NPC «сырой» (0 преобразований). Сейвы — W5-миграция (сдвиг на origin локации, бэкап, версия).
- ❌ **Taboo:** расщеплённый файл (геометрия мировая, сущности локальные); второй источник истины фрейма в рендере (build_geometry читает фактический фрейм); двойной сдвиг (F2 из RCA-1 — конверсия NPC после уже мировых данных); local_to_world безусловно +origin при global_coords=true.
- 📁 `frontend/world_context.py` (ContextResolver), `frontend/map_editor/data_manager.py` (_migrate_to_global_coords), `frontend/map_editor/schema_validator.py` (W7), `backend/app/services/scene_state_manager.py` (W5), `frontend/map_editor/campaigns/Open_road/locations/tavern.json` (P1-03 target)
- 📄 Детальный аудит: `docs/audits/ADR-O-439_COORD_FRAME_W.md`
- 🔗 ROADMAP: `docs/Тесты причинности ТЗ/Задачи сегодняшнего дня/ENIGMA_ROADMAP_восстановление_редактора_мира_runtime.md` §D.1.2, §P1-01
## DOM-05: PHYSIOLOGY & COMBAT

**L12: Physiology & Death Lock Law** (ADR-015, 127, HP-UNIFICATION)
`body_state["current_hp"]` — SSOT. Смерть = `evaluate_vital_state()`. Мёртвые (`life_status="DEAD"`) исключаются до Фазы 1. Боевые кубики через `KernelRNG`.
- ❌ **Taboo:** Запись в `state.hp`; `hp <= 0` как смерть; Decay для мёртвых; `random.*` в `combat_math`.
- 📁 `dom/vital_state.py`, `svc/combat/impact_engine.py`

**L12.1: Vital State Axes & Injury Bridge** (ADR-123)
Три независимые оси: `LifeStatus` (ALIVE/DEAD), `is_conscious()`, `is_capable()`. `InjuryProcessor` = физика раны (зона, тип, глубина), не строковые теги.
- ❌ **Taboo:** Смешивание осей в enum; `shock_impulse >= 0.95` как смерть; `"dead"` в `body_state["statuses"]`; Строковые флаги в `InjuryProcessor`.
- 📁 `dom/vital_state.py`, `svc/combat/injury_processor.py`

**L12.2: D&D 5e Combat Math Law** (ADR-164, S118)
`ImpactEngine._resolve_contact` → `attack_roll` из `combat_math.py`. Hit/Miss/Crit → `ContactLevel`. `KernelRNG` изолирован.
- ❌ **Taboo:** Вычисление попадания в `impact_engine.py`; Legacy-формулы урона.
- 📁 `svc/combat/impact_engine.py`, `svc/combat/combat_math.py`

---

## DOM-06 & 09: SOCIAL, MEMORY & AFFECTIVE

**L13: Relationship SSOT & Affective Hysteresis** (ADR-121, O-206)
`RelationshipStore` (0-100) — SSOT. Аффективная нагрузка = интеграл с гистерезисом. `integrate_affective_pressure` — Single Writer.
- ❌ **Taboo:** `relationship_cache` в `NPCState`; Утечка в `affective_load`.
- 📁 `svc/social/relationship_store.py`, `svc/affective/affective_integrator.py`

**L13.1: Causal Field Layer (CFL) Law** (ADR-O-209, O-210, S118)
Социальная физика = **поле**, не граф. NPC излучает `CausalEmissionPacket` → CFL Spatial Grid (суперпозиция + Cap) → `S_env` в точке. `Trait = Metric Commit` (неизменный сдвиг базиса).
- ❌ **Taboo:** Прямая интерференция метрик агентов; CFL как персистентное состояние; Чтение L1 другого агента.
- 📁 `svc/social/causal_field_layer.py`, `dom/causal_state_vector.py`

**L14: Epistemic Memory Law** (ADR-S86.7, O-325)
Память не генерирует идентичность без каузального входа. Труба NPC фильтруется через `perception_filter` (запрет телепатии).
- ❌ **Taboo:** L2.5 кристаллизация в idle без `phase_2_events`; Запись не-услышанных реплик.
- 📁 `svc/memory/memory_manager.py`, `svc/npc/perception_filter.py`

**L14.1: Epistemic Core Law (Proposition Layer)** (ADR-O-354, O-355, S188)
`Proposition` (STOLE, HELPED) → `ClaimEvent` → `EpistemicRecord` в `EpistemicStore`. `DecisionHub` изолирован от Store (принимает `Dict[str, float]` модификаторов). Modifier Contract: аддитивность, изоляция, коммутативность.
- ❌ **Taboo:** `DecisionHub` читает `EpistemicStore`; Убеждение без `source_id`; Прямая мутация `confidence`.
- 📁 `dom/epistemology.py`, `svc/npc/epistemic_store.py`, `svc/npc/belief_revision_engine.py`

**L14.2: Trust-Based Reliability Law** (ADR-O-357, S199)
Надёжность убеждений зависит от `trust` (из `RelationshipStore`). `trust < -30` → обратный эффект (confidence падает). Слова врага не убеждают.
- ❌ **Taboo:** Фиксированная reliability; Игнорирование отрицательного trust.
- 📁 `svc/npc/trust_based_reliability_provider.py` (единственная реализация; инлайн в подписчике удалён, S205)

**L14.3: Player Epistemic Closure Law** (ADR-O-358, S200-S201)
Игрок — полноправный наблюдатель в `EpistemicStore`. `ClaimEventSubscriber` подписан на `NPC_SPOKE`. Детерминированный fallback: `intent_type` → `Proposition`.
- ❌ **Taboo:** `if _nid == "player": continue` в подписчике; Отрицательный `confidence` (защита `max(0.0)`).
- 📁 `svc/events/claim_event_subscriber.py`, `svc/npc/belief_revision_engine.py`

**L14.4: Source-Weighted Reliability & Observation Channel** (ADR-O-360, S207)
Убеждения поступают по двум каналам: `testimony` (trust-функция ADR-O-357) и `direct_observation` (`DIRECT_OBSERVATION_RELIABILITY`, калибруемый параметр < 1.0). `ObservationSubscriber` слушает мировые события (THEFT), фильтрует свидетелей мембраной LOS+дистанция через `SpatialQueryService`. Наблюдение = `ClaimEvent(witness→witness)` — движок ревизии един для обоих каналов.
- ❌ **Taboo:** `event.radius` как контракт наблюдения (DEBT-R1); наблюдение без LOS/дистанции; `DIRECT_OBSERVATION_RELIABILITY >= 1.0`; расширение `_OBSERVABLE_EVENT_PREDICATES` без детерминированного маппинга на Predicate.
- 📁 `svc/events/observation_subscriber.py`, `svc/npc/trust_based_reliability_provider.py`

**L19.1: NPC Action Materialization: Steal** (ADR-O-362, S209)Первое эмерджентное действие NPC: Intent.STEAL — windowed (2 тика), unlockable (OpportunityEngine R6.3: score ≥ порога), archetype-weighted (_steal_affinity: thief→0.8, прочие→0.08 × desire; ЗАПРЕЩЁН npc_id-хардкод). Материализация: _INTENT_EVENT_MAP["steal"] → EventType.THEFT (source=вор, radius из ExposureLevel.from_semantic("whisper") — честная мембрана). Windup-релиз: объектная цель (_gate_type_is_object_action) минует сущностную валидацию. Эпистемика — только через ObservationSubscriber (produces_claim=False).

❌ Taboo: npc_id-хардкоды affinity; steal в диалоговом слое (TaskScheduler); THEFT-payload без target_id; расширение object-action списка без mini-ADR.
📁 svc/npc/decision_hub (_steal_affinity, unlock-ветка), svc/phases/post_decision (маршрутизатор, gate, Фаза 7), svc/events/intent_event_adapter, models/npc_state (Intent.STEAL), `dom/intent_profiles

**L14.5: BeliefState Write Guard** (ADR-O-380, S243)
Caller-based замок L2/эпистемики: `BeliefState.update()` разрешён только цензусу — сам модуль; `npc_state` (загрузка psyche["beliefs"]); `npc_loader` (`_beliefs_from_persistence` — легальный писатель, найден замком round-trip); `belief_transition_engine` (R8-канал, генерирует BeliefDelta); `state_applicator` (apply_belief_delta — единственный физический write-path); `belief_aggregator` (CoherenceBeliefAggregator, pattern-based R8-канал). Всё остальное → `ArchitecturalViolationError`. Рождён D3-атакой экзамена B0 (запись мимо BTE/DeltaGate проходила молча — enforcement-дыра ADR-SSOT-EPISTEMIC). Мёрджа двух R8-каналов нет — guard фиксирует writer'ов, не семантику конфликта. IMPACT: `docs/audits/ADR-O-380_IMPACT.md`.
- ❌ **Taboo:** `state.beliefs.update()` вне цензуса; мутация убеждений без Cause/BeliefDelta; расширение `_UPDATE_ALLOWED_WRITERS` без цензуса; внесение causal_state_test в исключения (D3 обязан падать).
- 📁 `mod/npc/beliefs.py` (`_UPDATE_ALLOWED_WRITERS`, `update`), `svc/npc/belief_transition_engine.py`, `svc/npc/state_applicator.py`, `svc/memory/belief_aggregator.py`, `svc/npc/npc_loader.py

**L14.6: Conclusion Layer — Experience → Conclusion (BC-1)** (ADR-O-381, S243-вердикты / S247-реализация; приёмка bc1_conclusion_test 6/6 GREEN. **S467, 2027-01-02 — вердикт Мастера: контур включён — `BC1_ENABLED` default ON** (отключение — явный `BC1_ENABLED=0`; испытательный прогон — MUTATIONS S467); до этого dormant default OFF)
Новый авторизованный переход состояния: пережитый опыт → машино-пригодный вывод. Триплет subject/predicate/object + confidence [0..1] + evidence[event_ids → L1] + source=DIRECT_EXPERIENCE — НЕ фразы, НЕ флаги поведения (фальсификатор: NPC меняет будущее поведение без флага поведения). Тропа (F1a): Фаза 9 при phase_2_events → ConclusionEngine (pure; вход — ТОЛЬКО новые дельты/трейсы тика) → ConclusionGate по образу DeltaGate (F2б: закрытый predicate-реестр, старт — ОДИН предикат IS_DANGEROUS; кламп confidence; идемпотентность (trace_id, subject, predicate) — перенос AG1-INV-TRACE-ONCE; Gate = аудит, НЕ писатель) → ConclusionStore.apply (единственный write-path) → CONCLUSION_FORMED (F2c: новый EventType, observation-only, Закон XI). SSOT-А: per-agent RAM + round-trip scene_state["conclusions"] → Фаза 10 atomic_commit_all (прецедент EpistemicStore S193: write tick_orchestrator:691 / read game_loop:447-453 / терминал SSM:555); собственная SQLite ЗАПРЕЩЕНА (анти-паттерн ExpectationStore). NO-VACUUM (владелец, вербатим): «BC-1 не имеет права создавать conclusion из отсутствия нового опыта» — без новых EXPERIENCE_DELTA нет CONCLUSION_FORMED и нет записи; вход ≠ текущее состояние. CONCLUSION ──X──> EXPECTATION закрыт до BC-2 (F3а; BC1_ENABLED default ON с S467, отключение=0 → no-op, INV-BC1-NOOP отключённым состоянием). Anti-Bond (Р17-П1): уникальная работа — вывод-правило, derived из множества собственных ExperienceTrace, evidence-адресуемый (полная таблица: BC1_PRE_FLIGHT.md §3); Two-Domain-отклонение по мандату лестницы (потребители BC-2/BC-5 заявлены каноном). Досье: docs/audits/BC1_PRE_FLIGHT.md; IMPACT: docs/audits/ADR-O-381_IMPACT.md (оговорка №11: epistemic read-path хардкодит локацию «tavern» game_loop:448 — восстановление ConclusionStore хардкод НЕ наследует).
- ❌ **Taboo:** conclusion как флаг поведения (avoid_*); фразы/текст в триплете; расширение predicate-реестра без мини-ADR; write в Expectation/PK/beliefs/RelationshipStore/DecisionHub; запись мимо ConclusionGate; глобальный store; DELETE (append-only + confidence-decay по образцу MemoryCrystal); confidence = truth; TESTIMONY-ветка (BC-5); собственная SQLite-персистенция; bc1-сценарий в guard-исключения (D-группа = замок экзамена).
- 📁 (план BC-1-сессии) `dom/conclusions.py` (триплет + proposal + predicate), `svc/memory/conclusion_engine.py` (pure), `svc/memory/conclusion_gate.py` (мембрана), `svc/npc/conclusion_store.py` (SSOT), `svc/phases/integration.py` (Фаза 9, за флагом), `svc/tick_orchestrator.py` (store + pre-commit проекция), `svc/events/event_types.py` (CONCLUSION_FORMED), `tests/sandbox/SUPERBOX/scenarios/bc1_conclusion_test.py

---

## DOM-07: FRONTEND, PRESENTATION & INPUT

**L15: Frontend Authority Law** (ADR-TZ03-1, 156)
Backend — SSOT. Фронтенд = pure renderer. DTO канонизированы.
- ❌ **Taboo:** `game_time_seconds +=` в FE; Восстановление `player_spatial`; Вычисление manifestations в FE.
- 📁 `fe/api_client.py`, `fe/game_screen.py`

**L16: Epistemic Boundary Law** (ADR-TZ08-4, 093)
DM — локальный наблюдатель. Читает `observed_state` и `embodied_traces`. Нарратив из наблюдаемых действий. `WorldProjectionBuffer` = pure function.
- ❌ **Taboo:** Чтение `stress_delta`, `real_state` в DM; Возврат `dm_frame` из ядра.
- 📁 `agents/dm_agent.py`, `svc/scene/r3_direct_builder.py`

**L16.1: Three-Channel Presentation & Body Topology** (ADR-O-331, S147)
`WorldSnapshotDTO` → независимые `VisualDTO`, `AudibleDTO`, `NarrativeDTO` из `PerceivedSignals`. Запрет `Visual First`. Инвентарь = `BodyTopology` (D&D 5e Encumbrance).
- ❌ **Taboo:** Чтение `player_inventory_snapshot`; Генерация `VisualDTO` из `NarrativeDTO`.
- 📁 `dom/body.py`, `dom/presentation.py`, `svc/perception/presentation_assembler.py`

**L16.2: Projection Layer System** (ADR-O-205)
`EmotionTag` убит как универсальное состояние. Заменён на 3 несовместимые проекции:
1.  **Motor:** `rigidity` от `threat_gradient` (тело не знает о разуме).
2.  **Narrative:** текст от `redirect` (разум рационализирует победу драйва).
3.  **Memory:** важность от `error_vector` (Surprise).
- ❌ **Taboo:** Cross-projection leakage (Motor читает `redirect`); Свитчи `if emotion == "fearful"`.
- 📁 `svc/perception/behavior_manifestation_service.py`, `svc/verbalization/verbal_stance.py`

---

## DOM-10: IDENTITY & ONTOLOGY

**L17: Identity Pipeline Law** (ADR-O-208, 211, TIFL-001)
L1Chronicle — append-only. L3 эфемерны. `CalibrationEngine` не мутирует L0. Убеждения = линзы (модификаторы), не гены.
- ❌ **Taboo:** Удаление из `L1Chronicle`; Кэширование L3; Мутация `drives_runtime` минуя Belief Layer.
- 📁 `svc/npc/l1_chronicle.py`, `svc/npc/drive_resolver.py`

**L17.1: Identity Stability Kernel (ISK)** (ADR-O-211)
Фазовая устойчивость личности: `CRYSTAL` (устойчив), `PLASTIC` (адаптивен), `BRITTLE` (хрупок), `CHAOTIC`. Измеряется через `run_perturbation_test` (микро-шум → `delta_g_norm`).
- ❌ **Taboo:** Мгновенная смена метрик; Игнорирование `identity_rigidity`.
- 📁 `svc/npc/calibration_engine.py`, `tests/sandbox/calibration/isk.py`

**L18: Belief Crystallization Law (L2.5)** (ADR-O-305, 306, 307)
L1 (Факты) → L1.5 (PatternDetector) → L2.5 (Belief Engine). Асимметричная травма (x6 для опровержений). Тройная Мембрана фильтрует L1.
- ❌ **Taboo:** `trait`/`emotion` в PatternDetector; Скалярный страх; Чтение L1 из Belief Engine.
- 📁 `svc/npc/pattern_detector.py`, `svc/npc/belief_crystallization_engine.py`

**L19: Channel Topology & Task Layer** (ADR-O-312, 313)
Классификация по физике: Field (EMA), Reservoir, Structural, Cognitive. Тяжёлые процессы: `Need → Intent → Task → Materializer → Event`.
- ❌ **Taboo:** Прямой вызов материализации из `TickOrchestrator`; Блокирующее I/O в ядре.
- 📁 `svc/homeostasis/homeostasis_projector.py`, `svc/game_loop/task_scheduler.py`

**L20: LifeProject & Agency Model** (ADR-O-315, 320)
L0 (`CoreOrientation`) неизменен. L2.7 (`life_project`) — FSM, управляемый Identity Pressure Vector. Anti-Script Constraint.
- ❌ **Taboo:** Мгновенная смена `life_project`; Бусты в `LOST`/`SEARCHING`; Скалярный `identity_crisis`.
- 📁 `mod/npc_state.py`, `svc/npc/life_project_resolver.py`

ADR-O-366 [ONTOLOGY] OpportunityProducer: Production Wiring — _build_opportunity_context inline in npc_tick_pipeline; Phase 1 (proximity proxy + real distance + perceived_allies); weapon=False; invariant: producer=DATA only

ADR-O-420 [ONTO] **Character Chronicle — Authoring Compiler** (S331)
Суть: Слой 0 канонического порядка: авторский текст → декомпозиция → машинная хроника → валидированный seed стартового состояния ДО первого тика; трек вне тик-пайплайна (авторский текст не становится runtime-истиной напрямую — компилятор авторства, не загрузчик биографии). Хранилище: канон config/npc/chronicles/<npc_id>.json (schema_version=1) + черновики saves/<campaign>/chronicle_drafts/; правило приоритета — есть хроника → ChronicleSeeder, нет → legacy _convert_origin_events (нетронут). Два времени: historical_age/year ≠ KnowledgeLink.learned_age (инвариант learned ≥ historical); day<0 через единственную конверсию age_math (авторитет Calendar.total_seconds), −1000 = sentinel «без точной даты». WhiteSpot — первоклассная сущность; единственный писатель resolution_state — действие автора в UI (writer-guard), авто-резолюция запрещена. LLM — декомпозитор (INV-LLM-NOT-SSOT): LLM_DRAFT не пишется в канон/seed/проекции; единственный путь к канону — «Принять как канон» (атомарно по фрагменту, canonical_version++). Character Debugger — окно Workbench layer 4, read-only, реестровый хоткей (кандидат K_c), вне WorldSnapshotDTO. 6 DTO — DTO Registry §14 (dom/chronicle.py, CCH-1/2). Вердикты ТЗ §12 6/6 (IMPACT): PdfDropImporter вне скоупа (паттерн да, код нет); human-формулировки убеждений — только в хронике (BeliefFragment.label НЕ вводится); unknown_person — без NPC-конфига/L0; LLM-соавторство — анти-цель.
❌ Taboo: LLM_DRAFT в канон/seed/экспорт; авто-резолюция WhiteSpot вне UI; seed-скаляры без origin_ref; вычисление одной оси времени из другой; знание там, где хроника говорит unknown; EventBus.publish seed-фактов; каузальный слой в WorldSnapshotDTO/player_perception; прямые импорты backend в окнах FE; wall-clock/random в сеялке и декомпозиторе; мутация NPCState из редактора.
Status: ACTIVE (контракт утверждён Мастером S331; реализация CCH-1…6 по гейтам T-CCH-01…10)
Files (план: full — docs/audits/ADR-O-420_IMPACT.md): `backend/app/domain/chronicle.py`, `backend/app/services/chronicle/`, `backend/app/api/routes_chronicle.py`, `backend/prompts/chronicle_decompose_system.txt`, `frontend/chronicle_editor/`, `config/npc/chronicles/

ADR-O-421 [ONTO] **Idle Event Projection — наблюдаемая проекция «мир → игрок»** (S334)
Суть: LC-IMPL-1 (roadmap §15.2, каталог LC-01, вердикты Мастера В1–В7): idle_tick возвращает честную наблюдаемую проекцию {cause,target,value} только уже произошедшего в симуляции. Источник — EventDTO-поток тика через наблюдательное tap-окно в game_loop.idle_tick (подписка только на v1-словарь, демонтаж в finally; ядро/Фазы 0–10 не тронуты). v1-словарь УЗКИЙ (вердикт В2): {ACTIVITY_OUTCOME, THEFT} — значимое наблюдаемое, не представленное анимацией/речевым каналом; EXCLUDED-реестр с причиной на каждый член EventType (микро-замок полноты: enum == словарь ∪ EXCLUDED, молчаливых дыр нет — поймал NPC_INTERACTS_NPC в первом прогоне). Гейт восприятия = наблюдательная мембрана ADR-O-360 (LOS+дистанция до source, SSOT _OBSERVATION_SIGHT_RADIUS — симметрия игрок↔NPC-свидетель; DEBT-R1: event.radius контрактом наблюдения не является) + whisper-адресат EventDTO + private-запрет §17.3. Строго read-only (§15.4-8; SUPERBOX read-only A/B замок: fingerprint миров Control≡Treatment при 90/90 тиках). Флаг IDLE_EVENTS_PROJECTION_ENABLED ON default с commit D (вердикт В4: после зелёного LC-GC-01-ядра; OFF — только явным env; вечный мёртвый выключатель не оставляется). NPC_SPOKE вне v1 (В3: обращение NPC к игроку — будущий режим разговора TES-класса «вступить/уклониться», не телеметрия). Формат — frozen IdleEventProjection (DTO Registry §11); value — только наблюдаемое содержимое (Rule 11). Границы: «фронт отображает» LC-GC-01 — IMPL-3 (гейт остаётся открытым); асинхронные воркеры вне окна — вне v1. Ренумбер O-420→O-421: O-420 занят параллельной S331 в окне A→B.
❌ Taboo: StateDeltas/значимые_events мимо словаря (Rule 11, замок K2 бессрочно); мутация мира/EventDTO из проекции; самодельные радиусы наблюдения (только мембрана O-360/whisper-адресат); расширение словаря без вердикта Мастера + мини-ADR (прецедент _INTENT_EVENT_MAP); таймеры/кулдауны частоты (§15.4-1/5); knowledge-канал в обход диалога/следа (LC-09); UUID wall-clock в проекции.
Status: ACTIVE (LC-GC-01-ядро GREEN 3/3 SUPERBOX; фронт-гейт — LC-IMPL-3)
Files: `backend/app/domain/idle_projection.py`, `backend/app/services/game_loop/idle_event_projection.py`, `backend/app/services/game_loop/game_loop.py` (wiring idle_tick), `backend/tests/micro/test_idle_event_projection.py`, `backend/tests/micro/test_fe_events_channel_no_deltas.py` (эволюция замка K2), `backend/tests/sandbox/SUPERBOX/scenarios/lc_gc01_world_speaks_test.py`

ADR-O-421a [STANDARD] **Мини-ADR: Consumer-Gap Const-Resolve + relationship_state-домен** (S334; расширение контура ADR-O-414)
Суть: lint_consumer_gap — третий контейнерный домен `relationship_state` (RE; писатель-маршрут RelationshipStateStore O-370 + книга кванта O-419) + резолв top-level статических строковых констант файла (`NAME = "str"` / `Final[str]`) в четырёх точках census (Subscript-slice, .get-arg, алиас-Subscript, dict-literal-ключи). Границы (вердикт Мастера C/GO): ТОЛЬКО литеральная строка в значении; цепочки/вызовы/env/import/межфайловый inference — НЕ резолвятся; тупость слоя сохранена, слепота к каноническому паттерну Устава §12.1 устранена. Sentinel-механика не тронута («не дальше необходимого»). Урожай: directed (reader scene_init:297) + dynamics (книга кванта, писатель за `_ensure_dict`-обёрткой — честный NO_WRITER→DEBT); декларации манифеста: dynamics — вербатим NOTE S329 (ADR-O-419), directed — ADR-O-370; M-STALE S329 закрыт.
❌ Taboo: import-resolution/eval/env/функции в const-резолве; автоматическое превращение урожая в CONTAINER_DOMAINS (обнаружение ≠ допустимость; каждый домен/ключ — триаж + вердикт); искусственные writers ради зелёного census.
Status: ACTIVE (EXAM Stage 4: E-C1 live RED→GREEN, E-C2/E-C3 NEG-границы; IPT 51/51)
Files: `scripts/lint_consumer_gap.py`, `backend/app/models/causality_manifest.py`, `docs/audits/INV-CONSUMER-GAP_EXAM.md` (Stage 4)

---

## DOM-08: OBSERVABILITY & ENFORCEMENT

**L21: Invariant Defense Law** (ADR-INV-DEF, IMMUNE-001)
Двухслойная защита: IPT (pre-commit) + InvariantHealthChecker (post-mortem). Ошибки онтологии (`NaN`, `sum(drives)!=1.0`) → `OntologyViolationError`. `ruff check .` обязателен.
- ❌ **Taboo:** Перехват `SimulationIntegrityError`; Коммит с нарушением bounds; `print()` в prod.
- 📁 `tests/IPT.py`, `diagnostics/invariant_health.py`

**L21.1: Real-Time Causal Probes & PBT** (ADR-O-342, S149)
**PBT:** `hypothesis` генерирует edge-cases для `NPCState` round-trip. **Probes:** `ProbeRunner` после Фазы 10. `SpatialCoherenceProbe` (SC-1: запрет `0.0, 0.0`).
- ❌ **Taboo:** Запуск `IPT.py` без `INV-PBT-ROUNDTRIP`; Игнорирование `[PROBE_FAIL]` в prod.
- 📁 `tests/pbt/`, `svc/probes/probe_runner.py`

**L21.2: Sleep Lifecycle Routing** (ADR-O-353, S189)
Логика физиологического восстановления (стресс, усталость, Arousal Gate) вынесена из `LifeEngine` в `SleepLifecycleService` (Фаза 0.6). `TimeSkipExecutor` прерывается событиями сна.
- ❌ **Taboo:** Логика пробуждения в `LifeEngine`; Игнорирование `sleep_end` в `TimeSkipExecutor`.
- 📁 `svc/npc/sleep_lifecycle_service.py`, `svc/game_loop/time_skip_executor.py`

---

## 📜 STANDALONE ADR (Specific Architectural Decisions)

> **Формат един (шаблон без бэктиков, чтобы парсер не породил фантомный узел):** ADR-X [TYPE] **Title** (сессии) → Суть → Taboo → Status → Files. Парсер ADR-Net читает заголовок и Files; полный Files-список и детали решения — `docs/audits/ADR-X_IMPACT.md` (перекрывает Files атласа). Полный архив решений (вкл. не развёрнутые здесь) — 333 файла audits (счёт сверен S467, 2027-01-02; ранее стояло 159); конвенция IMPACT-шапок: ADR-X [STANDARD] **IMPACT** (без бэктиков — иначе парсер рождает фантомный узел ADR-X в графе). Решениям эпохи до S204 (введение Устава §11.4) IMPACT не создаётся — историческое. Различай namespace: `ADR-408` [FIX] ≠ `ADR-O-408` [ONTO]. O-379/380/381 задокументированы как DOM-законы L8.2/L14.5/L14.6 — в STANDALONE не дублируются.

`ADR-O-328/341` [ONTO] **Dual Rail Boundary Consistency** (S148/S149)
Суть: при `cross_loc_materialize` вычисление `is_boundary` основывается на `SceneChange.cause`, а не на мутированном `location_id`; `EventCompiler` гарантирует `is_boundary=True`; `MovementEngine` не создаёт `SceneChange` без `target_location_id`.
❌ Taboo: `legacy_is_boundary` из мутированного state; `cross_loc_materialize` без `target_location_id`.
Status: ACTIVE

`ADR-O-344` [ONTO] **WorldTick Temporal Ownership** (S176)
Суть: `TickOrchestrator` — единственный владелец `game_time_seconds` и `tick`; `GameLoop.idle_tick` вызывает `execute()` ровно 1 раз; множественные коммиты в `execute()` запрещены.
❌ Taboo: `GameLoop` меняет время; `TickOrchestrator` продвигает время в цикле по сценам.
Status: ACTIVE

`ADR-O-345` [DEBT] **TickState Mutation Debt** (S178)
Суть: `NpcTickPipeline.run()` нарушал ADR-TZ09-1, вызывая `StateApplicator`, мутирующий `TickState`. Устранено в S179 (ADR-O-346).
Status: ACCEPTED (DEBT) — закрыт O-346

`ADR-O-346` [ONTO] **Pure Reducer Enforcement & Hash Isolation** (S179)
Суть: `StateApplicator` удалён из `NpcTickPipeline.run()`; дельты из `DecisionResult`; хэш `TickState` изолирован от сервисных объектов (LRU-кэши); проверка слуха через `copy.deepcopy`.
❌ Taboo: возврат `StateApplicator` в Pipeline; хэширование сервисов; мутация оригинальных dict.
Status: ACTIVE

`ADR-O-347` [ONTO] **Entity Cardinality & Scene Isolation** (S180)
Суть: `all_npcs_raw` фильтруется по `location_id` ДО сборки `TickState`; NPC из других локаций исключены; устранён O(N²) дрейф.
❌ Taboo: полный `all_npcs_raw` без фильтрации; обработка NPC с чужим `location_id`.
Status: ACTIVE

`ADR-O-348` [ONTO] **Causal Ordering & Event Cardinality** (S181)
Суть: `INV-EVENT-CARDINALITY` (нет дублирования `NPC_MOVED`); `NpcTickPipeline` = Pure Reducer (структурная независимость от порядка NPC); порядок мутаций детерминирован в Фазе 8.
❌ Taboo: мутация общего состояния в цикле NPC; зависимость Фазы 8 от порядка `npc_deltas`.
Status: ACTIVE

`ADR-O-349` [ONTO] **Semantic Pipeline & Intent-Event Mapping** (S182)
Суть: `EventType` расширен (OFFER_JOB, TRADE); `IntentEventAdapter._INTENT_EVENT_MAP` — детерминированный мост; `INV-INTENT-EVENT-COMPLETENESS`.
❌ Taboo: сырые строки для `event_type`; новые `CommunicationIntent` без маппинга; `unknown`/`npc_spoke` fallback.
Status: ACTIVE

`ADR-O-350` [ONTO] **Dialogue & Travel FSM Terminality** (S183)
Суть: `INV-TRAV-TERMINALITY` (транзиты не виснут > `duration_ticks + 2`); `INV-DIALOGUE-LIVENESS` (`pending_tasks` ≤ 20).
❌ Taboo: `TraversalState` с `duration_ticks=0`; блокировка `TaskScheduler` без rate limit.
Status: ACTIVE

`ADR-O-351` [ONTO] **Replay Determinism Infrastructure** (S184)
Суть: `INV-REPLAY-DETERMINISM` (WARNING); `ReplayRecorder` подключён; полный A/B через `DriftLaboratory` (LLM-кэш); `INV-KERNEL-RNG`.
❌ Taboo: реплей без LLM-кэша; wall-clock в симуляции.
Status: ACTIVE

`ADR-O-352` [ONTO] **Save/Load Integrity** (S185)
Суть: `INV-SAVE-LOAD-INTEGRITY`; `SqlitePersistenceAdapter.load_scene_at` (не legacy `load_scene()`); проверка `tick`, `game_time_seconds`, `npc_positions`.
❌ Taboo: `load_scene()` для конкретной локации; запись мимо `SceneStateManager.commit()`.
Status: ACTIVE

`ADR-O-356` [ONTO] **Sleep as Bodily Coupling Mode** (S189)
Суть: сон = эмерджентное свойство телесной архитектуры; `CouplingResolver` (множители `external_vision_mult`, `motor_output_mult`); Sleep Onset (arousal от стимулов); `DreamSignal` → `DreamResidue` (affective_load).
❌ Taboo: скриптовые флаги `is_sleeping`; игнорирование стимулов во сне.
Status: ACTIVE

`ADR-O-359` [ONTO] **LLM Few-Shot Intent Grounding** (S205)
Суть: для стабилизации `qwen_7b` в извлечении `social_intent` запрещён хардкод keyword-matching; промпт усилен 26 Few-Shot Examples.
❌ Taboo: хардкод `if action == FLIRT: social_intent = FLIRT`; keyword hell в `intent_compressor.py`.
Status: ACTIVE
Files: `backend/app/services/input/llm_compressor_client.py`, `backend/app/services/player_cognition/legacy_bridge.py`, `backend/tests/sandbox/SUPERBOX/scenarios/semantic_torture_test.py`

`ADR-O-361` [ONTO] **Calibration Laboratory Boundary** (S213)
Суть: лаборатория — надстройка над ядром на двух границах. (1) `overlay_constants()` — identity-патч ссылок на константы (app.core.constants + все from-import биндинги загруженных модулей; патч только модуля = тихая ложь эксперимента); verify на входе/выходе, полный откат, вложенность запрещена. (2) `ObservabilityTap` — единственный пассивный наблюдатель; отказ наблюдателя не роняет тик. Per-NPC параметры — НЕ константы: npc_overrides материализуются патчем NPC JSON во временной копии кампании. Вмешательства — только InterventionEvent → TickOrchestrator.execute (ADR-TZ08-1). LLM исключён (MockProvider, environment != production). Метрическое время — детерминированная проекция тиков; wall-clock — только метаданные (§15.2). Параллельные эксперименты — изоляция процессами. Зоны: MANNEQUIN / CHAOS / ENIGMA / WARNING / BROKEN (NaN|инварианты → BROKEN). Калибруемый параметр ADR-O-360 (DIRECT_OBSERVATION_RELIABILITY < 1.0) регистрируется в схеме пресетов с его taboo.
❌ Taboo: overlay без verify; вложенные/параллельные overlay в одном процессе; фейковая реализация [PLAN]-параметров; I/O или проброс исключений из Tap в каузальный поток; мутация NPCState/констант в обход границ; wall-clock/global random в контуре runner'а; silent except в путях патча (урок S207 / DEBT-R5).
Status: ACTIVE

`ADR-FOUNDATION-FREEZE` [ONTO] **Foundation Freeze (Stage 0)** (S212)
Суть: упразднена двойная истина состояния. Whitelist `_RUNTIME_TOP_LEVEL_KEYS` удалён, мерж рекурсивный `_deep_merge`; `JsonPersistenceAdapter` bypass закрыт — всё через `atomic_commit_all`; параллельный WorldTick-путь (`phase_2_world_tick.py`) превращён в stub, `wt_dirty` удалён; `write_to_legacy` → `to_persistence_dict` (только persistence layer).
❌ Taboo: расширение whitelist'ов для починки потери поля; прямой `save_scene` в обход `atomic_commit`; использование `wt_dirty`; вызов `write_to_legacy` в runtime.
Status: ACTIVE
Files: `svc/npc/npc_loader.py`, `svc/scene_state_manager.py`, `svc/game_loop/phase_2_world_tick.py`, `svc/npc/state_applicator.py`

`ADR-WRITE-GUARD` [ONTO] **NPCState Write Guard** (S212)
Суть: guard `__setattr__` в `NPCState` — прямая мутация полей вне `StateApplicator` и авторизованных SSOT-модулей поднимает `ArchitecturalViolationError`; прямые мутации persistence layer (`npc_loader.py`, `memory_manager.py`) переведены на `object.__setattr__`.
❌ Taboo: прямое присваивание `state.field = value` вне `StateApplicator`; обход guard через `object.__setattr__` в runtime-слое (только persistence).
Status: ACTIVE
Files: `mod/npc_state.py`, `svc/npc/state_applicator.py`, `app/errors.py`

`ADR-SSOT-EPISTEMIC` [ONTO] **Epistemic SSOT & Belief Delta** (S212)
Суть: `BeliefTransitionEngine` не мутирует `state.beliefs` напрямую: `commit` генерирует `BeliefDelta` (frozen), применяется через `StateApplicator.apply_belief_delta` — единственный физический write-path; структура `Cause` для provenance.
❌ Taboo: `state.beliefs.update()` вне `apply_belief_delta`; мутация убеждений без `Cause`.
Status: ACTIVE
Files: `svc/npc/belief_transition_engine.py`, `svc/npc/state_applicator.py`, `mod/npc/beliefs.py`, `mod/psychological.py`

`ADR-SSOT-ECONOMIC` [ONTO] **Economic SSOT & Avatar Ownership** (S212)
Суть: игрок = `avatar NPC` (id="player") в `StateApplicator.apply_batch`; прямые мутации `_avatar.body_state["money"]` устранены; дельты экономики через `StateDeltas(domain=ECONOMY)`; `StateApplicator.update_relationships` — единый write-API `RelationshipStore`.
❌ Taboo: прямая мутация `_avatar.body_state["money"]`; обновление `RelationshipStore` в обход `StateApplicator`.
Status: ACTIVE
Files: `svc/npc/state_applicator.py`, `svc/game_loop/__init__.py`

`ADR-CAUSAL-SPINE` [ONTO] **Causal Spine (Stage 1)** (S212)
Суть: причинная цепочка и детерминированный реплей. `TickOrchestrator` создаёт замороженный `WorldSnapshot` (deep copy) в начале тика → `EventCompiler`; `StateApplicator.apply` требует `cause: Cause` и пишет `CausalEntry` в `causal_ledger`; `NPCState.query_ledger`/`trace_causal_chain`; `MissingProvenanceError` при отсутствии cause.
❌ Taboo: `StateApplicator.apply` без `cause`; мутация `WorldSnapshot` после создания; прямая мутация `causal_ledger`.
Status: ACTIVE
Files: `svc/tick_orchestrator.py`, `svc/npc/state_applicator.py`, `mod/npc_state.py`, `mod/psychological.py`

`ADR-EVENT-VISIBILITY` [ONTO] **Event Visibility Filter** (S212)
Суть: `PerceptualKernel.can_observe(event, distance, observer_id, target_id)` проверяет `event.radius` и `event.visibility` (public/private/whisper); `ClaimEventSubscriber` использует его вместо жёсткого `HEARING_RADIUS`.
❌ Taboo: константы радиуса вместо `event.radius`; игнорирование `event.visibility`.
Status: ACTIVE
Files: `mod/npc_state.py`, `svc/events/claim_event_subscriber.py`

`ADR-O-364` [ONTO] **LLM Task Execution Boundary — Strict Reconstruction, Causal Backpressure & Per-Task Timeout** (S223-эра)
Суть: восстановление контракта ADR-O-343 для пула LLM-задач. (1) Строгая реконструкция: canonical failure → FAILED/drop + structured diagnostic, никогда raw dict/ambient. (2) Causal Backpressure: ambient overflow → DROP, canonical overflow → PRESERVE (вытесняет ambient); деградация canonical → ambient запрещена; causal class — из `task_type`, не `priority`. (3) Per-Task Timeout: `threading.Timer` вызывает `_abort_generation()` у router — освобождение воркера `ThreadPoolExecutor(max_workers=1)` без блокировки главного потока.
❌ Taboo: silent fallback на `payload_dict`; drop canonical при переполнении; деградация canonical до ambient; `priority` (int) для causal-классификации; `future.result(timeout)` без отмены реального LLM-запроса; `TaskState.FAILED` без отдельного ADR.
Status: ACTIVE
Files: `backend/app/services/game_loop/task_scheduler.py`, `backend/app/services/execution/dialogue_queue.py`, `backend/app/services/execution/dialogue_executor.py`

`ADR-O-363` [ONTO] **Unified Behavioral Ownership — Commitment Registry & Arbitration** (S215/S216; Stage 2A S203.1–S203.3)
Суть: один NPC — один активный поведенческий владелец; любая система порождает candidate, материализует только executor под активным commitment. Реестр `scene_state["active_commitments"]` (писатель — `CommitmentRegistry`) + `commitment_history` (cap 10/NPC) + `commitment_ordinals` (монотонные). Семантики COMMIT/CONTINUE/REJECT/INTERRUPT; INTERRUPT — контракт через `interrupt_traversal` (атомарен на двух рельсах, причины из закрытого реестра, расширение = мини-ADR); `commitment_id = H(tick, npc_id, action, ordinal)` — uuid4 запрещён; `cause ≠ interrupt_reason ≠ fail_reason`; три несводимых FSM-слоя (Task/Traversal/Commitment); SSM не классифицирует behavioral-семантику (cause verbatim, пустой → `UNKNOWN_LEGACY_SOURCE`); зеркало материализации ровно в ДВУХ точках (ProjectionEngine._apply_position primary / SSM.apply_change fallback); arbiter read-only (PASS|REJECT(DUPLICATE/INCUMBENT)), два invocation points (simulation.py Гейт① / movement_bridge.py Гейт②); `has_behavioral_owner` — строго проекция реестра; SSM.gc_traversals — единственный GC-владелец (INV-TRAV-ZOMBIE).
❌ Taboo: мутация реестра вне Registry; uuid4-ID; INTERRUPTED без причины; переиспользование/уменьшение ordinal; REJECT в реестре; слияние трёх FSM; третье зеркало/третий invocation point; auto-supersede в зеркалах; запись реестра из async-воркера; обход traversal-FSM без зеркала.
Status: ACTIVE (S203.1–S203.3 закрыты; A/B: SUPERSEDED→0, COMPLETED→100%; флаги: COMMITMENT_REGISTRY_ENABLED = ON с рождения (born-True c4b75107/S212, вертикаль GORAN 12/12; вся эпоха S215+ разрабатывалась при ON; вердикт Мастера KEEP-ON, COV-0 санация) — ARBITER_ENFORCEMENT/TRAVERSAL_OWNERSHIP_ENFORCEMENT default OFF)
Files (full: ADR-O-363_IMPACT.md): `dom/action_commitment.py`, `svc/action/commitment_registry.py`, `svc/action/commitment_arbiter.py`

`ADR-O-365` [ONTO] **Task/Windup/Sleep Ownership + Arbiter-INTERRUPT** (S223; Stage 2A S203.4)
Суть: владение распространено на всех исполнителей (dialogue-task — только canonical-класс `produces_claim ∨ has_proposition`, windup, sleep). Четвёртая семантика арбитра: INTERRUPT(PRIORITY_SUPERSEDE) при `candidate_priority > incumbent + INTERRUPT_THRESHOLD(=3)`; приоритет — доменная policy (`s203.4.v1`: EXPLORATION=1…WINDOWED=7), хранится с `PRIORITY_POLICY_VERSION`, в commitment_id не входит; REJECT(INCUMBENT_PROTECTED) ≠ INCUMBENT; терминальные зеркала task — через outbox (async-воркер никогда не пишет реестр; дренаж sync в двух точках); сон — state-based reconciliation после Фазы 0.6; terminal-mapping полный (CANCELLED/EXPIRED/FAILED(TASK_ERROR|TASK_CRASH|BLOCKED_TIMEOUT)/INTERRUPTED(TASK_VANISHED|WINDUP_STALE_INTENT)); `fail_reason` — симметрия закона №7; `domain/tasks.py` удалён (uuid4 в фабрике task_id — причина смерти, shim запрещён); Н-40: `_windup_registry`/`_pending_intents` → scene_state.
❌ Taboo: новый ownership-источник кроме active_commitments; executor-fallback в `has_behavioral_owner`; priority в commitment_id; смена PRIORITY_POLICY_VERSION без мини-ADR; auto-supersede в зеркалах; запись реестра из async-воркера; compatibility shim для domain/tasks.py; EXECUTING-uninterruptible как онтология; emergency-причины без живого продюсера.
Status: ACTIVE (контракт утверждён Мастером, вердикты D-1…D-9; флаги S203.4_OWNERSHIP_MIRRORS / S203.4_ARBITER_INTERRUPT default OFF)
Files (full: ADR-O-365_IMPACT.md): `dom/action_priority.py`, `svc/action/commitment_arbiter.py`, `svc/game_loop/task_scheduler.py`

`ADR-O-367` [ONTO] **Intervention Consequence Routing — Structured Semantics Branch** (S220; Lab M1)
Суть: вмешательства с каузальными дельтами (semantic_action ∈ HELP/BLACKMAIL/ACCUSE) маршрутизируются в `_process_player_action` на ActionConsequenceCompiler — тот же production write-path, что DM-конвейер. Ядро текст не парсит (L4.1): семантика приходит структурированной в InterventionEvent.payload; `action_id = f"interv:{tick}:{ACTION}:{target}"` — идемпотентность + replay; кампания лаборатории — init_campaign (зеркало P-MVP-1); диспетчеризация с DM-путём взаимоисключающая; расширение семантик — мини-запись на действие (прецедент O-362).
❌ Taboo: парсинг текста в ядре; вмешательства без структурной семантики; вызов компилятора мимо `_process_player_action`; недетерминированный action_id; init_campaign-обход при ожидаемых дельтах SSOT.
Status: ACTIVE (M1/S220; runtime: maid_lusya→player trust None→20.0)
Files: `backend/app/services/tick_orchestrator.py`, `backend/app/services/calibration/experiment_runner.py`, `backend/app/contracts/interventions.py`, `backend/tests/calibration_lab/test_m1_trust_intervention.py`

`ADR-O-368` [ONTO] **Calibration Lab Frontend Isolation Exception (Dev Enclave)** (S220)
Суть: Calibration Lab (frontend/map_editor/ui/lab_screen.py, Вариант B) — изолированный developer enclave с ограниченным исключением из frontend isolation policy (Устав §1.1) только для экспериментального чтения SSOT через прямые импорты (ExperimentRunner start/step/stop); точечный allowlist в `scripts/lint_frontend_isolation.py`. Обоснование (S220, N2): лаборатория — потребитель production causal spine (O-366), «не переписывать causal architecture ради лаборатории» (правило M1).
❌ Taboo: расширение allowlist без нового ADR; импорты backend в production UI; запись в ядро из lab_screen в обход ExperimentRunner/InterventionEvent (границы O-361 в силе).
Status: ACTIVE (S220, N2 APPROVED; IMPACT: отсутствует — создать stub)
Files: `scripts/lint_frontend_isolation.py`, `frontend/map_editor/ui/lab_screen.py`, `backend/tests/IPT.py`

`ADR-O-369` [ONTO] **Relationship Engine — онтологический контракт фазы A (M0)** (S224)
Суть: ТЗ-RE-01 v1.9 зафиксирован как контракт (`architecture/relationship_engine.yaml`): онтологическая классификация §5.0 (классы I–IV + TOMBSTONE + FORBIDDEN), 8 компонентов §4.1, владельцы/write-политика, запреты №1–35 с картой enforcement, tombstone-отрицательная онтология (Received, Bond, Infatuation, g, k_up/k_down/τ_n, η_s, β/T_half, H_i/ρ, σ, DeprivationHorizon), мораторий №35.2 (Class IV readout влюблённости до Р18), COLLISION-решение frustration (владелец NeedLevel.frustration; §5.2-поле = read-only проекция). Рантайм не менялся. Enforcement — `scripts/lint_relationship_engine.py` (CI + pre-commit): канонический набор узлов закрыт, scoped-греп запрещённых имён, запретные рёбра; контент-канон config/ вне сканирования. YAML ≠ второй источник истины: формулы §6 в контракт не переносятся.
❌ Taboo: воскрешение tombstone-сущностей под любыми именами (вкл. falling_in_love_score, romantic_attention, chemistry); формулы/коэффициенты §6 в yaml; расширение узлов без вердикта GPT; второй writer/store домена RE; удаление имён из forbidden-ядра линтера.
Status: ACTIVE (M0 закрыт; фазы B–K — по гейтам §10 ТЗ)
Files: `architecture/relationship_engine.yaml`, `scripts/lint_relationship_engine.py`, `docs/audits/ADR-O-369_IMPACT.md`

`ADR-O-370` [ONTO] **Relationship Engine — Phase B / M1a: субстрат потребностей** (S228)
Суть: контракты NeedSlot/NeedLevel (три раздельных аккумулятора: давление/сатурация/фрустрация)/PreferenceModel/HardConstraint + `RelationshipStateStore` над `scene_state["relationship_state"]` (статический сервис, прецедент CommitmentRegistry; persistence — только atomic_commit). Слоты sexual+intimacy; attachment отсутствует добровольно (гейты АТ-1..3). Красный инвариант M1a: создано МЕСТО ХРАНЕНИЯ, не механизм изменения — стор не вызывается рантаймом, поведение тика байтово идентично. Write-цепочка: `StateApplicator.update_needs` (единственный runtime-writer, caller-guard) → стор → scene_state; чтение — только frozen DTO, не мутирует scene_state; повреждённая структура — ContractValidationError.
❌ Taboo: расширение реестра need_id без вердикта GPT+ADR; второй writer/персистентный кэш/mutable read-проекции; собственный persistence-path; поля RE в NPCState; конфиг-авторинг needs до фазы M.
Status: ACTIVE (M1a; M1b — отдельный ADR-цикл O-371-серия)
Files: `backend/app/domain/relationship_contracts.py`, `backend/app/services/social/relationship_state_store.py`, `backend/app/services/npc/state_applicator.py`, `backend/tests/test_relationship_state_store.py`

`ADR-O-371` [ONTO] **W1 Spatial Topology — Object Relation Substrate** (S230)
Суть: реляционная нормализация мировой онтологии: 7 отношений canonical single-side на WorldObject (LOCATED_AT/HELD_BY/OCCUPIED_BY/CONTAINED_BY/SUPPORTED_BY/ATTACHED_TO/USED_BY); CarrierMode (FREE|HELD|CONTAINED|ATTACHED) — онтология авторитета позиции (позиция авторитетна только в FREE); матрица конфликтов сверх carrier-режимов — КАЛИБРУЕМАЯ ПОЛИТИКА, не онтология (вердикт S230). SSOT — `scene_state["world_objects"]`; `WorldObjectStore` — stateless фасад: read без lazy-init, повреждённая структура — громкий OntologyViolationError, write — только типизированные операции (spawn/establish/release/relocate), generic update(**changes) отсутствует by construction; auto-release запрещён; межобъектная валидация в сторе. Persistence — только через atomic_commit_all; снапшот — deepcopy-поле `WorldSnapshot.world_objects` (паттерн S215). W0 CONTRACT CORRECTION: topology_relations/containment stored/affordances stored/WorldObjectRegistry удалены (unconsumed PoC). Runtime-writers: 0 → первый — G3 (ADR-O-410).
❌ Taboo: dict-хирургия world_objects вне стора; второй источник объектов; presentation-поля в WorldObject; auto-release; policy-правила в W1; uuid4 object_id; собственный persistence-path; физика переноса в W1; подключение к TickOrchestrator/DecisionHub до causal writer.
Status: ACTIVE (S230; IPT 45/45, pytest 30/30, DoD GREEN)
Files (full: ADR-O-371_IMPACT.md): `backend/app/domain/world_object.py`, `backend/app/services/world/world_object_store.py`, `architecture/world.yaml`

`ADR-O-372` [ONTO] **W2 Affordances — Semantic Action Resolution** (S232)
Суть: pure resolver `(WorldObject, BodyStateView, npc_position) → SemanticAction[]` — действия с выполненными предусловиями СЕЙЧАС; precondition-кортежи сохранены на каждом действии для W3-ревалидации (скрытые гейты резолвера запрещены). `WorldActionType` — закрытый enum (19 значений; расширение = мини-ADR); INSERT_ITEM/REMOVE_ITEM зарезервированы; реестр предикатов v1 закрыт (7: IS_ALIVE/IS_CONSCIOUS/IS_CAPABLE — делегация vital_state ADR-123, STATE_IS, IS_ADJACENT_TO ≤1.5 м только в FREE, HOLDER_IS, OCCUPANT_IS). `BodyStateView` — frozen read-model (falsy body → ValueError). effective_state: door/container — state-поле FSM, chair — деривация (BROKEN>HELD>OCCUPIED>AVAILABLE). Пара OPEN+CLOSE в состоянии OPEN — для FSM-архетипов с обоими переходами (легальность решает W3). Substrate-only: 0 runtime-потребителей до G2.
❌ Taboo: stored affordances; LLM/IO/мутации в resolver; расширение enum/реестра предикатов без мини-ADR; скрытые гейты вне кортежей; чтение body_state мимо BodyStateView; @dataclass поверх enum-классов (инцидент S232: zero-field __eq__ схлопывает множества).
Status: ACTIVE (substrate-only; wiring — G2/O-378, writer — G3/O-410)
Files (full: ADR-O-372_IMPACT.md): `backend/app/domain/semantic_action.py`, `backend/app/services/world/affordance_resolver.py`, `backend/app/domain/body_state_view.py`

`ADR-O-373` [ONTO] **Body Idle-Projection Contract + Fatigue Consolidation + Delta-Policy Enum Unification** (S233; S2B.5)
Суть: (1) FLAT-контракт Phase 0.5: `NPCStateSnapshot` расширен плоскими READ-ONLY полями BodyEngine (velocity/activity/coupling_mode/body_mass); до S2B.5 подсистемы 2B.1–2B.4 были production-мёртвыми (unit-фикстуры = «объекты мечты»). (2) ONE POLICY TYPE / ONE REGISTRY / ONE ENUM IDENTITY: дубль ReductionPolicy в dto.py удалён (владелец models/state_delta.py); Enum Identity Split ломал policy-сравнение → PHYSIOLOGY молча падала в last-wins. PHYSICS_COMPOSITE = pass-through: физиологические дельты не редуцируются, применяются последовательно единым StateApplicator; generic additive-fallback для PhysiologyPayload запрещён. (3) Fatigue: BodyEngine — единственная per-tick проекция (two-way износ, инверсия energy; износ медленнее топлива — отдельный инвариант); legacy-писатели dormant; два payload-продюсера допустимы, два per-tick engines — НЕТ.
❌ Taboo: вторая per-tick fatigue-проекция; прямые записи body_state["fatigue"] мимо StateApplicator; duplicate enum/registry; generic PhysiologyPayload-ветка в _reduce_additive; raw-фикстуры BodyEngine в тестах; mutable-ссылки на body_state в снапшоте.
Status: ACTIVE (поведенческий гейт: n=6, e/h/nut≠0, fat=+0.075, snap_fat 0→3.0 монотонно)
Files (full: ADR-O-373_IMPACT.md): `backend/app/models/state_delta.py`, `backend/app/services/body/body_engine.py`, `backend/app/services/tick_utils.py`

`ADR-O-374` [ONTO] **Canonical Sleep-Coupling Predicates + Sleep Inversion Diagnostics** (S235; S2B.6 Phase A)
Суть: `is_sleep_coupling` в domain/body.py — единственный источник семантики «coupling-режим = физиологический сон» (SLEEP/DEEP_SLEEP/REM; DROWSY — не сон). Причина: string-identity split — продюсер писал литералы enum, потребители сверялись с фантомными "SLEEPING" из doc-drift → сон-физиология ×3 и sleep-ownership были мертвы с рождения (S233-гейт фикстурно-зелёный = объект мечты). Диагностика инверсии двух снов (поведенческий сон без ×3; бессонница с ×3 на ногах) — зонды отреверсированы, отчёты reports/DIAG_S2B6_*. Гварды-вечники (truth-table, membership-pin, grep).
❌ Taboo: строковые свитчи по coupling-литералам вне domain/body.py; фантомные литералы "SLEEPING"/"AWAKE" в коде/фикстурах/доках; обход is_sleep_coupling; второй per-tick physiological engine; калибровка sleep-констант до DUAL-TIME; fatigue→sleep_pressure как прямой мультипликатор.
Status: ACTIVE
Files (full: ADR-O-374_IMPACT.md): `backend/app/domain/body.py`, `backend/app/services/body/body_engine.py`

`ADR-O-375` [ONTO] **Physiological Sleep Onset Machine** (S236; S2B.6 Phase B)
Суть: сон = цепочка физических фактов: schedule-intent → `SleepOnsetEligibility` (чистое условие: intent ∧ NodeRole.BED ∧ settled ∧ alive ∧ ¬GAP9-блоки; не пишет состояние) → ФАКТ `body_state["sleep_onset_tick"]` (int|None, строго is not None; единственный писатель — SleepLifecycleService Фазы 0.6) → coupling-сон-семейство (двусторонний гейт: без факта потолок DROWSY; факт жив → переживает decay). Eligibility ≠ fact; no-BED ≠ resting. `wake_duration` — незажатый homeostatic аккумулятор; sleep_pressure = bounded derived: base × fatigue-модулятор (1 + fatigue/100×COEFF, v1=1.0) — НЕ sp+=fatigue, оси независимы. Wake: arousal-гейт ∨ intent-withdrawal; sleep_end-SSOT нет. Доставка тел к кроватям — эскалация (elig=True=0/1200 при верифицированной машине).
❌ Taboo: второй писатель sleep_onset_tick/wake_duration; вывод факта из coupling (обратная причинность); сон-режимы без факта; routine-строка как источник; калибровка до DUAL-TIME и доставки; прямая связь sp+=fatigue.
Status: ACTIVE
Files (full: ADR-O-375_IMPACT.md): `backend/app/domain/body.py`, `backend/app/services/npc/sleep_onset_resolver.py`, `backend/app/services/npc/sleep_lifecycle_service.py`

`ADR-O-376` [ONTO] **W3 Object FSM — Execution Substrate + Shadow Discovery Gate** (S237)
Суть: W3 = «ЧТО ПРОИЗОШЛО». Домен: `transition_object`/`damage_object` — чистые FSM-переходы; стор: `apply_transition`/`apply_damage` — коммит только на PASS («FSM определяет семантический переход; Store — где он становится World State»). `TransitionResult` (PASS|NO_OP|REJECT + reason, не bool) несёт old_state + topology_effect. OPEN-in-OPEN = легальный NO_OP; chair — политика над операциями отношений W1, не state-хирургия; MOVED = relocate (legacy); bed — честный UNKNOWN_ARCHETYPE до W4; damage ≥1.0 → терминал архетипа (container DESTROYED). Спавнер: editor objects → SpawnMapping (door+door_transition→door; chair; расширение = мини-запись), `object_id = wo_<md5(campaign:spawn_loc:editor_id)>` — IDENTITY ≠ LOCATION, uuid4 запрещён; только initialize_scene (сейв выигрывает). G1 shadow: discovery-тень AffordanceResolver после заморозки снапшота, до решений; `W3_SHADOW_ENABLED` default OFF; ноль writers/decisions/events. Контракт G2 (закрыт O-378) / G3 (закрыт O-410): STEAL = W5-интерпретация TAKE, WorldActionType не расширяется; TRANSFER — атомарный примитив W6; ownership/territory — relation-domains W5+, не поля (god-object запрещён). W-законы: W1=WHAT EXISTS, W2=WHAT IS POSSIBLE, W3=WHAT HAPPENS, W4=WHAT THE BODY CAN DO, W5+=WHAT IT MEANS.
❌ Taboo: доменный переход вызывает стор; except→REJECT (INV-SILENT-FAILURE); resolver читает живой scene_state; исполнение в обход ревалидации precondition-кортежей; DecisionHub object-specific ветки; поля owner/territory в WorldObject; STEAL как механика enum; identity содержит локацию; спавн вне initialize_scene; except:pass в тени.
Status: ACTIVE (G1 ✅ GREEN+ambient; G2 ✅ O-378; G3 ✅ O-410; мини-запись Living Activity EAT: SpawnMapping+food_portion, WorldActionType не расширялся)
Files (full: ADR-O-376_IMPACT.md): `backend/app/domain/object_fsms.py`, `backend/app/services/world/world_object_store.py`, `backend/app/services/world/world_object_spawner.py`

`ADR-O-377` [ONTO] **Non-Blocking Intelligence — Two-Speed World (LLM ≠ условие жизни мира)** (S238)
Суть: быстрый мир (движение/решения/память/отношения/время) НИКОГДА не ждёт медленного интеллекта. Три правила: (1) запрет шлагбаума — ни один sync-путь тика не содержит блокирующего LLM-ожидания (`future.result(timeout)` в стеке `idle_tick/execute` = нарушение); (2) актуальность при применении — stale-валидация (акторы живы, интент активен, тик-возраст ≤ N), протухшее отбрасывается наблюдаемо; (3) деградация без интеллекта — отсутствие LLM-ответа не останавливает быстрые следствия. Жизненный цикл мира ≠ жизненный цикл интеллекта: new_game/restart не управляет LLM-сервером, health-чек — часть протокола восстановления. Первый живой потребитель: `EXPERIENCE_DELTA_COMMITTED` (DeltaGate, observation-only).
❌ Taboo: `future.result()` в стеке тика; мир ждёт агента; применение консультации без stale-проверки; удаление быстрых последствий при LLM-таймауте; bypass outbox для «быстрого» применения LLM-результата.
Status: ACTIVE (cockpit-форма; production-форма реализована — ADR-O-382, S251)
Files (full: ADR-O-377_IMPACT.md): `backend/tests/sandbox/terminal_cockpit.py`, `backend/app/services/game_loop/task_scheduler.py`, `backend/app/services/memory/delta_gate.py`

`ADR-O-378` [ONTO] **W-Track G2 — Affordance Producer-Facts: первый живой мост W2→решение** (S239)
Суть: AffordanceSet НЕ параметр DecisionHub (hub object-agnostic; интерфейс под несуществующего потребителя запрещён) — продюсер превращает W2-факты в производный каузальный факт для СУЩЕСТВУЮЩЕГО канала: `OpportunityContext.weapon_access` (закрытие DEBT-OPP-PRODUCER). Факт = `holder==npc_id ∨ (CarrierMode.FREE ∧ IS_ADJACENT_TO)` — предикат из закрытого реестра W2; WEAPON_ARCHETYPES — калибруемая policy (расширение = мини-запись, npc_id-хардкоды запрещены). Контур: guarded-продюсер (`W3_G2_ENABLED` default OFF = no-op) → `TickState.affordance_facts_map` (frozen) → pipeline: пустая карта = честный False, байт-идентично легаси; сигнатуры DecisionHub не менялись. GORAN β G2 GREEN (honest-zero; engine-флип 0.50→0.70 юнит-доказан). Закон-урок (инцидент H5): все A/B-харнессы обязаны патчить `settings.saves_dir` до `build_game_loop` — иначе мутация production-store.
❌ Taboo: AffordanceSet как параметр DecisionHub до W5-потребителя; object-specific ветки в DecisionHub; расширение реестров W2 ради weapon-фактов; writers/IO/LLM в affordance_facts; чтение живой scene_state (только замороженный снапшот); A/B-харнесс без патча saves_dir; npc_id-хардкоды в WEAPON_ARCHETYPES; G3-семантика в G2-коде.
Status: ACTIVE (G2 ✅ GREEN; G3 закрыт — ADR-O-410)
Files (full: ADR-O-378_IMPACT.md): `backend/app/services/world/affordance_facts.py`, `backend/app/services/tick_orchestrator.py`, `scripts/w3_g2_simple.py`

`ADR-O-382` [ONTO] **Intelligence Queue — Non-Blocking Dialogue Extraction (production-форма ADR-O-377)** (S251; закрытие DEBT-RE-D2A)
Суть: LLM-экстракция диалога декомпозирована от момента события. При `D8P_ENABLED=1` (default OFF = байт-идентично, INV-D8P-NOOP): подписчик NPC_SPOKE enqueue'ит IntelligenceTask (task_id детерминированный, uuid4 запрещён) неблокирующе + немедленный STM-ход с placeholder intent="dialogue" (существующая семантика деградации); исполнение — FIFO через существующий executor-рельс TaskScheduler (второго LLM execution domain НЕТ); результат → STALE-гейт → применение ТОЛЬКО через MemoryManager session API (Закон 4.1.2). Вердикты владельца (D8P_PRE_FLIGHT §13): extraction decoupling ONLY (генерация/R4A не трогаются); окно STALE N=3 — calibration; D8P = time bridge, НЕ state authority — DeltaGate не расширяется (session-семантика → MemoryManager, междоменный мост запрещён); FIFO без retry в v1; one event.id → ≤1 task → ≤1 applied; lifecycle ENQUEUED/EXECUTED/APPLIED/STALE_DISCARDED/FAILED — собственный наблюдаемый реестр, НЕ TaskState.
❌ Taboo: `future.result` на loop-потоке; применение STALE; тихий discard; расширение DeltaGate.WHITELIST под session-семантику; второй LLM execution domain / executor в обход router-сериализации; retry в v1; uuid4 task_id; применение мимо MemoryManager session API; ON по умолчанию; правка router.py; слияние lifecycle IntelligenceTask с TaskState.
Status: ACTIVE (S251: P2-ПОСЛЕ 8.37с при baseline 110.96с; RE-D2 23→0; d8p_intelligence_test 23/23; 2026-12-25 fix дедлока sync-исполнителя: Lock→RLock в intelligence_queue:128 — поведение с реальным пулом идентично, INV-D8P-NOOP не затронут, см. IMPACT «Fix 2026-12-25»)
Files (full: ADR-O-382_IMPACT.md): `backend/app/services/events/npc_dialogue_subscriber.py`, `backend/app/services/game_loop/task_scheduler.py`, `backend/app/services/memory/memory_manager.py`

`ADR-O-383` [ONTO] **Embodied Constraint — Chronic Body Axes → Feasibility (V1)** (S250)
Суть: замыкает causal edge, доказанный RED-оракулом GC-09B (S249): острые оси (pain/shock/blood_loss) уже ветоируют через production-контур pressure_translator → ActionSpaceCompression → feasibility; хронические оси выносливости в словарь veto не входили. V1 = расширение словаря veto осями fatigue/energy (v1-минимум; hydration/sleep_pressure — CALIBRATION_CANDIDATE вне v1: sleep имеет отдельный SLEEP_GUARD, семантика не доказана). Action-set = семантический прецедент acute blood_loss: FLEE/ATTACK/APPROACH/MANIPULATE; INTIMIDATE исключён — расширение Body→Social-угла без отдельного доказательства запрещено (Q2). Cap 0.3 = «существенно затруднено», не «невозможно» (chronic, не острый incaps). Пороги — CALIBRATION_CANDIDATE (Calibration Lab), НЕ игровые истины: ADR отвечает «может ли Body ограничивать Action», калибровка — «при каком значении и насколько». Границы V1: availability-тракт не читает тело; motor_output_mult (D-MOM) не оживает; sleep-семантика не решена; V2 (BodyStateView→availability) преждевременен — удвоение при живом контуре.
❌ Taboo: жёсткие пороги в коде как игровые истины; INTIMIDATE в chronic-наборе; смешение с motor_output_mult-находкой; авторасширение на все оси без доказанной семантики; второй параллельный body-путь (V2/V3).
Status: ACTIVE (PRE-FLIGHT 2026-09-05, вердикты Q-A/Q-B/Q-C/Q-D/Q2; IMPLEMENT — RED→V1→GREEN за сессию)
Files: `backend/app/services/cfrm/pressure_translator.py`, `backend/tests/gameplay/test_gc09_body_causality.py` (IMPACT: отсутствует — создать stub)

`ADR-O-384` [ONTO] **Living Activity — Desire/Activity/Outcome онтология + срез EAT** (S252)
Суть: замыкание разрывов NEED→…→WORLD CHANGE; флаги default OFF = байт-идентичный no-op. Сущности: Desire (персистентный L2.8, multi-cause provenance L-M1: Tuple[(source,weight)]), ActivityState (факт с причиной+адресом по рождению, resume-токен step_index+step_started_tick), SuccessCriterion (predicate в Goal, не строка). Компоненты: desire_generator (Фаза 0, DESIRES_ENABLED), activity_catalog (L-A2 Catalog Freedom; SLEEP не входит — телесный эталон), activity_lifecycle_service (Фаза 0.7, обобщение сонного шаблона: settled-eligibility → MOVE по рельсу ДО Гейта① → G3 W2-ревалидация предусловий → типизированные мутации стора → терминал damage-O6 + явный release + outcome-факт). Насыщение: сброс ТОЛЬКО терминалом (NO_LABEL_SATISFACTION); гейт living_activity_owns_needs = ОБА флага парой (частичное включение = спираль голода); подавление двойного трека legacy_need_suppressed. Законы Мастера: L-A1 Role Non-Authority, L-A2 Catalog Freedom, L-A3 Slow Strategy Loop, L-A4 StrategyProjector Diagnostic Only, L-A5 BC-1 Facts Never Commands; food_portion — мини-запись ADR-O-376 (потребление = BODY_ACTION, WorldActionType не расширялся).
❌ Taboo: ярлык как источник насыщения; четвёртый реестр active_activities; CONSUME/GIVE в WorldActionType без мини-ADR; object-хирургия мимо WorldObjectStore; AffordanceSet как параметр DecisionHub; флаги по-одиночке; desires как L3-эфемер; uuid4; ручной сброс needs вне терминала.
Status: ACTIVE (EAT 12/12; срезы WORK ✅ O-391, SOCIAL ✅ O-396)
Files (full: ADR-O-384_IMPACT.md): `backend/app/domain/desire.py`, `backend/app/domain/activity.py`, `backend/app/services/npc/activity_lifecycle_service.py`

`ADR-O-385` [ONTO] **Speech-Tube Sanitation — SELF_TALK_SENTINEL + SpeechExposure Contract** (S253)
Суть: четыре уровня речи (private-когниция ≠ экстернализованный солилоквий ≠ whisper ≠ public). (1) SELF_TALK_SENTINEL: солилоквий = слышимое бормотание без агента-адресата — фантом не имеет STM/рёбер/L1; подслушивание легально. (2) NpcDialogueSubscriber — седьмой rel-write-маршрут замкнут на RelationshipWriteGate. (3) Мембрана адресата can_obobserve → can_observe (S192-паритет, fail-open). (4) exposure_radius() SSOT-лестница: private 0 / secret 1.5 / whisper 3 / normal 6 / loud 10 / shout 15; 999-дефолт ambient запрещён.
❌ Taboo: новый dialogue-субстрат (§ENIGMA-002); radius-хардкод у продюсеров NPC_SPOKE; прямые .update() отношений мимо гейта в speech-трубе; agent-обработка сентинела-адресата; расширение лестницы без мини-ADR.
Status: ACTIVE
Files (full: ADR-O-385_IMPACT.md): `backend/app/domain/communication.py`, `backend/app/services/events/npc_dialogue_subscriber.py`

`ADR-O-387` [ONTO] **Dialogue Integrity Axes — Liveness/Exposure/Journal/Pacing** (S254; GC-DIALOGUE-01 Stage-1)
Суть: четыре оси честности речевого контура player↔NPC. (1) LIVENESS: терминал «owner DEAD → EXPIRED» канонического ADR-O-365-мэппинга доведён до диалоговых задач в 4 точках диспетчеризации + worker-гейт (последняя точка перед executor.execute — покрывает in-flight и будущие dispatch-точки by construction); провайдер живости — LifeEngine-снапшот; fail-open S198-паритет; посмертная реплика не материализуется. (2) EXPOSURE AT MATERIALIZATION: NPC_SPOKE/COMMUNICATION_CLAIM несут radius = exposure_radius(semantic) — до фикса вся production-речь жила на хардкоде 10.0 «loud» при зелёной батарее. (3) PLAYER JOURNAL: порог подслушивания из event.radius, fail-open 8.0; private 0 — никогда. (4) TAB PACING: фокус диалога = presentation-режим внимания (опрос ÷4, floor 125 мс; фриз 30с удалён); тики/RNG/реплей-детерминизм инвариантны pacing'у by construction (ADR-O-344, §14).
❌ Taboo: новый dialogue-субстрат; liveness-гейт с собственным реестром смерти (только канонический DEAD→EXPIRED); radius-хардкод у продюсеров речи; «диалог-режим симуляции»; self-relevance/secret-семантика в речи (M2/D); подделка тестами (анти-подделка: срезы «после речи» + target_id=player).
Status: ACTIVE (сценарий GREEN, micro 26/26, IPT 45/45, GORAN β + vertical GREEN; живая-сессия пп.1–2 — чеклист за Мастером)
Files (full: ADR-O-387_IMPACT.md): `backend/app/services/game_loop/task_scheduler.py`, `backend/app/services/execution/dialogue_materializer.py`, `backend/tests/micro/test_dialogue_liveness_gate.py`

`ADR-O-388` [ONTO] **Player Speech Claims — Testimony-Симметрия player→NPC** (S255; GC-SOCIAL-01 Stage-1.5)
Суть: речь игрока = локальное социальное событие мира, не UI-окно. G1-мост: путь «уста игрока → убеждение NPC» отсутствовал (подписчик PLAYER_SPOKE был только L2-памятью) — `ClaimEventSubscriber.on_player_spoke` = зеркало on_npc_spoke: PLAYER_SPOKE + DM-вектор (semantic_action/target_reference/target_id из intent_resolution живого DM) → Proposition (ACCUSE→STOLE subject=target / THREATEN→ATTACKED subject=player с S202-origin-переносом источника звука на жертву / HELP→HELPED) → делегация on_claim_event — мембрана унаследована целиком (distance + can_observe по event.radius). Без DM-вектора — no-op: Stage-1.5 НЕ понимает речь (граница M2/D).
❌ Taboo: парсинг смысла реплики вне DM-вектора; self-relevance/«речь обо мне»-детекция; второй belief-путь мимо ClaimEventSubscriber/мембраны; инъекция belief/event/intent NPC-стороне; поведенческий хардкод реакции свидетеля (интент-семейство или задокументированный top-3 — фальсифицируемо, не скрипт); «если рядом X → вызвать X».
Status: ACTIVE (замок 4/4, батарея 30/30, S1/S3 интеграционно; S2.6–8 end-to-end = живая сессия; долги: DM-ACCUSE недетерминизм при живом LLM — решение Мастера; read_trust=None в harness-мире — V2-бутстрап пар player)
Files (full: ADR-O-388_IMPACT.md): `backend/app/services/events/claim_event_subscriber.py`, `backend/tests/micro/test_player_speech_claim.py`

`ADR-O-389` [ONTO] **NPC Interrupt & Intent Substrate — Will-Persistence + Task Stale-Intent Gate** (S257; GC-INTERRUPT-01)
Суть: (1) СУБСТРАТ (закрытие DEBT-INTENT-SOURCE): решение NPC — долговечное состояние по всему рельсу: DecisionHub.compute → StateDeltas(intent, intent_tick) (решение есть даже без дельт) → intent-only-провод в delta_buffer → apply_batch → intent-ветка _apply_deltas (инерция: смена → мягкий сброс 30% прогресса, сохранение → инкремент) → NPCState.intent (SSOT, WRITE-GUARD) → полный 6-полевой persistence-блок (частичная проекция запрещена — ложная семантика «вечно только что сменился») → round-trip. (2) ГЕЙТ: четвёртая причина смерти диалоговой задачи — воля владельца: _owner_intent_flees (зеркало _owner_is_dead; fail-open S198-паритет; СТРОГО после death-check — смерть сильнее) на 4 точках диспетчеризации; терминал INTERRUPTED(INTERRUPT_TASK_STALE_INTENT) — reason-константа закона №16; outbox расширен до 4-кортежа (npc, outcome, fail_reason, interrupt_reason — D-6: причина прерывания ≠ причина провала). Граница: B действует из собственной причинности, НЕ зная о разговоре; прерывание = побочный эффект мир-действия на волю A, симметрично смерти; in-flight доигрывается; LLM без causal authority.
❌ Taboo: второй writer NPCState.intent (SSOT: StateApplicator); гейт с собственным реестром намерений; чтение CommitmentRegistry из гейта; event-bus как источник воли; «if драка рядом → interrupt»; B-знание о разговоре; self-relevance/понимание речи (M2/D); расширение предиката за flee без семантической таблицы birth↔current; частичная проекция intent-блока; запись реестра из async-воркера.
Status: ACTIVE (E1+E1b+E2 GREEN; golden 180 интентов/30 тиков, max duration 29 — инерция впервые жива, вердикт S213/DEBT-INTENT-SOURCE перевёрнут; боевой контур доказан hp-дельтой, органическое flee-перерешение — за S3-калибровкой)
Files (full: ADR-O-389_IMPACT.md): `backend/app/models/npc_state.py`, `backend/app/services/npc/state_applicator.py`, `backend/app/services/game_loop/task_scheduler.py`

`ADR-O-390` [ONTO] **Epistemic Self-Relevance Channel — «клейм обо мне» как отдельный канал** (S258; GC-RELEVANCE-01)
Суть: слушатель обязан различать «утверждение о третьем лице» и «утверждение обо мне»: до S258 клейм о самом агенте записывался как новость о третьем (perceived_threats содержал самого агента, trigger_proposition мог навести warn на себя). Развязка в EpistemicContextResolver.resolve: записи с subject_id == agent_id → claims_about_self / max_self_confidence (runtime-only поля, сериализация не затронута), полностью исключены из perceived_threats / perceived_violations / max_confidence / trigger_proposition. Потребление (R2): to_modifiers даёт консервативный разговорный буст talk = max_self_confidence × 0.5 (вдвое ниже threat-буста S198 — салиентность, не паника). Граница v1: предикат = только subject_id == agent; ветка object_id == me не тронута; реакция на клейм (RESIST/MODIFY) — следующая ступень лестницы.
❌ Taboo: self-клейм в perceived_threats/violations/trigger; self-relevance как множитель confidence в BeliefRevisionEngine (salience ≠ доверие, №51); реакционные ключи (attack/flee/warn) от self-канала до слоя RESIST/MODIFY; телепатия (канал только внутри мембраны услышанных клеймов); второй writer EpistemicStore; сериализация EpistemicContext; object_id==me-ветка без отдельной семантической таблицы.
Status: ACTIVE (замок 9/9, батарея 61/61, IPT 45/45; end-to-end при живой llama — кандидат живой-сессии)
Files (full: ADR-O-390_IMPACT.md): `backend/app/domain/epistemology.py`, `backend/app/services/npc/epistemic_context_resolver.py`

`ADR-O-391` [ONTO] **WORK Vertical Slice — замыкание «Intent.TRADE → WORLD CHANGE» минимальной сделкой** (S256; Living Activity, третий вертикал)
Суть: потребность → желание → сделка с другим агентом → обмен → изменение мира → исход обоим → следующий тик читает новый SSOT. Канал «давление желания → TRADE» в пайплайне (WORK-gated, urgency × WORK_TRADE_PRESSURE_K=1.0 — якорь шкалы; pressure deforms, not commands — DecisionHub не тронут). ORDER = Transaction(PROPOSED→ACCEPTED→COMPLETED/FAILED) с маршрутизацией к продавцу предмета желания (социальный адресат SocialTargetResolver ≠ экономический контрагент) и дедупом «один открытый заказ на покупателя». SERVE = work-pass Фазы 0 (target_ref = order_id; эль — goods-онтология, не WorldObject); терминал SERVE = точка расчёта: settle_order — валидация ДО мутаций → атомарный SSOT-обмен → COMPLETED → ACTIVITY_OUTCOME обоим + терминальное гашение давления покупателя («насыщение пишет только терминал», EAT-прецедент). Захороненный контур AUDIT #6 НЕ воскрешается (L-W7). Координация §11.1.1: заявлен как O-389 — двойная заявка, перенумерован в O-391 (20 код-сайтов обновлены).
❌ Taboo: воскрешение TransactionEngine/TradeResolver/RandomMarketState/TravellerGenerator/EconomicIntent (BURIED — археологический слой, не долг); второй economic pipeline; GIVE в WorldActionType (compound-барьер W3); DecisionHub проводит сделки/бухгалтерию; неатомарный обмен (FAILED не меняет мир); мутации вне SSOT-профилей (INV-WORK-PERSIST); WORK_ENABLED=OFF с новым causal footprint; повторный settle терминального Transaction; K канала подбором перебора.
Status: ACTIVE (юнит 17/17, SUPERBOX W1–W5 GREEN, IPT 45/45; EAT-регресс байт-идентичен базе)
Files (full: ADR-O-391_IMPACT.md): `backend/app/services/economy/work_orders.py`, `backend/app/services/npc/activity_lifecycle_service.py`, `backend/app/services/phases/post_decision.py`

`ADR-O-392` [ONTO] **P7 Disclosure Verbalization & Eavesdrop Provenance Label** (S259)
Суть: два закона M4-лестницы. (1) VERDICT PRECEDES WORDS: вердикт decide_disclosure выносится ДО вербализации, РОВНО ОДИН раз на реплику (инвариант Мастера); вердикт = данные — сериализуется в промпт как поведенческая директива [ДИРЕКТИВА РАСКРЫТИЯ: LEVEL] (REVEAL/PARTIAL+fraction/HINT/DENY/REDIRECT — P5 решил ЧТО, P7 вербализует КАК, LLM не решает) И эмитится DIALOGUE_OUTCOME из той же вычисленной величины; повторный вызов decide_disclosure = DOUBLE TRUTH вердикта. (2) EAVESDROP LABEL IS PROVENANCE: метка подслушанной реплики — из KnowledgeItem.secret_id спикера, НЕ из текста (PROVENANCE, NOT STRINGS); FULL ⇔ exposure ∈ {secret, whisper} → IDENTIFIED; иначе CLUE; без проводки/знания → (None, None) = observation only, fail-open. Открытое: DEBT-E1-WIRING — set_epistemic_wiring никем не вызывается (P7-B wired, P7-A тест-доказан).
❌ Taboo: второй вызов decide_disclosure «для события»; парсинг текста реплики для метки; расширение гвардов E1/E2; mark_discovered вне Bridge (Р1); правка SSOT-радиусов; LLM решает уровень раскрытия.
Status: ACTIVE (RED 6F/3P точный прогноз → GREEN 9/9; T5 монополия GREEN)
Files (full: ADR-O-392_IMPACT.md): `backend/app/services/execution/dialogue_executor.py`, `backend/app/services/events/npc_dialogue_subscriber.py`

`ADR-O-393` [ONTO] **Determinism Foundation — кросс-процессный детерминизм причинного контура** (S261; IRON RIVER Phase A+B)
Суть: контракт D «same inputs → same trajectory, кросс-процессно» — ВЫПОЛНЕН: 3×MATCH на каноне b8eb93ca. Закрыты четыре P0-брейкера IRON RIVER (wall-clock в состоянии / admission речи / боевой RNG / изоляция лаборатории) + два живых production-бага (Н-18 двойной трек activity↔schedule; гонки за порции). Финальный корень изоляции: LifeEngine.sessions_dir = settings.data_dir/"sessions" — подмена settings.data_dir на temp-копию обязательна (аргумент build_game_loop НЕ изолирует sessions_dir). Методология: красно-зелёный A/B-гейт (канон-хеш 2×150 тиков) + полевой дифф + per-tick трасса + снимок-дифф мутирующих файлов — 9 гипотез, 1 истина, ноль вслепую. PYTHONHASHSEED=0 + cool-down 3с + router-stub — обязательные условия лаборатории.
❌ Taboo: wall-clock в каузальных полях состояния; uuid4/Python-hash в kernel-событиях; admission по реальному времени; лаборатория без подмены settings.data_dir; обрезка памяти NPC в тест-копиях; atexit-очистка на Windows с SQLite (родительская); диагностика в гейт-файле; inline-python в PowerShell (файлы); оптимизация до зелёного гейта; вердикты на полном диске.
Status: ACTIVE (Phase A+B GREEN: 3×MATCH, IPT 45/45, EAT/WORK GREEN; IMPACT: отсутствует — создать stub)
Files: `backend/app/services/game_loop/task_scheduler.py`, `backend/app/services/npc/life_engine.py`, `backend/tests/sandbox/iron_river_*.py` (7 NEW харнессов)

`ADR-O-394` [ONTO] **Causal Slice 1 — DesiredChange: цель первична, способ выбирается** (S262; R5)
Суть: первый вертикальный срез причинного слоя (рамка Мастеров R2-R4). Доменный объект DesiredChange {who, reason, state_type, target_of_change, addressee, method_weights} — причинно определённое изменение, возникающее из состояния/правил (НЕ из LLM, НЕ из победы интента) ДО выбора способа. Срез: угроза → «B.stop_hostile». Законы CS1-CS6: CS1 причина первична — гейт threat≥0.35 + атрибуция из двух живых источников (fear-ось SSOT / Proposition.ATTACKED belief); CS2 цель ДЕФОРМИРУЕТ, не приказывает — to_modifiers → 8-й модификатор Modifier Contract (ADR-O-355), DecisionHub остаётся единственным решателем; CS3 target_of_change ≠ addressee; CS4 оценка способов собирает СУЩЕСТВУЮЩИЕ машины (disposition, drives L3, отношения SSOT, союзники, body_state — ноль дубликатов); CS5 LLM — только вербализация после выбора; CS6 ноль новых интентов/менеджеров. Доказано: «один DesiredChange → разные способы» (слабый → flee-доминанта; стражник+союзники → call_for_help/intimidate — детерминированно). V1-калибровка консервативна (_SCALE=0.6, сдвигает, не переворачивает).
❌ Taboo: порождать интент минуя DecisionHub; LLM как источник DesiredChange; мутация мира продюсером; второй решатель; новые Intent-enum-значения ради среза.
Status: ACTIVE (S262; RED ImportError-контракт → GREEN 8/8)
Files (full: ADR-O-394_IMPACT.md): `backend/app/domain/desired_change.py`, `backend/app/services/npc/causal_slice_threat.py`, `backend/app/services/npc/decision_hub.py`

`ADR-O-395` [ONTO] **Causal Slice 2 — Capability: выбор адресата из способности мира** (S263; R6)
Суть: hunger → DesiredChange(need/resource) → capability-скан (кто способен дать) → addressee B → method_weights {trade, request_service, steal}. Законы CS7-CS13: CS7 capability = ПРОЕКЦИЯ существующего SSOT (в hunger-домене — EconomicProfile.has_good; решение валидно только для hunger-домена, НЕ «capability = EconomicProfile»; будущие проекции inventory/role/knowledge/authority/ownership/skills); «Capability Manager» и второй SSOT запрещены; CS8 Desire не мутируется при адресации; CS9 capability-вакуум = честный None, НЕ fallback на ближайшего; CS10 выбор B = capability × trust × достижимость (причинная цель не проигрывает близости); CS11 предметный/социальный развилка; CS12 анти-двойной-счёт (eco_modifiers безликие + causal_modifiers адресованные; сумма ≤1.0); CS13 контрфактический закон: срез причинен ⟺ изменение мира меняет candidate set → methods → action. Viability-гейт: все способы мертвы → None («наличие capability ≠ наличие пути»).
❌ Taboo: «Capability Manager»/второй capability-SSOT; объявление «capability = EconomicProfile» за пределами hunger-домена; fallback на ближайшего при вакууме; мутация Desire при адресации; npc_id-хардкоды steal-базы (только архетип, S209); запуск steal-веса при will ∉ {broken, deceptive}; сумма method_weights > 1.0; реализация общей формы agent×operation×resource в этом срезе.
Status: ACTIVE (2a GREEN 14/14; 2b — координационный пункт)
Files (full: ADR-O-395_IMPACT.md): `backend/app/domain/desired_change.py` (acquire_resource), `backend/app/services/npc/causal_slice_hunger.py`, `backend/tests/gameplay/test_r6_causal_slice_hunger.py`

`ADR-O-396` [ONTO] **SOCIAL Vertical Slice — «потребность в другом → изменившиеся отношения»** (S264)
Суть: D1–D4 production-доказательство (LLM-free, sync-труба, ×3 детерминированно): EMA-давление → социальный intent → SocialTargetResolver-адресат → NPC_SPOKE-взаимодействие → RelationshipStore trust-мутации (5 NPC) → EMA next-tick. Закрыто четыре живых бага: idle-немота (рудиментный pending_tasks-гейт BUG-CORE-010), dequeue-PACING-break, валидатор broadcast-интентов (TICK_CRASH), enqueue-спам (дедуп+CANCELLED). Семантика 'all' для SPREAD_RUMOR/CALL_FOR_HELP канонизирована в валидаторе.
❌ Taboo: персональный target для broadcast-интентов ('all' легален); enqueue-молчаливый skip без terminal (CANCELLED-протокол); гейт execute_pending по scene.pending_tasks (DialogueQueue — отдельный SSOT); PACING-break на game-time оси; sync-пул в production (только тест-зона).
Status: ACTIVE (D1–D4 ×3 GREEN; IMPACT: отсутствует — создать stub)
Files: `backend/app/services/game_loop/__init__.py`, `backend/app/services/game_loop/task_scheduler.py`, `backend/tests/sandbox/superbox_social_deterministic.py`

`ADR-O-397` [ONTO] **Causal Slice 3 — Grievance: холодное последействие вреда** (S265; R7)
Суть: накопленный вред (trust-дефицит ≤-12 по осям RelationshipStore A→B) в холодной фазе (угроза ушла) → DesiredChange(reason=grievance, target=вредитель) → method_weights по именованным факторам → Modifier Contract. CS14 grievance = ПРОЕКЦИЯ осей, не сущность (флаги/Store/второй SSOT запрещены); CS15 горячее/холодное разделение с R5 (O-394): threat_gradient ≥ 0.35 — территория угрозы; обида — то, что остаётся, когда угроза ушла; каскад threat > hunger > grievance; CS16 жертва может молчать: страх×бессилие×одиночество → честный None. Способы — существующие интенты: intimidate/warn/spread_rumor/call_for_help. Контекст-гейт: изолированная сцена без чужих → None (обида — социальный акт). НАХОДКА: срез вскрыл спавшую дыру intent-without-target — системное лечение 2b-ii addressee→_resolve_target.
❌ Taboo: grievance-сущности/флаги (is_angry, planning_revenge)/GrievanceStore/второй SSOT; активность при горячем threat (CS15); нарушение молчания жертвы (viability); npc_id-хардкоды; новые интенты под месть; сумма весов > 1.0.
Status: ACTIVE (GREEN 10/10; production-доказан живыми обидами канона без инъекций; 2b-ii — координация)
Files (full: ADR-O-397_IMPACT.md): `backend/app/domain/desired_change.py` (REASON_GRIEVANCE), `backend/app/services/npc/causal_slice_grievance.py`, `backend/tests/gameplay/test_r7_causal_slice_grievance.py`

`ADR-O-398` [ONTO] **Seal Semantics, DriftLab Lifecycle & Legal Copy Optimization** (S269)
Суть: (1) SEAL — immutability WorldEpoch по построению: ReadOnlyDict/ReadOnlyList (isinstance-контракт scene_state сохранён; мутация = громкий TypeError); WorldView-чтение оборачивает контейнеры с кэшем на эпоху; move-semantics S266 сохранён; прецедент `__deepcopy__` → return self («immutable by construction → шаринг безопасен»). (2) LIFECYCLE: TaskScheduler._executor_pool не имел shutdown и переживал GameLoop.dispose() — закон: dispose владельца ОБЯЗАН дренировать собственные воркеры ДО закрытия ресурсов (shutdown(wait=True, cancel_futures=True) первым шагом; бесконечный join запрещён). (3) LEGAL COPY: «каждый байт deepcopy обязан иметь архитектурную причину быть скопированным» — цепочка: cProfile → call site → объём → зачем копия → последний consumer → изоляция? → benchmark → IPT → DriftLab MATCH. Принято: C1 seal-sharing, C2 ленивый npc-снимок (копия за тик ради мёртвого читателя недопустима), C3 fsync-лог-гейт лаборатории. ЗАФИКСИРОВАНО: input boundary deepcopy = CURRENTLY RETAINED (move проигрывает copy+seal — измерено, не мнение: 79.9–90.2 vs 105.3–124.5 мс/тик); commit↔input = EPOCH-FINAL BOUNDARY, не разбирать по одному сайту. Догма «deepcopy неприкосновенен» запрещена наравне с догмой «deepcopy убрать».
❌ Taboo: мутация ReadOnly* через каст в обход гварда; расширение запечатки на root-уровень state (ломает move-semantics S266); dispose без drain своих воркеров; бесконечный join в teardown; удаление несущей копии по одному сайту без Epoch-финала; оптимизация копий без полного цепочного доказательства.
Status: ACTIVE (IPT 45/45, epoch 7/7, DriftLab 10k×2 MATCH; перф 132.4→66.0 мс/тик)
Files (full: ADR-O-398_IMPACT.md): `backend/app/domain/world_epoch.py`, `backend/app/services/game_loop/__init__.py` (dispose-quiesce), `backend/app/services/scene_state_manager.py` (C2)

`ADR-O-399` [ONTO] **Worker Effect Outbox — async compute, deterministic commit** (S270)
Суть: воркер-поток `_process_tasks_async` лишается права прямых observable-эффектов (bus.publish / recent_dialogues.append / record_talk / speech_reset из worker-thread превращают arrival-time в скрытую причинную переменную — доказанный спарк DEBT-10K-MISMATCH). Контур: worker compute → frozen `_TaskArtifactRecord` (submit_tick, task_id, events, dialogue_entry, economy_talks, speech_reset) → outbox → main-thread deterministic drain → observable world. Воркер производит ТОЛЬКО данные. Дренаж — ровно две точки (симметрия S203.4), обе безусловные (дренаж и при pending_tasks == 0); сортировка по стабильному ключу (submit_tick, task_id); применение в порядке, зеркалящем существующую последовательность эффектов воркера. W5 (поправка Мастера): submit в эпоху N → artifact ready → первая drain boundary → атомарное применение; `worker completion timing ≠ world causal timing` — LLM-латентность не меняет порядок событий/реплик. Сопутствующий фикс: dialogue_queue task_id → детерминированный (uuid4 в ключе сортировки делал W5 недоказуемым; прецедент запрета — ADR-O-365). Главный гейт 10k×2 MATCH = закрытие DEBT-10K-MISMATCH. STATUS-MODEL: EVENT (объективно произошло, event_tick=submit_tick) ≠ EXPERIENCE (когда субъект получил, arrival-time легален) ≠ MEMORY (что сохранил).
❌ Taboo: `.result()`/`wait()`/`join()` в живом tick-loop; синхронный LLM-вызов на границе тика; привязка commit к submit_tick+1; третья точка дренажа; расширение каналов artifact без мини-ADR; изменение контракта commitment-outbox (O-363/365 — каналы раздельны); новый manager/шина/SSOT (artifact — пассивный контейнер); перенос failed_tasks в канон.
Status: ACTIVE (S270: A1==A2 межпроцессно, IPT 45/45, O-399 CLOSED; открытый хвост: speech_reset skeleton-publication — итерация 2, если расщепление сохранится)
Files (full: ADR-O-399_IMPACT.md): `backend/app/services/game_loop/task_scheduler.py` (outbox, drain), `backend/app/services/execution/dialogue_queue.py` (task_id), `backend/tests/test_worker_outbox_determinism.py`

`ADR-O-400` [ONTO] **Incremental PatternDetector State (Watermark)** (S274)
Суть: History-tax (query_raw 42→78% L1-потока по оси H, onset ~3000 тиков, t_from=0 → полное сканирование на каждой кристаллизации) устраняется инкрементальным state'ом достаточной статистики per (npc, source): n, cumulative (последовательный float), Σx/Σx² (Fraction — exactness contract, statistics.variance эталон), last_sign, sign_flips, first_seen (order contract). Equivalence gate доказал: полная история семантически не необходима, необходим достаточный state; наивный watermark отвергнут на гейте. Flag default OFF = no-op (прецедент S203.1). Equivalence oracle (побитовые сравнения + PBT) ДО benchmark; расхождение skeleton = NO-GO независимо от ускорения. Persistence: scene_state → Фаза 10 atomic commit (прецедент EpistemicStore S193); Rule 28 не затронут.
❌ Taboo: Float-Σ²/Welford в первой реализации; расширение EvidenceOfPersistence; рефакторинг query_evidence в этой итерации; Rule 28; собственная SQLite watermark-state; флаг ON без oracle+skeleton; approx-сравнения в oracle.
Status: ACTIVE (Oracle 11/11, A/B 24×10k RED→YELLOW, IPT 45/45; **канон номера O-400** — Affection перенумерован в O-413, Устав 11.1.1)
Files (full: ADR-O-400_IMPACT.md): `backend/app/services/npc/pattern_detector.py`, `backend/app/services/phases/integration.py`

`ADR-O-401` [STRUCT] **De-godification SSM — extraction в пакет scene_state/** (S274-DEGOD)
Суть: серия ITER1–4c: из scene_state_manager.py экстрагированы leaf/фабричные кластеры в app/services/scene_state/ (environment_modifiers, change_validator, npc_display_name, editor_locator, dm_presentation, scene_factory). Старый класс = фасад (делегаты, re-export); поведение неизменно (IPT 45/45, DriftLab MATCH на каждой итерации). Владельческое ядро (tick-scoped identity, commit/apply/EPOCH/GAP12/RE) не тронуто — STOP-зоны DEGOD_PHASE0_MAP_SSM. Cross-file bridge GameLoop↔SSM (_tick_scenes/_persistence) задокументирован как запретный для наивных extraction-границ.
❌ Taboo: перенос владельческого ядра SSM без отдельного ownership-решения; третий путь зеркала материализации; удаление re-export при живых внешних импортёрах.
Status: ACTIVE
Files (full: ADR-O-401_IMPACT.md): `backend/app/services/scene_state_manager.py`, `backend/app/services/scene_state/*` (6 модулей), `docs/audits/DEGOD_PHASE0_MAP_SSM.md`

`ADR-O-402` [STRUCT] **Turn Pipeline Ownership (Phase 3A)** (S278-DEGOD)
Суть: фазовая машина player-turn выделена из GameLoop в turn_pipeline.py (execute + 6 фаз). Обратные зависимости dm_phase/npc_orchestration от GameLoop разорваны через фазовые контракты DmPhaseDeps/NpcOrchDeps (frozen; TurnServices-контейнер элиминирован по red-flag). SSM tick-seam инкапсулирован (adopt_scene_for_tick/is_tick_locked_for); B-состояния GameLoop — через accessors/setter/provider. Campaign Lifecycle — HOLD до отдельного ownership-design (реализован O-403).
❌ Taboo: game_loop как параметр фазовых модулей; универсальный services-контейнер; NpcTickServices с application-lifetime; смешение seam- и extraction-изменений в одном коммите; коммит при красном гейте.
Status: ACTIVE
Files (full: ADR-O-402_IMPACT.md): `backend/app/services/game_loop/turn_pipeline.py`, `backend/app/services/game_loop/dm_phase.py`, `backend/app/services/game_loop/npc_orchestration.py`

`ADR-O-403` [STRUCT] **Campaign Lifecycle Ownership (Phase 3B)** (S279-DEGOD)
Суть: жизненный цикл кампании выделен из GameLoop в campaign_lifecycle.py. Метод: seam-first (6 итераций: SSM/RelationshipStore/MemoryManager/TemporalEngine/PlayerAvatarService/LifeEngine получили публичные reset-API у владельцев), затем extraction (reset_campaign 12 шагов 1-в-1 + load_campaign + resolve_world_id + diff-IO). Побочно устранён DOUBLE TRUTH пути player_avatar.json (настоящий файл переживал new_game); RelationshipStore получил RAM-кэш-чистку у владельца; routes-прямая запись _campaign_diffs заменена seam-ом record_campaign_diff.
❌ Taboo: приватные проникновения new_game в internals владельцев (все 6 seam-классов закрыты); CampaignManager-контейнер; изменение порядка reset; EPOCH-FINAL.
Status: ACTIVE (HOLD→GREEN→CLOSED)
Files (full: ADR-O-403_IMPACT.md): `backend/app/services/game_loop/campaign_lifecycle.py`, `backend/app/services/game_loop/game_loop.py`, `backend/app/services/memory/relationship_store.py`

`ADR-O-404` [ONTO] **Event Identity — детерминированная событийная идентичность** (S283; Фаза 1 семантического контракта)
Суть: устранён коллизионный дефект identity (класс BUG-FB-037): seed `md5("{type}:{source}:{ts}")` при дефолтном timestamp=0.0 схлопывал ВСЕ события одного (type, source) в один ID за кампанию — молча подавлялись D8P-идемпотентность, AG1-INV-TRACE-ONCE, claim-provenance. Новый контракт: identity(event) = (event_type, source, event_tick, ordinal); ordinal — персистентный монотонный счётчик scene_state["event_ordinals"] (зеркало commitment_ordinals); единственный писатель — next_event_identity (svc/events/event_identity.py); финализация id — ровно на входе в шину (EventBus._finalize_identity); Payload = DATA, в seed не входит; provisional id (тесты/вне lock-окон) — легальный режим. INV-EVENT-IDENTITY в IPT. ОТКРЫТОЕ ОБЯЗАТЕЛЬСТВО: полный replay-MATCH живого конвейера НЕ доказан (replay-запись в DriftLab не подключена; «REPLAY SESSION RECORDED» ≠ доказательство записи — фантомный успех; ремонт replay-инфраструктуры — отдельное ТЗ, см. S301 R5). Изменение id-поколения: cross-version id-equality не гарантируется (как между любыми версиями алгоритма); INV-REPLAY-DETERMINISM не затронут.
❌ Taboo: payload-поля в identity-seed (DATA ≠ IDENTITY); второй независимый счётчик порядка для claim_id; ведение счётчиков вне next_event_identity (DOUBLE TRUTH); мутация scene_state из воркер-потоков; трактовка «REPLAY SESSION RECORDED» как доказательства записи; расширение Predicate ради attribute-claims.
Status: ACTIVE (battery 8/8, INV-EVENT-IDENTITY, DriftLab 200 тиков 0 крашей)
Files (full: ADR-O-404_IMPACT.md): `backend/app/services/events/event_identity.py`, `backend/app/services/events/event_bus.py`, `backend/tests/micro/test_event_identity.py`

`ADR-O-405` [STRUCT] **Investigation Board — Presentation-Persistence (Phase 4 MVI)** (S290)
Суть: доска расследования — организация ссылок игрока над presentation layer (journal/claims/beliefs), НЕ domain primitive (§ENIGMA-002). board_state.json в saves/<campaign>/ рядом с player_avatar.json; атомарная точечная запись (tmp+os.replace); монотонные счётчики id c self-repair только вверх (uuid4 запрещён). ref_id opaque: journal→event_id (ADR-O-404 сквозная identity); резолв материала — клиентский джойн против dialog_journal; мёртвая карточка (ref вытеснен FIFO cap-100) = валидное состояние, рендер серым. Board не знает, что является истиной; LINK/UNLINK = user-authored relation (PLAYER_SUPPORTS/PLAYER_CONTRADICTS), не объективная семантика.
❌ Taboo: запись в EpistemicStore/TruthState; расширение Predicate (hypothesis = свободный текст); автовозвышение hypothesis→belief (Phase 5); LLM; копирование содержимого Journal в Board (второй SSOT — только ref_id); связь Board→causal mechanics (ACCUSE-гейт не подключать); domain-imports из board-модуля; uuid4; DELETE-миграции файла.
Status: ACTIVE (MVI: все 8 операций, гейты §6 закрыты — round-trip, пустая карточка, изоляция байт-в-байт)
Files (full: ADR-O-405_IMPACT.md): `backend/app/services/player_board_service.py`, `backend/app/api/routes_board.py`, `frontend/ui_workbench/windows/board_window.py`

`ADR-O-406` [ONTO] **INV-PLAYER-AUTHORSHIP — Control Source Axis** (S292)
Суть: различие «существует в мире» (Actor) и «управляет своим действием автономно» (AutonomousDecisionAgent) канонизировано осью `ControlSource` (PLAYER_INPUT / NPC_DECISION / SCRIPTED_SYSTEM / COMBAT_CONTROLLER). Единственная точка знания 'player'-строки — `domain/control_source.py`; новые строковые гарды агентности запрещены. Автономный decision pipeline не порождает авторский акт аватара: CommunicationIntent(speaker="player") запрещён в любой фабрике. Четыре слоя защиты: (0) фильтр decision population, (1) гвард DecisionHub._build_communication, (2) гвард attack-фабрики, (3) детектор SimulationIntegrityError(INV-PLAYER-AUTHORSHIP) перед TickMutation (громкое падение, ADR-INV-DEF). Player остаётся легальным target/observer/источником событий/объектом восприятия и убеждений. Психика аватара — player-input pipeline (ADR-TZ08-1) + AvatarStateApplicator (S208). Контекст будущего: мультиплеер требует Actor ≠ AutonomousDecisionAgent как фундаментального различия; COMBAT_CONTROLLER зарезервирован пошаговым боем.
❌ Taboo: CommunicationIntent(speaker="player") из autonomous pipeline; новые строковые гарды 'player' как предиката агентности; тихое удаление не-NPC интентов (только raise); расширение _PLAYER_ACTORS без записи в ADR; исключение player из мира — запрещено только АВТОРСТВО.
Status: ACTIVE (регресс S292: player_in_decisions=0 за ~124 тика; IPT 46→47/47)
Files (full: ADR-O-406_IMPACT.md): `backend/app/domain/control_source.py`, `backend/app/services/npc/decision_hub.py`, `backend/app/services/tick_orchestrator.py`, `backend/tests/IPT.py`

`ADR-O-407` [ONTO] **PLAYER TURN COMMITMENT — Time Gate Semantics** (S292-наследник)
Суть: пока не исполнено обязательство хода игрока, мировое время не продвигается: idle-контур не вызывает TickOrchestrator.execute() → Фаза 0.5 не тикает. Гейт — свойство EXECUTION MODEL игрока, НЕ существования LLM-вызова (табу: формулировать паузу через «ждёт LLM» — при мультиплеере 10000 players глобальная LLM-пауза абсурдна). Для single-player MVP семантически совпадает с паузой на время генерации ответа судьи хода; архитектурно готовит per-player временные контуры. Онтологическая чистота: ADR-O-344 не тронут (оркестратор остаётся владельцем времени — гейт решает, вызывать ли execute); ADR-TZ08-1 не тронут (флаг живёт в game_loop); ADR-002 переформулирован, не нарушен (время не останавливается ВНУТРИ исполняемых тиков); реплей цел (окно паузы не порождает событий). Ограничение фриза: per-task timeout + _abort_generation (O-364) уже существуют; abort → честная ошибка хода (ADR-113). Scope: ТОЛЬКО ход игрока; материализация NPC-реплик (ADR-O-313) остаётся в живом мировом времени.
❌ Taboo: гейт через наличие LLM-вызова; глобальный pause «система ждёт LLM»; продвижение времени game_loop'ом; пауза материализации NPC-диалогов; новый источник времени.
Status: IMPLEMENTED (S373, ветвь Б): player_turn_in_flight time-gate замкнут; game_loop.py 4 точки патча; IPT INV-PLAYER-TURN-TIME-GATE GREEN; образец workbench_paused в IMPACT — IMPACT-погрешность (не существовал), реальный паттерн _get_skip_lock
Files: `backend/app/services/game_loop/game_loop.py` (будущий гейт; IMPACT создать при реализации)

`ADR-O-408` [ONTO] **Canonical Attention→Action Integration — Evidence & Boundaries** (S304; ⚠️ namespace: ONTO, ≠ ADR-408 [FIX] S297; историческая запись — не runtime-контракт)
Суть: история доказательства и границ. (1) OBS-DICT-1→П-1 — источник истины Gate①: RAM-канон scene_state["npc_intents"] (single-writer — оркестратор в точке attention-моста; полный выбор, не только изменения) читается ПОВЕРХ ADR-117-life-кэша. (2) P3e доказал attention→cognition→decision→physical consequence. (3) S304 integration I–V подтвердил путь на живом NPC-рельсе: observe останавливает несовместимое движение; approach порождает встречное. (4) Case C (decision→execution ignored) не воспроизведён за 12 прогонов. (5) NEED-EXEC-1 — отдельный execution-gap need-driven рельса («застывшие эмиттеры»), НЕ attention-defect. (6) Phase VI (APPROACH→CONTACT→COMBAT) — отдельный continuation. Границы: доказан контур внимание→решения→физическое поведение — НЕ «attention fully integrated everywhere» (бой/контакт недоказаны).
❌ Taboo: чтение Гейт① life-кэша как источника intent (INV-N18-SOURCE); объявление need_driven-продолжения при observe багом внимания; патч Гейт①-предиката ради сценариев; интерпретация записи как полного внедрения во все контуры.
Status: ACTIVE (S304 CLOSED)
Files (full: ADR-O-408_IMPACT.md): `backend/app/services/tick_orchestrator.py` (writer npc_intents), `backend/app/services/phases/simulation.py` (reader Gate①), `backend/tests/IPT.py` (INV-N18-SOURCE)

`ADR-408` [FIX] **GATE-TRIGGER-01 — Predicate-фильтр trigger_proposition** (S297; ⚠️ namespace: FIX, ≠ ADR-O-408 [ONTO] S304)
Суть: EpistemicContextResolver выбирает WARN-триггер S197-таргетинга только из угрозных предикатов `_THREAT_PREDICATES = (STOLE, ATTACKED)` — единая константа кормит И perceived_threats, И trigger_proposition. Причина: EXITS_TO-гео-записи (subject = узел графа — легитимная механика «NPC помнит двери») и HELPED (союзники) становились WARN-целью: sanity_membrane.can_address не различает NPC и узел графа, гварды S292 были прозрачны; upsert-мембрана S292 в epistemic_store — мёртвый код (short-circuit), удалена в том же коммите 1e564812. Downstream ThreatDesiredChangeProducer имеет собственный predicate-гейт — defence-in-depth. Реестр живых акторов для can_address — ОТЛОЖЕН как отдельное будущее ADR (Two-Domain Rule).
❌ Taboo: расширение `_THREAT_PREDICATES` без мини-ADR; фильтрация max_confidence (питает to_modifiers); воскрешение upsert-мембраны без реестра акторов.
Status: ACTIVE
Files: `backend/app/services/npc/epistemic_context_resolver.py`, `backend/app/services/npc/epistemic_store.py`, `backend/tests/micro/test_self_relevance_gate.py`, `docs/audits/ADR-408_IMPACT.md`

`ADR-O-409` [ONTO] **Name-Gate Closure — FACE/NAME/LINK** (S306/S308)
Суть: две оси знания + одна ось связи: RecognitionMemory (FACE — «узнаю этого человека», M17) / NameKnowledge (NAME — «знаю, как его зовут», per-campaign, player_avatar.json) / player_link доски (LINK — «считаю, что имя = это лицо»). Отображение: show_name = recognition_confirmed AND name_confirmed. Прогрессия UI: Незнакомец → «человек с фартуком» (generic) → «Имя (?)» → Имя. КАНОНИЧЕСКИЙ ИНВАРИАНТ: npc_id в backend ≠ знание игрока — machine-identity не даёт игроку имени. M17-direct СУЖЕН: разговор подтверждает лицо, не имя (вердикт Мастера). Каналы NAME: SELF_INTRO · NPC_MENTION (услышанное имя → tentative ТОЛЬКО; identity-link с фото ЗАПРЕЩЁН на уровне механизма) · PLAYER_LINK (доска: фото+имя → confirmed; решение игрока). Journal writer-gate: speaker → display_name по NAME-оси; npc_id — скрытый провенанс записи. EncounterHistory/recognition_layer НЕ подключается (третий SSOT cognition запрещён).
❌ Taboo: identity-link из услышанного имени; имя из npc_id напрямую; авто-inference имён; NameKnowledge вне avatar_service-владельца; подключение EncounterHistory как второго источника.
Status: ACTIVE — полная реализация (S306 ядро + S308 PLAYER_LINK; name_gate 7/7). Остаётся включение NAME_GATE_ENABLED в прод (решение Мастера по живому smoke)
Files (full: ADR-O-409_IMPACT.md): `backend/app/services/player_avatar_service.py`, `backend/app/services/events/npc_dialogue_subscriber.py`, `frontend/ui_workbench/workbench_screen.py`

`ADR-O-410` [ONTO] **W-Track G3 — Object Action Executor: первый runtime-writer WorldObjectStore** (S307; коммиты 1ce0a00f+4169f77e; рабочее имя в коммит-сообщениях «S305» → канон S307)
Суть: вертикаль `intent → исполнитель → мутация мира → событие` замкнута. G3-executor (svc/world/g3_executor.py) получает УЖЕ разрешённый интент (STEAL, target_id=wo_*) и отвечает «исполнимо ли → мутация → исход»; целеполагание — не его контур (И-1). Врезка — Фаза 7 release-ветка, до to_event: PASS → apply_transition (TAKE; STEAL=W5-интерпретация, ADR-O-376) + событие существующим путём; REJECT → INTERRUPTED(G3_OBJECT_REJECT), событие НЕ публикуется (D4: событие = утверждение факта); SKIP → passthrough (honest-zero — steal-цели без wo_-identity). Г4-цензус `_ALLOWED_WRITERS` в `_write_subtree`; расширение = мини-ADR. Флаг W3_G3_ENABLED default OFF = no-op до вычислений. D5-факт: chair-TAKE NO_OP недостижим (уже-held → NOT_FREE REJECT) — дубль-THEFT онтологически невозможен. Приёмка: юнит 9/9; GC-00 A/B GREEN (ON: holder=thief_shadow; OFF: байт-идентично); IPT 49/49. Этап 2: compute_object_target_facts (nearest+lex; TARGETABLE_ARCHETYPES=chair→TAKE — calibration policy) → TickState.object_target_map → DecisionHub; Tier-A winner=steal 1.67; will_probe = honest-zero + замок R6.3 (CAN_STEAL≠ACCEPT/WANT — следующий cognition-слой, находка Мастера).
❌ Taboo: executor целеполагает; расширение закрытых реестров (_ACTION_TO_WORLD, цензус Г4) без мини-ADR; write мимо стора; событие при REJECT; повторный WillpowerGate на release; MutationRecord до потребителя.
Status: ACTIVE (двухэтапно GREEN; **L3-обязательство GC-08 открыто** — prerequisite capability spawn_world_object для harness; канон §9.2 roadmap)
Files (full: ADR-O-410_IMPACT.md): `backend/app/services/world/g3_executor.py`, `backend/app/services/world/object_target_facts.py`, `backend/app/services/phases/post_decision.py`

`ADR-O-411` [ONTO] **S2B.7 Pain/Injury — Eternal FLAT-Guard + Zonal Capability Derivation** (S309)
Суть: (1) вечный гвард класса «unit input ≠ production input» для InjuryProcessor: AST-тест пиннит каждое npc.get(...) в handle() к ключам NPCStateSnapshot — третий рецидив закрыт структурно. (2) Injury = физика раны: functional_loss → locomotion_impairment = 1−Π(1−loss) по leg/groin (совокупность; худшая рана на зону) и manipulation_impairment = min по arm_l/arm_r (лучшая рука сохраняет действия). (3) Следствие — физическое: ноги → СТОИМОСТЬ движения в BodyEngine (INJURY_LOCOMOTION_WEAR; закон №8: pressure, не decision); обе руки ≥0.95 → is_capable=False. Ноги не ветят capability бинарно — движение деградирует стоимостью. (4) received_tick при материализации — мост к Recovery S2B.8 (лечение не реализовано). (5) DEATH LOCK (ADR-127) распространён на InjuryProcessor честным чтением life_status. НАХОДКА Wound (physical.py:244) — dormant Multiple Representation (аватарный D&D-путь, таксономии несовместимы; активация = мини-ADR).
❌ Taboo: чтение ключей вне NPCStateSnapshot в InjuryProcessor.handle; второй per-tick physiological engine; injury → emotion; pain как второй HP; сведение capability к одному числу; бинарный locomotion-veto; правка зональных констант без вердикта (закон №13); записи body_state мимо StateApplicator.
Status: ACTIVE ([S2B7-G-debt]: прокидка tick_number через apply_batch — вердикт Мастера; INJURY_LOCOMOTION_WEAR=1.0 — v1 структурный коэффициент, на вердикт)
Files (full: ADR-O-411_IMPACT.md): `backend/app/services/combat/injury_processor.py`, `backend/app/services/body/body_engine.py`, `backend/tests/test_s2b7_injury_chain.py`

`ADR-O-412` [ONTO] **Capability Projection — Tradable Channel** (S310)
Суть: capability агента — проекция SSOT физического состояния (agent × operation × resource), не отдельная сущность. Первый канал: carried_objects (SSOT вещей архетипа, world_ontology-валидация PHYSICAL) → goods (владение, profile_factory) → stock_for_sale (операция TRADABLE, фильтр GOODS_PRICES). Закон Мастера: PHYSICAL ≠ TRADABLE ≠ USABLE — границу операций задаёт система-потребитель (TRADE знает GOODS_PRICES), не онтология мира. До ADR: контур TRADE→ORDER был мёртв (сток пуст у всех — production-доказано); Iron River-труба ждала источника. После: полная петля NEED→DESIRE→TRADE→ORDER→SERVE→settlement→PHYSICAL TRANSFER→OWNERSHIP доказана production-контуром ×3 (reports/f1_clean.txt — эталон). β-Stage 1 закрыт ВЕРИФИКАЦИЕЙ: settle_order уже реализовывал обмен, правки settlement ноль (body_state в settlement не трогается — насыщение только через владение→capability→EAT).
❌ Taboo: α-патчи «settlement → hunger -= …» (второй путь причинности, покупка без вещи); прямая запись body_state в экономическом контуре; проекция non-tradable маркеров в сток; ресток без отдельного ADR; GOODS-независимые стоки.
Status: ACTIVE (β-Stage 1 ✅ ×3, IPT 49/49; открытые швы: β-Stage 2 goods→EAT→body_state — отдельный фронт, рамка у Мастера; ресток; F1a S264-гейт; goods-vs-stock семантика продавца)
Files (full: ADR-O-412_IMPACT.md): `backend/app/services/game_loop/service_factories.py` (tradable-проекция), `backend/tests/sandbox/f1a_trade_gate_probe.py`

`ADR-O-413` [ONTO] **Causal Slice 4 — Affection: забота о состоянии другого** (S303; R8; **номер переназначен** — изначально бронирован как O-400, конфликт с Watermark S274 разрешён по Уставу 11.1.1, O-413 = max+1)
Суть: четвёртый причинный срез: тёплая связь (trust ≥ 40 ∧ attraction ≥ 40 по осям RelationshipStore) + видимый distress B (world-снапшот, 0-100) + capacity A → DesiredChange(who=A, reason=affection, target_of_change=B, addressee=B) — ПЕРВОЕ структурное who ≠ target_of_change. CS17 affection = проекция тёплых осей, не сущность; CS18 чужой distress читается из world-снапшота (perception-мембрана — долг честности); CS19 capacity: без ресурса и денег → честный None. Способы существующие: talk/trade/call_for_help; сумма ≤ 1.0; каскад threat > hunger > grievance > affection. НАХОДКА: enrichment ронял base_affection канона — attraction-слот V2 никогда не наполнялся; патч вернул тёплый мир в runtime (бисекция: 0 вклада в фейлы).
❌ Taboo: affection-сущности/флаги/Store/второй SSOT; чтение чужого distress мимо world-снапшота; забота без capacity; обход каскада причин; новые интенты; npc_id-хардкоды.
Status: ACTIVE (production-доказан живым probe: orm→lusya←care, trade 0.512 — купить для любимой; каскадный феномен hunger > affection; IMPACT: отсутствует — создать stub)
Files: `backend/app/domain/desired_change.py` (nurture), `backend/app/services/npc/causal_slice_affection.py`, `backend/app/services/npc/npc_tick_pipeline.py`, `backend/tests/gameplay/test_r8_causal_slice_affection.py`

`ADR-O-414` [ONTO] **INV-CONSUMER-GAP / Causal Anatomy — машина детекции «state exists ≠ state has consequence»** (S317)
Суть: канонизация класса отказа (четыре независимые выборки: RE-D2 S248 — отношения; GC-09B S249 — тело, availability закрыт O-383; NL-D9 §7.7 — energy/hydration; RE-D9 — BehaviorMask-канал мёртв end-to-end при зелёной полевой статике: sub-поля невидимы Слою 1, behavior_mask = приоритетная цель Слоя 3) в трёхслойную машину. Layer 1 `lint_consumer_gap.py` — намеренно тупой и подозрительный: census полей схем (AST) → readers/writers (Attribute Store/Load, getattr/setattr, keyword-конструкторы frozen-классов, object.__setattr__("f"), контейнерные литералы, one-hop алиасы, сентинелы models; domain/ в ридерах — вердикт Этапа 1, L4: parse-отказ = вердикт PARSE, не тихий skip); NO_READER/NO_WRITER/PARSE = CRITICAL; suppression только через debt-реестр `consumer_gap_debts.py` — запись без authority = CRITICAL, орфан выживает (двойная защита, доказана D2). Layer 2 (Stage 2) `causality_manifest.py` — расширяемый semantic manifest причинной анатомии: FieldCausality{mode: CAUSAL|PROJECTION|INPUT|DEBT; organ; terminal; authority; proof} + закрытые реестры KNOWN_ORGANS (десятка: perception/memory/relationship/emotion/desire/body/experience/provenance/role/knowledge) и KNOWN_TERMINALS; расширение = строка реестра; organ ≠ живой по наличию state. Layer 3 `perturbation_harness` — proof: adapter над TavernGameplayHarness (не второй движок, §9.2), инъекция через StateApplicator+Cause, дифф траекторий, identical = GAP. IPT 49→50 (линтер-инвариант INV-CONSUMER-GAP-ORPHAN, лимит 15 не тронут). Урожай Этапа 1: 31 находка → CG-D-реестр (roadmap §7.8), не чинится. Мандат Мастера: census последовательно расширяется на десятку (RELATIONSHIP/DESIRE/KNOWLEDGE — первые территории), пайплайн DISCOVER→CLASSIFY→MANIFEST→SCAN→PERTURBATION→VERDICT единый; причинные стрелки organ↔organ не утверждаются заранее — доказываются археологией и пертурбацией.
❌ Taboo: чинить находки первичного аудита в сессии строительства; расширение mode/organ/terminal без записи реестра; PROJECTION/DEBT без authority («проекция чего, SSOT — кто»); прямые записи харнесса мимо StateApplicator+Cause; random/wall-clock в харнессе; второй simulation engine; умный organic-анализатор в Layer 1 (тупость несущая); metadata = доказательство причинности.
Status: ACTIVE (Stage 1 закрыт: экзамен E1/E3/D2 GREEN ×6 прогонов, IPT 50/50)
Files: `scripts/lint_consumer_gap.py`, `scripts/consumer_gap_debts.py`, `backend/tests/IPT.py`, `docs/audits/INV-CONSUMER-GAP_EXAM.md` (IMPACT: `docs/audits/ADR-O-414_IMPACT.md`)

`ADR-O-415` [ONTO] **RE Freeze-Guard — allowlist-заморозка поверхности relationship_cache** (S319; M1b.3.7)
Суть: греп-страж закрывает поверхность чтений relationship_cache (M1b.3.7; вход — читатель-карта S318). Развилка решена археологией: «nested-кэш» карты S318 = вложенность {target:{trust,fear}} того же поля (не отдельная структура снапшота) → allowlist = заморозка ВСЕЙ текущей легальной поверхности, 19 файлов / 52 сайта точными счётчиками строк на файл (baseline независимо пересчитан суд-прогоном скрипта — таблица архитектора не источник истины). Семантика: GROWTH (новый сайт вне ценза) / NEW-FILE / SHRINK+MISSING (сжатие поверхности = ценз-тач allowlist + запись в ADR: стратегический смысл «кэш-чтения только рендер-проекциям» = конечное состояние после миграции DECISION-READER→V2 (M2/D+GC-11), не стартовое условие). Комментарии считаются (термин заморожен). Уроки: utf-8-sig (S317), root от __file__ (S314 CWD), UNREADABLE=fail-loud (L4). Роли: SANITIZER tick_utils×10, DECISION-READER×8 файлов (преходяще легальны), WRITER-SYNC/TICK-HYDRATE, LOADER/BOOTSTRAP, OWNER/PROJECTION, DECL×2, DOC×3, COPY-THROUGH. Регистрация: IPT INV-RE-CACHE-ALLOWLIST (50→51, лимит 15 не тронут). Рантайм не тронут (behavior-neutral). Роли — документация заморозки, не enforcement.
❌ Taboo: новые сайты relationship_cache без ценза ADR; file-level заморозка вместо точных счётчиков; исключение комментариев из скана; подавление через noqa/silent-skip; чтение без utf-8-sig; root от CWD; расширение скан-зоны на tests/scripts без отдельного ценза.
Status: ACTIVE (микротест 7/7; суд-прогон: скрипт подтвердил 19/52 на живом дереве; IPT 51/51)
Files: `scripts/lint_relationship_cache_allowlist.py`, `backend/tests/IPT.py` (inv_re_cache_allowlist), `backend/tests/micro/test_re_cache_allowlist.py` (IMPACT: `docs/audits/ADR-O-415_IMPACT.md`)

`ADR-O-416` [ONTO] **GC-11 L3-gate — RED=находка: event→V2 доказан живьём, поведенческий ноль = RE-D2 выборка 5** (S320)
Суть: живой harness F5 (lab_r003_gc11_causal_delta; A/B/B2, одна переменная HELP@5, MOVE@15 общий; Закон XI) доказал звено event→V2-RAM (trust 0→20/−10 через production-мост ScenarioPlayer→idle_tick→компилятор→WriteGate; контроль 0.0; санити тики 1–4 A≡B; B≡B2 детерминизм) при полном поведенческом нуле (dict merchant_goran идентичен 30 тиков). Анатомия: S1 Dual-Reader Divergence (pipeline-канал store→state_l2 жив и видит дельту vs raw-dict-канал директивного подписчика слеп — gate-путь не гидратирует npc_dict); S2 Threshold Inertia (пороги bias −30 / BehaviorMask fear>60∧trust<0, trust<−50 недостижимы одной дельтой; BehaviorMask-выход мёртв — RE-D9); S3 Silent-World (idle-мир без player-направленных выборов). Следствие: M2/D владеет починкой (re-гидратация raw-dict после gate ИЛИ миграция raw-читателей на store-канал); директивный подписчик = кандидат пересмотра allowlist O-415 (ценз). Связь: Consumer Gap выборка 5 (RE-D2-класс: S248-отношения, GC-09B-тело, NL-D9, RE-D9-BehaviorMask).
❌ Taboo: объявлять GC-11 зелёным (звено 3 не доказано); чинить S1 в сессии гейта (территория M2/D); чтение raw-dict-rc новыми потребителями; рантайм-зонды вне F5.
Status: ACTIVE (RED=находка закрывает гейт по прецеденту GC-09B; протокол reports/lab_r003_gc11_results.json)
Files: `backend/tests/sandbox/lab_r003_gc11_causal_delta.py`, `config/calibration/scenarios/gc11_move_only.yaml`, `config/calibration/scenarios/gc11_help_move.yaml`, `backend/tests/sandbox/lab_r003_diff_analysis.py` (IMPACT: `docs/audits/ADR-O-416_IMPACT.md`)

`ADR-O-417` [ONTO] **RE-M1b Relationship Cycle — Write Gate, V2 RAM-authoritative Cutover, M1b.5 Sanitation** (S231–S246; M1b.5 = S322; ретро-регистрация)
Суть: D2-инвариант — все записи пяти скаляров {trust, fear, debt, respect, attraction} через RelationshipWriteGate (whitelist/NaN/cause; routing без состояния); M1b.4.2 cutover: V2RelationshipBackend RAM-authoritative (RAM = runtime owner, сцена = persistence-проекция, disk-on-update запрещён, sync идемпотентен; scene_state_provider = несущий sync-тракт при смене локации); legacy RelationshipStore = M1b.1-фолбэк + тест-фикстура (removal = фаза K). M1b.5 (S322): npc_state_helpers удалён целиком; corrupt fail-loud; мёртвый фасад MemoryManager.update_relationship удалён. Исторические коммит-ссылки «ADR-O-371 (M1b-контекст)» = дрейф-алиас (канон O-371 = W1 S230), не переписываются.
❌ Taboo: backend.update() мимо гейта; disk-on-update в V2; второй RAM-носитель; удаление scene_state_provider; прямая запись social_stats.trust; corrupt→тихий {}; расширение whitelist без вердикта GPT+ADR.
Status: ACTIVE
Files (full: ADR-O-417_IMPACT.md): backend/app/services/social/relationship_write_gate.py, backend/app/services/social/v2_relationship_backend.py, backend/app/services/social/relationship_state_store.py, backend/app/services/memory/relationship_store.py, backend/app/services/memory/memory_manager.py, backend/app/services/npc/state_applicator.py, backend/tests/test_relationship_state_store.py

`ADR-O-418` [ONTO] **RE M2/D — Relationship Event Semantics and NeedLevel Write-Path** (S326)
Суть: первый живой needs-writer RE (ТЗ-RE-01 §8.6 M2/D; §10 Фаза D): 4 needs-touching EventType (вердикт F2 — без мёртвых enum; полный реестр 21 — RELATIONSHIP_EVENT_REGISTRY в domain со статусной картой фаз) → RelationshipEventSemantics (pure Phase8Handler, dormant за RELATIONSHIP_EVENTS_ENABLED default OFF, паттерн INV-BC1-NOOP) → DeltaDomain.RELATIONSHIP + NeedDeltaPayload (ADDITIVE; кламп в сторе) → сплит ДО DRSL-агрегации в обеих flush-точках (Фаза 9 integration.py primary — aggregate_deltas payload при merge не переносит = silent loss; Фаза 10 commit_phase — defense-in-depth LOD-пути) → StateApplicator.apply_relationship_deltas (per-delta Cause из source_event_id=UUID; MissingProvenanceError при отсутствии; fail-loud гвард apply_batch) → update_needs → RelationshipStateStore. Базовые направления — вердикт Мастера (§8.1); величина RE_NEEDS_EVENT_MAGNITUDE=0.2 CALIBRATION_CANDIDATE (№15: формулы §6 заморожены до G/H); точка расширения слоя индивидуального переживания — _resolve_need_magnitude (фиксированная универсальная дельта как окончательная игровая модель — NO; привыкание — G/H; индивидуальная интерпретация — отдельный слой после G/H).
❌ Taboo: RE-дельты мимо delta_buffer/StateApplicator; формулы §6 в M2/D-слое; attachment/arousal/memory/affect как скрытый scope; новый механизм доставки при живом EventBus→Phase8→buffer→Applicator; мёртвые enum-значения реестра §5.5; запись RE-дельт в shared_context-копию сцены (носитель = по правилу commit_phase: is_player_turn); source_event_id не-UUID.
Status: ACTIVE (dormant default OFF; SUPERBOX re_m2d_needs_test 2/2; micro 12/12; IPT 51/51)
Files: backend/app/models/delta_payloads.py, backend/app/models/state_delta.py, backend/app/domain/relationship_contracts.py, backend/app/services/events/relationship_event_semantics.py, backend/app/services/phases/reduction.py, backend/app/services/phases/integration.py, backend/app/services/phases/commit_phase.py, backend/app/services/npc/state_applicator.py, backend/app/services/tick_orchestrator.py, backend/app/models/causality_manifest.py, backend/tests/sandbox/micro/test_re_event_semantics_m2d.py, backend/tests/sandbox/SUPERBOX/scenarios/re_m2d_needs_test.py

`ADR-O-419` [ONTO] **RE G/H — Time-Driven Need Dynamics and Satisfaction Readout** (S329)
Суть: три механизма разведены (вердикты Мастера G/H): (1) ВРЕМЯ→потребность: пассивный накоп давления gen_rate (§6.1 п.4 — поле NeedSlot, индивидуальный параметр слота, PLACEHOLDER/CALIBRATION_CANDIDATE 0.1/день) + фон фрустрации rate_bg·1[p>порога(rigidity)]·Δt (Фр1 путь 1; порог = rigidity — Фр3 «порог+усилитель, не множитель») + собственный распад фрустрации (Фр2, пропорциональный, без авто-обнуления) — контур Фазы 0.5 в run_phase_0_5 (прецедент Affective Decay; idle+player path); квант 3600 с = ТЕХНИЧЕСКАЯ дискретизация вычисления, не онтология; выполняется для ВСЕХ NPC независимо от сна (сон не останавливает физиологию); дельты NeedDeltaPayload через ctx.delta_buffer → существующий RELATIONSHIP-сплит Ф9/Ф10 → apply_relationship_deltas → Store (единственный write-path; Cause = детерминированный uuid5(NAMESPACE_URL, "rel_dynamics:tick:npc:need"); носитель сцены по канону commit_phase); (2) СОБЫТИЕ→потребность (O-418) дополнен релаксационной волной Фр2 в INTIMATE_ENCOUNTER: frustration_delta < 0 — ДЕЛЬТА, не присваивание/обнуление (после снижения новая динамика времени/стимула полностью разрешена — вердикт Мастера Q3); (3) SLEEP→WAKE = граница личного цикла: wake_transition_deltas — no-op-точка в _wake_from_sleep (единственная общая точка обеих wake-причин); формы «что сохраняется через сон» НЕ утверждены раундами (Сат4/ставки — плейсхолдеры) → никакого reset(); pipeline не меняется. Pure-readout G (Ф1/Ф3/Ф4/С5, раунд 8): satisfaction_of (кусочное расстояние p→target без пересыщения), relief_of (capacity×quality×substitutability с потолком p; quality ≠ relief_capacity — №22), total_satisfaction (Σw·S, computed-on-read derived — вердикт Мастера п.5, без хранилища/кэша). Флаг RELATIONSHIP_DYNAMICS_ENABLED default OFF = байт-идентичный no-op (INV-паттерн BC1/RE-EVENTS; SUPERBOX Control доказал). Мост фрустрация→аффект→DecisionHub (Фр4) сознательно НЕ строится (вердикт: сначала состояния+proof, второй мост отдельной фазой). Манифест O-414: +need_slot.gen_rate (DEBT, NO_WRITER by design); книга кванта relationship_state.dynamics.* — вне census (CONTAINER_DOMAINS не собирает relationship_state — эскалация Мастеру), покрытие микротестами+SUPERBOX.
❌ Taboo: второй writer/второй SSOT потребностей; хранение Satisfaction; волна Фр2 как присваивание; reset() после сна; «игровой час» как онтология; uuid4 в kernel; wake-хук как генератор потребностей; DEFAULT_NEED_SLOTS/RE_NEED_SLOTS как замена M-авторингу; расширение CONTAINER_DOMAINS без санкции.
Status: ACTIVE (G/H; K — removal-тесты; Полигон M — калибровка CALIBRATION_CANDIDATE)
Files: backend/app/services/social/relationship_dynamics.py, backend/app/services/phases/idle_services.py, backend/app/services/npc/sleep_lifecycle_service.py, backend/app/services/events/relationship_event_semantics.py, backend/app/domain/relationship_contracts.py, backend/app/models/causality_manifest.py, backend/tests/sandbox/SUPERBOX/scenarios/re_gh_dynamics_test.py, backend/tests/test_re_gh_contracts.py, backend/tests/test_re_gh_dynamics.py

ADR-O-422 [ONTO] **Chronicle Consistency — сверка авторского плетения** (S336)
Суть: трёхуровневый сверщик хроник (вне тик-контура): (1) внутри биографии —
два времени, dangling-ссылки; (2) между биографиями — возрастная математика через
age_at_game_start/birth_epoch, склейка событий по месту+времени+ролям
(именованный↔неизвестный совместим: архетип/возрастная полоса/пол; склейка
заполняет зеркальные пробелы имён); (3) с каноном игры — резолв имён через
name_forms, сверка известности с truth_state (known_by/hidden_from).
Выход: ConsistencyReport — карточки {CONTRADICTION, MERGE_CANDIDATE, GAP,
QUESTION, CANON_SYNC, INFO}; финал склейки и конфликтов — всегда автор.
Вытеснение: канонический файл хранилища = актуальный снимок; подтверждение
новой версии факта удаляет старую запись из канона (история — git и
author_text в черновике, append-only); запущенная кампания не обновляется
(канон отливается в seed один раз, ADR-O-420). Временные окна: система

ADR-O-423 [ONTO] **Chronicle Seeder — транслятор канона в стартовое состояние** (S341)
Суть: CCH-4. Сеялка — pure translator: `chronicle_seeder.py` возвращает seed-структуры из AUTHOR_*-записей канона; единственный применяющий — `npc_loader` (легален во всех цензусах ADR-O-380/NPCState) — **расширений цензусов НЕ требуется** (план O-420 «расширение отдельным ADR» отменён с доказательством). Правило приоритета архитектурой: new-game-гейт = «L2-память пуста везде» (ни JSON narrative_cache, ни SQLite override) в `load_l2_state_from_runtime_dict`; канон есть → seed вместо `_convert_origin_events` (FR-11.2 «вместо», не «поверх»; канон = актуальный снимок, вердикт S336). Трансляции: EVENT → EventMemory (day = (age−game_start_age)×365 через age_math; нет якоря → SENTINEL_DAY=−1000; будущее → SeederError fail-loud); KNOWLEDGE_LINK из ВСЕХ канонов → память знающего, day — относительно ЕГО game_start_age (возраст узнавания = возраст знающего; смешение чужих возрастов = запрет 4), hidden_from=('player',) (прецедент M1/P1); trauma-EFFECT → AffectiveImprint(decay_rate=0) в дикт-носитель ТОЛЬКО при авторских payload['triggers'] (нет — громкий лог, не создаём; лишних полей нет: носитель делает AffectiveImprint(**imp)); RELATIONSHIP → relationship_cache enrichment (числа из знака valence — словарь nature не закрыт, CCH-6; chronicle_origin = происхождение, запрет 3; V2-подъёмник отфильтрует по _LEGACY_SCALARS — двойная защита); BELIEF_SEED → psyche['beliefs'] только типов закрытого реестра BeliefType (без типа — остаётся в каноне; расширение через сводку убеждений → вердикт владельца); TRAIT_SEED сознательно не сеется (ждёт Character Calibration — отдельный ADR, вердикт владельца). Seed-константы = CALIBRATION_CANDIDATE. Запреты → тесты: test_chronicle_cch4_seed.py 12/12 (детерминизм T-CCH-05-микро, изоляция Марка T-CCH-06-микро, гейт new-game/resume, legacy-intact, future-fail-loud, trauma-triggers, реестр убеждений, valence-числа). Канон-кэш с mtime-инвалидацией (mtime не входит в данные seed). Ценз ADR-O-415 расширен ценз-тачем: npc_loader 8→12, +chronicle_seeder.py=1 (57 сайтов / 20 файлов).
❌ Taboo: seed LLM_DRAFT-записей; авторские триггеры/типы убеждений из догадок сеялки; вычисление оси знания из оси события; память о будущем; new-game-гейт на «partial empty»; расширение реестра BeliefType без сводки+вердикта; публикация seed-фактов в EventBus; касание RAM-отношений мимо enrichment-формата; wall-clock/random в сеялке.
Status: ACTIVE (микро 12/12; IPT-гейт сессии: 51/52, RED=INV-FLAG-REGISTRY — WIP ветви Б (COV-0), дельта-метод, вклад ветви А = 0, прецедент S325)
Files: `backend/app/services/chronicle/chronicle_seeder.py`, `backend/app/services/npc/npc_loader.py`, `scripts/lint_relationship_cache_allowlist.py`, `backend/tests/micro/test_chronicle_cch4_seed.py`, `docs/audits/ADR-O-423_IMPACT.md
предлагает окно между датированными якорями и проверяет меж-NPC-согласованность.
Убеждение без источника — легальная запись (confidence без provenance).
❌ Taboo: авто-склейка без карточки автору; авто-резолюция конфликтов; запись
в truth_state/NPC-конфиги из сверщика (только предложения); обновление
запущенных кампаний; перечёркивание (superseded-маркеры в игровом канале);
второй календарный модуль (только age_math).
Status: ACTIVE (после реализации)
Files: backend/app/services/chronicle/consistency_service.py,
backend/app/domain/chronicle.py (аддитивно: game_start_age у документа,
event_groups), backend/app/api/routes_chronicle.py (+check-эндпоинт),
tests/micro/test_chronicle_consistency.py







### ADR-O-429: R4 / D2 — Abort Marker + Skip Persist on Exception (Tick-Scoped Identity)

**Статус:** ACCEPTED (вердикт Мастера Тая, 2026-10-25) | **Сессия:** S372 | **Связанные законы:** L2 (Runtime Purity), L4 (Atomic Persist)

**Контекст:**
R4 (отдельная ревизия, не roadmap-трек) — исследование контракта acquisition/release тик-сцены через read-only археологию (C44/C45/C41-pre). Установленные факты:
- `get_scene_state` возвращает прямую ссылку на `_tick_scenes[v]` во время тика (F41.14).
- `apply_changes` мутирует переданный `scene_state` in-place через `apply_change` (F41.16).
- `_sync_relationship_directed` в `unlock_tick` мутирует contents `_tick_scenes[v]` in-place (F41.6).
- F2 = ОПРОВЕРГНУТ: найден конкретный механизм мутации через общие ссылки.

Вердикт C45: ветка «безопасность аварийного release доказана» недостижима (8а/8в/8г/8д нарушены, 8е=НЕДОСТИЖИМО, 8ж→блокирующий вопрос GATE-9A).

**Решение (D2 — выбран Мастером на GATE-9A):**
На аварийном пути release (exception в execute) `unlock_tick` НЕ выполняет `atomic_commit_all` — persistence остаётся в pre-tick. Нормальный путь сохраняется (atomic_commit_all вызывается как раньше).

**Реализация:**
1. `scene_state_manager.py`:
   - Новое поле `_tick_aborted: bool = False` в `__init__`.
   - Новый метод `mark_tick_aborted(campaign_id)` — устанавливает маркер ТОЛЬКО при подтверждённом владении (guard `if self._tick_locked and self._tick_campaign_id == campaign_id`; иначе silent no-op).
   - `lock_for_tick`/`lock_all_for_tick`/`adopt_scene_for_tick` — сброс маркера при fresh acquire.
   - `unlock_tick` — persist обёрнут в `if not self._tick_aborted:`; маркер сбрасывается в `finally` (блокер Мастера: гарантированно даже при исключении в `atomic_commit_all`).
2. `game_loop.py`:
   - `skip_time` — добавлен `except Exception: mark_tick_aborted + raise` перед существующим `finally:`.
   - `idle_tick` — тело `[lock_all+1 .. unlock-1]` обёрнуто в `try/except/finally` (250 строк, +4 indent); `unlock_tick` перенесён в `finally`.
   - `run_turn` — тело `[execute .. unlock-1]` обёрнуто в `try/except/finally` (307 строк, +4 indent, v3 fix: включает execute call).

**Контракт безопасности:**
- **Откатывается:** `atomic_commit_all` не вызывается из `unlock_tick` при abort → persistence остаётся в pre-tick.
- **Остаётся в памяти:** `_tick_scenes[v]` мутированный объект (SSE bridge может читать); `_tick_locked=False`; следующий fresh `lock_for_tick` загружает pre-tick сцену из persistence.
- **Не входит в гарантию:** `world_scheduler.maybe_tick` (async), `MemoryManager` записи, `TaskScheduler`, `life_engine` NPC states, `AvatarService`/`BodyTopologyService` — отдельные подсистемы.

**Границы применимости (нюанс за рамками закрытия):**
Проверка №7 PAT ×8 подтверждает, что `atomic_commit_all` не вызывается ИЗ `unlock_tick` на аварийном пути. Это НЕ доказывает, что другие компоненты не пишут частичное состояние ДО вызова `unlock_tick` (например, `save_scene_state` @1219 в `idle_tick` — нормальный pre-tick persist вне D2 контракта).

**Тесты (PAT ×8, 37/37 PASS):**
- SSM unit: 7/7; Exception paths: 6/6; Существующие: 31/31 (Tavern + Probe 97 + GC-01).

**Backup paths:** `app/services/scene_state_manager.py.r4_backup`, `app/services/game_loop/game_loop.py.r4_backup`

**Артефакты R4:** `download/R4_plan_v3.10.md`, `download/R4_C44_artifact.md`, `download/R4_C45_artifact.md`, `download/R4_C41pre_artifact.md`, `download/R4_GATE-9A_artifact.md`, `worklog.md`.

---

## 🧬 EQUIVALENCE VALIDATOR (Drift Measurement)

**Уровни сравнения:**
| Уровень | Что сравниваем | Провал = |
|---------|---------------|----------|
| L0 Identity | npc_id, alive, location_id | FATAL |
| L1 Topology | location_id, node_id | ERROR |
| L2 Causality | cause, event_type, transition_chain | CRITICAL |
| L3 Presentation | local_position, rotation | WARNING |

**Классы drift:**
| Класс | Пример | Вердикт |
|-------|--------|---------|
| A Косметический | x=10.1 vs x=10.2 (deterministic jitter) | WARNING |
| B Проекционный | same node, different coords | WARNING+ |
| C Топологический | node_A vs node_B | ERROR |
| D Каузальный | traversal_exists: legacy=True vs shadow=False | CRITICAL |
| E Онтологический | NPC exists vs NPC missing | FATAL |

**Критерий переключения власти (ФАЗА 3):**
1. 0 Ontological Drift (E=0)
2. 0 Causal Drift (D=0)
3. 0 Topological Drift (C=0)
4. Replay determinism = 100%
5. N ≥ 100,000 comparisons


ADR-O-437 [ONTO] **Universal Semantic Layer — Unified Semantic Vocabulary for Biography & Input Contours** (USL-S1, ветвь А; PROPOSED→ACTIVE по вердикту Мастера USL-0)
Суть: Поперечный архитектурный фундамент: общий словарь смысла (сущности/события/время/причинность/модальность/эпистемика) для биографического контура (CCH/§13–§14) и интерактивного языкового контура (AG1/DLG/§3). USLUnit — transient-DTO, не персистится (прецедент BiographyDecomposition); frozen dataclasses; stdlib only (Закон 1.2 Устава); ссылки на существующие типы domain-слоя (KnowledgeChannel, Predicate, Proposition), а не их копии. Главный критерий успеха (вердикт Мастера): одинаковый смысл одинаково понимается в биографии NPC и в живом игровом диалоге. USL — не третья подсистема, а общий язык. Контрактные инварианты USL-1…USL-6 (USL-документ §3.4): USL-1 одно представление смысла; USL-2 источник ≠ истина (PLAYER_ASSERTION никогда не становится AUTHOR_CANON); USL-3 не пишет мир (read-only проектор — не пишет в TruthState/канон/EventMemory/EpistemicStore); USL-4 обратная совместимость (поверх существующих контрактов); USL-5 провенанс трассируем (source_span обязателен); USL-6 детерминизм (повторный прогон = идентичный USLUnit). Реализация USL-1.1/1.2/1.3 завершена: 4 новых файла (domain/usl.py + biography_adapter.py + interactive_language_adapter.py + 3 тест-файла), 72 теста GREEN, 0 регрессий baseline. Mapping tables: EntryKind → USLPredicate (10 видов, conservative — EVENT→ASSERTS без BORN/DIED специализации); Predicate → USLPredicate (6 общих тривиальный mapping, значения совпадают). Вердикт Мастера USL-0 (6 вопросов Q1-Q6): USLUnit — новый домен-тип; USLTimeExpression — отдельная модель (6 форм: POINT/DURATION/INTERVAL/ORDER/RELATIVE/UNKNOWN); AgeAnchorKind не трогаем; адаптеры — раздельные, не парсеры (используют существующие механизмы); флаги — минимально необходимые, после реализации; PLAYER_ASSERTION → CANON запрещён, → EPISTEMIC STORE разрешён через существующие гейты. Open work: USL-1.4 (Epistemic Integration — free ASSERT), USL-1.5 (Entity Resolution — CanonicalRegistry bridge), USL-1.6 (Regression + Activation).
❌ Taboo: USLUnit персистится в любом store (USL-3); PLAYER_ASSERTION становится AUTHOR_CANON (USL-2); USL пишет в TruthState/канон/EventMemory/EpistemicStore/RelationshipStore; возрастные якоря парсятся в адаптере (адаптеры не парсеры — вердикт Q3); расширение закрытого реестра USLPredicate без мини-ADR; смешение DURATION и RELATIVE в одну форму (поправка Мастера Q2); хронология → причина (ORDER → CAUSES автоматически); скаляры (trust=0.8) в USLRelation.
Status: ACTIVE (USL-1.1/1.2/1.3 GREEN; USL-1.4/1.5/1.6 — pending)
Files (full: ADR-O-437_IMPACT.md): `backend/app/domain/usl.py`, `backend/app/services/chronicle/biography_adapter.py`, `backend/app/services/input/interactive_language_adapter.py`, `backend/tests/micro/test_usl_types.py`, `backend/tests/micro/test_usl_biography_adapter.py`, `backend/tests/micro/test_usl_interactive_adapter.py`
ADR-O-438 [STANDARD] A4-K.1: dual-init self._relationships устранён (S421, ветвь А; RE-01 track)
Суть: В MemoryManager.__init__ устранён dual-init — RelationshipStore(data_dir) больше не создаётся в прод-пути; V2RelationshipBackend стоит сразу через lazy lambda. Метод switch_to_v2_relationships() сохранён для обратной совместимости. Класс RelationshipStore сохранён для 18+ тест-фикстур. Импорт в state_applicator.py:62 — A4-K.2 candidate.
Status: ACTIVE (K.1 + K.2 GREEN; A4-PoligonM pending)
Files (full: ADR-O-438_IMPACT.md): backend/app/services/memory/memory_manager.py

---

*Версия: 8.0 (Unified & Compressed: одна запись = один ADR; детали и полные Files-списки — docs/audits/ADR-*_IMPACT.md)*
*Сессия: S310 | IPT 49/49 | Записей STANDALONE: 65 | DriftLab: 10k×2 MATCH (S269/S270)*




ADR-O-424 [FIX] **UE-Kernel Readiness Gate — D4** (UX-UE-01 дифф A, коммит 0508008e)
Суть: intent_readiness (S346) замкнут на авторитетных путях исполнения: (1) _phase_1_input_merge — единый fail-closed гейт до ветвления: не-RESOLVED player-вмешательство не диспетчеризуется (M1/S122/dm_ctx/FAST_PATH); PLAYER_SPOKE/raw_input сохранены; action_rejected (WV) не используется (подавляет публикацию — иная семантика); (2) turn_pipeline._finalize — Rules/экономика-гейт; (3) npc_orchestration — L1-гейт attack/damage-дрейта (утечка: «Не бей Торнина» фиксировал несостоявшуюся атаку -0.9/-0.5; путь подтверждён кодом и живым прогоном). Легаси (readiness=None) — fail-open по контракту DTO. Продюсеры не тронуты: компрессор/fast-path/негация — без изменений. Тесты: test_ue_d4_kernel_red 8/8 (xfail снят по XPASS×4); UE-сьюта 56+7xf; боевые 24+1skip; IPT 52/0.
❌ Taboo: дублирование гейта в диспетче npc_orchestration; action_rejected как универсальный переключатель речи; расширение компрессора/fast-path/негации под видом гейта.
Status: ACTIVE
Files: backend/app/services/tick_orchestrator.py, backend/app/services/game_loop/turn_pipeline.py, backend/app/services/game_loop/npc_orchestration.py, backend/tests/sandbox/micro/test_ue_d4_kernel_red.py

ADR-O-425 [STANDARD] **LLM Mandatory Delivery Doctrine — D61 Front Contour** (S348)
Суть: отказа без паузы не существует (вердикты Мастера, ТЗ D61 §3.1, дословно): (1) LLM обязательна — доказанный отказ (pool backoff; /api/llm/outage status=outage) => остановка игрового времени + модалка двух выборов (Перезапустить | Выйти) НЕМЕДЛЕННО; (2) неподтверждённый (health offline при чистом пуле, unconfirmed) => дебаунс 2 проб подряд; (3) успех рестарта НЕ возобновляет игру (SUCCESS -> «Возобновить» только по клику; авто-возобновление запрещено во всех ветках); (4) провал рестарта — пауза сохраняется, причина показана (Повторить/Выйти); (5) никаких заглушек NPC (ADR-113): in-flight ход завершается честным отказом; (6) один watcher-поток (5с) + generation-счётчик: рестарт/резюм инкрементируют поколение, устаревшие результаты отбрасываются. Реализация: frontend/llm_outage_ui.py (LlmOutageController + draw_outdate_modal-контракт: rising-edge клик — не event-очередь; рестарт-флоу владеет модалкой) + гейты кадра game_screen (idle/skip×4; submit через self — хозяин _handle_text_input, call-site run:921) + старт-гейт run() + api_client.get_llm_outage/restart_llm (транспорт рестарта per-call 180с, _LLM_RESTART_TIMEOUT_SEC). Доказательство: SUPERBOX d61_llm_outage_doctrine GREEN 32/0 EXIT=0 против настоящего llama-server. Очередь D62 — за LLM_RESILIENCE_V1 (default OFF, ROLLOUT-PENDING; ON — вердикт Мастера).
❌ Taboo: продолжение симуляции при доказанном отказе; авто-возобновление после SUCCESS; пауза на транспортный сбой без доказательства; фейковый нарратив при отказе (ADR-113); второй watcher-поток; применение устаревшего (generation) результата; новые env-флаги вне flags.yaml (COV-0).
Status: ACTIVE
Files: frontend/llm_outage_ui.py, frontend/game_screen.py, frontend/api_client.py, backend/app/services/llm/server_lifecycle.py, backend/tests/sandbox/SUPERBOX/scenarios/d61_llm_outage_doctrine_test.py, backend/tests/micro/test_llm_resilience_v1.py

ADR-O-426 [STANDARD] **Persistence Integrity: Migration Runner, Save Versioning, Startup Gate, Replay Budget** (эпоха COV-1; вердикты Мастера: эскиз v2 Ф1–Ф9, Step-1 packet GO, политика легаси-версий II.А–Г)
Суть: единый контур целостности персистентности, поэтапно (Шаг 1 D58-ядро → Шаг 2 D59 → Шаг 3 D60 → Шаг 4 D70 → Шаг 5 D72; гейты COV-GC-01/02). (1) MigrationRunner (D58): per-file цепочки поверх PRAGMA user_version; MigrationSpec(store_id, from_version, to_version, owner, apply(conn)) — apply чист по соединению и не делает собственных COMMIT; применение = ОДНА транзакция (DDL + user_version + аудит-строка _schema_migrations); статический self-check реестра (непрерывность цепочки, без дыр/дуэлей/неоднозначных переходов) ДО любого касания БД; даунгрейд (version > HEAD) — блокирующий отказ, обходные флаги запрещены; единственный путь сторонних миграций — register_migrations (S1: владелец А подключает event_memories NL-1/MEM-1, раннер не редактируется). (2) Bootstrap v0: однократная классификация легаси-БД ТОЛЬКО по проверяемым маркерам (точное множество таблиц × состояние колонок; whitelist sqlite_* + _schema_migrations); неоднозначно → отказ без изменения файла; пустая БД → полная цепочка; после базлайн-штампа снифинг схемы запрещён. (3) Политика легаси-схем: каталог бесконечных адаптеров не строится; поддерживаются только состояния, необходимые для безопасного перевода на текущую целевую схему; ретроспективная поддержка — отдельное решение (~3 года, ориентир, не обязательство). (4) Бэкап/восстановление: SQLite online backup API → верификация копии (integrity_check + множество таблиц + row-counts) → атомарная замена .pre-migration.bak; единственная исправная копия не удаляется и не перезаписывается непроверенной; восстановление — воспроизводимый runbook (IMPACT §6); автоматического понижения нет. (5) Save-версионирование (D59, Шаг 2): schema_version в мете сейва; «детект-и-удалить» запрещён; конвертация только доказанная + верификация результата; исходный сейв не удаляется до успешной конвертации; невозможность → честный отказ + предложение новой игры. (6) Старт-гейт (D70, Шаг 4): единая блокирующая конъюнкция конфиг-схема → миграции → readiness; ленивый путь миграций запрещён. (7) Replay-бюджет (D72, Шаг 5): N-последних сессий + pinned-защита живых A/B (ADR-O-351); до подтверждения пути/активности ReplayStore ничего не удаляется. (8) ExpectationStore захоронен (COV-D100, вердикт II.Г): мёртвый стор (0 инстанцирований; wiring удалён DEEP-015; собственная SQLite = анти-паттерн ADR-O-381) — полное удаление отдельным ограниченным изменением; к MigrationRunner не подключается; будущая потребность → новый дизайн + регистрация в реестре ДО использования. (9) Машинное закрепление: lint_sqlite_registry — census поддерживаемых способов открытия SQLite; каждый стор RUNNER-OWNED / EXCLUDED(причина) / TEST-ONLY; новый незарегистрированный стор = блокирующая ошибка гейта (INV-SQLITE-REGISTRY в IPT + CI), не предупреждение; линтер имеет собственные тесты на позитивные/негативные случаи и не объявляет проверку полной при непокрытых способах создания соединений.
❌ Taboo: снифинг схемы после базлайн-штампа; штамп HEAD по неизвестному/неоднозначному состоянию; миграция вне транзакции; user_version отдельной записью; COMMIT внутри apply; обходной флаг даунгрейда; молчаливое удаление/подмена сейва; удаление исходного сейва до верифицированной конвертации; перезапись единственного .bak непроверенной копией; ленивый путь миграций; правка раннера ради конкретного стора; новый SQLite-стор без статуса в реестре; воскрешение ExpectationStore без нового ADR + регистрации; ротация replay, съедающая pinned-сессию.
Status: ACTIVE (поэтапно — закрыт целиком; Шаг 1 — GO вердиктом: раннер + реестр + bootstrap + бэкап + перенос secret_id-гварда в миграцию v1→v2 + обязательный линтер + контролируемый стампинг живых БД по протоколу 8 условий; Шаг 2 — закрыт S354: сейвы «детект-и-мигрировать» (IMPACT §9); Шаг 3 — закрыт S356: reset_campaign fail-loud + фикс биндинга _mem_reset (IMPACT §10); Шаг 4 — закрыт S358: fail-loud старт-гейт (IMPACT §11); Шаг 5 — закрыт S360: replay-бюджет (IMPACT §12) — COV-1 закрыт полностью, S1 опубликован)
Files: `backend/app/services/state/migration_runner.py`, `scripts/lint_sqlite_registry.py`, `backend/app/services/memory/sqlite_store.py`, `backend/tests/micro/test_migration_runner.py`, `backend/tests/micro/test_lint_sqlite_registry.py`, `backend/tests/IPT.py` (INV-SQLITE-REGISTRY), CI; Шаг 2+: `backend/app/services/state/save_format_detector.py`, `backend/app/services/game_loop/campaign_lifecycle.py`, `backend/app/core/schema_validator.py`, `backend/app/services/readiness.py`, `backend/app/services/replay/replay_store.py`. Детальный аудит: `docs/audits/ADR-O-426_IMPACT.md`

ADR-409 [FIX] **BehaviorMask Delivery Closure — три WARA-разрыва канала** (S350)
Суть: канал BehaviorMask (RE-D9/S318/R002) доведён end-to-end тремя фиксами класса WARA §12.2. (1) ORDER: единственный вызов to_persistence_dict перенесён за блок расчёта маски (svc/phases/decision.py, V3: −2/+2 строки, одна точка проекции, состояние финальное). (2) Писатель: psyche[behavior_mask, behavior_mask_intensity, behavior_mask_applied_at_day] пишутся в to_persistence_dict (mod/npc_state.py, прецедент GC-I01-E1; applied_at_day None-able — None = «никогда», guard int(None), обратная совместимость без миграции). (3) Читатель: load_l2_state_from_runtime_dict (svc/npc/npc_loader.py) — параллельный мост state'а DecisionHub — читает маску с safe-mapping (оба сайта npc_tick_pipeline:193/:254; resentment/dependency мост читал всегда). Доказательства (прогоны №4–7, reports/behavior_mask_closure_s0_6.json): маска в dict 29/30 тиков; round-trip ok; сигнатура множителя в РЕАЛЬНЫХ скорах ×0.155 (F0.7 −0.52→≈−0.10; F70 −2.0→≈−0.31; контроль F0 неизменен); релокации носителя — поведенческий след. Открыто (вне ADR): инверсия множителя на отрицательных скорах (B12 красный, доказано игрой) — этап B; кластер resentment/dependency — писатель-only (читатели живы в обоих загрузчиках) — решение Мастера; входы willpower (NPCState.personality не существует) и hidden_truth (поля нет — BETRAYAL недостижим) мертвы; шкала порога ×100 — этап B; вербальный слой — D.
❌ Taboo: 0-sentinel applied_at_day; кластер без вердикта Мастера; подгонка множителей ради зелёного B12; вторая точка проекции в фазе (V2).
Status: ACTIVE (прогоны r4–r7; гейты регрессии OK; IPT 52/52; ruff чист)
Files: backend/app/services/phases/decision.py, backend/app/models/npc_state.py, backend/app/services/npc/npc_loader.py, backend/tests/sandbox/SUPERBOX/scenarios/behavior_mask_closure_test.py, config/calibration/test_presets/golden_collapse_broken.yaml

ADR-O-427 [INFRA] **Artifact Path SSOT — find_artifact + путь писателя** (S353)
Суть: аудит АУДИТ-01 (находка PATH-D1, санкция Мастера) зафиксировал расхождение пути поиска и пути записи артефактов доказательного слоя: find_artifact искал не там, куда пишет writer; после гигиены П4 (54 файла → reports/probes/) такое расхождение теряет артефакты («записан — не найден»). Лечение: единый SSOT-путь — find_artifact и writer обязаны читать одну каноническую константу; запись и поиск не могут разойтись. Границы вердикт-контракта ADR-O-399 проверены археологией (ACTIVE/CLOSED S270) — не нарушены: точек дренажа/менеджеров/шин не добавлено.
❌ Taboo: хардкод пути в точке вызова; второй источник правды о расположении артефактов; «фикс» обходом всего дерева вместо SSOT; перенос файлов без обновления SSOT; молчаливый fallback на старый путь.
Status: ACTIVE (S353: PATH-D1 закрыт; гейты — MUTATIONS S353)
Files: `backend/app/services/spatial/spatial_registry.py`


ADR-O-430 [STANDARD] **GBNF Grammar Constraint for Biography Decomposition** (S379)
Суть: LLM (Qwen2.5-7B/Hermes-3) останавливался на `]` без финального `}` → json.loads EOF. S371.3-pre (response_format в payload) нерабочий — llama-server игнорирует `response_format: json_object` (probe A/B: SAME? True). Решение: GBNF grammar (`config/chronicle_decompose.gbnf`) через `/completion` endpoint — LLM физически не может остановиться без закрытия root `{`. GenerationParams.grammar field (Optional[str], default None) → _complete_via_server_with_grammar() в llama_cpp_provider.py → branching в complete() (grammar=None → existing /v1/chat/completions). Только BiographyDecomposer передаёт grammar; остальные consumers не затронуты. 7/7 production-тестов OK, latency 1.8-4.7с, сервер жив.
❌ Taboo: response_format: json_object в /v1/chat/completions (игнорируется сервером); regex-repair JSON в normalizer (запрет Письма №12); автоматическое дописывание `}` в normalizer; переключение остальных consumers на /completion; изменение схемы BiographyDecomposition ради грамматики.
Status: ACTIVE
Files: `backend/app/services/llm/provider.py` (GenerationParams.grammar), `backend/app/services/llm/llama_cpp_provider.py` (_complete_via_server_with_grammar), `backend/app/services/chronicle/biography_decomposer.py` (_load_chronicle_grammar), `config/chronicle_decompose.gbnf`, `backend/tests/micro/test_s371_3_gbnf_unit.py


ADR-O-431 [ONTO] **Map Editor wall_id Single-Form Contract + Legacy Portals Drop** (S387)
Суть: контракт привязки двери/окна/прохода к стене (`wall_id`) сужен с трёх форм до одной. БЫЛО: `obj["wall_id"]` (root, S143) + `obj["properties"]["wall_id"]` (legacy) + `obj["rotation"] == wall_id` (хак S129) — триформ-ридер `_object_wall_id()` искал по цепочке root→properties→rotation. Параллельно легаси-массив `portals` в 4 JSON-файлах дублировал passage-объекты в `objects` (8 переходов). СТАЛО (ME-1.5): `wall_id` хранится только в root; `rotation` всегда число (0 для passage); массив `portals` удалён из данных и кода (7 точек в data_manager, 2 в map_renderer, 1 в property_builder); миграционный скрипт `backend/scripts/me15_migrate.py` (идемпотентный). `world_context.py:343` fallback на `properties.wall_id` снят. Триформ-ридер `_object_wall_id()` оставлен как compat-слой для legacy-файлов вне кампании Open_road — снятие в ME-1.6 после доказательства отсутствия потребителей. Игра читает editor-JSON напрямую (SpatialDataLoader), поэтому контракт данных = контракт рантайма.
❌ Taboo: дубликат `wall_id` в `properties`; строка в `rotation` (S129 воскрешать запрещено); массив `portals` в JSON локаций; новый passage-объект без `wall_id` в root; fallback-чтение `properties.wall_id` в прод-коде (вне `_object_wall_id()` compat-ридера).
Status: ACTIVE — CLOSED (ME-1.5 — a52ecbd8; ME-1.5.1 — 17d8a5b9; ME-1.6 — c29cc1bb/S391, триформ-ридер снят, контракт wall_id single-form замкнут)
Files: `frontend/map_editor/data_manager.py`, `frontend/map_editor/render/map_renderer.py`, `frontend/map_editor/ui/property_builder.py`, `frontend/world_context.py`, `frontend/map_editor/README.md`, `frontend/map_editor/campaigns/Open_road/locations/{city_gate,market_square,tavern}.json`, `frontend/map_editor/location_templates/tavern.json`, `backend/scripts/me15_migrate.py`, `frontend/map_editor/tests/test_me15_normalization.py`. Детальный аудит: `docs/audits/ADR-O-431_IMPACT.md`

### ADR-O-432: LC-IMPL-2 split — Telegraph vs Microdecision Return

**Статус:** ACCEPTED (вердикт Мастера 2026-10-29) | **Сессия:** S392 | **Связанные законы:** §15.2 LC-IMPL-2

**Контекст:**
Roadmap §15.2 (L2715) определяет LC-IMPL-2 как единое направление: «Событие Ступени А доезжает до клиента как наблюдаемое; микрорешение возвращается в мир как обычное действие игрока через существующий контур действий». S376 закрыл первую часть — доставка телеграфа до клиента (test_lc_impl2_telegraph_reaches_client 3/3, канал events в game_screen.py:L1258). S390 (DOC-SYNC-04) зафиксировал, что вторая часть — возврат микрорешения — не реализована: контур microdecision отсутствует, cancel_telegraph не связан с v1-проекцией (вердикт археологии 2026-10-28). Историческое определение §15.2 не пересматривалось; §15.5 чек-лист уже отражает разделение как факт (L2743-L2744), но без ADR-закрепления.

**Решение:**
Зафиксировать split как канон: LC-IMPL-2 — доставка телеграфа до клиента — закрыта (S376); микрорешение-return канонически перенесено в LC-IMPL-3 Ступень A (см. ADR-O-433). Историческое определение §15.2 сохраняется как прецедент S349 (без ретроспективной правки); разделение оформляется как явное решение со ссылкой на исходное определение и вердикт археологии 2026-10-28.

**Реализация:**
1. Roadmap §15.2 L2715 (LC-IMPL-2): добавить пометку о split — без удаления исходного текста.
2. Roadmap §15.5 L2743-L2744: добавить ссылки на ADR-O-432 в обе строки чек-листа.
3. Каноническая нумерация: LC-IMPL-2 (часть 1/2) — закрыта; LC-IMPL-2 (часть 2/2) — отменена как самостоятельная единица, поглощена LC-IMPL-3 Ступень A.

**Контракт:**
- LC-IMPL-2 считается закрытой по критерию «телеграф доезжает до клиента» (S376).
- Микрорешение-return — отдельный контракт в рамках LC-IMPL-3 Ступень A, не часть LC-IMPL-2.
- Историческое определение §15.2 L2715 сохраняется дословно; разделение — в чек-листе §15.5 и в данном ADR.

**Границы (что решением НЕ утверждается):**
- Не утверждается, что микрорешение-return обязано быть в LC-IMPL-3 — это решение ADR-O-433.
- Не утверждается пересмотр исторического определения §15.2.
- Не утверждается автоматическое закрытие LC-IMPL-3.
- Не утверждается онтологический закон мира — это канонизация границ работ.

**Тесты:**
Критерий приёмки ADR-O-432 — документальный: §15.2 + §15.5 + данный ADR согласованы по ID и формулировкам. Runtime-тесты не требуются (S376 уже закрыт runtime-доказательством). Критерий не считается выполненным, если в §15.2 осталась противоречивая формулировка «LC-IMPL-2 = обе части» без пометки о split.

**Ссылки:**
Roadmap §15.2 L2715 (LC-IMPL-2 определение), §15.5 L2743-L2744 (чек-лист); S376 (телеграф до клиента); S390 (DOC-SYNC-04, зафиксировал разделение как факт); прецедент S349 (исторические записи не переписываются); ADR-O-433 (LC-IMPL-3 Ступени), ADR-O-434 (LC-GC-01 UI placement).

ADR-O-432 [STANDARD] **LC-IMPL-2 split — Telegraph vs Microdecision Return** (S392; канонизация разделения, зафиксированного S390 как факт)
Суть: LC-IMPL-2 сужена до «телеграф доезжает до клиента» — закрыта S376 (test_lc_impl2_telegraph_reaches_client 3/3, канал events в game_screen.py:L1258). Микрорешение-return перенесено в LC-IMPL-3 Ступень A (ADR-O-433) — контур microdecision отсутствует, cancel_telegraph не связан с v1-проекцией (вердикт археологии 2026-10-28). Историческое определение §15.2 L2715 сохраняется дословно (прецедент S349); разделение оформляется как явное решение. Категория [STANDARD] (не [ONTO]) — канонизация границ работ, не онтологический закон мира; прецеденты — ADR-O-425/426.
❌ Taboo: ретроспективная правка §15.2; объявление LC-IMPL-2 закрытой по микрорешению; автоматическое закрытие LC-IMPL-3; онтологизация split.
Status: ACTIVE (S392 — канонизация; S376 — runtime-доказательство части 1/2; часть 2/2 → LC-IMPL-3 Ступень A per ADR-O-433)
Files: `docs/ENIGMA_ROADMAP_v4_12_WPS.md` (§15.2 L2715, §15.5 L2743-L2744), `docs/ADR (Architecture Decision Records).md` (данный ADR)

---

### ADR-O-433: LC-IMPL-3 scope — Stupen A/B/C

**Статус:** ACCEPTED (вердикт Мастера 2026-10-29) | **Сессия:** S392 | **Связанные законы:** §15.2 LC-IMPL-3

**Контекст:**
Roadmap §15.2 L2716 определяет LC-IMPL-3 как единое направление: «Оживление потребителя мировых событий (UI). Ступень А — индикатор намерения + микрорешение, время идёт; Ступень Б — церемония через тот же кодовый путь фокуса, что и обращение игрока». Фактически LC-IMPL-3 объединяет 4 подзадачи: (а) видимый индикатор намерения, (б) микрорешение-return (перенесено из LC-IMPL-2 per ADR-O-432), (в) церемония Б через focus code path, (г) LC-GC-01 UI-component (припаркован S390, см. ADR-O-434). Без явного разделения ступеней закрытие LC-IMPL-3 становится «всё или ничего», что противоречит принципу независимых доказательств.

**Решение:**
Оставить LC-IMPL-3 единым треком, но разделить проверяемое выполнение на три ступени:
- **Ступень A** — видимый индикатор намерения + возврат микрорешения в игровой контур.
- **Ступень B** — полноценная церемония через общий focus/dialog code path.
- **Ступень C** — размещение UI-компонента для LC-GC-01 (см. ADR-O-434).

Ступени — последовательность реализации и приёмки, не три новых механизма. У каждой ступени собственные доказательства закрытия. Провал C не стирает доказанное закрытие A и B.

**Реализация:**
1. Roadmap §15.2 L2716 (LC-IMPL-3): добавить явные маркеры Ступень A/B/C с краткими определениями.
2. Roadmap §15.5 L2745 (LC-IMPL-3 чек-лист): разбить на три пункта — [ ] A / [ ] B / [ ] C.
3. Каноническая нумерация: LC-IMPL-3 Ступень A / LC-IMPL-3 Ступень B / LC-IMPL-3 Ступень C.

**Контракт:**
- LC-IMPL-3 считается закрытой только при закрытии всех трёх ступеней.
- Каждая ступень закрывается собственным доказательством (runtime-тест или археология), зафиксированным в S-записи и ADR.
- Ступень A включает микрорешение-return (перенос из LC-IMPL-2 per ADR-O-432).
- Ступень C включает LC-GC-01 UI-component (per ADR-O-434, conditional).

**Границы (что решением НЕ утверждается):**
- Не утверждается объединение независимых причинных контрактов — ступени раздельны по приёмке.
- Не утверждается, что Ступень C обязательно будет закрыта в составе LC-IMPL-3 — возможен перенос в отдельный ADR-O-435 по результатам археологии (см. ADR-O-434).
- Не утверждается онтологический закон мира — это канонизация последовательности приёмки.
- Не утверждается автоматическое закрытие LC-IMPL-3 при закрытии A и B.

**Тесты:**
Критерий приёмки каждой ступени:
- **Ступень A**: runtime-тест «микрорешение-return доезжает в game_loop через существующий контур действий» + «индикатор намерения отображается в UI» — оба зелёные.
- **Ступень B**: runtime-тест «церемония Б исполняется через тот же focus code path, что и обращение игрока» — зелёный; отдельный тест на «DEBT-FE-DELTAS погашена» — зелёный.
- **Ступень C**: критерии приёмки — в ADR-O-434.
Тесты ещё не запускались — критерии зафиксированы заранее, не как факт прохождения.

**Ссылки:**
Roadmap §15.2 L2716 (LC-IMPL-3 определение), §15.5 L2745 (чек-лист); ADR-O-432 (LC-IMPL-2 split — перенос микрорешения); ADR-O-434 (LC-GC-01 UI placement — Ступень C); S390 (parking LC-GC-01 UI в LC-IMPL-3).

ADR-O-433 [STANDARD] **LC-IMPL-3 scope — Stupen A/B/C** (S392; единый трек, раздельная приёмка)
Суть: LC-IMPL-3 разделён на три ступени приёмки — A (индикатор намерения + микрорешение-return), B (церемония через focus/dialog code path), C (LC-GC-01 UI placement, conditional per ADR-O-434). Ступени — последовательность приёмки, не три новых механизма; провал C не стирает закрытие A и B. Каждая ступень — собственное доказательство закрытия (runtime-тест или археология). Категория [STANDARD] (не [ONTO]) — критерии приёмки и фазы, как ADR-O-426 (Persistence Integrity: Startup Gate, Replay Budget); прецедент — ADR-O-425/426.
❌ Taboo: объединение независимых причинных контрактов под видом единой ступени; автоматическое закрытие LC-IMPL-3 при закрытии A/B; объявление ступени закрытой без runtime-доказательства или археологии; онтологизация ступеней.
Status: ACTIVE (S392 — канонизация; A/B/C — pending runtime-доказательств)
Files: `docs/ENIGMA_ROADMAP_v4_12_WPS.md` (§15.2 L2716, §15.5 L2745), `docs/ADR (Architecture Decision Records).md` (данный ADR)

---

### ADR-O-434: LC-GC-01 UI-component Placement

**Статус:** ACCEPTED (вердикт Мастера 2026-10-29) | **Сессия:** S392 | **Связанные законы:** §15.5 LC-GC-01 UI-составляющая

**Контекст:**
Ядро LC-GC-01 закрыто S370 (5 xfail сняты, 18/18 тестов зелёные 2026-10-28). UI-составляющая LC-GC-01 осталась открытой и припаркована в LC-IMPL-3 (per S390, §15.5 L2742). Альтернатива: отдельный UI-трек для GC-01 vs единый с LC-IMPL-3 Ступень C. Решение требует археологии существующего focus/dialog code path — предсказывать дублирование кода без проверки нельзя.

**Решение:**
Оставить LC-GC-01 UI-component в LC-IMPL-3 Ступень C — при условии, что археология подтверждает общий UI-контур (focus/dialog code path) для LC и GC-01. Если археология покажет, что UI-контур GC-01 независим от LC, — вынести в отдельный ADR-O-435 (открыть позже, не сейчас).

LC-GC-01 НЕ объявляется закрытым только потому, что ядро закрыто в S370: UI-component остаётся отдельным незакрытым доказательством.

**Реализация:**
1. Roadmap §15.5 L2742 (LC-GC-01 UI-составляющая): добавить ссылку на ADR-O-434 и явно отметить «Ступень C LC-IMPL-3 (conditional — pending archaeology)».
2. Археология focus/dialog code path — отдельная задача, не входит в данный ADR. Без археологии решение остаётся предварительным.
3. Если археология подтвердит общий контур — Ступень C LC-IMPL-3 закрывает LC-GC-01 UI.
4. Если археология опровергнет — открыть ADR-O-435 «LC-GC-01 UI standalone track».

**Контракт:**
- LC-GC-01 ядро — закрыто (S370).
- LC-GC-01 UI-component — открыт, припаркован в LC-IMPL-3 Ступень C (conditional).
- Закрытие LC-GC-01 = закрытие ядра (S370) + закрытие UI (pending).
- Решение о placement — предварительное, до археологии.

**Границы (что решением НЕ утверждается):**
- Не утверждается, что отдельный трек обязательно породит дублирование — это аргумент, который нужно проверить археологией.
- Не утверждается, что LC-GC-01 закрыт — UI остаётся незакрытым.
- Не утверждается онтологический закон мира — это инфраструктурное решение о размещении UI-кода.
- Не утверждается обязательность Ступени C для LC-IMPL-3 — возможен перенос в ADR-O-435.

**Тесты:**
Критерий приёмки Ступени C (если placement подтверждён археологией):
- runtime-тест «LC-GC-01 UI-component отображает наблюдаемое событие через общий focus/dialog code path» — зелёный.
- археологический артефакт «focus/dialog code path reused for LC + GC-01» — зафиксирован в отчёте.
Тесты и археология ещё не запускались — критерии зафиксированы заранее, не как факт прохождения.

**Ссылки:**
Roadmap §15.5 L2742 (LC-GC-01 UI-составляющая чек-лист); S370 (LC-GC-01 ядро закрыто, 5 xfail сняты); S390 (parking LC-GC-01 UI в LC-IMPL-3); ADR-O-433 (LC-IMPL-3 Ступени — Ступень C); ADR-O-432 (LC-IMPL-2 split).

**Ревизия (S393, вердикт Мастера 2026-10-29):**
Археология focus/dialog code path выполнена (read-only, без production-правок; Блоки 9-11 отчёта сессии S393). Результаты:
- Единого механизма церемонии в коде не обнаружено (поиск `ceremony`/`церемония` в production-коде — 0 совпадений; термин существует только в docs).
- Найдены отдельные компоненты: `PlayerFocus` (`backend/app/services/player_cognition/attention_layer.py:37` — когнитивный фокус внимания, radius 1.5m, ≠ церемония диалога); `focus_renderer.py` (frontend — рисует speech bubbles + manifestations, не диалоговое окно); TAB/text_input (`frontend/game_screen.py:702,841,1454-1460` — режим ×4 polling, НЕ замедление симуляции, ADR-O-344/§14); `dialogue_executor.py` (backend — LLM-материализация, не управляет UI).
- Наличие фрагментов не доказывает существование общего механизма церемонии.
- Предположение о размещении LC-GC-01 в LC-IMPL-3 Ступень C НЕ подтверждено археологией.
- Вердикт Мастера: вариант B — выделить UI-компонент LC-GC-01 в отдельный трек (ADR-O-435).

Изменения относительно исходного решения (S392):
- Status: ACCEPTED → SUPERSEDED-по-placement (контракты «LC-GC-01 НЕ закрыт» сохранены).
- Ступень C LC-IMPL-3 отменена, содержание перенесено в ADR-O-435.
- Вопрос об объединении контуров в будущем НЕ решён — остаётся открытым.

Историческое решение (S392) сохранено дословно выше; данная ревизия не переписывает его задним числом (прецедент S349).
ADR-O-434 [INFRA] **LC-GC-01 UI-component Placement** (S392; conditional placement в LC-IMPL-3 Ступень C, pending archaeology)
Суть: LC-GC-01 UI-component оставлен в LC-IMPL-3 Ступень C — при условии, что археология подтверждает общий focus/dialog code path для LC и GC-01. Если археология опровергает — вынос в отдельный ADR-O-435. LC-GC-01 НЕ объявляется закрытым: ядро закрыто S370 (5 xfail сняты, 18/18 зелёные), UI-component остаётся незакрытым доказательством. Категория [INFRA] (не [ONTO]) — размещение UI-кода, инфраструктурное решение; прецедент — ADR-O-427 (Artifact Path SSOT).
❌ Taboo: объявление LC-GC-01 закрытым по ядру без UI; предсказание дублирования кода без археологии; онтологизация placement; обязательность Ступени C для LC-IMPL-3 (возможен ADR-O-435).
Status: SUPERSEDED-по-placement (S393 — археология не подтвердила; replacement: ADR-O-435; контракты LC-GC-01-не-закрыт сохранены)
Files: `docs/ENIGMA_ROADMAP_v4_12_WPS.md` (§15.5 L2742), `docs/ADR (Architecture Decision Records).md` (данный ADR)
### ADR-O-435: LC-GC-01 UI — Standalone Track

**Статус:** ACCEPTED (вердикт Мастера 2026-10-29) | **Сессия:** S393 | **Связанные законы:** §15.5 LC-GC-01 UI-составляющая

**Контекст:**
Ядро LC-GC-01 закрыто S370 (5 xfail сняты, 18/18 тестов зелёные 2026-10-28). UI-составляющая LC-GC-01 осталась открытой. ADR-O-434 (S392) предусмотрел условный placement UI-компонента в LC-IMPL-3 Ступень C — pending археологии focus/dialog code path. Археология выполнена в S393 (read-only, без production-правок): единого focus/dialog code path не обнаружено; найдены отдельные компоненты — ``PlayerFocus`` (``backend/app/services/player_cognition/attention_layer.py:37`` — когнитивный фокус внимания, radius 1.5m), ``focus_renderer.py`` (frontend — speech bubbles + manifestations, не диалоговое окно), TAB/text_input (``frontend/game_screen.py:702,841,1454-1460`` — режим ×4 polling, не замедление симуляции), ``dialogue_executor.py`` (backend — LLM-материализация, не управляет UI). Наличие фрагментов не доказывает существование общего механизма церемонии. Чтение событий мира и логирование (``game_screen.py:1258-1268``, logger.info [TELEGRAPH]) не равнозначны отображению в UI. Вердикт Мастера (S393): вариант B — выделить UI-компонент LC-GC-01 в отдельный трек.

**Решение:**
Выделить реализацию и приёмку UI-компонента LC-GC-01 в отдельный трек (ADR-O-435), не включать его в критерии закрытия LC-IMPL-3. LC-IMPL-3 сохраняет Ступени A и B (per ADR-O-433); Ступень C отменена, её содержание перенесено в данный ADR. LC-GC-01 НЕ объявляется закрытым: ядро закрыто S370, UI-component остаётся незакрытым отдельным доказательством.

**Реализация:**
1. Roadmap §15.2 LC-IMPL-3: убрать Ступень C, оставить A и B; добавить ссылку на ADR-O-435.
2. Roadmap §15.5: LC-GC-01 UI-составляющая — указать отдельный трек ADR-O-435 (не часть LC-IMPL-3).
3. Roadmap §15.5: LC-IMPL-3 Ступень C — отменена (ссылка на ADR-O-435).
4. ADR-O-434: ревизия (S393) — placement не подтверждён археологией, заменён на ADR-O-435.
5. Способ взаимодействия и точный вид UI-компонента определить после read-only изучения действующих UI-контрактов (отдельная задача, не входит в данный ADR).

**Контракт:**
- LC-GC-01 ядро — закрыто (S370).
- LC-GC-01 UI-component — открыт, отдельный трек (ADR-O-435), НЕ часть LC-IMPL-3.
- Закрытие LC-GC-01 = закрытие ядра (S370) + закрытие UI (pending, отдельный трек).
- Закрытие LC-IMPL-3 = закрытие Ступени A + Ступени B (per ADR-O-433); Ступень C отменена.
- Контракт приёмки UI: событие, доступное клиенту, должно быть наблюдаемо представлено в игровом UI; тест должен отличать реальное отображение от одного лишь логирования.

**Границы (что решением НЕ утверждается):**
- Не утверждается production-рефакторинг — ADR описывает трек, не реализацию.
- Не предписывается конкретный виджет — способ взаимодействия определить после изучения UI-контрактов.
- Не доказывается, что отдельный трек навсегда останется архитектурно независимым — объединение с LC-IMPL-3 в будущем не запрещено, но не предполагается.
- Не утверждается онтологический закон мира — это инфраструктурное решение о треке работ.
- Не разрешается вопрос об объединении контуров в будущем — ADR-O-434 (ревизия S393) оставляет этот вопрос открытым.

**Тесты:**
Критерий приёмки ADR-O-435: runtime-тест «событие мира (cause, target, value), доступное клиенту через events-канал, наблюдаемо представлено в игровом UI» — зелёный. Тест должен отличать реальное отображение (UI-элемент, видимый игроку) от логирования (logger.info). Тест ещё не создан и не выполнен — критерий зафиксирован как pending.

**Ссылки:**
Roadmap §15.5 (LC-GC-01 UI-составляющая чек-лист, LC-IMPL-3 Ступени); S370 (LC-GC-01 ядро закрыто); S390 (parking LC-GC-01 UI в LC-IMPL-3 — отменено данным ADR); S393 (археология focus/dialog code path — read-only отчёт, Блоки 9-11); ADR-O-432 (LC-IMPL-2 split); ADR-O-433 (LC-IMPL-3 Ступени A/B — Ступень C отменена); ADR-O-434 (conditional placement — ревизия S393: не подтверждено, SUPERSEDED-по-placement).

ADR-O-435 [INFRA] **LC-GC-01 UI — Standalone Track** (S393; отдельный трек, не часть LC-IMPL-3; pending UI-контракта и runtime-теста)
Суть: UI-компонент LC-GC-01 выделен в отдельный трек — не включается в критерии закрытия LC-IMPL-3. Археология S393 (read-only) не подтвердила единый focus/dialog code path: найдены фрагменты (PlayerFocus, focus_renderer, TAB/text_input, dialogue_executor), но их наличие ≠ общий механизм церемонии. Чтение событий + логирование ≠ отображение в UI. LC-IMPL-3 Ступень C отменена, содержание перенесено в данный ADR. LC-GC-01 НЕ закрыт: ядро S370 ✅, UI pending. Категория [INFRA] — прецедент ADR-O-427 (Artifact Path SSOT); размещение UI-кода, инфраструктурное решение.
❌ Taboo: объявление LC-GC-01 закрытым по ядру без UI; предписание конкретного виджета без изучения UI-контрактов; production-рефакторинг под видом ADR; объявление трека навсегда независимым; подмена отображения логированием в тесте приёмки.
Status: ACTIVE (S393 — standalone track; UI-контракт pending; runtime-тест pending)
Files: ``docs/ENIGMA_ROADMAP_v4_12_WPS.md`` (§15.2 LC-IMPL-3, §15.5 LC-GC-01 UI + LC-IMPL-3 Ступень C), ``docs/ADR (Architecture Decision Records).md`` (данный ADR + ревизия ADR-O-434)
### ADR-O-436: NPC_ADDRESSES_PLAYER Event Type — v1.1 Projection Extension

**Статус:** IMPLEMENTED (S398 reconciliation — фактическая реализация зафиксирована) | **Сессия:** S396 (предложение) → S398 (reconciliation) | **Связанные законы:** ADR-O-421 (v1-словарь), ADR-O-360 (observation membrane), §15.2 LC-IMPL-3 Ступень A

**Контекст:**
Археология S393-S394 (read-only, Блоки 9-18) установила:
- Frontend (game_screen.py:1391-1394) фильтрует events по ``cause=="idle_pressure"``, но backend не производит такой cause.
- Существующие EventType (ACTIVITY_OUTCOME, THEFT) не отражают семантику «NPC адресовал инициативу игроку».
- NPC_INTERACTS_NPC (event_types.py:72) — NPC-NPC только (EXCLUDED L145); расширение семантики на player запрещено.
- DecisionHub.compute (decision_hub.py:395-931) возвращает AgentAction с decision.intent + intent_target — точка принятого решения, не просто score.
- NPCState (npc_state.py:854-859, 1025-1030): intent, intent_target, intent_formed_at персистируются между тиками — стабильная идентичность намерения.
- npc_tick_pipeline.py:59 — точка ветвления: ``if intent_target and intent_target != "player"`` — player-target пропускается.
- TZ L44: «источник уже существует — нужно перестать выбрасывать готовое».
- NarrativeBeat.delivery=INTERNAL (narrative_beat.py:23) — «Мысль игрока/NPC, курсив, приглушенный цвет»; используется для завершённых мыслей (game_screen.py:1904, текст в *...*). НЕ для индикатора намерения — не маскировать.
- action_commitment.py: build_commitment_id(tick, npc_id, action, ordinal) детерминирован; terminal статусы (COMPLETED/FAILED/INTERRUPTED/CANCELLED/EXPIRED) обеспечивают естественную идемпотентность; CANCELLED доступен из COMMITTED без interrupt_reason (L41).
- event_identity.py: scene_state["event_ordinals"] персистируется через save_scene_state — replay-safe.

**Решение:**
1. **Имя**: ``NPC_ADDRESSES_PLAYER`` — следует паттерну NPC_<action>_<target> (прецеденты: NPC_INTERACTS_NPC, NPC_SPOKE, NPC_PROXIMITY_CLOSE). Семантика — актуальная инициатива NPC, адресованная игроку (не обязательно физическое приближение).

2. **Точка публикации**: NpcTickPipeline.run, после DecisionHub.compute возвращает AgentAction с ``intent_target=="player"`` И ``intent`` в множестве адресующих intents {TALK, WARN, TRADE, OFFER_JOB, REQUEST_SERVICE, HELP, REPORT, INTIMIDATE, APPROACH}. Публикация только при ``intent_formed_at == current_tick`` (новое намерение, не продолжение).

3. **EventDTO контракт**:
   - type = ``"npc_addresses_player"``
   - source = npc_id
   - visibility = ``"whisper"`` (адресован игроку — idle_event_projection.py:216-219)
   - payload = {intent, target_id="player", intent_formed_at}
   - timestamp = intent_formed_at (НЕ current tick) — детерминированный event_id
   - ordinal = 0 (одно событие на намерение)
   - persistence_level = ``"working"`` (эфемерно, не L1-факт)

4. **Идемпотентность**: event_id = MD5(``"npc_addresses_player:{npc_id}:{intent_formed_at}:0"``). Тот же intent → тот же event_id. Повторная публикация при удержании intent через тики — тот же event_id; projection фильтрует дубликаты. NPCState.intent_formed_at — SSOT идентичности намерения; не требует processed_event_ids в scene_state.

5. **Projection**: добавить в PROJECTION_EVENT_TYPES (v1.1 расширение ADR-O-421). Экстрактор ``_value_npc_addresses_player(payload)`` возвращает intent (e.g., "talk", "warn"). Cause в projection = ``"npc_addresses_player"``. EXCLUDED не трогать — полнота ``enum == PROJECTION ∪ EXCLUDED`` сохраняется.

6. **Read-only инвариант**: projection читает EventDTO, не мутирует (ADR-O-421). Продюсер (npc_tick_pipeline) публикует — это не нарушает read-only projection.

7. **Связь с намерением**: event_id связан с intent_formed_at — та же идентичность, что у NPCState.intent. Player response передаёт event_id → backend находит NPC по source → проверяет NPCState.intent_formed_at == event timestamp → если совпадает, intent актуален; если нет — stale.

**Реализация (C2, после вердикта Мастера):**
1. event_types.py: добавить ``NPC_ADDRESSES_PLAYER = "npc_addresses_player"``.
2. idle_event_projection.py: добавить в PROJECTION_EVENT_TYPES с экстрактором.
3. npc_tick_pipeline.py: после DecisionHub.compute, при intent_target=="player" + адресующий intent + intent_formed_at==current_tick → publish EventDTO.

**Фактическая реализация (S398 reconciliation):**

Первоначальное предложение (выше) описывало планируемую архитектуру. Фактическая реализация отклоняется в трёх точках — все отклонения в лучшую сторону (канонические механизмы вместо новых сущностей).

**Producer:** `backend/app/services/phases/commit_phase.py:82-132` — НЕ `npc_tick_pipeline.py` (как в предложении). NpcTickPipeline — pure reducer (ADR-TZ09-1), не применяет состояние; публикация там создала бы сигнал о намерении, которое не стало состоянием. Фактическая точка — ПОСЛЕ финального `apply_batch` (где `_apply_intent` зафиксировал `state.intent_formed_at = current_tick`), ДО `scene_manager.commit`. Контракт: публикация только при `intent_formed_at == ctx.tick_number` (commit_phase.py:115) — кросс-тиковая идемпотентность без флагов и реестров.

**Identity:** canonical `next_event_identity(scene_state, event_type, source) -> (tick, ordinal)` (event_identity.py) — НЕ `MD5(type:source:intent_formed_at:0)` (как в предложении). Single Writer `next_event_identity` — единственный механизм identity в проекте (ADR-O-404); собственная формула создала бы DOUBLE TRUTH. event_id = (event_type, source, tick, ordinal); идемпотентность через `intent_formed_at == current_tick` (только при смене intent), не через event_id-дедуп.

**Delivery:** `backend/app/services/events/npc_addressing_delivery_subscriber.py` — двухфазная доставка (staging → commit), НЕ через `PROJECTION_EVENT_TYPES` (как в предложении). Subscriber подписан на `EventType.NPC_ADDRESSES_PLAYER`; staging в `TickCampaignContext.staged_events`; `commit_staged(campaign_id)` вызывается orchestrator ПОСЛЕ успешного Phase 10; `drain(campaign_id)` возвращает проекцию для API; `ack(campaign_id, event_id)` — idempotent. Thread-safe (threading.Lock). NPC_ADDRESSES_PLAYER в `EXCLUDED_EVENT_TYPES` (idle_event_projection.py:146) — НЕ в `PROJECTION_EVENT_TYPES`; отдельный delivery-контур, не двойная доставка через idle events.

**Frontend lifecycle:** C3-A2-UI-2 (commit d252d6d1) — `game_screen.py:1260-1329`: stale re-delivery guard (intent_formed_at comparison), stale removal (old events with older intent_formed_at), безусловный ACK (try/except sibling guard), изоляция кампаний (reset в run()). 9 контрактов в `backend/tests/micro/test_npc_addressing_lifecycle.py`.

**Коммиты:**
- C2 (producer): `afb20bf2` — "ADR-O-436: NPC_ADDRESSES_PLAYER producer (LC-IMPL-3 Ступень A) — C2"
- C3-A1 (delivery subscriber + ruff cleanup): `7723e3ac` — "C3-A1: Ruff cleanup (F401/W292/I001/F841)"; delivery subscriber wiring в `b0415813` (full-save)
- C3-A2-UI-2 (frontend lifecycle): `d252d6d1` — "C3-A2: manage NPC addressing indicator lifecycle"

**Тест producer re-entry:** `backend/tests/micro/test_npc_addresses_player.py:270` — `def test_C1_same_intent_next_tick_no_republish(bus)` — проверяет, что тот же intent на следующем тике НЕ вызывает повторную публикацию. **НАЙДЕН** — пробела нет.

**Расхождения с предложением (все — в лучшую сторону):**
1. Точка публикации: `npc_tick_pipeline` → `commit_phase.py` (после фиксации состояния, не в pure reducer)
2. Identity: `MD5(формула)` → `next_event_identity` (canonical Single Writer, не DOUBLE TRUTH)
3. Delivery: `PROJECTION_EVENT_TYPES` → отдельный `npc_addressing_delivery_subscriber` (разделение контуров, не двойная доставка)

**Контракт:**
- Событие создаётся только после принятого решения NPC (DecisionHub.compute), не по score или присутствию игрока.
- Адресат — игрок (target_id="player", visibility="whisper").
- Один intent → одно событие (idempotency через event_id, привязанный к intent_formed_at).
- Read-only projection (ADR-O-421).
- Не открывает диалог (Ступень A — время не прерывается).
- Не начисляет отношения (TZ L39).
- Не наказывает за молчание (ignore = отсутствие ответа, не активное действие).

**Границы (что решением НЕ утверждается):**
- Не предписывает UI-виджет — вид определяется в C3. NarrativeBeat.delivery=INTERNAL НЕ используется (семантика «мысль», не «намерение»).
- Не предписывает реакцию NPC на ответ — только сигнал намерения.
- Не разрешает запись в RelationshipStore (TZ L39).
- Не определяет обработку stale-event — это C4 (action_commitment FSM).
- Не вводит новый interrupt reason без доказанной необходимости — решение в C4.
- Не утверждает EventDTO.id единственным ключом идемпотентности без проверки: NPCState.intent_formed_at — SSOT, event_id производен от него.

**Тесты (pending — критерии для C2):**
1. NPC с intent_target=player + адресующим intent → публикует NPC_ADDRESSES_PLAYER.
2. NPC с intent_target=npc → НЕ публикует.
3. Тот же intent через тики → тот же event_id (idempotency).
4. visibility=whisper, target_id=player → player_perceives=True.
5. Projection read-only — мутация мира не происходит.
6. Детерминизм: replay → тот же event_id.

**Ссылки:**
ADR-O-421 (v1-словарь), ADR-O-360 (observation membrane), ADR-O-432/433 (LC-IMPL-2/3 split), TZ L44 (источник APPROACH), decision_hub.py:395-931 (точка решения), npc_state.py:854-859 (intent persistence), npc_tick_pipeline.py:59 (точка ветвления), narrative_beat.py:23 (INTERNAL — НЕ для намерения), action_commitment.py:107-115 (build_commitment_id — детерминизм).

ADR-O-436 [STANDARD] **NPC_ADDRESSES_PLAYER Event Type — v1.1 Projection Extension** (S396; PROPOSED — готов к C2)
Суть: Новый EventType NPC_ADDRESSES_PLAYER — актуальная инициатива NPC, адресованная игроку. Публикуется в NpcTickPipeline после DecisionHub.compute при intent_target=player + адресующий intent + intent_formed_at=current_tick. visibility=whisper, target_id=player. event_id детерминирован от intent_formed_at (idempotency: один intent → одно событие; NPCState.intent_formed_at — SSOT). Добавлен в PROJECTION_EVENT_TYPES (v1.1 расширение ADR-O-421). НЕ расширяет NPC_INTERACTS_NPC/THEFT/ACTIVITY_OUTCOME. НЕ использует NarrativeBeat.delivery=INTERNAL (семантика «мысль», не «намерение»). Идемпотентность через event_id (производный от intent_formed_at), НЕ через processed_event_ids в scene_state. Stale handling через проверку NPCState.intent_formed_at в C4. Категория [STANDARD] — расширение контракта проекции, прецедент ADR-O-421a.
❌ Taboo: публикация по score без принятого решения; публикация для intent_target≠player; расширение существующих типов ради обхода нового; маскировка намерения под NarrativeBeat.INTERNAL; запись в RelationshipStore; открытие диалога на Ступени A; наказание за молчание; processed_event_ids в scene_state; новый interrupt reason без доказанной необходимости.
Status: IMPLEMENTED (S398 — фактическая реализация зафиксирована; producer: commit_phase.py:82-132; delivery: npc_addressing_delivery_subscriber; identity: next_event_identity; frontend: C3-A2-UI-2 d252d6d1)
Files: ``backend/app/services/events/event_types.py`` (enum), ``backend/app/services/phases/commit_phase.py`` (producer:82-132), ``backend/app/services/events/npc_addressing_delivery_subscriber.py`` (delivery), ``backend/app/services/events/tick_campaign_context.py`` (staging), ``backend/app/services/tick_orchestrator.py`` (wiring:179-184,254,795,868), ``backend/app/domain/tick.py`` (TickResultDTO:288), ``frontend/game_screen.py`` (C3-A2-UI-2:1260-1329), ``backend/tests/micro/test_npc_addresses_player.py`` (producer tests), ``backend/tests/micro/test_npc_addressing_lifecycle.py`` (9 lifecycle контрактов)

---

ADR-O-440 [STANDARD] **DecisionHub READ ONLY + StateDeltas.pressure_accumulator_update + WARA §12.2 round-trip** (S423; renumber с O-439 — коллизия с pre-existing P1-01 ADR-O-439 Coordinate Frame W, обнаружено 2026-11-13)
Status: IMPLEMENTED (исполнено в S423; спец-поле в StateDeltas живёт, гейт manifest-декларации действует)
Суть: `DecisionHub.compute()` восстановлен как READ ONLY — прямые мутации `state.pressure_accumulator[acc_key]` (decision_hub.py:880,916) перенесены в спец-поле `StateDeltas.pressure_accumulator_update` (прецедент `intent`/`intent_tick`, state_delta.py:151). Дополнительно: `npc_state.pressure_accumulator` (causality_manifest:141 — DEBT, terminal=decision) был разорван по WARA §12.2 — `to_persistence_dict` не писал, `from_legacy` не читал; механизм гистерезиса DecisionHub не работал в проде. Восстановлено симметрично (`to_persistence_dict:1013` ↔ `from_legacy:1333`, tuple-key "from|to"). Manifest: `state_delta.pressure_accumulator_update` объявлен (DEBT, organ=relationship, terminal=decision, authority=CG-D-B1) — закрывает INV-CONSUMER-GAP-ORPHAN. Табу: прямая мутация `state.pressure_accumulator` из compute() запрещена; новые StateDeltas-поля требуют manifest-декларации. severity D-A02: HIGH → CRIT.

---

---
ADR-O-441 [STANDARD] **NPC Runtime Persistence Recovery — восстановление commit → unlock_tick → atomic_commit_all** (S424; IMPLEMENTED, коммит `67a13349`)
Суть: `SSM.commit()` принимал `npc_dicts`, но складывал только в `_last_committed_npcs_src` — снапшот для WorldProjectionBuffer, отключённого AUDIT #10. `unlock_tick()` коммитил `all_scenes` без `npc_states`, поэтому ветка `_upsert(runtime:{campaign})` в адаптере никогда не срабатывала. NPC runtime не переживал завершение сессии: body_state (injuries, blood_loss, pain), psyche.stress, drives, pressure_accumulator, strain_memory, intent-блок, narrative_cache, causal_ledger, глобальный location_id. Эмпирически: живая saves/enigma_runtime.db (409 КБ + WAL 4 МБ) содержала только два ключа scene:, ключа runtime: не было. Виновник — S1-FIX (INV-COMMIT-CARDINALITY) перенёс запись из Phase 10 в unlock_tick, не перенеся NPC-пейлоад; докстринг SSM:1285 и комментарий life_engine:1012 остались фоссилами. Восстановлено R1–R6: tick-scoped аккумулятор, deepcopy-снимок (владение all_npcs_raw НЕ передаётся), передача npc_states, ERROR при False (контракт -> None сохранён), сброс в finally обеих веток, INV-NPC-RUNTIME-ROUNDTRIP [CRITICAL].
❌ Taboo: поверхностная копия снимка (разделит body_state/drives/psyche с живым кэшем); переиспользование _last_committed_npcs_src под коммит (иная семантика state_t-1); молчаливое проглатывание False от atomic_commit_all; сброс снимка только в persist-ветке; изменение адаптеров/порта/сериализатора ради проводки; выдумывание утраченных injuries/blood_loss/stress; расширение патча на legacy-диагностику загрузчика.
Status: IMPLEMENTED (S424, коммит `67a13349`; IPT 55/0/0 против 54/1/1 без патча; adapter-level round-trip 4 passed; регрессия сцен 16 passed)
Files: `backend/app/services/scene_state_manager.py` (R1 init, R2 commit, R3+R4 unlock_tick, R5 finally), `backend/tests/IPT.py` (INV-NPC-RUNTIME-ROUNDTRIP), `backend/tests/micro/test_npc_runtime_persistence.py` (T1/T2/T3/T6)
Дополнение: дефект маркера миграции закрыт фиксом в релизном коммите `01047197` (см. IMPACT, секция «Дефект маркера миграции (ЗАКРЫТ)»).

---

---

ADR-O-442 [STANDARD] **Global NPC Location Ownership — all_npcs_raw as authoritative global state** (S424; PROPOSED)
Суть: `all_npcs_raw[npc_id].location_id` — авторитетное глобальное состояние NPC в работающем процессе. `_npc_runtime_locations` — производный оперативный индекс для быстрого определения локации, не конкурирует с `all_npcs_raw` за истину. `scene_state.npc_positions` — локальное представление NPC в конкретной сцене. `runtime:{campaign}` (SQLite) — долговременная фиксация авторитетного состояния. TRANSFER выполняется двумя существующими каналами (boundary dwell + ghost scan), оба атомарны в рамках Python-блока, но долговременная фиксация происходит только на успешном `unlock_tick()`. Падение процесса до коммита откатывает незавершённый TRANSFER к последнему сохранённому состоянию (старая локация) — это не ghost resurrection, а восстановление подтверждённого состояния мира.
Контракт перехода между локациями:
- **Инициатор** устанавливает `boundary_dwell` в сцене (decision_hub / action_windup)
- **_resolve_cross_location_transfers** (1190) вызывается на старте каждого тика
- **Dwell complete** (1287-1317) или **Ghost scan** (1324-1400) выполняет runtime-переход: `location_id` + pending transfer + удаление из старой сцены обновляются согласованно
- **_pending_transfers** содержит NPC для инжекта в следующую сцену
- **_run_core_phases** (915-925) инжектит NPC из pending в новую сцену
- **unlock_tick** сохраняет `all_npcs_raw` в runtime (O-441)
BUG-13 соблюдается: позиция префиксована старой локацией, target-локация восстанавливает при инжекте. SC-3 не меняется (сброс позиции при загрузке, не при TRANSFER).
❌ Taboo: объявлять `_npc_runtime_locations` SSOT (не восстанавливается из persistence); утверждать, что падение до unlock_tick не может вызвать возврат NPC (путаница runtime-согласованности с долговременной фиксацией); удалять дублирование 1399-1400 без подтверждения call path; менять BUG-13 или SC-3.
Status: PROPOSED (S424 — модель принята, требует IMPACT-аудита и теста двух сценариев восстановления)
Files: `backend/app/services/tick_orchestrator.py` (TRANSFER-каналы: 1287-1317, 1324-1400; приоритет чтения: 430), `backend/app/services/npc/npc_loader.py` (восстановление all_npcs_raw из runtime), `backend/app/services/state/sqlite_persistence_adapter.py` (runtime:{campaign})

---

ADR-O-443 [ONTO] **Memory Architecture — Memory Ontology & Causal Ownership (MEM-0)** (2026-11-14; APPROVED)
Суть: Три истины (`WORLD TRUTH ≠ NPC MEMORY ≠ NPC BELIEF`) с causal ownership каждого звена; четыре состояния памяти разведены (operational deletion / historical retention / irreversible destruction); EventBus — транспорт, не SSOT (Authoritative Event Source — TBD/UNVERIFIED); пять belief-носителей получают pre-flight ownership-таблицу (один trait — один writer, без нового store); §16.10 три запрета + GC-инвариант включены. Реализация — отдельные пакеты MEM-1…MEM-10.
❌ Taboo: второй durable memory/belief store; `latest-wins` / `highest-confidence-wins` авторезолюция; молчаливое удаление, делающее зависимые belief/obligation/investigation необъяснимыми; GC, создающий факты задним числом; LLM как скрытый authoritative memory store; объявлять `perspective_role`/`channel` реализованными до MEM-3; калибровочные числа под маской универсальных законов.
Status: APPROVED (2026-11-14, ветвь А). IPT CONTRACT ENFORCED — нет (отдельная фаза); MEM-0 CLOSED — нет (до фактического прохождения MEM-GC-01 и ungated IPT).
📄 IMPACT: `docs/audits/ADR-O-443_MEM-0_IMPACT.md`


---

ADR-O-445 [ONTO] **Process-Oriented World Model — Process / WorldGraph / NPCKnowledge / AffordancePredicate (ТЗ Отчёт №6)** (S428; PROPOSED)
Суть: Модернизация, не замена: над существующими каналами изменения мира (EventDTO, SceneChange, StateApplicator, LifeEngine.tick) вводится слой Process — первоклассная сущность «преобразование состояния мира без исполнителя». Четыре новые сущности: (1) Process — frozen dataclass (process_id, applies_deltas: Tuple[WorldStateDelta,...], requires_world_state: Tuple[WorldPredicate,...], duration_ticks, side_effects); (2) WorldGraph — ленивый граф состояний (узлы = снапшоты, рёбра = Process), BFS find_paths(max_depth=5, максимум 10 планов-кандидатов, эпистемический фильтр NPCKnowledge); (3) NPCKnowledge — per-NPC реестр знаний о ProcessSource (KnowledgeEntry: known_processes, origin, origin_chain, last_verified_tick, world_revision_at_verification, believed_location, is_false; знание не стареет само — стареет мир: расхождение world_revision → статус «unverified»; mark_false для разоблачённых слухов); (4) AffordancePredicate — композиционная открытая онтология (domain, attribute, value, props: FrozenSet[str]) с matches() и value-ranges; мост vector_to_predicates(AffordanceVector) — read-only проекция физического слоя (domain/motion_core.py:26). WorldPlanner (services/planner) ищет пути в WorldGraph с эпистемическим фильтром; при отсутствии известного пути — fallback «подойти и спросить» (APPROACH + TALK из domain/npc_intent_enum.py:15, без расширения enum). ProcessExecutor — мост Process → существующие StateDeltas (прецедент v2 domain/target/payload, models/state_delta.py:154-156; спец-поля по образцу pressure_accumulator_update:151 с обязательной manifest-декларацией в models/causality_manifest.py — урок ADR-O-440/INV-CONSUMER-GAP-ORPHAN) и EventDTO/SceneChange — НЕ замена каналов. YAML — единственный источник истины (config/world/ontology, config/world/sources, config/world/archetypes; JSON-автоген запрещён). Эпистемический барьер поднят на уровень Planner: не знает источник → не планирует через него; не знает способность → не использует; ложный слух → origin_chain прослеживается; мир изменился (world_revision) → знание «unverified». Фундамент ADR-O-322 (§17.1, 5 инвариантов) не затронут; EventMemory (models/npc_state.py:189), AffordanceVector, BeliefState-цепочка — только читаются. NPCKnowledge — проекционный реестр знаний об источниках, НЕ вторая эпистемическая власть (§18): belief-субстрат остаётся EpistemicStore; NPCKnowledge питается существующим memory-write path (information acquisition), собственных записей о фактах мира не ведёт. Ссылку ТЗ на 00_CAUSAL_CONTRACT_v2.0.md считать устаревшей: действующий контракт — docs/00_CAUSAL_CONTRACT_v3.0.md, телепатия-тест — backend/tests/test_causal_contract_sandboxes.py. Вне скоупа: R1–R3 (memory write bugs, Отчёт №1), TruthState/PlayerBeliefModel (player-side).
❌ Taboo: телепатия в Planner (план через источник, которого нет в NPCKnowledge); второй durable belief/knowledge store (§18 DOUBLE TRUTH); замена или байпас EventDTO/SceneChange/StateApplicator; мутация AffordanceVector или BeliefState-цепочки; enum-закрытие онтологии доменов/предикатов (открытая композиция); JSON-автоген из YAML; кэширование Plan дольше ревизии мира; новое StateDeltas-поле без декларации в causality_manifest.py; новый Intent для information_inquiry без археологии enum; конструкторный синтез снапшотов в тестах в обход фабрик (§13.4).
Status: PROPOSED (S428 — пре-флайт §13 пройден: домены world_model/planner — новые, downstream = DecisionHub proactive-ветка + диалог-канал, бюджет = ленивый граф/BFS depth 5/≤10 планов, откат = новые файлы изолированы; реализация Спринты 1–4; тест-критерии: test_no_telepathy_in_planner, not npc_plans_through_unknown_source, npc_asks_for_information_when_no_known_path, npc_doesnt_use_capability_it_doesnt_know, rumor_chain_traceable_when_false)
Files: backend/app/models/world/process.py, backend/app/models/world/affordance.py, backend/app/models/world/plan.py, backend/app/services/world_model/world_graph.py, backend/app/services/world_model/process_executor.py, backend/app/services/world_model/ontology_registry.py, backend/app/services/world_model/process_registry.py, backend/app/services/world_model/source_registry.py, backend/app/services/world_model/knowledge_registry.py, backend/app/services/planner/world_planner.py, config/world/ontology/domains.yaml, config/world/ontology/processes.yaml, config/world/sources/, config/world/archetypes/, backend/tests/test_causal_contract_sandboxes.py (test_no_telepathy_in_planner)

ADR-O-428 [FIX] **UE-Kernel L1 Sibling-Leak Gate — readiness-гейт фиксации L1-хроники** (S358)
Суть: sibling-утечка диффа A — player-директивы MOVE/THREATEN/PERSUADE/GIVE фиксировались в L1-хронику при intent_readiness=PARTIAL/FAILED (живой лог тик 41: `[L1_FIXATION] THREATEN` при PARTIAL). Лечение: readiness-гейт на единственном выходе фиксации (commit-блок npc_orchestration); контракт ADR-O-424 расширен на L1-границу; дефолт RESOLVED сохраняет поведение контекстов без intent_resolution; стрип мёртвого хелпера (вызовов 0).
❌ Taboo: фиксация L1-директив при readiness ≠ RESOLVED; тихое подавление (warning обязателен); второй писатель readiness; изменения try-тела commit; фильтр по sem_action вместо readiness.
Status: ACTIVE (7 инвариантов GREEN; UE 56/7xf; IPT 53/0; живая приёмка)
Files: `backend/app/services/game_loop/npc_orchestration.py`, `backend/tests/sandbox/micro/test_ue_d4_l1_sibling_red.py` (IMPACT: `docs/audits/ADR-O-428_IMPACT.md`)

ADR-O-429 [STANDARD] **R4/D2 Tick-Scene Abort Marker — контракт acquisition/release тик-сцены** (S372; ACCEPTED/CLOSED)
Суть: mark_tick_aborted с guard владения в scene_state_manager; unlock_tick с `if not _tick_aborted` + finally; game_loop (skip_time/idle_tick/run_turn) обёрнуты в try/except/finally. PAT ×8: 37/37 PASS. Нюанс: atomic_commit_all из других компонентов до unlock_tick — отдельный вопрос о границах транзакции.
Status: ACCEPTED/CLOSED (S372, вердикт Мастера 2026-10-25)
Files: `backend/app/services/scene_state_manager.py`, `backend/app/services/game_loop.py` (IMPACT: `docs/audits/ADR-O-429_IMPACT.md`)

ADR-O-444 [ONTO] **MEM-TRIPLE-DEBT-01: Life Transition Intent — вычисление vs запись** (2026-11-15; PROPOSED — направление APPROVED, реализация pending)
Суть: 10 CRIT `INV-MEM-TRIPLE` в `life_project_resolver.py` — `LifeProjectResolver.resolve()` обходит writer-guard `NPCState.__setattr__` через `object.__setattr__`. Архитектурный контракт для будущей реализации; код закрыт до отдельного GO (основание — Мастер 2026-11-15, направление 2). Не является разрешением на код.
Status: PROPOSED
Files: `backend/app/services/npc/life_project_resolver.py`, `backend/app/models/npc_state.py` (IMPACT: `docs/audits/ADR-O-444_MEM-TRIPLE-DEBT-01_Life-Transition-Intent.md`)

ADR-O-446 [STANDARD] **Recursive Belief Attribution & Theory-of-Mind Channel Separation** (EPISTEMIC-005-06/07; коммиты 4e45cc95, bcf55957)
Суть: инфраструктура представления чужих убеждений: Epistemic Core `AttributedBelief` (рекурсивный узел) + `EpistemicRecord.attribution_chain`; проекция `BeliefSummary.is_attributed`, `EpistemicContext.attributed_beliefs` с маршрутизацией в `EpistemicContextResolver.resolve`; Decision — только defense-in-depth фильтр в target-aware scoring (контракт модификаторов не изменён). Граница этапа: социальное рассуждение на основе атрибуций — НЕ реализовано (EPISTEMIC-005-08).
Status: IMPLEMENTED (инфраструктура представления; рассуждение — pending)
Files: `backend/app/domain/epistemology.py`, `backend/app/services/npc/epistemic_store.py`, `backend/app/services/npc/epistemic_context_resolver.py`, `backend/app/services/npc/decision_hub.py` (IMPACT: `docs/audits/ADR-O-446_IMPACT.md`)

ADR-O-447 [STANDARD] **S199-завершение: игрок в fallback-слушателях ClaimEvent** (INV-PLAYER-EPISTEMIC-CLOSURE погашен)
Суть: `ClaimEventSubscriber.on_claim_event` — ровно три fallback-ветки (пути без активного пространственного контекста); в каждую после `_listeners.add(_primary_target)` добавлен `_listeners.add("player")` (сайты 259, 284, 290). Источник: красный инвариант IPT INV-PLAYER-EPISTEMIC-CLOSURE (погашен как RED-1; контрольный IPT 59/0/0). Прецедент симметрии слушателя: S198.
Status: IMPLEMENTED (коммит 8d3802e4)
Files: `backend/app/services/events/claim_event_subscriber.py`, `backend/tests/sandbox/micro/test_claim_guard.py` (IMPACT: `docs/audits/ADR-O-447_IMPACT.md`)

ADR-O-448 [FIX] **Калибровка REPORT_CONFIDENCE_THRESHOLD 0.25 -> 0.20** (report-канал эпистемии, BUTTERFLY-01 crit7)
Суть: факт слуха conf 0.215 не проходил порог 0.25 — знание доставлялось, но не использовалось (report_proposition = None); 0.22 недостаточно (0.215 < 0.22); 0.20 — запас на джиттер; инвариант REPORT < CONFIDENCE (0.5) сохранён. Сопутствующий TEST-ФИКС 9f25422e (STOLE-тест догнан за A21.2 bee87a5c). Честная фиксация: live-приёмка B4 не состоялась — crit7 на HEAD блокируется отсутствием _epistemic_resolver на _tick_orch в контуре B4 (cognition {}); диф-прогон в чистом worktree: карты 0.25/0.20 идентичны — порог не виноват и не достаточен.
Status: IMPLEMENTED (коммит 89636d2a; IPT 59/0 зелёный; micro report_channel 4 passed)
Files: `backend/app/services/npc/epistemic_context_resolver.py`, `backend/tests/gameplay/test_butterfly_b4_verified_belief.py` (IMPACT: `docs/audits/ADR-O-448_IMPACT.md`)

---

ADR-O-452 [STANDARD] **Speaker Binding — механическая привязка говорящего в dm_response** (2026-12-21; IMPLEMENTED)
Суть: ответ игроку в диалоговом ходе обязан быть репликой адресата. Гейт enforce_speaker_binding в единственной точке сборки ChatTurnResponse (game_loop, до журналирования): автор текста определяется атрибуцией имён (префикс «Имя:», иначе ближайшее к началу имя из вселенной DMFrame+npc_positions §21.1; адресат с fallback npc_id_to_display); захват другим NPC при наличии реальной реплики адресата в финальных npc_reactions заменяется ею; без уверенности текст не трогается (урок wrong_addressee x5/D82b — сторож не режет живой нарратив). Все исходы логируются [SPEAKER_BIND], тихих пропусков нет. persist_dm_response получает связанный текст (одна истина ответа: игрок, журнал и память DM видят одно и то же). Ретро-калибровка атрибуции: live2 7/8, final 3/8 — совпало с человеческой оценкой. Мотивация: захват «отвечает не тот NPC» — хронический стохастический дефект свободной dm-генерации (4 live-прогона: верных 2–5/8; A/B исключил канон и настройки LLM).
❌ Taboo: резать нарратив при неуверенности; подмена без реальной реплики адресата; хардкод имён вместо §21.1-реестров; гейт внутри dm_agent (там реакций адресата ещё нет — мёртвая точка, снято); два гейта параллельно (double truth ответа).
Status: IMPLEMENTED (2026-12-21; rules-эталон 4×MATCH с base_a; live narr_gate_live3: верен 6/7, 3 замены, 1 честный пропуск, frame_leaks 0; py_compile/ruff/test_dm_frame 17 passed — зелёные)
Files: `backend/app/services/verbalization/speaker_binding.py` (новый, чистая функция), `backend/app/services/game_loop/game_loop.py` (вселенная имён + вызов до log_turn + persist), `backend/tests/sandbox/probes/scenario_player.py` (метрика narrator/reactions/binding/frame_leak) (IMPACT: `docs/audits/ADR-O-452_SPEAKER-BINDING_IMPACT.md`)

---
ADR-O-453 [STANDARD] **Desire Recall — авторские желания в диалоговой памяти** (2026-12-20; IMPLEMENTED)
Суть: авторский канал DESIRE_SEED/FANTASY_SEED проводит канонную запись в две независимые сущности. (а) Desire с provenance AUTHOR (origin_ref=chronicle:<entry_id>) — поведенческий носитель в npc["desires"]: посев идемпотентный (гейт «psyche.beliefs пуст И narrative_cache пуст», повтор не сбрасывает runtime-состояние; born_tick=0 = «действует с первого тика», исторический возраст — в EventMemory.day). (б) память event_type=desire(0.7)/fantasy(0.5) с тегами в narrative_cache — носитель рассказа. Recall: буст desire(+3)/fantasy(+2) в lived-скоринге ТОЛЬКО при вопросе о мечтах (is_desire_question — лексика в домене желаний); вне вопроса авторские желания не конкурируют с прожитой жизнью (инертность эталона). FANTASY_SEED не создаёт поведенческого носителя (Ж-4: память без npc["desires"]). Причинная связь канона (Ж-1б EVENT causes->DESIRE->Ж-1а) живёт в каноне, не в рантайме. Посев не активирует поведение: исполнение (activity_lifecycle) остаётся за флагами DESIRES_ENABLED/ACTIVITY_LIFECYCLE — включение по одному, live, по вердикту Мастера.
❌ Taboo: AUTHOR как маскировка runtime-желаний (перезапись provenance генератора); повторный посев со сбросом runtime-состояния; AUTHOR=бессмертие (desire может исполниться/погаснуть); посев активирует поведение без флагов; FANTASY_SEED в npc["desires"]; desire/fantasy в lived-блоке без вопроса о мечтах; автосинтез автобиографий (стоп-гвард 4.2).
Status: IMPLEMENTED (2026-12-20; подшаг 1 = 70f97523, подшаг 2 = 24c73f1c, контракты = c114d432; точечные тесты 14 passed; полный micro 1531 passed / 8 фоновых semlib-golden — долг Л2; rules-эталон: p4_base_a/b MATCH, инертность подшага 2 l7==l7b побайтово; live-приёмка п.4 — следующий шаг)
Files: `backend/app/domain/desire.py` (+DesireSource.AUTHOR, is_desire_question), `backend/app/domain/chronicle.py` (EntryKind.FANTASY_SEED, CauseKind.DESIRE), `backend/app/services/chronicle/chronicle_seeder.py` (build_seed_desires, память desire/fantasy), `backend/app/services/npc/npc_loader.py` (идемпотентный посев), `backend/app/services/execution/dialogue_executor.py` (дверь desire/fantasy в lived-скоринге), `config/npc/chronicles/maid_lusya.json`+`guard_borko.json` (6 канон-записей), `backend/tests/micro/test_p4_desire_seed.py`+`test_p4_desire_recall.py` (IMPACT: `docs/audits/ADR-O-453_DESIRE-RECALL_IMPACT.md`)

---
ADR-O-454 [PROPOSED] **Reaction Tone Constructor + Claim-Contradiction Detector (V1)** (2026-12-21; инициатива Мастера по живому прогону — на обсуждение с аудитором и LLM-чатами)
Суть: два слоя разумности ответа. (1) Конструктор тона отказа: директива охраны перестаёт быть одним текстом (GUARD_DIRECTIVE) — по вердикту лестницы P6 (DENY/REDIRECT/HINT) и оси страха/доверия конструктор собирает ТОН из реестра фраз (детерминизм md5-пул, прецедент _D3_REFUSALS/К0-б): холодное «Не могу сказать» при low-fear, уход «Давай о другом» при REDIRECT, резкое «Как ударю!» при high-fear/оскорблении. Тон = функция вердикта+отношения, слова — реестр, не if-else. (2) Детектор противоречия клеймам V1: если в памяти NPC есть клейм (игрок назвал имя/факт), а черновик ответа содержит явное отрицание того же факта («не знаю тебя»/«кто такой» при клейме имени) -> ретрай с прицельной директивой «Ты слышал это имя — реши: помнить или честно сказать, что забыл, но не противоречь». Граница V1: только явные отрицания против клейм-фактов; полное semantic-проверение истины — вне 8B.
❌ Taboo: хардкод-перечисления вопросов; LLM-судья семантики (недетерминизм); тона вне реестра; проверка «всей истины» ответа.
Status: PROPOSED (обсуждается с аудитором и LLM-чатами; вердикт после обсуждения)
Files (будут): `backend/app/services/verbalization/disclosure_policy.py` (конструктор тонов), `backend/app/services/verbalization/response_validator.py` (детектор противоречия), Calibration Lab (реестр фраз)

> **Ревизия 2026-12-22 (шаг А ТЗ_ADR-O-454:48, вердикт Мастера 2026-12-21):** запись разделена на **ADR-O-454A** и **ADR-O-454B** (ниже). «Реестр готовых фраз как основной механизм» и «универсальный детектор истины / LLM-судья» — **Отклонены** (ТЗ:9-14). Исходный текст выше сохраняется как историческая трассировка инициативы; статус-конфликт «PROPOSED в атласе vs решение в ТЗ» закрыт.

ADR-O-454A [ONTO] **Semantic Refusal Constructor V1 — SpeechActSpec (разделение ADR-O-454)** (2026-12-22; шаг А ТЗ_ADR-O-454)
Суть: каркас `SpeechActSpec` (frozen, не хранится): акт `DENY`/`DEFLECT`/`HINT` из вердикта disclosure_policy (withhold/mask/disclose — `disclosure_policy.py:62-88`); `HONEST_IGNORANCE` добавляется только при сигнале «записи нет» в эпистемике. Обязательное: граница раскрытия (категория темы) + удержание позиции (дальше по реплике не раскрывать). Вариативное (воспроизводимый выбор): основание (не моё дело / не могу говорить / страх последствий / не знаю), эмоциональная окраска (из осей страха/стресса и эмоции), форма обращения (из отношений и голоса NPC), 0–2 авторских фрагмента голоса. Монолитный `GUARD_DIRECTIVE` (`disclosure_policy.py:39-49`) заменяется директивой-конструктором промпта; второго вызова LLM нет; первый шаг рефакторинга обязан воспроизводить прежнее поведение (контрольный тест на прежнем тексте), затем включаются оси. После генерации остаются решето секретных основ и детектор 454B; при срыве — резервная ветка. Резервная ветка — замена общего `_D3_REFUSALS` (`dialogue_executor.py:36-48`, использование `:1657-1675`): слоты `[обращение?] + [ядро отказа] + [основание?] + [окраска?] + [закрепление]`, пулы клауз по NPC (из авторского раздела «Голос и повадка», разобранного декомпозитором) и архетипные как запас с пометкой `generic-voice` в логе; выбор по воспроизводимому ключу (кампания, NPC, `event_id`, акт, соль); род — из структурного атрибута `gender`; тест перебора сборок на орфографию/регистр/знаки/согласование.
❌ Taboo: общий реестр готовых фраз как основной механизм (отклонён; только резервная линия, по NPC); LLM-судья; детерминизм фраз вне резервной ветки; склейка слов вместо целых клауз; новые когнитивные способности (каркас только из существующих сигналов: вердикт disclosure_policy, доверие, страх/стресс, эмоция, пол, черты); тон вне спецификации; подмена клеймов чужими знаниями; слияние конструктора и личности NPC в один модуль; расширение V1 на все речевые акты (V1 — только отказ и увод); хардкод-перечни вопросов.
Status: ACCEPTED (V1; 2026-12-22, решение Мастера — ТЗ_ADR-O-454:12; внедрение не начато — код не тронут)
Files (будут): `backend/app/services/verbalization/disclosure_policy.py`, `backend/app/services/execution/dialogue_executor.py` (IMPACT: создать при реализации)

ADR-O-454B [ONTO] **Claim-Contradiction Detector V1 — клейм имени игрока (разделение ADR-O-454)** (2026-12-22; шаг А ТЗ_ADR-O-454)
Суть: детектор прямого противоречия клеймам V1. Проверяется только клейм имени игрока (самопредставление) в хранилище убеждений **самого адресата** (`claims_about_self` — `epistemic_context_resolver.py:71,149,195`); чужие клеймы запрещены (утечка знания, §17). Три уровня: (1) прямое противоречие («ты не называл имени» при известном имени) — детектируется; (2) выдумка (NPC «знает» то, чего нет) — конфабуляция, отдельный дефект, вне V1; (3) допустимая неопределённость («говорил, что ты Ками, но не уверен…», «кто ты такой?») — не флагуется: знание имени ≠ знание человека. Метод: лемматизация `pymorphy3` + малый словарь шаблонов отрицания знания и повторного запроса имени; LLM-судьи и сравнения «по совпадению слов» нет. Реакция: одна перегенерация с прицельной директивой, содержащей только клейм самого NPC; противоречие осталось — детерминированная безопасная формулировка неопределённости (пул §454A); бесконечных повторов нет. Логи: `[CLAIM-CONTRADICTION] npc=… claim=… verdict=pass|retry|fallback` (без тихих пропусков). Вне V1: временная актуальность клейма (после шага С), клеймы фактов кроме имени.
❌ Taboo: клеймы из чужих знаний (§17); флагование уровня 3; LLM-судья и семантика «по совпадению слов»; универсальный детектор истины (§7.20, §25.5 — недетерминизм); бесконечные перегенерации; перехват логов в runtime-решения.
Status: ACCEPTED (V1; 2026-12-22, решение Мастера — ТЗ_ADR-O-454:13; внедрение не начато — код не тронут)
Files (будут): `backend/app/services/verbalization/response_validator.py` (IMPACT: создать при реализации)

---

ADR-O-455 [ONTO] **LIFE-0: фиксация направления «биография как выход» (standing commitment, наследование линии, песочница размышления)** (2026-12-23, инициатива Мастера; DOC-ONLY, реализация не авторизована)

Суть: фиксация направления без реализации (этап 0). Автобиография сегодня существует только как **вход** (авторский канон CCH → seed до первого тика, ADR-O-420/O-423); направление утверждает вторую форму — **выход**: производная запись ядра из фактически произошедших событий (деривация с provenance-цепью до фактов; синтез LLM запрещён INV-LLM-NOT-SSOT/NL-INV-SSOT; статус деривации — предмет проверки B5, не презумпция). Состав направления: standing commitment (принятое агентом решение о способе жить, сохраняющееся во времени и ограничивающее последующий выбор; не черта/скаляр/настроение); мышление как прогон кернела на форке состояния, где на месте истины стоят убеждения агента (не второй движок); сомнение/выбор/сожаление — следствия разброса несовместимых моделей; наследование воли через **свидетельство** (не копию убеждений) с цепью provenance, проходящей сквозь смерть носителя; курсор линии («игрок» — ссылка на носителя, не сам агент). Предохранитель: оценка ≠ мутация — расходящаяся оценка факта (в т.ч. тела) легальна по §17; незаконна только перезапись истины; петля «истолковал → поступил → факт → память → убеждение» заземлена событием, петля «истолковал → mood → истолковал» — дрейф §16 (определения дословно — ТЗ LIFE-0 §1; ТЗ ретирнуто 2026-12-24 как исполненное, знание — ADR-O-455 + AUDIT_LIFE_GATES.md). Историческое обоснование окна: кернел построен раньше, чем стал выразимым; три прежних обхода проблемы поверхности (руками — не масштабируется; состояние как интерфейс — ниша DF; генерация без кернела — конфабуляция); четвёртая позиция — поверхность из кернела — стала возможна с появлением LLM; обоснование архитектуры, не маркетинг.

Треки: LIFE (жизненный замысел, самоавторство, песочница размышления) и LIN (преемственность линии, наследование через свидетельство) — указатели §0.1f/§0.1g роадмапа; коды свободны (проверено по корпусу docs; LIN ≠ LC Loop Closure).

Аудит Фазы 1 (гейты-выключатели, read-only, HEAD 70198a79f34b5d0edbf7589fb8672decd1ca532a; отчёт: docs/audits/AUDIT_LIFE_GATES.md): B — реестры provenance выразимы (канон — fail-loud; EventMemory.provenance — свободная строка, читателей ноль); B5: найденные запреты (delta_gate.py:20-23 «ни LLM-порождённый Proposal, ни любой другой внешний текст»; NL-INV-SSOT; MEM-INV-LLM-BOUNDARY; §20.4.1; ADR-O-420) адресуют LLM/внешний текст, а не «любой не-авторский источник» — деривация не закрыта и не разрешена (кандидат OPEN, вердикт за Мастером). A: канон-файлы защищены композицией запретов и гейтом посева (npc_loader:339-346, 415-422, 1016-1027); механизма «выхода» нет — ни запрета, ни контракта (кандидат CONDITIONAL/OPEN). C: смерть де-факто переход — записи сохраняются, единственный DELETE по кампании (sqlite_store.py:648), транспорта свидетельств нет (EPI-D8) (кандидат OPEN). D: «игрок» = гибрид строки-"player" и аватара (418 сайтов/122 файлов backend/app; player_avatar.json; ControlSource), фундамент курсора — IdentityUUIDs P/A/B и IntentIdentity (ADR-O-435-R5.x) (кандидат CONDITIONAL). Связка A↔B разобрана: дописываемость есть только в память (живой писатель — MemoryManager.apply через одиночный save_event_memory); новых типов атрибуции в словаре нет, читателей provenance ноль — «запись, которую нельзя легально атрибутировать», лечится парой шагов (значение provenance + потребитель), а не запретом. Фазы 2+ (E/F/G, I/J, H, совместимость §16/§17/Anti-Bond, реестр предшественников) — после вердикта Мастера по Фазе 1; СТОП соблюдён.

Приёмочные тесты будущих этапов (не текущего): LIFE-TEST-1, LIN-TEST-1, LIN-TEST-2, THO-TEST-1, INT-TEST-1 (полные формулировки — `AUDIT_LIFE_GATES.md` §9; ТЗ LIFE-0 ретирнуто 2026-12-24 как исполненное).

❌ Taboo: синтез биографий LLM и посев LLM-каноном (бессрочно, INV-LLM-NOT-SSOT); реализация — только через отдельные ТЗ с гейтами (LIFE/LIN-TEST-приёмкой), код не трогается до их утверждения; правка законов без вердикта; создание стор-сущностей/флагов/фаз LIFE/LIN до Anti-Bond-доказательства уникальной каузальной работы; статус IMPLEMENTED до доказательств; раздувание роадмапа и атласа сверх указателей.

Status: ACCEPTED-as-Direction (вердикт Мастера 2026-12-23 по Фазе 1: направление принято; этап 0 закрыт; реализация — отдельными ТЗ, код не тронут)

**ВЕРДИКТ МАСТЕРА по Фазе 1 (2026-12-23; направление ПРИНЯТО, пунктами):**
1. **B5 разрешён:** «разрешить персонажам быть авторами самих себя» — деривация легальна (производная биографическая запись ядра из фактически произошедших событий с provenance-цепью); синтез LLM остаётся запрещён. Развитие замысла — **агентность над агентностью («сверхразум над эго»)**: персонаж внутри своей мембраны моделирует/прогоняет мир (прошлое — как было; будущее — как его предполагает) и несёт **метамышление** — мысль над самим процессом прогона (оценка собственных выводов и способа думать). Границы законов сохраняются: внутренние прогоны — не факты мира (THO-TEST-1: ноль записей в мир, ноль мирового RNG); наружу выходит только принятое решение; петля «истолковал → поступил → факт → память → убеждение» заземлена событием (§16), петля «истолковал → настроение → истолковал» — дрейф, запрещена.
2. **Стандарт качества (обязательный, измеримый):** автобиография-как-выход работает **по общим правилам мира** — никаких особых путей биографическому слою; и обязана быть **не хуже авторской**: «худший вариант — я написал супер-глубокий сценарий прошлого НПС, а система не может сама написать такой же; игра хуже фантазии автора — худшее, что может произойти с ENIGMA». Авторская автобиография — эталон полноты; derived-слой обязан дойти до той же полноты (перевод машинной хроники в человеческий язык — та же полнота, не краткая выжимка).
3. **C принят:** смерть = переход; «главное — не забывать, что есть смерть»: цепь свидетельств проходит сквозь мёртвых.
4. **D развёрнут: система Аватара + родовое древо.** Игрок — тот, кто **вторгся в тело NPC и делит это тело с сознанием NPC**; NPC может с игроком говорить, противостоять ему и т.д. — опора существует (ADR-O-435-R5.x: IdentityUUIDs P/A/B, «управление телом ≠ владение сознанием», Avatar Initiative). LIN: переход управления **младшему ребёнку** персонажа после смерти носителя (родовое древо вместо свободного выбора); **наследников нет — игра закончена** (стык FateTracker/end-screen). Пререквизиты к проверке: ancestry в профиле L0 отсутствует (Ориентир-1 4.1д И7); рождение детей в кампании не реализовано; death/body-switching — Stage 6 R5.6.

Следствие: Фаза 1 LIFE-0 закрыта вердиктом; Фазы 2+ аудита (E/F/G, I/J, H, совместимость, предшественники) и ТЗ реализации — по отдельной команде Мастера.

**ДОПОЛНЕНИЕ ВЕРДИКТА (2026-12-24):** ТЗ LIFE-1 (Standing Commitment v0) — **ПРИНЯТО** («беру») с поправкой: **авто-активация вместо ручного включения** — «я могу тупо забыть включить; надо включить, когда придёт логичное время, и отметить это, чтобы исполнитель включил сам» (ТЗ LIFE-1 §3.2.1: условия активации зафиксированы; при их выполнении включение по COV-0-протоколу без дополнительного запроса; невыполнение — честный OFF с причиной). Уточнена трёхуровневая структура мышления для LIFE-2: мир как переменные → мышление как поиск наилучшего пути развития (отдельный от прогона механизм) → мышление о правильности методологии поиска (ТЗ LIFE-1 §8.1).

**ДОПОЛНЕНИЕ ВЕРДИКТА (2026-12-24, вечер): направление «Сознание и секреты» зафиксировано.** Мастер передал концептуальную рамку (дословно — `docs/TZ_LIFE-2_SOZNANIE_KAK_LESTNICA_POLNOMOCHIY.md`): сознание = **лестница полномочий агента над собственной программой** (кошка = агент с отрезанной верхушкой: пересмотр без рефлексии о пересмотре; человек = рекурсия 1–2; сверх-сознание = рекурсия 2–3 + полномочия переписать рамку/желания). Пять функций (оценка/самопривязка/автобиография/мета-когниция/власть над мотивацией), четыре машины (Surprise=ошибка предсказания → реанимация MEM-D26/D27; ансамбль гипотез-рамок; мета-контур «Layer 13» с закрытым словарём мета-операций и двумя режимами; LTA — оценка жизненной траектории, сердцевина исхода «Счастливого дня смерти»), арбитраж через двусторонний WillpowerGate, вид = матрица включённых контуров, фазы захода 0–5, три предостережения (не монолит; мета-контур без прямого доступа к телу/памяти; LLM только в медленных режимах). **Инвариант масштабирования конституции внутрь: мета-контур не пишет в поведение/память напрямую — только дельты через ворота с provenance (INV-LLM-NOT-SSOT, применённый внутрь разума).** Реализация — отдельными ТЗ по фазам; очередь §0.2 не меняется.

Files: docs/TZ_LIFE-0_Fiksatsiya_i_glubokiy_audit.md; docs/audits/AUDIT_LIFE_GATES.md; docs/ENIGMA_ROADMAP_v4_12_WPS.md (§0.1f, §0.1g); docs/MUTATIONS.md (запись 2026-12-23). Код и данные не затронуты.

---

ADR-O-457 [STANDARD] **LIFE-1: универсальная форма GlobalLifeCommitment — «любое желание» (отмена закрытого реестра тем)** (2026-12-24; вердикт Мастера в чате; реализация по прямому распоряжению)

Вердикт Мастера (дословно): «уединение это лишь пример одного из сотни желаний, мне нужно любое желание или почти любое а не строго одно — в этом вообще смысл моего движка! Делай для всех для кого только можно — у них должна быть возможность для чего угодно, но не обязанность». Ошибочное допущение ТЗ LIFE-1 §3.2 (закрытый реестр предикатов по образцу BC-1): BC-1 выводит факты о мире (перечислимы); решение о способе жить — не перечислимо; патчить реестр вторым предикатом — закреплять ошибку (§5 протокола).

Форма (исполнено, коммит 94b3f3d0 + стенд v5.2): GLC = focus (slug = subject_class ЛЮБОГО желания) + stance (approach/avoid) + effect (utility-дельты из ОТКРЫТОГО профиля GLC_CLASS_PROFILE; класс без профиля — биография БЕЗ веса, честный no-op); расширение профиля = строка (+ мини-ADR при спорной семантике). Универсальный матч «факт ↔ желание»: тег desire:<stable_id> (сидер теггирует desire-памяти канона), subject_class-тег, лексикон цели — без зашитых стем тем. Противоречие тика: avoid (известный профиль) — событие подавляемого домена по NPC (типы событий, не леммы); approach — fresh-факт тика другого желания с urgency выше.

Домены: will, intent (Modifier Contract), memory (provenance-цепь). Потребители без изменений: decision_hub (12-й канал), npc_tick_pipeline, npc["commitments"], персистенция ADR-O-441; изменение: chronicle_seeder (+тег desire:<id>). Прогноз: +~200Б/GLC, латентность тика ничтожно. Откат: revert; флаг LIFE_COMMITMENTS_ENABLED default OFF = полный no-op (прод-данных нет). Регрессионные тесты: SUPERBOX life_commitment_test v5.2 (A рождение+ВЫЖИВАНИЕ через пересоздание кэша/A2 wealth-биография без веса/B NO-VACUUM/C диф/D ценз формы/E round-trip/F пересмотр/G LIFE-TEST-1 три ветки+реплей ×2/OFF; ИТОГ ✅) + micro 33 passed.

Ограничение v1 (хвост): живые runtime-факты не маркируются желанием — подкрепление только из сидов канона; провод маркировки живых фактов — следующий контур (нужен для рождений из реально прожитого). Диаг-факт: кэш-дикты LifeEngine пересоздаются каждый тик (три dict_id за прогон) — запись живёт в списке ctx Фазы 9 и переживает тик через кэш (ссылки, game_loop:1721-1730).

Files: backend/app/domain/life_commitment.py; backend/app/services/npc/commitment_gate.py; backend/app/services/npc/commitment_resolver.py; backend/app/services/chronicle/chronicle_seeder.py; backend/tests/micro/test_life_commitment.py; backend/tests/micro/test_commitment_resolver.py; backend/tests/sandbox/SUPERBOX/scenarios/life_commitment_test.py

Status: ACCEPTED (вердикт Мастера 2026-12-25; уточнения вердикта — абзацем ниже)

Уточнения Мастера (2026-12-25, порция 1 вердиктного пакета): (1) GLC пересматриваемы — цель может меняться по прожитому (пересмотр — тест F стенда v5.2); (2) потребности-зависимости не обходятся весом цели: любое дофаминовое подкрепление (алкоголь, еда, азарт, комфорт) — зависимость разной тяжести, и конкуренция мотивов честная — тяжесть зависимости должна жить в контурах тела/аффекта (кандидаты: BodyInterior ACT-100 M2, аппрайзал Слой 11), а не подавляться одной utility-дельтой; пример «деньги против питья» из пояснительных материалов — упрощение, не норма поведения системы.

---

ADR-O-458 [STANDARD] **Kinematic Continuity — единый владелец факта движения (Physical Movement Backend)** (2026-12-25; вердикт Мастера по разбору ETKE)

Движение персонажа разделяется на четыре контракта: Movement Intent (куда и с какой скоростью хочет — намерение) → Locomotion Controller (политика: разгон/торможение/ускорение/усталость) → Physical Movement Backend (единоличный расчёт фактических координат, скорости, столкновений, опоры) → World State (фактическое положение — единственный носитель факта). Вариант (а) «оживить ETKE целиком» — отклонён (риск двух конкурирующих механизмов движения); формулы ETKE (разгон/торможение/инерция) переносятся в единый backend (вариант В); подшаги — физические (обновление скорости/позиции/столкновений на каждом подшаге), не только интерполяция.

Правила: (1) намерение ≠ факт — backend может остановить/замедлить/отклонить намерение, маршрут пересматривается навигацией; (2) каждый этап — собственные тесты, переход к следующему — только после доказательства отсутствия двойной записи координат; (3) наклон корпуса при повороте — вне первого этапа (визуальное поведение корпуса — отдельно). Последовательность: 1 Movement Ownership (инвентаризация писателей координат) → 2 Physical Substeps → 3 Locomotion (формулы ETKE в контроллер) → 4 Humanoid Collider Rig → 5 Physical Reactions → 6 Traversal.

Домены: spatial (движение/позиции), body (соматика), combat (столкновения). Влияние: COV-D27 закрыт вердиктом; COV-6 (движение) исполняется по этой последовательности; BUILD_MAP Фаза 0 — вердикт принят. Откат: revert; исполнение поэтапное. Регрессионный тест: гейт «двойная запись координат отсутствует» (этап 1) + диф-прогон mass_traversal (этапы 2–3).

---

ADR-O-459 [ONTO] **Модель тайн: тайна — запись биографии с режимом сокрытия, не свойство текста** (2026-12-25; вердикт Мастера дословным смыслом)

Суть: три сущности разделены — **Событие** (что произошло в мире) / **Знание-убеждение** (что конкретный NPC знает или считает правдой) / **Тайна** (какую информацию NPC намерен скрывать и от кого). Тайна ≠ владелец события: тайна — намерение сокрытия, может быть у любого знающего по своим причинам (свидетель и преступник скрывают одно событие как две разные тайны). Источники тайн: (а) **начальные** — автор (анкета/автобиография: «я дезертир»); (б) **динамические** — жизнь (события, решения, отношения, обязательства, намерения); (в) **исторические** — смерть владельца прекращает его ВОЛЕВОЕ управление тайной, но не уничтожает информацию, происхождение и последствия: сценарий А («умерла вместе» — запись живёт, содержание никому не известно, обнаружимо исследованием мира), Б («пережила владельца» — носитель хранит уже как СВОЁ решение/обязательство), В («стала исторической» — письмо/находка раскрывает отдельному носителю, другие не знают). Контракт записи (логический, не требующий немедленного класса): secret_id, subject (чья биография), protected_claims (разные формулировки одного факта — «я покинул армию»/«бежал с поля боя» — одно защищаемое утверждение), source_events, holders, protection_scope (от кого), protection_intent (кто и почему), disclosure_state (что раскрыто и кому), provenance. Защита: обнаружение потенциального раскрытия может быть семантическим, но ФИНАЛЬНОЕ решение о запрете — формальные правила (пересечение защищаемых утверждений × разрешение); при сбое — Fail-Closed (ADR-O-460). Тайна не обязательно принадлежит тому, о ком она: разные NPC знают разные части, мотивации различны, убеждения о содержании могут быть ошибочными, один может раскрыть то, что другой хранит — продолжение Dialogue ≠ Memory ≠ Causality ≠ Belief; открывает сюжеты, не написанные автором. Анкета — один из источников создания записей, не единственное хранилище.
❌ Taboo: `is_secret`-флажок как SSOT тайны (остаётся fast-path частным случаем); резолюция защищаемых утверждений «по словечкам» как основной канал (только запасной); хранение тайн только в анкете (динамические/исторические теряются).
Status: ACCEPTED-as-Direction (вердикт Мастера 2026-12-25; реализация — отдельными шагами: домен записи → носители → пересечение утверждений → интеграция с X-06; анкета/декомпозитор — при перегоне CCH)

---

ADR-O-460 [STANDARD] **Fail-Closed охраны секретности** (2026-12-25; вердикт Мастера)

Норма: политика секретности работает по обычным правилам (закрытые темы защищаются, обычные обсуждаются). Сбой охранника (резолвер/store недоступен): охрана переходит в **Fail-Closed** — защищаемые темы блокируются; **неопределённые темы** (потенциально могут раскрыть секрет) блокируются ДО проверки — система не разрешает реплику на основании догадки; обычные темы НЕ блокируются (сбой секретности не парализует социальную жизнь). Запрет применяется **до генерации** реплики (директива в промпт); фильтрация готового текста — вторая линия, не единственная. Предохранитель **независим от неисправного охранника**: аварийная директива — статический канон (GUARD_DIRECTIVE), не вычисляется сломанным резолвером. Просьба к LLM «не раскрывай секрет» при сбое — не гарантия безопасности и не единственная мера. Наблюдаемость: причина блокировки, идентификатор охранника, аварийный режим и восстановление фиксируются в диагностике (`[SECRET-GATE][FAIL-CLOSED]` / восстановление = следующий успешный engaged).
Files: backend/app/services/execution/dialogue_executor.py (except-ветка SECRET-GATE). Откат: revert ветки (возврат к fail-open — не рекомендуется, противоречит вердикту).
Status: ACCEPTED (вердикт Мастера 2026-12-25; исполнено S446)

---

**ДОПОЛНЕНИЕ ADR-O-454A (вердикт Мастера 2026-12-25 — X-06 2/2: генеративная модель характера отказа):** не библиотека из сотен заготовленных реплик, а **конструктор характера отказа с детерминированными границами содержания**. Ответственности разведены: защита секрета (что запрещено) / конструктор отказа (речевой акт, основание, степень уклончивости) / личность NPC (манера, тон, реакции) / LLM (слова) / fallback (безопасная реплика без LLM). **Voice Profile** — оси (прямота, тревожность, уклончивость, эмоциональная выразительность, склонность оправдываться, юмор); источник: автобиография + архетип + индивидуальные черты + жизненный опыт; шесть героев — авторские профили из «Голос и повадка»; новый NPC — профиль выводится из общих характеристик (автор может уточнить вручную); **никаких специальных веток кода для конкретных NPC**. Голос — распределение вероятностей поведения, не скрипт (Люся может ответить резко, Орм — смягчиться к близкому). Динамический секрет (появившийся в игре) и индивидуальный характер — независимые измерения (ADR-O-459). Fallback — конструктор из целых проверенных безопасных клауз (начало отказа / отношение к собеседнику / граница / уклонение / завершение), комбинируется по Voice Profile; БЕЗ динамической вставки защищённого содержания (имя сообщника, тайник — никогда); при сломанном ответе LLM — безопасный резерв, бесконечных перегенераций нет. Инварианты: (1) характер не отменяет запрет; (2) одинаковый секрет ≠ одинаковый отказ; (3) одинаковый NPC ≠ одна фраза (вариативность); (4) fallback не зависит от LLM; (5) новые NPC без ручного наполнения библиотек; (6) отказ ≠ автоматически ложь: молчание/уклонение/отказ/ложь — разные речевые и волевые решения.

---

ADR-O-461 [ONTO] **Personality Evolution: единый конвейер приобретённых черт; граница Trait / Belief / State / Relationship** (2026-12-25; вердикты Мастера DECISION 1/2 по аудиту `docs/audits/PERSONALITY_EVOLUTION_ARCHITECTURE_AUDIT.md`)

Суть: личность NPC — изменяемая система (приобретение/усиление/ослабление/утрата черт под действием прожитого), но НЕ новая подсистема: изменения идут только через существующие формальные причинные механизмы. Четыре несмешиваемых объекта: **Trait (L1)** — относительно устойчивая диспозиция «как обычно реагирую»; вместо одиночного source_id — история формирования и изменения (множество событий/повторений); **Belief (L2.5)** — «что считаю правдой», пропозиционально, с provenance конкретного содержания; **State** — текущее психофизическое/эмоциональное состояние (NPCState); **Relationship** — история и состояние связи с конкретным субъектом (RelationshipStore / social_stats). Trait не дублирует Belief, State, Relationship и текущую величину накопленной эмоции.

Решение 1 (двойники; ACCEPTED WITH REFINEMENT): L2 `NPCState.resentment` (0..100; писатель — StateApplicator; потребители `interpretation_engine.py:151-152`, `dialogue_executor.py:1141`) — **единственный владелец текущей накопленной обиды**; смысл существующего поля не переименовывается. L1-одноимённость допускается в будущем ТОЛЬКО как диспозиция «склонность накапливать и сохранять обиды» (Trait ≠ Current Resentment: высокая обидчивость при нулевой текущей обиде) и **не вводится до подтверждения семантики**. Карта остальных: страх уже распределён по слоям корректно (L0 `drives_base.fear` — база; L2.5 `belief.trait=="fear"` — убеждение; L3 — эфемерная проекция; `PerceptualKernel.threat_gradient` — восприятие; `social_stats.fear_of_player` — отношение к конкретному субъекту; `EmotionTag.FEARFUL` — состояние); агрессия существует только как состояние/намерение/модулятор (`affect.py:54`, `intent_profile.py:70`, `perceptual_kernel.aggression_inhibition`) — диспозиции нет, создавать отдельную от черт запрещено; недоверие — отношение (RelationshipStore) и убеждение (`belief.trait=="trust"`; фолбэк источника в `dialogue_executor.py:1067-1077` — задокументированный компромисс, не новый носитель); раздражительность — состояние (`EmotionTag.ANGRY`) и накопление (L2 resentment), диспозиции нет.

Решение 2 (единый канал; SELECT OPTION B): производство приобретённых черт переносится в действующий причинный конвейер **TraitDriftEvent → PatternDetector** (расширение Фазы 9). Самостоятельный канал `ResonanceEngine → identity_cache → NPCIdentityL1.overlay_drives` НЕ оживляется (он мёртв: `phases/memory.py:105`); ResonanceEngine не удалять до аудита его математики/тестов/зависимостей — допускается как внутренний вычислитель единого конвейера, но не как отдельный владелец изменений личности. `identity_cache` остаётся носителем черт (персистенция `save_state("identity_cache")` и чтение `tick_orchestrator.py:2529-2540` сохраняются); `NPCIdentityL1.overlay_drives` — проверить на независимое влияние до интеграции (сейчас безопасен: без писателя кэш пуст). Запрещены два независимых производителя одного состояния и два источника истины для драйвов.

Сохранить (не переписывать): TIFL-002 (защита от runaway-усиления), TIFL-003 (устойчивость через аттракторы ICL), детерминизм изменений (без RNG), append-only provenance, метрику скорости изменений (`calibration/metrics/character_change.py`), сохранение/восстановление после перезапуска. Добавить при реализации: приобретение/утрата черт; таблица темпов (состояние — такт, привычка — десятки повторений, черта — TIFL-скорость, ценность — на порядок медленнее; исключение — травма весом 1.0); асимметричное восстановление (убывание ≤ рост × k<1; trauma-следы необратимы); закрепление привычек (увязка с §8.K3/K4 и MOT-8, без новой сущности-«привычки»); влияние личности на речь/поведение (стык ADR-O-454A: Voice Profile = f(L0, L1, L2) → SpeechActSpec; контракт `refusal_builder` не меняется — меняется источник профиля); ценности/самоидентификация (кандидаты: «я-утверждения» в L2.5 или оживление `life_project` L2.7 — отдельное решение Мастера).

❌ Taboo: два независимых производителя одного состояния личности; два источника истины для драйвов; прямая мутация личности LLM (только формальные причинные механизмы); копирование L2-значений в L1; обязательный одиночный source_id у черты; новые хранилища убеждений/отношений/памяти/желаний поверх существующих SSOT; смешение Trait/Belief/State/Relationship в одном поле.

Status: ACCEPTED (вердикты Мастера 2026-12-25; реализация — отдельными шагами: первый — аудит потребителей L1/L2 на семантические конфликты (условие 8), затем агрегатор черт в Фазе 9; видимая работа L1 в исполнении — обязательное требование Мастера). Аудит условия 8 ИСПОЛНЕН (2026-12-26, `docs/audits/ADR-O-461_CONDITION8_CONSUMER_AUDIT.md`): резонанс-канал жив (G1 Этапа 0 снят), identity_cache — два живых писателя; Этап 4 — только после вердиктов Мастера T1 (консолидация писателей)/T2 (носитель диспозиции)/T3 (демаркация черта-vs-убеждение в потреблении); порядок B→B2→C — в IMPACT.

Files (план): backend/app/services/npc/pattern_detector.py; backend/app/services/memory/memory_manager.py (писатель identity_cache); backend/app/services/phases/integration.py; backend/app/services/memory/resonance_engine.py (судьба — по аудиту математики); tests — при реализации (IMPACT: создать при реализации)

---

**ДОПОЛНЕНИЕ ADR-O-461 (2026-12-25; PE Этап 3 — контракт TraitDriftEvent: структурные оси давления):** ось черты определяется семантикой СОБЫТИЯ, а не знаком «хорошо/плохо» и не строковыми ярлыками. Поле `axes` (расклад по осям fear/control/significance/desire, Σ|·| ≤ 1.05, компонент ∈ [−1, 1], заморозка MappingProxyType) заполняет СОЗДАТЕЛЬ события — у него есть семантика происходящего; формулы агрегаторов — только числа (axes × effect_value × weight). **Уточнение Hard Guard ADR-O-305A:** `event_type` остаётся provenance (ярлыки-строки запрещены), структурные числовые расклады в `axes` разрешены. Персистенция: `l1_chronicle_events.axes_json` (SQLite, миграция колонкой; старые строки = без расклада, в диспозиции личности (Этап 4) не участвуют; реконструкция axes старых событий по effect_value запрещена ADR-O-305A). Починен дефект потери данных: TIFL создавал 4 события/тик с одинаковыми (tick, source, event_type="pressure") → UNIQUE-пятёрка + RAM-дедуп съедали 3 из 4 драйвов; теперь `event_type="pressure:{drive}"` + `axes={drive: 1.0}` — все 4 доезжают до SQLite. Заполнение: травмы (state_applicator: axes={trait: 1.0}), диалоги 2 пути (npc_dialogue_subscriber: desire/fear по знакам, нормировка Σ|·|, масштаб в effect_value), TIFL (break_progress_engine). Тесты: tests/micro/test_trait_drift_axes.py (9); проверки 46/46 смежных; ruff 0; py_compile 0. Откат: revert коммита (колонка axes_json остаётся в БД — безвредно, не читается старым кодом). Детали — docs/audits/ADR-O-461_IMPACT.md.


**ДОПОЛНЕНИЕ ADR-O-461 (2026-12-26; вердикт Мастера T5 — CALIBRATION FAIL, Шаг B отменён):** попытка интеграции LinguisticIntegrityCalculator в кристаллизацию убеждений (хвост 2.3) отклонена и не попадала в историю (правки исчезли из рабочего дерева до коммита). Причины: (1) **инверсия направления** — в моей реализации прирост убеждений умножался НА integrity, тогда как канон меметики (TZ_MEMETIC_01 §4.4, извлечён из git-истории, файл удалён в S429/d26d71a8) предписывает `weight × (1 - integrity)`: сопротивление должно тормозить усвоение, а не ускорять (Тень 0.56 кристаллизовал в 16 раз быстрее Люси-подростка 0.035); (2) **применение не по канону** — канон назначает integrity только усвоению РЕЧЕВЫХ мемов (выражения/сленг/манера), к убеждениям не привязывает; привязка — экстраполяция автора TODO 2026-08-09 (4bb3a44e, эпоха VZ). **Правило разделения сопротивлений (вердикт Мастера):** meme_integrity (усвоение чужой речи; владелец — будущий VZ-контур) / age_plasticity (возрастная восприимчивость к изменениям; кандидат — PE Этап 4) / identity_rigidity (сопротивление изменению устойчивой личности; уже в модели, потребитель TIFL) / attachment (закрепление опыта — только по самостоятельному контракту) / will — РАЗНЫЕ характеристики с разными владельцами и потребителями; механическое перемножение запрещено. Возрастная кривая калькулятора (Леннеберг/Лабов) — НЕ тронута, признана корректной. TODO Фазы 9 (integration.py) сохранён, дополнен вердиктом: модуляция убеждений требует САМОСТОЯТЕЛЬНОГО контракта на модулятор пластичности — меметическая integrity для этого не используется. Прогоны фиксации: trait_economy GREEN, m0_acceptance 5/5 (метрики состояния модуляцию убеждений не видят — не закрывают T5). Шаг C остаётся BLOCKED до T1/T2/T3/B2. Детали — docs/audits/ADR-O-461_IMPACT.md (Вердикт T5).


**ДОПОЛНЕНИЕ ADR-O-461 (2026-12-26; вердикты Мастера T1/T2/T3/B2 — Шаг C разблокирован, модель иерархии личности):** **T1 = ПОГЛОЩЕНИЕ:** конвейер PE (TraitDriftEvent → PatternDetector) — единственный владелец черт; резонанс (phases/memory.py Блок 4 → memory_manager.apply_identity_weights:912, save_state identity_cache:947) и promotion (promotion_engine:188-190, каждые 50 тиков, ADR-S86.7) переходят в поставщики данных конвейера — самостоятельная запись личности запрещена; identity_cache — производное представление (кэш), не второй источник истины. Приёмочный гейт Шага C: у identity_cache ОДИН write-path. **T2 = носитель диспозиции — identity_cache:** Trait (устойчивая склонность) ≠ Belief (интерпретация мира) ≠ State (текущее) ≠ Habit (закреплённый способ — будущий контур, после MOT-3 Вехи-6); overlay_drives оживает без нового кода; векторный кэш не создаётся (§ENIGMA-002). **T3 = лестница Experience → Pattern → Belief → Trait:** убеждение — per-source («Торнин опасен»); черта — только обобщение поверх per-source evidence (вторая ступень агрегации, «какая я после всего»); одно событие не создаёт одновременно убеждение и черту без обоснованного механизма. Исключения с прямым причинным путём (мимо лестницы): травмы (trauma_markers + TraitDriftEvent weight 1.0 — уже так) и физиологический TIFL-поток. **B2 = порог выживания DEFERRED до Шага C:** механизм (life_engine.py:1974-1981) не ремонтируется сейчас — в атласе записи порога НЕ СУЩЕСТВУЕТ, комментарий кода ссылается на фантомный «ADR-O-209» (номер занят CFL Law L13.1); возврат в Шаге C поверх живого конвейера черт, правка комментария life_engine — вместе с кодом порога. **Приёмочные гейты Шага C:** один write-path identity_cache; диспозиции сохраняются/восстанавливаются с provenance (история формирования из append-only хроники, axes_json); диф-тест argmax «черта → другое решение»; реестр trait_name (T4); коридор character_change. Вертикальный срез — PE-TEST-1 «Кружка Люси», флаг default OFF. Детали — docs/audits/ADR-O-461_IMPACT.md (Вердикты T1-T3/B2).


**ДОПОЛНЕНИЕ ADR-O-461 (2026-12-26; вердикты Мастера V-4..V-8 — Этап 4: модель диспозиций; Worldview-контур принят как направление):** **V-4 = APPROVED:** носитель — отдельный `identity_dispositions`, D_j ∈ [−1, +1] (двухполюсность принципиальна: «бесстрашный» ≠ «трусливый»; смысл полюсов — per-диспозиция); **условие единого владельца эволюции:** identity_cache сохраняет attitude-черты, запись ОБОИХ типов — через единую `commit_identity_deltas` (два хранилища разных сущностей, не два независимых владельца). **V-5 = APPROVED WITH RESTRICTIONS:** матрица-мост данными (коэффициент + назначение влияния + владелец потребителя); потребители РАЗДЕЛЕНЫ: (1) Appraisal — диспозиция меняет интерпретацию — первый срез; (2) Decision — склонности при сопоставимых условиях; (3) Drives — ЗАПРЕЩЕНО до доказательства отсутствия дублирования существующего контура мотивации. **V-6 = APPROVED WITH REFINEMENT:** T_j = sign(E_j) при |E_j| > ε_j, НО знак возникает ПОСЛЕ оценки и обобщения (не из TraitDriftEvent.axes напрямую); E_j учитывает накопленные свидетельства с качеством — противоречащий опыт УМЕНЬШАЕТ итоговую силу свидетельства (не бесконечная сумма); ε_j — калибруемый per-диспозиция (данные), не универсальная константа. **V-7 = APPROVED AS RESEARCH MODEL:** P_j = P_age,disposition × P_rigidity × P_exposure; возрастная кривая — per-диспозиция; identity_rigidity — подтверждённая семантика, не дублирует F_j; соответствие события диспозиции кодируется матрицей (r_kj = 0 → не влияет; отдельный множитель в произведение не вводится — анти-двойной-учёт); C.5 обязателен: до него формула — исследовательская, не production-контракт. **V-8 = APPROVED AS INITIAL SET:** threat_reactivity / agency_assertiveness / social_validation_sensitivity / approach_persistence (отделена от силы желания и обязательства: сильное желание ≠ настойчивость). **Устойчивость ПАТТЕРНА ≠ устойчивость ЛИЧНОСТИ:** обобщение проверяет разнообразие НЕЗАВИСИМЫХ источников и ситуаций; слоты контекстной локации + DecisionTrace (после MOT-3) — поддержаны. **Worldview = ОТДЕЛЬНЫЙ контур эволюции личности, ПРИНЯТ, реализация НЕ РАЗРЕШАЕТСЯ** до контракта (агрегация убеждений, хранение самопротиворечий, влияние на Appraisal): Beliefs (что считаю истинным) / Worldview (как понимаю устройство жизни) / Traits (как реагирую) / Values (что важно) — четыре сущности; исследовательские измерения: справедливость/природа людей/контроль/смысл/взаимность/будущее/мораль; самопротиворечивость — валидное состояние; контур замыкания Experience → Beliefs → Worldview → Appraisal → Experience. Флаг PE_DISPOSITION_ENABLED default **ON** (уточнение Мастера; прежний OFF в вердикте T1-T3/B2 — пересмотрен), OFF = no-op байт-в-байт. Проект — docs/audits/ADR-O-461_ETAP4_ARCHITECTURE_MODEL.md (вердикты применены).


**ДОПОЛНЕНИЕ ADR-O-461 (2026-12-26; Этап 4 ИСПОЛНЕН — C.2–C.4c + коридор):** реализация модели диспозиций завершена: C.2 реестры (trait_registry.py — 16 имён с классификацией V-2/статусами ALIVE/PHANTOM/GHOST/MISMATCH/DEFERRED; dispositions.yaml — V-4 полюсы/V-6 ε_j/V-8 семантики; тесты 7); C.3 поглощение (commit_identity_deltas — единый write-path черт с provenance-параметром и CDS-журналом; резонанс/promotion — поставщики; инвариант-тест AST+grep-гейты); C.4a движок (trait_disposition_engine.py: E_j=Σ contribution×r_kj с взаимным вычетом противоречий, T_j=sign(E) при |E|>ε_j, насыщение D'=D+η·P·G·(T−D), G=повторяемость×разнообразие независимых источников, P=возрастная кривая диспозиций×rigidity; матрица disposition_matrix.yaml данными; тесты 9 по калибровочным сценариям Мастера); C.4b прод-интеграция (носитель identity_dispositions в единой точке — carrier attitude|disposition; Фаза 9 за флагом PE_DISPOSITION_ENABLED default ON (ROLLOUT-ON, flags.yaml; flag-linter GREEN); журнал D-дельт в хронику через системный source identity_conveyor — мембрана кристаллизации; Appraisal-срез appraise_threat — §ENIGMA-S72); C.4c диф-тест argmax (V-5 срез 2 Decision: _disposition_modifier по образцу _trait_modifier; DecisionView.dispositions аддитивно; ИЗБЕГАТЕЛЬ ≠ ПРОТИВОСТОЯЩИЙ — разные решения в одной ситуации — требование «L1 виден в исполнении» доказано). **C.5:** коридор character_change GREEN (m0 5/5 на флаге ON); возврат порога выживания ВЫШЕЛ ИЗ Этапа 4 в отдельный контур → ADR-O-462 (вердикт Мастера: порог — свойство состояния организма, не травмы и не личности; trauma_markers — один из источников, не владелец). Калибровка констант (η/ρ/пороги гистерезиса/P-кривые per-диспозиция) — C.5-остаток, данными после игровых прогонов. Откат: revert коммитов; флаг OFF = no-op.

ADR-O-462 [ONTO] **Survival Pressure: физиологическое давление выживания — общий причинный механизм «тело → угроза → режим»** (2026-12-26; ПРОЕКТ Мастера, PROPOSED — код после вердикта)
Суть: порог выживания — свойство СОСТОЯНИЯ ОРГАНИЗМА относительно угрозы жизнеспособности, не травмы (частный случай) и не личности (дистрофия не становится характером). Три уровня причинности, не смешивать: физиологическое состояние (что происходит) → Survival Pressure P∈[0,1] (насколько угрожает существованию) → режим поведения (какие действия доступны: NORMAL/SURVIVAL/CRITICAL). Архитектура: Body/Physiology (острые/хронические/дефициты/функциональные) → Survival Pressure Assessment (чистая оценка: p_i = S_i·(0.50U_i+0.30F_i+0.20D_i); агрегат P_acute = 1−∏(1−p_i) — насыщаемая; АНТИ-ДВОЙНОЙ-УЧЁТ: первичная причина/проявления/сопутствующие различаются — инфекция с лихорадкой и слабостью = ОДНА болезнь) → Survival Mode Controller (гистерезис входа/выхода, T_eff = 0.30−0.25P, T_base 0.30/T_min 0.05 сохранены; режим = ЯВНОЕ ограничение классов активности до генерации — прецедент Viability Gate ADR-O-137, не пост-фильтрация) → Decision (получает готовые ограничения, не диагностирует). **Физиологический резерв R∈[0,1]** (дефицит: хроника/недоедание/дистрофия) — отдельный канал: P = 1−(1−P_acute)(1−ρR); восстановление ПРИЧИННОЕ (питание/лечение/отдых), не от исчезновения симптомов; возраст влияет на резерв/восстановление, не на выживание сам по себе. trauma_markers — один из источников данных (зажившая травма не греет P вечно). ❌ Taboo: traumatized-диспозиция для выживания; болезнь как фиксированный штраф; симптомы как независимые болезни; возраст-основание; диагностика в DecisionHub; смешение с VitalStateEvaluator (ALIVE/DEAD — жизнь/смерть; Survival Mode — режим живого, ортогонален). Файлы (план): services/body/survival_pressure.py (новый, read-only над body_state+conditions+needs); body_state.conditions (S4-гейт согласование); survival_mode (носитель — гистерезис требует памяти). **Статус: APPROVED AS DIRECTION (вердикт Мастера 2026-12-26, 5 решений + 3 дополнения):** (1) носитель — body_state.conditions с ПОЛНОЙ структурой состояния (id/тип/severity/progression/caused_by/manifestations/functional_effects/recovery_conditions); симптомы не самостоятельные источники давления (кластер первопричины); trauma_markers не переносить насильно — учитывать через единый интерфейс физиологических причин; (2) единый SurvivalPressureEvaluator (НЕ в NeedEngine/DecisionHub/болезнях/personality/handlers; не решает куда идти); (3) носитель режима — ОТДЕЛЬНОЕ УСТОЙЧИВОЕ СОСТОЯНИЕ ОРГАНИЗМА: 4 режима NORMAL/STRAINED/SURVIVAL/CRITICAL (не диагнозы — режимы функционирования), сохраняется между тиками и после загрузки (состояние мира — решение дрожания режима), гистерезис: вход по верхнему порогу, выход ниже отдельного нижнего, восстановление требует устойчивости и резерва; (4) ОТДЕЛЬНЫЙ ТРЕК (не блокер 7.5/S4); цепочка Body State → Survival Pressure → Survival Mode → Viability/Activity Eligibility → DecisionHub; запрет активности ДО выбора интента; DecisionHub получает допустимые возможности, не медицинскую карту; (5) константы (0.05/0.25/0.3, веса 0.5/0.3/0.2) — начальные калибровочные гипотезы, не канон. **Математика уточнена:** D_i = НЕПОСРЕДСТВЕННАЯ ОПАСНОСТЬ для жизнедеятельности (не «скорость ухудшения»); агрегация P = 1−∏(1−p_i) по ПЕРВИЧНЫМ ПРИЧИНАМ-кластерам (инфекция+температура+слабость = один кластер; инфекция+перелом+голодание = три независимых). **Резерв R — модификатор ПОРОГА (не множитель давления; ρ-формула черновика ОТМЕНЕНА):** θ_enter(R) = 0.05 + 0.25·R (R=1→0.30 здоровый переносит; R=0→0.05 истощённый входит при малом давлении); θ_exit < θ_enter (гистерезис); R — запас устойчивости (не здоровье/выносливость), собственная история изменения, восстановление причинное (питание/лечение/отдых); линейная кривая — первая исследовательская (сравнить с нелинейными). **Три дополнения:** (1) причинная обратимость — лечение воздействует на ПЕРВОПРИЧИНУ, не просто на давление; резерв — отдельный процесс; (2) индивидуальная физиология — параметрами профиля (возраст/вид/особенности → скорость восстановления/переносимость/пороги), без медицинской модели на вид; (3) болезнь влияет на личность ТОЛЬКО через переживания (событие → опыт → интерпретация → личность), сама в диспозицию не записывается. Ключевой эффект: два NPC в одном SURVIVAL ведут себя по-разному (врач/еда/укрытие/помощь/отказ от лечения по убеждениям) — физиология ограничивает пространство решений, личность выбирает внутри. Реализация — отдельным треком. **SP-0 ЗАВЕРШЁН 2026-12-26 (d5dc76ef): контракт условий §10 ADR-файла — CONTRACT ACCEPTED / IMPLEMENTATION NOT AUTHORIZED (вердикт Мастера); PE-tail 5150c032 (affected_by fear-ось).** Вердиктная последовательность: SP-0 ✅ → COV-5/S4 разрешение SSOT (К1: roadmap «vital_state SSOT» vs код ADR-HP-UNIFICATION «body_state canonical»; рабочая карта: body_state — SSOT данных физиологии, vital_state.py — переходный оценщик жизнеспособности) → COV-D23/D24 (персистенция травм/лечение) → SP-1 Condition Registry/Adapter → SP-2+ (evaluator/резерв/режим/калибровка — перенумерация по вердикту). Особо одобрено: conditions вместо штрафов; кластеризация по первопричинам; evaluator через интерфейс причин, не напрямую body_state. К4-долг видимый: THIRST=FOOD (NeedEngine) — вода/пища не взаимозаменяемы. Граница PE↔SP: давление выживания — не диспозиция личности. **Исполнение трека 2026-12-26:** D23 закрыт `794c0c84` (корень = асимметрия порогов impact_engine: blood без InjuryDTO при force≤15 — S4-фикс «одна травма — одна запись», гейт test_cov_d23_injury_record; «потеря травм» не подтвердилась — раны живут round-trip ×10 тиков, реестр обновлён `21c215aa`); D24-контракт лечения — §11 ADR-файла, на вердикт (код не авторизован); **SP-1 исполнен `a6200aa9`** (domain/body_conditions.py: Condition 5-фазный цикл + origin/history, PhysiologicalCause-проекция без формул, cluster_causes, trauma_markers-адаптер без миграции, apply_condition_changes — единый авторизованный механизм записи; тесты 15 + живой прогон на прод-форме тела; §7.4-запреты соблюдены). **SP-2 исполнен (`503d4185`)** Wellbeing Evaluator; **§12 вердикт Самочувствие+Лечение (`984a8e56`)**; **SP-3 Reserve (`a63f95fa`, `d36c6007` §13.1)**; **SP-3.1/3.2/3.3 probes (`32d92b4f`, `fd0475f6`)** — гибридная кривая (умеренная + мобилизация); **§13.4 Recovery Debt (2026-12-27): долговые обязательства с происхождением (вариант B), Condition = f(Debt, FunctionalImpairment, OrganismProfile), воля — отдельный контур (CAN≠WANT≠INTEND≠ATTEMPT≠SUCCESS, воля не стирает долг), Meta-System — отдельный контур наблюдения без вмешательства в волю.** **ТРЕК SP ЗАКРЫТ (вердикт Мастера 2026-12-27): SP-4A→SP-4B→SP-4C-B0→SP-4C-C1→SP-4C-C2→SP-4D исполнены и приняты; ADR-O-465 — ACCEPTED AND CLOSED, основной контракт физиологической модели; новые формулы/пороги после приёмки — только через отдельную задачу с доказательством необходимости. Файл: docs/audits/ADR-O-465_SURVIVAL_MODE_CONTRACT.md (полная история исполнения и приёмки).**

**ЭВОЛЮЦИЯ ЛИЧНОСТИ [ONTO, DIRECTION] (вердикт Мастера 2026-12-27, к ADR-O-461):** NPC способен ПЕРЕСМАТРИВАТЬ собственные ценности и жизненные цели под влиянием прожитого опыта, даже если результат противоречит исходной личности. Исходная личность — стартовая организация субъекта, не пожизненная конфигурация. Пять раздельных сущностей (изменения причинно связаны, НЕ синхронны): Traits/Dispositions («как я обычно реагирую»), Beliefs («что я считаю правдой»), Values («что для меня важно»), Self-Concept («кем я себя считаю»), Life Goals («ради чего я живу и действую»). Пример: продолжать считать честь важной ценностью, перестать считать её абсолютной, изменить само-представление, обрести новую цель — сохранив привычную осторожность. Конвейер: прожитый опыт → интерпретация (сопоставление с убеждениями/ценностями/само-концепцией) → внутренний конфликт (не каждое противоречие меняет) → пересмотр С ИСТОРИЕЙ прежних убеждений и решений. **Право на внутреннее противоречие:** NPC может ценить то, от чего отказался на практике; сожалеть, сопротивляться перемене, возвращаться к прежним убеждениям или окончательно отвергнуть — так появляется биография, а не набор изменяющихся параметров. Ограничение: изменение имеет историю (одно случайное событие не превращает NPC в противоположность; нельзя и запереть навечно). Реализация — будущие этапы PE (Values/Self-Concept/Life Goals — новых сущностей в коде пока нет).

ADR-O-463 [BODY] **Телесная правда: SSOT-карта тела vs оценки жизнеспособности (парный ADR к COV-5/S4; разрешение К1)** (2026-12-26; **APPROVED WITH CONSTRAINTS** — вердикт Мастера 2026-12-26)
Суть: конфликт S4-формулировки («vital_state SSOT») с кодом (ADR-HP-UNIFICATION: canonical HP = body_state; ADR-O-372 W2: «SSOT — NPCState.body_state») — формулировочный «данные vs оценка». Карта: **SSOT данных тела = NPCState.body_state** (вкл. будущий подслой conditions; писатели: StateApplicator — боевой писатель :432/:1062, инициализации HEALTHY/DISABLED — npc_loader :375/:455, life_engine :994/:1101, game_loop :1180, tick_orchestrator :1537, avatar_state_applicator :43/:50, сериализация npc_state :1178; константы в одном месте npc_state :61-78); **SSOT оценки жизнеспособности = domain/vital_state.py** (LifeStatus/сознание/дееспособность — ADR-123; производные не хранятся: BodyStateView эфемерен, делегация, «ноль дублирования»); S4 «одна травма — одна запись» исполняется в conditions (идентификация по caused_by/типу), не отдельным стором. Читатели read-only: decision_hub :573, Somatic Veto (ADR-094), attention_reflex :195 и др. Границы: Somatic Veto — read-only вето; Survival Mode (SP-3) — хранимый режим, ортогонален LifeStatus; NeedEngine — дефициты проекциями, body_state не пишет; Viability Gate (ADR-O-137) — потребитель ограничений. Правила SP-1+: conditions пишет владелец тела (один писатель); evaluator read-only через проекции; оценки не сохраняются как физиологические факты (хранится только режим); расширение body_state — через S4-гейт. Требует вердикта: ~~принятие карты~~ → ~~правка формулировки S4 в §R.5~~ → ~~разрешение SP-1~~ — **ВСЁ ПОЛУЧЕНО 2026-12-26: APPROVED WITH CONSTRAINTS (единый авторизованный механизм записи ≠ один метод; conditions ≠ свалка симптомов; SP-1 AUTHORIZED в границах — формулы/режим/DecisionHub/NeedEngine/каталог болезней/миграция markers запрещены; порядок: D23/D24 → SP-1 → проверка на реальных состояниях → SP-2; Condition: жизненный цикл 5 фаз + историческая причинность).** Файл: docs/audits/ADR-O-463_BODY_SSOT.md. Вне зоны: COV-D22/D23/D24 (владелец COV-5).


ADR-410 [STANDARD] **Traversal Contract: Final-Target Fields (RECONCILIATION C1)** (2026-12-25)
Суть: TraversalProposal (frozen dataclass, ADR-O-323) расширен полями final_location_id/final_node_id (str, default "" = TARGET_UNKNOWN, legacy-совместимо). Семантика сущностей: target_node — точка текущего лега (граница шага), final_node_id — конец ВСЕГО маршрута, final_location_id — конечная локация маршрута. build_traversal_dict пишет оба ключа всегда (write-all-read-all §12.2); TRAVERSAL_REQUIRED_KEYS не расширен — legacy-записи без ключей валидны. Заполнение из intent в обоих местах создания proposal (movement_engine: _fallback_to_astar + _compile_traversal_plan; fallback = цель интента); паритет shadow-рельса (event_compiler traversal_fields). Назначение — идентичность маршрута для согласования повторных эмиссий: реализация сравнения (CONTINUE / RECONCILE / TARGET_UNKNOWN) — этап C2, в C1 сравнений нет.
❌ Taboo: сравнение target_node вместо final_* при согласовании; расширение TRAVERSAL_REQUIRED_KEYS; прерывание транзита по пустым final_* (TARGET_UNKNOWN не прерывает); вторая точка записи final_* мимо build_traversal_dict.
Status: ACTIVE (C1: коммит 696cfe47; 5 микротестов зелёные; регресс 36 passed; приёмочный тест d3 — этап C2)
Files: backend/app/domain/traversal_schema.py, backend/app/services/spatial/movement_engine.py, backend/app/services/event_compiler.py, backend/tests/micro/test_traversal_final_target.py, docs/audits/ADR-410_IMPACT.md

ДОПОЛНЕНИЕ ADR-410 (2026-12-25, этап C2 — коммит 4d007e36): сравнение реализовано. S273-supersede (B1.5, legacy-инты без intent_type) стал согласованием по строгой паре (final_location_id, final_node_id): TARGET_UNKNOWN (оба final_* инкумбента пусты, legacy-записи) — инкумбент не прерывается, intent отклонён; CONTINUE (пары равны) — дубликат эмиссии отклоняется, транзит живёт; RECONCILE (пары различаются) — supersede как прежде (TRAVERSAL_OWNERSHIP_ENFORCEMENT default OFF => legacy-путь: тихий pop + commitment-mirror; при флаге ON — interrupt_traversal, два рельса S203.3). Для intent_type-интов арбитраж остаётся в CommitmentArbiter (B1.5 следует verdict'у). SSM no-op-гейт (:1027) бережёт изменения с traversal_proposal — proposal авторизованный факт движения (ADR-O-323), потеря рвала транзит при отстающей физике; перезапись живого MOVING по-прежнему исключена (guard in-flight, ADR-130.1). Приёмочный сквозной тест d3 (d3_inn → d3_mid → d3_market) зелёный: 2 TRANSFER, финал stall, переэмиссии без перемещения отсутствуют. Микротесты: 5 C1 + 5 C2 + регресс — 42 passed.

ADR-466 [STANDARD] **Изометрическая камера — целевая презентация ENIGMA** (2026-12-28; вердикт Мастера — решение зафиксировано; исполнение — отдельный этап презентации)
Суть: камера — фиксированная изометрическая проекция. Это НЕ переход к 3D: SSOT координат (`scene_state["npc_positions"]`, local_position + z-высота Фазы 4 BUILD_MAP), физика 2D-топологии, детерминизм, replay — не меняются; правится только presentation-слой (§10 ЗАКОНОВ: SurfaceVisual — намеренная ложь). Проекция — ЕДИНАЯ чистая функция (x,y,z) → (screen_x, screen_y), один источник для живой игры и для PROBE-рендера — иначе две версии реальности, что нарушает вердикт PROBE-01-F 2026-12-28 («PROBE показывает мир, а не придумывает его»). Данные локаций и редактора остаются (x,y)-топологией (Compile=Contract, authored_adjacency не пересматривается) — ромбизация только при отрисовке. Спрайты/текстуры готовятся под ракурс — задача линии «ART → редактор → игра» (существующие текстуры проекта по стилю уже изометричны). Содержательное основание: z-высота тел и мебели (BUILD_MAP Фазы 4/4.5/5 — манекен НПС, каркасы мебели, позы посадки) в изометрии читается объёмом; в виде сверху слипается. Исполнение: после PROBE-R, отдельный этап с гейтом «игра и PROBE показывают одно и то же». Откат: revert этапа (данные не тронуты, откат тривиален). Файл: docs/audits/ADR-466_IMPACT.md. Примечание (Шаг 3.2, 2027-01-03): рендерный ключ `d` словаря препятствия (фолбэк 0.5 — художественный минимум ADR-466) разведён с физическим ключом `height` (size.d, отсутствие → 1.0): один источник в карте (size.d), разные семантики потребления — рендер (SurfaceVisual) и коллизии/прыжок (SurfaceLogic); смешение дефолтов запрещено.

ADR-467 [STANDARD] **П3: тело в снапшоте — NPCPositionDTO.hp/max_hp + шкала слов здоровья** (2026-12-29; вердикт Мастера «всё одобряю» на ADR-проект ТЗ PROBE-01 §17.15; исполнено)
Суть: `NPCPositionDTO` += `hp: Optional[int] = None`, `max_hp: Optional[int] = None` — проекция SSOT `body_state["current_hp"]/["max_hp"]` (ADR-HP-UNIFICATION), писец — `world_snapshot_builder._extract_npc_positions` (hp-карта из `all_npcs_raw`; NPC без body_state → None). Дефолт None = backward-compatible frozen-расширение: старый код не читает поля. Отклонение от проекта §17.15 (там был только hp): добавлен max_hp — без него доля hp/макс не вычислима честно, magic-100 не заводим. Фронт: `PerceivedEntity.hp/max_hp` (duck-тип копия), перенос в `game_screen._build_perceived_scene` (канон `hp`, легаси-писец пробы `body_state_hp`) — PROBE-рендер получает бейджи автоматически (переиспользует тот же сборщик — симметрия «игра = PROBE»). Рендер: `scene_renderer._draw_hp_bar` — полоска под НПС (подложка + приглушённая доля) + слово шкалы; слова — ДАННЫЕ (`i18n.HEALTH_SCALE`: ≥0.90 Здоров / ≥0.60 Плохо / ≥0.30 Ранен / ≥0.05 Херово / <0.05 Полуобморок; калибровочные пороги, не канон); цифры игроку не показываются (вердикт 2026-12-28 «слова вместо цифр; цифры — только симуляция/PROBE state_diff»); `hp=None` или `body_hidden` — бейдж не рисуется (неизвестность не маскируется «Здоров»; у спрятанного тела нет бейджа). Шкала едина для UI и будущих ответов НПС о самочувствии (эпистемика §17: персонаж знает слово, не цифру). Полуобморок v1 — по доле hp; стык с consciousness — TODO отдельным каналом. Откат: revert поля (не читается старым кодом). Тест: `backend/tests/micro/test_p3_hp_badges.py` (7: DTO-дефолты, писец, шкала, границы, missing-data). Файл: docs/audits/ADR-467_IMPACT.md.

ADR-468 [STANDARD] **Вычислимая перцепция — область слышимости/видимости из метража комнаты по человеческим нормам** (2026-12-30; вердикт Мастера: «радиус — согласно человеческим нормам. Вычисли метраж комнаты, по ней определи размер области видимости и слышимости людей»)
Суть: радиусы восприятия — ВЫЧИСЛЯЕМЫЕ из метража помещения, не таблицы magic-чисел. Владелец норм — `domain/space_perception.py`: слух — шёпот 1.5 м / разговорная речь 6.0 м / крик-грохот 15.0 м (акусутика понимаемой речи в помещении); зрение — чёткая видимость (лица) 12.0 м / замечание движения 20.0 м (модель интерьера). Таблица громкостей ADR-148 согласована с нормами по порядку (stealth 2 ≈ шёпот, dialogue 6 ≈ разговор, attack 15 ≈ крик) и остаётся SSOT громкости источника. Метраж — статическое свойство локации: писец `scene_init._ensure_perception_caps` (идемпотентен, рядом с обогащением стен) вычисляет диагональ самой большой комнаты из editor JSON (rooms x/y/w/h) и кладёт `scene_state["perception_caps"] = {room_diag_m, sight_m, hearing_shout_m, hearing_speech_m}` — CAPы = `min(норма, диагональ)`, пол 2.0 м (вплотную всегда). Потребители: `sound_reach` (spatial_runtime) — CAP room_diag_m (в маленькой комнате крик слышен всюду в комнате, но не «сквозь стены»; пересечение комнат/двери решает LOS-контур); `perception_filter._can_see` — CAP sight_m (дефолт 15.0 для старых сцен без писца). Опорный метраж таверны «Серебряный волк» (вычислен): зал room_0 13.5×12.5 = 168.75 м² (диагональ ≈ 18.4 м), подсобка room_1 5.5×7.5 = 41.25 м² (диагональ ≈ 9.3 м), итого 210 м² — крик в подсобке ограничен 9.3 м, в зале норма 15 м работает целиком. Откат: revert писца + CAP-веток (старые сцены работают на прежних дефолтах). Тест: `backend/tests/micro/test_space_perception.py` (11: диагонали, CAPы, минимальный пол, деградация без геометрии, порядок норм).

ADR-469 [STANDARD] **SUPERBOX: LOD-оффскрин-симуляция вместо OFFSCREEN-SKIP — мир симулируется вне сцены игрока** (2026-12-30; вердикт Мастера: «до Вехи-7 — давай» на вопрос ADR о сценоцентричности; аудит 2026-12-30 п.3)
Суть: ADR-OFFSCREEN-SKIP (`life_engine.py:693-707` — NPC вне текущей локации не симулируется вовсе) подтверждён доказательством (гранца-проба 8705 тиков: Борко в city_gate — 0 событий/0 памяти на 4000+ тиков; позиция — призрак world_state-зеркала) как дефект целевой модели: ENIGMA должна симулировать МИР, а не только сцену игрока — иначе это «сценоцентричная симуляция с расширенной декорацией». Решение: заменить SKIP на **LOD-симуляцию** (уровень детализации зависит от расстояния до игрока): (a) сцена игрока — полная когниция (как сейчас: LLM-решения, вербализация); (b) оффскрин — «жизнь без лица»: намерения+движение+расписание+память+события (структурный контур, БЕЗ LLM-вербализации; вербализация откладывается до встречи с игроком — реплики генерируются по факту из EventMemory при первом диалоге); (c) дальние локации (LOD-порог AdaptiveTickLoader) — редкая симуляция (Фаза 10, раз в N тиков). Экономический каркас уже есть: Tier-планирование LifeEngine (major/minor/mass), D8P IntelligenceQueue, доктрина «отказ LLM = пауза времени». Границы: оффскрин-NPC не порождают диалоговых LLM-вызовов (бюджет не растёт), события оффскрина пишутся в EventMemory/EventLog честно (свидетели-мигранты приносят их в сцену — уже работает: мигрантские events). Исполнение: этапом до Вехи-7 (вердикт), по правилам одной работы за раз (§0.2); гейт приёмки — «NPC вне сцены порождает события и сохраняет последствия» (SUPERBOX-критерий аудита): проба с NPC в двух локациях — оффскрин-NPC живёт (двигается, запоминает, событие оффскрина переносится свидетелем в сцену). Откат: revert до SKIP-ветки (флаг LOD_OFFSCREEN_V0 по прецеденту COGNITION_V0).

ADR-470 [STANDARD] **AMBIENT-SIMS-SEAL: детерминированные реплики запечатаны — живая речь NPC→NPC только через LLM-канал** (2026-12-30; вердикт Мастера: «НПС ведут диалоги без LLM в облачках ("Монахиня убежала с наёмником") — детерминированные реплики из файла как фоновый шум — больше не нужно; слой оставить как сборник шуток/учебный материал; доступ к файлу перекрыть, входы в файл для игры обрубить; в тестах пометить что это специально; потом посмотреть как часть LLM создаёт реальные диалоги в облачках»)
Суть: обнаружен КОРЕНЬ canned-шума — **LLM-канал NPC→NPC никогда не работал**: интенты requires_llm=True (talk/offer_job/call_for_help — живая речь по профилям intent_profiles) БЕЗ proposition классифицировались в ambient (S216: «prop нет → ambient») и исполнялись Sims-фразами (`execution/npc_conversation.py`, KernelRNG-выбор из заготовленных списков) — DialogueExecutor для них не звался вовсе. «Фоновый шум» в облачках = подмена живой речи заготовками. Решение (исполнено, коммит bb158a9f): (1) классификация task_scheduler — `requires_llm` интенты ВСЕГДА canonical (реальный LLM-диалог в облачках); (2) ambient-канал ЗАПЕЧАТАН двухточечным гейтом (submit-классификация + route) флагом `AMBIENT_SIMS_INGAME` (domain/constants; env unset → ЗАПЕЧАТАНО; «1» — только тесты канала); дедуп-ключ при дропе честно сброшен (S262-контракт); (3) файл фраз остаётся КАК СБОРНИК/учебный материал для будущих НПС-моделей — шапка-след «ЗАПЕЧАТО СПЕЦИАЛЬНО» в npc_conversation.py (не мусор, не удаляем); (4) стражи: `test_ambient_sims_seal` 2 (sealed+flag-open, поведенческие, без reload-трюков) + 6 канальных тестов переведены на прямую enqueue-подачу (истинный путь канала). Открытие в игре — отдельный вердикт Мастера после проверки LLM-канала (следующий шаг вердикта: «посмотреть как часть LLM создаёт реальные диалоги, которые прямо диалоги в облачках»). Откат: env AMBIENT_SIMS_INGAME=1 (слою ничего не сломано — гейты только на входе).
ADR-471 [STANDARD] **Вертикальная кинематика транзита: физика прыжка/падения как единый контракт (BUILD_MAP Ф4, Шаг 1.4 ТЗ Ветви 1)** (2027-01-03; исполнение по ТЗ, калибровки — вердикты Мастера)
Суть: вертикаль перестаёт быть декоративной дугой — вводится единая физика вертикали в `domain/traversal_schema.py`: `jump_initial_speed` (vz0 = 4·arc/T — пик дуги на середине сегмента, совместим с closed-form рендера), `jump_z_at` (аналитическое решение z'' = −g: z = vz0·t − g·t²/2; при g_eff = 8·arc/T² тождественно параболе — численного дрейфа нет, DET-1), `jump_impact_speed` (|vz(T)| для порога травмы). Ядро переходов (`traversal_transition_kernel._evaluate_jump`): подъём с vertical_delta > max_jump_height — отказ DELTA_TOO_HIGH (спуск свободен — падение, не прыжок). Контракт транзита: опциональные ключи `vertical_velocity`/`gravity`/`landing_planned` (TRAVERSAL_REQUIRED_KEYS не расширен; legacy-транзиты валидны; валидатор проверяет типы при наличии). Событие LANDING (event_types; причина — завершение JUMP-транзита, издатель `phases/traversal.process_traversals`): payload несёт impact_speed и force = impact × LANDING_FORCE_PER_SPEED (К-9 мост скорости в силу боевого контура); потребитель — CombatSubscriber: impact ≥ LANDING_DAMAGE_SPEED_THRESHOLD → ImpactIntent (blunt, ноги) → штатная травма через resolve_physical_impact; мягкое приземление — не травма. Калибровочные кандидаты: TRAVERSAL_GRAVITY = 9.8, LANDING_DAMAGE_SPEED_THRESHOLD = 6.0, LANDING_FORCE_PER_SPEED = 10.0 — вердикт Мастера после замеров Шага 1.8. FALLING вне транзита (сброс с высоты) отложен честно: пол всех локаций z=0, 3D-геометрии пола в формате нет (аудит §5.2) — открывается картами платформ (Шаг 3.2 size.d уже доставляет высоту в Obstacle.height). Откат: revert коммита (поля опциональны, потребители изолированы).
