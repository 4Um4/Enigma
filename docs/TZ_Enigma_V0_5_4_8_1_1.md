# ТЗ. Enigma V.0.5.4.8.1 — P0-стабилизация и ревизия неподключённого кода (в контексте миграции WORLD-CENTRIC)

| | |
|---|---|
| **Продукт** | Enigma V.0.5.4.8.1 (backend 614 модулей, frontend 95) |
| **Адресат** | Архитектор |
| **Дата** | 2026-12-11 (ревизия 2 — сверена с миграцией) |
| **Основание** | AST-аудит «Enigma V.0.5.4.8.1 — список неподключённого кода по приоритету» (далее — «Аудит»); «ТЗ WORLD-CENTRIC ARCHITECTURE — Этап 2» v1.2 (утверждён, исполнение начато); `docs/SESSION_MEMORY_World_Centric_Этап2.md` (журнал исполнения); DEGOD Phase-0 карты game_loop/SSM |
| **Статус** | К исполнению |

---

## 1. Контекст и цели

### 1.1. Миграционный контекст — обязательная вводная

Проект **в активной фазе перехода на глобальный мир** (WORLD-CENTRIC ARCHITECTURE, Этап 2). Это не фон, а рамка, в которой читается весь Аудит: направление движения — **постепенное избавление от старого сценического кода и переезд на World state**. Чистка неподключённого кода подчинена миграции, а не параллельна ей: мы удаляем старое и **не воскрешаем его**, а целевые заделы миграции защищаем.

Состояние исполнения (по ТЗ WORLD-CENTRIC §10.4 и SESSION_MEMORY):

- **Сделано (WS1):** создан `services/world/world_state.py::WorldStateStore` — целевой единственный писец мирового состояния (И-8): `agent_states / world_time / transitions`, атомарная запись (`tmp + os.replace`), хранение `data/worlds/<campaign_id>/world_state.json`.
- **Сделано (WS4):** shadow-зеркалирование `sim_tick` в World state (`temporal_engine.py:192`); при сбросе кампании мировой каталог сносится вместе с остальной персистенцией (`scene_state_manager.reset_campaign_persistence`, вызов из `campaign_lifecycle.py:234`; `world_tick.json` — `campaign_lifecycle.py:469–473`).
- **Сделано (FIX-1..3, FIX-7):** Spatial Oracle пересчитывает локацию в `/npcs`; idle-Oracle персистируется; `payload {world_x, world_y}` в `POST /game/idle_tick`; штамп `payload.location_id := ключ` + heal в `get_scene_state` (split-brain сцены закрыт).
- **Сделано (FIX-6/FIX-8, Ф3-shadow→enforcement, утверждено Мастером §10.2):** зеркалирование `npc_positions` в `WorldStateStore.agent_states` при `save_scene_state` (`scene_state_manager.py:610`) и enforcement мировых позиций при выдаче сцены (`_enforce_world_positions`, `scene_state_manager.py:726`): позиция — из мира, агенты чужих локаций удаляются, протухшие сцены не откатывают мир.
- **Впереди:** Ф1 (гигиена мёртвого канала `scene_state["adjacency"]` → сервис проходимости У3), Ф3-обобщение (мировая координата всех NPC), Ф4 (shadow-тик поверх World state), Ф5 (9 писцов scene_state → один механизм мутаций), Ф6 (transitions/персистенция, S186 → операция над World state), Ф7 (LOD-бюджеты, профиль дальних зон), Ф8 (Event History + epistemic firewall + одна точка записи личной памяти).

Правила миграции, **обязательные и для чистки**:

1. **И-8 — один писец на ключ.** Мёртвые «вторые писцы» подлежат удалению, а не подключению. Двойная запись допустима лишь как один писец в два места.
2. **§10.3 — запрет преждевременного удаления.** Компенсационный слой (S186, `_pending_transfers`, boundary traversal, внешний путь `world_tick.json`, старые писцы scene_state в enforcement-смысле) выводится из эксплуатации **только после пяти доказательств** (эквивалентность трейсов; непрерывность причинности; рестарт-восстановление; полнота Event History; отсутствие двух источников истины). До этого слоя чистка его **не трогает**.
3. **§7.4 — WorldTickEngine не воскрешать** как второй исполнитель; его содержательная роль (проактивные интенты) переезжает в единый пайплайн профилем тика дальних зон (Ф7).
4. **§10.2 — enforcement не автоматический:** новый путь становится авторитетным только по критериям допуска и вердикту Мастера.
5. **scene_state — проекция.** Любое «подключить старый сценический путь» по умолчанию подозрительно: сначала вопрос — не является ли это рельсами целевой архитектуры, и если нет — это кандидат на удаление.

### 1.2. Как читать Аудит через миграцию

Каждый пункт Аудита при разборе классифицируется по миграционному смыслу (метка ставится в таблице решений PR):

| Метка | Смысл | Действие |
|---|---|---|
| **С** (старый путь) | Сценический/дублирующий путь, выпавшая ветка старого дизайна | Удалить после сверки с живым путём (основной исход) |
| **Т** (целевой задел) | Код под утверждённую/предложённую архитектуру (World State, world_model/ADR-O-445, per-agent восприятие, LOD) | Защитить тикетом с фазой Ф1–Ф8; подключение — по фазам; не удалять |
| **К** (компенсация §10.3) | Живой компенсационный слой миграции | Не трогать (в Аудите почти не представлен — слой живой) |
| **X** (нейтральный мусор / dev-инструмент) | Не относится ни к старому, ни к целевому пути | Удалить / вынести в tools/tests |

Итог для архитектора: **«ПОДКЛЮЧИТЬ» в этом ТЗ применяется только к целевым заделам с указанием фазы; для старых сценических путей дефолт — УДАЛИТЬ.** Аудит сам по себе не различает «мёртвое, потому что устарело» и «мёртвое, потому что рельсы будущего» — эту разницу вносит настоящее ТЗ.

### 1.3. Известные факты (задел)

- Минимальные правки A1–A3 уже однократно применялись на копии стенда 8.1 и давали 38 зелёных тестов; их реализуемость подтверждена. Настоящее ТЗ описывает правки самостоятельно; в основную ветку их нужно воспроизвести по этому документу.
- Все корневые причины A1–A6 перепроверены по коду архива V.0.5.4.8.1; ниже — точные файлы и строки.

### 1.4. Цели

1. Закрыть три P0-дефекта рантайма: сброс кампании (`UnboundLocalError: 'Path'`), L1-хроника (`no such table: l1_chronicle_events`), вердикты idle-проекции (`PLAYER_GRAPPLED`).
2. Довести до зелёного три теста: `test_testimony_creates_belief_in_listener` (внутри-тиковый сценарий), `test_lint_mem_anti_bond`, `test_mvp_simulation_validation` (два последних — правка тестов/линтера, код не сломан).
3. Провести управляемую ревизию неподключённого кода по Аудиту **в классификации С/Т/К/X**: для каждого пункта P1–P9 зафиксировать исход и миграционную метку.
4. **Не нарушить миграцию:** ни одно protected-решение не удаляет рельсы World State и не воскрешает сценический путь.

**Не-цели:** изменение геймплейных механик; подключение фич вне roadmap и вне фаз Ф1–Ф8; рефакторинг «заодно»; ускорение миграции за счёт пропуска критериев §10.2/§10.3.

**Критическое ограничение Аудита:** он не видит вычисляемых `getattr` и вызовов по строкам (в `fe/map_editor` — callback-таблицы и вычисляемый dispatch). Перед удалением любого имени обязателен ручной поиск по всему репозиторию: `rg -n "<имя>"` по коду, тестам, скриптам, конфигам и `.md`.

---

## 2. Мастер-план (последовательность для архитектора)

Один пункт = один атомарный PR. После каждого PR — полный прогон тестов. Вехи (полный зелёный прогон + отчёт) — после этапов 2, 5, 9, 11.

| Этап | Что делаем | Состав | Ориентир* | Миграционная привязка |
|---|---|---|---|---|
| 1 | P0-дефекты рантайма | A1 → A2 → A3 | 0.5–1 д | Нейтрально: чиним живой переходный путь сброса |
| 2 | Красные тесты | A4 → A5 → A6 (+A7 уборка отладки) | 0.5–1 д | A5 легализует целевой WorldStateStore |
| 3 | Гигиена базлайна | P9.4, P9.5, P9.1 | 0.5–1 д | Чистый базлайн нужен миграции (shadow-сравнения) |
| 4 | Дубли реализаций | P1 (13 пунктов) | 2–4 д | Дубли старого пути удаляются; миграционные заделы — тикеты |
| 5 | Мёртвые кластеры и модули | P3 (6 кластеров) + P2 (26 модулей) | 3–5 д | world_model, perception — защищены (метка Т) |
| 6 | Мёртвые функции | P4 (56) + P5 | 2–4 д | Пространственные пункты — только после Ф1/Ф2 |
| 7 | Мёртвые методы | P6 (186), группами по владельцу | 2–3 д | Вторые писцы — удалить (И-8); WorldTickEngine — §7.4 |
| 8 | Мёртвые константы | P7 (85) | 1–2 д | — |
| 9 | Test-only API | P8 (118), протокол | 2–4 д | Рельсы Ф3–Ф6 (WorldStateStore и др.) — категория (b), не удалять |
| 10 | Скрипты и конфиги | P9.2, P9.3, P9.6, P9.7 | 1–2 д | Живые мониторы миграции (watch_*) — сохранить |
| 11 | Контроль | Повторный AST-аудит + регресс | 1 д | Отчёт «до/после» с миграционными метками |

\* Оценки субъективные (один исполнитель, без учёта очередей ревью); уточняются после этапа 3.

Почему такой порядок: A1–A2 нельзя делать одновременно с P1.1 (один файл campaign_lifecycle.py); A3 и A5 меняют состав «test-only» списков P8, поэтому P8 разбирают после них; гигиена P9.1/4/5 делается рано, чтобы удаления имели честный зелёный базлайн (он же нужен миграции для shadow-сравнений §10.2); массовые удаления идут от кластеров к методам, чтобы мелочь не мешала видеть структуру.

### 2.1. Правила координации с миграцией (обязательны на всех этапах)

1. **Компенсационный слой §10.3 не трогать:** S186/`_resolve_cross_location_transfers`, `_pending_transfers`, `active_traversals`, boundary traversal, внешний `world_tick.json`, писцы scene_state, находящиеся в enforcement-обороте. Их судьбу решает миграция по пяти доказательствам, не чистка.
2. **Защищённые позиции (метка Т) не удалять**, даже если Аудит показывает «0 вызовов»: методы `WorldStateStore` (P8) — рельсы Ф3–Ф6; world_model-кластер — задел ADR-O-445 (PROPOSED, S428); `perception_engine`/`perceptual_attention_service` — заявленные модули per-agent восприятия (§5.7); LOD-материал (§8). Каждая защищённая позиция получает тикет с фазой.
3. **Пространственные пункты (P4/P6 в `services/spatial/*`, `movement_engine`) — только после Ф1–Ф2** (единый автор adjacency, сервис проходимости У3). Бэклог проекта уже требует: «test_spatial_unification_b и 5 красных P4 — до Ф2». До этого — тикеты, не удаления.
4. **Вторые писцы — удалять, не чинить:** мёртвый метод, дублирующий живой писец (И-8), удаляется после сверки; «дыра» признаётся только если живого писца нет вовсе.
5. **Зоны DEGOD:** `game_loop`, `campaign_lifecycle`, `scene_state_manager` покрыты Phase-0 картами с контрактами и STOP-зонами (`DEGOD_PHASE0_MAP_game_loop.md`, `DEGOD_PHASE0_MAP_SSM.md`). Удаление мёртвых методов в них — отдельные малые PR, перед каждым сверяться с картой: не трогать S9 (write-path), S16 (EPOCH-FINAL: `commit`/`get_last_committed_npcs`), S17 (GAP12), S20 (RE-зона), порядок wiring `__init__`, drain-точки O-399.
6. **Фиксация решений:** таблица PR ведёт три поля — пункт Аудита → исход (удалить/инструмент/тикет) → миграционная метка (С/Т/К/X) со ссылкой на фазу или ADR.

---

## 3. Часть A. Горячие исправления

### A1. P0 — `UnboundLocalError: 'Path'` при сбросе кампании

- **Файл:** `backend/app/services/game_loop/campaign_lifecycle.py`
- **Симптом:** сброс кампании (`new_game`) падает: `local variable 'Path' referenced before assignment`.
- **Корневая причина (проверено по коду):** `Path` импортирован на уровне модуля (строка 12), но внутри метода сброса, в блоке «1.5 S85-NEW-GAME» (строка 253), есть **локальный** `from pathlib import Path`. Из-за него Python считает `Path` локальной переменной всей функции. Если ветка 1.5 не выполняется (`campaign_state` пуст или `find_starting_location` вернул пусто), локальная привязка не происходит, а ниже, в блоке «12b. ЗАЧИСТКА SESSION-MEMORY JSONL» (строки 520, 522), используются `Path(_mem_root)` и `Path("data")` → `UnboundLocalError`.
- **Исправление:**
  1. Удалить строку 253 (`from pathlib import Path` внутри функции) — модульного импорта на строке 12 достаточно.
  2. Проверить, что в файле не осталось других локальных импортов/присваиваний `Path` (`rg -n "Path" campaign_lifecycle.py`: строка 12 и использования).
  3. Просмотреть остальные методы класса на тот же паттерн «локальный импорт затеняет модульный» (не только `Path`).
  4. Регресс-тест: сброс для кампании с пустым `campaign_state` (ветка 1.5 пропускается) завершается без исключений; блок 12b отрабатывает.
- **Миграционная заметка:** сброс — живой переходный путь (миграция расширила его: `reset_campaign_persistence` на шаге 9 → `campaign_lifecycle.py:234`; `world_tick.json` → строки 469–473; мировые данные сносит SSM). Фикс минимальный и не меняет владение. В приёмку добавить: после сброса **data/worlds/<cid> и runtime-база действительно пусты** (WS4-поведение не сломано).
- **Приёмка:** тест зелёный; ручной сброс из UI/CLI не падает; мировые артефакты кампании удалены.
- **Риск:** низкий.

### A2. P0 — `sqlite3.OperationalError: no such table: l1_chronicle_events`

- **Файлы:** `backend/app/services/memory/sqlite_store.py` (метод `delete_campaign`, строки 572–615); таблицы создаёт `backend/app/services/npc/l1_chronicle.py` (`__init__` строки 43–68, `_ensure_loaded` 112–131).
- **Симптом:** сброс кампании падает при очистке памяти: `no such table: l1_chronicle_events`.
- **Корневая причина (проверено по коду):** `SqliteMemoryStore` создаёт при инициализации только 5 базовых таблиц (`entries`, `state_collections`, `memory_crystals`, `experience_traces`, `event_memories`), а `l1_chronicle_events` / `l1_chronicle_archive` — ленивые расширения, которые создаёт только `L1Chronicle` при инициализации с этим стором. При этом `delete_campaign` (строки 591, 593) безусловно выполняет `DELETE FROM l1_chronicle_events / l1_chronicle_archive`. Если сброс происходит раньше, чем хоть один `L1Chronicle` инициализировался на этой БД (свежая БД, первый запуск, тесты), — таблиц нет → крах. Классификация расширений подтверждает `migration_runner.py:389` (`_ENIGMA_MEMORY_EXTENSION_TABLES`).
- **Исправление:**
  1. В `delete_campaign` перед двумя DELETE по L1-таблицам проверять наличие таблиц через `sqlite_master` (`SELECT name FROM sqlite_master WHERE type='table' AND name IN ('l1_chronicle_events','l1_chronicle_archive')`) и выполнять DELETE только для существующих; отсутствующая таблица = 0 строк (`deleted_chronicle/deleted_archive` = 0), лог debug.
  2. **Не** дублировать `CREATE TABLE` в `sqlite_store.py`: DDL принадлежит `l1_chronicle.py`, а проектный линтер `lint_sqlite_registry` (INV-SQLITE-REGISTRY) блокирует незарегистрированные DDL. Владение схемой одним владельцем — обязательный принцип (тот же И-8 в мире данных).
  3. Альтернатива при желании более сильной гарантии: при сбросе дать `L1Chronicle` гарантированно инициализироваться (идемпотентен, `CREATE TABLE IF NOT EXISTS`), но вариант 1 проще и не меняет порядок владения.
- **Миграционная заметка:** L1-хроника — личная история NPC, слой памяти переезжает на мировое хранение по Ф8 (§9.1: «слои инвентаризируются и пере-подключаются к мировому владельцу»). Фикс не должен порождать второй механизм очистки: чистка мирового состояния остаётся за сбросом `data/worlds/<cid>`/runtime (шаг 9), чистка памяти — за `delete_campaign`. В тесты добавить сценарий (в): «легаси»-БД без L1-таблиц — сброс проходит, таблицы принудительно не создаются.
- **Тесты:** (а) свежая БД в `tmp_path` + `delete_campaign` без инициализации L1 — исключения нет; (б) с инициализированным L1 — строки реально удаляются; (в) БД без L1-таблиц — сброс проходит, DDL не навязывается.
- **Приёмка:** все три теста зелёные; сброс на чистой установке не падает.
- **Риск:** низкий; изменений схемы нет.

### A3. P0 — событие `PLAYER_GRAPPLED` без вердикта в idle-проекции

- **Файлы:** `backend/app/services/events/event_types.py:48` (член enum), `backend/app/services/game_loop/idle_event_projection.py` (словари `PROJECTION_EVENT_TYPES` и `EXCLUDED_EVENT_TYPES`), микро-тест «замок полноты» `backend/tests/micro/test_idle_event_projection.py:60`.
- **Симптом:** тип `PLAYER_GRAPPLED` добавлен в `EventType` (вместе с обработкой ввода `player_grapples` в `phase_1_input.py:543, 684`), но в idle-проекции вердикта не получил. Замок полноты (`set(EventType) == PROJECTION_EVENT_TYPES ∪ EXCLUDED_EVENT_TYPES`, «новых EventType без вердикта не бывает») ловит дыру. Проверено скриптом: из 69 членов enum не покрыт ровно один — `PLAYER_GRAPPLED`.
- **Исправление:**
  1. Добавить в `EXCLUDED_EVENT_TYPES` строку `EventType.PLAYER_GRAPPLED: "авторство игрока"` — по образцу соседних физических действий игрока (`PLAYER_ATTACK`, `PLAYER_THREATENS`, `PLAYER_INTERACTS`). Словарь наблюдаемых (`ACTIVITY_OUTCOME`, `THEFT`) не расширять: захват игроком — не наблюдаемая суть idle-активности NPC.
  2. Если по вердикту Мастера захват должен наблюдаться свидетелями — отдельное мини-решение об экстракторе в `PROJECTION_EVENT_TYPES`; по умолчанию — исключение.
  3. Прогнать микро-тест: `pytest backend/tests/micro/test_idle_event_projection.py`.
- **Приёмка:** микро-тест зелёный; полнота enum 69/69.
- **Риск:** минимальный.

### A4. Красный тест `test_testimony_creates_belief_in_listener` — внутри-тиковый сценарий

- **Файл:** `backend/tests/gameplay/test_gc05_testimony_belief_behavior.py` (хелпер `_inject_npc_spoke`, строки 63–92; тест — строки 114–179).
- **Симптом:** тест публикует `NPC_SPOKE` напрямую через `EventBus.publish` **вне тика**; эпистемический конвейер (`ClaimEventSubscriber.on_npc_spoke` → `on_claim_event` → `can_observe` → `BeliefRevisionEngine` → `EpistemicStore`) вне тика больше не формирует belief у слушателя (`guard_borko`), ассерты падают.
- **Миграционная рамка:** эпистемический рельс — факт целевой архитектуры (§9.2/§9.4: EpistemicStore + подписчики — готовая основа firewall; «событие попадает в личную память только при свидетельстве»). Тест обязан проверять **боевой** путь — внутри тика.
- **Исправление:**
  1. Переписать сценарий на внутри-тиковую публикацию. Готовый шаблон — `test_gc05_production_path_testimony.py::_run_scenario`: прогрев `advance_ticks(2)`, затем `advance_ticks(n)` с spies (`NPC_SPOKE`, `COMMUNICATION_CLAIM`) и сидированием предпосылок (`_seed_trust_aggressive`, `_seed_belief`, `_override_guard_disposition`), чтобы `maid_lusya` гарантированно произнесла свидетельство.
  2. Сохранить цель ассертов: после тика(ов) в `_read_epistemic_records(harness, "guard_borko")` появляется запись с proposition `attacked`, subject=`maid_lusya`, object=`player`, confidence > 0.
  3. Прямую инъекцию `_inject_npc_spoke` либо удалить, либо оставить **отрицательным контролем** «вне тика belief не формируется» — это закрепит контракт firewall.
  4. `EventBus.enqueue_for_tick`/`flush_tick_queue` (P6) — кандидаты на удаление, если внутри-тиковой публикации очередь не требуется; решение зафиксировать в A4, исполнить на этапе 7. Сначала убедиться, что это не дубликат будущей LLM-очереди §9.5 (та — отдельная очередь вербализации, не EventBus).
- **Приёмка:** тест зелёный в одиночном и общем прогоне; отрицательный контроль (если оставлен) зелёный.

### A5. Падение `test_lint_mem_anti_bond` — новый класс `WorldStateStore`

- **Файлы:** класс `backend/app/services/world/world_state.py:30` (`WorldStateStore`); линтер `scripts/lint_mem_anti_bond.py` (строка 177 — WARN `non-memory Store class (review)`); тесты `backend/tests/micro/test_lint_mem_anti_bond.py` (`test_t30_baseline_production_empty`), IPT-инвариант `inv_mem_anti_bond`.
- **Симптом:** `WorldStateStore` — целевой «единственный писец состояния мира» (ТЗ WORLD-CENTRIC §6.3, инвариант И-8; создан WS1) — не содержит memory-токена в имени → WARN → базлайн линта не пуст → красный тест. Код не сломан; конфликт нейминга с правилом ADR-O-443 (anti-bond §16.1.12).
- **Решение (рекомендуется вариант 1):**
  1. **Разрешить через allowlist** — так уже легализованы немеморические сторы: `WorldObjectStore` (роль `world_object`), `ReplayStore` (`infra_replay`). Добавить:
     - ключ `("services/world/world_state.py", "WorldStateStore")`;
     - новая роль `"world_state"` в `ALLOWED_ROLES` (семантика: единый писатель состояния мира, не память NPC);
     - статус `"approved"` (ключ не входит в `LEGACY_BASELINE_KEYS`) с полями `adr` и `rationale`, например: `"adr": "WORLD-CENTRIC Etap 2 §6 / I-8"`, `"rationale": "Single-writer world-state substrate (not NPC memory)"`.
     - `LEGACY_BASELINE_KEYS` не менять.
  2. Обновить замороженные тесты `test_t31_allowlist_frozen_keys` и `test_t32_allowlist_frozen_roles` (новый ключ/роль в ожидаемых множествах). `test_t37_legacy_baseline_frozen_keys` не меняется.
  3. Альтернатива — переименовать класс (например, `WorldStateRepository`), но класс продовый и имя закреплено в ТЗ WORLD-CENTRIC; переименование затронет точки вызова (`temporal_engine.py:192`, `scene_state_manager.py:610/:726`) и архитектурный документ. Не рекомендуется.
- **Сопутствующие тикеты (НЕ «консолидация», а развязка двух разных сущностей):**
  1. **`WorldStateStore` — целевой субстрат.** Его методы, помеченные Аудитом как «только тесты» (P8: `get_world_time`, `get_agent_state`, `set_agent_state`, `set_transition`, `clear_transition`, `pending_transitions`), — это **рельсы Ф3–Ф6**: `agent_states`-аксессоры нужны Ф3/Ф4 (shadow-тик; зеркалирование FIX-6 уже пишет через них), `get_world_time` — §6.5 (миграция `world_time` из внешнего `world_tick.json`), `set_transition`/`pending_transitions` — Ф6 (S186 → операция над World state). Защитить тикетами с фазами; **не удалять**.
  2. **`services/simulation/world_state.py::WorldState` — старый сценический слой** (Phase 3B.2: «НЕ заменяет SceneStateManager», обёртка сцены с `recent_events` + `other_locations`, `WorldTokenBudget` 2048 токенов). Живой потребитель — `state/context_builder.py:15` (`get_world_state`); мёртвые методы `record_event/get_recent_events/clear_events` (P6) и константа `PRIORITY_WEIGHTS` (P7). Тикет: при **Ф4** переподключить сборку мирового контекста в `context_builder` на World state (scene→world), после чего старый wrapper и его мёртвые методы удалить. Сливать два класса в один нельзя: у них разные роли (писец состояния vs срез контекста).
- **Приёмка:** `test_lint_mem_anti_bond` зелёный целиком (t30/t31/t32/t37); IPT-инвариант зелёный.

### A6. Падение `test_mvp_simulation_validation` — нереальные id актёров

- **Файлы:** тест `backend/tests/test_mvp_simulation_validation.py::test_insult_updates_relationships_and_chronicle` (строки 106–159); корректное поведение — `backend/app/services/events/npc_dialogue_subscriber.py:253–273`.
- **Симптом:** валидное изменение: подписчик пропускает слушателя, не являющегося актором мира (проверка по реестру NPC-стейтов, лог `non-actor listener … — skip`). Тест оскорбляет вымышленных `npc_a`/`npc_b`, которых нет в реестре → `RelationshipStore` не заводит запись → ассерт «trust упал» падает. Код не сломан.
- **Исправление:**
  1. Заменить id на реальных акторов: спикер `guard_borko`, адресат `maid_lusya` (сверить с ростером фикстуры `game_loop_factory`; при расхождении взять присутствующих).
  2. Обновить ассерты: `get_pair(campaign, "maid_lusya", "guard_borko")` — trust < 0; `l1_chronicle.query_raw("maid_lusya")` — записи есть.
  3. Fail-fast в начале теста: оба id присутствуют в реестре NPC — иначе понятная ошибка, а не загадочный skip.
  4. Негативный кейс: адресат-не-актор (`npc_b`) — подписчик пропускает, записи нет. Закрепляет поведение валидатора контрактом.
- **Миграционная заметка:** боевой путь доверия — `NpcDialogueSubscriber` → `RelationshipStore` (обновление выполняет `StateApplicator`, §7.2); при Ф6 `RelationshipStore` переезжает владельцем в World state (§6.2/§9.3). Тест не должен цепляться к дублям (`Relationship.adjust_trust`, `CharacterProfile.adjust_npc_trust` — P6/P8, кандидаты на удаление на этапе 7).
- **Приёмка:** оба теста зелёные.

### A7. Уборка временной отладочной инфраструктуры (после A1–A6)

`backend/sitecustomize.py` и `tests/tmp_dbg_import_test.py` — отладочные помощники инцидента. После стабилизации: удалить из прод-контура; если диагностическая ценность сохраняется — перенести в dev-инфраструктуру с README. Не оставлять молча.

---

## 4. Часть B. Ревизия неподключённого кода (по Аудиту, в классификации §1.2)

### 4.0. Правила и исходы

Для каждого пункта Аудита фиксируется ровно один исход **и миграционная метка (С/Т/К/X)**:

| Исход | Смысл | Обязательные шаги |
|---|---|---|
| УДАЛИТЬ | Мёртвый код (метка С или X) | grep по всему репо; удалить вместе с тестами-потребителями (тесты переписать или удалить) |
| МИГРАЦИОННЫЙ ТИКЕТ | Целевой задел (метка Т) | Тикет с фазой Ф1–Ф8 или ADR; пометка в docstring; повторный аудит ссылается на тикет |
| DEV-ИНСТРУМЕНТ | Полезен разработке, не игре | Вынести из `backend/app/` в `tools/` или `scripts/` |
| ОСТАВИТЬ+ТИКЕТ | Решение требует roadmap-вердикта | Тикет + пометка в docstring |

Общие правила: (1) grep перед любым удалением; (2) Protocol/DTO проверять не только по вызовам, но и по аннотациям типов; (3) для `fe/` — только ручная проверка (динамический dispatch); (4) один пункт/кластер = один PR с заголовком `[rev] P<№>.<пункт> <имя>`; (5) решения фиксируются в таблице PR: пункт → исход → метка → тикет.

**Новые общие запреты миграционной рамки:** не подключать старые сценические пути «чтобы работало»; не удалять рельсы целевой архитектуры (§2.1, п. 2); не трогать компенсационный слой (§2.1, п. 1); пространственные пункты — после Ф1–Ф2 (§2.1, п. 3).

### 4.1. Этап 4 — P1: дубли и параллельные реализации

Принцип: у каждой операции одна реализация; тесты проверяют боевой путь. Для каждого дубля сначала определить, какой из путей живой, а какой — старый/выпавший (метка С), затем удалить отставший.

| № | Дубль | Исход | Как исполнять |
|---|---|---|---|
| P1.1 | world diff: `services/game_loop/world_diff_io.py` (функции `save_diff_to_disk`/`load_diff_from_disk`, 0 вызовов в проде) vs методы `campaign_lifecycle.py` (:71/:89, вызываются из :111/:117/:372; seam для routes) | УДАЛИТЬ `world_diff_io.py` (С) | Живой путь — методы lifecycle. Grep `world_diff_io`; тесты-потребители переписать на методы. Мёртвый аксессор `CampaignLifecycle.get_diff` (P6) — решить вместе: удалить после grep. Не мержить с A1 (один файл). Механика MVP-диффа (`saves/_world_diffs.json`) — переходный слой: не расширять; судьба окончательно решается при Ф4/Ф6 (мировой персист) |
| P1.2 | `time_advance.py::advance_game_time` не вызывается (вызов в `dm_phase.py:229` закомментирован); боевой писец — `tick_orchestrator._advance_idle_time` (:2781, вызов :656) | УДАЛИТЬ файл + комментарий (С) | Вынесенная копия выпала из контура; время — Хребет 2, целевой владелец `world_time` — World state (WS4-зеркало уже активно, `temporal_engine.py:192`). Удалить файл, убрать закомментированный вызов в `dm_phase.py:229` |
| P1.3 | Два `ErrorInterpreter`: `core/config.py:361` (мёртв) и `services/error_interpreter.py:32` | УДАЛИТЬ из `core/config.py` (X) | `main.py` использует второй; перед удалением grep импортов |
| P1.4 | Два `TemporalContext`: `domain/temporal_specs.py` (не импортируется) и `models/temporal.py` | УДАЛИТЬ `domain/temporal_specs.py` (X) | Актуальный — `models/temporal.py` |
| P1.5 | Два `BodyCapabilities`: `models/contracts.py` (не импортируется) и `domain/traversal.py` | УДАЛИТЬ `models/contracts.py` (X) | Актуальный — `domain/traversal.py` |
| P1.6 | `working_memory_tick.py::run_decay_and_resonance` не вызывается; `phases/memory.py:105–121` упоминает её в комментарии и сообщении об ошибке | МИГРАЦИОННЫЙ ТИКЕТ → решение в Ф8 (С) | Затухание/резонанс личной памяти — скоуп реформы памяти Ф8 (§9: одна точка записи, epistemic firewall). Не подключать одиночным PR. До Ф8: сверить, что фаза 3 делает для затухания сейчас; вводящий в заблуждение комментарий/ошибка в `phases/memory.py` — убрать немедленно (отдельный микро-PR) |
| P1.7 | `TaskScheduler.process_tasks` — только тесты (`test_dialogue_liveness_gate`, `test_intent_liveness_gate`); боевой путь — `execute_pending` | Переписать тесты → УДАЛИТЬ метод (С) | Тесты переписать на `execute_pending` с сохранением ассертов; затем удалить `process_tasks`. Проверить, не станет ли `_UI_TTL_SEC` (P7) мёртвой |
| P1.8 | Персистентность: `json_persistence_adapter.py` — только тесты (вкл. `test_p5_production_save_load`); `PersistencePort.save_npcs` и `SqlitePersistenceAdapter.save_npcs` — только тесты; `migration_runner.register_migrations/validate_registry` не вызываются из прода | (а) УДАЛИТЬ адаптер (С); (б) УДАЛИТЬ save_npcs (С); (в) СВЕРИТЬ с COV-D59/S1 (Т) | (а) Живой персист сцены — SQLite `state_kv` (BUG-PROBE-8/10: `scene:{cid}:{loc}`, `runtime:*`); докстринг «текущий MVP» устарел; мировой слой — `WorldStateStore`. Адаптер не подключать (это было бы шагом назад к JSON-дубликату); тест переписать на SQLite-путь. (б) `save_npcs` — мёртвый второй писец NPC (И-8): NPC персистятся сценой при `unlock_tick`; удалить из порта и обоих адаптеров. (в) Каркас миграций нужен (§6.6: bump `coord_frame_version` = миграции данных): сверить с roadmap (COV-D59/S1 заявляют wiring MigrationRunner исполнённым) — на HEAD: подключен → закрыть пункт; нет → подключить к открытию БД отдельным PR, после A2 |
| P1.9 | EMRL: `SqliteMemoryStore.save_trace/load_traces/save_crystal/load_crystals/save_event_memories_batch` + `models/npc/experience_trace.py`, `memory_crystal.py` — только тесты | МИГРАЦИОННЫЙ ТИКЕТ (Т) либо УДАЛИТЬ | EMRL — материал трека §16 MEM (долговременная автобиографическая память roadmap v4.12). Тикет с решением Мастера: назначить точку вызова в тике (эпик MEM) — иначе удалить модели, методы и тесты. Полуподключённым не держать |
| P1.10 | Reaction-слой: `services/reaction/*`, `npc/domain_phases.py::resolve_reactions`, `npc/reaction_priority.py`; живой — `services/events/reaction_subscriber.py` | Сверить → УДАЛИТЬ дубли (С) | Таблица «тип события → реакция» есть в обеих реализациях. Subscriber покрывает всё → удалить дубли, тесты перенести на subscriber. Уникальное в resolver (приоритеты реакций) — перенести в subscriber до удаления. Один PR на реактивный контур (вместе с P2 `reaction_priority` и P4 `resolve_reactions`) |
| P1.11 | `resolution_engine.py::apply_gap_learning` не вызывается; `ResolutionEngine` — только тесты | ОСТАВИТЬ+ТИКЕТ либо УДАЛИТЬ | Gap-learning заявлен в roadmap → тикет с точкой вызова в NPC-тике (эпик); решения нет → удалить класс, метод и тесты |
| P1.12 | `phases/affective.py::run_phase_9` не вызывается; боевой путь — `run_affective_pipeline` (`tick_orchestrator.py:2914`) и `run_phase_9_integration` (10-фазный тик, `:2904`) | УДАЛИТЬ обёртку `run_phase_9` (С) | Проверено: аффективный слой жив, вызывается из оркестратора напрямую; `run_phase_9` — выпавшая обёртка старого дизайна (комментарий в tick_orchestrator: «Тело метода удалено. Логика перенесена в phases/affective.py»). Удалить функцию, сохранив `Phase9Deps`/`run_affective_pipeline`; grep перед удалением |
| P1.13 | `will.py::compose_pressure_from_tags` не вызывается | Подключить ИЛИ удалить | Найти фактический сборщик давления воли: заменить его вызовом функции или удалить дубль |

### 4.2. Этап 5 — P3 (кластеры) + P2 (модули)

Кластеры — одним PR на кластер.

**P3.1 world_model (Process/Planner, ADR-O-445)** — `services/world_model/*`, `models/world/*`. **Миграционная метка Т.** Это частично исполненный задел под ADR-O-445 (Process-Oriented World Model, PROPOSED, S428; спринты 1–4): слой Process поверх существующих каналов, WorldPlanner, NPCKnowledge. Целевая архитектура, а не мусор. Исход: **МИГРАЦИОННЫЙ ТИКЕТ** — не подключать до вердикта по ADR (реализация до утверждения запрещена правилами проекта), не удалять; пометить docstring «ADR-O-445 PROPOSED (S428)»; при отрицательном вердикте — удалить. Совместимость с Ф7 не проверять кодом сейчас — решение за архитектором ADR.

**P3.2 USL** — `domain/usl.py`, `input/interactive_language_adapter.py`, `chronicle/biography_adapter.py` (потребители — тесты и `scripts/usl2_*`). Ввод планов (roadmap) → `experimental/usl/` вместе со скриптами и тестами; вердикта нет → удалить. (X)

**P3.3 ADR-Net** — DEV-ИНСТРУМЕНТ: `tools/adr/`; `scripts/ci_adr_check.py` подключить в CI (практика ADR ведётся активно) или удалить (см. P9.3). (X)

**P3.4 Replay** — DEV-ИНСТРУМЕНТ: `tools/replay/`. `FakeClock` — в тестовые утилиты (детерминированные часы), иначе удалить; `LLMCache` — подключить к replay или удалить. (X)

**P3.5 Только тесты** — `calibration/superbox_adapter.py`, `chronicle/white_spot_registry.py`, `memory/yaml_export.py`, `npc/act_consumer.py`, `npc/calibration_engine.py`: тестовая инфраструктура в прод-пакете → перенести в `tests/` (fixtures/utils); `calibration_engine` при плановой калибровке — эпик, иначе удалить. (X)

**P3.6** `models/causality_manifest.py` (50 KB) и `scripts/lint_consumer_gap.py` нужны друг другу: оба в `tools/` или оба удалить. (X)

**P2 — решения по модулям:**

| Модуль | Исход (метка) |
|---|---|
| `npc/role_transition.py` (ФАЗА 4-ROLE) | ТИКЕТ (roadmap-фаза заявлена) либо удалить по вердикту; самовольно не подключать |
| `npc/perception_engine.py` + `perception/perceptual_attention_service.py` (+ `behavior_manifestation_service` — живой) | **Т (защищены).** Perception-архитектура жива и подключена (`tick_orchestrator.py:2859–2862`, `phases/integration.py:462–470`: fact_extractor, inference/physics-движки, presentation_assembler); эти два модуля — заявленные, но не врезанные (`npc_tick_pipeline.py:624`: TODO «Фаза 2 / Эпоха 7: Интеграция PerceptionEngine»); `perceptual_attention_service` (PerceptionEvent-бюджет, PlayerPerceptionDTO) — материал per-agent восприятия §5.7. МИГРАЦИОННЫЙ ТИКЕТ с фазой; архитектурный линтер `scripts/lint_perception_architecture.py` из реестра §25 не должен начать падать. Удалять вслепую запрещено |
| `offscreen/world_projection_buffer.py` + `domain/world_projection.py` | **Вердикт Мастера (не подключать).** Буфер сознательно отключён: AUDIT #10 VERDICT=OFF, `_SHADOW_CAUSALITY_DISABLED` (`scene_state_manager.py:1432–1458`); его роль (объективный журнал вне сцены) в целевой архитектуре закрывает Event History Ф8 (§9.3). Тикет: при Ф8 — удалить буфер вместе с пер-тиковым зеркалированием в SSM (мёртвый консюмер `get_last_committed_npcs`, OBSERVATION-7 DEGOD-карты; зона S16 — по вердикту, осторожно); реактивация до Ф8 — только по отдельному решению Мастера |
| `game/physics_validator.py` | Проверить movement-контур (фазы motion/traversal живы): нет потребителя → УДАЛИТЬ (С); заявлен в COV → тикет |
| `memetic/linguistic_integrity_calculator.py` | ТИКЕТ (roadmap меметики §VZ) или удалить |
| `spatial/traversability_evaluator.py` | Вместе с Ф1–Ф2 (метка С с отложенным исполнением): целевая проходимость У3 — производная компиляции (У1+У2+Openings, §5.1), runtime-оценщик вытесняется; удалить после переключения потребителей движения на У3 |
| `avatar_character_registry.py` | Проверить потребность фронта: подключить или удалить |
| `pdf_drop_importer.py` | DEV-ИНСТРУМЕНТ (`tools/`) |
| `cognition/direct_llm_client.py` | DEV-ИНСТРУМЕНТ — тестовый HTTP-клиент llama-server → `tests/scripts/` |
| `domain/behavior.py`, `contracts/life_engine.py`, `models/locomotion.py` | УДАЛИТЬ (X, контракт без потребителей, grep) |
| `domain/temporal_specs.py`, `models/contracts.py` | См. P1.4 / P1.5 |
| `time_advance.py`, `world_diff_io.py` | См. P1.2 / P1.1 |
| `fe/map_editor/editor_launcher.py`, `fe/chronicle_editor/editor_launcher.py` | `game_launcher.py` обходит первый: восстановить единый вход или удалить обойдённые launcher'ы. Редактор — авторская единица мира (§3.5), его судьбу решает roadmap §27 |
| `core/error_logger.py` | Подключить в обработчики ошибок или удалить |
| `core/gpu_probe.py` | Заглушка по docstring («будет вычислять VRAM»): УДАЛИТЬ или тикет |
| `fe/ui_workbench/style_overrides.py`, `fe/ui_workbench/windows/debug_window.py` (CCH-4) | Workbench — зарегистрированное направление (§28): ТИКЕТ; вне ближайших фаз — не подключать и не удалять без вердикта |

### 4.3. Этап 6 — P4 (56 символов) + P5

Базовый порядок: grep → нет ссылок (с учётом аннотаций) → удалить вместе с тестами-потребителями.

**Миграционная привязка (п. 3 §2.1):** пространственные пункты (`spatial_overlay.try_reserve_node`, `spatial_runtime._point_to_segment_dist/is_movement_blocked`, `spatial_runtime.resolve_distance_between_entities` (P5), `movement_engine._extract_location` (P6) и др.) — **исполнять только после Ф1–Ф2**; до того — тикеты (бэклаг проекта: «test_spatial_unification_b и 5 красных P4 — до Ф2»).

Особый контроль (потенциальные регрессии, не мусор):

1. `phase_1_input.py::_publish_raw_action, publish_player_speech` — публикация речи игрока. Проверить, каким путём публикуется ввод сейчас (`publish_classified_player_event` — ре-экспорт G1). Альтернативный путь жив → дубль удалить; путь выпал из контура → восстановить (ввод игрока — живой путь, его потеря = P0-класс).
2. `game/combat_math.py` (initiative, healing, skill_check, saving_throw, CombatGrid) — боёвка: ближайшие версии по roadmap → ОСТАВИТЬ+ТИКЕТ с пометкой; иначе удалить кластер.
3. `npc_loader.py::reload_archetype_for, known_secrets` + `who_knows` (P5) — секреты: направление живо (DEF-2 SECRET DISCIPLINE, `scripts/check_secrets_discipline.py`). Найти актуальную прод-реализацию секретов; дубль удалить; системы секретов нет → эпик или удаление.
4. `api/routes_chronicle.py::ClarifyRequest, LinkCausesResponse` — подключить эндпоинты (функции хроники для UI/редактора) или удалить модели.
5. Protocols: `domain/identity_events.py::L1EventStream`, `models/idle_tick.py::IdleTickHandler` — проверить аннотации; оставить как документацию контракта или удалить (решение архитектора).
6. LLM: `llm/downloader.py::_reporthook`, `provider_manager.get_pool_manager/warm_up_all`, `server_lifecycle._llama_server_reasons` — удалить или подключить (warm-up при старте уместен; с P6-контрактом LLM).

P5 — после решения о судьбе тестов (этап 9): `PassthroughVerifier`, `relationship_dynamics.satisfaction_of` — базовый порядок; `combat_math` — с пунктом 2.

### 4.4. Этап 7 — P6: методы без вызовов (186)

Решение по группе владельца, не по методу.

1. **Контракт LLM** (`get_provider_type`, `stream_complete` у провайдеров; `ModelRouter` — 9 методов; `ProviderManager`/`ModelPool`; `LlamaCppProvider.set_model/set_server_url`): сократить контракт до фактически используемого или подключить потребителей (health-check UI, warm-up, переключение моделей). Рекомендация: сначала сократить; расширять при появлении потребителя.
2. **Экономика** (`models/economy.py::EconomicProfile` ~14 методов, `EconomyTracker`, `NeedEngine._auto_satisfy`, `PsychoEconomy.debug_profile`): экономика не подключена → эпик «экономика» (методы заморозить с тикетом) или удалить кластер. Не держать 20+ мёртвых методов «на вырост» без тикета.
3. **Доверие** (`models/character.py::adjust_npc_trust, record_resist, get_resist_frequency, update_erosion_stage`, `ValueSet.has`, `get_constraint`): боевой путь — `NpcDialogueSubscriber` → `RelationshipStore` (обновление — `StateApplicator`, §7.2); при Ф6 RelationshipStore переезжает в World state (§9.3). Дубли на CharacterProfile → УДАЛИТЬ (С) после сверки с A6; недостающее подключить.
4. **Очередь событий** (`EventBus.publish_many, enqueue_for_tick, flush_tick_queue, get_recent_events, get_subscriber_count`): нужен ли тиковый буфер — решить в A4; не нужен → удалить вместе с тестами. Не путать с LLM-очередью вербализации §9.5 — та строится отдельно.
5. **Тик мира** (`services/world/world_tick_engine.py::should_tick, compute_proactive_decisions`; `phase_2_world_tick.py` — «bypassed»; поле `game_loop._world_tick_engine` — `game_loop.py:259–261`): **вердикт зафиксирован ТЗ WORLD-CENTRIC §7.4 — НЕ воскрешать как второй исполнитель** («не дублирование, а труп»). Содержательная роль (проактивные интенты BLOCK_PATH/SPREAD_RUMOR/TALK и пр.) переезжает в единый пайплайн как **профиль тика дальних зон (Ф7, §8.3)**. Исполнение: тикет Ф7 с извлечением семантики интентов; после оформления профиля — удалить `world_tick_engine.py`, `phase_2_world_tick.py` (bypass-ветку), поле в GameLoop и устаревший комментарий `models/economy.py:443` («WorldTickEngine будет обновлять»). Комментарий в `pipeline_runner.py:164` обновить. До вердикта по Ф7 — не трогать.
6. **Кампании** (`campaign_state_service.py`: `invalidate, update_campaign_name, add_player, get_players, get_player, add_session_summary, auto_detect_category`): проверить REST-маршруты и фронт → подключить; нет → удалить. Учесть FIX-4a (сервис переработан: save теперь честен; методы могли выпасть при этом рефакторинге).
7. **Сейв-путь** (`scene_state_manager.py`): разбирается с картой DEGOD SSM и И-8:
   - `update_npc_position` (:1891) — **мёртвый второй писец** (BUG-PROBE-6: 0 вызовов; движение = мутация `scene_state` в тике `phases/motion`, персист при `unlock_tick`; мировой слой позиций — FIX-6/8). → УДАЛИТЬ (С), не подключать.
   - `_write_campaign_json` — живой персист сцены идёт через `_persistence` (SQLite `state_kv`, единая дверь `save_scene_state`, BUG-PROBE-13/15); JSON-запись — выпавший второй писец → сверить (нет вызовов) → УДАЛИТЬ (С).
   - `_strip_foreign_npcs` — поглощён enforcement'ом FIX-8 (`_enforce_world_positions`, правило 2: удаление агентов чужих локаций) → сверить → УДАЛИТЬ (С).
   - `update_player_target` (ADR-048-гейт), `_select_time_variant` — базовый порядок (grep → удалить; `_select_time_variant` — pure-статик из S12, выносить вместе с картой DEGOD не требуется).
   - `get_last_committed_npcs` — зона S16 (taboo DEGOD) и мёртвый консюмер (WorldProjectionBuffer VERDICT=OFF) → **судьба связана с тикетом P2 WorldProjectionBuffer/Ф8**; самовольно не удалять.
   - `SocialEngine.get_runtime_state/apply_runtime_state` (P8), `LayeredMemory.build_dynamic_context/retrieve_recent` — рестарт-срезы слоёв: целевое решение — Ф6 (рестарт-безопасность §6.4: состояние переживает рестарт через World state). До Ф6 — МИГРАЦИОННЫЙ ТИКЕТ (не подключать самочинно, не удалять); после Ф6 — либо потребляются мировым персистом, либо удаляются.
8. **fe/map_editor и весь fe/** (AssetStore, DataManager, EditorCore, UndoManager, Toolbar, TextInput и др.): ТОЛЬКО ручная проверка (callback-таблицы); AST-отчёт как единственный аргумент недопустим.
9. Остальные группы (Body, Truth, Chronicle, Spatial — с правилом Ф1–Ф2, Verbalization, DTO, fe/render) — базовый порядок. `game_loop._get_character_dict` — кандидат leaf-группы DEGOD; удаление после grep, не в рамках extraction.

### 4.5. Этап 8 — P7: константы без читателей (85)

Для каждой: (а) литерал с тем же значением и смыслом в коде → заменить литерал на константу; (б) значение устарело → удалить константу. `core/constants.py` (27 позиций) — отдельный PR-консолидация. Приватные семейства `_K_*`, `_KEY_*`, `_S_DIAG`, `_MASK_UNLOCKS`, `_AGE_ANCHOR`, `_TRACE_CHANNEL_*` — следы рефакторингов: восстановить использование или удалить. `services/simulation/world_state.py::PRIORITY_WEIGHTS` — удаляется вместе со старым WorldState при Ф4 (см. A5-тикет 2). Осторожно: совпадение значения ≠ совпадение смысла.

### 4.6. Этап 9 — P8: методы/константы, вызываемые только тестами (118)

Протокол: сначала судьба теста, потом метода. Классификация каждого пункта:

- **(a) тест проверяет мёртвый прод-путь** → переписать тест на боевой путь, метод удалить. Пример: `TaskScheduler.process_tasks` (P1.7), `Relationship.adjust_trust/adjust_affection` (после A6).
- **(b) будущий контракт / рельсы миграции** → МИГРАЦИОННЫЙ ТИКЕТ с фазой. **Явно защищаемые:** все методы `WorldStateStore` (`get_world_time` — §6.5; `get_agent_state/set_agent_state` — Ф3/Ф4; `set_transition/clear_transition/pending_transitions` — Ф6; см. A5); `SocialEngine.get_runtime_state/apply_runtime_state`, `LayeredMemory.write_session_memory` — Ф6; `TickOrchestrator.collect_thick_changes` — материал Ф8 (сбор толстых изменений — вход Event History). Docstring помечать `# roadmap: <фаза/тикет>`.
- **(c) тестовая утилита в прод-пакете** → перенести в `tests/`.
- **(d) метод должен вызываться продом, и это не противоречит миграции** → подключить. Кандидат: `LifeEngine.save_npcs` — сверить с живым персистом NPC (сцена → sqlite `runtime:*`); если дублирует — удалить вместе с `PersistencePort.save_npcs` (P1.8б), не подключать.

Особые пункты, связанные с Частью A: `idle_event_projection.EXCLUDED_EVENT_TYPES` (после A3 — прод-используемая); методы `WorldStateStore` (см. выше — не удалять); `SqliteMemoryStore` trace/crystal (P1.9 EMRL — тикет); `models/social.py::Relationship.adjust_trust/adjust_affection` (сверка с боевым путём доверия после A6); замок полноты idle-проекции остаётся микро-тестом.

### 4.7. Этап 10 — P9: мусор и разрывы

1. **Битые импорты тестов (5 мест)** — исправить пути или удалить устаревшие тесты:
   - `backend/tests/Graph.py:16` — `_get_builtin_fallback` нет в `graph_compiler`: восстановить или убрать импорт;
   - `backend/tests/sandbox/SUPERBOX/npc_sandbox.py:206–209` — модулей `market_state/trade_resolver/transaction_engine/traveller` нет: переименованы → поправить; тест устарел → удалить;
   - `backend/tests/sandbox/scenario_causal_traversal.py:21` — `app.models.traversal` → `app.domain.traversal`;
   - `backend/tests/sandbox/SUPERBOX/scenarios/gc_social_test.py:187` — `app.models.intent_dto` не существует → найти актуальное имя;
   - `backend/tests/sandbox/SUPERBOX/scenarios/epistemic_reliability_baseline_test.py:64` — `RelationshipReliabilityProvider` не существует → найти аналог или удалить тест.
2. **108 одноразовых скриптов** (`scripts/s3xx_*/s4xx_*`, `_fix_*/_check_*/_mark_*/_verify_draft`, `probe_*/perf_*/patch_*`, `d2_root_fix*`, `retry_d2_d3`, `revise_c6`, `backend/scripts/patch_prompt_*`, `b4r1_experiment`, `chronicle_audit*`, `crosswalk_canon`, `backend/patch_probe3d.py`, `backend/lint/custom_rules.py`, корневой `apply_p1_03_final.py`) — УДАЛИТЬ (история в git); живые утилиты — в `tools/` с README. Решения вести по реестру §25 roadmap (Scripts & Lint).
3. **28 скриптов, упомянутых только в `.md`** — подключить или убрать упоминания: `ci_adr_check.py` → CI; `check_secrets_discipline.py` → pre-commit; `lint_perception_architecture.py` → CI (защита perception-архитектуры) или архив; `watch_world_state.py`, `watch_campaign_meta.py` → `tools/` — **сохранить**: это живые мониторы миграции (SESSION_MEMORY: используются при игровых проверках; помнить правило «мониторы закрывать при проверках» из-за WinError 5 на `world_state.json.tmp`); остальные по смыслу.
4. **`_update_roadmap_p302.py`** (NUL-байт) — восстановить из git или удалить.
5. **Артефакты** — удалить: `services/game_loop/_regions_to_move.txt`, `backend/mypy_backend_out.txt`, `pytest2_out.txt`, `uvicorn_out.txt`, `uvicorn_err.txt`, `backend/sandbox_chart_*.png`, `sandbox_results.csv`, `deps_compressed.json`, `deps_stats.json`; паттерны в `.gitignore`.
6. **Дубль конфигурации** — `architecture/signal_causes.yaml` и `architecture/authoring/signal_causes.yaml` побайтно идентичны: оставить один (источник — `authoring/`), второй удалить.
7. **`ruff.toml`** — убрать правило для несуществующего `build_graph.py`.

### 4.8. Этап 11 — контрольный

1. Повторный AST-аудит тем же методом: отчёт «до/после» по каждому приоритету **с миграционными метками (С/Т/К/X)**; каждый остаток ссылается на тикет.
2. Полный регресс: весь сьют + ручной смоук кампании (новая кампания → тик → диалог → сейв → сброс → лоад → рестарт-проверка мирового состояния: `data/worlds/<cid>/world_state.json` восстанавливается).
3. Обновить документацию: карта «старый путь → новый путь/удалён», состав `tools/`, CI-набор; синхронизировать находки с SESSION_MEMORY (журнал миграции).
4. Завести тикеты на все ОСТАВИТЬ+ТИКЕТ и МИГРАЦИОННЫЙ ТИКЕТ позиции с привязкой к фазам Ф1–Ф8.

---

## 5. Перекрёстные связи A ↔ B и A ↔ миграция (соблюдать при планировании PR)

| Связка | Правило |
|---|---|
| A2 ↔ P1.8(в) | Фикс A2 первым (existence-guard, без DDL); каркас миграций — отдельный следующий PR |
| A1 ↔ P1.1 | Не мержить в одном PR — один и тот же `campaign_lifecycle.py` |
| A3 ↔ P8 | После A3 `EXCLUDED_EVENT_TYPES` уходит из «test-only» списка — актуализировать таблицу решений |
| A4 ↔ P6 (EventBus-очередь) | Решение об `enqueue_for_tick/flush_tick_queue` зафиксировать в A4; исполнить (или удалить) на этапе 7; не путать с LLM-очередью §9.5 |
| A5 ↔ P8 (WorldStateStore) | Методы `WorldStateStore` — рельсы Ф3–Ф6: тикеты, не удаление. Allowlist A5 — precondition |
| A5 ↔ P6/P7 (старый WorldState) | `services/simulation/world_state.py` — старый срез контекста: при Ф4 переподключить `context_builder` на World state → после этого удалить wrapper, `record_event/get_recent_events/clear_events`, `PRIORITY_WEIGHTS`. Не «консолидировать» |
| A6 ↔ P6/P8 (доверие) | Тест использует боевой путь (`NpcDialogueSubscriber` → RelationshipStore); дубли `Relationship.adjust_trust`, `CharacterProfile.adjust_npc_trust` — судить на этапе 7 |
| P1.7 ↔ liveness-тесты | Сначала переписать тесты на `execute_pending`, потом удалять `process_tasks` |
| P1.10 ↔ P2/P4 | Реактивный контур — один PR |
| P6 (сейв-путь) ↔ FIX-8 | `_strip_foreign_npcs` удалять только после сверки с `_enforce_world_positions` (правило 2 enforcement); `update_npc_position` — мёртвый писец, И-8 |
| P4/P6 (spatial) ↔ Ф1–Ф2 | Удаления в `services/spatial/*`/`movement_engine` — после Ф1–Ф2; до того тикеты |
| P6 (WorldTickEngine) ↔ Ф7 | Удаление трупа — после оформления профиля дальних зон (тикет Ф7); не воскрешать (§7.4) |
| P2 (WorldProjectionBuffer) ↔ Ф8 | Буфер + `get_last_committed_npcs` — по вердикту Мастера при Ф8 (Event History) |
| Чистка ↔ DEGOD | PR в `game_loop`/`campaign_lifecycle`/`scene_state_manager` — сверка с Phase-0 картами (STOP-зоны, контракты, ownership bridge `_tick_scenes/_persistence`) |

---

## 6. Критерии приёмки (Definition of Done)

**Часть A:**

- [ ] Воспроизведение трёх P0 закрыто регресс-тестами: сброс с пустым `campaign_state`; `delete_campaign` на свежей БД; замок полноты enum 69/69.
- [ ] Сброс кампании подтверждённо чистит и мировые артефакты (`data/worlds/<cid>`, runtime-база) — WS4-поведение не нарушено.
- [ ] `test_testimony_creates_belief_in_listener` зелёный (внутри-тиковый сценарий).
- [ ] `test_lint_mem_anti_bond` зелёный целиком (t30/t31/t32/t37), IPT-инвариант зелёный.
- [ ] `test_mvp_simulation_validation` зелёный; негативный кейс «не-актор пропускается» добавлен.
- [ ] `backend/sitecustomize.py`, `tests/tmp_dbg_import_test.py` удалены или оформлены как dev-инфраструктура.

**Часть B:**

- [ ] Каждый пункт P1–P9 имеет зафиксированное решение и миграционную метку (С/Т/К/X) в таблице PR.
- [ ] Ни одна защищённая позиция не удалена (методы WorldStateStore, world_model/ADR-O-445, perception-модули, LOD-материал); каждая — тикет с фазой.
- [ ] Компенсационный слой §10.3 не тронут (S186, `_pending_transfers`, boundary traversal, внешний `world_tick.json`, писцы в enforcement-обороте).
- [ ] Все удаления прошли grep-проверку; `fe/` — ручную проверку; spatial — после Ф1–Ф2.
- [ ] Полный прогон зелёный на каждой вехе (этапы 2, 5, 9, 11).
- [ ] Повторный AST-аудит: счётчики уменьшены; каждый остаток = тикет.
- [ ] `.gitignore`, CI-набор, карта перемещений, SESSION_MEMORY обновлены.

---

## 7. Риски и откаты

- **Чистка противоречит миграции** (удалили рельсы / воскресили сцену): митигируется классификацией §1.2, защищённым списком §2.1 п. 2 и ревью каждого PR по метке.
- **Ложные «мёртвые» из-за динамики** (getattr, строки, callback-таблицы `fe/`): обязательный grep и ручная проверка UI-кода.
- **Удаление test-only API ломает тесты**: протокол P8 — сначала судьба теста, потом метода.
- **Поведенческие расхождения дублей** (P1.1, P1.10): перед удалением сверять поведение; расхождение = регрессия, разбирать отдельно.
- **Нарушение И-8 при «починке»**: правило «второй писец — удалять, не чинить»; любое «подключить» старого писца — стоп-сигнал для ревью.
- **DEGOD-зоны**: удаления в `game_loop`/`SSM` вне контрактов карт (S9/S16/S17/S20, wiring, O-399) — отклонять на ревью.
- **Аудит устарел** (код менялся после V.0.5.4.8.1): каждый пункт перепроверяется на HEAD; таблица решений — по фактам HEAD.
- **Откаты**: каждый PR атомарен (git revert достаточен); вехи — точки невозврата, перед вехой обязательный полный зелёный прогон; миграционные тикеты Ф1–Ф8 — не удаляемый задел, откатывается только вердиктом Мастера.
