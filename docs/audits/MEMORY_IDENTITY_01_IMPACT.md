# path: docs/audits/MEMORY_IDENTITY_01_IMPACT.md
# Назначение: аудит влияния пакета MEMORY-IDENTITY-01 (ADR IMPACT AUDIT по хуку коммитов 85833d2b).
# Зависимости: ADR-O-399 (event tick / identity), ADR-O-404 (позвоночник реплики), ADR-O-443 (MEM-инварианты).
# Основные сущности: EventBus.last_published, SpatialEventDetector (возврат финализированных копий).

## Что изменено

1. `backend/app/services/events/event_bus.py` — публичное поле `last_published`
   (объявление :68, запись в `publish` :174 сразу после `_finalize_identity` :173,
   запись в `enqueue_for_tick` :245, сброс в `clear` :273). Расширение шины на один
   канал чтения финализированной копии: EventDTO frozen — id нельзя мутировать на
   месте, контракт `publish` (Закон 2.1.2) не менялся, `_event_log` приватный.
2. `backend/app/services/spatial/spatial_event_detector.py` (:161–189) — после
   публикации возвращает финализированные копии с fail-safe проверкой
   `(type, source)`: совпала — canonical копия шины, нет — provisional издателя.

## Домены, ownership, источник истины

- Домены: memory (write-path event_id/mem_id), events (identity-контракт).
- Ownership: не изменён — EventBus остаётся единственным писателем canonical id
  (`_finalize_identity`, `next_event_identity` — единственный писатель ordinals);
  MemoryManager — единственный писатель EventMemory; `last_published` — канал
  чтения, не второй источник истины.
- Источник истины: SQLite `event_memories` — runtime truth; теперь хранит
  canonical bus-id и для spatial-ветки (раньше — provisional id).

## Потребители

- Прямые: `phases/memory.py` (Phase 3 — получает canonical объекты),
  `MemoryManager.apply` (mem_id/EventMemory.event_id), `claim_bridge.lookup`.
- Косвенные (без изменения поведения): DialogueMemorySubscriber,
  ClaimEventSubscriber, commitment_resolver, integration.py, tick_orchestrator
  (темы), pipeline_runner (перцептивные события — provisional-семантика не тронута,
  в шину не публикуются).

## Прогноз RAM/латентности тика

- RAM: +1 ссылка на EventDTO (шину) на кампанию — ничтожно.
- Латентность: 0 новых вычислений (присвоение готового объекта); ordinals
  растут с прежней скоростью (двойной вызов provider существовал до пакета —
  разбор в S453a, исправление не авторизовано).

## Влияние на поведение

- Исправлен дефект: spatial-события писали память с provisional id, не зависящим
  от тика → mem_id один на все перемещения NPC (каннибализация SQLite-истории).
  После патча mem_id per-tick (canonical в seed) — история движения сохраняется.
- Repro-тесты: `tests/micro/test_memory_identity_01.py` (RED на прежнем коде
  подтверждён), аудит адаптера `tests/micro/test_event_bus_last_published_audit.py`
  (7 проверок: вложенная публикация, неудачная публикация/DLQ, clear,
  enqueue vs publish, одно-поточность — доказательство отсутствия сценария).

## Откат

- `git revert 85833d2b` — возвращает provisional-семантику детектора; SQLite
  записи с canonical id остаются валидными (старая версия игнорирует новый
  формат id как строку). Обратную миграцию не выполнять.

## Связанные материалы

- `docs/audits/MEMORY_LIVED_ADR_ATLAS_PROPOSAL.md` — находка №1 закрыта этим
  пакетом; проект дополнения Атласа (Вариант А — ДОПОЛНЕНИЕ ADR-O-443 / Вариант Б —
  ADR-O-464) ждёт вердикта Мастера.
- `docs/MUTATIONS.md` — S453 / S453a.
- Известное ограничение (не фикс): двойной вызов `next_event_identity` в
  `_finalize_identity` (event_bus.py:107/:113) — разреженность ordinal, уникальность
  не нарушена; кандидат на чистку отдельным пакетом с диф-прогоном replay.
