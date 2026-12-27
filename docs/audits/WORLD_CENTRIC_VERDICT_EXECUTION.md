# path: docs/audits/WORLD_CENTRIC_VERDICT_EXECUTION.md
# Назначение: исполнение вердиктов Мастера 2026-12-27 (S453d): трассировки FIX-7 /
#   DISTANCE / Ф8 (read-only, пункт 11–13, 10) + реализация Ф4-shadow (пункт 1).
# Зависимости: ТЗ WORLD-CENTRIC Этап 2, WORLD_CENTRIC_PHASE4_PHASE5_RECON.md.
# Основные сущности: reconcile_tick_world (Ф4-shadow), карты трассировок.

Статусы по каждому пункту: VERIFIED / PARTIALLY VERIFIED / PROPOSED / UNVERIFIED.

## Вердикт 11. FIX-7 — трассировка времени сцен (PROPOSED — корень найден, фикс не применён)

Три пути инициализации времени сцены:

| Путь | Координаты | Время |
|---|---|---|
| Ленивый (`ensure_scene_initialized`) | scene_init.py:504–515 | приоритет **preserved → metadata.time_of_day → editor JSON (tavern: 19:00)** → дефолт 12:00 (S-КАУЗ FIX-1) — корректный |
| Reinit из редактора | scene_state_manager.py:902–907 | editor JSON или 12:00 — корректный |
| **S186-создание сцены цели переноса** | **game_loop.py:1513–1532** | **жёстко `"12:00"`** (:1516), затем наследование tick/game_time_seconds/time_of_day из `_active_scene` — **но только при `if _active_scene:`** (:1518) |

**Корень рассинхрона 19:00→12:00**: при создании сцены цели переноса без
активной сцены (`_active_scene` отсутствует) новая сцена остаётся на
`tick=0, game_time_seconds=43200 (12:00)` — при остальном мире на 19:00-оси.
Второй дефект: наследование времени цели из **активной сцены** (:1520–1521)
вместо мировой оси (WorldStateStore) — противоречит Ф3 «мир = истина времени».

**Предложенный фикс (в составе Ф4-shadow, не отдельно)**: при создании сцены
цели — время из WorldStateStore/TemporalEngine (мировая ось), fallback
editor JSON; жёсткий «12:00» убрать. РЕАЛИЗУЕТСЯ В Ф4-SHADOW (см. ниже).

## Вердикт 12. DISTANCE — диагностика пути значения 999.0 (PROPOSED)

- `spatial_runtime.resolve_distance_between_entities` (:104–146) — **мёртвая
  функция**: 0 вызовов в app/ (мёртвый код — кандидат на удаление в Ф5-гигиене).
- 7 живых потребителей дистанции — через `SpatialQueryService`:
  1. `npc_dialogue_subscriber.py:308` (player_distances, дефолт 999.0),
  2. `social_engine.py:412–415`,
  3. `npc_tick_pipeline.py:1057` (distance_player),
  4. `perception_filter.py:104` (distances.get, дефолт 999.0),
  5. `dm_scene_builder.py:97` и `:115` (distance_to_player, дефолт 999.0),
  6. `player_target_extractor.py:933` (spatial_distance < 999.0),
  7. `dm_presentation.py:98/268` (euclidean_distance).
- Источник 999.0: `euclidean_distance` (spatial_runtime.py:96–97) —
  `local_position` отсутствует у сущности в карте позиций.
- Телеметрия уже встроена: `[DIAG_SQ_999]` (spatial_query_service.py:60–62,
  debug_print — печатает a_keys/b_keys/local) и `[DIAG_SQ_CREATE]` (:44).
- **Корень гипотеза (требует живого прогона для VERIFIED)**: с Ф3 позиции в
  мир (WorldStateStore) инжектируются энфорсером; 999 возникает, когда сущность
  в `_npc_positions` без `local_position` (например, NPC вне текущей локации
  или запись без снапа). Подтверждение: живой rules-прогон с grep DIAG_SQ_999.

## Вердикт 13. BUTTERFLY crit7 (VERIFIED — порог в коде; диф-прогон B4 требует окна)

- `REPORT_CONFIDENCE_THRESHOLD = 0.20` — epistemic_context_resolver.py:33.
- История перекалибровки в комментарии :31: 0.25 → 0.20 (BUTTERFLY-01 crit7:
  факт 0.215 не проходил порог 0.22; 0.20 даёт запас на джиттер).
- Потребители: post_decision.py:346/:367, epistemic_context_resolver.py:110.
- Диф-прогон B4 — тяжёлый прогон, требует окна тишины (§11 протокола); read-only
  верификация порога выполнена. Рекомендация Мастеру: вердикт «норма» на основе
  задокументированной перекалибровки либо выделить окно для B4.

## Вердикт 10. Ф8 — read-only трассировка двоек (PARTIALLY VERIFIED)

- Карта двоих писателей: `WORLD_CENTRIC_PHASE4_PHASE5_RECON.md` §6.
- Условие двойки (статический анализ): NPC участвует в hub_event
  (perception-запись :493) И принимает решение по нему с importance (decision-запись
  :1502) — оба event_type = hub_event.event_type, source = hub_event.actor_id.
- Слышащий (hearing-only :375) — одна запись + `continue` (нет decision).
- VERIFIED статически; динамическая трассировка примеров — в живом прогоне
  (правила окна тишины). Универсальный дедуп по тройке — запрещён вердиктом (п.10).

## Вердикт 1. Ф4-shadow — реализация (VERIFIED: поведение не изменено, сверка добавлена)

`backend/app/services/world/tick_world_reconciler.py` — read-only сверка
«сцена vs мир» в конце тика (после commit, до unlock):

- время: `scene_state["game_time_seconds"]` vs TemporalEngine/WorldStateStore —
  расхождение = CDS-лог `[WORLD_SHADOW]`;
- позиции: покрытие `npc_positions` vs WorldStateStore (NPC в мире, но без
  сценической записи / наоборот);
- детерминизм: чистая функция, только логирование, мутаций нет.

Точка встраивания: `tick_orchestrator.py` после `commit_staged` (:800-зона) —
до unlock_tick, под гварды ADR-O-407. Статус: реализовано в этом пакете
(см. коммит), поведение тика не изменено (VERIFIED по построению; живой
rules-прогон — при следующем окне).
