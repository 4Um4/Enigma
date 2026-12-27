# path: docs/audits/MEMORY_LIVED_CHAIN_IMPACT.md
# Назначение: зафиксировать фактическое влияние пакета сквозного жизненного цикла EventMemory.
# Зависимости: ADR-O-426 migration runner, ADR-O-399 event tick, §4 памяти, EventBus.
# Основные сущности: EventMemory.event_id, last_decay_day, SQLite round-trip.

## Область изменения

Пакет закрывает доказанные разрывы цепочки:

`EventBus publish → finalized event.id + event_tick → DialogueMemorySubscriber → MemoryManager.apply → EventMemory → SQLite → SQLite load → recall → игровое затухание → SQLite save → повторная загрузка`.

Изменения не вводят новый memory store и не меняют числовую формулу decay. Существующая `EventMemory.decayed(game_days)` получает реальную календарную дельту из `memory_day(game_time_seconds)`.

## Причинность и ownership

- EventBus остаётся владельцем финальной identity опубликованного события.
- MemoryManager остаётся единственным владельцем записи EventMemory.
- SQLite `event_memories` остаётся runtime truth.
- `event_id` переносится в EventMemory и сохраняется в существующую v3-колонку.
- `last_decay_day` — cursor применения игрового времени, не время события и не wall-clock.
- Migration v4→v5 backfill-ит `last_decay_day = day`; старые эпизоды не получают ретроспективное затухание.
- Забытые записи остаются в SQLite; read projection не возвращает `FORGOTTEN` в обычный recall.

## Персистентность и rollback

- Одиночный writer и batch writer сохраняют `event_id`, `tick`, `provenance`, `related_claim_ids`, `last_decay_day`.
- Batch UPSERT использует существующую детерминированную формулу `mem_id` для event-derived записи; одинаковые повторы с разными EventBus IDs остаются отдельными строками.
- Schema migration зарегистрирована через ADR-O-426 startup gate; SQLite migration атомарна по контракту общего runner.
- Откат кода без удаления v5-колонки безопасен: старая версия игнорирует дополнительное поле схемы. Обратную миграцию/удаление истории не выполнять.

## Влияние

- DTO: да — добавлены `EventMemory.event_id` и `EventMemory.last_decay_day`.
- Persistence schema: да — `enigma_memory` v5.
- Ownership: нет — существующий owner MemoryManager сохранён.
- Источник истины: нет — SQLite остаётся runtime truth; EventBus identity — источник event_id.
- Pipeline: да — Phase 3 передаёт календарный `memory_day` в существующий decay-вызов.
- Новые веса/коэффициенты: нет.

## Проверки

`tests/micro/test_memory_lived_chain.py` покрывает duplicate events, EventBus identity, tick, write/load, recall, decay, same-day idempotency и restart-like reload через SQLite.

Профильный прогон: 136 passed. Ruff и mypy по затронутым файлам — чисто. `git diff --check` — чисто.
