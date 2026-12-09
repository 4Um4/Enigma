# SESSION MEMORY — ТЗ Этап 2 World-Centric (перезаписывается на каждом шаге)

Обновлён: БАГ «таверна-панель» закрыт фиксами 1-3 (backend + frontend); ожидается игровая проверка Мастера.
Следующий шаг: отчёт Мастера по проверке; потом Ф3 (мировая координата Agent в World State) / Ф4 (shadow-тик).

## Протокол
Мозг = автор ТЗ + исполнитель; Мастер = ревьюер + руки (PS-блоки); специалист = техревьюер. Один шаг = один блок. locations/*.json — только чтение. НЕ коммитить без команды. HEAD bb5df4bd (V.0.5.4.8.0); чужая сессия закоммитила, ограждение снято, чужие зоны трогаем осознанно.

## Вердикт ревью (одобрено, 5 замечаний в ТЗ v1.2)
Онтология/исполнение/познание разделены; §5.4 индекс только для чанков; §6.3 один писец; §8.4 зоны не догма; §9.3 provenance; §10.2 enforcement не автоматический.

## Чистка docs (исполнена)
УДАЛЕНО: FIX-4; БУДУЩЕЕ.md; ENIGMA_MAP_EDITOR_SMART_VALIDATION.md. АРХИВ: TZ2_v2; Visible_World; Stage_2_5; COUPLING_RATIFICATION; ROADMAP-AUDIT-01; Loop Closure; TRAIT-134 линейка; RE-01_ПЕРЕДАЧА; ПРЕЕМНИК TZ-02; UX-UE-01; Behaviour MASK; AUDIT-BM-01. TZ-EKS остаётся; D-лист не тронут.

## Исполнение world-centric (лог)
- WS1: backend/app/services/world/world_state.py (NEW; WorldStateStore, атомарная запись, agent_states/world_time/transitions) + тест — зелёный.
- WS4: shadow-патч temporal_engine.py — _save_tick зеркалирует sim_tick в World State; reset_campaign сносит data/worlds/<cid>; чтение не изменено. PY-COMPILE-OK.
- БАГ «вижу только NPC таверны при уходе в другой район» — ДИАГНОЗ: metadata.current_location обновляется только в action-пути (routes:1006); /npcs:1222 фильтрует по устаревшему кэшу; idle-Oracle вычислял верную локацию, но не persistировал; фронт слал world_x/world_y только в action.
  - ФИКС-1 (routes.py /npcs): перед фильтром локация пересчитывается Spatial Oracle-ом из player_world_x/y (сцена — проекция мира, микропрецедент Ф3).
  - ФИКС-2 (game_loop.py idle-Oracle): _oracle_loc persistируется в metadata.current_location.
  - ФИКС-3: POST /game/idle_tick/{cid} принимает опциональный payload {world_x, world_y} и синхронизирует метаданные до тика; api_client: BackendContract формирует тело с координатами, HttpGameGateway/Direct/Fallback — pass-through; game_screen._do_idle_tick передаёт _last_world_pos. PY-COMPILE-OK на всех 4 файлах.
  - Проверка Мастера: ходьба к вратам -> ближайший idle-тик -> панель NPC меняется БЕЗ действия игрока.
- ДАЛЕЕ: Ф3 (мировая координата Agent в World State — обобщение player_world_x/y на всех NPC); Ф4 (shadow-тик поверх World State); Ф1 (мёртвый канал adjacency) — теперь доступна.

## Бэклаг
Правило diagnostic fields — к Уставу. Baseline Qwen 56.7% — research. DEF-H — анти-flap. Дубль memory-функций — Ф8. test_spatial_unification_b и 5 красных P4 — до Ф2. Остальное без изменений.

## Точки внимания
- Кириллица в grep нестабильна; PS-паттерны ASCII. Временные скрипты — в корень, удалять в том же блоке. Ошибки .format на шаблонах с f-строками — использовать .replace.
