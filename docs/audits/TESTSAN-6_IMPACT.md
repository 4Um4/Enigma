TESTSAN-6 [FIX] **IMPACT** (2026-12-26)

## Changed Domains
- `backend/app/services/social/mvp_tavern_controller.py`: `init_campaign` — завершён re-point-блок: `action_compiler._beliefs/_fabric/_faction_tracker` + `confession_parser._beliefs` переподвязаны на свежесозданные трекеры.

## Root Cause (DOUBLE TRUTH)
- `init_campaign` пересоздаёт belief_model/social_fabric/fate_tracker/faction_tracker (фикс двойного вызова new_game), но re-point'ил только `_truth`/`_relationship_store` — под-сервисы держали инстансы из `__init__`: писатель (`process_action → update_from_evidence`) писал в #1, читатель (`controller.belief_model.get_confidence_for_secret`) читал #2 → `belief_conf 0.0` при живом EvidenceLink (strength=1.0).
- Класс: переприсвоение state-полей фасада без re-point держателей = мёртвые ссылки. Прецедент-ловушка для будущих фасадов: re-point обязан покрывать ВСЕ поля потребителей пересозданных сервисов.

## Downstream Consumers
- `MvpTavernController` (MVP-интеграции, end_screen) — писатель/читатель теперь один инстанс.
- `gc11` — приёмка адаптирована под UE-GATE-канон: однозначно речевой ход («скажи X комплимент») вместо составного «подойди И скажи» (резолвился в MOVE с acts=0 → PARTIAL → rules подавлены → V2-RAM пуст). Канон UE-GATE не тронут.

## Runtime Impact
- RAM: 0. Latency: 0 (re-point — присваивание ссылок в init_campaign, вне тиков).

## Tests
- 21/21 pre-existing red закрыты: 14 структурных (TESTSAN-3, eb44b599: фейки executor-пула → _sync_future + rng), 1 dialogue_claims (TESTSAN-4, 4241db95: D8P env-иммунитет), 4 феноменологии (TESTSAN-5, 1e57acea: event_tick/A10), 3 (этот фикс, dc261019).
- Полный контрольный прогон — см. MUTATIONS.

## Rollback
- revert dc261019 (re-point) — вернёт мёртвые ссылки (только для mvp-интеграций).
