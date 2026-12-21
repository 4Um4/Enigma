# ADR-O-452 IMPACT — Speaker Binding (механическая привязка говорящего)

Дата: 2026-12-21. Ветка: V.0.5.4.8.9_Снова_память_2. Основание: п.1 ревизии 2026-12-21 (Ориентир-1).

## Что изменено
- Новый модуль `backend/app/services/verbalization/speaker_binding.py`: чистая функция `enforce_speaker_binding(dm_text, reactions, partner_id, frame_names, scene_positions) -> str`. Контракт: входы не мутируются, при ошибке возвращается исходный текст, все ветки логируются.
- `game_loop.run_turn`: перед `log_turn` и сборкой `ChatTurnResponse` — вселенная имён из `state.npc_result["dm_frame"]` (focus+background) + `npc_positions` сцены (§21.1); `dm_response` проходит гейт; журнал и ответ показывают один текст; `persist_dm_response` получает связанный текст.
- `dm_agent.py`: ранняя версия гейта снята (в точке вызова реакции адресата ещё не существуют; live-проверка: 5 детекций / 0 замен — мёртвая точка).
- `scenario_player.py`: метрика «верный рассказчик» (narrator_ok/hijack/absent, reactions_ok, binding_ok, frame_leak) + сводка в консоль.

## Домены
fear/trust/pain/will/memory/intent — НЕ затронуты. Слой: вербализация/презентация; контракт `ChatTurnResponse.dm_response` (значение, не структура).

## Потребители (downstream)
- Frontend (панель DM, журнал): текст ответа привязан к адресату.
- `dialogue_log` (UX-DLG-LOG): пишет связанный текст.
- `memory_manager.persist_dm_response`: память DM-ответов = связанный текст (повтор-детектор валидатора сравнивает то же, что видит игрок).

## Откат
Revert коммитов гейта (45a9e71f, fe3a8c9c + metric 43fc9587): поведение до, метрика удаляется вместе со сводкой.

## Тесты
- rules-эталон: base_a=base_b MATCH; gate_check2/3/4 = MATCH с base_a (гейт в rules невидим: стаб-фразы без имён).
- live: до гейта 2–5/8 верных (4 прогона) → narr_gate_live3: 6/7, 3 замены, 1 честный пропуск, 1 неопознанный; frame_leaks 0; binding_ok 8/8.
- test_dm_frame 17 passed / 1 skipped; test_game_loop_pipeline green; py_compile + ruff зелёные.

## Хвосты
1. Честное молчание адресата (захват при молчании NPC) — стык D6-C/D3, на вердикт.
2. Негерметичность rules к backend/data (осиротевшие прогоны) — хвост 2.15б.
3. CCH_SEED valence='neutral' у Борко (ac3ef555…) — правка данных/декомпозера.
