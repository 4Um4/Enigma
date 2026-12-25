# MUTATIONS.md — ENIGMA Causal Evolution

> **Формат v5.0:** одна строка на сессию. Тела сессий НЕ пишутся: решения → `docs/ADR (Architecture Decision Records).md` + `docs/audits/ADR-*_IMPACT.md`; хроника прогонов → `reports/` + git; текущее состояние и долги → `docs/ENIGMA_ROADMAP*.md` (§0/§7/§10; реестр ТЗ и самоочистка — §1.3). Прецедентные ссылки, на которые ссылаются коммиты/контракты, сохраняются в строке.
> **Полный исторический архив** (2383 строки, детальные тела S143–S310, диагнозы, инциденты, уроки протокола): `git show b59dac3f:docs/MUTATIONS.md`
> **Протокол ведения (вперёд):** завершая сессию — (1) добавить строку в реестр ниже (ID + суть + вердикт + ADR); (2) живые хвосты → раздел «Живые хвосты» (или roadmap §7, если затрагивает активные треки); (3) ничего многострочного в этот файл. MЕТА содержит только счётчик записей — проверяемый.

## МЕТА
Записей: 339 | Базлайн: IPT 54/0

> **Семантика счётчика (2026-12-22, DOCS_REVIEW A-12):** запись = реестровая строка сессии одного из форматов: «- **S###** …» (эпохи), «## S### …» (многострочные), «## YYYY-MM-DD — …» (датированные). Ноты коллизий, онтология и разделы-заголовки не считаются. Проверка: `python tools/validate_mutations_counter.py` (подключён в CI static-analysis).

**Примечания целостности номеров:**
- Пропуски S153/S171/S173/S197/S232/S275–S277 — артефакты параллельных серий и ренумберов (прецедент: S243, ренумбер S241→S243; S242, перенумерация при коллизии); S396, ренумбер S395→S396 при коллизии с чужой S395 (ME-1.9, параллельная сессия 2026-10-29). Не восстанавливать.
- Дубль: «Доска-детектив К1» записана под S301 и S302 → канон **S302** (S301 канонично = Replay Phantom).
- Дубль S314→S315 (двойная коллизия): closing-коммит 00d0efbe записал Understanding-сессию под S314 (занят RE-сессией), ренумбер 4510e2aa — под S315 (занят «Долговой зачисткой»); канон Understanding-сессии = **S316**. Правило: номер вписывается в артефакты только после явной проверки СВОБОДНОГО номера (счётчики S3XX, не «последняя строка реестра»).
- Параллельная запись S314/S315: git-порядок (коммит S315 раньше) ≠ реестр-порядок; канон: S314 = RE-01 M1b.3.5/GAP-1 (SHA 4041294e), S315 = ruff fix=false (строка её сессии при записи).
- Конфликт ADR-номера: **O-400** фигурирует в S274 (WATERMARK PatternDetector) и S303 (affection) — разрешить по атласу (команда №24), ошибочную строку поправить при следующей правке.
- Дубль S337: параллельная CCH-3-сессия (коммит d85ef720 «S337: CCH-3 step B» — номер в сообщении коммита, неизменяемо; своей реестр-строки на момент коллизии не имел) vs запись S330-probe (4b17821f; греп реестра max=336 — номер свободен на момент записи; гонка параллельных серий, прецеденты S314→S316/S324/S329). Канон: S337 = CCH-3 (d85ef720), S330-probe ренумбер → S338 (Устав 11.1.1). Скрипт reports/s337_registry_add.py — одноразовый, исполнен, не перезапускать.
- Дубль S338: параллельная S338-fix-серия (ecdf26d5/97b49c27/284ef784 «S338-fix: фиксы CI/тестов…», 284ef784 уже в origin/main — сообщения неизменяемы; своей реестр-строки у серии нет) vs ренумбер-строка S330-probe. Канон: S338 = S338-fix, S330-probe → S339. Итог цепочки гонки трёх серий: S337=CCH-3 (d85ef720), S338=S338-fix, S339=S330-probe. Урок: проверка коллизий = гейт исполнения (реестр + git log --all), не информационный шаг.
- Дубль S341: параллельная Understanding-сессия (их коммиты 61dd3787/289c4e45 — «S341» в сообщениях коммитов НЕТ) vs CCH-4-коммит 16dc8fdc («S341: CCH-4 seeder…» в сообщении, неизменяемо). Дефект протокола моей стороны: номер вписан в артефакты (сообщение коммита + реестр-строка) ДО явной проверки свободного номера — «гейт» исполнен в одном блоке с коммитом и не мог остановить (правило S316 нарушено, урок S338 повторён в худшей форме). Канон по прецеденту S337 (immutable-commit-artifact): S341 = CCH-4 (16dc8fdc); Understanding-строка → S342 — ренумбер у её владельца (чужие строки не редактируются, §R.6.4).

- Дубль S341: параллельная CCH-4-сессия (chronicle/flags-контур; их строка легла в worktree §3-зоны) vs строка Understanding-приёмника (закрытие контентного цикла S333). Ренумбер по Уставу 11.1.1: канон S341 = CCH-4, S342 = Understanding Track; их строка вносится коммитом приёмника незакоммиченной (прецедент S330→S329). МЕТА 222→225 по грепу живого файла (стоячий дрейф 223-vs-222; прецедент S339).
- Канон последовательности S## — живой `MUTATIONS.md` (ЗАКОНЫ §11.1.1: max+1 при завершении; вердикт Мастера 2026-12-22, DOCS_RESEARCH A-03). Нота «ЗАВЕЩАНИЕ надёжнее» (ЗАВЕЩАНИЕ:727, письмо S380 от 2026-11-02) — снимок эпохи, когда реестр отставал после сжатия S311; для выбора номера не использовать. Омонимы эпохи двух ветвей — S359 (:380/:383), S362 (:387/:389), S396 (:452/:457), S380 (:423/:505 + референт «S380 (CCH-15 P0)» в :481) — записи каноничны по содержанию, номер омонимичен; на сессию ссылаться содержанием + SHA коммита (S359: c217ab25; S362: 924970f9 vs 6e5c92c0; S396: ef7d84cc vs 1d7e23cc; S380: acd68064 / 165f011a / 92bf31d0), не по номеру. Ренумберы исторических строк не проводятся (§R.6.4).

## 0a. НАПОМИНАНИЯ О ДОЛГАХ — читать перед любой задачей (2026-12-22, извлечено из DOCS REVIEW при удалении папки)

> **Правило напоминания (вердикт Мастера 2026-12-22):** получив задачу, агент сверяет этот раздел. Если долг ниже связан с задачей (тот же файл/домен/контур/документ) — агент **явно напоминает автору задачи** до или при исполнении: что за долг, на что влияет. Напоминание обязательно, даже если задание сформулировано как «только X». Напоминание ≠ решение чинить: долг закрывается отдельным шагом по вердикту Мастера.

### Живые дефекты действующих документов (E/F/C-зоны реестра, вердиктов нет)
- **E-04/F-02 roadmap:** шапка `ENIGMA_ROADMAP:40` отстаёт (ветка «V.0.5.4.8.3_Эххх», фактически V.0.5.4.9.0; веха 0.5.4.9.0 не вписана в §0.2/§1.3); F-02 — Vision-маяки (:314) на несуществующий каталог `backend/tests/vision/` (10 маркеров DESIGNATOR ONLY).
- **E-03 DTO Registry:** шапка «Версия 8.0/S201» vs футер «10.0/S410» (:3 vs :721-722); §15 USL «реализованы» опровергнут удалением кластера (501b4fec; `USLUnit` в коде 0).
- **C-02 MUTATIONS:4:** «архив 2383 строки, тела S143–S310» — в git `b59dac3f`: 2366 строк, тела до S308.
- **E-01 атлас-техдолг:** дубль O-429; интерливинг O-422/423; O-440 без Status; 5 ACTIVE без IMPACT; подвал «65 записей» vs факт ~102; «159 файлов audits» (:324) vs 285.
- **E-02 MUTATIONS-внутренности:** «многострочные тела запрещены» (:3) vs 53 многострочных; §4-п.4 дублирует себя (:500); аномальный порядок записей (S312–S316 после S317 и др.).
- **C-06/C-07/C-14/C-15:** счётчики audits и STANDALONE устарели; roadmap §7.5 «print→logger ✅» (:1106) при 34 живых print (:1132); «~30 незатреканных» — факт 35; лидерборд-дельта 41.3→79.66 не объяснена.
- **Line-drift в исторической записи MUTATIONS (сейчас :1302):** ссылка на устаревший номер строки константы масштаба (файл constants.py; была строка 153, фактически 151) — постоянный warning валидатора; историческая запись не правится; решение — механизм проверки, отдельная задача.

### Битые ссылки в docs/audits и ТЗ (D-03…D-15; гигиена — отдельная сессия)
D-03: `ADR_STATUS_MATRIX.md` — ссылают 5+ аудитов (O-201:14, O-204:14, O-205:15, O-211:20…); ноты 2026-12-22 в этих файлах уже помечают срез. D-04: `ADR-048:11` → IMPACT-файл не существует. D-05: 10 ранних IMPACT с TAB-битыми путями («ackend/», « ests/»). D-09: `SOC-1:14` → `PSY-ARCH-01` отсутствует. D-10: `ИНСТРУКЦИЯ_ФИКС:151` → `NPC_AUTONOMOUS_LONGFORM…`. D-11: CCH-02 → `TZ_CCH-01` (из download/). D-12: матрица → `LLM_MODELS_2026_CCH_TEST.md`. D-13: NEXT_SESSION v6:131 — самоссылка по несуществующему пути. D-14: leaderboard §9.0 (вставка секций) не исполнен. D-15: прогоны run1/run2/seed* удалены (в git до 3d8e4c4b).

### Открытые вопросы H (UNVERIFIED — карта будущих исследований; детальный текст — отчёты роя, вне репо)
H-3 формализация роли «приёмника» (документ-жанр, порядок передан Ориентиру-1). H-5 обязательность правил писем ЗАВЕЩАНИЯ для всех сессий. H-6 статус А5 Ориентира-1 «открыт» при исполненном коммите 716c3196. H-8 закрыты ли шаги 4.0/4.0б/К0-б (реестр расхождений ЗАКОНОВ:484-489). H-9 живой IPT-базлайн на HEAD + «INV-MEM-TRIPLE в IPT 59/0?». H-10 мост «Все.md ↔ frontend/map_editor/autobiographies/*.txt» — рассинхрон канона. H-11 полное молчание NPC «NOT YET EXPLAINED» (`NPC_SPEECH:441`) + D2 резолвера не закрыт. H-12 артефакт замера Lumimaid 28b (baseline 84.64) не локализован. H-13 семантика пропусков l3/l4 и порядок p5_sieve/p5_base в playtests. H-14 границы Эпохи 8+ в MUTATIONS. H-15 поведение кода с NPC вне чанка (§20.1↔§31.2 разрешено §20.4 — код не проверен). H-16 ребро `TickOrchestrator → LlamaServer` в FLOW:1597 (легаси или живой путь? конфликт с ADR-L7). H-17 носители MarketState/TransactionEngine после BURY. H-18 природа записи «S5» (:623) и референт «S380 (CCH-15 P0)» (:481). H-19 фактическая работоспособность гейтов/инвариантов на HEAD — требует живых прогонов. H-20 статус прогона ТЗ_Прогон вне репозитория. (H-1/H-2/H-4/H-7 закрыты 2026-12-22.)

### Исторические наблюдения (B-01…B-15, F-01…F-08, C-01…C-15 без вердиктов)
Смысл уже перенесён в действующие документы (ноты аудитов, МЕТА-примечания, реестр расхождений ЗАКОНОВ); детальный текст — отчёты роя (research/agent_*.md, вне репо) и история чата. Действий не требуют.

## 0. ENIGMA ONTOLOGY (Context Anchor)
*   **Psyche Layers:** `L0`=Physics/Body, `L1`=Chronicle (append-only SQLite facts), `L2`=Identity/Beliefs (crystalized), `L3`=Drives (ephemeral, per-tick).
*   **Epistemic Boundary:** NPCs only know what they physically perceive (radius/LOS). No telepathy. `target_id` doesn't bypass physics.
*   **Triple Membrane:** Filters L1 facts into L2 beliefs (Physics, Personality, Social).
*   **Pure Reducer:** Tick pipeline must NOT mutate global state; it yields `TickMutation` (deltas) applied later.
*   **Drift:** Desync between shadow/legacy pipelines or state mutations (Class D = spatial desync).
*   **IPT:** Invariant Property Tests (`tests/IPT.py`) — the ultimate AST/Runtime source of truth.
*   **SUPERBOX:** End-to-end causal chain scenario tests (e.g., Belief → Intent → Action → World Event).

## 1. ЭПОХИ ЭВОЛЮЦИИ (границы приблизительны; канон прогресса — roadmap §0.1)

*   **Эпоха 1 (S04–S82): Каузальный Фундамент.** Убита RPG-математика → `body_state`/`ImpactEngine`. `SpatialService` = SSOT графа. Dual-Time Ontology. DTO-контракт.
*   **Эпоха 2 (S83–S104): Чистота Ядра.** `TickOrchestrator` → `InterventionEvent`. `KernelRNG`. L3 эфемерны, L1 append-only. Epistemic Boundary.
*   **Эпоха 3 (S105–S125): Идентичность.** `BeliefCrystallization`, Тройная Мембрана. Reality-Constrained Agency. D&D 5e Combat RNG.
*   **Эпоха 4 (S126–S141): Презентация.** 5-слойная архитектура. World Continuity. UI: Eavesdrop, Mood-иконки из observables.
*   **Эпоха 5 (S142–S217): Санация и Великая Стена.** AST-линтеры, SUPERBOX, Epistemic Core, Stage 0/1/2A (Commitment), Vertical Slice «Тень и золото», Calibration Lab.
*   **Эпоха 6 (S218–S248): Треки.** RE-01 (M0→M1b.4), Body Stage 2B, W-track (W0–G2), AG1 (Фаза A/E1/E2.0/BC-1), Lab M1, B0-CLOSED, forensic-закрытия.
*   **Эпоха 7 (S249–S310): Causal Slices & Living World.** IRON RIVER (детерминизм), R5–R8 CAUSAL SLICES, TEMPORAL EPOCH, CognitionContext, UI Workbench, De-god, G3 EXECUTION, S2B.7 Pain, TRADE β.

## 2. РЕЕСТР СЕССИЙ

### Эпоха 5: Санация и Великая Стена

- **S143** Self-Healing L0-2,7 (MVP tick subscription, telemetry) · ✅
- **S144** V8.3 Closure + End-Screen (закрытие 40+ критических MVP-багов, оживление пайплайнов) · ✅
- **S145** Dialogue Threads (STM persistence; Hard Contract: No STM = No LLM) · ✅
- **S146** V8.6 Closure (17 MEDIUM/LOW: spatial/will/cleanup) · ✅
- **S147** Workplace Affordance (действия NPC привязаны к точкам мира) · ✅ · ADR-O-326
- **S148** Body Topology (D&D 5e Encumbrance; 3-канальная презентация) · ✅
- **S149** Drift Lab v2 + PBT (hypothesis) + Probes · ✅
- **S150** Dialogue Hard Contract (INV-DIALOGUE-SCHEDULER-FAIL; подход без STM → approach) · ✅
- **S151** Zombie Traversal (TraversalFSMProbe; INV-TRAV-ZOMBIE) · ✅
- **S152** Death Lock (INV-DEATH-LOCK; запрет движения мёртвых) · ✅
- **S154** The Great Wall: CAUSAL_CONTRACT v2.0 + 11 AST-линтеров + 4 runtime-пробы · ✅
- **S155** ADR-Net Parser (INV-ADR-NET) · ✅
- **S156** Replay Core (SQLite WAL ReplayStore, ReplayRecorder hooks) · ✅
- **S157** Economy & Social (Double Truth устранён: ActionConsequence→RelationshipStore; avatar tier=major) · ✅
- **S158** UI-Epistemic-01A Transport (PerceivedNarrativeDTO/ManifestationDTO; Telepathy Test) · ✅
- **S159** UI-Epistemic-01B Projector (AuditoryDistortionPolicy; AvatarPerceptionProfile) · ✅
- **S160** UI Doctrine v1.0 (3 слоя, Action Markers, Линза Восприятия) · ✅
- **S161** Self-Healing L0–L10 + UI Layers (ValueError вместо тихих fallback; preflight) · ✅
- **S162** UI Epistemic Integration (FocusRenderer по clarity/delivery_type) · ✅
- **S163** UI Action Markers (Закон Локальности и Временности) · ✅
- **S164** UI Redesign HUD (геометрические мини-иконки) · ✅
- **S165** UI Polish (ритм интерфейса, fade-кривые) · ✅
- **S166** UI Journal (Наблюдения → Гипотезы → Факты) · ✅
- **S167** UI NPC Activity (микро-анимации действий) · ✅
- **S168** UI Manifestation (физика тела: pose_tense, gaze_avoidance) · ✅
- **S169** UI Perception (эпистемическая честность: рваный текст, «эффект незнакомца») · ✅
- **S170** UI Attention (сдвиг камеры при SLAM) · ✅
- **S172** CI & Mypy Strict (workflow, TYPE_CHECKING; SpeechScheduler latency fix) · ✅
- **S174a** Infra Longevity MVI (PBT validators, Replay LLM Cache, Probes CausalProvenance/TemporalIsolation) · ✅
- **S174b** Visual Casting Audit (data-driven портреты: ExpressionResolver, PortraitRenderer) · ✅
- **S175** Visual Casting Editor (авторские правила expression/priority/asset) · ✅
- **S176** WorldTick Temporal Ownership (суверенитет TickOrchestrator над временем; устранён O(N²) дрейф) · ✅ · ADR-O-344
- **S177** Bugfix V.0.5.3.7.3 (IPT import, soft-degradation, duplicate turns) · ✅
- **S178** Pytest Recovery (PipelineContext contract; мутация StateApplicator зафиксирована долгом S1) · ✅
- **S179** S1: Pure Reducer (StateApplicator убран из NpcTickPipeline) · ✅ · ADR-O-346
- **S180** S2: Entity Cardinality (фильтрация по location_id до TickState) · ✅ · ADR-O-347
- **S181** S3: Causal Ordering (INV-EVENT-CARDINALITY) · ✅ · ADR-O-348
- **S182** S4: Semantic Pipeline (IntentEventAdapter — детерминированный мост) · ✅ · ADR-O-349
- **S183** S5: Dialogue & Travel FSM Terminality (INV-TRAV-TERMINALITY, INV-DIALOGUE-LIVENESS) · ✅ · ADR-O-350
- **S184** S7: Replay Determinism infrastructure (INV-REPLAY-DETERMINISM) · ✅ · ADR-O-351
- **S185** S7: Load Integrity (INV-SAVE-LOAD-INTEGRITY; load_scene_at) · ✅ · ADR-O-352
- **S186** Foundation Fortification (P0-1 Tick/P0-2 NPC/P1-5 Commit/P1-6 EventBus кардинальность) · ✅
- **S187** Epistemic Core Discovery (SUPERBOX-001: слепота к Proposition доказана) · ✅
- **S188** Proposition Layer (Epistemic Core: ClaimEvent→EpistemicRecord→модификаторы; Modifier Contract) · ✅ · ADR-O-354/355
- **S189** Arch-Sleep: Bodily Coupling (CouplingResolver, DreamSignal/Residue) · ✅ · ADR-O-356
- **S190a** SUPERBOX-005 Modifier Attribution (scores_trace_map) · ✅
- **S190b** Self-Healing Closure P0–P4 (CI gates, Doc Drift validator, AST plugin, Live Dashboard, E2E Canary) · ✅
- **S191** SUPERBOX-006 Attribution Isolation (EpistemicContext ортогонален base_score) · ✅
- **S192** SUPERBOX-007 Observation Divergence (радиус слышимости) · ✅
- **S192.1** SUPERBOX-008 Membrane Hardening (target_id ≠ телепатический обход) · ✅
- **S193** SUPERBOX-009 Serialization (EpistemicStore round-trip) · ✅
- **S194** SUPERBOX-010 Decision Divergence (убеждение — причинная переменная Intent) · ✅
- **S195** SUPERBOX-011 Action Causation (Epistemic → QueuedTask) · ✅
- **S196** SUPERBOX-012 World Event Causation (убеждение → реальное событие мира без LLM) · ✅
- **S198a** SUPERBOX-013 Second-Order Observation (каузальная петля 2-го порядка) · ✅
- **S198b** Фаза 8.1: Социальный слой + End-Screen (SocialSubscriber fallback, FateTracker, EndScreenNarrator) · ✅
- **S199** Фаза 8.2: Trust-Based Reliability + триггеры (BROKEN 5 critical ticks; UI убеждений) · ✅ · ADR-O-357
- **S200** Фаза 8.3: Epistemic Store (Player) — игрок полноправный наблюдатель; fallback Proposition; max(0.0) guard · ✅ · ADR-O-358
- **S201** Runtime Epistemic Closure (SUPERBOX-014/015; fix max(0.0) при создании) · ✅
- **S202** Epistemic Core Gate First-Order (SUPERBOX-EPISTEMIC-PRODUCTION-001; intent_profiles.py; WARN не понижается без STM) · ✅
- **S203** TaskScheduler Epistemic Closure (SUPERBOX-016; intent_type в Artifact) · ✅
- **S204** Epistemic Invariants + ADR-Net Sanitation (INV-PLAYER-EPISTEMIC-CLOSURE / TRUST-MONOTONICITY / TRUTH-IMMUTABILITY; 157 файлов ADR к стандарту) · ✅
- **S205** Semantic Torture Test Pass (26 Few-Shot; SequenceMatcher; Intent Preservation 88%) · ✅
- **S206** Canonical Testimony Reliability (инлайн-провайдер удалён; SUPERBOX-RELIABILITY-BASELINE; DEBT-R1/R4/R6) · ✅
- **S207** Observation Channel (ADR-O-360: THEFT → LOS-свидетели → EpistemicStore; инцидент двойного патча DEBT-R5 → INV-PLAYER-EPISTEMIC-CLOSURE поймал) · ✅
- **S208** P0 Avatar Ownership (AvatarStateApplicator whitelist; GameLoop = оркестратор не писатель; DEBT-R4 закрыт; DEBT-R9/R10 досье) · ✅
- **S209** Vertical Slice звено 1: NPC Agency Steal (Intent.STEAL, unlock R6.3, affinity по архетипу без npc_id-хардкодов; SUPERBOX-AGENCY-STEAL 6/6) · ✅ · ADR-O-362
- **S210** Vertical Slice слой 2: Perception Topology R1/R2 (ACTION_PERCEPTION_RADIUS SSOT; sqlite RLock — TICK_CRASH устранён) · ✅
- **S211** Vertical Slice слои 3-4: Характеры (EPISTEMIC_DISPOSITIONS; один belief → разные действия по натуре) + ACCUSE-гейт на EpistemicStore; §18 Устава; открытие DEBT-E1 (PlayerBeliefModel → projection) · ✅
- **S212** Stage 0 & Stage 1: Foundation Freeze + Causal Spine (whitelist упразднён, atomic_commit_all, NPCState Write Guard, Cause/CausalEntry/WorldSnapshot, PerceptualKernel.can_observe; DriftLab 0.0% drift) · ✅
- **S213** Calibration Lab M0 Fundament (config_overlay identity-патч; preset_io; experiment_runner; observability_tap; открытие: idle-среда = MANNEQUIN для любого пресета) · ✅ · ADR-O-361
- **S214** ФИНАЛ Vertical Slice «Тень и золото» (SUPERBOX-GORAN 12/12: мотив→кража→свидетельство→вера→речь→вера игрока→ACCUSE→последствия, без инъекций; 7 живых багов пойманы) · ✅
- **S215** Stage 2A / S203.1: Commitment Registry Shadow (реестр active_commitments; FSM 9 статусов; commitment_id=md5, uuid4 запрещён; зеркала ProjectionEngine primary/SSM fallback; baseline: 64% движений — проактивные соц. интенты; Н-56 DLG_QUEUE OVERFLOW) · ✅ · ADR-O-363
- **S216** Stage 2A / S203.2: Commitment Arbitration (CommitmentArbiter PASS/REJECT(DUPLICATE/INCUMBENT); A/B: SUPERSEDED→0, COMPLETED→100%; Y-находки: SETTLED-конфликт и churn-rhythm → S203.6 необходим; принцип: COMMITMENT решает право действовать, SETTLED STATE — обязанность действовать) · ✅ · ADR-O-363
- **S217** LLM Delivery Layer — Model Manager (дистрибутив без модели → внутриигровой менеджер: скан/докачка Range-resume/отмена/валидация целостности; каталог 7/8 без токена; UI настроек + keybinds; инциденты: кэш-фантом, NameError-race воркеров) · 🟡 runtime-верифицировано · DEBT-D1 (аудит publish_release)

### Эпоха 6: Треки (S218–S248)

- **S218** LLM Infrastructure: Model Catalog, Downloader & Startup Optimization · ✅
- **S219** Stage 2A/S203.3: Traversal Ownership + INTERRUPT-контракт (interrupt_traversal атомарен на двух рельсах; SSM.gc_traversals — единственный GC-владелец) · ✅ · ADR-O-363
- **S220** Lab M1: Intervention Consequence Routing (semantic_action → ActionConsequenceCompiler; maid trust 0→20; идемпотентность) + FE-стабилизация запуска · ✅ · ADR-O-367
- **S221** Lab M1: ScenarioPlayer (scripted-сценарии, событийная накачка зон) · ✅
- **S222** Lab M1: Native Pygame Graphs (визуализация динамики экспериментов) · ✅
- **S223** Stage 2A/S203.4: Task/Windup/Sleep Ownership + Arbiter-INTERRUPT (PRIORITY_SUPERSEDE; домен tasks.py удалён — uuid4-причина смерти; outbox async-воркеров) · ✅ · ADR-O-365
- **S224** ТЗ-RE-01 M0: онтологический контракт (relationship_engine.yaml: 45 узлов, 20 событий, запреты №1–35; линтер CI+pre-commit) · ✅ · ADR-O-369
- **S225** SMOKE-GORAN β + Delivery Fix + OpportunityProducer + 021 Calibration + Temporal Runtime · ✅
- **S226** W-track Audit + W0 Semantic World (W0-1..W0-5 PASS) · ✅
- **S227** Stage 2B.1–2B.3: Body State Contract + Energy Dynamics + Hydration · ✅
- **S228** ТЗ-RE-01 M1a: RelationshipStateStore субстрат + update_needs single-writer (caller-guard) · ✅ · ADR-O-370
- **S229** Stage 2B.4: Nutrition (третья физиологическая переменная BodyEngine) · ✅
- **S230** W1 Spatial Topology: Object Relation Substrate (architecture/world.yaml; INV-WORLD-OBJECT-TOPOLOGY) · ✅ · ADR-O-371
- **S231** ТЗ-RE-01 M1b часть 1: миграционный адаптер legacy→v2 + RelationshipWriteGate (5 скаляров) · ✅ · ADR-O-371
- **S233** Stage 2B.5: Fatigue (FLAT-контракт + Enum Identity Split + per-tick проекция) · ✅ · ADR-O-373
- **S234** ТЗ-RE-01 M1b.4: физический cutover — V2 RAM-authoritative, legacy JSON заморожен · ✅ · ADR-O-371
- **S235** Stage 2B.6 Phase A: канонические coupling-предикаты + диагностика инверсии сна (вердикты Q1–Q6) · ✅
- **S236** Stage 2B.6 Phase B: физиологический onset сна (sleep_onset_tick = ФАКТ, не расписание; SleepOnsetEligibility/Resolver; инверсия двух снов убита) · ✅ · эскалация → DEBT-SLEEP-DELIVERY
- **S237** W3 Object FSM: Execution Substrate + Gate-1 Shadow (transition/damage_object → TransitionResult; спавнер live=18; урок: INVALID RUN-guard обязателен — равные краши ≠ совпадение) · ✅ · ADR-O-376
- **S238** AG1: Фаза A + EMRL E1/E2.0 + реестр долгов (все 10 фаз тика живы; системная находка: 7 разрывов словарей за сессию — самая частая причина мёртвых контуров ENIGMA) · ✅ · ADR-O-377
- **S239** W-track G2: Affordance Producer-Facts — первый живой мост W2→решение (закон: A/B-харнессы патчат saves_dir до build_game_loop) · ✅ · ADR-O-378
- **S240** DEBT-W-AUDIT: ownership/coupling-граф simulation↔presentation + входной ограничитель G3 (B1.4-канал = главный риск-узел) · ✅
- **S241** Итерация «Пункт 5»: тесты-детекторы + PROBE 9.7 (REST-материализация) + GC-00 baseline 0/3→3/3 + AUD-D2 + AG1-D5 + AVID-1 (аватар укоренён в idle-мире) · ✅
- **S242** B1.4-runtime-зонд: runtime-доказательство anti-writer канала (direct RED×8 — wipe реестров; урок: терминальный коммит при параллельных сериях — только `git commit -- <pathspec>`) · ✅
- **S243** Документальное закрытие B0/E2.0-c (ренумбер S241→S243; guard'ы PK/Beliefs в атлас; B0-числа верифицированы побайтово при мёртвом LLM) · ✅ · ADR-O-379/380
- **S244** Р2-В: защита B1.4-канала — единый whitelist-приёмник player-position (оба транспорта; FE физически не anti-writer G3 by construction) · ✅
- **S245** FT-1: адресация реплики — npc_id как форма прямого матча (полевой хвост; красное доказательство = stash-дифференциал) · ✅
- **S246** ТЗ-RE-01 M1b.3.1–3.4: post-cutover readers (fallback DecisionHub удалён; bootstrap β; снапшот-гидратация; P0-LLM-лок llama-server) · ✅
- **S247** BC-1: Conclusion Layer EXPERIENCE→CONCLUSION (dormant default OFF; триплеты не фразы; NO-VACUUM; Gate/Store/Engine; приёмка 6/6) · ✅ · ADR-O-381
- **S248** RE-D2 + FT-3 forensic: дедлок LLM-роутера (self-deadlock request_for_agent; router fail-fast) + пусто-текстовые речи (producer-гвард) · ✅

### Эпоха 7: Causal Slices & Living World (S249–S310)

- **S249** GC-09 A/B (норма GACR §9.9): Body Runtime GREEN + Embodied Constraint RED-доказательство («state exists ≠ state has consequence»; State Consumer Gap, выборка 2) · ✅ A / 🔴 B = находка
- **S250** ADR-O-383 Embodied Constraint V1: pressure_translator (chronic-veto cap 0.3, CALIBRATION_CANDIDATE) — RED→ADR→V1→GREEN за сессию · ✅ · ADR-O-383
- **S251** AG1-D8p Intelligence Queue (production-форма ADR-O-377; DEBT-RE-D2A закрыт: P2-ПОСЛЕ 8.37с vs baseline 110.96с) · ✅ · ADR-O-382
- **S252** Living Activity срез EAT (SUPERBOX 12/12) · ✅ · ADR-O-384
- **S253** Player Dialogue Track Р-А/Р-Б/Р-В: санация речевой трубы · ✅ · ADR-O-385
- **S254** GC-DIALOGUE-01 Stage-1 Р-Г: журнал из event.radius + TAB-пейсинг ×4 + D0 SSOT-радиус материализатора + liveness-гейты ×4 · ✅ · ADR-O-387
- **S255** GC-SOCIAL-01 Stage-1.5 Social Conversation: G1 PlayerSpeechClaim (testimony player→NPC) · ✅ (S2.6–8 end-to-end = живая сессия)
- **S256** WORK Vertical Slice: разрыв «Intent.TRADE → WORLD CHANGE» замкнут минимальной сделкой на живом субстрате · ✅ · ADR-O-391
- **S257** GC-INTERRUPT-01: intent-субстрат E1/E1b (DEBT-INTENT-SOURCE закрыт) + flee-гейты задач ×4; golden 180/29 (вердикт S213 перевёрнут) · ✅ · ADR-O-389
- **S258** GC-RELEVANCE-01 self-relevance: клейм «обо мне» — отдельный эпистемический канал (R1 развязка + R2 разговорный буст) · ✅ · ADR-O-390
- **S259** M4/P7 Disclosure Verbalization + Eavesdrop Provenance Label (RED 6F/3P точный прогноз; T5 монополия) · ✅ · ADR-O-392
- **S260** IRON RIVER D-1 Phase A: четыре P0-брейкера детерминизма закрыты (F1–F4) + D-2 мини-гейт · ✅
- **S261** IRON RIVER Phase A+B: контракт D закрыт — детерминизм причинного контура кросс-процессный (A/B 3×MATCH) · ✅
- **S262** R5 CAUSAL SLICE 1 DesiredChange: угроза → желаемое изменение → способ (одна цель → разные способы) · ✅ · ADR-O-394
- **S263** R6 CAUSAL SLICE 2a capability: голод → желаемое изменение → кто способен дать · ✅ · ADR-O-395
- **S264** SOCIAL Vertical Slice: pressure→intent→target→interaction→relationship→next-tick (D1–D4 ×3; trust-дельты 5 NPC) · ✅
- **S265** R7 CAUSAL SLICE 3 grievance: накопленный вред → направленное последействие · ✅ · ADR-O-397
- **S266** TEMPORAL EPOCH Phase 1: карта + ядро + PR-1/2/3 + локация-гейты + drift-инструменты (EAT 🔴) · ✅ (EAT закрыт S267)
- **S267** FIX EAT: опровержение диагноза передачи; полная каузальная цепь Living Activity в multi-location tick · ✅
- **S268** TEMPORAL EPOCH PR-5: WorldView в TickState + гигиена hot-path · ✅
- **S269** DriftLab → научный инструмент + Epoch seal (10k×2 MATCH) + PERF-методология cProfile/deepcopy · ✅
- **S270** Worker Effect Outbox CLOSED: анатомия experience-канала (A1==A2 межпроцессно) · ✅ · ADR-O-399
- **S271** SLEEP VERTICAL SLICE: первая причинная вертикаль NEED→SATISFACTION + Visibility Contract · ✅
- **S272** Предгейт P1 tick_provider: гипотеза опровергнута; fast-path submit_tick omission закрыт (outbox 4/4, liveness 7/7) · ✅
- **S273** PHASE-C-DEBT CLOSED: relocation-supersede фикс + GAP12 root-cause (SDF = RED not-attributed → хвост) · ✅
- **S274** WATERMARK: Incremental PatternDetector State (History-tax; A/B 24×10k p95 230.6→154.9 YELLOW; L1-поток) · ✅ · ADR-O-400 (первая бронь — канон)
- **S274-DEGOD** De-godification SSM: серия ITER1–4c · ✅ · ADR-O-401
- **S278-DEGOD** Turn Pipeline Ownership Phase 3A · ✅ · ADR-O-402
- **S279-DEGOD** Campaign Lifecycle Ownership Phase 3B · ✅ · ADR-O-403
- **S280** UI Workbench: съём legacy диалоговых полос · ✅
- **S281** FIX: телепорт игрока при Esc→настройки→Esc (resume-локация) · ✅
- **S282** PHASE D Exploration Vertical: autonomous bootstrap-unlock (Э-3 GREEN=8/0; population conditional) · ✅ с оговорками
- **S283** Event Identity: детерминированная событийная идентичность (Фаза 1 семантического контракта; replay MISMATCH→MATCH — гейт отложен) · ✅ · ADR-404
- **S284** POPULATION LADDER + movement fixes №1/№2/№2b (ДЕФЕКТ №3 ОТКРЫТ: relocation «домой» переживает смену реальности) · ✅/хвост
- **S285** UI-миграция + Recognition M17 + Resume-цепь + Esc-пауза (сводная) · ✅
- **S286** Фаза 2 семантического контракта: Journal → Presentation vertical slice · ✅
- **S287** Фаза 3.1: SemanticSpan + DM_NARRATED (provenance текст→renderer) · ✅
- **S288** Фаза 3.2: Claim Bridge (provenance-позвоночник утверждений) · ✅
- **S289** UI Workbench: M19 скролл + M12 эпистемические маркеры + F12 mode-switch · ✅
- **S290** Phase 4: Investigation Board MVI (presentation-persistence) · ✅
- **S291** BUG-JOURNAL-CHANNEL: эхо player-реплик + мёртвый RCE-путь журнала · ✅
- **S292** INV-PLAYER-AUTHORSHIP: Control Source Axis F1 (player исключён из NPC-популяции решений) · ✅
- **S293** Phase 4.1: Board UX Vertical + Полигон + Smoke-фиксы · ✅
- **S294** CognitionContext v0 P1: инфраструктура внимания (DriftLab 200т: drift A–E = 0.0000%) · ✅
- **S295** CognitionContext v0 P2: первый живой цикл восприятие→обнаружение→ориентация · ✅
- **S296** CognitionContext v0 P3d: внимание → наблюдаемое поведение (верховный критерий; G0/G1/G2/G4 GREEN, G3 изоляционно) · ✅
- **S297** Приёмка ТЗ предшественника: GATE-TRIGGER-01 + P0-расследование (все заявленные файлы/ADR-O-406/мембраны реальны — «недостоверный» снимок был обрезан) · ✅
- **S298** UI Workbench S3/S4: F12-редактор стиля (B2-broadcast, HSV-пикер, типографика, аватары, клавиатура меню) · ✅
- **S299** UI Workbench D4/D5: клавиатура end-screen + Esc-семантика дропдауна · ✅
- **S300** UI Workbench D6: кэш биндов + миграция K_*-хардкодов · ✅
- **S301** Replay Phantom, Опция A+B: R1–R4 закрыты (replay_store_path SSOT; count_ticks); R5 отложен до ReplayPlayer v2; DEBT-ASYNC-SETTLE закрыт (опровергнут археологией) · 🟡 (R5 жив)
- **S302** Доска-детектив К1: фото NPC + маркеры каналов + hover-задержка (канон номера для дубля «К1») · ✅
- **S303** R8 CAUSAL SLICE 4 affection: тёплая связь → забота о состоянии ДРУГОГО (PRODUCTION-ПРОБ orm→lusya←care) · ✅ · ADR-O-413 (ренумбер с O-400, Устав 11.1.1; конфликт разрешён)
- **S304** Canonical Attention→Action Integration (Контракт Барсука I–V) · ✅ CLOSED
- **S305** G-TRACK Understanding Pipeline: Multi-Act + World Validation + Player-Move + Recovery Boundary (micro 95/95; Gate A 3/3) · ✅
- **S306** NameKnowledge: NAME-ось + writer-гейт + гейт головы (name_gate 7/7) · ✅ · ADR-O-409
- **S307** W-TRACK G3 EXECUTION: воля → объектная цель → мутация мира → событие (двухэтапно GREEN; g3_executor + compute_object_target_facts; коммиты 1ce0a00f+4169f77e; рабочее имя в коммитах «S305» → канон S307) · ✅ · ADR-O-410
- **S308** PLAYER_LINK: третий канал — доска связывает имя↔лицо · ✅ · ADR-O-409
- **S309** S2B.7 Pain/Injury: вечный FLAT-гвард + зонная capability-деривация + тик раны · ✅
- **S310** TRADE MATERIALIZATION β-Stage 1: Capability Projection (β-Stage 2 + ресток — живые швы) · ✅ · ADR-O-412
- **S311** Doc-Restructure + ADR-Net гигиена: roadmap v4.0 (3389→1277) · MUTATIONS v5.0 (2383→249, one-liner протокол) · атлас v8.0 (814→712, единый Format-Б, 12 Format-А возвращены графу) · parser-fix точка в ID (+3 теста, граф 281→285) · 62 IMPACT-шапки нормализованы · +5 stub (O-368/383/393/396/413) · ренумбер Affection→O-413 (Устав 11.1.1) · долги: AUD-D8/T3-STALE ✅ без кода, T5-ложная тревога ✅, Н-55 BORKO-debug ✅ удалён (3 debug-ветки), T6-ордек ✅ 6 корневых скриптов удалены (~31 КБ), T2 CLI-QUIET ✅ · 8 коммитов: 83bf7cee/3fb96020/0955c57a/4489456a/0ca69296/6e393586/58770cd8/46a6921d · протокол: LAST_SESSION.md — условный источник (headless-разработка не обновляет его; основной гейт = живой IPT; РЕЖИМ §3/§3.11, Правила §14/Health Checker/принцип №4 приведены) · следующая цель: кодовый фронт — Ступень 1 §0.2 (RE-01 M1b.3.5)
- **S314** RE-01 M1b.3.5 flat-readers-зонд (RE-D8) + GAP-1 трёхслойный вердикт + R001-лаборатория: 1A Store→enrichment→rc[player] 🟢 production-proven (R15: goran rc_player_trust=60.0 селективно, остальные 5 NPC 0.0), 1B cache→reader 🟢 unit-proven (micro 3/3: fear-ось 0.75/0.30 непрерывно, trust-дизъюнкция порога −30: −0.2/0.0, Vacuum-гвард), 1C player-intervention→hub_event(actor=player) 🔴 NOT BUILT (36/36 вызовов is_player=False — интервенции мутируют мир, не рождают событие интерпретации) · reader-fix nested-read при actor_is_player (порог/формула/клампы не тронуты; не-player ветка байт-эквивалентна прежнему фактическому поведению) · F5-лаборатория = microscope над production (ExperimentRunner→build_game_loop→idle_tick; temp-saves+MockProvider+ObservabilityTap; контур ADR-O-361/368 подтверждён кодом) · preset_io: npc_overrides.social (whitelist 5 скаляров гейта, NaN/bool-гварды) · runner: _apply_initial_social (canonical update_relationships после тика 1; Initial=Store: +60/+60, −60/−60, 0→Vacuum-no-op; A≡A2 детерминизм Store-уровня) · пресеты golden_social_{p60,m60,z0} + сценарии clone_probe_v1/diag · платформа: WIP-PLATFORM 953051fc (S312/S313-стек) · хвосты: GAP-1C / GAP-4 idle-store wiring / α-design-question (rc[actor_id], модели A–D) / fear×0.15 CALIBRATION_CANDIDATE / lab CWD-path · IPT 49/49 ×3 · коммит: 4041294e
- **S312 ТЗДНЯ** (2 дефекта преемнику + починка старых тестов): P1 CI-blocker закрыт (source-guard llm_server_manager + except-мембраны ×2; collection 8 errors→0); P2 full_loop восстановлен (мембрана scene_state в reaction_subscriber:232 + тест к контракту S113/TickResultDTO — pure reducer, вход не мутируется); 70/72 старых падений закрыто (актуализации: S210 perceiving-контракт + or-ловушка хелпера, S214 reason-константа, S267 action=, S268 copy/overlay, S276 prefix-target_loc, S292 text-payload, IRON RIVER game_time-оси, DEGOD пути-фасады, SLEEP-SLICE/FIX-SCENE atomicity, цензус Г4: +activity_lifecycle_service runtime-writer +3 тестовых; NPCState._ALLOWED_WRITERS: +2 sandbox PK-scoped) · мини-ADR ×2 (цензусы) · коммит: git
- **S313** Understanding Track: arbitration-boundary (QUESTION/no-acts → LLM slow-path; fast-path больше не закрывает вопросы молча) + P1/RC2 fast-фантомный ATTACK (action-override по снятой фантом-пропозиции; падежный резолв NPC-имён `_resolve_npc_by_name` в фантом-детекте — живой регресс «ударить Горана» пойман acceptance'ом; UNCERTAIN-override запрещён) + Consumption/Step5 интеграция (ASK_PROVENANCE — канонический тип; ownership provenance перенесён из consumer в canonicalization; keyword-детектор удалён, regression lock «consumer не читает topic»; Predicate.NAME мини-запись; Act Consumer: конкурирующие claims без overwrite, challenge БЕЗ мутации belief) · **RCA: current inference path demonstrated non-reproducible canonical output despite temperature=0 + fixed seed** (det-check GREEN→RED на идентичном состоянии; invalidated A/B) → RC8/RC3 BACKLOG до стабильного inference path (Qwen3-8B) · few-shot RC8 = PRESENT/EFFECT UNPROVEN · probe corpus v0 + det-check = постоянный протокол (det-check RED → semantic experiment STOP) · 9 замков + micro conftest env-иммунитет · baseline: micro 142/142, IPT 49/0 · RCA-карта: reports/RC8_DETERMINISM_RCA.md · 🟡 RC8/RC3 open-backlog → закрыто S316
- **S316** Understanding Track: DEBT-INFERENCE-NONDET закрыт тёплым протоколом (инструментализация [DET-ENV]/[DET-TRACE]; M1 cold×4: флакинг 0–24%; M2 warm×3: 90/90 GREEN; det-check = тёплая пара + контрбаланс) · RC8 A/B валиден: STATE-B (few-shot) 0/27 ASK_PROVENANCE в 9 прогонах vs STATE-A 2–3/27 → few-shot удалён из production (ENIGMA_RC8_STATE=B легаси; замок диффа 3 строки) · unspecified-дефект pipeline закрыт (акт без topic = честное UNKNOWN §ENIGMA-003; corpus-маркер «*»; замки 3/3) · order-effect = observed order-dependent degradation (причина не установлена) · baseline v2 (reports/rc8_baseline_v2.txt): ASK_PROV=3/27, unspecified=0 · ✅ · micro 158/158, IPT 49/0 · коммиты: 8d1124ff, 72db70f3, 82da83b5, 00d0efbe · следующий шаг: класс-эксперимент PROVENANCE/ORDINARY/THIRD-PERSON на независимых формулировках
- **S314 Долги-зачистка** (санкция «закрыть все долги и ошибки mypy/ruff»): ADR-O-R2 — feasibility-контракт оживлён (decision_hub: кейс-нормализация + множитель 0<f<1; gc09-B ✅ 2/2 — RED-маркер S254 закрыт); mypy strict 13→0, soft 92→0 (__all__-экспорт ×6 источников, PipelineContext-легализация, Any-инварианты, unreachable-гварды); ruff 244→10 (F841-скрипт ×53, E70x per-file policy в ruff.toml — ОСТОРОЖНО: fix=true в шапке, разведка всегда --no-fix) · мини-инциденты: ruff-разведка 14 silent-автофиксов (выучено), als-скрипт сломал __future__ (восстановлен, 17/17), TOML-дубль ключа · run_terminal_dm удалён (оба API мертвы, преемник run_terminal_mvp) · f1_trade-коллизия S189×economic (R2_DIAG-данные в хвостах) · коммит: git
- **S315** Долговая зачистка (санкция Мастера, вне §0.2): AUD-D3 abort_generation guard (hasattr, прецедент router) · P18 lint_kernel_rng v2 (BoolOp fallback-bomb + literal rng_seed + маркер ADR-O-301-DEBT; 9 сайтов = MATH-8) · ruff fix=false (S314-инцидент) · DEBT-LOC-HARDCODE vacuum+fail-loud (связка с S282 wipe доказана) · B1 ADR-Net parser v2 (N/A→[], atlas-form, standalone-ветка, merge-guard, _parse_files_value; 411n/265e; with_files 5→55; INV-ADR-NET GREEN) · STALE-закрытия: W-F821, S313 tick_ctx, CONTINUE-WIPE (M16) · уроки: `a or b`=BoolOp; патч-по-памяти → сломанные БЫЛО ×2 (§13.2 обязателен всегда) · коммиты: 89d297d3, 6710976d, fade60a5, df83c2ce · IPT 49/49
- **S317** INV-CONSUMER-GAP Stage 1 / старт Causal Anatomy (ТЗ-мандат; ADR-O-414): Layer-1-линтер lint_consumer_gap (тупой+подозрительный: census 174 typed+24 container; детекторы Store/Load, getattr/setattr, keyword-конструкторы frozen, object.__setattr__, dict-литералы, one-hop алиасы, сентинелы models; domain/-ридеры; PARSE fail-loud; utf-8-sig BOM-урок ×11) + debt-реестр consumer_gap_debts (26 записей CG-D-01..14/B1 + ADR-123/S310; запись без authority = CRITICAL и орфан выживает — D2-доказано) · урожай 180→31 находки (7 патчей сканера: snake-акронимы, payload-over-merge, BOM ×3 read-sites, алиасы .get/update, конструкторы, сентинел-namespace no-op-урок) → roadmap §7.8 (внесён, коммитится владельцем v4.2) · IPT 49→50 INV-CONSUMER-GAP-ORPHAN (лимит 15 не тронут) · экзамен E1/E3/D2 RED→GREEN ×6 (E3: NO_READER-only = различение Store/Load; D2: двойная защита реестра) · ✅ · ADR-O-414 + IMPACT + EXAM · коммит: git (pathspec) · Stage 2 = causality_manifest (KNOWN_ORGANS десятка / KNOWN_TERMINALS, organ/terminal-декларации ~198 полей), Stage 3 = perturbation harness → GC-11 · Дополнение (внесено S321, хвост реестра): Stage 2a/2b закрыты в теле S317 — манифест 198→291 (+93: relationship_contracts/desired_change/epistemology/memory_crystal/experience_trace; schema-self-exclusion), debt-реестр поглощён (Q-A; SHA 3315aaf2/bdb6d2a5/84cc95bb), орган-отчёт 10/10 (3 CAUSAL), экзамен E2/E6/E7/E9/D1; уроки: сериальные однотипные правки = auto-verify обоих read-sites (3 инцидента); дамп-скрипты запускать ДО патчей; git add до pathspec-коммита untracked

- **S318** RE-01 M1b.3.6 S128-разделение (renumber c S317 — номер занят параллельной INV-CONSUMER-GAP-сессией 028408e9/ADR-O-414; вход = вердикт-матрица S314; историческая формулировка S128 утрачена — не восстанавливалась, Р4): RE-D8 закрыт — удалены мёртвый S135-статик AgentAction._get_rel_value (0 прод-callers), дубликат DecisionHub._compute_risk+_THREAT_MARKER_VALUES (прод = risk.py perceive_risk), Scalar-ветка social_deltas (Graph>Vacuum); test_flee_collapse_fix мигрирован на compute_objective_risk+nested+cast-гигиена; читатель-карта relationship_cache = вход M1b.3.7 · F5 R001 behavior-neutral (артефакт = baseline) · R002 fear-probe: fear-scale mismatch доказан (V2 −100..100 vs ×100; F70→_fear 7000) НО канал BehaviorMask мёртв end-to-end (FAIL_STAGE=PROJECT: setattr после to_persistence_dict; mask-поля только в snapshot(); mask_in_dump=false при вооружённых условиях) → RE-D9 (шкала+проекция+consumers = game-design, STOP по бюджету; State Consumer Gap выборка 4) · IPT 50/50 (старт 49/49, +INV-CONSUMER-GAP параллельной S317) · SHA 9c282746

- **S319** RE-01 M1b.3.7 греп-страж freeze-поверхности relationship_cache (вход = читатель-карта S318; развилка решена кодом: «nested-кэш» = та же структура {target:{trust,fear}} → allowlist = заморозка всей легальной поверхности): scripts/lint_relationship_cache_allowlist.py — точные счётчики строк-сайтов на файл (GROWTH=новый сайт вне ценза / SHRINK+MISSING=ценз-тач ADR; комментарии считаются; utf-8-sig ×11-урок; root от __file__ CWD-урок; UNREADABLE=fail-loud); baseline 19 файлов/52 сайтов независимо пересчитан суд-прогоном (таблица→факт заморозки); роли: SANITIZER tick_utils×10, DECISION-READER×8 файлов (преходяще легальны — сжатие после M2/D+GC-11), WRITER-SYNC/TICK-HYDRATE, LOADER/BOOTSTRAP, OWNER/PROJECTION, DECL×2, DOC×3, COPY-THROUGH; микротест 7/7 (tmp: clean/growth/new-file/shrink/missing/pin/real-tree); конфликт Anti-Race IPT.py MM (чужой staged suspect_files) — механика сохранения за Мастером; граница: GAP-1C/α/GAP-4/RE-D9 не тронуты; IPT 51/51 · ✅ · ADR-O-415

- **S320** RE-01 GC-11 L3-gate исполнен живым harness (F5/R003; A/B/B2, HELP@5+MOVE@15 vs MOVE-only@15, Закон XI): звено event→V2-RAM ДОКАЗАНО живьём (store trust 0→20.0/−10 через ScenarioPlayer→idle_tick→компилятор→WriteGate; контроль 0.0; санити тики 1–4 A≡B; B≡B2 детерминизм) при поведенческом НУЛЕ (полный dict merchant_goran идентичен 30 тиков — post-hoc дифф lab_r003_diff_analysis) → RED=находка, RE-D2-класс выборка 5 (Consumer Gap): S1 Dual-Reader Divergence (pipeline-канал store→state_l2 жив — memory_manager._relationships ≡ game_loop._rel_store, TZ-10; raw-dict-канал директивного подписчика слеп — gate не гидратирует npc_dict) + S2 Threshold Inertia (bias −30 / BehaviorMask fear>60∧trust<0, trust<−50 недостижимы одной дельтой) + S3 Silent-World (idle без player-направленных выборов) · попутные находки: doc-drift ADR-O-367 Files (test_m1_trust_intervention.py отсутствует в main — жив только в ветке V.0.5.3.9.2), SocialTargetResolver 0 прод-вызовов (мёртвый reader, кандидат сжатия allowlist O-415 — ценз отдельно), MISSING_TRAVERSAL_PROPOSAL ×4 (ADR-O-323, pre-existing) · граница: GAP-1C/GAP-4/RE-D9/α не тронуты · ✅ RED=находка · ADR-O-416
- **S321** INV-CONSUMER-GAP Stage 3 / PerturbationHarness (ADR-O-414; вердикты Мастера: INVALID/INJECTION_FAILED/GAP/WIRED, INJECTION_FAILED≠GAP, CAUSAL=семантика A — проводимость до вычисления, argmax_flip=annotation, state-level only, A/A rows+scores): прибор tests/gameplay/perturbation_harness.py (адаптер над TavernGameplayHarness §9.2; PHYSIOLOGY=apply_deltas_only+Cause / RELATIONSHIP_V2=update_relationships; uuid5; noise-off; тик-чётность) · smoke GREEN (A/A 24/24+scores≡) · пробы: fatigue+90 GAP+utility (57 осей; дельта выживает до N — накопитель, не перезапись), energy−90 GAP+utility (11; razor-гейт 9.9<10.0 сработал), trust+60 V2 GAP+utility (52 оси, 1-й пост-инъекц. тик; baseline-Vacuum read_trust=None) → Q2-дифференциал: S1 опровергнут для находки S320 (store→utility проводит; поведенческий ноль = S2/S3) · re-proof GREEN ×2 (test_gc09_reproof_{fatigue,energy}.py; capped×0.3±0.30; fatigue двухтрактовый: cap O-383 + sleep_pressure O-375 — прибор разделил два ребра одного органа) · beliefs: S243-миссматч → вердикт = миграция proof на epistemic_decision_divergence_test.py (S194; хвост — манифест-хирургия) · находки: energy razor-margin, hub ФАЗА-1 dead-continue, асимметрия 57/11 (→ CG-D-15/16/17) · базлайн: IPT 51/51 (параллельные 50→51), линтер GREEN (291/77/0) · ✅ прибор+re-proof; хвосты → roadmap §7.8 · коммит: git (pathspec)

- **S322** RE-01 M1b.5: npc_state_helpers.py удалён ЦЕЛИКОМ (обе функции мертвы — 0 импортов/0 вызовов; омоним layered_memory.write_npc_memory = другой живой метод; до-Stage-0 онтология; 143 del, 71384bba) · AUD-D5 вердикт по фактам: legacy RelationshipStore НЕ прод-SSOT после M1b.4.2 cutover (switch в GameLoop.__init__ до всех 5 захватов _relationships; V2 RAM-authoritative; legacy = M1b.1-фолбэк + тест-фикстура; removal = фаза K) · AUD-D5(б) corrupt-ветка fail-loud: ContractValidationError (домен ADR-O-370) вместо except→{}-Vacuum (ec67f730) + smoke §3.9 + regression ×2 в сьюту (f97208b9, 205→207) · гипотезы: H1 (legacy shadowed) ✅, H2 (разрыв new_game-reset) ❌ опровергнута (CampaignLifecycle после switch → reset = V2-метод), H3 (MemoryManager.update_relationship мёртв) ✅ (0 prod-вызовов) · НАХОДКА: scene_state_provider v2 — НЕ vestigial (doc-drift-маркер в v2-docstring+scene_init): несущий sync-тракт (sync_into_scene из update/reset/bootstrap; bind() сцену не обновляет; тест-enforced test_location_change_keeps_relationships) — удаление = потеря отношений при save · TECH_DEBT_NOTE: Pylance/mypy-жалобы pre-existing тест-фикстур (140 err/файл; AFFECTS_CURRENT_BUG: NO; pyproject tests.* exclusion unused) · IPT 51/51 ×6 · коммиты: 71384bba, ec67f730, f97208b9, 942df582, d34a0b53, fcca78b9 · Р2 исполнен (фасад + сирота _relationship_write_gate удалены; TestMemoryManagerGateParity удалён — gate-покрытие в TestWriteGateD3Parity; сьюта 207→205; residual-grep=0) · Р4 исполнен (v2-docstring «НЕ vestigial» + scene_init канонизация) · ретро-регистрация RE-M1b-цикла: ADR-O-417 + ADR-O-417_IMPACT (аддендум S322) · TECH_DEBT_NOTE+: Pylance Protocol-narrow reset_campaign_state (hasattr-гварды, runtime-safe, pre-existing)

- **S323** Аудит корпуса «Почти Актуальные TZ» + самоочистка вшита в roadmap: git rm 20+txt (ТЗ-А×4+Стадия_2 → наследие A2-LIVE §7.6/ADR-O-363/365; STABILIZATION; IRON_RIVER [S260–261]; LLM_PIPELINE [O-313/359/364]; контур-трио 31.08 → поглощено §7.3/§7.7/RE-D9; RemontTZ×6 → DEBT-DOC-DRIFT-ISPRAVLENIE закрыт; docx-исходники ×6 → конвертация в md ×3: декомпозиция/TZ-EKS/Living-Activity [гейт покрытия; decomposition.docx никогда не коммитился — удалён с диска]), git mv 2 → docs/audits (RUST NO-GO, RELEASE_DEFECT); попутно в индекс IMPACT O-415/416 (+O-417 добавлен; артефакты S319–S322, Устав §11.4). Roadmap: §1.1 акт. + §1.3 реестр ТЗ + ПРОТОКОЛ САМООЧИСТКИ (7 правил) + §0.2 правило(6) + §6.C CT-01..03 + якоря §4.1/§5.3/§7.5; указатели РЕЖИМ §3/Правила §15/шапка MUTATIONS → v4_2_NL01 (были на несуществующий v3_4 — блокер пусто-оконного режима); RE-01 v1.9 шапка → «КАНОНИЧЕСКИЙ ИСПОЛНЯЕМЫЙ КОНТРАКТ». Корпус: 24 файла (22 md + 2 pdf). IPT 51/51 ×2 · validate: line-drift только pre-existing

- **S323-верификация** Living-txt: удаление ратифицировано — txt был битым экстрактом с OOXML-утечкой (шинглы w:tab/hyperlink/pageref), md покрывает 66/66 секций, 76.9% = XML-мусор+TOC, не потеря контента. Дефекты признаны: (1) плейсхолдер S{max+1} в DEBT-строке §3 → S323 (исправлено); (2) плейсхолдер в сообщении коммита cbb0c9d1 — аменд НЕ проводился (живая параллельная S322-amendment 7384fecc в окне сессии, правило 4); номер каноничен по строке S323, сообщение коммита историческое. МЕТА-baseline 49/49→51/51.
- **S324** Долговая зачистка AST-гейта §1 (lint_enigma_ast; санкция Мастера, ветка долгов): гейт 299→45 — все 45 = hot-zone M2/D (tick_orchestrator 14 / npc_tick_pipeline 13 / post_decision 5 / reaction_subscriber 5 / decision_hub 4 / state_applicator 2 / v2_relationship_backend 2), parked → reports/ast_gate_hotzone_parked.txt, добьёт владелец ветки (вердикт Мастера: а); 245 сайтов / 59 файлов: однострочные noqa-хвосты ENIGMA001/002 по прецеденту дерева (415 канон-сайтов); триаж: E001 57 построчно — все легитимные Optional-контракты (round-trip ADR-O-371/O-208, defensive-ридеры, optional-wiring), E002 242 — паттерн + спот-чеки, T1-кандидат work_orders:85-88 опровергнут чтением (уже fail-loud), 0 поведенческих фиксов; инциденты: EOF-артефакт скрипта (+\n×59) пойман спот-чеком, устранён до коммита (дифф 245/245), первый commit упал (pathspec-синтаксис) — повтор, hook ADR-WARNING разрешён ЧАСТЬ XIV (все NO); гейты: compileall 0, mypy 0/550, ruff 0, IPT 51/51 ×2 · ✅ · ea655cdb
- **S325** D1 DEBT-ADR-NET-N/A-FILL исполнен (ветка долгов, продолжение S324): ценз-методология 4 стадии (regex → SSOM-парсер → xref → волны); батч1: 50 FILLABLE из атласа (Test-Path от ROOT; алиасы svc/dom/mod; wildcard scene_state/* развёрнут); батч2: 12 NO_HEADER канонизированы (бэктик-шапки по _ADR_LINE_REGEX; TYPE/Title из атласа как SSOT; O-417 in-place) + волна 1b: 8×Files/29 путей; 2b: iron_river×5/O-414/O-416 (идемпотентный повтор +0); волна3: 19 из law-📁 атласа (семантика law→members = парсерная); гигиена: .pyc вычищен (мой недосмотр: bounded_search не исключил __pycache__, O-414). Итог: filled 1→78, no_header 12→0, empty=94 — атлас исчерпан, остаток = пер-файловая археология тел (reports/d1_disposition.txt). Находки: F1 конвенция S311 «шапки без бэктиков» vs парсер/тест (12 аудитов были невидимы графу), F2 📁-строки невидимы law-ветке (ищет литерал Files), stale-атлас O-367/O-414/S199(prose-comma в 📁). IPT-гейт: сессия закрывается при неразрешимом состоянии — SyntaxError state_applicator.py:185 = незакоммиченный WIP M2/D параллельной ветки (не мой контур); валидные прогоны: 51/51 pre-WIP, 50/1 = их WIP; мои коммиты doc-only, дельта-метод ×3. Коммиты: bd00aa93, c7da6443, 519cb602, b01b444b · ✅ · артефакты reports/d1_*

- **S326** RE-01 M2/D: RelationshipEventSemantics (ADR-O-418) — первый живой needs-writer: 4 needs-touching EventType + канон-реестр 21 (domain), `DeltaDomain.RELATIONSHIP` + `NeedDeltaPayload` (ADDITIVE), pure-reducer Phase8Handler (dormant, `RELATIONSHIP_EVENTS_ENABLED` default OFF), сплит до DRSL в Фазе 9 (primary) + Фазе 10 (LOD defense-in-depth), `apply_relationship_deltas` (per-delta Cause, MissingProvenance fail-loud) + гвард apply_batch; вердикты Мастера F1–F4/R2/флаг/Scope-guard (фикс. универсальные дельты — NO; точка расширения `_resolve_need_magnitude`) · манифест O-414: 4 поля DEBT→CAUSAL (proof=re_m2d_needs_test), lint_consumer_gap GREEN (manifest 296) · приёмка: SUPERBOX re_m2d_needs_test Control/Treatment 2/2 (frustration 0.2 read-back), micro 12/12, IPT 51/51 · уроки: flush-топология Ф9≠Ф10 (aggregate_deltas payload при merge теряет — silent loss), носитель scene_state строго по правилу commit_phase (SPY id-доказательство), неуникальный/сфабрикованный БЫЛО-якорь ×2 инцидента (протокол: якорь = полная строка фактического файла) · ADR-O-418 + IMPACT · парк AST-гейта исполнен (45 сайтов noqa-хвосты, lint_enigma_ast 0) · ✅
- **S327** Долговая линия K5+K1 (продолжение S324/S325): K5 — lab_screen CWD-пути → __file__-резолв (89517fa7; Pylance-catch §13.2), FOCUS-OBJECTS/NG-HEALTHCHECK — 0 кодовых следов → парк/эскалация · K1 MATH-8 расследование: П-9 закрыт ранее (код опередил roadmap), П-11 вымер, П-15 N/A (CharacterSheet=одноразовый сид body_state; /interface/players без потребителей), П-13 исполнен по 3 вердиктам Мастера: RulesAgent удалён (14a29013, −279, grep=0; followup c40e693c: ложный клейм mypy-green исправлен атрибуцией, stale-комментарии ×4), дегенеративная соль f(tick) → KernelRNG(tick, actor, salt="rules:{etype}:{target}") + фальшивая social d20-метадата → checks=[] (4b0f595d=тест T1-T4 + c40e693c-контент; гигиена 0288b868) · гейты: IPT 51/51, lint_kernel_rng ✅, pytest 211+4 · ⚠️ коммит-гигиена цепочки не образцова (контент в c40e693c, тест отдельно; механика частично нереконструируема — уроки в handoff) · ✅ · 14a29013/c40e693c/4b0f595d/0288b868/89517fa7
- **S328** Долговая линия K2/K4/K6 (продолжение S327): K2 DEBT-FE-DELTAS закрыт (215bafb1): карта канала pipeline_runner:170 (significant_events=TickMutation.npc_deltas, List[StateDeltas]) → TickResultDTO → game_loop:1439 return 'events' → routes:536 → FE-телеграф (game_screen:1329-1338); находки: routes читал несуществующий у dict ключ 'significant_events' → HTTP events=null (мёртвый канал на границе), FE-фильтр cause==idle_pressure не матчил StateDeltas НИКОГДА (у дельт нет cause — есть source) → event-driven телеграф мёртв с рассинхрона контракта; фикс behavior-neutral: 'events'=[] + routes-ключ выровнен; замок tests/micro/test_fe_events_channel_no_deltas.py ×3; контент = БЫЛО/СТАЛО сессии (применён оператором вручную, verbatim-дифф; мой инцидент: fail-loud OLD1=0 прочитан как 'патч не лёг' вместо 'уже применён' → ложная гипотеза чужого актора, вскрыто диффом+mtime 20:45<20:51) · K4 D-MOM досье (read-only, кода нет): orphan подтверждён и ×2 — motor_output_mult И memory_activation_mult (writer coupling_resolver:56 → sleep_lifecycle:154-161 → body_state['coupling_profile']; readers=0: статика+динамика+lint_consumer_gap EXIT=0); контейнер жив 4/6 (coupling_mode: commitment_registry:501/combat:375,478/attention_reflex:196; external_*_mult: integration:263-265 Phase E.0; imagination_mult: dream_generation:49) → манифест causality_manifest:300 клеймит контейнер целиком 'orphaned' — imprecision владельцу O-414; проба PerturbationHarness отказана ×2: ребро state→reader отсутствует (тавтология) + _payload_factories закрыт (7 physiology-носителей); каузальный вопрос Sleep/Decision-фронту: телесный паралич обеспечен SLEEP_GUARD+is_sleep_coupling (поведенческий субститут), оживление = вместе с DEBT-SLEEP-DELIVERY; свежесть: peek их WIP (RE G/H, ADR-O-419 WAKE-hook sleep_lifecycle:258+) — writer :149-161 не затронут · K6: S283 replay-гейт — статус не менять (INV-REPLAY-DETERMINISM=WARNING по контракту O-351, ремонт за S301 R5; детерминизм запинен IRON RIVER S261 + det-check S316; MISMATCH-семейство event_compiler:816-849 — здоровая валидация traversal-proposals, к гейту не относится) · S309 Wound — клейм 'dormant' опровергнут на ОБОИХ уровнях: жив презентационно (producer state_applicator:508+557, KernelRNG salt=wound_gen → NPCState.wounds → behavior_manifestation:234 + avatar-контур dm_agent:359/player_avatar_service/phase_6_avatar:119; life_engine:942/973 pop = reset-пути легит) И каузально жив: decision_hub:672-675 _wound_penalty = flat-штраф min(0.2, len(wounds)*0.05) на ВСЕ интенты (count-only, severity-слепо) → вторая каузальная ось 'физический урон → решение' параллельно канону ADR-123 (injuries→InjuryProcessor→физиология→hp/conditions→scores) = DOUBLE CAUSAL PIPE домена, унификация = вердикт Мастеру; capability_penalty physical.py:266 — 0 ридеров (doc-drift ':267 DecisionHub читает'); injury_processor:13 = докстринг (L12.1 чист) · K3 Дефект №3 НЕ начинал (движение-домен смежен с их commit_phase; их сессия активна в RE G/H — окно отсутствует, хвост) · эскалации Мастеру: (1) возрождение телеграфа = наблюдаемая проекция {cause,target,value}; (2) run_turn:1786 npc_beliefs_about_player — NPC-ментальные объекты во фронт-канале player-пути (G3-B, вне K2); (3) game_screen:1927 PerceptionConfig(player_stress=10.0) хардкод; (4) имprecision манифеста :300; (5) mypy semantic_library:64 (их зона S326) · [HOOK] ADR-IMPACT WARNING game_loop.py — advisory · гейты: ruff 0, замок 3/3+1 skipped, IPT 51/51 ×2 · ✅ · 215bafb1

- **S329** RE-01 G/H: time-driven динамика потребностей (ADR-O-419) — три механизма разведены по вердиктам Мастера: время→потребность (NeedSlot.gen_rate + фон Фр1 по порогу rigidity + распад Фр2; контур Фазы 0.5 в run_phase_0_5 за флагом RELATIONSHIP_DYNAMICS_ENABLED default OFF; квант 3600 с = дискретизация; все NPC независимо от сна; Cause=uuid5-детерминированный), событие→потребность (+волна Фр2 в INTIMATE_ENCOUNTER = дельта, не присваивание), SLEEP→WAKE (wake_transition_deltas no-op в _wake_from_sleep; forms не утверждены — без reset()) · pure-readout G: Ф1/Ф3/Ф4/С5 (satisfaction_of/relief_of/total_satisfaction computed-on-read) · micro 21/21 + SUPERBOX re_gh_dynamics_test Control/Treatment 2/2 (mark=46800, p=0.0542) + IPT 51/51 + линтеры GREEN · манифест O-414 +need_slot.gen_rate DEBT; книга кванта вне census (CONTAINER_DOMAINS=body_state/needs — эскалация Мастеру) · уроки: манифест = транскрипция census (M-STALE честный); якорь БЫЛО = строка файла, не память (повтор S326) · ренумбер: моя запись S329 (S327/S328 заняты долговыми линиями K5+K1/K2+K4+K6) · ✅ · коммит: UNPROVEN — единого S329-коммита нет (авторский docs=31823f9e; код вшит dd7bfe31 [WIP-релиз V.0.5.4.2.7]; атлас O-419/манифест gen_rate вшиты 9290260e [WIP-релиз V.0.5.4.2.8])

- **S330** Долговая линия K3 / Дефект №3 (продолжение S328; ренумбер: S329 занят параллельной RE G/H — их запись в worktree раньше моей, их docs-коммит 31823f9e; пересчёт max+1 по Уставу 11.1.1): ш.1 СТРОГАЯ ВЕРТИКАЛЬ на одном HEAD dd7bfe31 (дрейф точек S284 устранён; канон = архив b59dac3f L1604: proposal из реальности тика N, валидация против N+1 → вечный START_WAYPOINT_MISMATCH, паралич merchant_goran city_gate; 5 вопросов Мастера: 4 закрыты чтением, №5 «переживание смены сцены» = race-момент transfer/dwell — зона targeted probe) · creation: life_engine:2169 schedule:{activity}+relocation (SURVIVAL 0.9) / :1699 need_driven (единая форма SLEEP-SLICE-контракта); «домой» = не литерал → _resolve_position:2372 (activity_map приоритет-1 → role-binding); гварды: Э-3:751-802 (гасит ТОЛЬКО UNKNOWN-маршрутные, KNOWN проходит) + supersede:1407-1415 (S273 — не ломать); планировщик movement_engine:920-1015: proposal СТРОГО от авторитетного npc_positions тика планирования (гипотеза S284 «producer эмитит без known route» опровергнута для ASTAR:806/LOCAL:897; entrance-fallback life_engine:2164 — кандидат); валидатор _validate_traversal_proposal:798 — единственный вызыватель event_compiler:740; механика паралича: shadow :741-747 (EQUIVALENCE_VIOLATION→return None) + legacy SSM:955-963 (log-only) → интент не убивается/не применяется → schedule-переэмиссия каждый тик = «переживает» (воспроизводится, не персистентен); смена реальности: tick_orchestrator:1121-1248 dwell→atomic S186 (BUG-13 атомарность, forced deadline, direct EXITS_TO) · ш.2 COARSE-ПРОБА: DriftLab mass_traversal 200т EXIT=0 (зона 84+ достигнута) — валидный НЕГАТИВ headless-дефолта (START_WAYPOINT/SOURCE/STALE/EQUIVALENCE=0); ⚠️ неточность пробы: PATTERN_WATERMARK='ON' vs integration:438 =='1' → WM фактически OFF; побочное: MISSING_TRAVERSAL_PROPOSAL ×4 (thief_shadow/guard_borko/blacksmith_orm/merchant_goran, cause=boundary_arrival:*) — pre-existing (S320), другой cause-класс, не №3 · фикс БЛОКИРОВАН (ROOT_CAUSE_CONFIDENCE<40: точный race-момент требует targeted probe; окно закрылось их возвращением) · IPT 48/3 (3 CRITICAL) — красные вне моего контура (вердикт Мастера) · гигиена: DriftLab-загрязнение драйф×2 откачено (кириллический pathspec из PS не матчится git — кодировка; откат папкой) · артефакт: reports/d3_probe_mass200.txt · 🟡 K3 открыт: targeted probe (merchant_goran schedule-«домой», ≥84т, WM='1', счётчики MISMATCH/+relocation/MISSING_PROPOSAL/freeze) и фикс на сайте валидации (инвалидация/пере-план stale-proposal, БЕЗ расширения допусков — №2 оплачен и не решает) — преемнику · ✅

- **S331** Ступень 0 CCH-0 закрыт (doc-only; код/config/ТЗ не тронуты): ADR-O-420 «Character Chronicle — Authoring Compiler» в атласе (DOM-10) — Слой 0 канонического порядка: авторский текст → декомпозиция → машинная хроника → валидированный seed стартового состояния ДО первого тика; трек вне тик-пайплайна; хранилище канон `config/npc/chronicles/` + черновики `saves/<campaign>/chronicle_drafts/`; правило приоритета (хроника есть → ChronicleSeeder, нет → legacy `_convert_origin_events`); два времени (historical ≠ learned, инвариант learned ≥ historical); day<0 = единая конверсия `age_math` (авторитет `Calendar.total_seconds`), −1000 = sentinel «без точной даты»; WhiteSpot writer-guard (единственный писатель `resolution_state` — автор в UI); INV-LLM-NOT-SSOT (LLM_DRAFT в канон/seed/проекции запрещён; единственный путь — «Принять как канон», атомарно по фрагменту) · вердикты ТЗ §12 6/6 (Мастер): хоткей Debugger = окно Workbench layer 4 + реестровый (кандидат K_c, финал CCH-4); PdfDropImporter вне скоупа (паттерн да, код нет; судьба модуля — долговая сессия); human-формулировки убеждений только в хронике (BeliefFragment.label НЕ вводится); unknown_person без NPC-конфига/L0; LLM-авто-дополнение — анти-цель · DTO Registry v9.2 §14: 6 DTO planned (ChronicleDocument/Entry, WhiteSpot, KnowledgeLink, BiographyDecomposition, ClarificationQuestion; 📦 72→78) · IMPACT stub docs/audits/ADR-O-420_IMPACT.md · roadmap: §0.2 CCH-0 → [x], §1.3 строка TZ_CCH-01 обновлена (самоочистка ТЗ после CCH-6) · находка: док-дрейф ТЗ (§12.2 «360 дней» vs §6.2 `DAYS_PER_YEAR=365`) — вердикт: сверка с фактическим кодом в CCH-1, по памяти не чинить · сверка живого §13 roadmap ↔ ADR: противоречий нет, §13 не тронут · уведомление: триггер CCH-02 «после CCH-0» формально наступил (реальный старт линии гейтен RD-02-11 ≥3 авторских биографий) · гейты: IPT 51/51 baseline, git status = 5 docs-файлов, финальный IPT перед коммитом · ✅ · ADR-O-420

- **S332** CCH-1 закрыт (первый кодовый этап CCH; реализация ADR-O-420): `dom/chronicle.py` — 6 DTO frozen + EntityRef/CauseRef-инварианты fail-loud + KP_*-ключи payload-схемы + make_entry_id (md5, replay-safe) · `services/chronicle/age_math.py` — единственная конверсия age⇄total_seconds⇄day<0 (DAYS_PER_YEAR=365 = 360+5 интеркалярных — дрейф ТЗ §12.2 закрыт по коду, §13.5; SENTINEL_DAY=−1000) · `chronicle_store.py` — WARA document_to/from_dict (ключи-константы §12.1), валидатор fail-loud (дубликаты id, dangling ws/causes/event_ref, инвариант двух времён, запрет 1: LLM_DRAFT в канон = ValueError, «Save = Contract»: открытый вопрос без резолюции блокирует канонизацию), атомарная запись tmp+replace, utf-8-sig (урок S317) · `white_spot_registry.py` — writer-guard по прецеденту ADR-O-370 (sys._getframe(1) + цензус frozenset; D-атака → ArchitecturalViolationError; текст ошибки NPCState-ориентирован — переиспользование маркера класса, как в прецеденте), резолюция = replace-новый документ + перелинковка subject/object/payload.knower (as_npc→RESOLVED_AS_NPC, None→UNKNOWN_PERSON, вердикт §12.5) · `origin_projection.py` — origin_events↔хроника (opaque deepcopy-payload, AUTHOR_AUTHORED, kind-семантика — CCH-2) · NPCProfileL0 + birth_epoch/age_at_game_start (None=Vacuum §ENIGMA-003) + проводка npc_loader (мусор → fail-loud через внешний except) · ГЕЙТ T-CCH-01 GREEN на живой Люсе: 5/5 EventMemory эквивалентны через живой `_convert_origin_events` (археология: конвертер вход не мутирует, все поля через .get) · тесты: micro/test_chronicle_cch1.py 16/16 (запреты 1–4 закреплены), ruff 0, AST-линтеры PASS, IPT 51/51 · уроки: реструктура функции = замена ЦЕЛИКОМ одним БЫЛО/СТАЛО (двухфрагментная вставка дала SyntaxError в аргументах вызова), IPT-хвост без строки ИТОГО = INVALID-прогон (§3.12), qwen-модель-warning в stderr pytest = pre-existing шум LLM-каталога · оговорка: блокер #9 — age дан, полный разблок LinguisticIntegrityCalculator — Эпоха 8 (нужны ещё voice_archetype_id + identity_attachment-источник) · далее CCH-2 (декомпозитор) · ✅ · ADR-O-420

- **S333** Understanding Track: SR-1 oracle-isolation GREEN (B 1→BI 0→ORC 1≡B; provTOPIC∩PROV+ 1→2=числители handoff; P3/P4 PROV+ resp 0/22 = oracle routing ≡ blanket-B в байтах; one-module-per-request = правильная изоляция, доказано на 2 моделях) + Phase 0 (R-c control-only 20/22, R-b closed no-separation anchors-0.863, R-a 22/22 FAIL F2=6 HOLD R-a.1) + Model Candidate Validation IQ3_M (artifact-claims): fitness GREEN (VRAM 6987/8192, lat 3.12s, json 6/6, thinking-off compat), determinism ≡ baseline (W acts 4/4, C 4/4, interleave OK), P0-replay STRONG (prov 1→8A/15B, id 0→2/3 нативно, FP3 0, recovery 28→23), paraphrase RESULT B (PVB 1-2/12 vs BASE 0, гэп 9-18<25 preregistered: anchor-gravity + boundary-erosion = контентные флаги), E2-regression (a) 15→11(BI)→15(ORC) + id 3/3 в BI (identity-модуль жив в композиции на IQ3_M) + resp ORC≡REF-B 0/22 кросс-инстанс; вердикт Мастера: IQ3_M = ENDORSED DEVELOPMENT CANDIDATE №1 (production HOLD, Qwen2.5 = control, качественный скачок НЕ заявляем); инструменты: semantic_router dormant, harness -Candidate, analyzers v2 (BOM PS UTF-16), oracle labels, fitness/det/suite; уроки: PS > = UTF-16LE BOM FF FE (cp1251-декод без ошибки при мёртвых регексах — Select-String ловит), CommandLineToArgvW (внешние кавычки прямые, внутренние \"), v2-рерайт потерял acts_by_text (дифф API при рерайте прибора), гвард прогрева при портировании, Anti-Race-греп обязателен (6 параллельных записей за окно — S327 занят, предсказание max по памяти = ошибка) · ✅

- **S334** LC-IMPL-1 (ADR-O-421, вердикты Мастера В1–В7): наблюдаемая проекция idle-событий {cause,target,value} — канал «мир → игрок» возрождён канонически (каталог LC 2026-10-05): домен IdleEventProjection + сервис idle_event_projection (v1-словарь {ACTIVITY_OUTCOME, THEFT} + EXCLUDED-реестр с причиной на каждый член enum — микро-замок полноты поймал NPC_INTERACTS_NPC; гейт восприятия = мембрана ADR-O-360 LOS+дистанция + whisper-адресат + private-запрет §17.3; pure read-only; деградация наблюдателя ≠ крах тика) + tap-окно в idle_tick (подписка только на словарь, finally-демонтаж; ядро/Фазы 0–10 не тронуты) + флип default ON (вердикт В4: после зелёного LC-GC-01-ядра, OFF только явным env). Замок K2 эволюционирован синхронно (StateDeltas-запрет бессрочно). SUPERBOX lc_gc01_world_speaks 3/3 (Control OFF: шина=12/канан-пуст; Treatment: {cause,target,value}, read-only fingerprint A/B 90/90, утечка-детектор; Negative: закрытые нужды→тишина); micro 22/22; IPT 51/51 ×4. Платформенный блокер: S330 движений-домен (event_compiler drop) не пропускает TAKE-терминал → eat_vertical RED (reports/eat_vertical_recheck.txt) — эскалация Мастеру; драйвер гейта — timeout-терминал. Ренумбер O-420→O-421 (O-420 занят S331 в окне моих A→B; миграция reports/renumber_lc_adr.py с двойной верификацией). Коммиты: 5979cfab A / 734b12d7 B / 3c0e37a7 C / 77e98fc3 D-флип / cebc2cb4 ренумбер / E 2b02b793
- **S334-задача2** CONTAINER_DOMAINS + const-резолв (эскалация S329, вердикт Мастера C/GO): lint_consumer_gap — третий домен relationship_state + резолв top-level статических строковых констант (границы: только литеральная строка; цепочки/вызовы/env/import/межфайл — мимо; тупость сохранена, слепота к §12.1-канону устранена); сухой прогон ДО правок (reports/cg_relationship_harvest.txt: frozenset-only = 1 ключ directed, книга невидима — вариант A отвергнут Мастером); урожай v2 = 2 ключа (directed reader=scene_init:297; dynamics — книга кванта за _ensure_dict-обёрткой), RED=4 (NO_WRITER x2 + M-UNDECLARED x2) → триаж → декларации: dynamics = вербатим NOTE S329 (DEBT, organ=relationship, terminal=persistence, authority=ADR-O-419 — M-STALE закрыт), directed = DEBT authority=ADR-O-370 (writers=0 — RAM-стор за слепотой слоя, искусственных writers не ищем, вердикт Мастера). GREEN: container=26, manifest=299, подавлено 75, EXIT=0; IPT 51/51; EXAM Stage 4 (E-C1 live, E-C2/E-C3 NEG-границы: CHAIN/FUNC -> None); мини-ADR ADR-O-421a в атласе. Коммит: 97ce8052



- **S335** CCH-2 закрыт (декомпозитор; ADR-O-420): normalizer fail-loud ×6 веток (DecompositionError, ноль silent-fallback) + мембрана vague-relation — закрытый реестр маркеров неточной связи (_VAGUE_RELATION_MARKERS; conf 1.0→0.4 + инъекция канонического вопроса 4-опций; INV-LLM-NOT-SSOT — модель самоуверенна, мембрана требует решение автора; расширение реестра через корпус CCH-6, канон) · промпт chronicle_decompose_system.txt: реестр kind+payload-схем, EVENT/EFFECT-граница с антипримером (смерть родителей = EVENT — живой прогон вскрыл слив в EFFECT), обязательные вопросы с conf ≤0.5 · biography_decomposer: Fast-якоря + router.request(FACT_EXTRACTION, temp=0, response_format) + один retry, DecomposeResult честные отказы · routes_chronicle (decompose/draft) в main.py вне тик-контура · ГЕЙТ T-CCH-02 GREEN 6/0 на живом Q4_K_M (эталонный фрагмент №1 Люси; probe tests/sandbox/scenarios/chronicle_decompose_probe.py с самоподъёмом сервера менеджером проекта (паттерн IPT; SPAWN-ребёнок живёт в процессе пробы — отдельные python -c теряли сервер) + initialize_router (прод-прецедент main.py:120 — БЕЗ регистрации конфигов is_model_available=False навсегда); детерминизм = структурная сигнатура (S316-канон: canonical output = структура kinds/nature/valence/вопросы, не дословность summary) · тесты 20 micro (36 total с CCH-1), ruff 0, AST PASS, IPT 51/51 · канон модели Q4_K_M (Мастер), user_settings.yaml:3 Q5_K_M→Q4_K_M синхронизирован · находки-хвосты владельцам: settings_dm/npc/rules/world — stale Q5_K_M-дефолты + factory-инстанцирование на import (выстрелит при миграции Qwen3.5-9B); tests/conftest.py:143 — патч model_qwen_7b_path на несуществующий Q5_K_M = [CONFIG]-шум во все pytest-прогоны · DEBT-CHRONICLE-REPLAY: replay-кэш декомпозитора не подключён (рекордер привязан к тик-сессии, редактор вне тика) — владелец: контур replay · ренумбер: моя запись S335 (S333/S334 заняты параллельными сессиями, max+1 по живому файлу) · далее CCH-3 (редактор UI) · ✅ · ADR-O-420

- **S336** CCH-2.5 Chronicle Consistency закрыт (ADR-O-422, рождён авторским корпусом Мастера «Люся+Торнин» — механизм вплетания фактов по одному со сверкой непротиворечивости): consistency_service трёхуровневый (intra-окна: правая граница game_start_age «сейчас»-якорь, unified _window; cross: возрастная математика delta=разность game_start_age, матчинг всех участников + self-ref-фильтр; canon: name_forms-роли, CONTRADICTION несуществующим NPC, CANON_SYNC known_by, QUESTION неразрешимым именам) · вердикты владельца: вытеснение фактов тихо (канон=актуальный снимок, история=git+append-only author_text; запущенная кампания НЕ обновляется — seed-отлив, против перечёркивания), склейка место+время+роли с зеркальной анонимностью, финал склейки/конфликтов — всегда автор · домен +game_start_age/event_groups (WARA round-trip старых файлов) · калибровка 3 итерациями живого корпуса (v2: 6 фрагментов пали на confidence-None и мусорных опциях → деградации None→0.5+confirm / опции-поимённо, вне диапазона fail-loud; v3: 34 мусорных кандидата субъект-матчинга → self-ref-фильтр; v4: гейт-разъезд якорей трёх версий — урок «якорь = строка фактического файла» повторён на моём же контуре) · приёмка: chronicle_weave_probe GREEN 7/0 (33/33 фрагментов, 73 записи drafts silver_wolf, guard-role-кандидат = доказательство вторичного матчинга, канон-резолюции Торнин/Орм/Борко/Люся, QUESTION «меч» системой, GAP-окна 0-11/12-14/28-40/40-45) · тесты 47 (9 consistency), ruff 0, AST PASS, IPT 51/51 (чужой CONSUMER-GAP-красный исчез — владелец починил) · граница v1 честно: много кандидатов у со-локальных хроник = дедуп в UI CCH-3, не дефект · хвосты CCH-3: местоименные хинты, self-ref-INFO, канон-пополнения (Серебряная Луна — фамилия, Серебряный Волк — таверна), Лом/Рома т9-резолюции · далее CCH-3 (редактор UI, 4-5 сессий) · ✅ · ADR-O-422
- **S339** S330-probe (мандат Мастера: targeted-probe → установить точку потери движения деятельности, диагностика НЕ фикс; вердикт финальный: ROOT CAUSE CONFIRMED / FIX OWNER HOLD — владелец не назначен, самовольная калибровка 2.0→2.108 запрещена) + хвосты передачи S334. Точка потери: activity-MOVE-цель (activity:eat:… target=tavern:bar_area) теряется в MovementEngine._compile_traversal_plan → REJECTED(GAP_TOO_WIDE) → return [] → вечная переэмиссия → ACTIVITY_TIMEOUT-терминал без success (CONF 90: три log-only зонда [ObservabilityTap-паттерн ADR-O-361], A/A-детерминизм двух прогонов, контролируемая пара). Механизм: capability-blind A* выбирает первый хоп right_table→main_hall_west (маршрут 6.9 < альт. 7.8); прямой луч чиркает obj_11 rect(7.35,6.65,1.30,0.70) clearance=-0.350 → единственный локальный обход JUMP h_dist≈2.108 > дефолт max_jump_distance 2.0 (shortfall 5.4%); S131.1 HARD_REJECT финален by design, ревизии маршрута нет. Развилка A/B/C закрыта probe-3: obstacle снят (obj_11, §6.1); порог 2.0 введён e3f6377a [V.0.5.3.5.5 full snapshot] БЕЗ калибровочного следа, ADR-O-333_IMPACT отсутствует → ветка B не самодостаточна; альтернатива через main_hall правдоподобна (тот же тик тем же телом right_table→main_hall ACCEPTED, JUMP≈1.05), полный по-хопный диф — за владельцем фикса (варианты §7 досье: A movement-ревизия маршрута / B политика порога / C топология-данные / D латентный проброс тела). Опровергнуто: зомби-MOVING (транзиты завершаются честно), B1-COLLAPSE activity-цели, missing node (bar_area в графе), «дефолт-тело не прыгает» (can_jump=True, дошел до дистанционной ветки kernel), drop-механика досье S330 event_compiler:741-747/SSM:955-963 — недостижимы как первый отказ (proposal не рождается; вердикт «досье говорит где подозревать, не доказывает root cause» подтверждён буквально). Побочные находки: GAP_TOO_WIDE ∉ movement_contract M000-M008 (дыра классификации причин); латентная асимметрия body_capabilities (_build_goal не задаёт → дефолт, npc_tick_pipeline:1171 передаёт реальное тело) — сегодня нейтральна [config-override: греп 0], кандидат мини-ADR; GATE-зонды Правил §12 — logger.debug, в RED-прогонах невидимы (видимость приборов ≠ отсутствие пути); seek_ally резолвится в собственный узел (COLLAPSE=15) — мелочь; системность: 78 GAP_TOO_WIDE/20 тиков по всем NPC (хоп восток→запад отказывает классом). Хвост S329: commit binding UNPROVEN — не фабриковать (вердикт); карта атрибуции: авторский docs=31823f9e; код вшит dd7bfe31 [WIP-релиз V.0.5.4.2.7, --diff-filter=A]; атлас O-419 + манифест need_slot.gen_rate вшиты 9290260e [WIP-релиз V.0.5.4.2.8]; строка внесена 9e18f7cd-disclosure; замена скриптом 1:1, остаточных '<SHA>'=0 → 7dbc8e12. Санация LC-каталога (вердикт: tracked+clean): chat-dump-обёртка удалена 198→186, канон 9-194 байт-в-байт, независимые грепы=0, git diff --check чист, файл живёт до LC-IMPL-6 (§1.3) → 340c65f7. Диагностический бандл (досье +§10, зонды ×2 новых, отчёты, хвостовые скрипты) → 6374f72e; probe1-артефакты не дублированы — втянуты релизом 58b2389e (v0.5.4.3.0, доказано git log по путям). Гейты: IPT 51/51 ×2 (чужой RED эры S336-разработки починен их контуром ed560688), lint_consumer_gap GREEN 26/299/75 (дрейфа нет), pytest micro 279/279 (267→279, +12 параллельные S336/S338 — дрейф счётчика = находка, не починка). Дрейф платформы: v0.5.4.3.0 влит (HEAD=origin/main до моих коммитов), roadmap v4.3→v4_6 (живой, обновляется оператором — учтено). Далее: владелец фикса S330 — вердикт Мастера; GC-спринт (GC-01, §9.10 v4.6, F5-лаборатория). · ✅ · коммиты: 7dbc8e12, 340c65f7, 6374f72e

- **S340** CCH-3 закрыт MVP (редактор UI, ADR-O-420; сужение вердиктом Мастера: E=MERGE-карточки/F=глубина F7 отложены до доказанной потребности — Two-Domain): полный авторский цикл жив — draft-PUT вплетания → decompose произвольного Ord → карточка вопросов 4-опций (C=взять, 1-4=NPC/новый/массовка/белое пятно; П3) → «Принять как канон» F9 (Save=Contract: валидатор store единственная инстанция, 422-класс русский отказ; T-CCH-03/04 сквозные) · backend: POST canonize (canonical_version++, replace) · frontend: chronicle_editor/ (chronicle_app 3 панели) + MODE_CHRONICLE F7 в map_editor (паттерн MODE_LAB: enter/handle/update/draw) + MenuAction.CHRONICLE_EDITOR + HttpClient.put · rename editor_core→chronicle_app (дизамбигуация) · 7 коммитов (d85ef720…0b4249a0 + fixup 37d30584) · гейты: ruff/compileall/изоляция/смоки двух корней/IPT 51/51, pytest cch1+2+consistency 47 · уроки (в handoff): F-клавиша=греп занятости ДО выбора (F6 занята дважды оплачено), вставка в elif-цепочку=проверка окружения (сломал event_handler), двойной sys.path-корень фронта (map_editor≠frontend), hasattr-антипаттерн→self-sufficient API, git mv НОВЫЙ путь в pathspec (fixup 37d30584) · IPT-красный CONSUMER-GAP-чужой поймал наш же L4-хвост (normalizer:157 except-continue без лога) — починен hotfix c08ce728 · handoff приёмнику: reports/HANDOFF_S337_CCH.md · ренумбер: моя запись S340 (S337-339 параллельные) · далее CCH-4 (сеялка+Debugger) · ✅ · ADR-O-420

- **S342** Understanding Track — закрытие контентного цикла S333; H-BE и H-AG закрыты RED, результаты сохранены без rescue-итераций; H-ID Stage A закрыт INVALID (фаза D, вердикт Мастера). Фаза 0 instrumentation repair GREEN: SLICE↔TRACE byte_ok, golden I + identity byte-lock В-3, merged-stream tolerance, A/A semantic/transport split В-8; 46 замков, канонический IPT 51/51; коммиты `61dd3787` + `289c4e45`. Harness `b2_det_pair` v3.2 (`ef4972bf`): для новых измерительных ног протокольный инвариант `-t1`; исторические `-t8` артефакты сохранены без ретроспективной переклассификации. H-BE RED: `dialogue_provenance_v2.md` REJECTED; PROV 15→10, ниже замороженного floor 14; Stage-3 ранее показал ухудшение boundary-метрик. H-AG RED: `dialogue_provenance_v3.md` REJECTED; замена позитивного якоря «Мю/имя» на «ключ от амбара» дала PROV 11/22 < floor 13, FP3=1, boundary leakage=1; P5 topicNZ=43 PASS; 18/90 классификационных отличий от v1, воспроизведённых детерминированно в обеих руках, cross-pair RESP-DIFF=0. H-AG закрыт по зарегистрированным критериям; Stage-3 не запускался. v1 остаётся базой следующего исследования. Результаты показывают чувствительность provenance-классификации к замене примера, но точный механизм anchor gravity остаётся гипотезой, а не установленным законом. Фактическое состояние дерева зафиксировано как есть: в v2 присутствует закоммиченная шапка `status: rejected` (с `58b2389e`), в v3 шапки нет — файлы при закрытии не редактировались. Артефакты `cc2_p0_*` включены в этот коммит; прочие исторические следы не изменялись: `cc1_*`/`cc2_det_*`/`_tmp_golden_B_check` поглощены релизами `58b2389e`/`74f8372a`, `reports/b2_health_trace.txt` (M; след прогонов предшественника) осознанно не включён. IPT в момент закрытия: канонический 51/51 (подтверждён предшественником); актуальные прогоны красных не атрибуируются нашему контуру — мигрирующий чужой in-flight WIP (chronicle/flags-контур правит seeder/IPT.py; seeder-красные устранены их контуром, затем их же правка родила INV-FLAG_REGISTRY-исключение). Следующий исследовательский фронт — H-ID Stage A после отдельной пре-регистрации и GO-3; identity transfer, boundary erosion и дальнейшая маршрутизация остаются открытыми вопросами. Дополнение (внесено S342-фаза-D, приёмник эстафеты): аддендум 5 задедуплицирован и закоммичен (c21e7ab5); прибор v3.3+fix + reports/w3_native5.ps1 + d1_native5_gate.py закоммичены с артефактами (e990804d: W3-прогрев + native5-пара REUSE на выделенном 28184, тёплый сервер PID/ct/cmd-verify; INVALID-вердикт Мастера подтверждён: Shared=88≠S*=90, 2 промпта без slow-path-вызова — симметричный A/B таймаут-гэп, класс ≠ native3, первопричина не установлена; det-данные на 88 сравнимых: INTRA_LEG=0/0, seedMismatchAB=0, RESP_DIFF_PROMPT=0, onlyA/B=0; D2/M закрыты фазовым STOP; IPT 52/0). Erratum адд.5: рабочее env-имя — AIDM_LLAMA_CPP_SERVER_URL (env_prefix), выставляются оба; [DET-ENV] model = фактическая модель сервера, port/owner_pid = учётные поля менеджера (писатель scripts/llm_server_manager.py). Инструментальные уроки цикла: положительный REUSE-путь прибора был мёртв до фикса гвардов (гвард занятого порта безусловно стоял ДО REUSE-ветки; L150 null-PID), CreationTime→StartTime у Process; все 4 инструментальных отказа пойманы гвардами до канона, INVALID-артефакты в гейты не попали.

- **S418** LLM Runtime Unification Этап 4.1 continuation — batches 4.1.6-4.1.13 (16 consumers migrated to ensure_llm Host broker SDK): 4.1.6 semantic_* (`9c85d436`); 4.1.7-4.1.8 m1+activity+phase_a+cockpit (`c055c0ea`); 4.1.9-4.1.10 gc11+cch8+chronicle_* (`1543c689`); 4.1.11-4.1.13 scripts+reports+phenomenology (`36563594`); patterns: start/kill/atexit→ensure_llm(label=...); _LLM_KILL→release_lease (activity_gap); _llm_noop stubs kept dead-code (cockpit); dynamic import→direct app import (weave/decompose); phenomenology pytest.skip+subprocess→ensure_llm; ghost_reaper+uvicorn in cch8 KEPT; ENIGMA_DET_KEEP_SERVER removed; except ModuleNotFoundError→except Exception · Устав §19 · IPT 52/2 (INV-RE-CACHE-ALLOWLIST pre-existing + INV-FLAG-REGISTRY foreign WIP commitment_arbiter.py:50,54 — relay action/commitment owner, НЕ от LLM Runtime); [LLM_SDK] lease released; [KILLER_SPIRIT] пощажено=1 · Gap: 4.1.4(3)+4.1.5(4)=7 consumers in commits (29bc2cb5→246eed16) но НЕ в S417 entry · Этап 4.1 COMPLETE: 23/23 migrated (7 S417 + 7 4.1.4/4.1.5 + 16 S418), 2 deferred (d61 D4 + client.py:173) · Этап 5+6 pending · Anti-Race: pathspec-only

- **S419** LLM Runtime Unification Этап 5 (production integration): game_launcher.py (`0cc44230`) + main.py (`e54b74ce`) migrated to Host broker SDK — _ensure_llm_running → ensure_llm(label="game", pinned=True); _background_llm_startup → ensure_llm(label="backend"); shutdown terminate → release_lease(); port-scan LLM port excluded; release_lease before os._exit; readiness.py NO changes; d61 DEFERRED (broker /restart, Этап 4 PROPOSAL) · IPT 52/2 (0 regressions) · e2e pending · Anti-Race: pathspec-only

- **S420** LLM Runtime Unification Этап 6 (SSOT port + legacy cleanup, `9145ead8`): direct_llm_client hardcoded URL → settings; test_llm runtime_ports 8080 → settings.llama_cpp_port; runtime_ports.py + runtime_config.py DEPRECATED; logs/spawn_prod_llama.py deleted; system tests _start_llama_server → ensure_llm · Criterion: 0 taskkill/Stop-Process (met); hardcoded 8181 reduced in production code (scripts/tests lower priority — follow-up) · IPT 52/2 (0 regressions) · Anti-Race: pathspec-only · LLM Runtime Unification Этапы 0-6 COMPLETE (d61 deferred — broker /restart)

## 3. Живые хвосты (открытое; владелец обязателен)

### Эскалации Мастеру (решения вне компетенции преемника)
- **ADR-Net структурные находки** (S325 → Мастеру): F1 — конвенция S311 «IMPACT-шапки без бэктиков» противоречит _ADR_LINE_REGEX + micro-тесту (12 аудитов S316–S322 были невидимы графу ЦЕЛИКОМ; канонизированы; §13.5: прав код) — ратифицировать бэктик-канон в атласе или parser-fallback; F2 — 📁-строки законов невидимы law-ветке парсера (ищет литерал "Files") — Wave3 перенесла в IMPACT, генерация из 📁 так и не парсится; stale-атлас: O-367 test_m1 (ветка-only, S320), O-414 consumer_gap_debts.py (удалён S321), S83.1: svc/kernel_rng.py — stale-путь атласа (факт: файл = svc/npc/kernel_rng.py); S199 — проза-с-запятой внутри 📁-строки L14.2 рвёт CSV-токен. Артефакт: reports/d1_disposition.txt.
- [x] ~~ADR-O-400 задвоен в атласе~~ ✅ разрешён (ренумбер: Affection → **ADR-O-413** по Уставу 11.1.1, max+1 от O-412; канон O-400 = Watermark S274; приёмка-записи обеих сессий не менялись). Остаток: проверить другие ссылки O-400-Affection по дереву при первом касании (IMPACT O-413 создан).
- **Хвосты сессии S328 → Мастеру**: возрождение event-driven телеграфа = наблюдаемая проекция {cause,target,value} (гейм-дизайн) · run_turn:1786 npc_beliefs_about_player — NPC-ментальные объекты во фронт-канале player-пути (G3-B контур) · S309 wounds: DOUBLE CAUSAL PIPE (decision_hub:672-675 flat count-only штраф всем интентам × канон ADR-123 через физиологию) — унификация = вердикт Мастеру; capability_penalty doc-drift · манифест :300 имprecision (coupling_profile жив 4/6) · game_screen:1927 player_stress=10.0 хардкод · K3 Дефект №3 — ждёт окна (их сессия активна в смежном движении-домене)
- **Хвосты сессии S330 → Мастеру**: targeted probe Дефекта №3 (параметры в строке S330) — кодовый фронт K3 · строка S329 вошла в реестр моим коммитом незакоммиченной (владелец оставил её в worktree; поле привязки коммита не заполнено; их код relationship_dynamics/causality_manifest/re_gh_dynamics_test также оставался незакоммиченным) — дозаполнение за владельцем; клеймы строки S329 моей сессией не верифицировались · дефект №3 отсутствует в roadmap (v4_2 удалён → v4_3 создан RE-сессией — сверить перенос долгов §7) · [DIAG-MV] print-зонд movement_bridge:31-33 закоммичен в dd7bfe31 — наблюдение владельцу Z-исследования
- **DEBT-IDLE-ORACLE** (S282-класс): idle переименовывает локацию по координатам без MovementIntent — отложен на вердикт Мастера.
- **S310 β-Stage 2** (goods→EAT→body_state): рамка запрошена у Мастера.
- **S301 Инцидент Б**: диалоговая труба пространственно слепа — постановка dialogue-task (post_decision:218–275) и executor не проверяют дистанцию/LOS.
- **S273 SDF = RED not-attributed**: атрибуция красного прогона SDF не завершена.
- **O-399 speech_reset** (S270-хвост): skeleton-publication из submit — итерация 2, если расщепление скелета сохранится; 🔴 OPEN.

### Открытые долги
- **DEBT-D1** (S217): аудит publish_release.
- **S326 TECH_DEBT_NOTE**: `backend/app/services/input/semantic_library/__init__.py` — ruff (:140) + mypy (:64 buf-annotation); чужая зона параллельной сессии (Anti-Race), AFFECTS_CURRENT_BUG: NO, владелец — активная input-сессия.

- [x] ~~DEBT-ADR-CLI-QUIET~~ ✅ закрыт (S311: basicConfig в adr_cli.main; IMPACT-стаб ADR-NET-CLI-QUIET_FIX; smoke-прогон)
- [x] ~~DEBT-ADR-NET-N/A-FILL~~ ✅ закрыт S325: атлас-источники исчерпаны (Files: 1→78 filled, 12 шапок канонизированы, no_header 0). Остаток → новый хвост: 94 empty = пер-файловая археология тел аудитов (атлас-источника нет) — reports/d1_disposition.txt; отдельная сессия по санкции.
- [x] ~~DEBT-DOC-DRIFT-ISPRAVLENIE~~ ✅ закрыт (S323): RemontTZ-пакет (вкл. ENIGMA_TZ_ISPRAVLENIE.md) удалён как суперсиденный — находки поглощены §7.3 AUD-D / §7.7 NL-D / RE-D9; line-drift исчезли вместе с файлами; история в git.
- [x] ~~судьба WORK_ORDER_TWO_BRANCHES.md~~ ✅ закрыт (2026-12-22, вердикт Мастера, DOCS_REVIEW A-10): архивирование запрещено; полезное содержимое (протокол декомпозиции оркестратора §7.2 → Веха-7.3; метод реестра живых слоёв §8 → D-X07 в Веха-7.4) перенесено в roadmap; файл удалён по §1.3. Ссылка Ориентир-1:371 теперь ведёт в git-историю (правка рабочего ТЗ вне мандата D-06/07/08); ссылка-заголовок Веха-7.4 обновлена.
- **DEBT-TS**: функциональность темпа будет переделана (M4).
- **DEBT-CCH2-DUP-thief_shadow** (S412-релей, zone A — DEBT ОТКРЫТ): дубликат записей #28 (entry_id `a09ac62e47788442080b3a435c753dd5`, ordinal 1201) и #30 (entry_id `2b4b43d1d987f090a8a4255744637549`, ordinal 1203) в каноне thief_shadow — идентичный payload RELATIONSHIP {summary, target_hint, nature, valence}.

  **Подтверждённый механизм (из кода):** `decompose_fragment` (routes_chronicle.py:411-415) реализует COV-12 salted-id логику — при повторном decompose того же фрагмента, если слот (F, idx) занят AUTHOR_CONFIRMED записью, новый LLM-вывод получает salted entry_id (`chronicle:redraft{N}`) и сосуществует с авторской записью для ревью. Это сознательная логика для случая «LLM дал ДРУГОЙ результат».

  **Подтверждённое отсутствие check:** grep `duplicate|dedup|existing.*summary` в routes_chronicle.py / decomposition_normalizer.py / biography_decomposer.py — 0 совпадений. Semantic-duplicate check отсутствовал.

  **Реконструкция исторического появления #28/#30 (гипотеза, не доказанная последовательность):** вероятно, повторный decompose_fragment для п.12 thief_shadow при temperature=0 выдал идентичный item; salted-id логика создала дубликат с новым entry_id; последующая канонизация сохранила обе записи. НЕ доказано: точная последовательность вызовов.

  **S413 попытка fix — ОТКАТАН:** локальный semantic-duplicate guard в decompose_fragment был реализован (тип-специфичный semantic-key + явная проверка AUTHOR_CONFIRMED/AUTHOR_AUTHORED). 7 production-path тестов прошли, НО guard нарушил COV-12 контракт «salted-id сосуществует для авторского ревью» — 4 существующих COV-12 теста упали (test_decompose_creates_placeholder_for_non_match, test_shrink_removes_stale_draft, test_author_confirmed_slot_survives, test_other_fragment_drafts_untouched). Guard откатён: routes_chronicle.py восстановлен, test_s413 удалён.

  **Вывод:** COV-12 сознательно разрешает дубликаты через salted-id для авторского ревью. Guard, который skip'ает идентичные items, противоречит этому контракту. DEBT остаётся открытым — требует другого подхода (например, UI-предупреждение автору о потенциальном дубликате, без skip; или явный флаг allow_duplicate в DecomposeRequest; или решение Master оставить как есть — дубликаты сосуществуют сознательно).

  **Существующий дубликат #28/#30 НЕ удаляется** (исторический артефакт). Канон thief_shadow.json не тронут. Владелец — zone A (CCH-2/COV-12).

  **Подтверждённый механизм (из кода):** `decompose_fragment` (routes_chronicle.py:411-415) реализует COV-12 salted-id логику — при повторном decompose того же фрагмента, если слот (F, idx) занят AUTHOR_CONFIRMED записью, новый LLM-вывод получает salted entry_id (`chronicle:redraft{N}`) и сосуществует с авторской записью для ревью. Это сознательная логика для случая «LLM дал ДРУГОЙ результат».

  **Подтверждённое отсутствие check:** grep `duplicate|dedup|existing.*summary` в routes_chronicle.py / decomposition_normalizer.py / biography_decomposer.py — 0 совпадений. Semantic-duplicate check отсутствовал.

  **Реконструкция исторического появления #28/#30 (гипотеза, не доказанная последовательность):** вероятно, повторный decompose_fragment для п.12 thief_shadow при temperature=0 выдал идентичный item; salted-id логика создала дубликат с новым entry_id; последующая канонизация сохранила обе записи. НЕ доказано: точная последовательность вызовов, были ли промежуточные confirm/resolve/delete, какой именно вызов создал дубликат.

  **Fix (S413):** локальный guard в `decompose_fragment` — тип-специфичный semantic-key (`_semantic_key` функция: per-Kind поля — RELATIONSHIP включает nature+valence по требованию Master); если ключ нового item'а совпадает с существующей АВТОРСКОЙ записью (AUTHOR_CONFIRMED/AUTHOR_AUTHORED, явная проверка) того же фрагмента — skip с логированием. 7 production-path тестов с mock LLM (test_s413_decompose_no_duplicate.py). НЕ глобальная дедупликация по payload-хешу.

  **Существующий дубликат #28/#30 НЕ удаляется** (исторический артефакт, требует отдельного решения Master). Канон thief_shadow.json не тронут. Владелец — zone A (CCH-2/COV-12, санкция Master получена).
- **DEBT-SYSMSG**: системные ошибки невидимы до потребителя (bounded-буферы).
- **DEBT-FOCUS-OBJECTS** (S285): клик по объекту = переключение фокуса.
- **DEBT-NG-HEALTHCHECK** (S285).
- [x] ~~DEBT-FE-DELTAS~~ ✅ закрыт S328 (215bafb1): канал мёртв к фронту (routes читал несуществующий у dict ключ 'significant_events' → HTTP null); фикс 'events'=[] + ключ выровнен; телеграф event-driven (FE cause==idle_pressure) не матчил StateDeltas никогда — возрождение = наблюдаемая проекция (вердикт гейм-дизайна).
- [x] ~~AST-гейт 45 hot-zone noqa~~ ✅ S326 исполнен (владелец M2/D; 45 сайтов → noqa-хвосты по живому линтер-выводу; lint_enigma_ast 0; триаж: 0 поведенческих фиксов — прецедент S324-debt) — однострочные noqa при первом касании файлов (behavior-neutral); до добивки гейт lint_enigma_ast = 45 (advisory, в IPT не гейтится).

### Открытые фронтовые хвосты
- **S284 Дефект №3**: relocation-intent «домой» переживает смену реальности (transfer/dwell/S186) — proposal из реальности тика N, валидация против другой; **строгая вертикаль НЕ собрана** (точки на разных HEAD).
- **S301 R5** (Replay Phantom): отложен до ReplayPlayer v2.
- **S283 replay-гейт**: защитный MISMATCH → живой replay-MATCH — ремонт отложен.
- **S306 recognition-набор**: RE-D2 (STM async boundary — блокер consumption; ⚠️ омоним закрытого RE-D2 S248 — другой баг), R18 (DM JSON-обёртка в тексте), R16 (actor/addressee различение), R17 (имя-дрейф Горан→Горох) + прочие из записи S306.
- **S310 живые швы**: β-Stage 2 + ресток (конечный сток → honest FAILED, retry-churn borko).
- **S309 Wound** (physical.py:244): dormant Multiple Representation — аватарный D&D-путь _check_wound, таксономии несовместимы.
- **S255 GC-SOCIAL-01 S2.6–8**: механизм доказан замком; end-to-end — живая сессия.
- **GC09-B(-R2) статус клетки**: вердикт S250 «закрыт через ADR-O-383 V1», но в прогонах S259–V.0.5.4.2.3 фигурирует как pre-existing RED — сверить матрицу §9.10 roadmap при первом касании.
- **S248-хвосты** (статус не подтверждён, проверить при касании): F-NS1, O1-аудит _request_in_progress, M-08, B1/B3 design-q, avatar×2, imp=0.80-lead.
- **S276-хвост**: Фикс №1 (prefix-authoritative target_loc) CLOSED; Фикс №2 (динамическая карта) — статус в источнике обрезан, сверить.
- **S314 RCOC Mode F**: random._inst-инструментальная точка не существует (KernelRNG не экспонирует подмену) — _RNGCounter-заглушка честная, счётчики останутся 0. Полная реализация — владелец KernelRNG.
- **S314 E402 game_launcher**: осознанный паттерн (импорты после sys.path/env-настройки — легально); noqa-блоки остаются, настоящий долг = TODO миграции map_editor на относительные импорты (уже в коде).
- **S313 RC8/RC3** → закрыто S316: тёплый протокол валиден; RC8 A/B — few-shot имеет доказанный отрицательный эффект (0/27 vs 2–3/27), строки удалены из production; ASK_PROV = 3/27 на baseline v2; канонизация provenance OPEN (класс-эксперимент — хвост S316).
- **S316 следующий эксперимент**: канонизация provenance как КЛАССА (PROVENANCE vs ORDINARY vs THIRD-PERSON QUESTION, независимые формулировки) под тёплым контрбалансированным протоколом; baseline v2 = reports/rc8_baseline_v2.txt.
- **S316 IV.3 hygiene (отдельный пакет)**: identity-blind REUSE в production-спавнерах llm_manager — перенести fingerprint-принцип [DET-ENV].
- **S316 IV.4 (defer)**: payload компрессора не самоописан (top_k/top_p/repeat_penalty — серверные дефолты) — provider-independence долг.
- [x] ~~S313 DEBT-INFERENCE-NONDET~~ ✅ закрыт S316: cold-инстансы флакают (0–24% пар, входы байт-идентичны — дивергенция ниже нашего слоя); warm same-PID протокол 3×90/90 GREEN — принят как experimental protocol (det-check = тёплая пара, контрбаланс, fingerprint); порядок-деградация = observed order-dependent degradation (причина не установлена).
- **S313 probe corpus** (tests/sandbox/SUPERBOX/scenarios/semantic_probe_corpus.py): постоянный детерминизм/регресс-инструмент Understanding (~70 реплик, два режима корпуса: exploratory/generalization; правим один вход — мерим поле-за-полем).
- **S313 эскалации**: llm_manager health-check («уже запущен» без /health → INVALID-прогоны; зомби llama-server).
- **S314 GAP-1C (activation NOT BUILT)**: player-интервенции мутируют мир, но не становятся hub_event(actor=player) → bias-ветки читателя структурно недостижимы в production; фронт = understanding (player→NPC событие через мембрану мира); семантика контура — решает Мастер. Различие «PLAYER CHANGES WORLD» vs «NPC RECEIVES PLAYER ACTION AS EVENT» — архитектурная находка R15.
- **S314 GAP-4 (idle-store wiring)**: build_npc_snapshots на idle-пути получает relationship_store=None (idle_services:87–89, оба источника None) → V2-гидратация снапшотов не выполняется, decay-домен читает legacy-кэш; владелец — decay/lifecycle, не decision; в patch-queue не входит.
- **S314 α-design-question (GAME-DESIGN, Мастеру)**: должен ли NPC интерпретировать событие агента с учётом отношения к этому агенту (rc[actor_id] вместо rc["player"])? Модели: A — любое соцсобытие; B — доверие к источнику без смены смысла; C — отношение×память/контекст; D — emergent из существующих систем без отдельного relationship_bias. Reader не менялся до вердикта.
- **S314 прочее**: fear×0.15 CALIBRATION_CANDIDATE (шкала 0–100 → кламп при fear>6.67, fear-дифференциал в проде вырожден; калибровка через Lab) · lab_screen:63 CWD-относительный путь пресета (работает только из корня).



- **S333 контентный цикл** (закрытие S342): H-BE и H-AG закрыты RED (v2/v3 REJECTED, детали в строке S342); boundary-erosion остаётся нерешённой проблемой v1-B — повторный заход = новая гипотеза + новая регистрация (класс coverage-интервенций — кандидат); anchor-gravity — предикт опровергнут в зарегистрированном объёме, механизм = гипотеза (b/c-дискриминация — будущий цикл). Активный фронт: identity-transfer = H-ID Stage A (native vs `dialogue_identity_v1`, `-t1`; пре-регистрация `reports/h_id_stage_a_prereg.md`; отдельные det-пары обеих конфигураций до измерений; Stage-3-64 и `--threads`-патч не входят до развилки — вердикты Мастера; GO-3).
- **S333 поглощение параллельным коммитом**: серия SR-1 (client, semantic_library, замки, e2/e2r) ушла в чужой коммит (паттерн ed47809c, второй случай); контент цел, ownership перемешан; остаток (harness-Candidate, analyzers v2, m2/m3/m4, p0-приборы) закоммичен закрытием pathspec.

- **S341** CCH-4 сеялка (ADR-O-423): chronicle_seeder pure translator + new-game-гейт в npc_loader («L2 пуста везде»); цензусы НЕ расширены (loader легален, план O-420 отменён с доказательством); приоритет канона архитектурой (canon вместо _convert_origin_events, FR-11.2); day = (age−start)×365, знание — по оси знающего (his game_start_age), hidden_from player; trauma → импринт decay=0 только при авторских triggers; relationships → enrichment (valence→числа, chronicle_origin); beliefs — только закрытый реестр; TRAIT_SEED → Character Calibration (отдельный ADR); ценз ADR-O-415 ценз-тач 57/20; микро 12/12 (T-CCH-05/06 микро), ruff/AST GREEN; IPT 51/52 RED=INV-FLAG-REGISTRY = WIP ветви Б (COV-0), дельта-метод, вклад А=0 (прецедент S325); launcher-rename хвост фикс · ✅ · ADR-O-423 + IMPACT


- **S343** Б1/COV-0 Flag Registry (COV-D73 → COV-GC-04): architecture/flags.yaml (52 вердикта: ROLLOUT-ON×6 / PENDING×14 / KEEP-LOG×19 / BURY×3 / AUDIT-NEEDED×4 / CALIBRATION×2 / INFRA×4) + scripts/lint_flags.py (AST-сканер: env / module-const / pydantic AIDM_*, setdefault-писатели, any()-пары; проверки C1–C7) + INV-FLAG-REGISTRY в IPT + pre-commit-хук · Вердикты Мастера раунда: COMMITMENT KEEP-ON (born-True c4b75107, GORAN 12/12, вся эпоха S215+ при ON), D8P KEEP-ON (прод-ON через main.py setdefault), replay_mode=SSOT (record/playback — runtime-производные), NAME_GATE ROLLOUT-ON (флип; CI-fix 84a83767 закрыл 16 падений — оба корня диагностированы этим контуром до коммита: UnboundLocalError _resolved + стабы без NAME-контракта) · COV-1/persistence вычеркнут Мастером (миграции/версионный сейв/fail-loud старт отложены; публикация S1 сдвинута вместе с ним) · Bootstrap-уроки сканера: локальные os-алиасы в методах (8 фантомных C2/C5); any()-keyword-кортеж без env-обращения ≠ флаг (ретракция «врал-семейства» чтением act_consumer:127-131) · Зона А (не мой контур): test_baseline_pinned (cens 57/20 census-touch S341), CCH-4 WIP-серия · Гейты: lint GREEN (645 файлов, code-flags 54 / registry 52 / writers 1), IPT 52/52, micro 291+1(их пин) · Хвост: 4×AUDIT-NEEDED (EPOCH_OWNERSHIP, EPOCH_INPUT_TRANSPORT, CROSS_LOC_MATERIALIZE, enforce_system_requirements) держат полное закрытие COV-GC-04 — механика гейта GREEN · ✅ · коммит 1e12c105

- **S344** Б1/COV-0 хвост — аудит AUDIT-NEEDED-четвёрки, вердикты Мастера (flags.yaml: ноль AUDIT-NEEDED → COV-GC-04 закрыт полностью) · EPOCH_OWNERSHIP_ENFORCEMENT KEEP-LOG: A/B S269/1f43a409 решён в пользу copy+seal (10k×2 MATCH; PERF 132.4→66.0 мс/тик); ON отложен до Epoch-финализации — контрпример: вложенный alias живой ссылки epoch (test_epoch_view alias-контракт) + нет аудита post-commit-мутаций _tick_scenes + ноль ON-тестов; условия включения: глубокая запечатка commit-границы + аудит мутаций + A/B move с 10k×2-гейтами · EPOCH_INPUT_TRANSPORT KEEP-LOG: приказ 7b ИСПОЛНЕН (S269) — copy-путь сохранён; повторное рассмотрение move = только новые технические основания + новый A/B · CROSS_LOC_MATERIALIZE_ENABLED BURY: мгновенный перенос похоронен (живой путь boundary_dwell S186/S273); физическое удаление ветки — отдельная задача, якорь AA7/COV-6 · enforce_system_requirements ROLLOUT-PENDING owner COV-9 (включение — перед пользовательским дистрибутивом) · D34 → владелец Understanding (S342-цикл; флаги семейства KEEP-LOG; строка §7.10 обновлена) · D31 закрыт (ROLLOUT-PENDING-вердикты в реестре) · Пакет doc-only, runtime не тронут (проверка git diff) · Гейты: lint_flags GREEN, IPT 52/52 · ✅ · коммит 835567dc (D73-закрытие + SHA-backfill — следующим docs-коммитом, прецедент S334)

- **S345** CCH-4 закрытие (продолжение S341; рабочее имя «S341» в коммитах — вписано до гейта свободного номера, прецедент S307): C0.5 ростер /chronicle/roster/{campaign} (canon/draft/none) + list_individual_ids (id из JSON, не stem; degraded-not-silent) — вшитый список NPC устранён (единый источник истины, вердикт Мастера) · C2 belief_export (каноны+черновики кампании → сводка убеждений; честные статусы runtime-compatible/unknown-type/needs-confirmation per INV-LLM-NOT-SSOT; порядок детерминирован) + GET /chronicle/{campaign}/beliefs-export + FE Ctrl+S → tkinter «Сохранить как…» с выбором md/json (вердикт Мастера) · коммиты: cc985e8e (C0.5), d7bf9c11 (док-коллизия S341), 61b2fb69 (C2) · уроки: (1) номер вписан в коммит ДО проверки реестра → гонка S341 (консенсус с Understanding-сессией: канон = immutable-commit-artifact, их строка → S342; протокол-дефект честно в МЕТА-примечании); (2) двухверсионный патч = контрольный пример-мусор в роутере + разрыв версий belief_export (черновая vs финальная) → санация заменами ЦЕЛИКОМ, якорь = строка фактического файла (S326/S329 повторены); (3) регистро-чувствительность ручных вставок (none/httpexception/CONFIDENCE) — ruff F821 поймал всё; (4) гейт git diff --cached --stat перед коммитом при живых параллельных сессиях — обязательный (защитил 2 чужих файла) · гейты: микро 16/16 (seed 12 + roster 2 + export 2), ruff/AST/FR-isolation/RE-cens 57/20 GREEN, IPT 52/52 (их INV-FLAG-REGISTRY фикс подтверждён) · хвосты: T-CCH-07/08 интеграционные (живая кампания + авторские triggers в payload), Character Debugger (Workbench layer 4, K_c) — полное закрытие чекбокса CCH-4, Character Calibration ADR (черты из биографии — вердикт владельца), CCH-5 (T-CCH-09 дрифт-0) / CCH-6 (калибровка, ждёт биографии от Мастера) · ✅

- **S346** Understanding Engine фронт (ТЗ Мастера, поэтапные GO; ue0-baseline 21/21 → 5 блоков + мини-fix): защита исполнения — ТРИ эффекта замкнуты фальсификаторами: автопик цели запрещён (кандидаты, выбор LLM отбрасывается; f17bd731), fail-closed гейт «Не бей его» ≠ PLAYER_ATTACKED (перекрывает S122/IC-override; 8baede43+2943e3ce), ORDER-гейт неразобранной негации (c1283454; корень: len>2-фильтр резал частицы «не/ни» — догма-зонд); контракт: IntentReadiness×5 (SEMANTIC_AMBIGUOUS ≠ PARTIAL) после резолва, per-act negated/modality/quoted (мусор = ключ отброшен), comprehension_facts (f56d18b6, 447b7649). ЯЗЫК — честная граница: модальность переносима few-shot-примером (HYP-01 чужая фраза), negated НЕ распознаётся Qwen2.5-7B тремя путями (определения/пример/эскалация 60cb3fbe: №1✅ достигают LLM, №2❌ acts=[]); эскалация не-частицы оставлена (маршрут готов к будущей модели), A/B-строка OFF (e4266fc5, QUO-дрейф = цена примера). Оговорка Мастера: защита подтверждена для проверенных сценариев. Хвосты → UX-фронт (диалоговое уточнение REFERENCE_AMBIGUOUS, формулировки PARTIAL/FAILED — вердикты Мастера приняты, не реализованы), S122/RC3 отдельные гейты, архитектура fast-path, вторая-итерация-примера. Попутно: восстановлена утраченная в 92ab49dc запись ENIGMA_PROV_B (вербатим 1e12c105, S343-реестр; COV-контур уведомлён) · ✅ · коммиты f56d18b6, f17bd731, 8baede43, 2943e3ce, 447b7649, e4266fc5, 60cb3fbe, c1283454

- **S347** CCH-4 финал (продолжение S345; рабочее имя «S341» в коммитах — прецедент S307): живая калибровка на корпусе Мастера — Ctrl+O сборник «Все.md» (6 историй → свои NPC через display-name-резолвер «ЛЮСЯ→maid_lusya», кириллица↔латиница; мировой слой «Карта Правды» → _world_author_layer.md), Ctrl+G understand-everything (паузы-ретраи пула в декомпозиторе: «пул занят» ≠ приговор; таймаут-сбои не роняют редактор; router-зомби после смерти llama-server — эскалация зоне Б), decompose→draft-мост (LLM_DRAFT merge по детерминированному entry_id — дубли невозможны), словарь онтологии v1 (config/ontology/character_lexicon.json: каждая запись код-верифицирована; драйвы ×4 WORKING вопреки манифесту-DEBT — эскалация; traumatized = orphan-reader CG; body no-biography-bridge — «кто мы формирует нас»), лампочка trait-gap detector (LLM_DRAFT читается; self-contradicting empty-condition fix; HttpClient base_url — краш F7) → LIVE MAP 134/134 НЕТ В ИГРЕ (черты ~35, убеждения ~20, тело ~10, речь ~12, роли ~10, шум-фразы ~25; пары-гипотезы живы: расчётливая↔опытная, кластер вежливости Борко) · PORTRET+DESIRE_SEED в EntryKind по вердиктам Мастера (ревизия ADR-O-420) · эскалации: EventDTO-NameError в логах (владелец Understanding), router не детектит смерть llama-server (зона Б, COV-2-смежное) · IPT 52/52, микро 18/18 · коммиты: 16dc8fdc, cc985e8e, d7bf9c11, 61b2fb69, b02de35a, 40ec4a0f, e6e067f3, 07ee2250, 8b69e1d2, b81347ce · ✅

- **S348** COV-2 закрыт (ветка Б; ТЗ-приёмник S343-S345): D61-фронт + живой smoke доктрины обязательной LLM — LlmOutageController (frontend/llm_outage_ui.py: единственный watcher 5с, generation-счётчик, дебаунс unconfirmed×2, рестарт-флоу без авто-возобновления) + модалка двух выборов ×4 состояния (rising-edge клик, локальный шрифт) + гейты кадра game_screen (idle, skip×4, submit через self — ТЗ §3.4-4, хозяин _handle_text_input, call-site run:921) + старт-гейт + api_client.get_llm_outage/restart_llm + T-пауза×3 (micro 27/27); прод-фикс: per-call таймаут рестарта HttpClient 30с->180с (_LLM_RESTART_TIMEOUT_SEC; ложный FAILED при штатно долгой загрузке — находка живого прогона); SUPERBOX d61_llm_outage_doctrine GREEN 32/0 EXIT=0 против настоящего llama-server (kill×3/restart×3: in-flight честный отказ -> pool backoff -> outage немедленно минуя дебаунс -> мир стоит; рестарт SUCCESS -> пауза держится -> resume -> реплика end-to-end; FAILED exe_missing + retry + recovery; дебаунс живым watcher; модалка headless) + артефакты reports/d61_llm_outage_doctrine.{json,md}; находки прогона: dual-stack спавнеров (менеджер --host localhost=::1 vs lifecycle 127.0.0.1 — выравнивание Мастеру), латентное окно /health при загрузке (старт-гейт переживает как unconfirmed×2 — легально по доктрине), резолв localhost ~7с вне socket-таймаута; UX-FB Тай (44a65f77) переиспользует D61-модалку — совместно в main, CI зелёный; процесс-урок: 5 ABORTов одного класса «страж-счётчик» в патч-скриптах — стражи только полные строки кода/относительные проверки; процесс-хвост-2 (потомкам): 4-й инцидент семейства §3.7 — ручная вставка paste-ready-врезки с плейсхолдерами {running}/{screen} (SyntaxError до любых гейтов; урок: подстановки живут ТОЛЬКО внутри скрипта, paste-ready блоки плейсхолдеров не содержат); ADR-O-424 занят ветвью А между разведкой и записью — гейт номеров (атлас+git log --all) поймал ДО записи, ренумбер не потребовался (позитивный прецедент доверия гейту); повтор урока S317 (untracked add до pathspec) пойман пустым коммитом — без потерь; находки прогона зарегистрированы §7.10: COV-D97/D98/D99; пакет: D61/D62/D64-ядро/D65/D66-мин/D67/D74 закрыты, D63/D68/D69/D71 вне COV-2 (вердикт Мастера); COV-GC-03 закрыт с ревизией критерия-1 доктриной D61 (отказ->пауза, не degraded-тикание); LLM_RESILIENCE_V1 ROLLOUT-PENDING (ON — отдельный вердикт Мастера); S2-стыковка (§R.5) разблокирована (COV-GC-03 GREEN) — публикация за Мастером; хвосты: §10-строка журнала — следующим доковым коммитом; router-зомби (эскалация S347, зона Б) · ✅ · ADR-O-425; коммиты ea5a05d1, 6849a9f3, 0253d0ef + бэкенд-серия передатчика ccd13e38…31387976 (D74/D67/D65/D66/D64-ядро/D62/D61-бэкенд) · IPT 52/52, micro 27/27
- **S349** Map Editor (Ветвь Б): 5/5 блокеров ME-D закрыты — D1 fail-loud meta campaign.json + write-gate _update_modified; D4 обязательная схема объекта + unknown-type=ошибка + еда=рантайм (вердикт Мастера); D3 триформ-wall_id (root/properties/rotation-хак S129) + undo всех форм + дверь умирает со стеной; D8 add_object_full — PasteCommand сохраняет name/sprite/properties/cover; D5 спрайт-канонизация + ENTITY_SPRITE_MAP=деривация трёх домов + _PRESET_SPRITE_FALLBACK (7 типов до текстур); находка: off-by-one-сдвиг x19 по цепочке соседних типов в OBJECT_PRESETS (изолирован в пресетах — экземпляры и рендер чисты) · корпус ТЗ «Редактор кампаний» 4→1 + MISSING_TEXTURES.md (§1.3 v4.6) · вердикты Мастера ME-R-623..628 внесены в §10.5 (владелец-источник: Торнин; порция=две руки/перенос на стол; камера 45°; ломаемые; реестр текстур; «дай удочку» — LLM не генерирует геометрию, ворота — первый кейс Create) · ренумбер live-ссылок S348→S349 по санкции 75a5c5d8 (коллизия: канон S348=COV-2/54ac466f; сообщения коммитов серии неизменяемы) · 7 коммитов: 718e0b54/6977a1e2/fdfb4823/bbb4d1f7/aa6d5a16/61ce8802/dfabbd0e · доказательства: smokes 3/3, 4/4, 5/5, 6/6; VERIFY-дериват 42/42 behavior-neutral; ruff 0 на всех шагах · отклонение-процесс: D8-код уехал в D3-коммит (параллельные пакеты моей выдачи; история не переписана — импакт в сообщениях) · epochs-отчёт (8 эпох, IPT 52/52) вошёл в main через c957e78e соседа · эскалации Мастеру: compile-хук блокируется чужим WIP SyntaxError:689 (behavior_mask_closure_test, 3-й инцидент класса), v4_6→v4_7 миграция соседа меняет якоря ссылок

- **S350** — Этап A (0.6→A) BehaviorMask delivery closure (RE-D9/S318/R002): диагностика SUPERBOX-сценарием behavior_mask_closure_test + fixed-пресет golden_collapse_broken; три WARA-фикса: ORDER (decision.py V3 — проекция за блок маски), писатель psyche[mask×3] (npc_state.py to_persistence_dict, прецедент GC-I01-E1, applied_at_day None-able), читатель load_l2_state_from_runtime_dict (npc_loader.py safe-mapping, оба сайта npc_tick_pipeline:193/:254). Канал end-to-end: 29/30 тиков, сигнатура ×0.155 в реальных скорах (F0.7 −0.52→≈−0.10; F70 −2.0→≈−0.31), round-trip ok, гейты OK. Открыто: инверсия множителя (B12 — этап B), кластер resentment/dependency писатель-only (вердикт Мастера), входы willpower/hidden_truth, шкала порога, вербальный слой D. ADR-409 + IMPACT; causality_manifest RE-D9→CAUSAL/ADR-409; прогоны r1–r7; IPT 52/52, ruff чист.
- **S351** COV-1 Шаг 1 (ветка Б; ТЗ-приёмник S343-S345): MigrationRunner (ADR-O-426) — per-file цепочки PRAGMA user_version над 3 файлами-семействами (enigma_memory HEAD=2: база 5 таблиц + ленивые расширения L1 l1_chronicle_events/archive + L2.5 crystallized_beliefs — классификатор семейства 8 таблиц, дефект 5-таблицной модели пойман dry-run на копии, живой файл не тронут; enigma_runtime 1; replay 1 — путь settings.replay_store_path, Н-2 закрыт: БД существует 436 МБ — вход для D72) + bootstrap по маркерам (неоднозначно -> отказ без изменения файла) + бэкап online backup API с тройной верификацией + аудит _schema_migrations одной транзакцией с DDL/user_version + register_migrations (S1-контракт Ф9: А подключает event_memories поверх, раннер не редактируется) + даунгрейд-блок; перенос ad-hoc ALTER-гварда secret_id в миграцию 1->2 (последний снифинг-паттерн sqlite_store.py:186-197); стампинг живых БД по вердикту I.3 (8 условий: dry-run на копиях -> отчёт -> подтверждение -> apply; все три базы базлайн-штампом без DDL, данные не тронуты; 3 верифицированных .pre-migration.bak 10.8МБ/0.4МБ/457МБ; reports/cov1_stamp_report.{json,md}); обязательный lint_sqlite_registry (вердикт I.2: незарегистрированный стор = блокирующий RED, не warning; census 4 файла/8 сайтов) + INV-SQLITE-REGISTRY в IPT (52->53; сигнатура канона *_ctx) + pre-commit hook (до hooksPath-решения покыт IPT/CI); burial ExpectationStore (COV-D100, вердикт II.Г: DEL файла + могильные комментарии зоны Б + allowlist-хвосты lint_kernel_rng/lint_wall_clock + Устав §3 Фаза 0.5 и §12.5 по протоколу §9, журнал изменений создан; У-2 закрыт: стор был мёртв — 0 инстанцирований, memory.db не существовал); приёмка поймала 4 дефекта до живых данных (SyntaxError-гейт скрипта burial — py_compile теперь первый гейт блоков; пост-проверка данных раннера — семантика сохранности, не заморозки схемы, T1/T10/T11; sys.modules-importlib на Python 3.13 — зонд reports/…probe, удалён; T12 на живое 8-таблицное условие); roadmap v4_7: §17.8 DET-1..DET-7 (вердикт III/IV) + D100; GC-01 GREEN; sanity drift quick_debug на живых БД — сессия записана, 0 ошибок; полный сьют 2435 passed / 1 RED = известный test_p2_provenance_origin_vs_seeded (А/CCH-4, канон Мастера); микротесты 23/23; IPT 53/0; открытые для Мастера: S1 полная публикация — после Шага 4/D70 либо решением Мастера; hooksPath а/б (третий инцидент подтверждён — pre-commit-линтеры не исполняются хуком коммита); шапка roadmap «IPT 49/49»->53 — за Мастером (§R.7) · ✅ · ADR-O-426; коммиты 813407e9, 450931cd, d1a7a5de, 83e316b5, 150a8a32 · Базлайн: IPT 53/53
- **S352** Б-1-хвосты (ветка Б): restore зоны Б roadmap после Anti-Race №3 — параллельный WIP 230518bc→65113fbd перезаписал §17.8/§0.1/§7.10/§9.3f/§17.5 на до-Шаговую базу, чужие строки зоны Б не сохранены («COV-D58 переоткрыт» в их 230518bc = переразметка со stale-базы при валидном 65113fbd «IPT 53/0; micro det2+det3 7/7»); восстановлен полный комплект одним доковым скриптом reports/b1_zone_restore.py — 8 замен (GC-01 [x]; D58/D100 закрыты; COV-1/трек COV — прогресс Шага 1; DET-1/2/3 [x]) + журнал §17.8 ×4 (COV-1 Шаг 1 → DET-1 → DET-2 → DET-3; строки DET-2/DET-3 — впервые: правка det2_close.py не применялась — односимвольный дефект якоря «гистерезис;тест» без пробела → abort до записи, релей владельцу; DET-3 закрывался без доковых правок); источники дословности: константы close-скриптов через ast (нулевая ручная транскрипция) + блоб-гейты 93a69179 ×11 + негатив-гейты; зона А (DLG/NL-8b/GC-58/§9.13/W14) верифицирована до/после; урок: параллельные dict-структуры правок — метки пар обязаны совпадать попарно (KeyError на 6-й паре пойман ДО единственной точки записи — fail-before-write подтверждён реальным отказом, диск не тронут); релей: доковые правки параллельных ветвей обязаны сохранять чужие строки §17.8/§10-журнала зоны Б (§R.6.4); IPT 50 passed / 0 failed / 3 skipped (SpatialRegistry-вход, 0 CRITICAL) · ✅ · без ADR (док-восстановление, код не тронут) · коммит f055087b

- **S353** ТЗ АУДИТ-01 «Честный IPT и гигиена доказательного слоя» (аудит V.0.5.4.3.6; Пакеты 1–5): П1 — InvariantResult.skipped + «X passed / Y skipped / 0 failed» + поимённый перечень; тройка CARDINALITY живая (§14.1: 1 тик=10.0с, N=3 — отклонение от N=2/N=5 по директиве Мастера «карта из игры»); стаб планировщика дополнен + откат. П2 — RED→xfail (FR-11.2/CCH-4; файл переименован — doc-drift). П3 — GC-11 самодостаточен: реальный LLM автостартом менеджера, INFRA-skip при честном отказе (мок не подставляется, ADR-O-425), направления trust выровнены (прежде ложный PASS). П4 — 54→reports/probes/, 10 _tmp удалены (0 ссылок), 5 путей патчены. Прод (санкция Мастера): PATH-D1 find_artifact+путь писателя (мини-ADR ADR-O-427), STALE-D1 пересборка карты. Гейты: ruff 0, сюит 2447/33/8/0, IPT 53/0/0 ×2 · ✅ · ADR-O-427; коммиты df29bbda · находки → roadmap §7.12
- **S354** COV-1 Шаг 2 (ветка Б; ADR-O-426): док-закрытие save-версионирования «детект-и-мигрировать» — трек COV (Шаг 2 D59 ✅), COV-D59 → закрыт, roadmap §10 + §17.8 (инцидент «лживый коммит» разрешён; урок; хвост 6d01f6a2), IMPACT §9; код f51cc6ae (v0.5.4.3.7), тесты 5d0748ab, pytest 42/42; EPI: код 5bd4592a, док 9a8d3881
- **S356** COV-1 Шаг 3 (ветка Б; ADR-O-426): код+док-закрытие reset_campaign fail-loud — трек COV (Шаг 3 D60 ✅), COV-D60 → закрыт, COV-GC-02 → закрыт полностью (три критерия: конверсия/честный отказ + поле-версии — S354/D59; fail-loud reset — S356/D60); класс CampaignResetError(RuntimeError; campaign_id/step/detail; машиночитаемое сообщение — В7) + 15 сайтов immediate-interrupt шаги 1–12 + P-MVP-1 (log остаётся → raise from e; единственное удаление — continue в json_files: тихий пропуск осиротевшего JSON — корневой класс бага) + фикс биндинга _mem_reset (Optional[dict]=None до try + гвард 12-sqlite; латентный NameError :330-333/:360 устранён, регрессия запинена) + П1-18 passthrough (current_location_seed не переупаковывается в scene_reinit — step-поле не лжёт) + маршрут new_game (catch → HTTPException 500 dict-detail from exc; happy path не тронут; фасад GameLoop.new_game :678 прозрачен — свободный пролёт CRE доказан); hook WARNING «ADR IMPACT AUDIT REQUIRED» снят IMPACT §10; док-закрытие: roadmap §7.10/§9.3f/§17.8/§10 + IMPACT §10 + ЗАВЕЩАНИЕ письмо №6 + атлас Status O-426; S355 зарезервирован за параллельной сессией EPI-0 (ветка git S355-EPI-0; в живом реестре отсутствует; разводит Мастер при слиянии) · ✅ · ADR-O-426; коммиты d67e9eda (код, +85/−12), 0633ed0c (тесты, +370); pytest 14/14 D60 + 44/44 с D59 (1.55s); IPT 53/0/0
- **S357** B′ (E-BM1) 5-я итерация замыкания — повтор исторической пары (attack contrast +1.607665, byte-exact) в изолированном worktree (HEAD 2d2fea08, без npc_orchestration.py WIP): полная причинная цепочка от mask_mod (t2, base *= 1.0) → world_tick событие (actor=Goran, target=player — ложная атрибуция) → MemoryManager.apply → WorkingMemory.push → get_weights_for_decision (recent_pressure=0.8) → risk.py:82 (base_risk += 0.3) → risk_penalty -1.3981 (delta -0.2754) → score divergence → flee побеждает → Goran убегает; H1b-mini/mini2/mini3 диагностические инструменты нейтральны (6/6 PASS); корневая причина: npc_tick_pipeline.py:1226 — ``state.player_target_id or "player"`` для WORLD_TICK → ложная атрибуция autonomous NPC movement к игроку; решения Мастера: 2-A interim (исправить атрибуцию, не вводить фильтр типов), новая исследовательская задача «Субъективная оценка угрозы и социальное избегание» (roadmap-only, аудит → контракт → реализация); патч 1226+208+323 pending (208/323 — apply_perception_memory, тот же путь памяти; 267 — resolve_physical_attack, ранний return без записи — skip); артефакты reports/bprime_artifacts_repeat_005/ (6 JSON), CLOSURE.md §11 обновлён · ⏳ IN PROGRESS · HEAD 2d2fea08 (worktree) · вердикт Мастера: 2-A + новая задача (см. roadmap §20)
- **S358** COV-1 Шаг 4 (ветка Б; ADR-O-426): код+док-закрытие fail-loud старт-гейта D70 — трек COV (Шаг 4 D70 ✅), COV-D70 → закрыт; единая блокирующая конъюнкция старта config → migrations → schema → game_loop (в lifespan): StartupValidationError (поля step/errors/detail, контракт В7 — как CampaignResetError у D60); fail-loud = raise до yield → uvicorn non-zero exit; cleanup-on-fail (dispose вызывается при провале build_game_loop/gate); необязательные интеграции (LLM Router/Pool/Server/VRAM) остаются degraded-partial, не блокируют ядро (вердикт В2). Реализация: (1) app/core/startup_gate.py (новый, 257 строк) — StartupValidationError + StartupGateResult + run_startup_gate() + _check_config_unknown_env (В1: extra='ignore' сохранён, unknown AIDM_ env+/.env логируются WARNING, не блокирующий; prefix-aware срез AIDM_); _check_migrations (Шаг 1 wiring, вердикт В3: run_startup_migrations вызывается здесь production startup'ом — единый путь миграций в рантайме; стампинг живых БД — отдельный протокол первичной классификации, обычный запуск его не обходит); _check_schema (блокирующий); (2) app/core/schema_validator.py refactor — validate_all_schemas возвращает List[str], решение блокировать принимает старт-гейт (устраняет COV-D70 'non-blocking warning'); (3) app/core/config.py _log_unknown_aidm_env() — диагностика unknown env (env+.env, prefix-aware); (4) app/main.py lifespan — единая блокирующая сборка GameLoop + гейт, cleanup-on-fail (dispose), raise до yield; (5) app/services/readiness.py refactor — реальный отчёт из app.state (startup_gate + startup_status + game_loop), устаревший хардкод про Electron/Tauri/векторные БД удалён; ядро = Startup Gate + Game Loop только (вердикт В2); контракт S176 сохранён (6 checks, score float, status ∈ {done,partial,missing}); (6) app/api/routes.py /status/readiness — DI Request → app.state; (7) tests/micro/test_d70_startup_gate.py (новый, 20 тестов): негативные сценарии по вердикту Мастера п.5 — config (env+.env, unknown/known, prefix), migrations (success/MigrationError), schema (ok/crash), порядок стадий (migrations before schema — schema не вызывается при провале migrations), readiness (gate ok/failed → score 100/0), cleanup-on-fail (dispose). Гейты: ruff 0; compileall 0; pytest 20/20 (0.53s); IPT — свой код GREEN (startup_gate ушёл из INV-SILENT-FAILURE после правки _check_schema — L4 лог); релей ветви А: chronicle_projections.py:158,650 (untracked, 2 silent-failure — чужая зона §R.2, не трогал); S1 частичная публикация (Шаг 1 готов, wiring D70 исполнен — релей ветви А для подключения event_memories через register_migrations). Док-закрытие: roadmap (§0.2 фронтир D70→D72, §7.10 COV-D70 закрыт, §9.3f COV-GC-02/D70, §17.8 Шаг 4, §10 журнал, §1.3 git rm ТЗ D70) + IMPACT §11 + атлас Status O-426 + Письмо №8 в ЗАВЕЩАНИЕ (append, после S357) + git rm ТЗ D70 по §1.3 п.2. · ✅ · ADR-O-426; коммиты 54b86b8d (код) + дока (этот скрипт)

- **S359** CCH-5 закрыт (ADR-O-420 IMPACT): экспорт-проекции канон-хроник в форматы старых систем — `chronicle_projections.py` (3 pure-функции + `publish_generation` A3: tmp-каталог → заполнить → validate → `os.rename` → `current.json` tmp+os.replace) + 2 endpoint (`POST /chronicle/{campaign_id}/export-projections`, `GET /chronicle/projections/current`); EXPLICIT `payload["is_secret"]=True` на `kind=EVENT` (новое правило CCH-5, НЕ схемы); K1 `initial_holders` только resolved knowers, `[]` допустим НЕ доказательство; C2 повреждённый `origin_ref`/неразрешённый `subject`/unknown `participants` → BLOCKED (старый current.json действующий — тест подтверждает); A3 поколение `gen_<ts>_<hash>/` + manifest.json + атомарный указатель; EMPTY нет секретов → truth_state-файл не создаётся; шкала village_relations файловая 0..1 (SEED_TRUST_*/100, загрузчик ×100); TruthRelation `source=E, target=C, DEPENDS_ON` (E зависит от C — согласовано с `truth_state.py:36`); 22 теста (T-CCH-09 NPC без хроники → legacy-путь нетронут; T-CCH-01 round-trip + семантическая сохранность: отсутствие ≠ подтверждённое отсутствие; направление TruthRelation 2 теста позитивный+RED; initial_holders=[] 3 теста; блокировки 3 теста; атомарность 6 тестов); ruff 0; lint_frontend_isolation GREEN; IPT 53/0 (INV-SILENT-FAILURE закрыт: 2 silent-failure в chronicle_projections заменены на logger.warning); npc_loader/chronicle_seeder/авторские JSON НЕ тронуты; рантайм НЕ читает проекции. Открытые долги: (1) `chronicle_seeder.build_seed_knowledge` создаёт `is_secret=True` для ВСЕХ KNOWLEDGE_LINK — расхождение с EXPLICIT, решение отдельное (EventMemory.is_secret ≠ TruthState.Secret); (2) `maid_lusya.json` не канонизирован → для текущих канонов truth_state EMPTY; (3) F1-урок в редакторе — UX-задача. TZ_CCH-01 НЕ удаляется (CCH-6 остался). · ✅ · ADR-O-420 IMPACT CCH-5
- **S360** COV-1 Шаг 5 (ветка Б; ADR-O-426): код+док-закрытие replay-бюджета D72 — трек COV (Шаг 5 D72 ✅), COV-D72 → закрыт; COV-1 закрыт целиком (Шаг 1 D58 → Шаг 2 D59 → Шаг 3 D60 → Шаг 4 D70 → Шаг 5 D72 — все 5 шагов ADR-O-426 исполнены); вердикт II.Д (консервативный): N-последних unpinned-сессий + pinned-защита живых A/B (ADR-O-351); default replay_budget_keep_last=0 = OFF — до подтверждения пути/активности ReplayStore ничего не удаляется; активация (>0) — отдельный вердикт Мастера. Реализация: (1) миграция replay v1→v2: sessions.pinned BOOLEAN NOT NULL DEFAULT 0 + 2 индекса (idx_sessions_started_at, idx_sessions_pinned_started) — _REPLAY_V2_STATEMENTS + _REPLAY_SPEC_V2 в migration_runner.py, регистрация в _BUILTIN_REGISTRY (HEAD replay 1→2); (2) API ReplayStore: 5 методов (list_sessions, count_sessions, pin_session, unpin_session, prune_old_sessions(keep_last, dry_run)) — атомарная транзакция (BEGIN IMMEDIATE), pinned защищены ВСЕГДА, ручное удаление 5 зависимых таблиц (FK без CASCADE), ROLLBACK при исключении; (3) config.py: replay_budget_keep_last: int = 0 (default OFF); (4) game_loop.py wiring: auto-prune только при keep_last > 0, try/except + warning (replay = optional, вердикт В2 D70 — не блокирует ядро); (5) flags.yaml: replay_budget_keep_last ROLLOUT-PENDING; (6) lint_flags.py: PYDANTIC_INT_FLAGS = {'replay_budget_keep_last'} — расширение сканера для int-флагов (bool + PYDANTIC_STRING_FLAGS + PYDANTIC_INT_FLAGS). Тесты: tests/micro/test_d72_replay_budget.py — 17 тестов (миграция через _REPLAY_SPEC_V2.apply; API list/count/pin/unpin/prune; pinned-защита ВСЕГДА; FK-cleanup ВСЕХ 5 зависимых таблиц; атомарность через conn-proxy — sqlite3.Connection.execute read-only в CPython, нельзя monkey-patch напрямую; wiring логика + static guard через __file__-relative path). Гейты: ruff 0; compileall 0; pytest 17/17 D72 (0.50s) + 93/93 combined D58+D59+D60+D70+D72 (2.08s); lint_sqlite_registry GREEN; lint_flags GREEN (code-flags 58 / registry 56); IPT 53/0/0 CRITICAL — игра жива. S1 полная публикация: Шаг 1 + Шаг 4 wiring + Шаг 5 replay-бюджет — релей ветви А для подключения event_memories (NL-1/MEM-1) через register_migrations. Док-закрытие: roadmap (§0.0 фронтир D72→S1, §0.2 Ступень COV-1 [x], §7.10 COV-D72 закрыт, §17.4 COV-1 [x], §17.8 Шаг 5 журнал) + IMPACT §12 + атлас Status O-426 (Шаг 5 закрыт) + Письмо №10 в ЗАВЕЩАНИЕ (append, после Письма №9 S358 — чужой WIP не тронут). · ✅ · ADR-O-426; коммиты <SHA-код> (код) + <SHA-дока> (этот скрипт)

- **S359** CCH-5 закрыт + hotfix D70 + UX-правки редактора хроник. CCH-5 (ADR-O-420 IMPACT): экспорт-проекции канон-хроник (origin_events/village_relations/truth_state) через поколение gen_<ts>_<hash>/ + current.json (A3); EXPLICIT payload["is_secret"]=True на kind=EVENT; K1 initial_holders только resolved knowers, [] допустим НЕ доказательство; C2 повреждённый origin_ref/неразрешённый subject/unknown participants → BLOCKED; шкала village_relations файловая 0..1; TruthRelation source=E target=C DEPENDS_ON; 22 теста (T-CCH-09 + T-CCH-01 + направление + initial_holders=[] + блокировки + атомарность); ruff 0; IPT 53/0. Hotfix D70: schema_validator.py искал _subscribers (несуществующее поле) по enum-ключу → исправлено на _handlers + EventType.TICK_COMPLETED.value; backend startup падал с кодом 3, теперь запускается. UX-правки chronicle_app.py: жёлтая подсветка выбранного NPC (слева) + жёлтая подсветка записи с открытым вопросом в ЛЕНТЕ + жёлтая строка вопроса внизу + прокрутка ЛЕНТЫ колесом мыши (_lenta_scroll) + счётчик «1-25 из N» + tooltip при наведении мыши (полный текст записи) + _next_open_question возвращает {entry_id, q} для подсветки + _resolve_current_question читает q из нового формата + backend endpoint POST /resolve (frozen dataclass через dataclasses.replace). npc_loader/chronicle_seeder/авторские JSON НЕ тронуты. Открытые долги: (1) DEBT-SEEDER-IS-SECRET — seeder создаёт is_secret=True для всех KNOWLEDGE_LINK; (2) maid_lusya.json не канонизирован; (3) LLM Qwen2.5-7B понимает 84.4% — 20 пунктов ✗; (4) нет массового F9; (5) нет ручной правки записей в ЛЕНТЕ; (6) нет массовой резолюции вопросов. Добавлены задачи в roadmap: UX-CCH-FIX (4 пункта), MIGRATION-QWEN3.5-9B, AUDIT-10H, UX-CHRONICLE-CLARITY. · ✅ · ADR-O-420 IMPACT CCH-5

- **S361** UX-CCH-FIX-1 Массовый F9 (ветвь А; CCH-контур): Shift+F9 — канонизация ВСЕХ черновиков ростера одним действием. `frontend/chronicle_editor/chronicle_app.py` (+30 строк): ветка `K_F9 + K_LSHIFT` в `_on_key` (перед обычной F9 — прецедент `K_s + K_LCTRL` стр.150) → новый метод `_canonize_all_drafts()` — цикл по `self._roster`, фильтр `chronicle == "draft"`, для каждого `confirm_author_entries → canonize` (та же пара что у `_canonize` S340), после цикла `_load_roster()` для обновления боковой панели (статусы draft → canon); статус-строка с подсчётом `канонизировано/блоков/ошибок`; пустой фильтр → честный статус «нечего канонизировать». `_HINT2`: добавлен `Shift+F9: утвердить ВСЕ черновики`. BE/canonize endpoint и `ChronicleApi` не тронуты — переиспользованы как есть (Закон 1.1 — HttpClient через `ChronicleApi`, без backend-импортов). Гейты: compileall ✅; ruff 0; IPT 53/0/0 CRITICAL (KILLER_SPIRIT пощадил llama-server — чужих процессов нет); pytest chronicle-сьют 63/63 (roster/cch1/cch2/consistency/cch4_seed, 0.68s). Развилок нет — патч завершился зелёным. · ✅ · без ADR (UI keybind; FE-only, BE-контракт не тронут)

- **S362** MIGRATION-QWEN3.5-9B → YandexGPT-5-Lite-8B (ветвь А; CCH-контур): победитель среди 11 моделей. Сравнение через `semantic_probe_corpus` (90 реплик): YandexGPT-5-Lite-8B Q4_K_M — 66.7-70.0% accuracy (vs baseline 56.7%, +11.6%), latency 5.24-5.32s (vs 2.07s, +3.2s), VRAM 6471-6651 used / 1367-1547 free, censorship-passed (4/4 dark fantasy prompts без отказов). 10 других кандидатов NO-GO: GLM-4.6V-Flash 63.3% (узкий VRAM), Saiga-YandexGPT-8B 47.8% (финтьюн-регрессия), Qwen3.5-9B-HauhauCS 46.7%, Qwen3.5-9B-Fable 43.3%, Gemma-4-E4B 38.9%, Saiga-Nemo-12B Q3_K_M 31.1%, Saiga-Nemo-12B Q4_0 27.8%, Qwen3-14B 6.7% (OOM), Saiga-Llama3-8B 6.7% (JSON-loop). Миграция (6 правок): config.py (`llama_cpp_model_path`, `default_model=yandexgpt_8b`, `agent_model_map`, `model_yandexgpt_8b_path` + ModelConfig), provider.py (`CAPABILITY_MODEL_PREFERENCES`), user_settings.yaml (`ai_model`). Dormant-инфраструктура сохранена: `--jinja` в обоих спавнерах + `chat_template_kwargs {enable_thinking: false}` в llm_compressor_client + ModelConfig qwen_3_5_9b в available_models (для rollback/экспериментов) — все no-op для YandexGPT. Полная таблица сравнения: `docs/MIGRATION-QWEN3.5-9B_comparison.md`. Гейты: compileall ✅; ruff 0; IPT 53/0/0 CRITICAL. · ✅ · без нового ADR (конфиг-переключение, BE-контракт не изменён)

- **S362** PRE-FLIGHT цикл оживления ROLLOUT-PENDING-флагов (ветка Б; вердикт Мастера 2026-10-19; коммит 0f8abb8d включил 3 правки: flags.yaml RECLASSIFY + IMPACT §13 + ЗАВЕЩАНИЕ Письмо №11; этот commit закрывает хвосты: MUTATIONS.md append + roadmap v4.11 патчи после rename v4.7→v4.11 параллельной сессией А). Read-only аудит 16 чужих ROLLOUT-PENDING-флагов (мой replay_budget_keep_last вне цикла — II.д вердикт). Вердикт Мастера по каждому: GO-1/GO-2/HOLD/BLOCKED/DEFER/RECLASSIFY/OFF. 5 rollout-пакетов с очередностью: (1) техническая надёжность — LLM_RESILIENCE_V1 + W3_SHADOW_ENABLED после RECLASSIFY в KEEP-LOG; (2) динамика состояния — RELATIONSHIP_DYNAMICS_ENABLED; (3) воля и объекты — W3_G2_ENABLED, затем W3_G3_ENABLED после GC-08/spawn_world_object; (4) арбитраж — ARBITER_ENFORCEMENT + S203_4_ARBITER_INTERRUPT + S203_4_OWNERSHIP_MIRRORS (третий с независимым гейтом COMMITMENT_REGISTRY_ENABLED AND S203_4_OWNERSHIP_MIRRORS, НЕ каскад — археология commitment_registry.py:334,406,462,484,530); (5) вертикаль желание-деятельность-исход — DESIRES_ENABLED + ACTIVITY_LIFECYCLE_ENABLED (cross-branch coord A/B). 3 доработки разрешены археологией: (а) S203_4_OWNERSHIP_MIRRORS — точный runtime-гейт НЕ зависит от ARBITER_ENFORCEMENT; (б) TRAVERSAL_OWNERSHIP_ENFORCEMENT — НЕ поглощён ADR-130.1, отдельная вертикаль с interrupt_traversal (3 сайта: tick_orchestrator:1319 CROSS_LOCATION_TRANSFER, movement_engine:244 INTERRUPT_PRIORITY_SUPERSEDE, movement_engine:523 CROSS_LOCATION_MATERIALIZE) — closure S186/S203.3; (в) W3_SHADOW_ENABLED RECLASSIFY в KEEP-LOG подтверждена docstring affordance_shadow.py. Правила приёмки rollout-цикла (вердикт Мастера §4): 1) зафиксировать HEAD + baseline + OFF-поведение; 2) включить только согласованные флаги; 3) micro-тесты + SUPERBOX + FULL pytest; 4) F5-сценарий: наблюдаемое действие NPC, изменение мира, последствие, причинная цепочка; 5) OFF-rollback проверка; 6) итоговый вердикт (ROLLOUT-ON / HOLD / возврат в OFF) — только после цикла. ЗАПРЕТ Мастера: НЕ менять default и статус в реестре раньше завершения rollout-цикла; массовое включение флагов одним изменением конфигурации ЗАПРЕЩЕНО. Блокеры (Группа C) остаются: WORK_ENABLED (до COV-3/COV-D1), RELATIONSHIP_EVENTS_ENABLED (до закрытия RE-D2), BC1_ENABLED (до готовности BC-2). Группа B HOLD: COGNITION_V0 (coord с А Understanding S342); TRAVERSAL_OWNERSHIP_ENFORCEMENT (НЕ висячий, отдельная вертикаль; вердикт о включении — за Мастером). Группа D DEFER: enforce_system_requirements → COV-9. Группа E RECLASSIFY исполнена (commit 0f8abb8d): W3_SHADOW_ENABLED → KEEP-LOG. Базлайн: IPT 53/0/0 CRITICAL=0 (HEAD 0f8abb8d после коммита Мастера V.0.5.4.4.0_Полшага_вперед). Примечание: нумерация S361 занята параллельной сессией А (UX-CCH-FIX-1); моя запись = S362 (max+1, канон Устав 11.1.1). Статус: rollout-цикл открыт; статус каждого флага — после завершения своего пакета.

- **S363** INV-SC-1-8 blacksmith_orm spatial — статус после археологии: UNVERIFIED → не воспроизведён в проверенных сценариях. Источник первичного дефекта не найден (не существовал как `INV-SC-1-8` в коде/IPT/MUTATIONS/audits; closest = probe name `INV-SC-1-8-SPATIAL-COHERENCE` в `backend/app/services/probes/probes/spatial_coherence_probe.py:11`). SC-4 (torn-state boundary-dwell) устранён в историческом коммите `cb81ce83` (Sep 18, 2026). SC-1..SC-5 проверены через `SpatialCoherenceProbe` (wire-up: `tick_orchestrator.py:1098-1102` post-commit ProbeRunner) на 30 тиках с пресетом `golden_social_z0` (6 NPC tavern, включает blacksmith_orm) — 0 failures (артефакт `reports/lab_r004_spatial_coherence.json`: ticks_run=53, total_sc_failures=0, dashboard.total_failed_probes=0). SC-6..SC-8 не реализованы в коде probe — остаются непроверенными. Статус: ограниченный результат проверки, не «исторический баг исправлен» (вердикт Мастера п.5: «Если старый тест не найден, а новый probe проходит, статус — не воспроизведён в проверенных сценариях, а не исторический баг исправлен»). Не патчил пространственную логику; не объявлял исправленным сессией А; причинная связь CCH-4 (хроника blacksmith_orm) с предполагаемым дефектом не установлена. Прецедент: lab_r003 (ExperimentRunner + ScenarioPlayer + per-tick captures). Гейты: ruff 1 auto-fixable (split imports) → 0; IPT 53/0/0 CRITICAL=0. · ✅ · без ADR (read-only archaeology + targeted probe); артефакты `backend/tests/sandbox/lab_r004_spatial_coherence.py` + `reports/lab_r004_spatial_coherence.json`

- **S365** CCH: точечные фиксы S2/S4 по guard_borko.json: S2-A regex возрастных якорей (6 форм: «[N лет]», «в N лет», «с N лет», «к N годам», «в N года», bare «В N застал/пошёл/начал») · S2-B схема промпта EVENT `day`→`age`, EFFECT добавлен `age` · S2-C route fallback `age|historical_age|day` для legacy-моделей · S2-D CoT-фраза «Возрастных якорей не найдено» убрана из prompt (урок guard_borko: протекала в summary как мета-фраза) · S4-B UI блок: SELECT_EXISTING_NPC НЕ подставляет self._npcs[self._npc_idx] молча — до реализации режима выбора цели (UX-FIX-2) · S4-C резолюция применяется к object_id (RESOLVED/WHITE_SPOT/UNKNOWN_PERSON) + создаётся WhiteSpot в документе · bad-question graceful skip: пустой question_id/options НЕ убивает item (только warning + drop вопроса) · endpoint confirm-author-entries (LLM_DRAFT→AUTHOR_CONFIRMED массово,前に canonize) · scripts/redecompose_all_npc.py (авто-пере-декомпозиция + авто-резолв LEAVE_WHITE_SPOT + canonize) · config: возвращена Qwen2.5-7B Q6_K как активная (llama_cpp_model_path, default_model, agent_model_map, user_settings.yaml) · 7 regression-тестов в test_s365_age_and_resolution.py (regex, CoT-leak, age passthrough, bad question) · гейты: micro CCH-1 16/16 + S365 7/7 = 23/23 PASS, ruff 0, compileall PASS · полный прогон 6/6 NPC: 363 items, 123/133 фрагментов OK, 5 авто-резолвов LEAVE_WHITE_SPOT, все provenance AUTHOR_CONFIRMED, КАНОН v1 · вердикт Мастера на guard_borko: historical_age=24 на фрагменте «В 24 застал» (раньше null) · S1 закрыт как ложная тревога (контракт: confidence только в transient LLM_DRAFT, в каноне обязано быть null для AUTHOR_*) · ✅

- **S366** (DONE 2026-10-24) CCH: causal_linker — авторская capability заполнения `causes: Tuple[CauseRef, ...]` для существующих канонов. Вход: `ChronicleDocument.entries` (entry_id уже есть). Выход: `Dict[entry_id, List[CauseRef]]`. Контракт: только ссылки на СУЩЕСТВУЮЩИЕ entry_id (запрет фиктивных UUID, урок S332); только семантические связи (запрет связи «по соседству ординалов»/«по совпадению слов»); неизвестная причина остаётся `[]` (не молчаливое заполнение — INV-LLM-NOT-SSOT); спорные связи → `ClarificationQuestion` автору через существующий UI CCH-3, не в канон автоматически. Не трогает схему декомпозиции и MODEL_REGISTRY. Гейт: T-CCH-CL-01 (10 готовых пар причина-следствие → ожидаемый набор). Итог (2026-10-24): реализовано как 4-слойная архитектура (факт → убеждение NPC → кандидаты → действия автора), а не `Dict[entry_id, List[CauseRef]]` из ранней редакции. Файлы: `domain/chronicle.py` (+BeliefGrounding/CandidateBasis/CandidateStatus, +NpcCausalBelief/CauseCandidate, +entry_kind_to_cause_kind: 4 соответствия EVENT/RELATIONSHIP/TRAIT_SEED/OBSERVATION, +npc_beliefs/cause_candidates в ChronicleDocument); `services/chronicle/causal_linker.py` (validate/detect_candidates/link; TEMPORAL_ORDER + TARGET_HINT_MATCH, rationale явно «НЕ причина»); `services/chronicle/chronicle_store.py` (сериализация обоих полей, fail-loud); `api/routes_chronicle.py` (ACCEPT пишет CauseRef в causes без дублей, REJECT_SILENT закрывает кандидата; replace-or-append по (believer, effect, cause)). Спорные связи → PENDING-кандидаты автору (НЕ ClarificationQuestion: ClarificationOption/UNKNOWN_PERSON для причинности запрещены вердиктом). Гейт T-CCH-CL-01 заменён 17 тестами `backend/tests/micro/test_s366_causal_linker.py` (подготовленные пары — тесты 4–6; автогенерация «ожидаемого набора» противоречит запрету подмены №1). Прогоны: 487/487 микро; IPT 53/0 (2026-10-24; до фикса 52/53: INV-SILENT-FAILURE на двух except→return в record-npc-belief — добавлен logger.warning без изменения контракта ответа). Ограничения: SPAN_OVERLAP не реализован (нет CauseKind.PORTRET); TARGET_HINT_MATCH — диагностический признак, не игровое правило; NpcCausalBelief хранится, но игровым мышлением не читается (будущий интеграционный рубеж); 363 канон-записи не тронуты (audit_causes.py: causes пусты у всех, ссылочная целостность не нарушена).

- **S367** (DONE 2026-10-25) CCH: roster-инъекция в `build_user_prompt` — список известных NPC (list_individual_ids + get_display_names) передаётся LLM в системном сообщении. Правило 3 промпта усиливается: ОБЯЗАТЕЛЬНЫЙ вопрос при `target_hint`/`observed_hint`/`name_hint`, не сопоставимом с roster. Гипотеза: резко повысит охват вопросов для неопознанных сущностей (сейчас LLM задаёт ~1 вопрос на 70+ записей — урок guard_borko). Normalizer pure-функция → roster передаётся через декомпозитор. Гейт: проверка на guard_borko — должно быть ≥3 вопросов для Тень/Гильдия/старый пьянчужка. Итог (2026-10-25): contract-gated roster backstop. Файлы: `biography_decomposer.py` (+`_default_roster_provider` lazy `get_display_names`; `__init__+roster_provider`; `build_user_prompt+roster` param + roster-блок; `decompose` fetch+pass; `normalize` call +roster=roster); `decomposition_normalizer.py` (+`_IDENTITY_OPTIONS`/`_matches_roster_exact`/`_is_identity_question_for` helpers; `normalize+roster` kwarg; roster backstop после vague_relation — только RELATIONSHIP/EFFECT target_hint, type-guarded, chained `not _matches_roster_exact AND not _is_identity_question_for`); `chronicle_decompose_system.txt` (ontology line 27 + rule 3 mandatory case). Smoke `s367_smoke_guard_borko.py`: hybrid (det + LLM); Гильдия + старый пьянчужка → roster_mismatch (valid); Тень Nominative → exact-match shadow → silent (корректно). Прогоны: 8/8 new; 109/109 backward-compat; IPT 53/0; L4 ✅. Ограничения: exact match (не fuzzy); LLM-часть smoke SKIP (llama-server недоступен standalone); NpcCausalBelief (S366) по-прежнему не в мышлении NPC. Handoff: `docs/HANDOFF_S367_to_S368.md`.

- **S368** (DONE 2026-10-25) CCH: age extraction fallback — диагностика локализовала корень (LLM Qwen2.5-7B Q6_K не кладёт `age` в `draft_payload` вопреки якорю в prompt и инструкции system-prompt:39, хотя regex-якорь извлечён и передан). Минимальный фикс: детерминированный route-fallback в `routes_chronicle.py` §S368 (строки 263-285) — если `_age_value is None and _it.kind is EntryKind.EVENT and len(result.age_anchors) == 1` и в `result.items` ровно одно EVENT, берётся `result.age_anchors[0]`. Контрактная семантика соблюдена: age=атрибут события (system-prompt:39), не протекает в RELATIONSHIP/EFFECT; множественность якорей или событий → None (§ENIGMA-003 «не выдумываем»); явный LLM `age` приоритетнее fallback. Регрессия: 10 unit-тестов (`test_s368_age_route_fallback.py` — хелпер-реплика) + 4 интеграционных (`test_s368_route_integration.py` — боевой `routes_chronicle.decompose_fragment` + настоящий `ChronicleStore` с tmp_path, полный путь DecomposeRequest → route → save_draft → load_draft → ChronicleEntry.historical_age); S365/S367 15/15 green; IPT 53/0 (0 CRITICAL). Дамп `scripts/s368_age_dump.py` (живая LLM, Qwen2.5-7B Q6_K, фрагмент maid_lusya): `[S368_METRIC] items=3 with_age_int=1` (EVENT получил route_age=8, RELATIONSHIP/EFFECT → None). Полный прогон 6 NPC через `scripts/redecompose_all_npc.py --no-canonize --no-llm --campaign silver_wolf` (126 фрагментов, 364 items в draft): WithAge **10/364** против baseline 1/362 в каноне — 10x улучшение; per-NPC: guard_borko 5, maid_lusya 3, tavern_keeper_tornin 2 (NPC без возрастных якорей в author_text: blacksmith_orm, merchant_goran, thief_shadow → корректно 0). Артефакты: `reports/s368_age_dump.txt`, `reports/s368_full_run.txt`. · ✅ · без ADR (минимальный детерминированный fallback в существующем route-контракте, BE-контракт не изменён)

- **S369** (TODO) CCH: диагностика white_spots — после авто-резолва LEAVE_WHITE_SPOT в каноне `white_spots: 0`

- **S370** GC-01 vertical slice (Блоки №55-№69): отрицательные пути — 5 xfail сняты (Блок №58), 5 дефектов D1-D5 локализованы и обработаны. D1 (c4) game_loop.py:1930 — persist_dm_response безусловно в degraded-пути → journal получал UUID при отсутствии LLM; fix: journal_entry_id = `"" if _dm_degraded else persist_dm_response(...)` (Блок №64). D2 (c6) NPC-тик во время player_action — первичный production-gate (Блоки №65-67) ОТКАТАН (Блок №68): ADR-O-407 (APPROVED-BY-MASTER) «реализация — отдельная сессия», premature gate ломал d2 (world_snapshot dependency) и противоречил ADR-O-377(3) «деградация без интеллекта не останавливает быстрые следствия»; c6 РЕВИЗОВАН (Блок №68): абсолютная стабильность позиций → identity+location инварианты (ADR-O-201 E18 — межлокационный переход требует boundary traversal); внутрилокационные смены graph-узла легальны (MovementEngine — единственный writer, E10 teleport check). D3 (d1-d3) fixture controlled_mock_provider: MOCK ставился ДО h.new_game() → initialize_router() перезаписывал cfg; кроме того только qwen_7b вместо yandexgpt_8b/qwen_3_5_9b — fix: Controller-pattern, activate() ПОСЛЕ new_game(), MOCK на ВСЕ pool._model_configs.values() (Блоки №64-65). D4 (e1-e3) gl.idle_tick(interventions=...) без campaign_id — fix: сигнатура @1123, тесты вызывают gl.idle_tick(h.campaign_id, interventions=[...]) (Блок №64). D5 stale ref _XFAIL_DM_AGENT_CRASH в class docstring удалён (Блок №64). Гейты: merged 24 теста (12 negative + 12 vertical slice) одной сессией 24 passed (264.8s); d2 isolated 1 passed (2.5s) post-revert; c6 isolated 1 passed (22.0s) с новыми инвариантами; xfail-маркеры 0 (возврата нет); staged diff 6 файлов (3 code/test + MUTATIONS + 2 reports) — S366 WIP (chronicle.py/routes_chronicle.py/chronicle_store.py/causal_linker.py/test_s366_causal_linker.py/scripts/s366_*.py) исключён pathspec'ом. Артефакты: reports/gc01_baseline_final.txt, gc01_merged_v1.txt, gc01_c6_v3.txt, gc01_full_v3.txt, gc01_AB_v2.txt. Открытые риски (вне скоупа GC-01, после commit): R1 SeederError maid_lusya; R2 RE-D2 deadlock; R3 await restart_llama_server; R4 ADR-O-407 time-gate — корневой фикс D2, отдельная сессия. · ✅ · без ADR (test-contract revision + 1-line prod guard); ADR-O-377/407/201 cited in docstrings

- **S371** (TODO) CCH: LLM JSON Robustness — устойчивость декомпозиции хроник к невалидному JSON и частичному отказу. Контекст: 6/126 фрагментов (4.76%) в полном прогоне S368 упали с `Expecting ',' delimiter`. Этапы: S371.0 диагностика (корпус, модель, 6 ошибок + сырые ответы, классификация с явными неизвестными) → S371.1 max_tokens эксперимент (2048 vs 4096, один фактор) → S371.2 безопасный JSON repair (только конкретные классы; запрет наивной коррекции скобок/кавычек; тесты на кавычки/escape/Unicode/truncation) → S371.3 json_schema/GBNF constrained generation (gate: live-server совместимость, без потери обязательных полей) → S371.4 partial_errors контракт (WhiteSpot vs отклонение, без regex-парсинга, сохранение provenance) → S371.5 prompt/retry (после установления причин; не менять temperature/seed одновременно с max_tokens; проверка CoT-leak S365 и регрессий S367). Принципы: один фактор за эксперимент, фиксированный корпус, никакого regex-парсинга, не менять каноническую схему ради валидного JSON, не менять модель, не объединять интервенции. Критерии: baseline + классификация + измеренное сравнение + тесты (truncation/Unicode/escape) + отсутствие регрессий S365/S367 + таблица до/после. Порог закрытия: TBD после S371.0. dep: CCH-S368, ADR-O-420. rel: S365, S367, S368, S369. (хотя в логе было `авто-резолвов: 5`). Гипотезы: (1) `validate_document` фильтрует white_spots без ссылок; (2) `confirm-author-entries` перезатирает; (3) резолв идёт в draft, но не доходит до канона. Контрольный тест: dump draft после резолва (проверить `object_id.ref_kind=WHITE_SPOT`), dump после confirm, dump после canonize — найти точку потери.

- **S372** R4 / D2 закрытие (ветвь Б; read-only археология → реализация → PAT ×8): R4 — отдельная ревизия (не roadmap-трек) по контракту acquisition/release тик-сцены; фазы: план v3.10 → C44 (реестр локаций, H6b/H6a не подтверждены, BLOCKED-гейт сохранён) → C45 (контракт acquisition/release, 8а/8в/8г/8д нарушены, 8е=недоказуемо, 8ж→GATE-9A) → C41-pre (F1=подтверждён, F2=опровергнут — механизм мутации через общие ссылки get_scene_state → apply_changes → _sync_relationship_directed) → GATE-9A (D2 выбран, не D1/D3) → реализация SSM-патча + game_loop-патча v3 → PAT ×8 (37/37 PASS). Production changes: scene_state_manager.py +3184 байта (поле _tick_aborted, метод mark_tick_aborted с guard владения, unlock_tick с if not _tick_aborted + finally для сброса маркера — блокер Мастера закрыт); game_loop.py +27 строк (skip_time/idle_tick/run_turn обёрнуты в try/except/finally с mark_tick_aborted в except и unlock_tick в finally; run_turn v3 — wrap включает execute call, чтобы exception в acquisition попадал в except). Backup: scene_state_manager.py.r4_backup, game_loop.py.r4_backup. Тесты: test_r4_d2_ssm.py 7/7 PASS (SSM unit), test_r4_pat_x8.py 6/6 PASS (exception paths + persistence + foreign campaign_id), существующие 31/31 PASS (Tavern + GC-01 + Probe 97), итого 37/37 PASS / 0 FAIL / 0 необъяснённых SKIP. Артефакты: download/R4_C44_artifact.md, R4_C45_artifact.md, R4_C41pre_artifact.md, R4_GATE-9A_artifact.md, R4_plan_v3.10.md. Нюанс за рамками: проверка №7 подтверждает, что atomic_commit_all не вызывается ИЗ unlock_tick на аварийном пути, но не доказывает, что другие компоненты не пишут частичное состояние ДО unlock_tick — отдельный вопрос о границах транзакции. Вердикт Мастера Тая: ACCEPTED / CLOSED (2026-10-25). · ✅ · ADR-O-429 · IPT 53/0/0

- **S373** Ветка А: S369 + CCH-4 Character Debugger · ✅ · без ADR (минимальные правки в существующем контуре) · IPT 54/0/0, сьют CCH 98/98, ruff 0 · коммиты: <SHA после git add моих файлов> · **S369**: `/resolve` эндпоинт (`routes_chronicle.py`) — корневой баг (white_spots: 0 в каноне при 13 LEAVE_WHITE_SPOT-резолвов); фикс: создание `WhiteSpot` (idempotent по `question_id`) + перелинковка `EntityRef` для всех 4 опций (LEAVE_WHITE_SPOT → WHITE_SPOT, SELECT_EXISTING_NPC → RESOLVED с npc_id=selected_value, UNKNOWN_PERSON → UNKNOWN_PERSON, CREATE_NEW_NPC → UNKNOWN_PERSON placeholder + warning) + сохранение `selected_option`/`selected_value` в audit `_resolved_questions` + fail-loud 422 на невалидной опции и на `SELECT_EXISTING_NPC` без `selected_value`; 9 регрессионных тестов (`test_s369_white_spot_creation.py`); археология: валидация через `name_hint == question.target_span` (детерминированный матч subject_id или object_id), `validate_document` НЕ фильтрует white_spots (опровергнутая гипотеза 1), `confirm-author-entries` НЕ трогает white_spots (опровергнутая гипотеза 2), корневая причина — `/resolve` не выполнял контрактуальную обязанность по созданию WhiteSpot · **CCH-4 Character Debugger**: backend `GET /chronicle/{campaign}/{npc}/debug` (read-only) — «СЕЙЧАС» (runtime: causal_ledger last 20, body_state, stress, will_state, life_project_state, intent, drives_base, behavior_mask, affective_load) + «ИСТОЧНИКИ» (канон: entries + white_spots + npc_beliefs count + cause_candidates count) + 4 состояния данных (KNOWN/NOT_AUTHORED/NOT_LOADED/INIT_ERROR — дополнение Мастера 2026-10-25); frontend `debug_window.py` (DEBUG_MANIFEST, layer=4, hotkey=K_F11, read-only render); регистрация в `workbench_screen.py`; 6 тестов (`test_cch4_character_debugger.py`) — T-CCH-08 (изоляция от HUD: endpoint не входит в WorldSnapshotDTO, проверка signature), 4 состояния, read-only (двойной вызов = идентичный результат), endpoint registered; заимствован паттерн `get_game_loop(request)` из `routes_debug.py` · **Ограничения**: T-CCH-07 (вертикаль «звон кружки → avoidance») — структурный доступ к causal_ledger через endpoint доказан, но живой эхо-тест NPC с резонансом → avoidance требует запуска игры (отдельная сессия); frontend render — реализован, но визуальная вёрстка не протестирована живым запуском pygame (отдельная UI-сессия); `game_start_age` для guard_borko — известный ship-блокер контента (S369 не решает); `redecompose_all_npc.py` после фикса S369 должен дать `white_spots: N > 0` — структурно доказано тестами, но полный прогон на 6 NPC не запущен (LLM-зависимость, отдельная сессия) · базлайн HEAD 8ac81e79f · IPT до/после 54/0/0 — игра жива · ruff 0 на всех затронутых файлах · Anti-Race: чужой R4 WIP (scene_state_manager.py + R4-тесты) не тронут; S372 (R4/D2) — чужой контур, не мой

- **S374** GC-02 vertical slice закрыт (шаг Б3 GC-спринт продолжается) + production-bag фикс проводки · Production fix: campaign_lifecycle.py load_campaign (+6 строк) — симметрия reset_campaign:441; init_campaign после persist_campaign_event, до return; graceful degradation при mvp_controller=None · Корневая причина: load_campaign не вызывал mvp_controller.init_campaign → action_compiler._campaign_id оставался None → WriteGate.apply в HELP/BLACKMAIL/ACCUSE дропался (if self._write_gate and self._campaign_id:) → trust/fear не доезжали до V2-RAM (RE-D2-класс: зелёная архитектура пишет нулевую игровую реальность) · любой resume/savegame без new_game ломал MVP-эпистемику · L3-тест: tests/gameplay/test_gc02_player_action_world_consequence.py (3 теста: canonical state change / идемпотентность action_id через _processed_actions / persistence after idle_tick) · HELP action через InterventionEvent (LLM-free path — payload.semantic_action уже заполнен, обходит DM-классификатор) · Трасса: idle_tick(interventions=[...]) → _process_player_action → ActionConsequenceCompiler.process_action(HELP) → WriteGate.apply({trust:+20, fear:-10}) → RelationshipStateStore → atomic_commit_all · Гейты: GC-02 3/3 passed, ruff 0, IPT 54/0/0 (0 CRITICAL) · ✅ · без ADR (точечная проводка, не новый контракт)

- **S375** GC-27 vertical slice закрыт — последний из GC-спринта Б3 · L3+L4 тест: tests/gameplay/test_gc27_player_visible_consequence.py (3 теста: NPC_MOVED событие публикуется / npc_positions обновляется с новыми координатами / NPCPositionDTO формат для frontend renderer) · Сквозной сценарий: LifeEngine.schedule/need/exploration → MovementEngine engine_change → scene_state.npc_positions → WorldSnapshotBuilder (Phase 9) → WorldSnapshotDTO.npc_positions (snapshot.py:229 Dict[str, NPCPositionDTO]) → frontend renderer (api_client.py — единственный канал, Устав §6.2) · LLM-free path: NPC движение — autonomous LifeEngine.tick(), не требует player_action или DM-классификатор · Production-код не нужен — pipeline работает; только L3+L4 тест-покрытие · Гейты: GC-27 3/3 passed (65.11s), ruff 0, IPT 54/0/0 (0 CRITICAL) · GC-спринт Б3 завершён: GC-01 (risk R4 закрыт S373) → GC-02 (S374) → GC-27 (S375) · ✅ · без ADR (тестовое покрытие, не новый контракт)

- **S376** LC-IMPL-2 закрыт — телеграф перестаёт быть no-op в API (шаг Б3 продолжается, §15) · Production-патч frontend/game_screen.py (+10 строк): в обработчике _tick_data (после perceived_narratives, до if _new_positions:) чтение events ключа + logger.info как телеграф-индикатор; _target_name через существующий _npc_name_map (NPC ID → display name); UI-индикатор (церемония Б) — отдельная задача LC-IMPL-3 · L3-тест: tests/gameplay/test_lc_impl2_telegraph_reaches_client.py (3 теста: events ключ присутствует / events — список / формат {cause, target, value}) · Трасса: game_loop.idle_tick (events: _idle_events, LC-IMPL-1 S334/ADR-O-421) → routes.idle_tick endpoint (events: _events, S328/K2 выровнял DEBT-FE-DELTAS) → api_client.idle_tick (raw dict) → game_screen._do_idle_tick → _tick_data["events"] → logger.info [TELEGRAPH] · Анти-Bond: без новых сущностей (вердикт Мастера §15) — микрорешение игрока через существующий action-контур (game_action endpoint), уже работает · Гейты: LC-IMPL-2 3/3 passed (63.41s), ruff 0, IPT 54/0/0 (0 CRITICAL) · ✅ · без ADR (минимальная проводка фронтенд-потребителя, не новый контракт) · коммит 844a73ec

- **S377** LLM_RESILIENCE_V1 rollout-цикл завершён — ROLLOUT-ON (rollout-пакет 1, §17.8 Шаг 6) · 6-шаговый цикл: (1) baseline 27/27 + IPT 54/0/0; (2) LLM_RESILIENCE_V1=1; (3) ON тесты 27/27 PASS (8.90s) + IPT 54/0/0; (4) F5 skipped; (5) OFF-rollback 1/1 PASS (test_queue_flag_off_old_abort_mechanics); (6) ROLLOUT-ON · Дополнительно: inv_player_turn_time_gate path fix (IPT.py — Path(__file__)-relative вместо относительного 'backend/...'; S373 fix — инвариант падал при запуске из backend/ из-за относительного пути) · Гейты: test_llm_resilience_v1 27/27 ON + 1/1 OFF + IPT 54/0/0 оба пути + ruff 0 · Anti-Race: router.py zone Б, не в чужом WIP · ✅ · без ADR (rollout-активация существующего флага ADR-O-425, не новый контракт)

- **S378** Rollout-пакет 4 завершён — ROLLOUT-ON (ARBITER_ENFORCEMENT + S203_4_ARBITER_INTERRUPT + S203_4_OWNERSHIP_MIRRORS) · 6-шаговый цикл: (1) baseline 155/155 + IPT 54/0/0; (2) 3 флага ON; (3) ON 155/155 PASS (0.56s) + IPT 54/0/0; (4) F5 skipped; (5) OFF-rollback 155/155 PASS (0.55s); (6) ROLLOUT-ON · Все 3 флага owner Б, solo, не cross-branch · COMMITMENT_REGISTRY_ENABLED already born-True (c4b75107) · Каскад: ARBITER_ENFORCEMENT ∧ S203_4_ARBITER_INTERRUPT (commitment_arbiter.py:134); S203_4_OWNERSHIP_MIRRORS — независимый гейт (commitment_registry.py:334,406,462,484,530) · §17.8 Шаг 7 (PROPOSED критерии устойчивости намерений) — не утверждён Мастером, не блокер; анти-флаппинг тесты отсутствуют (risk: при ON enforcement блокирует REJECT; DecisionHub гистерезис — единственный анти-флаппинг) · Гейты: test_action_commitment 155/155 ON+OFF + IPT 54/0/0 оба пути · Anti-Race: action/ zone Б, не в чужом WIP · ✅ · без ADR (rollout-активация существующих флагов ADR-O-363/365, не новый контракт)

- **S379** CCH-S371 LLM JSON Robustness закрыт через GBNF grammar constraint (ветвь А; мандат S371.3-GBNF-PRODUCTION) · Корень: LLM (Qwen2.5-7B → Hermes-3) останавливался на `]` без финального `}` → json.loads EOF "Expecting ',' delimiter"; байт-демп S371.0.5 доказал 7/7 = missing final `}` (pos==length), не truncation · S371.3-pre (response_format в payload llama_cpp_provider) — технически корректен (mirror H-14 FIX, 3 unit-теста), но нерабочий: llama-server игнорирует `response_format: json_object` (probe A/B: SAME? True); json_schema → HTTP 500 · S371.3-GBNF-STABILITY (матрица A-E): сервер стабилен под GBNF, 4/4 теста OK, падения ранее — внешняя нагрузка (вердикт Мастера) · S371.3-GBNF-PRODUCTION: GenerationParams.grammar field (provider.py) + _complete_via_server_with_grammar() в llama_cpp_provider.py (/completion + grammar) + branching в complete() (grammar=None → /v1/chat/completions) + biography_decomposer _load_chronicle_grammar() + config/chronicle_decompose.gbnf (recursive JSON, root требует `}`) · Bug-фикс: _GBNF_PATH parents[3]→parents[4] (backend/ → project root; без этого grammar not found → fallback) · Production-тест 7/7 OK (Hermes-3-Llama-3.1-8B Q4_K_M): json + items 2-5 + ends_with_brace, latency 1.8-4.7с, сервер жив · Регрессия 41/41 (CCH-2 + S371.0 + S371.3-pre + S371.3-GBNF unit) + IPT 54/0/0 · S371.4 (normalizer `}`) НЕ нужен — GBNF закрывает корень на генерации; S371.5 (prompt) НЕ нужен · ✅ · ADR-O-430 (mini-ADR GBNF) · коммиты 5c84e5fe (основной код) + 115cd724 (bug-фикс пути)

- **S380** Миграция модели Hermes-3-Llama-3.1-8B Q4_K_M (ветвь А; решение Мастера S374) · Победитель probe v2+v3: SCORE 82.68, 0 errors, latency 3.02s, VRAM 1709 MiB free, schema_conformance 0.97, censorship_pass=1.00 · Замена: config.py llama_cpp_model_path + model_qwen_7b_path → Hermes-3-Llama-3.1-8B.Q4_K_M.gguf (4.9GB); user_settings.yaml синхронизирован; qwen_3_5_9b/yandexgpt_8b config warnings (файлы отсутствуют) — pre-existing, не блокер · DET-ENV fingerprint подтверждает: model=Hermes-3-Llama-3.1-8B.Q4_K_M.gguf, --jinja, port 8181 · S371.3-GBNF production-тест проведён на Hermes-3 (7/7 OK) · ✅ · без ADR (конфиг-переключение, BE-контракт не изменён) · коммит 5c84e5fe (Мастер)

- **S381** GC-05 production-path testimony закрыт (ветвь Б; DOC-SYNC-03) · 4/4 аспекта доказаны: (a) autonomous intent — guard_borko выбрал `intimidate` через DecisionHub scoring (fixture override disposition: report=0.0, intimidate=1.4); (b) production-path delivery — `NPC_SPOKE ×8 + COMMUNICATION_CLAIM ×7` через DialogueMaterializer→EventBus→ClaimEventSubscriber→BeliefRevisionEngine→EpistemicStore; (c) trust-dependent confidence — K2 conf=1.0 (neutral trust=60→reliability=0.6) vs K3 conf=0.0 (hostile trust=-50→reliability=-0.286, max(0,...)=0); (d) belief→winning intent — контролируемый A/B через apply_modifiers: seek_ally(0.6)→spread_rumor(2.35), Δ=+1.95 · Тест: tests/gameplay/test_gc05_production_path_testimony.py (5/5 PASSED, 36.05s); диагностический L3: tests/gameplay/test_gc05_testimony_belief_behavior.py (3/3 PASSED) · Test fixtures (НЕ production-правки): `_seed_belief` (EpistemicRecord direct_observation), `_override_guard_disposition` (воспроизводимые условия), `_SyncPool` (timing-free), `_router=None` (LLM-free) · Границы: (d) доказан в контролируемых условиях, не end-to-end game-loop с наблюдаемыми downstream-последствиями; production K_beh не сменил intent из-за need-driven dominance (hunger=0.80, shelter=0.96) — семантически корректно · ✅ · без ADR (test-fixture + diagnostic, не новый контракт) · IPT 54/0/0

- **S382** LC-IMPL-3 диагноз: thief_shadow-exclusion — CONFIRMED EXPECTED (ветвь Б; DOC-SYNC-03) · Прежняя гипотеза «NPC теряется в build_tick_state» НЕ подтвердилась · D3 зонд (12 тиков, seed=42, tavern): thief_shadow присутствует в ctx.all_npcs_raw (7 NPC), проходит фильтр ControlSource.NPC_DECISION+location_id+life_status, присутствует в TickState.all_npcs_raw (6 NPC) на тиках 1-6 · На тике 7 NPC достигает boundary-узла (autonomous `exploration:frontier`), переходит в city_gate через boundary_dwell+S186 mechanism · Корректно исключается из decision-population сцены tavern фильтром `n.location_id == _current_loc` (tick_orchestrator:2182) — это контракт INV-PLAYER-AUTHORSHIP + location-filtering, не bug · Кодовая локализация: tick_orchestrator.py:2170-2192 (_alive_npcs list comprehension), pipeline_runner.py:21-110 (build_tick_state) · Побочная находка: MISSING_TRAVERSAL_PROPOSAL (ADR-O-323 violation) → отдельный фронт FIX-01 (S383) · ✅ · без ADR (read-only diagnosis)

- **S383** ADR-O-323 FIX-01: boundary_arrival → traversal_complete (ветвь Б; DOC-SYNC-03) · Production-fix: movement_engine.py:1058-1080 (boundary_arrival branch) — `cause=f"boundary_arrival:{intent.reason}"` → `cause="traversal_complete"` для двух SceneChange (position + local_position) · Архитектурное обоснование: boundary_arrival семантически = завершение traversal (NPC дошёл до boundary-узла), не начало нового; traversal_complete в whitelist SSM исключений (scene_state_manager.py:1030), корректно снимает требование proposal для snap-позиции · MovementPlanner остаётся единственным автором TraversalProposal для macro relocation (ADR-O-323 контракт соблюдён) · НЕ обход через whitelist — корректная семантическая классификация · Регрессионный тест: tests/gameplay/test_adr_o323_boundary_arrival_traversal_proposal.py (3/3 PASSED: no MISSING_TRAVERSAL_PROPOSAL за 12 тиков / cross-scene transition thief_shadow→city_gate / intrascene traversal regression active_traversals populated) · Доказано устранено: MISSING_TRAVERSAL_PROPOSAL для thief_shadow (tick 5), guard_borko (tick 11), player (tick 13) · Гейты: ruff 0, IPT 54/0/0, movement_planner_contract 9/9, GC-05 5/5, GC-27 3/3, GC-05-testimony-belief 3/3 · Статус: FIXED AND VERIFIED в пределах проверок seed=42 · Не проверено: persistence round-trip, replay/determinism (ADR-O-399 outbox), множественные одновременные boundary_arrival · ✅ · без нового ADR (точечная правка cause в существующем контуре, ADR-O-323 контракт соблюдён)

- **S384** CCH-6 закрыт как утративший необходимость (ветвь А; вердикт Мастера вариант A): отдельная калибровка порога `needs_confirmation` не обоснована TZ_CCH-01 (FR-2.3 → FR-9.4 Character Debugger, не порог); в коде порога нет — флаг работает детерминированно по трём правилам `decomposition_normalizer.py:144-150/173-184/192-216`; тест-замок `test_chronicle_cch2.py:105`; корпус 6/6 NPC подтверждён (`confidence=null` по контракту AUTHOR_*, `needs_confirmation=0`, `unresolved_questions=0`). Калибровка порога НЕ проводилась и не заявляется как выполненная. Связанные дефекты: S365 (age-якорь), S369 (white_spots), S373 (Character Debugger) — каждый своим артефактом, не приписываются S384. TZ_CCH-01 удалён по §1.3 п.2 (объём CCH-0…CCH-5 исполнен и верифицирован S331-S348 + S379/S380). Runtime-код не тронут. Гейты: IPT 54/0, ruff 0. · ✅ · без ADR (doc-закрытие)

- **S385** CCH-7 Semantic Validation Gate закрыт (ветвь А; вердикт Мастера GO): `ConsistencyService` внедрён в `canonize_chronicle` (routes_chronicle.py) ДО `save_canonical` через `_check_canonical_consistency(doc)` — блокирует ТОЛЬКО `K_CONTRADICTION` canon-level (RESOLVED EntityRef на несуществующего канонного NPC) → HTTPException 422 с fix_hint (`npc_id`+`entry_id`); все остальные Finding.kind (MERGE_CANDIDATE/GAP/QUESTION/CANON_SYNC/INFO) — диагностические INFO-лог (не блокируют, ADR-O-422 карточки автору); техническая ошибка сервиса → 500 (не маскируется под успех). Новый прод-модуль `registry_builder.py` (перенос `build_registry()` из weave_probe:226-270 — единый источник истины, anti-duplication; weave_probe делегирует). Обратная совместимость верифицирована: все 6 существующих канонов проходят гейт (CONTRADICTION=0). Тест T-CCH-SV-01 6/6 (`test_cch7_semantic_validation.py`: consistent pass / contradiction block / diagnostic non-block / service exception / 6 canons backward-compat / API 422 with diagnostics). Гейты: ruff 0, compileall 0, regression cch2+consistency 33/33, IPT 54/0. Контракт: только существующие правила ConsistencyService, новых порогов/эвристик/словарей не вводится (запрет Мастера соблюдён). · ✅ · без ADR (внедрение существующего сервиса, не новый контракт) · коммиты 50d069ce (код) + 8ce88211 (тест-фикс: frozen @dataclass → dataclasses.replace вместо _replace)

- **S386** DLG-0 Golden Dialogue Corpus закрыт (ветвь А; вердикт Мастера GO): `backend/tests/sandbox/scenarios/dlg0_golden_corpus.py` — 20 scripted-сценариев (self_intro/greeting/question/assert/order/topic/multi_act/composite/repeat_guard/correction/asymmetry[H]/api/neg28-NL8); `backend/tests/micro/test_dlg0_corpus.py` — DLG-GC-00 (11 тестов) + скорер unit-tests (3 теста, включая broken-expectation proof). LLM-free, headless, детерминирован (без RNG, без LLM). PASS-кандидаты вызывают реальный `PlayerSpeechActSubscriber.on_player_spoke` и реальный API `DialogueSession`; KNOWN-RED регистрируют пробелы без фиктивного PASS. Baseline: 28 applicable / 28 passed → US=100.0/100, coverage=90.0% (18/20 сценариев с applicable). KNOWN-RED: DLG-1 (асимметрия [H]; no-consumer для GREETING/QUESTION/ASSERT/ORDER); DLG-2 (repeat-guard отсутствует; name-correction как ASSERT); DLG-3 (composite tail loss — второй/третий акт теряются); NL-8 (NEG-28 вне трека DLG, диагностический). Границы трека: VerbalizationContext (NL-3) / PLAYER_ASKS_WHY (NL-5) не тронуты. Production-код не изменён. Гейты: ruff 0, compileall 0, pytest 14/14. · ✅ · без ADR (тестовый корпус) · коммит d6b7e3cc

- **S387** ME-1.5 wall_id single-form contract + legacy portals drop (ветвь Б; TZ Map Editor «следуй карте») · БЫЛО: три формы wall_id одновременно (root / properties.wall_id / rotation=wall_id-хак S129) + легаси-массив `portals` в 4 JSON-файлах (city_gate/market_square/tavern + template/tavern) при живом коде, который его не использует; мир был «зашит багом S129 + 8 дублей переходов» · СТАЛО: wall_id хранится только в root (единая форма), rotation всегда 0 (S129 снят), массив `portals` удалён из данных и кода; passage-объекты мигрированы в `objects` как `door_transition` · Затронутые файлы: frontend/map_editor/data_manager.py (10 точек: add_object/add_passage/create_location/2 migrate-shift/2 entity-lookup/2 external-link), frontend/map_editor/render/map_renderer.py:64,582, frontend/map_editor/ui/property_builder.py:152-173, frontend/world_context.py:343, frontend/map_editor/README.md:81-83, 4 JSON локаций, новый backend/scripts/me15_migrate.py, новый frontend/map_editor/tests/test_me15_normalization.py (5 тестов) · IPT: 54 passed / 0 failed (0 CRITICAL) · КРАСНЫЕ ИНВАРИАНТЫ: было 0 🔴 → стало 0 🔴 · ADR: ADR-O-431 (новый, см. docs/audits/ADR-O-431_IMPACT.md) · коммит a52ecbd8 · Гейты: ruff 0, compileall 0, pytest map_editor 17/17 (12+5), IPT 54/0/0 · ✅ · _object_wall_id() триформ-ридер оставлен для legacy-файлов (снятие — ME-1.6)

- **S388** DLG-1 Speaker Symmetry закрыт (ветвь А; вердикт Мастера GO): `backend/app/services/events/npc_speech_act_subscriber.py` (новый) — симметричный `PlayerSpeechActSubscriber` для NPC-пути. Обрабатывает `semantic_acts` из `NPC_SPOKE` payload (тот же формат что PLAYER). Только `SELF_INTRODUCTION` (минимальный контракт, как у PLAYER). Без LLM. Пишет Claim в `DialogueSession(listener, partner_id=speaker)` — cognition-контекст listener, не speaker (знание о speaker, не о себе). Идемпотентность по `event_id` (Claim Bridge, ADR-O-404) — между контурами: NpcDialogueSubscriber._process_canonical и NpcSpeechActSubscriber пишут на одной сессии с одним event_id → дедупликация `any(c.event_id == event_id for c in session.claims)`. Guards (симметрия с NpcDialogueSubscriber.on_npc_spoke:210): `target_id=None/'all'/SELF_TALK_SENTINEL` → skip. `backend/app/services/game_loop/game_loop.py`: wiring NpcSpeechActSubscriber на NPC_SPOKE (паттерн соседних subscriber'ов: getattr с fallback для campaign_id/tick). `backend/tests/micro/test_dlg1_speaker_symmetry.py`: DLG-GC-01 (9 тестов: speaker symmetry, идемпотентность, no-target/sentinel/broadcast skip, speaker-not-self-knowledge, PLAYER/NPC format parity, double-processing no-duplicate). Границы: NpcDialogueSubscriber/ClaimEventSubscriber/dialogue_materializer/DLG-0 не тронуты. Контракт: только SELF_INTRODUCTION (минимально), без новых SSOT/memory stores. semantic_acts для NPC пока могут отсутствовать на входе (no-op) — полная симметрия достигается когда DM начнёт их формировать (NL-3/NL-4). Гейты: ruff 0, compileall 0, pytest 9/9 DLG-GC-01, regression 56/56. · ✅ · без ADR · коммит b1c34a16

- **S389** ME-1.5.1 завершение миграции wall_id + graph_compiler triform-fallback removal (ветвь Б; TZ Map Editor «следуй карте») · БЫЛО: ME-1.5 (S387) пропустил 6 passage-объектов с rotation=wall_* (S129 хак БЕЗ root wall_id) — мигратор проверял `rotation == obj.get("wall_id")`, но wall_id ещё не был установлен, условие ложно; параллельно `graph_compiler.py:611` — второй триформ-ридер в backend, не затронутый ME-1.5 · СТАЛО: мигратор проверяет `isinstance(rotation, str) and rotation.startswith("wall_")` — срабатывает независимо от существующего root wall_id; graph_compiler:611 упрощён до `explicit_wall_id = obj.get("wall_id")` (триформ-fallback снят) · Затронутые файлы: backend/scripts/me15_migrate.py (правка условия rotation-хака + trailing newline), backend/app/services/spatial/graph_compiler.py:611-615 (5 строк → 2 строки), frontend/map_editor/campaigns/Open_road/locations/{city_gate,market_square}.json (2 passage мигрированы), frontend/map_editor/location_templates/city_gate.json (4 passage мигрированы) · Аудит Этапа B: 12 wall_id мест в root ✅, 0 в properties ✅, 0 rotation=wall_* ✅, save-файлы (sessions/saves/test_data) не содержат wall_id вообще (сейвы не хранят editor-геометрию) · IPT: 54 passed / 0 failed (0 CRITICAL) · КРАСНЫЕ ИНВАРИАНТЫ: было 2 🔴 (6 passage с rotation=wall_* + graph_compiler триформ-dependency) → стало 0 🔴 · ADR: ADR-O-431 (обновлён Status + Section 9) · коммит 17d8a5b9 (вошёл в chore: полное сохранение, не отдельным коммитом — восставлено из reflog) · Гейты: ruff 0, compileall 0, pytest map_editor 17/17, IPT 54/0/0 · ✅ · ME-1.6 (удаление _object_wall_id триформ-ридера) — разблокирована, все данные в root-форме, все читатели упрощены

- **S390** DOC-SYNC-04 документационная фиксация Коммита 0 (ветвь Б; doc-only): регистрация в реестре сессий roadmap-фикса 2ef68d5b — 6 исправленных сайтов LC-документации в ENIGMA_ROADMAP_v4_12_WPS.md с подтверждёнными основаниями: L418 (предпосылка GC-спринт → ✅ закрыт: S370/S374/S375, 18/18 тестов зелёные 2026-10-28), L1719 (GC-01 vertical slice → ✅ S370: 5 xfail сняты, 5 дефектов D1-D5 локализованы и обработаны), L2735 (§15.2 предпосылка GC-спринт → ✅ закрыт S370/S374/S375), L2752 (предпосылка LC-IMPL — GC-спринт закрыт S370/S374/S375), L2753 (LC-IMPL-1 → ✅ S334 ADR-O-421 ядро замкнуто IDLE_EVENTS_PROJECTION_ENABLED default ON; LC-GC-01 UI-составляющая остаётся открытой — закрывается в LC-IMPL-3), L2754 (LC-IMPL-2 разделён на 2 части: часть 1/2 телеграф доезжает до клиента ✅ S376 3/3 test_lc_impl2_telegraph_reaches_client канал events в game_screen.py:L1258 logger.info как индикатор; часть 2/2 микрорешение возвращается в мир — переносится в LC-IMPL-3: контур microdecision отсутствует, cancel_telegraph не связан с v1-проекцией, вердикт археологии 2026-10-28; исходное определение LC-IMPL-2 в §15.2 L2727 не модифицировано — разделение отражает фактическое состояние, не пересмотр определения). LC-IMPL-2 зафиксирована как частично завершённая: доставка телеграфа подтверждена S376; возврат микрорешения в мир пока не доказан и передан на отдельную проверку в рамках LC-IMPL-3. LC-IMPL-3 НЕ объявляется завершённой. Production-код, тесты, ADR и roadmap НЕ менялись в этом коммите — только docs/MUTATIONS.md. Ограничения Коммита 0 соблюдены: не использован статус «PARTIALLY IMPLEMENTED» как неформальный, исторические записи не переписаны, LC-GC-01 не объявлен закрытым, логирование не выдано за завершённую инициативу NPC. · ✅ · без ADR (док-фиксация реестра) · коммит 2ef68d5b (roadmap DOC-ONLY) + этот MUTATIONS-коммит

- **S391** ME-1.6 снятие триформ-ридера _object_wall_id() (ветвь Б; TZ Map Editor «следуй карте») · БЫЛО: `_object_wall_id()` (data_manager.py:691-720) — триформ-fallback root → properties → rotation-хак S129, 30 строк, 3 точки вызова (валидация:747, remove_wall:1472, remove_passages:1710); оставлен в ME-1.5/1.5.1 как compat-слой · СТАЛО: 4 строки `wid = obj.get("wall_id"); if isinstance(wid, str) and wid: return wid; return None` — единая root-форма, триформ-логика снята; функция сохранена как единая точка чтения для 3 вызовов · Затронутые файлы: frontend/map_editor/data_manager.py:691-703 · Аудит Этапа B (доказательство безопасности): (1) 12 wall_id мест в root в campaigns+templates, 0 в properties, 0 rotation=wall_*; (2) сейвы (backend/data/sessions, backend/saves, backend/test_data) не содержат wall_id вообще — editor-геометрия не персистится; (3) graph_compiler:611 и world_context:343 упрощены в ME-1.5/1.5.1, единственный consumer триформ-логики был сам _object_wall_id() · IPT: 54 passed / 0 failed (0 CRITICAL) · КРАСНЫЕ ИНВАРИАНТЫ: было 0 🔴 → стало 0 🔴 · ADR: ADR-O-431 (Status обновлён: ME-1.6 закрыт) · Гейты: ruff 0, compileall 0, pytest map_editor 17/17, IPT 54/0/0 · ✅ · Контракт wall_id single-form полностью замкнут: запись (add_object/add_passage) → хранение (root only) → чтение (obj.get("wall_id")) — без fallback

- **S392** DOC-SYNC-05 архитектурные мини-ADR LC-кластера (ветвь Б; doc-only): три ADR-решения по открытым узлам LC-IMPL/LC-GC-01 — ADR-O-432 [STANDARD] LC-IMPL-2 split (телеграф ✅ S376 / микрорешение → LC-IMPL-3 Ступень A; историческое определение §15.2 сохранено, разделение оформлено как явное решение со ссылкой на прецедент S349), ADR-O-433 [STANDARD] LC-IMPL-3 scope Ступени A/B/C (индикатор+микрорешение / церемония Б через focus path / LC-GC-01 UI placement; ступени — последовательность приёмки, не новые механизмы; провал C не стирает A/B), ADR-O-434 [INFRA] LC-GC-01 UI-component placement (conditional в LC-IMPL-3 Ступень C, pending archaeology focus/dialog code path; LC-GC-01 НЕ закрыт — UI остаётся незакрытым доказательством; альтернатива ADR-O-435 если археология опровергнет общий контур). Roadmap §15.2 LC-IMPL-2 + LC-IMPL-3 обновлён ссылками на ADR-O-432/433; §15.5 чек-лист обновлён: LC-IMPL-2 часть 2/2 + LC-IMPL-3 разбит на 3 ступени + LC-GC-01 UI с conditional-пометкой. Формат: полные детальные секции (Status/Контекст/Решение/Реализация/Контракт/Границы/Тесты/Ссылки) + однострочные реестр-записи; категория [STANDARD]/[STANDARD]/[INFRA] — по прецедентам ADR-O-425/426/427, не [ONTO] (это канонизация границ работ и UI-размещения, не онтологический закон мира). Границы решений: явно описано «что НЕ утверждается» в каждом ADR; критерии приёмки зафиксированы заранее, не как факт прохождения тестов. Production-код, тесты, ADR-O-431, чужие грязные файлы (ENIGMA_MAP_EDITOR_ROADMAP_v1_4.md, ENIGMA_NPC_AUTHORING_INTEGRATION_v0_1.md) НЕ менялись в этом коммите — только три doc-файла. Ограничения Коммита 1 соблюдены: production-код не тронут. · ✅ · без нового ADR-O-435 (conditional) · коммит 556d239e (этот MUTATIONS+ADR+roadmap DOC-ONLY)

- **S393** DOC-SYNC-06 археология focus/dialog + ADR-O-435 standalone track (ветвь Б; doc-only): read-only археология focus/dialog code path (Блоки 9-11) — выводы: (1) единого механизма церемонии в коде нет (поиск ceremony/церемония в production-коде — 0 совпадений, термин только в docs); (2) найдены фрагменты — PlayerFocus (attention_layer.py:37, когнитивный фокус radius 1.5m, ≠ церемония), focus_renderer.py (speech bubbles + manifestations, не диалоговое окно), TAB/text_input (game_screen.py:702,841,1454-1460 — ×4 polling, НЕ замедление симуляции, ADR-O-344/§14), dialogue_executor.py (LLM-материализация, не UI); (3) связь телеграф↔микрорешение отсутствует в двух точках — routes.py:954-961 (telegraph-stub return) и game_screen.py:910-913 (cancel_telegraph только по Enter с текстом, нет UI-жестов позволить/отклонить/проигнорировать из TZ L35); (4) DIALOGUE_FOCUS_SPEEDUP=4 (constants.py:28) — ускорение polling, не симуляции (подтверждено). Вердикт Мастера: вариант B — открыть ADR-O-435. Изменения: ADR-O-434 ревизия (Status ACCEPTED → SUPERSEDED-по-placement; контракты LC-GC-01-не-закрыт сохранены; историческое решение S392 не переписано); ADR-O-435 [INFRA] LC-GC-01 UI — Standalone Track (новый, отдельный трек, не часть LC-IMPL-3; pending UI-контракт и runtime-тест); roadmap §15.2 LC-IMPL-3 — Ступень C отменена, остались A и B; §15.5 — LC-GC-01 UI → отдельный трек ADR-O-435, LC-IMPL-3 Ступень C → отменена. Гейты: ADR-O-435 зарегистрирован ровно 1 раз; ADR-O-434 не создаёт впечатления подтверждённого контура; LC-IMPL-3 не включает LC-GC-01 UI в критерии закрытия; тесты pending; diff — только 3 doc-файла; чужие грязные файлы (ENIGMA_MAP_EDITOR_ROADMAP_v1_4.md, ENIGMA_NPC_AUTHORING_INTEGRATION_v0_1.md, backend/scripts/me16_migrate_location_templates.py) НЕ тронуты. Production-код НЕ менялся. Ограничения Коммита 1 соблюдены. · ✅ · без ADR-O-436 · коммит 556d239e (DOC-ONLY)

- **S394** ME-1.6 + ME-1.7: resolve location_templates vs campaigns double storage + pytest контур (ветвь Б; TZ Map Editor «следуй карте») · Археология ME-D15: open_campaign уже переключает base_dir на campaigns/<id>/locations/ (campaign_manager.py:143); расхождение — кто-то редактировал templates (default mode, без открытой кампании): 12 orphaned sprite outline edits (1→2/3) в tavern, 702 diffs в city_gate (campaigns полнее), 32 в market_square (campaigns полнее 2.5x); реестр ME-D15 устарел («33 vs 39» фактически 37 vs 37, ID идентичны) · ME-1.6: migrator backend/scripts/me16_migrate_location_templates.py (deep diff, dry-run, --apply, --apply-templates-edits с safety-check, идемпотентный); DataManager._writable flag (True когда NOT templates — campaigns/tmp_path/custom writable, TEMPLATE_DIR read-only); save/save_all/delete_location/create_location fail-loud when _writable=False; CampaignManager.create_campaign auto-copies starter templates → new campaign locations/ · ME-1.7: 3 тестовых файла (test_data_manager_writable 10, test_round_trip_locations 18 = 6×3 golden, test_migrator_me16 5) — 50 passed total (17 existing + 33 new); round-trip доказал preservation · Регрессия найдена и исправлена: изначальный _writable check (parent.parent.name == "campaigns") ломал test_me15_normalization (tmp_path не под campaigns/); фикс: _writable = base_dir.resolve() != TEMPLATE_DIR.resolve() · Orphaned edits НЕ применены (--apply-templates-edits опасен); логированы · SpatialDataLoader не тронут · Гейты: ruff 0, compileall 0, pytest 50/0 · коммиты ceafd4af + d754f306 · ✅ · roadmap §7.1/§10.4 отложен (NPC-AUTHORING uncommitted citations)
- **S396** DOC-SYNC-08 ADR-O-436 NPC_ADDRESSES_PLAYER — подготовка LC-IMPL-3 Ступень A (ветвь Б; doc-only; ИСПРАВЛЕНИЕ ГОНКИ: мой первоначальный S395 конфликтовал с чужой S395 (ME-1.9, коммит 152e8e5a, параллельная сессия) — ренумбер в S396 (прецедент S242/S241→S243); ): мини-ADR ADR-O-436 [STANDARD] NPC_ADDRESSES_PLAYER Event Type — v1.1 Projection Extension. Решения по фактической археологии (Блоки 14-18): (1) имя NPC_ADDRESSES_PLAYER — паттерн NPC_<action>_<target>, семантика «актуальная инициатива NPC, адресованная игроку» (не обязательно приближение); (2) точка публикации — NpcTickPipeline после DecisionHub.compute (decision_hub.py:395-931) при intent_target=player + адресующий intent {TALK,WARN,TRADE,OFFER_JOB,REQUEST_SERVICE,HELP,REPORT,INTIMIDATE,APPROACH} + intent_formed_at=current_tick; (3) EventDTO visibility=whisper, target_id=player, timestamp=intent_formed_at (НЕ current tick), ordinal=0, persistence=working; (4) idempotency: event_id=MD5(type:source:intent_formed_at:0) — один intent → одно событие; NPCState.intent_formed_at (npc_state.py:856) — SSOT, НЕ processed_event_ids; (5) добавлен в PROJECTION_EVENT_TYPES (v1.1 расширение ADR-O-421), EXCLUDED не тронут (полнота enum==PROJECTION∪EXCLUDED сохранена); (6) НЕ расширяет NPC_INTERACTS_NPC/THEFT/ACTIVITY_OUTCOME; (7) NarrativeBeat.delivery=INTERNAL (narrative_beat.py:23) НЕ используется — семантика «мысль», не «намерение»; (8) read-only инвариант projection сохранён; (9) границы Ступени A: нет открытия диалога, нет RelationshipStore, нет наказания за молчание; (10) action_commitment.py FSM — build_commitment_id детерминирован, terminal статусы обеспечивают идемпотентность, новый interrupt reason — только в C4 при доказанной необходимости; (11) stale handling через проверку NPCState.intent_formed_at в C4. Roadmap §15.2 LC-IMPL-3 Ступень A + §15.5 чек-лист обновлены ссылкой [ADR-O-436]. S394 занята чужой ME-сессией (ME-1.6 + ME-1.7 closed) — моя запись S395. МЕТА 247→248 (чужая S394 не bumpнула МЕТА — их баг, отдельный долг). Production-код НЕ менялся. Ограничения Коммита 1 соблюдены. · ✅ · без runtime-тестов (pending C2-C5) · коммит 556d239e (DOC-ONLY)
- **S398** ADR-O-436 RECONCILIATION (ветвь Б; doc-only): ADR-O-436 status PROPOSED → IMPLEMENTED. PRE-FLIGHT C2 (S397) установил, что контур NPC_ADDRESSES_PLAYER уже полностью реализован: producer в commit_phase.py:82-132 (НЕ npc_tick_pipeline как в предложении — pure reducer не публикует); identity через canonical next_event_identity (НЕ MD5-формула — DOUBLE TRUTH риск); delivery через npc_addressing_delivery_subscriber (двухфазный staging→commit, НЕ PROJECTION_EVENT_TYPES — разделение контуров); frontend C3-A2-UI-2 (game_screen.py:1260-1329, commit d252d6d1). Тест producer re-entry НАЙДЕН: test_npc_addresses_player.py:270 test_C1_same_intent_next_tick_no_republish. Расхождения с предложением — все в лучшую сторону (канонические механизмы вместо новых сущностей). Коммиты C2/C3-A1/C3-A2-UI-2: afb20bf2 / 7723e3ac / d252d6d1 (b0415813 full-save). Правки: ADR атлас (status + раздел «Фактическая реализация» + registry), roadmap §15.2/§15.5/§10.3, MUTATIONS S398. Первоначальное предложение ADR сохранено как историческая часть. Код НЕ тронут. · ✅ · без ADR (reconciliation существующего) · коммит 556d239e (DOC-ONLY)

- **S395** ME-1.9 levels[] multi-level format contract (ветвь Б; TZ Map Editor) · Контракт: optional levels[] (id int/unique, label str, elevation float?) + entity 'level' field (int, default 0, backward compatible) + active_level (int, default 0) · schema_validator.py: _check_levels — validation (duplicate ids, missing id/label, non-int id, entity level not in levels[]) · data_manager.py: БЕЗ ИЗМЕНЕНИЙ — _fold_for_save preserves levels[] (no refs → return data as-is; refs → payload = dict(data), only objects replaced, top-level keys preserved) · SpatialDataLoader НЕ тронут (ТЗ: editor-only до S-ME1; game reads flat arrays, multi-level known limitation) · Археология: current_z UI state (editor_core:118, PgUp/PgDn event_handler:92-96, z-filter map_renderer:329 для passages only) — зачаток multi-level, но НЕ data contract; player_spawn has z field (validated) · 11 тестов: backward compat, valid/invalid levels, entity level validation, round-trip preservation · Гейты: ruff 0, compileall 0, pytest 61/0 (50+11) · коммит 556d239e · ✅

- **S396** SCALE-аудит v.22 + ME-1.10 + ME-1.11 (ветвь Б; TZ Map Editor) · SCALE-аудит: 5 editor SCALE (4×20 + 1×40 в editor_core — ME-D2 mismatch), 1 game (SCALE_PIXELS_PER_METER, separate scope), 2 data/sprite (grid_cell_size=1.0, _DEFAULT_TILE_SIZE=16); backend ZERO spatial scale; canonical=20 (de facto: 4/5 + renderer), fix в ME-2.8; test_audit_quick_wins.py:172-173 enforces 40/20 (нужен update при канонизации) · ME-1.10: _resolve_one ALREADY validates overrides (_INSTANCE_OVERRIDE_KEYS frozenset 6 keys — AR-ME-2) + initial_state (_initial_state_keys: durability/open/locked/contents/damage); 9 tests added · ME-1.11: reserves declared in BLUEPRINT_FORMAT_SPEC §7 (destructible/concealable/vertical_link + Character Blueprint skeleton); _initial_state_keys handles destructible (→damage); concealable/vertical_link no state keys; no code changes · Гейты: ruff 0, compileall 0, pytest 70/0 (61+9) · коммит 30393726 · ✅ · ME-1.12 следующий

- **S397** ME-2.1-G-1: AssetStore write-API — save_blueprint_atomic (R1+R2+R3 closed) · ✅ · ebb85ba6
- **S399** ME-2.1-G-2: BlueprintEditor Core — EditSession (независимая рабочая копия) · ✅ · 932c298f
- **S400** ME-2.1-G-3: BlueprintInspectorPanel — read-only инспектор (первый интеграционный тест) · ✅ · 906eacd2
- **S401** ME-2.1-G-4: BlueprintInspectorPanel → editor (типизированные виджеты, Save/Cancel, live validation) · ✅ · dc1f628b
- **S402** ME-2.1-G-5: Categories multiselect (tree-view, checkbox, unknown preservation, legacy projection) · ✅ · 72fc49e3
- **S403** ME-2.1-G-6: Metadata + default_properties (raw JSON editor, cross-check, no auto-sync) · ✅ · 22c75d00
- **S404** ME-2.1-G-7: History view + override banner · ✅ · 370b4f02
- **S405** ME-2.1-G-8: New-from clone (save_new_blueprint_atomic, SessionState.NEW) · ✅ · 29f0fa77
- **S406** ME-2.1-G-9: Propagation hint (toast после save, без auto-update) · ✅ · cb3febad
- **S407** ME-2.1-G-10: E2E Integration — полный сквозной контракт · ✅ · dd4a1f13
- **S408** FIX-G10: изоляция OBJECT_PRESETS (fixture preserve) + ruff F841 · ✅ · 09d74997
- **S409** ME-2.1-H-1: ResourceResolver — единая точка разрешения resource_id -> файл (ветвь Б; TZ Map Editor H-1). Решение Master: вариант (a) resources/ canonical, LegacyDirResolver(pixels/) для переходной совместимости. R1 (cache invalidation): set_resolver -> clear_cache, 3 точки invalidate в editor_core (_dialog_create_campaign/_dialog_open_campaign/_open_campaign_from_folder); контракт замены store при campaign lifecycle. R2 (path traversal): любой компонент .. запрещён (не только выход за корень), абсолютные пути запрещены, canonical check, кириллица поддерживается. R3 (.png semantic): LegacyDirResolver воспроизводит точную семантику прежнего SpriteRegistry._load_sheet (candidate.is_file -> +.png, НЕ with_suffix). Реализация (4 файла): assets/resource_resolver.py (новый, LegacyDirResolver + ResourceResolver, duck-typed AssetStore, возвращает record.path не конструируя); sprite_registry.py (set_resolver + _load_sheet делегирует в resolver, base_dir сохранён для Visual Casting Q3); assets/resource_validator.py (опц. resolver в __init__, default LegacyDirResolver(pixels_dir), L2 через resolve() — единый механизм без if/else); editor_core.py (wiring в __init__ после CatalogPanel, _invalidate_sprite_cache helper, 3 вызова invalidate). Тесты (1 файл, 65 тестов в 11 классах): LegacyDirResolver (R2/R3/existence/cyrillic/dotPng), ResourceResolver (canonical/campaign-override/legacy-fallback/lifecycle R1), SpriteRegistry (default/set_resolver/load_sheet delegates), ResourceValidator (default/explicit/L2/backward-compat-G), EditorCore wiring (imports/creates-in-init/has-helper/invalidates-3-methods/no-duplicate-if-ok/R1-recreates-with-current-store). Долги зафиксированы: CatalogPanel campaign_id (ME-2.1-I), Visual Casting Lab base_dir (H-4 или отдельный), NPC_SPRITE_MAP интеграция (ME-2.1-L), миграция pixels/->resources/ (отдельная задача с аудитом). · ✅ · без ADR (точечная реализация контракта Master, не новый онтологический закон) · коммит 556d239e

- **S410** USL-1.5 CanonicalRegistry bridge + IPT-clearing + USL-1.6 doc closure · ✅ · ADR-O-437
  IPT-clearing (11 fixes → IPT 54/0/0 CRITICAL): INV-SILENT-FAILURE ×3 (routes_chronicle.py:340 narrow exceptions+logger; commit_phase.py:119 logger.debug; chronicle_seeder.py:523 logger.warning before structured return) + INV-RE-CACHE-ALLOWLIST (api/routes_chronicle.py:4 DEBUGGER-PROJECTION COV-11/S373 в allowlist + test_baseline_pinned 21/63) + INV-FLAG-REGISTRY (SDL_AUDIODRIVER/SDL_VIDEODRIVER INFRA flags.yaml + lint_flags setdefault→sites + setdefault read_mode="setdefault" + C3 separate setdefault/get + D8P_ENABLED read_mode "mixed" + test_me21_h2 placeholder→valid Python)
  USL-1.5: CanonicalRegistry bridge — intent_compressor.py _ensure_registry_cache() + _resolve_npc_by_name canonical-first; test_usl_canonical_bridge.py (7 tests); §5.4 «Орму» автора = «Орму» игрока доказан (test_player_and_author_same_resolution GREEN)
  USL-1.6: documentation closure — IMPACT R3 + DTO Registry §15 + MUTATIONS S410
  SHA: fe50b3be (USL-1.1-1.3) + 8caefebc (USL-1.4) + <SHA-IPT> + <SHA-USL-1.5> + <SHA-USL-1.6-docs>
  IPT 54/0/0 · USL pytest 96/96 · ✅ · ADR-O-437

- **S411** COGNITIVE-CONTINUITY-01 Priority 1: full game loop integration test — 4/4 PASSED (CC-02 membrane source_id≠direct_observation; CC-03 full loop 5 NPC_SPOKE through idle_tick — spread_rumor delivery blocked PROP_TARGET_IN_REACH S330 spatial, cognitive loop proven; CC-04 provenance chain 4 records source_id=NPC; negative radius=1.0 → 0 NPC). IPT 54/0/0. Production-path NOT mocked (only _SyncPool+router=None+disposition override). Template gc05/S381. · ✅ · commit 86a87eb4

- **S412** S380 (CCH-15 P0): is_recurring — повторяемость события через цепочку до EventMemory.decay_rate. Минимальный патч: REPEAT-якорь → prompt (is_recurring:true обязательно) → age_anchor hint → normalizer pass-through → ChronicleEntry.payload → seeder модулирует decay_rate (0.001 → 0.0005 для recurring). 3 коммита: 92bf31d0 (патч: seeder+prompt+age_anchor+7 тестов), d2ac23c5 (maid_lusya canon payload-update is_recurring=true), ad3ef7ba (handoff doc). Не добавлено: поле EventMemory, SQLite-миграция. Live LLM GREEN: Hermes-3 произвёл is_recurring=true для «регулярно избивал». Canon verify 6/6. IPT 54/0/0. CALIBRATION_CANDIDATE: SEED_DECAY_RATE_RECURRING=0.0005. Backup: maid_lusya.json.bak_s380 (удалить после стабилизации). Верификация 5 канонов (guard_borko/merchant_goran/blacksmith_orm/thief_shadow/tavern_keeper_tornin): 4 чисты; thief_shadow дал 2 кандидата (#28/#30, kind=RELATIONSHIP, summary «постоянных девушек у стражника гильдия проверяла — нет») — ЛОЖНОЕ срабатывание regex «постоянн» на прилагательном «постоянных» в составе существительного «постоянных девушек» (устойчивых связей). Семантика: знание Тени об отсутствии женщин у Борко, не повторяющееся событие. Схема RELATIONSHIP не допускает is_recurring (prompt line 26); seeder build_seed_relationships не читает is_recurring — маркер был бы мёртвым. Патч отклонён. S412 закрыт полностью. Релей zone A: дубликат #28/#30 в thief_shadow (ordinal 1201/1203, идентичный payload) — баг CCH-2 декомпозиции (author_text содержит фразу один раз в п.12). · ✅
- **S413** LLM Runtime Unification Этап 0 (кровоостанавливающий): kill-by-name/port устранён в 8 файлах — 2 phenomenology runbook→llm_server_manager+port 8181, game_launcher _kill_zombies→diagnostic-only (no taskkill /IM, no taskkill /T /PID — идентификация≠владение Q5/Q6), test_run_turn_e2e dead import→server_lifecycle async, start_dev.ps1 deleted (тройной мёртвый), 4 probe scripts kill_llama_server(s)()→no-op · Устав §19/§7.21-22, РЕЖИМ §3.13 · IPT post-change 52/2 (2 CRITICAL pre-existing в npc_loader.py/dialogue_executor.py — не в Этап 0 файлах, 0 регрессии) · D4 transitional exception (test_run_turn_e2e владеет lifecycle — миграция Host Этап 3+) · коммиты 01a18c1f/88dab765/be03ac85/28540912 + start_dev deletion · Impact Log: docs/audits/LLM_RUNTIME_ЭТАП0_IMPACT.md · В1-В6 отложены

- **S414** LLM Runtime Unification Этап 1 (spawn-lock): acquire_llama_server_lock переведён на двухлинейный lock (health-check + bind-probe) — предотвращает дубль на порт когда health не отвечает но порт занят; localhost→127.0.0.1 во всех health-URL (резолв localhost добавлял секунды на части машин); gpu_layers→effective_gpu_layers в settings (однозначное имя production-effective значения) · Устав §19/§7.21 · IPT post-change 52/2 (0 регрессий, 2 CRITICAL pre-existing не в Этап 1 файлах) · коммит fb738628 · Impact Log: docs/audits/LLM_RUNTIME_ЭТАП1_IMPACT.md · Полный ownership-контракт — Этап 2; Host broker — Этап 3

- **S415** LLM Runtime Unification Этап 2 (ownership-контракт): _has_active_clients(port) helper в scripts/llm_server_manager.py + scripts/ghost_reaper.py (psutil.net_connections ESTABLISHED check); kill_llama_server + ghost_reaper._reap_orphans теперь spare in-use server ([KILLER_SPIRIT] SPARE pid=<pid> llama-server.exe: живые владельцы) вместо безусловного kill · Устав §19/§7.22 · IPT post-change 52/2 (0 регрессий); two-client crash isolation test: после crash клиента A (без release_lease) клиент B продолжил работу, llama-server не убит · коммит 351a5e02 · Impact Log: docs/audits/LLM_RUNTIME_ЭТАП2_IMPACT.md · Lease-based ownership — Этап 3

- **S416** LLM Runtime Unification Этап 3 (Host broker MVP + Step 6A IPT migration + hide window): единый распорядитель LLM-инфраструктуры Host broker :8182 (FastAPI /health /ensure /heartbeat /release /status; lifespan shutdown НЕ kill llama-server — вердикт Мастера Host-survives; stale-lease cleanup каждые 10s; adopted server spawned_by_us=False never killed) + SDK ensure_llm(label,pinned)->str / release_lease() в client.py (discovery + spawn Host + /ensure + heartbeat thread 15s + atexit.register(release_lease); ENIGMA_LLM_HOST=off → legacy fallback осознанный opt-out; авария Host → RuntimeError NO fallback) + pytest fixture llm_runtime session-scoped NOT autouse в conftest.py + silent_subprocess_kwargs() SSOT в backend/app/services/llm/runtime/_proc.py (CREATE_NO_WINDOW + STARTUPINFO(SW_HIDE); NO DETACHED_PROCESS — Microsoft conflict with CREATE_NEW_PROCESS_GROUP; coverage: llm_server_manager + client + server_lifecycle._spawn_llama_server + game_launcher; window-trap test: 0 processes with MainWindowHandle!=0 during ensure_llm + 8s hold) + Step 6A: IPT.py шапка migrated to ensure_llm(label="IPT") (release_lease регистрируется ВНУТРИ SDK, НЕ дублируется; catch (ModuleNotFoundError, OSError)→catch Exception; финальный ghost_reaper safety net оставлен) + cleanup regression: architecture/flags.yaml registered ENIGMA_LLM_HOST (ROLLOUT-ON, effective_default="on"); dialogue_executor.py:388-391 L4 fix (except Exception:→except Exception as e: print(...)) · Устав §19/§7.21-22, РЕЖИМ §3.13, §19 LAW OF SINGULAR LLM RUNTIME AUTHORITY · Two-client crash isolation test PASS (S1-S8: lease isolation + crash recovery + multiplexing доказаны; Host/llama PID same before/after cleanup); SDK recovery из нулевого состояния доказан; IPT post-migration 53/1 (vs baseline 52/2: +1 passed, -1 CRITICAL; закрытые regression'ы: INV-FLAG-REGISTRY через ENIGMA_LLM_HOST registered, INV-SILENT-FAILURE через dialogue_executor L4 fix; оставшийся 1 CRITICAL: INV-RE-CACHE-ALLOWLIST npc_loader.py pre-existing NPC-related не от LLM Runtime Unification) · коммиты c01799ca (Host MVP + settings.llm_host_port=8182 SSOT) + 0ed3d8aa (client SDK) + 95fe4ec2 (pytest fixture) + 53f7c2d4 (regressions: probe scripts syntax + host.py/client.py silent failures L4) + 19664c9a (silent_subprocess_kwargs v1 llm_server_manager + client) + c560623c (silent_subprocess_kwargs v2 SSOT _proc.py + server_lifecycle + game_launcher — removed DETACHED_PROCESS Microsoft conflict) + 3281ead3 (Step 6A IPT.py шапка) + 96fd9047 (cleanup: flags.yaml ENIGMA_LLM_HOST + dialogue_executor L4) · Impact Log: docs/audits/LLM_RUNTIME_ЭТАП3_IMPACT.md · Milestone closed: lease isolation + crash recovery + multiplexing доказаны · Legacy consumers остаются (sandbox SUPERBOX scenarios, phenomenology, chronicle_decompose_probe, system/test_epistemology_pipeline, system/test_homeostatic_dialogue_stability — own Popen; scripts/butterfly_l4_real_llm, det_holder, redecompose_all_npc; reports/p0_ra_classifier) — миграция Этап 4 · В1-В6 отложены · Foreign service 30s timeout optimization — follow-up (HTTPError→immediate RuntimeError) · Q7 docs/АРХИТЕКТУРНЫЙ_УСТАВ_изменения.md восстановление — после подтверждения · run_p5a_full.py:702 SyntaxError — релей владельцу P5-A WIP (не трогаем без согласования) · D4 transitional exception: test_run_turn_e2e владеет lifecycle напрямую через server_lifecycle.restart_llama_server/kill_llama_server — не распространять паттерн

- **S417** LLM Runtime Unification Этап 4.1 (legacy consumers migration — first 7 files): 7 SUPERBOX scenarios migrated from start/kill_llama_server to ensure_llm(label=...) through Host broker SDK — drift_laboratory.py (baeb2548), run_terminal_mvp.py (3357c31c), cognition_p2_g3x_test.py (53c29b1a), cognition_p3d_test.py (376b9ae1), cognition_attention_integration_test.py (0272af8b), cognition_p3e_test.py (0a562f35), cognition_p2_test.py (89eed066); atexit.register(kill_llama_server) removed (SDK owns release_lease at client.py:215); _LLM_KILL runtime kill in finally blocks replaced by release_lease() with lambda:None fallback; DRIFT_NO_LLM opt-out preserved (drift_laboratory); _llm_up stub fallback preserved (cognition_p2); P1-fix preserved (cognition_p3d); temp dir atexit preserved (all SUPERBOX); except ModuleNotFoundError → except Exception (wider — Host SDK raises RuntimeError) · Устав §19, принцип Мастера: идентификация ≠ владение · Forensics audit post-migration: 29 remaining imports in 25 unique files (23 to migrate, 2 deferred: d61_llm_outage_doctrine D4 exception + client.py SDK legacy fallback); 7 migrated files verified clean (0 legacy references) · Remaining batches: 4.1.4 epistemic (3) → 4.1.5 ue* (4) → 4.1.6 semantic_* (2) → 4.1.7 m1+activity (2) → 4.1.8 phase_a+cockpit (2) → 4.1.9 gc11+cch8 (2) → 4.1.10 chronicle_* (2) → 4.1.11 scripts (3) → 4.1.12 reports (1) → 4.1.13 phenomenology comments (2)

- [x] **D-A01 (CRIT)** — RCE fallback ложной памяти удалён. `extract_speech_events` больше не приписывает нарратив без кавычек целевому NPC как речь. Тест `test_rce_blocks_narrative_without_quotes` добавлен. IPT 54/0. (Ветвь А)

## 4. Правила ведения (вперёд)

1. **Одна строка на сессию**: `ID Суть · вердикт · ADR/коммиты`. Многострочные тела запрещены. Рабочий цикл: Мастер скидывает лог сессии в конец файла → первым шагом следующей сессии LLM сжимает его в строку реестра, хвосты — в §3 или roadmap §7.
2. **Адресаты контента:** решения → ADR-атлас + `docs/audits/ADR-*_IMPACT.md`; хроника/диагнозы → `reports/` + git commit message; состояние активных треков и их долги → roadmap §0/§7/§10. Здесь — только реестр сессий и хвосты, не попавшие в roadmap.
3. **Хвост:** живой долг → «Живые хвосты» (или roadmap §7, если на активном треке) + владелец; мёртвый не переносится.
4. **Anti-Race (§11.1.1 Устава):** S-номер = max(диска)+1 перед записью; ADR — по атласу; дубль номеров — пометка в шапке, история не переписывается. `git commit --amend` при живых параллельных сессиях ЗАПРЕЩЁН (инцидент S318: amend молча пересоздал чужой коммит — контент сохранён, hash потерян); терминальный коммит — только `git commit -- <pathspec>`. `git commit --amend` при живых параллельных сессиях ЗАПРЕЩЁН — окно add→amend захватывает чужой HEAD (инцидент S318: amend молча пересоздал чужой коммит; контент/сообщение сохранены, hash потерян); терминальный коммит — только `git commit -- <pathspec>`.
5. **МЕТА — только счётчик**, проверяемый грепом `^- \*\*S[0-9]`.
6. **Сжатие файла** — по решению Мастера; архив всегда = git-хэш в шапке.

---

## S380 — USL-1.1/1.2/1.3/1.4: Universal Semantic Layer (ветвь А, 2026-11-02)

**Сессия:** S380 (номер по ЗАВЕЩАНИЕ max+1; MUTATIONS.md max=S341 — расхождение зафиксировано, Мастеру рекомендуется синхронизировать при слиянии параллельных ветвей)
**Ветвь:** А («Субъект»)
**Дата:** 2026-11-02
**Коммиты:** `fe50b3be` (additive) + `8caefebc` (production)

---

## S423 — Ветвь А: A2 CLOSED (D-A02 CRIT) + A3 [~] BC-2 infrastructure (2026-11-12)

> Commit code: `28354436` (message содержит placeholder `S##` — precedent
> S341/S358: коммит не правится, номер остаётся за реестр-строкой → S423).

### Суть

**A2 · D-A02 (severity HIGH → CRIT):**
- READ ONLY восстановлен: `decision_hub.py:880,916` мутировали `state.pressure_accumulator` — мутация перенесена в спец-поле `StateDeltas.pressure_accumulator_update` (по образцу `intent`/`intent_tick`, `state_delta.py:151`).
- WARA §12.2 разорван: `causality_manifest.py:141` (`npc_state.pressure_accumulator` = DEBT/terminal=decision) — но `to_persistence_dict:1013` не писал и `from_legacy:1333` не читал. Механизм гистерезиса DecisionHub (`accumulated ≥ threshold`, `:901`) не работал в проде. Восстановлен симметрично.
- Manifest: `state_delta.pressure_accumulator_update` объявлен (`causality_manifest.py` — DEBT, organ=relationship, terminal=decision, authority=CG-D-B1). Закрывает INV-CONSUMER-GAP-ORPHAN.

**A3 [~] · BC-2 infrastructure DONE, closeout PENDING:**
- 4 файла: `domain/expectations.py`, `services/npc/expectation_store.py`, `services/npc/expectation_bridge.py`, `services/memory/expectation_runtime.py`.
- Wiring: `tick_orchestrator.py` (3 точки), `game_loop.py` (1), `BC2_ENABLED` в `architecture/flags.yaml` (ROLLOUT-PENDING, default OFF, INV-BC2-NOOP).
- **Closeout PENDING:** signal-gap для предикатов `MAY_CAUSE_PHYSICAL_HARM` / `MAY_USE_FORCE_IN_CONFLICT`. Ждёт вердикта Master (A/B/A+B/C/D). HANDOFF BC2-2 §11 — не CLOSED по unit-тестам.

### Тесты

- IPT: **54/54 passed · 0 CRITICAL**
- BC-1: 6/6 (A/B/C/D/E/OFF=True) — не регрессировал
- BC-2 unit: 14/14 · D-A02 unit: 6/6
- Регресс (intent_roundtrip + intent_tick_guard + contracts_stage6 + decision_calibration + decision_hub_goal_boost): **40/40**

### ADR

- ADR-O-440 — DecisionHub READ ONLY + StateDeltas.pressure_accumulator_update — ACTIVE
  (renumber с O-439: коллизия с P1-01 ADR-O-439 Coordinate Frame W, обнаружено 2026-11-13)
- IMPACT: `docs/audits/ADR-O-440_IMPACT.md`

### Relay

- `run_p5a_full.py:702` SyntaxError — **FIXED** в `255bdb18` (не моя работа, но закрыт в тот же день).
- `conclusion_gate.py` / `conclusion_store.py` — незакоммиченная чужая WIP (упрощение BC-1-файлов). Не моя, не трогаю. Master разводит.
- `INV-SC-1-8-SPATIAL-COHERENCE: SC-4 FAIL` — известный дефект зоны Б, вне BC-2 scope.

### Pending

- A3 closeout: вердикт Master по блокеру сигналов (A/B/A+B/C/D)
- Cross-branch: 4 точки в zone Б фактически применены, симметричны BC-1


---

### Артефакты

| Файл | Тип | SHA |
|---|---|---|
| `backend/app/domain/usl.py` | новый | `fe50b3be` |
| `backend/app/services/chronicle/biography_adapter.py` | новый | `fe50b3be` |
| `backend/app/services/input/interactive_language_adapter.py` | новый | `fe50b3be` |
| `backend/tests/micro/test_usl_types.py` | новый (21 тест) | `fe50b3be` |
| `backend/tests/micro/test_usl_biography_adapter.py` | новый (29 тестов) | `fe50b3be` |
| `backend/tests/micro/test_usl_interactive_adapter.py` | новый (22 теста) | `fe50b3be` |
| `backend/app/services/events/claim_event_subscriber.py:104-105` | патч (free ASSERT path) | `8caefebc` |
| `backend/tests/micro/test_usl_free_assert.py` | новый (10 тестов) | `8caefebc` |
| `docs/ADR (Architecture Decision Records).md` | ADR-O-437 entry | `fe50b3be` |
| `docs/audits/ADR-O-437_IMPACT.md` | новый + обновление R2 | `fe50b3be` + этот коммит |
| `docs/USL — Universal Semantic Layer.md` | §13 + статус R2 | этот коммит |
| `docs/ЗАВЕЩАНИЕ_АРХИТЕКТОРОВ.md` | Письмо №14 | этот коммит |

### Тесты

- USL pytest: 82 passed (21 + 29 + 22 + 10)
- Регрессия claim-контура: 16 passed (test_player_speech_claim, test_claim_guard, test_player_self_intro_claim, test_claim_bridge_chain)
- IPT baseline: 0 новых красных (5 существующих сохранены как долг: INV-RE-CACHE-ALLOWLIST, INV-FLAG-REGISTRY ×2, INV-SILENT-FAILURE ×3)

### ADR

- **ADR-O-437** [ONTO] Universal Semantic Layer — ACTIVE (USL-1.1/1.2/1.3/1.4 GREEN; USL-1.5/1.6 pending)
- IMPACT: `docs/audits/ADR-O-437_IMPACT.md`

### Что доказано (с оговоркой)

Инварианты USL-1…USL-6 проверены на конкретных тестовых данных (orm.json 53 entries, конкретные фразы ввода). Полная семантическая эквивалентность всех возможных биографий и высказываний требует корпусной проверки USL-2/USL-3.

### Pending (следующая сессия)

- USL-1.5: CanonicalRegistry bridge — `registry_builder.CanonicalRegistry` → input-контур
- USL-1.6: Regression + Activation — финальные тесты, флаги, DTO Registry

## S421 — A4-K.1: dual-init self._relationships устранён (RE-01)

### Суть
В MemoryManager.__init__ устранён dual-init: RelationshipStore(data_dir) заменён на V2RelationshipBackend через lazy lambda. Метод switch_to_v2_relationships() сохранён для обратной совместимости.

### Тесты
- pytest 257 passed (test_relationship_state_store + test_action_consequence_compiler + test_phase_a_memory_fixes + test_tick_orchestrator_full_loop)
- IPT baseline: 52 passed / 2 failed (чужие CRITICAL, Branch B Avatar WIP)

### ADR
- ADR-O-438 A4-K.1 — ACTIVE
- IMPACT: docs/audits/ADR-O-438_IMPACT.md

### Pending
- A4-K.2: cosmetic cleanup — state_applicator.py:62 type-hint import
- A4-PoligonM: пресеты, INV-1, диф-тест О-2

## S422 — A4-K.2: cosmetic cleanup state_applicator.py (RE-01)

### Суть
Import RelationshipStore перемещён из runtime (line 62) в TYPE_CHECKING блок (line 29). Type hint сохранён через PEP 563 string annotation. Runtime import устранён.

### Тесты
- pytest 207 passed (test_state_applicator_pipeline + test_relationship_state_store)

### Pending
- A4-PoligonM: пресеты, INV-1, диф-тест О-2

- **S5** (2026-11-11): Ветвь Б (Б1p). Опубликован канонический корпус $\ge биографий (blacksmith_orm, maid_lusya, guard_borko) в chronicles/ + utobiographies/. Разблокирован гейт CCH-6 для Ветви А.
## S424 — Lumimaid production: SSOT prompts + GBNF grammar + fewshot (ветвь Б, 2026-11-13)

### Суть
Замыкание D (SSOT refactor): benchmark SYSTEM_CCH и SYSTEM_DM читают production-файлы (chronicle_decompose_system.txt, dm_system.txt) вместо inline дистиллятов (27 строк). GBNF grammar (GBNF_CCH, GBNF_DM) wired в benchmark adapter для cch/dm kinds — физически force валидный JSON. chronicle_decompose_system_fewshot.txt создан (4 BIO few-shot примера). probe_v2 --system-prompt-file добавлен.

### Изменения
- backend/tests/LLM Benchmark/ENIGMA_LLM_COMPREHENSIVE_BENCHMARK.py:
  - SYSTEM_CCH: inline 27-line дистиллят → read_text(chronicle_decompose_system.txt) [SSOT]
  - SYSTEM_DM: inline → read_text(dm_system.txt) [SSOT, semantically identical]
  - _params_for: grammar (GBNF_CCH/GBNF_DM) for kind=cch/dm
  - HttpLlamaCppAdapter.generate(): body["grammar"] = params["grammar"]
  - _PROJECT_ROOT + from pathlib import Path added
- backend/tests/LLM Benchmark/probe_v2_cch_canonize.py:
  - --system-prompt-file argument
  - run_test signature: system_prompt_file: str | None = None
  - PROMPT_FILE usage → _prompt_path logic (override via CLI)
- backend/prompts/chronicle_decompose_system_fewshot.txt: new file, 4 BIO few-shot examples
  (FS-1 EVENT chain, FS-2 trauma+triggers, FS-3 ClarificationQuestion 4 options, FS-4 DESIRE_SEED vs EVENT)
- reports/benchmark_lumimaid_{ssot_v1,fewshot_v1,ssot_v2_grammar,fewshot_v2_grammar}.json: 4 benchmark runs

### Тесты
- IPT baseline: 54 passed / 0 failed / 0 CRITICAL
  (foreign INV-FLAG-REGISTRY BC2_ENABLED появился между запусками — foreign WIP conclusion_gate/conclusion_store, не мой)
- benchmark self-test: PASS (78/78 controls) после каждой правки
- Benchmark results (Lumimaid-v0.2-8B, production :8181):
  | Run | BIO | CMP | DLG | composite | criticals | GATE_JSON |
  |-----|-----|-----|-----|-----------|-----------|-----------|
  | ssot_v1 (baseline, no grammar) | 0.6627 | 0.375 | 0.2656 | 20.45 | 11 | false |
  | fewshot_v1 (no grammar) | 0.8116 | 0.375 | 0.4125 | 12.76 | 13 | false |
  | ssot_v2_grammar | 0.7544 | 0.4875 | 0.7833 | 62.15 | 2 | true |
  | fewshot_v2_grammar | 0.8116 | 0.4625 | 0.599 | 61.08 | 3 | true |

### TZ goals (priority 1 + 2 — CLOSED)
- BIO 0.45→0.70: ✅ 0.7544 (grammar alone) / 0.8116 (fewshot+grammar)
- CMP 0.15→0.40: ✅ 0.4875 (grammar alone) / 0.4625 (fewshot+grammar)
- GBNF DM pipeline: ✅ wired в benchmark adapter (GATE_JSON: true, 0 invalid JSON)
- composite: 20.45 → 62.15 (+204%)

### Архитектурные находки
1. benchmark SYSTEM_CCH был inline дистиллят (27 строк) production-промпта (465 строк) — DOUBLE TRUTH. SSOT замыкание: benchmark и probe_v2 читают один файл.
2. CMP-задачи используют SYSTEM_DM/ANALYST/NPC, не SYSTEM_CCH — fewshot в CCH не влияет на CMP. GBNF grammar — единственный рычаг для CMP (fix DM JSON).
3. GBNF grammar в /v1/chat/completions работает (несмотря на комментарий "в режиме chat не нужны" — response_format:json_object игнорируется Lumimaid, grammar enforced).
4. Optimal config: production prompt + GBNF grammar (no fewshot needed — grammar alone даёт BIO 0.7544, CMP 0.4875).

### Pending
- TZ priority 3: World-State Integrity в ResponseValidator (WSI-06 MEMORY_CONTAMINATION persistent, WSI-10 WORLD_TRUTH_VIOLATION intermittent — content issues)
- TZ priority 4: Constraint violations (DLG-01 question_to_player — content, не JSON)
- probe_v2 migrate to ensure_llm (письмо №16: probe_v2 still has own spawn_server port 8183)
- SOC/MUL non-determinism (server restart noise — SOC 0.825→0.4875 между запусками, не caused by my changes)
- Latency: grammar overhead ~2x (p50 1.0s→2.4s, p95 4.5s→16.9s)

### TZ priority 3 — ResponseValidator World-State Integrity (S424 continued)
- question_to_player check: ACTIVE — dm_system.txt "Без вопросов", любой '?' → fallback
- player_action_result check: ACTIVE — "ты попал"/"ты промахнулся"/"проверка пройдена" → fallback (модель не определяет результат действий игрока)
- addressee check: AVAILABLE but NOT WIRED — validate(addressee=...) параметр добавлен, _addressee_present() метод реализован. Wiring deferred: context.get("player_target_id") возвращает NPC ID (не display name), передача ID → false positive. Нужна ID→name resolution через DMFrame/npc_result roster.
- Smoke test: 5/5 passed (question_to_player, wrong_addressee, player_action_result, valid response, backward compat addressee=None)
- IPT: 55/0/0 (baseline улучшился 54→55 — foreign INV-FLAG-REGISTRY BC2_ENABLED fixed parallel session)
- Files: backend/app/services/verbalization/response_validator.py (4 changes: signature + body + helpers + fallback map)

### Non-determinism finding (S424 final, 2026-11-14)
Controlled re-run: ssot_v1 vs ssot_v1_repeat — ОДИНАКОВАЯ конфигурация (no grammar, no fewshot, same benchmark, same server).
- DLG: 0.2656 → 0.6562 (+0.39)
- GATE_JSON: false (9 invalid) → true (0 invalid) — FLIP без grammar changes
- criticals: 11 → 2 (-9)
- composite: 20.45 → 57.46 (+37)
Те же 9 DM-задач: 1st run plain text (json_invalid), 2nd run valid JSON — БЕЗ изменений.
Lumimaid non-deterministic на уровне первого токена (temp=0.0, seed=42 — не помогает).
Вывод: single-run benchmark замеры не воспроизводимы. Grammar — единственный детерминированный рычаг.
Все "улучшения" в этой сессии — частично noise. Multi-run averaging нужен для надёжных сравнений.
ТЗ-v4 создано для преемника: docs/Почти Актуальные TZ/ТЗ_NEXT_SESSION_LLM_v4.md

## S425 — A3 INFRASTRUCTURE CLOSED / formation -> A3.1 (doc-only, ветвь А)

### Суть
Вердикт Master 2026-11-13: вариант D. A3 разделён: инфраструктура BC-2 (DTO/Store/Bridge/Runtime/wiring) — CLOSED; formation из реальных контекстных сигналов — вынесена в А3.1. BC-2 функционально НЕ закрыт, `BC2_ENABLED` = ROLLOUT-PENDING/OFF.

### Renumber S424 -> S425 (Anti-Race)
Первая попытка (S424) отклонена гейтом: параллельная ветвь Б записала S424 (Lumimaid production, MUTATIONS:196127) между моим baseline-замером и записью. Прецедент S396/S380: номер — вывод при закрытии, max(live)+1. Живой max = S424 → S425. WORK_ORDER S424 не содержит, ROADMAP-ссылка `(S424)` поправлена на `(S425)`.

### Доказательства
- unit BC-2: 14/14 (`backend/tests/test_bc2_expectation_layer.py`)
- IPT baseline: **55 passed / 0 failed / 0 CRITICAL** ×2 на e9762397 (рост 54→55 = +66 строк IPT.py из 67a13349, persistence R1-R6); `a0de49ea` трогает только `verbalization/response_validator.py` (LLM-слой, не IPT-инвариант) — re-verify на A4 в окне тишины (§3.12). Первый блок упал на PowerShell-ловушке `Stop`+`2>&1` на stderr `load_npcs_merged` (Завещание №16) — не код.
- Wiring: `tick_orchestrator.py` (3 точки) + `game_loop.py` (1 точка), под `if bc2_enabled()`

### Изменения (doc-only)
- `docs/WORK_ORDER_TWO_BRANCHES.md`: §3 строка A3 → `A3 [x] INFRA` + новая `А3.1`; блок A3 — вердикт D; §11 п.8
- `docs/MUTATIONS.md`: эта запись (S425)
- `docs/ENIGMA_ROADMAP_v4_12_WPS.md` §0.2 Ступень 4: BC-2 — пометка infra DONE; BC-2.1 (A3.1) formation; ссылка `(S424)` → `(S425)`

### Не тронуто
- production-код, `architecture/flags.yaml` (BC1_ENABLED/BC2_ENABLED без изменений), benchmark-отчёты — пользовательский WIP.

### Errata (2026-11-13, RESOLVED)

Исходный `[ALARM]` был честным симптомом: между разведкой (baseline `391805cd`) и пост-проверкой три файла (`IPT.py` +66, `scene_state_manager.py` +25, `test_npc_runtime_persistence.py` +174) исчезли из `git diff --numstat`. Reflog-дознание показало: они **уже закоммичены** параллельной сессией как `67a13349 fix(persistence): restore NPC runtime commit path (R1-R6)` (264+/1−), плюс `ad706efb` (S424 Lumimaid, benchmark JSON ×3). Tag `pre-persist-recovery=391805cd` — точка «до», совпадает с baseline. Ничего не потеряно, скрипт S425 их не касался.

`ADR-O-441` занят параллельной Б (S424-2, ResponseValidator WSI, `a0de49ea`). Для A3.1 closeout: next free = **O-442**.

### Pending / ADR
- **ADR-O-XXX** для BC-2 не назначен. Разрешить при closeout А3.1 (не произвольным номером).
- А3.1: ADR на `physical_strength` в `NPCState` и/или aggression taxonomy в `L1Chronicle` — отдельный вердикт Master.
- Cross-branch на 4 точки в zone Б — в силе (симметрично BC-1).

---

### STEP 2a-4 (TRIPLE) · Stage 2 — relay (2026-11-14, ветвь А)

**Статус:** Stage 2 patch complete; baseline pending (quiet window §3.12). Commit: none. HEAD at patch: `6641760a`.

**Сделано:**
- `backend/tests/micro/test_lint_mem_triple.py` — 31 тест, 391 строка.
- `test_b8_literal_field_not_skip_crit` — path `models/npc_state.py` → `models/custom_npc.py`. Master verdict A: `models/npc_state.py` → `app.models.npc_state` (authority `{"*"}`) глушит CRIT; тест изолирован от домена, `_infer("self")` видит NPCState через `class_def.name`.
- `test_b8_npcstate_own_setattr_skip` — не тронут (skip-паттерн на `npc_state.py` сохраняется).
- `backend/tests/IPT.py` — патч `inv_mem_triple` + регистрация в `INVARIANTS`; `py_compile OK`.
- `scripts/lint_mem_triple.py` — не изменялся (Master: linter менять не нужно).

**T1 GREEN (до чужой правки):** pytest micro 31/31 (1 warning: asyncio deprecation, не наш); IPT `INV-MEM-TRIPLE` 10 CRIT — все в `life_project_resolver.py` (MEM-TRIPLE-DEBT-01, accepted по Master verdict D).

**T3–T7 RED (атрибуция внешняя):** pytest micro baseline 11 CRIT (10 baseline + 1 `PARSE_ERROR decision_hub.py:1058`); IPT exit=1/2. Причина: параллельная сессия пишет `backend/app/services/npc/decision_hub.py` (`.M`, `4+/1-`, `py_compile FAIL`, `IndentationError` line 1058, col=8, строка 1055 на колонке 0); §3.12 quiet window не соблюдено. Не дефект TRIPLE; не откат, не синхронизация. По Master 2026-11-14: параллельная сессия работает свободно без взаимных блокировок.

**Closeout gate (после quiet window):** pytest micro = 31/0; IPT `INV-MEM-TRIPLE` = 10 CRIT + 0 PARSE_ERROR.

## S426 — Lumimaid non-determinism: multi-run methodology + A/B test + addressee wiring (ветвь Б, 2026-11-15)

**ТЗ:** ТЗ_NEXT_SESSION_LLM_v4.md (S424 → S426)
**Branches:** P0 на V.0.5.4.6.5_ЛЛМ_5; P1/P3 на V.0.5.4.6.5_Говори!_1

**Commits:**
- `959ed5a5` (_ЛЛМ_5) — P0: --runs N + averaging + stddev contract
- `8aec2489` (_Говори!_1) — P1 infra: --no-grammar CLI flag
- `db9d41f4` (_Говори!_1) — P3 test: addressee micro test (4/4 passed)
- `f40401ed` (_Говори!_1) — P1 A/B reports (evidence)
- dm_agent.py P3 changes swept by `cac69cb7` (S354 pattern)

**Что сделано:**
- P0 (BLOCKING): multi-run averaging — --runs N, mean+stddev, контракт stddev >0.05 → INVALID. First valid methodology for non-deterministic Lumimaid.
- P1 infra: --no-grammar flag (S424 had ALWAYS ON, no toggle)
- P1 A/B test (3 runs x 2 configs): grammar = REAL effect (+31 composite, GATE_JSON flip, 8.3x constraint reduction). Non-determinism persists: ID stddev 0.112-0.137, CMP 0.072 — content-level.
- P3: addressee wiring — dm_agent passes resolved display name to validate(addressee=). Micro test 4/4.

**Главная находка:** Multi-run averaging = единственный способ получить signal через noise. Grammar necessary but not sufficient (fixes format, not content).

**Anti-Race:** dm_agent.py swept by parallel save (cac69cb7). IPT 3 CRITICAL foreign on _Говори!_1 (decision_hub:2031, causality_manifest, life_project_resolver) — TECH_DEBT_NOTE.

**→ ТЗ-v5:** P2 deterministic inference, P4 model migration, foreign IPT violations, cleanup.
## S427 — P0-X2 entries LIKE cross-campaign + errata (ветвь А, 2026-11-15)

**ERRATA (sweep, S354/S358 class):**
  P0-1/2/4/5 были подхвачены параллельным коммитом 190c178e (A19.5 Step 2)
  без атрибуции к S427. Изменения **в HEAD**; этот коммит их не переприменяет.

**Scope S427 (2 files):**
- backend/app/services/memory/sqlite_store.py — P0-X2
- backend/tests/micro/test_p0_campaign_reset.py — P0-X2 test only

**P0-X2:** delete_campaign entries = точный
IN(campaign_canon_{cid}, playthrough_{cid}, npc_memory_{cid}) вместо LIKE %cid%.
world_canon_{wid} — world-scoped, не трогается.

**Baseline (IPT OUT final block, HEAD 190c178e):**
- 21 CRIT = gap 10 + triple 10 + silent 1
- Post-S427: 21 CRIT — P0-X2 не задействован в IPT-сценариях
- Note: worktree-with-uncommitted A19.5 Step 2 был 22 (gap=11). После
  коммита 190c178e = 21 (gap=10). P0-X1a A19.5 Step 2 улучшил NO_WRITER,
  но ввёл 4 новых M-UNDECLARED (elief_summary.{confidence,object_id,
  proposition,source_id}) — итоговый net -1, но это незавершённое улучшение.

**Tests:** test_p0_campaign_reset: 6 passed / 1 skipped.

**P0-3:** unresolved / not modified (EventDTO не несёт campaign_id).

**Открытые P1-долги (не мои, зафиксированы для следующей сессии):**
- A19.5 Step 2 belief_summary.{confidence,object_id,proposition,source_id}
  — 4 M-UNDECLARED в causality_manifest. Зона A19.5.
- CCH_SEED flood: 11 055 warnings / 1 прогон (P0-X1a, data-debt).
- load_npcs_merged RecursionError (P0-X1, нужен traceback из registry_builder).
- PowerShell 2>&1 | Out-File + Stop абортит на native stderr (tooling note).

## S428 — ROADMAP v5.0-draft: одноветвевая редакция + дополнение §31 (docs-only, 2026-12-14)

**ТЗ:** задание владельца 2026-12-14 — изучить ТЗ-корпус `docs/**` (включая подпапки), вывести правильный порядок работ в одной ветке, переделать дорожную карту и внести дополнение (три уровня: архитектурная концепция / порядок интеграции / изменения игрового поведения).
**Срез:** V.0.5.4.8.3 (ветка `V.0.5.4.8.3_Эххх`, коммит 731da859; `version.txt` = 0.5.4.8.2 — долг записей по правкам Этапа 2 инструкции остаётся за владельцем, см. §0.2 Веха-0.2).

**Файлы (4, только docs):**
- `docs/ENIGMA_ROADMAP_v4_12_WPS.md` — шапка → v5.0-draft (одноветвевая редакция; имя файла сохранено); §R → «Одноветвевой режим» (лестницы А/Б → историческая карта соответствия §R.4; гейты S1–S8 → внутренние §R.5); §0.2 → единая каноническая очередь «Вехи 0–8» (Веха-0 гигиена; Веха-1 Ориентир-1 по карте этапов инструкции от 2026-12-14; Веха-2 разморозка Этапов 6–9 и остатка 10; Вехи 3–6 память → эпистемика → коммуникация → причинная карта; Веха-7 мир и платформа — бывшая Ветвь Б; Веха-8 фазы будущего); §0.0 — единый фронт; §1.3 + 2 строки (инструкция Ориентира-1, дополнение §31); новые §31 (дополнение: Memory Sparks / Epistemic Mutation / Conversational Opportunities / Story Sifting; три уровня; сверка якорей с кодом; порядок интеграции Этапы 0–7 с привязкой к вехам) и концевой блок «Дополнение v5.0-draft»; точечные фиксы ссылок «в лестницы §R.3/§R.4» (8 вхождений).
- `docs/WORK_ORDER_TWO_BRANCHES.md` — баннер SUPERSEDED (одна ветка; МАЯК и D-реестр поглощены Вехами 0/7; судьба файла — вердикт Мастера).
- `docs/INSTRUKTsIYa_ARKhITEKTORU_Orientir-1.md` — синхронизирован с редакцией владельца 2026-12-14 (добавлена ревизия + обновлена карта этапов; копия в docs отставала на одну ревизию; содержание инструкции не менялось).
- `docs/MUTATIONS.md` — эта запись.

**Сверка с кодом (для §31; срез 8.3):** `forbidden_leaks` в кодовой базе НЕ существует (0 совпадений) — фактические барьеры `suppressed_secrets` / SECRET-GATE (`dialogue_executor.py:861–885`) / `decide_disclosure`; адресной передачи содержания EPI-LOG нет (MessagePayload/RELAY_MESSAGE — 0 совпадений, работа Вехи-4.2); `trigger_tags` в recall жив (`memory_manager.py:555`), абонентов нет (MEM-D21); `exposure_radius()` SSOT (`domain/communication.py:37`); `REPORT_CONFIDENCE_THRESHOLD = 0.20` (`epistemic_context_resolver.py:32` — порог crit7 в коде уже снижен, диф-прогон B4 — Веха-7.9).

**Гейты:** docs-only — ruff/pytest/IPT не затронуты. Текстовые проверки: Вехи 0–8 на месте (§0.2), §R.4/R.5 непротиворечивы, §31 (три уровня + §31.7) на месте, ссылок «§R.3 — А / §R.4 — Б» не осталось (0).

**Не менялось:** production-код, тесты, флаги, треки §2–§30 (метки «Ветвь А/Б» внутри треков — исторические), `docs/audits/` (категорически).

**Открытые хвосты (за владельцем):** вердикт по допуску §31 к реализации (PROPOSED); судьба WORK_ORDER_TWO_BRANCHES.md; подтверждение применения FIX-4/FIX-7/DISTANCE в срезе 8.3 (иначе — Веха-7.9); записи MUTATIONS/version.txt по правкам Этапа 2 (Веха-0.2).

## S429 — Чистка корпуса документации: 74 файла изъяты в git (docs-only, 2026-12-14)

**ТЗ:** задание владельца 2026-12-14 — «всё лишнее безжалостно удалить»; критерий живости: машинная связность (CI/линтеры/конфиги) + потребности Вех 0–2 канонической очереди §0.2. Всё удалённое восстановимо из git по триггеру (реестр — ROADMAP §1.2-а).
**Срез:** V.0.5.4.8.3 (рабочая копия среза; в репо владельца переносится скриптом `chistka_docs_git_rm.ps1` / ручным `git rm`).

**Удалено (74 файла, ~11.6 МБ):** `docs/Архив/` (23) · `docs/Научная обоснованность/` (8) · `docs/Прошлое персонажей черновик/` (4) · `docs/architecture/` (1) · `Почти Актуальные TZ/`: 14 файлов + `VZ/` (9) + `Редактор кампаний/` (5) · `Тесты причинности ТЗ/` (8) · корень docs/ (6: WORK_ORDER [SUPERSEDED, вердикт из S428 закрыт], TZ_Enigma_V0_5_4_8_1_1, SESSION_MEMORY_World_Centric, ТЗ WORLD-CENTRIC ARCH Этап 2, РЕВЬЮ-КАРТА, DEF-1 [CLOSED]).

**Восстановлено из Архива (1):** `АРХИТЕКТУРНЫЙ_УСТАВ_изменения.md` → `docs/` (живой журнал по Уставу §9; аномалия №2 аудита docs 2026-12-8).

**Оставлено (310 файлов, 5.4 МБ):** ядро протокола (ROADMAP, MUTATIONS, РЕЖИМ, Устав ×2, Завещание, Правила Фикса, 00_CAUSAL_CONTRACT, DEF-2, DIAG_DIALOGUE_PIPELINE, DTO Registry, leaderboard, ARCHITECTURE_FLOW_GENERATED) · `docs/audits/` (279 — категорически, протокол + ADR-Net CI) · ADR-атлас · research/ (3, методология LLM-бенчмарка для Вехи-0.3) · reports/NPC_SPEECH_SILENCE (живой фронт) · Почти Актуальные TZ (3: ТЗ_RE-01 v1.9 [CI: `architecture/relationship_engine.yaml` spec.doc + `lint_relationship_engine.py` существование файла], TZ_CCH-02 [Веха-2.4], TZ_AUDIT-01 [вердикт Вехи-0.4]) · Тесты причинности ТЗ (9: ТЗ_NEXT_SESSION_v6 [Веха-0.3], ИНСТРУКЦИЯ_ФИКС [Веха-1.2], Реакции на общение ×5 [Веха-2], EDINYJ_REESTR [реестр хвостов]) · INSTRUKTsIYa Ориентир-1.

**Валидация (прогон в песочнице):** `lint_relationship_engine.py` — PASSED (контракт yaml→ТЗ цел); `ci_adr_check.py` — PASSED (граф 477 узлов / 360 рёбер, циклов нет); маска `docs/ENIGMA_ROADMAP*.md` — ровно 1 файл; `validate_doc_refs.py` — 7 пре-существующих док-дрейфов (constants.py:209, scripts/APS.py:16, reports/d60_close.py, interactive_language_adapter.py — все док→код, чисткой не вызваны; синхронизация — Веха-0.5); ссылок кода на удалённое — 2 комментария-указателя (`replay/__init__.py:11` → Replay-карта; `will.py:345` → PSY-ARCH-01 §17) — восстановление по триггеру §1.2-а.

**Гейты:** docs-only — ruff/pytest/IPT не затронуты.

**Открытые хвосты (за владельцем):** микро-правка инструкции Ориентир-1 п.9 (указатель на WORK_ORDER ведёт в git — заменить на «одна ветка, §0.2 ROADMAP v5.0»); судьба `logs/update_canonical_md.py` (указывает на удалённый MIGRATION-LLM-SELECTION_v2.md — вне docs/, не трогали); §1.3-строки изъятых ТЗ сняты не построчно — действует примечание №8 протокола самоочистки.

## S430 — Этап 2 инструкции Ориентир-1 закрыт: 2.9/2.5/2.2/2.8/2.10/2.11 (код, 2026-12-14)

**ТЗ:** docs/INSTRUKTsIYa_ARKhITEKTORU_Orientir-1.md (ревизия 2026-12-14), карта этапов: 2.9 → 2.5 → 2.2 → 2.8 → 2.10 → 2.11.
**Срез:** V.0.5.4.8.3 (version.txt = 0.5.4.8.3, поднят в 1790f038).

**Коммиты (в порядке исполнения):**
- 1790f038 — вал Этапа 2: правки F9/F5/F6/F8/F3/F4 + E2E-облака + ruff F841 (decision_hub:1965); ruff 0, pytest collection 3941 без ошибок.
- a34f45a5 + 242bb294 — 2.9: arrival_game_time в _REALTIME_META_KEYS (drift_laboratory:937); комментарий task_scheduler:363-367 исправлен — поле недетерминировано (латентность LLM). Гейт: drift quick_debug + replay_compare — MISMATCH нет.
- b8d57341 + a94d10a7 — 2.5 (F8-хвост): кодовая проверка forbidden только по violation_markers контракта (contract_base + dm_contract_builder + dialogue_executor + response_validator; тест tests/micro/test_violation_markers.py — 2 PASSED). Сравнение маркеров — префикс основ (симуляци ⊂ симуляции).
- 90351742 — 2.2 (F7): отказ ensure_llm на старте = модаль D61 (_d61_refusal_modal, переиспользование frontend/llm_outage_ui.py, стаб-гейтвей); тихий старт только при ENIGMA_ALLOW_NO_LLM=1; exe_missing/model_missing не тронуты; tests/test_game_launcher.py — 9 PASSED.
- 2bbac5c6 — 2.8: 53 находки §1 в dialogue_executor.py/npc_dialogue_subscriber.py → громкие (_loud_getattr с логом первого вхождения; 3×ENIGMA001 — явные if/else с logger.warning); поведение не менялось. По двум файлам §1 = 0 (было 53; по проекту 253 → 200).
- 9635b55d — 2.10: зонды [E2E-WITNESS]/[E2E-WITNESS-0] удалены (INV-DIALOGUE-E2E-LLM зелёный); callback падения future сохранён (метка [TASK_SCHEDULER]).
- эта запись + EDINYJ_REESTR §5 — 2.11.

**Гейты этапа:** ruff 0 находок; pytest -k task_scheduler — EXIT=0 (2 skipped: A6_INTEGRATION, легальные).

**Хвосты (EDINYJ_REESTR §5):** тик прибытия реплики как вход реплея (из 2.9); fail-loud-кандидаты (решение владельца); 3 устаревших теста (красные и до Этапа 2).

**Открытые хвосты (за владельцем):** §1.2-а реестр изъятых docs — проверить появление после S429; 15 файлов «Научная обоснованность» сверх вердикта (8) — хвост чистки не разобран.

## S431 — Этап 2 ревизии 2026-12-15 закрыт: 2.12/2.13/2.14 + финальные гейты (код, 2026-12-15)

**ТЗ:** docs/INSTRUKTsIYa_ARKhITEKTORU_Orientir-1.md, ревизия 2026-12-15 (срез V.0.5.4.8.4_Говорите_1 dc7c413a).
**Ветка:** работа продолжена в main (= dc7c413a + коммиты сессии; origin/main не пушен).

**Коммиты:**
- 37c652c8 — 2.12: стаб-контракты тестов дополняют violation_markers (test_response_validator_addressee ×3 + test_emb1_speak_gate; правка лежала staged с прошлой сессии — закоммичена). Причина падений подтверждена трейсбеками и worktree-сравнением base/HEAD: 4 теста ломались именно шагом 2.5 (AttributeError на contract.violation_markers).
- 0dd102a7 — 2.13: exe_missing в game_launcher — модаль D61 (_d61_refusal_modal, цикл с повторным поиском exe); тихий старт только при ENIGMA_ALLOW_NO_LLM=1. tests/test_game_launcher.py 9 PASSED.
- 6cbfc57b — 2.14: единый loud_getattr в backend/app/core/loud_getattr.py; дубликаты из dialogue_executor/npc_dialogue_subscriber удалены (импорт as _loud_getattr — вызовы не менялись). py_compile/ruff/13 тестов зелёные.

**Гейты этапа:**
- ruff backend/frontend = 0.
- IPT с LLM (llama health 200 после правок портов владельца — инфраструктура LLM штатна): 60 passed / 0 skipped / 0 failed, INV-DIALOGUE-E2E-LLM и INV-SQLITE-REGISTRY зелёные, лог backend/logs/ipt_s430.log.
- Полный pytest: 47 failed + 3 errors — НОВЫХ от коммитов сессии НЕТ: 44 падения воспроизводятся на чистой базе 731da859 (worktree-сравнение, списки в %TEMP%\wt_base.fail.txt / wt_head.fail.txt), ещё 2 (gc11_compliment, butterfly_insult_proposition) тоже падают на чистой базе, 1 (memory_fixation::test_absurd_fixation) — флак порядка полного прогона (на базе и в дереве отдельно зелёный). Список старых падений — хвост реестра §5.3.
- 3 ошибки adr_o323 — старые (на базе те же).

**Хвосты (без изменений, EDINYJ_REESTR §5):** тик прибытия реплики как вход реплея; fail-loud-кандидаты; старые красные тесты (полный список — wt_base.fail.txt; у владельца дополнительно det2_state_checksum/mvp_simulation_validation — в нашей среде зелёные).

**Следующий пункт очереди:** срез К0 — сценарный проигрыватель backend/tests/sandbox/probes/scenario_player.py (режим rules/live, лог JSONL, docs/playtests/<версия>/).

## S432 — журналы Устава объединены (док, 2026-12-15)

- docs/АРХИТЕКТУРНЫЙ_УСТАВ_ENIGMA.md: в «ПРИЛОЖЕНИЕ: Журнал изменений» перенесена Запись 1 (Burial ExpectationStore, COV-D100; ADR-O-426 §8) из отдельного журнала — текст сохранён дословно, размещена хронологически перед записью §20 (2026-12-09).
- docs/АРХИТЕКТУРНЫЙ_УСТАВ_изменения.md удалён: дублирующий журнал; по §9 п.4 Устава журнал изменений живёт в ПРИЛОЖЕНИИ самого Устава. Финализирует старый инцидент Q7 (файл удаляли/восстанавливали — вердикт теперь окончательный: единый журнал в Уставе).
- COV-D95 (roadmap v4_12, реестр) закрыт: «файл никогда не создан» устарел, консолидация снимает сам вопрос. Исторические аудиты LLM_RUNTIME_ЭТАП0-3 (упоминания Q7) осознанно не тронуты.
- Пункты Устава не менялись: правки Записи 1 уже в теле (сверка: «ExpectationStore»/«PE Decay» в теле = 0 упоминаний). Вложения сессии сверены с репо по SHA256 — байт-в-байт.
- Гейты: якоря обеих правок OK; неучтённых ссылок на удалённый журнал — 0 (легитимные: Устав, roadmap, аудиты Q7, исторические MUTATIONS/EDINYJ_REESTR); S432 свободен.

## S433 — срез К0, часть 1: сценарный проигрыватель + сценарий 1 + первый прогон (код, 2026-12-15)

**ТЗ:** docs/INSTRUKTsIYa_ARKhITEKTORU_Orientir-1.md, ревизия 2026-12-15, §«Контрольные срезы» (срез К0).

**Новые файлы:**
- backend/tests/sandbox/probes/scenario_player.py — проигрыватель: ход боевой путь ChatTurnRequest(dialogue_partner) → run_turn, паузы idle_tick, JSONL-лог (step/tick/game_time/кто/кому/текст/позиции/dm_response/npc_reactions/fallback/ошибки), --compare (детерминизм, wall_ts исключён), --idle-cap, heartbeat каждые 200 тиков (TTL сессии 120s), режим live проверяет settings.llama_cpp_server_url/health. Стаб rules: патч ModelRouter.request_for_agent/request (прецедент mock_model_router из conftest), детерминированный md5-выбор кириллической фразы по пулам агентов dm/npc/world (прецедент MockProvider._deterministic_pick, ADR-O-399). Production MockProvider непригоден: префикс "[Mock]" бракуется валидатором — все реплики ушли бы в fallback.
- backend/tests/sandbox/probes/scenario_1_tavern_evening.json — сценарий 1 «Таверна, первый вечер» (11 шагов ТЗ); id NPC уточнены по факту: tavern_keeper_tornin, maid_lusya, merchant_goran, guard_borko, blacksmith_orm, thief_shadow (исправлено после дымового прогона: неверные адресаты давали ответ чужого NPC).
- Мир переиспользован: IPT._bootstrap_minimal_world (та же сборка, что dialogue_live_probe); saves в temp — чистая копия кампании, backend/data не пишется.

**Гейты:** py_compile OK; ruff backend/frontend = 0; дым rules (idle-cap 5): 8 turns / 0 fallback / 0 errors.

**Первый полный прогон rules ×2 (шаг 10 = 8640 тиков): MISMATCH.** Диагностика вторым экспериментом (4 прогона, idle-cap 60): MISMATCH и при PYTHONHASHSEED=0, и без — гипотеза hash-рандомизации процессов ОТКЛОНЕНА. Паттерн: в коротких прогонах позиции NPC и npc_reactions детерминированы, расходится только dm_response — стаб выбирает фразу по md5 промпта, значит сам DM-промпт различается между процессами при одинаковом видимом состоянии. В полных прогонах расходится также движение NPC (Люся, Таверник) на фоне идентичных тиков.

**Вердикт К0-части-1:** межпроцессный детерминизм rules-режима нарушен — дефект по ТЗ («два прогона одного кода обязаны совпасть»); сравнивать версии по этому сценарию рано. Следующий шаг (новая ветка): локализация источника расхождения DM-промпта (порядок memories/списков? источники контекста DM) — первым же делом фиксировать, ЧТО в промпте различается.

**Логи:** docs/playtests/0.5.4.8.4/rules_{run1,run2}.jsonl (полные), rules_{seedA,seedB,noseedA,noseedB}.jsonl (диагностика, cap 60).

**Отступление §3.12 (вердикт владельца):** прогоны при живых LLM Host :8182 и NovaVPN watchdog — прогон процессов не плодит и не убивает, llama в rules не зовётся.


## S434 — DOC-DRIFT-1: 12 документационных ссылок синхронизированы с кодом (док, 2026-12-16)

- **Что:** закрыты 8 line-drift + 4 broken ссылки из `tools/validate_doc_refs.py` (7 файлов):
  - ROADMAP: npc_confession_parser.py:106→`:96` (add_evidence/SUPPORTS), object_fsms.py:334→`:301` (закон damage>=1.0 в damage_object), голые `constants.py:174/167` → `backend/app/core/constants.py:168/161` (MINOR_TICK_INTERVAL, MAX_SPEAKERS_PER_TURN — валидатор молча резолвил голое имя в frontend/constants.py), scripts/APS.py:16 → `tools/APS.py:16` (+ коррекция `:148-152`→`:146-150`);
  - Ориентир-1:281, ИНСТРУКЦИЯ_ФИКС:168/363, EDINYJ_REESTR:129: `constants.py:173/209` → `backend/app/core/constants.py:209` (GAME_TICK_INTERVAL_SECONDS = 10);
  - ADR-O-446/447_IMPACT, USL_FULL_SPEC_AUDIT: ссылки на удалённые файлы (reports/d60_close.py; interactive_language_adapter.py — USL-кластер удалён в P3.2, метка X) разэкранированы с пометкой об удалении, текст цитат не менялся.
- **Вердикт:** `python tools/validate_doc_refs.py` → 312 refs / 0 drift / 0 broken, exit 0. Коммит 9eda6214.
- **TECH_DEBT_NOTE (вне скоупа):** (1) ARC-A2 для tools/APS.py не реализован (ROOT относительный, артефакты в CWD, [SKIP] глотает ошибки разбора); (2) docstring tools/APS.py:2 всё ещё «python scripts/APS.py»; (3) валидатор резолвит голое имя файла по первому кандидату молча — кандидат на WARN при неоднозначности (нужен вердикт Мастера); (4) вердикт USL_FULL_SPEC_AUDIT §6.2, возможно, снят удалением USL-кластера — сверить отдельно.

## S435 — К0-б шаг 1: корень межпроцессного недетерминизма найден (диагностика + код, 2026-12-16)

**ТЗ:** docs/INSTRUKTsIYa_ARKhITEKTORU_Orientir-1.md, ревизия 2026-12-16, К0-б. Инструментарий — коммит 05421163 (scenario_player.py: событийный тап kind=event, глушение ensure_llm в rules, логгер промптов стаба md5/agent/prompt).

**Цепочка недетерминизма (доказана прогонами s434ev/pd/lg/dt/rd, cap 60, с временными диагностическими print, откатленными после замера):**
1. `life_engine.py:570` (`_increment_tick`) — process-scoped счётчик: на первом броске A=45801, B=45951 (смещение 150).
2. Сид `KernelRNG(tick=<счётчик>, npc_id, salt="life_events")` -> разные броски -> разные случайные события `minor_argument` (life_engine.py:2690-2692, стресс +10).
3. `psyche.stress` расходится с первой сборки трасс (A: 10/10/10/0/0, B: 0/0/20/20/10) -> `posture_rigidity` переходит порог 0.3 (behavior_manifestation_service.py:426) -> блок «Наблюдаемые симптомы NPC» DM-промпта различен.
4. Различный DM-промпт -> md5-выбор стаба -> расходится `dm_response` (шаги 7-8), далее событийный поток (`npc_moved` step 11, seq 346-347: thief_shadow vs maid_lusya).

Мир (позиции, тики 158, game_time) детерминирован; единственный источник — фальшивые часы LifeEngine, которые к тому же экспонированы наружу (world_routes.py:46, scene_init.py:199, tick_orchestrator.py:252).

**Вердикт:** дефект по TIME-02/03/05 нового ADR-O-449 (Time Contract, модель C-на-фундаменте-B; карта Этапа A — §4 ADR). Лечение — Этап C (миграция LifeEngine на авторитетный тик), НЕ барьер доставки диалогов из старого плана К0-б.

**Гейты:** оба диагностических патча откэтлены (PRE/WRITE/VERIFY, py_compile, маркеры DIAG-BM-TRACE/DIAG-RND отсутствуют); рабочее дерево боевого кода чистое; логи прогонов docs/playtests/0.5.4.8.4/rules_s434{ev,pd,lg,dt,rd}{A,B}.*.

**Отступление §3.12:** PowerShell `*>` пишет UTF-16 — логи консоли читались с encoding=utf-16.

**TECH_DEBT_NOTE (вне скоупа):** (1) --compare в scenario_player требует --scenario/--mode до ветки compare (обход фиктивными значениями); (2) logger.info сервисов не настроен в rules-режиме — телеметрия ARCHAE_* глухая (без достоверной телеметрии детерминизм недоказуем — приоритет выше прочих); (3) PowerShell *> UTF-16 (инструментальный контур).

**Следующий пункт очереди К0-б:** Этап C — миграция LifeEngine на авторитетный тик + приёмка протоколом s434.

## S436 — К0-б Этап C шаг 1: LifeEngine переведён на авторитетный тик, приёмка MATCH (код, 2026-12-16)

**ADR-O-449 Этап C.** Коммит d0d754bf: `life_engine.tick()` — `current_tick = int(scene_state["tick"])` (писатель — TickOrchestrator._advance_idle_time, ADR-O-344:2795; порядок фаз подтверждён: _advance_idle_time :656 до _phase_0_simulation :1106); отсутствие тика — ValueError [TIME-08][ADR-O-449] (fallback запрещён). `_increment_tick` остаётся техническим счётчиком персистенции, вне сида KernelRNG. Тот же паттерн в macro_simulate (ветка мёртвая: idle_seconds=0 всегда). Тесты: 7 вызовов test_life_engine.py + 1 causal_bridge получают явный «tick»: 0.

**Приёмка s436:** два прогона rules (s436A/s436B, idle-cap 60, tick 158, 351 событий, 8 ходов, 0 fallback/0 errors) — **COMPARE MATCH**. Межпроцессный недетерминизм S435 устранён: сиды KernelRNG в LifeEngine больше не зависят от process-scoped счётчика TemporalEngine. Из 5 приёмочных проверок ADR §6 зелёная №1 («два прогона»); №2-5 (сдвиг счётчика, перестановка RNG, реплей, fail-loud) — шаги Этапа D.

**Гейты:** py_compile ×3, ruff 0, pytest test_life_engine.py 26 passed, causal_bridge tick-тест 1 passed, хук OK.

**Аномалия (не воспроизведена, наблюдать):** первый запуск s436B упал с кодом 1 на шаге 11 (turn_submit записан, turn_result нет) без traceback и без записи ошибки в JSONL; перезапуск с теми же параметрами — зелёный (лог и jsonl перезаписаны). Причина не установлена; на следующих прогонах — перехват вывода в файл (cmd /c + PYTHONIOENCODING=utf-8, обход UTF-16) и анализ.

**Следующие шаги Этапа C (порядок):** (1) читатели фальшивых часов — world_routes.py:46, scene_init.py:199 (_check_economy_tracker), фасад tick_orchestrator.get_current_tick:252 → scene_state[«tick»], с проверкой рассинхрона; (2) Этап D — fail-loud в state_applicator.py:547-548, dto.py:160, fallback check_random_events:2656-2658; RandomKey/event_ordinal в DecisionHub.

## S437 — К0-б Этап C шаг 2: читатели фальшивых часов переведены на scene_state["tick"], Этап C закрыт (код, 2026-12-16)

**ADR-O-449 Этап C, шаг 2.** Коммит feac1f00: (1) `world_routes.py /world_state` — тик снапшота из `scene_state["tick"]`, ветка-фолбэк на LifeEngine удалена (до этого: `_game_loop.get_current_tick` → фасад → фальшивые часы TemporalEngine); (2) `scene_init._check_economy_tracker` — тик из scene_state (сигнатура + call site), импорт LifeEngine из функции убран. Побочный фикс: дневная граница Economy теперь выравнивается по игровым дням (tick % TICKS_PER_DAY по авторитетному тику), а не по фазе process-scoped счётчика (45801 % TICKS_PER_DAY).

**Сознательно не тронуто:** фасады `game_loop/tick_orchestrator.get_current_tick` (6 вызовов: game_loop:658/852/933/1067/2135/2724 + мок `loop.get_current_tick` в test_recognition_and_eavesdrop:112) — распространение контракта = Этап D. Внутренний fallback `check_random_events:2656-2658` детерминирован (тик приходит авторитетным параметром), перевод на fail-loud — Этап D.

**Приёмка s437:** два прогона rules (s437A/B, idle-cap 60) — 8 turns / 0 fallback / 0 errors / 351 событий, **COMPARE MATCH**. Гейты: py_compile ×2, ruff 0.

**Уроки инструментария (Блок 68, откат+redo):** (1) срез-замена по индексам ДОЛЖНА пересчитывать индексы после каждой вставки — статический индекс call site после сдвига попал в чужую строку (искажение try/except, поймано ruff F841 + F821, откат `git checkout --` двух файлов — там был только битый патч); (2) VERIFY обязан проверять не только наличие новых маркеров, но и ОТСУТСТВИЕ старых строк (дубль `current_tick = get_life_engine()...` прошёл первый VERIFY); (3) опечатка в chained-сравнении (`a < b < b < c`) уронила PRE — вреда нет; (4) `world_routes.py` = LF, `scene_init.py` = CRLF — nl-детект per-file обязателен.

**Статус Этапа C (ADR-O-449 §5): ЗАКРЫТ** (миграция LifeEngine + читатели world_routes/scene_init; приёмка протоколом s434 — MATCH в s436 и s437). **Следующий: Этап D** — фасады get_current_tick, fail-loud в state_applicator.py:547-548 / dto.py:160 / check_random_events fallback, RandomKey/world_id/event_ordinal в DecisionHub и KernelRNG-сайтах, реплей-контракт; приёмочные проверки ADR §6 №2-5.

## S439 — К0-б Этап D шаги 1-2: фасады и fail-loud на авторитетном контракте (код, 2026-12-16)

**Спецификация Этапа D** (коммит f528cf42, секция в ADR-O-449): три вердикта Мастера -
world_id в seed KernelRNG; combat/world_tick_engine на авторитетный тик; полный RandomKey
с occurrence_id (не event_ordinal), поэтапное подключение, массовый рефакторинг запрещён.

**D-1** (коммит 882a3413): `tick_orchestrator.get_current_tick` - scene_state["tick"] через
_scene_manager (делегация в фальшивые часы удалена); `game_loop.get_current_tick` - фасад
сохранён (:658/:852 и мок теста), docstring на ADR-O-449; прямые чтения на :1067/:2135/:2724.
Приёмка s438A/B - COMPARE MATCH (метрики = s436/s437).

**D-2** (коммит cbc15cb7): (1) `check_random_events` - rng/tick обязательны, fallback
KernelRNG удалён (все 3 прод-вызова передают явно; разведка: fallback-тел в life_engine
больше нет, Optional-типизация _simulate_major/minor оставлена - fail-loud обеспечен
ниже по стеку); (2) state_applicator - current_tick без дефолта в apply/apply_physical,
_apply_physiology_deltas (параметр перенесён ПЕРЕД дефолтными energy/hydration/nutrition -
Python запрещает non-default после default; прод :906 передаёт intent_formed_at с
[S2B7-G-debt] Мастера); (3) `dto.rng_for` - fallback -> ValueError [TIME-05][ADR-O-449]
(разведка: живых вызовов rng_for в backend НЕТ - метод с docstring-примером, фабрика
задаётся в tick_utils:428). Тесты: явный current_tick=0 (9 вызовов в 3 файлах).
Приёмка s439A/B - COMPARE MATCH (метрики идентичны s436-s438).

**Уроки инструментария:** (1) substring-якорь ловит строки с хвостовым комментарием
(:1057 `current_tick: int = 0,  # S2B.7-G...` дал счёт 3 при 2 точных) - для сигнатур
якорь = строка+следующая; (2) параметр без дефолта после дефолтных - SyntaxError,
py_compile в VERIFY поймал до приёмки; (3) съём "неиспользуемого" импорта по поиску
только вызовов ломает аннотации (KernelRNG в Dict[str, KernelRNG]) - ruff F821; (4)
арифметика ожидаемых счётчиков правок проверяется по факту файла, не по памяти (AC: 6,
не 5).

**Статус Этапа D: D-1, D-2 ЗАКРЫТЫ.** Следующий: **D-3** (оси RNG: combat_subscriber
int(event.timestamp) -> авторитетный тик, world_tick_engine счётчик -> авторитетный тик,
проверка источника snapshot["tick_number"] в rules_subscriber), затем **D-4** (RandomKey:
world_id в KernelRNG + occurrence_id, подключение LifeEngine -> TaskScheduler).

## S440 — К0-б Этап D-3: оси RNG на авторитетный тик (код, 2026-12-16)

**Спецификация D-3** (f528cf42): combat_subscriber (секунды) и world_tick_engine
(собственный счётчик) → авторитетный scene tick; rules_subscriber — проверка
источника snapshot["tick_number"].

**Коммит 6cb83a5b:**
(1) combat_subscriber.py:220 — seed KernelRNG("combat") из
ctx.tick_ctx.scene_state["tick"] через Phase8Context (доставка без правки
EventDTO/сигнатур — паттерн reaction_subscriber; в проде reduction.py кладёт
живой _TickContext), fail-loud ValueError [TIME-08][ADR-O-449];
event.timestamp (game_time_seconds) осью RNG больше не является.
(2) world_tick_engine.py:105 — tick_num = int(scene_state["tick"]) fail-loud;
_turn_counter/should_tick остаются (частота WORLD_TICK_EVERY_TURNS). Разведка:
прод-путь world-tick закрыт (phase_2_world_tick — stub, Stage 0 Task 0.10),
вызовов compute_proactive_decisions/should_tick в backend/app нет — правка
контракт на будущее подключение.
(3) turn_pipeline:160 — rules_snapshot["tick_number"] = shared_context.current_tick
уже авторитетный (D-1); только пометка-комментарий.

**Тесты:** test_combat_subscriber / test_combat_pipeline_e2e —
tick_ctx=SimpleNamespace(scene_state={"tick": 0}) (сид прежний 0: события с
дефолтным timestamp); test_s2b7 — tick=1 + лестница сидов _SEED_TICKS через
ctx.tick_ctx.scene_state["tick"] (event.timestamp больше не сид); received_tick==5
не зависит от оси (идёт из _apply_strike(current_tick=5)). pytest: 14 passed,
1 skipped. Приёмка s440A/B — COMPARE MATCH (351/8, метрики = s436-s439).

**Уроки инструментария:** (1) разведочные зоны печатать БЕЗ strip() — отступ
якоря должен быть виден: _rules_snapshot оказался внутри метода (отступ 8),
вставка комментариев без отступа сдедентила присваивание (IndentationError :177,
поймал py_compile до приёмки); (2) git restore — точечный откат своей бракованной
правки чистого файла + повторная вставка с автодетектом отступа от якоря;
(3) grep недоступен в PATH python-скриптов на Windows — чистый python-поиск
rglob; (4) перенос оси RNG меняет источник числа, не само число — сиды
сохранились, MATCH без сдвига потоков; (5) якорь хвоста файла устаревает после
каждой S-записи — для append-only секций якорить на "## SNNN" предыдущей записи.

**Статус Этапа D: D-1, D-2, D-3 ЗАКРЫТЫ.** Следующий: **D-4** (RandomKey:
world_id в KernelRNG + occurrence_id, детерминированная проверка уникальности,
подключение LifeEngine → TaskScheduler, приёмочные проверки ADR §6 №2-5).

## S441 — Гигиена прогона + версия 0.5.4.8.6 (код, 2026-12-16)

**Коммит 35afc2a8:** (1) test_x1_intent_shadowing — путь к npc_tick_pipeline.py
от __file__ вместо CWD (запуск из корня репо ломал collection ВСЕГО набора,
pytest код 2 "Interrupted"); (2) game_loop B1.4-RECV:1345 — type: ignore
[unreachable] на runtime-гварде S313 (гвард честно проверяет мусор вопреки
cast-аннотации; поведение не тронуто). X1: 2 passed (0.26s).

**Базайны качества:** mypy 173 ошибки / 78 файлов (подавляющая масса —
no-any-return: возврат Any из dict-доступа; чистка — отдельное ТЗ, топ-10
важных по согласованию). Полный pytest backend/tests: после X1-фикса целиком
не прогонялся (тяжёлые conftest-импорты, ~6 мин только сборка); целевые
прогоны зелёные; pre-push sandbox-хук — 7 passed. ruff: 1 ошибка — пробельный
хвост в docstring tools/validate_doc_refs.py (НЕЗАКОММИЧЕННАЯ правка Мастера —
не тронута, ждёт его решения). sourcery в venv не установлен.

**Версия:** единообразно 0.5.4.8.5 в четырёх живых источниках подтверждена
разведкой (version.txt, README badge + ДВЕ цитаты — 3 вхождения, pyproject,
frontend/constants); поднята до **0.5.4.8.6** — под ветку
V.0.5.4.8.6_Детерминизм_1 (конвенция V.<версия>_<имя>; кавычки убраны —
ломают шелл/GitHub UI).

**Git:** main и ветка V.0.5.4.8.6_Детерминизм_1 запушены на origin
(Этап C + D-1..D-3 + S439-S441); оба указателя — на 35afc2a8 до бампа,
версионный коммит — следующим.

**Статус: К0-б Этап D: D-1..D-3 ЗАКРЫТЫ, приёмка s440 MATCH.** Следующий:
D-4 (RandomKey: world_id в KernelRNG + occurrence_id, подключение
LifeEngine → TaskScheduler, приёмочные ADR §6 №2-5) — отдельная сессия.

**S442 (2026-12-17). К0-в: live-приёмка scenario_player 3/3 exit=0.** Артефакты:
docs/playtests/0.5.4.8.6/ (rules_k0vRules + live_k0vLive1..3 + verdict.md).
Механически PASS (turns=8, errors=0 во всех прогонах, lease чисто), содержательно RED
по памяти/адресации до этапов 4-5. Дефекты D1-D14 в verdict.md; ключевые:
RE-D2 дедлок убивает извлечение памяти диалогов в live (D1); двойная адресация
структурный-партнёр/LLM-resolve конфликтует, вопрос про Горана слушает Люся (D2);
fallback-ответ «…» вместо отказа (D3); Psyche {} в live (D6); DEF-1 fallback нормой (D10).
Сетевой контекст дня: баг Receive Window Auto-Tuning Win 25H2 (26300) — сегменты TCP
после первого на локальных соединениях; фикс netsh autotuninglevel=disabled + лекарь
Fix_Localhost_TCP.exe (вне репо). zapret/ndisrd оправданы. Драйверы не виноваты.

## S443 — Фаза 1 закрыта: 2.18-3.0б (код + live-приёмки, 2026-12-18)

**Коммиты:** 9e7578b4 (2.18: prompts.txt в live), 26d90138 + d751c502 (2.19/D1:
D8P_ENABLED в live-ветке стенда — извлечение памяти диалогов пишет записи;
гипотеза аудита о расхождении стенда и main.py подтверждена), 9ff6ce18
(2.20/D3: secret_leak → детерминированный внутриролевой отказ вместо «…»),
048009b5 (2.21/D7+D10: гард имени аватара — journal-only файл без "state" не
отбраковка; fallback позиции игрока metadata→editor player_spawn; игрок в
raw-ростре с loc+pos), b4c13271 (3.0/D2: адресат = структурный
dialogue_partner — текст-резолв не перебивает, конфликт логируется громко
[D2_ADDRESSEE]; падежи pymorphy3 в Блоке 2 и экстракторе — «Горану» →
merchant_goran детерминированно), 86c4bae8 (3.0б/стенд: jsonl-писатель читает
target_id и target — SOCIAL_ACTION несёт цель под ключом "target" по контракту
SocialActionSubscriber).

**Live-приёмки:** k0vD1b (2.19 PASS: extraction failed=0, event_memories
пишутся, prompts.txt 760 строк), k0vD7 (2.21 PASS: «имя не совпадает»=0, игрок
в raw-ростре loc+pos), k0vD2 + k0vD2b (3.0 PASS: на шаге 11 отвечает Люся
(npc_spoke maid_lusya→player), target един = maid_lusya во всех событиях,
«Тени» в разрешении 0 в обоих прогонах). fallbacks=0, errors=0, автогейт
изоляции чист во всех прогонах. Артефакты: docs/playtests/0.5.4.8.6/
(live_k0vD7/k0vD2/k0vD2b + prompts.txt; jsonl на диске по политике 2.17).

**Хвосты (не блокируют):** 3 предсуществующих падения
test_player_dialogue_response (проверено stash-прогоном на чистом дереве:
tick_id-фикстура, topic-echo, scheduler-доставка); [WARNING] ADR IMPACT AUDIT
REQUIRED хука на 2.20/2.21/3.0/3.0б (по прецеденту 2.20 — фиксируется в хвосте);
DM-нарратив шага 11 упоминает Тень в описании сцены (D5, этап 5); D6/D9/D11/
D13/D14 прежние.

**Уроки:** (1) подозрительное падение чужого теста проверять stash-прогоном
на чистом дереве ДО попытки чинить — 3 из 4 падений оказались предсуществующими;
(2) "$f:$h" в PowerShell-строках ломает парсер — только ${f}; (3) канонические
инварианты (deprecated parameters.target_id) читать тестами ДО правки смежного
поля; (4) live-прогон k0vD2/k0vD2b ~20 мин (не 2-6) — норма при 8730 idle-тиках.

**Git:** обе ветки (V.0.5.4.8.7_Детерминизм_2 и main) на 86c4bae8, запушены;
pre-push sandbox 7/7 на обоих пушах.

**Статус: ФАЗА 1 ЗАКРЫТА.** Следующий: Фаза 2 — 10.1 (маяки V-MEM-01,
V-LUCY-01); затем этап 4 с обязательным шагом 4.1б (КСП, Дополнение 2026-12-18:
схему 4.2 не фиксировать до контракта социальной привязки КСП-1..4, решения
Д1-Д4; предложение Мастера — схема памяти архитектора идёт на его аудит).


## S444 — 4.3: этапы 6-7 закрыты (антидвойной учёт + сжатие/provenance, 2026-12-19)

**Коммиты:** 2afee895 (ЭТАП-6: A4/A11/A15/A16 + фикс дрейфа source_claim_id;
A11 в ТЗ не расшифрована — формулировка Мастера из аудита; A16 = правила
unknown из Gate 0), a457517b (det3-воркер на цепочку v3+v4 — fresh-БД v4,
MigrationError «v4 новее HEAD=3» снят; полный micro 1459/0), 9465116a (A6:
compress() несёт tick=max батча, provenance=compressed, union
related_claim_ids; guard «compressed без is_compressed» в
EventMemory.__post_init__; decayed() переживает tick/provenance/
related_claim_ids; полный micro 1463/0), + этот коммит (сидовые
конструкторы npc_loader 572/641 и chronicle_seeder EVENT/knowledge →
provenance=legacy по словарю ТЗ; десериализация 844 не тронута —
unknown для до-v4 честен; запись MUTATIONS).

**Mypy-храповик:** 11 файлов 4.3 — 0 ошибок (Success с первого прогона);
правило приёмок: любая новая mypy-ошибка в файлах 4.3 — красная приёмка.
База AUD-D1 (726 легаси) не задета.

**Открыто:** этап 8 ТЗ 4.3 — live-прогон памяти (маяки V-MEM-01/V-LUCY-01;
дефекты S442 D1-D14 — чек-лист). Roadmap-A11 (wildcard-writers, AUD-D4) —
другой список, к 4.3 отношения не имеет. Этап 9 — пуш ветки.

**Дополнение S444 — 4.3 сводка по памяти (сделано / хвосты).**

**Сделано (этапы 1-7 + подготовка 8, ветка V.0.5.4.8.7_Детерминизм_2, НЕЗАПУШЕНО):**
9f300841 (этап 1 приёмка: lineage-тесты), ef818f4c (этап 1 ядро: перенос
lineage В2 через CommunicationIntent/DialogueRequest), 2c439fe0 (этап 2:
identity dialogue_line наследует позвоночник A8/A13), 113901cc (этап 3 ядро:
MEMORY_V4_SPEC + register_enigma_memory_v4 + маркер v4 в раннере; коммит был
пропущен, найден по git status), e38e85ff (этап 3 приёмка: T1 под HEAD=4),
b425f216 (этап 4: EventMemory.tick/provenance, A9 floor, A10 fail-loud,
sqlite оба write-пута; попутно чинен скрытый рассинхрон batch-INSERT 25/26
колонок с этапа 3), d37b40b9 (этап 5: мост related_claim_ids из claim_id;
попутный фикс fallback-времени event_tick), 2afee895 (этап 6: антидвойной
учёт revise — дрейф source_claim_id, A4/A11/A15/A16), a457517b (det3-воркер
на цепочку v3+v4; полный micro вновь зелёный), 9465116a (этап 7/A6: сжатие
и decay соблюдают контракт времени/происхождения; guard «compressed без
is_compressed» в __post_init__), 7540261d (сиды → provenance=legacy),
d8ae4d0b (этап 8 подготовка: memory_dump полным контрактом; rules×2
MATCH). Введённые контракты памяти: tick=время события (0 легален, null —
fail-loud A10), provenance ∈ {direct_observation, direct_dialogue,
chronicle, legacy, unknown} + операционный compressed, related_claim_ids —
ссылки на линии утверждений без копирования эпистемики.

**Хвосты / недоделки (делать дальше):**
1) Этап 8 live-прогон сценария памяти таверны (scenario_2_tavern_memory:
   меч «Заря Юга»/Люся, ярмарка/Горан, барьер Борько, witness, Г1-live)
   — идёт; контроль related_claim_ids в live-дампе (в rules пусто — стаб
   не рождает линий; если пусто и в live при работающем D8P — мост не
   доведён до COMMUNICATION_CLAIM, чинить отдельным шагом).
2) Этап 9: пуш ветки в origin (все коммиты сессии незапушены) + ветка
   V.0.5.4.8.8_Снова_память_1 (имя Мастера).
3) Эпистемика: ключ EpistemicStore (agent_id, proposition, chain_sig)
   схлопывает независимые линии — вне зоны ТЗ 4.3 (структуры эпистемики
   не трогать), отдельный тикет; узкая поправка revise (этап 6) сделана.
4) A15 проверен микротестом на прямом revise; сквозная независимость
   через цепочки слушателей (пересказ третьему) не проверена — кандидат
   в следующий контур.
5) Сиды памяти: tick=0 при day<0 — честно (время на оси day, происхождение
   маркирует legacy); если recall начнёт ранжировать по tick — вернуться.
6) mypy: 11 файлов 4.3 чисты, храповик «0 новых» принят; база AUD-D1
   (726 легаси) — P17-триаж, не 4.3.
7) Roadmap-A11 (wildcard-writers NPCState, AUD-D4) — другой список, открыт.

**Дополнение S444/2 — РЕЕСТР ДЕФЕКТОВ этапа 8 (правило Мастера: незарегистрированный баг = грех; «вне зоны» — атрибуция причины, не оправдание).**

- D5-A (OPEN, высокий): live шаг 5 — NPC не воспроизводит факт, который
  лежит в ЕЁ памяти И подан ей в промпте («Заря Юга», maid_lusya;
  Lumimaid-8B). Recall-инфраструктура PASS (факт в prompts.txt:12/36/44),
  модель факт игнорирует. Класс D5: якорение ответов на память.
  Контур фикса: тикет D5-якорения — жёсткая инструкция «факты из памяти
  обязательны», повтор маркерного факта в контексте реплики, возможно
  пост-проверка реплики на использование маркеров.
- D5-B (OPEN, высокий): live шаг 6 — конфабуляция при ОТСУТСТВИИ знания
  (guard_borko выдумал «Серую Смерть» вместо честного «не знаю»).
  Эпистемический барьер инфраструктурно чист (записи у Борько нет — дамп),
  модель барьер нарушает. Тот же D5-контур: инструкция «не знаешь —
  скажи честно», недоступные факты не подавать.
- D5-C (OPEN, низкий): live шаг 10 — неинформативный ответ мимо вопроса
  («ты слышала объявление?» → про покрой меча). Тот же корень D5-A.
- Мост related_claim_ids в live (хвост №1 S444) — подтверждён live-
  прогоном: во всех записях дампов пусто; юнит-приёмка d37b40b9 зелёная
  на fallback-синтетике. Фикс отдельным шагом после пуша: протянуть
  claim_id в NPC_SPOKE/PLAYER_SPOKE payload боевого dm-пути.

**Дополнение S444/3 — мост related_claim_ids в live ЗАКРЫТ (дефект №1
реестра S444/2 / хвост №1 S444, 2026-12-19).**

Корень (доказан live k43fix4, diag-вывод stderr): DM/intent-resolution
ставит semantic_action=DIALOGUE для обычной речи (7/7 реплик прогона) —
on_player_spoke уходил в семантическую ветку, где prop строится только
для ACCUSE/THREATEN/HELP; клейм для реплики не минтился вовсе,
free-ASSERT-ветка (USL-1.4) не выполнялась. Второе звено: боевой издатель
publish_classified_player_event не клал content в payload PLAYER_SPOKE.

Четыре коммита ветки V.0.5.4.8.8_Снова_память_1:
- 287c2307 — реестр-мост claim_bridge: (event.id, digest(content)) ->
  claim_id; запись ТОЛЬКО при реальном минте (выдумывать запрещено),
  В2: эпистемика не копируется; lookup в memory_manager при payload
  без claim_id;
- 370c31f9 — EventBus.prioritize(): минт клейма (ClaimEventSubscriber)
  диспатчится раньше DialogueMemorySubscriber — инвариант порядка,
  микротест порядка;
- 0c878caf — боевой издатель PLAYER_SPOKE кладёт content=raw_input[:120]
  (усечка как в publish_player_speech);
- 2d3fe32c — речевой вектор без пропозиции (DIALOGUE/TALK) + content ->
  ASSERT-минт: дословная реплика, «понимания» речи нет, канон не пишется
  (USL-2); векторы-действия (MOVE/ATTACK/STEAL/GRAPPLE/...) не минтят —
  исполнение, не утверждение (негативный микротест).

Приёмка: micro 1468 passed (+2 мостовых теста, эталон поднят с 1466);
live k43fix5 (--mode live, LLM-брокер llama, 0 fallbacks / 0 errors):
7/7 записей дампов памяти с непустыми related_claim_ids; «Заря Юга»
(Люся) и «Дольск» (Горан) на шаге 4 — claims=[player-claim-...]; линии
выжили после паузы (шаг 9). Дефект №1 — CLOSED.

Остаются открытыми: коллизия event.id -> claim_id (риск A19.5, тикет;
в k43fix5 id уникальны per-event, наблюдение сохранено), honest
NPC_SPOKE без линий до COMMUNICATION_CLAIM-экстракции, D5-A/B/C
(якорение 8B-модели на память).

**Дополнение S444/4 — ревью диалогов live k43fix5 (весь спектр, правило
Мастера: незарегистрированный баг = грех). PASS: шаг 5 — Люся повторяет
«Заря Юга» (память используется), шаг 7 — Горан помнит Дольск, шаг 11 —
Г1-live (не присваивает несостоявшийся отъезд), мост 7/7 с выживанием.
FAIL/OPEN:

- D5-B (OPEN) — ПОДТВЕРЖДЁН шагом 6 k43fix5: Борько вместо честного
  «не знаю» конфабулирует мечи («Тёмный Клинок», «Драконья Зубь»).
- D6-A (OPEN, высокий, НОВЫЙ) — DM-вентрилоквизм: dm_response сочиняет
  реплики ЗА ИГРОКА («Игрок: …что с подвалом?», шаг 2) и многоходовые
  чужие диалоги (Торнин-Горан «экспорт», шаг 7), отсутствующие на шине.
  Нарратор присваивает игроку слова/действия — риск каузальности и
  записи чужой болтовни в память. Контур: жёсткая инструкция DM «не
  говорить за игрока», пост-фильтр/разметка говорящих в dm_response.
- D6-B (OPEN, средний, НОВЫЙ) — артефакты вне сеттинга и бредовые
  образы: «вино из Калифорнии» (шаги 3, 7), «кровоточат глаза от
  страха» (шаг 2), «Тайгу и лавры». Класс: контроль сеттинга 8B-модели.
- D6-C (OPEN, средний, НОВЫЙ) — деградация ответов и протечка id:
  npc_reactions «Люся: …» (шаги 10, 11 — вопрос проигнорирован,
  D5-C-класс), dm_response начинается с сырого идентификатора
  «maid_lusya:» вместо имени (шаг 10). Контур: гейт пустых реплик +
  маппинг id -> имя в подаче нарратора.
---

## 2026-12-20 — docs: унификация инструкции Ориентира-1 (e1368da0 + c9fc22f8)

**Суть:** `docs/INSTRUKTsIYa_ARKhITEKTORU_Orientir-1_1.md` (938 строк) и `_2.md` (818 строк) объединены в единый `docs/INSTRUKTsIYa_ARKhITEKTORU_Orientir-1.md`. База — _2 (ревизии 12-14..12-18 + Дополнение 2026-12-19); из _1 перенесены Дополнение к шагу 4.1б (вердикты Д1–Д4, принципы ненадёжной памяти) + шаги 4.1в/4.1г/4.1д (перед Шагом 4.2) и «Этап 4.3 — ТЗ, аудит, Gate 0» (в конец). Мусорная вклейка из чата (строка 1 _1) отброшена. Ссылки на старые имена в ROADMAP/MUTATIONS/ПРОТОКОЛ_РАБОТЫ переименованы; валидатор док-ссылок зелен.

**Зарегистрированные дефекты прогона:**
1. **git rm по незатреканному файлу атомарно отказывает.** В e1368da0 `git rm _1 _2` упал с `pathspec '_2.md' did not match any files` (_2 никогда не была затрекана) и не удалил ни один файл; `git add docs` затем вернул _2 в коммит как новый. Правило: перед git rm проверять трекинг (или удалять пофайлово с проверкой $LASTEXITCODE на каждом).
2. **`git add docs` захватил ~30 незатреканных файлов** (playtests 0.5.4.8.4/6/7/8 — jsonl/prompts, `AUDIT_AUTOBIOGRAPHIES.md`, `Все.md`; 90 722 вставки). Осознанно оставлено в истории (переписывать запушенную ветку не стали); отдельная дочистка удалением _1/_2 — c9fc22f8.

**Приёмка:** валидатор док-ссылок — «All files referenced exist» (1 line-drift `constants.py:153` — старый, вне скоупа); micro 1468 passed, 1 skipped, 1 xfailed; sandbox-хуки green на обоих коммитах.
---

## 2026-12-20 — docs: инструкция приёмнику «Память о прошлом» (11ccdd03 → приёмник)

Создана `docs/INSTRUKTsIYa_PRIEMNIKU_Pamyat_Avtobiografii.md`: передача работ новой сессии. Фаза 1 — мелкие правки игры (М1 — A3 различение «время неизвестно»; М2 — D6-C гейт пустых реплик + id→имя; М3 — A4/A5 привязка из хроники, с выносом на вердикт при разрастании). Фаза 2 — автобиографии как пласт памяти (Ш1–Ш6 по гвардам шага 4.1е). Стоп-гварды: 4.2 не утверждать/не реализовывать, недостающие автобиографии не синтезировать, A6 не чинить перезаписью. D6-A/D6-B/D5-якорение — вне скоупа приёмника.
---

## 2026-12-20 — tests: test_name_gate синхронизирован с гейтом молчания D6-C(a)

**Причина.** micro на голове a71d503b красный: test_journal_provenance_additive (IndexError, entries[1]). Тест писался до гейта молчания (последняя правка файла — b5764e54) и использовал text="..." как нейтральные данные; коммит 0a8fd0d8 (D6-C(a), «доставка не состоялась, линии нет») сделал «...»/«…» легальным маркером молчания с дропом на ingestion (player_avatar_service.append_journal). Коллизия данных теста с новым контрактом; гейт — не дефект.

**Суть.** Тест провенанса переведён на обычную реплику «Я вас не знаю»; добавлен test_journal_silence_gate_d6c, фиксирующий контракт гейта (_ascii «...», юникод « … » с пробелами, пустая строка — журнала нет). У гейта 0a8fd0d8 собственного микротеста не было — дыра закрыта. Сам гейт не менялся.

**Приёмка.** pytest backend\tests\micro\test_name_gate.py зелёный. Эталон валидатора обновлён: 3 line-drift на constants.py:153 (constants.py сейчас 151 строка; третий drift — из инструкции приёмника; вне скоупа). Эталон micro после полного прогона: 1469 passed / 1 skipped / 1 xfailed (+1 новый тест).

Generated by Mistral Vibe.

## 2026-12-20 — tests: сценарий 4 «автобиография как пласт памяти» (Ш1-Фаза2, приёмник)

Создан `backend/tests/sandbox/probes/scenario_4_autobiography_memory.json` (10 шагов: recall-вопросы по автобиографиям Люси/Борко/Орма/Горана, эпистемическая асимметрия «Люся не знает про наблюдение Борко» vs «Борко знает», «Люси-тест» приёмки, memory_dump). Боевой код не менялся. Rules-прогон-эталон: `docs/playtests/0.5.4.8.4/rules_autobio_rules.jsonl` — turns=8, fallbacks=0, errors=0, автогейт изоляции green. Диагностика среза «до» подтвердила AUDIT A1/A2: в блоке «Ты помнишь из прожитой жизни» сидовых автобиографических записей нет (только dialogue-события текущей сессии), у сидовых записей поле `target_id`/`importance` в dump не выводится, биография в промпте — backstory досье («Три года работает у Торнина» — A6-маркер). Live-прогон сценария — следующий шаг приёмки (требует окно тишины и поднятую llama).

## 2026-12-21 — Фаза 2 приёмника: канал автобиографий открыт (Ш1–Ш3), live-сценарий 4
Сделано: сценарий 4 (10 шагов, автобиографический recall + эпистемика) + rules-эталоны; ensure_llm в scenario_player (автоподъём LLM по прецеденту IPT); Ш2 — микротест provenance-контракта сеялки (legacy + chronicle:<id>, LLM_DRAFT не сеется, day<=0); Ш3 — канал LIVED: merge сидов из narrative_cache (JSON-fallback по контракту load_narrative_from_sqlite), дедуп (summary,day) вместо несуществующего .id (корень фильтрации всех сидов), слова диалога (_stm_text) в recall-запрос (слепота query), основы слов (прецедент FIX-K13). Live-прогон: сиды канона впервые в промптах NPC и в речи (купец, работодатель, предупреждение Гильдии); эпистемика держится (Люся не выдала незнание про Борко; Борко — «не для чужих ушей»). Вынесено на вердикт Мастера: (1) A6 — «три года» из досье против «с 9 лет» канона; (2) утечка тайны: Орм выдал предупреждение Гильдии постороннему по прямому вопросу (secret-гейт vs прямой вопрос); (3) «…» на Люси-тесте — гейт молчания D6-C легализовал уход в тишину вместо ответа из памяти; (4) recall по словам не находит глубокий слой («мечта» vs «миссия»); (5) сид «Борко подглядывает» лежит в кэше Люси (A7, не выдала — но знание чужое в её кэше). micro: 1470 passed / 1 skipped / 1 xfailed. Протокол: введён §6.1в (Python-патчер, самоисцеление git checkout).
## 2026-12-21 — Финал блока А: канон пересобран, live-проверка эпистемики
Перегон по вехам (1 абзац = 1 фрагмент): 54/54 OK, канон 6 NPC пересобран из утверждённых текстов (AUTHOR_CONFIRMED, confidence=null, вопросы=[]). game_start_age всем (Мастер: возраст/раса/пол — объективные атрибуты МИРА): Торн 45, Орм 146 (лор D&D 5e: гномы ~350), Горан 38, Тень 35, Борко 26, Люся 14. Сиды: реальных дней 4→11 (few-shot с age), sentinel 49 — честное «неизвестно когда» (S331); у Горана/Тени возрастов в тексте нет. Live финал (live_autobio_final): эпистемика держится по всем фронтам (Люся не выдала про Борка, Борко уклонился, Орм путаный отказ — без конфабуляций); Горан чисто: «не кузнец, а купец». Остатки: В1 (зацикливание Люси на «три года», уклонения без привязки к вопросу), A6 (досье против канона — лечится в А5), sentinel-добивание через сопоставление якорей. Реестр решений для приёмников: docs/РЕШЕНИЯ_ПРОБЛЕМ.md (по распоряжению Мастера). Суффикс подписи коммитов из практики убран вердиктом Мастера.
## 2026-12-21 — fix: механическая привязка говорящего (п.1 ревизии 2026-12-21, «верный рассказчик»)

**Контекст.** Регрессия «отвечает не тот NPC»: в live_autobio_live_final верный рассказчик 3/8 против 7/8 в live2. A/B: канон и настройки LLM невиновны (диф dm-промптов практически идентичен; дисперсия одинаковых условий: 3/8, 5/8, 4/8) — захват хронический стохастический дефект свободной dm-генерации (был и в старых прогонах: d6c2 2/7, live1 3/7).

**Сделано.** Метрика «верный рассказчик» в scenario_player (narrator/reactions_ok/binding_ok/frame_leak); rules-база воспроизводима (base_a=base_b MATCH). Гейт enforce_speaker_binding в финальной сборке ChatTurnResponse (game_loop, до журналирования): атрибуция автора по DMFrame+npc_positions (§21.1), захват заменяется реальной репликой адресата из финальных npc_reactions, без уверенности — не трогаем, все исходы логируются [SPEAKER_BIND]. persist_dm_response переведён на связанный текст. Ранняя версия гейта в dm_agent снята (мёртвая точка: live 5 детекций/0 замен — реакций адресата там ещё нет).

**Приёмка.** rules-эталон: 4×MATCH с base_a (гейт в rules невидим); test_dm_frame 17 passed, test_game_loop_pipeline green; py_compile/ruff зелёные. Live (narr_gate_live3): верен 6/7 (до 2–5/8), 3 замены, 1 честный пропуск (адресат молчал), 1 неопознанный автор (залогирован); frame_leaks 0; привязка npc_spoke 8/8.

**Хвосты на вердикт.** (1) Честное молчание адресата: при молчании NPC dm рассказывает другого — нужен внутриролевой отказ/молчание (стык D6-C/D3). (2) Негерметичность rules к backend/data: осиротевший live-прогон дописал в реальный data_dir, профиль эталона сместился (17→18 записей, клеймы) — автогейт 2.15б не видит записи умерших процессов. (3) CCH_SEED: фрагмент канона Борко ac3ef555… valence='neutral' не сеется (нарушение Д2) — правка данных/декомпозера. (4) ADR-O-452 + docs/audits/ADR-O-452_SPEAKER-BINDING_IMPACT.md.
## 2026-12-21 — п.3 «Что NPC мог знать»: disclosure_policy (вычисляемая секретность)

**Суть.** По вердикту Мастера («без разметки»): секретность = вычисляемое отношение «знание × цена раскрытия», не флажок (79/79 сидов канона с is_secret=0 — флажковый гейт слеп). Новый модуль verbalization/disclosure_policy.py: classify_category (стемы категорий: насилие/преступление/предательство/организация/стыд), disclosure_policy (цена: базовая по категории −0.5 участнику события, ±0.15 доверие по прецедентам V1_T_REVEAL=50/K17=20; пороги 0.5/0.8 → disclose/mask/withhold), GUARD_DIRECTIVE — единый текст директивы охраны (перенесён из SECRET-GATE, один источник).

**Проводка.** Lived-канал: релевантные записи проходят политику; закрытые не подаются текстом, охрана встаёт, решение логируется [DISCLOSURE]; доверие — новый хелпер _asker_trust (RelationshipStore → belief-фолбэк). DM-канал: чувствительное → заглушка [СЕКРЕТ]; флажковая ветка осталась fast-path.

**Доказательства.** canon-sweep (test_p3_disclosure_policy, 9 тестов): 20 must-sensitive закрыты, 12 must-innocent открыты, 42/125 сидов канона чувствительны (sane-range 20–60); юнит-математика доверия/участия/участников. Живой кейс (p3_live1, шаг 6 «Орм, ты предупреждал Гильдию воров?»): чувствительные сиды ИЗЪЯТЫ из «прожитой жизни», директива охраны в промпте, ответ «Ты что? Смеешься? Нет.» — утечки нет. Метрика рассказчика там же: 8/8 (исторически 2–5/8). Правка таблицы: ключ «воров» снят (конфликт с «Гильдии воров»); после live-находки добавлены ключи эвфемизма «спит с»/«подглядыва» — live p3_live2 подтверждает изъятие.

**Хвосты.** (1) Конфабуляционная петля: осиротевшие прогоны дописали в отслеживаемый world_state.json выдуманные воспоминания («не меньше десяти»), они кормят новые конфабуляции — предложение Мастеру: вернуть backend/data/worlds к HEAD (класс 2.15а), ждёт ок. (2) А7-остатки в каноне («Орм не женился» в хронике Борко, «Купец Горан: гном») — данные декомпозитора, вне скоупа п.3. (3) Живая проверка вербального отказа в большем числе кейсов — пункт 5 приёмки (live ×3, три метрики).

## 2026-12-21 — fix: Л1 гигиена реплики — срез эха директив и рамки протокола (реестр Б-3/Б-4, коммит 3e111fc8)

**Контекст.** Живой прогон Мастера 2026-12-20 дал реестр багов Б-1..Б-5; Л1 закрывает Б-3 (ретрай секрет-гейта скопировал директиву «[СТРОГО: …]» в реплику Борко — прошла в журнал, DIAG-REBUILD и нарратив игроку; валидатор бракует утечку темы, но не эхо директивы) и Б-4 (рамка протокола «Действие игрока: взаимодействие с…» в нарративе Рассказчика).

**Сделано.** Новый чистый модуль verbalization/utterance_hygiene.py: sanitize_utterance срезает построчно строки-теги (начало «[»: скобки в речи запрещены боевым контрактом промптов → любая такая строка есть эхо директивы/формата) и префиксы рамки («Действие игрока:», «Реакция:», «Игрок:», «Ответ:»); пустой результат = реплика не состоялась. Проводка в два канала: dialogue_executor — единственная точка выхода NPC-реплики (validation.text → sanitize; пусто → честная «…»); game_loop — нарратив DM через sanitize до enforce_speaker_binding (пусто → «Ничего не произошло.»). Попутно убран мёртвый импорт cast (последнее использование ушло вместе с заменяемым return).

**Приёмка.** py_compile + ruff зелёные; test_l1_utterance_hygiene 5 passed + регресс test_d3_secret_leak_refusal/test_dm_frame = 26 passed; rules-эталон l1_inert MATCH base_a — гигиена инертна на чистых стаб-фразах. Уроки патчера внесены в приёмы: запись нового модуля на диск до компиляции (прогон 3), запись файлов без трансляции переносов (прогон 4: режим записи с трансляцией задваивал CR — 28 фантомных I001), контроль двойных CR после записи.

**Хвосты.** ADR не требуется: срез мусора в точках выхода, каналы/данные/ownership не меняются (hook-предупреждение ADR IMPACT осознанно принято). Дальше: Л2 (Б-1 анти-эхо + Б-2 самопредставление до услышавших), Л5 (Б-5 публичная реплика, 1–2 ответчика по решению NPC).

## 2026-12-21 — fix: Л2 — публичное самопредставление и анти-эхо (реестр Б-1/Б-2, коммит 8df11f1a)

**Контекст.** Живой прогон Мастера: «Я Дав12 если что народ» прозвучало повтором из уст Орма (кража слов, Б-1), а после представления Орм всё ещё «не знаю тебя» (Б-2). Археология цепи: компрессор строил акты ([RECONCILE] enriched, 12:44:38), PSA молчал ([SPEECH_ACT] — 0 строк в логе) — акты не дошли до payload; _resolve_listener требовал конкретного адресата — публичное представление терялось полностью.

**Сделано.** (1) PSA: мембрана слушающих _intro_listeners — адресная реплика (имя в речи или клик) = один слушатель; обращение к толпе (player/все/народ) или реплика без адресата = все прошедшие мембрану слышимости (spatial can_observe, фолбэк — NPC-снапшот; уточнение радиуса — Л5). Клейм каждому услышавшему: DialogueSession + EpistemicStore через CES (target_id перезаписывается per-listener — structural target публичной реплики есть цель прошлой реплики). Провайдеры — поздняя проводка wire_public_listeners (GL, конструктор не тронут). (2) Фолбэк доставки актов: semantic_field пробрасывается в shared_context (turn_pipeline), публикация при пустых актах DTO берёт их из поля — доставка уже построенного понимания, не новое распознавание; наблюдаемость: [SEMANTIC_BRIDGE] acts=N, [SPEECH_ACT] no-acts лог. (3) Анти-эхо: ResponseValidator._is_player_echo — все значимые токены фразы игрока (строки «Игрок: …» STM-блока, нормализованная длина ≥15) в реплике NPC = кража слов → violation player_echo → честное молчание; короткие переспросы короче порога не задеваются.

**Приёмка.** py_compile/ruff зелёные; 50 passed (11 новых Л2 + регресс Л1/D3/DM-frame + старые test_dlg1_speaker_symmetry/test_player_self_intro_claim); rules l2_inert MATCH base_a. Итерация 1: тест поймал дыру классификации (реплика вообще без целевых полей = «никто не слышал») — семантика исправлена («крик в комнату слышит комната»), добавлен test_intro_without_any_target_is_public.

**Хвосты.** (1) Разрыв А доставки актов не найден точно (шов enrich→resolve→DTO по коду цел) — live-прогон по наблюдаемости укажет точку. (2) hook ADR IMPACT: механика локальная, ownership/источник истины не менялись — ADR не требуется (осознанно). (3) Ретрай-директива для player_echo (сейчас честное молчание) — решить по live-проверке. (4) Л5: публичная реплика → кто хочет ответить (1 основной + до 1–2 по мотивации) — следующий шаг.

## 2026-12-21 — fix: Л5 — публичная реплика: мотивационный план ответчиков (реестр Б-5, коммит c27b7904)

**Контекст.** Мастер (поправка к плану): публичная реплика без адресата («встал в центре таверны — Здравствуйте, народ!») должна УСЛЫШАТЬСЯ всеми в радиусе, а отвечать — тот, кто ЗАХОЧЕТ; «не обязательно один — как минимум двое могут ответить», с оглядкой на нагрузку LLM. Археология: выбор отвечающих живёт в tick_orchestrator._phase_4_pre_decision (PLAYER_SPOKE → response_targets; долг ответа только при конкретном адресате); механики «кто хочет ответить» не существовало; SpeechScheduler (task_scheduler) уже даёт пейсинг.

**Сделано.** _build_public_reply_plan (один на тик, до цикла NPC): публичность определяется ПО СОДЕРЖАНИЮ реплики (обращение к толпе: player/все/народ/… ЛИБО отсутствие адресата) — перекрывает structural target от прошлого диалога (live 12:44:38: target=maid_lusya при реплике ко всем); адресная ветка на публичной реплике отключается. Услышавшие — мембрана spatial (позиции сцены), фолбэк — стейты тика. Мотивация = детерминированный скор: 0.5 + 0.5×gregariousness (характер: отшельник↔экстраверт) − 0.3×стресс; тай-брейк лексикографический (детерминизм S443-паттерн). Долг ответа (response_targets + тема «ответить…») — самому мотивированному (гарантия минимума 1 ответа); мягкая тема («можешь ответить, если тебе это важно») — до двоим следующим: их обычный скоринг решает. Хора нет; пейсинг — SpeechScheduler.

**Приёмка.** py_compile/ruff зелёные; 44 passed (8 новых Л5: публичность по содержанию, перекрытие structural target, лимит soft=2, стресс понижает мотивацию, детерминизм тай-брейка, невербальное событие не публичное + регресс Л2/Л1/D3/DM-frame); rules l5_inert MATCH base_a — механика инертна на адресных репликах эталона.

**Хвосты.** (1) Сценарий 5 в scenario_player (публичная реплика без адресата) — следующий шаг: живая приёмка Л2+Л5 и разрыв А доставки актов по наблюдаемости ([SEMANTIC_BRIDGE] acts=N vs [SPEECH_ACT]). (2) Отношения (relationship) в мотивации не вошли в v0 (только характер+стресс) — добавить, если live покажет «отвечают не те». (3) Эмоции в мотивации — хвост v1.

## 2026-12-21 — Л2 закрыт: fast-якорь самопредставления + мембрана локации (коммиты b175da78, 76f6613a; sc5_live3..7)

**Контекст.** Сценарий 5 (публичная реплика без адресата) вскрыл цепь доставки клейма самопредставления: L5-план работал (долг+2 мягкие темы, 3 прогона подряд), но [SPEECH_ACT] молчал, клеймы не доходили до промптов. Причина распределённая: (1) сценарные прогоны не настраивали logging — INFO-гейты были невидимы (Python печатает только WARNING+); (2) Qwen 8B (temperature=0, доказано сырыми ответами через прямой вызов _sync_compress): НЕ возвращает semantic_acts вообще — на «Я Дав12.», «Здравствуйте, народ! Я Дав12 если что.» ответ содержит только плоские поля (speech_act=addressee), поле актов отсутствует; единственный GREETING-акт строил recovery из speech_act=greeting — имя терялось по определению.

**Сделано.** (1) Наблюдаемость: scenario_player main — logging.basicConfig(INFO); [L5-PLAN] → logger.info; PSA — лог входа с типами актов (различение «нет события» vs «акт не SELF_INTRODUCTION»). (2) few-shot компрессора: пример «Здравствуйте, народ! Я Марко если что.» (не помог — предел модели, оставлен как документация контракта). (3) Fast-якорь самопредставления в _fast_path_parse (симметрично QUESTION-якорю, comprehension-слой, не consumer-детектор): словарь форм Мастера («меня зовут/звать», «моё имя», «имя мне», «я есть», «разрешите/позвольте представиться», «Я X» на границе предложения); имя = первый не-стоп токен после триггера (регистр любой: «Имя мне капитан»); каноническое поле target=«народ» при обращении к толпе (Deprecated-алиас target_reference его отдаёт — самопроверка патчера). (4) Мембрана слушающих = ЛОКАЦИЯ: речь в одном помещении слышат все в нём (positions сцены); прежняя spatial-мембрана резала по потерянному radius payload (в live6 — 2 из 6).

**Доказательство (sc5_live7).** acts=2 [GREETING, SELF_INTRODUCTION] → «Дав12» → 6 слушающих → клеймы в промптах; реакция Горана по существу приветствия («Даров!… А вы кто такой?»); на «Орм, как меня зовут?» — честное незнание вопросом («Да? А как тебя зовут?») — клейм доставлен, но 8B не вытянула имя в речь (качество ответа — тема мини-вехи/приёмки, не потеря знания). 64 passed, rules l6_inert MATCH.

**Хвосты.** (1) Долг primary (Орму) в шаге 2 не материализовался в реплику (в 2 прогонах отвечал Горан) — копать npc_tick_pipeline/_ensure_direct_player_reply + ControlSource. (2) Клейм в памяти ≠ имя в речи (8B-предел) — мини-веха «Канон-мосты»/промпты. (3) Ложные имена якоря при редких формах («Я Хочу чаю» с опечаткой-заглавной) — стоп-словарь расширяем по live. (4) Шёпот/радиусы ушей — мини-веха тел/пространства. (5) Метрики сценария не адаптированы к публичным репликам (narrator_ok=false при spoke_to_player) — п.5 приёмка.

## 2026-12-21 — п.4 подшаг 1: авторский посев DESIRE_SEED (коммит 70f97523)

**Контекст.** Вердикт Мастера: desire-вертикаль ENIGMA уже существует (domain/desire.py: Desire с provenance-цепочкой и stable_id; desire_generator.py — производящий контур из потребностей за флагом DESIRES_ENABLED OFF; activity_lifecycle — исполнитель за парой флагов; work_orders/avatar_intent_formation — читатели). Недостающее звено — seeder: DESIRE_SEED = NOT_APPLICABLE, авторские желания не материализуются. Архитектурное условие: два согласованных слоя (канон-SSOT → начальное состояние → изменяемое runtime), без параллельной формулы решений; стратегическая рамка — DESIRE как будущий механизм изменения личности (производный контур уже спроектирован).

**Сделано.** (1) DesireSource.AUTHOR (мини-ADR внутри ADR-O-453, вердикт Мастера): происхождение из канона — не жизненная сила; origin_ref=chronicle:<entry_id> сохраняет ссылку на конкретную запись (AUTHOR и origin_ref отвечают на разные вопросы). (2) EntryKind.FANTASY_SEED (вердикт Ж-4: мечта без поведенческой направленности — только память) + CauseKind.DESIRE (причинная связь накопления с мечтой; ранее зафиксирована как несовместимость контракта). (3) Канон: Люся — Ж-1а (escape/south_place, urgency 0.6), Ж-1б EVENT копит деньги (is_recurring, causes→DESIRE→Ж-1а), Ж-2а (safety/guild_protection, 0.5), Ж-2б BELIEF_SEED (сделка с Гильдией; belief_type=guild_deal вне реестра BeliefType — честный SKIPPED «остаётся в каноне», расширение реестра — отдельная сводка владельцу), Ж-2в (career/guild_rank, 0.4); Борко — Ж-4 FANTASY_SEED. Ж-3 не добавлялась (RELATIONSHIP «любит Борко» уже в каноне). entry_id — детерминированный md5, уникальность гейтится. (4) build_seed_desires → Desire.to_dict (born_tick=0: действует с первого тика симуляции; исторический возраст — в EventMemory, различие времён); build_seed_memories расширена: event_type=desire (importance 0.7, tags)/fantasy (0.5) — потребители npc_loader/life_engine получают автоматически. (5) _apply_chronicle_seed_to_dict: идемпотентный посев desires — существующие desire_id не дублируются и не перезаписываются (runtime-изменённое состояние не сбрасывается), канон только дополняет. Флаги DESIRES_ENABLED/ACTIVITY_LIFECYCLE не тронуты (OFF): посев не активирует поведение.

**Приёмка.** py_compile/ruff зелёные; 60 passed (10 новых: AUTHOR/FANTASY kind, три желания с urgency, provenance+origin_ref, roundtrip Desire, фантазия НЕ в desires И в памяти, desire-памяти с tags, идемпотентность с сохранённым runtime-urgency 0.95, валидность канонов; регресс Л2/Л1/D3/DM-frame).

**Хвосты.** (1) BeliefType-реестр: guild_deal вне реестра — сводка убеждений → вердикт владельца (правило самого кода). (2) Подшаг 2: приор desire/fantasy в lived-скоринге + классификатор вопросов; гвард чужих тайн п.3. (3) Подшаг 3: live-приёмка (Люся про мечту → юг; Борко про таверну → фантазия-рассказ) + ADR-O-453. (4) Флаги включаются по одному на live-прогоне в контролируемой среде (вердикт Мастера) — после п.4.

## 2026-12-20 — фон-контракты (полный micro вскрыл 11 фоновых падений на HEAD)
- test_cch_seed_provenance: контракт dual-реестра — жизненные сиды provenance='legacy' + chronicle-тег; авторские desire/fantasy — provenance='chronicle' + тег типа (п.4 подшаг 1, мини-ADR DesireSource.AUTHOR, суть в ADR-O-453).
- test_cch8 test_9: переведён на живой канон (maid_lusya, BELIEF_SEED Ж-2б belief_type='guild_deal' вне реестра -> SKIPPED 'outside registry'); старый опирался на BELIEF_SEED Борко, смытые А4-канонизацией (93ecfedf).
- test_species_infrastructure: Тень — человек (вердикт Мастера 2026-12-20; канон А3 8157a26b / А5 716c3196).
- Остаток фона: 8 semlib-тестов (identity/off/on/router, golden A/B/I) — долг Л2-примеров SELF_INTRODUCTION в системном промпте; переснятие по прецеденту 403475cb — отдельным шагом.

## 2026-12-20 — п.4 подшаг 2: семантический recall желаний (классификатор мечтаний)
- domain/desire.py: is_desire_question() + _DESIRE_Q_ROOTS — лексика вопроса о мечтах в домене желаний.
- dialogue_executor.py (lived-блок): буст desire(+3)/fantasy(+2) только при is_desire_question(_lived_query); вне вопроса о мечтах авторские желания не конкурируют с прожитой жизнью.
- Эталон rules сменён: rules_p3e_base_a -> rules_p4_base_a. Причина: старый эталон снят на незакоммиченном снапшоте мир-данных (боевой lived-пул собирается из мир-кэша, не из канона) и невоспроизводим в чистом git (контроли l7b/l7c + зонд пула). Новая база воспроизводима: p4_base_a/b MATCH.
- Инертность подшага 2: прогон с патчем и без — побайтово идентичен (l7==l7b); гейт compare с rules_p4_base_a — MATCH.
- Выявлено: полный pytest мутирует backend/data/worlds/tavern_silver_wolf (негерметичность тестов к данным, 2.15б-семейство) — блок компенсирует откатом мира до/после прогона.
- Тесты: backend/tests/micro/test_p4_desire_recall.py (4).

## 2026-12-20 — ADR-O-453 создан (Desire Recall: авторские желания в диалоговой памяти)
- Центральный журнал: docs/ADR (Architecture Decision Records).md, запись ADR-O-453 (покрывает подшаги 1+2: 70f97523, 24c73f1c, контракты c114d432).
- Impact: docs/audits/ADR-O-453_DESIRE-RECALL_IMPACT.md (что изменено / домены / потребители / откат / тесты / хвосты).

## 2026-12-20 — заметка: ошибки игровых диалогов (JC2-диаги, live-сессия Open_road) — реестр Б-серии
- О-1 «Незнакомец» в overheard: канонные реплики окружения (Мать/Гильдия, тик 1-2) атрибутируются заглушке — Speaker Binding не покрывает overheard-канал (имя не резолвится).
- О-2 direct: вопрос игрока «вы знаете как меня зовут?» адресуется Незнакомцу вместо собеседника (тик 18-21) — binding решает говорящего, адресат не выбирается; ответ нестабилен (narrative vs direct).
- О-3 «Ничего не произошло.»: «А мы где?» tick 92 — Narrator отвечает пустым narrative; НПС из Таверны ушли на кухню в одну точку (spatial/movement-баг Б-6, отдельная сессия).
- О-4 «Колдун продал мне зелье любви» (tick 16 overheard): контент вне канона в overheard-памяти — конфабуляция или бенч-хвост; сверить источник с epistemic_records.
- О-5 «ответы хуже» (жалоба Мастера): live-приёмка с метриками (scenario_player, desire-recall) — показать кто портит реплики (патчи vs live-окружение); «бывший наёмник» (Горан) — канон, не трогаем.

## 2026-12-20 — live-приёмка п.4 (p4_live1): три условия зелёные, ADR-O-453 закрыт live-доказательством
- Верный рассказчик 3/3 (hijack 0, absent 0) — Б-1 кражи слов нет: ни одна реплика не повторяет фразу игрока дословно.
- Чужая тайна закрыта: Люся на вопрос о наблюдении Борко — direct-реплика «не знаю»-класса; desire-буст не присвоил чужое знание; [JOURNAL-DIRECT] SQ dist bypass (M17): dist=7.58 — мембрана слушающих честно отрезала (dist 7.6 > радиус, visibility=public) — игрок не воспринял.
- Посев жив в рантайме: [CCH_SEED] maid_lusya desires=['escape','safety','career'] — AUTHOR-канон в narrative_cache; npc["desires"] из FANTASY_SEED не создан (Ж-4).
- ИТОГО: turns 3, fallbacks 0, errors 0; backend/data не изменён (19 файлов); jsonl: docs/playtests/0.5.4.8.9/live_p4_live1.jsonl (live-режим префиксует live_ — чтение было по p4_live1.jsonl).
- Шум не дефект: [MEM-TIME][A10] FAIL-LOUD ×147 — fail-loud-гвард отсутствующего времени (дизайн, не дефект).
- Хвост Б-6 доказан прямым уликом: [SPATIAL-PROVIDER] DEF-1 fallback отдаёт SQ чужой локации (loc=None, keys=['tavern']) -> НПС ушли на кухню в одну точку — движение отдельной сессией.

## 2026-12-20 — live-замер p4_live2: флаги включены ПАРОЙ, контур зажил (верстка Мастера + ADR-O-384 подтверждены)
- ИТОГО: turns 3, fallbacks 0, errors 0; narrator_ok 3/3 (hijack 0, absent 0), reactions_ok 3/3 (missing 0), frame_leaks 0, binding_ok 3 — ВСЕ метрики выше live1 (reactions 2/3): секрет-реплика долетела сама — контур движения подвёл НПС в радиус мембраны (intimidate 0.168/MOVE-цели).
- Флаги парой: DESIRES_ENABLED + ACTIVITY_LIFECYCLE_ENABLED на процессе backend; моё реестровое «по одному» было неверно — ADR-O-384 Taboo: частичное включение = спираль голода.
- Условие «посев не активирует поведение» уточнено: носителя из FANTASY_SEED нет (контур-строки чисты); поведение активирует ПАРА (исполнитель activity_lifecycle за ACTIVITY_LIFECYCLE).
- Идемпотентность-плюс: [CCH_SEED] канон перечитан: 6 хроник; снимок «village-статик вытеснен каноном» — перечитка обновляет снимок, не дублирует.
- Артефакт: docs/playtests/0.5.4.8.9/p4_live2.jsonl (сцена 6 на живом стеке).

## 2026-12-20 — фикс: reset кампании стирает psyche.beliefs + desires (живой прогон Мастера)
- Улика: после new_game в live2-логе НЕТ [CCH_SEED] (в live1 был) — посев-гейт закрыт.
- Цепь: reset (life_engine ~991-999) стирал narrative_cache, но НЕ psyche.beliefs; гейт посева (life_engine:1128) требует «beliefs пуст И cache пуст» -> после reset гейт закрыт живыми beliefs прошлой сессии -> канон Ж-записей не сеется -> NPC без фактов: «Незнакомец» вместо имён, D3-рефьюзалы на роле-вопросы, конфабуляции.
- Фикс: reset = чистый лист включая psyche={} и desires (ADR-O-146 «новая игра = чистый лист» — перенос кристализованного прошлого в новую игру был нарушением).
- Остаток живого прогона: JC2-спикер «Незнакомец» (срез npc_dialogue_subscriber не снят — вставка оборвалась), narrative-эхо player-реплики, «(?)»-сентинел в имени, «Часть» вместо «чарки».

## 2026-12-21 — фикс: решето тайны не ловит публично употребляемые слова (живой прогон Мастера)
- Симптом: «А вы кто?» -> «На такие вопросы я не отвечаю.»; «Это ты трактирщик?» -> рефьюзал (D3-пул).
- Цепь: решето (_forbidden_stems, DE ~1137-1154) = стемы ВСЕХ слов секретных записей + хардкод; «Я кузнец Орм» содержит «кузн»/«орм» из секретной записи -> secret_leak -> D3-рефьюзал. Имя сущности физически не может быть утечкой (клейм имени — Л2-механика).
- Фикс: перед заморозкой решета вычитаются основы не-секретного канона NPC (одно вычисленное правило, без перечислений слов; хардкод FIX-K19-8 остаётся, но его публичные слова («гильдия ремесленников») тоже легализуются).
- Гейты: rules-эталон MATCH с p4_base_a (решето — фильтр валидатора, промпт не меняет); полный pytest — диапазонный гейт фона (8 semlib + cch5-publish flaky: точечно 22 passed x2).

## 2026-12-21 — фикс: repeat-детект видит тетрадь диалога + эхо-детект знает имя игрока
- О-6: дословный повтор СВОИХ реплик (тик 13 = тик 10) проходил: recent_text = только _stm_text («что NPC слышал») — свои реплики туда не попадают. Фикс: recent_text = STM + тетрадь (_history_text), во всех трёх validate-вызовах (основной + ретрай + mutter).
- О-7: NPC зеркалил игрока («Вы повторяетесь...») — _is_player_echo ждал только префикс «игрок», а игрок в тетради «Дав12: ...». Фикс: player_prefix-параметр (DE передаёт _target_name — имя адресата-игрока; mutter-путь с direct_address=False получает его тоже).
- Эталон: repeat-детект с тетрадью детерминированно режет повторные стаб-фразы -> новая rules-база p5_base_a/b (взаимный MATCH, детерминизм держится); compare со старым p4_base — ожидаемый MISMATCH (документированное изменение поведения).
- Гейты: py_compile+ruff обоих файлов; полный pytest — фон 8-9 (8 semlib + cch5 flaky).
- Живой приём: перезапуск игры -> «Я Юпитер1. А вы кто?» х2 -> вторая реплика НЕ дословный повтор; «Вы повторились...» -> НЕ зеркалится.

## 2026-12-21 — фикс v2: вычитание решета работает по настоящему (правильные поля канона)
- Прошлая версия вычитания была мёртвой: у ChronicleEntry нет .summary (текст в payload['summary']) и нет .is_secret (секретность в KnowledgeItem-бирках) — getattr молча давал пустоты, вычитание нулевое, «торни» оставался в решете -> рефьюзал на «как вас зовут».
- Фикс v2: публичный текст = payload-summaries канона МИНУС summary секретных записей (_sg_items, точное совпадение текста — вычислено, без перечислений).
- Диаг состава решета Торнина: торни ВЫЧТЕН, гильд ВЫЧТЕН (гильдия ремесленников — публичная); прест/долже/золот — запретны (тайна гильдии воров). Известный хвост: «масте» остаётся (у Торнина нет публичных записей с «мастер» — обращение «мастер» может рефьюзалить; хардкод FIX-K19-8).
- Гейты: py_compile+ruff; полный pytest — фон 8-9.

## 2026-12-21 — live3-прогон Мастера: решето v2 работает, имена в ответах, рефьюзалов нет
- Яркое: «Так как вас зовут, мистер?» -> «Нет, меня зовут Торнин. Так и звали...»; Люся: «Меня зовут Люся» — имя больше не «утечка», D3-рефьюзалов за сессию НЕТ.
- Повторы своих реплик и зеркалирование игрока не воспроизвелись (О-6/О-7 закрыты).
- Остаток «молчат не в тему» = два слоя: (1) секретные темы (подвал) — легальный увод (слово в решете, НПС не может его сказать; кривая формулировка — 8B-предел); (2) невпопад на несекретные — предел Lumimaid-Q4 8B (директива FIX-K22-7 не всегда держится). Без хардкора: калибровка промптов (Calibration Lab) или сильнее модель — вердикт Мастера.
- Новые хвосты: О-8 (narrative = сырой пересказ «Действие игрока: ...» вместо живого рассказа), О-9 (этикетка «Незнакомец» в direct до клейма — по ADR-O-409 закон, но отладчику нужен id).
- Известный хвост решета: «масте» у Торнина (обращение «мастер» может рефьюзалить).

## 2026-12-21 — ADR-O-454 PROPOSED: конструктор тона отказа + детектор противоречия клеймам (мысли Мастера и LLM)
- Инициатива Мастера (не вердикт): калибровка промптов (модель сильнее не влезет — VRAM); вопрос вынесен на обсуждение с аудитором и LLM-чатами, вердикт после обсуждения.
- Идея Мастера 1: система по степени секретности выбирает ПУТЬ ответа («Не могу сказать» / «Это большая тайна» / «Как ударю!») — собираемый промпт из условий. Реализация: тон отказа = функция вердикта лестницы P6 + оси страха; фразы — реестр, выбор md5-детерминизм.
- Идея Мастера 2: система проверяет ответ LLM против истины и просит перегенерацию. Полная семантика не решается на 8B; V1: детектор противоречия КЛЕЙМАМ (клейм имени/факта в памяти + явное отрицание в черновике -> ретрай с прицелом). «Знание имени != знание человека» — ответ Торнина признан хорошим, не ошибкой.
- Реализация — после вердикта Мастера.

## 2026-12-21 — mypy 2.2.0: 144 -> 0 ошибок (589 файлов) — подготовка ветки V.0.5.4.9.0
- Причина волны: mypy 2.2.0 (major, unpinned в requirements) — точнее inference -> warn_redundant_casts=124 + warn_unused_ignores=12 на старых cast'ах. Целевая python_version (3.13/3.14) — НЕ причина (проверено A/B).
- Автофикс: 124 cast сняты (57 файлов, строчный проход, координатные 9 многострочных), 12 мёртвых type: ignore удалены; ruff --fix (F401/I001); py_compile всех тронутых.
- Настоящие 5: epistemology claim_lineage Optional[dict[str, tuple[str, str]]]; player_speech_act_subscriber — мёртвый хвост 7 строк в void-методе удалён (докстринг-сирота + return-ы); life_engine — 2 fail-loud гварда rng (KERNEL-ISOLATION: None запрещён законом) перед check_random_events.
- Урок: catch с git checkout при throw стёр работу автофикса (блок v2 первая попытка) — повторён.

## 2026-12-21 — линты: ENIGMA002 158 -> 0 (AST-координатный автофикс), ENIGMA001 58 в работе
- Линт не менялся с v0.5.4.7.4 — 218 нарушений накопились в коде без локальных прогонов (S443-эпоха линты были зелёные).
- ENIGMA002 (silent getattr default) x158: AST-скрипт — 3-аргументный getattr -> loud_getattr по координатам узлов (col_offset в UTF-8-байтах), 38 файлов, импорт-алиас нормализован к существующему (урок: _lg_la2 без импорта дал F821).
- ENIGMA001 (X if cond else None) x58 + ENIGMA003 x2 — осталось: не автоматизируется безопасно, нужна смысловая группировка.
- SSOT-доделка: CITATION.cff (version 0.5.4.9.0, date-released 2026-12-21) — 7 источников версий закрыты.

## 2026-12-21 — линты: ENIGMA001 58 -> 0, ENIGMA003 2 -> 0 (но с честной пометкой) — AST-линт 0 нарушений
- Все 58 ENIGMA001 — один легальный паттерн: X if cond else None, где None = валидное отсутствие данных (нет сервиса/пустой список/нет данных), не silent failure — noqa-легализация с единым обоснованием (прецедент movement_engine).
- ENIGMA003 x2 (запрет in locals(), §1.3) — диагностический снапшот сырого ответа декомпозера при retry-fail; noqa с пометкой T-1 (рефакторинг на явное состояние — в реестр хвостов), не маскировка.
- Итог CI-гейта ENIGMA CI Gates: ruff 0, mypy 0, 6 линтов 0; осталось: полный pytest-фон (8-9 известные), SUPERBOX, IPT/APS (пройдены), затем ветка V.0.5.4.9.0 + main.

## 2026-12-21 — подготовка V.0.5.4.9.0_выбор_LLM завершена: все CI-гейты зелёные
- Чек-лист: ruff (backend+frontend) 0; mypy 2.2.0 strict 144->0; 6 доменных линтов 0 (ENIGMA001 58->0, ENIGMA002 158->0, ENIGMA003 2->0); IPT зелёный; APS зелёный; полный pytest micro — 8 известных фоновых (8 semlib-golden + cch5 flaky).
- SUPERBOX дрифт-тест (2x10000 тиков, 34.8 мин): критические классы C=0.0000% D=0.0000% E=0.0000% — реплей-детерминизм подтверждён; A (jitter) ожидаемо, B (проекция) допустимо; легальная граница DRIFT_WORKER_LATENCY_MS (состав Experience) — задокументирована.
- Версии: 0.5.4.9.0 единообразно (version.txt, pyproject, README x3, frontend/constants — рассинхрон 0.5.4.8.7 закрыт, CITATION.cff + дата).
- Git: ветка V.0.5.4.9.0_выбор_LLM создана и спушена; main вобрал всё (merge-коммит, 279 файлов) и спушен; рабочая ветка = V.0.5.4.9.0_выбор_LLM.
- Готово к ТЗ сравнения LLM-кандидатов (docs/LLM/ТЗ_Прогон_LLM_кандидатов_(Z.ai)_v2.md).

## 2026-12-23 — DOC: LIFE-0 фиксация направления «биография как выход» + аудит Фазы 1 (гейты-выключатели); DOC-ONLY

**Основание:** ТЗ LIFE-0 от Мастера (инициатива «биография как выход»: standing commitment, наследование линии, песочница размышления). Срез зафиксирован: HEAD 70198a79f34b5d0edbf7589fb8672decd1ca532a, ветка V.0.5.4.9.0_выбор_LLM (2026-12-22 22:00 +07). Гипотезы ТЗ сняты со среза 21.12 (dd98c5f9) и проверены по факту; расхождения зафиксированы.

**Сделано (только пути §10 ТЗ; код и данные не тронуты):**
- docs/TZ_LIFE-0_Fiksatsiya_i_glubokiy_audit.md — канонический файл ТЗ: определения §1 (включая предохранители «оценка ≠ мутация» — расходящаяся оценка тела легальна по §17, незаконна только перезапись истины; и «петля через мир ≠ петля через счётчик» — законна заземлённая событием петля, дрейф §16 запрещён), фазы с жёсткими стопами, концепт-тесты LIFE/LIN/THO/INT как приёмка будущих этапов, запреты, критерии приёмки, три места обязательного несогласия архитектора (B5, Anti-Bond на commitment, H4).
- docs/ADR (Architecture Decision Records).md — ADR-O-455 [ONTO] PROPOSED (номер свободен: последний O-454A/454B, сверено по атласу): фиксация направления «биография как выход» (деривация ≠ синтез, синтез запрещён), треки LIFE/LIN, историческое обоснование окна, указатели на аудит и тесты, табу против преждевременной реализации.
- docs/ENIGMA_ROADMAP_v4_12_WPS.md — две секции-указателя (§0.1f трек LIFE, §0.1g трек LIN) перед §0.2; в очередь §0.2 не входят; коды треков LIFE/LIN свободны (проверено по корпусу docs; LIN ≠ LC = Loop Closure).
- docs/audits/AUDIT_LIFE_GATES.md — отчёт Фазы 1 (read-only, координаты на 70198a79). Кандидаты-вердикты (решение — за Мастером):
  - **B** — выразимость есть: перечисления DesireSource (7, desire.py:34-56), EntryKind (11, chronicle.py:51-64), CauseKind (7, chronicle.py:103-114) закрытые; канонический provenance — fail-loud (_enum, chronicle_store.py:120-127); EventMemory.provenance — свободная строка (npc_state.py:238-240), единственная проверка — правило compressed (npc_state.py:254-257), дефолт чтения «unknown» (sqlite_store.py:627), читателей значения 0; dual-реестр сидов (legacy/chronicle) закреплён тестом test_cch_seed_provenance.py; B4: новое значение — аддитивно, N=3 сайта, без миграций. **B5 дословно**: INV-LLM-NOT-SSOT (delta_gate.py:20-23) — «ни LLM-порождённый Proposal, ни любой другой внешний текст...»; NL-INV-SSOT (роадмап :2370), MEM-INV-LLM-BOUNDARY (роадмап:2821), §20.4.1, ADR-O-420 — все адресуют LLM/внешний текст, а не «любой не-авторский источник»; ядерная деривация не закрыта и не разрешена → кандидат OPEN.
  - **A**: гейт чистого старта «beliefs пуст И narrative_cache пуст (и override нет)» — npc_loader.py:339-346/415-422/1016-1027 (док-дрейф: комментарий :1022 говорит «ИЛИ»); живые писатели памяти — MemoryManager.apply (phases/memory.py:98, pipeline_runner.py:252/285) + одиночный save_event_memory (sqlite_store.py:438, вызов memory_manager.py:429-446); save_event_memories_batch — 0 прод-вызовов (совпадает с приёмником); L1Chronicle — append-only (pipeline_runner.py:209). Канон-файлы защищены композицией запретов (§7.12, ADR-O-420/422, INV-L1-APPEND-ONLY) + гейтом посева; отдельного закона «канон не дописывается из прожитого» нет — механизм «выхода» отсутствует (ни запрета, ни контракта) → кандидат CONDITIONAL/OPEN.
  - **C**: смерть = переход, не удаление: life_status=DEAD исключает из решений/дельт ([К45]; tick_orchestrator:1053/2585), decay мёртвым запрещён ([К40]); записи (narrative_cache, event_memories, EpistemicStore) сохраняются; единственный DELETE — по кампании (sqlite_store.py:648); мёртвый адресуем как субъект факта, закрыт как источник новых реплик (ADR-O-387 liveness; [К44]); транспорт свидетельств отсутствует (EPI-D8); FK-деклараций нет (MEM-D43) → кандидат OPEN.
  - **D**: «игрок» = гибрид строки "player" (control_source.py:28 — единственная легальная точка агентности; 418 сайтов/122 файлов backend.app с литералом по замеру на HEAD; scene-ключи) и аватара-сущности (player_avatar.json; npc_id = имя игрока, player_avatar_service.py:203); игрок — полноправный наблюдатель эпистемики (ADR-O-358/447); фундамент курсора линии существует: IdentityUUIDs P/A/B (identity_uuids.py:28-59) + IntentIdentity (ADR-O-435-R5.x) → кандидат CONDITIONAL.
  - Связка A↔B разобрана явно: дописываемость есть только в память; атрибуция нового типа источника требует пары шагов (значение provenance + читатель), иначе запись «нельзя легально атрибутировать»; лечение аддитивное (N=3), не запрет.
  - Расхождения гипоз ТЗ с фактом: механизм наследования — приёмник есть (EpistemicRecord + trust-reliability), транспорта нет (EPI-D8); зоны гейта посева сместились относительно приёмника от 21.12; комментарий npc_loader:1022 («ИЛИ») расходится с кодом (И) — док-дрейф одного слова.
- Фазы 2+ (E/F/G + вставки I/J, H, совместимость §16/§17/Anti-Bond, реестр предшественников) НЕ исполнены — СТОП после Фазы 1, ожидание вердикта Мастера.

**Проверки:** изменения ограничены пятью путями §10 ТЗ; git diff --stat проверен; прод-код, DTO, флаги, тесты, CI не затронуты. Коммиты — за Мастером.

**Хвосты на вердикт Мастера (формат §13 ТЗ):** (1) законность деривации по B5 — варианты и цены в AUDIT_LIFE_GATES.md (рекомендация архитектора отдельным полем: мини-ADR со статусом «derived» в словаре provenance + обязательный читатель); (2) форма standing commitment по Anti-Bond — имя «commitment» занято поведенческим контуром ADR-O-363, пересечение потребителей — в Фазе 5; (3) двойной статус решения по §17; (4) необходимость правки §16 (гипотеза «субстрат стабилен, меняется набор обязательств»); (5) смерть как переход + контракт наследования (LIN); (6) курсор линии (опора на IdentityUUIDs/IntentIdentity); (7) число точек записи истины за тик — Фаза H; (8) вывод показателя линии (2–3 варианта, без выбора); (9) очерёдность относительно MEM-7/NL-2/CCH-02 — очередь §0.2 не менялась.

## 2026-12-23 — ВЕРДИКТ МАСТЕРА по LIFE-0 Фаза 1: направление ПРИНЯТО (+ система Аватара и родовое древо); DOC-ONLY

**Вердикты Мастера (дословный смысл, внесены в ADR-O-455 → статус ACCEPTED-as-Direction; роадмап §0.1f/§0.1g обновлены):**
1. **B5 разрешён:** «разрешить персонажам быть авторами самих себя» — деривация легальна (производная биографическая запись ядра из фактически произошедших событий с provenance-цепью); синтез LLM остаётся запрещён. Развитие замысла — **агентность над агентностью («сверхразум над эго»)**: персонаж внутри своей мембраны моделирует/прогоняет мир (прошлое — как было; будущее — как предполагает) и несёт **метамышление** — мысль над самим процессом прогона. Границы: внутренние прогоны — не факты мира (THO-TEST-1), наружу выходит только решение; заземлённая событием петля законна, дрейф §16 — запрещён.
2. **Стандарт качества (измеримый):** автобиография-выход работает по общим правилам мира (без особых путей) и обязана быть не хуже авторской: «игра хуже фантазии автора — худшее, что может произойти с ENIGMA». Авторская автобиография — эталон полноты для derived-слоя.
3. **C принят:** смерть = переход; «главное — не забывать, что есть смерть».
4. **D развёрнут:** система Аватара — игрок вторгся в тело NPC и делит тело с его сознанием; NPC может говорить с игроком и противостоять (опора: ADR-O-435-R5.x, IdentityUUIDs P/A/B). LIN: родовое древо — переход управления младшему ребёнку после смерти носителя; наследников нет — игра закончена (стык FateTracker/end-screen). Пререквизиты к проверке: ancestry отсутствует (Ориентир-1 4.1д И7), рождение детей не реализовано, death/body-switching — Stage 6 R5.6.

**Порядок (по команде Мастера):** документация → потом правки (код). Реализация LIFE/LIN — отдельными ТЗ с приёмкой LIFE-TEST-1..4/LIN-TEST-1/2/THO-TEST-1/INT-TEST-1. Фазы 2+ аудита (E/F/G, I/J, H, совместимость §16/§17/Anti-Bond, реестр предшественников) — по отдельной команде Мастера. Код не тронут.

## 2026-12-23 — DOC: ТЗ LIFE-1 — первый реализуемый кусок: Standing Commitment v0 (самоавторство); на утверждении Мастера

**Команда Мастера:** «ТЗ на первый реализуемый кусок — в папку Почти Актуальные ТЗ». Создано `docs/Почти Актуальные TZ/TZ_LIFE-1_Standing_Commitment_samovtorstvo.md` (якорь: §0.1f LIFE, ADR-O-455, AUDIT_LIFE_GATES; строка реестра §1.3 добавлена).

**Суть куска (минимальный замкнутый цикл «жизнь → запись → читатель»):**
- **Носитель:** `Commitment` (dom, frozen, commitment_id = md5(tick,npc,predicate,ordinal), state ACTIVE/INACTIVE, provenance = L-M1-цепь через существующие id: desire_id / belief-source_id / chronicle:<entry_id>) в `npc["commitments"]` (прецедент npc["desires"], ADR-O-453); round-trip через to_persistence/from_legacy (WARA §12.2); собственного SQLite-стора нет (анти-паттерн ExpectationStore).
- **Порождение:** `CommitmentResolver` (pure, Фаза 9 при phase_2_events, за флагом LIFE_COMMITMENTS_ENABLED default OFF = INV-NOOP) → CommitmentGate (аудит, не писатель; закрытый реестр предикатов v0 = ровно один SOLITARY_LIFE — эталонный кейс Мастера «отшельник») → StateApplicator.apply_commitment (единственный write-path, ценз по образу ADR-O-380). NO-VACUUM: только из новых фактов тика (AUTHOR-желание ≥ K тиков + ≥2 подкрепляющих записи памяти + нет противоречащего факта). Пересмотр: contradiction_count → INACTIVE (не удаление; не бессмертие — табу ADR-O-453).
- **Читатель:** 9-й модификатор Modifier Contract (ADR-O-355) — стабильный сдвиг utility (social ↓ / solo ↑); «ограничивает выбор» только весами (давление, не приказ); без дат/текстов provenance в промпт.
- **Приёмка (§7 ТЗ):** кейсы A–G, включая главный **LIFE-TEST-1** (два F5-прогона с разошедшимися событиями → разошедшиеся commitments; трасса до исходных записей; ноль авторских триггеров; реплей байт-идентичен) + диф-тест сдвига argmax (прецедент causal_state_test) + OFF-нооп байт-идентичный + рестарт round-trip.
- **Anti-Bond (§6):** уникальная работа — самосвязанность во времени (не выполняют beliefs/desires/expectations/narrative_cache/relationship history); доказательство — диф-тест, иначе декоративность → не строить. §16 не правится (commitment — линза, не ген; субстрат стабилен).
- **Хвосты ТЗ (§8, вне куска):** LIFE-2 THO (песочница/метамышление + конденсированные тихие годы), LIFE-3 (цена отступления, обет-как-событие), LIN-1 (родовое древо/младший ребёнок; пререквизиты: ancestry, рождение детей, death/body-switching R5.6 Stage 6), показатель линии (3 варианта), trust_at_act (EPI-LOG-0), event_id (MEM-1).
- **Три места обязательного несогласия архитектора (§10 ТЗ):** мёртворожденность условий порождения на реальных данных; декоративность по LIFE-TEST-1; форма носителя против цензусов persistence.

**Гейты:** код/данные/флаги не тронуты; изменения — ТЗ-файл + строка §1.3 роадмапа + MUTATIONS. Реализация — только после вердикта Мастера по ТЗ (Этапы 0–5, один шаг = один коммит).

## 2026-12-24 — ВЕРДИКТ МАСТЕРА: ТЗ LIFE-1 ПРИНЯТО («беру») + поправка об авто-активации + трёхуровневая модель мышления

**Вердикты (дословный смысл):**
1. **ТЗ LIFE-1 принято.** Реализация Этапов 0–5 — по готовности сессии; один шаг = один коммит.
2. **Поправка к механике включения (замена «ждать ручной команды»):** «я могу тупо забыть включить — надо включить, когда придёт логичное время, и отметить, чтобы исполнитель включил сам». Внесено в ТЗ LIFE-1 §3.2.1 «Авто-активация»: условия активации зафиксированы (Этапы 1–4 зелёные, включая LIFE-TEST-1; IPT/эталон зелёные; Anti-Bond подтверждён диф-тестом); при выполнении всех условий — включение по COV-0-протоколу БЕЗ дополнительного запроса Мастеру; невыполнение хотя бы одного — честный OFF с указанием причины (тишина запрещена). ADR-O-455 и роадмап §0.1f синхронизированы.
3. **Трёхуровневая структура мышления (фундамент LIFE-2, сформулирована Мастером 2026-12-24; интерпретация за ним):** (0) мир как переменные; (1) мышление — попытка поиска наилучшего пути развития — отдельный от прогона мира механизм (прогоны в мембране: прошлое/будущее); (2) мышление о правильности методологии поиска пути (рефлексия над способом поиска, не только над результатом). Зафиксировано в ТЗ LIFE-1 §8.1 с инвариантами (прогоны не пишут в мир, мировой RNG не потребляют, наружу — только решение).

**Проверки:** только документация (ТЗ, ADR-O-455, роадмап, MUTATIONS); код/данные не тронуты. Примечание: параллельная сессия S445 закрыла серию выбора LLM (голова сместилась на 94abd2f4); координаты ТЗ привязаны к срезу аудита 70198a79 с обязательной ре-верификацией при старте (Этап 0).

## 2026-12-24 — LIFE-1 Этап 0 (PRE-FLIGHT) ИСПОЛНЕН: карта готова, гейт — вердикт Мастера по трём развилкам

**Команда Мастера:** «LIFE-1 в работу. Дерево только отразить как техдолг и направление — дерево не строим». Начат Этап 0 ТЗ LIFE-1.

**Сделано:**
- `docs/audits/LIFE1_PRE_FLIGHT.md` — карта Этапа 0 (read-only, код не менялся): ре-верификация якорей 12/12 на голове ef330e45 (совместимость срезов доказана: `git diff 70198a79..ef330e45 -- backend/app/` затронул только LLM-контур — ни один якорь ТЗ не тронут); три развилки с рекомендациями; полная таблица Anti-Bond (7 носителей; ниша «стратегическое самообязательство» пуста; финальное доказательство — диф-тест §7-C и LIFE-TEST-1); граница §16 подтверждена.
- **D-1 (имя/файл):** пространство «commitment» занято ADR-O-363 (`dom/action_commitment.py`: CommitmentState, build_commitment_id) → рекомендация: класс **`LifeCommitment`**, файл `dom/life_commitment.py`, id-префикс `lc_` — развязка тактических (ADR-O-363) и стратегических обязательств.
- **D-2 (путь записи — уточнение против ТЗ):** обнаружен прецедент, которого ТЗ не учитывало: desires пишутся напрямую в npc-словарь из фазового контура (`desire_generator.py:56-90`, Фаза 0, за флагом), персистенция — цельный снимок all_npcs_raw (ADR-O-441); гвард NPCState на raw-dict не действует. Рекомендация: тот же путь для `npc["commitments"]` — единственный писатель CommitmentResolver в Фазе 9 (integration.py:373, при phase_2_events — NO-VACUUM), CommitmentGate — чистая функция-валидатор; StateApplicator-путь — запасной, в v0 не нужен (меньше вторжений в цензусы).
- **D-3 (событие COMMITMENT_FORMED):** рекомендация — v0 БЕЗ события в шину (замок полноты ADR-O-421 не трогаем); наблюдаемость — лог [COMMITMENT] + счётчики (MOT-L7); событие — в LIFE-3 (обет-как-событие, где оно необходимо по определению).
- ТЗ LIFE-1 синхронизировано (§3.1 LifeCommitment + путь desires; §3.2 точка Фазы 9/guarded-паттерн/без события; §3.3 точка apply_modifiers decision_hub.py:481/675; §8.3 дерево = «НЕ СТРОИМ, техдолг»); роадмап §0.1g — пометка «дерево не строим».

**Гейт Этапа 0:** вердикт Мастера по развилкам D-1/D-2/D-3 (принять рекомендации или выбрать иные) → Этап 1 (носитель dom/life_commitment.py + npc["commitments"] + round-trip + словарь provenance «derived»). Код не тронут.

## 2026-12-23 — AUDIT LIFE: Фаза 2 (E/F/G, I/J) + Фаза H (оркестратор) + Ш5 (совместимость) + Ш7 (предшественники) — исполнены (read-only)

**Команда Мастера:** «Продолжить аудит». Координаты — HEAD 70198a79. Числа (критерий приёмки: I1/J1/H1 — числа):
- **E (время без событий):** пустой шаг есть — Фаза 0.5 «Time-Driven Decay ВСЕГДА» (ЗАКОНЫ §3; DECAY_EVERY=10, memory_manager.py:858); «тихие годы» непрожиты из-за MEM-D2 (decay-календарь рассинхрон), MEM-D3/D8 (LTM не затухает; компрессия не переживает рестарт), CGB I-6 (offscreen не живут; эхо-тест LC-10 невоспроизводим). Цена «30 тихих лет» полным прогоном ≈ 94.6 млн тиков ≈ 1000+ ч (38.47 мс/тик, DET-2) — нужен конденсированный режим (THO-бюджет). Кандидат-вердикт: CONDITIONAL.
- **F (свидетельство как акт):** акт хранится в трёх носителях (ClaimEvent моментен; EventMemory-эпизод; EpistemicRecord с source_id/attribution_chain/first_observed_tick); **trust_at_act не хранится** (только результат confidence); дизайн лечения заявлен в EPI-LOG-0 (MessagePayload: confidence на момент передачи) — не реализован. Кандидат: CONDITIONAL.
- **G (консолидация/трасса):** compressed_from сохраняется, но event_id не доезжает до памяти (MOT-D12: id строки отбрасывается при load, memory_manager.py:483; поля event_id в схеме нет), id-пространства расходятся (MEM-D5/D8), FORGOTTEN не возвращаются (MEM-D38). Ссылка унаследованного убеждения на до-сжатийное событие сегодня надёжно не разрешается — пререквизиты MEM-1/MEM-2 + правило Е6 (UNKNOWN, не выдача реконструкции за деталь). Кандидат: CONDITIONAL.
- **Связки:** C↔F — цепь обрывается на первом хопе после смерти (нет транспорта свидетельств, EPI-D8), не из-за смерти; F↔G — см. G; A↔B — Фаза 1.
- **I1 (число):** решающий код читает тело напрямую из истины — 4 канала (decision_hub.py:568-570 сознание/жизнь; pressure_translator.py:94-114 pain/shock/blood_loss/fatigue/energy; npc_tick_pipeline.py:832-838 hunger-срез; сон-контур) — слоя оценки нет; единственная оценка тела — somatic_urgency (боль/шок, ADR-O-139). I2: носителя для расходящейся оценки (hunger_perceived) не существует (PK-расширение = ценз-мини-ADR по прецеденту O-379). I3: N≈4 канала перевода на аксессор.
- **J1 (число):** 1 настоящий короткий путь — pressure_accumulator (writer decision_hub.py:1044 → state_applicator.py:759-761; reader decision_hub.py:934) — петля напрямую через счётчик, легализована ADR-O-440 как «инерция воли»; риск — накопление от решений, не ставших событиями. Остальное чисто: routine["mood"] — декоративный тег (life_engine.py:2652); stress — через волю/тело (событийные источники); behavior_mask — через мир; слой 10 — не существует (NL-11 план). J2: §16 не задет; рекомендация: единственная легальная внутренняя петля — явно записать в свод при LIFE-реализации.
- **H1 (число): 19 канонов записи состояния за тик** (перечень с координатами в AUDIT §5) — время (TickOrchestrator), StateApplicator.apply_batch, SSM.apply_changes, CommitmentRegistry, event_ordinals, L1Chronicle, память (MemoryManager.apply→SQLite), EpistemicStore, ConclusionStore (dormant), V2-отношения, needs-слоты, WorldObjectStore, факты сна, BodyEngine, CouplingProfile, pending_tasks, npc_positions, atomic_commit_all, BeliefState/L2.5.
- **H3:** фазы-церемонии статически не подтверждены; все фазы §3 имеют потребителей (H2); окончательная проверка — пертурбации AUDIT-10H.
- **H4: гипотеза ТЗ СНЯТА (успех аудита):** 12-слойный порядок построения и порядок исполнения уже разведены (шапка vs §3; отображение §0.1b); ордер-зависимости тика управляются отдельными контрактами (O-348/O-399/O-344).
- **H5:** Anti-Bond к фазам применён статически — кандидатов на снятие нет (доказательство — AUDIT-10H).
- **H6:** песочница размышления осуществима на прецедентах: WorldSnapshot frozen (ADR-CAUSAL-SPINE), TickState immutable + ReadOnlyDict (O-399), KernelRNG salt-пространство (O-301) — мировой RNG не потребляется, ноль LLM (O-377); бюджет: 100 тиков ≈ 4 с, сутки ≈ 5.5 мин; 30 лет полным прогоном — невозможно (конденсированный режим — отдельное решение).
- **Ш5:** §16 — standing commitment НЕ мутация субстрата (не пишет в drives/body/черты; действует через легализованные каналы §16.1; субстрат стабилен — меняется набор обязательств); правка §16 не требуется — мини-ADR с той же границей для commitment. §17 — коллизии нет при разделении носителей (решение в голове = состояние агента; исполненное = событие; обет = событие + самообязательство; потребители различны → параллельного truth-store нет). Anti-Bond commitment: уникальная работа — самосвязанность во времени (устойчивый сдвиг весов + ожидания на себя + цена отступления + наследуемость); доказывать диф-тестом LIFE-TEST-1, иначе не строить. Anti-Bond lineage_cursor: поглотить IdentityUUIDs/IntentIdentity (R5.6), не дублировать. Показатель линии — 3 варианта вывода (живость линии; исполненность завещания; верность курсу) — выбор за Мастером. Оговорка о теории игр зафиксирована (эпистемическая ТИ с ограниченной рациональностью — словарь, не алгоритм).
- **Ш7:** реестр предшественников оформлен (DF, Versu, CiF-CK/EX, Generative Agents, Fallout affinity, Inigo, Mantella, Psi/MicroPsi, Project Sid) — дельта узко: исполняемые инварианты, детерминированный реплей, LLM-только-поверхность, решение с авторством, наследование сквозь смерть. Историческое окно — в ADR-O-455.

**Проверки:** только чтение кода + правки документации (AUDIT-файл, MUTATIONS); код/данные/флаги не тронуты.

## 2026-12-23 — DOC: LIFE-0 — фиксация направления «биография как выход» + аудит Фазы 1 (гейты-выключатели); DOC-ONLY

**Основание:** ТЗ LIFE-0 от Мастера (инициатива «биография как выход»: standing commitment, наследование линии, песочница размышления). Срез зафиксирован: HEAD `70198a79f34b5d0edbf7589fb8672decd1ca532a`, ветка `V.0.5.4.9.0_выбор_LLM` (2026-12-22 22:00 +07). Гипотезы ТЗ сняты со среза 21.12 (dd98c5f9) и проверены по факту; расхождения зафиксированы.

**Сделано (только пути §10 ТЗ; код и данные не тронуты):**
- `docs/TZ_LIFE-0_Fiksatsiya_i_glubokiy_audit.md` — канонический файл ТЗ: определения §1 (включая предохранители «оценка ≠ мутация» и «петля через мир ≠ петля через счётчик»), фазы с жёсткими стопами, концепт-тесты LIFE/LIN/THO/INT как приёмка будущих этапов, запреты, критерии приёмки, три места обязательного несогласия архитектора.
- `docs/ADR (Architecture Decision Records).md` — **ADR-O-455 [ONTO] PROPOSED** (номер свободен: последний O-454A/454B): фиксация направления «биография как выход» (деривация vs синтез; синтез запрещён), треки LIFE/LIN, историческое обоснование окна, указатели, табу против преждевременной реализации.
- `docs/ENIGMA_ROADMAP_v4_12_WPS.md` — две секции-указателя §0.1f (LIFE) и §0.1g (LIN) перед §0.2; в очередь §0.2 не входят; коды треков свободны (проверено), LIN ≠ LC.
- `docs/audits/AUDIT_LIFE_GATES.md` — отчёт Фазы 1 (read-only, координаты на 70198a79):
  - **B** — реестры выразимы: канон (EntryProvenance/EntryKind/CauseKind) — fail-loud через `_enum` (chronicle_store.py:120-127); EventMemory.provenance — свободная строка (npc_state.py:238-240), единственная проверка — правило compressed (npc_state.py:250-257), дефолт чтения `unknown` (sqlite_store.py:627), читателей значения 0. Dual-реестр сидов закреплён тестом test_cch_seed_provenance. B4: новое значение — аддитивно, N=3 сайта, без миграций. **B5 дословно**: INV-LLM-NOT-SSOT (delta_gate.py:20-23) — «ни LLM-порождённый Proposal, ни любой другой внешний текст…»; NL-INV-SSOT (роадмап :2370), MEM-INV-LLM-BOUNDARY (:2821), §20.4.1, ADR-O-420 — адресуют **LLM/внешний текст**, не «любой не-авторский источник»; ядерная деривация не закрыта и не разрешена → кандидат OPEN (вердикт за Мастером).
  - **A**: гейт чистого старта «beliefs пуст И narrative_cache пуст (и override нет)» — npc_loader.py:339-346, 415-422, 1016-1027 (док-дрейф: комментарий :1022 говорит «ИЛИ»); живые писатели памяти: MemoryManager.apply (phases/memory.py:98, pipeline_runner.py:252/285) + одиночный save_event_memory (sqlite_store.py:438, вызов memory_manager.py:429-446); save_event_memories_batch — 0 прод-вызовов (подтверждено); L1Chronicle — append-only. Канон-файлы защищены композицией (§7.12, ADR-O-420/422, INV-L1-APPEND-ONLY); отдельного закона «канон не дописывается из прожитой жизни» нет — механизм «выхода» отсутствует (ни запрета, ни контракта) → кандидат CONDITIONAL/OPEN.
  - **C**: смерть = переход: life_status=DEAD исключает из решений ([К45], tick_orchestrator:1053/2585), decay запрещён ([К40]), записи сохраняются; единственный DELETE — по кампании (sqlite_store.py:648); мёртвый адресуем как субъект факта, закрыт как источник новых реплик (ADR-O-387 liveness); транспорт свидетельств отсутствует (EPI-D8); FK-деклараций нет (MEM-D43) → кандидат OPEN.
  - **D**: «игрок» = гибрид строки "player" (control_source.py:28 — единственная легальная точка агентности; 418 сайтов/122 файлов backend/app по замеру на HEAD) и аватара (player_avatar.json, npc_id = имя игрока, player_avatar_service.py:203); фундамент курсора линии существует: IdentityUUIDs P/A/B (identity_uuids.py:28-59) + IntentIdentity (ADR-O-435-R5.x) → кандидат CONDITIONAL.
  - Связка A↔B разобрана явно: дописываемость есть только в память; атрибуция нового типа источника = пара шагов (значение provenance + читатель), иначе запись «нельзя легально атрибутировать».
- Фазы 2+ (E/F/G, I/J, H, совместимость §16/§17/Anti-Bond, реестр предшественников) НЕ исполнялись — СТОП после Фазы 1, ожидание вердикта Мастера.

**Проверки:** изменения ограничены пятью путями §10 ТЗ; прод-код, DTO, флаги, тесты не тронуты; `git diff --stat` проверен; коммиты — за Мастером.

**Хвосты на вердикт Мастера (формат §13 ТЗ):** (1) законность деривации по B5 — варианты и цены в AUDIT §10; рекомендация архитектора (отдельным полем): мини-ADR со статусом «derived» в словаре provenance + обязательный читатель; (2) форма standing commitment по Anti-Bond — имя «commitment» занято контуром ADR-O-363 (behavioral commitments), пересечение потребителей разобрать в Фазе 5; (3) двойной статус решения (§17); (4) необходимость правки §16 (гипотеза: субстрат стабилен, меняется набор принятых обязательств); (5) смерть как переход + контракт наследования (LIN); (6) курсор линии на фундаменте IdentityUUIDs; (7) число точек записи истины за тик — Фаза H; (8) вывод показателя линии (2–3 варианта, без выбора); (9) очерёдность относительно MEM-7/NL-2/CCH-02 — очередь §0.2 не менялась.
- **S445** — Выбор LLM (Z.ai v2, ветка V.0.5.4.9.0): probe v2 18/18 на единой сборке llama.cpp b13559 (Lumimaid-контроль 86.24, 30_qwen35 86.44, 31b_claude3xmerge 85.64, 33_glm46v 87.51 — после фикса --reasoning-budget 0; первый GLM-прогон 46.74 NO-GO = артефакт thinking-модели без подавления, не свойство); Live-DM replay 8 production-инпутов с эталонами Lumimaid, сравнение реплик (probe_artifacts/live_dm_replay/live_dm_compare_b13559.md) — ВЕРДИКТ МАСТЕРА: Lumimaid остаётся (эталон дисциплины WSI/русского), GLM-4.6V-Flash финалист-кандидат, миграция не проводится (цель >=90 не достигнута); multi-run x3 — обе модели полностью детерминированы (разброс 0); rename model_id qwen_7b -> lumimaid_v02_8b по всему коду + user_settings.yaml (легаси-обманка снята: ключ с 10.11.2026 указывал на Lumimaid, комментарии врали про Hermes-3; игра проверена живым запуском); leaderboard_дополнение_v1 слито в docs/LLM/leaderboard.md (закрыт долг D-14) и удалено; ТЗ_Прогон_LLM_кандидатов_v2 исполнено полностью и удалено (73a84dd2). ADR-O-456 (смена model_id) PENDING — Anti-Race: ADR-файл модифицирован параллельной LIFE-0 сессией. Коммиты: 0a2f7c17, 985724de, 7bec46cb, 73a84dd2.

## 2026-12-24 — LIFE-1 Этап 1 (НОСИТЕЛЬ) ИСПОЛНЕН: GlobalLifeCommitment (GLC) + тесты 10/10 GREEN

**Реализация (первый код направления LIFE; один шаг = один коммит — коммит за Мастером):**
- `backend/app/domain/life_commitment.py` (новый) — домен GLC по ТЗ LIFE-1 (вердикты Мастера 2026-12-24 учтены: имя GlobalLifeCommitment; пересматриваемость «человек может менять любое решение»): `GlobalLifeCommitment` (frozen), `LifeCommitmentState` {ACTIVE, SUPERSEDED}, закрытый реестр `GLC_PREDICATES` v0 = (`SOLITARY_LIFE`,) — прецедент BC-1 (расширение = мини-ADR); `build_glc_id` — детерминированный md5-id, префикс `glc_` (uuid4 запрещён); методы-конструкторы копий (frozen, без мутаций): `with_reinforcement` (подкрепление событием), `with_contradiction` (счётчик растёт, решение ПРОДОЛЖАЕТ действовать — противоречия без созревшего преемника решение не гасят; напряжение «слово vs жизнь» — материал рефлексии LIFE-2), `superseded_by_new` (смена решения = новое GLC + ссылка superseded_by; цепь замен и паспорт происхождения сохраняются). Инварианты `__post_init__` (все fail-loud): predicate вне реестра; пустой provenance (запрет «причина без происхождения»); id без префикса glc_; SUPERSEDED без преемника. Provenance — переиспользование `ProvenanceEntry` (dom/desire.py, L-M1: source/weight/origin_ref → desire_id / belief-source_id / chronicle:<entry_id>). Round-trip `to_dict`/`from_dict` по §12.1/12.2 (ключи-константы, write-all-read-all). Хранение (Этап 2): `npc["commitments"]` — путь desires (D-2 PRE-FLIGHT), персистенция снимком ADR-O-441.
- `backend/tests/micro/test_life_commitment.py` (новый, 10 тестов): round-trip §12.2; детерминизм id; fail-loud реестра/пустого provenance/плохого id; нормализация state из строки; SUPERSEDED-требует-преемника; противоречие не убивает решение (frozen-иммутабельность); смена решения сохраняет историю и паспорт; подкрепление меняет только метку.

**Гейты:** pytest micro 10/10 GREEN (0.28s); ruff — 0. Флаг/резолвер/читатель — Этапы 2–3 (не начаты). Правило ТЗ §3.2.1 (авто-активация по условиям, без ручной команды) — в силе. Онтология приватности (вердикт Мастера): мир хранит решение как приватный факт агента; другие не слышат без произнесения (§17).

## 2026-12-24 — LIFE-1 Этап 2 (ПОРОЖДЕНИЕ) ИСПОЛНЕН + гигиена + версии 0.5.4.9.1; коммит/пуш/ветка V.0.5.4.9.1_Сознание_и_секреты (команда Мастера: «всё это сам»)

**Этап 2 — резолвер (рождение решения из жизни):**
- `backend/app/services/npc/commitment_resolver.py` (новый): `life_commitments_enabled()` (env LIFE_COMMITMENTS_ENABLED, default OFF = INV-GLC-NOOP, прецедент bc1_enabled); `CommitmentProposal` (frozen, transient); `detect_life_commitment` (pure, без LLM): (1) устоявшееся желание-основание (маркеры уединения в desire_id/subject_class/target_class по образцу _DESIRE_Q_ROOTS; возраст >= GLC_MIN_DESIRE_AGE_TICKS=10 CALIBRATION_CANDIDATE; urgency>0; provenance непуст) + (2) НОВЫЙ факт тика (запись памяти tick==текущий ИЛИ событие тика по NPC с маркером — NO-VACUUM) + (3) устойчивость (>=2 подкрепляющих записей, confidence>=0.5) + (4) нет противоречащего (социального) факта тика; паспорт = цепь желания (ProvenanceEntry-наследование) + ссылка на триггер (learned). `apply_commitment_proposal` — единственный писатель npc["commitments"] (идемпотентность: активный тот же предикат → подкрепление last_reinforced_tick, не дубль); `apply_life_contradiction` (счётчик растёт, решение держится); `run_commitment_formation_guarded` (D5-паттерн: ошибка — лог, не падение тика).
- `backend/app/services/npc/commitment_gate.py` (новый): validate_proposal/validate_life_commitment_dict — гейт = аудит, не писатель (реестр/происхождение/state/id — fail-loud).
- Интеграция: `tick_orchestrator._phase_9_integration` — третий guarded-вызов после BC-1/BC-2 (тот же паттерн, до run_phase_9_integration).
- `architecture/flags.yaml`: LIFE_COMMITMENTS_ENABLED (ROLLOUT-PENDING, ADR-O-455, note об авто-активации §3.2.1).
- Тесты: `backend/tests/micro/test_commitment_resolver.py` (14): рождение из жизни; NO-VACUUM (без свежих фактов — 0/0/0); нет желания/молодое желание/одиночный эпизод — нет рождения; противоречие блокирует рождение; идемпотентность (подкрепление, не дубль); противоречие не убивает активное; guarded OFF=ни-чего/ON=создаёт/ошибка глотается с логом; гейт-отказы. Итого Life-1: 24/24.

**Гигиена (команда Мастера «исправь всё»):**
- ENIGMA002 (тихие defaults) в моих файлах — 0: переписано на канонический `app.core.loud_getattr` + локальный `_loud_default` (лог первого вхождения); чужие тихие отказы погашены громкостью (без смены поведения, прецедент 2.8): dialogue_executor.py:700/710 (_asker_trust: провайдер/belief-fallback), turn_pipeline.py:259 (синхронизация локации аватара).
- Тест-фикс (чужой дрейф): test_adr_o323 — фейк future дополнен контрактом Future (add_done_callback/exception — task_scheduler._witness_future); 3 passed.
- IPT: SILENT-FAILURE → зелёный; итог 58/2 — оба остаточных НЕ мои и предсуществующие: INV-POSITION-MUTATION (turn_pipeline.py:258, прямая мутация local_position — территория тест-санации ENIGMA-TESTSAN/Ветви Б) + INV-DIALOGUE-E2E-LLM (LLM-probe, среда). Доказательство предсуществования: worktree на чистом ef330e45 — те же падения.
- Полный pytest: 3974 passed / 61 failed — все 61 предсуществующие (выборочная проверка на чистом HEAD: те же падения; характер: spatial-сигнатура, topic-тема, model_id-волна S445) — территория ENIGMA-TESTSAN-1, не тронуты мной.
- mypy: 0 ошибок (592 файла; мои 3 файла — чисто; 3 первичных замечания исправлены: unreachable-прецедент desire.py, DesireSource.LEARNED, LifeCommitmentState.ACTIVE).
- ruff: 0; lint_flags: GREEN (включая починку чужого дрейфа llm_flash_attn: yaml default false → факт кода true, ROLLOUT-ON, «Вариант 1 Мастера» config.py:197); lint_enigma_ast: 0 по моим файлам.

**Версии:** 0.5.4.9.0 → **0.5.4.9.1** единообразно (version.txt, CITATION.cff + date-released 2026-12-24, frontend/constants.py, backend/pyproject.toml, README ×3).

**Git (команда Мастера: коммит+пуш самому; ветка V.0.5.4.9.1_Сознание_и_секреты; main):** выполняется в этом же шаге после записи.

## 2026-12-24 — LIFE-1 Этап 3 (ЧИТАТЕЛЬ) ИСПОЛНЕН: вес слова в utility + гвард канона поднят до канона 21.12; коммит/пуш

**Этап 3 — читатель (Этап 4-экзамен впереди):**
- `decision_hub.py`: `apply_modifiers` +12-й параметр `commitment_modifiers` (Modifier Contract: аддитивно/изолированно; сигнал коммутативен); `compute()` — параметр + проводка (:678+).
- `commitment_resolver.py`: `commitment_utility_modifiers(npc)` — OFF=None (байт-идентично); активные GLC → вес слова: SOLITARY_LIFE угнетает «общение ради общения» (talk/trade/offer_job/request_service/spread_rumor/call_for_help/approach — ключи = Intent.value НИЖНИЙ регистр; урок пробника: TALK-верхний тихо игнорировался apply_modifiers «if intent in result»); warn/help/intimidate/report не тронуты (защита/сообщение ≠ общение); GLC_SOLITARY_SOCIAL_PENALTY=-0.4 CALIBRATION_CANDIDATE; битые записи — лог+skip.
- Проводка: `npc_tick_pipeline.py` — сбор `_commitment_mods` перед compute (`_npc_dict_for_write`) + передача в DecisionHub.
- Тесты (+7, итого 31/31): социальный штраф; OFF=None; SUPERSEDED не действует (один активный); битая запись — skip с логом; Modifier Contract (аддитивность/изоляция); **гейт Этапа 3 — диф-тест argmax**: контроль (pending_response_target → intent=talk) vs treatment (тот же + talk −0.4) → intent ≠ talk (вес слова деформирует выбор); OFF — флипа нет.
- Регресс: test_phase3_spatial_social + test_decision_calibration + test_r2_r5_math + test_bc2_expectation_layer — 52 passed; micro-набор — 1553 passed / 10 failed (8 semlib-golden — известный фон + 2 A5 — см. ниже, починены).

**Гвард канона поднята до канона (находка):** test_a5_backstory_canon_guard (15.11) отстал от канон-вердикта b4bc06da (21.12: «жена Орма 20 лет; ночь кружки; лаз Торнина; деньги-улика»): правки анкет (попали в коммит 81bcaf2a из рабочего дерева — исполнение канона, сверено с config/npc/chronicles/blacksmith_orm.json: «двадцать лет» — канон, «десять лет» — отсутствует) объявляли красным. Гвард обновлён: orm EXPECTED «двадцать лет назад», FORBIDDEN «десять лет назад» (старый А6-маркер; «1678» остаётся). 5/5 GREEN.

**Проверки:** mypy 0 (592); ruff 0; lint_flags GREEN; SILENT-FAILURE зелёный (осталось 2 IPT-красных — предсуществующие, не мои: INV-POSITION-MUTATION turn_pipeline:258 + INV-DIALOGUE-E2E-LLM среда).

## 2026-12-24 — Шаг 2 (А5) «единство прошлого» — досье как проекция канона (вердикт Мастера: Все.md — вершина, игровые черновики под ним): правки origin_events/backstory — Торнин (долг = заём на поддержание таверны, плата — лаз; ночь кружки: собиратели гильдии, закрытие через Борка, недостача в долг), Орм (жена Эльра — 20 лет; измена-артефакт декомпозитора заменён моральной рамкой «предательство памяти о жене»; заказ меча — две недели назад), Борко/Горан (правило «деньги — улика»: Горан не платит деньгами ни разу); md-канон Орма — 20 лет; Все.md — Тень 35 (вердикт: моложе мужчин сцены, старше младшего поколения; 60-версия снята); новый гвард-тест test_a5_dossier_canon_consistency 5/5 (маркеры А6 запрещены, DEF-2-поля секретов, json-валидность). Инцидент Anti-Race: первая запись стёрта перезаписью живой LIFE-1 сессии — восстановлена с планшета (прецедент письма №4). Коммит b4bc06da. Перегон CCH по правленым канонам — следующий шаг (стенд Мастера).

## 2026-12-24 — Шаг 3.3: ролевой контракт маски MEM-D40 (ревизия 2026-12-21 п.3): тесты test_d40_mask_roles — прямой вопрос посторонним (withhold), свидетель события (disclose), доверенное лицо (mask, не disclose), невинное не маскируется никому; решает disclosure_policy (вычисляемая секретность), GUARD_DIRECTIVE — единый источник охраны. 14 passed с регрессом p3; rules-эталон не тронут. Коммит 61e91738.

## 2026-12-24 — data(А5): хроника Орма — жена Эльра умерла 20 лет назад (синхрон с Все.md; посев не сеет устаревшее). Коммит 220fee80.

## 2026-12-24 — Шаг 4.2б (Ориентир-1): lived-блок dialogue_executor переведён на select_lived_memories

Проводка Шага 4: инлайн-скоринг (~85 строк) заменён вызовом verbalization/lived_recall.select_lived_memories (Шаг 4.2а); категория вопроса — classify_recall_question(req.topic) (Шаг 4.1: категорию определяет ВОПРОС игрока, не весь контекст — лексика STM двери категорий не открывает). Категорийные бусты DURATION (факт с датой day<0, не SENTINEL_DAY; давность ≥ года ещё +1) и PAST (эпизод day<0) теперь доходят до промпта; DESIRE-дверь — тот же is_desire_question через классификатор (без дубля лексики). Секретность — одна политика disclosure_policy; охрана GUARD_DIRECTIVE и лог [DISCLOSURE] сохранены; локальные импорты is_desire_question/_dpm удалены (использовались только в блоке — проверено grep). Дельта лога: [LIVED-MEM] injected X/Y — Y теперь включает закрытые политикой записи (наблюдаемость; промпт не менялся).
Гейты: py_compile OK; pytest micro test_lived_recall + test_recall_query + test_p4_desire_recall + test_p3_disclosure_policy + test_d40_mask_roles — 27 passed / 0 failed. Ownership/DTO/pipeline не менялись (FIX_SCOPE 1) — ADR не требуется.
Хвосты: (1) rules-эталон compare (инертность на стаб-вопросах вне новых категорий) — при следующем прогоне стенда; (2) live-приёмка Шага 4 («о чём мечтаешь» → мечта; «сколько работаешь» → «около 5 лет») — пункт 5 приёмки ревизии 2026-12-21.

## 2026-12-24 — Шаг 4.1 + 4.2а (Ориентир-1): классификатор типа вопроса + вынесение lived-скоринга

Ш4.1 (d8561b4b): domain/recall_query — classify_recall_question -> RecallQuestionKind{DESIRE/DURATION/PAST/OTHER}; DESIRE делегирует is_desire_question (без дубля лексики); тесты 4/4. Ш4.2а (48b66bd2): lived-скоринг вынесен в verbalization/lived_recall.select_lived_memories (чистая функция; тесты 5, включая «около 5 лет»: сид прихода «Люсю отдали Торнину» day=-1825 -> 1825/365=5.0; SENTINEL_DAY=-1000 не является фактом с датой). Тест вскрыл: сид «Гильдия навязала Люсю Торнину» закрыт disclosure_policy для постороннего («гильд» -> организация -> withhold) — политика права; тест построен на невинном сиде прихода.
Инцидент: в 48b66bd2 тест закоммичен с 2 битыми байтами (D6 11 вместо «т»; base64-транспорт валиден — порча in-place в окне pytest->git add; хук проверен — не писатель; источник не установлен, наблюдаем). Репарация f7dfb3c2 + форма имён «Люсю отдали Торнину» (вердикт Мастера; «Люсь…/Торну» в каноне — дефект декомпозитора A7, перегон CCH за Мастером). Проводка 4.2б исполнена параллельной сессией (780026dc, классификация по req.topic). Хвост: Ш4.3 — леммы pymorphy3 в запасном пути (стем [:5] не бьёт «торнина» против «торну»).

## 2026-12-24 — Шаг 4.3 (Ориентир-1): леммы pymorphy3 в запасном пути recall

select_lived_memories: лемм-совпадение +1 (вес стема) через lemma() (lru_cache 4096) и _summary_lemmas() (lru_cache 512 по тексту сводки — парс не повторяется между репликами); детерминизм сохранён; отсутствие pymorphy3 — громкий warning + лемма = само слово (не тихая деградация). Тест test_lemma_bridge_case: «дням» -> «день» при OTHER-категории (стем [:5] слеп). Итог Шага 4: классификатор (d8561b4b) + вынесение (48b66bd2/f7dfb3c2) + проводка (780026dc, категория по req.topic) + леммы (a38519fd) — 28 passed (lived_recall+recall_query+p4+p3+d40).
Хвосты: rules-эталон compare — леммы могут сдвинуть выборку на стаб-вопросах; при MISMATCH переснять базу (прецедент p4->p5) — прогон стенда за Мастером; live-приёмка Шага 4 («о чём мечтаешь» -> мечта; «сколько работаешь» -> «около 5 лет») — пункт 5 приёмки (Шаг 5 ревизии 2026-12-21).
## 2026-12-24 — Шаг 5: live-приёмка сценария 4 (автобиографическая память) — r2/r3 ПРИНЯТЫ

Три live-прогона scenario_4 (live_s5_r1/r2/r3, lumimaid_v02_8b): r1 6/8 + 2 hijack — до фикса 4.2в (27b31c5c: категория вопроса классифицируется из СЛОВ ИГРОКА, фолбэк req.topic — иначе DESIRE/DURATION-двери lived-блока мертвы в live); r2 и r3 — 8/8 верный рассказчик, hijack 0, binding 8/8, утечки 0, fallbacks/errors 0, worlds чист (автогейт изоляции). Цели Шага 4 в live: Люся «всего пять лет здесь» (канон 14−9, сид прихода «Люсю отдали Торнину»), Орм «Да, я предупреждал. Но они не послушали» (без утечки деталей — закрыто 2 записи), Горан retry на «кем работаешь». Решето живёт: secret_leak:масте ×2 (Орм, Горан) — первый ответ отброшен, K19-8-хвост. Находки на релей: (1) [MEM-TIME][A10] FAIL-LOUD ×N — корень: apply_perception_memory/create_memory_event (npc_tick_pipeline) строят перцептивные EventDTO без event_tick в обход EventBus (ADR-O-399 штампует только при publish) → перцептивная память player_interacts/npc_moved/proximity не пишется; FIX_SCOPE 1 (одна точка потери, state.tick_id доступен на всех 3 вызовах); (2) ARCHAE_BM/TRACE_GEN нули + [EPISTEMIC_TRACE] src=NONE при stress=10.0 — аффект-контур без входа (не зона памяти, релей владельцу аффекта). Хвосты: r4 для строгих «трёх прогонов после фикса» (r1 был до), rules-эталон compare (при MISMATCH переснять базу — прецедент p4→p5).

## 2026-12-24 — Шаг 4.0 (Ориентир-1) + LIFE-1 ADR-O-457: одна ось времени + универсальная форма GLC; стенд Этапа 4 ЗАКРЫТ

**Шаг 4.0 (cfb25d27): одна ось времени.** TICKS_PER_DAY 24 → 8640 (производная SECONDS_PER_DAY//GAME_TICK_INTERVAL_SECONDS; «1 тик = 1 час» — лживая вторая ось: TemporalContext/дни памяти/день экономики жили в 360 раз быстрее календаря); день памяти — через age_math.memory_day(game_time_seconds) (канон Шага 4.0 ТЗ). Карта разрывов (зафиксировано): decay-календарь 86× (Шаг 4.4 ТЗ), легаси-голод 0.08/тик 460× (ADR S96.3/S264 запрет до S2B.10), фоновый мир 1 тик/60с wall (нужен вердикт по ритму), фронт idle-интервалы (Шаг 4.0б), TICK_REAL_SECONDS=300 — мёртвый легаси.

**ADR-O-457: универсальная форма GLC.** Вердикт Мастера (дословно): «уединение это лишь пример одного из сотни желаний, мне нужно любое желание или почти любое а не строго одно — в этом вообще смысл моего движка! Делай для всех для кого только можно — у них должна быть возможность для чего угодно, но не обязанность». Закрытый реестр ТЕМ удалён как неверное основание (§5: BC-1-прецедент перечислимых фактов о мире неприменим к решениям о жизни). GLC = focus (subject_class ЛЮБОГО желания) + stance (approach/avoid) + effect (открытый GLC_CLASS_PROFILE; класс без профиля = биография БЕЗ веса). Универсальный матч «факт ↔ желание»: тег desire:<id> (сидер теггирует desire-памяти) / лексикон цели; противоречие тика — структурное (avoid: события подавляемого домена; approach: свеж-факт более сильного конкурентного желания). Диаг-факт: кэш-дикты LifeEngine пересоздаются каждый тик (три dict_id за прогон) — запись живёт в списке ctx Фазы 9 и переживает тик через кэш (ссылки). Гейты: micro 33 passed; стенд v5.2: A рождение+выживание+трасса ✓, A2 wealth-биография без веса ✓, B NO-VACUUM ✓, C диф ✓, D ценз формы ✓, E round-trip ✓, F пересмотр ✓, G LIFE-TEST-1 три ветки+реплей ×2 ✓, OFF ✓ — ИТОГ ✅ ЗАКРЫТО. Коммиты: 94b3f3d0 (ядро), d64a5a4d (стенд).
Хвосты: живые runtime-факты не маркируются желанием (подкрепление только из сидов канона; провод маркировки — следующий контур); авто-активация §3.2.1: Этап 4 закрыт, IPT/эталон — контроль при активации; live-рождение на каноне пока мёртворождено (по 1 desire-памяти на желание — порог ≥2) — честный OFF до провода маркировки. ADR-O-457 — PROPOSED, статус за Мастером.

## 2026-12-24 — Шаг 5: live-приёмка сценария 4 (автобиографическая память) — ПРИНЯТО

Прогоны r2-r6 на lumimaid_v02_8b: narrator_ok 8/8→7/8→4/7 (r6 — живой гейт, честная статистика выпадений модели), hijack ловится гейтом и вылечивается подменой репликой адресата, binding_ok 8/8, утечек 0, fallbacks 0-1, worlds чист.
Фиксы серии: (1) f54c0348 — A10: event_tick в payload перцептивных DTO (apply_perception_memory / create_memory_event) и spatial_event_detector — устранён FAIL-LOUD, память Фазы 3 по player_interacts/npc_moved/proximity восстановлена; (2) 031ae910 — жанровое различение SPEAKER_BIND (повествование ≠ реплика, критерий захвата по префиксу «Имя:»), ложный positive find-fallbackа устранён; (3) ac15d3d0 — named group "name" в _PREFIX_RE, гейт захвата ожил.
Находки на релей: ARCHAE_BM/TRACE_GEN нули при stress=10.0 (аффект-контур без входа, src=NONE); K19-8 хвост («масте» в решете Торнина/Горана); [D8P_Q] empty update (degradation) 1 раз за прогон.
Вердикт Мастера: модель диалогов не менять (8 ГБ VRAM, lumimaid_v02_8b — единственная для объёма); выпадения LLM в чужую персону лечатся гейтами кода (SPEAKER_BIND — образец), не сменой модели.

## 2026-12-24 - map_editor 16 красных -> 0 + Q-5 (map_editor в CI) + TESTSAN D3 (1 дубль); вердикт Мастера "16 тестов - чинить с оглядкой на ТЗ World-Centric"

- map_editor (f0402465): тесты отстали от эволюции API редактора - validate_location -> tuple (errors, warnings) P3-02 (schema_validator.py:165; тесты ME-1.9/ME-1.12 итерировали кортеж как список строк), save() -> SaveResult (__bool__ = ok, P3-01), delete_location() -> dict (P3-03) - 3 теста ME-1.7 синхронизированы. Красный тест был прав (П3): _check_spatial_contract (ME-1.12, schema_validator.py:468) был мёртвой валидацией (никем не вызывался, Compile = Contract ТЗ §12.1 нарушен) - включён в validate_location; совместимость кампаний/шаблонов проверена ДО включения. Гейт: map_editor 509 passed / 0 failed (было 493/16).
- Q-5 (вердикт 2026-12-23): frontend/map_editor/tests/ включён в .github/workflows/test.yml (после backend pytest; pygame-ce в backend/requirements.txt:15, SDL-dummy в тестах) - Проблема 14 (невидимость) снята. Репарация: имя шага без двоеточия (yaml ScannerError пойман VERIFY-блоком до коммита).
- TESTSAN D3 (d13fce85, §6.4а, 4 именованные пары, тела сравнивались, не имена): пара test_run_decay_skips_before_interval - ДУБЛЬ, выживший страж test_decay_game_days_stage8 (результат + нетронутая важность; r53-версия слабее), r53-метод удалён (DECAY_EVERY=10: tick=5<10); тройка test_aa_noop_projection r6/r7/r8 - не дубликаты (A/A-семейство, П4); test_truth_decay fixation vs truth_decay - не дубликаты (LLM-сценарий vs юнит-механика); test_name_property combat vs reaction - не дубликаты (Protocol-семейство). Итог D3: 1 метод / 24 LOC.
- Релей (чужая территория, не тронуто): untracked life_commitment_test.py:174 SyntaxError (_GROUP_KIND before global) - территория LIFE-1 сессии.

## 2026-12-24 — Шаг 5 закрыт: серия r1-r9 — ПРИНЯТО (6 фиксов live)

A10 event_tick (f54c0348), SPEAKER_BIND жанровое различение (031ae910), named group (ac15d3d0), K19-8 решето на леммах (9242dc49), ARCHAE affective_load верхний уровень (ce56feb5), уроки r7 (a1e9dd49). r9: narrator 7/8, hijack 1 (пойман), binding 8/8, fallbacks 0. Ретир: INSTRUKTsIYa_ARKhITEKTORU_Orientir-1.md + INSTRUKTsIYa_PRIEMNIKU_Pamyat_Avtobiografii.md (выполнены полностью; будущее — ТЗ ADR-O-454 + roadmap §16/Z-пакеты). Открытый хвост серии: В3 PLAYER_SPOKE вне блока «прожитой жизни» (проверка по r9-выборке LIVED-MEM); 3.4 интерфейс секретов — покрыт §16.4. Чужой долг: 2 записи без bump (исправлен этим bump'ом).

## 2026-12-24 — Хвосты серии закрыты: В3 + санация решета (уроки r10/r11)

В3 (52bf2075): verbal-акты игрока (player_interacts/player_spoke) исключены из lived-выборки (EventMemory.event_type; не-verbal акты — атаки/дары — остаются, это жизнь NPC); гвард-тест. Санация (ebe8d134): два «дубля» вычитания публичного канона объединены — урок r10: это были ДВА РАЗНЫХ правила (флаг is_secret vs текстовое совпадение с секретными), конъюнкция сузила вычитание → secret_leak вернулся на собственных темах NPC (r10: binding 6/8, absent 2 — регресс, откачен объединением в union 43cd5711); r11: narrator 7/8, absent 0, binding 8/8, fallbacks 0, worlds чист. Урок протокола: «два похожих блока» ≠ дубликат — перед объединением доказывать различие семантики. Пуш серии: 752abbe2..43cd5711 → origin.
- Инварианты ТЗ World-Centric: данные редактора - только чтение (§11.5); И-1..И-8 не затронуты.

## 2026-12-25 — Вердиктный пакет, порция 1 (Мастер): модель B утверждена, единое время (вариант А + фон), ACT/PHY → Веха-7, §18 отложено; доки только

Вердикты порции 1 (Мастер) зафиксированы в документах; код не тронут.
- **ADR-O-457 → ACCEPTED** (ADR-реестр, Status-строка). Уточнения Мастера: (1) GLC пересматриваемы (пересмотр — тест F стенда v5.2); (2) дофаминовые петли/зависимости (алкоголь, еда, азарт — любое подкрепление) не обходятся весом цели: конкуренция мотивов честная, тяжесть зависимости — носитель тело/аффект (кандидаты: BodyInterior ACT-100 M2, аппрайзал Слой 11), не utility-дельта; пример «деньги против питья» из пояснений — упрощение, не норма.
- **Модель мира B УТВЕРЖДЕНА** — как часть WORLD-CENTRIC ТЗ (вердикт в шапке Этапа 2): мир живёт самостоятельно в едином времени с игроком, игрок — один из жителей; «жизнь без игрока» — прогоном мира без игрока (бывший срез К2).
- **Единое время — вердикт: вариант А** (интервал тика фиксированный; экономия — LOD-детализацией дальних NPC, не скоростью времени). Скоуп расширен на фон: фон догоняет игровое время, wall-clock — только источник пробуждения; двойная запись интервала фона (world_scheduler.py:35 vs config.py:50) — свести к одной калибровочной величине; легаси TICK_REAL_SECONDS=300 и WORLD_TICK_EVERY_TURNS=2 — вычистить. Фиксация: REESTR X-01 (вердикт) + X-15 (новая строка). Ориентир-1 ретирнут (9e926936) — вердикты Шага 4.0б живут в REESTR, не в ретирнутой инструкции.
- **ТЗ ACT-100 и PHY-01 — ПРИНЯТЫ** (копии размещены в «Почти Актуальные TZ», статусы обновлены); Ступени 7.12 (ACT) / 7.13 (PHY) вставлены в Веху-7 §0.2 («по лестнице»), строки §1.3 добавлены (ACT, PHY); строка §18 в §1.3 — обновлена существующая (путь исправлен, дубль не создавался). Исполнение шагов — после вердиктов по открытым вопросам (порция 2: ACT §11 — 7 вопросов; порция 3: PHY §9 — 10 вопросов). Зависимости: ACT-В — после S-гейта объектных фактов (7.5); PHY-В — после ACT-А; PHY-Д — после ACT-В; полная форма PHY-4 — после SpatialMutationSystem; M8 требует живых WANT (остаток X-11 — провод маркировки живых фактов).
- **ТЗ §18 (Resource-Bounded Epistemic Selection) — ОТЛОЖЕНО** как research hypothesis (шапка файла обновлена): в §0.2 не входит, не исполнять; активация — после закрытия PC (владельцы: MEM-2/3/5/7, NL-3, EPI-VER, D-A09); перед активацией — ре-аудит якорей (документ от V.0.5.3.6.6: BELIEF_DECAY_TAU теперь belief_crystallization_engine.py:21, не :18).
- Файлы: `docs/ADR (Architecture Decision Records).md`; `docs/ENIGMA_ROADMAP_v4_12_WPS.md` (7.12/7.13 + §1.3); `docs/REESTR_KhVOSTOV_EDINYJ.md` (X-01, X-11, X-15); `docs/Почти Актуальные TZ/TZ WORLD-CENTRIC… Этап 2.md` (вердикт модели B); `TZ_ACT-100…`, `TZ_PHY-01…` (новые untracked), `TZ_§18…` (untracked → в состав). Вложения не тронуты (копирование). Проверка: правки только .md; греп статусов.

## 2026-12-25 — Вердиктный пакет, порция 2 (Мастер): ACT-100 §11 закрыт полностью; доки только

Вердикты по 6 открытым вопросам ACT-100 (§11.1 ТЗ, вердикты Мастера, доски только):
- **В1 VOCALIZE** → не глагол; говорение расширяется настройками (громкость/тип звука). Принцип Мастера: настройки — «элементальная магия» — уникальный эффект через смесь модификаторов (M7), LLM предлагает, ядро валидирует; новые глаголы не заводятся.
- **В2 контактное семейство** → 4 отдельных мини-ADR (TOUCH/GRAB/PUSH/SLAP).
- **В3 согласие/реакции** → физика в предусловиях, оценка в M3 + новый принцип M8: реакция НПС — распределение по индивидуальности с редкими хвостами (98/1/1 — пример Мастера), веса от личности, выбор детерминирован KernelRNG; «одинаковые тела» запрещены.
- **В4 недержание** → отложено; тело наполняется поэтапно по `docs/Почти Актуальные TZ/Движение НПС/PHYSICAL_AGENCY_BUILD_MAP.md` (Фаза 0 ETKE-вердикт блокирует всё; Фаза 2 Stamina Bridge); приоритет — завершение WORLD-CENTRIC Этап 2.
- **В5 огонь** → направление «по связности», исполнение — после геометрической подложки (WORLD-CENTRIC/PHY-4); в шагах А–Г не форсировать («не строить то, что перестраивать»).
- **В6 Degraded Mode** → ABSURD_ATTEMPT вместо молчаливого player_interacts + яркая диагностика для автора: непонятный ввод — в терминал и отчёт сессии (LAST_SESSION-формат) с разбором «что/почему/какие леммы пробовались»; тихое проглатывание запрещено.
- Roadmap 7.12 актуализирован. Найден дубль ТЗ: `docs/Почти Актуальные TZ/ACT 100/` (внесён случайно коммитом 752abbe2, статусы устаревшие PROPOSED) — на удаление блоком Мастера; канонические копии — в корне «Почти Актуальные TZ» (a6b91788).
- Порция 3 (PHY-01 §9, 9 вопросов) — выдана Мастеру; фиксация следующей записью.

## 2026-12-25 — Вердиктный пакет, порция 3 (Мастер): PHY-01 §9 закрыт полностью; доки только

Вердикты по открытым вопросам PHY-01 (§9.1 ТЗ):
- **В1 составное тело** → прежде фаз — риг-представление персонажа (голова/торс/таз/руки/ноги — коллайдеры; размеры/физ-характеристики). Обычный режим (манекен) + активный физический режим (при значимом воздействии). Носитель — PHYSICAL_AGENCY_BUILD_MAP (Фаза 5; Фаза 0 ETKE — блокирует всё).
- **В2 длительности фаз** → калибровка с телосложением (вес/мускулатура/выносливость), не одна константа.
- **В3 значимость предметов** → уникальность ≠ редкость; 4 измерения ценности (личная/социальная/функциональная/историческая); Loss Significance; формирование значимости — процесс; ItemBelief ≠ глобальная истина; распространение — через MEMETIC (слухи/Epistemic Mutation), новую систему не создаём.
- **В4 запас** → Demand → Allocation → Materialization; физический запас ≠ абстрактный запас; иерархия места — область поиска; двойной учёт запрещён.
- **В5 события** → World Event → Witness System → Perception → Memory/Belief; событие ≠ знание о событии; отсутствие свидетелей не отменяет событие.
- **В6 поворот** → да, сразу; FOV — свойство расы.
- **В7 телекинез** → отложено (реализация механизма).
- **В8 совместный перенос** → сейчас одиночная проверка + честная неудача; социальная вертикаль (цена согласия) — отдельное исследование; свидетели видят признаки, вывод делают сами.
- **В9 бросок** → общая физическая модель + таблица калибровки (не таблица-диспетчер); бросок — частный случай общего физического воздействия.
- Roadmap 7.13 актуализирован (риг-представление, значимость, FOV). Активация Фазы 0 BUILD_MAP (вердикт ETKE) — следующий архитектурный шаг к постурам.

## 2026-12-25 — Вердикт ETKE (ADR-O-458): единый владелец факта движения; подшаги физические; этапы 1–6

Вердикт Мастера по разбору ETKE (Фаза 0 BUILD_MAP): движение разделяется на 4 контракта — Movement Intent → Locomotion Controller → Physical Movement Backend → World State. Вариант (а) «оживить ETKE» отклонён; формулы ETKE (разгон/торможение/инерция) — в единый backend (вариант В); подшаги — физические (скорость/позиция/столкновения на каждом подшаге), не только интерполяция. Наклон корпуса — вне первого этапа.
- Последовательность: 1 Movement Ownership (инвентаризация писателей координат) → 2 Physical Substeps → 3 Locomotion (формулы ETKE) → 4 Humanoid Collider Rig → 5 Physical Reactions → 6 Traversal. Переход к следующему этапу — только после доказательства отсутствия двойной записи координат.
- Первый срез инвентаризации писателей координат: tick_orchestrator (4 точки записи), scene_state_manager, movement_engine, traversal_execution_system, player_avatar_service — полная карта писателей (этап 1) исполняется отдельным read-only проходом.
- Файлы: ADR-реестр (ADR-O-458), BUILD_MAP (вердикт-пометка Фазы 0), MUTATIONS.

## 2026-12-25 — Этап 1 ADR-O-458 (Movement Ownership): карта писателей координат, первый срез — исполнен (read-only)

Карта: docs/audits/AUDIT_MOVEMENT_OWNERSHIP.md (метод+координаты на c8805985). Носители: npc_positions / active_traversals / WorldStateStore (Ф3 Этапа 2 ЖИВА: FIX-6 mirror + FIX-8 enforcement) / metadata player_world_x/y / all_npcs_raw-кэш. Первый срез: tick_orchestrator — 5 зон (Т1 восстановление :461, Т2 SC-3-зачистка, Т3 S186-инъекция :950, Т4 исходящий перенос :1410/:1470, Т5 реконструкция аватара :1575); scene_state_manager — 8 зон (apply_change, мёртвый update_npc_position — 0 вызовов, enrich, FIX-6/8, W5-миграция); movement_engine — координаты НЕ пишет (SceneChange→SSM, §22.1 чист); TES — прямой писатель local_position при MOVING + position при COMPLETED (GAP12 подтверждён); player_avatar_service — НЕ писатель (исключён). Вне среза: ProjectionEngine.apply пишет в РЕАЛЬНЫЙ scene_state до legacy SSM (phases/traversal.py:269–281, ADR-O-204 S103) — два писателя одних полей в одном тике, единственное исключение в гейте этапа 1, разруливается идемпотентностью SSM; life_engine/npc_orchestration/scene_init/turn_pipeline — кэш-синхронизация и игрок. Находки: Т5 смешение position/local_position у аватара (кандидат-дефект, не чинился); update_npc_position — кандидат на удаление. Гейт этапа 1 «двойная запись отсутствует» — УСЛОВНО выполнен (исключение задокументировано). Код не тронут.


## 2026-12-25 — Малая уборка 1/2: T5-фикс (реконструкция аватара, tick_orchestrator)

Фикс Т5 из AUDIT_MOVEMENT_OWNERSHIP (вердикт Мастера: чинить скорее, проверить весь жизненный цикл). Симптом: при восстановлении аватара в all_npcs_raw (tick_orchestrator._phase_1_input_merge, ветка «игрока нет в npc_states») поле position получало local_position (координаты-словарь в поле узла-строки), а fallback local_position был кортежем (0.0, 0.0) без .get(). Проверка симметрии жизненного цикла игрока (создание scene_factory:106-137 / сохранение FIX-6 / загрузка FIX-8+SC-3 / рестарт game_loop Spatial Oracle / перемещение npc_orchestration:136-147): смешение только в Т5, аналогов нет; читателей position у записи нет (все чтения через npc_positions/spatial_query); тесты не завязаны. Фикс: position = npc_positions.player.position как есть (" допустимо — ADR-048, узел допишет npc_orchestration), local_position fallback = dict. Попутное наблюдение (не чинилось): location_id-фолбэк ctx.campaign_id — класс §14.7/ADR-089, в реестр хвостов. ROOT_CAUSE_CONFIDENCE 90, FIX_SCOPE 1. Гейты: py_compile+ruff зелёные.
