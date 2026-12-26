# ADR-O-458 — Step A: Physical State Projection Integrity — IMPACT

<!-- doc-drift: historical-snapshot (срез до ETKE Cleanup; motion-файлы удалены 29f7a1f5) -->

> **Статус:** PARTIALLY VERIFIED (2026-12-26) — velocity спроецирован и доходит до потребителей; exertion: носитель SSOT существует, живого источника НЕТ (ETKE-писатель мёртв до отдельного вердикта) — проекция переносит фактическое значение носителя, ничего не генерируя.
> **Основание:** вердикт Мастера «Step A: Physical State Projection Integrity» (IMPLEMENTATION AUTHORIZED, FIX_SCOPE 2–3); BUILD_MAP Фаза 2 — `ADR-O-458_PHASE2_DYNAMIC_OWNERSHIP_MAP.md` (разрывы 2 и 4).
> **База:** HEAD `a6200aa9` (параллельная сессия: SP-1/COV-D23/DL-4 — зоны не пересечены).

## 1. Суть изменения

Единая точка проекции SSOT→npc-dict в LifeEngine (`life_engine.py`, блок S-145 «Синхронизация location_id и position из scene_state», вставка :664–687) расширена полями физического состояния тела: `velocity` и `exertion_level` копируются из `npc_positions[id]` (SSOT сцены) в npc-dict (живой кэш `get_npc_states` → `ctx.all_npcs_raw`).

**Семантика проекции (по ограничениям вердикта):**
- npc-dict — проекция, не второй SSOT: значения копируются как есть.
- Дефолт `(0.0, 0.0)` при отсутствии носителя — канон читателей scene_state (`motion_pipeline.py:67`, `tick_utils.py:151–155`), не вымышленное значение; он же чистит stale при пересоздании entry (S186-материализация в новой локации).
- NPC отсутствует в тикаемой сцене (тело в другой локации) → проекция не перезаписывается (нет источника — не пишем).
- Никаких вычислений, RNG, решений — чистое копирование (детерминизм I–III).

## 2. Writer/Reader matrix

### Velocity

| Сторона | ДО | ПОСЛЕ |
|---|---|---|
| SSOT (scene_state.npc_positions) writer | ETKE-тормоз `motion.py:56–65` → SSM `scene_state_manager:1190–1196` — единственный (не менялся) | тот же — единственный |
| SSOT readers | CollisionAvoidance (`motion_pipeline:67,128`), `world_snapshot_builder:324` | те же |
| npc-dict writer | **НЕТ** (значение никогда не попадало) | **1 — LifeEngine-проекция** (`life_engine.py:683`, из SSOT) |
| npc-dict readers | BodyEngine `_get_activity_load` (`body_engine:85`), tick_utils (`tick_utils:151`) — **видели дефолт (0,0) всегда** | видят факт SSOT (задержка ≤1 тик: проекция в Фазе 0, чтение в Фазе 0.5 — BodyEngine idle-handler получает актуальное значение того же тик-цикла) |

### Exertion

| Сторона | ДО | ПОСЛЕ |
|---|---|---|
| SSOT writer | ETKE `compute_exertion` (`motion.py:168–177`) — **мёртв** (нет DriveVector); SSM-ветка записи жива | не менялся; живого источника нет — факт зафиксирован |
| SSOT readers | `world_snapshot_builder:325` (один) | тот же |
| npc-dict writer | НЕТ | 1 — LifeEngine-проекция (`life_engine.py:687`, копия фактического значения) |
| npc-dict readers | НЕТ | НЕТ (на момент Step A exertion в npc-dict никто не читает; проекция готова к будущему оживлению источника — отдельным вердиктом) |

### Без изменений (владение сохранено)
- **Position**: SSM — единственный писатель факта (этап 2-гейт `0462a270`).
- **Fatigue**: BodyEngine S2B.5 (единственная per-tick проекция) + ImpactEngine (combat event), StateApplicator SSOT; `physiology_decay_handler` DORMANT (delta=0). Связь с движением теперь реально работает: BodyEngine-нагрузка WALK/RUN получает фактическую velocity (прежде — всегда (0,0)).
- **Acceleration**: поля не существует (по запрету вердикта — не вводилось).
- **DecisionHub/LifeEngine decision semantics/Survival Pressure/BodySchema/SteeringResolver/CollisionAvoidance/MotionIntegrator/стигмергия**: не тронуты (diff только проекция + тесты).

## 3. Точная координата изменения

`backend/app/services/npc/life_engine.py` — метод `tick()`, блок S-145 (существующий канал SSOT→npc-dict, комментарий «S-145 FIX: Синхронизация location_id и position из scene_state»), вставка после строки `npc.update({"position": _ss_pos})` (:662), 24 строки (:664–687): нормализация velocity (tuple/list→tuple float, дефолт (0,0)), запись только при отличии; exertion_level → float, запись только при отличии.

## 4. Тесты (новые, 14 — `backend/tests/micro/test_physical_state_projection_step_a.py`)

| Вердикт-группа | Тесты |
|---|---|
| A. Velocity projection | покой (дефолт 0,0) / движение ((1.2,0.3)→проекция) / изменение (следование за SSOT) / остановка (тормоз (0,0)→проекция (0,0)) / отсутствие stale (entry пересоздан без velocity → (0,0)) / оффскрин (нет источника — проекция не тронута) |
| B. Exertion projection | проекция==носитель (0.25→0.25) / отсутствие источника → 0.0 без генерации (2 тика — стабильно) / **статический гейт**: единственный эмиттер exertion — мёртвый ETKE-канал (motion.py), запись в npc-dict — только LifeEngine-проекция |
| C. Consumer integrity | снапшот (tick_utils) видит фактическую скорость / BodyEngine-нагрузка из факта: WALK 0.7 при velocity (0.3,0.0), остановка → IDLE 0.0 (нагрузка не залипает) |
| D. Lifecycle | перезагрузка: свежий LifeEngine на сохранённой сцене восстанавливает проекцию / детерминизм: одинаковые входы → одинаковые проекции (2 тика ×2 инстанса) |
| E. Determinism / No-second-writer | статический гейт: запись velocity в npc-dict — ровно одна точка (life_engine.py); нового писателя нет |

Приёмка: py_compile OK; ruff OK; гейт 14/14; смежные (life_engine, need_satisfaction, body_arbiter ×3, gc09, ambient_determinism) 45+66 passed; `backend/tests/micro` целиком: **1 failed / 1741 passed / 19 skipped / 1 xfailed** — единственный красный `test_body_conditions_sp1.py::TestSingleWriter::test_single_writer_gate` — **чужая зона** (SP-1, коммит `a6200aa9` параллельной сессии): их grep-гейт ловит собственный тест-файл (self-match `git grep` по литералу `body_state["conditions"]` в теле гейта; до коммита файл был untracked и не матчился) — не связан с Step A (conditions ≠ velocity/exertion), доклад Мастеру, не трогался.

## 5. Подтверждение отсутствия второго writer

1. Динамический гейт `test_velocity_npcdict_single_projection_writer`: паттерн `[.velocity.] =` по backend/app — ровно 1 (life_engine, проекция).
2. Статический гейт exertion (TestExertionProjection): эмиттер — только motion.py (мёртвый ETKE), npc-dict-запись — только life_engine.
3. Запись velocity в SSOT (scene_state): только SSM-ветка `scene_state_manager:1190–1196` (данные приходят SceneChange'ами от motion.py) — не менялась.
4. Проекция не является SSOT: восстанавливается из scene_state при каждом тике/загрузке; не сохраняется независимо; не читается SSOT-восстановлением Т1 (tick_orchestrator:461–468 — velocity в реконструкцию entry не входит).

## 6. Статус по вердикту Мастера

**PARTIALLY VERIFIED** — Velocity исправлен (проекция до BodyEngine/tick_utils, гейты A/C/D/E зелёные); Exertion живого источника не имеет (подтверждено статически и зафиксировано в комментариях/документе) — не подменялся вымышленным значением, проекция переносит фактический носитель (0.0). BLOCKED не случился: новый владелец физического состояния не вводился.

Не объявлять Physical Substeps реализованными — они не начинались (запрет вердикта соблюдён; физические подшаги — после отдельного вердикта на разрывы 1/3/5 BUILD_MAP).

## 7. Откат

`git revert` коммита (возврат к отсутствию проекции; npc-dict снова всегда видит дефолт — разрыв 2 BUILD_MAP).
