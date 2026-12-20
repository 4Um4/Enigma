# ENIGMA Session State — 2026-12-21 00:59

Кампания: `?` | Игрок: `?`

## ИДЕНТИФИКАЦИЯ АРХИТЕКТОРА

Прочитай эту секцию первой. Определи кто ты по задаче сессии:

- Если ты работаешь с Python-кодом, патчами, архитектурой, багами → **Архитектор #1 или #3**
- Если ты работаешь с UI, pygame, рендерингом, визуальными элементами → **Архитектор #2**
- Если ты работаешь с NPC-поведением, тиками, давлением, решениями → **Архитектор #3**

Прочитай свою секцию (#1, #2 или #3). У других архитекторов читай только строку "Сейчас делает:" — чтобы не конфликтовать по файлам.

---

## DNA — МЕТРИКИ ЗДОРОВЬЯ СИСТЕМЫ

_Сессия: 6.9 мин | Тиков: 226 | LLM-вызовов: 41_

| Метрика | Значение | Δ от прошлой | Интерпретация для LLM |
|---------|----------|--------------|----------------------|
| **SHI** (Simulation Health) | 100% | → +0.0% | ✅ норма: NPC активно принимают решения |
| **NPI** (NPC Pipeline) | 100% | → +0.0% | ✅ 6/6 NPC с реальными координатами |
| **OBI** (Obedience) | 0% | → +0.0% | нет директив в сессии — OBI не применим |
| **SCF** (Spatial Coherence) | 1.0 | → +0.0 | ✅ пространство целостно: граф загружен корректно |
| **ADR** (Debt Ratio) | 0.00 | → +0.0 | нет ADR-записей — невозможно оценить |
| **CVS** (Causal Velocity) | 5.91/мин | ↓ -2.0 | ✅ 5.91/мин: активная сессия |
| **PFI** (Pre-Bus Failure) | 0% | → +0.0% | ✅ норма: пред-шинных отказов нет — CDS видит всё |
| **Tracebacks** | 0 (AttrErr=0, TypeErr=0) | → | ✅ норма |
| **BCI** (Belief Crystallization) | 0 (idx=0.00) | → | ⚠️ Память не кристаллизуется (BCI=0) |
| **BPI** (Break Progress) | 1581 (broken=0) | → | ✅ Давление доходит |
| **NEI** (Need Urgency) | 0 (critical=0) | → | ⚠️ NPC слишком комфортны (NEI=0) |
| **DRI** (Response Integrity) | 100% | → +0.0% | ✅ LLM отвечает на все запросы |
| **DPI** (Dialogue Pipeline) | 100% | → +0.0% | ✅ Конвейер диалогов стабилен |

_История: `reports/dna_history.jsonl` — 79 записей_

## 🟢 КРАСНЫЕ ИНВАРИАНТЫ — ТИХИЕ ДЕГРАДАЦИИ

_Не обнаружено — игра жива._

**Источники проверки:**
- Runtime: `SimulationIntegrityError` в pipeline (не сработал)
- Post-mortem: `InvariantHealthChecker` в CausalObserver (не нашёл)
- Слой ДО: `python backend/tests/IPT.py` (запускается LLM до коммита)

## #1 — АРХИТЕКТОР КОДА (патчи, файлы, архитектура)

### Сейчас делает:
(не определено — обнови MUTATIONS.md)

### Активные баги требующие патча:
_(баги не обнаружены в этой сессии)_

### Последние изменения (git log -5):
  - bd70ce85 fix v2: вычитание решета по настоящему — payload-summaries канона минус секретные записи (прошлая версия брала пустые .summary/.is_secret и была нулевой; «торни» вычтен, тайна гильдии воров остаётся под охраной; диаг состава решета)
  - 8c5b9cbd fix: repeat-детект видит тетрадь диалога (свои реплики тоже), эхо-детект знает имя игрока (player_prefix) — О-6/О-7 из живого прогона; новая rules-база p5_base_a/b (MATCH-пара)
  - 60ef9833 fix: решето тайны не ловит публично употребляемые слова — основы не-секретного канона вычитаются перед заморозкой (иначе «Я кузнец Орм» = secret_leak и D3-рефьюзал на «А вы кто?»; живой прогон Мастера; фон: 8 semlib + cch5 flaky)
  - da5b045c fix: reset кампании = чистый лист включая psyche.beliefs + desires (ADR-O-146) — иначе посев-гейт закрыт живыми beliefs прошлой сессии, канон не сеется, NPC отвечают «Незнакомец»/рефьюзалами (живой прогон Мастера 2026-12-20)
  - 51431bb9 test: сценарий 6 desire-recall (live-приёмка п.4: ADR-O-453, три условия на живой LLM — замер p4_live2: narrator 3/3, reactions 3/3, binding 3/3, leaks 0; секрет закрыт мембраной по дистанции, не присвоен)

### Последние записи MUTATIONS.md:
  - (MUTATIONS.md не найден)

### Файлы с активными TODO/FIXME:
  - C:\DDD\Codex\VSC_Enigma\Enigma\backend\app\core\constants.py
  - C:\DDD\Codex\VSC_Enigma\Enigma\backend\app\domain\constants.py
  - C:\DDD\Codex\VSC_Enigma\Enigma\backend\app\domain\decision_context.py
  - C:\DDD\Codex\VSC_Enigma\Enigma\backend\app\domain\intent_profile.py
  - C:\DDD\Codex\VSC_Enigma\Enigma\backend\app\domain\vital_state.py
  - C:\DDD\Codex\VSC_Enigma\Enigma\backend\app\models\affect.py
  - C:\DDD\Codex\VSC_Enigma\Enigma\backend\app\models\cfrm.py
  - C:\DDD\Codex\VSC_Enigma\Enigma\backend\app\models\npc_state.py
  - C:\DDD\Codex\VSC_Enigma\Enigma\backend\app\models\phase8.py
  - C:\DDD\Codex\VSC_Enigma\Enigma\backend\app\models\pipeline_context.py

---

## #2 — АРХИТЕКТОР UI (pygame, рендеринг, визуал)

### Сейчас делает:
(не определено — обнови MUTATIONS.md)

### Состояние рендеринга (из последней сессии игры):
- NPC с известными координатами (6):
  - `maid_lusya`: x=49.7 y=4.9
  - `blacksmith_orm`: x=26.7 y=5.2
  - `guard_borko`: x=38.2 y=10.8
  - `merchant_goran`: x=26.7 y=5.2
  - `thief_shadow`: x=49.7 y=4.9
  - `tavern_keeper_tornin`: x=49.7 y=4.9
- NPC без координат (lerp не работает, 0):
  - _(нет)_
- Граф-fallback локаций: нет

### Визуальные аномалии:
- spatial_fallback triggered: ✅ нет
- Узлы не найдены (NPC не могут добраться до цели): 0

### Что НЕ трогать (сейчас меняет другой архитектор):
_(см. секции #1 и #3 — файлы backend/app/services/)_

---

## #3 — АРХИТЕКТОР СИМУЛЯЦИИ (NPC, тики, давление, решения)

### Сейчас делает:
(не определено — обнови MUTATIONS.md)

### Состояние симуляции (последняя сессия игры):

**Tick Pipeline:**
Тиков: 226 | Decisions > 0: 11/226 | LLM: 41 вызовов / 82 ответов | Симуляция: ✅ живёт
- LLM "Ничего не произошло": 0 раз
- LLM CJK-галлюцинации: 0 строк
- Стартап backend: ✅
- LLM сервер: ❌ (не доступен при старте)

**Предупреждения:**
  - _(нет)_

**Movement Pipeline (по NPC):**
| NPC | Intent | Score | Traversal | Координаты | Виден игроку |
|-----|--------|-------|-----------|------------|--------------|
| blacksmith_orm | request_service | 1.096 | ✅ | x=26.7 y=5.2 | ✅ |
| guard_borko | observe | 0.785 | ✅ | x=38.2 y=10.8 | ✅ |
| maid_lusya | observe | 0.597 | ✅ | x=49.7 y=4.9 | ✅ |
| merchant_goran | trade | 0.900 | ✅ | x=26.7 y=5.2 | ✅ |
| tavern_keeper_tornin | ambush | 0.826 | ✅ | x=49.7 y=4.9 | ✅ |
| thief_shadow | trade | 1.033 | ✅ | x=49.7 y=4.9 | ✅ |

**NPC с разрывом в pipeline (intent есть, traversal нет):**
  - _(нет разрывов в movement pipeline)_

### Каузальные разрывы:

_Каузальных разрывов не обнаружено_

### Архитектурный долг (не трогать без обсуждения):
- Stale Cognition: DecisionHub работает на state T-1. Требует ADR-059.
- Cognitive Overlay Layer: отдельный спринт.

### Что НЕ трогать (сейчас меняет другой архитектор):
_(см. секции #1 и #2 — файлы frontend/)_