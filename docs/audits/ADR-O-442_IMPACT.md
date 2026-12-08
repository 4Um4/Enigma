# ADR-O-442 Impact Audit — Global NPC Location Ownership (all_npcs_raw as authoritative global state)

> Детальный аудит ОДНОГО ADR. Единый атлас всех ADR: `docs/ADR (Architecture Decision Records).md`
> Связанные: ADR-O-441 (NPC Runtime Persistence Recovery — восстановление commit → unlock_tick → atomic_commit_all)
> Status: PROPOSED — модель принята, требует теста двух сценариев восстановления

> Файл перезаписан 2026-12-08: оригинал был повреждён (percent-encoded mojibake); содержание восстановлено дословно из декодированного текста и сверено с записью атласа (ADR-O-442).

`ADR-O-442` [STANDARD] **Global NPC Location Ownership — all_npcs_raw as authoritative global state** (S424; PROPOSED)

## Модель владения

| Компонент | Ответственность | Тип состояния |
|---|---|---|
| `all_npcs_raw[npc_id].location_id` | Авторитетное глобальное состояние NPC в работающем процессе | Runtime SSOT |
| `_npc_runtime_locations` | Производный оперативный индекс для быстрого определения локации | Runtime cache |
| `scene_state.npc_positions` | Локальное представление NPC в конкретной сцене | Scene-scoped |
| `runtime:{campaign}` (SQLite) | Долговременная фиксация авторитетного состояния | Persistent SSOT |

Кеш `_npc_runtime_locations` НЕ восстанавливается из persistence (только lazy init через getattr, строки 580, 1301, 1347). После рестарта кеш пуст, приоритет чтений (430) фолбэчит на `all_npcs_raw.location_id`.

## Crash consistency: два сценария

### Сценарий A: падение до unlock_tick
1. TRANSFER обновил `all_npcs_raw.location_id` в RAM.
2. Процесс завершился до `unlock_tick()` (коммита в SQLite).
3. RAM: NPC уже в новой локации; SQLite: NPC ещё в старой локации.
4. Рестарт: загрузчик восстанавливает из runtime (старая локация).
5. **Результат:** NPC возвращается в старую локацию. Это НЕ ghost resurrection, а восстановление последнего подтверждённого состояния мира.

### Сценарий B: падение после успешного unlock_tick
1. TRANSFER обновил `all_npcs_raw.location_id` в RAM.
2. `unlock_tick()` успешно сохранил `all_npcs_raw` в `runtime:{campaign}`.
3. Рестарт: загрузчик восстанавливает из runtime (новая локация).
4. **Результат:** NPC в целевой локации.

## Матрица синхронизации: 4 писателя

Все 4 писателя (Обработка сцены:621, Pending:632, Dwell:1302, Ghost:1348) синхронно обновляют оба поля: `_npc_runtime_locations` + `all_npcs_raw.location_id`.

## BUG-13: позиция префиксована старой локацией

Комментарии 1290-1297: позиция префиксована старой локацией — переносится как есть, target-локация восстанавливает при инжекте. SC-3 не противоречит (сбрасывает позицию при загрузке, но только если префикс не совпадает с `location_id` сцены).

## Критические места для улучшения

1. Удалить дублирование в ghost scan (строки 1399-1400) — HOLD до подтверждения call path.
2. Документировать TRANSFER_STATE_TRANSITION — GO (добавить комментарий к блоку 1287-1317).
3. Тест двух сценариев восстановления — GO (Crash до unlock_tick vs Успешный unlock_tick + restart).

## Rollback

ADR-O-442 — архитектурная модель, не код. Rollback = отклонение модели и возврат к неопределённости владения. Код не меняется, поэтому rollback тривиален.