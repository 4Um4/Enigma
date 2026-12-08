# ENIGMA Session State — 2026-12-09 00:50

Кампания: `?` | Игрок: `?`

## ИДЕНТИФИКАЦИЯ АРХИТЕКТОРА

Прочитай эту секцию первой. Определи кто ты по задаче сессии:

- Если ты работаешь с Python-кодом, патчами, архитектурой, багами → **Архитектор #1 или #3**
- Если ты работаешь с UI, pygame, рендерингом, визуальными элементами → **Архитектор #2**
- Если ты работаешь с NPC-поведением, тиками, давлением, решениями → **Архитектор #3**

Прочитай свою секцию (#1, #2 или #3). У других архитекторов читай только строку "Сейчас делает:" — чтобы не конфликтовать по файлам.

---

## DNA — МЕТРИКИ ЗДОРОВЬЯ СИСТЕМЫ

_Сессия: 8.0 мин | Тиков: 270 | LLM-вызовов: 52_

| Метрика | Значение | Δ от прошлой | Интерпретация для LLM |
|---------|----------|--------------|----------------------|
| **SHI** (Simulation Health) | 100% | → +0.0% | ✅ норма: NPC активно принимают решения |
| **NPI** (NPC Pipeline) | 86% | ↓ -14.3% | ⚠️ 6/7 NPC с координатами: есть потери в traversal |
| **OBI** (Obedience) | 0% | → +0.0% | нет директив в сессии — OBI не применим |
| **SCF** (Spatial Coherence) | 1.0 | → +0.0 | ✅ пространство целостно: граф загружен корректно |
| **ADR** (Debt Ratio) | 0.00 | → +0.0 | нет ADR-записей — невозможно оценить |
| **CVS** (Causal Velocity) | 6.53/мин | ↓ -8.4 | ✅ 6.53/мин: активная сессия |
| **PFI** (Pre-Bus Failure) | 0% | → +0.0% | ✅ норма: пред-шинных отказов нет — CDS видит всё |
| **Tracebacks** | 0 (AttrErr=0, TypeErr=0) | → | ✅ норма |
| **BCI** (Belief Crystallization) | 0 (idx=0.00) | → | ⚠️ Память не кристаллизуется (BCI=0) |
| **BPI** (Break Progress) | 1889 (broken=0) | → | ✅ Давление доходит |
| **NEI** (Need Urgency) | 0 (critical=0) | → | ⚠️ NPC слишком комфортны (NEI=0) |
| **DRI** (Response Integrity) | 100% | → +0.0% | ✅ LLM отвечает на все запросы |
| **DPI** (Dialogue Pipeline) | 100% | → +0.0% | ✅ Конвейер диалогов стабилен |

_История: `reports/dna_history.jsonl` — 56 записей_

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
  - 5881e1cc FIX-K23: восстановлен модуль dialogue_impulse — канал «слова -> дела» (контракт восстановлен по трём потребителям: dialogue_executor.py:1377-1395 add_from_dialogue после живой реплики + extract_last_player_line из STM; npc_tick_pipeline.py:1166-1181 drain -> npc_memory_modifiers; campaign_lifecycle.py:557-562 clear_campaign на new_game; реестр thread-safe — продюсер в executor-воркере, drain в main-потоке тика; one-shot drain, потолок веса 0.5 (давление искривляет, не приказывает — ADR-O-391), карман <=8 импульсов; классификатор строки игрока в lowercase-ключи Intent, веса 0.10-0.30, secret_directive x1.5; парсер под фактический формат DialogueSession.to_prompt_block 'Игрок[ -> target][ [intent]]: текст'; micro-тест 6 кейсов зелёный; снимает [K23-IMPULSE] drain failed No module named с каждого тика; честная фиксация: crit1-3 «немая Люса» этим каналом не закрываются — у Люсы не было живой реплики, слой DecisionHub (SEEK_ALLY 0.348 vs grief spread_rumor 0.49) — следующий фронт)
  - 4644c891 CAUSAL FIX-4: movement_speed 2.0 -> 1.2 (TZ kausalnaya tsep zakryta)
  - 24808e16 TEST-ФИКС: B4 crit7 — тест читал несуществующий атрибут _epistemic_resolver (wiring существовал с S189: game_loop.py:830 set_epistemic_services -> tick_orchestrator.py:342-345 кладёт _epistemic_context_resolver; cognition {} был артефактом имени, не отсутствием провязки; гипотеза 2 аудита/'wiring отсутствует' из 89636d2a и ADR-O-448 опровергнута; хвост wiring из реестра снят)
  - 0147ac71 DOCS-ФИКС: атлас ADR — пустая строка-разделитель между записями O-447 и O-448 (при вставке 86c00494 разделитель пропал: файл кончался на Files-строке O-447 без завершающего переноса и запись легла вплотную; конвенция атласа — записи разделены пустой строкой; micro-факт для будущих правок: атлас со смешанными EOL — CRLF 1255 / lone LF 25, без завершающего переноса, правки только методом сырой подстроки)
  - ab9353cc SLEEP FIX-E: spyashchiy NPC ostaetsya vidimym i interaktivnym (dizayn Mastera)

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
  - C:\DDD\Codex\VSC_Enigma\Enigma\backend\app\models\locomotion.py
  - C:\DDD\Codex\VSC_Enigma\Enigma\backend\app\models\npc_state.py
  - C:\DDD\Codex\VSC_Enigma\Enigma\backend\app\models\phase8.py

---

## #2 — АРХИТЕКТОР UI (pygame, рендеринг, визуал)

### Сейчас делает:
(не определено — обнови MUTATIONS.md)

### Состояние рендеринга (из последней сессии игры):
- NPC с известными координатами (6):
  - `maid_lusya`: x=28.2 y=4.2
  - `blacksmith_orm`: x=26.7 y=5.2
  - `guard_borko`: x=60.5 y=8.7
  - `merchant_goran`: x=26.7 y=5.2
  - `thief_shadow`: x=33.8 y=9.7
  - `tavern_keeper_tornin`: x=32.7 y=1.7
- NPC без координат (lerp не работает, 1):
  - `player` (intent=?)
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
Тиков: 270 | Decisions > 0: 14/270 | LLM: 52 вызовов / 104 ответов | Симуляция: ✅ живёт
- LLM "Ничего не произошло": 0 раз
- LLM CJK-галлюцинации: 0 строк
- Стартап backend: ✅
- LLM сервер: ❌ (не доступен при старте)

**Предупреждения:**
  - _(нет)_

**Movement Pipeline (по NPC):**
| NPC | Intent | Score | Traversal | Координаты | Виден игроку |
|-----|--------|-------|-----------|------------|--------------|
| blacksmith_orm | observe | 0.491 | ✅ | x=26.7 y=5.2 | ✅ |
| guard_borko | observe | 0.692 | ✅ | x=60.5 y=8.7 | ✅ |
| maid_lusya | flee | 0.554 | ✅ | x=28.2 y=4.2 | ✅ |
| merchant_goran | change_role | 0.709 | ✅ | x=26.7 y=5.2 | ✅ |
| player | ? | 0.000 | ⏸ | None | ✅ |
| tavern_keeper_tornin | observe | 0.519 | ✅ | x=32.7 y=1.7 | ✅ |
| thief_shadow | ambush | 0.758 | ⏸ | x=33.8 y=9.7 | ✅ |

**NPC с разрывом в pipeline (intent есть, traversal нет):**
  - `thief_shadow`: intent=ambush, traversal=❌, coords=None

### Каузальные разрывы:

_Каузальных разрывов не обнаружено_

### Архитектурный долг (не трогать без обсуждения):
- Stale Cognition: DecisionHub работает на state T-1. Требует ADR-059.
- Cognitive Overlay Layer: отдельный спринт.

### Что НЕ трогать (сейчас меняет другой архитектор):
_(см. секции #1 и #2 — файлы frontend/)_