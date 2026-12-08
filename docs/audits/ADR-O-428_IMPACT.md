# ADR-O-428 Impact Audit — UE-Kernel L1 Sibling-Leak Gate (readiness-гейт фиксации L1-хроники)

> Детальный аудит ОДНОГО ADR. Единый атлас всех ADR: `docs/ADR (Architecture Decision Records).md`
> Сиблинг ADR-O-424 «UE-Kernel Readiness Gate — D4» (дифф A той же линии). Источник: ТЗ «ТЗ ПРИЁМНИКУ — UX-UE-01, дифф B (продолжение линии)»; сессия S358.

`ADR-O-428` [FIX] **UE-Kernel L1 Sibling-Leak Gate — readiness-гейт на фиксации L1-хроники** (S358)

## Суть

Sibling-утечка диффа A: player-директивы MOVE/THREATEN/PERSUADE/GIVE фиксировались в L1-хронику при intent_readiness=PARTIAL/FAILED (живой лог тик 41: `[L1_FIXATION] THREATEN` при PARTIAL). Лечение: readiness-гейт на единственном выходе фиксации (commit-блок npc_orchestration); контракт ADR-O-424 расширен на L1-границу; дефолт RESOLVED сохраняет поведение контекстов без intent_resolution. Стрип мёртвого хелпера (остаток недовставленной v1-реконструкции, вызовов 0).

## Taboo

- Фиксация L1-директив при readiness ≠ RESOLVED.
- Тихое подавление (warning обязателен).
- Второй писатель readiness.
- Изменения try-тела commit.
- Фильтр по sem_action вместо readiness (гейт фильтрует готовность, не тип действия).

## Downstream / Ресурсы / Rollback / Sandbox (§3.10)

- Downstream: l1_chronicle + потребители L1.
- Ресурсы: один getattr-гейт на тик; warning только при подавлении.
- Rollback: revert 8c5c3bbb либо точечное снятие гейта (вернуть `if _l1_events:`).
- Sandbox: 7 инвариантов + батарея §5.

## Status

ACTIVE (S358: 7 инвариантов GREEN; UE 56/7xf; IPT 53/0; живая приёмка)

## Files

- `backend/app/services/game_loop/npc_orchestration.py`
- `backend/tests/sandbox/micro/test_ue_d4_l1_sibling_red.py`