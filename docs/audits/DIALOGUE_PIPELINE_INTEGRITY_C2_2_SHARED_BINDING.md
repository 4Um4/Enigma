# Dialogue Pipeline Integrity — C2.2: общий Speaker Binding для REST/SSE/Direct — IMPACT

> **Статус:** ИСПОЛНЕНО (2026-12-27; разрешение Мастера: «IMPLEMENTATION AUTHORIZED»).
> **База:** HEAD `7df04841` (C2.1 разведка); baseline micro **1837/0**.
> **Цель:** устранить обход Speaker Binding в DM-повествовании через SSE/Direct, сохранив единую реализацию.

## 1. Изменения

### Этап A — общая точка
- `game_loop.py`: новый метод **`GameLoop._apply_speaker_binding(state, dm_text, partner_id, campaign_id, location, reactions)`** (вставлен перед `run_turn`) — ЕДИНСТВЕННАЯ точка привязки говорящего: сбор вселенной имён (DMFrame + npc_positions, §21.1), K19-6/K19-6.1 чистки, Л1-гигиена (`sanitize_utterance`), `enforce_speaker_binding`. Возврат `SpeakerBindingOutcome` (text/status/reason).
- Блок из `run_turn` (бывший :2472–2539) заменён вызовом общего метода — **вторая реализация не создавалась**; семантика C2 (адресат = говорящий; перехват префиксом и повествованием гасится; чужие реакции в своём канале; молчание = «…»+статус; повествование без адресата легитимно — урок r4) дословно сохранена.

### Этап B — SSE / Direct
- `stream_turn` (`game_loop.py`): новый опциональный параметр **`dialogue_partner: str = ""`** (Этап B.2 — передаётся только если определён вызывающей стороной; отсутствие = валидное отсутствие адресата); после завершения стрима применяется общий Binding к полному тексту; реакции для деградации — `state.npc_result["npc_reactions"]` + player_reply-элементы.
- **Журнал на SSE/Direct восстановлен до паритета с REST:** `DM_NARRATED` + `append_journal(channel="narrative")` — только bound-текст (прежде на SSE не публиковались вовсе); `persist_dm_response` — **только bound-текст** (сырой текст в кампейн-память больше не пишется — обход инварианта C2 устранён).
- `done`-событие: **`dm_response`** (окончательно принятый ответ — результат Binding), **`partner_silent`** (структурный флаг), **`binding`** {status, reason} — Этап B.4.
- NPC-путь не тронут: `execute_player_replies_async` → DialogueExecutor → materializer → NPC_SPOKE → подписчики (общий защищённый слой, Этап B.5).
- `routes_stream.py`: `dialogue_partner` читается из запроса и прокидывается (только если определён клиентом).
- Direct mode: адресат теперь проходит через поддерживаемую цепь `ActionQueue → DirectGameGateway.send_action → GameLoopBridge.turn → stream_turn`; отсутствие адресата по-прежнему остаётся допустимым состоянием (дефолт `""`), но если UI его определил, он не теряется.

### Этап C — контракт потока (без буферизации, транспорт не менялся)
Зафиксирован в коде (`stream_turn`, комментарий-контракт) и в этом документе:
1. Токены до завершения Binding — **предварительный, недоверенный вывод** DM-агента.
2. Непроверенный текст **не записывается** в кампейн-память, журнал, снапшот.
3. После проверки сохраняется только допустимый результат (bound-текст).
4. Невозможность отозвать уже показанные токены — **документированное ограничение текущего SSE-протокола** (буферизация не внедряется).
5. Предварительный поток не выдаётся за принятый ответ: финал — только `done.dm_response`.

## 2. Call chain (единая точка)

- **REST:** `run_turn` → `_apply_speaker_binding` → bound → DM_NARRATED/журнал/снапшот/ChatTurnResponse(partner_silent)/persist.
- **SSE:** `routes_stream.py` (dialogue_partner опционально) → `stream_turn` → стрим токенов (предварительные) → `_apply_speaker_binding` → bound → DM_NARRATED/append_journal/persist → done{dm_response, partner_silent, binding}.
- **Direct:** `game_loop_bridge.turn` → `stream_turn` (без адресата) → та же цепочка; повествование легитимно (r4).

## 3. Тесты (Этап D) — `backend/tests/micro/test_c2_1_stream_binding_recon.py` (обновлён, 7)

| Требование | Тест |
|---|---|
| REST и SSE с заданным адресатом | `test_sse_hijack_bound_in_persist_and_done` (SSE); REST — C2-матрица `test_speaker_binding_c2.py` (19) + общий метод = тот же код |
| Повествование без адресата | `test_sse_narration_without_partner_persists_hygienized` (+ unit-матрица C2) |
| Попытка чужого перехвата | `test_sse_hijack_bound_in_persist_and_done` (живой текст «Торнин Серебряная Луна: …» → persist/done = реплика адресата) |
| Молчание адресата | `test_sse_partner_silence_structured` («…» + partner_silent=True, сырой монолог не persist-ится) |
| Отсутствие сырого текста в persist | оба SSE-теста выше (persisted == bound) |
| Direct mode | `test_direct_bridge_turn_has_no_dialogue_partner_input` (контракт B.2) |
| Сохранность NPC-пути | `test_sse_npc_speech_uses_shared_publishing_layer` (executor-слой задействован, гигиена C1/C2 общая) |
| Детерминизм | rules ×2 (`rules_c22_f1`/`c22_f2`) — **MATCH**; unit-детерминизм в C2-матрице |
| Отсутствие регрессий C1/C2 | полный micro + `test_meta_speech_gate.py` (мета-гейт), `test_speaker_binding_c2.py` (микрофон) — без падений |

Дополнительно: `test_stream_turn_uses_shared_binding_method` — единая точка (binding/гигиена только в `_apply_speaker_binding`, второй реализации нет; сигнатурный контракт B.2).

## 4. Проверки

- **micro:** **1852 passed / 0 failed / 19 skipped / 1 xfailed** (baseline C2.1 1837; в росте также новые тесты параллельной SP-сессии — падений нет, ruff/mypy чисто).
- **Live Scenario 7** (`live_c22live.jsonl`): см. §5.
- **Правки production:** только `game_loop.py` (общий метод + stream_turn), `routes_stream.py` (прокид адресата). Сторож/валидатор/генерация/промпты/память/семантика реакций/транспорт — не тронуты. Словарей запрещённых фраз нет.

## 5. Live Scenario 7 (`live_c22live2.jsonl`, LLM жив — 0 fallback / 0 errors / 0 протечек рамки)

- **Рассказчик:** верен 6/7; «захват 1» — известный артефакт метрики (`tavern_keeper_torn` в её стем-словаре ≠ реальный id `tavern_keeper_tornin`; шаг 12 — dm о молчании Торнина, адресат Торнин — фактически верен); «без автора 2» (шаг 9 «Эй, ты не мог бы отойти…», шаг 13 «'Да'.» — LLM-квирки без чужих имён — НЕ захваты, микрофон не нарушен; зона C5).
- **binding_ok 7/9; reactions 6/9** (шаг 2 — честное молчание Орма «…»; шаг 13 — реакция Орма «Нет. Скоро работы кончится…» на вопрос об ударе — память жива).
- **Память:** 20 уникальных npc_spoke-записей; **0 латиницы**; **1 запись «…»** — третья точка стока: `memory_manager.observe` (`memory_manager.py:400–411`, summary = `payload["text"]`) — универсальный event_memories-механизм (свидетели событий), зона ПАМЯТИ: по запрету C2.2 «не менять память» НЕ правился; для устранения — отдельное согласование (единая точка: гейт `is_silence_text` перед созданием EventMemory или в NPC-фазовом издателе). Гигиена STM/подписчика (C2) работает — через dialogue-стоки «…» не проходит.
- **Деградационный прогон c22live (llama умер в процессе):** 8/9 ходов — «[СИСТЕМА] Движок не ответил — мир ждёт.» (ранний return `_dm_unavailable_response`, `game_loop.py:2045–2090`): persist не пишется (journal_entry_id=""), DM_NARRATED нет — инвариант «невалидное не публикуется/не в память» на пути деградации соблюдён (существовавший до C2 D61-контракт; binding неприменим — это системное сообщение, не речь NPC).

## 6. Оставшиеся ограничения (честный остаток)

1. **Токен-стрим без отзыва:** показанный до Binding токен-поток не отзывается (ограничение SSE-протокола, Этап C). Финальный принятый ответ — `done.dm_response`; клиенты, склеивающие токены, видят предварительный вывод. Буферизация — только отдельным вердиктом Мастера.
2. **«…» в event_memories:** speak-gate (`can_speak=False`) теперь выдаёт структурный `no_valid_response=True`, поэтому materializer не публикует NPC_SPOKE. Обычная LLM-реплика, равная «…» без структурного флага, сохраняется по условию Мастера — настоящее содержательное многоточие автоматически не подавляется. Общий контракт `MemoryManager.apply` не менялся.
3. **Direct-контекст исправлен:** `DirectGameGateway.send_action` и `GameLoopBridge.turn` принимают и прокидывают `dialogue_partner`; отсутствие адресата остаётся допустимым состоянием.
4. **Токен-стрим без отзыва:** показанный до Binding токен-поток не отзывается (ограничение SSE-протокола, Этап C). Финальный принятый ответ — `done.dm_response`; буферизация отложена.
5. NarrativeExtractor на обоих путях экстрагирует из сырого dm-текста (сцена, не память/журнал/снапшот) — существующее поведение, вне скоупа C2.2.
6. RCE-экстракция реплик из DM-прозы в STM на SSE-пути отсутствует (асимметрия памяти, не риск инварианта) — отдельный вопрос.
7. Квирки LLM без захвата (безымянные реплики, «'Да'.», эхо хода) — зона валидатора/C5, микрофон не нарушают.

## 7. Откат

`git revert` коммита C2.2: stream_turn возвращается к сыровому persist (обход), run_turn — к inline-блоку (из истории).
