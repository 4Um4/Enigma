# ADR-O-458 — ETKE Dependency Map (read-only разведка; удаления в этом шаге НЕТ)

<!-- doc-drift: historical-snapshot (срез до ETKE Cleanup; motion-файлы удалены 29f7a1f5) -->

> **Статус:** PARTIALLY VERIFIED (2026-12-26, HEAD `d09e5000`+). Мандат Мастера: карта импортов/вызовов/тестов/persistence/внешних интерфейсов; перечень безопасного удаления и полезных формул для Locomotion Controller. Код не менялся, ничего не удалялось.
> **Контекст вердикта:** самостоятельный producer DriveVector не создаётся; ETKE-формулы — временные внутренние вычисления будущего Locomotion Controller (этап 3 ADR-O-458).

## 1. Карта компонентов и живости

| Компонент | Файл | Писатели/вызовы | Читатели | Статус |
|---|---|---|---|---|
| `process_continuous_motion` (фаза ETKE) | `phases/motion.py` | вызов `simulation.py:229` (Фаза 0, после traversals) — ЖИВОЙ | — | Полумёртв: делает ТОЛЬКО тормоз velocity→(0,0) (`:52–65`); ветка движения недостижима (нет DriveVector-писателя, `:50` всегда None) |
| `SteeringResolver` | `motion/motion_pipeline.py:138–200` | только `phases/motion.py:101` (мёртвый путь) | — | Мёртвый runtime; математика — актив для контроллера |
| `MotionIntegrator` (integrate/compute_exertion) | `motion/motion_pipeline.py:203–260` | только `phases/motion.py:109,128` (мёртвый путь) | — | Мёртвый runtime; формулы — актив |
| `CollisionAvoidance` | `motion/motion_pipeline.py:21–135` | только `phases/motion.py:92` (мёртвый путь) | — | Мёртвый runtime; алгоритм — актив (O(N²)→spatial hash S92) |
| `BodySchema` | `domain/motion_core.py:52–67` | конструктор `phases/motion.py:81` (жёсткий дефолт, мёртвый путь) | Steering/Integrator | Контракт контроллера (не удалять) |
| `DriveVector` + `MotionPrimitive` | `domain/motion_core.py:16–22,70–80` | писателей 0; pop `life_engine.py:700`; reader `motion.py:50` | — | По вердикту — внутреннее представление контроллера: НЕ удалять, НЕ оживлять |
| `KinematicProfile` | `domain/motion_core.py:83–95` | конструкторов 0 | — | Контракт фронта этапа 3 (velocity/vertical/posture/stance/facing/exertion) — не оживлять сейчас |
| `AffordanceVector` | `domain/motion_core.py:25–48` | `WorldTopologyProvider.query_affordance_field` (:116–) | `motion.py:83`, `motion_pipeline:52,93,103` (мёртвые); мост `models/world/affordance.py:64` (вызовов 0) | Геометрический контракт; читателей живых нет |
| `DeformationRecord` + hard-слой стигмергии | `motion_core.py:98–111`; `world_topology_provider.py:26–37,49–51,57–73` | `apply_deformation` вызовов 0 | `get_hard_overrides` — только WTP:155 (мёртвый) | Мёртвый слой; кандидат на удаление (с WTP-веткой) |
| `TracePayload` + soft-слой (стигмергия) | `motion_core.py:114–`; `world_topology_provider.py:17–93` | **ЖИВОЙ**: combat-следы `phases/reduction.py:256–265` (safety_confidence −0.2, ttl=100, Фаза 8); decay `idle_services.py:48` (`step_decay`, Фаза 0.5) | `get_soft_traces` — только WTP:161 → query_affordance_field → мёртвые читатели | Поле ЖИВО (копится/угасает), НО не влияет ни на что: живых читателей нет; RAM per-process (`tick_orchestrator.py:141`), persistence НЕТ — теряется при рестарте |
| `WorldTopologyProvider` (фасад) | `world_topology_provider.py:96–` | создание `tick_orchestrator.py:142`; `set_spatial_service` — `motion.py:42` | query — только мёртвый контур | Фасад-заготовка шлюза для контроллера; живой только в связке с мёртвым ETKE |
| `rooms_geometry` (геометрия комнат) | `graph_compiler.py:194–205,375–392`; `spatial_service.py:76–137,250–283` | compile_graph (живой, 5-элементный кортеж) | `get_zone_id` — reduction.py:254 (стигмергия, живой), WTP:131; `is_point_in_room` (`:278–283`) | ЖИВАЯ инфраструктура зон; фундамент контроллера; НЕ удалять |
| `ETKE_IK_SUBSTEP_DT=0.1` | `core/constants.py:211` | motion.py:22,106,114,129; motion_pipeline | — | dt будущего контроллера; НЕ удалять. NB: `motion.py:129` дублирует dt=0.1 литералом |
| velocity/exertion в DTO фронта | `domain/snapshot.py:84–88` (WorldSnapshotDTO/AvatarStateDTO) | `world_snapshot_builder.py:324–325` | `api/world_routes.py` → фронтенд («непрерывный рендер») | ЖИВОЙ внешний интерфейс; наполнение дефолтное; при демонтаже ETKE-канала поля НЕ трогать |
| velocity/exertion в npc_positions (SSOT) | scene_state | ETKE-тормоз → SSM | Step A-проекция (`life_engine.py:664–687`), CollisionAvoidance, snapshot_builder | Персистентны (Фаза 10); тормоз — единственный писатель |
| Тесты ETKE-компонентов | — | — | — | **НЕТ ни одного** (grep SteeringResolver/MotionIntegrator/CollisionAvoidance/WTP/DynamicAffordanceField/process_continuous_motion по backend/tests — 0); локомоция покрыта MovementEngine-тестами (`sandbox/test_schedule_locomotion.py`, `sandbox/test_micro_macro_locomotion.py` — компоненты ETKE не импортируют) |

## 2. Perечень безопасного удаления (кандидаты; отдельный вердикт + отдельный шаг, здесь НЕ удалять)

1. **`phases/motion.py` (целиком, с вызовом `simulation.py:227–229`)** — единственный живой эффект (тормоз velocity→(0,0)) покрывается дефолтом носителя (velocity в SSOT всегда 0 — ускоряющего писателя нет; Step A-проекция отдаёт (0,0) без записи). Удаление УПРОЩАЕТ single-writer карту (минус один «писатель» velocity в SSOT). Условие: одновременно сохранить пустой SSOT-носитель дефолтом и Step A-гейты зелёными.
2. **`motion/motion_pipeline.py` (целиком)** — импортируется только мёртвым контуром; формулы выписать в досье контроллера (§3) до удаления.
3. **Hard-слой стигмергии**: `DeformationRecord` (motion_core), `apply_deformation`/`get_hard_overrides`/`purge_hard_overrides` (DynamicAffordanceField+WTP) — писателей 0; удалить вместе с веткой мержа hard_overrides в WTP (:155–160).
4. **`vector_to_predicates`-мост** (`models/world/affordance.py:64–`) — вызовов 0; аккуратно: сам модуль и константы (ALCOHOL_AVAILABLE…) — ЖИВОЙ мир предикатов (не трогать), удалять только функцию-мост.
5. НЕ-кандидаты (не удалять): DynamicAffordanceField soft-слой (живой combat-контур — но до появления живого читателя он «записывает в стол» — отдельное решение: либо оживить читателя в контроллере этапа 3, либо признать наблюдаемым декором), DriveVector/MotionPrimitive (внутреннее представление контроллера по вердикту), BodySchema/KinematicProfile (контракты этапа 3), rooms_geometry/get_zone_id (живая геометрия), ETKE_IK_SUBSTEP_DT, DTO-поля фронта, WTP-фасад (шлюз контроллера).

## 3. Полезная математика для Locomotion Controller (досье формул)

1. **Разгон/торможение (SteeringResolver.resolve, :138–200)**: `desired = normalize(dir) × max_velocity × intensity`; `effective_acc = acceleration × surface_grip`; `effective_max_v = max_velocity × (1 − drag_coefficient)` (кламп желаемой); `actual = current + (desired − current) × min(1, effective_acc × dt)` — инерция, сцепление, скольжение.
2. **Явная интеграция (MotionIntegrator.integrate, :211–240)**: `pos += velocity × dt`; коллизии — делегировать в поле возможностей (can_pass), не в вектор.
3. **Усталость (compute_exertion, :242–260)**: `speed > 0.1` → рост `(speed/max_velocity) × 0.1 × dt`; покой → восстановление `−0.05 × dt`; кламп [0,1]. NB: это ETKE-exertion (0..1) — НЕ тело-fatigue (BodyEngine S2B.5, владение не смешивать — К-карта Step A/BUILD_MAP).
4. **Обход препятствий (CollisionAvoidance, :21–135)**: look-ahead 1.5; радиус NPC 0.8; velocity-aware предсказание чужой точки (`other_pos + other_vel × dt`); при блоке — перпендикуляры (лево→право) с ослаблением интенсивности 0.8; тупик → стоп. O(N²) → spatial hash при 100+ NPC (TODO S92).
5. **Профиль тела (BodySchema, :52–67)**: max_velocity 2.0 / acceleration 5.0 / braking_force 8.0 (в формулах не использован — контроллер обязан использовать честное торможение, не мгновенную остановку) / vault / climb / stamina / tunnel_vision.
6. **Выходной контракт фронта (KinematicProfile, :83–95)**: velocity, vertical_velocity (будущая вертикаль BUILD_MAP Фаза 5), posture, stance_width, facing, exertion_level.
7. **Поле возможностей (AffordanceVector, :25–48)**: can_stand/can_vault/can_climb/can_conceal/can_pass + surface_grip/drag_coefficient + сенсорные градиенты (light/thermal/exposure/mana_resonance) — мерж базовой геометрии (rooms_geometry) с динамическими деформациями (WTP:116–).
8. **TIME-SCALE-паритет** (motion.py:117–126, SSM:1116–1123): дистанция растёт ×N (кламп 1..50), скорость/стёринг без масштаба; контроллер обязан сохранить паритет с traversals и игроком.
9. **Детерминизм**: все случайности — KernelRNG с изолированной солью (прецеденты salt="movement_jitter" movement_engine:789, salt="life_events" life_engine:695); KERNEL-ISOLATION-гварды.

## 4. Риски демонтажа/переноса
- Тормоз-фаза — единственный живой писатель velocity в SSOT: после удаления любые будущие ненулевые записи velocity (новый контроллер) остаются единственным писателем — гейты Step A продолжают держать.
- Стигмергия RAM-only: рестарт теряет следы (комментарий «Персистентные» — не соответствует факту); решение о persistence — отдельный вердикт.
- Удаление motion.py меняет поведение системы минимально (значения тождественны), но полный диф-прогон (mass_traversal/2×10000) обязателен по канону ADR-O-458.

## 5. Финальные статусы
- **Gap 1** — CLOSED BY ARCHITECTURAL DECISION — NO PRODUCER REQUIRED (см. GAP1-документ, шапка).
- **ETKE** — PARTIALLY VERIFIED: карта зависимостей полная; живой контур — только тормоз + combat-стигмергия без читателей; формулы и контракты зафиксированы для этапа 3; удаления в этом шаге нет.
- **Locomotion Controller** — NOT IMPLEMENTED.
