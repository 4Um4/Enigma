# RIG_SEAM_AUDIT — Шаг 1 (read-only seam audit из NEXT_STEPS, 4Um4/Map)

**Дата:** 2026-12-28. **Срез:** ветка `V.0.5.4.9.4_Движение-Жизнь_3`, риг WIP владельца закоммичен (dd678459). **Режим:** read-only; production не изменён.
**Гейт шага (NEXT_STEPS):** ни один из пяти путей не получает вторую истину.

## (a) Единственный писатель координат — после физического шва

**Доказано кодом и гейтами:**
- ADR-O-458 этап 2 закоммичен (`0462a270`, 12-26): SSM — единственный писатель факта движения; PE — вычислитель/верификатор shadow-рельса; dual-rail PE-запись удалена.
- Гейт-страж: `backend/tests/sandbox/micro/test_single_writer_position.py` — 5/5 (SSM создаёт транзит из proposal; G1 + зеркало S203.1 в SSM; реплей идемпотентен; дрейф CDE=0). Обновлён под вердикт Д-7 (ярлык в пути = walking) — коммит 99c36fca.
- Линтеры: `lint_position_mutation`, `lint_spatial_ssot`, инвариант IPT `INV-POSITION-MUTATION` — в базлайне.
- rig-модули координат не касаются: `rig_kinematics.py` — pure-функции (capsules/AABB/contacts), 0 вызовов из production (grep по `backend/app`: только определения).

**Вывод:** вторая истина координат не создана. Rig не пишет `local_position` — канал чист.

## (b) Путь создания NPCState при загрузке статического NPC

```text
config/npc/individuals/*.json
  → npc_loader._load_archetype_chain → load_npcs_merged (npc_loader.py:294)
  → LifeEngine cache / GameLoop._load_npcs_with_runtime
  → NPCStateAdapter.from_legacy при фазовых чтениях (decision.py:54; state_applicator.py:1443)
```

`body_parts` восстанавливаются ТОЛЬКО если уже есть в payload (транспорт заданного); генерации при создании нет. Entity Birth Contract (ADR-O-201/S85): `body_state` + `npc_id` обязательны на входе runtime — нормализация, не фабрика.

**Вывод:** вторая истина не создана; точка будущей интеграции builder'а — `load_npcs_merged`/from_legacy-обогащение, но до Шага 2 (builder) не трогать.

## (c) Будущая точка создания рождаемого NPC

- `WorldStateStore.set_npc_birth` (`world_state.py:109`; npc_births, ADR-O-461 PE 2.2) — каноническая фиксация рождения существует.
- `demographics.resolve_age_from_campaign()` — birth epoch → `age_years`/`life_stage`; в риг не интегрирован (`aging_curve` в species.json зарезервирована, не читается).
- Population factory (рождение потомков) — не существует (BIRTH_AND_GENERATION_STATUS, подтверждено grep: spawn-сервисы — world objects, не NPC).

**Вывод:** точка входа для Шага 4 (рождение/старение) — `set_npc_birth` + `resolve_age_from_campaign`; фабрики нет — не маскировать.

## (d) Editor compile path и формат NPC placement

```text
selected_npc_id → AddNpcCommand → data_manager.add_npc()
  → location["npcs"] += {ref_id, position{x,y}, room_id}
  → scene_factory (build_spatial_data) → scene_state["npc_positions"][ref_id]
```

Размещение ссылки на существующего индивидуала; Character Blueprint / компиляция нового NPC — не найдены (MAP_EDITOR_GAP). Вторая истина не создана: editor пишет тот же канонический JSON-канал; валидатор несовместимых профилей — будущий compile contract (Шаг 5).

## (e) Combat hit path

- `impact_engine._resolve_target_zone` (:99-104): явный `intent.target_zone` приоритетен; иначе RNG-веса `_ZONE_WEIGHTS`.
- Narrowphase из рига НЕ подключён: `capsule_transforms`/`locate_capsule_zone` — 0 вызовов из production (COMBAT_NARROWPHASE_GAP подтверждён на текущем срезе).
- Нужный контракт (Шаг 6): hit-геометрия → narrowphase → зона → `ImpactIntentDTO.target_zone` → существующий InjuryDTO-конвейер; две раздельные ветви (geometry-backed / legacy fallback), не смешивать.

**Вывод:** вторая истина не создана; бой живёт прежним контрактом, геометрия — готовый WIP-примитив.

## Итог по гейту шага

**Все пять путей без второй истины.** Rig (WIP dd678459, 37 micro-тестов) — изолированный примитив: pure-геометрия + persistence round-trip. Безопасны далее: Шаг 2 (pure body builder по подтверждённым входам: species_id/возрастной этап/рост-масса/калибровочная версия → `BodyCapabilities(body_parts=7 зон)`) — только после подтверждения входных DTO; данные (Шаг 3) — после вердикта владельца. Канонический порядок: Шаг 2 → Шаг 3 → Шаг 4 (рождение через `set_npc_birth` + demographics) → Шаг 5 (editor Blueprint) → Шаг 6 (narrowphase → target_zone) → Шаг 7 (масштаб).

## Связанные ограничения (Anti-Race / вердикты)

- Канонический порядок физического трека: Movement Ownership → Substeps → Locomotion → Rig → Reactions → Traversal (BUILD_MAP Ф0–Ф8); Collider Rig — режим A (кинематический); сочленённая физика отложена.
- Изометрия + чертёжный масштаб (ADR-466): визуал не меняет body contract.
- Фаза 4.5 BUILD_MAP (мебель/sit points) — исполнение после Ф5.
