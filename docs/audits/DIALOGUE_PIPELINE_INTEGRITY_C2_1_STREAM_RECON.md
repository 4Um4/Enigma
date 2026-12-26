# Dialogue Pipeline Integrity — C2.1: полнота Speaker Binding на всех путях публикации (READ-ONLY)

> **Статус:** разведка ИСПОЛНЕНА (2026-12-27; задание Мастера: READ-ONLY, production-код не редактировать).
> **База:** HEAD `5a35e64c` (C2 микрофон); micro 1837/0 (1832 C2 + 5 новых доказательств C2.1).
> **Вердикт: Вариант C (гибрид B+C).** SSE/Direct — реальные production-пути (не мёртвый код), но в текущей сборке клиента НЕ используются для игры; NPC-речь на них идёт через общий защищённый слой (обхода C1/C2 в NPC-речи нет); dm-текст на SSE/Direct публикуется и пишется в кампейн-память БЕЗ binding/гигиены — окно обхода инварианта, которое откроется при активации SSE.

## 1. Координаты всех путей публикации ответа игроку

| Путь | Транспорт | Адресат `dialogue_partner` | Binding | Л1/K19-6 гигиена | DM_NARRATED + narrative-журнал | persist_dm_response |
|---|---|---|---|---|---|---|
| REST `/api/game/action` | `routes.py:1052` → `run_turn` | ✔ из payload (`:1049`) | ✔ `game_loop.py:2449` | ✔ `:2425–2448` | ✔ `:2464–2495` | bound-текст ✔ |
| REST `/api/game/turn` | `routes.py:718–728` → `run_turn` | ✔ из ChatTurnRequest | ✔ тот же код | ✔ | ✔ | bound ✔ |
| SSE `/api/game/action/stream` | `routes_stream.py:97` → `stream_turn` | ✗ поле НЕ принимается (`:62–66` — только player/campaign/action/player_position) | ✗ отсутствует | ✗ | ✗ (не публикуется вовсе) | **сырой LLM-текст** `game_loop.py:2750–2757` |
| Direct mode (без HTTP) | `frontend/game_loop_bridge.py:226` → `stream_turn` (сборка SSE-событий в TurnResult) | ✗ нет в сигнатуре `turn(...)` (`:102–112`) | ✗ | ✗ | ✗ | сырой текст, тот же код |

- Сигнатура `GameLoop.stream_turn` (`game_loop.py:2589–2597`): нет `dialogue_partner`.
- `enforce_speaker_binding` импортируется ровно в одном месте: `game_loop.py:2403` (run_turn). В `stream_turn` — отсутствует (тест-доказательство `test_stream_turn_has_no_dialogue_partner_input`).

## 2. Call chain

**REST (доминантный, единственный используемый клиентом):**
`GameScreen worker` → `api_client.send_action(..., dialogue_partner)` (`api_client.py:244–271`, POST `/api/game/action`) → `routes.py:1042–1052` (ChatTurnRequest c dialogue_partner) → `GameLoop.run_turn` → pipeline (NPC-фаза: DialogueExecutor → materializer → NPC_SPOKE → подписчики с гигиеной C1/C2) → «Верный рассказчик» (`game_loop.py:2396–2461`: K19-6 → sanitize → binding) → DM_NARRATED/журнал/снапшот → ChatTurnResponse(partner_silent).

**SSE (`routes_stream.py`):** `POST /api/game/action/stream` → `stream_turn` → pipeline (тот же: NPC-речь защищена общим слоем) → `stream_narrate` токены напрямую клиенту (`:2727–2740`, без binding/гигиены) → `persist_dm_response` сырого текста (`:2750`) → `done` + world_snapshot (`:2766–2779`) → NarrativeExtractor по сырому тексту (`:2782–2801`).

**Direct mode (`game_loop_bridge.py`):** `turn(...)` → сбор событий `stream_turn` в TurnResult (`:225–273`) — та же незащищённая dm-ветка.

## 3. Ответы на вопросы разведки (Этап A)

1. **Production-пути NPC-ответа:** (а) player_reply tasks → DialogueExecutor → Artifact → `dialogue_materializer` → EventBus NPC_SPOKE → подписчики (гигиена C1: meta-гейт, no_valid_response; C2: гвард молчания) — ЕДИНЫЙ слой для всех транспортов (RE-D2 FIX: `stream_turn:2697–2702` вызывает `execute_player_replies_async`, паритет с run_turn); (б) агентные реакции `state.npc_result` → транслируются клиенту (`stream_turn:2712–2719` / `run_turn:2536`); (в) dm-текст (DM-агент) — REST: защищённый путь через run_turn; SSE/Direct: сырые токены.
2. **Точки вызова:** `run_turn` — `routes.py:728`, `routes.py:1052`; `stream_turn` — `routes_stream.py:97`, `game_loop_bridge.py:226`.
3. **SSE-путь до публикации/журнала/снапшота/памяти:** публикация — токены `:2740` (минуя все гейты dm-текста); журнал кампании — `persist_dm_response :2750` (сырой текст); narrative-журнал (DM_NARRATED + append_journal) на SSE отсутствует; снапшот — из pipeline (`done :2778`), dialog_journal без bound-текста; память NPC — только через общий executor-слой (защищён), RCE-экстракция реплик из dm-прозы в STM на SSE отсутствует (асимметрия, не риск инварианта).
4. **Общий ли издательский слой:** NPC-речь — да (доказано тестом `test_sse_npc_speech_uses_shared_publishing_layer`); dm-текст — НЕТ (run_turn имеет «Верный рассказчик», stream_turn — ничего).
5. **Обходы C1/C2:** C1 — не обходится (валидация NPC-реплик в executor — общий слой; DM-текст C1 и на REST не гейтится — не регресс). C2 — **обход существует**: (а) подмена говорящего в токенах не ловится; (б) сырой (возможно, захваченный) текст пишется в кампейн-память; (в) K19-6/Л1-гигиена не применяются (эхо «Имя: *жест*», машинные префиксы идут игроку). Доказательства: `test_sse_dm_text_reaches_campaign_memory_unbound`, `test_sse_done_event_carries_unbound_snapshot`, `test_direct_bridge_turn_has_no_dialogue_partner_input`. Маркер молчания «…»: в память NPC не попадает ни на одном пути (общий гвард `working_memory_tick` + подписчик; DM-«…» на REST — fallback-ветка, на SSE — только кампейн-журнал).

## 4. Почему вариант C (минимальное устранение обхода), а не A/B

- **A неверно:** `stream_turn` — живой production-код: SSE-эндпоинт зарегистрирован (`routes_stream.py:47`), Direct mode вызывает его безусловно (`game_loop_bridge.py:226`), `frontend/api_client.py:542` содержит контрактный метод (сейчас без вызывающих — SSE помечен «Progressive rendering (future)» в `ARCHITECTURE_FLOW_GENERATED.md:1503`). Мёртвым считается только клиентский вызов SSE.
- **B неполон:** общий слой покрывает только NPC-речь; dm-текст — уникальная ветка stream_turn, общего binding там нет.
- **C — минимальный план** (после отдельного разрешения Мастера, НЕ исполнять сейчас):
  1. Вынести блок «Верный рассказчик» (`game_loop.py:2396–2461`) в метод `_apply_speaker_binding(state, req_like, dm_text) -> tuple[str, bool]` (без дублирования логики — один код для обоих путей).
  2. В `stream_turn` применить к ПОЛНОМУ собранному тексту после стрима: `persist_dm_response` — только bound-текст; флаг `partner_silent` — в `done`-событие (для будущего UI).
  3. Принять ограничение транспорта: токены уходят клиенту до binding (стрим нельзя отозвать); инвариант «не в память/не в журнал/не в снапшот» восстанавливается полностью, «не публикуется» — на уровне финальных носителей (журнал/снапшот), токен-стрим — документированное исключение до вердикта Мастера о буферизации.
  4. Опционально: принять `dialogue_partner` в SSE-запросе (`routes_stream.py`) и прокинуть в stream_turn — иначе binding на SSE всегда passthrough (адресат не задан).
  Оценка: ~40–60 строк переноса + 2–3 теста; микрориск низкий (run_turn-поведение не меняется, только ре-факторинг в метод).

## 5. Влияние на C1/C2 и оценка micro

- **C1:** не затронут (executor-слой общий; тесты мета-гейта проходят).
- **C2:** на REST-пути без изменений; зафиксирован документированный обход на SSE/Direct (окно «future»).
- **micro:** 1832 → **1837 passed / 0 failed** (baseline 1808 → +24 C2, +5 C2.1; красных нет; ruff чист).
- Правки этой разведки: только `backend/tests/micro/test_c2_1_stream_binding_recon.py` (5 тестов-доказательств) + журнал/этот документ. Production-код не тронут (READ-ONLY соблюдён).
