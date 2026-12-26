# path: docs/audits/ADR-O-463_BODY_SSOT.md
# Назначение: ADR-O-463 [BODY, PROPOSED] — парный ADR к COV-5/S4 (Веха-7.5):
#   разрешение конфликта К1 из ADR-O-462 §10.7 — что является каноническим
#   СОСТОЯНИЕМ тела, а что — его ПРОИЗВОДНОЙ ОЦЕНКОЙ для других систем.
#   Разделяет «хранение физиологических фактов» и «оценки жизнеспособности»
#   до старта SP-1 (вердикт Мастера 2026-12-26: SP-1 строится только после
#   подтверждения владельца тела и интерфейса причин).
# Зависимости: npc_state.py (NPCState.body_state), domain/vital_state.py,
#   domain/body_state_view.py (ADR-O-372 W2), pressure_translator (ADR-094),
#   ADR-123 (оси), ADR-HP-UNIFICATION, ADR-O-137 (Viability Gate), ADR-O-462 §10.
# Основные сущности: SSOT-карта тела; границы владельцев; правила для SP-1+.

**Статус:** PROPOSED (проект на вердикт Мастера; принятие = разрешение К1, после чего возможна правка формулировки S4 в roadmap и старт SP-1).
**Тип:** BODY / SSOT-карта (не новая подсистема; консолидация существующих контрактов).

---

## 1. Контекст (К1 из ADR-O-462 §10.7)

Два источника говорят по-разному о «телесной правде»:
- **Roadmap §R.5 (S4):** «телесная правда: одна травма, одна запись, `vital_state` SSOT».
- **Код (ADR-HP-UNIFICATION, npc_state.py:845-857):** canonical HP = `body_state["current_hp"]`/`["max_hp"]`; поля hp/max_hp удалены — «единственный источник истины — body_state».
- **ADR-O-372 W2 (body_state_view.py:3-5):** прямо называет `body_state` «SSOT — NPCState.body_state», а view — «тонкой проекцией» с делегацией осей доменному vital_state («ноль дублирования логики»).

Конфликт — формулировочный (данные vs оценка), но до SP-1 его нужно закрыть словами контракта: иначе интерфейс причин (SP-0 §10.2) строится на не согласованном источнике.

## 2. Доказательная карта (срез 80b23c57; проверено grep'ом)

### 2.1. Носитель данных — `NPCState.body_state: Dict[str, Any]` (npc_state.py:810)
Рантайм-контейнер ВСЕЙ физиологии (HP, pain, fatigue, injuries, modifiers; будущий подслой conditions). Единственный SSOT **данных**.

**Писатели (полный список присвоений по backend/app):**

| Кто | Где | Что пишет |
|---|---|---|
| StateApplicator | state_applicator.py:432, :1062 | главный писатель физиологии в тик-цикле (init HP, полная запись состояния) |
| npc_loader | :375, :455 | инициализация `BODY_STATE_HEALTHY` при загрузке/рождении |
| life_engine | :994, :1101 | `BODY_STATE_HEALTHY` (восстановление/инициализация) |
| game_loop | :1180 | `BODY_STATE_HEALTHY` (init кампании) |
| tick_orchestrator | :1537 | `BODY_STATE_DISABLED_DATA` (NPIC-граница) |
| avatar_state_applicator | :43, :50 | avatar-контур (обновление из avatar_dict / DISABLED-sentinel) |
| NPCState.to_dict | npc_state.py:1178 | сериализация состояния в npc_dict (проекция, не владение) |

Инициализации HEALTHY/DISABLED — границы жизненного цикла (рождение/загрузка/NPIC), не конкурентные писатели физиологии: константы определены в одном месте (npc_state.py:61-78).

### 2.2. Оценки — производные, не хранятся
| Кто | Что | Статус владения |
|---|---|---|
| `domain/vital_state.py` (ADR-123) | `evaluate_vital_state` (LifeStatus ALIVE/DEAD), `is_conscious`, `is_capable` — чистые функции над body_state | единственный владелец предикатов жизнь/сознание/дееспособность |
| `domain/body_state_view.py` (ADR-O-372 W2) | frozen read-model `BodyStateView` для AffordanceResolver; вычисляется делегацией vital_state; «эфемерен и не кэшируется между тиками» | фабрика `build_body_state_view` — единственная |
| VitalStateEvaluator | использование предикатов | потребитель, не владелец |

### 2.3. Читатели-потребители body_state (read-only)
decision_hub.py:573 (жизнь/сознание перед решением), attention_reflex.py:195, pressure_translator.py (Somatic Veto, ADR-094), perception_filter.py, desire_generator.py, tick_utils.py, physiology_decay_handler.py, combat_subscriber.py, local_causal_solver.py, verbalization/state_interpreter.py, behavior_manifestation_service.py.

## 3. Разрешение К1 (формулировка для S4/COV-5)

1. **SSOT данных тела = `NPCState.body_state`** (включая будущий подслой `conditions` — SP-0 §10.1). Никаких параллельных хранилищ травм/показателей (COV-D22/D23 — та же болезнь, лечится внутри этой карты).
2. **SSOT оценки жизнеспособности = `domain/vital_state.py`** (предикаты жизнь/сознание/дееспособность; ADR-123). Производные не кэшируются как состояние (прецедент W2: view эфемерен).
3. **Формулировка S4 в roadmap** («vital_state SSOT») — читать как «vital_state — SSOT *оценки* жизнеспособности; body_state — SSOT *данных* физиологии». При принятии настоящего ADR — поправить формулировку в §R.5 roadmap (одно слово контракта, не суть S4).
4. **Одна травма — одна запись (S4)** — исполняется в подслое conditions: запись идентифицируется caused_by/типом (SP-0 §10.1 инвариант 1); «одна запись» не означает «отдельный стор».

## 4. Границы (не менять этим ADR)

- **Somatic Veto** (pressure_translator, ADR-094) — read-only вето над body_state в контексте решения; не владелец.
- **Survival Mode** (будущий SP-3) — хранимый РЕЖИМ (состояние мира), ортогонален LifeStatus (режим живого); не SSOT тела и не оценка — отдельная сущность с собственным носителем.
- **NeedEngine** — владелец дефицитов-потребностей; в SP входит проекциями (`need_deficit`), body_state не пишет (К4-долг видимый, ADR-O-462 §10.7).
- **Viability Gate** (ADR-O-137) — маска доменов ДО генерации интента; потребитель будущих ограничений режима (SP-4), не владелец тела.

## 5. Правила для SP-1+ (следствия карты)

1. `conditions` пишет тот же владелец, что и тело (StateApplicator-преемственность, ADR-O-462 §10.1 п.3) — одного писателя на тело+условия, без второго SSOT.
2. SurvivalPressureEvaluator — read-only над проекциями (SP-0 §10.2), не открывает body_state.
3. Никакая оценка (P, режим, view) не сохраняется как physiological-факт: сохраняется только режим (SP-0 §10.6) как состояние мира.
4. Расширение body_state (conditions/вода/тепло) — только через S4-гейт (§R.5).

## 6. Что требует вердикта Мастера

1. Принятие SSOT-карты §3 (разрешение К1) — ДА/НЕТ/правки.
2. Правка формулировки S4 в roadmap §R.5 (после п.1).
3. Разрешение стартовать SP-1 (Condition Registry / Adapter) после п.1.

**Вне зоны этого ADR:** консолидация боевых систем (COV-D22), персистенция травм (COV-D23), лечение/Revival (COV-D24) — владельцы COV-5; этот ADR даёт им SSOT-карту, не решения.

---

*Ссылки проверены на срезе 80b23c57. Документ — проект; implementation not authorized до вердикта.*
