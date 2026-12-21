# ADR-O-453 IMPACT — Desire Recall (авторские желания в диалоговой памяти)

Дата: 2026-12-20. Ветка: V.0.5.4.8.9_Снова_память_2. Основание: п.4 ревизии 2026-12-21 (Ориентир-1), условия Мастера на DESIRE.

## Что изменено
- `backend/app/domain/desire.py`: DesireSource.AUTHOR (мини-ADR, закрытый реестр ADR-O-349; origin_ref=chronicle:<entry_id> — AUTHOR это происхождение, не бессмертие); is_desire_question() + _DESIRE_Q_ROOTS — лексика вопроса о мечтах в домене желаний.
- `backend/app/domain/chronicle.py`: EntryKind.FANTASY_SEED, CauseKind.DESIRE (причинная связь канон-записей Ж-1б -> Ж-1а).
- `backend/app/services/chronicle/chronicle_seeder.py`: build_seed_desires (канон -> Desire, AUTHOR-provenance) + build_seed_memories (desire 0.7 / fantasy 0.5, теги, day из historical_age; born_tick=0).
- `backend/app/services/npc/npc_loader.py`: идемпотентный посев в _apply_chronicle_seed_to_dict — гейт «beliefs пуст И narrative_cache пуст», повтор не сбрасывает runtime.
- `backend/app/services/execution/dialogue_executor.py` (lived-блок): буст desire(+3)/fantasy(+2) только при is_desire_question(_lived_query); вне вопроса — инертность.
- Канон: maid_lusya (Ж-1а escape/юг 0.6, Ж-1б EVENT копит деньги causes->DESIRE, Ж-2а safety 0.5, Ж-2б BELIEF_SEED guild_deal — вне реестра, честный SKIPPED, Ж-2в career 0.4), guard_borko (Ж-4 FANTASY_SEED — только память).
- Контракты (c114d432): test_cch_seed_provenance — dual-реестр (жизненные legacy / авторские chronicle); test_cch8 test_9 — на живой канон Люси; species Тени=human (вердикт Мастера).

## Домены
memory/desire — затронуты (новый источник происхождения, новая дверь recall). fear/trust/pain/will — НЕ затронуты. npc["desires"] — контракт значения (посев), не структуры; TemporaryDrive/LifeProject не тронуты (производящий контур desire_generator за флагом DESIRES_ENABLED, исполнитель activity_lifecycle за ACTIVITY_LIFECYCLE).

## Потребители (downstream)
- `activity_lifecycle_service` (читает npc["desires"]): за флагом, каталог только EAT; escape 0.6 — «давление без деятельности» до включения.
- `work_orders/avatar_intent_formation` (читатели желаний): читают тот же посев.
- `dialogue_executor` lived-блок: desire/fantasy всплывают только через дверь классификатора.
- Frontend: не затронут.

## Откат
Revert 24c73f1c (дверь+буст, тесты recall), 70f97523 (AUTHOR/канон-записи/посев), c114d432 (контракты) — поведение до, эталон p4_base остаётся воспроизводимым.

## Тесты
- test_p4_desire_seed 10 passed; test_p4_desire_recall 4 passed (точечно 14 passed).
- Полный micro: 1531 passed / 8 failed — все semlib-golden (фоновый долг Л2, вне зоны ADR).
- rules-эталон: p4_base_a/b MATCH; подшаг 2 инертен (l7==l7b побайтово; compare p4_sub2 vs p4_base_a MATCH).
- Эталон rules сменён p3e_base_a -> p4_base_a: старый снят на незакоммиченном снапшоте мир-данных (боевой lived-пул из мир-кэша), невоспроизводим в чистом git (контроли l7b/l7c + зонд пула).

## Хвосты
1. Live-приёмка п.4 (Люся «о чём мечтаешь?» -> юг; Борко про таверну -> фантазия; чужая тайна закрыта) — следующий шаг.
2. Включение DESIRES_ENABLED и ACTIVITY_LIFECYCLE — по одному на live-прогон, по вердикту Мастера.
3. 8 semlib-golden (долг Л2-примеров SELF_INTRODUCTION) — переснятие по прецеденту 403475cb.
4. Негерметичность к данным (2.15б): rules читает мир-кэш; полный pytest мутирует backend/data/worlds/tavern_silver_wolf — герметизация отдельной задачей.
5. BeliefType-реестр: guild_deal вне реестра — расширение только по вердикту Мастера.
6. Долг primary в шаге 2 не материализуется в реплику (хвост Л5) — _ensure_direct_player_reply/ControlSource.
