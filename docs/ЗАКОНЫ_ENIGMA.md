# ЗАКОНЫ ENIGMA

**Статус:** исполняемый закон (Архитектурный Устав + Causal Contract v3.0, объединены 2026-12-16).
**Нарушение любого пункта = архитектурный баг. Прочитать перед каждой сессией.**

**Нумерация.** `§ENIGMA-xxx` и §1–§20 — как в Уставе: на них ссылаются линтеры и код (например `# §15.2:`). §21–§33 — бывший Causal Contract; запреты Контракта сохранены с меткой `[К№]` (старый номер из §10 Контракта). Таблица соответствия старых номеров — в конце.
**Здесь только то, что верно всегда.** Как менять код — `ПРОТОКОЛ_РАБОТЫ.md`; инструменты — `СПРАВОЧНИК_ИНСТРУМЕНТОВ.md`; журнал редакций — `docs/ЗАКОНЫ_журнал.md`.

---

# ЧАСТЬ I — ПРИНЦИПЫ И ИНВАРИАНТЫ

## §ENIGMA-001: Приоритет причинной глубины
Реалистичность не является самостоятельным критерием. Основной критерий: увеличивает ли изменение количество **устойчивых причинных структур** мира — memory, trust, debt, attachment, reputation, belief, cultural_norm, collective_memory и иных механизмов, переносящих последствия во времени. Вторичный: увеличивает ли длину или число долгоживущих причинных цепочек между событием и его историческими последствиями.
ADR предпочтителен, если создаёт или усиливает причинные структуры, повышает их наблюдаемость и управляемость, удлиняет цепочки. Рост реалистичности сам по себе — недостаточное основание.

## §ENIGMA-002: Правило двух доменов
Новый фундаментальный примитив (универсальный тип данных, базовый интерфейс) вводится, только если есть доказательства (runtime-баги), что минимум **два независимых домена** страдают от одной онтологической проблемы. Введение «на будущее» запрещено. Порядок: локальное лекарство для доказанного бага → поиск второго домена → только после второго подтверждения — генерализация.

## Законы эпистемической и референциальной целостности
- **§ENIGMA-003 Эпистемическая проекция.** Отсутствие данных в рантайме = отсутствие валидной проекции в графе памяти агента, а не нейтральное значение мира. `UNKNOWN ≠ NEUTRAL(0.0)`.
- **§ENIGMA-004 Демпфирование и изоляция.** Неизвестность (Vacuum) — локальный разрыв вывода, не глобальное свойство мира. Запрещена конвертация Vacuum в глобальные аккумуляторы состояния (например `PerceptualKernel.uncertainty`); Vacuum обрабатывается как транзиентное inference pressure.
- **§ENIGMA-005 Референциальное замыкание.** `EventContext` — чистая проекция `Intent`. Никакая внешняя система (`shared_context`, эвристики оркестратора) не дополняет Intent после создания.
- **§ENIGMA-006 Полнота намерения.** Недоспецифицированный Intent (нет `target_id`) — это «Unresolved Reference»: сохраняется `target_reference` для контекстного вывода или уточнения, а не «нет цели».
- **§ENIGMA-S72 Релятивистское восприятие.** Движок производит только сырые сигналы; смысл возникает во взаимодействии личности (`drives_base` + `trauma_markers`) и сигнала.
  1. CFRM передаёт `threat_level` и `anomaly_score` как есть (0–1), без фиксированных множителей.
  2. Affective Pipeline считает `affective_load` с весами из `drives_base` (fear→threat, control→uncertainty, significance→anomaly), не из хардкода.
  3. DecisionHub модулирует `_context_relevance` через `drives_base`, не фиксированными семантическими весами.
  4. Vacuum (`uncertainty_delta`) не конвертируется в `stress_delta` (§ENIGMA-004).
  5. Запрещено назначать `dominant_emotion_hint` из движка: эмоция — только Affective Pipeline → `EmotionTransition`.
  6. Три порога эмоций (anxious/fearful/panic) персонализированы через `fear_drive` + `willpower`.
  7. Эмоция в действие конвертируется через `drives_base`: страх не всегда бегство (control-heavy → превентивная агрессия, significance-heavy → предупреждение, desire-heavy → поиск помощи). Эмоция — энергия, личность — направление разрядки.

## Фундаментальные инварианты симуляции (I–V)
- **I. Causal Provenance.** Любое изменение наблюдаемого состояния объяснимо конечной причинной цепью внутри модели.
- **II. Historical Constraint.** Будущее состояние не вычисляется независимо от релевантной истории.
- **III. Temporal Isolation.** Шаг симуляции вычисляется относительно неизменяемого прошлого; результат шага не меняет входы этого же шага.
- **IV. Semantic Validity.** Принимаемое состояние валидно не только по типу и структуре, но и по законам своего домена. `Schema validity ≠ Domain validity ≠ Causal validity`.
- **V. Epistemic Isolation.** Убеждения субъективны. `EpistemicRecord` хранит субъективное состояние, не факт; `confidence ≠ truth probability`; убеждения не мутируют World State напрямую.

## Единая онтология и уровни
Игрок и NPC подчиняются одной онтологии. Нет читов, телепатии, нарушений причинной цепи.
**Симметрия восприятия [абсолютна]:** игроку нельзя передать то, что NPC не мог бы получить через `PerceptualKernel`; обе стороны получают одно и то же через разные `ProjectionPolicy`, привилегий нет. Единственное исключение — «слухи мира» на загрузочном экране (§20.4 п.5).

| Уровень | Что | Содержимое |
|---|---|---|
| L0 PERCEPTION | мир → восприятие | `PerceptualKernel`, `drives_runtime` |
| L1 CHRONICLE | append-only факты (SQLite) | `L1Chronicle`, `TraitDriftEvent` |
| L2(.5) IDENTITY | кристаллизованные убеждения | `CrystallizedBelief`, `EpistemicRecord` |
| L3 DRIVES | эфемерные драйвы (1 тик) | `EffectiveDrives` |
| L4 BEHAVIOR | решения | `DecisionHub` |

---

# ЧАСТЬ II — СТРУКТУРА СИСТЕМЫ

## §1. Иерархия слоёв (кто кого знает)
```
frontend/                 ← НЕ ЗНАЕТ backend/app/ вообще
    ↓ HTTP + DTO
backend/app/
    ├── domain/           ← Не знает ни о ком. Чистые dataclass.
    ├── models/           ← Знает domain/. Не знает services/.
    ├── services/         ← Знает models/ и domain/. Не знает frontend/.
    │   ├── events/       ← Шина. Все события = EventDTO.
    │   ├── memory/       ← Только MemoryManager пишет в память.
    │   ├── npc/          ← DecisionHub читает state, создаёт CommunicationIntent.
    │   │   └── identity/ ← L1 Chronicle (append-only), DriveResolver (pure projection).
    │   ├── verbalization/← Читает CommunicationIntent, строит промпт.
    │   ├── llm/          ← Получает промпт, возвращает текст.
    │   └── ...
    └── api/              ← Знает services/. Принимает DTO, выдаёт DTO.
diagnostics/              ← НЕ ЗНАЕТ о рантайме симуляции. Читает stdout, git, файлы. Пишет в reports/.
    └── reports/          ← LLM-oriented Markdown (LAST_SESSION.md). Не импортируется в игру.
```
- **1.1** `frontend/` не импортирует `backend/app/` ни под каким предлогом (даже `constants`, даже `typing`).
- **1.2** `domain/` не импортирует `models/`, `services/`, `api/` (иначе циклическая зависимость).
- **1.3** `services/` общаются через `EventBus` или явные DTO; прямых вызовов `service_a.foo()` из `service_b` без DTO нет.

## §2. Протоколы данных
### 2.1 EventDTO — паспорт события
Все события = `EventDTO`. Никаких `List[dict]`, `**kwargs`, `Any`.
```python
@dataclass(frozen=True)
class EventDTO:
    id: UUID
    type: str                    # EventType.value
    source: str                  # player_name | npc_id
    timestamp: float
    payload: dict
    visibility: Literal["public", "private", "whisper"]
    radius: float
    persistence_level: Literal["working", "session", "campaign"]
```
- **2.1.1** `EventBus.publish()` принимает только `EventDTO` (иначе `TypeError`).
- **2.1.2** `WorldTickEngine` не возвращает `List[dict]`: создаёт `List[EventDTO]` и публикует каждый через `EventBus`.

### 2.2 CommunicationIntent — решение NPC
Создаётся `DecisionHub` ПОСЛЕ `TopicExtractor`; пустой `topic` недопустим.
```python
@dataclass(frozen=True)
class CommunicationIntent:
    speaker: str
    audience: str
    topic: str                   # из TopicExtractor, не пустой
    intent_type: str
    emotional_state: str
    exposure_level: ExposureLevel
```
- **2.2.1** `topic` заполняется на фазе Pre-Decision (до DecisionHub). Verbalization тему не придумывает.
- **2.2.2** `exposure_level.semantic` определяет, кто услышит реплику; `physical_radius` — потолок, не правило.

### 2.3 DTO границы
| Граница | Вход | Выход |
|---|---|---|
| Frontend → Backend | `IntentDTO` | — |
| Backend → Frontend | — | `WorldSnapshotDTO` |
| Decision → Event | `CommunicationIntent` | `EventDTO` (через IntentEventAdapter) |
| Event → Memory | `EventDTO` | обновлённый `NPCState` |

- **2.3.1** На границе слоёв только DTO; `NPCState`, `EventMemory` границу не пересекают.

## §3. Фазовая модель (Tick Orchestrator)
Один тик = строгая последовательность; свободных вызовов вне фаз нет. Единый pipeline для idle и player (`_run_core_phases()`, ADR-TZ08-2); ветвление `if dm_ctx` запрещено. Ядро не знает `player`/`dm_ctx`, только `InterventionEvent` (ADR-TZ08-1).

```
ФАЗА 0: Simulation (LifeEngine)
    LifeEngine.tick() → SceneChange (cognitive) + MovementIntent (schedule/need/random)
    → apply_with_shadow_observation() (Dual Rail, ADR-O-201)
    → _process_traversals() (STL Phase 1, boundary resolution)
    → _process_continuous_motion() (ETKE-IK, DriveVector → velocity)

ФАЗА 0.5: Time-Driven Decay (ВСЕГДА, время не останавливается; ADR-002)
    idle_handlers → DynamicAffordanceField (purge + decay)
    → Affective Decay, Perceptual Decay
    → TraversalExecutionSystem.advance() (projection TraversalState → local_position)
    → _advance_idle_time() (game_time_seconds += GAME_TICK_INTERVAL_SECONDS)

ФАЗА 0.6: Sleep Lifecycle (ADR-O-353)
    SleepLifecycleService.tick() → накопление arousal → обновление CouplingProfile
    → DreamSignal (если SLEEPING/REM) → SceneChange (sleep_end, dream_residue)

ФАЗА 1: Input Merge (NPIC Normalize → Intervention Routing → WillpowerGate)
    InterventionEvent → _process_player_dm_action() / _process_player_action()
    → DirectiveInterpretationSubscriber (с инъекцией all_npcs_raw)
    → WillpowerGate (ОДИН раз за цикл, ADR-036)
    → delta_buffer (IdentityPayload, EmotionPayload)

ФАЗА 2: EventBus (первичная волна — spatial events)
    SpatialEventDetector (old vs new positions) → NPC_MOVED, NPC_PROXIMITY_CLOSE/LEAVE
    Early exit, если нет изменений позиций.

ФАЗА 3: Memory Phase
    MemoryManager.apply() для затронутых NPC. Early exit, если нет phase_2_events.

ФАЗА 4: Pre-Decision
    TopicExtractor читает STM + phase_2_events → topic каждого NPC.
    Fallback «наблюдение» (никогда не пустой).

ФАЗА 5: Decision (Unified Execution Kernel, ADR-TZ09-1)
    TickState (immutable snapshot) → NpcTickPipeline.run() (pure reducer)
    → TickMutation (npc_deltas, communication_intents, movement_intents, l1_drift_events, memory_events)
    → apply (orchestrator): build_npc_contexts, process_movement_intents
    Pure function: параметр svc убит (ADR-TZ10-1), I/O мутации отложены.
    ЗАПРЕТ: передавать сырые дельты давления текущего тика; хаб работает на консолидированном восприятии прошлого тика.

ФАЗА 6: Post-Decision (IntentEventAdapter + Windup Write Gate)
    CommunicationIntent → IntentEventAdapter → EventDTO → EventBus
    ATTACK → ActionWindup (held_intent_id, 2 тика подготовки, ADR-O-310)
    DIALOGUE → QueuedTask → scene_state["pending_tasks"] (ADR-O-313)

ФАЗА 7: Windup Resolution (Execution Gate)
    windup_registry → завершённые windups → release held intent
    → Stale Intent Validation (актор жив? цель жива? в сцене?)
    → EventDTO publish или INTERRUPTED

ФАЗА 8: Layered Reduction (ADR-016, ADR-027)
    drain_events → handle (детерминированный порядок):
    perception → reaction → social → combat → homeostasis
    → Phase8Result → delta_buffer
    → StateApplicator.apply_batch() (единый мутатор)
    → L5 Post-Commit Validation (sum(drives)==1.0, bounds, NaN; ADR-O-207)
    Прямая мутация состояния ЗАПРЕЩЕНА.

ФАЗА 9: Integration (CFRM + WorldSnapshot + Epistemic)
    LocalCausalSolver: FieldDisturbance → ProjectionPolicy → PhenomenologicalState → PsychologicalPressure.
    Обновление PerceptualKernel (PerceptionPayload).
    BeliefCrystallizationEngine (L2.5, только при phase_2_events).
    ClaimEventSubscriber (слушает COMMUNICATION_CLAIM, обновляет EpistemicStore).
    WorldSnapshotBuilder → WorldSnapshotDTO + AvatarStateDTO.

ФАЗА 9.1: Affective Pipeline
    integrate_affective_pressure() (единый владелец Active Inference + Hysteresis)
    → Tuple[new_load, new_memory] → EmotionTransition (если load > threshold)

ФАЗА 10: Persistence (Atomic Commit)
    SceneStateManager.commit_tick_result() → SQLitePersistenceAdapter.atomic_commit()
    → INSERT OR REPLACE (State перезаписан)
    L1Chronicle → SQLite (append-only); EpistemicStore → SQLite (per-agent, round-trip)
    DRFBus → drain()

ФАЗА 10+: Player Perception (отдельный шаг в game_loop, НЕ в ядре; ADR-TZ08-8)
    PerceptionProjector → PhenomenologyProjectionService (PerceptionEvent)
    → PerceptualAttentionService (фильтр по бюджету)
    → PlayerPerceptionDTO (peripheral_cues, manifestations, active_perceptions)
    → WorldSnapshotDTO.player_perception
```
- **3.1** `DecisionHub` работает на фазе 5, не на 3; читает СВЕЖИЙ state после MemoryPhase. Лаг в 1 тик = баг (Stale Cognition, ADR-059 — известный долг).
- **3.2** `TopicExtractor` работает на фазе 4, не в verbalization; `CommunicationIntent.topic` не пуст.
- **3.3** `IntentEventAdapter` — единственная точка превращения решения в событие. `_INTENT_EVENT_MAP` — детерминированный мост (ADR-O-349): сырые строки для `event_type`, новые `CommunicationIntent` без маппинга и fallback `unknown`/`npc_spoke` запрещены.
- **3.4** `WorldSnapshotBuilder` читает только финальное состояние, не лезет в случайные сервисы.
- **3.5** Player Perception — шаг ПОСЛЕ фазы 10 в `game_loop`.

## §4. Память
**Иерархия:**
```
STM (DialogueSession)   ← RAM, per-NPC, 5 реплик
    ↓ при завершении диалога
L2 (narrative_cache)    ← RAM, per-NPC, Tuple[EventMemory]
    ↓ при promote (importance > threshold)
Campaign (YAML/SQLite)  ← долгосрочная, per-NPC
    ↓ при сжатии
Abstract / Trait        ← identity, черты
```
- **4.1.1** `WorkingMemory` — per-NPC, не per-campaign (общий буфер уничтожает индивидуальность).
- **4.1.2** Пишет в память только `MemoryManager` (не `game_loop`, не `processor`).
- **4.1.3** `MemoryPromotionEngine` — отдельный процесс, не метод `LayeredMemory`; переносит session → campaign по правилам.
- **4.2.1** SQLite = runtime truth, atomic commit: всё или ничего.
- **4.2.2** YAML — снимок/экспорт для человека (дамп из SQLite), `MemoryProcessor` его напрямую не пишет.
- **4.2.3** Нет транзакции = нет сохранения (три отдельных JSON = баг рассинхронизации).
- Вес и скорость забывания памяти — §30.

## §5. EventBus
- **5.1** `EventBus.publish()` — единственная точка входа событий; обработчики напрямую не вызываются.
- **5.2** Подписка явная: `event_bus.subscribe(EventType.NPC_SPOKE, memory_manager.handle)`.
- **5.3** Шина синхронна: `publish()` вызывает обработчики немедленно; фоновых очередей без явного `enqueue_for_tick` нет.

## §6. Frontend / Backend
- **6.1** Frontend работает только с DTO, не знает `NPCState`, `EventMemory`, `DecisionHub`.
- **6.2** `api_client.py` — единственный канал; импортов `app.services` во frontend нет.
- **6.3** `WorldSnapshotDTO` содержит только то, что видит frontend (позиции, видимые NPC, текст событий, доступные действия); не содержит `trust`, `fear`, `secret_events`.

## §7. Сквозные запреты
| № | Запрет | Последствие |
|---|---|---|
| 7.1 | Frontend импортирует `app/` | разрушение границы |
| 7.2 | Пустой `topic` в `CommunicationIntent` | LLM плывёт по ассоциациям |
| 7.3 | Обход `EventBus` прямым вызовом | двойной путь данных, race |
| 7.4 | Обход `MemoryManager` прямой записью | дубли, рассинхрон слоёв |
| 7.5 | `LayeredMemory` без `promote` | память = лог, NPC забывают всё |
| 7.6 | `save_scene` + `save_npcs` без транзакции | разорванная реальность при краше |
| 7.7 | `DecisionHub` до `MemoryProcessor` | решение на устаревшем state |
| 7.8 | `WorldTick` возвращает `List[dict]` | события-сироты |
| 7.9 | `ResonanceEngine` / `ContradictionResolver` без lifecycle hooks | мёртвый код |
| 7.10 | YAML как runtime truth | race, нет транзакций |
| 7.11 | `CausalObserver` мутирует state | недетерминизм (§33) |
| 7.12 | Удаление событий из `L1Chronicle` | append-only (ADR-O-208) |
| 7.13 | Кэширование `EffectiveDrives` (L3-P1) | рассинхрон с L1 (ADR-O-208) |
| 7.14 | Коммит состояния с NaN, `sum!=1.0`, bounds violation | краш через `OntologyViolationError` (ADR-O-207) |
| 7.15 | Desire в `RiskPerceptionProfile` | риск ≠ готовность рисковать (ADR-O-146) |
| 7.16 | Viability veto постгенерационной фильтрацией | ROUTINE уже мутирует state (ADR-O-137) |
| 7.17 | Wall-clock в simulation layer | недетерминизм, BUG-002 (§15) |
| 7.18 | Прямая запись в `state.hp` мимо `body_state["current_hp"]` | HP Double Truth |
| 7.19 | `DecisionHub()` без `rng`; `random.*` в kernel layer; `KernelRNG` без `salt` | нарушение детерминизма (ADR-O-301) |
| 7.20 | LLM или блокирующий I/O в `TickOrchestrator` / `DecisionHub` | блокировка pipeline (ADR-O-313) [К46] |
| 7.21 | Собственный спавн/kill llama-server мимо единого механизма (§19) | взаимное разрушение тестов |
| 7.22 | Kill процессов по имени или порту (`taskkill /IM llama-server.exe`, `Stop-Process -Name llama-server`) | убийство чужих серверов и backend игры |

Запреты по доменам — в разделах §21–§33.

## §8. Добавление нового модуля
1. Определить слой (domain / models / services / api). 2. Проверить законы §1–§7. 3. Определить DTO входа и выхода. 4. Определить фазу в Tick Orchestrator. 5. Явно подписать на EventBus. 6. Зафиксировать здесь, если меняет архитектуру.

## §9. Редакция этого документа
Изменение любого пункта требует: (1) обоснования — какой баг лечит; (2) проверки на нарушение других пунктов; (3) обновления зависимых диаграмм; (4) записи в `docs/ЗАКОНЫ_журнал.md`.

## §10. Визуальная доктрина: импрессионизм и двойная истина
- **SurfaceLogic** (NumPy `.npy`) — честная физика (шум, трение, коллизия), процедурно из `TileDTO`. **SurfaceVisual** (PNG) — намеренная ложь (стиль, свет, грязь), стиль Disco Elysium.
- **Pseudo-Albedo:** контраст 0.45–0.6; насыщенность −20% от нейтрали; Micro AO 5–10% (след кисти, не свет).
- Свет = маска внимания: никакого real-time освещения, только аддитивные радиальные градиенты (`BLEND_ADD`).
- **LUT** — глобальный Color Grading, психология локации; минимум 3 профиля: Таверна (тепло), Улица (нейтрально), Подземелье (холод/зелень).
- **Dithering:** Bayer 8×8 после LUT, до UI (квантование градиента, не шум).
- **Порядок рендера:** База → Персонажи → LUT → Локальный свет → Dithering.

## §11. Архитектурное принуждение
- **11.1** Устав определяет онтологию, контракты — разрешения, врата — физическую возможность. Нарушение любого слоя = остановка разработки.
- **11.1.1 Anti-Race Condition.** Номера сессий `S##` — при завершении работы (запись в `MUTATIONS.md`), `max+1`. Номер ADR — `max+1` после чтения индекса `docs/ADR (Architecture Decision Records).md`; не по времени и не по ID сессии. Обнаружен дубль — переименовать свой ADR/сессию и обновить все ссылки в коде.
- **11.2** Изменение доменов `fear, trust, pain, will, memory, intent` и новые DTO/фазы требуют ADR-контракта до кодинга (`ПРОТОКОЛ_РАБОТЫ.md` §10).
- **11.3** Слияние без прохождения архитектурных гейтов (там же) запрещено; скрытые связи (Hidden Coupling) переводятся в поисково-наблюдаемые.
- **11.4** Каждое архитектурное изменение сопровождается записью в атлас ADR и файлом `docs/audits/ADR-0XX_IMPACT.md` (downstream, rollback, sandbox-тесты). Архитектурная амнезия недопустима.

## §12. Закон сериализационной целостности (Round-Trip Integrity)
Сериализационные адаптеры (`from_legacy`/`write_to_legacy`, `from_dict`/`to_dict`, `model_validate`/`model_dump`) — единственная граница между хранилищем и живым объектом. Разрыв границы = молчаливая потеря данных (DOUBLE TRUTH).
- **§12.1 Ключи — константы.** Все ключи в адаптерах — модульные константы (`_KEY_NPC_ID = "npc_id"`). Inline-строки запрещены; исключение — чтение legacy-алиасов с явным fallback.
- **§12.2 Write-All-Read-All.** `write_to_legacy` пишет каждое поле, которое читает `from_legacy`. Проверка: `from_legacy(d) → write_to_legacy(obj, d) → from_legacy(d)` — ключевые поля совпадают.
- **§12.3 Тест через `from_legacy`.** Объект в тесте адаптера создаётся только через `from_legacy(real_dict)`, особый — `dataclasses.replace()` после. Прямой конструктор — тест предположений LLM, а не потока данных.
- **§12.4 Real Data First.** Первый тест адаптера строится на реальных рантайм-ключах (`all_npcs_raw`), увиденных диагностикой, а не предполагаемых.
- **§12.5 Реестр адаптеров.** Адаптер без записи в реестре = нарушение.

| Адаптер | Файл | Round-trip тест |
|---|---|---|
| NPCState | `npc_state.py` | `test_npc_state_r6` |
| NPCPersonality | `npc_state.py` | `test_personality_rigidity` (round-trip S86 в репо отсутствует — doc drift; psyche-поля W-IR/S213) |
| PerceptualKernel | `npc_state.py` | `_pk_from_dict` |
| BodyState | `npc_state.py` | `test_npc_state_r6` |
| AffectiveLoad | `npc_state.py` | `test_npc_state_r6` |
| L1Chronicle | `l1_chronicle.py` | `test_event_memory` |
| Desire / ProvenanceEntry | `desire.py` | `test_living_activity_domain.py` |
| ActivityState / ActivityStep | `activity.py` | `test_living_activity_domain.py` |

## §13. Закон познавательного обоснования (Epistemic Grounding)
Применяется ко ВСЕМ доменам без исключения (бой, перемещение, физиология, сериализация, эмоции, воля, память, пространство). Знание первично, код вторичен.
- **§13.1 Нельзя предполагать структуру.** Изменение dataclass/pydantic-модели, адаптера, persistence, payload, DTO или функции, читающей/пишущей структуру, — только после получения структуры (археология, print-диагностика). Угаданные поля (`NPCState(will_state=None, ...)`) запрещены.
- **§13.2 Read Before Write.** Перед изменением найти: определение класса, сигнатуру, владельца, все точки чтения и записи. Минимум: `Definition (файл:строка) / Readers / Writers / Owner`. Без этого фикс запрещён.
- **§13.3 Owner Discovery First.** Сначала определить единственного владельца истины поля; не найден — STOP, ARCHAEOLOGY REQUIRED. Несколько писателей в одно поле = DOUBLE TRUTH.
- **§13.4 Фабрика вместо конструктора.** Если есть `from_legacy / from_dict / load_state / factory / builder / model_validate`, объект создаётся ими, не вручную. Фабрики нет — сначала написать фабрику. Конструктор даёт «объект мечты», фабрика — «объект реальности».
- **§13.5 Иерархия истины.** Runtime Data → Code → ADR → Documentation → Assumptions (низший, запрещён как основание). Документация расходится с кодом — прав код; код с данными — правы данные; ADR противоречит рантайму — устарел ADR.
- **§13.6 Археологический цикл.** `Hypothesis → Archaeology → Ownership Map → Causal Map → Fix (минимальный) → Validation`. Путь `Hypothesis → Fix` запрещён. Процедура — `ПРОТОКОЛ_РАБОТЫ.md` §4.

## §14. Закон единого времени (Singular Time)
Существует единственное время — `game_time_seconds`, производимое Tick layer. Остальные «времена» — его детерминированные проекции или длительности.
- **§14.1** `game_time_seconds` в `TickContext` — единственный авторитет. Проекции: `Δ game_time` для кинематики (`ETKE_IK_DT`), `tick_id` для решений. Длительности: `render_dt` (UI), `LLM_latency` (voice layer) — не складываются с `game_time_seconds`.
- **§14.2** Запрещены локальные источники времени (clocks, accumulators) в подсистемах, которые симулируют «своё» время или догоняют ядро.
- **§14.3** Ощущение времени NPC не источник истины: кристаллизуется через `L1Chronicle` как последовательность событий.
- **§14.4 Владелец времени.** `TickOrchestrator` — единственный владелец `game_time_seconds` и `tick` (ADR-O-344). `GameLoop` время не меняет; оркестратор не продвигает время циклом по сценам; один коммит в `execute()`. [К30] Время не зависит от игрока: `tick += 1` внутри `player.action()` запрещено, `game_time_seconds += GAME_TICK_INTERVAL_SECONDS` — в Фазе 0.5 всегда.
- **§14.5 Нет ретросимуляции.** [К25, К34] Цикл `LifeEngine.tick()` по пропущенным тикам (`TICK_CATCHUP`) запрещён; только `reconcile_state(elapsed_seconds)` (ADR-047).
- **§14.6 Время — не магия.** [К32] Числа `dt` (`0.1`, `5.0`) — только константы `ETKE_IK_SUBSTEP_DT` / `GAME_TICK_INTERVAL_SECONDS`. [К36] Время как свойство сущности: `birth_tick` (int, индекс хроники) для L1Chronicle, `birth_time` (float, `game_time_seconds`) для возраста; смешивать нельзя.
- **§14.7** [К33] `location_id` как `campaign_id` в `_TickContext` запрещён (ADR-089).

## §15. Закон изоляции реального времени (Wall-Clock Isolation)
Симуляция изолирована от реального времени: `datetime.now()`, `time.time()`, `time.monotonic()` создают недетерминированные временные оси (BUG-002).
- **§15.1** Запрещено внутри `TickOrchestrator`, `LifeEngine`, `DecisionHub`, `MemoryManager`, `AffectiveIntegrator`, `SpatialService`, `MovementEngine`, `PerceptionEngine`, `VerbalizationContext`, `TemporalEngine` (кроме метаданных `_save_tick`).
- **§15.2 Допустимо только в инфраструктуре:** (1) logging/telemetry (не читается симуляцией); (2) persistence metadata `updated_at`/`created_at` (не влияют на state); (3) infrastructure: cache TTL, LLM latency, VRAM monitor, heartbeat; (4) sandbox/test: `drift_laboratory`, benchmarks; (5) REAL_TIME_BRIDGE: `scene_init.py` (одноразовый мост при загрузке, ADR-047). Исключение помечается комментарием `# §15.2:`.
- **§15.3** «Debug»-использование wall-clock в симуляции — не исключение: оно становится прод-путём при первой ошибке конфигурации. Debug-инструменты живут в `backend/tests/sandbox/` или `diagnostics/`.

## §16. Закон не-мутации убеждений
Убеждения — линзы (модификаторы весов), а не гены (скаляры). Иначе L2.5 станет скрытым двигателем дрейфа личности.
- **§16.1** `CrystallizedBelief` МОЖЕТ: модифицировать `DecisionContext` (веса utility), `MemoryManager` (пороги salience), `InterpretationLayer`. НЕ МОЖЕТ: прямо или косвенно мутировать `drives_runtime` (L0), менять `body_state` и базовые черты `psyche`, быть источником `TraitDriftEvent`.
- **§16.2** `CalibrationEngine` (ADR-O-211) исключён из графа мутаций: не возвращает `drives_updates` для `StateApplicator`; L3 строго эфемерна (L3-P1).

## §17. Закон эпистемологической ортогональности
Мир (Reality) и знание наблюдателя о нём (Epistemology) — две ортогональные оси. Любой потребитель (UI, DM, CDS, Replay) — downstream-слушатель и не читает Reality напрямую.
- **§17.1 Пять инвариантов:** (1) невозрастание истины: слой эпистемологии может терять или преобразовывать информацию, не увеличивать; (2) запрет каузального возврата: `Inference` и `Hypothesis` не меняют `Reality`; (3) изоляция потребителей: только `ObservedFact`/`PerceivedSignal`; (4) `ObservationRelation` — отдельный DTO отношения (observer × target + environment), без `npc_id`, `faction`, `mood`; (5) `ManifestationState` — единственный мост между внутренним состоянием мира и наблюдаемой физикой, после построения immutable.
- **§17.2 Атомарность фактов.** `FactExtractor` извлекает только атомарное (`hand_position`, `weapon_visible`, `distance`); составное (`hand_on_weapon`) вычисляется в слое `Inference`.

## §18. Закон единой эпистемической власти
Представлений знания может быть много, источник истины о том, что агент считает, — один. `EpistemicStore` (per-agent) — единственный belief substrate для всех агентов (NPC и player). Доменные системы (секреты, квесты, шантаж, расследования, social fabric) читают состояние через проекции (resolver → context → domain mapping) и не хранят свои копии убеждений. Нарушение = DOUBLE TRUTH эпистемического уровня (класс S206).
DEBT-E1 (пост-slice): понизить `PlayerBeliefModel` из authority в projection (6 шагов: read-only → `SecretKnowledgeResolver` → перенос BLACKMAIL → перенос ACCUSE → перевод consumers → удаление писателей).

## §19. Закон единого владения LLM-runtime
Потребителей llama-server много (игра, backend, pytest, IPT, harness), владелец жизненного цикла один. Тест — клиент: запрашивает доступность через единый механизм, регистрируется (`label`), освобождает (`release`); не порождает процесс, не убивает, не владеет портом. (Исследование унификации: этапы 0–6 исполнены, журналы — `docs/audits/LLM_RUNTIME_ЭТАП*_IMPACT.md`; исходный PROPOSAL удалён после исполнения — ЗАВЕЩАНИЕ:831.)
- **§19.1 Запрещено** (развёртывает §7.21–7.22): (1) собственный `Popen`/`subprocess` llama-server в тесте, сценарии, скрипте; (2) kill по имени или порту; (3) `atexit`-kill сервера, которым пользуются другие (клиент делает только `release_lease()`); (4) вторая конфигурация модели/порта — порт и модель только из `app.core.config.settings`, хардкоды `8181`/`8080` и `data/runtime_ports` в новых файлах запрещены; (5) копирование IPT-шапки (`tools/llm_server_manager.py` + atexit) как способа получить LLM.
- **§19.2 Канонический путь.** По умолчанию тест LLM-сервер не поднимает — моки `backend/tests/conftest.py` (`mock_model_router`, `initialized_model_pool`). Нужен живой — единый механизм: фикстура `llm_runtime` / `ensure_llm(label="pytest:<nodeid>")`; унификация LLM-runtime завершена (этап 6: SSOT-порт из `app.core.config.settings`, PROPOSAL удалён — ЗАВЕЩАНИЕ:831, :868). Клиент именуется, тест помечается маркером `llm_live`. Kill/рестарт как часть сценария (доктрина D61) — только через API владельца (`/restart` брокера). Операционный протокол — `ПРОТОКОЛ_РАБОТЫ.md` §11.
- **§19.3** Конкурирующий механизм управления LLM-runtime и вторая конфигурация модели запрещены (одна власть — много клиентов; DOUBLE TRUTH инфраструктуры, класс S206).

## §20. Закон тотальной симуляции
- **§20.1 Непрерывное существование (No Despawn).** Despawn и точечные материализации сущностей запрещены; симулируются все — всегда. Деградация допустима только по частоте тика: дальние сущности группируются в чанки и тикаются реже, но не исчезают и не возникают из пустоты. Рендер — только видимое (SurfaceLogic считает всех).
- **§20.2 Привязка говорящего (Speaker Binding).** `speaker_id` привязывается к реплике/событию механически, кодом и контрактом; надежда на угадывание говорящего LLM по промпту запрещена.
- **§20.4 Тиры детализации.** Мир един, время единое (§14); тиры различаются детализацией и частотой расчёта, не скоростью времени и не существованием сущностей.
  - **T0 — чанк игрока:** полная симуляция и вызовы LLM.
  - **T1 — соседние и ближайшие чанки:** полная симуляция без вызова LLM. Речевые и прочие события фиксируются структурно (кто, кому, о чём, где, когда, кто видел, `event_id`); отсутствие текста событие не отменяет.
  - **T2 — дальние чанки:** упрощённая симуляция (пониженная частота, без бытовых подробностей).
  - **T3 — другие города и страны:** только общие событийные процессы и старение.
  1. **LLM только оформляет.** На экране загрузки (переход между чанками, сон игрока) LLM по порядку важности событий получает структуру события и возвращает текст. Новые лица, факты и связи запрещены (§25). Текст хранится как оформление события (привязка к `event_id`, время — время события, не время записи) и **никогда не служит входом для решений NPC** (иначе реплей недетерминирован).
  2. **Нет LLM — нет блокировки.** Подставляется детерминированный шаблонный текст, помеченный как шаблонный; загрузка не ждёт LLM дольше лимита.
  3. **Переходы между тирами детерминированы и симметричны** (гистерезис на границе чанка). Состояние при повышении тира восстанавливается из расписаний и сохранённого состояния (`reconcile_state`, §14.5), а не создаётся из пустоты.
  4. Тир определяется границей чанка, а не расстоянием в координатах.
  5. **Слухи мира на загрузочном экране (non-diegetic).** Допустим показ реплик из других чанков облачками, без указания говорящего. Только публичные реплики (`exposure` public); секретное, приватное и чужие намерения не показываются. Это осознанное исключение из симметрии восприятия, ограниченное слухами; показ реплик не заменяет явный сигнал недоступности LLM (D61), а шаблонные тексты визуально отличаются от LLM-текстов.
- **§20.3 Тик-дисциплина масштабирования времени.** Множители времени (x12 и любые другие) сжимают гонки между шедулером и обработчиками переходов; любое ускорение сопровождается проверкой стыков фаз (гипотеза подтверждается замером).

---

# ЧАСТЬ III — ДОМЕННЫЕ ЗАКОНЫ (бывший Causal Contract)

## §21. Единые источники истины (SSOT)
### §21.1 Таблица владельцев
| Домен | Источник | Читается через | Запрещено |
|---|---|---|---|
| Пространство | `SpatialService` (собирается `SpatialFactory.build_for_campaign()`) | `SpatialService.get_node()` | чтение позиции из `scene_state["player_distances"]`; сборка `SpatialService.build_for_location()` в обход фабрики |
| Имена NPC | `scene_state["npc_positions"][npc_id].name` | `_npc_id_to_display()` + fuzzy matching | отсутствие `name` (слепота резолвера, INV-NPC-NAME) |
| Локация NPC | `npc_state.location_id` | любой читатель | чтение легаси-поля `location` |
| Траектория | `TraversalState` (`MovementEngine`; lifecycle — `SceneStateManager` через FSM `transition_traversal`) | `SpatialService` → `DecisionHub` → `MovementEngine` → `SceneStateManager` | телепорт без `TraversalState`; перезапись `status="MOVING"`; новый `TraversalState` для `cause="traversal_complete"` |
| Позиция игрока | `scene_state["npc_positions"]["player"]` | `SpatialQueryService` | `scene_state["player_spatial"]` (удалён, ADR-O-314); дубль позиций игрока |
| Давление на личность | `IntentPressureProfile` (`IntentPressureResolver`) | `WillpowerGate` → `AmplifiedPressureProfile` | хардкод давления; обход резолвера |
| Эмоции | `EmotionPayload` (`AffectiveIntegrator` после фазового перехода) | `StateApplicator` → `NPCState.emotion_tag` | генерация эмоций прямо из событий; обход аккумулятора |
| HP / физиология | `body_state["current_hp"]` | `NPCState.effective_hp` / `effective_max_hp` (fallback на deprecated `hp`) | запись в `state.hp` мимо `body_state` (ADR-HP-UNIFICATION) |
| Отношения NPC–NPC | `RelationshipStore` (0–100) | `DecisionHub` через `social_modifiers_map` | персистенция `relationship_cache` внутри `NPCState` |
| Каузальная случайность | `KernelRNG(tick, npc_id, salt)` (ADR-O-301) | `_TickContext.rng_factory` | `random.*` в kernel layer |
| Идентичность NPC | `L1Chronicle` (append-only, SQLite) | `PatternDetector` → `EvidenceOfPersistence` → `BeliefCrystallizationEngine` | удаление из хроники; чтение L1 напрямую движком убеждений |
| Пространственная согласованность | `SpatialCoherenceValidator` | `.validate()` | запуск движения при рассогласовании |
| Эпистемические убеждения | `EpistemicStore` (per-agent, SQLite) | `EpistemicContextResolver` → `epistemic_modifiers` → `DecisionHub` | глобальный store; DELETE; чтение store в `DecisionHub` |
| Социальное давление | `CausalFieldLayer` (Spatial Hash Grid) | `CFL.sample(pos)` → `S_env` | прямая интерференция метрик агентов; CFL как персистентное состояние |
| Режим сна | `CouplingProfile` (каждый тик) | `CouplingResolver` | скриптовые флаги `is_sleeping` |
| Судьба NPC | `FateTracker` (stability, threat, `_critical_ticks`) | `FateOutcome` (ALIVE, DEATH, ESCAPE, BROKEN) | ручные инъекции отношений в End-Screen |

### §21.2 Spatial Coherence Contract
Для каждого живого пространственно присутствующего агента цепочка `npc_positions[npc_id] → local_position → SpatialService.resolve_node() → current_node → SpatialService.graph → TraversalEngine` описывает одну физическую реальность.
- **SC-1** `local_position` не `(0.0, 0.0)`, если это не явно валидная координата локации. **SC-2** принадлежит текущей `location_id`. **SC-3** `current_node` существует в текущем `SpatialService`. **SC-4** `current_node` разрешим из `local_position` единым алгоритмом. **SC-5** `SpatialService` собран из авторитетной topology source. **SC-6** активное движение запрещено до прохождения валидации. **SC-7** persistence не авторитетна, если сохранённое пространственное состояние нарушает SC-1…SC-5. **SC-8** recovery из старого или повреждённого состояния детерминирован и наблюдаем.

## §22. Движение
### §22.1 Движение = результат, не команда
`SceneChange` — проекция свершившегося, не триггер. Цепочка: `Intent → IntentParametersDTO → IntentPressureResolver → WillpowerGate → DecisionHub (Ф5) → MovementEngine (Ф5, Movement Bridge) → SceneChange → SceneStateManager.apply_changes() (Ф8) → TraversalState (PENDING → MOVING → COMPLETED/CANCELLED) → WorldSnapshotBuilder (Ф9) → API → Frontend`.
### §22.2 TraversalState отделён от личности
Живёт в `scene_state["active_traversals"][npc_id]` (поля `status`, `source_node`, `target_node`, `path_waypoints`, `started_tick`, `duration_ticks`, `current_waypoint_idx`), не в `NPCState`. Lifecycle — только через `transition_traversal()` (ADR-TRAV-FSM). Прямая мутация `status = "COMPLETED"` и хардкод `current_waypoint_idx` в проекциях запрещены.
### §22.3 Запреты движения
[К1] прямая мутация позиции `npc["position"] = …`; [К2] чтение позиции из `player_spatial` (использовать `SpatialQueryService`); [К3] телепорт игрока в обход латентности — игрок подвержен мембранам как NPC; [К4] `scene_manager.apply_changes()` из подписчика событий (`SceneChange` — только адаптер для фронтенда); [К5] LOD0/LOD1: `local_target_xy` в `MacroMovementGoal` или `target_node_id` в `LocalSteeringGoal` (физики разделены, ADR-060); [К6] перезапись активного транзита `apply_changes` (ADR-130.1); [К7] новый транзит на `traversal_complete` — только snap `local_position` (ADR-130.2); [К8] boundary node как цель — это интерфейс между локациями (ADR-145); [К9] голый `process_intents()` из `npc_orchestration.py` — единственный владелец `TickOrchestrator` (ADR-066); [К10] повторная обработка `MovementIntent` с `processed=True` → `RuntimeError`.
### §22.4 Dual Rail Execution (ADR-O-201)
Legacy и Shadow работают параллельно: `SceneStateManager` (legacy) и `EventCompiler` (shadow); `EquivalenceValidator` сравнивает. Дрейф классифицируется A/B/C/D/E (косметический / проекционный / топологический / каузальный / онтологический).
### §22.5 Предусловия исполнения движения
Наличия `MovementIntent` недостаточно. До создания `TraversalState` подтверждены: (1) spatial state актора валиден; (2) `location_id` совпадает с зоной графа; (3) `local_position` не запрещённый sentinel; (4) позиция разрешается в узел топологии; (5) целевой узел существует; (6) и принадлежит допустимой зоне; (7) A*-граф скомпилирован из актуальной topology source; (8) нужные связи существуют; (9) динамические препятствия не блокируют маршрут; (10) `start_node == target_node` → `ALREADY_AT_TARGET`, не `A_STAR_FAILED`; (11) `find_path()` → `[start_node]` — успех с нулевой дистанцией; (12) `A_STAR_FAILED` означает только отсутствие маршрута, а не порчу позиции, отсутствие цели, разрыв графа, невалидную топологию, старт в цели, устаревшую persistence или ошибку компиляции препятствий.

## §23. Тело и физиология
- **§23.1 Тело — Gate of Perception (ADR-O-139).** `body_state` — фильтр восприятия, не пассивный контейнер HP: боль и шок проходят через `PerceptualKernel.somatic_urgency` до психики. Порядок директивы: `Body → Somatic Gate → Semantic Parsing → Legitimacy → Action`. Запрещено: fallback NPC dict без `body_state` (обязателен sentinel `BODY_STATE_DISABLED`); проверка `shock > 0.7` ПОСЛЕ семантического парсинга [К16]; `if not body_state: return []` без sentinel; прямая инъекция `pain`/`shock` в `psyche` (только через `somatic_urgency`).
- **§23.2 Три независимые оси (ADR-123).** Жизнь `evaluate_vital_state(body_state)` → `LifeStatus.ALIVE/DEAD`; сознание `is_conscious(body_state)` → bool; дееспособность `is_capable(body_state)` → bool. Смешивать оси в один enum — ошибка (возможно `ALIVE + UNCONSCIOUS + INCAPACITATED`).
- **§23.3 InjuryProcessor (ADR-123).** Мост Injury → Physiology: свойства ран, не строковые флаги. `bleeding_rate = structural_damage * zone_rate * damage_type_modifier`; чтение строковых флагов из `critical_effects` запрещено.
- **§23.4 Запреты.** [К39] `hp <= 0` как источник смерти — единственный владелец `evaluate_vital_state()`; `shock_impulse >= 0.95` как источник смерти (шок — сигнал, не процесс); `brain_integrity`, `heart_function`, `respiration` без причинного источника; `"dead"` в `body_state["statuses"]` (double truth с `life_status`). [К40] Death Lock: `if state.body_state:` (falsy dict) → `is not None`; decay для мёртвых запрещён; `DEAD → ALIVE` через физиологию запрещён (ADR-127). [К41] `shock_impulse` без decay (перманентный шок, ADR-109). [К42] чтение `pain`/`fatigue` без `/100.0` в потребителях с порогами 0–1 (MSOC, ADR-094). [К44] мёртвый игрок не действует (ADR-131). [К45] интенты и дельты для NPC с `life_status="DEAD"` — исключить до Фазы 1 (ADR-S93.1). `HP Double Truth` — §7.18.

## §24. Идентичность и драйвы
- **§24.1 Эфемерность L3 (ADR-O-208).** `EffectiveDrives = Projection(L0_Archetype, L1_Scars, Context)` вычисляется из L0 + L2.5 каждый тик (`DriveResolver.resolve_drives(L0, beliefs)`), рождается в начале тика, умирает в конце, не сериализуется и не кэшируется (L3-P1, §7.13). Запрещено: мутация `drives_runtime` (L0) минуя слой убеждений через `CalibrationEngine`; фоллбэк на `drives_base` в `InterpretationEngine`/`VerbalizationContext`; `npc_raw["drives"]` как источник правды (уничтожен).
- **§24.2 TIFL (ADR-TIFL-001).** Непрерывный дрейф `drives_base` по `prediction_error`: `drifts[drive] = prediction_error * LEARNING_RATE * plasticity`, `plasticity = max(0.1, 1.0 - rigidity)` (травмированные адаптируются медленнее); успех слегка снижает драйв (привыкание). Запрещены скалярная мутация личности и игнорирование `prediction_error` в `TickOrchestrator`.
- **§24.3 ISK (ADR-O-211).** Устойчивость личности — `run_perturbation_test` (микро-шум → `delta_g_norm`): CRYSTAL (`mu < 0.01`, `sigma < 0.01`), PLASTIC (`mu > 0.01`, `sigma < mu*0.5`), BRITTLE (`sigma > mu*1.5`), иначе CHAOTIC. Запрещены мгновенная смена метрик и игнорирование `identity_rigidity` в `CalibrationEngine`.
- **§24.4 Инерция личности (L1).** Личность сопротивляется изменениям: `new_value = old_value * core.rigidity + delta * (1 - core.rigidity)`; моментальная мутация статов запрещена.
- **§24.5** [К29] Phantom Identity Drift: `check_identity_promotion` (L2.5) в idle без `phase_2_events` запрещён — память не порождает идентичность без каузального входа (ADR-S86.7).

## §25. Эпистемический слой
- **§25.1 Поток.** `NPC_SPOKE → ClaimEventSubscriber (COMMUNICATION_CLAIM) → ClaimEvent {speaker_id, listener_id, proposition, target_id, confidence, tick} → BeliefRevisionEngine (pure function) → EpistemicRecord {proposition, confidence, source_id, last_updated_tick, provenance} → EpistemicStore (per-agent, SQLite, round-trip) → EpistemicContextResolver → EpistemicContext {perceived_claims, perceived_beliefs, max_confidence} → to_modifiers() → Dict[str, float] (max_confidence * 0.992) → DecisionHub.compute(epistemic_modifiers=…)`.
- **§25.2 Надёжность по доверию (ADR-O-357).** `reliability = TrustBasedReliabilityProvider.compute(trust)`: `trust > 0` → confidence растёт; `trust < -30` → обратный эффект (`reliability = -0.5`); слова врага не убеждают.
- **§25.3 Закрытие игрока (ADR-O-358).** Игрок — полноправный наблюдатель в `EpistemicStore`. Детерминированный fallback: `intent_type (accuse, praise, intimidate, attack) → Proposition (STOLE, HELPED, ATTACKED, PRAISED, WARNED)`. Защита `new_confidence = max(0.0, old_confidence + delta)` (S201).
- **§25.4 Modifier Contract (ADR-O-355).** `apply_modifiers(scores, *modifier_dicts)` — чистая функция: аддитивна (`final = base + sum(modifiers)`), изолирована (копия, не мутирует вход), коммутативна, без побочных эффектов; `multiplier`, `cap`, `override` без нового контракта v2 запрещены.
- **§25.5 Запреты.** [К50] `ClaimEvent` не мутирует World State и не является World Truth. [К51] `EpistemicRecord` хранит субъективное состояние, не факт. [К52] `Proposition` не мутирует `RelationshipStore` (только через `epistemic_modifiers` → `DecisionHub`). [К53] `DecisionHub` не читает `EpistemicStore`, получает только `Dict[str, float]`. [К54] `L1Chronicle` не хранит субъективные убеждения, только provenance событий («A сообщил C утверждение P»). [К55] `EpistemicContext` не содержит World Truth, только `perceived_*`. [К56–58] модификаторы с побочными эффектами, мутация входного `scores`, некоммутативные операции. [К59] SUPERBOX не инъецирует Belief/Relationship/Decision напрямую, только `ClaimEvent`. [К60] `if _nid == "player": continue` в подписчике (S200). [К61] отрицательный `confidence` (S201).
- **§25.6 Гетерогенность (ADR-O-306).** `L1Chronicle` каждого NPC — персонализированная запись, не объективная хроника: фильтруется тройной мембраной (физическая, личностная, социальная с norm-модулированными порогами).

## §26. Воля и давление
- **§26.1** `DecisionHub` — единственное место, где NPC принимает решение; давление аккумулируется и влияет на utility, не на сам процесс выбора.
- **§26.2 Запреты.** [К11] `MovementIntent` без `pressure_sources`. [К12] давление через мембрану с `attenuation=0.0`. [К13] повторный вызов `WillpowerGate` (один раз за цикл; Фаза 1 только переводит семантику). [К14] Domain Leakage: `CombatSubscriber` пишет в Emotion (только `PhysiologyPayload`). [К15] `DirectiveInterpretationSubscriber().handle()` без инъекции `all_npcs_raw` (`ObediencePressure=0.00` = мёртвая труба). [К17] возврат дефолтного `EmotionalVector()` для `ActionType.ATTACK` (ADR-088).

## §27. Восприятие и интерфейс
[К18] Телепатия в UI: игроку только внешние наблюдения («замер», «дрожит»), не внутренние состояния NPC. [К19] `PerceptualAttentionService` читает `StateDeltas.fear_delta` (только `PerceptionEvent.salience`). [К20] `perceptual_latency` как задержка ввода (только визуальный `desync`: шлейфы, инерция камеры). [К21] удаление `name` из `npc_positions` (INV-NPC-NAME). [К22] `asdict()` на границе API без проверки типа (только Pydantic/Dataclass). [К23] показ эмоций (fearful, anxious) — только наблюдаемые проявления (tense, rigid); `ManifestationDTO.tags` — не эмоции. [К24] DM-агент читает `stress_delta`, `trust_delta`, `real_state`, `recalled_facts` — только `observed_state` + `embodied_traces` (ADR-TZ08-4/6).

## §28. Социальная физика: Causal Field Layer (ADR-O-209/210)
- **§28.1** Социальная физика — поле, не граф. Агент излучает давление в среду и читает его из среды; CFL — единственный посредник: `NPC_i → emit(CausalEmissionPacket) → CFL grid (superposition + cap) → CFL.sample(pos_j) → S_env; S_total = S_internal + S_env → DecisionHub`.
- **§28.2 `CausalEmissionPacket`** (frozen): `npc_id`, `position`, `pressure_vector` (5D: fear, control, significance, desire, volatility), `decay_radius`, `signature_hash`.
- **§28.3 Хеширование и насыщение.** Разреженная Spatial Hash Grid на физическом пространстве сцены: `CFL_cell = min(sum(E_i * exp(-d_i / r_i)), Cap_max)`. Толпа в 1000 даёт мощное, но конечное поле.
- **§28.4 ESPT.** Суперпозиция и насыщение порождают структуры: Fear Basins (изгиб метрики к FLEE), Authority Wells (колодцы подчинения), Social Fronts (скачок `S_env` на границе).
- **§28.5 Запреты.** [К62] NPC_i не искривляет метрику NPC_j напрямую. [К63] CFL не персистентное состояние (только tick-local буфер эмиссий). [К64] чтение сырых событий L1 в MSTD/DecisionHub (только через CPC). [К65] `S_internal + S_env` без весовой нормализации CPN. Вычисления в рантайме O(1) для CSV и O(W) для L1 Tail, не O(history).

## §29. Сон как телесный режим (ADR-O-356, S189)
Сон — эмерджентное свойство телесной архитектуры, не скриптовый переключатель.
- **Фазы:** B `CouplingResolver` считает `CouplingProfile` каждый тик из `sleep_pressure` + `arousal`; C `has_active_commitment` блокирует проактивные интенты при активном транзите; D `_accumulate_arousal_from_stimuli` накапливает `arousal`; E.0 стимулы модулируются множителями (`external_hearing_mult`, `external_vision_mult`); E `DreamGenerationService` → `DreamSignal` (`DREAM`/`NIGHTMARE`); F при пробуждении `DreamSignal` → `affective_load` + `threat_gradient`.
- **`CouplingProfile`** (frozen): `external_vision_mult`, `external_hearing_mult`, `motor_output_mult`, `memory_activation_mult`, `imagination_mult` (0.0–1.0), `coupling_mode` ∈ {FULL_WAKE, DROWSY, SLEEP, DEEP_SLEEP, REM}.
- **Запреты.** [К66] скриптовые флаги `is_sleeping` (только `CouplingProfile`); [К67] игнорирование стимулов во сне; [К68] логика пробуждения в `LifeEngine` (вынесена в `SleepLifecycleService`); [К69] игнорирование `sleep_end` в `TimeSkipExecutor` (прерывание ускорения обязательно).

## §30. Эмоциональная изоляция (ADR-O-206)
- **§30.1** `EmotionTag` убит как универсальное состояние; заменён тремя несовместимыми проекциями (ADR-O-205): Motor (`rigidity` от `threat_gradient`), Narrative (текст от `redirect`), Memory (важность от `error_vector`/Surprise).
- **§30.2 Вес памяти** — по структурному разрыву, не по тегу: `surprise_delta = |affective_load − prev_affective_load|`; `npc_stress > 70` и `surprise_delta > 0.2` → `stress_mod = 1.25`; иначе `npc_stress > 50` или `surprise_delta > 0.1` → `1.10`.
- **§30.3 Скорость забывания** — по каузальной глубине: `surprise > 0.3` → `decay_rate = 0.01`; `load > 0.5` → `0.03`; иначе `0.05`.
- **Запреты.** [К70] `EmotionTag` в `ImportanceEngine`/`MemoryManager`; [К71] влияние тега на `decay_rate`; [К72] свитчи `if emotion == "fearful"` в `BehaviorManifestationService`; [К73] cross-projection leakage (Motor читает `redirect`).

## §31. Каузальная кардинальность
- **§31.1 Tick** — владелец времени и тика: §14.4.
- **§31.2 Entity (ADR-O-347).** Тик с LLM (T0) собирается из `all_npcs_raw`, отфильтрованного по `location_id` ДО сборки `TickState`; смешение NPC разных тиров в одном `TickState` запрещено. NPC остальных тиров обрабатываются отдельными проходами по §20.4 и не исключаются из симуляции.
- **§31.3 Event (ADR-O-348).** `INV-EVENT-CARDINALITY` (нет дублирования `NPC_MOVED`); `NpcTickPipeline` — pure reducer (независимость от порядка NPC); мутация общего состояния в цикле NPC и зависимость Фазы 8 от порядка `npc_deltas` запрещены.
- **§31.4 Commit (S186).** `atomic_commit_all` вызывается ровно 1 раз в `unlock_tick()`; `SceneStateManager.commit()` обновляет только RAM-кэш.
- **§31.5 Intent→Event** — §3.3.
- **§31.6 Terminality (ADR-O-350).** `INV-TRAV-TERMINALITY`: транзит не висит дольше `duration_ticks + 2`; `INV-DIALOGUE-LIVENESS`: `pending_tasks ≤ 20`.
- **§31.7 Replay Determinism (ADR-O-351).** `INV-REPLAY-DETERMINISM` (WARNING), `ReplayRecorder` подключён; полный A/B — через DriftLaboratory.
- **§31.8 Save/Load (ADR-O-352).** `INV-SAVE-LOAD-INTEGRITY`; `SqlitePersistenceAdapter.load_scene_at`, не legacy `load_scene()`.
- [К35] Прямое редактирование сжатого состояния (`lod_state.compressed["mood"] = 0.5`) запрещено — только через `StateApplicator`.

## §32. LLM, диалоги и материализация
- **§32.1 Каузальная труба диалогов (ADR-O-313).** Тяжёлое отделено от симуляции: `Need → Decision (Intent) → Task (Queue) → Materialization (Worker) → Event (Projection)`. `TickOrchestrator` кладёт `Task` в `scene_state["pending_tasks"]`; `TaskScheduler` (в `game_loop`) исполняет через `TaskExecutor` и возвращает `Artifact`; `Materializer` публикует `WorldEvent` в `EventBus`.
- **§32.2 Запреты.** LLM в ядре — §7.20 [К46]. [К47] фейковый нарратив при краше LLM («Твоё сознание мутнеет…») — честная ошибка + retry (ADR-113). [К48] `MockProvider` при `settings.environment == "production"`. [К49] парсинг JSON-схем в `dm_agent.py` (только `DMResponseNormalizer`, ADR-TZ05-2).

## §33. Принцип наблюдаемости (CDS Non-Invasiveness)
Наблюдение не создаёт причинность; CDS и `reports/LAST_SESSION.md` — проекция свершившегося.
1. Данные отчётов CDS запрещено использовать в runtime симуляции. 2. Падение CDS не прерывает каузальный поток (`try/except`, отдельный поток). 3. Обнаружив разрыв (Intent создан, Traversal нет), CDS фиксирует его для LLM-архитектора и не инжектит фиксы. 4. Защита инвариантов двухслойна: `SimulationIntegrityError` (runtime) и `InvariantHealthChecker` (post-mortem); перехват `SimulationIntegrityError` через `try/except` в pipeline запрещён — игра падает громко (ADR-INV-DEF).

---

# РЕЕСТР РАСХОЖДЕНИЙ И ИЗВЕСТНЫХ НАРУШЕНИЙ (не законы; состояние на 2026-12-16)

**Противоречие законов §20.1 ↔ §31.2 — разрешено §20.4** (замысел Мастера, подтверждён 2026-12-16): фильтр по локации определяет тир с LLM, а не исключение из симуляции. **Не проверено:** что код делает сейчас с NPC вне чанка игрока (тикаются ли они вообще и как); сверить до реализации тиров.

**Нарушения законов, найденные при аудите кода ветки 0.5.4.8.5** (каждое закрывается шагом ТЗ «Ориентир-1»):
- **§14.1–14.2 (одно время).** Две модели суток: `TemporalContext.game_day = tick // TICKS_PER_DAY` (24 тика) и календарь `SECONDS_PER_DAY = 86 400` (при тике 10 игровых секунд и масштабе времени 1 это ≈ 8640 тиков). Затухание рабочей памяти вызывается раз в 10 тиков с `game_days = 1.0`, то есть «сутки» за 100 игровых секунд. Шаг 4.0.
- **§14, §20.3 (скорость времени).** Интервал idle-тика зависит от расстояния до ближайшего NPC (500 / 1500 / 3000 мс), а приращение игрового времени за тик постоянно, поэтому скорость игрового времени зависит от положения игрока. Шаг 4.0б.
- **§14, §31.7 (детерминизм).** Два прогона `rules` одного кода расходятся: момент обработки реплики NPC зависит от потоков. Шаг К0-б.

Первые два пункта подтверждены чтением кода; третий воспроизведён запуском сценарного проигрывателя.

---

# ТАБЛИЦА СООТВЕТСТВИЯ СТАРЫХ НОМЕРОВ

**Устав:** все номера (`§ENIGMA-xxx`, §1–§20, §7.x, §12.x, §13.x и др.) сохранены без изменений. Журнал изменений вынесен в `docs/ЗАКОНЫ_журнал.md`. Ссылки Устава на `РЕЖИМ РАБОТЫ.md` / `Правила Фикса Багов.md` заменены ссылками на `ПРОТОКОЛ_РАБОТЫ.md`.

**Causal Contract v3.0 → ЗАКОНЫ:**
| Контракт | Теперь | Контракт | Теперь |
|---|---|---|---|
| §1 Философия, §1.1 | Часть I «Единая онтология» | §6 Физиология | §23 |
| §1.2 Инварианты I–V | Часть I | §7 Эмоц. изоляция | §30 |
| §2.1 SSOT | §21.1 | §8 Каскад | §3 |
| §2.1.1 Spatial Coherence | §21.2 | §9 Кардинальность | §31, §14.4, §3.3 |
| §2.2, §2.3 | §22.1, §22.2 | §10.1 | §22.3 |
| §2.4 Тело | §23.1 | §10.2 | §26 |
| §2.5–§2.7 | §24.1–§24.3 | §10.3 | §27 |
| §3 Эпистемика | §25 | §10.4 | §14.5, §24.5, §7.12–7.13 |
| §4 CFL | §28 | §10.5 | §14.4–14.7, §15, §7.17, §7.19, §31 [К35] |
| §5 Сон | §29 | §10.6 | §23.4 |
| §10.7 | §32, §7.20 | §10.8–§10.11 | §25.5, §28.5, §29, §30 |
| §10.12 | §22.5 | §11 Наблюдаемость | §33 |
| §12.1 | §24.4 | §12.2 | Часть I (симметрия) |
| §12.3 | §26.1 | §12.4 | §32.1 |
| §12.5 | §22.4 | §12.6–§12.7 | §25.6, инвариант V |
| §12.8 | §28 | §13 Миграция знаний | не перенесён (список ADR-источников; хранится в атласе ADR) |

**Запреты Контракта по номерам:** К1–10 → §22.3 · К11–17 → §26.2 · К18–24 → §27 · К25, К34 → §14.5 · К26 → `ПРОТОКОЛ_РАБОТЫ.md` §4.6 · К27, К28 → §7.13, §7.12 · К29 → §24.5 · К30 → §14.4 · К31 → §15, §7.17 · К32, К36 → §14.6 · К33 → §14.7 · К35 → §31 · К37, К38 → §7.19 · К39–45 → §23.4 · К43 → §7.18 · К46 → §7.20 · К47–49 → §32.2 · К50–61 → §25.5 · К62–65 → §28.5 · К66–69 → §29 · К70–73 → §30.
