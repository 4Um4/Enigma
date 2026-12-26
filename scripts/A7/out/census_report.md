# A7 перепись (ENIGMA-TESTSAN-1 §9.1) — артефакт приёмки

- файлов переписано: 839 (ровно одна метка у каждого — census.csv)
- тест-функций всего: 4426 + unittest-методов: 102 = 4528
- метки: TEST 475, K7 92, K5 3, K6 261, K6_D4_EXCL 8, K1 0
- D1/D2-файлы на HEAD: ОТСУТСТВУЮТ (исполнено)
- под маской без тестов (после D4-1): 19 -> backend/tests/micro/test_canonize_422_contract.py, backend/tests/sandbox/micro/test_player_turn_headless.py, backend/tests/sandbox/micro/test_run_turn_e2e.py, backend/tests/sandbox/phase_a_xray_test.py, backend/tests/sandbox/r2_smoke_test.py, backend/tests/sandbox/SUPERBOX/GLOBAL_Economix_Sandbox_test.py, backend/tests/sandbox/SUPERBOX/player_stress_test.py, backend/tests/sandbox/SUPERBOX/scenarios/behavior_mask_closure_test.py, backend/tests/sandbox/SUPERBOX/scenarios/bm_factorial_test.py, backend/tests/sandbox/SUPERBOX/scenarios/causal_state_test.py, backend/tests/sandbox/SUPERBOX/scenarios/epistemic_runtime_closure_test.py, backend/tests/sandbox/SUPERBOX/scenarios/epistemic_scheduler_closure_test.py
- одноимённые тест-функции (K4-сигнал): 20 имён -> [('test_aa_noop_projection', ['test_r6_causal_slice_hunger.py', 'test_r7_causal_slice_grievance.py', 'test_r8_causal_slice_affection.py']), ('test_cancel_restores_original', ['test_me21_g2_edit_session.py', 'test_me21_g6_metadata.py']), ('test_deterministic', ['test_action_commitment.py', 'test_cognition_modifiers.py']), ('test_hp_double_truth_invariant', ['test_causal_contract_sandboxes.py', 'test_cross_layer_consistency.py']), ('test_l3_ephemeral_invariant', ['test_causal_contract_sandboxes.py', 'test_cross_layer_consistency.py']), ('test_name_property', ['test_combat_subscriber.py', 'test_reaction_subscriber.py'])]

## Сверка классификаций ТЗ с фактом HEAD
- D1/D2 (K1/K2/K3): файлы удалены/починены — совпадает
- D3: дубли-пара r53 удалена (выживший stage8) — тест-функции уникальны среди пары
- D4: 57 сценариев *_scenario.py вне масок; 8 исключений — K6_D4_EXCL (отдельная задача)
- D5: пустая партия (осиротевших нет — обратный скан 2026-12-25)
