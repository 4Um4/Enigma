# AUDIT: Movement Ownership — карта писателей координат (этап 1 ADR-O-458)

**Статус:** read-only аудит, первый срез (5 файлов передачи + расширение на всю backend/app).
**База:** ветка V.0.5.4.9.1_Сознание_и_секреты, HEAD c8805985 (2026-12-25).
**Основание:** ADR-O-458 (Kinematic Continuity) — этап 1 Movement Ownership; ПЕРЕДАЧА_ПРИЕМНИКУ_2026-12-25 §5.1.
**Метод:** grep по паттернам записи + чтение зон каждой точки. Координаты строк — на HEAD c8805985.

---

## 1. Носители координат (5)

| Носитель | Поля | Статус |
|---|---|---|
| `scene_state["npc_positions"][id]` | `position` (узел), `local_position` {x,y,z}, `current_node` | оперативная истина сцены |
| `scene_state["active_traversals"][id]` | путь, статус, `current_waypoint_idx` | истина движения (MOVING), §22.2 |
| `WorldStateStore` (`backend/data/worlds/<кампания>/world_state.json`) | `agent_states[id]`: location_id, position, local_x/y, activity, last_tick | целевой владелец (ТЗ WORLD-CENTRIC Этап 2, Ф3 ВКЛЮЧЕНА: FIX-6 mirror + FIX-8 enforcement живы) |
| `campaign_state.metadata["player_world_x"/"player_world_y"]` | мировая координата игрока | S85 / Spatial Oracle |
| `all_npcs_raw` npc-dict | копии position/local_position | кэш, не истина (синхронизируется из scene_state) |

## 2. Писатели первого среза

### 2.1 tick_orchestrator.py (4 точки передачи — подтверждено; фактически 5 зон)
| # | Строки | Что пишет | Когда |
|---|---|---|---|
| Т1 | 461–468 | восстановление отсутствующей записи NPC в npc_positions (из all_npcs_raw; при утере — DEFAULT-узел через SpatialService) | Фаза 0 `_rebuild_cluster_occupancy`, каждый тик |
| Т2 | 377–388, 415–422 | SC-3 зачистка чужих префиксов: pop position/current_node/local_position | Фаза 0, каждый тик |
| Т3 | 950–989 | S186-инъекция входящего переноса: реконструкция position (центральный узел, fail-loud INV-S186-INJECT-POSITION) + снап local_position к узлу цели | начало тика целевой локации |
| Т4 | 1410–1417, 1470–1496 | исходящий перенос: реконструкция position (entry hint), del npc_positions[id], зачистка all_npcs_raw + interrupt traversal | boundary dwell complete / ghost-скан |
| Т5 | 1575–1583 | реконструкция аватара в all_npcs_raw из npc_positions.player | Фаза 1 |

**Находка Т5 (кандидат-дефект):** `"position": _player_pos.get("local_position", (0.0, 0.0))` — координата {x,y} попадает в поле узла position (смешение семантики; потенциальный источник невалидного position у аватара).

### 2.2 scene_state_manager.py (владелец apply-пути)
| # | Строки | Что пишет | Когда |
|---|---|---|---|
| S1 | apply_change 1007–1090 | NPC_POSITION: entry[field]=value + синхронизация local_position через SpatialService (1070/1075); идемпотентность 1027–1032 (same position → skip); ATOMIC-GUARD 1015 (torn-write) | каждый SceneChange от MovementEngine (легальный путь §22.1) |
| S2 | update_npc_position 1891–1935 | position+activity+local_position | **МЁРТВЫЙ МЕТОД: 0 вызовов в prod** (оживлялся ADR-O-142 для activity_overrides; сейчас нет) — УДАЛЁН (2026-12-25, малая уборка 2/2; аудит 4/4: вызовы/динамика/импорты/тесты = 0) |
| S3 | _enrich_local_positions 1662–1889 | восстановление local_position при загрузке (editor coords → node snap → safe node) | загрузка сцены |
| S4 | 579–588, 1724–1732 | SC-3 сброс position/current_node при чужом префиксе | загрузка/enrich |
| S5 | 1541–1612 | W5-миграция local_position в мировой фрейм (ADR-O-439) | одноразовая |
| S6 | _enforce_world_positions (FIX-8) 593–654 | position/local_position ИЗ WorldStateStore (мир старше сцены — мир выигрывает, правило 6.8) | выдача сцены (Ф3 enforcement) |
| S7 | _mirror_agent_positions (FIX-6) 716–752 | WorldStateStore.agent_states ← позиции из всех сцен (shadow-запись) | save_scene_state |
| S8 | initialize_scene → scene_factory 91–172 | создание npc_positions при спавне сцены | новая сцена |

### 2.3 movement_engine.py — координаты НЕ пишет
Только генерирует SceneChange(NPC_POSITION) → SSM (контракт §22.1 соблюдён). Пишет служебные поля: `_unknown_route` (:416), dwell-записи (:474, :492, :1099), pop intent (:471–501).

### 2.4 traversal_execution_system.py — прямой писатель в npc_positions (минуя SSM)
| # | Строки | Что пишет |
|---|---|---|
| T1 | 90–108 | завершение транзита: local_position = финальная точка + position = target_node + FSM COMPLETED |
| T2 | 144–154 | каждый тик MOVING: local_position = интерполяция по пути (+ current_waypoint_idx) |

Подтверждает контракт «TES — единственный владелец производной координаты во время движения» (GAP12, DEGOD S17).

### 2.5 player_avatar_service.py — координаты НЕ пишет
Только идентичность/имя аватара. Из списка писателей передачи ИСКЛЮЧЁН.

## 3. Писатели вне первого среза (полная карта)
| Файл:строки | Что делает |
|---|---|
| projection_engine.py:94–124 (_apply_position) + phases/traversal.py:269–281 | **КЛЮЧЕВАЯ НАХОДКА**: ProjectionEngine.apply пишет position+local_position+traversals в РЕАЛЬНЫЙ scene_state ДО legacy SSM.apply_changes (комментарий: ADR-O-204 S103, «устраняет drift_B»). Два писателя одних полей в одном тике; разруливается идемпотентностью SSM (same position → skip) и ATOMIC-GUARD. Главный кандидат на устранение при переходе к единому владельцу (этапы 2–3 ADR-O-458) |
| life_engine.py:648–662, 1310–1321 | синхронизация кэша npc_dict ИЗ scene_state (реверсивная; не писатель истины) |
| npc_orchestration.py:136–147 | position игрока = ближайший узел по local_position (второй писатель узла игрока) |
| scene_init.py:119–145 (_update_player_position) | local_position игрока от фронтенда + детерминированный fallback (D10); position="" |
| turn_pipeline.py:252–258 | avatar_dict.local_position из SSOT (кэш; известный красный INV-POSITION-MUTATION, предсуществующий) |
| routes.py:556, 1021; campaign_lifecycle.py:264 | metadata player_world_x/y (мировая координата игрока) |
| event_compiler.py | shadow-компиляция (Dual Rail); в реальное состояние не пишет (только через ProjectionEngine) |
| temporal_engine.py:192–195 | world_time в WorldStateStore (10 c/тик — оценка, помечена «уточнится на enforcement») |

## 4. Выводы для этапа 1 (вход этапа 2)
1. **Двойная запись «ProjectionEngine → SSM»** в одном тике легализована комментарием, но формально нарушает И-8/«один писатель факта движения» — ядро работы этапа 2 ADR-O-458 (Physical Substeps) и Ф5 Этапа 2 WORLD-CENTRIC (единый механизм мутаций).
2. **Мир уже в цикле двунаправленно** (FIX-6 mirror + FIX-8 enforcement, приоритет «мир старше») — готовая база переноса владения; S186/_pending_transfers пока RAM-only (transitions WorldStateStore не подключён).
3. **Т5**: семантическое смешение position/local_position у аватара — кандидат-дефект (регистрируется, не чинится в этом шаге).
4. **update_npc_position** — УДАЛЁН (2026-12-25): аудит 4/4 чист, канал activity_overrides живёт через SceneChange(NPC_METADATA).
5. **player_avatar_service** — не писатель (исключён).
6. Двойная запись координат «по-настоящему» (два независимых вычислителя) отсутствует: все писатели либо один путь SceneChange→SSM, либо синхронизация кэша, либо один дуальный контур с идемпотентностью. Гейт этапа 1 «двойная запись координат отсутствует» — УСЛОВНО ВЫПОЛНЕН: дуальный контур ProjectionEngine/SSM — единственное исключение, задокументировано.

## 5. Ограничения
- Координаты строк действительны для HEAD c8805985; перед использованием в этапах 2–3 — ре-верификация.
- Незакрытые зоны: фронтенд-писатели (вне скоупа этапа 1 — backend only), тесты/песочница (не прод).
