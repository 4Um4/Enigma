# path: docs/audits/ADR-470_IMPACT.md
# Назначение: оценка влияния ADR-470 (AMBIENT-SIMS-SEAL — детерминированные
#   ambient-реплики запечатаны; живая речь NPC→NPC только через LLM-канал).
# Зависимости: —
# Основные сущности: —

# ADR-470 IMPACT (заполнено исполнителем, 2026-12-30)

## Корень (доказан кодом)
- `task_scheduler` классификация S216 (567-576): `_has_prop or produces_claim` → canonical, иначе ambient.
- Профили интентов (`intent_profiles.py`): talk/offer_job/call_for_help — `requires_llm=True, produces_claim=False` → БЕЗ proposition падали в ambient → `NpcConversation` (KernelRNG-выбор из `_AMBIENT_PHRASES_*`).
- Итог: живая речь NPC→NPC (talk — главный разговорный интент) исполнялась заготовленными фразами; DialogueExecutor (LLM) не звался. «Монахиня убежала с наёмником» (фраза 92) — то, что видел Мастер в облачках.

## Что изменено
| Слой | Файл | Изменение |
|---|---|---|
| Классификация | backend/app/services/game_loop/task_scheduler.py | `or _requires_llm` → canonical (LLM-интеры всегда живой канал) |
| Гейт (две точки) | там же (submit-классификация + route) | ambient при `not AMBIENT_SIMS_INGAME` → drop с `[AMBIENT_SIMS_SEALED]`; дедуп-ключ сброшен |
| Флаг | backend/app/domain/constants.py | `AMBIENT_SIMS_INGAME` (env unset → False; «1» → True — только тесты канала) |
| Файл-сборник | backend/app/services/execution/npc_conversation.py | шапка-след «ЗАПЕЧАТАНО СПЕЦИАЛЬНО; слой-сборник/учебный материал, не удаляем» |
| Стражи | backend/tests/micro/test_ambient_sims_seal.py | 2 поведенческих (sealed + flag-open) |
| Стражи канала | backend/tests/micro/test_task_scheduler_ambient_determinism.py | 6 переведены на прямую enqueue-подачу (истинный путь) |

## Влияние
- **Бюджет**: LLM-вызовы на talk/offer_job/call_for_help NPC→NPC — НОВЫЙ расход (раньше было «бесплатно» canned-фразами). Ограничители уже есть: 6 спикеров/ход, очередь 20/мин, кулдаун 30 с, backpressure, dedup. Контроль — суточный прогон (замер вызовов) перед дефолт-вердиктом расширения.
- **Правда мира**: реплики NPC→NPC теперь из LLM поверх структурной памяти (EventMemory/контекст) — «фоновый шум» уходит из облачков.
- **Сборник жив**: файл фраз не удалён — учебный материал для будущих НПС-моделей (вербализация Мастера «оставить как сборник шуток или учебный материал»).

## Не изменено
- Fast-path интенты (warn/steal/spread_rumor) — синхронный путь вне гейта (не ambient).
- canonical-конвейер (DialogueExecutor → materializer → npc_spoke → bubbles) — без правок.
- player_reply — отдельный канал (не гейтится).
