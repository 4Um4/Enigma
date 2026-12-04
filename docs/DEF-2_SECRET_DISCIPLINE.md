# DEF-2: Дисциплина секретов NPC (SSOT-контракт)

Статус: ACTIVED (V1). Датировка: сессия PERF/WT/DEF, 2026-12-04.
Доктрина-источник: backend/app/domain/disclosure.py — «Disclosure is a directed
social decision between agents; P5 решает ЧТО, P7 вербализует КАК, LLM НЕ решает».

## Контракт данных профиля (config/npc/individuals/*.json)

| Поле | Назначение | Куда попадает |
|---|---|---|
| `backstory` | ПУБЛИЧНЫЙ фасад: то, что NPC говорит свободно | Промпты: dialogue_executor (`Твоё прошлое:`), post_decision (`Краткое описание твоей натуры:`), scene_outcome_builder (`Биография:`) |
| `private_backstory` | СЕКРЕТЫ: то, что NPC раскрывает только через P5-гейт | НИ ОДИН промпт. Только для будущего P5-механизма раскрытия |
| `origin_events[].is_secret` | Структурные секреты-события (`secret_id`, `known_by`, `hidden_from`) | narrative_cache; подавляются из диалога через `memory_manager.get_suppressed_secrets` |
| `author_notes` | Режиссёрская директива. НЕ ДОЛЖНА называть секрет прямо (эхо-риск 7B) | Промпты (`Важные ограничения:`) |

## Правила для новых NPC (редактор / автор / будущий ИИ-исполнитель)

1. Секреты — ТОЛЬКО в `private_backstory` и/или `origin_events` с `is_secret: true`.
   В `backstory` и `description` секретов быть не должно.
2. `author_notes` формулирует запрет без называния факта («свои тайны не признавай
   добровольно»), а не «никогда не признавайся в связях с гильдией X» — модель
   эхом повторяет названное.
3. После добавления NPC запускать: `python scripts/check_secrets_discipline.py`.
4. Старые сейвы хранят старый `backstory` в npc_dict — расщепление применяется
   с new_game.

## Каналы промптов, читающие backstory (НЕ добавлять сюда private_backstory)

- backend/app/services/execution/dialogue_executor.py (~:600)
- backend/app/services/phases/post_decision.py (~:205, через VerbalizationContext)
- backend/app/services/scene/scene_outcome_builder.py (~:616)
- источник контекста реплик: life_engine.py (~:1121, npc_dict)

## Будущее (P5-гейт)

`private_backstory` + `DisclosureContext` (pressure: QUESTION/ACCUSE/PRESSURE,
pressure_amount) -> DisclosureOutcome (DENY/REDIRECT/HINT/PARTIAL/REVEAL).
До этого момента поведение системы = DENY: секрет физически отсутствует в промптах.