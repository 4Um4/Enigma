# C3 Identity Schema — IMPACT

> ADR-эквивалент: `docs/audits/C3_IDENTITY_SCHEMA_DECISION.md` (контракт v3.1, вердикты Мастера 2026-12-27).
> Сессия: Dialogue Pipeline C3. Коммиты: cf656329 (контракт), 2c755cc5 (шаг 1), 5e1422a1 (шаги 2-3).

## Что изменено

1. `backend/app/models/npc_profile.py` — `NPCProfileL0` += `occupation`, `epithet`, `identity_schema` (Optional/str, default Vacuum) + `assemble_display_name()` (единый хелпер) + property `display_name` (v2-сборка / legacy — сырая строка). DTO-поля добавлены в конец — обратная совместимость конструктора сохранена.
2. `backend/app/services/npc/npc_loader.py` — `load_profile_from_legacy_json` читает v2-поля; legacy (без маркера) — сырая строка name, никакого вывода occupation из `_archetype`/`title`; `get_display_names` — v2-сборка через `assemble_display_name`.
3. `config/npc/individuals/*.json` (6) — нормализованы: name чистое, occupation/epithet/identity_schema: v2; `name_forms`, ID, остальное — не тронуты.
4. `backend/app/services/verbalization/verbalization_context.py` — `VerbalizationContext.occupation: str = ""` (после intent, field-order безопасно).
5. `backend/app/services/npc/npc_tick_pipeline.py` — `build_verbalization_context` передаёт `occupation=profile_l0.occupation or ""`.
6. `backend/app/services/phases/post_decision.py` — `prepared_prompt`: «Твоё имя: X. Ты — Y.» при непустой occupation; без — прежний вид.
7. `backend/app/services/npc/life_engine.py` — `get_npc_observed_state` отдаёт `occupation` (fallback-контекст executor).
8. `backend/app/services/execution/dialogue_executor.py` — fallback identity_block/сборка: профессия раздельной фразой; npc_id как имя не подставляется.
9. Тесты: `backend/tests/test_npc_loader.py` (+8 C3), `backend/tests/micro/test_c3_prompt_snapshot.py` (+4).

## Домены и потребители

- Домены: identity (канон анкет), verbalization (промпт). НЕ затронуты: memory (STM), decision, body, spatial.
- Ownership: источник истины occupation/epithet — авторские анкеты (config); проекция — NPCProfileL0; display — производное (property, writer нет). Новый SSOT не создан.
- Потребители name: npc_positions name теперь чистое («Орм») — резолв целей по name_forms/name не деградировал (тесты target extractor 36/36 green).
- ADR-O-319 (RecognitionMemory) и ADR-O-409 (name_gate) — НЕ менялись.

## Откат

`git revert 2c755cc5 5e1422a1` + возврат анкет (восстанавливается составное name; v2-поля опциональны — код совместим с обоими режимами).

## Верификация

- micro: **1898 passed / 0 failed / 19 skipped / 1 xfailed** (baseline 1882/0; +16 C3-тестов; sp4ca-флак вне контура — отдельно 6/6).
- ruff: 0. py_compile: OK. BOM-гейт: чисто.
- Точечные: test_npc_loader 12/12, c3_prompt_snapshot 4/4, name_gate + speaker_binding + target_extractor 36/36, cch8 (потребитель ростера) зелёный.
