# АРХИТЕКТУРНЫЙ УСТАВ ENIGMA

**Статус:** Исполняемый контракт.  
**Нарушение любого пункта = архитектурный баг.**  
**Прочитать перед каждой сессией.**

## §ENIGMA-001: Приоритет Причинной Глубины

Реалистичность не является самостоятельным критерием принятия архитектурных решений.

Основной критерий:
увеличивает ли изменение количество устойчивых причинных структур мира.

Под устойчивыми причинными структурами понимаются:
memory,
trust,
debt,
attachment,
reputation,
belief,
cultural_norm,
collective_memory
и иные механизмы, способные сохранять и переносить последствия во времени.

Вторичный критерий:
увеличивает ли изменение длину или количество долгоживущих причинных цепочек между событием и его историческими последствиями.

ADR считается предпочтительным, если он:
- создаёт новые причинные структуры;
- усиливает существующие причинные структуры;
- увеличивает наблюдаемость или управляемость причинных структур;
- увеличивает длину причинных цепочек.

Повышение реалистичности само по себе не является достаточным основанием для принятия ADR.

---

## §ENIGMA-002: Правило Двух Доменов (The Two-Domain Rule)
Новый фундаментальный примитив (универсальный тип данных, базовый интерфейс) 
не может быть введён в систему, пока не существует доказательств (runtime-багов), 
что минимум два независимых домена страдают от одной и той же онтологической проблемы.

Введение примитива на основе гипотезы (предположения, что "это пригодится позже") 
ЗАПРЕЩЕНО.

Сначала — локальное лекарство для доказанного бага. 
Потом — поиск второго домена. 
Только после второго подтверждения — генерализация в фундаментальный примитив.

---

## §ENIGMA. ЗАКОНЫ ЭПИСТЕМИЧЕСКОЙ И РЕФЕРЕНЦИАЛЬНОЙ ЦЕЛОСТНОСТИ

§ENIGMA-003: Закон Эпистемической Проекции
Любое отсутствие данных в рантайме интерпретируется КАК ОТСУТСТВИЕ 
ВАЛИДНОЙ ПРОЕКЦИИ В ГРАФЕ ПАМЯТИ АГЕНТА, а не как нейтральное или 
нулевое значение объективного мира. UNKNOWN ≠ NEUTRAL(0.0).

§ENIGMA-004: Закон Эпистемического Демпфирования и Изоляции
Неизвестность (Vacuum) — это локальный разрыв вывода, а не глобальное 
свойство мира. ЗАПРЕЩЕНА конвертация Vacuum в глобальные аккумуляторы 
состояния внутри потребителей (напр. PerceptualKernel.uncertainty). 
Vacuum ОБЯЗАН обрабатываться как транзиентный inference pressure.

§ENIGMA-005: Закон Референциального Замыкания
EventContext ОБЯЗАН быть чистой проекцией Intent. Никакой внешней 
системе (shared_context, эвристикам оркестратора) не разрешено 
модифицировать или дополнять Intent после его создания.

§ENIGMA-006: Требование Полноты Намерения
Если Intent недоспецифицирован (отсутствует target_id), система ОБЯЗАНА 
обрабатывать это как "Unresolved Reference" (Неразрешённая ссылка), 
сохраняя target_reference для контекстного вывода или запроса уточнения, 
а не как "Отсутствие цели".

§ENIGMA-S72: Закон Релятивистского Восприятия
Движок производит только сырые сигналы (raw features). Смысл сигнала 
возникает в момент взаимодействия структуры личности (drives_base + 
trauma_markers) и сырого сигнала.

1. CFRM ОБЯЗАН передавать threat_level и anomaly_score как есть (0-1), 
   без фиксированных множителей (×40, ×20). Interpretation делегирована 
   личности.
2. Affective Pipeline ОБЯЗАН вычислять affective_load с весами из 
   drives_base (fear→threat, control→uncertainty, significance→anomaly), 
   а не из хардкода (0.6/0.3/0.1).
3. DecisionHub ОБЯЗАН модулировать _context_relevance через drives_base, 
   а не через фиксированные семантические веса (+0.5/+0.7/+0.2).
4. ЗАПРЕЩЕНА конвертация Vacuum (uncertainty_delta) в глобальные 
   аккумуляторы состояния (stress_delta). Это нарушает §ENIGMA-004.
5. ЗАПРЕЩЕНО назначение dominant_emotion_hint из движка. Эмоция 
   резолвится только через Affective Pipeline → EmotionTransition.
6. Все три порога эмоций (anxious/fearful/panic) ОБЯЗАНЫ быть 
   персонализированы через fear_drive + willpower.
7. Конвертация эмоции в действие ОБЯЗАНА модулироваться через 
   drives_base. Страх не всегда означает бегство: control-heavy 
   перенаправляет страх в превентивную агрессию, significance-heavy 
   — в предупреждение, desire-heavy — в поиск помощи. Эмоция = 
   энергия, личность = направление разрядки.

---

## 1. ИЕРАРХИЯ СЛОЁВ (кто кого знает)

```
frontend/                 ← НЕ ЗНАЁТ backend/app/ вообще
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

**Закон 1.1:** `frontend/` не импортирует `backend/app/` ни под каким предлогом. Даже `constants`. Даже `typing`. Нет.

**Закон 1.2:** `domain/` не импортирует `models/`, `services/`, `api/`. Нарушение = циклическая зависимость.

**Закон 1.3:** `services/` общаются друг с другом через `EventBus` или через явные DTO. Никаких прямых вызовов `service_a.foo()` из `service_b` без DTO.

---

## 2. ПРОТОКОЛЫ ДАННЫХ (единый язык)

### 2.1 EventDTO — паспорт события

Все события в системе = `EventDTO`. Никаких `List[dict]`, `**kwargs`, `Any`.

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

**Закон 2.1.1:** `EventBus.publish()` принимает только `EventDTO`. Всё остальное — `TypeError`.

**Закон 2.1.2:** `WorldTickEngine` не возвращает `List[dict]`. Он создаёт `List[EventDTO]` и публикует каждый через `EventBus`.

### 2.2 CommunicationIntent — решение NPC

Создаётся `DecisionHub` ПОСЛЕ `TopicExtractor`. Не допускается пустой `topic`.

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

**Закон 2.2.1:** `topic` заполняется на фазе Pre-Decision (до DecisionHub). Verbalization не придумывает тему.

**Закон 2.2.2:** `exposure_level.semantic` определяет, кто услышит реплику. `physical_radius` — потолок, не правило.

### 2.3 DTO границы

| Граница | Вход | Выход |
|---------|------|-------|
| Frontend → Backend | `IntentDTO` | — |
| Backend → Frontend | — | `WorldSnapshotDTO` |
| Decision → Event | `CommunicationIntent` | `EventDTO` (через IntentEventAdapter) |
| Event → Memory | `EventDTO` | обновлённый `NPCState` |

**Закон 2.3.1:** На границе слоёв только DTO. Никаких внутренних моделей (`NPCState`, `EventMemory`) не пересекает границу.

---

## 3. ФАЗОВАЯ МОДЕЛЬ (Tick Orchestrator)

Один тик = строгая последовательность. Никаких «свободных вызовов» вне фаз.
Единый pipeline для idle и player path (ADR-TZ08-2). Ветвление `if dm_ctx` запрещено.

```
ФАЗА 0: Simulation (LifeEngine)
    LifeEngine.tick() → SceneChange (cognitive) + MovementIntent (schedule/need/random)
    → apply_with_shadow_observation() (Dual Rail, ADR-O-201)
    → _process_traversals() (STL Phase 1, boundary resolution)
    → _process_continuous_motion() (ETKE-IK, DriveVector → velocity)

ФАЗА 0.5: Time-Driven Decay (ВСЕГДА, время не останавливается)
    idle_handlers → DynamicAffordanceField (purge + decay)
    → Affective Decay, Perceptual Decay
    → TraversalExecutionSystem.advance() (projection TraversalState → local_position)
    → _advance_idle_time() (game_time_seconds += GAME_TICK_INTERVAL_SECONDS)

ФАЗА 1: Input Merge (NPIC Normalize → Intervention Routing → WillpowerGate)
    InterventionEvent → _process_player_dm_action() / _process_player_action()
    → DirectiveInterpretationSubscriber (с инъекцией all_npcs_raw)
    → WillpowerGate (ОДИН раз за цикл, ADR-036)
    → delta_buffer (IdentityPayload, EmotionPayload)
    Ядро не знает 'player' или 'dm_ctx'. Только InterventionEvent (ADR-TZ08-1).

ФАЗА 2: EventBus (первичная волна — spatial events)
    SpatialEventDetector (old vs new positions) → NPC_MOVED, NPC_PROXIMITY_CLOSE/LEAVE
    → EventBus. Early exit если нет изменений позиций.

ФАЗА 3: Memory Phase
    MemoryManager.apply() для затронутых NPC.
    Early exit если нет phase_2_events.

ФАЗА 4: Pre-Decision
    TopicExtractor читает STM + phase_2_events → формирует topic для каждого NPC.
    Fallback "наблюдение" (никогда не пустой, §3 Устава).

ФАЗА 5: Decision (Unified Execution Kernel, ADR-TZ09-1)
    TickState (immutable snapshot, preloaded data) → NpcTickPipeline.run() (pure reducer)
    → TickMutation (npc_deltas, communication_intents, movement_intents, l1_drift_events, memory_events)
    → apply (orchestrator): build_npc_contexts, process_movement_intents
    Pure function: svc параметр убит (ADR-TZ10-1). I/O мутации отложены.
    ЗАПРЕТ: Передавать сырые дельты давления из текущего тика. Хаб работает на консолидированном восприятии прошлого тика.

ФАЗА 6: Post-Decision (IntentEventAdapter + Windup Write Gate)
    CommunicationIntent → IntentEventAdapter → EventDTO → EventBus
    ATTACK → ActionWindup (held_intent_id, 2 тика подготовки, ADR-O-310)
    DIALOGUE → QueuedTask → scene_state["pending_tasks"] (ADR-O-313)

ФАЗА 7: Windup Resolution (Execution Gate)
    windup_registry → completed windups → release held intent
    → Stale Intent Validation (actor alive? target alive? in scene?)
    → EventDTO publish или INTERRUPTED

ФАЗА 8: Layered Reduction (ADR-016, ADR-027)
    drain_events → handle (детерминированный порядок):
    perception → reaction → social → combat → homeostasis
    → Phase8Result → delta_buffer
    → StateApplicator.apply_batch() (единый мутатор)
    → L5 Post-Commit Validation (sum(drives)==1.0, bounds, NaN, ADR-O-207)
    Прямая мутация состояния ЗАПРЕЩЕНА.

ФАЗА 9: Integration (CFRM + WorldSnapshot)
    LocalCausalSolver: FieldDisturbance → ProjectionPolicy → PhenomenologicalState → PsychologicalPressure.
    Обновление PerceptualKernel (PerceptionPayload).
    BeliefCrystallizationEngine (L2.5, только при phase_2_events).
    WorldSnapshotBuilder → WorldSnapshotDTO + AvatarStateDTO.

ФАЗА 9.1: Affective Pipeline
    integrate_affective_pressure() (единый владелец Active Inference + Hysteresis)
    → Tuple[new_load, new_memory]
    → EmotionTransition (if load > threshold)

ФАЗА 10: Persistence (Atomic Commit)
    SceneStateManager.commit_tick_result() → SQLitePersistenceAdapter.atomic_commit()
    → INSERT OR REPLACE (State перезаписан)
    L1Chronicle → SQLite (append-only)
    DRFBus → drain()
```

**Закон 3.1:** `DecisionHub` работает на фазе 5, НЕ на фазе 3. Он читает СВЕЖИЙ state после `MemoryPhase`. Лаг в 1 тик = баг (Stale Cognition, ADR-059 — известный долг).

**Закон 3.2:** `TopicExtractor` работает на фазе 4, НЕ в verbalization. `CommunicationIntent.topic` не может быть пустым.

**Закон 3.3:** `IntentEventAdapter` — единственная точка превращения решения в событие. Никаких `List[dict]` больше нигде.

**Закон 3.4:** `WorldSnapshotBuilder` читает только финальное состояние. Не лезет в random сервисы.

**Закон 3.5:** Player Perception (PerceptionProjector) — отдельный шаг ПОСЛЕ Фазы 10, в `game_loop`, не в ядре (ADR-TZ08-8).

---

## 4. ПАМЯТЬ (правила записи и чтения)

### 4.1 Иерархия памяти

```
STM (DialogueSession)        ← RAM, per-NPC, 5 реплик
    ↓ при завершении диалога
L2 (narrative_cache)         ← RAM, per-NPC, Tuple[EventMemory]
    ↓ при promote (importance > threshold)
Campaign (YAML/SQLite)       ← долгосрочная, per-NPC
    ↓ при сжатии
Abstract / Trait             ← identity, черты
```

**Закон 4.1.1:** `WorkingMemory` — per-NPC, НЕ per-campaign. Общий буфер на всех = уничтожение индивидуальности.

**Закон 4.1.2:** Только `MemoryManager` пишет в память. Никаких прямых `write_session_memory()` из `game_loop` или `processor`.

**Закон 4.1.3:** `MemoryPromotionEngine` — отдельный процесс, НЕ метод `LayeredMemory`. Переносит session → campaign по правилам.

### 4.2 Persistence

**Закон 4.2.1:** SQLite = runtime truth. Atomic commit. Всё или ничего.

**Закон 4.2.2:** YAML = snapshot/export для человека. Не пишется напрямую `MemoryProcessor`'ом. Это дамп из SQLite.

**Закон 4.2.3:** Нет транзакции = нет сохранения. Три отдельных JSON-файла = баг рассинхронизации.

---

## 5. EVENTBUS (единая шина)

**Закон 5.1:** `EventBus.publish()` — единственная точка входа событий в систему. Никаких прямых вызовов обработчиков вне шины.

**Закон 5.2:** Обработчики подписаны явно:

```python
event_bus.subscribe(EventType.NPC_SPOKE, memory_manager.handle)
event_bus.subscribe(EventType.NPC_SPOKE, social_engine.handle)
```

**Закон 5.3:** `EventBus` — синхронный. `publish()` вызывает обработчики немедленно. Нет фоновых очередей без явного `enqueue_for_tick`.

---

## 6. FRONTEND / BACKEND (граница)

**Закон 6.1:** Frontend работает только с DTO. Не знает `NPCState`, `EventMemory`, `DecisionHub`.

**Закон 6.2:** `api_client.py` — единственный канал. Никаких прямых импортов `app.services` во frontend.

**Закон 6.3:** `WorldSnapshotDTO` содержит только то, что видит frontend: позиции, видимые NPC, текст событий, доступные действия. Не содержит `trust`, `fear`, `secret_events`.

---

## 7. ЗАПРЕТЫ (категорически)

| № | Запрет | Последствие нарушения |
|---|--------|----------------------|
| 7.1 | Frontend импортирует `app/` | Разрушение границы, невозможность замены frontend |
| 7.2 | `topic` пустой в `CommunicationIntent` | LLM плывёт по ассоциациям, галлюцинации |
| 7.3 | `EventBus` обходится прямым вызовом | Двойной путь данных, race condition |
| 7.4 | `MemoryManager` обходится прямой записью | Дубли записей, рассинхрон слоёв |
| 7.5 | `LayeredMemory` без `promote` | Память = лог, не система. NPC забывают всё |
| 7.6 | `save_scene` + `save_npcs` без транзакции | Разорванная реальность при краше |
| 7.7 | `DecisionHub` до `MemoryProcessor` | Решение на устаревшем state, лаг 1 тик |
| 7.8 | `WorldTick` возвращает `List[dict]` | События NPC = сироты, никто не обрабатывает |
| 7.9 | `ResonanceEngine` / `ContradictionResolver` без lifecycle hooks | Мёртвый код, никто не вызывает |
| 7.10 | YAML как runtime truth | Race conditions, нет транзакций, повреждение данных |
| 7.11 | CausalObserver мутирует state | Нарушение принципа пассивного наблюдателя, недетерминированность симуляции |
| 7.12 | Удаление событий из L1Chronicle | Нарушение append-only истории (ADR-O-208) |
| 7.13 | Кэширование EffectiveDrives (L3-P1) | Эфемерная проекция, рассинхрон с L1 (ADR-O-208) |
| 7.14 | Коммит состояния с NaN, sum!=1.0, или bounds violation | Краш тика через OntologyViolationError (ADR-O-207) |
| 7.15 | Desire в RiskPerceptionProfile | Риск ≠ готовность рисковать (ADR-O-146) |
| 7.16 | Viability veto через пост-генерационную фильтрацию | ROUTINE уже мутирует state до фильтрации (ADR-O-137) |
| 7.17 | Wall-clock (`time.time()`, `datetime.now()`) в simulation layer | Недетерминизм, BUG-002 (ADR-O-302, §15) |
| 7.18 | Прямая запись в `state.hp` в обход `body_state["current_hp"]` | HP Double Truth (ADR-HP-UNIFICATION) |
| 7.19 | `DecisionHub()` без `rng` | Нарушение детерминизма (ADR-O-301) |
| 7.20 | LLM в `TickOrchestrator` / `DecisionHub` | Блокировка pipeline (ADR-O-313) |
| 7.21 | Собственный спавн/kill llama-server в тесте/скрипте мимо единого механизма (§19) | Взаимное разрушение тестов: atexit-kill чужого сервера, дубль на порту, сироты (ПРОПОЗАЛ §2.2 A/C/E) |
| 7.22 | Kill процессов по имени/порту (`taskkill /IM llama-server.exe`, `Stop-Process -Name llama-server`, kill владельца порта) | Убийство чужих серверов и backend игры: живые HTTP-клиенты невидимы убийце (K4/K5/K6) |

---

## 8. ДОБАВЛЕНИЕ НОВОГО МОДУЛЯ

Шаг 1: Определить, в каком слое живёт (domain / models / services / api).  
Шаг 2: Проверить, не нарушает ли законы 1–7.  
Шаг 3: Определить DTO на входе и выходе.  
Шаг 4: Определить фазу в Tick Orchestrator (если применимо).  
Шаг 5: Явно подписать на EventBus (если применимо).  
Шаг 6: Зафиксировать в этом документе, если меняет архитектуру.

---

## 9. РЕДАКЦИЯ ЭТОГО ДОКУМЕНТА

Изменение любого пункта требует:  
1. Обоснования (какой баг лечит).  
2. Проверки на нарушение других пунктов.  
3. Обновления всех зависимых диаграмм.  
4. Фиксации в разделе «ПРИЛОЖЕНИЕ: Журнал изменений» этого документа.



---

## 10. Визуальная Доктрина ENIGMA: Импрессионизм и Двойная Истина
Разделение слоев:
SurfaceLogic (NumPy: .npy) — честная физика (шум, трение, коллизия). Генерируется процедурно из TileDTO.
SurfaceVisual (PNG) — намеренная ложь (стиль, свет, грязь). Генерируется ИИ/художником в стиле Disco Elysium.
Параметры Pseudo-Albedo:
Контраст: 0.45 – 0.6
Насыщенность: -20% от нейтрали
Micro AO: 5–10% (след кисти, не свет)
Свет = Маска внимания. Никакого реал-тайм освещения. Только аддитивные радиальные градиенты (BLEND_ADD).
LUT = Центр управления. Глобальный фильтр (Color Grading) определяет психологию локации. Минимум 3 профиля: Таверна (тепло), Улица (нейтрально), Подземелье (холод/зелень).
Dithering: Bayer 8x8 после LUT, до UI. Квантование градиента, а не шум.
Порядок рендера: База -> Персонажи -> LUT -> Локальный свет -> Dithering.

---

## 11. АРХИТЕКТУРНОЕ ПРИНУЖДЕНИЕ (Enforcement Layer)

**Закон 11.1:** Устав определяет онтологию. Контракты определяют разрешения. Врата определяют физическую возможность. Нарушение любого слоя = остановка разработки.

**Закон 11.1.1 (Anti-Race Condition Protocol):** Параллельная работа ассистентов не должна приводить к коллизиям ID.
- Номера сессий (`S##`) присваиваются при завершении работы (записи в `MUTATIONS.md`) как `max(существующие) + 1`.
- Номера ADR присваиваются как `max(существующие) + 1` только после чтения текущего индекса `docs/ADR (Architecture Decision Records).md`. Запрещено генерировать ADR номер на основе локального времени или ID сессии.
- Если в процессе работы обнаружено, что созданный ADR или сессия дублируют уже существующий номер, ассистент обязан переименовать свой ADR/сессию и обновить все ссылки в коде.

---

**Закон 11.2:** Любое изменение, затрагивающее домены (fear, trust, pain, will, memory, intent) или добавляющее новые DTO/фазы, требует заполнения ADR-PRE-FLIGHT CHECKLIST (см. РЕЖИМ РАБОТЫ.md, Секция 12) перед написанием кода.

**Закон 11.3:** Слияние кода запрещено без прохождения PowerShell Gates (См. РЕЖИМ РАБОТЫ.md, Секция 12). Скрытые связи (Hidden Coupling) должны быть переведены в поисково-наблюдаемые.

**Закон 11.4:** Каждое архитектурное изменение должно сопровождаться:
1. Записью в `docs/ADR (Architecture Decision Records).md` — единый атлас всех ADR (секция, домен, статус).
2. Созданием `docs\audits\ADR-0XX_IMPACT.md` — детальный impact audit (downstream, rollback, sandbox tests).
Архитектурная амнезия недопустима.

---

## 12. ЗАКОН СЕРИАЛИЗАЦИОННОЙ ЦЕЛОСТНОСТИ (Round-Trip Integrity Law)

Сериализационные адаптеры (`from_legacy`/`write_to_legacy`, `from_dict`/`to_dict`, `model_validate`/`model_dump`) — **единственная граница между персистентным хранилищем и живым объектом**. Разрыв этой границы = молчаливая потеря данных (DOUBLE TRUTH).

### §12.1 Ключи — константы, не строки

Все ключи словаря, используемые в сериализационных адаптерах, ОБЯЗАНЫ быть объявлены как модульные константы:

```python
_KEY_NPC_ID = "npc_id"    # авторитетный ключ в рантайме
_KEY_PSYCHE = "psyche"
_KEY_BODY_STATE = "body_state"
```

Использование inline-строк (`npc_dict.get("id")`) в адаптерах ЗАПРЕЩЕНО.
Исключение: чтение legacy-алиасов с явным fallback (`npc_dict.get(_KEY_NPC_ID, npc_dict.get("id", _UNKNOWN))`).

### §12.2 Write-All-Read-All (WARA)

`write_to_legacy` ОБЯЗАН записывать КАЖДОЕ поле, которое `from_legacy` читает.
Если `from_legacy` читает `npc_dict.get("npc_id")` — `write_to_legacy` ОБЯЗАН писать `npc_dict["npc_id"]`.

Нарушение = DOUBLE TRUTH (поле теряется между тиками).

**Проверка:** `from_legacy(data) → write_to_legacy(obj, data) → from_legacy(data)` — все ключевые поля должны совпадать.

### §12.3 Тест через from_legacy, не через конструктор

Тест сериализационного адаптера ОБЯЗАН создавать объект через `from_legacy(real_dict)`, а НЕ через прямой конструктор `NPCState(npc_id=..., stress=...)`.

Прямой конструктор в тесте — это тест предположений LLM, а не тест реального потока данных. LLM угадывает дефолты — и угадывает неправильно (will_state=None, npc_id="unknown").

**Единственный допустимый путь создания объекта в тесте адаптера:**
```python
obj = Adapter.from_legacy(real_runtime_dict)
```

Если нужно проверить конкретное значение — мутация ПОСЛЕ `from_legacy`:
```python
obj = Adapter.from_legacy(real_dict)
obj = dataclasses.replace(obj, npc_id="test_override")
```

### §12.4 Real Data First

Первый тест сериализационного адаптера ОБЯЗАН использовать структуру реальных рантайм-данных (ключи из `all_npcs_raw`), а не предполагаемую структуру.

**Протокол:**
1. Внедрить `print(list(npc_dict.keys())[:15])` в `from_legacy` на один запуск
2. Увидеть РЕАЛЬНЫЕ ключи
3. Построить тест на основе реальных данных
4. Только после этого писать фикс

### §12.5 Реестр сериализационных адаптеров

Каждый адаптер `from_legacy`/`write_to_legacy` должен быть перечислен в реестре:

| Адаптер | Файл | Round-trip тест | Последняя проверка |
|---------|------|-----------------|-------------------|
| NPCState | `npc_state.py` | `test_npc_state_r6` | S86 (ADR-HP-UNIFICATION) |
| NPCPersonality | `npc_state.py` | `test_personality_rigidity` (roundtrip-тест S86 в репо отсутствует — doc drift; psyche-поля личности W-IR/S213) | S213 |
| PerceptualKernel | `npc_state.py` | `_pk_from_dict` | S86 (ADR-115) |
| BodyState | `npc_state.py` | `test_npc_state_r6` | S86 (ADR-100/127) |
| AffectiveLoad | `npc_state.py` | `test_npc_state_r6` | S86 (ADR-121) |
| L1Chronicle | `l1_chronicle.py` | `test_event_memory` | S86 (ADR-L1-PERSIST) |
| Desire / ProvenanceEntry | `desire.py` | `test_living_activity_domain.py` | Living Activity (номер сессии — при записи в MUTATIONS) |
| ActivityState / ActivityStep | `activity.py` | `test_living_activity_domain.py` | Living Activity (номер сессии — при записи в MUTATIONS) |

Добавление нового адаптера без записи в реестр = нарушение.

---

## 13. LAW OF EPISTEMIC GROUNDING (Закон Познавательного Обоснования)

**Статус:** Генеральный закон. Применяется ко ВСЕМ доменам без исключения.
**Проблема:** LLM принимает предположения за факты. Не знает структуру → достраивает. Не знает ключ → угадывает. Не знает инвариант → придумывает наиболее вероятный. Результат: молчаливые баги, DOUBLE TRUTH, разорванные pipeline.
**Решение:** Запрет на немотивированные действия. Знание первично, код вторичен.

---

### §13.1 Запрещено предполагать структуру

Если изменение касается:
- dataclass / pydantic model
- serializer / adapter / from_legacy / write_to_legacy
- persistence / event payload / DTO
- любой функции, читающей или пишущей структуру данных

LLM **НЕ ИМЕЕТ ПРАВА** создавать код на основании предположений о структуре.

Сначала — получение структуры через археологию (PowerShell / print-диагностика).
Потом — код.

**Запрещено:**
```python
# LLM не читала сигнатуру → угадала will_state=None → краш
NPCState(npc_id="player", will_state=None, ...)
```

**Разрешено:**
```python
# LLM прочитала сигнатуру через PowerShell → знает реальные поля
# Или использует фабрику: from_legacy(), from_dict(), load_state()
```

---

### §13.2 Read Before Write

Перед изменением любого кода LLM обязана найти:

| Что найти | Как |
|-----------|-----|
| Определение класса | `Select-String -Pattern "class ClassName"` |
| Сигнатуру конструктора | `Select-Object -Index (N..M)` на строки после class |
| Владельца данных | `Select-String -Pattern "field_name"` по проекту |
| Все точки чтения | `Select-String -Pattern "\.field_name"` |
| Все точки записи | `Select-String -Pattern "field_name\s*="` |

Минимальный результат археологии:
```
Definition:  файл:строка
Readers:     список файлов
Writers:     список файлов
Owner:       модуль-владелец
```

Без этого фикс **запрещён** (ROOT_CAUSE_CONFIDENCE < 40, см. Правила Фикса Багов Часть X).

---

### §13.3 Owner Discovery First

Перед исправлением любого бага сначала определить:

> Кто владелец истины для этого поля?

Если владелец не найден:
```
STOP
ARCHAEOLOGY REQUIRED
```

Пример конфликта:
```
HP найден в:
  NPCState.hp
  body_state.current_hp
  AvatarState.hp
```

Сначала — определить единственного владельца.
Только потом — писать код.

Множественные писатели в одно поле = DOUBLE TRUTH = архитектурный баг.

---

### §13.4 No Constructor Synthesis (Фабрика вместо Мечты)

Запрещено создавать объекты вручную через конструктор, если существует фабрика:

```python
from_legacy()
from_dict()
load_state()
factory()
builder()
model_validate()
```

**Причина:** Конструктор создаёт **объект мечты** (с полями, которые LLM угадала).
Фабрика создаёт **объект реальности** (с полями, которые реально существуют в данных).

**Исключение:** Если фабрики нет — сначала написать фабрику, потом писать тест.

---

### §13.5 Иерархия Истины

Если документация говорит одно, а код говорит другое — **прав код**.
Если код говорит одно, а реальные данные говорят другое — **правы реальные данные**.

```
Runtime Data     ← высший авторитет
     ↓
Code             ← реализация
     ↓
ADR              ← архитектурное решение
     ↓
Documentation    ← описание
     ↓
Assumptions      ← НИЗШИЙ авторитет, запрещено как основание
```

Следствие: если ADR противоречит рантайму — ADR устарел, не рантайм сломан.

---

### §13.6 Археологический Цикл (Archaeology Loop)

Любой архитектурный фикс проходит цикл:

```
Hypothesis        → предположение о причине
     ↓
Archaeology       → PowerShell / print-диагностика / чтение кода
     ↓
Ownership Map     → кто владеет, кто читает, кто пишет
     ↓
Causal Map        → CREATE → READ → TRANSFORM → MATERIALIZE → APPLY → COMMIT → PROJECT → PRESENT
     ↓
Fix               → минимальное изменение
     ↓
Validation        → smoke-test / round-trip / runtime проверка
```

**Запрещённый путь:**
```
Hypothesis → Fix
```

Любой фикс без промежуточных шагов = нарушение §13.

---

### §13.7 Исчерпывающий Домен

§13 применяется ко ВСЕМ доменам ENIGMA без исключения:

- Бой (CombatSubscriber, ImpactEngine, PhysiologyPayload)
- Перемещение (MovementEngine, SpatialService, TraversalState)
- Физиология (BodyState, DecayHandler, Somatic Veto)
- Сериализация (from_legacy, write_to_legacy, StateApplicator)
- Эмоции (EmotionResolution, AffectiveIntegrator, PerceptualKernel)
- Воля (WillpowerGate, IntentPressureResolver, Affect)
- Память (MemoryManager, NarrativeCache, L2)
- Пространство (SpatialRuntime, GraphCompiler, ClusterOccupancy)

Ни один домен не является исключением из Закона Познавательного Обоснования.

---

## 14. LAW OF SINGULAR TIME (Закон Единичного Времени)

**Статус:** Генеральный закон. Применяется ко всем временным контурам симуляции.
**Проблема:** Существование параллельных временных многообразий (kernel time, perception time, UI time) разрушает детерминизм, порождает TICK_CATCHUP баги и делает невозможным replay.
**Решение:** Существует единственное время — `game_time_seconds`, производимое Tick layer. Все остальные "времена" являются либо его проекциями (детерминированными), либо длительностями (не складываются с game-time).

### §14.1 Единственный источник времени
`game_time_seconds` в `TickContext` — единственный авторитет времени в симуляции. 
Всё остальное:
- **Проекции:** `Δ game_time` для кинематики (ETKE_IK_DT), `tick_id` для решений.
- **Длительности:** `render_dt` (для UI), `LLM_latency` (для voice layer). Их нельзя складывать с `game_time_seconds`.

### §14.2 Запрет на параллельные временные многообразия
Запрещено создавать локальные источники времени (clocks, accumulators) в подсистемах, которые пытаются симулировать "своё" время или догонять ядро (ретросимуляция).

### §14.3 Время восприятия (Perception Time)
Ощущение времени NPC не является источником истины. Оно кристаллизуется через `L1Chronicle` как последовательность событий, но не существует как независимая переменная.

---

## 15. LAW OF WALL-CLOCK ISOLATION (Закон Изоляции Реального Времени)

**Статус:** Генеральный закон. Применяется к слою симуляции.
**Проблема:** Проникновение `datetime.now()`, `time.time()`, `time.monotonic()` в вычисления симуляции создаёт недетерминированные параллельные временные оси, ломая replay и создавая баги эластичного времени (BUG-002).
**Решение:** Симуляция изолирована от реального времени. Реальное время допустимо только в инфраструктуре, логировании и UI.

### §15.1 Запрет на wall-clock в simulation layer
Использование `datetime.now()`, `time.time()`, `time.monotonic()` ЗАПРЕЩЕНО внутри:
- `TickOrchestrator`, `LifeEngine`, `DecisionHub`, `MemoryManager`
- `AffectiveIntegrator`, `SpatialService`, `MovementEngine`, `PerceptionEngine`
- `VerbalizationContext`, `TemporalEngine` (кроме `_save_tick` metadata)

### §15.2 Допустимые исключения (Infrastructure Layer)
Использование wall-clock ДОПУСТИМО только для:
1. **Logging/telemetry:** `timestamp` поля в логах/jsonl (не читаются симуляцией).
2. **Persistence metadata:** `updated_at`, `created_at` (не влияют на state).
3. **Infrastructure:** cache TTL (LRU eviction), LLM latency, VRAM monitor, heartbeat.
4. **Sandbox/test:** `drift_laboratory`, benchmarks (намеренно тестируют wall-clock drift).
5. REAL_TIME_BRIDGE: `scene_init.py` (одноразовый мост при загрузке, ADR-047).

### §15.3 Debug-пути — не исключение
Любое "debug" использование wall-clock в симуляции — НЕ исключение. Debug-путь, читающий wall-clock, становится прод-путём при первой ошибке конфигурации. Debug-инструменты живут в `backend/tests/sandbox/` или `diagnostics/`, не в `app/services/`.

## 16. LAW OF BELIEF NON-MUTATION (Закон Не-Мутации Убеждений)

**Статус:** Генеральный закон. Защищает L0 (drives_runtime) от скрытой эрозии через эпистемический слой.
**Проблема:** Если L2.5 (BeliefCrystallizationEngine) получит право мутировать L0, он станет скрытым engine of personality drift, накапливая шум через интерпретации.
**Решение:** Убеждения — это линзы (модификаторы весов), а не гены (скаляры).

### §16.1 Belief = Lens, Not Gene
`CrystallizedBelief` МОЖЕТ:
- Модифицировать `DecisionContext` (веса utility).
- Модифицировать `MemoryManager` (salience пороги).
- Влиять на `InterpretationLayer` (когнитивное искажение).

`CrystallizedBelief` НЕ МОЖЕТ:
- Прямо или косвенно мутировать `drives_runtime` (L0).
- Изменять `body_state` или `psyche` базовые черты.
- Выступать источником `TraitDriftEvent` (убеждения — следствие, а не причина).

### §16.2 Exclusion of Calibration from Mutation Graph
`CalibrationEngine` (ADR-O-211) исключается из каузального графа мутаций. Он не возвращает `drives_updates` для `StateApplicator`. L3 проекция остаётся строго эфемерной (L3-P1).

---

## 17. LAW OF EPISTEMOLOGICAL ORTHOGONALITY (Закон Эпистемологической Ортогональности)

**Статус:** Генеральный закон. Применяется ко всей системе восприятия и симуляции.
**Проблема:** Смешение объективного состояния мира (Reality) и знания наблюдателя о нём (Epistemology) порождает «телепатию», утечку скрытых стейтов в UI и нарушение каузальной замкнутости.
**Решение:** Архитектура делится на две ортогональные оси: Каузальность Мира и Эпистемологию Наблюдателя. Любой потребитель (UI, DM, CDS) является downstream-слушателем и не имеет права читать Reality напрямую.

### §17.1 Пять инвариантов Машины Эпистемологии
Эти инварианты ненарушимы и применяются ко всем будущим расширениям системы:

1. **Закон невозрастания истины:** Ни один слой эпистемологии не может увеличивать объём истины. Он может только терять информацию или преобразовывать её.
2. **Запрет каузального возврата:** `Inference` (выводы) и `Hypothesis` (гипотезы) никогда не изменяют `Reality`. Они создают только ментальные модели.
3. **Изоляция потребителей:** Любой потребитель (DM, Renderer, CDS, Replay) получает только эпистемическое представление (`ObservedFact`, `PerceivedSignal`), а не мир напрямую.
4. **Реляционная сущность восприятия:** `ObservationRelation` моделируется отдельным DTO отношения (observer × target + environment), а не встраивается в объекты мира. Хранит только параметры среды. Запрещено хранить внутри него `npc_id`, `faction`, `mood`.
5. **Единственный мост:** `ManifestationState` является единственным мостом между внутренним состоянием мира и внешне наблюдаемой физикой. После построения он строго immutable (read-only).

### §17.2 Атомарность фактов
`FactExtractor` обязан извлекать только атомарные сущности (`hand_position`, `weapon_visible`, `distance`). 
Составные выводы (например, `hand_on_weapon`) запрещены на уровне извлечения фактов и должны вычисляться в слое `Inference`.

---

### §18. LAW OF SINGULAR EPISTEMIC AUTHORITY (Закон Единой Эпистемической Власти)
Статус: Генеральный закон (S211, vertical slice). Рождён из обнаруженнойдвойной системы убеждений игрока (EpistemicStore vs PlayerBeliefModel).

В ENIGMA может существовать много ПРЕДСТАВЛЕНИЙ знания (projections),но не может существовать много ИСТОЧНИКОВ истины о том, что агент считает.

EpistemicStore (per-agent) — единственный belief substrate для всех агентов(NPC и player). Доменные системы (секреты, квесты, шантаж, расследования,social fabric) читают эпистемическое состояние через проекции(resolver → context → domain mapping) и НЕ хранят собственные belief-копии.

Нарушение = DOUBLE TRUTH эпистемического уровня (класс S206).

DEBT-E1 (пост-slice): Player Epistemic Authority Consolidation —PlayerBeliefModel понижается из authority в projection (6 шагов:read-only → SecretKnowledgeResolver → перенос BLACKMAIL → перенос ACCUSE →перевод consumers → удаление писателей).

---

## §19. LAW OF SINGULAR LLM RUNTIME AUTHORITY (Закон Единого Владения LLM-Runtime)
Статус: Генеральный закон. Рождён из оплаченных инцидентов: дубль llama-server
2026-08-30 (VRAM 96% → 503 на всех NARRATIVE), взаимное разрушение «IPT ∥ pytest ∥ игра»
(исходный мотив TZ-GHOST-1), окно тишины §3.12 РЕЖИМА РАБОТЫ. Полное исследование —
`docs/architecture/LLM_RUNTIME_UNIFICATION_PROPOSAL.md` (карта механизмов §1,
доказанные сценарии разрушения §2.2 A–F).

В ENIGMA может существовать много ПОТРЕБИТЕЛЕЙ llama-server (игра, backend, pytest,
IPT, harness-сценарии), но ровно ОДИН владелец его жизненного цикла.

llama-server — не собственность теста. Тест — КЛИЕНТ LLM-runtime: запрашивает
доступность через единый механизм, честно регистрируется (client label), освобождает
(release). Тест НЕ порождает процесс, НЕ убивает его и НЕ владеет портом.

Нарушение = класс S-конфликтов «взаимное разрушение тестов» (ПРОПОЗАЛ §2.2,
сценарии A–F): atexit-kill переиспользованного сервера, дубль на порту,
KILLER_SPIRIT против живых клиентов.

### §19.1 Запрещено (дублирует и разворачивает §7.21–7.22)
1. Собственный `Popen`/`subprocess` llama-server внутри теста, сценария или скрипта
   (мимо единого механизма).
2. Kill по имени или порту: `taskkill /IM llama-server.exe`,
   `Stop-Process -Name llama-server`, убийство «владельца порта».
3. `atexit`-kill сервера, которым могут пользоваться другие процессы: `atexit`
   клиента делает только `release_lease()` (после этапа 2 ПРОПОЗАЛА — kill только
   при нуле живых HTTP-клиентов).
4. Вторая конфигурация модели/порта: порт и модель — только из
   `app.core.config.settings` (SSOT). Хардкоды `8181`/`8080` и
   `data/runtime_ports` в новых файлах запрещены.
5. Тиражирование IPT-шапки (копипаста `scripts.llm_server_manager` + atexit) в
   новые файлы как способ получить LLM.

### §19.2 Канонический путь (как ОБЯЗАН создаваться LLM-тест)
1. По умолчанию тест LLM-сервер не поднимает вовсе — моки `backend/tests/conftest.py`
   (`mock_model_router`, `initialized_model_pool`). Живой сервер — привилегия, а не база.
2. Тесту нужен живой сервер — единый механизм: фикстура `llm_runtime` /
   `ensure_llm(label="pytest:<nodeid>")` (после этапа 3 ПРОПОЗАЛА); до этапа 3 —
   `scripts.llm_server_manager` через общий spawn-lock, без собственного kill-кода.
   Операционный протокол — `РЕЖИМ РАБОТЫ.md, §3.13`.
3. Клиент именуется (`label`), тест помечается маркером `llm_live` (CI без LLM
   пропускает через существующий exe-guard).
4. Kill/рестарт сервера как часть сценария (доктрина D61) — только через API
   владельца (`/restart` брокера), не собственноручно.

### §19.3 Один владелец — один источник истины
Запрещено вводить конкурирующий механизм управления LLM-runtime или вторую
конфигурацию модели. Структурный аналог §18: одна власть — много проекций;
здесь — один владелец — много клиентов. Нарушение = DOUBLE TRUTH уровня
инфраструктуры (класс S206).
---

## 20. LAW OF TOTAL SIMULATION (Закон Тотальной Симуляции)

### §20.1 Закон Непрерывного Существования (No Despawn)
Запрещены despawn и точечные материализации сущностей. Симулируются все — всегда.
Деградация допустима только по частоте тика: дальние от игрока сущности группируются
в чанки по близости и тикаются реже, но никогда не исчезают и не возникают из пустоты.
Рендер — только видимое (SurfaceLogic считает всех).

### §20.2 Закон Жёсткой Привязки Говорящего (Speaker Binding)
speaker_id привязывается к материализации реплики/события механически — кодом и
контрактом. Надежда на то, что LLM по промпту угадает говорящего, запрещена.

### §20.3 Тик-дисциплина Масштабирования Времени (Time-Scale Discipline)
Множители времени (x12 и любые другие) сжимают гонки между шедулером и обработчиками
переходов — зависание на границе тика почти учебниковый случай. Любое ускорение
обязано сопровождаться проверкой стыков фаз (гипотеза — подтверждать замером).

---

## ПРИЛОЖЕНИЕ: Журнал изменений Устава

# Журнал изменений АРХИТЕКТУРНОГО УСТАВА ENIGMA


## Запись 1 — Burial ExpectationStore (COV-D100; ADR-O-426 §8; вердикт Мастера II.Г) — перенесена из отдельного журнала docs/АРХИТЕКТУРНЫЙ_УСТАВ_изменения.md при объединении журналов (2026-12-15)

- **Ветка/эпоха:** Б / COV-1 Шаг 1, коммит B (burial).
- **Изменённые пункты Устава:**
  1. §3, Фаза 0.5: из каскада удалён шаг «PE Decay (ExpectationStore)». Обоснование: стор мёртв с DEEP-015 (wiring удалён, 0 инстанцирований, memory.db никогда не существовал), decay ни разу не исполнялся; удаление упоминания приводит доктрину в соответствие с фактическим конвейером (§13.5 — рантайм старше документации). Файл expectation_store.py удалён (COV-D100).
  2. §12.5, реестр сериализационных адаптеров: удалена строка ExpectationStore (модуль удалён; рантайм-адаптера не существовало, test_kernel_rng покрывал KernelRNG, не стор).
- **Какой баг лечит:** stale-строки Устава на удалённый модуль; мёртвый код захоронен полностью, без сохранения «на будущее» (вердикт II.Г).
- **Проверка нарушения других пунктов:** нарушений нет — реальный конвейер Фазы 0.5 не менялся (шаг был no-op с DEEP-015); реестр §12.5 остаётся полным для живых адаптеров; §1–§18 не затронуты.
- **Зависимые диаграммы/документы:** architecture/*.yaml — скан скриптом reports/cov1_step_b_burial.py (результат в его выводе); CAUSAL CONTRACT v3.0 §8 содержит то же PE Decay-упоминание — зарегистрировано хвостом COV-11 (строка COV-D100), правка вне данного изменения; roadmap §16 MEM-8 «реанимация expectation-контура DEEP-015» — владелец А (отныне: новый дизайн + регистрация в реестре сторов до использования, ADR-O-426).

## 2026-12-09 — §20 LAW OF TOTAL SIMULATION (добавлен, утверждён Мастером)

**Обоснование (§9 п.1):** §20.1 лечит класс багов «призрак/стаб игрока в покинутых
локациях» (кейс city_gate, PLAYER_GHOST_PURGE) и запрещает будущие «оптимизации»
с despawn. §20.2 — класс багов атрибуции реплик (speaker_id по надежде на промпт).
§20.3 — фиксирует риск гонок шедулера и обработчиков переходов при ускорении времени.

**Проверка конфликтов (§9 п.2):** конфликтов не найдено. Уточняет §3 (фазовая модель)
и §14 (единичное время), не отменяет их; §7 (запреты) дополняется по смыслу.

**Зависимые диаграммы (§9 п.3):** диаграмм, описывающих despawn/спикеров/ускорение
времени, в docs не обнаружено — обновлять нечего.
