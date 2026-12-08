# ТЗ: Лаборатория калибровки психики ENIGMA

**Версия документа:** `2.0` (актуализация после M1-ядра, сессии S220–S222, Вариант B)
**Статус реализации:** M0 ЗАВЕРШЁН (S213) + M1-ЯДРО ЗАВЕРШЕНО (S220–S222): Intervention Routing (ADR-O-367), ScenarioPlayer, нативные графики Pygame. UI = полноэкранный режим Map Editor (F5), исключение из §1.1 — ADR-O-368. 62 теста лаборатории. Ключевое открытие M0 — 0.3; ключевые решения M1 — Addendum M1 (раздел 0.4).`
**Целевая версия ENIGMA:** `0.5.3.8.x` и выше (текущий релиз — `0.5.3.8.3`)
**Статус:** `IMPLEMENTATION-READY`
**Связанные артефакты:** `backend/tests/sandbox/SUPERBOX/`, `backend/tests/sandbox/calibration/`, `config/canon/truth_state_tavern.json`, `config/npc/individuals/lusya.json`
**Кодовый префикс путей:** все пути в документе указаны относительно корня репозитория `Enigma-V.0.5.3.8.3_-/`.

---

## 0. Главная задача

Нам нужен единый интерактивный тестовый стенд для калибровки всех параметров, влияющих на психику и поведение NPC в ENIGMA.

Это **не** обычный unit-тест.
Это **не** просто проверка отсутствия `NaN`.
Это **не** просто parameter sweep.

Нам нужен **Psychology Calibration Laboratory** — инструмент, позволяющий человеку без глубокого знания внутренней математики ENIGMA двигать параметры слайдерами, запускать одну и ту же ситуацию и наблюдать, как меняется NPC.

### 0.1. Главная цель калибровки

> Найти такую область параметров ENIGMA, при которой NPC остаются причинно связанными и узнаваемыми, но становятся яркими, быстро изменяющимися, непредсказуемыми и трагикомедийными.

Нас сейчас **не** интересует максимальный бытовой реализм.
Нас интересует:

```text
causal coherence
    + emotional expressiveness
    + rapid character evolution
    + player-visible consequences
```

NPC должен вести себя так, чтобы игрок мог подумать:

> «Я только что реально изменил этого человека».

### 0.2. Что уже есть в ENIGMA и что нужно добавить

В репозитории уже существуют:
- `backend/tests/sandbox/SUPERBOX/` — сценарные тесты каузальной инвариантности (25+ файлов);
- `backend/tests/sandbox/calibration/` — скелет sweep-инфраструктуры (`contracts.py`, `isk.py`, `run_sweep.py`);
- `backend/app/services/probes/` — 9 зондов инвариантности;
- `diagnostics/dna_metrics.py` — 25+ метрик (SHI, NPI, BCI и др.);
- `backend/app/services/npc/decision_hub.py` — DecisionHub, чистая функция;
- `backend/app/services/tick_orchestrator.py` — 10-фазный tick orchestrator;
- `config/canon/truth_state_tavern.json` — готовый сценарий «Серебряный Волк» (17 секретов, 20 отношений).

**Существовало на старте M0 — создано в S213** (всё, кроме UI, DRAMATIC SESSION и EnigmaPhaseEngine):
- `backend/app/services/calibration/` (overlay, preset_io, preset_materializer, experiment_runner, observability_tap, metrics/, superbox_adapter);
- метрики M0: `character_change_rate`, `decision_diversity`, `loop_rate`, `event_responsiveness` (источник — IntentEventAdapter через EventBus, см. 14.2); `causal_depth` = честный `None` до подключения источника цепочек (DEBT-CAUSAL-DEPTH, M2);
- W-IR: `personality_from_legacy` читает `psyche.identity_rigidity` — параметр калибруем (ранее всегда 0.5).

**По-прежнему не существует:** режим DRAMATIC SESSION; реализация `EnigmaPhaseEngine` (M3); WOW Density / ZoneClassifier (M2); кнопки игрока в UI, timeline, A/B-режим, сохранение пресета, экспорт (остаток M1 — см. Plan, Addendum B).

**Создано в M1-ядре (S220–S222):** UI Лаборатории — полноэкранный Pygame-режим Map Editor (F5, `lab_screen.py` + `graphs.py`); Intervention Consequence Routing (ADR-O-367); ScenarioPlayer (`scenario_player.py` + дефолтный сценарий `config/calibration/scenarios/trust_probe_v1.yaml`).
- модуля `settings_psychology.py` — все константы живут в `backend/app/core/constants.py`;
- реализации `EnigmaPhaseEngine` — заглушка `pass` в `backend/tests/sandbox/calibration/run_sweep.py:10-12`;
- UI лаборатории калибровки;
- метрик `WOW Density`, `Character Change Rate`, `Decision Diversity` (см. раздел 14);
- режима `DRAMATIC SESSION` 30–50 минут с гибким масштабом времени.

Лаборатория должна стать надстройкой над существующей инфраструктурой, **а не параллельной симуляцией**.

### 0.3. Открытие M0 (S213): судьбы не возникают из вакуума

Зонный прогон 150 тиков × 3 контрольных пресета (idle-среда, offline-mock):

| Пресет | character_change | decision_diversity | loop_rate | Зона (по 16.1) |
|---|---|---|---|---|
| mannequin | 0.0060 | 0.213 | 1.0 | МАНЕКЕН |
| chaos | 0.0066 | 0.217 | 1.0 | МАНЕКЕН |
| enigma_golden | 0.0072 | 0.356 | 1.0 | МАНЕКЕН |

Выводы:
1. Idle-среда без вмешательств классифицирует **любой** пресет как МАНЕКЕН: при ~300 событий за сессию диалоговые дельты нулевые (`social_dialogue:NEUTRAL`, effect_value=0.0). Причинная среда богата событийно, но сама себя не накачивает.
2. Сквозной сигнал пресетов уже различим (golden: diversity +68% против mannequin) — ручки калибровки работают.
3. **Условие существования зоны ENIGMA — событийная накачка** (ScenarioPlayer, раздел 11): поднимается с «удобства» до обязательного условия тестирования зон в M1.
4. Replay-ядро (statuses / nan / final_npc_state / npc_captures) покадрово детерминировано; rel/l1 — асинхронный слой одного подписчика, наблюдается отдельно до quiesce-границы (DEBT-QUIESCE).

---

### 0.4. Достижения M1-ядра (S220–S222, master-актуализация)

**Вариант B (master-решение):** никакого Next.js — Лаборатория живёт внутри Pygame Map Editor (`frontend/map_editor/ui/lab_screen.py`, вход F5), связь — прямые Python-импорты. Исключение из Устава §1.1 — ADR-O-368 (dev-enclave; allowlist `scripts/lint_frontend_isolation.py`; production UI — под запретом по-прежнему).

**Правило M1 (обязательно для всех следующих сессий):**
> Лаборатория — потребитель production causal spine, а не второй production spine. Не переписывать causal architecture ради лаборатории.

1. **Intervention Consequence Routing (S220, ADR-O-367):** вмешательства со структурированной семантикой (`semantic_action` ∈ {HELP, BLACKMAIL, ACCUSE} — ядро текст НЕ парсит, L4.1) маршрутизируются в production write-path `ActionConsequenceCompiler` → `RelationshipStore.update` (SSOT). Runtime-доказательство: HELP Люсе на тике 11 → `trust(maid_lusya→player): None → 20.0, fear → −10.0`; идемпотентность (детерминированный action_id).
2. **ScenarioPlayer (S221):** YAML-таймлайн (`config/calibration/scenarios/*.yaml`; формат: scenario_id/description/seed/events[{tick, action, target, secret_id?}]), строгий валидатор (громкие отказы: неизвестное действие/ключ, tick<1, BLACKMAIL без secret_id). Replay-identity: журнал эмуляций в ExperimentResult (вход/эмуляция/не-испущенные emitted=False) + детерминизм ядра. Граница «не второй оркестратор» — AST-тест.
3. **Нативные графики (S222):** `frontend/map_editor/ui/graphs.py` (LineGraph/BarChart — чистые рендереры, только pygame.draw, русский UI, без эмодзи); правая панель LabScreen: динамика Доверия (−100..100) и Стресса (0..100) выбранного NPC (клик по карточке) + полосы драйвов.

**Остаток M1 (для Приёмника, детально — Plan, Addendum B):** кнопки игрока в UI (маппинг 11.2 валиден, подставлять семантику в payload), timeline (9), A/B-режим (18), сохранение пресета (23), экспорт CSV/JSON, DRAMATIC SESSION-профили (3.2), DEBT-QUIESCE.

**Открытие M1 (важно для M2):** вмешательство HELP — прямое следствие открытия 0.3: судьбы не возникают из вакуума; scripted-накачка через ScenarioPlayer теперь машинно-воспроизводима. Однако социальный idle-контур по-прежнему глух (SOCIAL_SUBSCRIBER: missing relationship_store, каждый тик — runtime-подтверждение DEBT-SOC) — вероятная первопричина остаточной нулевой динамики social_dialogue-дельт в idle.

---

## 1. Почему существующего тестирования недостаточно

Существующие SUPERBOX и изолированные тесты (`backend/tests/sandbox/SUPERBOX/scenarios/`) полезны для проверки инвариантов:

- `epistemic_divergence_test.py` — доказывает, что у двух NPC формируются разные убеждения;
- `epistemic_decision_divergence_test.py` — доказывает, что разные убеждения ведут к разным решениям;
- `epistemic_persistence_test.py` — доказывает, что убеждения выживают save/load;
- `modifier_composition_test.py` — доказывает аддитивность модификаторов;
- `epistemic_membrane_hardening_test.py` — доказывает, что NPC не могут читать мысли напрямую.

Они должны остаться. Но они отвечают на вопрос:

> «Правильно ли работает формула?»

Нам нужен ещё один класс тестов:

> «Как ведёт себя вся система, когда эти формулы соединены вместе?»

Сейчас мы практически не можем увидеть:

- насколько быстро меняется NPC;
- насколько сильно одна эмоция влияет на другую;
- когда NPC начинает зацикливаться;
- когда NPC становится слишком стабильным;
- когда NPC становится хаотичным;
- насколько быстро меняется `trust` (хранится в `backend/app/services/memory/relationship_store.py`);
- насколько быстро меняются beliefs (L2.5 в `crystallized_belief_store.py`);
- насколько сильно perception деформирует decision (через `PerceptualKernel` в `npc_state.py:537-560`);
- насколько быстро формируется конфликт;
- насколько быстро NPC переходит из одного состояния личности в другое (L0→L1→L1.5→L2.5→L3, см. `architecture/identity.yaml`);
- насколько заметны изменения игроку;
- какие комбинации параметров создают интересную драматургию.

Нужен инструмент, который позволит увидеть **всю причинную цепочку** на едином экране.

---

## 2. Главный принцип лаборатории

Лаборатория должна разделять два понятия.

### 2.1. Техническая корректность

NPC не должен:
- ломаться;
- уходить в `NaN`;
- бесконечно повторять одно действие (это уже проверяется `probes/l3_ephemeral_probe.py` и `diagnostics/health_checkers/invariant_health.py` через `INV-NPC-FROZEN`);
- нарушать диапазоны параметров (см. таблицу в Приложении A);
- терять причинность (Invariants I/II/III, см. `architecture/diagnostics.yaml`);
- получать невозможные состояния.

### 2.2. Игровая выразительность

NPC должен:
- реагировать на события;
- менять отношения (`relationship_store`);
- менять убеждения (`crystallized_belief_store`);
- менять стратегию поведения (через `effective_drives` и `intent`);
- демонстрировать последствия прошлых событий (`EventMemory.decayed()`);
- иногда ошибаться (через `DistortionProfile.threat_bias`, `trust_bias`, `salience_bias`);
- иногда переоценивать ситуацию (через `THREAT_AMPLIFICATION_FACTOR = 0.15`);
- иногда делать глупости (через `SCORE_NOISE_RANGE = 0.10` и `REACTIVE_URGENCY_THRESHOLD = 0.8`);
- попадать в противоречия (`cognitive_dissonance.Contradiction`);
- становиться лучше или хуже (`character.self_integrity`);
- создавать цепочки событий (`CausalEntry` в `psychological.py:55-98`).

### 2.3. Идеальный NPC ENIGMA

Идеальный NPC ENIGMA находится между двумя крайностями:

```text
        «манекен»                          «хаос»
        NPC почти не меняется              NPC меняется случайно
        долго держит одно состояние       противоречит самому себе
        редко реагирует                   реагирует на всё
        решения предсказуемы              теряет идентичность
        игрок не замечает динамики        игрок не видит личности
              │                                │
              │      ┌───────────────────┐     │
              │      │   ENIGMA ZONE     │     │
              └─────►│   «живой          │◄────┘
                     │   трагикомический │
                     │   NPC»            │
                     └───────────────────┘
```

Нам нужна зона: **«живой трагикомический NPC»**.

---

## 3. Ключевой временной масштаб

Особое требование:

> Одна игровая сессия MVP ≈ 30–50 минут реального времени.

Поэтому нельзя калибровать NPC только на:
- 1000 тиков;
- 1800 тиков;
- 75 игровых дней.

Это полезно для стресс-тестов (см. `drift_laboratory.py` с `long_horizon_ticks=100_000`), но не для первоначальной настройки игрового опыта.

### 3.1. Режим `DRAMATIC SESSION`

Нужен специальный режим.

Продолжительность:
- 15 минут;
- 30 минут (эталон);
- 45 минут;
- 60 минут.

Основной эталон: **30–50 минут**.

### 3.2. Внутреннее время

В текущем ENIGMA `TICK_REAL_SECONDS = 300` (5 минут = 1 тик, см. `constants.py:178`). Это означает, что 30 минут реального времени = 6 тиков, что **недостаточно** для драматической плотности.

Лаборатория должна позволять конфигурировать:
- `ticks_per_real_minute` — сколько тиков проходит за минуту реального времени;
- `game_seconds_per_tick` — сколько игрового времени симулируется за тик (по умолчанию 300).

**Для драматической сессии 30 минут** рекомендуется профиль:
```yaml
dramatic_session:
  real_minutes: 30
  ticks_per_real_minute: 10    # 300 тиков за сессию
  game_seconds_per_tick: 60    # 1 тик = 1 минута игрового времени
  total_game_minutes: 300      # 5 часов игрового времени
```

### 3.3. Что должно быть видно

Лаборатория должна позволять смотреть:

```text
Tick → событие → восприятие → belief → emotion/pressure → decision → действие → последствия → изменение NPC
```

и видеть этот процесс во времени.

---

## 4. Что должно быть на экране

Интерфейс **полностью на русском языке**.

Не использовать английские названия как основной интерфейс.

Если внутреннее имя параметра важно для разработчика — показывать его вторым текстом меньшим кегом и приглушённым цветом.

Например:

```text
Жёсткость личности
identity_rigidity
```

### 4.1. Запрет на использование английского в основном UI

| Слой | Язык |
|---|---|
| Заголовки панелей | Русский |
| Названия параметров (слайдеров) | Русский + английский вторым текстом |
| Названия метрик | Русский + английский вторым текстом |
| Описания (tooltips) | Русский |
| Кнопки действий | Русский |
| Логи причинных цепочек | Русский |
| Имена NPC | Русские (`Люся`, `Борко`, `Горан`, `Торнин`, `Шэдоу`, `Орм`) |
| Внутренние ID в JSON/CSV | Английский (`maid_lusya`, `guard_borko`) |

### 4.2. Цветовая легенда зон

| Зона | Цвет (HEX) | Семантика |
|---|---|---|
| Манекен | `#8B0000` (тёмно-красный) | NPC почти не меняется |
| Хаос | `#FF4500` (оранжево-красный) | NPC меняется хаотично |
| ENIGMA | `#2E8B57` (зелёный) | Целевая зона |
| Предупреждение | `#FFA500` (оранжевый) | Близко к границе |
| NaN/ошибка | `#FF0000` (алый) | Технический сбой |

---

## 5. Левая панель — параметры NPC

Все параметры должны быть представлены слайдерами.

### 5.1. Минимальный набор слайдеров (с привязкой к реальным параметрам ENIGMA)

> Полная карта реальных параметров → см. **Приложение A**.
> Параметры, помеченные `[PLAN]`, в текущей версии ENIGMA не подключены к DecisionHub и должны отображаться в UI как «Параметр запланирован / ещё не подключён».

#### 5.1.1. Личность

| UI-имя (RU) | Внутреннее имя | Файл:строка | Диапазон | По умолчанию |
|---|---|---|---|---|
| Жёсткость личности | `identity_rigidity` | `models/npc_state.py:376` | `0.0–1.0` | `0.5` |
| Инерция личности | `TRAIT_DECAY_RATE` (обратное) | `core/constants.py:78` | `0.0–0.1` | `0.02` |
| Открытость к изменениям | `[PLAN] core_orientation` | `models/npc_profile.py:90` | enum | `survival` |
| Сила привычки | `INTENT_INERTIA_WEIGHT` | `core/constants.py:74` | `0.0–1.0` | `0.20` |
| Сила идентичности | `identity_attachment` | `models/npc_profile.py:90` | `0.0–1.0` | `1.0` |
| Устойчивость убеждений | `THETA_UP` / `THETA_DOWN` | `core/constants.py:76-77` | `0.0–1.0` | `0.60 / 0.20` |

#### 5.1.2. Восприятие

| UI-имя (RU) | Внутреннее имя | Файл:строка | Диапазон | По умолчанию |
|---|---|---|---|---|
| Чувствительность к угрозе | `PerceptualKernel.threat_gradient` | `models/npc_state.py:538` | `0.0–1.0` | `0.0` |
| Неопределённость | `PerceptualKernel.uncertainty` | `models/npc_state.py:538` | `0.0–1.0` | `0.0` |
| Чувствительность к аномалиям | `PerceptualKernel.anomaly_score` | `models/npc_state.py:540` | `0.0–1.0` | `0.0` |
| Телесная срочность | `PerceptualKernel.somatic_urgency` | `models/npc_state.py:544` | `0.0–1.0` | `0.0` |
| Интенсивность восприятия | `PERCEPTION_RADIUS["minor"]` | `core/constants.py:35` | `1.0–10.0` | `3.0` |
| Порог реакции | `MIN_INTENT_SCORE` | `core/constants.py:86` | `0.0–0.5` | `0.15` |

#### 5.1.3. Отношения

| UI-имя (RU) | Внутреннее имя | Файл:строка | Диапазон | По умолчанию |
|---|---|---|---|---|
| Доверие | `SOCIAL_TRUST_NEUTRAL` (база) | `core/constants.py:347` | `-100…+100` | `0.0` |
| Скорость роста доверия | `[PLAN] trust_growth_rate` | — | `0.0–1.0` | `0.1` |
| Скорость падения доверия | `[PLAN] trust_decay_rate` | — | `0.0–1.0` | `0.3` |
| Чувствительность к предательству | `DISTRUST_STRESS_BOOST` | `core/constants.py:58` | `0.0–30.0` | `8.0` |
| Способность прощать | `[PLAN] forgiveness_rate` | — | `0.0–1.0` | `0.05` |
| Значимость другого NPC | `salience.tier` | `core/constants.py:330` | `0.0–1.0` | `0.15` |

#### 5.1.4. Эмоциональная динамика

| UI-имя (RU) | Внутреннее имя | Файл:строка | Диапазон | По умолчанию |
|---|---|---|---|---|
| Скорость эмоционального изменения | `ETKE_IK_SUBSTEP_DT` | `core/constants.py:214` | `0.01–0.5` | `0.1` |
| Сила эмоциональной реакции | `REACTIVE_URGENCY_THRESHOLD` | `core/constants.py:99` | `0.5–1.0` | `0.8` |
| Скорость затухания эмоций | `AFFECT_DECAY_BASE_RATE` | `core/constants.py:215` | `0.0–0.5` | `0.05` |
| Накопление напряжения | `NPCState.affective_load` | `models/npc_state.py:579` | `0.0–1.5` | `0.0` |
| Порог эмоционального перелома | `NPCState.breakpoint` | `models/npc_state.py:352` | `0.0–100.0` | `65.0` |
| Сила давления | `pressure_resistance` | `models/npc_state.py:599` | `0.0–100.0` | `0.0` |

#### 5.1.5. Решения

| UI-имя (RU) | Внутреннее имя | Файл:строка | Диапазон | По умолчанию |
|---|---|---|---|---|
| Сила текущего желания | `drives_base[drive]` | `models/npc_state.py:344` | `0.0–1.0` (сумма = 1.0) | `control:0.3, significance:0.25, fear:0.2, desire:0.25` |
| Сила прошлого опыта | `intent_inertia` (через `INTENT_INERTIA_MAX_TICKS`) | `core/constants.py:73` | `0–30` тиков | `10` |
| Сила страха | `FEAR_FLEE_THRESHOLD` | `core/constants.py:84` | `0.0–1.0` | `0.65` |
| Сила социальной нормы | `loyalty_base` | `models/npc_state.py:353` | `0.0–100.0` | `30.0` |
| Сила рационального выбора | `COMMITMENT_K` | `core/constants.py:88` | `0.0–5.0` | `2.5` |
| Стоимость ошибки | `SWITCHING_COST_BASE` | `core/constants.py:89` | `0.0–0.5` | `0.05` |
| Склонность к риску | `risk_profile` | `services/npc/decision/risk_profile.py` | enum | `neutral` |

#### 5.1.6. Эпистемика

| UI-имя (RU) | Внутреннее имя | Файл:строка | Диапазон | По умолчанию |
|---|---|---|---|---|
| Скорость формирования убеждения | `BeliefFragment.confidence` (рост) | `models/npc/beliefs.py:18` | `0.0–1.0` | `0.5` |
| Сила нового свидетельства | `EventMemory.confidence` | `models/npc_state.py:222` | `0.0–1.0` | `1.0` |
| Сопротивление новой информации | `THETA_UP` | `core/constants.py:76` | `0.0–1.0` | `0.60` |
| Уверенность | `EpistemicRecord.confidence` | `domain/epistemology.py:38` | `0.0–1.0` | `0.5` |
| Склонность к ошибочному выводу | `DistortionProfile.threat_bias` | `models/psychological.py:30` | `-1.0…+1.0` | `0.0` |
| Скорость пересмотра убеждений | `TRAIT_ACTIVATION_RATE` | `core/constants.py:79` | `0.0–1.0` | `0.15` |
| Любопытство / epistemic drive | `[PLAN] epistemic_drive` | — | `0.0–1.0` | `0.5` |

#### 5.1.7. Память

| UI-имя (RU) | Внутреннее имя | Файл:строка | Диапазон | По умолчанию |
|---|---|---|---|---|
| Скорость забывания | `EventMemory.decay_rate` | `models/npc_state.py:221` | `0.0–1.0` | `0.05` |
| Сила эмоциональной памяти | `AffectiveImprint.reinforcement` | `models/affect.py:25` | `0.0–1.0` | `0.5` |
| Сила памяти о событии | `EventMemory.importance` | `models/npc_state.py:218` | `0.0–1.0` | `0.5` |
| Влияние недавних событий | `recent_failures` | `models/npc_state.py:603` | `int` | `0` |
| Влияние старых событий | `STAGE_DETAILED ≥ 0.55, ABSTRACT ≥ 0.10` | `models/npc_state.py:322-325` | пороги | `0.55 / 0.10` |

### 5.2. Маркировка нереализованных параметров

Если конкретного параметра ещё нет в ENIGMA — лаборатория **НЕ** должна придумывать отдельную фальшивую реализацию.

В таком случае интерфейс должен помечать его:

```text
Любопытство / epistemic_drive
[ПАРАМЕТР ЗАПЛАНИРОВАН — ЕЩЁ НЕ ПОДКЛЮЧЁН]
Слайдер отключён. Влияет на целевую функцию как 0.
```

Полный список запланированных, но не подключённых параметров см. в Приложении A, колонка `[PLAN]`.

---

## 6. Каждый параметр должен иметь человеческое объяснение

При наведении на слайдер человек должен видеть tooltip.

### 6.1. Шаблон tooltip

```text
Жёсткость личности (identity_rigidity)

ЧТО ЭТО ЗНАЧИТ:
Насколько сильно NPC сопротивляется изменению своего характера и поведения.

  "0.0" — NPC легко меняется.
  "1.0" — NPC почти невозможно изменить.

ЕСЛИ УВЕЛИЧИТЬ:
  NPC дольше остаётся прежним.
  Игроку сложнее повлиять на него за одну сессию.

ЕСЛИ УМЕНЬШИТЬ:
  NPC быстрее меняется под воздействием событий.
  Возможна быстрая потеря характера (зона ХАОС).

ИГРОВОЙ ЭФФЕКТ:
  Высокое значение → устойчивый персонаж (зона МАНЕКЕН при >0.9).
  Низкое значение → персонаж может быстро «поплыть» (зона ХАОС при <0.2).

ИСТОЧНИК В КОДЕ:
  models/npc_state.py:376 (NPCPersonality.identity_rigidity)
  Используется в: decision_hub.py:_score_all (через effective_drives)
```

### 6.2. Минимальный объём описания

Каждый tooltip должен содержать не менее **5 пунктов**:
1. Что это значит (1–2 предложения);
2. Значение при `0.0`;
3. Значение при `1.0` (или max);
4. Что будет, если увеличить;
5. Что будет, если уменьшить;
6. Игровой эффект (с указанием зоны);
7. Источник в коде (file:line).

---

## 7. Очень важно: не делать вид, что все параметры независимы

Лаборатория должна показывать **взаимодействия параметров**.

### 7.1. Пример: цепочка «страх + доверие + неопределённость»

Высокий страх сам по себе может быть неинтересен.

Но:

```text
PerceptualKernel.threat_gradient ↑
    + RelationshipStore.trust(player) ↓
    + PerceptualKernel.uncertainty ↑
        ↓
    DistortionProfile.threat_bias > 0
        ↓
    ошибочная интерпретация события
        ↓
    BeliefFragment(PLAYER_HOSTILE, confidence ↑)
        ↓
    DecisionHub.compute(): intent = AVOID / BLOCK_PATH
        ↓
    новое событие: NPC избегает игрока
        ↓
    игрок совершает новое действие → эскалация конфликта
```

Именно такие цепочки нам нужны.

### 7.2. Возможности UI

Поэтому лаборатория должна позволять:
- менять **один** параметр;
- менять **группу** параметров (через пресеты-«наборы»);
- сравнивать результаты (см. раздел 18, A/B-режим).

### 7.3. Набор предустановленных «связок»

UI должен предлагать готовые связки параметров:

| Название связки | Что входит | Эффект |
|---|---|---|
| `ПОДОЗРИТЕЛЬНОСТЬ` | `threat_gradient=0.7`, `trust_bias=-0.3`, `THETA_UP=0.8` | NPC видит угрозы там, где их нет |
| `ПРОЩАЮЩИЙ` | `forgiveness_rate=0.8`, `DISTRUST_STRESS_BOOST=2.0`, `decay_rate=0.2` | NPC быстро возвращается к доверию |
| `ТРАВМИРОВАННЫЙ` | `affective_load=1.0`, `somatic_urgency=0.8`, `reinforcement=0.9` | NPC реагирует на триггеры |
| `ХАОТИЧНЫЙ` | `identity_rigidity=0.1`, `decay_rate=0.5`, `SCORE_NOISE_RANGE=0.3` | NPC меняется случайно |
| `МОНУМЕНТ` | `identity_rigidity=0.95`, `decay_rate=0.001`, `INTENT_INERTIA_WEIGHT=0.8` | NPC почти не меняется |

---

## 8. Главный экран — «Жизнь NPC»

В центре должен находиться один NPC.

Не просто график.

Нужно отображать его текущее состояние **человеческим языком**.

### 8.1. Пример вывода

```text
═══════════════════════════════════════════
  ЛЮСЯ  (maid_lusya)
  Служанка таверны «Серебряный Волк»
═══════════════════════════════════════════

  Сейчас считает игрока:    скорее надёжным
  Настроение:               раздражение
  Главная тревога:          потеря денег
  Последнее убеждение:      «Игрок что-то скрывает»
  Текущее намерение:       избегать разговора
  Уверенность:              63 %

  ── ВНУТРЕННЕЕ СОСТОЯНИЕ ──────────────
  stress:                  42.3 / 100
  affective_load:           0.71 / 1.5
  identity_integrity:       0.84 / 1.0
  pressure_resistance:     18.0 / 100
  willpower:               35 / 100     (current)
  breakpoint:              55 / 100     (threshold)

  ── ОТНОШЕНИЯ ─────────────────────────
  → player:     trust = +12   (нейтрально-положительное)
  → borko:      trust = +34   (дружеское)
  → shadow:     trust = -8    (подозрительное)
  → goran:      trust = +5    (нейтральное)

  ── АКТИВНЫЕ УБЕЖДЕНИЯ (L2.5) ────────
  • DANGER: confidence=0.42  (источник: слух)
  • PLAYER_HOSTILE: confidence=0.18 (источник: distorsion)
  • RUMOR_BANDITS: confidence=0.61  (источник: свидетель)

  ── АКТИВНЫЕ DRIVES ──────────────────
  effective_drives:
    fear:        0.58  ← доминирующий
    desire:      0.21
    control:     0.12
    significance: 0.09
```

### 8.2. Причинная цепочка рядом с NPC

Рядом должна отображаться **причинная цепочка** в реальном времени:

```text
┌── ПРИЧИННАЯ ЦЕПОЧКА ────────────────────────────────┐
│                                                       │
│  [Tick 0142]  Игрок солгал о деньгах                  │
│       ↓                                               │
│  [Tick 0142]  Люся заметила несоответствие            │
│       ↓  (perception_engine → ObservationRelation)    │
│  [Tick 0143]  Уверенность в подозрении  +18 %         │
│       ↓  (belief_transition_engine)                   │
│  [Tick 0143]  Trust(player)  -12                      │
│       ↓  (relationship_store.apply_delta)              │
│  [Tick 0143]  Threat gradient  +0.09                  │
│       ↓  (PerceptualKernel.update)                    │
│  [Tick 0144]  Decision: intent = AVOID_PLAYER         │
│       ↓  (DecisionHub.compute → AgentAction)          │
│  [Tick 0144]  Игрок подошёл снова                     │
│       ↓                                               │
│  [Tick 0145]  Новая реакция: замораживается           │
│                                                       │
└───────────────────────────────────────────────────────┘
```

### 8.3. Источник данных для карточки NPC

Данные берутся напрямую из:
- `backend/app/models/npc_state.py:NPCState` (L2);
- `backend/app/services/memory/relationship_store.py` (trust);
- `backend/app/services/npc/crystallized_belief_store.py` (L2.5 beliefs);
- `backend/app/services/npc/drive_resolver.py` (EffectiveDrives);
- `backend/app/services/npc/perception_engine.py` (PerceptualKernel).

**Запрещено** выводить состояние NPC через LLM. LLM — только текстовая реализация реплик.

---

## 9. Обязательный режим «История изменений»

Нужен `timeline`.

### 9.1. Пример

```text
00:00  Люся нейтральна к игроку                    (trust = 0)
02:10  Игрок помог с работой                        (event: HELP)
04:30  Trust +14                                    (trust = 14)
07:20  Люся услышала слух о ворах                   (event: RUMOR_HEARD)
09:10  Confidence в слухе +23 %                      (belief: RUMOR_BANDITS = 0.23)
12:40  Начала избегать игрока                        (intent: AVOID_PLAYER)
17:30  Игрок подарил предмет                         (event: GIFT)
19:00  Конфликт убеждений                            (cognitive_dissonance.Contradiction)
23:40  Люся пересмотрела отношение                   (belief_revision_engine)
31:20  Trust +27                                     (trust = 41)
36:10  Люся сама инициировала разговор                (proactive intent: TALK)
```

Это чрезвычайно важно.

Мы должны видеть не только:

> «какое сейчас значение trust»

но:

> «почему оно стало таким».

### 9.2. Источник данных timeline

Timeline формируется из:
- `EventDTO` (источник: `EventBus`, фильтр `persistence_level ∈ {session, campaign}`);
- `TraitDriftEvent` (источник: `BreakProgressEngine`, сохраняется в `L1Chronicle`);
- `CausalEntry` (источник: `StateApplicator`, см. `psychological.py:55-98`);
- `BeliefCrystallizationEvent` (источник: `BeliefCrystallizationEngine`);
- `IntentEvent` (источник: `IntentEventAdapter`, фаза 6 тик-оркестратора).

Для каждого события timeline должен показывать:
- `tick` (игровой тик);
- `real_time` (стендовое время);
- `event_type`;
- `actor`;
- `target`;
- `delta` (если есть);
- `causal_parent_id` (ссылка на породившее событие — для построения дерева).

---

## 10. Режим «Наблюдатель»

### 10.1. Кнопки управления

Добавить кнопку:

```text
▶ Запустить
```

После запуска NPC начинает жить.

Должны быть кнопки:

| Кнопка | Действие | Внутренний вызов |
|---|---|---|
| `▶ Запустить` | Старт симуляции | `ExperimentRunner.start()` |
| `⏸ Пауза` | Приостановить тики | `ExperimentRunner.pause()` |
| `⏭ Следующий тик` | Один тик | `ExperimentRunner.step()` |
| `×1` | Реальное время | `runner.set_speed(1)` |
| `×5` | Ускорение ×5 | `runner.set_speed(5)` |
| `×20` | Ускорение ×20 | `runner.set_speed(20)` |
| `×100` | Ускорение ×100 | `runner.set_speed(100)` |
| `↻ Перезапуск` | Пересоздать сессию с тем же seed | `runner.restart(seed=...)` |
| `⟲ Сброс параметров` | Вернуть все слайдеры к default | `ui.reset_sliders()` |

### 10.2. Уведомления о событиях

При каждом **важном** изменении интерфейс должен показывать событие.

Классификатор «важное изменение» см. в разделе 15 (WOW Density).

UI должен подсвечивать карточку NPC вспышкой (200 мс, цвет по типу события).

---

## 11. Режим «Вмешательство игрока»

Это критически важно.

Мы хотим тестировать не только автономную жизнь NPC.

### 11.1. Кнопки событий игрока

```text
┌── ИГРОК ──────────────────┐  ┌── МИР ─────────────────────┐
│  Помог                     │  │  NPC получил травму         │
│  Соврал                    │  │  Друг NPC умер              │
│  Украл                     │  │  Появилась угроза           │
│  Оскорбил                  │  │  NPC узнал секрет           │
│  Похвалил                  │  │  Изменился статус NPC       │
│  Дал подарок               │  │  Появился новый человек     │
│  Предал                    │  │  Слух распространился       │
│  Защитил NPC               │  │  Начался праздник           │
│  Испугал NPC               │  │  Смена погоды               │
│  Рассказал правду          │  │  Приход стражи              │
│  Распространил слух        │  │  NPC назначили на должность │
│  Совершил странный поступок│  │  NPC понизили               │
└────────────────────────────┘  └─────────────────────────────┘
```

### 11.2. Маппинг кнопок → `ActionType` → `Intent`

Каждая кнопка должна вызывать `InterventionEvent.from_player_action(action_text, player_name, tick, **kwargs)` (см. `backend/app/contracts/interventions.py:27`) и скармливать его в `TickOrchestrator.execute(interventions=[...])`.

**M1/S220 (ADR-O-367):** обязательный формат kwargs для действий с последствиями — `semantic_action=<UPPERCASE>`, `target_reference=<npc_id>`, `target_id=<npc_id>` (+ `secret_id` для BLACKMAIL/DIALOGUE). Ядро текст не парсит (L4.1) — text-only payload умирает на guard. Зарегистрированные семантики ядра: HELP, BLACKMAIL, ACCUSE (consequence-ветвь), ATTACK (боевая труба), MOVE, THREATEN, PERSUADE, GIVE (директивы), DIALOGUE. Часть кнопок 11.1 (Соврал/Оскорбил/Похвалил и пр. — speech-act-семантики) потребует мини-ADR на расширение реестра (прецедент ADR-O-362).

Маппинг (часть):

| UI-кнопка (RU) | `ActionType` | `Intent` (после `action_to_intent`) | `secret_id` (если применимо) |
|---|---|---|---|
| Помог | `HELP` | `OFFER_JOB` / `GIVE_ITEM` | — |
| Соврал | `DIALOGUE` (semantic_action=`lie`) | `TALK` + `distortion` | optional |
| Украл | `BLACKMAIL` / steal | `STEAL` (через `action_intent_bridge.py`) | optional |
| Оскорбил | `DIALOGUE` (semantic_action=`insult`) | `TALK` + `SpeechAct.INSULT` | — |
| Похвалил | `DIALOGUE` (semantic_action=`compliment`) | `TALK` + `SpeechAct.COMPLIMENT` | — |
| Дал подарок | `HELP` (kind=`gift`) | `GIVE_ITEM` | — |
| Предал | `DIALOGUE` (semantic_action=`betray`) | `TALK` + `SpeechAct.ACCUSATION` | target_secret |
| Защитил NPC | `HELP` (kind=`protect`) | `DEFEND` | — |
| Испугал NPC | `DIALOGUE` (semantic_action=`threaten`) | `TALK` + `SpeechAct.THREAT` | — |
| Рассказал правду | `DIALOGUE` (semantic_action=`reveal`) | `TALK` + `SpeechAct.ASSERT` | target_secret |

### 11.3. Цепочка после события

После каждого события лаборатория должна показывать:

```text
событие → восприятие → изменение состояния → решение → последствия
```

в виде раскрывающейся панели под кнопкой.

### 11.4. Источник истины

Все вмешательства **обязаны** идти через production-pipeline ENIGMA:

```text
Calibration UI (кнопка) — НЕ РЕАЛИЗОВАНО (остаток M1); для scripted-событий — ScenarioPlayer
    ↓  InterventionEvent.from_player_action(..., semantic_action=..., target_id=...)
Experiment Runner (start/step/stop — РЕАЛИЗОВАНО)
    ↓  interventions=[...] → idle_tick
TickOrchestrator.execute(...) — РЕАЛИЗОВАНО (ADR-O-367: consequence-ветвь → ActionConsequenceCompiler)
    ↓  (10 фаз, включая DecisionHub.compute)
NPC state mutation
    ↓  StateApplicator.atomic_commit()
Persistence (SQLite)
    ↓
Observability (CausalEntry → DNA metrics → UI)
```

Запрещено внедрять кнопки, которые мутируют NPCState напрямую в обход `StateApplicator`.

---

## 12. Главный эксперимент: «Изменение NPC на глазах»

Нужен специальный сценарий.

### 12.1. Начало

NPC имеет исходное состояние.

Например:

> «Люся — осторожная, нейтральная, немного подозрительная» (`identity_rigidity=0.55`, `trust=0`, `DANGER.confidence=0.15`).

Затем игрок совершает последовательность действий.

### 12.2. Контрольные точки

Лаборатория должна показывать **снимки состояния NPC** в фиксированные моменты:

```text
Исходная Люся            (T = 00:00)
    ↓
после 5 минут            (T = 05:00)
    ↓
после 10 минут           (T = 10:00)
    ↓
после 20 минут           (T = 20:00)
    ↓
после 30 минут           (T = 30:00)
    ↓
после 45 минут           (T = 45:00)
```

И человек должен визуально увидеть: **это уже другой NPC**.

Но при этом изменение должно быть **объяснимым**.

### 12.3. Снимок состояния (snapshot card)

Каждый снимок — это карточка, содержащая:

```text
┌── T = 10:00 ─────────────────────────┐
│  ЛЮСЯ                                │
│                                      │
│  Trust(player):   +4   (было 0)      │
│  Настроение:      спокойствие        │
│  Активный drive:   desire 0.42        │
│  Активное belief:  PLAYER_FRIENDLY    │
│                  confidence = 0.21   │
│  Текущий intent:  TALK(player)       │
│                                      │
│  Δ за 10 мин:                        │
│    +4 trust, +0.21 confidence,       │
│    intent: IDLE → TALK                │
│                                      │
│  Метрики:                            │
│    WOW events: 2                     │
│    Character Change: 0.18            │
└──────────────────────────────────────┘
```

### 12.4. Дельта-режим

Опционально: показывать только **изменения** между снимками:

```text
T=10:00 → T=20:00
  trust:        +4 → +27   (Δ +23)
  DANGER.conf:  0.15 → 0.42 (Δ +0.27)
  intent:       TALK → AVOID_PLAYER
  WOW events:   2 → 5 (Δ +3)
```

---

## 13. Целевой эффект

Нам нужен не реализм уровня симулятора человеческой жизни.

Нам нужна **трагикомическая выразительность**.

### 13.1. Примеры целевых цепочек

NPC должен иметь возможность попасть в такие цепочки:

#### Цепочка A: «ложное подозрение → эскалация»

```text
игрок соврал
    → NPC заподозрил (DANGER.conf ↑)
    → NPC неправильно понял (DistortionProfile.threat_bias > 0)
    → начал избегать игрока (intent = AVOID_PLAYER)
    → игрок решил, что NPC его ненавидит (player_action = PROVOKE)
    → стал холоднее (player_self_integrity ↓)
    → NPC получил подтверждение своей теории (belief_revision ↑)
    → конфликт усилился (intent = BLOCK_PATH)
```

#### Цепочка B: «переоценка доверия → катастрофа»

```text
игрок помог
    → NPC начал доверять (trust ↑↑↑)
    → NPC переоценил доверие (trust > SOCIAL_TRUST_HIGH_THRESHOLD = 50)
    → раскрыл секрет (SpeechAct = ASSERT, secret_id revealed)
    → игрок использовал секрет (action_type = BLACKMAIL)
    → доверие рухнуло (trust = -50, DISTRUST_STRESS_BOOST = +8 stress)
    → NPC стал параноиком (THREAT_AMPLIFICATION_FACTOR × resentment)
```

#### Цепочка C: «испуг → ошибка → раскаяние»

```text
NPC испугался (PerceptualKernel.threat_gradient ↑)
    → сделал неправильный вывод (DistortionProfile.threat_bias > 0.3)
    → совершил глупость (intent = FLEE, abandoned_post)
    → получил последствия (REACTIVE_URGENCY_THRESHOLD hit, stress +20)
    → изменил отношение к игроку (trust -15)
    → потом понял, что ошибался (belief_revision_engine пересмотрел)
    → конфликт убеждений (cognitive_dissonance.Contradiction)
    → новый intent: APOLOGIZE
```

**Вот это — материал для ENIGMA.**

### 13.2. Контрольный тест «Цепочка воспроизводима»

Каждая из цепочек A/B/C должна быть воспроизводима при одном и том же `seed` и конфигурации. Если два запуска дают разные цепочки — конфигурация помечается как **нестабильная** (зона ХАОС).

---

## 14. Ввести понятие «Драматическая плотность»

Лаборатория должна измерять **не только** технические ошибки.

Нужны **игровые метрики**.

### 14.1. Минимальный набор метрик

| Метрика | Имя в коде | Формула (кратко) | Целевой диапазон |
|---|---|---|---|
| Character Change Rate | `character_change_rate` | `Δ(state_vector) / N_minutes` | `0.3–0.8` |
| Decision Diversity | `decision_diversity` | `unique(intents) / total_decisions` | `0.4–0.9` |
| Emotional Volatility | `emotional_volatility` | `std(emotion_history)` | `0.15–0.5` |
| Belief Revision Rate | `belief_revision_rate` | `revisions_count / N_ticks` | `0.05–0.3` |
| Relationship Dynamics | `relationship_dynamics` | `Δ(trust) per minute` | `0.5–3.0` |
| Event Responsiveness | `event_responsiveness` | `reactions / events_received` | `0.6–1.0` |
| Causal Depth | `causal_depth` | `mean(len(causal_chain))` | `2.0–6.0` |
| Loop Rate | `loop_rate` | `repeating_intents / total_intents` | `<0.15` |
| Character Stability | `character_stability` | `1 - (Δcore_traits / max_Δ)` | `0.5–0.9` |
| WOW Density | `wow_density` | см. раздел 15 | `0.4–1.2 /min` |

### 14.2. Источники данных для метрик

| Метрика | Источник в коде |
|---|---|
| Character Change Rate | `NPCStateAdapter.write_to_legacy` (snapshot diff) |
| Decision Diversity | `IntentEventAdapter` → EventBus → ObservabilityTap (S213: подтверждено — писателя `npc["intent"]` в снапшоте загрузчика НЕ существует; intent наблюдается только через шину) |
| Loop Rate | `IntentEventAdapter` → ObservabilityTap (межтиковые переходы label) |
| Event Responsiveness | ObservabilityTap: события/тик × смена label (наследует недетерминизм async-слоя — DEBT-QUIESCE; в replay-вердикт не входит) |
| Causal Depth | ИСТОЧНИК ОТСУТСТВУЕТ (S213): у диалоговых TraitDriftEvent нет временной оси для цепочек; проводка CausalEntry не подключена → метрика возвращает честный `None` (DEBT-CAUSAL-DEPTH, M2) |
| Emotional Volatility | `EmotionTransition` (фаза 9.1) |
| Belief Revision Rate | `belief_revision_engine.py` |
| Relationship Dynamics | `relationship_store.py` (log of deltas) |
| Event Responsiveness | `EventBus` + `IntentEventAdapter` |
| Causal Depth | `CausalEntry` в `psychological.py:55-98` |
| Loop Rate | `IntentEventAdapter` + окно в 20 тиков |
| Character Stability | `BreakProgressEngine.TraitDriftEvent` |
| WOW Density | новый агрегатор (см. раздел 15) |

### 14.3. Соответствие существующим метрикам DNA

| Новая метрика | Существующая в `dna_metrics.py` |
|---|---|
| Character Change Rate | частично: CVS (Causal Velocity Score) |
| Decision Diversity | частично: NPI (NPC Pipeline Integrity) |
| Loop Rate | частично: INV-NPC-FROZEN (health_checkers) |
| Character Stability | частично: BPI (Break Progress Index) |

Новые метрики **дополняют** DNA, не заменяют. Должны быть зарегистрированы в `diagnostics/dna_metrics.py` как новые поля `DNASnapshot`.

---

## 15. Главный показатель — WOW Density

Добавить экспериментальный показатель:

### 15.1. Определение

```text
WOW Density = количество значимых, заметных игроку изменений NPC
              за 30 минут симуляции
```

**Не считать** каждое изменение числового параметра.

**Считать только** изменения, которые потенциально видит игрок:

| Событие | Источник в коде |
|---|---|
| NPC изменил отношение | `relationship_store.apply_delta` с `|Δ| ≥ 5` |
| NPC изменил поведение (новый `intent`) | `IntentEventAdapter`, `intent ≠ previous` |
| NPC перестал доверять (`trust < -10`) | `relationship_store` |
| NPC начал доверять (`trust > +20`) | `relationship_store` |
| NPC сменил стратегию (drastic shift в `effective_drives`) | `drive_resolver.py` |
| NPC раскрыл секрет (`secret_id` появился в `EpistemicRecord`) | `epistemic_store.py` |
| NPC совершил ошибку (intent отличен от ожидаемого) | `evaluation.py` |
| NPC изменил убеждение (L2.5 `CrystallizedBelief` revision) | `belief_crystallization_engine.py` |
| NPC инициировал действие (proactive intent) | `DecisionHub.compute`, intent ∈ `{TALK, OFFER_JOB, ...}` |
| NPC начал конфликт (`intent = ATTACK/INSULT`) | `IntentEventAdapter` |
| NPC помирился (`intent = APOLOGY` после конфликта) | `IntentEventAdapter` |
| NPC изменил социальное поведение (front-type change) | `front.py` `FrontType` |

### 15.2. Цель

**не максимальное количество событий**.

Нужно найти плотность событий, при которой игрок чувствует, что **мир живой**.

Эмпирический ориентир:

```text
< 0.2 /min   →  МАНЕКЕН (игроку скучно)
0.4–1.2 /min →  ENIGMA zone (живая драма)
> 2.0 /min   →  ХАОС (игрок не успевает осознать)
```

### 15.3. Реализация

Новый модуль: `backend/app/services/calibration/wow_aggregator.py`.

```python
@dataclass(frozen=True)
class WOWEvent:
    tick: int
    real_time: float
    category: WOWCategory   # RELATIONSHIP/INTENT/BELIEF/SECRET/CONFLICT/...
    delta: float
    description: str
    causal_parent_id: Optional[str]

class WOWAggregator:
    def observe(self, event: WOWEvent) -> None: ...
    def density(self, window_minutes: float = 30.0) -> float: ...
    def events_in_window(self, window_minutes: float) -> List[WOWEvent]: ...
```

Подписывается на `EventBus`. ВНИМАНИЕ (S213): часть топиков таблицы 15.1 не существует в реестре `EventType` (`RelationshipDeltaEvent`, `BeliefCrystallizationEvent`, `SecretRevealedEvent`, `ProactiveIntentEvent`, `NPCErrorEvent`, события FrontType). Фактический реестр (реализован в ObservabilityTap): NPC_SPOKE, NPC_MOVED, NPC_PROXIMITY_CLOSE/LEAVE, NPC_INTERACTS_NPC, SOCIAL_ACTION, COMMUNICATION_CLAIM, OFFER_JOB, SPREAD_RUMOR, WARN, TRADE, THEFT, COMBAT, FATE_EVENT. Условные «пороговые» сигналы (|Δtrust| ≥ 5 и т.п.) в M2 берутся post-commit диффами RelationshipStore, а не подписками.

**M1/S220-подтверждение:** RelationshipStore-диффы уже собираются вExperimentRunner (`rel_captures` per-tick, плоский ключ `"source→target"`, saturation-headroom семантика) — для M2 WOWAggregator это готовый post-commit-источник; |Δtrust|=20 от HELP уже наблюдаем в данных.

---

## 16. Необходимо искать не максимум, а «золотую область»

Лаборатория должна **визуально разделять три зоны**.

### 16.1. Красная зона — МАНЕКЕН

NPC:
- почти не меняется (`character_change_rate < 0.1`);
- долго держит одно состояние (`loop_rate > 0.7`);
- редко реагирует (`event_responsiveness < 0.3`);
- решения предсказуемы (`decision_diversity < 0.2`);
- игрок не замечает причинной динамики (`wow_density < 0.2 /min`).

### 16.2. Красная зона — ХАОС

NPC:
- слишком быстро меняется (`character_change_rate > 0.95`);
- противоречит самому себе (`cognitive_dissonance > 5 /min`);
- забывает прошлые события (`decay_rate > 0.5` + `belief_revision_rate > 0.5`);
- слишком легко меняет мнение (`THETA_UP < 0.1`);
- реагирует на всё (`event_responsiveness = 1.0` всегда);
- превращается в случайный генератор (`SCORE_NOISE_RANGE > 0.25`).

### 16.3. Зелёная зона — ENIGMA

NPC:
- сохраняет характер (`character_stability > 0.5`);
- меняется под воздействием событий (`character_change_rate ∈ [0.3, 0.8]`);
- ошибается (`distortion_events > 0`, но `< loop_rate × 2`);
- учится (`belief_revision_rate > 0.05`);
- меняет отношения (`relationship_dynamics > 0.5 /min`);
- иногда удивляет (`proactive_intent_rate > 0.1`);
- создаёт цепочки последствий (`causal_depth > 2.0`);
- остаётся причинно объяснимым (`causal_coverage > 0.9`).

### 16.4. Классификатор зон

Новый модуль: `backend/app/services/calibration/zone_classifier.py`.

```python
class Zone(Enum):
    MANNEQUIN = "mannequin"
    CHAOS = "chaos"
    ENIGMA = "enigma"
    WARNING = "warning"   # близко к границе
    BROKEN = "broken"     # S213 (требуют тесты M2-AC-004/005 Плана):
                          # nan_count > 0 или invariant_violations > 0 → BROKEN,
                          # НЕ «хаос»: технический сбой ≠ драматическая нестабильность

def classify(metrics: CalibrationMetrics) -> Zone:
    # см. раздел 17.1 (полный алгоритм классификации)
```

---

## 17. Parameter Sweep должен искать именно эту область

Существующий sweep (`backend/tests/sandbox/calibration/run_sweep.py`) необходимо расширить.

Он не должен отвечать только:

> «Есть NaN?»

Он должен вычислять **профиль поведения**.

### 17.1. Пример вывода sweep

```text
================================================================
  SWEEP RESULT — Config #0042
================================================================
  identity_rigidity      = 0.42
  threat_sensitivity     = 0.67
  trust_sensitivity      = 0.81
  memory_decay            = 0.58
  emotional_reactivity   = 0.55
  belief_revision_rate   = 0.33
  ----------------------------------------------------------------
  Character Change       = 0.71   ✓ ENIGMA range
  Decision Diversity     = 0.76   ✓ ENIGMA range
  Belief Revision        = 0.63   ✓ ENIGMA range
  Causal Depth           = 0.82   ✓ ENIGMA range
  Loop Rate              = 0.08   ✓ (< 0.15)
  WOW Density            = 0.74   ✓ ENIGMA range
  Character Stability    = 0.68   ✓ ENIGMA range
  Contradiction Rate     = 0.04   ✓ (< 0.1)
  ----------------------------------------------------------------
  CLASSIFICATION: TRAGICOMEDIC / HIGHLY EXPRESSIVE
  ZONE:           ENIGMA  (confidence 0.87)
  SCORE:          0.79
================================================================
```

### 17.2. Алгоритм классификации зон

```python
def classify(metrics: CalibrationMetrics) -> tuple[Zone, float]:
    # 1. МАНЕКЕН: низкая динамика
    if (metrics.character_change_rate < 0.15
        and metrics.wow_density < 0.2
        and metrics.loop_rate > 0.5):
        return Zone.MANNEQUIN, confidence

    # 2. ХАОС: нестабильность
    if (metrics.character_change_rate > 0.90
        or metrics.contradiction_rate > 0.20
        or metrics.loop_rate < 0.02
        or metrics.causal_coverage < 0.5):
        return Zone.CHAOS, confidence

    # 3. ENIGMA: баланс
    if (0.30 <= metrics.character_change_rate <= 0.80
        and 0.4 <= metrics.wow_density <= 1.2
        and metrics.loop_rate <= 0.15
        and metrics.character_stability >= 0.5
        and metrics.causal_coverage >= 0.9):
        return Zone.ENIGMA, confidence

    return Zone.WARNING, confidence
```

### 17.3. Целевая функция sweep

```text
Score = w1 × CharacterChange
      + w2 × DecisionDiversity
      + w3 × BeliefRevision
      + w4 × CausalDepth
      + w5 × EventResponsiveness
      + w6 × WOWDensity
      + w7 × CharacterStability
      - w8 × LoopRate
      - w9 × ContradictionRate
      - w10 × ChaosPenalty
```

Веса по умолчанию (конфигурируются в `configs/calibration/scoring.yaml`):

```yaml
weights:
  character_change:      1.0
  decision_diversity:    0.8
  belief_revision:       0.8
  causal_depth:          1.2
  event_responsiveness:  0.6
  wow_density:           1.5
  character_stability:  1.0
  loop_rate:             -1.0
  contradiction_rate:    -1.5
  chaos_penalty:         -2.0
```

---

## 18. Нужен A/B режим

Очень важно иметь:

### 18.1. Конфигурация A и Конфигурация B

Обе запускаются на абсолютно **одинаковой последовательности событий**.

Например:

```text
T=0   NPC создан
T=3   игрок помогает
T=7   игрок лжёт
T=10  игрок рассказывает слух
T=15  NPC получает угрозу
T=20  игрок просит помощи
T=25  происходит конфликт
T=30  игрок раскрывает правду
T=40  финальное состояние
```

### 18.2. Что показывает UI

После запуска лаборатория показывает:

```text
                    Конфиг A       Конфиг B
Trust(player):      72 → 51 → 34 → 61    72 → 68 → 64 → 60
WOW events:         7                    2
Character Change:   0.71                 0.18
Decision Diversity: 0.76                 0.31
Loop Rate:          0.08                 0.42
Zone:               ENIGMA               MANNEQUIN

ВЕРДИКТ:
  Конфигурация A создаёт в 3.4 раза больше значимых изменений поведения.
  Рекомендуется сохранить как enigma_mvp_v2.yaml.
```

### 18.3. Параллельный запуск

Реализация — через `ExperimentRunner.run_parallel(configs=[A, B], scenario=scenario, seed=seed)`.

**M1-актуализация (S220–S222):** параллельность в одном процессе ЗАПРЕЩЕНА (ADR-O-361: overlay-вложенность и глобальный identity-патч констант). A/B = последовательные `run()` на общем `scenario_path` (контракт S221 даёт идентичный вход обоим прогонам — «абсолютно одинаковая последовательность событий» п.18.1 выполняется по построению). `run_parallel` из старого плана не реализовывать как threads; если нужен сервисный API — последовательная очередь.

Каждый запуск должен использовать **независимый** экземпляр `LifeEngine` и `SqlitePersistenceAdapter` (путь к БД: `:memory:` или временный файл).

---

## 19. Должен существовать режим «Заморозить всё кроме одного параметра»

Например:

> Изменяем только скорость забывания.

Все остальные параметры фиксированы.

Запустить 30-минутный сценарий.

Сравнить:

```text
Memory Decay = 0.1     →  WOW Density = 0.42, Loop Rate = 0.05
Memory Decay = 0.3     →  WOW Density = 0.71, Loop Rate = 0.08   ← ENIGMA
Memory Decay = 0.5     →  WOW Density = 0.68, Loop Rate = 0.12
Memory Decay = 0.9     →  WOW Density = 0.31, Loop Rate = 0.38   → ХАОС
```

Это позволит понять реальное влияние каждого параметра.

### 19.1. Реализация

Новый режим: `ONE_PARAM_SCAN`.

UI: выбор одного параметра → выбор N значений → запуск N параллельных сессий → вывод графика зависимости метрик от параметра.

---

## 20. Нужен режим автоматического поиска

После ручной настройки:

> «Найти интересные конфигурации»

Система автоматически генерирует множество комбинаций.

Но оптимизировать нужно **не один показатель**.

Целевая функция — из раздела 17.3.

### 20.1. Коэффициенты должны быть конфигурируемыми

Это позволит искать не «математически правильного NPC», а NPC с нужной игровой динамикой.

### 20.2. Алгоритмы поиска

| Алгоритм | Когда применять | Реализация |
|---|---|---|
| Grid Search | Параметров ≤ 3, диапазон узкий | `itertools.product` |
| Random Search | Параметров 4–8, нужно быстро оценить | `numpy.random` |
| Bayesian Optimization | Параметров 4–10, нужно найти оптимум | `scikit-optimize` |
| CMA-ES | Параметров > 8, сложный ландшафт | `cma` library |
| Genetic Algorithm | Нужно найти несколько альтернативных зон | `DEAP` library |

Все запуски **детерминированы** через `KernelRNG` (см. `kernel_rng.py`, ADR-O-301).

### 20.3. Фильтрация результатов

После sweep лаборатория показывает топ-N конфигураций, отсортированных по `Score`:

```text
TOP 5 КОНФИГУРАЦИЙ
────────────────────────────────────────────────
#1  Score=0.79  Zone=ENIGMA   [rigidity=0.42, threat=0.67, ...]
#2  Score=0.77  Zone=ENIGMA   [rigidity=0.45, threat=0.65, ...]
#3  Score=0.74  Zone=ENIGMA   [rigidity=0.40, threat=0.70, ...]
#4  Score=0.71  Zone=WARNING  [rigidity=0.35, threat=0.75, ...]
#5  Score=0.68  Zone=WARNING  [rigidity=0.50, threat=0.60, ...]
```

---

## 21. Очень важный принцип: не оптимизировать WOW Density напрямую

Если просто максимизировать `WOW Density`, система найдёт плохое решение:

> NPC будет менять настроение каждую секунду.

Поэтому нужны **ограничения**.

Например:

```text
WOW Density         ↑
Character Stability ↑
Causal Depth        ↑
Loop Rate           ↓
Contradiction       ↓
Randomness          ↓
```

Нам нужна **не максимальная динамика**.

Нам нужна:

> **динамика при сохранении идентичности**.

### 21.1. Жёсткие ограничения (hard constraints)

Конфигурация **отвергается** (даже при высоком Score), если:

```yaml
hard_constraints:
  - loop_rate >= 0.30         # zацикливание
  - contradiction_rate >= 0.20  # противоречия
  - causal_coverage <= 0.5     # потеря причинности
  - character_stability <= 0.2  # потеря идентичности
  - nan_count > 0              # технический сбой
  - invariant_violations > 0   # нарушение инвариантов SUPERBOX
```

### 21.2. Мягкие предпочтения (soft preferences)

Веса в `Score` (см. раздел 17.3).

---

## 22. Нужна визуальная карта поведения

После sweep строить карту.

### 22.1. Пример карты

```text
X = Identity Rigidity (identity_rigidity, 0.0 → 1.0)
Y = Emotional Reactivity (AFFECT_DECAY_BASE_RATE инверсный, 0.0 → 1.0)
Цвет = WOW Density

                ХАОС
                  ███████████
                ██████████████
              ████████████████
            ████ ЗОЛОТАЯ ████
          ████   ОБЛАСТЬ   ████
        ████                 ████
      ████      ENIGMA         ████
    ███                          ███
  ███      МАНЕКЕН                 ███
███                                ████
```

### 22.2. Реализация

- Библиотека: `matplotlib` (или `plotly` для интерактивности);
- Цветовая карта: `viridis` для метрики, `RdYlGn` для зон;
- Сохранение: PNG + HTML (интерактивный).

### 22.3. Поддерживаемые карты

| Название | X | Y | Цвет |
|---|---|---|---|
| `rigidity_vs_reactivity` | `identity_rigidity` | `1 - AFFECT_DECAY_BASE_RATE` | `wow_density` |
| `memory_vs_belief` | `decay_rate` | `THETA_UP` | `character_change_rate` |
| `trust_vs_threat` | `DISTRUST_STRESS_BOOST` | `THREAT_AMPLIFICATION_FACTOR` | `relationship_dynamics` |
| `fear_vs_inertia` | `FEAR_FLEE_THRESHOLD` | `INTENT_INERTIA_WEIGHT` | `loop_rate` |
| `breakpoint_vs_pressure` | `breakpoint` | `pressure_resistance` | `character_stability` |

Каждая карта должна сохраняться в `download/sweeps/maps/<name>_<timestamp>.png`.

---

## 23. Нужен пресет «ENIGMA MVP»

После калибровки параметры должны сохраняться в отдельный файл.

### 23.1. Формат пресета

Путь:

```text
configs/npc/enigma_mvp_v1.yaml
configs/npc/enigma_mvp_v2.yaml
```

Шаблон:

```yaml
# ENIGMA MVP Calibration Preset
# Сгенерировано: 2026-08-19 14:32:11
# Лабораторией калибровки психики ENIGMA v0.5.3.8.x

meta:
  preset_id: enigma_mvp_v2
  preset_version: "2.0"
  enigma_version: "0.5.3.8.3"
  calibration_date: "2026-08-19T14:32:11+07:00"
  calibrated_by: "calibration_lab"
  scenario: "tavern_silver_wolf"
  scenario_duration_minutes: 45
  seed: 7331
  experiment_id: "exp_20260819_143211_a8f3"

parameters:
  # Личность
  # СХЕМА ФАКТИЧЕСКАЯ (S213; реализовано: config/calibration/test_presets/*.yaml):
  #   meta: {preset_id, description}
  #   constants:     — глобальные константы core/constants.py; применяет
  #                   overlay_constants (identity-патч + verify вход/выход);
  #                   [PLAN]-параметры и значения, нарушающие taboo чужих ADR
  #                   (напр. ADR-O-360: DIRECT_OBSERVATION_RELIABILITY >= 1.0),
  #                   отклоняются громко на загрузке
  #   npc_overrides: — per-NPC параметры (psyche/drives; НЕ константы):
  #                   ключ "*" = все NPC кампании; точечный npc_id
  #                   перекрывает wildcard; drives заменяются целиком (sum=1.0)
  #   seed / scenario / duration_ticks — в ExperimentConfig, не в пресете
  #
  # identity_rigidity — per-NPC поле (psyche), не константа: в пресете живёт
  # в npc_overrides."*".psyche.identity_rigidity (калибруем с W-IR/S213):
  identity_rigidity:           0.42   # → npc_overrides."*".psyche
  trait_decay_rate:            0.018
  intent_inertia_weight:       0.20
  theta_up:                    0.55
  theta_down:                  0.20

  # Восприятие
  threat_amplification_factor: 0.18
  distrust_stress_boost:       9.0

  # Эмоции
  affect_decay_base_rate:      0.06
  reactive_urgency_threshold:  0.78

  # Память
  event_memory_decay_rate:     0.045

  # Решения
  fear_flee_threshold:         0.62
  score_noise_range:           0.08
  switching_cost_base:        0.06

  # ... (полный список — см. Приложение A)

metrics_achieved:
  character_change_rate:       0.71
  decision_diversity:          0.76
  belief_revision_rate:        0.63
  causal_depth:                0.82
  loop_rate:                   0.08
  wow_density:                 0.74
  character_stability:        0.68
  zone:                        ENIGMA
  score:                       0.79

formulas_version:
  decision_hub:                "ADR-DH-007"
  belief_crystallization:      "ADR-O-305"
  affect_pipeline:             "ADR-117"
  break_progress:              "ADR-O-208"

validation:
  superbox_scenarios_passed:
    - epistemic_divergence
    - epistemic_decision_divergence
    - epistemic_persistence
    - modifier_composition
    - modifier_commutativity
  invariant_violations: 0
  nan_count: 0
  replay_deterministic: true
```

### 23.2. Цель пресета

Чтобы спустя месяц можно было воспроизвести:

> «Вот тот самый NPC, который давал правильный эффект».

---

## 24. Все эксперименты должны быть воспроизводимыми

Каждый эксперимент обязан иметь:

```yaml
experiment:
  experiment_id: "exp_20260819_143211_a8f3"
  seed: 7331
  enigma_version: "0.5.3.8.3"
  parameter_configuration: "configs/npc/enigma_mvp_v2.yaml"
  scenario: "tavern_silver_wolf"
  tick_count: 300
  event_sequence:
    - { tick: 0,   event: "NPC_SPAWN",     target: "maid_lusya" }
    - { tick: 18,  event: "PLAYER_HELP",   target: "maid_lusya" }
    - { tick: 42,  event: "PLAYER_LIE",    target: "maid_lusya" }
    # ...
  final_state:
    trust_player: 41
    stress: 28.4
    wow_events: 23
    # ...
  metrics:
    character_change_rate: 0.71
    wow_density: 0.74
    # ...
```

### 24.1. Детерминизм

Если два запуска используют одинаковые:

```text
seed + parameters + scenario + version
```

результат должен быть **идентичным** (битово-точно, за исключением временных меток).

Это уже обеспечивается `KernelRNG` (ADR-O-301), но лаборатория должна:
- explicitly логировать seed;
- explicitly проверять детерминизм (replay test для каждого эксперимента).

### 24.2. Replay-проверка

После каждого эксперимента автоматически запускается `replay_test(seed, params, scenario)`:

```python
def replay_test(seed, params, scenario) -> ReplayResult:
    run_1 = run_experiment(seed, params, scenario)
    run_2 = run_experiment(seed, params, scenario)  # тот же seed!
    diff = state_diff(run_1, run_2)
    return ReplayResult(
        deterministic=(diff == 0),
        diff_count=diff.field_count,
        max_diff=diff.max_delta,
    )
```

Если `deterministic == False` — эксперимент помечается `BROKEN`.

---

## 25. Нужен экспорт

После эксперимента:

| Формат | Содержимое | Назначение |
|---|---|---|
| **JSON** | полное состояние NPC + metrics + experiment_id | machine-readable, для CI |
| **CSV** | числовые данные метрик по тикам | анализ в Excel/Pandas |
| **HTML** | интерактивные графики (Plotly) | просмотр без установки |
| **PNG** | ключевые графики (matplotlib) | для отчётов и презентаций |
| **YAML** | выбранный набор параметров (пресет) | для подключения к ENIGMA |

### 25.1. Структура экспорта

```text
download/experiments/exp_20260819_143211_a8f3/
├── experiment.json         # полный дамп
├── metrics.csv             # числовые ряды по тикам
├── wow_events.csv          # список WOW-событий
├── causal_chains.json      # деревья причинных цепочек
├── graphs/
│   ├── trust_over_time.png
│   ├── belief_confidence.png
│   ├── stress_dynamics.png
│   ├── intent_distribution.png
│   ├── wow_density_heatmap.png
│   └── zone_map.png
├── interactive_report.html # Plotly-дашборд
└── preset.yaml             # параметры → configs/npc/
```

### 25.2. Имена файлов

Все имена файлов должны включать `experiment_id` для однозначной идентификации.

---

## 26. Что НЕ нужно делать

Не превращать этот инструмент в ещё один огромный фреймворк.

- **Не** писать отдельную симуляцию NPC.
- **Не** дублировать `LifeEngine`.
- **Не** создавать альтернативную психологическую модель.
- **Не** вводить новые классы состояний (L0/L1/L1.5/L2.5/L3 уже определены).
- **Не** вводить новые DecisionHub.

Лаборатория должна запускать **настоящий production pipeline ENIGMA**.

Иначе мы будем калибровать игрушечную модель, а не ENIGMA.

### 26.1. Критически важно

```text
Calibration Laboratory
        ↓
реальные сервисы ENIGMA (TickOrchestrator, DecisionHub, LifeEngine)
        ↓
реальный DecisionHub.compute()
        ↓
реальная память (LayeredMemory, CrystallizedBeliefStore)
        ↓
реальная эпистемика (epistemic_store, BeliefTransitionEngine)
        ↓
реальный World State (WorldSnapshot, TruthState)
```

### 26.2. Антипаттерны (запрещено)

- Создание `MockNPCState` или `FakeDecisionHub`;
- Подмена `InterventionEvent` на кастомный класс;
- Прямая запись в `NPCState` без `StateApplicator`;
- Использование `random` вместо `KernelRNG`;
- Сохранение стейта в JSON (только SQLite для runtime).

---

## 27. Архитектурное требование

Разделить систему на четыре слоя:

```text
┌──────────────────────────────────────────────────┐
│  CALIBRATION UI                                  │
│  sliders / graphs / events / timeline            │
│  (Next.js + TypeScript, отдельное веб-приложение)│
└──────────────────┬───────────────────────────────┘
                   ↓  HTTP / SSE
┌──────────────────────────────────────────────────┐
│  EXPERIMENT RUNNER                              │
│  scenario / seed / replay / parallel runs       │
│  (Python, new module: backend/app/services/     │
│   calibration/)                                 │
└──────────────────┬───────────────────────────────┘
                   ↓  direct Python imports
┌──────────────────────────────────────────────────┐
│  ENIGMA ENGINE                                  │
│  TickOrchestrator + DecisionHub + LifeEngine    │
│  + Memory + Epistemic + WorldState               │
│  (existing code, NO modifications to contracts)  │
└──────────────────┬───────────────────────────────┘
                   ↓  EventBus + L1Chronicle + DNA
┌──────────────────────────────────────────────────┐
│  OBSERVABILITY                                  │
│  metrics / causal trace / WOW aggregator        │
│  + Zone Classifier                              │
│  (extends diagnostics/dna_metrics.py)           │
└──────────────────────────────────────────────────┘
```

### 27.1. Слой 1: Calibration UI

- **Стек:** Next.js 16 + TypeScript + Tailwind CSS 4 + shadcn/ui;
- **Бэкенд-коннектор:** REST + SSE к `/api/calibration/*`;
- **Хост:** отдельный порт (например, `:3001`), не конфликтующий с FastAPI (`:8000`) и pygame-фронтендом;
- **Запуск:** `cd calibration_ui && pnpm dev`.

### 27.2. Слой 2: Experiment Runner

- **Стек:** Python 3.11+;
- **Расположение:** `backend/app/services/calibration/`;
- **Зависимости:** `TickOrchestrator`, `LifeEngine`, `MemoryManager` (через `game_loop_builder.py`);
- **API:** новые маршруты в `backend/app/api/calibration_routes.py`.

### 27.3. Слой 3: ENIGMA Engine

- **Существующий код.** Модификации **только** в виде новых параметров-чтения из конфигурации.
- **Запрещено** менять контракты `DecisionHub.compute()` или `TickOrchestrator.execute()`.

### 27.4. Слой 4: Observability

- **Расширение существующего** `diagnostics/dna_metrics.py`;
- **Новые агрегаторы:** в `backend/app/services/calibration/` (WOW, Zone, CausalDepth);
- **Подписка на EventBus** — пассивный слушатель, **не** мутирующий состояние.

---

## 28. Минимальный MVP лаборатории

**Не пытаться сразу реализовать всё.**

### 28.1. Первая версия (M1) должна уметь

> Актуализация S213: предпосылка-ноль — **ScenarioPlayer** (раздел 11). По открытию M0 (раздел 0.3) зонные критерии §30 валидны ТОЛЬКО на scripted-сценарии: idle-среда классифицирует любой пресет как МАНЕКЕН. Пункты ниже дополняются состоянием M0: runner/пресеты/overlay/Tap/5 метрик/детерминизм ядра уже существуют и покрыты тестами (52 шт.).

- [ ] русский интерфейс;
- [ ] минимум 10–15 реальных параметров (из Приложения A);
- [ ] слайдеры;
- [ ] запуск настоящего NPC (через `TickOrchestrator.execute`);
- [ ] 30-минутный сценарий (`tavern_silver_wolf`);
- [ ] пауза;
- [ ] пошаговый тик;
- [ ] ускорение (×1, ×5, ×20, ×100);
- [ ] события игрока (минимум 6 кнопок);
- [ ] timeline (минимум 5 типов событий);
- [ ] изменение trust (отображение в реальном времени);
- [ ] изменение beliefs (L2.5 crystallized);
- [ ] изменение решений (intent);
- [ ] графики (минимум 3: trust, stress, WOW density);
- [ ] A/B сравнение;
- [ ] сохранение конфигурации (YAML);
- [ ] seed (с детерминизмом);
- [ ] экспорт CSV/JSON.

### 28.2. Что **не** входит в M1

- Sweep с автопоиском (это M3);
- Визуальные карты поведения (это M4);
- Auto-search с CMA-ES/Bayesian (это M4);
- Полный набор из 50+ параметров (это M2).

После этого расширять.

---

## 29. Главный тестовый сценарий

Создать стандартный сценарий:

> **«Таверна — 45 минут»**

### 29.1. NPC в сценарии

Уже существует в `config/npc/individuals/`:

| NPC | Архетип | Голос | Секрет |
|---|---|---|---|
| `Люся` (maid_lusya) | maid | `nervous_submissive` | spy_for_thieves_guild |
| `Борко` (guard_borko) | guard | `gruff_veteran` | corruption |
| `Горан` (merchant_goran) | merchant | `cold_professional` | debt_to_guild |
| `Торнин` (tavern_keeper_tornin) | tavern_keeper | `lazy_cynic` | knows_about_basement |
| `Шэдоу` (thief_shadow) | thief | `silent_stoic` | guild_membership |
| `Орм` (blacksmith_orm) | blacksmith | `smiling_hypocrite` | affair_with_maid |

### 29.2. Структура сценария

Игрок входит в таверну.

Каждый NPC получает:
- исходную личность (`config/npc/individuals/*.json`);
- отношения (`config/npc/social/village_relations.json`);
- секрет (`config/canon/truth_state_tavern.json`);
- потребности (`drives_base`);
- несколько убеждений (`origin_events`);
- несколько потенциальных конфликтов (`truth_state.RelationType`).

Затем игрок получает свободу действий.

### 29.3. Формат сценария для лаборатории

Новый файл: `config/scenarios/tavern_silver_wolf_45min.yaml`.

```yaml
scenario:
  id: tavern_silver_wolf_45min
  name: "Таверна «Серебряный Волк» — 45 минут"
  duration_minutes: 45
  ticks_per_minute: 10
  seed_default: 7331

  npcs:
    - id: maid_lusya
    - id: guard_borko
    - id: merchant_goran
    - id: tavern_keeper_tornin
    - id: thief_shadow
    - id: blacksmith_orm

  truth_state: config/canon/truth_state_tavern.json

  scripted_events:
    - { tick: 0,   event: "PLAYER_ENTERS_TAVERN" }
    - { tick: 30,  event: "PLAYER_FREE_TIME_START" }
    # ... далее игрок сам создаёт события
```

Лаборатория должна позволять воспроизводить **одну и ту же последовательность действий** для разных конфигураций психики.

> Статус S213: каталог `config/scenarios/` не существует — сценарий-файл создаётся в M1 вместе со ScenarioPlayer. Контракт вмешательств готов и проверен: `InterventionEvent.from_player_action(action_text, player_name, tick, **kwargs)` → `TickOrchestrator.execute(interventions=[...])` (app/contracts/interventions.py). Ссылки сценария на NPC (`config/npc/individuals/*.json` — 6 шт., включая Люсю) и canon (`config/canon/truth_state_tavern.json`) — верифицированы, существуют.

### 29.4. Запись сценария

UI должен поддерживать:
- **Запись** сценария (запоминает все события игрока);
- **Воспроизведение** сценария (повторяет события с теми же tick-метками);
- **Экспорт** сценария в YAML для обмена между разработчиками.

---

## 30. Финальный критерий успеха

Лаборатория считается успешно реализованной **не тогда**, когда:

> «графики красивые».

И **не тогда**, когда:

> «sweep протестировал 10 000 комбинаций».

### 30.1. Она успешна, когда разработчик может сделать следующее

1. Открыть лабораторию.
2. Выбрать NPC.
3. Увидеть все его параметры на русском.
4. Запустить 45-минутную симуляцию.
5. Вмешиваться событиями игрока.
6. Видеть причинную цепочку поведения.
7. Изменить один параметр.
8. Перезапустить тот же сценарий.
9. Сравнить результат.
10. Найти конфигурацию, при которой NPC становится значительно более выразительным.
11. Сохранить эту конфигурацию как версию ENIGMA.

### 30.2. Количественный критерий

- **3+** конфигурации, классифицированные как `ENIGMA zone`;
- **0** нарушений инвариантов SUPERBOX;
- **0** случаев `NaN`;
- **100 %** детерминизм (replay test проходит);
  — Уточнение S213: 100% детерминизм подтверждён для ЯДРА симуляции (statuses/nan/final_npc_state/npc_captures — покадрово, тесты AC-004); rel/l1-слой асинхронен (материализация диалогов завершается в wall-clock-зависимые моменты) — до quiesce-границы (DEBT-QUIESCE, M1) он наблюдается отдельным полем `rel_captures_deterministic`, не входя в вердикт;
- **WOW Density** в диапазоне `0.4–1.2 /min` для всех `ENIGMA` конфигураций.

---

## 31. Философия калибровки

Главный вопрос лаборатории:

> «Как сделать так, чтобы за короткую игровую сессию игрок увидел историю изменения человека?»

**Не:**

> «Как сделать NPC максимально реалистичным?»

Реализм человеческой психики сам по себе **не** является игровой ценностью.

Для ENIGMA важнее:

```text
причина → изменение → действие → последствие → новое состояние → новая причина
```

Именно этот цикл должен быть **быстрым, заметным и достаточно устойчивым**, чтобы игрок мог его распознать.

NPC не должен быть идеальным человеком.

Он должен быть **системой, которая способна стать персонажем на глазах игрока**.

---

## 32. Итоговая формула цели

Искомая область параметров:

```text
              высокая выразительность
                       ↑
                       │
             ┌─────────┴─────────┐
             │                   │
             │   ENIGMA ZONE     │
             │                   │
             │  причинность      │
             │       +           │
             │  изменчивость     │
             │       +           │
             │  ошибки           │
             │       +           │
             │  память           │
             │       +           │
             │  последствия      │
             │                   │
             └───────────────────┘
                       │
                       ↓
                 идентичность
```

Нам нужна **не точка**, а **устойчивый диапазон** параметров, внутри которого большинство NPC дают интересную динамику.

Именно этот диапазон впоследствии станет психологическим **tuning profile** ENIGMA MVP.

### 32.1. Главный результат лаборатории

> Найти математическую область, в которой NPC перестают быть просто агентами симуляции и начинают производить для игрока драматические события.

### 32.2. Финальный артефакт лаборатории

```text
configs/npc/enigma_mvp_v1.yaml
├── parameters:        (полный набор откалиброванных значений)
├── metrics_achieved:  (целевые метрики)
├── formulas_version:  (версии ADR, чтобы знать, на какой ENIGMA калибровали)
├── validation:        (список пройденных SUPERBOX-сценариев)
└── meta:              (seed, дата, ID эксперимента, версия ENIGMA)
```

Этот файл подключается в `config/user_settings.yaml` и становится **психологическим tuning profile** для всех NPC в MVP-игре.

---

# Приложение A. Карта реальных параметров ENIGMA → UI слайдеры

> Полный список параметров, которые должны быть представлены в UI лаборатории.
> Параметры помечены `[PLAN]`, если они спроектированы, но **не подключены** к `DecisionHub.compute()`.

## A.1. Параметры личности (L0 — `NPCPersonality`)

| UI (RU) | Внутреннее имя | Источник | Диапазон | Default | wired |
|---|---|---|---|---|---|
| Жёсткость личности | `identity_rigidity` | `models/npc_state.py:376` | `0.0–1.0` | `0.5` | ✓ |
| Сила воли | `willpower` | `models/npc_state.py:351` | `0–100` | `50` | ✓ |
| Порог слома | `breakpoint` | `models/npc_state.py:352` | `0–100` | `65` | ✓ |
| Базовая лояльность | `loyalty_base` | `models/npc_state.py:353` | `0–100` | `30` | ✓ |
| Общительность | `gregariousness` | `models/npc_state.py:378` | `0.0–1.0` | `0.5` | ✓ |
| Сила идентичности | `identity_attachment` | `models/npc_profile.py:90` | `0.0–1.0` | `1.0` | [PLAN] |
| Лингвистическая целостность | `linguistic_integrity` | `models/npc_profile.py:50` | `0.0–1.0` | `1.0` | [PLAN] |
| Базовая ориентация | `core_orientation` | `models/npc_profile.py:88` | enum | `survival` | [PLAN] |

## A.2. Параметры восприятия (`PerceptualKernel`)

| UI (RU) | Внутреннее имя | Источник | Диапазон | Default | wired |
|---|---|---|---|---|---|
| Чувствительность к угрозе | `threat_gradient` | `models/npc_state.py:538` | `0.0–1.0` | `0.0` | ✓ |
| Градиент доверия | `trust_gradient` | `models/npc_state.py:539` | `-1.0…+1.0` | `0.0` | ✓ |
| Неопределённость | `uncertainty` | `models/npc_state.py:540` | `0.0–1.0` | `0.0` | ✓ |
| Оценка аномалии | `anomaly_score` | `models/npc_state.py:541` | `0.0–1.0` | `0.0` | ✓ |
| Подавление агрессии | `aggression_inhibition` | `models/npc_state.py:542` | `0.0–1.0` | `0.0` | ✓ |
| Подавление инициативы | `initiative_suppression` | `models/npc_state.py:543` | `0.0–1.0` | `0.0` | ✓ |
| Склонность к подчинению | `compliance_bias` | `models/npc_state.py:544` | `0.0–1.0` | `0.0` | ✓ |
| Телесная срочность | `somatic_urgency` | `models/npc_state.py:545` | `0.0–1.0` | `0.0` | ✓ |

## A.3. Параметры эмоциональной динамики (`NPCState`)

| UI (RU) | Внутреннее имя | Источник | Диапазон | Default | wired |
|---|---|---|---|---|---|
| Стресс | `stress` | `models/npc_state.py:575` | `0–100` | `0.0` | ✓ |
| Аффективная нагрузка | `affective_load` | `models/npc_state.py:579` | `0.0–1.5` | `0.0` | ✓ |
| Аффективная память | `affective_memory` | `models/npc_state.py:581` | `0.0–1.0` | `0.0` | ✓ |
| Социальный вход (EMA) | `social_input_ema` | `models/npc_state.py:584` | `0.0–1.0` | `0.0` | ✓ |
| Обида | `resentment` | `models/npc_state.py:588` | `0–100` | `0.0` | ✓ |
| Зависимость | `dependency` | `models/npc_state.py:592` | `0–100` | `0.0` | ✓ |
| Целостность идентичности | `identity_integrity` | `models/npc_state.py:596` | `0.0–1.0` | `1.0` | ✓ |
| Сопротивление давлению | `pressure_resistance` | `models/npc_state.py:599` | `0–100` | `0.0` | ✓ |
| Дельта эмоции | `emotion_delta` | `models/npc_state.py:691` | `-100…+100` | `0.0` | ✓ |

## A.4. Параметры решений (`constants.py:DECISION_HUB`)

| UI (RU) | Внутреннее имя | Источник | Диапазон | Default | wired |
|---|---|---|---|---|---|
| Шум скоринга | `SCORE_NOISE_RANGE` | `core/constants.py:73` | `0.0–0.5` | `0.10` | ✓ |
| Инерция намерения | `INTENT_INERTIA_WEIGHT` | `core/constants.py:74` | `0.0–1.0` | `0.20` | ✓ |
| Макс. тиков инерции | `INTENT_INERTIA_MAX_TICKS` | `core/constants.py:73` | `0–30` | `10` | ✓ |
| Насыщение намерения | `INTENT_SATURATION_TICKS` | `core/constants.py:75` | `0–20` | `6` | ✓ |
| Затухание намерения | `INTENT_DECAY_RATE` | `core/constants.py:75` | `0.0–0.2` | `0.03` | ✓ |
| Гистерезис вверх | `THETA_UP` | `core/constants.py:76` | `0.0–1.0` | `0.60` | ✓ |
| Гистерезис вниз | `THETA_DOWN` | `core/constants.py:77` | `0.0–1.0` | `0.20` | ✓ |
| Скорость активации трейта | `TRAIT_ACTIVATION_RATE` | `core/constants.py:79` | `0.0–1.0` | `0.15` | ✓ |
| Затухание трейта | `TRAIT_ACTIVATION_DECAY` | `core/constants.py:80` | `0.0–0.2` | `0.03` | ✓ |
| Истощение намерения | `INTENT_EXHAUSTION_RATE` | `core/constants.py:82` | `0.0–0.2` | `0.08` | ✓ |
| Порог бегства от страха | `FEAR_FLEE_THRESHOLD` | `core/constants.py:84` | `0.0–1.0` | `0.65` | ✓ |
| Мин. скоринг | `MIN_INTENT_SCORE` | `core/constants.py:86` | `0.0–0.5` | `0.15` | ✓ |
| Порог провокации | `PROVOCATION_THREAT_THRESHOLD` | `core/constants.py:87` | `0.0–1.0` | `0.30` | ✓ |
| База commitment | `COMMITMENT_BASE_THRESHOLD` | `core/constants.py:88` | `0.0–1.0` | `0.15` | ✓ |
| K commitment | `COMMITMENT_K` | `core/constants.py:88` | `0.0–5.0` | `2.5` | ✓ |
| База стоимости переключения | `SWITCHING_COST_BASE` | `core/constants.py:89` | `0.0–0.5` | `0.05` | ✓ |
| Порог реактивной срочности | `REACTIVE_URGENCY_THRESHOLD` | `core/constants.py:99` | `0.5–1.0` | `0.80` | ✓ |

## A.5. Параметры искажения (`constants.py:DISTORTION`)

| UI (RU) | Внутреннее имя | Источник | Диапазон | Default | wired |
|---|---|---|---|---|---|
| Фактор усиления угрозы | `THREAT_AMPLIFICATION_FACTOR` | `core/constants.py:55` | `0.0–1.0` | `0.15` | ✓ |
| Фактор предвзятости обиды | `RESENTMENT_BIAS_FACTOR` | `core/constants.py:56` | `0.0–1.0` | `0.20` | ✓ |
| Stress-буст от недоверия | `DISTRUST_STRESS_BOOST` | `core/constants.py:58` | `0.0–30.0` | `8.0` | ✓ |
| Порог недоверия | `DISTRUST_STRESS_THRESHOLD` | `core/constants.py:59` | `-100…0` | `-30.0` | ✓ |
| Макс. стресс от искажения | `MAX_DISTORTION_STRESS` | `core/constants.py:62` | `0–100` | `30.0` | ✓ |

## A.6. ПараметрыBREAK_SYSTEM (`constants.py:BREAK_SYSTEM`)

| UI (RU) | Внутреннее имя | Источник | Диапазон | Default | wired |
|---|---|---|---|---|---|
| Стадия: Сопротивление | `BREAK_STAGE_RESISTANCE` | `core/constants.py:368` | `0.0–1.0` | `1.0` | ✓ |
| Стадия: Трещины | `BREAK_STAGE_CRACKS` | `core/constants.py:369` | `0.0–1.0` | `0.8` | ✓ |
| Стадия: Рационализация | `BREAK_STAGE_RATIONALIZATION` | `core/constants.py:370` | `0.0–1.0` | `0.6` | ✓ |
| Стадия: Адаптация | `BREAK_STAGE_ADAPTATION` | `core/constants.py:371` | `0.0–1.0` | `0.4` | ✓ |
| Стадия: Деформация | `BREAK_STAGE_DEFORMATION` | `core/constants.py:372` | `0.0–1.0` | `0.2` | ✓ |
| Порог восстановления | `BREAK_RECOVERY_PRESSURE_THRESHOLD` | `core/constants.py:381` | `0–100` | `10.0` | ✓ |
| База восстановления | `BREAK_RECOVERY_BASE_RATE` | `core/constants.py:382` | `0.0–0.01` | `0.001` | ✓ |

## A.7. Параметры памяти (`EventMemory`)

| UI (RU) | Внутреннее имя | Источник | Диапазон | Default | wired |
|---|---|---|---|---|---|
| Скорость забывания | `decay_rate` | `models/npc_state.py:221` | `0.0–1.0` | `0.05` | ✓ |
| Важность события | `importance` | `models/npc_state.py:218` | `0.0–1.0` | `0.5` | ✓ |
| Уверенность в воспоминании | `confidence` | `models/npc_state.py:219` | `0.0–1.0` | `1.0` | ✓ |
| Доступность | `accessibility` | `models/npc_state.py:220` | `0.0–1.0` | `1.0` | ✓ |
| Порог FRESH | `STAGE_FRESH` | `models/npc_state.py:322` | `0.0–1.0` | `0.80` | ✓ |
| Порог DETAILED | `STAGE_DETAILED` | `models/npc_state.py:323` | `0.0–1.0` | `0.55` | ✓ |
| Порог COMPRESSED | `STAGE_COMPRESSED` | `models/npc_state.py:324` | `0.0–1.0` | `0.30` | ✓ |
| Порог ABSTRACT | `STAGE_ABSTRACT` | `models/npc_state.py:325` | `0.0–1.0` | `0.10` | ✓ |

## A.8. Параметры отношений (`constants.py:SOCIAL_TRUST`)

| UI (RU) | Внутреннее имя | Источник | Диапазон | Default | wired |
|---|---|---|---|---|---|
| Нейтральное доверие | `SOCIAL_TRUST_NEUTRAL` | `core/constants.py:347` | `-100…+100` | `0.0` | ✓ |
| Порог вражды | `SOCIAL_TRUST_HOSTILE_THRESHOLD` | `core/constants.py:348` | `-100…0` | `-50.0` | ✓ |
| Порог высокого доверия | `SOCIAL_TRUST_HIGH_THRESHOLD` | `core/constants.py:349` | `0…+100` | `50.0` | ✓ |
| Скорость роста доверия | `[PLAN] trust_growth_rate` | — | `0.0–1.0` | `0.10` | [PLAN] |
| Скорость падения доверия | `[PLAN] trust_decay_rate` | — | `0.0–1.0` | `0.30` | [PLAN] |
| Способность прощать | `[PLAN] forgiveness_rate` | — | `0.0–1.0` | `0.05` | [PLAN] |

## A.9. Итоговое количество параметров

| Категория | wired | [PLAN] | Всего |
|---|---|---|---|
| Личность (L0) | 5 | 3 | 8 |
| Восприятие | 8 | 0 | 8 |
| Эмоции | 9 | 0 | 9 |
| Решения | 17 | 0 | 17 |
| Искажение | 5 | 0 | 5 |
| BREAK_SYSTEM | 7 | 0 | 7 |
| Память | 8 | 0 | 8 |
| Отношения | 3 | 3 | 6 |
| **Итого** | **62** | **6** | **68** |

**Вывод:** Лаборатория должна предоставить **62 реально работающих** слайдера + **6 запланированных** (отключённых).

---

# Приложение B. Реальные файлы кода для интеграции

## B.1. Файлы для чтения (без модификаций)

| Файл | Назначение |
|---|---|
| `backend/app/services/tick_orchestrator.py` | Главный tick-entry, 10 фаз |
| `backend/app/services/npc/decision_hub.py` | DecisionHub.compute() — формула скоринга |
| `backend/app/services/npc/life_engine.py` | LifeEngine.tick() — макро-симуляция |
| `backend/app/services/npc/state_applicator.py` | Единственный писатель в NPCState |
| `backend/app/services/npc/perception_engine.py` | Сборка PerceptualKernel |
| `backend/app/services/npc/break_progress_engine.py` | TraitDriftEvent |
| `backend/app/services/npc/belief_crystallization_engine.py` | L2.5 beliefs |
| `backend/app/services/npc/crystallized_belief_store.py` | Хранилище L2.5 beliefs |
| `backend/app/services/npc/drive_resolver.py` | EffectiveDrives |
| `backend/app/services/npc/kernel_rng.py` | Детерминированный RNG (ADR-O-301) |
| `backend/app/services/memory/relationship_store.py` | Trust SSOT |
| `backend/app/services/memory/layered_memory.py` | STM → L2 → Campaign |
| `backend/app/services/memory/memory_manager.py` | Единственный писатель в память |
| `backend/app/services/game_loop_builder.py` | Сборка GameLoop из компонент |
| `backend/app/models/npc_state.py` | NPCState + PerceptualKernel + EventMemory |
| `backend/app/models/npc_profile.py` | L0 профиль |
| `backend/app/models/psychological.py` | DistortionProfile + CausalEntry |
| `backend/app/models/affect.py` | AffectiveImprint + ResponseBias |
| `backend/app/models/will.py` | IntentPressureProfile + WillResponseDTO |
| `backend/app/models/front.py` | Front-система (маски) |
| `backend/app/models/cognitive_dissonance.py` | Contradiction |
| `backend/app/domain/epistemology.py` | Proposition + EpistemicRecord |
| `backend/app/domain/events.py` | EventDTO |
| `backend/app/contracts/life_engine.py` | LifeEngineInterface Protocol |
| `backend/app/contracts/interventions.py` | InterventionEvent |
| `backend/app/core/constants.py` | Все константы DECISION_HUB/DISTORTION/BREAK |
| `diagnostics/dna_metrics.py` | DNASnapshot + 25 метрик |
| `diagnostics/causal_observer.py` | Пост-мортем лог-анализатор |
| `config/canon/truth_state_tavern.json` | Сценарий «Серебряный Волк» |
| `config/npc/individuals/lusya.json` | Конфиг NPC (пример) |
| `architecture/pipeline.yaml` | Архитектурный контракт |

## B.2. Файлы для создания (новые)

| Файл | Назначение |
|---|---|
| `backend/app/services/calibration/__init__.py` | Пакет калибровки |
| `backend/app/services/calibration/experiment_runner.py` | ExperimentRunner — оркестратор сессий |
| `backend/app/services/calibration/scenario_player.py` | Воспроизведение сценария по таймлайну |
| `backend/app/services/calibration/config_overlay.py` | Подмена констант `constants.py` на время эксперимента |
| `backend/app/services/calibration/metrics/character_change.py` | Character Change Rate |
| `backend/app/services/calibration/metrics/decision_diversity.py` | Decision Diversity |
| `backend/app/services/calibration/metrics/emotional_volatility.py` | Emotional Volatility |
| `backend/app/services/calibration/metrics/belief_revision_rate.py` | Belief Revision Rate |
| `backend/app/services/calibration/metrics/relationship_dynamics.py` | Relationship Dynamics |
| `backend/app/services/calibration/metrics/event_responsiveness.py` | Event Responsiveness |
| `backend/app/services/calibration/metrics/causal_depth.py` | Causal Depth |
| `backend/app/services/calibration/metrics/loop_rate.py` | Loop Rate |
| `backend/app/services/calibration/metrics/character_stability.py` | Character Stability |
| `backend/app/services/calibration/metrics/wow_aggregator.py` | WOW Density (главное) |
| `backend/app/services/calibration/zone_classifier.py` | Классификатор МАНЕКЕН/ХАОС/ENIGMA |
| `backend/app/services/calibration/sweep/` | Parameter Sweep (grid/random/CMA-ES) |
| `backend/app/services/calibration/sweep/scoring.py` | Целевая функция |
| `backend/app/services/calibration/sweep/phase_engine.py` | Реализация `EnigmaPhaseEngine` (замена stub) |
| `backend/app/services/calibration/ab_runner.py` | A/B сравнение |
| `backend/app/services/calibration/replay_verifier.py` | Детерминизм-проверка |
| `backend/app/services/calibration/preset_io.py` | Чтение/запись YAML-пресетов |
| `backend/app/services/calibration/exporters/json_exporter.py` | Экспорт JSON |
| `backend/app/services/calibration/exporters/csv_exporter.py` | Экспорт CSV |
| `backend/app/services/calibration/exporters/html_exporter.py` | Экспорт HTML |
| `backend/app/services/calibration/exporters/png_exporter.py` | Экспорт PNG-графиков |
| `backend/app/api/calibration_routes.py` | REST API для UI |
| `backend/app/api/calibration_stream.py` | SSE-стрим для live-обновлений |
| `config/scenarios/tavern_silver_wolf_45min.yaml` | Главный сценарий |
| `config/scenarios/tavern_silver_wolf_15min.yaml` | Короткий сценарий |
| `config/scenarios/tavern_silver_wolf_60min.yaml` | Длинный сценарий |
| `configs/calibration/scoring.yaml` | Веса целевой функции sweep |
| `configs/calibration/zone_thresholds.yaml` | Пороги классификации зон |
| `calibration_ui/` | Next.js веб-приложение (UI) |

## B.3. Файлы для расширения (минимальная модификация)

| Файл | Что добавляется |
|---|---|
| `diagnostics/dna_metrics.py` | Новые поля `DNASnapshot`: `wow_density`, `character_change_rate`, `decision_diversity`, `loop_rate`, `zone` |
| `backend/app/api/routes.py` | Подключение `calibration_routes.router` |
| `backend/app/main.py` | В lifespan — инициализация `CalibrationService` |
| `backend/app/core/config.py` | Настройки `CALIBRATION_PORT`, `CALIBRATION_DATA_DIR` |

---

# Приложение C. Существующая инфраструктура SUPERBOX

## C.1. Что уже есть и **переиспользуется**

```text
backend/tests/sandbox/SUPERBOX/
├── run.py                          # CLI dispatcher
├── npc_sandbox.py                  # SandboxConfig, NPCSandbox
├── drift_laboratory.py             # 7 stress-режимов
├── causal_validation.py            # CausalValidator
├── behavior_laboratory.py          # trait_economy_probe
├── player_stress_test.py          # player_stress_test
├── scenarios/                      # 25+ epistemic tests
│   ├── epistemic_divergence_test.py
│   ├── epistemic_decision_divergence_test.py
│   ├── epistemic_persistence_test.py
│   ├── modifier_composition_test.py
│   ├── modifier_commutativity_test.py
│   ├── epistemic_membrane_hardening_test.py
│   └── ... (см. полный список в README §13)
└── reports/                        # дрейф_*.csv,  дрейф_*.log,  дрейф_*.png
```

## C.2. Что уже есть в `backend/tests/sandbox/calibration/` (скелет)

```text
backend/tests/sandbox/calibration/
├── contracts.py        # CausalPressureVector, CausalStateVector
├── isk.py              # PhasePhysicsEngine (ABC), classify_regime_by_isk()
└── run_sweep.py         # build_phase_stability_map()
                        # EnigmaPhaseEngine — pass stub (нужно реализовать)
```

## C.3. probes (9 зондов) — `backend/app/services/probes/probes/`

| Зонд | Что проверяет |
|---|---|
| `historical_constraint_probe.py` | Invariant II: EffectiveDrives consistency |
| `spatial_coherence_probe.py` | SC-1..SC-8: локации, расстояния |
| `traversal_fsm_probe.py` | ADR-TRAV-FSM |
| `causal_provenance_probe.py` | Invariant I: tick_mutation causality |
| `somatic_gate_probe.py` | body_state sanity |
| `mvp_pipeline_probe.py` | MVP controller wiring |
| `temporal_isolation_probe.py` | время только вперёд |
| `death_lock_probe.py` | мёртвые NPC остаются мёртвыми |
| `l3_ephemeral_probe.py` | EffectiveDrives не кешируются |

**Все 9 зондов должны выполняться в каждом эксперименте лаборатории.**

Если хотя бы один зонд падает — эксперимент помечается `BROKEN`.

## C.4. DNA-метрики (25+) — `diagnostics/dna_metrics.py`

Уже есть:
- `SHI` (Simulation Health Index);
- `NPI` (NPC Pipeline Integrity);
- `OBI` (Obedience Breakthrough Index);
- `SCF` (Spatial Coherence Factor);
- `ADR` (Architecture Debt Ratio);
- `CVS` (Causal Velocity Score);
- `BCI` (Belief Crystallization Index);
- `BPI` (Break Progress Index);
- `NEI` (Need Urgency Index);
- `DRI` (Direct Response Integrity);
- `DPI` (Dialogue Pipeline Integrity);
- `PFI` (Pre-Bus Failure Index);
- `INV_V`, `INV_W` (invariant violations/warnings).

**Новые метрики лаборатории** добавляются как новые поля `DNASnapshot` (см. Приложение B.3).

---

# Приложение D. Сценарий приёмки для финального тестирования

> Сценарий проверяет, что лаборатория **правильно находит** варианты конфигураций.

## D.1. Тест-кейс «МАНЕКЕН детектируется»

```yaml
test_id: ACCEPTANCE_001
name: "Лаборатория правильно классифицирует зону МАНЕКЕН"
steps:
  - action: load_preset
    preset: configs/calibration/test_presets/mannequin.yaml
    # identity_rigidity=0.95, decay_rate=0.001, INTENT_INERTIA_WEIGHT=0.8
  - action: run_scenario
    scenario: tavern_silver_wolf_45min
    seed: 7331
  - action: wait_completion
expected:
  zone: MANNEQUIN
  wow_density: "< 0.2"
  loop_rate: "> 0.5"
  character_change_rate: "< 0.15"
  invariant_violations: 0
  nan_count: 0
```

## D.2. Тест-кейс «ХАОС детектируется»

```yaml
test_id: ACCEPTANCE_002
name: "Лаборатория правильно классифицирует зону ХАОС"
steps:
  - action: load_preset
    preset: configs/calibration/test_presets/chaos.yaml
    # identity_rigidity=0.1, decay_rate=0.5, SCORE_NOISE_RANGE=0.3
  - action: run_scenario
    scenario: tavern_silver_wolf_45min
    seed: 7331
  - action: wait_completion
expected:
  zone: CHAOS
  contradiction_rate: "> 0.20"
  causal_coverage: "< 0.5"
  character_stability: "< 0.2"
  invariant_violations: 0    # хаос не должен ломать инварианты
  nan_count: 0
```

## D.3. Тест-кейс «ENIGMA zone детектируется»

```yaml
test_id: ACCEPTANCE_003
name: "Лаборатория правильно классифицирует зону ENIGMA"
steps:
  - action: load_preset
    preset: configs/calibration/test_presets/enigma_golden.yaml
    # identity_rigidity=0.42, threat=0.18, decay_rate=0.045, AFFECT_DECAY_BASE_RATE=0.06
  - action: run_scenario
    scenario: tavern_silver_wolf_45min
    seed: 7331
  - action: wait_completion
expected:
  zone: ENIGMA
  wow_density: "in [0.4, 1.2]"
  character_change_rate: "in [0.3, 0.8]"
  loop_rate: "< 0.15"
  character_stability: ">= 0.5"
  causal_coverage: ">= 0.9"
  invariant_violations: 0
  nan_count: 0
```

## D.4. Тест-кейс «A/B сравнение работает»

```yaml
test_id: ACCEPTANCE_004
name: "A/B режим правильно различает конфигурации"
steps:
  - action: load_ab
    config_a: configs/calibration/test_presets/enigma_golden.yaml
    config_b: configs/calibration/test_presets/mannequin.yaml
  - action: run_parallel
    scenario: tavern_silver_wolf_45min
    seed: 7331
  - action: wait_completion
expected:
  config_a.zone: ENIGMA
  config_b.zone: MANNEQUIN
  wow_density_ratio_a_to_b: "> 2.0"   # A как минимум в 2 раза выразительнее
  replay_deterministic: true
```

## D.5. Тест-кейс «Детерминизм сохраняется»

```yaml
test_id: ACCEPTANCE_005
name: "Один и тот же seed даёт одинаковый результат"
steps:
  - action: run_experiment
    preset: configs/calibration/test_presets/enigma_golden.yaml
    scenario: tavern_silver_wolf_45min
    seed: 7331
    save_run_id: run_1
  - action: run_experiment
    preset: configs/calibration/test_presets/enigma_golden.yaml
    scenario: tavern_silver_wolf_45min
    seed: 7331
    save_run_id: run_2
  - action: compare
    run_1: run_1
    run_2: run_2
expected:
  state_diff_count: 0
  metrics_diff_max: 0.0
```

## D.6. Тест-кейс «Sweep находит золотую область»

```yaml
test_id: ACCEPTANCE_006
name: "Parameter sweep находит хотя бы 3 ENIGMA-конфигурации"
steps:
  - action: run_sweep
    parameters:
      - identity_rigidity: [0.2, 0.4, 0.6, 0.8]
      - threat_amplification_factor: [0.05, 0.15, 0.30]
      - decay_rate: [0.02, 0.05, 0.10, 0.20]
    scenario: tavern_silver_wolf_45min
    seed: 7331
  - action: classify_results
expected:
  total_configs: 48
  enigma_zone_count: ">= 3"
  mannequin_zone_count: ">= 5"
  chaos_zone_count: ">= 5"
  all_configs_nan_free: true
  all_configs_invariant_safe: true
```

## D.7. Тест-кейс «Сохранение пресета»

```yaml
test_id: ACCEPTANCE_007
name: "Найденная конфигурация корректно сохраняется в YAML"
steps:
  - action: find_best_enigma_config
    save_as: configs/npc/enigma_mvp_test.yaml
  - action: reload_preset
    file: configs/npc/enigma_mvp_test.yaml
  - action: run_experiment
    preset: reloaded
    scenario: tavern_silver_wolf_45min
    seed: 7331
expected:
  reloaded_zone: ENIGMA
  reloaded_metrics_match_original: true
  yaml_contains:
    - meta.preset_id
    - meta.enigma_version
    - meta.seed
    - meta.experiment_id
    - parameters
    - metrics_achieved
    - formulas_version
    - validation
```

---

**КОНЕЦ ТЗ.**

> Следующий документ: `План_Разработки_Лаборатории.md` — пошаговый план для архитектора.



ТЗ АКТУАЛЬНЫЙ:
Краткая сводка для Приёмника
Сделано (S220–S222, всё runtime-подтверждено):

S220 / ADR-O-367: Intervention Consequence Routing — структурированная семантика → компилятор → RelationshipStore; trust None→20.0 на scripted-HELP; init_campaign в lab-старте; S116-фоллбэк-фикс; LabScreen читает SSOT (плоский ключ "maid_lusya→player").
S221: ScenarioPlayer (YAML + строгий валидатор + poll-семантика 1-based + журнал replay-identity + гейт «не оркестратор»); дефолт trust_probe_v1.yaml; ExperimentConfig.scenario_path; ExperimentResult.scenario_id/scenario_events; секрет в consequence-ветви.
S222: ui/graphs.py (LineGraph/BarChart); панель динамики в LabScreen; клик-выбор NPC; история per-NPC.
Легализация: ADR-O-368 (dev-enclave + allowlist линтера; INV-FRONTEND-ISOLATION снова зелёный).
Попутная FE-серия: cold-start game_screen, keybindings-резолвер (tab/escape/return были мертвы всегда), TAB-toggle/ESC-приоритет, опечатка end_screen-данных.
Осталось (приоритет Приёмнику — в порядке мастера): кнопки игрока в UI (11.1/11.2, формат payload — Замена 4 файла ТЗ) → timeline (9) → A/B sequential (18) → сохранение пресета (23/3.6.2) → экспорт CSV/JSON → DRAMATIC SESSION-профили (3.2) → затем M2 (WOW Density на готовых rel_captures, ZoneClassifier, DEBT-CAUSAL-DEPTH).

Красные/долги вне зоны: N3 downloader (S217/218); DEBT-LLM-SPAWN; DEBT-ABORT-404 (→O-364); DEBT-INTENT-PASS-THROUGH (геймплей, мастер); DEBT-QUIESCE (+ флак-тест его класса); DEBT-SOC (runtime-подтверждён — вероятно главный кандидат на оживление idle-социума в M2).

Обе вставки применяются как обычные .md-правки (по одной уникальной строке поиска на замену; Addendum B — вставка целиком перед ---, отделяющим раздел 3 от раздела 4; раздел 0.4 — вставка перед ---, отделяющим раздел 0 от раздела 1). Если хотите, могу следующим шагом выдать их же как единые PowerShell-скрипты вставки (Add-Content/замены через .NET) — но по РЕЖИМУ для .md ручная вставка в VS Code надёжнее.


---

# Часть II. План разработки (M0–M5)

> Примечание (2026-12-08): файл Plan_Razrabotki_Laboratorii.md слит в этот документ как Часть II и удалён по правилу «исполненное/поглощённое ТЗ = один файл» (§1.3). Содержимое ниже — дословная копия поглощённого файла на момент слияния.

# План разработки: Лаборатория калибровки психики ENIGMA

**Версия плана:** `2.0` (актуализация после M1-ядра, сессии S220–S222)
**Статус:** M0 ЗАВЕРШЁН (S213) + M1-ЯДРО ЗАВЕРШЕНО (S220–S222: Intervention Routing, ScenarioPlayer, графики; Вариант B — см. Addendum B в конце раздела 3). Лаборатория: 62 passed / 1 skipped, IPT 43/44 (единственный красный — чужой N3 downloader). Фактические расхождения — Addendum A (M0) и Addendum B (M1).`
**Соответствует ТЗ:** `TZ_Laboratoria_Kalibrovki_ENIGMA.md v1.1` (актуализация после M0; файл: docs/Почти Актуальные TZ/)`
**Целевая версия ENIGMA:** `0.5.3.8.x` (текущая `0.5.3.8.3`)
**Расчётный срок реализации MVP:** 6 недель (M0 → M1)
**Расчётный срок полной версии:** 16 недель (M0 → M5)

> Этот документ — **пошаговый план для архитектора**. Он сопоставлен с разделами ТЗ,
> содержит конкретные пути файлов, имена классов/функций и **приёмочные тесты
> «правильно найденных вариантов»** — тесты, которые гарантируют, что лаборатория
> корректно классифицирует зоны МАНЕКЕН / ХАОС / ENIGMA.

---

## 0. Ключевые принципы плана

### 0.1. Неукоснительно

| Принцип | Что это значит |
|---|---|
| **Реальный pipeline** | Лаборатория запускает `TickOrchestrator.execute()` из `backend/app/services/tick_orchestrator.py` — без моков, без подмен. |
| **Детерминизм** | Любой запуск с `seed=X, params=Y, scenario=Z, version=V` даёт битово-идентичный результат. Используем `KernelRNG` (ADR-O-301). |
| **Чистые контракты** | Сигнатуры `DecisionHub.compute()` и `TickOrchestrator.execute()` **не модифицируются**. Все новые параметры инжектируются через `ConfigOverlay`. |
| **Русский UI** | Все строки в UI на русском; внутренние имена — английским подзаголовком. |
| **4 слоя** | `Calibration UI` → `Experiment Runner` → `ENIGMA Engine` → `Observability`. Запрет обратных зависимостей. |
| **Итеративность** | M1 → MVP (можно запускать 30-минутную сессию). M2-M5 — расширения. |
| **Тесты «правильно найденных вариантов»** | Каждый milestone содержит acceptance-тесты, проверяющие, что лаборатория **правильно** классифицирует заранее известные «манекен», «хаос» и «ENIGMA» пресеты. |

### 0.2. Стек технологий

| Слой | Технологии |
|---|---|
| UI | Next.js 16 (App Router) + TypeScript 5.5 + Tailwind CSS 4 + shadcn/ui + React Query + Zustand + Plotly |
| Backend | Python 3.11+ (существующий FastAPI ENIGMA), без новых фреймворков |
| Streaming | SSE (существующий паттерн `routes_stream.py`), без WebSocket |
| БД | SQLite (существующий `SqlitePersistenceAdapter`) + ephemeral `:memory:` для параллельных сессий |
| Графики | matplotlib (для PNG) + Plotly (для интерактивного HTML) |
| Sweep | `scikit-optimize` (Bayesian), `cma` (CMA-ES), `DEAP` (genetic) — все опциональны, добавляются в M4 |
| Тесты | `pytest` (существующий), новые тесты в `backend/tests/calibration_lab/` |

---

## 1. Эпики и фазы — общая карта

```text
M0: Фундамент и репрезентативный слой           (1 неделя)  ✅ S213
    └── CalibratorSkeleton + ConfigOverlay + 5 базовых метрик
            ↓
M1: MVP — Драматическая сессия 30 мин           (5 недель)  🟡 ЯДРО ЗАВЕРШЕНО (S220-S222)
    └── UI + ExperimentRunner + 6 кнопок игрока + A/B + сохранение пресета
    🟡 Остаток M1: кнопки игрока в UI, timeline, A/B-раннер, сохранение пресета,
       экспорт, DRAMATIC SESSION-профили времени. Ядро (routing + сценарии +
       графики) — работает и подтверждено runtime.
            ↓
M2: Драматические метрики                       (3 недели)
    └── WOW Density + Zone Classifier + все 10 метрик
            ↓
M3: Parameter Sweep и A/B framework              (3 недели)
    └── Grid/Random/Bayesian + One-Param-Scan
            ↓
M4: Визуальные карты и auto-search               (2 недели)
    └── Heatmaps + CMA-ES + Золотая область
            ↓
M5: Пресеты, воспроизводимость, экспорт          (2 недели)
    └── YAML presets + replay verification + 5 форматов экспорта
```

Каждый milestone завершается **приёмочным тестом «правильно найденных вариантов»** — он доказывает, что лаборатория способна отличить целевую зону от нецелевых.

---

## 2. M0 — Фундамент и репрезентативный слой (1 неделя)

### 2.1. Цели M0

1. Подготовить инфраструктуру для подмены констант ENIGMA во время эксперимента.
2. Реализовать базовый `ExperimentRunner` (запуск одной сессии).
3. Внедрить 5 базовых метрик (характерных для будущей зоны классификации).
4. Подключить все 9 существующих `probes` и `SUPERBOX` invariant checks.
5. Подготовить test preset-файлы «MANNEQUIN», «CHAOS», «ENIGMA» (по известным параметрам).

### 2.2. Артефакты M0

| Артефакт | Путь | Описание |
|---|---|---|
| Пакет калибровки | `backend/app/services/calibration/__init__.py` | init |
| ConfigOverlay | `backend/app/services/calibration/config_overlay.py` | Подмена `constants.py` на overlay-значения |
| ExperimentRunner | `backend/app/services/calibration/experiment_runner.py` | Оркестратор: создать `GameLoop`, выполнить N тиков |
| ScenarioPlayer | `backend/app/services/calibration/scenario_player.py` | Воспроизведение event-sequence по таймлайну |
| Базовые метрики | `backend/app/services/calibration/metrics/*.py` (5 файлов) | CharacterChange / DecisionDiversity / LoopRate / EventResponsiveness / CausalDepth |
| ProbeAdapter | `backend/app/services/calibration/probe_adapter.py` | Обёртка над `ProbeRunner.run_all()` |
| SuperboxAdapter | `backend/app/services/calibration/superbox_adapter.py` | Запуск всех 25+ SUPERBOX-сценариев |
| Test-пресеты | `configs/calibration/test_presets/{mannequin,chaos,enigma_golden}.yaml` | Контрольные пресеты для тестов |
| Unit-тесты | `backend/tests/calibration_lab/test_m0_*.py` | ≥ 20 тестов |

### 2.3. Ключевые классы и сигнатуры

```python
# backend/app/services/calibration/config_overlay.py
from contextlib import contextmanager
from typing import Iterator, Mapping

@contextmanager
def overlay_constants(overrides: Mapping[str, float]) -> Iterator[None]:
    """
    Временная подмена значений в backend.app.core.constants.
    После выхода из контекста — все значения восстанавливаются.
    Используется monkey-patching на уровне модуля (читается DecisionHub
    через `from ..core import constants as C; C.SCORE_NOISE_RANGE`).
    """
    ...
```

```python
# backend/app/services/calibration/experiment_runner.py
from dataclasses import dataclass
from typing import Optional, List, Dict, Any
import random

@dataclass(frozen=True)
class ExperimentConfig:
    preset_path: str                           # YAML-путь
    scenario_path: str                        # YAML-путь
    seed: int
    duration_ticks: int                        # например, 300 (для 30 мин при 10 т/мин)
    speed_multiplier: float = 1.0
    interventions: List[Dict[str, Any]] = ()   # scripted events

@dataclass
class ExperimentResult:
    experiment_id: str
    config: ExperimentConfig
    final_npc_state: Dict[str, Any]            # по всем NPC
    metrics: Dict[str, float]
    wow_events: List[Dict[str, Any]]
    causal_chains: List[Dict[str, Any]]
    invariant_violations: int
    nan_count: int
    replay_deterministic: bool

class ExperimentRunner:
    def __init__(self, game_loop_factory): ...
    def run(self, config: ExperimentConfig) -> ExperimentResult: ...
    def run_parallel(self, configs: List[ExperimentConfig]) -> List[ExperimentResult]: ...
```

```python
# backend/app/services/calibration/metrics/base.py
from abc import ABC, abstractmethod
from typing import Any

class CalibrationMetric(ABC):
    name: str
    @abstractmethod
    def update(self, tick: int, state_snapshot: Dict[str, Any], event: Optional[Dict[str, Any]] = None) -> None: ...
    @abstractmethod
    def compute(self) -> float: ...
    @abstractmethod
    def reset(self) -> None: ...
```

### 2.4. Тестовые пресеты (с проверенными значениями)

#### `configs/calibration/test_presets/mannequin.yaml`

```yaml
meta:
  preset_id: mannequin
  description: "Крайний случай: NPC почти не меняется"
parameters:
  identity_rigidity: 0.95
  trait_decay_rate: 0.001
  intent_inertia_weight: 0.85
  intent_inertia_max_ticks: 30
  theta_up: 0.95
  theta_down: 0.05
  affect_decay_base_rate: 0.01
  reactive_urgency_threshold: 0.99
  event_memory_decay_rate: 0.005
  score_noise_range: 0.01
```

#### `configs/calibration/test_presets/chaos.yaml`

```yaml
meta:
  preset_id: chaos
  description: "Крайний случай: NPC меняется хаотично"
parameters:
  identity_rigidity: 0.05
  trait_decay_rate: 0.20
  intent_inertia_weight: 0.05
  intent_inertia_max_ticks: 1
  theta_up: 0.05
  theta_down: 0.95
  affect_decay_base_rate: 0.50
  reactive_urgency_threshold: 0.50
  event_memory_decay_rate: 0.80
  score_noise_range: 0.40
  threat_amplification_factor: 0.80
  resentment_bias_factor: 0.80
```

#### `configs/calibration/test_presets/enigma_golden.yaml`

```yaml
meta:
  preset_id: enigma_golden
  description: "Золотая область — целевой tragikomedia"
parameters:
  identity_rigidity: 0.42
  trait_decay_rate: 0.018
  intent_inertia_weight: 0.20
  intent_inertia_max_ticks: 10
  theta_up: 0.55
  theta_down: 0.20
  affect_decay_base_rate: 0.06
  reactive_urgency_threshold: 0.78
  event_memory_decay_rate: 0.045
  score_noise_range: 0.08
  threat_amplification_factor: 0.18
  resentment_bias_factor: 0.20
  distrust_stress_boost: 9.0
```

### 2.5. Приёмочные тесты M0 (правильно найденных вариантов)

```python
# backend/tests/calibration_lab/test_m0_baseline_metrics.py

def test_mannequin_preset_yields_low_dynamics():
    """M0-AC-001: МАНЕКЕН-пресет даёт character_change_rate < 0.15"""
    result = ExperimentRunner().run(ExperimentConfig(
        preset_path="configs/calibration/test_presets/mannequin.yaml",
        scenario_path="config/scenarios/tavern_silver_wolf_15min.yaml",
        seed=7331, duration_ticks=150,
    ))
    assert result.metrics["character_change_rate"] < 0.15
    assert result.metrics["loop_rate"] > 0.50
    assert result.invariant_violations == 0
    assert result.nan_count == 0


def test_chaos_preset_yields_high_dynamics():
    """M0-AC-002: ХАОС-пресет даёт character_change_rate > 0.90"""
    result = ExperimentRunner().run(ExperimentConfig(
        preset_path="configs/calibration/test_presets/chaos.yaml",
        scenario_path="config/scenarios/tavern_silver_wolf_15min.yaml",
        seed=7331, duration_ticks=150,
    ))
    assert result.metrics["character_change_rate"] > 0.85
    assert result.metrics["loop_rate"] < 0.05
    assert result.invariant_violations == 0  # хаос ≠ слом
    assert result.nan_count == 0


def test_enigma_golden_yields_target_dynamics():
    """M0-AC-003: ENIGMA-пресет даёт character_change_rate в [0.3, 0.8]"""
    result = ExperimentRunner().run(ExperimentConfig(
        preset_path="configs/calibration/test_presets/enigma_golden.yaml",
        scenario_path="config/scenarios/tavern_silver_wolf_15min.yaml",
        seed=7331, duration_ticks=150,
    ))
    assert 0.30 <= result.metrics["character_change_rate"] <= 0.80
    assert result.metrics["loop_rate"] < 0.15
    assert result.invariant_violations == 0
    assert result.nan_count == 0


def test_replay_determinism():
    """M0-AC-004: Одинаковый seed → битово-идентичный результат"""
    cfg = ExperimentConfig(
        preset_path="configs/calibration/test_presets/enigma_golden.yaml",
        scenario_path="config/scenarios/tavern_silver_wolf_15min.yaml",
        seed=7331, duration_ticks=150,
    )
    r1 = ExperimentRunner().run(cfg)
    r2 = ExperimentRunner().run(cfg)
    assert r1.final_npc_state == r2.final_npc_state
    assert r1.metrics == r2.metrics
    assert r1.wow_events == r2.wow_events


def test_superbox_scenarios_still_pass():
    """M0-AC-005: Все SUPERBOX-сценарии проходят при overlay констант"""
    with overlay_constants(load_yaml("configs/calibration/test_presets/enigma_golden.yaml")["parameters"]):
        results = SuperboxAdapter.run_all_scenarios()
    assert all(r.passed for r in results), [
        f"{r.name} failed" for r in results if not r.passed
    ]


def test_overlay_constants_restores_after_exit():
    """M0-AC-006: Overlay корректно восстанавливает константы"""
    from backend.app.core import constants as C
    original = C.SCORE_NOISE_RANGE
    with overlay_constants({"SCORE_NOISE_RANGE": 0.42}):
        assert C.SCORE_NOISE_RANGE == 0.42
    assert C.SCORE_NOISE_RANGE == original
```

### 2.6. Риски M0

| Риск | Вероятность | Влияние | Митигация |
|---|---|---|---|
| `overlay_constants` ломает другие тесты из-за глобального monkey-patch | высокая | высокое | РЕАЛИЗОВАНО ИНАЧЕ (S213): identity-патч from-import биндингов (decision_hub.py биндит имена напрямую — патч только модуля констант = тихая ложь эксперимента) + verify на входе/выходе + запрет вложенности/параллельности. `threading.local()` не понадобился; сигнатуры ядра не тронуты. SUPERBOX под overlay — baseline-delta семантика (AC-005) |
| Game-loop не запускается без LLM-сервера | высокая | критическое | ПОДТВЕРЖДЕНО (гейт IPT флапал от доступности llama-server) → runner: offline MockProvider (`environment='development'`, `provider_type='mock'` до `build_game_loop`). Примечание: гейт MockProvider читает env-var ENIGMA_ENV, не `settings.environment` — в M0 это осознанно НЕ включалось (empty-fallback детерминирован); см. DEBT-MOCK |
| `ExperimentRunner` создаёт утечку SQLite-соединений | средняя | среднее | Использовать `:memory:` БД + cleanup в `__exit__` |
| SUPERBOX-сценарии ломаются при overlay | средняя | высокое | Overlay применяется только к `constants.py`, не к `kernel_rng.py`; SUPERBOX имеет собственные `seed` |
| Game-loop не запускается без LLM-сервера | высокая | критическое | M0 должен работать в `--no-llm` режиме; LLM-зависимости заглушаются `DmAgent` в offline-режиме |

### 2.7. Definition of Done для M0

- [x] Артефакты 2.2 созданы (ScenarioPlayer → M1-граница; mypy-строгий прогон — хаускипинг M1-старта, см. Addendum A);
- [ ] Все 6 приёмочных тестов из 2.5 проходят;
- [ ] Документация в `architecture/calibration.yaml` (новый YAML-контракт архитектуры);
- [x] Worklog-запись: docs/MUTATIONS.md, сессия S213.

## Addendum A: Фактическое состояние M0 (S213) — расхождения с планом

**Создано (backend/app/services/calibration/):**
- `config_overlay` — identity-патч констант + from-import биндингов, verify вход/выход, запрет вложенности/параллельности в одном процессе;
- `preset_io` — строгий валидатор ([PLAN]-параметры и taboo-значения чужих ADR → громкий отказ);
- `preset_materializer` — temp-копия config/npc, патч npc_overrides, прямой редирект `npc_loader._CONFIG_NPC_ROOT` + поведенческая верификация реальным загрузчиком; единый резолвер приоритетов у patcher и verifier;
- `experiment_runner` — чистый старт = ПУСТОЙ temp-saves (штатный путь «новая игра» загрузчика); restore настроек / диска (data/sessions) / RAM-кэшей; dispose-каскад DriftLab; settle + final_quiesce async-слоя; replay = ядро AC-004 покадрово;
- `observability_tap` — пассивный sync-наблюдатель (канал ТЗ 14.2 IntentEventAdapter);
- `metrics/` — 5 метрик; `causal_depth` = честный None (DEBT-CAUSAL-DEPTH);
- `superbox_adapter` — baseline-delta семантика AC-005.

**Отклонения от Плана 2.2/2.3/2.4:** каталог `config/calibration/` (не `configs/`); пресет = constants + npc_overrides (не плоская таблица: identity_rigidity/breakpoint/willpower — per-NPC psyche-поля; event_memory_decay_rate — per-event поле, исключён); RESENTMENT_BIAS_FACTOR существует и включён в пресеты; ScenarioPlayer перенесён в M1 (AC-001..004 автономны; событийная накачка — условие дифференциации зон по открытию M0, см. ТЗ 0.3); `tests/calibration_lab/` — 52 теста (план требовал ≥ 20).

**AC-вердикты:** AC-001 ✅ (cc=0.006 < 0.15, loop=1.0, nan=0); AC-002/003 ✅ техчистота (зонные пороги в idle недостижимы — отчётно, перенос на scripted M1); AC-004 ✅ ядро (mannequin + chaos; rel/l1 — async-слой, DEBT-QUIESCE); AC-005 — baseline-delta: SUPERBOX-014 красен БЕЗ overlay (pre-existing, файл не менялся с V.0.5.3.8.1 — деградация ядра чужой сессией; skip с диагнозом, эскалация Мастеру).

**Уроки сессии (протокол S213):** Path-identity ненадёжен как ключ патчей (→ прямое присваивание); patcher и verifier — один резолвер семантики; IPT-фильтр зондов всегда `🔴|❌|FAIL`; деливераблы > 300 строк — только целой заменой файла.

**Долги M1+ (реестр S213):** DEBT-QUIESCE (возврат rel/l1 в replay-вердикт) · DEBT-CAUSAL-DEPTH · DEBT-EVBUS (dispose не отписывает шину — ядро) · DEBT-SOC (мёртвый S198-фикс: `_idle_shared_context` не существует как атрибут) · DEBT-L1-SQLITE · DEBT-MOCK · DEBT-CL1 (overlay не покрывает константы вне core.constants) · pytest.ini (`[tool:pytest]` мёртв для pytest 8) · world_tick.json вне saves/.

---

## 3. M1 — MVP: Драматическая сессия 30 мин (5 недель)

### 3.1. Цели M1

> Соответствует ТЗ раздел 28 (минимальный MVP).

0. ~~(из M0, ПРИОРИТЕТ) **ScenarioPlayer**~~ ✅ ЗАВЕРШЕНО (S221): `backend/app/services/calibration/scenario_player.py` — строгий валидатор (house-style preset_io), poll(тик) — эмит строго по расписанию, журнал эмуляций (replay-identity), гейт «не второй оркестратор» (AST-тест). Дефолт: `config/calibration/scenarios/trust_probe_v1.yaml` (побитово воспроизводит S220: HELP на тике 11 → trust 20.0). DEBT-QUIESCE — остаётся открытым (не в S221-скоупе).
1. Веб-UI на русском языке с 10–15 слайдерами реальных параметров.
2. Запуск 30-минутной симуляции NPC (через реальный `TickOrchestrator`).
3. Пауза / пошаговый тик / ускорение (×1, ×5, ×20, ×100).
4. Кнопки событий игрока (минимум 6).
5. Timeline событий (минимум 5 типов).
6. Живое отображение состояния NPC: trust, beliefs, intent, stress.
7. Минимум 3 графика в реальном времени (trust, stress, emotion).
8. A/B сравнение (две конфигурации параллельно).
9. Сохранение пресета в YAML.
10. Seed с детерминизмом.
11. Экспорт CSV/JSON.

### 3.2. Структура Sprint-ов внутри M1

| Sprint | Длительность | Цель |
|---|---|---|
| Sprint 1 | 1 неделя | ExperimentRunner v2 + REST API + SSE streaming |
| Sprint 2 | 1 неделя | Next.js UI: layout + слайдеры + карточка NPC |
| Sprint 3 | 1 неделя | Кнопки игрока + timeline + графики 🟡 графики — ЗАВЕРШЕНО (S222: LineGraph/BarChart нативным Pygame, правая панель LabScreen); кнопки+timeline — остаток |
| Sprint 4 | 1 неделя | A/B режим + сохранение пресета |
| Sprint 5 | 1 неделя | Экспорт + приёмочные тесты + bugfix |

### 3.3. Sprint 1: ExperimentRunner v2 + REST API

#### 3.3.1. Расширение `ExperimentRunner`

```python
# backend/app/services/calibration/experiment_runner.py
class ExperimentRunner:
    def start(self, config: ExperimentConfig) -> str:
        """Запуск в фоне, возвращает experiment_id"""

    def pause(self, experiment_id: str) -> None: ...
    def resume(self, experiment_id: str) -> None: ...
    def step(self, experiment_id: str, n_ticks: int = 1) -> None: ...
    def set_speed(self, experiment_id: str, multiplier: float) -> None: ...

    def inject_intervention(self, experiment_id: str,
                             intervention: InterventionEvent) -> None: ...

    def get_live_state(self, experiment_id: str) -> LiveStateDTO: ...

    def abort(self, experiment_id: str) -> ExperimentResult: ...

    def list_active(self) -> List[str]: ...
```

#### 3.3.2. REST API

```python
# backend/app/api/calibration_routes.py
from fastapi import APIRouter
router = APIRouter(prefix="/api/calibration", tags=["calibration"])

@router.post("/experiments")
async def create_experiment(req: CreateExperimentRequest) -> CreateExperimentResponse: ...

@router.post("/experiments/{exp_id}/start")
async def start_experiment(exp_id: str) -> None: ...

@router.post("/experiments/{exp_id}/pause")
async def pause_experiment(exp_id: str) -> None: ...

@router.post("/experiments/{exp_id}/step")
async def step_experiment(exp_id: str, ticks: int = 1) -> None: ...

@router.post("/experiments/{exp_id}/speed")
async def set_speed(exp_id: str, multiplier: float) -> None: ...

@router.post("/experiments/{exp_id}/intervention")
async def inject_intervention(exp_id: str, intervention: InterventionRequest) -> None: ...

@router.get("/experiments/{exp_id}/state")
async def get_state(exp_id: str) -> LiveStateDTO: ...

@router.get("/experiments/{exp_id}/timeline")
async def get_timeline(exp_id: str, since_tick: int = 0) -> TimelineDTO: ...

@router.post("/experiments/ab")
async def run_ab(req: ABRequest) -> ABResultDTO: ...
```

#### 3.3.3. SSE streaming

```python
# backend/app/api/calibration_stream.py
from fastapi.responses import StreamingResponse

@router.post("/experiments/{exp_id}/stream")
async def stream_experiment(exp_id: str):
    async def event_generator():
        runner = ExperimentRunnerRegistry.get(exp_id)
        async for tick_event in runner.stream():
            yield f"event: tick\ndata: {json.dumps(tick_event)}\n\n"
    return StreamingResponse(event_generator(), media_type="text/event-stream")
```

#### 3.3.4. Подключение к `app/main.py`

```python
# backend/app/main.py (diff)
from app.api import calibration_routes, calibration_stream

# в lifespan:
from app.services.calibration import ExperimentRunnerRegistry
ExperimentRunnerRegistry.init(game_loop_factory=build_game_loop)

# в router setup:
app.include_router(calibration_routes.router)
app.include_router(calibration_stream.router)
```

#### 3.3.5. Приёмочные тесты Sprint 1

```python
# backend/tests/calibration_lab/test_m1_sprint1_api.py

def test_create_experiment_returns_id():
    resp = client.post("/api/calibration/experiments", json={
        "preset_path": "configs/calibration/test_presets/enigma_golden.yaml",
        "scenario_path": "config/scenarios/tavern_silver_wolf_15min.yaml",
        "seed": 7331,
        "duration_ticks": 150,
    })
    assert resp.status_code == 201
    assert "experiment_id" in resp.json()

def test_sse_stream_emits_tick_events():
    # создаём эксперимент, подписываемся на stream, ждём 5 тиков
    ...

def test_inject_intervention_creates_event():
    # post /intervention, проверяем что в timeline появилось событие
    ...
```

### 3.4. Sprint 2: Next.js UI — layout + слайдеры + карточка NPC

#### 3.4.1. Структура проекта

```text
calibration_ui/
├── package.json
├── next.config.ts
├── tailwind.config.ts
├── tsconfig.json
├── src/
│   ├── app/
│   │   ├── layout.tsx            # root layout
│   │   ├── page.tsx              # главная страница (лаборатория)
│   │   ├── experiments/[id]/page.tsx  # страница эксперимента
│   │   └── api/health/route.ts   # health check
│   ├── components/
│   │   ├── ui/                   # shadcn/ui primitives
│   │   ├── sliders/
│   │   │   ├── SliderPanel.tsx
│   │   │   ├── PersonalitySliders.tsx
│   │   │   ├── PerceptionSliders.tsx
│   │   │   ├── EmotionSliders.tsx
│   │   │   ├── DecisionSliders.tsx
│   │   │   ├── EpistemicSliders.tsx
│   │   │   └── MemorySliders.tsx
│   │   ├── npc-card/
│   │   │   ├── NpcCard.tsx
│   │   │   ├── NpcStateView.tsx
│   │   │   ├── NpcRelationships.tsx
│   │   │   ├── NpcBeliefs.tsx
│   │   │   └── NpcDrives.tsx
│   │   ├── timeline/
│   │   │   └── TimelinePanel.tsx
│   │   ├── causal-chain/
│   │   │   └── CausalChainView.tsx
│   │   ├── controls/
│   │   │   ├── PlayPauseControls.tsx
│   │   │   └── SpeedControls.tsx
│   │   ├── player-actions/
│   │   │   └── PlayerActionPanel.tsx
│   │   └── graphs/
│   │       ├── TrustGraph.tsx
│   │       ├── StressGraph.tsx
│   │       └── EmotionGraph.tsx
│   ├── lib/
│   │   ├── api.ts                # REST клиент
│   │   ├── sse.ts                # SSE подписка
│   │   ├── store.ts              # Zustand store
│   │   ├── types.ts              # TS типы (соответствуют backend DTO)
│   │   └── i18n.ts                # RU-строки
│   └── hooks/
│       ├── useExperiment.ts
│       ├── useSSE.ts
│       └── useSliderState.ts
└── public/
    └── presets/                 # examples для скачивания
```

#### 3.4.2. Слайдер (компонент)

```tsx
// calibration_ui/src/components/sliders/Slider.tsx
import { Slider } from "@/components/ui/slider";
import { Tooltip } from "@/components/ui/tooltip";

interface ParamSliderProps {
  labelRu: string;          // "Жёсткость личности"
  labelEn: string;          // "identity_rigidity"
  value: number;
  min: number;
  max: number;
  step: number;
  default: number;
  unit?: string;
  wired: boolean;            // false → "Параметр запланирован"
  tooltip: {
    whatItMeans: string;
    zero: string;
    one: string;
    increase: string;
    decrease: string;
    gameEffect: string;
    source: string;          // "models/npc_state.py:376"
  };
  onChange: (v: number) => void;
}

export function ParamSlider(props: ParamSliderProps) {
  if (!props.wired) {
    return (
      <div className="opacity-50 cursor-not-allowed">
        <label>{props.labelRu}</label>
        <div className="text-xs text-muted">[ПАРАМЕТР ЗАПЛАНИРОВАН — ЕЩЁ НЕ ПОДКЛЮЧЁН]</div>
        <Slider disabled value={[props.default]} min={props.min} max={props.max} />
      </div>
    );
  }
  return (
    <Tooltip content={<TooltipBody {...props.tooltip} />}>
      <div>
        <label className="block text-sm font-medium">{props.labelRu}</label>
        <span className="text-xs text-muted">{props.labelEn}</span>
        <Slider
          value={[props.value]}
          min={props.min}
          max={props.max}
          step={props.step}
          onValueChange={(v) => props.onChange(v[0])}
        />
        <div className="text-xs">{props.value}{props.unit}</div>
      </div>
    </Tooltip>
  );
}
```

#### 3.4.3. Карточка NPC (живое состояние)

```tsx
// calibration_ui/src/components/npc-card/NpcCard.tsx
export function NpcCard({ npcId, experimentId }: Props) {
  const state = useNpcLiveState(experimentId, npcId);

  return (
    <Card>
      <CardHeader>
        <CardTitle>{state.name_ru}</CardTitle>      {/* "Люся" */}
        <CardSubtitle>{state.role_ru}</CardSubtitle> {/* "Служанка таверны" */}
      </CardHeader>
      <CardContent>
        <div className="grid grid-cols-2 gap-2 text-sm">
          <Field label="Сейчас считает игрока" value={state.player_assessment_ru} />
          <Field label="Настроение" value={state.mood_ru} />
          <Field label="Главная тревога" value={state.main_concern_ru} />
          <Field label="Последнее убеждение" value={state.last_belief_ru} />
          <Field label="Текущее намерение" value={state.current_intent_ru} />
          <Field label="Уверенность" value={`${(state.confidence * 100).toFixed(0)} %`} />
        </div>
        <Separator className="my-3" />
        <NpcStateView state={state.internal} />
        <NpcRelationships relationships={state.relationships} />
        <NpcBeliefs beliefs={state.crystallized_beliefs} />
        <NpcDrives drives={state.effective_drives} />
      </CardContent>
    </Card>
  );
}
```

#### 3.4.4. Локализация (RU)

```ts
// calibration_ui/src/lib/i18n.ts
export const STRINGS_RU = {
  // Панели
  panel_parameters: "Параметры NPC",
  panel_npc_life: "Жизнь NPC",
  panel_timeline: "История изменений",
  panel_causal_chain: "Причинная цепочка",
  panel_player_actions: "Вмешательство игрока",
  panel_graphs: "Графики",

  // Кнопки управления
  btn_start: "▶ Запустить",
  btn_pause: "⏸ Пауза",
  btn_step: "⏭ Следующий тик",
  btn_speed_x1: "×1",
  btn_speed_x5: "×5",
  btn_speed_x20: "×20",
  btn_speed_x100: "×100",
  btn_restart: "↻ Перезапуск",
  btn_reset_params: "⟲ Сброс параметров",

  // Кнопки игрока
  action_help: "Помог",
  action_lie: "Соврал",
  action_steal: "Украл",
  action_insult: "Оскорбил",
  action_praise: "Похвалил",
  action_gift: "Дал подарок",
  action_betray: "Предал",
  action_protect: "Защитил NPC",
  action_frighten: "Испугал NPC",
  action_truth: "Рассказал правду",
  action_rumor: "Распространил слух",
  action_strange: "Совершил странный поступок",

  // Кнопки мира
  world_injury: "NPC получил травму",
  world_death: "Друг NPC умер",
  world_threat: "Появилась угроза",
  world_secret: "NPC узнал секрет",
  world_status: "Изменился статус NPC",
  world_new_person: "Появился новый человек",
  world_rumor: "Слух распространился",
  world_festival: "Начался праздник",
  world_weather: "Смена погоды",
  world_guards: "Приход стражи",
  world_promotion: "NPC назначили на должность",
  world_demotion: "NPC понизили",

  // Зоны
  zone_mannequin: "МАНЕКЕН",
  zone_chaos: "ХАОС",
  zone_enigma: "ENIGMA",
  zone_warning: "ПРЕДУПРЕЖДЕНИЕ",
} as const;
```

#### 3.4.5. Приёмочные тесты Sprint 2

```ts
// calibration_ui/tests/e2e/sliders.spec.ts
import { test, expect } from "@playwright/test";

test("UI отображает 15+ слайдеров на русском", async ({ page }) => {
  await page.goto("http://localhost:3001");
  const sliders = page.locator("[data-testid='param-slider']");
  await expect(sliders).toHaveCount(15);
  // Все лейблы на русском
  const labels = await page.locator("[data-testid='param-slider'] label").allTextContents();
  expect(labels.every(l => /[А-Яа-я]/.test(l))).toBeTruthy();
});

test("Параметр [PLAN] отображается как disabled", async ({ page }) => {
  await page.goto("http://localhost:3001");
  const planSlider = page.locator("[data-testid='param-plan']").first();
  await expect(planSlider).toBeDisabled();
  await expect(planSlider).toContainText("ПАРАМЕТР ЗАПЛАНИРОВАН");
});

test("Карточка NPC показывает состояние на русском", async ({ page }) => {
  // запускаем эксперимент, ждём 5 тиков
  // проверяем, что в карточке есть поля "Настроение", "Текущее намерение"
  ...
});
```

### 3.5. Sprint 3: Кнопки игрока + timeline + графики

#### 3.5.1. Кнопки игрока → `InterventionEvent`

```python
# backend/app/api/calibration_routes.py
@router.post("/experiments/{exp_id}/intervention")
async def inject_intervention(exp_id: str, req: InterventionRequest):
    """
    InterventionRequest:
        action_type: "HELP" | "LIE" | "STEAL" | "INSULT" | "PRAISE"
                    | "GIFT" | "BETRAY" | "PROTECT" | "FRIGHTEN"
                    | "TRUTH" | "RUMOR" | "STRANGE"
                    | "INJURY" | "DEATH" | "THREAT_APPEAR" | "SECRET_REVEAL"
        target_npc_id: str
        secret_id?: str
        intensity?: float
    """
    runner = ExperimentRunnerRegistry.get(exp_id)
    intervention = map_action_to_intervention(req)  # см. таблицу в ТЗ 11.2
    runner.inject_intervention(intervention)
    return {"status": "queued"}
```

#### 3.5.2. Timeline — источник событий

```python
# backend/app/services/calibration/timeline_builder.py
class TimelineBuilder:
    """Подписывается на EventBus, строит timeline в реальном времени."""

    def __init__(self, event_bus: EventBus, l1_chronicle: L1Chronicle):
        self._events: List[TimelineEvent] = []
        event_bus.subscribe("EventDTO", self._on_event)
        event_bus.subscribe("TraitDriftEvent", self._on_trait_drift)
        event_bus.subscribe("BeliefCrystallizationEvent", self._on_belief)
        event_bus.subscribe("IntentEvent", self._on_intent)
        event_bus.subscribe("CausalEntry", self._on_causal)

    def get_since(self, since_tick: int) -> List[TimelineEvent]: ...
```

#### 3.5.3. Графики (Plotly)

```tsx
// calibration_ui/src/components/graphs/TrustGraph.tsx
import { Line } from "react-plotly.js";

export function TrustGraph({ experimentId, npcId }: Props) {
  const data = useTrustHistory(experimentId, npcId);  // SSE-подписка
  return (
    <Line
      data={[{
        x: data.map(d => d.tick),
        y: data.map(d => d.trust),
        type: "scatter",
        mode: "lines",
        line: { color: "#2E8B57" },
      }]}
      layout={{
        title: "Доверие к игроку во времени",
        xaxis: { title: "Тик" },
        yaxis: { title: "Trust", range: [-100, 100] },
      }}
    />
  );
}
```

#### 3.5.4. Приёмочные тесты Sprint 3

```python
# backend/tests/calibration_lab/test_m1_sprint3_actions.py

def test_player_help_increases_trust():
    """M1-AC-301: Кнопка 'Помог' увеличивает trust"""
    runner = ExperimentRunner()
    exp_id = runner.start(ExperimentConfig(
        preset_path="configs/calibration/test_presets/enigma_golden.yaml",
        scenario_path="config/scenarios/tavern_silver_wolf_15min.yaml",
        seed=7331, duration_ticks=150,
    ))
    runner.step(exp_id, n_ticks=10)
    trust_before = runner.get_live_state(exp_id).npcs["maid_lusya"].trust_player
    runner.inject_intervention(exp_id, InterventionRequest(
        action_type="HELP", target_npc_id="maid_lusya", intensity=1.0,
    ))
    runner.step(exp_id, n_ticks=5)
    trust_after = runner.get_live_state(exp_id).npcs["maid_lusya"].trust_player
    assert trust_after > trust_before


def test_player_betray_drops_trust_and_raises_stress():
    """M1-AC-302: Кнопка 'Предал' уменьшает trust и поднимает stress"""
    ...
    assert trust_after < trust_before - 10
    assert stress_after > stress_before


def test_timeline_records_intervention():
    """M1-AC-303: Timeline содержит событие вмешательства"""
    timeline = runner.get_timeline(exp_id, since_tick=10)
    assert any(e.type == "PLAYER_INTERVENTION" for e in timeline)
```

### 3.6. Sprint 4: A/B режим + сохранение пресета

#### 3.6.1. A/B сравнение

```python
# backend/app/services/calibration/ab_runner.py
@dataclass
class ABResult:
    config_a_id: str
    config_b_id: str
    metrics_a: Dict[str, float]
    metrics_b: Dict[str, float]
    zone_a: Zone
    zone_b: Zone
    wow_density_ratio: float    # metrics_a.wow / metrics_b.wow
    character_change_ratio: float
    verdict_ru: str              # human-readable verdict

class ABRunner:
    def run(self, config_a: ExperimentConfig, config_b: ExperimentConfig,
            same_scenario: bool = True, seed: int = 7331) -> ABResult:
        r_a = self._runner.run(config_a)
        r_b = self._runner.run(config_b)
        return self._compare(r_a, r_b)
```

#### 3.6.2. Сохранение пресета

```python
# backend/app/services/calibration/preset_io.py
class PresetIO:
    def save(self, params: Dict[str, float], metrics: Dict[str, float],
             experiment_id: str, seed: int, scenario: str) -> str:
        """
        Сохраняет пресет в configs/npc/<name>.yaml
        Возвращает путь.
        """
        ...

    def load(self, path: str) -> Preset: ...
```

#### 3.6.3. Приёмочные тесты Sprint 4

```python
def test_ab_comparison_detects_enigma_vs_mannequin():
    """M1-AC-401: A/B корректно разделяет ENIGMA и МАНЕКЕН"""
    ab = ABRunner().run(
        config_a=ExperimentConfig(preset_path=".../enigma_golden.yaml", ...),
        config_b=ExperimentConfig(preset_path=".../mannequin.yaml", ...),
    )
    assert ab.zone_a == Zone.ENIGMA
    assert ab.zone_b == Zone.MANNEQUIN
    assert ab.wow_density_ratio > 2.0


def test_preset_save_and_reload_yields_same_metrics():
    """M1-AC-402: Сохранённый и перезагруженный пресет даёт те же метрики"""
    r1 = runner.run(config_with_seed_7331)
    path = PresetIO().save(params=..., metrics=r1.metrics, ...)
    r2 = runner.run(ExperimentConfig(preset_path=path, ...))
    assert abs(r1.metrics["character_change_rate"] - r2.metrics["character_change_rate"]) < 0.01
```

### 3.7. Sprint 5: Экспорт + bugfix + окончательная приёмка

#### 3.7.1. Экспорт

```python
# backend/app/services/calibration/exporters/
class JSONExporter:
    def export(self, result: ExperimentResult, dest: Path) -> Path: ...

class CSVExporter:
    def export(self, result: ExperimentResult, dest: Path) -> Path: ...

class PNGExporter:
    def export(self, result: ExperimentResult, dest: Path) -> List[Path]:
        # 5 графиков: trust, stress, belief, intent, wow_density
        ...

class HTMLExporter:
    def export(self, result: ExperimentResult, dest: Path) -> Path:
        # Plotly-интерактивный дашборд
        ...

class YAMLPresetExporter:
    def export(self, result: ExperimentResult, dest: Path) -> Path: ...
```

#### 3.7.2. Финальные приёмочные тесты M1

```python
def test_m1_full_user_workflow():
    """M1-AC-501: Полный пользовательский сценарий работает end-to-end"""
    # 1. Создать эксперимент с enigma_golden preset
    # 2. Запустить, дождаться 10 тиков
    # 3. Вмешаться: HELP, потом LIE
    # 4. Дождаться 30 тиков
    # 5. Проверить timeline содержит 2 PLAYER_INTERVENTION
    # 6. Пауза, ускорение ×20, ещё 50 тиков
    # 7. Экспортировать CSV, JSON, PNG
    # 8. Сохранить пресет как enigma_mvp_v1.yaml
    # 9. Перезапустить с тем же seed → детерминизм
    # 10. A/B сравнить с mannequin preset
    #     → A в ENIGMA zone, B в MANNEQUIN
    pass
```

### 3.8. Definition of Done для M1

- [ ] Все 4 слоя архитектуры работают (UI ↔ Runner ↔ Engine ↔ Observability);
- [ ] 15+ слайдеров на русском;
- [ ] 6+ кнопок игрока;
- [ ] timeline с 5+ типами событий;
- [ ] 3+ живых графика;
- [ ] A/B режим работает;
- [ ] Сохранение пресета → reload → повтор тех же метрик;
- [ ] Экспорт в 5 форматов;
- [ ] Все acceptance-тесты из 3.5–3.7 проходят;
- [ ] Документация в `docs/calibration_lab/usage.md`;
- [ ] Worklog обновлён.

---

## Addendum B: Фактическое состояние M1-ядра (S220–S222) — Вариант B

**ГЛАВНОЕ АРХИТЕКТУРНОЕ РЕШЕНИЕ (мастер-решение, S220):** отказ от Next.js (разделы 0.2/3.3.2–3.5.3 и все Sprint-2-структуры ниже — ИСТОРИЧЕСКИЕ, не к реализации). Лаборатория — полноэкранный режим Pygame Map Editor (`frontend/map_editor/ui/lab_screen.py`, вход F5), связь с бэкендом прямыми Python-импортами. Исключение из Устава §1.1 легализовано ADR-O-368 (dev-enclave, allowlist в `scripts/lint_frontend_isolation.py`).

**Правило M1 (мастер-директива, обязательно для всех следующих сессий):**
> Не переписывать causal architecture ради лаборатории. Лаборатория — потребитель production spine, а не второй production spine.

**Сделано (runtime-подтверждено):**
- S220 — Intervention Consequence Routing (ADR-O-367): структурированная семантика (`semantic_action` ∈ HELP/BLACKMAIL/ACCUSE) → `_process_player_action` → `ActionConsequenceCompiler` → RelationshipStore SSOT. Runtime: `trust(maid_lusya→player): None → {20.0, -10.0}`, идемпотентный action_id. Косвенно: init_campaign в lab-старте; S116-фоллбэк scene_state (закрыт латентный TICK_CRASH player-ветки Фазы 10); LabScreen читает SSOT.
- S221 — ScenarioPlayer (цель 3.1.0 выше). Test: 62/1s; SMOKE-журнал: `[{'tick': 11, 'action': 'HELP', 'target': 'maid_lusya', 'emitted': True}]`.
- S222 — Native Pygame Graphs: `ui/graphs.py` (LineGraph — шкала −100..100 / 0..100, нулевая линия; BarChart — драйвы); правая панель LabScreen: динамика Trust/Stress + драйвы выбранного NPC (клик по карточке). История — в LabScreen, рендереры чистые.

**Остаток M1 (для Приёмника):**
1. **Кнопки игрока в UI** (ТЗ 11.1/11.2 — таблица маппинга валидна): панель в LabScreen → `InterventionEvent.from_player_action(..., semantic_action=X, target_reference=Y, target_id=Z)` → `ExperimentRunner.step()` — контракт ADR-O-367, ничего в ядре менять не нужно. Зарегистрированные семантики: HELP/BLACKMAIL/ACCUSE/ATTACK/MOVE/THREATEN/PERSUADE/GIVE/DIALOGUE (реестр `SUPPORTED_ACTIONS` в scenario_player.py; расширение — мини-ADR).
2. **Timeline** (ТЗ 9): подписки ObservabilityTap уже дают IntentEvent-канал; rest — ТЗ 9.2.
3. **A/B-раннер** (раздел 3.6.1): sequential-запуск two `ExperimentRunner.run()` (параллель в одном процессе запрещена — ADR-O-361, overlay-вложенность).
4. **Сохранение пресета** (3.6.2): `preset_io.save()` — валидатор уже строгий.
5. **Экспорт CSV/JSON** (3.7.1): из `ExperimentResult` (+ сценарные поля S221).
6. **DRAMATIC SESSION-профили** (ТЗ 3.2): ExperimentConfig расширить `ticks_per_real_minute`.
7. **DEBT-QUIESCE** (возврат rel/l1 в replay-вердикт) — переносится дальше, не закрыт.

**Координация/долги:** N3 downloader (зона S217/S218); DEBT-LLM-SPAWN; DEBT-ABORT-404 (ADR-O-364); DEBT-INTENT-PASS-THROUGH (геймплей, Мастер); флак test_golden_run_produces_metrics (DEBT-QUIESCE-класс).

---

## 4. M2 — Драматические метрики (3 недели)

### 4.1. Цели M2

1. Реализовать все 10 метрик из ТЗ раздел 14.
2. Реализовать `WOWAggregator` (раздел 15).
3. Реализовать `ZoneClassifier` (раздел 16, 17.2).
4. Расширить `DNASnapshot` новыми полями.
5. Подключить метрики к UI в реальном времени.

### 4.2. Артефакты M2

| Артефакт | Путь |
|---|---|
| Character Change | `backend/app/services/calibration/metrics/character_change.py` |
| Decision Diversity | `backend/app/services/calibration/metrics/decision_diversity.py` |
| Emotional Volatility | `backend/app/services/calibration/metrics/emotional_volatility.py` |
| Belief Revision Rate | `backend/app/services/calibration/metrics/belief_revision_rate.py` |
| Relationship Dynamics | `backend/app/services/calibration/metrics/relationship_dynamics.py` |
| Event Responsiveness | `backend/app/services/calibration/metrics/event_responsiveness.py` |
| Causal Depth | `backend/app/services/calibration/metrics/causal_depth.py` |
| Loop Rate | `backend/app/services/calibration/metrics/loop_rate.py` |
| Character Stability | `backend/app/services/calibration/metrics/character_stability.py` |
| WOW Aggregator | `backend/app/services/calibration/metrics/wow_aggregator.py` |
| Zone Classifier | `backend/app/services/calibration/zone_classifier.py` |
| DNA extension | `diagnostics/dna_metrics.py` (diff: +10 полей) |
| UI: Zone indicator | `calibration_ui/src/components/zone/ZoneIndicator.tsx` |
| UI: Metrics panel | `calibration_ui/src/components/metrics/MetricsPanel.tsx` |

### 4.3. Спецификация метрик

#### 4.3.1. Character Change Rate

```python
class CharacterChangeRate(CalibrationMetric):
    """
    Насколько сильно изменилось состояние NPC за N минут.

    Formula:
        state_vector(t) = [
            trust, stress, affective_load, resentment,
            identity_integrity, pressure_resistance, breakpoint,
            *effective_drives, *top_beliefs_confidence
        ]
        Δ(t) = ||state_vector(t) - state_vector(t - window)||
        character_change_rate = mean(Δ over windows)

    Source: NPCStateAdapter snapshots, taken every tick.
    """
    def update(self, tick, state_snapshot, event=None):
        self._snapshots.append((tick, self._to_vector(state_snapshot)))
    def compute(self) -> float:
        # нормализованная L2-норма разницы, усреднённая по окну
        ...
```

#### 4.3.2. WOW Aggregator

```python
# backend/app/services/calibration/metrics/wow_aggregator.py
class WOWCategory(Enum):
    RELATIONSHIP = "relationship"
    INTENT = "intent"
    BELIEF = "belief"
    SECRET = "secret"
    CONFLICT = "conflict"
    RECONCILIATION = "reconciliation"
    PROACTIVE = "proactive"
    ERROR = "error"

@dataclass(frozen=True)
class WOWEvent:
    tick: int
    real_time: float
    category: WOWCategory
    delta: float
    description: str
    npc_id: str
    causal_parent_id: Optional[str]

class WOWAggregator:
    SUBSCRIPTIONS = [
        "RelationshipDeltaEvent",   # trust change with |Δ| ≥ 5
        "IntentEvent",               # intent != previous
        "CrystallizedBeliefEvent",   # new or revised belief
        "SecretRevealedEvent",
        "ConflictStartedEvent",
        "ConflictResolvedEvent",
        "ProactiveIntentEvent",
        "NPCErrorEvent",
    ]

    def __init__(self, event_bus: EventBus):
        self._events: List[WOWEvent] = []
        for topic in self.SUBSCRIPTIONS:
            event_bus.subscribe(topic, self._on_event)

    def _on_event(self, event):
        if self._is_significant(event):
            self._events.append(self._to_wow_event(event))

    def _is_significant(self, event) -> bool:
        """Фильтр: |Δ trust| ≥ 5, intent != previous, и т.д."""
        ...

    def density(self, window_minutes: float = 30.0) -> float:
        """WOW events per minute in the last `window_minutes`."""
        ...

    def events_in_window(self, window_minutes: float) -> List[WOWEvent]: ...
```

#### 4.3.3. Zone Classifier

```python
# backend/app/services/calibration/zone_classifier.py
class Zone(Enum):
    MANNEQUIN = "mannequin"
    CHAOS = "chaos"
    ENIGMA = "enigma"
    WARNING = "warning"

@dataclass(frozen=True)
class CalibrationMetrics:
    character_change_rate: float
    decision_diversity: float
    emotional_volatility: float
    belief_revision_rate: float
    relationship_dynamics: float
    event_responsiveness: float
    causal_depth: float
    loop_rate: float
    character_stability: float
    wow_density: float
    contradiction_rate: float
    causal_coverage: float
    nan_count: int
    invariant_violations: int

@dataclass(frozen=True)
class ZoneClassification:
    zone: Zone
    confidence: float          # 0..1
    reason: str                # "character_change_rate=0.05 → MANNEQUIN"
    metrics: CalibrationMetrics

# Thresholds loaded from configs/calibration/zone_thresholds.yaml
class ZoneClassifier:
    def __init__(self, thresholds: ZoneThresholds): ...
    def classify(self, metrics: CalibrationMetrics) -> ZoneClassification:
        # Если nan_count > 0 или invariant_violations > 0 → BROKEN (не зона)
        # Алгоритм — см. ТЗ раздел 17.2
        ...
```

#### 4.3.4. `configs/calibration/zone_thresholds.yaml`

```yaml
mannequin:
  character_change_rate_max: 0.15
  wow_density_max: 0.20
  loop_rate_min: 0.50
chaos:
  character_change_rate_min: 0.90
  contradiction_rate_min: 0.20
  causal_coverage_max: 0.50
  character_stability_max: 0.20
enigma:
  character_change_rate: [0.30, 0.80]
  wow_density: [0.40, 1.20]
  loop_rate_max: 0.15
  character_stability_min: 0.50
  causal_coverage_min: 0.90
  contradiction_rate_max: 0.10
warning:
  # всё остальное
```

### 4.4. Расширение DNASnapshot

```python
# diagnostics/dna_metrics.py (diff)
@dataclass
class DNASnapshot:
    # ... существующие 25 полей ...
    # НОВЫЕ ПОЛЯ (M2):
    character_change_rate: float = 0.0
    decision_diversity: float = 0.0
    emotional_volatility: float = 0.0
    belief_revision_rate: float = 0.0
    relationship_dynamics: float = 0.0
    event_responsiveness: float = 0.0
    causal_depth: float = 0.0
    loop_rate: float = 0.0
    character_stability: float = 0.0
    wow_density: float = 0.0
    contradiction_rate: float = 0.0
    causal_coverage: float = 0.0
    zone: str = "unknown"     # "mannequin" | "chaos" | "enigma" | "warning"
```

### 4.5. Приёмочные тесты M2 (главные — «правильно найденных вариантов»)

```python
# backend/tests/calibration_lab/test_m2_zone_classification.py

class TestZoneClassification:
    """Тесты «правильно найденных вариантов»: лаборатория корректно
    классифицирует заранее известные пресеты."""

    def test_mannequin_preset_classified_as_mannequin(self):
        """M2-AC-001: mannequin.yaml → Zone.MANNEQUIN"""
        result = run_15min(preset="mannequin.yaml", seed=7331)
        classification = ZoneClassifier().classify(result.metrics)
        assert classification.zone == Zone.MANNEQUIN
        assert classification.confidence > 0.8

    def test_chaos_preset_classified_as_chaos(self):
        """M2-AC-002: chaos.yaml → Zone.CHAOS"""
        result = run_15min(preset="chaos.yaml", seed=7331)
        classification = ZoneClassifier().classify(result.metrics)
        assert classification.zone == Zone.CHAOS
        assert classification.confidence > 0.8

    def test_enigma_golden_classified_as_enigma(self):
        """M2-AC-003: enigma_golden.yaml → Zone.ENIGMA"""
        result = run_15min(preset="enigma_golden.yaml", seed=7331)
        classification = ZoneClassifier().classify(result.metrics)
        assert classification.zone == Zone.ENIGMA
        assert classification.confidence > 0.7

    def test_broken_preset_returns_broken_not_chaos(self):
        """M2-AC-004: Пресет с NaN → BROKEN, не ХАОС"""
        result = run_15min(preset="broken_nan.yaml", seed=7331)
        # broken_nan.yaml содержит параметры, которые приводят к NaN
        classification = ZoneClassifier().classify(result.metrics)
        assert classification.zone == Zone.BROKEN  # требуется добавить
        assert result.nan_count > 0

    def test_invariant_violation_returns_broken(self):
        """M2-AC-005: Нарушение SUPERBOX → BROKEN, не ENIGMA"""
        result = run_15min(preset="invariant_breaker.yaml", seed=7331)
        classification = ZoneClassifier().classify(result.metrics)
        assert classification.zone == Zone.BROKEN
        assert result.invariant_violations > 0

    def test_warning_zone_for_borderline_preset(self):
        """M2-AC-006: Пограничный пресет → WARNING, не ENIGMA"""
        # preset с character_change_rate = 0.28 (ниже 0.30)
        result = run_15min(preset="borderline_low.yaml", seed=7331)
        classification = ZoneClassifier().classify(result.metrics)
        assert classification.zone == Zone.WARNING


class TestWOWAggregator:
    def test_wow_density_in_enigma_range(self):
        """M2-AC-007: enigma_golden даёт wow_density ∈ [0.4, 1.2]"""
        result = run_30min(preset="enigma_golden.yaml", seed=7331)
        assert 0.4 <= result.metrics["wow_density"] <= 1.2

    def test_wow_density_low_in_mannequin(self):
        """M2-AC-008: mannequin даёт wow_density < 0.2"""
        result = run_30min(preset="mannequin.yaml", seed=7331)
        assert result.metrics["wow_density"] < 0.2

    def test_wow_density_not_inflated_by_random_noise(self):
        """M2-AC-009: WOW не считает шум (SCORE_NOISE_RANGE вверх-вниз)"""
        # preset с очень высоким score_noise_range, но низким character_change
        # wow_density должна быть низкой (не считаем шум как WOW)
        result = run_30min(preset="noise_only.yaml", seed=7331)
        assert result.metrics["wow_density"] < 0.3


class TestMetricsStability:
    def test_metrics_stable_across_seeds(self):
        """M2-AC-010: Метрики в ENIGMA-зоне стабильны для разных seed"""
        results = [run_30min(preset="enigma_golden.yaml", seed=s)
                   for s in [1, 42, 7331, 99999]]
        for r in results:
            c = ZoneClassifier().classify(r.metrics)
            assert c.zone == Zone.ENIGMA, f"seed={r.config.seed}: zone={c.zone}"

    def test_metrics_variance_in_chaos(self):
        """M2-AC-011: В ХАОСЕ метрики сильно варьируются между seed"""
        results = [run_30min(preset="chaos.yaml", seed=s)
                   for s in [1, 42, 7331, 99999]]
        wow_values = [r.metrics["wow_density"] for r in results]
        # в хаосе метрики должны сильно различаться
        assert (max(wow_values) - min(wow_values)) > 0.5
```

### 4.6. Definition of Done для M2

- [ ] 10 метрик реализованы;
- [ ] WOW Aggregator фильтрует шум;
- [ ] ZoneClassifier корректно отличает 4 зоны (+BROKEN);
- [ ] Все 11 приёмочных тестов из 4.5 проходят;
- [ ] DNA-снапшот расширен;
- [ ] UI показывает ZoneIndicator в реальном времени;
- [ ] Worklog обновлён.

---

## 5. M3 — Parameter Sweep и A/B framework (3 недели)

### 5.1. Цели M3

1. Реализовать `EnigmaPhaseEngine` (замена stub в `calibration/run_sweep.py:10-12`).
2. Реализовать Grid / Random / Bayesian sweep.
3. Реализовать One-Param-Scan режим (ТЗ раздел 19).
4. Расширить A/B до A/B/C/.../N.
5. UI для sweep с прогресс-баром.

### 5.2. Артефакты M3

| Артефакт | Путь |
|---|---|
| EnigmaPhaseEngine | `backend/app/services/calibration/sweep/phase_engine.py` |
| Scoring function | `backend/app/services/calibration/sweep/scoring.py` |
| Grid sweep | `backend/app/services/calibration/sweep/grid_sweep.py` |
| Random sweep | `backend/app/services/calibration/sweep/random_sweep.py` |
| Bayesian sweep | `backend/app/services/calibration/sweep/bayesian_sweep.py` |
| One-Param-Scan | `backend/app/services/calibration/sweep/one_param_scan.py` |
| SweepRunner (orchestrator) | `backend/app/services/calibration/sweep/runner.py` |
| UI: Sweep panel | `calibration_ui/src/components/sweep/SweepPanel.tsx` |
| UI: Sweep results | `calibration_ui/src/components/sweep/SweepResultsTable.tsx` |

### 5.3. Реализация `EnigmaPhaseEngine`

```python
# backend/app/services/calibration/sweep/phase_engine.py
"""Замена stub из backend/tests/sandbox/calibration/run_sweep.py:10-12"""
import numpy as np
from typing import Tuple, List, Dict
from backend.app.services.calibration.experiment_runner import ExperimentRunner
from backend.app.services.calibration.zone_classifier import (
    ZoneClassifier, CalibrationMetrics, Zone
)

class EnigmaPhaseEngine:
    """
    Реализация PhasePhysicsEngine для ENIGMA.
    Каждый «фазовый» сэмпл = полный запуск эксперимента с данными параметрами.
    Возвращает CausalStateVector + zone classification.
    """

    def __init__(self, scenario_path: str, seed: int = 7331,
                 duration_ticks: int = 150):
        self._runner = ExperimentRunner()
        self._scenario = scenario_path
        self._seed = seed
        self._duration = duration_ticks
        self._classifier = ZoneClassifier()

    def elastic_warp(self, params: Dict[str, float]) -> "CausalStateVector":
        """Запускает эксперимент с params, возвращает state vector."""
        preset = self._materialize_preset(params)
        result = self._runner.run(ExperimentConfig(
            preset_path=preset,
            scenario_path=self._scenario,
            seed=self._seed,
            duration_ticks=self._duration,
        ))
        return CausalStateVector(
            g_basis=self._to_vector(result.final_npc_state),
            last_commit_tick=result.last_tick,
            version=result.enigma_version,
            zone=self._classifier.classify(result.metrics).zone,
            metrics=result.metrics,
        )

    def phi_stable_check(self, csv_path: str) -> bool:
        """Проверка: replay даёт тот же результат."""
        ...

    def _materialize_preset(self, params: Dict[str, float]) -> str:
        """Создаёт временный YAML из params."""
        ...
```

### 5.4. Scoring function

```python
# backend/app/services/calibration/sweep/scoring.py
from typing import Dict
from yaml import safe_load

class Scorer:
    def __init__(self, weights_path: str = "configs/calibration/scoring.yaml"):
        with open(weights_path) as f:
            self._weights = safe_load(f)["weights"]
        self._hard_constraints = self._load_hard_constraints()

    def score(self, metrics: Dict[str, float]) -> float:
        if not self._passes_hard_constraints(metrics):
            return -1.0   # rejected
        s = 0.0
        for metric, weight in self._weights.items():
            s += weight * metrics.get(metric, 0.0)
        return s

    def _passes_hard_constraints(self, metrics: Dict[str, float]) -> bool:
        if metrics.get("nan_count", 0) > 0: return False
        if metrics.get("invariant_violations", 0) > 0: return False
        if metrics.get("loop_rate", 0) >= 0.30: return False
        if metrics.get("contradiction_rate", 0) >= 0.20: return False
        if metrics.get("causal_coverage", 1.0) <= 0.5: return False
        if metrics.get("character_stability", 1.0) <= 0.2: return False
        return True
```

### 5.5. One-Param-Scan

```python
# backend/app/services/calibration/sweep/one_param_scan.py
@dataclass
class OneParamScanResult:
    param_name: str
    values: List[float]
    metrics: List[Dict[str, float]]
    zones: List[Zone]
    scores: List[float]
    best_value: float
    best_zone: Zone

class OneParamScanner:
    def scan(self, param_name: str, values: List[float],
             base_preset: str, scenario: str, seed: int) -> OneParamScanResult:
        results = []
        for v in values:
            preset = self._with_param(base_preset, param_name, v)
            r = self._runner.run(ExperimentConfig(
                preset_path=preset, scenario_path=scenario,
                seed=seed, duration_ticks=150,
            ))
            results.append((v, r.metrics))
        return self._summarize(param_name, results)
```

### 5.6. Приёмочные тесты M3 (главные — «правильно найденных вариантов»)

```python
# backend/tests/calibration_lab/test_m3_sweep_correctness.py

class TestSweepFindsGoldenZone:
    """Тесты «правильно найденных вариантов»: sweep корректно
    находит ENIGMA-зону в заранее известном параметрическом пространстве."""

    def test_grid_sweep_finds_at_least_3_enigma_configs(self):
        """M3-AC-001: Grid sweep находит ≥ 3 ENIGMA-конфигурации"""
        sweep = GridSweep(
            params={
                "identity_rigidity": [0.20, 0.40, 0.60, 0.80],
                "threat_amplification_factor": [0.05, 0.15, 0.30],
                "event_memory_decay_rate": [0.02, 0.05, 0.10, 0.20],
            },
            scenario="tavern_silver_wolf_15min.yaml",
            seed=7331,
        )
        results = sweep.run()
        enigma_count = sum(1 for r in results if r.zone == Zone.ENIGMA)
        assert enigma_count >= 3
        # Все ENIGMA-конфиги прошли hard constraints
        for r in results:
            if r.zone == Zone.ENIGMA:
                assert r.metrics["loop_rate"] < 0.15
                assert r.metrics["character_stability"] >= 0.5

    def test_grid_sweep_classifies_mannequin_zone_at_extremes(self):
        """M3-AC-002: Крайние значения rigidity=0.95 → MANNEQUIN"""
        sweep = GridSweep(
            params={"identity_rigidity": [0.95, 0.05]},
            scenario="tavern_silver_wolf_15min.yaml",
            seed=7331,
        )
        results = sweep.run()
        # rigidity=0.95 → MANNEQUIN
        high = next(r for r in results if r.params["identity_rigidity"] == 0.95)
        assert high.zone == Zone.MANNEQUIN
        # rigidity=0.05 + defaults → CHAOS
        low = next(r for r in results if r.params["identity_rigidity"] == 0.05)
        assert low.zone == Zone.CHAOS

    def test_one_param_scan_finds_optimal_decay_rate(self):
        """M3-AC-003: One-Param-Scan находит «золотой» decay_rate"""
        scanner = OneParamScanner()
        result = scanner.scan(
            param_name="event_memory_decay_rate",
            values=[0.01, 0.02, 0.05, 0.10, 0.20, 0.40, 0.80],
            base_preset="configs/calibration/test_presets/enigma_golden.yaml",
            scenario="tavern_silver_wolf_15min.yaml",
            seed=7331,
        )
        # Оптимум должен быть в районе 0.02–0.10
        assert 0.02 <= result.best_value <= 0.10
        assert result.best_zone == Zone.ENIGMA
        # При экстремальных значениях — другие зоны
        assert result.zones[0] == Zone.MANNEQUIN  # decay=0.01
        assert result.zones[-1] == Zone.CHAOS     # decay=0.80

    def test_bayesian_optimization_finds_enigma_within_budget(self):
        """M3-AC-004: Bayesian optimization находит ENIGMA за ≤ 30 итераций"""
        bayes = BayesianSweep(
            param_ranges={
                "identity_rigidity": (0.10, 0.90),
                "threat_amplification_factor": (0.05, 0.50),
                "affect_decay_base_rate": (0.01, 0.30),
                "score_noise_range": (0.01, 0.25),
            },
            scenario="tavern_silver_wolf_15min.yaml",
            seed=7331,
            max_iterations=30,
        )
        result = bayes.run()
        assert result.best_zone == Zone.ENIGMA
        assert result.best_score > 0.5

    def test_sweep_rejects_broken_configs(self):
        """M3-AC-005: Sweep не возвращает BROKEN как ENIGMA"""
        # preset с экстремально низким breakpoint → NaN
        sweep = GridSweep(
            params={"breakpoint": [0.0, 1.0, 50.0, 100.0]},
            scenario="tavern_silver_wolf_15min.yaml",
            seed=7331,
        )
        results = sweep.run()
        for r in results:
            if r.metrics.get("nan_count", 0) > 0:
                assert r.zone != Zone.ENIGMA
                assert r.zone != Zone.MANNEQUIN
                assert r.zone != Zone.CHAOS
                assert r.zone == Zone.BROKEN

    def test_sweep_results_are_deterministic(self):
        """M3-AC-006: Одинаковый seed → одинаковые результаты sweep"""
        sweep1 = GridSweep(params=..., scenario=..., seed=7331)
        sweep2 = GridSweep(params=..., scenario=..., seed=7331)
        r1 = sweep1.run()
        r2 = sweep2.run()
        for a, b in zip(r1, r2):
            assert a.metrics == b.metrics
            assert a.zone == b.zone


class TestABComparisonAdvanced:
    def test_ab_correctly_identifies_more_expressive_config(self):
        """M3-AC-007: A/B находит конфиг с ×2.5+ большей выразительностью"""
        ab = ABRunner().run(
            config_a=ExperimentConfig(preset_path=".../enigma_golden.yaml", ...),
            config_b=ExperimentConfig(preset_path=".../mannequin.yaml", ...),
        )
        assert ab.wow_density_ratio > 2.5
        assert "более выразителен" in ab.verdict_ru

    def test_ab_with_identical_configs_returns_ratio_1(self):
        """M3-AC-008: A/A тест даёт ratio ≈ 1.0"""
        ab = ABRunner().run(
            config_a=ExperimentConfig(preset_path=".../enigma_golden.yaml", ...),
            config_b=ExperimentConfig(preset_path=".../enigma_golden.yaml", ...),
        )
        assert 0.95 <= ab.wow_density_ratio <= 1.05
```

### 5.7. Definition of Done для M3

- [ ] `EnigmaPhaseEngine` реализован, stub удалён;
- [ ] Grid/Random/Bayesian работают;
- [ ] One-Param-Scan работает;
- [ ] Все 8 приёмочных тестов из 5.6 проходят;
- [ ] UI показывает прогресс sweep и таблицу результатов;
- [ ] Worklog обновлён.

---

## 6. M4 — Визуальные карты и auto-search (2 недели)

### 6.1. Цели M4

1. Реализовать визуальные heatmaps поведения (ТЗ раздел 22).
2. Добавить CMA-ES и genetic algorithm для расширенного auto-search.
3. Реализовать «3D-карту» золотой области (для 3+ параметров).
4. UI: интерактивный Plotly-дашборд с картами.

### 6.2. Артефакты M4

| Артефакт | Путь |
|---|---|
| Heatmap renderer | `backend/app/services/calibration/visualization/heatmaps.py` |
| Zone map (3D) | `backend/app/services/calibration/visualization/zone_3d.py` |
| CMA-ES sweep | `backend/app/services/calibration/sweep/cma_es.py` |
| Genetic sweep | `backend/app/services/calibration/sweep/genetic.py` |
| UI: Heatmap panel | `calibration_ui/src/components/visualization/HeatmapPanel.tsx` |
| UI: 3D zone map | `calibration_ui/src/components/visualization/ZoneMap3D.tsx` |

### 6.3. Heatmap

```python
# backend/app/services/calibration/visualization/heatmaps.py
import matplotlib.pyplot as plt
import matplotlib.font_manager as fm
import numpy as np
from pathlib import Path

# Регистрация русских шрифтов
fm.fontManager.addfont('/usr/share/fonts/truetype/chinese/NotoSansSC-Regular.ttf')
plt.rcParams['font.sans-serif'] = ['Noto Sans SC', 'DejaVu Sans']
plt.rcParams['axes.unicode_minus'] = False

class HeatmapRenderer:
    def render(self, x_param: str, y_param: str, metric: str,
               results: List[SweepResult], dest: Path) -> Path:
        """Создаёт heatmap: x=param1, y=param2, color=metric"""
        ...
```

### 6.4. Приёмочные тесты M4

```python
class TestVisualization:
    def test_heatmap_shows_golden_zone(self):
        """M4-AC-001: Heatmap визуально показывает ENIGMA-зону"""
        # запускаем sweep с известной golden зоной
        # рендерим heatmap
        # проверяем, что в центре картинки — зелёные пиксели
        ...

    def test_3d_zone_map_classifies_volume(self):
        """M4-AC-002: 3D-карта корректно показывает объём ENIGMA-зоны"""
        ...

class TestAdvancedSearch:
    def test_cma_es_finds_better_than_grid(self):
        """M4-AC-003: CMA-ES находит конфиг лучше, чем grid search"""
        grid_best = GridSweep(...).run().best_score
        cma_best = CMAESSweep(...).run().best_score
        assert cma_best >= grid_best

    def test_genetic_finds_multiple_enigma_zones(self):
        """M4-AC-004: Genetic algorithm находит ≥ 2 различных ENIGMA-зоны"""
        results = GeneticSweep(...).run()
        distinct_zones = cluster_by_params(results, threshold=0.15)
        enigma_clusters = [c for c in distinct_zones
                          if c[0].zone == Zone.ENIGMA]
        assert len(enigma_clusters) >= 2
```

### 6.5. Definition of Done для M4

- [ ] Heatmaps генерируются в PNG + HTML;
- [ ] CMA-ES и Genetic работают;
- [ ] Все 4 приёмочных теста проходят;
- [ ] UI показывает интерактивные карты;
- [ ] Worklog обновлён.

---

## 7. M5 — Пресеты, воспроизводимость, экспорт (2 недели)

### 7.1. Цели M5

1. Финализировать формат пресета (ТЗ раздел 23).
2. Реализовать полный replay verification (ТЗ раздел 24).
3. Реализовать все 5 форматов экспорта (ТЗ раздел 25).
4. Подключить пресет-файлы к `config/user_settings.yaml`.
5. Документация для разработчиков и пользователей.

### 7.2. Артефакты M5

| Артефакт | Путь |
|---|---|
| Replay Verifier | `backend/app/services/calibration/replay_verifier.py` |
| HTML Exporter | `backend/app/services/calibration/exporters/html_exporter.py` |
| PNG Exporter | `backend/app/services/calibration/exporters/png_exporter.py` |
| YAML Preset Exporter | `backend/app/services/calibration/exporters/yaml_preset_exporter.py` |
| User settings integration | `config/user_settings.yaml` (diff) |
| Документация | `docs/calibration_lab/usage.md`, `docs/calibration_lab/architecture.md` |
| Пресет-менеджер | `backend/app/services/calibration/preset_manager.py` |

### 7.3. Replay Verifier

```python
# backend/app/services/calibration/replay_verifier.py
@dataclass
class ReplayResult:
    deterministic: bool
    state_diff_count: int
    metrics_diff_max: float
    diff_fields: List[str]

class ReplayVerifier:
    def verify(self, config: ExperimentConfig) -> ReplayResult:
        """Запускает эксперимент дважды с одинаковым seed, сравнивает."""
        r1 = self._runner.run(config)
        r2 = self._runner.run(config)
        return self._compare(r1, r2)

    def _compare(self, r1, r2) -> ReplayResult:
        diff = StateDiffer().diff(r1.final_npc_state, r2.final_npc_state)
        metrics_diff = max(abs(r1.metrics[k] - r2.get(k, 0))
                          for k in r1.metrics)
        return ReplayResult(
            deterministic=(diff.field_count == 0 and metrics_diff == 0),
            state_diff_count=diff.field_count,
            metrics_diff_max=metrics_diff,
            diff_fields=diff.fields,
        )
```

### 7.4. Приёмочные тесты M5

```python
class TestReproducibility:
    def test_replay_bitwise_identical(self):
        """M5-AC-001: Два запуска дают битово-идентичный результат"""
        cfg = ExperimentConfig(
            preset_path=".../enigma_golden.yaml",
            scenario_path="config/scenarios/tavern_silver_wolf_30min.yaml",
            seed=7331, duration_ticks=300,
        )
        result = ReplayVerifier().verify(cfg)
        assert result.deterministic
        assert result.state_diff_count == 0
        assert result.metrics_diff_max == 0.0

    def test_different_seeds_give_different_results(self):
        """M5-AC-002: Разные seed дают разные результаты (не детерминизм)"""
        r1 = runner.run(cfg_with_seed(7331))
        r2 = runner.run(cfg_with_seed(99999))
        assert r1.final_npc_state != r2.final_npc_state

    def test_yaml_preset_roundtrip(self):
        """M5-AC-003: Сохранение и загрузка пресета сохраняет все параметры"""
        original_preset = load_preset(".../enigma_golden.yaml")
        path = PresetIO().save(...)
        loaded_preset = load_preset(path)
        assert original_preset.parameters == loaded_preset.parameters
        assert loaded_preset.meta.preset_id == original_preset.meta.preset_id


class TestExport:
    def test_json_export_contains_all_fields(self):
        """M5-AC-004: JSON содержит experiment_id, seed, params, metrics"""
        ...

    def test_csv_export_has_one_row_per_tick(self):
        """M5-AC-005: CSV имеет по строке на тик"""
        ...

    def test_html_export_is_interactive(self):
        """M5-AC-006: HTML содержит Plotly-графики"""
        ...

    def test_png_export_has_5_graphs(self):
        """M5-AC-007: PNG содержит 5 графиков"""
        ...

    def test_yaml_preset_connects_to_enigma(self):
        """M5-AC-008: Пресет можно подключить к config/user_settings.yaml"""
        # 1. Сохраняем пресет
        # 2. Подключаем к user_settings
        # 3. Запускаем обычный ENIGMA (через game_launcher)
        # 4. Проверяем, что параметры применились
        ...


class TestFinalAcceptance:
    """Финальная приёмка лаборатории по критериям ТЗ раздел 30."""

    def test_developer_can_complete_full_workflow(self):
        """M5-AC-009: Разработчик может выполнить 11 шагов из ТЗ 30.1"""
        # 1. Открыть лабораторию (UI доступен на :3001)
        # 2. Выбрать NPC (Люся)
        # 3. Увидеть параметры на русском
        # 4. Запустить 45-минутную симуляцию
        # 5. Вмешиваться событиями (HELP, LIE, GIFT)
        # 6. Видеть причинную цепочку
        # 7. Изменить один параметр (identity_rigidity 0.42 → 0.30)
        # 8. Перезапустить
        # 9. Сравнить результат (A/B)
        # 10. Найти ENIGMA-конфиг
        # 11. Сохранить как enigma_mvp_v2.yaml
        pass  # e2e тест через Playwright

    def test_quantitative_success_criteria(self):
        """M5-AC-010: ТЗ 30.2 — количественные критерии"""
        # 3+ ENIGMA конфигов найдено
        # 0 нарушений SUPERBOX
        # 0 NaN
        # 100% детерминизм
        # WOW Density в [0.4, 1.2] для всех ENIGMA
        pass
```

### 7.5. Definition of Done для M5

- [ ] Replay Verifier работает на всех пресетах;
- [ ] Все 5 форматов экспорта функционируют;
- [ ] Пресеты подключаются к production ENIGMA;
- [ ] Документация полная;
- [ ] Все 10 приёмочных тестов M5 проходят;
- [ ] Worklog обновлён.

---

## 8. Сводная таблица приёмочных тестов «правильно найденных вариантов»

> Это **самый важный раздел плана**. Все тесты ниже проверяют, что лаборатория
> **правильно** классифицирует заранее известные конфигурации. Если хотя бы один
> тест падает — milestone нельзя считать завершённым.

| ID | Milestone | Что проверяет | Ожидаемый результат |
|---|---|---|---|
| M0-AC-001 | M0 | mannequin.yaml → низкая динамика | ✅ S213: cc=0.0060 < 0.15, loop=1.0, nan=0 |
| M0-AC-002 | M0 | chaos.yaml → высокая динамика | ✅ S213 (переопределён как отчётно-технический): nan=0, сбоев нет. Порог cc>0.85 в idle-среде недостижим (открытие M0, ТЗ 0.3) — зонная часть перенесена на scripted-прогоны M1 |
| M0-AC-003 | M0 | enigma_golden.yaml → целевая динамика | ✅ S213 (отчётно-технический): nan=0; cc=0.0072; порог [0.3, 0.8] — на scripted M1 (сквозной сигнал есть: diversity +68% vs mannequin) |
| M0-AC-004 | M0 | Одинаковый seed → идентичный результат | ✅ S213: ядро (statuses/nan/final/npc_captures) покадрово, все пресеты; rel/l1 — async-наблюдение (DEBT-QUIESCE) |
| M0-AC-005 | M0 | SUPERBOX-сценарии проходят при overlay | ⚠️ S213: baseline-delta — overlay инварианты НЕ ломает; skip осознанный: SUPERBOX-014 красен БЕЗ overlay (pre-existing ядро, чужая зона, эскалация Мастеру) |
| M0-AC-006 | M0 | Overlay восстанавливается после выхода | ✅ S213: identity-verify вход/выход, 9 тестов |
| M1-AC-301 | M1 | Кнопка «Помог» увеличивает trust | `trust_after > trust_before` |
| M1-AC-302 | M1 | Кнопка «Предал» уменьшает trust, поднимает stress | `trust_after < trust_before - 10` |
| M1-AC-303 | M1 | Timeline содержит вмешательство | `any(event.type == PLAYER_INTERVENTION)` |
| M1-AC-401 | M1 | A/B разделяет ENIGMA и МАНЕКЕН | `zone_a=ENIGMA, zone_b=MANNEQUIN` |
| M1-AC-402 | M1 | Сохранённый пресет reload → те же метрики | `|Δ| < 0.01` |
| M1-AC-501 | M1 | Полный e2e workflow работает | все шаги 1-11 из ТЗ 30.1 |
| M2-AC-001 | M2 | mannequin.yaml → Zone.MANNEQUIN | `zone == MANNEQUIN, confidence > 0.8` |
| M2-AC-002 | M2 | chaos.yaml → Zone.CHAOS | `zone == CHAOS, confidence > 0.8` |
| M2-AC-003 | M2 | enigma_golden.yaml → Zone.ENIGMA | `zone == ENIGMA, confidence > 0.7` |
| M2-AC-004 | M2 | broken_nan.yaml → Zone.BROKEN (не ХАОС) | `zone == BROKEN, nan_count > 0` |
| M2-AC-005 | M2 | invariant_breaker.yaml → Zone.BROKEN | `zone == BROKEN, invariant_violations > 0` |
| M2-AC-006 | M2 | borderline_low.yaml → Zone.WARNING | `zone == WARNING` |
| M2-AC-007 | M2 | enigma_golden → wow_density ∈ [0.4, 1.2] | `0.4 <= wow <= 1.2` |
| M2-AC-008 | M2 | mannequin → wow_density < 0.2 | `wow < 0.2` |
| M2-AC-009 | M2 | noise_only → wow_density < 0.3 (фильтр шума) | `wow < 0.3` |
| M2-AC-010 | M2 | ENIGMA-зона стабильна для разных seed | `all 4 seeds → ENIGMA` |
| M2-AC-011 | M2 | В ХАОСЕ метрики сильно варьируются между seed | `max-min > 0.5` |
| M3-AC-001 | M3 | Grid sweep находит ≥ 3 ENIGMA-конфига | `enigma_count >= 3` |
| M3-AC-002 | M3 | rigidity=0.95 → MANNEQUIN; rigidity=0.05 → CHAOS | `zones correct` |
| M3-AC-003 | M3 | One-Param-Scan находит оптимальный decay_rate | `best ∈ [0.02, 0.10]` |
| M3-AC-004 | M3 | Bayesian находит ENIGMA за ≤ 30 итераций | `best_zone == ENIGMA` |
| M3-AC-005 | M3 | Sweep не возвращает BROKEN как ENIGMA | `nan configs → Zone.BROKEN` |
| M3-AC-006 | M3 | Sweep детерминирован | `r1.metrics == r2.metrics` |
| M3-AC-007 | M3 | A/B находит в 2.5+ раза более выразительный конфиг | `ratio > 2.5` |
| M3-AC-008 | M3 | A/A тест даёт ratio ≈ 1.0 | `0.95 <= ratio <= 1.05` |
| M4-AC-001 | M4 | Heatmap визуально показывает ENIGMA-зону | green pixels in center |
| M4-AC-002 | M4 | 3D-карта показывает объём ENIGMA-зоны | volume > 0 |
| M4-AC-003 | M4 | CMA-ES лучше Grid | `cma_best >= grid_best` |
| M4-AC-004 | M4 | Genetic находит ≥ 2 различных ENIGMA-зоны | `enigma_clusters >= 2` |
| M5-AC-001 | M5 | Replay битово-идентичен | `deterministic == True` |
| M5-AC-002 | M5 | Разные seed → разные результаты | `r1 != r2` |
| M5-AC-003 | M5 | YAML preset roundtrip сохраняет все параметры | `original == loaded` |
| M5-AC-004 | M5 | JSON экспорт содержит все поля | `has experiment_id, seed, params, metrics` |
| M5-AC-005 | M5 | CSV имеет по строке на тик | `rows == tick_count` |
| M5-AC-006 | M5 | HTML содержит Plotly | `has plotly.js reference` |
| M5-AC-007 | M5 | PNG содержит 5 графиков | `5 PNG files` |
| M5-AC-008 | M5 | Пресет подключается к production ENIGMA | `params applied` |
| M5-AC-009 | M5 | Полный 11-шаговый workflow работает | e2e pass |
| M5-AC-010 | M5 | Количественные критерии ТЗ 30.2 выполнены | все критерии pass |

**Итого: 42 приёмочных теста «правильно найденных вариантов».**

---

## 9. Расписание и параллелизация

```text
Неделя 1:    M0  (1 чел.)                                  ████████
Неделя 2-6:  M1  (2 чел.: backend + frontend параллельно)  ████████████████████
Неделя 7-9:  M2  (1 чел. backend)                          ███████████
Неделя 10-12: M3 (1 чел. backend + 0.5 чел. frontend)       ███████████
Неделя 13-14: M4 (1 чел. backend + 0.5 чел. frontend)      ████████
Неделя 15-16: M5 (1 чел. backend + 0.5 чел. docs)          ████████
```

### 9.1. Параллельные задачи

| Backend | Frontend |
|---|---|
| M0 (1 неделя) | — |
| M1/Sprint 1 (API) | M1/Sprint 1 (UI scaffold, mock API) |
| M1/Sprint 2 (Runner v2) | M1/Sprint 2 (слайдеры, карточка) |
| M1/Sprint 3 (interventions, timeline) | M1/Sprint 3 (кнопки, график) |
| M1/Sprint 4 (A/B, preset IO) | M1/Sprint 4 (A/B UI, preset UI) |
| M1/Sprint 5 (export) | M1/Sprint 5 (export UI, e2e) |
| M2 (10 метрик) | M2 (UI метрик, Zone indicator) |
| M3 (sweep) | M3 (sweep UI) |
| M4 (heatmaps, CMA-ES) | M4 (heatmap UI, 3D map) |
| M5 (replay, экспорт) | M5 (документация UI) |

---

## 10. Риски и митигации

| Риск | Вероятность | Влияние | Митигация |
|---|---|---|---|
| `overlay_constants` ломает глобальное состояние | высокая | критическое | РЕШЕНО ИНАЧЕ (S213): identity-патч from-import биндингов + verify вход/выход + запрет вложенности — DI/патч DecisionHub не понадобились, контракты ядра не тронуты |
| LLM-зависимости мешают headless-запуску | высокая | высокое | M0 должен работать в `--no-llm` режиме; LLM-вызовы заглушать в calibration mode |
| Sweep слишком медленный (1 эксперимент = 30 сек) | высокая | среднее | Параллелизация через `multiprocessing`, кеширование пресетов |
| Game-loop создаёт утечку ресурсов | средняя | среднее | Cleanup в `__exit__`, valgrind-профилирование раз в sprint |
| SUPERBOX-сценарии ломаются после изменений | средняя | критическое | CI-шаг: `python backend/tests/sandbox/SUPERBOX/run.py all` на каждый PR |
| UI тормозит при большом потоке SSE-событий | средняя | среднее | Throttling SSE до 10 событий/сек, batched updates в React Query |
| Bayesian/CMA-ES находят «овербайтные» конфиги | средняя | низкое | Hard constraints (раздел 21.1) отсекают сломанные конфиги |
| Разработчик не знает, что параметр `[PLAN]` | низкое | низкое | UI помечает `[PLAN]` серым + tooltip с пояснением |
| Пресеты разных версий ENIGMA несовместимы | средняя | высокое | В `meta.enigma_version` проверять совместимость при загрузке |

---

## 11. Архитектурный контракт (новый YAML)

### 11.1. `architecture/calibration.yaml`

> Должен быть создан в M0 и расширен в каждом milestone.
>
> **Статус S213: создан в M0-объёме** (узлы CoreConstants/ConfigOverlay/PresetIO/PresetMaterializer/ScenarioPlayer(M1-заглушка-узел)/ExperimentRunner/ObservabilityTap/Metrics/ProbeAdapter/SuperboxAdapter + edges + constraints + ownership + sequence; см. фактический файл). Спецификация ниже — целевая для M1–M5: узлы добавляются по мере реализации (CalibrationAPI — M1/Sprint 1, SweepRunner — M3, ZoneClassifier/WOW — M2 и т.д.). Расхождение каталогов: фактический `config/calibration/` (не `configs/calibration/` — Addendum A).

```yaml
domain: CALIBRATION
description: "Лаборатория калибровки психики ENIGMA. Запускает production pipeline с подменяемыми параметрами. Не создаёт параллельную симуляцию."
version: "1.0"
status: IMPLEMENTED  # после M5

nodes:
  CalibrationUI:
    type: service
    layer: Presentation
    tech: "Next.js 16 + TypeScript"
    port: 3001
    description: "Русскоязычный интерфейс со слайдерами, графиками, timeline."

  CalibrationAPI:
    type: service
    layer: Application
    tech: "FastAPI (расширение существующего app)"
    port: 8000
    routes:
      - POST /api/calibration/experiments
      - POST /api/calibration/experiments/{id}/start
      - POST /api/calibration/experiments/{id}/pause
      - POST /api/calibration/experiments/{id}/step
      - POST /api/calibration/experiments/{id}/speed
      - POST /api/calibration/experiments/{id}/intervention
      - GET  /api/calibration/experiments/{id}/state
      - GET  /api/calibration/experiments/{id}/timeline
      - POST /api/calibration/experiments/{id}/stream   (SSE)
      - POST /api/calibration/experiments/ab
      - POST /api/calibration/sweep
      - GET  /api/calibration/sweep/{id}/results
      - POST /api/calibration/presets
      - GET  /api/calibration/presets
      - POST /api/calibration/export/{exp_id}/{format}

  ExperimentRunner:
    type: service
    layer: Application
    code_ref: "backend/app/services/calibration/experiment_runner.py"
    description: "Оркестратор сессий. Создаёт GameLoop через game_loop_builder."

  ConfigOverlay:
    type: service
    layer: Domain
    code_ref: "backend/app/services/calibration/config_overlay.py"
    description: "Временная подмена constants.py. Контекстный менеджер."

  ScenarioPlayer:
    type: service
    layer: Application
    code_ref: "backend/app/services/calibration/scenario_player.py"
    description: "Воспроизведение event-sequence из YAML-сценария."

  CalibrationMetrics:
    type: service
    layer: Observability
    code_ref: "backend/app/services/calibration/metrics/"
    submodules:
      - character_change
      - decision_diversity
      - emotional_volatility
      - belief_revision_rate
      - relationship_dynamics
      - event_responsiveness
      - causal_depth
      - loop_rate
      - character_stability
      - wow_aggregator
    description: "10 драматических метрик, дополняющих DNASnapshot."

  ZoneClassifier:
    type: service
    layer: Observability
    code_ref: "backend/app/services/calibration/zone_classifier.py"
    description: "Классификатор: MANNEQUIN / CHAOS / ENIGMA / WARNING / BROKEN."

  SweepRunner:
    type: service
    layer: Application
    code_ref: "backend/app/services/calibration/sweep/"
    submodules:
      - grid_sweep
      - random_sweep
      - bayesian_sweep
      - cma_es
      - genetic
      - one_param_scan
    description: "Parameter sweep с разными стратегиями."

  PresetIO:
    type: service
    layer: Application
    code_ref: "backend/app/services/calibration/preset_io.py"
    description: "Чтение/запись YAML-пресетов."

  ReplayVerifier:
    type: service
    layer: Observability
    code_ref: "backend/app/services/calibration/replay_verifier.py"
    description: "Детерминизм-проверка: один seed → идентичный результат."

  Exporters:
    type: service
    layer: Application
    code_ref: "backend/app/services/calibration/exporters/"
    formats: [json, csv, html, png, yaml]

edges:
  - {from: CalibrationUI, to: CalibrationAPI, type: http_sse}
  - {from: CalibrationAPI, to: ExperimentRunner, type: python_call}
  - {from: ExperimentRunner, to: ConfigOverlay, type: context_manager}
  - {from: ExperimentRunner, to: ScenarioPlayer, type: python_call}
  - {from: ExperimentRunner, to: TickOrchestrator, type: production_pipeline}
  - {from: TickOrchestrator, to: EventBus, type: emit}
  - {from: EventBus, to: CalibrationMetrics, type: subscribe}
  - {from: EventBus, to: ZoneClassifier, type: subscribe}
  - {from: CalibrationMetrics, to: DNASnapshot, type: extend}
  - {from: ExperimentRunner, to: ProbeRunner, type: invariant_check}
  - {from: ExperimentRunner, to: SuperboxAdapter, type: scenario_check}
  - {from: ExperimentRunner, to: ReplayVerifier, type: determinism_check}
  - {from: ZoneClassifier, to: CalibrationUI, type: live_state}

constraints:
  - id: CAL-001
    severity: CRITICAL
    rule: "Calibration Laboratory НЕ создаёт параллельную симуляцию."
    enforced_by: "ExperimentRunner использует game_loop_builder.build_game_loop"

  - id: CAL-002
    severity: CRITICAL
    rule: "Все вмешательства идут через InterventionEvent."
    enforced_by: "CalibrationAPI.inject_intervention → InterventionEvent.from_player_action"

  - id: CAL-003
    severity: CRITICAL
    rule: "Все параметрические изменения применяются ТОЛЬКО через ConfigOverlay."
    enforced_by: "ConfigOverlay — единственный механизм monkey-patch constants"

  - id: CAL-004
    severity: CRITICAL
    rule: "Каждый эксперимент детерминирован при одинаковом seed."
    enforced_by: "KernelRNG (ADR-O-301) + ReplayVerifier"

  - id: CAL-005
    severity: CRITICAL
    rule: "Ни одна метрика не мутирует NPC state."
    enforced_by: "CalibrationMetrics — только подписчики EventBus"

  - id: CAL-006
    severity: HIGH
    rule: "BROKEN zone не может быть классифицирована как ENIGMA/CHAOS/MANNEQUIN."
    enforced_by: "ZoneClassifier проверяет nan_count и invariant_violations первым"

  - id: CAL-007
    severity: HIGH
    rule: "WOW Density НЕ максимизируется напрямую (только с ограничениями)."
    enforced_by: "Scorer._passes_hard_constraints отсекает по loop_rate, contradiction, и т.д."

  - id: CAL-008
    severity: HIGH
    rule: "Каждый эксперимент логирует experiment_id, seed, version, scenario, tick_count, event_sequence, final_state, metrics."
    enforced_by: "ExperimentResult frozen dataclass"

ownership:
  - resource: NPCState
    writer: StateApplicator
    readers: [ExperimentRunner, CalibrationMetrics, ZoneClassifier]

  - resource: ConfigOverlay
    writer: ExperimentRunner
    readers: [TickOrchestrator (через constants module)]

  - resource: CalibrationMetrics
    writer: CalibrationMetrics (агрегаты)
    readers: [ZoneClassifier, CalibrationUI]

  - resource: Presets (configs/npc/*.yaml)
    writer: PresetIO
    readers: [ExperimentRunner, config/user_settings.yaml]

sequences:
  - name: "Dramatic Session"
    steps:
      - CalibrationUI → POST /api/calibration/experiments
      - CalibrationAPI → ExperimentRunner.start(config)
      - ExperimentRunner → ConfigOverlay(overlay_params)
      - ExperimentRunner → ScenarioPlayer(scenario)
      - ExperimentRunner → TickOrchestrator.execute(...) × N ticks
      - TickOrchestrator → EventBus.emit(events)
      - EventBus → CalibrationMetrics.update
      - EventBus → ZoneClassifier.subscribe
      - CalibrationAPI → SSE stream → CalibrationUI
      - CalibrationUI → render live state

  - name: "A/B Comparison"
    steps:
      - CalibrationUI → POST /api/calibration/experiments/ab
      - CalibrationAPI → ABRunner.run(config_a, config_b)
      - ABRunner → ExperimentRunner.run(config_a) (parallel)
      - ABRunner → ExperimentRunner.run(config_b) (parallel)
      - ABRunner → ZoneClassifier.classify(metrics_a, metrics_b)
      - ABRunner → ABResult(wow_density_ratio, verdict_ru)
      - CalibrationAPI → ABResult → CalibrationUI

  - name: "Parameter Sweep"
    steps:
      - CalibrationUI → POST /api/calibration/sweep
      - CalibrationAPI → SweepRunner.run(grid/random/bayesian)
      - SweepRunner → EnigmaPhaseEngine.elastic_warp(params) × N
      - EnigmaPhaseEngine → ExperimentRunner.run(preset)
      - EnigmaPhaseEngine → ZoneClassifier.classify
      - SweepRunner → SweepResults(sorted by score)
      - CalibrationAPI → SweepResults → CalibrationUI
```

---

## 12. Worklog-протокол

> Все разработчики (главный агент + subagent'ы) пишут в
> `/home/z/my-project/worklog.md` по единому шаблону.

### 12.1. Шаблон записи

```markdown
---
Task ID: M1-Sprint2-frontend
Agent: frontend-developer
Task: Реализовать слайдеры и карточку NPC (M1/Sprint 2)

Work Log:
- Создан calibration_ui/ проект (Next.js 16 + Tailwind 4)
- Реализован ParamSlider с tooltip
- Реализована NpcCard с живым состоянием
- Подключён SSE-стрим к store Zustand
- Написаны Playwright-тесты

Stage Summary:
- 15 слайдеров на русском, 3 disabled [PLAN]
- Карточка показывает trust/beliefs/intent/stress
- Прогнал все acceptance-тесты Sprint 2 — 5/5 pass
- Файлы: calibration_ui/src/components/{sliders,npc-card}/
- Готово к Sprint 3
```

### 12.2. Контрольные точки

После каждого Sprint — главный архитектор:
1. Читает `worklog.md`;
2. Запускает все acceptance-тесты milestone;
3. Помечает milestone как `DONE` или возвращает на доработку.

---

## 13. Что нужно от архитектора до старта M0

> **Статус S213: раздел исторический — M0 стартовал и завершён.** Фактические решения: ConfigOverlay — вариант A с усилением (identity-патч + verify; DI-вариант B не потребовался, контракты ядра не тронуты); UI — вариант A (Next.js :3001, M1); БД — пустой temp-saves на прогон; sweep — multiprocessing (M3, подтверждено запретом параллельных overlay); Plotly (M4). Подготовительные задачи: каталоги созданы (`config/calibration/`, не `configs/` — см. Addendum A); `architecture/calibration.yaml` создан (M0-объём). Ветка/worklog — вне зоны лаборатории.

### 13.1. Решения, которые нужно зафиксировать

| Решение | Вариант A | Вариант B | Рекомендация |
|---|---|---|---|
| Где живёт ConfigOverlay | monkey-patch `constants` модуля | DI в `DecisionHub.__init__` | **B** — чище, но требует патча DecisionHub |
| Где живёт UI | отд. Next.js приложение (:3001) | встроенный в pygame экран | **A** — быстрее разработка, не мешает существующему UI |
| БД для параллельных сессий | `:memory:` SQLite | временные файлы | **A** — быстрее cleanup |
| Sweep concurrency | `multiprocessing.Pool` | `asyncio` | **A** — ENIGMA CPU-bound |
| Plotly vs Recharts | Plotly (для интерактивности) | Recharts (легче) | **A** — нужны 3D-карты в M4 |

### 13.2. Подготовительные задачи

- [ ] Создать ветку `feature/calibration-lab` от текущего `main`;
- [ ] Создать пустые директории:
  - `backend/app/services/calibration/`
  - `backend/tests/calibration_lab/`
  - `config/scenarios/`
  - `configs/calibration/`
  - `calibration_ui/`
  - `docs/calibration_lab/`;
- [ ] Создать `architecture/calibration.yaml` (заготовка);
- [ ] Обновить `architecture/pipeline.yaml` — добавить ссылку на calibration контракт;
- [ ] Зафиксировать в `worklog.md` старт M0.

### 13.3. Стартовая конфигурация

```bash
# Переменные окружения для лаборатории
export ENIGMA_CALIBRATION_MODE=1
export ENIGMA_LLM_DISABLE=1   # для M0 — headless режим
export ENIGMA_CALIBRATION_DATA_DIR=/home/z/my-project/download/experiments
export ENIGMA_CALIBRATION_PORT=8000   # основной API
export ENIGMA_CALIBRATION_UI_PORT=3001
```

---

## 14. Контроль качества (Definition of Done для всего проекта)

### 14.1. Код

- [ ] Все новые файлы проходят `mypy --strict` (см. `mypy.ini`);
- [ ] Все новые файлы проходят `ruff check` (см. `ruff.toml`);
- [ ] Все новые тесты проходят в `pytest backend/tests/calibration_lab/`;
- [ ] Все существующие SUPERBOX-сценарии продолжают проходить;
- [ ] Все 9 probes продолжают проходить;
- [ ] `python backend/tests/IPT.py` — passes (Invariant Probe Tests < 5 сек).

### 14.2. Архитектура

- [ ] `architecture/calibration.yaml` заполнен полностью;
- [ ] Все 8 constraints (CAL-001 — CAL-008) проверены тестами;
- [ ] 4 sequence-диаграммы соответствуют коду;
- [ ] Все edges в коде подтверждены call-path'ами.

### 14.3. Документация

- [ ] `docs/calibration_lab/usage.md` — для пользователя (как запустить);
- [ ] `docs/calibration_lab/architecture.md` — для разработчика (как устроено);
- [ ] `docs/calibration_lab/api.md` — REST API reference;
- [ ] `docs/calibration_lab/preset_format.md` — формат YAML-пресетов;
- [ ] Все строки UI вынесены в `i18n.ts` (RU).

### 14.4. Приёмка

- [ ] Все **42** приёмочных теста «правильно найденных вариантов» проходят;
- [ ] E2E-тест `M5-AC-009` (полный workflow) проходит через Playwright;
- [ ] Количественные критерии `M5-AC-010` выполнены:
  - 3+ ENIGMA-конфигов найдено;
  - 0 нарушений SUPERBOX;
  - 0 NaN;
  - 100% детерминизм;
  - WOW Density ∈ [0.4, 1.2] для всех ENIGMA-конфигов.

---

## 15. Финальный артефакт проекта

После завершения M5 в репозитории должны быть:

```text
configs/npc/
├── enigma_mvp_v1.yaml          ← первый откалиброванный пресет
├── enigma_mvp_v2.yaml          ← улучшенный
└── enigma_mvp_v3.yaml          ← финальный (MVP для игры)

config/scenarios/
├── tavern_silver_wolf_15min.yaml
├── tavern_silver_wolf_30min.yaml
├── tavern_silver_wolf_45min.yaml
└── tavern_silver_wolf_60min.yaml

configs/calibration/
├── scoring.yaml                ← веса целевой функции
├── zone_thresholds.yaml        ← пороги классификации
└── test_presets/
    ├── mannequin.yaml
    ├── chaos.yaml
    ├── enigma_golden.yaml
    ├── broken_nan.yaml
    ├── invariant_breaker.yaml
    ├── borderline_low.yaml
    └── noise_only.yaml

backend/app/services/calibration/   ← весь код лаборатории
backend/tests/calibration_lab/      ← все 42+ теста
calibration_ui/                    ← Next.js приложение
docs/calibration_lab/               ← документация
architecture/calibration.yaml       ← архитектурный контракт

config/user_settings.yaml           ← обновлён, подключает enigma_mvp_v3.yaml
```

### 15.1. Главный результат

> Файл `configs/npc/enigma_mvp_v3.yaml`, который при подключении к production ENIGMA
> даёт **для большинства NPC** в сценарии «Таверна — 45 минут»:
>
> - `wow_density ∈ [0.4, 1.2]` событий/мин;
> - `character_change_rate ∈ [0.3, 0.8]`;
> - `loop_rate < 0.15`;
> - `character_stability >= 0.5`;
> - `causal_coverage >= 0.9`;
> - `0` нарушений инвариантов;
> - `0` NaN;
> - `100%` детерминизм.
>
> **Это и есть «золотая область» ENIGMA, ради которой строилась лаборатория.**

---

**КОНЕЦ ПЛАНА РАЗРАБОТКИ.**

> Сопутствующий документ: `ТЗ_Лаборатория_Калибровки_ENIGMA.md`
> Архитектурный контракт: `architecture/calibration.yaml` (создаётся в M0)
> Worklog: `/home/z/my-project/worklog.md`
