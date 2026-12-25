ADR-410 [STANDARD] **IMPACT** (RECONCILIATION C1, 2026-12-25)

## Changed Domains
- `backend/app/domain/traversal_schema.py`: TraversalProposal + `final_location_id` / `final_node_id` (str, default "" = TARGET_UNKNOWN); build_traversal_dict пишет оба ключа всегда (write-all-read-all §12.2). TRAVERSAL_REQUIRED_KEYS не расширен — legacy-записи без ключей валидны.

## Downstream Consumers
- `movement_engine.py`: оба места создания proposal (_fallback_to_astar :868, _compile_traversal_plan :956) заполняют final_* из intent (I-MV2 final_*; fallback: location_id + target_node_id.split(":")[-1]).
- `event_compiler.py:754`: паритет dual rail — traversal_fields shadow-записи несёт final_*.
- SSM.apply_change (:1105): build_traversal_dict — единственная точка материализации, правок не требует.
- SSM suppress-gate (:1745) и reason-гейты: в C1 не менялись — переход на сравнение final_* в C2.

## Runtime Impact
- RAM: +2 str-поля на proposal/traversal-запись. Latency ~0: сравнений в C1 нет.
- Обратная совместимость: legacy-записи без ключей валидны (validate_traversal_dict не строг к final_*).

## Sandbox Tests
- backend/tests/micro/test_traversal_final_target.py: 5 (перенос финала / пустые-легальны / legacy-валиден / REQUIRED-не-расширен / различие шаг-финал) — зелёные.
- Регресс: test_boundary_transition + test_workplace_affordance + test_sleep_bed_binding — 36 passed.
- test_d3_cross_location_intent_continuity — приёмочный для C2, red и до C1 (трассировка 25.12.2026: t1 транзит room→door_out создан MOVING с заполненными final_*; t2 — S273-supersede безусловно прерывает (reason '+relocation', movement_engine:252), новый proposal отбрасывается no-op-гейтом SSM (:1027, old_position == value), gc удаляет CANCELLED-зомби → active_traversals пуст → вечная переэмиссия без перемещения).

## Rollback
- revert коммита 696cfe47; поля с дефолтами — обратная совместимость без миграции.

## Open (этап C2)
- B1.5 → RECONCILIATION: CONTINUE по строгой паре (final_location_id, final_node_id) / RECONCILE через арбитра / TARGET_UNKNOWN не прерывает.
- SSM no-op-гейт :1027-1032: валидный proposal теряется при old_position == value — починить в C2 (RECONCILE-путь).
