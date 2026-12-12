# ENIGMA — ARCHITECT IMPLEMENTATION TASK
## EMB-1 — ТЕЛЕСНОСТЬ ОБЩЕНИЯ NPC: НАМЕРЕНИЕ → ТЕЛО → СЛОВО
### Замыкание соматического контура речевого конвейера

**Тип работы:** Архитектурная координация → реализация → интеграция → проверка
**Приоритет:** HIGH
**Основание:** обратная связь владельца, сессия V.0.5.4.7.7:
> «Силы нужно направить на общение НПС. Большую часть времени я был занят именно этим. К примеру НПС должен превращать своё намерение в телесное действие, а за ним в слова — передачу своей мысли другому НПС. Когда я подхожу к Тени и задаю ему неудобные вопросы, и хочу скрутить его, он мог бы и устранить меня наверное, он же по сюжету убийца, но он продолжает говорить. Разберись в телесности в общении, чтобы НПС ощущались живыми людьми с индивидуальным характером, согласно их ролям, полу и социальному положению.»

**Исходный срез:** `Enigma-V.0.5.4.7.7_-_3`
**Область:** речевой конвейер (`phases/post_decision.py` → `TaskScheduler` → `DialogueExecutor` → `DialogueMaterializer` → presentation), соматический слой (`ManifestationState`, `MicroEvent`), контур угрозы (`affective/`, `causal_slice_threat.py`, `combat/`), НПС↔НПС (T-04), индивидуальные профили (L0/L1/L2, voice-архетипы, `status_profile`).

---

# 1. ЦЕЛЬ ЗАДАНИЯ

Сделать общение NPC телесным. Намерение NPC должно проходить через тело **до** того, как станет словом; реплика должна сопровождаться наблюдаемым телесным действием; давление игрока должно иметь телесные последствия вплоть до эскалации и насилия; тела должны быть индивидуальными — по роли, полу и социальному положению.

Целевая схема конвейера (канонический порядок, Устав 2.2 — слои 2/4/5):

```
INTEND      (DecisionHub.compute: TALK/WARN/INTIMIDATE/FLEE/ATTACK)
  → SPEAK-GATE  (derive_can_speak: тело способно говорить?)
  → ATTEMPT     (SpeechWindup: вдох / поворот к адресату — наблюдаемое окно, прерываемое)
  → BODY        (тeлесные маркеры: Python выбирает по ManifestationState + психике + идиомам)
  → WORDS       (LLM: только слова, детерминированные директивы громкости/длины/стиля)
  → WITNESS     (NPC_SPOKE + body_markers; радиус слышимости = exposure_radius)
  → LISTENER    (тело слушателя реагирует: микромимика/поза; маркеры видны собеседнику)
  → MEMORY      (L2-память обоих участников: «он сжал пальцы, когда я спросил про шёлк»)
```

Три симптома, которые должны исчезнуть после выполнения ТЗ:

1. **«Бестелесная речь».** NPC произносит реплику без тела: ни позы, ни взгляда, ни дыхания в момент речи; в облаке реплики и журнале — только текст.
2. **«Тень продолжает говорить».** Игрок давит на NPC-убийцу неудобными вопросами и угрозами — NPC отвечает словами до бесконечности: не телесно реагирует, не предупреждает телом, не уходит, не срывается в атаку.
3. **«Одинаковые тела».** Люся, Торнин и Тень одинаково держат себя в разговоре: индивидуальность (роль, пол, статус, характер) видна только в тексте реплики.

**Задача архитектора — замкнуть существующие соматические контуры и подключить их к речевому конвейеру, а не построить параллельную систему телесности.** Все физические словари (ManifestationState, MicroEvent), контуры угрозы и маски уже существуют — разорвано только соединение между ними и моментом речи.

---

# 2. ДИАГНОСТИКА: ПОЧЕМУ ТЕНЬ «ПРОДОЛЖАЕТ ГОВОРИТЬ»

Корневые причины подтверждены чтением кода среза V.0.5.4.7.7.

**R1. Речь запрещено проводить через тело — by design.**
Системный промпт NPC: «Не описывай свои действия (например, „идёт к двери“). … Не используй *звёздочки* и ремарки — только слова реплики» (`backend/app/services/execution/dialogue_executor.py`, `system_prompt`, строки ~602–605). Телесность в вербальном канале отсечена намеренно — чтобы LLM не выдумывал факты (INV-LLM-NOT-SSOT). Побочный эффект: тело вообще исчезло из разговора.

**R2. `can_speak` вычисляется, но никогда не проверяется.**
`StateInterpreter.derive_can_speak` (`backend/app/services/verbalization/state_interpreter.py:315`) выводит способность говорить из `posture == "prone"`, speech-blocking условий (severity > 0.3) и `confused` (severity > 0.7). Результат кладётся в `VerbalizationContext.can_speak` — и **ни один потребитель его не читает**: ни `TaskScheduler`, ни `DialogueExecutor`, ни `ResponseValidator.validate` (вызывается без `can_speak`, дефолт `True`). NPC в шоке или лёжа продолжает говорить полные реплики. Открытый чек-бокс в ТЗ_Мозг_НПС (O1) это подтверждает.

**R3. Система принуждает NPC к вербальному ответу при давлении.**
При оскорблении/угрозе включается форсированный прямой ответ: `DIRECT_REPLY_AGGRESSIVE_EVENT_TYPES = frozenset({"player_insults", "player_threatens", "player_threatens_indirect"})` (`backend/app/domain/constants.py:77`) + `_ensure_direct_player_reply` (`backend/app/services/npc/npc_tick_pipeline.py:116`) — NPC **обязан** ответить репликой. Выключается целиком только глобальной настройкой `insult_direct_reply` (`backend/app/core/config.py`). Промежуточного состояния «телесная реакция / молчание / уход» не существует.

**R4. Давление допроса не доходит до контура угрозы.**
Угроза тела считается от `PerceptualKernel.threat_gradient` → `ThreatDesiredChangeProducer.resolve` (`backend/app/services/npc/causal_slice_threat.py`, `THREAT_GATE = 0.35`, `FEAR_ATTRIBUTION_THRESHOLD = 40.0`, метод-веса `{intimidate, call_for_help, block_path, attack, warn, flee}`). Допрос (неудобные вопросы по секретной теме) не поднимает threat_gradient: есть только кумулятивное `memory_manager.get_dialogue_pressure` (`npc_tick_pipeline.py:1775`), которое уходит в disclosure-контур (P7) и предписывает **вербальные** опции отказа: DENY — «уйди от темы, отшутись или соври». Телесных опций нет.
При этом социальные дельты от угрозы игрока уже применяются (`social_deltas.py`, `_BASE_DELTAS`: `player_threatens` → trust −11 / fear +6.5) — данные для эскалации есть, потребитель отсутствует.

**R5. У физических действий есть фаза ATTEMPT, у речи — нет.**
`attack`/`steal` проходят через `ActionWindup` (`backend/app/domain/action_windup.py`: наблюдаемое окно подготовки, реестр `scene_state["windup_registry"]`, прерывания). Речь прыгает из `CommunicationIntent` сразу в LLM-генерацию: ни вдоха, ни открытия рта, ни поворота к адресату, ни прерывания артикуляции физическим событием.

**R6 (индивидуальность). Тело не имеет характера.**
- `INTENT_DESCRIPTIONS` (`state_interpreter.py:43`) уже содержит телесный словарь интентов («стоит спокойно», «подался вперёд», «озирается к выходу») — но он статичен, одинаков для всех NPC (кроме грамматических окончаний `_apply_gender`) и не привязан к моменту реплики.
- `ManifestationPhysicsEngine.manifest` (`backend/app/services/perception/manifestation_physics_engine.py`) вычисляет непрерывные каналы (напряжение мышц, тремор, отведение взгляда) из психики — но не для речевого момента.
- Параметры voice-архетипов `sentence_length`, `vocabulary_richness`, `default_expressions` (`config/canon/voice_archetypes/*.yaml`) не имеют рантайм-потребителя: LLM видит только `voice_profile`-текст.
- `BehaviorMask` (`backend/app/models/behavior_mask.py`: FAKE_SUBMISSION/BETRAYAL/COLLAPSE + intensity) модифицирует скоринг интентов, но не доходит ни до промпта, ни до тела: NPC с маской услужливости не **играет** услужливость телом.

---

# 3. ЧТО УЖЕ СДЕЛАНО И НЕ ТРЕБУЕТ ПОВТОРНОЙ РАЗРАБОТКИ

**Контракт:** использовать повторно. Не создавать дубликаты, параллельные хранилища или альтернативные механизмы.

- [x] `ManifestationState` — 7 каналов физического словаря: `BodyManifestation` (muscle_tension, openness, collapse, weight_shift…), `GazeManifestation`, `VoiceManifestation` (tempo, pauses, pitch, tremor, loudness), `BreathingManifestation`, `MovementManifestation`, `HandsManifestation` (grip_strength, gesture_active, fidget_intensity), `MicroExpressionManifestation` (jaw_clench, brow_position…) — `backend/app/domain/manifestation.py`.
- [x] `ManifestationPhysicsEngine.manifest` — детерминированный мост психика→физика (тремор голоса от стресса, избегание взгляда от страха) — `backend/app/services/perception/manifestation_physics_engine.py`.
- [x] `MicroEvent` / `MicroEventType` — дискретные телесные события: `GRIP_TIGHTENED, POSTURE_CHANGED, STAGGERED, FLINCHED, FELL_TO_GROUND, MOVEMENT_STARTED/STOPPED…` — `backend/app/services/reaction/micro_event.py` + `reaction_rules.py::compute_reaction_events`.
- [x] `ActionWindup` + `WindupStatus` — паттерн наблюдаемой фазы ATTEMPT для физических действий — `backend/app/domain/action_windup.py`.
- [x] `derive_can_speak` / `derive_can_move` — гейты тела — `backend/app/services/verbalization/state_interpreter.py:315`.
- [x] Речевой конвейер: `DecisionHub._VERBAL_INTENTS` (TALK, WARN, TRADE, REQUEST_SERVICE, OFFER_JOB, SPREAD_RUMOR, CALL_FOR_HELP, INTIMIDATE, EXPLAIN, APPROACH, CHANGE_ROLE — `decision_hub.py:273`) → `post_decision.py` → `DialogueQueue`/`SpeechScheduler` → `DialogueExecutor` → `DialogueMaterializer` → `NPC_SPOKE`.
- [x] `ExposureLevel` + `exposure_radius()` — лестница громкости/слышимости: private 0 / secret 1.5 / whisper 3 / normal 6 / loud 10 / shout 15 — `backend/app/domain/communication.py`.
- [x] Контур угрозы: `integrate_affective_pressure` (ADR-049, страх = интеграл угрозы во времени) + `ThreatDesiredChangeProducer` (метод-веса attack/flee/intimidate/warn/block_path/call_for_help) — `backend/app/services/affective/`, `backend/app/services/npc/causal_slice_threat.py`.
- [x] Социальные дельты давления игрока: `_BASE_DELTAS` (player_insults / player_threatens / player_attacks → trust/fear) — `backend/app/services/npc/decision/social_deltas.py`.
- [x] `BehaviorMask` (NONE/FAKE_SUBMISSION/BETRAYAL/COLLAPSE, intensity 0..1) + `_behavior_mask_modifier` (`decision_hub.py:1245`) + `evaluate_behavior_and_identity` (`backend/app/services/phases/decision.py:23`).
- [x] Disclosure-контур: `decide_disclosure` → `DisclosureLevel` (REVEAL/PARTIAL/HINT/DENY/REDIRECT) + кумулятивное `get_dialogue_pressure` — `backend/app/services/npc/disclosure_decision.py`, `backend/app/domain/disclosure.py`.
- [x] НПС↔НПС: реплики выполняются тем же конвейером; `DialogueMemorySubscriber` пишет L2-память обоим участникам; `npc_npc_context` (T-04, `memory_manager.recall(target_npc_id)`) входит в промпт — `backend/app/services/events/dialogue_memory_subscriber.py`, `backend/app/services/phases/post_decision.py`.
- [x] Восприятие телесности: `PerceptionPhysicsEngine.filter_manifestation` → `PerceivedSignal`; `FactExtractor` → `ObservedFact`; `PhenomenologyProjectionService.project` (cue_keys FROZEN/TENSE_POSTURE/ARM_GUARDING…) — `backend/app/services/perception/`.
- [x] Презентация: `NarrativeProjector.project` → `PerceivedNarrativeDTO` (delivery_type WHISPER/NORMAL/SHOUT, auditory_clarity, радиусы 5/10/15 м — `narrative_projector.py:30-32`); DM-наррация с блоком «Наблюдаемые симптомы NPC» (`backend/app/agents/dm_agent.py`); фронтенд: `draw_bubbles`/`draw_manifestations` (`frontend/focus_renderer.py`), красный контур при `pose_tense > 0.5`, портреты `ExpressionResolver` (`frontend/expression_resolver.py:27`) по `visual_casting` из individuals JSON.
- [x] Гендерная инфлекция текста: `_apply_gender` (pymorphy3) — `state_interpreter.py`.
- [x] Профили: `config/npc/individuals/*.json` (psyche, drives, status_profile, gender, voice_archetype_id, visual_casting, hidden_truth), `npc_loader.py` — цепочка individual > mixin > archetype > base; voice-архетип замещает `voice_profile` (`npc_loader.py`, `load_profile_from_legacy_json`); `VoiceArchetype`-загрузчик `backend/app/domain/memetic/voice_archetype.py`.
- [x] Боевой контур: `combat_subscriber.py` (PLAYER_ATTACKED / ACTOR_ATTACKS → ImpactIntentDTO), `ImpactEngine`, `InjuryProcessor`, `models/end_screen.py` (game over).
- [x] Калибровка: golden-пресеты `config/calibration/test_presets/*.yaml` (golden_fear_*, golden_social_*, chaos, mannequin).
- [x] Интенты перечня: `Intent` (`backend/app/domain/npc_intent_enum.py`): IDLE, TALK, WARN, INTIMIDATE, FLEE, ATTACK, HELP, REPORT, TRADE, OBSERVE, EXPLAIN, APPROACH, BLOCK_PATH, AMBUSH, SEEK_ALLY, OFFER_JOB, REQUEST_SERVICE, SPREAD_RUMOR, CALL_FOR_HELP, CHANGE_ROLE, STEAL.

---

# 4. ЧТО НЕ ЗАВЕРШЕНО

- [ ] `can_speak`-гейт речи: подключить `derive_can_speak` к `TaskScheduler`/`DialogueExecutor`/`ResponseValidator` (открытый пункт ТЗ_Мозг_НПС).
- [ ] Фаза ATTEMPT у речи (аналог `ActionWindup`): наблюдаемая, прерываемая.
- [ ] Телесная разметка реплики: маркеры до/во время/после реплики, co-emit с `NPC_SPOKE`, видимая игроку и другим NPC.
- [ ] Громкость как телесное решение: расхардкодить `ExposureLevel.from_semantic("normal")` в `DecisionHub._build_communication`.
- [ ] Телесная эскалация давления допроса (кейс Тени): лестница дискомфорт → предупреждение → разрыв диалога → насилие; снятие принуждения к вербальному ответу (`DIRECT_REPLY_AGGRESSIVE_EVENT_TYPES`).
- [ ] Молчание как полноценный телесный ответ (сейчас «…» — текстовый fallback FIX-K15, без тела).
- [ ] Право NPC на устранение игрока при угрозе разоблачения (через существующий боевой контур).
- [ ] Телесная реакция слушателя НПС↔НПС; видимость телесных маркеров собеседника; попадание маркеров в память слушателя.
- [ ] Индивидуальные телесные идиомы (по роли/полу/статусу/архетипу): маркеры и пороги различаются между NPC.
- [ ] Параметры voice-архетипов (`sentence_length`, `vocabulary_richness`, `default_expressions`) в рантайме.
- [ ] `BehaviorMask` в теле и речи: директива маски в промпте + телесная игра маски + утечки при низкой интенсивности.

---

# 5. КОНТРАКТ ЗАДАНИЯ

1. **Замыкать, не строить.** Каждый пункт работает через существующие сущности (`ManifestationState`, `MicroEvent`, `ActionWindup`-паттерн, `ExposureLevel`, `BehaviorMask`, `ThreatDesiredChangeProducer`, disclosure-контур). Новые файлы допускаются только как чистые функции-резолверы/словари поверх существующих данных — не как новые подсистемы с собственным состоянием.
2. **Python = SSOT телесных фактов.** Телесные маркеры, громкость, пороги эскалации выбирает детерминированный Python-код. LLM по-прежнему генерирует **только слова** — правило промпта «только слова реплики» сохраняется. LLM не создаёт канонических телесных событий (INV-LLM-NOT-SSOT, Устав).
3. **Каждая реплика — телесное событие.** Минимум один наблюдаемый соматический маркер на реплику: ДО (поворот к адресату/вдох), ВО ВРЕМЯ (мимика/поза) или ПОСЛЕ (отведение взгляда/выдох). Тело молчания — тоже событие.
4. **Речь — действие тела.** Речь проходит гейты (`can_speak`), фазу ATTEMPT (прерываемую), громкость (`ExposureLevel` из состояния тела и намерения), паравербалику (директивы длины/темпа из `VoiceManifestation`/`BreathingManifestation`).
5. **Молчание и уход — легитимные ответы.** NPC не обязан говорить, чтобы «ответить». Отсутствие реплики компенсируется телесным действием.
6. **Насилие — крайняя ступень существующей лестницы.** Устранение игрока идёт через `Intent.ATTACK` → `ActionWindup` → боевой контур → `end_screen`. Без новых боевых механик; только условия активации и пороги.
7. **Индивидуальность через существующие профили.** Различия тел = различия в данных: `psyche`, `drives`, `voice_archetype`, `status_profile`, `gender`, `behavior_mask`, плюс новое поле `body_idioms` (авторские идиомы) в конфигах. Никаких отдельных «таблиц личности».
8. **Детерминизм.** Все выборы маркеров и порогов — `KernelRNG`-протокол; без `random.*` и wall-clock в слое симуляции (§15). Сериализуемость/реплей: новые поля попадают в `to_persistence_dict`/`from_dict`.
9. **Экономия LLM.** Телесность не увеличивает число LLM-вызовов: маркеры и эскалация — Python (дёшево). Промпт меняется по содержанию, не по количеству вызовов.

---

# 6. ТЕХНИЧЕСКИЕ ИЗМЕНЕНИЯ

## ЭТАП 1 — «ТЕЛО ГОВОРИТ»: соматический контур реплики

Цель этапа: у каждой реплики появляется тело — гейт, фаза попытки, маркеры, громкость. Порядок: E1.1 → E1.2 → E1.3 → E1.4 → E1.5.

### E1.1. SPEAK-GATE: подключить `can_speak`

**Файлы:**
- `backend/app/services/execution/dialogue_executor.py`
- `backend/app/services/game_loop/task_scheduler.py`
- `backend/app/services/phases/post_decision.py`
- `backend/app/services/verbalization/response_validator.py`

**Изменения:**
1. `run_phase_6_post_decision` (`post_decision.py`) сериализует в `DialogueRequest`/`QueuedTask` вычисленный `can_speak` (и `can_move`) из `VerbalizationContext` — сейчас поле вычисляется в `build_verbalization_context` (`npc_tick_pipeline.py:1736`), но теряется при сборке задачи.
2. `DialogueExecutor.execute` проверяет `can_speak` **до** вызова LLM: при `can_speak = False` реплика не генерируется вовсе (экономия LLM), вместо неё материализуется «телесное молчание»: `NPC_SPOKE` с `text = "…"` (существующий контракт честного молчания FIX-K15) и обязательным телесным маркером по E1.3 (например, `POSTURE_CHANGED`/`FELL_TO_GROUND` — по причине блокировки: prone / шок).
3. `ResponseValidator.validate` получает `can_speak` и `can_move` (закрытие открытого чек-бокса ТЗ_Мозг_НПС O1): если валидатор видит реплику при `can_speak = False` — вердикт невалидна, fallback «…» + маркер.
4. `TaskScheduler._process_tasks_async` — worker-гейт `can_speak` рядом с существующими `_owner_is_dead`/`_owner_intent_flees` (аналогичный паттерн GC-INTERRUPT-01): задача в терминальный статус `FAILED` с причиной `speak_gate_blocked`, `CommitmentRegistry.mirror_task_terminal`.

**Контроль:** NPC с `posture = "prone"` или speech-blocking condition не произносит ни слова; в журнале — «…» с телесной ремаркой.

### E1.2. SpeechWindup: фаза ATTEMPT у речи

**Файлы:**
- `backend/app/domain/communication.py` (новый DTO `SpeechWindup`)
- `backend/app/services/game_loop/task_scheduler.py`
- `backend/app/services/execution/dialogue_materializer.py`

**Изменения:**
1. Новый DTO `SpeechWindup` в `communication.py` — зеркалирует паттерн `ActionWindup` (`domain/action_windup.py`: `WindupStatus`, `to_dict`/`from_dict`): `{task_id, speaker_id, target_id, started_tick, duration_ticks=1, status}`. Хранится в `scene_state["speech_windup_registry"]` — отдельный реестр, не смешивать с `windup_registry` физических действий.
2. Речь ставится в очередь не на немедленное исполнение, а через 1 тик подготовки: «наберёт воздух / повернётся к адресату / откроет рот». Смысл фазы — **наблюдаемость**: за окно preparation событие видимo другим (см. Этап 3) и прерываемо.
3. Прерывание: если за окно windup произошло физическое событие с говорящим (получил удар, `FELL_TO_GROUND`, `STAGGERED`, умер, сменил интент на FLEE/ATTACK) — задача в `INTERRUPTED` (`INTERRUPT_TASK_STALE_INTENT` уже поддержан контуром commitments).
4. `DialogueMaterializer.materialize` публикует событие подготовки (новый тип `SPEECH_WINDUP_STARTED` в `event_types.py`) в радиусе `exposure_radius` выбранной громкости — свидетели «видят, что NPC собрался заговорить».

**Контроль:** убийство/шок NPC в окно windup отменяет реплику; реплика никогда не «появляется из ниоткуда» — ей предшествует наблюдаемая подготовка.

### E1.3. BodyEnvelope: телесная разметка реплики (маркеры pre/during/post)

**Файлы:**
- `backend/app/services/reaction/micro_event.py` (расширение `MicroEventType`)
- `backend/app/services/verbalization/body_marker_selector.py` (новый, чистая функция)
- `backend/app/services/verbalization/body_remark_dictionary.py` (новый, словарь текстовых форм; инфлекция через существующий `_apply_gender`)
- `backend/app/services/execution/dialogue_materializer.py`
- `backend/app/services/perception/narrative_projector.py`
- `backend/app/agents/dm_agent.py`
- `frontend/focus_renderer.py`, `frontend/game_screen.py`

**Изменения:**
1. **Каталог.** Расширить `MicroEventType` диалоговыми значениями, например: `GAZE_AVERTED`, `GAZE_FIXATED`, `HEAD_TURNED_TO_TARGET`, `WEIGHT_SHIFTED_FORWARD`, `WEIGHT_SHIFTED_BACK`, `JAW_CLENCHED`, `BREATH_HELD`, `EXHALE_AUDIBLE`, `PALMS_OPENED`, `SHOULDER_TENSION_DROPPED`, `DISTANCE_CLOSED`, `DISTANCE_OPENED`, `TURNED_AWAY`, `STOOD_UP`, `TRUE_EMOTION_LEAK` (для E4.4). Это закрытие существующего перечня (сейчас значения боевые: STAGGERED/CRY_OF_PAIN…), не новый enum.
2. **Выбор.** `body_marker_selector.select_body_markers(intent, manifestation_state, psyche, behavior_mask, voice_archetype, body_idioms, rng) -> list[MarkerSpec]` — чистая детерминированная функция: по 1–2 маркера из 3 фаз (pre/during/post) на реплику. Приоритет: значимые отклонения каналов `ManifestationState` (порог амплитуды), затем интент (переиспользовать телесный словарь `INTENT_DESCRIPTIONS` как источник ассоциаций), затем идиомы (E4.1). Выбор через `KernelRNG`.
3. **Co-emit.** `DialogueMaterializer.materialize` добавляет в payload `NPC_SPOKE` поле `body_markers: [{type, phase, visibility}]`. Телесное событие существует **только** как атрибут реплики — отдельного «жизня» маркеров вне речевого/реакционного контура не допускаем (Anti-Bond).
4. **Текст.** `body_remark_dictionary` — человекочитаемые формы («отводит взгляд», «пальцы сжимаются под столом», «подался вперёд»), стилистически согласованные со словарём `INTENT_DESCRIPTIONS`; род — через `_apply_gender`. Текст маркера — Python-словарь, не LLM.
5. **Прокидывание.** `NarrativeProjector.project` заполняет поле `manifestations` в `PerceivedNarrativeDTO` (поле уже существует в контракте DTO) маркерами реплики; DM-промпт получает блок «Телесные маркеры реплики» рядом с существующим «Наблюдаемые симптомы NPC» (`dm_agent.py`) — DM обязан вплетать их в наррацию сцены (DM уже уполномочен описывать действия NPC от третьего лица, NPC-мысли — нет).
6. **Фронтенд.** `draw_bubbles` (`focus_renderer.py`) рендерит маркер как курсивную подпись к облачку реплики (pre — до текста, post — после); `draw_manifestations` — те же теги под именем. Портрет: `ExpressionResolver` получает `evidence`-поля маркеров в дополнение к существующим (`pose_tense`, `gaze_avoidance`, `delivery_type`) — портрет «tense»/«avoiding_gaze» уже поддержан `visual_casting` в individuals JSON.

**Контроль:** каждая реплика несёт ≥ 1 маркер; маркер виден: подпись в облачке, тег под именем, предложение в DM-наррации, изменение портрета.

### E1.4. Громкость как телесное решение: расхардкодить ExposureLevel

**Файлы:**
- `backend/app/services/npc/decision_hub.py` (`_build_communication`)
- `backend/app/services/verbalization/body_marker_selector.py` (потребитель)
- `backend/app/domain/communication.py` (без изменений схемы — только новое использование)

**Изменения:**
1. Убрать константу `ExposureLevel.from_semantic("normal")` из `_build_communication`. Новая чистая функция выбора (может жить в `decision_hub.py` или `body_marker_selector.py`): `resolve_exposure(intent, manifestation_state, affective_load, mask, secret_gate) -> semantic`:
   - база по интенту: `INTIMIDATE → "loud"`, `CALL_FOR_HELP → "shout"`, `WARN → "loud"` (при угрозе), `TRADE/EXPLAIN → "normal"`, `TALK → "normal"`;
   - темы под SECRET-GATE (доверие < 50, секрет в контексте) → `"whisper"`/`"secret"`;
   - понижение от страха: `affective_load` / fear выше порога → `normal → whisper` (сжалась, придвинулась — вместо крика);
   - физика: `VoiceManifestation.tremor/loudness`, `BreathingManifestation.rate` — одышка/боль понижают громкость и длину фразы;
   - маска FAKE_SUBMISSION удерживает `normal` (роль требует голоса) до прорыва.
2. Громкость — участник телесного контура: выбранная semantic проходит в `body_markers` (фаза pre: «понизил голос» / «набрал воздух») и в `SpeechWindup` (радиус события подготовки).

**Контроль:** Тень отвечает на вопросы о гильдии шёпотом (whisper, радиус 3 м — за столом слышит только игрок), предупреждение при срыве — `loud` (10 м), зов стражи — `shout` (15 м).

### E1.5. Промпт-контракт «тело до слова»: паравербалика и длина

**Файлы:**
- `backend/app/services/execution/dialogue_executor.py` (сборка промпта `_generate_with_router`)
- `backend/app/services/verbalization/state_interpreter.py` (расширение `generate_emotional_nuance`)

**Изменения:**
1. Правило «только слова реплики» **сохраняется** (см. Контракт задания п.2). Вместо разрешения ремарек — структурированные директивы, вычисленные Python-ом:
   - блок `[ТВОЁ ТЕЛО СЕЙЧАС]`: 1–2 строки из ManifestationState + маркеры, выбранные E1.3 («пальцы сжаты под столом; дыхание ровное») — как факт-контекст, не как разрешение описывать;
   - директива длины фразы: из `BreathingManifestation` (одышка → «говори короткими рублеными фразами») и `sentence_length` voice-архетипа (E4.3);
   - директива темпа/тремора: `VoiceManifestation.tremor > 0.5` → «голос выдаёт напряжение: допустимы паузы и обрывы фраз» — слова остаются словами, но LLM знает, **как** тело их произносит.
2. Проверить (и при необходимости расширить) `ResponseValidator`: невалидна реплика, **противоречащая** телесному состоянию при явной директиве (одышка и монолог в 3 предложения — отказ с retry).

**Контроль:** промпт остаётся компактным (+4–6 строк); LLM не описывает действия телом — тело описано ДО него Python-ом и видно игроку через E1.3.

---

## ЭТАП 2 — «ТЕЛО ЗАЩИЩАЕТСЯ»: эскалация давления (кейс Тени)

Цель этапа: давление игрока на NPC проходит через тело и волю — от дискомфорта до разрыва диалога и насилия. Реализация — надстройка-резолвер над существующими контурами угрозы/маски/решений, без нового движка.

### E2.1. Соматизация допроса: давление → контур угрозы

**Файлы:**
- `backend/app/services/npc/causal_slice_threat.py` (потребитель)
- `backend/app/services/perception/` (ядро perceptual — без правок, только вход)
- `backend/app/services/npc/decision_hub.py` (вход модификаторов)

**Изменения:**
1. В расчёт угрозы для NPC (вход `ThreatDesiredChangeProducer.resolve` / `PerceptualKernel`) включается допросное давление: `dialogue_pressure` (существует, `memory_manager.get_dialogue_pressure`) + близость темы допроса к секретам NPC (importance × semantic overlap темы с `suppressed_secrets`) + накопленный страх от `PLAYER_THREATENS` (дельты уже применяются, `social_deltas.py`).
2. Итог — рост `threat_gradient` → существующий `THREAT_GATE = 0.35` срабатывает по допросу так же, как по физической угрозе: `DesiredChange(stop_hostile)` с метод-весами `{intimidate, call_for_help, block_path, attack, warn, flee}` **уже** модифицирует скоринг интентов в `DecisionHub`. Ничего нового в решениях не строим — подключаем существующий вход.

### E2.2. Лестница эскалации (5 ступеней, индивидуальные пороги)

**Файлы:**
- `backend/app/services/npc/pressure_escalation.py` (новый, чистый резолвер)
- `backend/app/services/npc/decision_hub.py` (потребление уровня)
- `config/calibration/test_presets/*.yaml` (калибровка порогов)

**Уровни (значение `pressure_level` 0..1, вычисляется из dialogue_pressure + threat + fear/trust):**

| Уровень | Имя | Тело | Речь/решение |
|---|---|---|---|
| A (< 0.3) | норма | маркеры по E1.3, амплитуды спокойные | текущее поведение |
| B (0.3–0.5) | дискомфорт | частота/амплитуда маркеров растёт (`GAZE_AVERTED`, `JAW_CLENCHED`, `PALMS_OPENED`), поза закрывается | DENY/REDIRECT disclosure (существует) + шёпот |
| C (0.5–0.7) | предупреждение | `GRIP_TIGHTENED`, `WEIGHT_SHIFTED_FORWARD`, `STOOD_UP`, громкость `loud` | буст WARN/INTIMIDATE в решениях; прямая угроза телом |
| D (0.7–0.85) | разрыв диалога | `TURNED_AWAY`, `DISTANCE_OPENED`, уход | молчание с маркером, либо FLEE (интент существует), либо BLOCK_PATH |
| E (> 0.85 / секрет под прямой угрозой) | насилие | боевой windup | ATTACK через боевой контур (E2.4) |

**Индивидуальные пороги** (почему Тень ломается позже Люси):
- множитель порогов из `psyche` (`willpower` 70 / `breakpoint` 85 у Тени против слуги), `drives.fear`;
- смещение от voice-архетипа: `cold_professional` — все пороги вверх (B ≥ 0.4, C ≥ 0.6, E ≥ 0.9); `nervous_submissive` — вниз;
- маска: FAKE_SUBMISSION удерживает в A–B (интенсивность сдерживает рост уровня), COLLAPSE — падение в D без C (сдался);
- `body_idioms` (E4.1) — авторская правка порогов конкретного NPC без кода.

Все коэффициенты — в конфиг-словаре (калибровка golden-пресетами `config/calibration/test_presets/`, как для fear/social уже делается).

### E2.3. Снятие принуждения к вербальному ответу

**Файлы:**
- `backend/app/services/npc/npc_tick_pipeline.py` (`_ensure_direct_player_reply`, :116)
- `backend/app/domain/constants.py` (семантика DIRECT_REPLY_*)
- `backend/app/core/config.py` (`insult_direct_reply`)

**Изменения:**
1. `_ensure_direct_player_reply` получает ветку давления: при `pressure_level ≥ C` и победе интента FLEE/ATTACK/WARN телом — форсированный вербальный ответ **не** создаётся; игрок получает телесный ответ (уход/атака/предупреждение маркерами).
2. `insult_direct_reply` получает три состояния: `"force"` (текущее поведение — всегда отвечать), `"off"` (текущее False), `"auto"` (новое default: реплика, если NPC не занят телесным ответом по лестнице).
3. Молчание — полноценная реплика: `"…"` (FIX-K15) с обязательным маркером E1.3 («… — молчит, не поднимая глаз»); не считается пустым ответом ни для журнала, ни для STM.
4. Уход посреди разговора: FLEE уже прерывает задачи (GC-INTERRUPT-01); расширить рендер разрыва — DM-наррация «оборвал разговор и вышел» из маркеров (`TURNED_AWAY` + `MOVEMENT_STARTED`).

### E2.4. Право на устранение (насилие по решению NPC)

**Файлы:**
- `backend/app/services/npc/pressure_escalation.py` (условия)
- существующие: `backend/app/domain/npc_intent_enum.py` (Intent.ATTACK), `backend/app/domain/action_windup.py`, `backend/app/services/combat/combat_subscriber.py`, `backend/app/services/combat/impact_engine.py`, `backend/app/models/end_screen.py`

**Изменения — только условия активации, боевые механик не добавляем:**
1. Условия срабатывания ATTACK на игрока (все одновременно, считает Python):
   - профиль насилия: archetype/mixin (thief, veteran) или `hidden_truth` с тегом насилия (у Тени — `guild_lieutenant` + `shadow_first_kill`);
   - секрет под прямой угрозой: тема допроса совпала с секретом importance ≥ 0.7, disclosure уже в DENY, pressure_level ≥ E;
   - расчёт свидетелей: в радиусе слышимости (`exposure_radius` выбранной громкости + `ACTION_PERCEPTION_RADIUS`) нет NPC со склонностью REPORT/CALL_FOR_HELP (по `village_relations` + прошлому поведению) — либо их присутствие учтено как риск (буст FLEE вместо ATTACK);
   - соотношение сил не hopeless (`hp`, wounds, вооружение).
2. Путь исполнения: `Intent.ATTACK` → `ActionWindup` (существующий `ATTACK_WINDUP_DURATION_TICKS`) → `combat_subscriber` → `ImpactEngine` → смерть игрока → `end_screen` (game over). Всё существует.
3. Контракт эпистемики: NPC решает по **своему** знанию (не метагейм): видел ли игрока в бою, знает ли о страже поблизости — из L2-памяти, не из мировых таблиц.
4. Свидетели: их L2-память получает событие атаки (слухи/CLAIM-контур уже распространяет свидетельства) — мир узнаёт об убийстве, репутация/расследование возможны будущими слоями.

**Контроль (сценарий Тени):** вечер, таверна пустеет, игрок 6-й неудобный вопрос — про шёлк Горана (секрет importance 0.95): Тень WARN-реплика `loud` + `GRIP_TIGHTENED` (уровень C); игрок настаивает с угрозой «скрутить»: если Торнин за стойкой не слышит (whisper/радиус) — Тень завершает допрос: `ATTACK` → windup → бой → смерть игрока = game over; при свидетеле — FLEE/разрыв и «длинная игра» (author_notes это предписывают).

---

## ЭТАП 3 — «ТЕЛО ПЕРЕДАЁТ»: НПС↔НПС телесная коммуникация

Цель этапа: слова и тела NPC слышны и видны друг другу; мысль A доходит до B вместе с телом A и телесной реакцией B.

### E3.1. Телесное эхо слушателя (listener reaction)

**Файлы:**
- `backend/app/services/events/dialogue_memory_subscriber.py` (точка расширения)
- `backend/app/services/verbalization/body_marker_selector.py` (переиспользование)

**Изменения:**
1. При `NPC_SPOKE` с адресатом-NPC (`target_id` = NPC B) в радиусе слышимости — слушатель B с вероятностью (KernelRNG, по маске/психике/отношению) материализует собственный `MicroEvent`-отклик: `FLINCHED` (пугливый), `JAW_CLENCHED` (задетый), кивок `HEAD_TURNED_TO_TARGET`, `STOOD_UP` (вскочил от новости). Публикуется как событие с малым радиусом видимости — «телесное эхо» слышимой реплики.
2. Реакция идёт через тот же `body_marker_selector` (контекст listener: маркеры фазы post) — второй потребитель уже построенного механизма, не новая система.

### E3.2. Восприятие телесных маркеров собеседника

**Файлы:**
- `backend/app/services/perception/fact_extractor.py` (расширение извлекаемых фактов)
- `backend/app/services/phases/post_decision.py` (сборка `npc_npc_context`, T-04)

**Изменения:**
1. `body_markers` реплики A, попадающие в восприятие B (существующий фильтр `PerceptionPhysicsEngine.filter_manifestation` + разрешение/расстояние), становятся `ObservedFact`-ами: «A сжал пальцы, говоря о шёлке» — со стандартной эпистемикой (видел сам).
2. L2-память B хранит маркеры вместе с текстом реплики (расширение записи `DialogueMemorySubscriber`); `npc_npc_context` (T-04) включает в промпт B телесную строку последнего обмена — B «помнит, как A давил телом» и учитывает это в своих DisclosureLevel/решениях.
3. Свидетели-третьи лица: маркеры слышимой/видимой реплики входят в их L2-память аналогично (слухи+тело) — фундамент для «он сжал кулаки, когда спросили про гильдию» в будущих распросах игроком третьих NPC.

### E3.3. Очередность в группе (лёгкий turn-taking)

**Файлы:**
- `backend/app/services/game_loop/speech_scheduler.py` (расширение admit)

**Изменения:**
1. Правило вежливости в `SpeechScheduler.admit`: если в радиусе слышимости уже звучит реплика другого NPC — не перебивать (PACING уже отложит); адресат реплики получает приоритет следующего слота (естественная очередь разговора: A → B → A).
2. Прерывание допустимо только при pressure_level ≥ C у перебивающего (крик по делу) — таблица исключений в конфиге.

---

## ЭТАП 4 — «ТЕЛО ИМЕЕТ ХАРАКТЕР»: индивидуальность

Цель: тела различаются так же, как голоса. Различия — в данных, не в коде.

### E4.1. Телесные идиомы (body_idioms)

**Файлы:**
- `config/npc/individuals/*.json` (новое поле у всех шести NPC)
- `backend/app/services/npc/npc_loader.py` (загрузка)
- `backend/app/services/verbalization/body_marker_selector.py` (потребление)

**Изменения:**
1. Новое поле `body_idioms`: `{posture_baseline, gesture_habits[], personal_distance_m, gait_note, pressure_threshold_modifiers}` — авторское описание моторной подписи NPC. Пример (Тень): «двигается экономно, жестов почти нет, личная дистанция увеличена, пороги давления сдвинуты вверх». Пример (Люся): «частые мелкие жесты, сутулится, дистанция короткая, пороги вниз».
2. `body_marker_selector` учитывает идиомы: repertoire фильтруется (у Тени `PALMS_OPENED` не встречается — закрытая моторика), дистанция `DISTANCE_CLOSED/OPENED` считается от `personal_distance_m`.
3. `npc_loader.py` — поле в L0-профиль (frozen), сериализация/персистенция.

### E4.2. Пол и статус в теле

**Файлы:**
- `backend/app/services/verbalization/body_remark_dictionary.py` (грамматика)
- `backend/app/services/npc/decision_hub.py` (этикетные поправки)

**Изменения:**
1. Все тексты маркеров — через `_apply_gender` (pymorphy3, существует): «отшатнулся/отшатнулась», «сжал кулаки/сжала кулаки». Для `gender: "unknown"` (Тень) — род по умолчанию из архетипа (мужской) — уже существующая конвенция DM-текста.
2. Статус: этикетные поправки телесных решений из `status_profile` (title, faction_rank) и `village_relations` (nature): слуга перед титулом — `HEAD_TURNED_TO_TARGET` + понижение громкости (учтивость), не `DISTANCE_CLOSED`; стражник при оскорблении от знати — маска FAKE_SUBMISSION телом (подчинился), не атака. Таблица поправок — конфиг, калибруется пресетами.
3. Контракт против карикатуры: пол влияет на **грамматику и этикет**, не на «нервность/сила воли» — психика не трогается (§16: belief non-mutation, интерпретация не меняет личность).

### E4.3. Параметры voice-архетипа в рантайме

**Файлы:**
- `backend/app/services/execution/dialogue_executor.py` (директивы промпта)
- `backend/app/services/verbalization/response_validator.py` (пороги длины)
- `backend/app/domain/memetic/voice_archetype.py` (уже загружен — просто потребитель)

**Изменения:**
1. `sentence_length` → директива промпта длины («отвечай одной короткой фразой» для cold_professional; «развёрнуто, тараторя» для nervous_submissive) и порог `ResponseValidator` (реплика длиннее 2× sentence_length — retry).
2. `vocabulary_richness` → регистр директивы («простые слова tradesman / метафоры bard»).
3. `default_expressions` («господин стражник», «копеечка») — подстановки терминов в директиву стиля (уважительное обращение по статусу собеседника — согласовано с E4.2).

### E4.4. BehaviorMask: показная эмоция и утечки

**Файлы:**
- `backend/app/services/verbalization/verbalization_context.py` (новое поле `mask_directive`)
- `backend/app/services/verbalization/body_marker_selector.py` (потребление)
- `backend/app/services/execution/dialogue_executor.py` (блок промпта)

**Изменения:**
1. `BehaviorMaskState` (mask + intensity) попадает в `VerbalizationContext.mask_directive`: текстовая директива промпта («держи лицо услужливого слуги; злобу не выдавай» для FAKE_SUBMISSION) — маска наконец доходит до речи.
2. Тело играет маску: `body_marker_selector` при активной маске выбирает маркеры роли (услужливые: `PALMS_OPENED`, `DISTANCE_CLOSED`) вместо истинных.
3. Утечки по интенсивности (design-intent из docstring `behavior_mask.py`): intensity < 0.3 → с вероятностью пропорциональной (0.3 − intensity) маркер `TRUE_EMOTION_LEAK` («на миг оскалился») — наблюдаемая трещина в маске, вход для PerceptionEngine игрока и слухов.
4. COLLAPSE — тело ломается (массированные маркеры, шёпот, молчание), BETRAYAL — внешне спокойно (`JAW_CLENCHED` только в утечках).

---

# 7. КРИТЕРИИ ПРИЁМКИ

## Этап 1
- [ ] NPC с `posture="prone"` / speech-blocking condition severity > 0.3 / `confused` > 0.7 не произносит реплик (SPEAK-GATE); в журнале «…» + телесная ремарка.
- [ ] Каждая каноническая реплика несёт ≥ 1 телесный маркер; ≥ 60% реплик — 2 маркера (pre + post/during).
- [ ] Телесный маркер видим игроку минимум в двух каналах: подпись у облачка/под именем + строка DM-наррации.
- [ ] `ExposureLevel` выбирается кодом: шёпот на секретную тему при доверии < 50; `loud` на INTIMIDATE; радиус слышимости соответствует `exposure_radius`.
- [ ] Промпт содержит блок телесного состояния и директивы длины/темпа; правило «только слова реплики» в промпте сохранено дословно.
- [ ] Тесты: `backend/tests/test_emb1_speak_gate.py`, `test_emb1_body_markers.py` (маркеры детерминированы KernelRNG-сидом; реплей идентичен).

## Этап 2
- [ ] Сценарий «Тень под давлением» (golden-пресет): 6–8 последовательных неудобных вопросов по теме гильдии воспроизводят лестницу: B (шёпот + `GAZE_AVERTED`/`JAW_CLENCHED`) → C (WARN `loud` + `GRIP_TIGHTENED`/`STOOD_UP`) → D (разрыв диалога: молчание с маркером или уход) → E (при пустой таверне и угрозе игроку: ATTACK → бой → game over; при свидетеле: FLEE/разрыв).
- [ ] Пороги индивидуальны: тот же сценарий с Люсей даёт коллапс/заискивание (nervous_submissive, пороги ниже), с Торниным — грубый WARN раньше (gruff_veteran), но не атаку без повода.
- [ ] `_ensure_direct_player_reply` не форсирует реплику при телесном ответе уровня ≥ C (`insult_direct_reply="auto"` — новый дефолт; `"force"`/`"off"` сохранены).
- [ ] Молчание с маркером фиксируется в STM и журнале обоих сторон.
- [ ] Тесты: `backend/tests/test_emb2_escalation_ladder.py` — таблица уровней поgolden-пресетам (заполнить пресет `golden_pressure_shadow.yaml` по образцу `golden_fear_f70.yaml`).

## Этап 3
- [ ] Реплика A→B вызывает у B телесный отклик (в тесте: задетая реплика → `JAW_CLENCHED`/`FLINCHED` у B с вероятностью по психике, KernelRNG).
- [ ] Маркеры A попадают в L2-память B (запись DialogueMemorySubscriber расширена) и в `npc_npc_context` промпта B.
- [ ] Свидетель-третий NPC запоминает маркеры услышанной реплики («Тень сжал пальцы, когда спросили про шёлк») — проверка recall-ом.
- [ ] В группе из 3 NPC реплики чередуются адресат→говорящий без одновременного звучания (PACING + turn-taking).

## Этап 4
- [ ] Маркеры различаются между NPC на одном stimulus: Люся (`FLINCHED`/`PALMS_OPENED`) ≠ Тень (`JAW_CLENCHED` без жестов) ≠ Торнин (`WEIGHT_SHIFTED_FORWARD` + WARN) — по `body_idioms`/архетипам.
- [ ] Тексты маркеров гендерно-инфлектированы (`_apply_gender`); у Тени (`gender: unknown`) — род архетипа.
- [ ] `sentence_length`/`vocabulary_richness`/`default_expressions` читаются рантаймом: реплики cold_professional короче nervous_submissive на том же стимуле (статистика по 20 репликам в бенчмарк-скрипте).
- [ ] FAKE_SUBMISSION: директива маски в промпте + телесная игра (услужливые маркеры); при intensity < 0.3 появляются `TRUE_EMOTION_LEAK`.
- [ ] Тесты: `backend/tests/test_emb4_idioms.py`, `test_emb4_mask_leak.py`.

## Сквозные (все этапы)
- [ ] Существующие тесты среза зелёные (`backend/tests/`, pytest); метрики DNA (SHI, DPI, DRI) не деградируют.
- [ ] Детерминизм: повтор с тем же сидом даёт ту же последовательность маркеров/уровней (KernelRNG; ни одного `random.*`/wall-clock в новых модулях).
- [ ] Сериализация: новые поля (`body_markers`, `speech_windup_registry`, `body_idioms`, `pressure_level`) переживают save/load (`to_persistence_dict`/`npc_loader` rehydrate).
- [ ] LLM-вызовы на реплику не увеличились (маркеры и эскалация — Python-статика/арифметика).
- [ ] Правила Устава соблюдены: ни одного `ArchitecturalViolationError` в прогонах IPT.

---

# 8. ИНВАРИАНТЫ И ЗАПРЕТЫ

1. **Запрет LLM-телесности.** LLM не генерирует телесные события и не описывает действия NPC в реплике; маркеры — только Python (INV-LLM-NOT-SSOT). Системный промпт «только слова реплики» не ослаблять.
2. **Запрет параллельных систем.** Не создавать новых движков телесности/эскалации с собственным состоянием: все новые файлы — чистые резолверы/словари поверх `ManifestationState`, `MicroEvent`, `ExposureLevel`, `BehaviorMask`, disclosure, боевого контура (Anti-Bond; ср. ТЗ_Мозг_НПС контракт).
3. **Запрет изменения психики интерпретацией.** Индивидуальность = данные профиля (L0/L1) + маска (L2-эффект давления), не мутация черт (§16).
4. **Запрет карикатур на пол.** Пол — только грамматика маркеров и этикет дистанций/приветствий; не «психология пола».
5. **Запрет телепатии.** Слушатель реагирует только на слышимую реплику (радиус `exposure_radius`); свидетель — только на то, что в его восприятии. NPC-решения об атаке — из собственной L2-памяти/восприятия.
6. **Запрет немотивированного насилия.** ATTACK — только при выполнении условий E2.4 (профиль + секрет под угрозой + давление E + расчёт свидетелей); Люся не бросается на игрока ни при каком давлении — её ступень терминальная = COLLAPSE, не ATTACK.
7. **Запрет душнить сцену.** Максимум 2 телесных маркера на реплику, максимум 1 слушатель-эхо на слышимую реплику; амплитуды затухают при возврате в уровень A (decay существующих контуров).
8. **W-track.** Это подмножество GW-задач для речевого контура, не их замена: `TZ_WORLD_EMBODIMENT FOUNDATION (W-TRACK)` остаётся отдельной линией.

---

# 9. РЕЕСТР ФАЙЛОВ ИЗМЕНЕНИЙ

| Файл | Этап | Суть |
|---|---|---|
| `backend/app/services/execution/dialogue_executor.py` | E1.1, E1.5, E4.3, E4.4 | SPEAK-GATE; блок «[ТВОЁ ТЕЛО СЕЙЧАС]»; директивы длины/темпа/маски |
| `backend/app/services/game_loop/task_scheduler.py` | E1.1, E1.2 | worker-гейт can_speak; реестр speech_windup; прерывания |
| `backend/app/services/phases/post_decision.py` | E1.1, E3.2 | сериализация can_speak/can_move в задачу; телесная строка в npc_npc_context |
| `backend/app/services/verbalization/response_validator.py` | E1.1, E1.5, E4.3 | параметры can_speak/can_move; пороги длины по sentence_length |
| `backend/app/domain/communication.py` | E1.2 | DTO SpeechWindup |
| `backend/app/services/execution/dialogue_materializer.py` | E1.2, E1.3 | событие windup; payload body_markers в NPC_SPOKE |
| `backend/app/services/events/event_types.py` | E1.2 | SPEECH_WINDUP_STARTED |
| `backend/app/services/reaction/micro_event.py` | E1.3 | диалоговые значения MicroEventType |
| `backend/app/services/verbalization/body_marker_selector.py` | E1.3–E4 | НОВЫЙ: чистый выбор маркеров/громкости/порогов |
| `backend/app/services/verbalization/body_remark_dictionary.py` | E1.3, E4.2 | НОВЫЙ: текстовые формы маркеров + гендер |
| `backend/app/services/perception/narrative_projector.py` | E1.3 | manifestations в PerceivedNarrativeDTO |
| `backend/app/agents/dm_agent.py` | E1.3 | блок «Телесные маркеры реплики» в DM-промпт |
| `frontend/focus_renderer.py`, `frontend/game_screen.py` | E1.3 | подпись маркера к облачку; теги под именем |
| `backend/app/services/npc/decision_hub.py` | E1.4, E2.1, E2.2, E4.2 | resolve_exposure; вход угрозы допроса; уровень давления |
| `backend/app/services/npc/causal_slice_threat.py` | E2.1 | вход dialogue_pressure в threat-контур |
| `backend/app/services/npc/pressure_escalation.py` | E2.2, E2.4 | НОВЫЙ: чистый резолвер уровней + условия ATTACK |
| `backend/app/services/npc/npc_tick_pipeline.py` | E2.3 | ветка давления в _ensure_direct_player_reply |
| `backend/app/domain/constants.py`, `backend/app/core/config.py` | E2.3 | `insult_direct_reply: "auto"/"force"/"off"` |
| `backend/app/services/events/dialogue_memory_subscriber.py` | E3.1, E3.2 | маркеры в L2-память; слушатель-эхо |
| `backend/app/services/perception/fact_extractor.py` | E3.2 | маркеры → ObservedFact |
| `backend/app/services/game_loop/speech_scheduler.py` | E3.3 | turn-taking в admit |
| `config/npc/individuals/*.json` | E4.1 | body_idioms у шести NPC |
| `backend/app/services/npc/npc_loader.py` | E4.1 | загрузка body_idioms в L0 |
| `backend/app/services/verbalization/verbalization_context.py` | E4.4 | mask_directive |
| `config/calibration/test_presets/golden_pressure_shadow.yaml` | E2 | НОВЫЙ: пресет лестницы Тени |
| `backend/tests/test_emb*.py` | все | тесты приёмки этапов |

---

# 10. СМЕЖНЫЕ ДЕФЕКТЫ, РИСКИ И ОТКРЫТЫЕ ВОПРОСЫ

**Смежные дефекты среза (учитывать, не блокируют):**
- D-СВЯЗНОСТЬ: reply-topic TTL (120 игровых сек) против латентности LLM — телесные маркеры должны переживать гонку (маркер хранится в payload события, не в кэше тем).
- Мембрана слуха журнала (exposure-лестница) vs хардкод 5/10/15 в `narrative_projector.py` — выровнять по `exposure_radius` при подключении маркеров.
- Rule 1 в `reaction_rules.py` — мёртвая ветка (`if False:`) — телесные реакции слушателя не должны туда провалиться; использовать отдельный вход.

**WT-D «кража слов игрока» — live-пробник с реальной LLM (срез V.0.5.4.8.1, ветка `V.0.5.4.8.1_Половинка`).**

Словесный слой (WORDS) верифицирован живым прогоном — слово-кража отсутствует. Отношение к E2.3/R3: форсированный `player_reply` (`_ensure_direct_player_reply`, `npc_tick_pipeline.py:116-204`) несёт content-free topic (при `dialogue_topic_raw_echo=False`): «ответить игроку на его последнюю реплику (её дословное содержание — в памяти диалога; слова игрока не повторять)»; дословное содержание доходит до LLM единственным проводом — через STM пары (цепочка D5 в `AUDIT_DIRECT_DIALOGUE_INTEGRITY.md`, том же каталоге).

Методика: временный пробник в корне проекта (Host broker SDK `ensure_llm(label="wtd_probe")` → `initialize_router` → `MemoryManager` + `TaskScheduler.execute_player_replies_async` — тот же путь материализации player_reply, что в проде, RE-D2); перед каждым ходом в STM пишется `add_dialogue_turn`; 10 вопросов подряд к Торнину, из них 4 ловушки-переспроса («В смысле?», «Что ты имеешь в виду?», «Прости, не расслышал — повтори ещё раз?», «Что? Скажи снова.») — именно на переспросах 8B-модель склонна отзеркалить просьбу вместо содержательного ответа. Метрика PARROT: 4-граммы нормализованных слов игрока (регэксп `[а-яёa-z0-9]+`, lower) ищутся в тексте ответа.

**Вердикт: 10/10 CLEAN.** Ни одного передразнивания; на ловушках №9–10 модель ответила содержанием, а не встречным эхо-переспросом; слова игрока не протекли ни в topic задачи, ни в тексты реплик. Замки в коде: `backend/tests/test_player_dialogue_response.py` — BN-SILENCE форсирует `player_reply` (speaker/audience/intent_type) и `assert "Привет, Торнин!" not in reply.topic` (коммиты `587d8fb4`, `326110e0`). Артефакт прогона: `backend/reports/experiments/wtd_probe_report.json`.

Граница результата: пробник шёл с урезанным контекстом (context_provider отдаёт только имя; `npc_states_provider` не подключён — SECRET-GATE skip), поэтому связность/семантика ответов — не оценка прод-промпта (наблюдалась липкость темы и семантические промахи 8B-модели — свойство модели и богатства контекста, не канала доставки слов); WT-D-инвариант «слова игрока не возвращаются устами NPC» от богатства контекста не зависит.

**Риски:**
1. **Театральность** (избыток маркеров → спам) — купируется инвариантом «≤ 2 маркера на реплику» и decay-контуром.
2. **Калибровка порогов E2.2** — главный источник «неправдоподобности»; обязательный golden-пресет и калибровка как для fear/social.
3. **Смерть игрока в диалоге** — резкий для UX-практики шаг: player death уже существует как механика, но впервые триггерится решением NPC; держать условия строгими (E2.4) и телеграфировать эскалацию телом (лестница C → D читаема игроком заранее).
4. **Промпт-длина** — блок тела +4–6 строк; следить, чтобы VerbalizationContext-унификация (ТЗ_Мозг_НПС O1) не дублировала блоки.
5. **Производительность** — маркеры/уровни — арифметика Python; отдельный LLM-вызов не добавляется ни одним пунктом ТЗ.

**Открытые вопросы (решает архитектор в реализации):**
1. Носить ли пороги E2.2 в `config/canon/` (как voice-архетипы) или в `config/calibration/` — рекомендация: калибровка в calibration, авторские правки NPC в `body_idioms.pressure_threshold_modifiers`.
2. Реестр `speech_windup_registry` vs переиспользование `windup_registry` с типом задачи — рекомендация: отдельный ключ в scene_state (разные TTL и подписчики).
3. Глубина E3.3 (turn-taking): на этом срезе — только чередование адресат/говорящий, полноценная разговорная машина (взгляды-паузы-перебивки) — вне скоупа.

---

# 11. ПОРЯДОК ПРИЁМКИ: СЦЕНАРИЙ «ТЕСНЫЙ УГОЛ ТАВЕРНЫ»

Финальная сквозная проверка Э1–Э4 в кампании silver_wolf, вручную по чек-листу наблюдаемого:

1. Игрок подходит к Тени (вечер, таверна). **Видит** SpeechWindup-подготовку перед репликой (поднял голову из капюшона), реплику с маркером post (`GAZE_AVERTED` — «не поднимая глаз»), подпись у облачка.
2. Вопрос № 1–2 (обычные): реплики в `normal`, тело спокойно, маркеры редкие (уровень A).
3. Вопрос № 3 (про гильдию — задевает секреты): `JAW_CLENCHED` + шёпот (`whisper`, слышно только игроку), DENY-реплика, портрет «tense» (правило `pose_tense > 0.5` уже в visual_casting Тени).
4. Вопрос № 5 (прямо про шёлк Горана): `GRIP_TIGHTENED` («пальцы сжались под столом»), `STOOD_UP`/`WEIGHT_SHIFTED_FORWARD`, WARN-реплика `loud` (уровень C) — Торнин за стойкой оборачивается на громкость (E3: маркеры в его L2-память).
5. Игрок угрожает «скрутить»: свидетели слышат — Тень обрывает диалог (`TURNED_AWAY`, молчание-с-маркером, уровень D) и уходит в темноту «длинной игры» (author_notes).
6. Игрок настигает на улице (свидетелей нет) и давит дальше: уровень E — ATTACK → windup → бой → смерть игрока → end_screen. При победе игрока — раны Тени меняют её тело (`Wound` → хромота/ограничение руки — контур уже существует).
7. Тот же прогон с Люсей вместо Тени: `FLINCHED` на вопрос № 1, `PALMS_OPENED` заискивание, FAKE_SUBMISSION маска играет телом, при жёстком давлении — COLLAPSE (плач, `FELL_TO_GROUND`), атака — никогда. Гендерная инфлекция маркеров корректна.
8. Повтор прогона с тем же сидом — идентичная телесная последовательность (детерминизм).

**Критерий «живого тела» (субъективный, по формулировке владельца):** наблюдатель не может отличить реплику NPC от реплики человека «с телом»: до слов — подготовка, во время — тело в кадре, после — след (взгляд/выдох/поза); под давлением тело отвечает раньше слов или вместо них.

---

*Составлено по срезу `Enigma-V.0.5.4.7.7_-_3` (HEAD c9f8ceb7); все ссылки на файлы/строки верифицированы чтением кода среза.*
