# path: docs/audits/WORLD_ADJACENCY_01_IMPACT.md
# Назначение: аудит влияния пакета WORLD-ADJACENCY-01 (Ф1+Ф2 WORLD-CENTRIC Этап 2) —
#   закрытие требования хука ADR IMPACT AUDIT (коммит 7ef37c81).
# Зависимости: ТЗ WORLD-CENTRIC ARCHITECTURE — Этап 2 (§5.1–5.2, §6.3, §10.4, §12.1), И-3, И-8.
# Основные сущности: AuthoredAdjacencyEntry (builder+registry), SpatialRegistryBuilder._validate_adjacency,
#   SpatialRegistry.get_authored_adjacency/get_directed_neighbor, MovementEngine._authored_neighbor_locations.

## Что изменено

1. `frontend/map_editor/spatial_registry_builder.py` — Ф2: модель `AuthoredAdjacencyEntry`
   (направленная авторская связь), сбор из location.json при компиляции
   (`_collect_authored_adjacency`), валидация Compile=Contract (`_validate_adjacency`):
   авторская связь без геометрического касания → **ошибка компиляции** (ValueError),
   касание без авторской связи → **предупреждение** («возможна стена»); артефакт
   дополнен полями `authored_adjacency` и `adjacency_validation`.
2. `backend/app/services/spatial/spatial_registry.py` — Ф2: парсинг
   `authored_adjacency` (артефакты до Ф2 — легаси-совместимы, деградация в пусто),
   индекс направленных связей, `get_authored_adjacency(location_id)` /
   `get_directed_neighbor(location_id, direction)`, read-only property `chunks`.
3. `backend/app/services/spatial/movement_engine.py` — Ф1: оба потребителя
   мёртвого scene-канала (`scene_state.get("adjacency")` — писца в app/ не
   существовало никогда) переключены на авторский индекс через
   `_authored_neighbor_locations` (SpatialRegistry.get_or_load; отказ registry →
   пусто, деградация без падения тика).
4. `backend/app/services/tick_orchestrator.py` — Ф2: LOD-соседей
   (`_connected` для `should_tick_fully`) читает из авторского индекса с
   валидацией существования чанка.
5. `frontend/map_editor/campaigns/Open_road/compiled/spatial_registry.json` —
   артефакт пересобран: 4 авторские связи (2 симметричные пары), derived 3
   контакта, validation: errors=0, warnings=1 (city_gate↔market_square —
   касание без авторской связи, «возможна стена»).

## Домены, ownership, источник истины (§5.2, И-3, И-8)

- Домены: spatial (adjacency-владение), movement (cross-loc lookup), world_model (LOD).
- Ownership: **adjacency — единственный автор — редактор** (У4, location.json);
  `spatial_registry_builder` — единственный сборщик/писатель артефакта
  (compile-время); `SpatialRegistry` — read-only проекция; scene_state —
  проекция/кэш (И-3), писца adjacency в сцену не существует (Ф1 закрыт греп-гвардом
  `test_no_scene_adjacency_reads_in_app`).
- Источник истины: авторские JSON редактора. Derived-контакты registry сохранены
  в артефакте как материал валидации — runtime-потребителей не имеют.
- Boundary-переходы NPC (`graph_compiler._create_boundary_nodes` → boundary_map →
  traversal/event_compiler) уже жили на авторском канале — не тронуты.

## Потребители

- Прямые: `adaptive_tick_loader.should_tick_fully` (через tick_orchestrator:780),
  `movement_engine` cross-loc lookup (2 места), Spatial Oracle/LOD-путь
  (`get_or_load` кэш инвалидируется по mtime — пересборка артефакта подхватывается
  без рестарта).
- Косвенные (без изменений): boundary-переходы, S186-переносы, фронтовый
  `world_context.py` (не читает adjacency).

## Прогноз RAM/латентности тика

- RAM: +1 список направленных связей на артефакт (десятки записей) — ничтожно.
- Латентность: movement cross-lookup читает кэшированный registry (O(1) после
  загрузки) вместо пустого словаря сцены — деградации нет; O(N²) остался только
  в compile-времени (как и было).

## Влияние на поведение

- Ф2: «кто сосед» решает автор, не геометрия: ложные/недостающие соседи из
  касаний больше не влияют на LOD и движение; противоречие авторской связи и
  геометрии — ошибка компиляции (мир не компилируется — §12.1), а не молчаливое
  поведение.
- Ф1: мёртвый scene-канал удалён — наблюдаемость: раньше cross-lookup по
  scene-каналу молча не работал (канал всегда пуст), теперь работает по
  авторским данным (существующее поведение NPC с префиксными целями не меняется).

## Тесты

`backend/tests/micro/test_world_adjacency_01.py` — 11:
TestCompileContract (authored сохранён; авторская без касания → ValueError;
касание без авторской → warning; правка автора → перекомпиляция),
TestRegistryConsumers (направленные соседи; derived не подменяет авторскую;
LOD-список; легаси-артефакт деградирует), TestDeadSceneChannelRemoved
(греп-гвард по app/ + проверка переключения movement), TestFullLifecycle
(сквозной: редактор → компиляция → registry → сохранение/загрузка → правка
автора → перекомпиляция → без расхождений → один писец).

## Регрессия

micro полный 2014 passed / 1 skipped / 1 xfailed / 0 failed; baseline+placement
integrity+snapping 5+12+12 passed; vision 2 passed / 1 xfailed; ruff/mypy 0;
git diff --check чисто. Новых падений относительно baseline — 0.

## Откат

- `git revert 7ef37c81` — возвращается прежняя (мёртвая) семантика scene-канала
  и derived-LOD; артефакт с authored-полями читается старым кодом (лишние ключи
  JSON игнорируются). Обратную миграцию не выполнять.

## Ограничения и остаток (для следующих пакетов)

1. Opening-сущности в редакторе нет: связь «дверь между далёкими областями»
   (У4 без У1) невозможна — автор обязан ставить локации вплотную (Open_road
   соответствует). Введение Opening — будущий формат У4.
2. Формат авторской adjacency — 4 направления; произвольные пары — с Opening.
3. Ф4–Ф8 (тик поверх World state в shadow, enforcement, transitions, LOD-бюджеты,
   Event History) — не начаты, ждут отдельной приёмки Ф1+Ф2 (этот пакет).
4. §10.3: `world_tick.json` живёт до пяти доказательств мирового стора.

## Follow-up (b68febb7, READ-ONLY)

- Якоря [WT] перепроверены на HEAD по правилу §13.8: писцов scene_state — 13
  (ТЗ фиксировало 9; +attention_states, +npc_intents, +environment.time_of_day) —
  карта и gap-анализ для вердикта Ф4/Ф5: `WORLD_CENTRIC_PHASE4_PHASE5_RECON.md`.
- Гигиена: мёртвая константа `_OPPOSITE` удалена; docstring registry
  актуализирован (registry теперь знает direction через authored).
- pbt-регрессия: 11 passed (spatial-свойства не затронуты).
