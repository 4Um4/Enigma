# ADR-O-448 Impact Audit — Калибровка REPORT_CONFIDENCE_THRESHOLD 0.25 -> 0.20 (report-канал эпистемии)

> Детальный аудит ОДНОГО ADR. Единый атлас всех ADR: `docs/ADR (Architecture Decision Records).md`
> Источник: BUTTERFLY-01 crit7 (аудит B4); коммит 89636d2a (ветка V.0.5.4.7.8_Починяем_4). Снятие [WARNING] ADR IMPACT AUDIT REQUIRED от pre-commit-хука на epistemic_context_resolver.py — по прецеденту S356 / ADR-O-428.

`ADR-O-448` [FIX] **REPORT_CONFIDENCE_THRESHOLD 0.25 -> 0.20 — перекалибровка report-порога эпистемического резолвера** (2026-12-08)

## Суть

BUTTERFLY-01 crit7: факт слуха с confidence 0.215 не проходил порог REPORT_CONFIDENCE_THRESHOLD = 0.25 — знание доставлялось в EpistemicStore, но не использовалось (report_proposition = None). 0.22 недостаточно (0.215 < 0.22); выбрано 0.20 — запас на джиттер. Инвариант REPORT_CONFIDENCE_THRESHOLD (0.20) < CONFIDENCE_THRESHOLD (0.5) сохранён. Сопутствующий TEST-ФИКС 9f25422e: STOLE-тест догнан за A21.2 (bee87a5c — REPORT_PREDICATES осознанно расширен на STOLE/ATTACKED/HELPED). Честная фиксация приёмки: live-диф-прогон B4 не сошёлся — crit7 на HEAD блокируется отсутствием `_epistemic_resolver` на `game_loop._tick_orch` в контуре B4 (единственные точки: tick_utils.py:391; action_consequence_compiler.py через game_loop.py:884-885 — провязка в _compiler, не в orch). Диф-прогон в чистом worktree на HEAD: вердиктные карты 0.25 и 0.20 идентичны (6-fail) — порог не виноват и не достаточен; wiring — внешний хвост эпистемик-трека.

## Taboo

- Поднимать порог выше 0.20 без новой калибровочной сессии (факт 0.215 обязан проходить).
- Нарушение инварианта REPORT_CONFIDENCE_THRESHOLD < CONFIDENCE_THRESHOLD.
- Правка порога без синхронного обновления гипотезы в B4-тесте.
- Считать порог устранением crit7: crit7 закрывается только после wiring `_epistemic_resolver` на `_tick_orch`.

## Downstream / Ресурсы / Rollback / Sandbox (§3.10)

- Downstream: report-канал EpistemicContextResolver, потребители report_proposition (decision_hub).
- Ресурсы: нулевые — константа на модуле, рантайм-структуры не менялись.
- Rollback: revert 89636d2a (порог обратно 0.25).
- Sandbox: micro report_channel 4 passed (9f25422e); IPT 59/0 зелёный; B4-приёмка формально открыта (внешний хвост wiring + LLM auto-start flaky).

## Status

IMPLEMENTED (89636d2a: порог 0.20; live B4-приёмка отложена — wiring `_epistemic_resolver`, LLM auto-start flaky)

## Files

- `backend/app/services/npc/epistemic_context_resolver.py`
- `backend/tests/gameplay/test_butterfly_b4_verified_belief.py`
- `backend/tests/micro/test_butterfly_report_channel.py`
