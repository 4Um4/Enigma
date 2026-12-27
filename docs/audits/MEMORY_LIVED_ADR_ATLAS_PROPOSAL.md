# path: docs/audits/MEMORY_LIVED_ADR_ATLAS_PROPOSAL.md
# Назначение: ПРОЕКТ дополнения Атласа ADR по MEM-пакету «память как жизненный опыт» — на вердикт Мастера.
# Зависимости: docs/audits/MEMORY_LIVED_CHAIN_IMPACT.md (исполненная база), ADR-O-443, ADR-O-426, ADR-O-399.
# Основные сущности: EventMemory.event_id, EventMemory.last_decay_day, enigma_memory v5, Phase-3 decay.

**Статус: ПРОЕКТ (код исполнен, исполнение не меняет статусы ADR — вердикт Мастера)**

Сессия: S453 (2026-12-27). Пакет исполнен сессиями S452→S453 (см. `docs/audits/MEMORY_LIVED_CHAIN_IMPACT.md`);
этот файл — готовый к вставке текст дополнения Атласа + находки, требующие вердикта.

---

## 1. Суть исполненного (по слою истины Code → ADR)

1. **DTO**: `EventMemory.event_id` (str, default `""`) и `EventMemory.last_decay_day` (Optional[int]);
   `decayed()` переносит оба поля.
2. **Схема**: `enigma_memory` v5 — `MEMORY_V5_SPEC` (`backend/app/services/memory/schema_migrations.py`,
   ровно одно объявление), регистрация `register_enigma_memory_v5()` в `backend/app/core/startup_gate.py`;
   миграция `ALTER ADD COLUMN last_decay_day` + backfill `last_decay_day = day`
   (старые эпизоды не получают ретроспективного затухания); классификатор `_classify_enigma_memory`
   возвращает 5 по факту наличия колонки.
3. **Decay**: `MemoryManager.run_decay_if_needed(..., current_game_day=None, npc_ids=(), game_days=None)` —
   RAM-ветка (буферы кампании, per-record курсор `last_decay_day` → fallback `day`)
   + SQLite-ветка per-NPC (load → decayed() → save_event_memories_batch).
   Легаси-совместимость через `game_days=None` сохранена (старые тесты опираются).
4. **Phase 3**: единственный вызов decay в проде — `backend/app/services/phases/memory.py` PRELOAD-блок
   с `current_game_day=memory_day(int(game_time_seconds))` и `npc_ids` из активных NPC.
   Двойной запуск найден и убран предшественником.
5. **V-MEM-01**: маяк поднят до production-фазового пути — событие вторых игровых суток
   (9000 тиков × 10 с = 90 000 с ≥ 86 400) проходит через `execute_memory_phase` (Phase 3, НЕ прямой вызов
   `MemoryManager.apply`) → запись в SQLite с `day == 1`, `tick == 9000`, event identity сохранена.
   XPASS → конвертирован в регресс (§9.9, §9.13 п.2). Контрольный тест: событие первых суток (1000 с)
   остаётся `day == 0` — ось не завышается.

## 2. Правка текущей сессии (S453): пустой снимок NPC не блокирует RAM-ветку

`FIX_SCOPE: 1` (локальный блок в Phase 3).

- **БЫЛО**: PRELOAD-блок гейтил весь вызов `run_decay_if_needed` условием `if _active_ids:`.
- **Проблема**: тик с пустым `ctx.npc_states` (NPC покинули сцену) прерывал decay целиком —
  буферы кампании (включая буферы NPC вне текущего снимка, `get_keys_with_prefix("campaign:")`)
  не затухали, курсор `_last_decay_day` не двигался.
- **СТАЛО**: вызов выполняется всегда; SQLite-ветка по пустому `npc_ids` деградирует в ноль итераций
  (безопасно), RAM-ветка продолжает жить.
- **Регресс**: `tests/test_decay_game_days_stage8.py::test_phase3_empty_npc_list_keeps_ram_decay_alive`
  — проверен RED на старом коде → GREEN на новом.

## 3. Проект записи Атласа (вставить после вердикта; выбор формы — за Мастером)

### Вариант А (рекомендуется): ДОПОЛНЕНИЕ ADR-O-443

> **ДОПОЛНЕНИЕ ADR-O-443 (2026-12-27; пакет «память как жизненный опыт», сессии S452–S453):**
> память о событии несёт полную временную и причинную identity: `EventMemory.event_id`
> (финальная identity EventBus — ADR-O-399; единственный писатель identity — шина) и
> `EventMemory.last_decay_day` (курсор применения игрового времени — не время события и не wall-clock).
> Схема SQLite `enigma_memory` v5 (ADR-O-426-контур: ровно одно объявление `MEMORY_V5_SPEC`,
> регистрация через startup gate; backfill `last_decay_day = day` — старые эпизоды без ретроспективного
> затухания; откат кода без удаления колонки безопасен — старая версия игнорирует поле схемы).
> Decay-вызов един в проде: Phase 3 PRELOAD (`current_game_day = memory_day(game_time_seconds)` —
> единственная ось суток Шага 4.0; `npc_ids` из активных NPC; пустой снимок NPC не блокирует
> RAM-ветку — буферы кампании затухают по per-record курсору). Забытые записи (`FORGOTTEN`) уходят
> из recall-проекции, но остаются в SQLite-истории (runtime truth); read projection `FORGOTTEN` не возвращает.
> Ownership не изменён: MemoryManager — единственный писатель EventMemory; SQLite `event_memories` — runtime truth.
> Домены: memory. Потребители: DialogueMemorySubscriber, DialogueExecutor, working_memory, sqlite_store.
> Прогноз RAM/латентности: +1 str и +1 int на запись (ничтожный расход); decay-вызов идёт по уже существующему
> шву фазы. Откат: revert; v5-колонку не удалять (история живая).
> Регрессионные тесты: `tests/micro/test_memory_lived_chain.py` (сквозная цепь: EventBus identity → подписчик →
> MemoryManager → SQLite → recall → decay → idempotency → restart-like reload),
> `tests/micro/test_memory_v3_migration.py` (v5 backfill), `tests/micro/test_migration_runner.py`,
> `tests/test_decay_game_days_stage8.py` (календарный decay + пустой снимок),
> `tests/vision/test_v_mem_01_day_stamp.py` (V-MEM-01, XPASS → регресс: Phase 3 стемпит день, порог 86 400 с).
> Профильный прогон: 137 passed; vision: 2 passed / 1 xfailed (V-LUCY-01 честно красный).

### Вариант Б: новый ADR-O-464 (если Мастер считает дополнение слишком широким)

То же содержимое под номером ADR-O-464 [STANDARD], Files и тесты — без изменений.

## 4. Находки, вынесенные на вердикт (не чинено — вне зоны пакета)

1. **Provisional-id разрыв spatial-ветки (кандидат в разрывы цепочки ADR-O-399)**:
   `SpatialEventDetector.detect_and_publish` создаёт события `EventDTO.create`
   (provisional id = md5 от `type:source:0.0:0`), публикует их через шину, но в возвращаемый список
   для `ctx.phase_2_events` кладёт ИСХОДНЫЕ объекты — шина финализирует id только в своей копии
   (`event_log`). Phase 3 пишет память spatial-событий с provisional id → `mem_id` в SQLite
   не совпадает с bus-id; два события одного `(type, source)` в один тик имеют ОДИН provisional id.
   Контраст: реплики (NPC_SPOKE) через DialogueMemorySubscriber несут финальный bus-id
   (доказано `test_memory_lived_chain.py`). Требует вердикта: протянуть в Phase 3 финализированные
   события (после `publish` результат `_event_log`/возвращаемый объект) или сменить контракт детектора.
2. **Рудимент Блока 4 Phase 3**: после PRELOAD-вызова (счётчик `_tick_counters` уже на текущем тике)
   второй `run_decay_if_needed` в Блоке 4 — всегда no-op (DECAY_EVERY-гейт). Резонанс в Блоке 4 — живой,
   не тронут. Кандидат на удаление рудимента — отдельным шагом по вердикту.
3. **build_graph.py в дереве отсутствует** — generated topology (`docs/ARCHITECTURE_FLOW_GENERATED.md`)
   руками не редактировалась; `architecture/memory.yaml` (description — схема v5) обновлён и остаётся
   источником; граф регенерируется при восстановлении скрипта.

## 5. Гейты сессии S453

| Гейт | Результат |
|---|---|
| Профильный memory-набор (11 файлов) | 137 passed (136 baseline + 1 новый регресс) |
| `tests/vision -m vision` | 2 passed (V-MEM-01 ×2), 1 xfailed (V-LUCY-01) — < 1 с |
| ruff (3 затронутых файла) | 0 |
| mypy `phases/memory.py` | 0 |
| `git diff --check` | чисто (только EOL-warnings — известный артефакт) |
| RED-проверка регресса | подтверждена на старом коде |
