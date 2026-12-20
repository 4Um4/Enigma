# ENIGMA Session State — 2026-12-20 22:35

Кампания: `?` | Игрок: `?`

## ИДЕНТИФИКАЦИЯ АРХИТЕКТОРА

Прочитай эту секцию первой. Определи кто ты по задаче сессии:

- Если ты работаешь с Python-кодом, патчами, архитектурой, багами → **Архитектор #1 или #3**
- Если ты работаешь с UI, pygame, рендерингом, визуальными элементами → **Архитектор #2**
- Если ты работаешь с NPC-поведением, тиками, давлением, решениями → **Архитектор #3**

Прочитай свою секцию (#1, #2 или #3). У других архитекторов читай только строку "Сейчас делает:" — чтобы не конфликтовать по файлам.

---

## DNA — МЕТРИКИ ЗДОРОВЬЯ СИСТЕМЫ

_Сессия: 8.0 мин | Тиков: 245 | LLM-вызовов: 54_

| Метрика | Значение | Δ от прошлой | Интерпретация для LLM |
|---------|----------|--------------|----------------------|
| **SHI** (Simulation Health) | 100% | → +0.0% | ✅ норма: NPC активно принимают решения |
| **NPI** (NPC Pipeline) | 100% | → +0.0% | ✅ 6/6 NPC с реальными координатами |
| **OBI** (Obedience) | 0% | → +0.0% | нет директив в сессии — OBI не применим |
| **SCF** (Spatial Coherence) | 1.0 | → +0.0 | ✅ пространство целостно: граф загружен корректно |
| **ADR** (Debt Ratio) | 0.00 | → +0.0 | нет ADR-записей — невозможно оценить |
| **CVS** (Causal Velocity) | 6.76/мин | ↑ +4.3 | ✅ 6.76/мин: активная сессия |
| **PFI** (Pre-Bus Failure) | 0% | → +0.0% | ✅ норма: пред-шинных отказов нет — CDS видит всё |
| **Tracebacks** | 0 (AttrErr=0, TypeErr=0) | → | ✅ норма |
| **BCI** (Belief Crystallization) | 0 (idx=0.00) | → | ⚠️ Память не кристаллизуется (BCI=0) |
| **BPI** (Break Progress) | 1714 (broken=0) | → | ✅ Давление доходит |
| **NEI** (Need Urgency) | 0 (critical=0) | → | ⚠️ NPC слишком комфортны (NEI=0) |
| **DRI** (Response Integrity) | 100% | → +0.0% | ✅ LLM отвечает на все запросы |
| **DPI** (Dialogue Pipeline) | 100% | → +0.0% | ✅ Конвейер диалогов стабилен |

_История: `reports/dna_history.jsonl` — 74 записей_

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
  - 24c73f1c feat: п.4 подшаг 2 — семантический recall желаний: is_desire_question в домене, буст desire+3/fantasy+2 в lived-блоке только при вопросе о мечтах; эталон rules сменён p3e_base_a->p4_base_a (старый снят на незакоммиченном снапшоте мира, доказано контролями l7b/l7c и зондом); тесты recall (4)
  - c114d432 test: фон-контракты — seed-provenance dual-реестр (desire/fantasy='chronicle'), test_9 на живой канон Люси (BELIEF_SEED вне реестра), species Тени='human' (вердикт Мастера, канон А3/А5); остаток фона: 8 semlib-golden (долг Л2, отдельный шаг)
  - 3ef2b5f5 docs: запись п.4 подшаг 1 в MUTATIONS — авторский посев DESIRE_SEED (AUTHOR-происхождение, идемпотентность, фантазия только в памяти)
  - 70f97523 feat: п.4 подшаг 1 — авторский посев DESIRE_SEED: DesireSource.AUTHOR (мини-ADR), EntryKind.FANTASY_SEED + CauseKind.DESIRE, канон-записи (Ж-1а/б причинная связь, Ж-2а/б/в разделены, Ж-4 фантазия), build_seed_desires + память desire/fantasy, идемпотентный посев без флагов
  - 8ff17b86 docs: запись Л2-финал в MUTATIONS — цепь клейма самопредставления доказана живьём (якорь→акты→доставка→клейм→промпт)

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
  - `maid_lusya`: x=32.7 y=1.7
  - `blacksmith_orm`: x=24.4 y=4.7
  - `guard_borko`: x=40.6 y=10.5
  - `merchant_goran`: x=24.4 y=4.7
  - `thief_shadow`: x=24.4 y=4.7
  - `tavern_keeper_tornin`: x=32.7 y=1.7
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
Тиков: 245 | Decisions > 0: 13/245 | LLM: 54 вызовов / 108 ответов | Симуляция: ✅ живёт
- LLM "Ничего не произошло": 0 раз
- LLM CJK-галлюцинации: 0 строк
- Стартап backend: ✅
- LLM сервер: ❌ (не доступен при старте)

**Предупреждения:**
  - _(нет)_

**Movement Pipeline (по NPC):**
| NPC | Intent | Score | Traversal | Координаты | Виден игроку |
|-----|--------|-------|-----------|------------|--------------|
| blacksmith_orm | request_service | 1.050 | ✅ | x=24.4 y=4.7 | ✅ |
| guard_borko | observe | 0.660 | ✅ | x=40.6 y=10.5 | ✅ |
| maid_lusya | observe | 0.454 | ✅ | x=32.7 y=1.7 | ✅ |
| merchant_goran | talk | 1.008 | ✅ | x=24.4 y=4.7 | ✅ |
| tavern_keeper_tornin | trade | 0.730 | ✅ | x=32.7 y=1.7 | ✅ |
| thief_shadow | observe | 0.697 | ✅ | x=24.4 y=4.7 | ✅ |

**NPC с разрывом в pipeline (intent есть, traversal нет):**
  - _(нет разрывов в movement pipeline)_

### Каузальные разрывы:

_Каузальных разрывов не обнаружено_

### Архитектурный долг (не трогать без обсуждения):
- Stale Cognition: DecisionHub работает на state T-1. Требует ADR-059.
- Cognitive Overlay Layer: отдельный спринт.

### Что НЕ трогать (сейчас меняет другой архитектор):
_(см. секции #1 и #2 — файлы frontend/)_