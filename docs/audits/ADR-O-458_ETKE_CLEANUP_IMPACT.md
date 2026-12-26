# ADR-O-458 — ETKE Cleanup: Dead Runtime Removal — IMPACT

> **Статус:** VERIFIED (2026-12-26). Демонтаж доказанно мёртвого runtime-корпуса ETKE по вердикту Мастера; поведение не изменилось (значения тождественны до/после — доказано тестами); ничего не перенесено в новые файлы (формулы — досье `ADR-O-458_ETKE_DEPENDENCY_MAP.md` §3, «не переносить формулы в новые файлы» — соблюдено).
> **База:** HEAD `c4916f10` + параллельная сессия (SP-1 self-match починен ими до прогона — см. §5).

## 1. Точный список удалённых компонентов

| # | Компонент | Файл(ы) | Доказательство мёртвости |
|---|---|---|---|
| 1 | Фаза ETKE `process_continuous_motion` (+ обёртка `_process_continuous_motion` tick_orchestrator) | `phases/motion.py` (файл удалён), `phases/simulation.py` (вызов :227–229 удалён), `tick_orchestrator.py:2096–2100` (метод удалён) | Единственный живой эффект — тормоз velocity→(0,0) (`:52–65`); ветка движения недостижима: `drive_vector` имел 0 писателей (grep backend/app — только pop life_engine:700 и reader motion.py:50); конструкторов DriveVector в тестах 0 |
| 2 | Математика движения: `SteeringResolver`, `CollisionAvoidance`, `MotionIntegrator` | `services/motion/motion_pipeline.py` (файл удалён, папка `services/motion/` снята: `__init__.py` пустой) | Импортировались только из `phases/motion.py` (function-level, мёртвый путь); других импортов в backend — 0; тестов на компоненты — 0 |
| 3 | Hard-слой стигмергии: `DeformationRecord`, `apply_deformation` (×2: DynamicAffordanceField + WTP-фасад), `get_hard_overrides`, `purge_hard_overrides`, hard-ветка мержа в `query_affordance_field` | `domain/motion_core.py` (класс удалён), `spatial/world_topology_provider.py` (методы+ветка удалены), `phases/idle_services.py` (вызов purge :47 удалён) | `apply_deformation` вызовов 0 (писателей нет); purge чистил пустоту; читатель `get_hard_overrides` — только мёртвый query-путь WTP |
| 4 | Устаревшие докстринги/комментарии о живых ETKE-компонентах | `motion_core.py` (шапка: вердикт демонтажа; `KinematicProfile`: «Результат работы будущего Locomotion Controller»), `simulation.py`/`tick_orchestrator.py` (пометки демонтажа), `idle_services.py` (пометка), Step A-комментарий life_engine (:668) и теста (ссылка `motion_pipeline:67` → живой канон `tick_utils:151`) | Косметика ссылок — не код |

**Не тронуто (по запретам вердикта):** `DecisionHub`, `LifeEngine` (кроме обновления комментария Step A — не кода), `MovementEngine`/Movement Intent, `SSM` (владение velocity не менялось), геометрия комнат (`rooms_geometry`/`get_zone_id`/`is_point_in_room`/`compile_graph`), боевые следы (soft-слой `apply_trace`/`step_decay` + combat-писатель `reduction.py:256–265` — читателей по-прежнему нет, новых не заводили), `BodySchema`, `Exertion`, `Survival Pressure`, `Activity Constraints`, `DriveVector`/`MotionPrimitive`/`KinematicProfile`/`AffordanceVector` (контракты этапа 3), `ETKE_IK_SUBSTEP_DT` (dt контроллера), DTO фронта (`domain/snapshot.py:84–88` — живой внешний интерфейс), `WorldTopologyProvider`-фасад (шлюз контроллера; `_topology_provider` жив — инъекции tick_orchestrator:278,304).
**Особый случай:** мост `vector_to_predicates` (`models/world/affordance.py:64–`) — вызовов 0, но модуль заморожен тикетом ADR-O-445 («НЕ удалять до вердикта ADR»); удаление — вопрос того ADR, в этот шаг не входил.

## 2. Writer/Reader Matrix (velocity/position)

| Сторона | ДО демонтажа | ПОСЛЕ |
|---|---|---|
| velocity SSOT (npc_positions) | писатель 1: ETKE-тормоз → SSM (значение всегда (0,0)); читатели: CollisionAvoidance (мёртв), world_snapshot_builder | писателей **0** (значение отсутствует в entry — дефолт канона); читатели: world_snapshot_builder (дефолт (0,0)) — тождественно |
| velocity npc-dict | 1 писатель — Step A-проекция (`life_engine.py:683`); читатели BodyEngine/tick_utils — фактическое значение (0,0) | без изменений (1 проекция; дефолт (0,0) при отсутствии носителя — Step A) |
| position | SSM — единственный писатель факта (этап 2-гейт) | без изменений |
| drive_vector | pop (life_engine:700), reader (motion.py:50) | **оба удалены вместе с фазой**; носитель больше не упоминается в проде; поле никогда не существовало в сохранениях |
| стигмергия soft | писатель combat/reduction; decay idle_services; читателей живых нет | без изменений (для будущей судьбы — отдельный вердикт) |
| стигмергия hard | писателей 0, purge-тик | удалена целиком |

## 3. Проверки (по мандату)

1. **Writer/Reader Matrix** — §2; динамические grep-гейты в тестах.
2. **velocity/position на одинаковых сценариях** — Step A-гейт 14/14 (покой/движение/остановка/stale/оффскрин/перезагрузка/детерминизм) зелёный на демонтаже; движение — sandbox/movement + schedule/micro_macro locomotion 56 passed.
3. **Единственный SSOT-писатель velocity** — гейт `test_velocity_ssot_single_writer_unchanged`: запись `[.velocity.] =` по app — ровно 1 (Step A-проекция); SSOT-писатель после демонтажа — 0 (нет записей → тождественно (0,0)).
4. **Порядок фаз/побочные эффекты** — Фаза 0: LifeEngine → 0.75 TES → (ETKE удалён); idle_services 0.5: только step_decay; py_compile/ruff 0.
5. **Persistence** — velocity/exertion в npc_positions персистентны (Фаза 10) — не менялись; drive_vector никогда не персистил; стигмергия RAM-only (факт зафиксирован в карте; persistence — отдельный вердикт); DTO фронта не менялись.
6. **Детерминированный replay** — Step A `test_determinism_same_inputs_same_projection` зелёный; синхронизация/следы без RNG.
7. **micro-suite vs baseline** — baseline (до демонтажа): 1 failed [чужой SP-1] / 1741 passed / 19 skipped / 1 xfailed; после: **1759 passed / 0 failed / 19 skipped / 1 xfailed** — рост за счёт моих гейтов (+7 демонтаж + коррекция Step A) и починки чужого SP-1 self-match самим владельцем; новые красные отсутствуют.
8. **Survival Pressure/DecisionHub/BodyEngine** — не менялись (diff: simulation, tick_orchestrator-обёртка, idle_services-строка purge, world_topology_provider hard-слой, motion_core DeformationRecord, удаления файлов, комментарии).

## 4. Сохранённое (досье/геометрия/контракты)
- Формулы для Locomotion Controller: `ADR-O-458_ETKE_DEPENDENCY_MAP.md` §3 (разгон lerp с grip/drag, интеграция, ETKE-exertion, velocity-aware обход, BodySchema-профиль с braking_force, KinematicProfile-выход, TIME-SCALE-паритет, KernelRNG-детерминизм).
- Геометрия комнат и зоны (`get_zone_id`) — живая инфраструктура следов.
- Контракты этапа 3 в `motion_core.py` (DriveVector/MotionPrimitive/BodySchema/KinematicProfile/AffordanceVector/TracePayload).
- Внешний интерфейс фронта (velocity/exertion в DTO) — без изменений, наполнение дефолтное.

## 5. Гейт-тест демонтажа (7, `backend/tests/micro/test_etke_dismantled.py`)
Модули не импортируются / файлы отсутствуют / в проде нет живых ссылок (комментарии-история исключены из проверки) / hard-слой удалён, soft жив / контракты этапа 3 сохранены / геометрия комнат сохранена / single-writer velocity не нарушен.

## 6. Финальный статус
**VERIFIED** — поведение тождественно (доказано сопоставлением suite-ов и Step A-гейтами), мёртвый корпус удалён, живые контуры не задеты. Physical Substeps / Locomotion Controller — NOT IMPLEMENTED (этап 3 — отдельная работа по досье формул). Откат: `git revert`.
