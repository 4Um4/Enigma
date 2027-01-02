# DTO Registry — Каузальный Атлас Контрактов ENIGMA

> **Статус:** ACTIVE | **Сессия:** S410 | **Версия:** 10.0 (USL-раздел §15 — историческая запись: кластер удалён, см. футер §15)
> **Основание:** CAUSAL CONTRACT v2.0, ADR-O-208/305A, ADR-O-354/355/357/358 (Epistemic Core)
> 
> **Формат для LLM:** `📦 DTO` → `🔗 Поток` → `📁 Файл` → `🚫 КАУЗАЛЬНЫЕ ЗАПРЕТЫ`.
> **Path Alias:** `svc/`=backend/app/services/ | `dom/`=backend/app/domain/ | `mod/`=backend/app/models/

---

## 0. 🧭 ENIGMA ONTOLOGY (Context Anchor for LLM)

Все DTO в системе подчиняются **пятиуровневой архитектуре восприятия**. Любой LLM-агент должен понимать эту иерархию, чтобы не создавать каузальных разрывов:

| Уровень | Суть | Примеры DTO |
|---------|------|-------------|
| **L0** Perception | Мир → Восприятие. Нет телепатии. | `PerceptualKernel`, `FieldDisturbance` |
| **L1** Chronicle | Append-only SQLite факты | `TraitDriftEvent`, `EvidenceOfPersistence` |
| **L2** Identity | Кристаллизованные убеждения (линзы) | `CrystallizedBelief`, `EpistemicRecord` |
| **L3** Drives | Эфемерные драйвы (1 тик) | `EffectiveDrives`, `DriveVector` |
| **L4** Behavior | Решение → `DecisionHub` | `CommunicationIntent`, `MovementIntent` |

**Философия контрактов:**
- **L0 (PERCEPTION):** Симметричная подача информации игроку и NPC через `PerceptualKernel`.
- **L1 (BODY):** Формула инерции: `new = old * rigidity + delta * (1 - rigidity)`. Скачки = баг.
- **L2 (BEHAVIOR):** `DecisionHub` — единственный источник решений. Давление искривляет utility, но не приказывает.
- **L3 (EPISTEMIC):** Убеждения = линзы (модификаторы весов), не факты. `confidence ≠ truth`.

🚫 **КАУЗАЛЬНЫЕ ЗАПРЕТЫ (Глобальные):**
- ❌ Изменяемые дефолты в иммутабельных DTO (используй `@dataclass(frozen=True)`).
- ❌ Возврат сервисных объектов (svc) в редюсер.
- ❌ Прямая мутация `state.hp`, `npc["position"]`, `scene_state["npc_positions"]`.
- ❌ Чтение `psyche`/`stress`/`trust` в DM-слое и фронтенде (Epistemic Boundary).
- ❌ `random.*` / `time.time()` / `datetime.now()` в kernel layer.
- ❌ `except: pass` без логирования (L4 Silent Failure).

---

## 1. 🔗 ВВОД И СЖАТИЕ (Input & Intent Compression)

**Поток:** Сырой текст → `IntentSemanticField` → `IntentParametersDTO` → `InterventionEvent`

### 📦 `IntentSemanticField`
- 📁 `dom/intent_profile.py`
- **Вероятностное поле.** `actor_reference`, `ActionType`, `TargetZone`, `SemanticAmbiguity`, `EmotionalVector`, `ConfidenceVector`.
- **ADR-088:** `EmotionalVector` больше не нулевой. Для `ATTACK` → `aggression=0.8`.
- **ADR-O-314:** Добавлено `actor_reference`.

### 📦 `IntentParametersDTO`
- 📁 `dom/intent.py`
- **Строгий контракт.** `semantic_action`, `actor_id`, `target_reference`, `target_id`, `physical_force`, `emotional_charge`, `social_pressure`.
- **ADR-083:** `semantic_action` приоритетный. **ADR-125:** `target_id` DEPRECATED.

### 📦 `InterventionEvent`
- 📁 `backend/app/contracts/interventions.py`
- **Внешнее вмешательство.** `source` (str), `payload` (Dict), `tick` (int). Factory: `from_player_action()`.
- Ядро не знает 'player', 'dm_ctx' или 'world_scheduler'.

### 📦 `PlayerActionPayload` / `MemoryPayload`
- 📁 `dom/events.py` (TypedDict)
- **Player:** `action_type`, `semantic_action`, `target_id`, `physical_force`, `social_pressure`.
- **Memory:** Контракт записи в STM/L2.

### 📦 `NPCObservedState`
- 📁 `svc/npc/npc_tick_pipeline.py`
- **Наблюдаемый слепок** (ADR-TZ08-6). Содержит ТОЛЬКО публичные поля: `name`, `description`, `narrative_cache`.
- 🚫 **ЗАПРЕТ:** Восстановление ментальных полей через инференс.

### 📦 `IntentCompressor`
- 📁 `svc/input/intent_compressor.py`
- **Async-компрессор.** `compress()` → `IntentSemanticField`. Slow-Path (LLM) / Fast-Path.
- **S204:** Промпт LLM усилен 26 Few-Shot Examples (ADR-O-359).
- 🚫 **ЗАПРЕТ:** LLM внутри `phase_1_input.py`; `IntentCompressor(llm_client=None)`. Хардкод keyword-matching для social_intent.

### 📦 `ActionSemanticResolver`
- 📁 `svc/player_cognition/action_semantic_resolver.py`
- **Stage 0 Task 0.1:** Эвристический резолвер текстового ввода игрока в `PlayerAction`.
- Разбирает `raw_text` (найти `ActionType`, `secret_id` через `TruthState`) для `MvpTavernController`.
- 🚫 **ЗАПРЕТ:** Использование LLM внутри резолвера; Прямая мутация `TruthState`.

### 📦 `EventContext`
- 📁 `svc/npc/decision_hub.py`
- **Чистая проекция Intent** для DecisionHub. `intent`, `target_id`, `event`. Immutable после создания (§ENIGMA-005).

🚫 **КАУЗАЛЬНЫЕ ЗАПРЕТЫ (Секция 1):**
- ❌ Удаление `name` из `npc_positions` (Rule 14, Fuzzy Matching).
- ❌ Silent Fallback: `target_ref` не резолвится → `UNCERTAINTY`.
- ❌ Чтение `intent.action` без fallback на `parameters.semantic_action`.
- ❌ Дефолтный `EmotionalVector()` для `ATTACK`.
- ❌ `location_id` вместо `campaign_id`.

---

## 2. 🔗 ВОЛЯ И ДАВЛЕНИЕ (Will & Pressure)

**Поток:** `IntentParametersDTO` → `IntentPressureProfile` → `AmplifiedPressureProfile` → `WillResponseDTO`

### 📦 `IntentPressureProfile` / `AmplifiedPressureProfile`
- 📁 `mod/will.py`
- Вектор давления и его искажение через `ResponseBias`.

### 📦 `WillResponseDTO`
- 📁 `mod/will.py`
- **Результат WillpowerGate.** `WillState`, `resistance`, `stress_delta` (0-100, ADR-S101.1), `identity_damage`, `counter_offer`, `embodied_vector`.
- **ADR-TZ6-1:** `WillState` канонически в `mod/npc_state.py`.

### 📦 `CommunicationIntent`
- 📁 `dom/communication.py`
- **SSOT ответа NPC.** Обязателен `topic`. Добавлены `semantic_action`, `target_id` для проброса в `NPC_SPOKE`.

### 📦 `WillConflictPayload`
- 📁 `mod/delta_payloads.py`
- Конфликт воли (сопротивление игрока). Пробрасывается в `WorldSnapshotDTO`.

### 📦 `GlobalLifeCommitment` (LIFE-1, ADR-O-455/457; S-сессии 2026-12-24)
- 📁 `dom/life_commitment.py`, `svc/npc/commitment_{resolver,gate}.py`
- **Standing commitment — «данное себе слово»:** frozen-носитель принятого агентом решения о способе жить. Поля: `life_commitment_id` (детерминированный `build_glc_id`, префикс `glc_`), `npc_id`, `focus` (slug = subject_class ЛЮБОГО желания — универсальная форма ADR-O-457, закрытый реестр тем удалён), `stance` (approach/avoid), `state` ∈ {`ACTIVE`, `SUPERSEDED`}, `born_tick`, `last_reinforced_tick`, `contradiction_count`, `superseded_by`, `provenance: Tuple[ProvenanceEntry, ...]` (переиспользование dom/desire.py L-M1). Round-trip `to_dict`/`from_dict` (§12.1/12.2). Хранение: `npc["commitments"]` (путь desires), персистенция снимком ADR-O-441. Писатель — единственный: `apply_commitment_proposal` (резолвер Фазы 9, guarded); `CommitmentGate` = аудит, не писатель. Читатель: `commitment_utility_modifiers` → `apply_modifiers` (12-й канал, Modifier Contract). Флаг `LIFE_COMMITMENTS_ENABLED` default OFF (INV-GLC-NOOP, ROLLOUT-PENDING).
- 🚫 **ЗАПРЕТ:** собственный SQLite-стор; синтез LLM (деривация только, INV-LLM-NOT-SSOT); NO-VACUUM нарушать (порождение — только из новых фактов тика); SUPERSEDED без преемника; противоречия гасят решение (только новое решение); расширение GLC_CLASS_PROFILE без мини-ADR; `predicate`-реестр прежней версии (удалён ADR-O-457).

🚫 **КАУЗАЛЬНЫЕ ЗАПРЕТЫ (Секция 2):**
- ❌ `MovementIntent` без `pressure_sources` (Rule 6).
- ❌ `WillpowerGate` > 1 раза за цикл (Rule 8).
- ❌ NPC dict без `body_state` (Rule 92, ADR-O-139).
- ❌ Somatic Gate ПОСЛЕ семантического парсинга. Порядок: `Body → Somatic → Semantic → Legitimacy → Action`.
- ❌ `if not body_state: return []` без `BODY_STATE_DISABLED`.

---

## 3. 🔗 ПРИЧИННОСТЬ И ВОСПРИЯТИЕ (CFRM & Perception)

**Поток:** Факт → `FieldDisturbance` → `PerceptualKernel` → Психологическое давление

### 📦 `FieldDisturbance`
- 📁 `mod/cfrm.py`
- Возмущение поля. Оси: кинетика, акустика, материя, поведение.

### 📦 `PerceptualKernel`
- 📁 `mod/npc_state.py`
- **Субъективная модель (L1).** 11+ полей: `threat_gradient`, `trust_gradient`, `uncertainty`, `anomaly_score`, `last_hostile_direction`, `dominant_emotion`, `aggression_inhibition`, `initiative_suppression`, `compliance_bias`, **`somatic_urgency`** (ADR-O-143), `recent_directive`.
- **ADR-115:** Обязательная сериализация. **Rule 38:** Затухание в idle.

### 📦 `PerceivedNarrativeDTO` (S158)
- 📁 `dom/presentation.py`
- **Эпистемический канал реплик.** Поля: `speaker_id`, `text`, `auditory_clarity` (0-1), `delivery_type` (whisper/shout/normal), `perception_certainty`.
- 🚫 **ЗАПРЕТ:** Поле `INTERNAL` в `delivery_type`; Прямой доступ к тексту при `auditory_clarity < 0.3`.

### 📦 `PerceivedManifestationDTO` (S158)
- 📁 `dom/presentation.py`
- **Канал наблюдаемых проявлений.** Поля: `npc_id`, `manifestation_tags`, `visual_certainty`.

### 📦 `AuditoryDistortionPolicy` (S159)
- 📁 `svc/perception/auditory_distortion_policy.py`
- **Честный фильтр восприятия.** Определяет искажение текста на основе `auditory_clarity` и `distance`.
- 🚫 **ЗАПРЕТ:** Мутация входного текста; Использование `scene_state` вместо `PerceptionContext`.

### 📦 `AvatarPerceptionProfile` (S159)
- 📁 `dom/presentation.py`
- Изоляция психики аватара от восприятия.

### 📦 `NPCState.consciousness_state`
- 📁 `mod/npc_state.py`
- FSM: `SLEEPING`/`AWAKE`/`UNCONSCIOUS`/`DEAD` (ADR-O-142).

🚫 **КАУЗАЛЬНЫЕ ЗАПРЕТЫ (Секция 3):**
- ❌ Давление через мембрану с `attenuation=0.0` (Rule 7).
- ❌ Телепатия Игроку (Rule 11).
- ❌ `write_to_legacy` без `perceptual_kernel` и `affective_load`.
- ❌ `Leaky Integrator` для `affective_load` — только гистерезис.
- ❌ Инъекция `pain`/`shock` напрямую в `psyche` (Somatic Bypass).

---

## 4. 🔗 РЕШЕНИЯ И ДВИЖЕНИЕ (Decision & Locomotion)

**Поток:** `PerceptualKernel` + `DecisionContext` → `DecisionHub` → `MovementIntent` / `TraversalState`

### 📦 `DecisionContext`
- 📁 `dom/decision_context.py`
- **Контекст решения.** `UtilityFieldDeformation`, `ActionSpaceCompression`, `body_state` (Somatic Veto), **`epistemic_context: Optional[EpistemicContext]`** (S188). Frozen.

### 📦 `IntentDomain`
- 📁 `dom/movement.py`
- Enum: `SURVIVAL`, `SOCIAL`, `ROUTINE`, `EXPLORATION`. (ADR-O-137)

### 📦 `MacroMovementGoal`
- 📁 `dom/movement.py`
- LOD1. `actor_id`, `target_node_id`, `from_node_id`, `target_local_xy`, **`domain: IntentDomain`**, `processed` (bool).
- 🚫 **ЗАПРЕТ:** Повторная обработка с `processed=True` → `RuntimeError`.

### 📦 `TraversalState` / `TraversalContract`
- 📁 `mod/` / `mod/thick_scene_change.py`
- **Физическое состояние:** `source_node`, `target_node`, `waypoints`, `progress` (0-1), `speed`, `created_tick`.
- **ADR-O-201.4:** `TraversalContract(status="NEW"|"COMPLETED")` в `ThickSceneChange`. Lifecycle = прерогатива `SceneStateManager`.

### 📦 `SceneChange` / `ThickSceneChange`
- 📁 `svc/scene_change.py` / `mod/thick_scene_change.py`
- **`SceneChange`:** Thin legacy. **`ThickSceneChange`:** Полный физический контракт с `SpatialResolution`, `MotionPlan`, `BoundaryResolution`, `TraversalContract`.
- 🚫 **ЗАПРЕТ:** `target_location_id` вне `_process_traversals()`.

### 📦 `SpatialFactory` / `KernelRNG`
- 📁 `svc/spatial/spatial_factory.py` / `svc/npc/kernel_rng.py`
- **SSOT сборки графа** (ADR-TZ04-4). **SSOT случайности** (ADR-O-301): `(tick, npc_id, salt)`.
- 🚫 **ЗАПРЕТ:** Прямой `SpatialService.build_for_location()`; `DecisionHub()` без `rng`.

### 📦 Motion Core DTOs (ETKE-IK v1)
- 📁 `dom/motion_core.py`
- **`AffordanceVector`:** Физические возможности среды.
- **`BodySchema`:** Кинематические ограничения.
- **`DriveVector`:** Микро-движение. `direction: Tuple[float,float]`, `intensity: float` (0-1).
- **`KinematicProfile`:** Выход для FE. `velocity`, `posture`, `facing`, `exertion_level`.
- **`drive_vector` в npc dict:** `[dx, dy, intensity, primitive_str]`. Очищается каждый `tick_decisions`.
- 🚫 **ЗАПРЕТ:** DriveVector без очистки; FLEE с неинвертированным direction; MovementIntent для same_node.

### 📦 Stigmergy & Dynamic Affordance (S91)
- 📁 `dom/motion_core.py` / `svc/spatial/world_topology_provider.py`
- **`DeformationRecord`:** Hard Override (`type`, `magnitude`, `ttl`, `source_id`).
- **`TracePayload`:** Soft Trace (`region`, `zone_id`, `trace_type`).
- **`DynamicAffordanceField`:** State-object с Hard + Soft слоями.

### 📦 DesiredChange / Causal Slices (S262–S303, ADR-O-394/395/397/413)
- 📁 `dom/desired_change.py`, `svc/npc/causal_slice_*.py`
- **Причинно определённое изменение ДО выбора способа** (не LLM, не победа интента): `who`, `reason` (REASON_THREAT/NEED/BELIEF/AFFECTION/EXPRESSION/GRIEVANCE), `state_type`, `target_of_change`, `addressee`, `method_weights` (сумма ≤1.0).
- Срезы: threat (R5) → capability/hunger (R6) → grievance (R7) → affection (R8). Каскад причин: threat > hunger > grievance > affection.
- `to_modifiers` → 8-й модификатор Modifier Contract; DecisionHub остаётся единственным решателем.
- 🚫 **ЗАПРЕТ:** интент минуя DecisionHub; LLM как источник DesiredChange; capability-Manager/второй SSOT (capability = проекция SSOT); fallback на ближайшего при вакууме (честный None); npc_id-хардкоды; новые Intent-enum ради среза; Viability: все способы мертвы → None.

### 📦 Motion Semantic Classification (S127, ADR-O-328)
- 📁 `dom/traversal_schema.py`
- **`MovementPlanStatus`:** `MICRO_MOVEMENT` (<0.1) / `MACRO_TRAVERSAL` / `ACCEPTED`.
- **`MovementPlanResult`:** `MICRO_MOVEMENT` не требует `proposal`.
- **`TraversalProposal` (C1, ADR-410):** + `final_location_id` / `final_node_id` (пустые = TARGET_UNKNOWN) — финал всего маршрута для согласования повторных эмиссий (сравнение — этап C2); `target_node` остаётся точкой текущего лега.

🚫 **КАУЗАЛЬНЫЕ ЗАПРЕТЫ (Секция 4):**
- ❌ Boundary resolution при создании traversal.
- ❌ MovementEngine заполняет `target_location_id`.
- ❌ `MovementIntent` без `domain` (Rule 88).
- ❌ `scene_manager.apply_changes()` из подписчика (Rule 4).
- ❌ Прямая мутация `npc["position"]` (Rule 1).
- ❌ `LifeEngine._simulate_major` для NPC в `MOVING` (ADR-154).
- ❌ Перезапись `status="MOVING"` в `apply_changes` (ADR-130.1).
- ❌ Создание `TraversalState` на `traversal_complete` (ADR-130.2).
- ❌ `TraversalProposal` для `MICRO_MOVEMENT` (ADR-O-328).

---

## 5. 🔗 ФИЗИОЛОГИЯ, БОЙ И СОН (Physiology, Combat & Sleep)

**Поток:** Контакт → `ImpactIntentDTO` → `PhysiologyPayload` → `body_state` → `LifeStatus` / `CouplingProfile`

### 📦 `InjuryDTO`
- 📁 `mod/delta_payloads.py`
- `damage_type`, `target_zone`, `structural_damage`, `functional_loss`, `critical_effects` (ADR-123: только инфо-теги).

### 📦 `PhysiologyPayload`
- 📁 `mod/delta_payloads.py`
- `hp_delta`, `pain_delta`, `blood_loss_delta`, `fatigue_delta`, `shock_impulse`.
- **ADR-109:** `shock_impulse` поддерживает отрицательные дельты.
- **ADR-122:** `affective_load` убран.

### 📦 `LifeStatus`
- 📁 `dom/vital_state.py`
- Enum `ALIVE` / `DEAD`. **ЕДИНСТВЕННЫЙ** источник (ADR-123).

### 📦 `BODY_STATE_DISABLED`
- 📁 `mod/npc_state.py`
- Sentinel: `disabled=True, shock_impulse=1.0, pain=100.0` (NPIC).

### 📦 `NPCState.body_state`
- 📁 `mod/npc_state.py`
- Dict: `current_hp` (SSOT), `pain` (0-100), `fatigue`, `blood_loss`, `consciousness`, `shock_impulse`, `injuries`, `life_status`, **`coupling_profile`** (S189), **`sleep_onset_tick`** (int|None — ФАКТ сна, O-375: строго `is not None`, тик 0 валиден; единственный писатель — SleepLifecycleService Фазы 0.6), **`wake_duration`** (незажатый homeostatic аккумулятор).
- Сон = цепочка фактов: intent → SleepOnsetEligibility (BED+settled+alive) → факт → coupling-сон-семейство (без факта потолок DROWSY). Deliverability тел к кроватям — DEBT-SLEEP-DELIVERY (roadmap §5.3).

### 📦 `attack_roll` / `ImpactEngine`
- 📁 `svc/game/combat_math.py` / `svc/combat/impact_engine.py`
- **D&D 5e контракт (ADR-164).** Возвращает `ContactLevel`: `MISS`, `GLANCING`, `PARTIAL`, `SOLID`, `PERFECT`.
- 🚫 **ЗАПРЕТ:** Вычисление попадания вне `combat_math.py`.

### 📦 `CouplingProfile` (S189, ADR-O-356)
- 📁 `dom/body.py`
- **Режим телесной связанности.** Поля: `external_vision_mult`, `external_hearing_mult`, `motor_output_mult`, `memory_activation_mult`, `imagination_mult`, `coupling_mode` (Enum).
- Вычисляется каждый тик из `sleep_pressure` + `arousal` через `CouplingResolver`.
- 🚫 **ЗАПРЕТ:** Скриптовые флаги `is_sleeping`.

### 📦 `DreamSignal` (S189)
- 📁 `dom/events.py`
- **Сигнал сна.** Генерируется `DreamGenerationService` из `PerceptualKernel`. `EventType` = `DREAM` / `NIGHTMARE`.
- При пробуждении конвертируется в `affective_load` + `threat_gradient` (DreamResidue).

🚫 **КАУЗАЛЬНЫЕ ЗАПРЕТЫ (Секция 5):**
- ❌ `CombatSubscriber` пишет `EmotionPayload` (Rule 9).
- ❌ `shock_impulse` без decay (Rule 28).
- ❌ `hp <= 0` как смерть (Rule 38).
- ❌ Мёртвый игрок действует (Rule 59).
- ❌ Чтение `pain`/`fatigue` без `/100.0` (Rule 63/64).
- ❌ Прямая запись в `state.hp` (ADR-HP-UNIFICATION).

---

## 6. 🔗 МУТАЦИЯ И ЭМОЦИИ (State Mutation & Affective)

**Поток:** Payloads → `DeltaBuffer` → `AffectiveIntegrator` → `EmotionPayload`

### 📦 `DeltaDomain`
- 📁 `mod/state_delta.py`
- Enum (SSOT — код): `SOCIAL`, `EMOTION`, `REPUTATION`, `IDENTITY`, `PHYSIOLOGY`, `SPATIAL`, `PERCEPTION`, `WILL`, `DOPAMINE`, `ECONOMY`, `RELATIONSHIP` (S324/ADR-O-418).

### 📦 Payload DTOs
- 📁 `mod/delta_payloads.py`
- **`PerceptionPayload`:** `threat_gradient_delta`, `uncertainty_delta`, `anomaly_score_delta`.
- **`EmotionPayload`:** Порождается ТОЛЬКО после фазового перехода (Фаза 9).
- **`IdentityPayload`:** `compliance_bias_delta`, `initiative_suppression_delta`.
- **`ReputationPayload`:** Дельта репутации (VillageMemoryField).

### 📦 `NeedDeltaPayload` / `DeltaDomain.RELATIONSHIP` (S326, ADR-O-418)
- 📁 `mod/delta_payloads.py`, `mod/state_delta.py`
- **RE M2/D — первый живой needs-writer:** need_id ∈ {sexual, intimacy} (закрытый реестр M1a), три аккумулятора + `source_event_id` (UUID). Политика ADDITIVE; кламп [0,1] — на apply-стороне `RelationshipStateStore.apply_need_deltas`. Путь: `RelationshipEventSemantics` (Фаза 8, dormant за `RELATIONSHIP_EVENTS_ENABLED`, pure reducer) → delta_buffer → сплит ДО DRSL (Фаза 9 integration — primary; Фаза 10 commit_phase — LOD-защита) → `StateApplicator.apply_relationship_deltas` (per-delta `Cause`; `MissingProvenanceError`) → `update_needs` → Store.
- 🚫 **ЗАПРЕТ:** RE-дельты мимо delta_buffer/StateApplicator (гвард apply_batch); запись в shared_context-копию сцены — носитель по правилу commit_phase (`is_player_turn`); формулы §6 в этом слое (№15); `RE_NEEDS_EVENT_MAGNITUDE` — CALIBRATION_CANDIDATE.

### 📦 `Cause` / `CausalEntry` / `CausalChain`
- 📁 `mod/psychological.py`
- **Stage 1 Task 1.2 / 1.4:** Provenance и Causal Ledger API.
- **`Cause` (frozen):** `source_event_id`, `source_action_id`. Обязателен для `StateApplicator.apply`.
- **`CausalEntry`:** Паспорт изменения состояния. Пишется только в `StateApplicator` (в `causal_ledger`).
- **`CausalChain` (frozen):** 8-шаговая причинная цепочка. Возвращается `NPCState.trace_causal_chain()`.
- 🚫 **ЗАПРЕТ:** `StateApplicator.apply` без `cause`; Прямая мутация `causal_ledger`.

### 📦 StateDeltaProposal / DeltaGate (S238, AG1 E2.0; ADR-O-377-контур)
- 📁 `svc/memory/delta_gate.py`, `dom/state_delta_proposal.py`
- **Единственный мост интерпретация→состояние** (INV-LLM-NOT-SSOT): `WHITELIST: Dict[field → (lo, hi, consumer)]` → кламп → идемпотентность по trace_id (AG1-INV-TRACE-ONCE) → применение через StateApplicator; Python — SSOT дельт.
- Событие `EXPERIENCE_DELTA_COMMITTED` (EventDTO) — трасса причинности для Chronicaler (observation-only).
- 🚫 **ЗАПРЕТ:** прямое применение Proposal мимо Gate/Applicator; расширение WHITELIST без вердикта (междоменный мост — O-382-табу); LLM→DeltaGate для session-семантики (это домен MemoryManager); приглашение `experience_delta` как факта мира.

🚫 **КАУЗАЛЬНЫЕ ЗАПРЕТЫ (Секция 6):**
- ❌ Обход `AffectiveIntegrator` (§2.1, §3.9).
- ❌ `TICK_CATCHUP` (Rule 16).
- ❌ Смешивание эмоционального остатка с физиологией (ADR-O-206).

---

## 7. 🔗 ЭПИСТЕМИЧЕСКИЙ СЛОЙ (Epistemic Core — S188-S311)

**Поток:** `COMMUNICATION_CLAIM` → `ClaimEvent` → `EpistemicRecord` → `EpistemicContext` → `epistemic_modifiers` → `DecisionHub`

### 📦 `Proposition`
- 📁 `dom/epistemology.py`
- **Семантическое ядро утверждения.** Enum-структура: `STOLE`, `HELPED`, `ATTACKED`, `BETRAYED`, `PRAISED`, `WARNED`.
- 🚫 **ЗАПРЕТ:** Proposition как World Truth.

### 📦 `ClaimEvent`
- 📁 `dom/epistemology.py`
- **Событие утверждения.** Поля: `speaker_id`, `listener_id`, `proposition`, `target_id` (о ком), `confidence`, `tick`.
- Преобразуется из `EventDTO` через `ClaimEventSubscriber`.

### 📦 `EpistemicRecord`
- 📁 `dom/epistemology.py`
- **Субъективное убеждение в EpistemicStore.** Поля: `proposition`, `confidence` (0-1), `source_id`, `last_updated_tick`, `provenance` (chain of claims).
- 🚫 **ЗАПРЕТ:** `confidence` как `truth_probability`; Отрицательный `confidence` (защита `max(0.0)`).

### 📦 `EpistemicContext`
- 📁 `dom/epistemology.py`
- **Изолированный контекст для DecisionHub.** Поля: `perceived_claims`, `perceived_beliefs`, `max_confidence`. Формула `to_modifiers()` использует `max_confidence * 0.992`.
- 🚫 **ЗАПРЕТ:** Хранение World Truth; `perceived_*` поля заменяются на факты.

### 📦 `EpistemicStore`
- 📁 `svc/npc/epistemic_store.py`
- **Per-agent хранилище убеждений.** Методы: `record_claim`, `get_beliefs`, `to_dict` / `from_dict` (round-trip, S193).
- 🚫 **ЗАПРЕТ:** Глобальный store (только per-agent); DELETE операции.

### 📦 `ConclusionPredicate` / `ConclusionProposal` / `ConclusionRecord` (S247, ADR-O-381)
- 📁 `dom/conclusions.py`, `svc/memory/conclusion_{engine,gate,runtime}.py` + `svc/npc/conclusion_store.py`
- **EXPERIENCE → CONCLUSION (semantic leap):** машино-пригодный триплет (subject, predicate, object) + confidence [0..1] + evidence[event_ids → L1] + source=DIRECT_EXPERIENCE. Predicate-реестр ЗАКРЫТ (старт: IS_DANGEROUS; расширение = мини-ADR). ConclusionGate — мембрана по образу DeltaGate (Gate = аудит, не писатель; идемпотентность (trace_id, subject, predicate)); ConclusionStore.apply — единственный write-path; per-agent RAM + round-trip `scene_state["conclusions"]` (своя SQLite запрещена). NO-VACUUM: без нового опыта нет вывода. `BC1_ENABLED` default OFF (INV-BC1-NOOP); событие `CONCLUSION_FORMED` (observation-only).
- 🚫 **ЗАПРЕТ:** conclusion как флаг поведения (avoid_*); фразы/текст в триплете; write мимо ConclusionGate; confidence = truth; CONCLUSION→EXPECTATION до BC-2 (мост закрыт ADR-O-381 F3а).

### 📦 `BeliefModifierResolver` / `BeliefRevisionEngine`
- 📁 `svc/npc/belief_revision_engine.py`
- **Pure function ревизии.** Принимает `ClaimEvent` → обновляет `EpistemicRecord`.
- **Trust-Based Reliability (S199):** При `trust < -30` → обратный эффект (confidence падает).
- 🚫 **ЗАПРЕТ:** `max(0.0)` guard только для update (S201 fix: применять и для create).

### 📦 `BeliefDelta`
- 📁 `mod/npc/beliefs.py`
- **Stage 0 Task 0.6:** Frozen dataclass дельты для `BeliefState`.
- Генерируется `BeliefTransitionEngine.commit()` (единственный write-path). Применяется `StateApplicator.apply_belief_delta()`.
- 🚫 **ЗАПРЕТ:** Прямая мутация `state.beliefs.update()` вне `StateApplicator`.

### 📦 `COMMUNICATION_CLAIM`
- 📁 `svc/events/event_types.py`
- **EventType для передачи Proposition** через `EventBus`. Не содержит текста.

🚫 **КАУЗАЛЬНЫЕ ЗАПРЕТЫ (Epistemic Core — только специфичные; общие глобальные — §0):**
- ❌ `DecisionHub` читает `EpistemicStore` (только `Dict[str, float]`).
- ❌ L1 Chronicle хранит субъективные убеждения.
- ❌ proposition/confidence мутирует `RelationshipStore`/World State напрямую (Belief ≠ Truth, №51–53).

---

## 8. 🔗 ИДЕНТИЧНОСТЬ И ОНТОЛОГИЯ (Identity Layer & Chronicle)

**Поток:** L0 + L1 → L1.5 (PatternDetector) → L2.5 (Belief Engine) → L3 (EffectiveDrives)

### 📦 `TraitDriftEvent`
- 📁 `dom/identity_events.py`
- **Запись давления в L1 Chronicle** (ADR-O-208). Поля: `tick_id`, `target_id`, `source_id`, `effect_value`, `observation_weight`, `event_type`, `axes` (ADR-O-461, PE Этап 3: структурный расклад давления по осям личности fear/control/significance/desire, Σ|·| ≤ 1, заполняется создателем события; пусто — без расклада; разрешён в формулах агрегаторов, в отличие от event_type — provenance). Immutable. Персистенция: `l1_chronicle_events.axes_json` (SQLite, миграция колонкой).

### 📦 `EvidenceOfPersistence`
- 📁 `dom/identity_events.py`
- **Агрегированная статистика (L1.5).** `source_id`, `cumulative_effect`, `behavior_variance`. Чистая математика, без психологии.

### 📦 `CrystallizedBelief`
- 📁 `dom/identity_events.py`
- **Психологическая проекция (L2.5).** `source_id`, `trait`, `weight` (0-1), `last_updated_tick`.
- **ADR-O-306/307:** Асимметричная травма (x6) для опровержений.

### 📦 `LifeProject` / `IdentityPressureVector`
- 📁 `svc/npc/life_project_resolver.py`
- **FSM идентичности (L2.7).** Управляется Identity Pressure Vector.
- 🚫 **ЗАПРЕТ:** Мгновенная смена; Бусты в `LOST`/`SEARCHING`.

🚫 **КАУЗАЛЬНЫЕ ЗАПРЕТЫ (Секция 8):**
- ❌ Удаление из `L1Chronicle` (Rule 28, append-only).
- ❌ Кэширование L3 (ADR-O-208, эфемерность).
- ❌ Фоллбэк на L0 в `InterpretationEngine`.
- ❌ Скалярный `identity_crisis` вместо Pressure Vector.

---

## 9. 🔗 ПРЕЗЕНТАЦИЯ И UI (Presentation & Frontend)

**Поток:** Runtime → `WorldSnapshotDTO` → 3-Channel DTOs → Фронтенд

### 📦 `WorldSnapshotDTO`
- 📁 `dom/snapshot.py`
- `npc_positions` (Dict[str, NPCPositionDTO]), `active_traversals`, `avatar_state`, `ambient_phenomenology`, `player_body_topology`, **`perceived_narratives`** (S158), `visual_dto`, `audible_dto`.

### 📦 3-Channel Presentation (S147, ADR-O-331)
- 📁 `dom/presentation.py`
- **`VisualDTO`:** `Tuple[NPCVisualState, ...]`.
- **`AudibleDTO`:** `Tuple[VoiceAudio, ...]`, `Tuple[BreathingAudio, ...]`.
- **`NarrativeDTO`:** Текстовая проекция.
- 🚫 **ЗАПРЕТ:** Зависимость каналов друг от друга (Visual First).

### 📦 `BodyTopology` / `Item` / `BodySlot` (S147)
- 📁 `dom/body.py`
- **D&D 5e Encumbrance.** `BodyTopology`: слоты (hands, belt, pockets, backpack, worn, hidden) + contents.
- **`Item`:** `item_id`, `name`, `weight`, `bulk`, `value`, `item_type`, `properties`.
- **`BodySlot`:** `slot_id`, `slot_type`, `body_part`, `capacity`, `max_bulk`, `concealment`.

### 📦 `AvatarStateDTO` / `PlayerPerceptionDTO`
- 📁 `dom/snapshot.py`
- **Avatar:** Непрерывные скаляры + `life_status`.
- **Perception:** `embodied_traces`, `peripheral_cues`, `manifestations`, `active_perceptions`, `avatar_desync`.

### 📦 `ManifestationDTO` / `EmbodiedTraceDTO`
- 📁 `dom/snapshot.py` / `dom/embodied_trace.py`
- **Наблюдаемое проявление NPC.** `npc_id`, `tags` (List[str]). НЕ эмоция!
- Моторный след: `instability`, `micro_pause`, `action_interruption`.
- Внешняя физиология (Шаг 1.0, S468): `pallor` (бледность от кровопотери), `breathlessness`
  (одышка от усталости/боли) — производные фактов `body_state`, поля опциональные (legacy-совместимо).
  Cue-ключи `PALE` и `SHORT_OF_BREATH` идут в peripheral_cues; наблюдатель не получает чисел состояния (§27 К18, тест `test_body_manifestation_axes.py::test_no_telepathy_in_projection`).

### 📦 `NPCVisualState`
- 📁 `dom/presentation.py`
- `npc_id`, `display_name`, `name_certainty`, `pose_overlay`, `gaze_arrow`, `blur_intensity`.

🚫 **КАУЗАЛЬНЫЕ ЗАПРЕТЫ (Секция 9):**
- ❌ Телепатия в UI (Rule 11).
- ❌ DM читает внутренние состояния напрямую (Rule 23).
- ❌ Показ эмоций (Rule 35) — только проявления (tense, rigid).
- ❌ Смешивание cues и manifestations (Rule 36).

---

## 10. 🔗 СОЦИАЛЬНЫЙ СЛОЙ И END-SCREEN (Social & Fate)

**Поток:** `NPC_SPOKE` → `SocialSubscriber` → `RelationshipStore` → `FateTracker` → `EndScreenData`

### 📦 `CausalEmissionPacket` / `CausalPressureVector` (ADR-O-209/210) — ❌ УДАЛЕНО ИЗ PRODUCTION
- 📁 `dom/causal_state_vector.py` — **ФАЙЛ УДАЛЁН из production** (в backend/app классов нет, греп 2026-12-08; локальные копии остались только в sandbox-тестах: backend\tests\sandbox\calibration\contracts.py, backend\tests\sandbox\calibration\isk.py, backend\tests\sandbox\micro\test_social_phase_transition.py — задокументированный скелет калибровочной лаборатории (ADR-O-211, TZ Лаборатории Часть II), не production-контракты; ADR-O-209/210 — исторические).
- **CFL излучение.** `npc_id`, `position`, `pressure_vector` (5D: fear, control, significance, desire, volatility), `decay_radius`, `signature_hash`.
- 🚫 **ЗАПРЕТ:** Прямая интерференция метрик агентов; CFL как персистентное состояние.

### 📦 `FateTracker` / `FateOutcome` (S198)
- 📁 `svc/social/fate_tracker.py`
- **Отслеживание судеб NPC.** `FateOutcome`: `ALIVE`, `DEATH`, `ESCAPE`, `BROKEN` (5 тиков CRITICAL подряд, S199).
- Поля: `stability` (связано со `stress`), `threat` (связано с `threat_gradient`).

### 📦 `EndScreenData` / `EndScreenDataBuilder` (S198)
- 📁 `mod/end_screen.py`
- **Финальный нарратив.** Поля: `verdict_text`, `fate_texts` (List[str]), `relationship_texts`, `stats`.
- Генерируется `EndScreenNarrator` из production-данных (без ручных инъекций).

### 📦 `SocialDelta` / `RelationshipUpdate`
- 📁 `svc/memory/relationship_store.py`
- **SSOT отношений (0-100).** Детерминированные триггеры (S199): gossip (-2.0), accuse (+1.0 fear), praise (+1.5 trust).
- 🚫 **ЗАПРЕТ:** `relationship_cache` в `NPCState`; Ручные инъекции.

🚫 **КАУЗАЛЬНЫЕ ЗАПРЕТЫ (Секция 10):**
- ❌ Ручные инъекции отношений в End-Screen.
- ❌ Игнорирование `trust < -30` в reliability.
- ❌ `FateTracker` без `_critical_ticks` счётчика.

---

## 11. 🔗 ТИК-ОРКЕСТРАЦИЯ И МУТАЦИИ (Tick Orchestration)

### 📦 `TickState`
- 📁 `dom/tick.py`
- **Иммутабельный снимок.** Preloaded блоки: `memory_weights_map`, `narrative_cache_map`, `social_modifiers_map`, `reputation_modifiers_map`, `economic_profiles_map`, `crystallized_beliefs_map`, `identity_traits_map`.
- Read-only сервисы: `relationship_store`, `spatial_service`, `spatial_query`.
- Frozen preloaded-карты (поздние срезы): **`affordance_facts_map`** (S239, O-378: weapon_access-факты, пустая карта = байт-идентичный False), **`object_target_map`** (S307, O-410 Этап 2: compute_object_target_facts nearest+lex), `epistemic_records`-соседство снапшотов.

### 📦 `TickMutation`
- 📁 `dom/tick.py`
- **Чистый результат Pipeline.** `npc_deltas`, `communication_intents`, `movement_intents`, `l1_drift_events`, `memory_events`, **`scores_trace_map`** (S190, telemetry).

### 📦 `TickResultDTO` / `GameActionResponse`
- 📁 `dom/tick.py` / `svc/game_loop/__init__.py`
- **Ядро:** `status`, `world_snapshot`, `npc_contexts`, `final_scene_state`.
- **GameLoop:** `dm_response`, `world_snapshot`, `will_conflict_data`. Возвращается как `dict` (ADR-161).

### 📦 `IdleEventProjection` (S334, ADR-O-421)
- 📁 `dom/idle_projection.py`
- **Наблюдаемая проекция idle-события мира (LC-IMPL-1, формат вербатим LC-01).** Frozen: `cause` (EventType продюсера), `target` (event.source), `value` (ProjectionValue: только наблюдаемое содержимое — Rule 11).
- **Транспорт:** game_loop.idle_tick → `return['events']` через `to_front()` (dict-контракт канала; FE не знает backend-классов).
- **Гейт восприятия:** мембрана ADR-O-360 (LOS+дистанция) + whisper-адресат; v1-словарь {ACTIVITY_OUTCOME, THEFT} + EXCLUDED-реестр (замок полноты).
- 🚫 **ЗАПРЕТ:** ментальные поля/StateDeltas в value; мутация мира; расширение словаря без вердикта Мастера.

### 📦 `WorldSnapshot`
- 📁 `mod/world_snapshot.py`
- **Stage 1 Task 1.3:** Замороженный срез реальности (deep copy).
- **Producer:** `TickOrchestrator` (в начале тика). **Consumer:** `EventCompiler`.
- Содержит: `tick`, `campaign_id`, `spatial_service`, `npc_positions`, `active_traversals`, `rng_seed`.
- 🚫 **ЗАПРЕТ:** Мутация `WorldSnapshot` после создания; Создание локальных снапшотов в фазах.

### 📦 `DRFBus` / `DRFExecutionContext` / `TickContext`
- 📁 `svc/drf_bus.py` / `svc/dto.py`
- Шина каузального арбитража (ADR-134) + scoped ledger (ADR-136).
- **`_TickContext`:** `@dataclass` (критично, S84), содержит `hub_event`, `rng_factory`.

🚫 **КАУЗАЛЬНЫЕ ЗАПРЕТЫ (Секция 11):**
- ❌ `TickPlayerResultDTO` из ядра.
- ❌ `movement_intents` покидают ядро.
- ❌ `_TickContext` без `@dataclass` (idle pipeline dies).

---

## 12. 🔗 СПЕЦИФИКАЦИИ СОБЫТИЙ (Event Types Registry)

**📁 `svc/events/event_types.py`**

| EventType | Источник | Payload |
|-----------|----------|---------|
| `NPC_SPOKE` | DialogueMaterializer | `speaker_id`, `intent_type`, `proposition` |
| `NPC_MOVED` | MovementEngine | `from_node`, `to_node`, `distance` |
| `PROXIMITY` | SpatialQuery | `distance`, `other_id` |
| `COMBAT_HIT` | ImpactEngine | `damage`, `contact_level` |
| `COMMUNICATION_CLAIM` | ClaimEventSubscriber | `Proposition` (нормализованная) |
| `DREAM` / `NIGHTMARE` | DreamGenerationService | `DreamSignal` |
| `OFFER_JOB` / `REQUEST_SERVICE` / `SPREAD_RUMOR` | IntentEventAdapter | Коммуникативные интенты |
| `CALL_FOR_HELP` / `CHANGE_ROLE` / `WARN` | IntentEventAdapter | Социальные интенты |
| `TRADE` / `REPORT` | IntentEventAdapter | Экономические/инфо-интенты |
| `THEFT` | IntentEventAdapter (STEAL→THEFT, S209) | source=вор, radius=ExposureLevel.from_semantic("whisper") |
| `PLAYER_SPOKE` / `PLAYER_SUPPORTS` / `PLAYER_CONTRADICTS` | Player speech / Board (S255, O-405) | речь игрока = событие мира; доска = user-authored relation |
| `EXPERIENCE_DELTA_COMMITTED` | DeltaGate (S238) | вход опыта; arrival-time легален (STATUS-MODEL O-399) |
| `CONCLUSION_FORMED` | ConclusionGate (S247) | вывод из опыта; observation-only |
| `ACTIVITY_OUTCOME` | ActivityLifecycleService (S252) | терминал Living Activity; наблюдаемая проекция |
| `FLIRT_ACCEPTED` / `FLIRT_REJECTED` | SUPERBOX-приёмка (M2/D); живые продюсеры — фазы C/K | intimacy: pressure− / frustration+ (Фр1=C) |
| `INTIMATE_ENCOUNTER` | SUPERBOX-приёмка (M2/D); живые продюсеры — фазы C/K | sexual: pressure−, satiation+ (source+target) |
| `INTIMATE_REJECTION` | SUPERBOX-приёмка (M2/D); живые продюсеры — фазы C/K | sexual: frustration+ (путь 2) |

🚫 **ЗАПРЕТЫ:**
- ❌ Использование сырых строк вместо `EventType` enum.
- ❌ Новые `CommunicationIntent` без регистрации в `IntentEventAdapter._INTENT_EVENT_MAP`.
- ❌ `unknown` / `npc_spoke` fallback для известных интентов (ADR-O-349).

---

## 13. 🔗 RELATIONSHIP ENGINE — Phase A Contract (ADR-O-369)

**Поток (M0 — ТОЛЬКО контракт; рантайм не меняется):** `RELATIONSHIP_EVENTS` → `RelationshipEventSemantics` (фаза 8) → `RelationshipStateStore` (SSOT, писатель — StateApplicator, №5) → `RelationshipModifierResolver` (фаза 5) → `DecisionHub.apply_modifiers`. Медленный контур — раз в игровой день. Полный контракт: `architecture/relationship_engine.yaml` (45 узлов §5.0/§4.1, запреты №1–35, tombstones).

### 📦 Планируемые DTO (реализация — по фазам §10; контракты — ТЗ-RE-01 §5.1–5.5)
- **`NeedSlot`** (frozen, фаза B) — конфиг автора: target_pressure, deficit_threshold, importance, rigidity, substitutability, adaptability, satiation_capacity, object_binding, homeostatic, change_rate.
- **`NeedLevel`** (фаза B) — аккумулятор: current_intensity / satiation / frustration, каждый ∈ [0,1], event-provenance (О1).
- **`PreferenceModel` / `HardConstraint` / `AdaptationRecord`** (фаза B/I) — §5.1.
- **`DirectedRelationshipState`** (M1) — v2-схема: скаляры −100..100 + доменная часть [0,1]; `frustration_by_need` — read-only проекция NeedLevel.frustration (ADR-O-369 COLLISION).
- **`PairState`** (M1) — ТОЛЬКО объективные факты: shared_history, negotiated_agreements, investment.
- **`ExclusivityRequirement` / `AttractionVector`** (§5.2).
- **`RELATIONSHIP_PREDICATES`** (M4/E) — LOVES, DESIRES, TRUSTS_ME, FAITHFUL, COMMITTED, SATISFIED_WITH_ME — ТОЛЬКО эпистемические пропозиции (ЗЛ1).
- **`RELATIONSHIP_EVENTS`** (M2) — 20 событий §5.5.
- 📁 svc/social/relationship_state_store.py (IMPLEMENTED — M1a substrate, dormant: ADR-O-370; scene_state["relationship_state"], single-writer update_needs, frozen-DTO read; писатели — M2/D, G/H); полная карта — yaml.

🚫 **КАУЗАЛЬНЫЕ ЗАПРЕТЫ (Секция 13):**
- ❌ Tombstone-сущности не воскрешаются: Received (№20), Bond (РУ3), Infatuation (№35/аксиома 26), g и линз-класс (№34), k_up/k_down/τ_n, η_s-ускоритель.
- ❌ love_score/love_level/is_in_love, RomanticMarket/PartnerPool, exit_intention/stay_preference, RelationshipValue — grep-гейт линтера (backend/app).
- ❌ Сатурация не меняет давление/Satisfaction (№21); фрустрация — без прямого входа в PartnerDesire (ПД5); RU ленивый/канонический/⟂ кандидатам (№31/№32/аксиома 22); решение не меняет RU (№26).
- ❌ Формулы §6 и числа — НЕ в yaml и НЕ в реализации до гейтов фаз (№15); мораторий №35.2 до закрытия Р18.
- Проверка: `python scripts/lint_relationship_engine.py` (CI + pre-commit).

## 🧪 СПИСОК ПЕСОЧНИЦ (Fail Conditions)

Каждый запрет из этого реестра должен быть покрыт тестом. Ключевые инварианты:

### Foundation & Runtime
- `test_no_direct_mutation_of_position` (Rule 1)
- `test_no_direct_scene_change_in_resolver` (Rule 4)
- `test_pressure_modifies_utility_not_commands` (Rule 6 / L2)
- `test_willpower_gate_single_invocation_per_tick` (Rule 8)
- `test_l1_chronicle_append_only` (Rule 28, ADR-O-208)
- `test_l3_ephemeral_invariant` (ADR-O-211 / IMMUNE-001)
- `test_kernel_rng_determinism` (ADR-O-301)
- `test_no_global_random_in_kernel` (ADR-O-301)
- `test_decision_hub_requires_rng` (ADR-O-301)
- `test_ontology_violation_kills_tick_on_nan` (ADR-O-207)

### Perception & Epistemic
- `test_no_telepathy_in_ui_observation` (Rule 11)
- `test_perceptual_kernel_survives_legacy_roundtrip` (Rule 31, ADR-115)
- `test_telepathy_epistemic_barrier` (S158)
- `test_epistemic_modifier_attribution` (S190, SUPERBOX-005)
- `test_epistemic_isolation` (S191, SUPERBOX-006)
- `test_epistemic_observation_divergence` (S192, SUPERBOX-007)
- `test_epistemic_membrane_hardening` (S192.1, SUPERBOX-008)
- `test_epistemic_persistence` (S193, SUPERBOX-009)
- `test_epistemic_decision_divergence` (S194, SUPERBOX-010)
- `test_epistemic_action_causation` (S195, SUPERBOX-011)
- `test_epistemic_world_event` (S196, SUPERBOX-012)
- `test_epistemic_second_order` (S198, SUPERBOX-013)
- `test_epistemic_player_belief` (S201, SUPERBOX-014)
- `test_epistemic_runtime_closure` (S201, SUPERBOX-015)

### Body & Physiology
- `test_somatic_urgency_modulated_by_willpower` (ADR-O-143)
- `test_manifest_tags_not_emotions` (ADR-O-147)
- `test_player_body_state_survives_save_load` (Rule 54/55, ADR-128)
- `test_hp_double_truth_invariant` (ADR-HP-UNIFICATION, S86)
- `test_effective_drives_not_cachable` (ADR-O-208)

### Spatial & Traversal
- `test_movement_processed_once` (Rule 18, ADR-066)
- `test_bridge_includes_active_traversals` (Rule 21, ADR-071)
- `test_boundary_node_not_movement_goal` (ADR-145)
- `test_apply_changes_does_not_overwrite_active_traversal` (ADR-130.1)
- `test_apply_changes_snaps_position_on_traversal_complete` (ADR-130.2)
- `test_life_engine_skips_moving_npcs` (ADR-154)
- `test_spatial_factory_used` (ADR-TZ04-4)

### Identity & Beliefs
- `test_trait_drift_event_contract_no_legacy_fields` (ADR-O-208.1)
- `test_pattern_detector_math_correct` (ADR-O-305A)
- `test_asymmetric_trauma_x6` (ADR-O-307)
- `test_belief_decay_model` (ADR-O-305.1)
- `test_belief_engine_no_direct_l1_read` (ADR-O-305)

### Relationship Engine
- `test_re_m2d_needs_chain` (ADR-O-418: EventBus → Фаза 8 drain → delta_buffer → сплит Фазы 9 → apply_relationship_deltas → Store; Control/Treatment; флаг-полярность)

### Infrastructure
- `test_drf_bus_instance_level_not_default_factory` (Rule 73, ADR-134)
- `test_drf_pipeline_receives_execution_context_not_bare_bus` (Rule 76, ADR-136)
- `test_drf_scoring_additive_not_clamp` (Rule 80, ADR-135)
- `test_no_zombie_readers` (ADR-TZ04-1)
- `test_no_random_uniform_in_apply_change` (ADR-TZ04-2)
- `test_metadata_scene_change_routing` (ADR-TZ04-5)
- `test_no_print_in_movement_engine` (ADR-TZ6-1)
- `test_willstate_single_definition` (ADR-TZ6-1)
- `test_no_silent_failures_in_tick_orchestrator` (ADR-TZ6-1)

---

---

## 14. 🔗 CHARACTER CHRONICLE — AUTHORING CONTRACT (ADR-O-420, S311)

**Поток (Слой 0 AUTHORING → COMPILER):** авторский текст → `BiographyDecomposer` (детерминированный препарсинг якорей + LLM `FACT_EXTRACTION`) → `BiographyDecomposition` (transient) → вопросы `ClarificationQuestion` → «Принять как канон» → `ChronicleDocument/ChronicleEntry` (канон `config/npc/chronicles/`) → `ChronicleSeeder` → стартовое состояние ДО первого тика (EventMemory day<0 / RelationshipStore / TruthState / BeliefState / AffectiveImprint). Трек вне тик-пайплайна; тик-контур и каузальное ядро не расширяются.

### 📦 `ChronicleDocument`
- 📁 `dom/chronicle.py` (CCH-1)
- Документ хроники NPC: `chronicle_id`, `npc_ref`, `author_text` (append-only по абзацам), `entries`, `white_spots`, `canonical`/`canonical_version`, `schema_version=1`. Хранилище: канон `config/npc/chronicles/<npc_id>.json` + черновики `saves/<campaign>/chronicle_drafts/`.
- 🚫 **ЗАПРЕТ:** запись `LLM_DRAFT` в канон (INV-LLM-NOT-SSOT); мутация `author_text` задним числом.

### 📦 `ChronicleEntry`
- 📁 `dom/chronicle.py` (CCH-1)
- Единица машинной хроники: `entry_id = md5(chronicle_id:fragment_ord:ordinal)` (replay-safe), `historical_age/year`, `kind ∈ {EVENT, RELATIONSHIP, LOCATION, EFFECT, BELIEF_SEED, OBSERVATION, KNOWLEDGE_LINK, TRAIT_SEED}`, `subject_id/object_id` (EntityRef/WhiteSpotRef), `payload` (frozen dict по схеме kind), `causes: Tuple[CauseRef, ...]`, `provenance ∈ {LLM_DRAFT, AUTHOR_CONFIRMED, AUTHOR_AUTHORED}`, `open_questions`.
- 🚫 **ЗАПРЕТ:** seed-скаляры без `origin_ref` (антипример «Любовь = 0.8»); uuid для entry_id.

### 📦 `WhiteSpot`
- 📁 `dom/chronicle.py` + `services/chronicle/white_spot_registry.py` (CCH-1)
- Намеренно неопределённая сущность: `label`, `context_hint`, `resolution_state ∈ {OPEN, RESOLVED_AS_NPC, RESOLVED_AS_UNKNOWN, RESERVED}`, `resolution_ref`. Не тик-агент; участвует в событиях/отношениях хроники.
- 🚫 **ЗАПРЕТ:** авто-резолюция любым сервисом; писатель `resolution_state` — только действие автора в UI (writer-guard).

### 📦 `KnowledgeLink`
- 📁 `dom/chronicle.py` (CCH-1)
- Время знания: `event_ref` (ChronicleEntry), `knower_id` (EntityRef), `learned_age/year`, `channel ∈ {WITNESSED, TOLD, OVERHEARD, DEDUCED, UNKNOWN}`, `certainty`. Инвариант `learned_age ≥ historical_age`. Seed: `EventMemory.known_by/hidden_from` + `EpistemicRecord.first_observed_tick`; `unknown ⇒ ноль записей` (Vacuum-семантика).
- 🚫 **ЗАПРЕТ:** вычисление одной оси времени из другой; знание там, где хроника фиксирует `unknown`.

### 📦 `BiographyDecomposition`
- 📁 `dom/chronicle.py` (CCH-2, transient)
- Результат декомпозиции фрагмента: `items: Tuple[DecompositionItem(kind, draft_payload, confidence, needs_confirmation, question), ...]`. Не канон, не персистится как истина; после «Принять как канон» → `ChronicleEntry(provenance=AUTHOR_CONFIRMED)`.
- 🚫 **ЗАПРЕТ:** интерпретация как World Truth; молчаливый fallback при невалидном ответе LLM (retry → «не разобрано»).

### 📦 `ClarificationQuestion`
- 📁 `dom/chronicle.py` (CCH-2)
- Вопрос автору: `question_id`, `target_span`, `options: Tuple[ClarificationOption, ...]` + свободный ввод; опции {SELECT_EXISTING_NPC, CREATE_NEW_NPC, UNKNOWN_PERSON, LEAVE_WHITE_SPOT}; вариант «оставить белым пятном» обязателен всегда (П3).
- 🚫 **ЗАПРЕТ:** канонизация фрагмента при открытом вопросе без выбора «белое пятно» (блок с fix_hint, «Save = Contract»).

**Статус: CCH-1/CCH-2 реализованы (S332/S335): домен + store + WhiteSpot-registry + origin-проекция + BiographyDecomposition/ClarificationQuestion (нормализатор с мембраной vague-relation, INV-LLM-NOT-SSOT) живут; потребители UI — CCH-3.** Вспомогательные `EntityRef` (resolved/new_npc/white_spot/unknown_person) и `CauseRef` (cause_kind ∈ {EVENT, RELATIONSHIP, TRAIT, NEED, OBSERVATION, UNKNOWN}; UNKNOWN легален) — внутри домена. Изменение схемы — ревизия ADR-O-420.

---

## 15. 🔗 UNIVERSAL SEMANTIC LAYER (ADR-O-437, S380-S410)

**Поток:** биографический контур (ChronicleEntry → BiographyAdapter → USLUnit) + игровой контур (IntentSemanticField → InteractiveLanguageAdapter → USLUnit). USLUnit — transient, не персистится (прецедент BiographyDecomposition §14).

### 📦 `USLUnit`
- 📁 `dom/usl.py` (USL-1.1, S380)
- **Минимальная единица смысла (transient-DTO).** `unit_id` (md5), `source_ref` (USLSourceRef), `text_span`, 8 кортежей: `entities`, `events`, `temporal`, `causal`, `relations`, `modality`, `epistemics`, `context`. Frozen, stdlib only.
- **USL-1.5 (S410):** CanonicalRegistry bridge — `intent_compressor._resolve_npc_by_name` canonical-first via `_ensure_registry_cache()` (alias_to_npc). «Орму» автора = «Орму» игрока (§5.4).
- 🚫 **ЗАПРЕТ:** персистирование в любом store (USL-3); PLAYER_ASSERTION → AUTHOR_CANON (USL-2); USL пишет в TruthState/канон/EventMemory/EpistemicStore.

### 📦 `USLTimeExpression` (вложенный в USLUnit)
- 📁 `dom/usl.py`
- **Временная конструкция (6 форм).** `kind ∈ {POINT, DURATION, INTERVAL, ORDER, RELATIVE, UNKNOWN}`, `anchor` (USLAnchorKind), `value`, `relative_to`, `source_span`. Conservative: input → `temporal=()` (честный empty — Temporal Extractor — future work USL-1.5+).

### 📦 Вложенные типы (16 frozen dataclass + 4 enum, `dom/usl.py`)
- `USLSourceKind` (9), `USLSourceRef`, `USLEpistemics`, `USLEntityRef`, `USLPredicate` (15), `USLEvent`, `USLTimeKind` (6), `USLAnchorKind` (7), `USLCausalRelation` (4), `USLCausalLink`, `USLRelation`, `USLModality` (4), `USLModal`, `USLContext`, `make_unit_id()`.
- 🚫 **ЗАПРЕТ:** расширение USLPredicate без мини-ADR; смешение DURATION и RELATIVE; ORDER → CAUSES автоматически; скаляры в USLRelation.

**Статус (исправлено 2027-01-01, S466-тер): REMOVED/НЕ РЕАЛИЗОВАНО** — кластер USL удалён из кода (501b4fec; USLUnit в коде 0); строки ниже — историческая запись спеки, не факт кода (§13.5: код > документы). Прежняя метка «реализованы (S380-S410)» была ложной. BiographyAdapter (USL-1.2) + InteractiveLanguageAdapter (USL-1.3) + Free ASSERT path (USL-1.4, `8caefebc`) + CanonicalRegistry bridge (USL-1.5, S410). IPT 54/0/0 + USL pytest 96/96. 0 feature flags.
*Версия: 10.0 (USL: +§15 Universal Semantic Layer — USLUnit + USLTimeExpression + 16 вложенных типов, ADR-O-437)*
*Сессия: S410 | Записей 📦: 80 | Список песочниц — канон (запрет → тест) | IPT 51/51 | Архив v8.0: git show b59dac3f*