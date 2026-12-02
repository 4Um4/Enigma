# ENIGMA v0.5.4.7.3 — Баг «НПС бегут из таверны» и другие баги старта игры

> **Тип документа:** отчёт о расследовании + инструкция по исправлению.
> **Снимок кода:** `Enigma-V.0.5.4.7.3_-` (все номера строк — для этого снимка).
> **Метод:** баг воспроизведён headless-прогоном production-пути (`TavernGameplayHarness` → `game_loop.idle_tick("Open_road")`, 40 тиков, seed 42), плюс статический анализ каузальной цепочки. Все цитаты логов ниже — реальные строки этого прогона.
> **Кампания:** `Open_road`, локация старта `tavern` («Таверна Серебряный Волк»), НПС: Торнин, Люся, Борко, Орм, Тень, Горан.

---

## 0. Сводка (коротко)

| # | Баг | Первопричина | Критичность |
|---|-----|--------------|-------------|
| BUG-1 | Игра стартует в **12:00**, а не 07:00; в полдень по расписаниям Борко и Тень должны быть в другой локации | `scene_init.py:432` — дефолт `"12:00"`, метаданные кампании пусты | Высокая |
| BUG-2 | Потребности (`shelter_urge`, `social_urge`, `fatigue`) **насыщаются до 1.0 за ~30 тиков и никогда не сбрасываются** — все НПС переходят в «аварийный режим» и бегут спать/есть | `life_engine.py:99-102` — рост 0.08/тик при тике 10 с; контур насыщения (`ACTIVITY_LIFECYCLE_ENABLED`+`DESIRES_ENABLED`) по умолчанию выключен; legacy-сброс по подстроке `"sleeping"` не срабатывает для метки `going_to_sleep` | **Критическая** |
| BUG-3 | **Аватар игрока обрабатывается как НПС**: получает need-driven интенты, exploration, его «режим» становится `going_to_sleep`, позицию дёргает между таверной и city_gate | `game_loop.py:1033-1081` — аватар инжектится в список НПС (`tier: "major"`); в `life_engine` нет исключения для `player` | **Критическая** |
| BUG-4 | НПС визуально **бегут**: скорость по умолчанию 2.0 м/с (7,2 км/ч — бег) | `models/contracts.py:17` `BodyCapabilities.movement_speed = 2.0` | Средняя |
| BUG-5 | **Барная стойка не содержит ресурсов. Пива (ale) нет ни у кого, еда — 1 порция у Торнина. Торговый канал по умолчанию выключен** | объект `bar` — просто проп без инвентаря; `carried_objects` архетипа не содержат tradable-товаров; `WORK_ENABLED` default OFF | Высокая |
| BUG-6 | Горан зависает в «рваном» состоянии (`location_id=None`) у входа | кросс-локационная релокация рвётся proactive-интентами; S186/boundary-пишущие пути оставляют запись без локации | Средняя |
| BUG-7 | Время в разных сценах рассинхронизировано (в city_gate застыло 12:00) | `game_loop.py:1410-1421` — сцена-цель переноса создаётся с `"12:00"`; LifeEngine читает `environment.time_of_day`, а не `game_time_seconds` | Средняя |
| BUG-8 | «Пинг-понг»: НПС каждые 1-2 тика дёргаются proactive-перемещениями (`proactive_spread_rumor`, `proactive_offer_job`, ...), рвя длительные релокации | `npc_tick_pipeline.py:1323-1367` — генерация MacroMovementGoal без учёта активной релокации | Средняя |
| BUG-9 | Стартовая расстановка НПС игнорирует расписания (все 6 стоят в таверне в любое время) | `scene_factory.py:85-98` — размещение только из editor-JSON `npcs` | Дизайн-долг |

**Ответ на главный вопрос одной строкой:** НПС не «бегут в панике» — они *исполняют расписания и аварийные потребности*: на старте (фактические 12:00) Борко идёт на пост в `city_gate`, Тень — спать в палатку `city_gate:tent_3`; через минуту игры потребность сна у всех достигает 1.0 (сбой калибровки), и Орм с Гораном тоже уходят спать в палатки `city_gate`. Уходят все через единственную дверь (главный вход), переход между картами мгновенный — со стороны это выглядит как «все побежали вон из таверны в неизвестном направлении и исчезли». Торнин и Люся остаются, потому что их постель и работа — внутри таверны.

---

## 1. Как воспроизводилось

Headless-прогон каноническим harness'ом (единственная входная точка gameplay-тестов в production runtime, `backend/tests/gameplay/harness.py`):

```python
from tests.gameplay.harness import TavernGameplayHarness
h = TavernGameplayHarness(seed=42)
h.new_game()                      # production build_game_loop + load_campaign
for i in range(40):
    h.game_loop.idle_tick("Open_road")   # тот же путь, что и живая игра
```

Ключевые наблюдения прогона (цитаты логов):

```
tavern: tick=0 time_of_day='12:00'                       ← стартовое время 12:00, а не 07:00

[DIAG_D3] tick=1 INTENT reason=schedule:guarding_gate+relocation target=guard_post   ← Борко на пост
[PIPELINE][MOVEMENT][INTENT_SCHEDULE] npc=thief_shadow target=tent_3 reason=schedule:sleeping+relocation

[LIFE_ENGINE] Need-driven: merchant_goran  → sleeping (need=shelter_urge=0.56)       ← через ~7 тиков
[LIFE_ENGINE] Need-driven: blacksmith_orm  → sleeping (need=shelter_urge=0.56)
[LIFE_ENGINE] Need-driven: tavern_keeper_tornin → sleeping (need=shelter_urge=0.64)  ← Торнин уходит из-за стойки

[BOUNDARY_DWELL] npc=thief_shadow at tavern:exit_east; transfer at tick 10           ← выход через дверь
[PIPELINE][MOVEMENT][RELOCATE] npc=thief_shadow → zone=city_gate:gate_arch ... dist=42.62 ticks=22

# Итог через 40 тиков:
  guard_borko: ABSENT from scene          ← Борко «исчез» (перешёл в city_gate)
  thief_shadow: ABSENT from scene         ← Тень ушла в палатки
  merchant_goran: loc=None node=tavern:entrance   ← Горан в рваном состоянии
  tavern_keeper_tornin: node=tavern:right_table   ← Торнин не за стойкой

# Потребности после 30 тиков (порог срабатывания 0.5):
  guard_borko:   needs={'hunger': 0.4,  'shelter_urge': 1.0, 'social_urge': 1.0, 'fatigue': 1.0}
  merchant_goran: needs={'hunger': 0.88, 'shelter_urge': 1.0, 'social_urge': 1.0, 'fatigue': 1.0}
  maid_lusya:    needs={'hunger': 1.0,  'shelter_urge': 1.0, 'social_urge': 1.0, 'fatigue': 1.0}
  tavern_keeper_tornin: needs={'hunger': 0.64, 'shelter_urge': 1.0, 'social_urge': 1.0, 'fatigue': 1.0}
  player:        needs={'hunger': 0.8,  'shelter_urge': 1.0, 'social_urge': 1.0, 'fatigue': 1.0}  ← аватар!
  player: routine.current='going_to_sleep'   ← режим игрока перезаписан движком
```

Скрипты воспроизведения приложены рядом (папка `probes/`): `repro_startup.py`, `track_npc.py`, `check_time_and_borko.py`, `dump_needs.py`, `validate_evening_start.py`, `check_bar_resources.py`.

---

## 2. Каузальная цепочка главного бага

```
СТАРТ ИГРЫ (New Game → POST /player/session → ensure_scene_initialized)
 │
 ├─(BUG-1) Сцена tavern создаётся с environment.time_of_day = "12:00"
 │         (campaign_meta.json после ресета пуст; дефолт в scene_init.py:432 — "12:00")
 │
 ├─ LifeEngine читает время 12:00 и раскладывает расписания:
 │    ├─ Борко  08:00-20:00 guarding_gate → city_gate:guard_post   → ИДЁТ К ДВЕРИ
 │    ├─ Тень   06:00-18:00 sleeping      → city_gate:tent_3       → ИДЁТ К ДВЕРИ
 │    ├─ Орм    12:00-14:00 eating        → tavern:main_hall       → остаётся (пока)
 │    ├─ Горан  08:00-12:00 working       → tavern:right_table     → остаётся (пока)
 │    ├─ Торнин 12:00-14:00 eating        → tavern:right_table     → остаётся, НО не за стойкой
 │    └─ Люся   06:00-21:00 working       → tavern:kitchen         → остаётся
 │
 ├─(BUG-2) _tick_needs(): +0.08 к КАЖДОЙ потребности за тик (тик = 10 игровых секунд)
 │    │   0 → 0.5 (порог) за ~7 тиков ≈ 70 игровых секунд ≈ меньше минуты живой игры
 │    │
 │    └─ need-driven OVERRIDE (priority 0.8 > schedule 0.6): «сон» побеждает работу
 │         ├─ Орм    → tent_1 (city_gate)   → ИДЁТ К ДВЕРИ
 │         ├─ Горан  → tent_2 (city_gate)   → ИДЁТ К ДВЕРИ (и рвётся proactive-интентами → BUG-6)
 │         ├─ Торнин → kitchen_bed_2         → уходит из-за стойки спать в полдень
 │         └─ Люся   → kitchen_bed_1
 │
 ├─(BUG-8) Попутно DecisionHub генерирует proactive_* перемещения каждые 1-2 тика
 │         (spread_rumor/offer_job/seek_ally/change_role) — рвут длительные релокации,
 │         НПС мечется между узлами («бегают по залу»)
 │
 ├─(BUG-4) Все перемещения со скоростью 2.0 м/с — визуально БЕГ
 │
 ├─ У выхода: boundary-узлы exit_east (→city_gate) и exit_south (→market_square)
 │         оба привязаны к координатам главного входа (R2-FLEE-ROUTE-FIX) →
 │         ВСЕ уходят через одну дверь
 │
 ├─ BOUNDARY_DWELL (2 тика стоят в дверях) → S186 переносит в соседнюю карту
 │         → НПС пропадает из вида таверны («исчез в неизвестном направлении»)
 │
 └─(BUG-3) Аватар игрока тоже получает need-driven «sleeping» и exploration-интенты,
           его запись дёргается между сценами tavern (corner_table) и
           city_gate (gate_road, x=61.5) каждый тик; режим — going_to_sleep
```

---

## 3. Ответы на вопросы

### 3.1 Почему НПС бегут и куда?

Они **не бегут от страха** — интента FLEE в логах старта нет вообще. Это штатные механизмы, работающие на неверных входных данных:

1. **Куда:** см. таблицу целей из конфигов `config/npc/individuals/*.json`:

| НПС | Куда идёт на старте (12:00) | Целевой узел | Локация | Причина |
|---|---|---|---|---|
| guard_borko | На пост | `guard_post` | **city_gate** | расписание `guarding_gate` (08:00-20:00) |
| thief_shadow | Спать | `tent_3` | **city_gate** | расписание `sleeping` (06:00-18:00) |
| blacksmith_orm | Спать | `tent_1` | **city_gate** | need-driven `shelter_urge≥0.5` (сбой BUG-2) |
| merchant_goran | Спать | `tent_2` | **city_gate** | need-driven `shelter_urge≥0.5` (сбой BUG-2) |
| tavern_keeper_tornin | Спать / есть | `kitchen_bed_2` / `right_table` | tavern | расписание `eating` (12:00-14:00) + need-driven |
| maid_lusya | Работать / спать | `kitchen` / `kitchen_bed_1` | tavern | расписание `working` |

2. **Почему выглядит как бег:** скорость 2.0 м/с (BUG-4) + постоянные мелкие proactive-перемещения (BUG-8).
3. **Почему «в неизвестном направлении»:** все boundary-переходы (`exit_east` → city_gate, `exit_south` → market_square) компилятор графа привязывает к координатам главного входа (`graph_compiler.py`, R2-FLEE-ROUTE-FIX: приоритет авторскому `entrance`). НПС выходит в дверь и мгновенно переносится на другую карту, которую игрок не видит.

### 3.2 Почему Борко сначала остаётся, а потом исчезает?

Это точное описание его траектории:

1. На тике 1 Борко получает релокацию `guard_post` (city_gate) и начинает идти к двери.
2. По пути его **прерывают** proactive-интенты (`proactive_spread_rumor`, `proactive_seek_ally` — логи: `RELOCATE npc=guard_borko → zone=tavern:fireplace reason=proactive_spread_rumor`) — он ходит кругами по залу. Отсюда «остаётся».
3. Когда он доходит до входа: `BOUNDARY_DWELL` — 2 тика стоит в дверном проёме (`movement_engine.py:461-478`, `BOUNDARY_DWELL_TICKS = 2` в `constants.py:183`).
4. S186 (World-level Cross-Location Transfer Queue) переносит его в сцену `city_gate` — **запись удаляется из `npc_positions` таверны**. Для игрока он «просто исчез».

В нашем прогоне: тики 1-30 — Борко ещё виден в таверне, к тику 35-40 — `ABSENT from scene`. При интервале тиков фронтенда 0.5–3 с (`frontend/constants.py:19-21`) это 30–90 секунд живой игры — «спустя какое-то время исчезает».

### 3.3 Почему НПС не занимаются обычными делами?

Занимаются — но их «обычные дела» на старте выглядят ненормально из-за трёх сбоев:

1. **BUG-2 (главный):** потребности растут в ~500 раз быстрее, чем должны. При тике 10 игровых секунд (`GAME_TICK_INTERVAL_SECONDS = 10`, `constants.py:209`) рост 0.08/тик означает полную сатурацию за ~2,5 игровые минуты. Реальный человек насыщает потребность сна за ~16 часов бодрствования. Как только `shelter_urge ≥ 0.5`, need-driven интент (priority 0.8) **глушит расписание** (priority 0.6, комментарий в `life_engine.py:1352-1358`: «schedule = constitution, needs = emergency signals») — и НПС бросает работу/еду/разговор и идёт искать кровать. Через минуту игры ВСЕ шесть НПС и аватар находятся в этом «аварийном» состоянии.
2. **Контур насыщения выключен.** Сброс потребностей в `ON`-режиме должна делать вертикаль «желание → деятельность → исход» (`ACTIVITY_LIFECYCLE_ENABLED` + `DESIRES_ENABLED`), но оба флага по умолчанию OFF (сами разработчики помечают их как ROLLOUT-PENDING в roadmap, см. `scripts/s363_roadmap_mutations.py`, S362). В legacy-режиме сброс происходит только по подстроке: `elif activity_name in current_activity: needs[need_name] = 0.0` (`life_engine.py:1521-1523`). Для сна жизненный цикл ставит метку `going_to_sleep` — подстрока `"sleeping"` в ней **не содержится**, поэтому потребность сна не сбрасывается даже когда НПС лёг. Плюс need-driven путь сознательно не пишет `routine.current="sleeping"` до фактического засыпания (SLEEP-SLICE, `life_engine.py:1677-1681`), а фактическое засыпание почти никогда не наступает, потому что релокацию к кровати рвут proactive-интенты (BUG-8). Замкнутый круг: потребность не гасится → релокация → обрыв → снова релокация.
3. **BUG-9:** стартовая расстановка всегда ставит всех шестерых в таверну независимо от времени суток, поэтому на старте гарантированно виден «исход» тех, кто по расписанию должен быть в другом месте.

### 3.4 Почему Торнин не стоит за барной стойкой?

Три причины подряд (по хронологии прогона):

1. **12:00-14:00 у него по расписанию обед** (`tornin.json`: `"12:00-14:00": "eating"` → позиция `right_table`). Из-за BUG-1 игра стартует именно в 12:00, поэтому в первые минуты он идёт к столу, а не к стойке. За стойку он должен встать в 14:00 (`working` → `behind_bar`) — но за это время (720 тиков по 10 с ≈ 6–36 минут реального времени) успевает сработать пункт 2.
2. **BUG-2:** `shelter_urge` достигает 0.64 к ~8-му тику и 1.0 к ~13-му — need-driven «сон» (priority 0.8) глушит работу, и Торнин идёт к `kitchen_bed_2` спать в полдень (лог: `Need-driven: tavern_keeper_tornin → sleeping (need=shelter_urge=1.00)`, затем `INTENT_SCHEDULE npc=tavern_keeper_tornin target=kitchen_bed_2`).
3. **BUG-8:** даже когда он «работает», proactive-перемещения (`proactive_spread_rumor` и т.п.) уводят его от стойки каждые несколько тиков.

Учтите также: узел `behind_bar` в графе есть и размечен правильно (`tavern.json`: `role: "inn_desk"`, тег `workplace:tavern_keeper`), стартовая позиция Торнина (29.1, 7.1) — рядом со стойкой. То есть сама привязка «работа = за стойкой» в данных корректна — его оттуда уводят только перечисленные сбои.

### 3.5 Содержит ли барная стойка ресурсы (еду/пиво)?

**Нет. Доказательства из живой сцены:**

1. Объект стойки в сцене — это чистый проп:
   ```
   obj_0: name='Барная стойка #1' type='bar' state='intact'
   ```
   Поля `position/size/passability/cover/sprite` — и **никакого инвентаря**. Ни в `frontend/map_editor/campaigns/Open_road/locations/tavern.json` (объект `type:"bar"`), ни в `location_templates.json` (`bar_counter`: только `hp: 30`) товара нет.
2. Торговля идёт не через объекты, а через **`stock_for_sale` экономического профиля продавца** (`service_factories.py:107-148`), который строится из `carried_objects` НПС. У Торнина (`config/npc/archetypes/tavern_keeper.json`: `["apron", "keys", "coin_pouch", "food", "Potables"]`) после фильтра по `GOODS_PRICES` (`constants.py:118-135`) остаётся:
   ```
   tavern_keeper_tornin: stock_for_sale = {'food': 1}   # ОДНА порция похлёбки
   ```
   Маркер `"Potables"` (напитки) не имеет цены в `GOODS_PRICES` и отбрасывается фильтром — **пива (ale) в мире не существует ни в одном количестве**. Рестока нет вообще (комментарий в `service_factories.py:137`: «ресток — отдельная будущая механика»).
3. Прямая проверка покупки: `create_order(buyer="player", good="ale")` → **`None`** (нет товара у продавца).
4. Торговый канал вообще выключен: `WORK_ENABLED` по умолчанию OFF (`work_orders.py:68-74`) — тесты торговли вынуждены ставить `os.environ["WORK_ENABLED"] = "1"` и **вручную сеять сток** (`tests/gameplay/test_bar_counter_trade.py`: `profiles[_SELLER].stock_for_sale[_GOOD] = 10.0`). Примечание: по внутреннему roadmap проекта (S362/COV-D1) включение `WORK_ENABLED` заблокировано до готовности ConsumptionResolver — поэтому чинить надо данными (см. FIX-5), а не переключением флага.

**Итог:** «Торнин продаёт всем еду и пиво» сейчас невозможен в принципе: пива нет в онтологии торговли, еда — 1 порция, канал выключен. Что нужно сделать — в разделе FIX-5.

---

## 4. Инструкции по исправлению

> Порядок внедрения: **FIX-2 → FIX-1 → FIX-3 → FIX-4 → FIX-5 → FIX-8 → FIX-7 → FIX-6**.
> FIX-2 и FIX-1 устраняют сам «исход», FIX-3..FIX-5 — сопутствующие наблюдаемые баги.

### FIX-1. Стартовое время игры (BUG-1)

**Симптом:** новая игра начинается в 12:00; в полдень Борко и Тень по расписанию находятся в других локациях и сразу идут к двери.

**Корневая причина:**
- `backend/app/api/routes.py:1444` — `POST /player/session` вызывает `ensure_scene_initialized()`.
- `backend/app/services/game_loop/scene_init.py:432-433`:
  ```python
  time_of_day = campaign_state.metadata.get("time_of_day", "12:00") if campaign_state else "12:00"
  ```
  После New Game `saves/Open_road/campaign_meta.json` пуст → берётся дефолт `"12:00"`. Штатный резолвер `_resolve_initial_time()` (там же, строки 20-28, дефолт `"07:00"`) до создания сцены в этом пути **не вызывается** — он работает только в `_load_or_create_scene` (строка 230), когда сцены ещё нет, но `ensure_scene_initialized` уже создала её раньше.

**Исправление (минимальное):**

```python
# backend/app/services/game_loop/scene_init.py, ensure_scene_initialized (~строка 432)
# БЫЛО:
#   time_of_day = campaign_state.metadata.get("time_of_day", "12:00") if campaign_state else "12:00"
# СТАЛО — единый источник начального времени:
time_of_day = _resolve_initial_time(None, campaign_state)
```

**Исправление (правильное, дизайн-уровень):** выбрать стартовое время, при котором таверна по расписаниям населена. Проверено прогоном: при старте **19:00** в таверне остаются 5 из 6 НПС (Торнин — working за стойкой, Люся — kitchen, Орм и Горан — drinking у стойки, Тень — observing в углу; уходит только Борко — он до 20:00 на посту). Варианты:
- (а) прописать в кампанию стартовые метаданные: при создании `campaign_meta.json` писать `"time_of_day": "19:00"` (или иное согласованное время);
- (б) сделать стартовое время параметром кампании в `frontend/map_editor/campaigns/Open_road/campaign.json` и читать его в `ensure_scene_initialized`;
- (в) реализовать расстановку по расписанию на старте (см. FIX-9) — тогда любое время честно.

**Проверка:** `probes/check_time_and_borko.py` — в начальном состоянии сцены должно быть `time_of_day='19:00'` (или выбранное), и в списке `INTENT_SCHEDULE` первых тиков не должно быть `guarding_gate+relocation` у Борко.

### FIX-2. Калибровка и сброс потребностей (BUG-2) — приоритет №1

**Симптом:** через ~30 тиков (меньше минуты живой игры) у всех НПС и аватара `shelter_urge=1.0, social_urge=1.0, fatigue=1.0`; все бросают дела и идут спать/есть; Торнин уходит из-за стойки в полдень.

**Корневая причина (три составляющие):**

1. Скорость роста не привязана к игровому времени. `backend/app/services/npc/life_engine.py:102`:
   ```python
   _NEED_DECAY_PER_TICK: float = 0.08
   ```
   при `GAME_TICK_INTERVAL_SECONDS = 10` это полная сатурация за ~130 игровых секунд. Порог `_NEED_THRESHOLD = 0.5` (строка 99) достигается за ~70 с. Плюс LifeEngine тикает чаще оркестратора (~1.8 раза на сценовый тик) — фактически порог пробивается за ~4-5 сценовых тиков.
2. Legacy-сброс по подстроке не покрывает реальные метки сна. `life_engine.py:1518-1526`:
   ```python
   elif activity_name in current_activity:
       needs[need_name] = 0.0
   ```
   Для `shelter_urge/fatigue → "sleeping"` фактическая метка на пути ко сну — `going_to_sleep` (`"sleeping" in "going_to_sleep"` → False), поэтому до фактического засыпания потребность не гасится никогда, а засыпание почти не наступает из-за BUG-8.
3. Штатный контур насыщения (вертикаль «желание → деятельность → исход», которая должна владеть потребностями) выключен флагами `ACTIVITY_LIFECYCLE_ENABLED` и `DESIRES_ENABLED` (оба default OFF — это осознанный ROLLOUT-PENDING самого проекта).

**Исправление (быстрое, без включения ROLLOUT-PENDING флагов):**

```python
# backend/app/services/npc/life_engine.py, блок констант (~строки 99-102)

# Порог оставить, рост привязать к игровому времени:
from app.core.constants import GAME_TICK_INTERVAL_SECONDS

# Целевая динамика: полная сатурация за ~16 игровых часов бодрствования
# (57600 игровых секунд). Раньше: 0.08/тик = сатурация за ~2,5 игровые минуты.
_NEED_GROWTH_PER_GAME_SECOND: float = 1.0 / 57600.0
_NEED_DECAY_PER_TICK: float = _NEED_GROWTH_PER_GAME_SECOND * GAME_TICK_INTERVAL_SECONDS
```

И починить сброс в legacy-ветке `_tick_needs` (строки 1518-1526):

```python
# БЫЛО:
#   elif activity_name in current_activity:
#       needs[need_name] = 0.0
# СТАЛО: нормализация сонных меток (going_to_sleep / sleeping / sleeping_hard)
_SLEEPISH = ("sleeping", "going_to_sleep", "falling_asleep", "sleep")

def _label_satisfies(need_name: str, activity_name: str, current_activity: str) -> bool:
    if need_name in ("shelter_urge", "fatigue"):
        return any(s in current_activity for s in _SLEEPISH)
    return activity_name in current_activity
```

и в `_tick_needs` использовать `_label_satisfies(need_name, activity_name, current_activity)` вместо `activity_name in current_activity`.

Дополнительно (рекомендуется): в `_check_need_driven_movement` не генерировать новую релокацию к кровати, если у НПС уже есть активный traversal с `reason` начинающимся на `need_driven:`/`schedule:` и той же целью — иначе повторные интенты плодятся каждый тик (см. логи: `target=tent_2 reason=need_driven:shelter_urge=1.00+relocation` повторяется десятки раз).

**Долгосрочно (путь самого проекта):** после завершения rollout-цикла включить пару `DESIRES_ENABLED` + `ACTIVITY_LIFECYCLE_ENABLED` — тогда насыщением владеет терминал деятельности (`activity_lifecycle_service.living_activity_owns_needs()`), и legacy-подстроки уйдут.

**Проверка:** `probes/dump_needs.py` — после 30 тиков потребности не должны превышать ~0.01-0.1; в логах не должно быть серий `Need-driven: ... shelter_urge=1.00`.

### FIX-3. Аватар игрока не должен быть самостоятельным НПС (BUG-3)

**Симптом:** в логах `[LIFE_ENGINE] Need-driven: player → sleeping`; аватару пишется `routine.current='going_to_sleep'`, `stress_delta=10`, `psyche_state='alert'`; позиция игрока дёргается между сценами: то `tavern:corner_table (32.8, 14.7)`, то `city_gate:gate_road (61.5, 9.0)` — запись `player` присутствует в `npc_positions` обеих сцен.

**Корневая причина:** `backend/app/services/game_loop/game_loop.py:1033-1081` — ADR-O-030/035 инжектит аватар в список НПС как `tier: "major"` («Игрок участвует в макро-симуляции (NeedEngine, Stress)»). Побочный эффект: LifeEngine обрабатывает его наравне со всеми — `_tick_needs`, `_check_need_driven_movement`, exploration (`_unknown_route` → `exploration:frontier` → `city_gate:exit_west`). У аватара нет расписания, поэтому любые need-driven/exploration интенты двигают его против воли игрока.

**Исправление:** оставить аватару участие в физиологии/стрессе, но исключить автономное движение. В `life_engine.py` в тике (цикл `for npc in npcs`, ~строка 562) после определения `npc_id`:

```python
_is_avatar = npc_id == "player"
```

и далее:

1. В месте вызова потребностей (строки 1345-1350):
   ```python
   if IntentDomain.ROUTINE in _viable and ... and not _is_avatar:
       self._tick_needs(npc)
       need_intent, need_wake_changes = self._check_need_driven_movement(npc, tick)
   ```
2. В блоке exploration (строки ~684-701): не создавать `_exploration_intent` для `_is_avatar`.
3. В кросс-локационной schedule-релокации (строки ~2117-2140): для аватара не генерировать `MacroMovementGoal` вообще (у него нет расписаний, любая такая цель — ошибка).

Дополнительно проверить S186/scene-писателей: запись `npc_positions["player"]` должна существовать **только в сцене текущей локации игрока** (фронтенд и так пишет её через whitelist в `POST /game/{id}/scene_state`, `routes.py:1410-1425`; дублирование в city_gate порождает «мерцание»).

**Проверка:** `probes/track_npc.py` — за 45 тиков у `player` не должно быть записей `Need-driven: player`, `exploration` и смен локации; `local_position` аватара должен меняться только от ввода игрока.

### FIX-4. Скорость перемещения (BUG-4)

**Симптом:** все НПС передвигаются бегом.

**Корневая причина:** `backend/app/models/contracts.py:17` — `movement_speed: float = 2.0` (7,2 км/ч — это бег; спокойный шаг ~1.2-1.4 м/с). MovementEngine пишет эту скорость в traversal (`movement_engine.py:840-850`), фронтенд рендерит lerp по ней (`frontend/game_screen.py:176`).

**Исправление:**

```python
# backend/app/models/contracts.py:17
movement_speed: float = 1.2   # спокойная ходьба; бег — только для FLEE/combat
```

Опционально (когда появятся FLEE-сценарии): в месте создания `MacroMovementGoal` для реактивных причин (`reason` содержит `flee`/`combat`) передавать `body_capabilities` с `movement_speed=2.5-3.0` (замена dataclass `BodyCapabilities` — он frozen).

**Проверка:** визуально НПС идут шагом; в `probes/track_npc.py` за тик смещение ~1.2 м вместо ~2 м.

### FIX-5. Стойка должна продавать еду и пиво (BUG-5)

**Симптом:** Торнин не продаёт ничего; пива в мире нет; еда — 1 порция.

**Исправление (данные + один шов кода):**

1. **Стартовый запас продавца по роли.** В `backend/app/services/game_loop/service_factories.py` после строки ~142 (там, где `_profiles[_nid].stock_for_sale = dict(_tradable)`) добавить посев роли:
   ```python
   _ROLE_STARTING_STOCK = {
       "tavern_keeper": {"ale": 20.0, "food": 10.0},
   }
   _arch = str(_npc.get("_archetype") or _npc.get("archetype") or "")
   if _arch in _ROLE_STARTING_STOCK:
       _profiles[_nid].stock_for_sale.update(_ROLE_STARTING_STOCK[_arch])
   ```
   (Категорически проще, чем расширять `carried_objects`, который кодирует количество «1 на элемент списка» и не поддерживает ресток.)
2. **Ресток** (без него бар умрёт после 20 кружек): минимальный вариант — при `initialize_scene` новой сцены восстанавливать стартовый запас роли (`scene_factory`/`scene_init` уже вызывает `_materialize_npc_inventory` — рядом добавить и посев стока, либо таймер суточного рестока в `world_tick_engine`).
3. **Торговый канал:** не переключать `WORK_ENABLED` глобально (заблокировано проектным roadmap'ом до COV-D1), а включать точечно для канала бармена при наличии у него `stock_for_sale` — либо дождаться rollout-цикла WORK. Если решите включить: `game_launcher.py` перед стартом бэкенда — `os.environ.setdefault("WORK_ENABLED", "1")` и прогнать приёмочный цикл из `tests/gameplay/test_bar_counter_trade.py`.
4. **Онтология:** маркер `"Potables"` из `carried_objects` трактирщика либо удалить (он мёртвый — не tradable, не физический), либо завести ему цену `"ale"` в `GOODS_PRICES` — сейчас он только путает.
5. **Дизайн стойки (опционально):** связать объект `Барная стойка` с продавцом (`obj_0` — добавить `"shop_keeper": "tavern_keeper_tornin"`), чтобы UI «купить у стойки» находил продавца автоматически. Сами товары всё равно живут в профиле продавца, не в объекте.

**Проверка:** `probes/check_bar_resources.py` — должно быть `tavern_keeper_tornin: stock_for_sale={'food': 1→10, 'ale': 20}` и `create_order(buyer="player", good="ale")` возвращает id ордера (при включённом канале), `settle_order` завершается COMPLETED.

### FIX-6. Рваное состояние Горана (BUG-6)

**Симптом:** `merchant_goran: loc=None node=tavern:entrance` — запись в сцене таверны без локации; НПС «завис» у входа, одновременно числится в сценах tavern и city_gate.

**Что известно:** это тот же класс проблем, что уже расследовался проектом — см. готовые форензики:
- `backend/tests/sandbox/SUPERBOX/scenarios/same_loc_disappearance_forensic.py` (gap-детектор presence/visibility по каждому тику);
- `backend/tests/sandbox/SUPERBOX/scenarios/borko_shadow_full_day_test.py` (аудит атомарности `location_id`+`local_position`, детект torn-state «НПС в двух сценах»);
- правила владения записями: `life_engine.py:560-620` (V8-SP-19 / S267 — сцена владеет записью НПС только если его позиция префиксована этой локацией);
- исполнитель переноса: S186 в `tick_orchestrator.py` (`_pending_transfers`), `boundary_dwell` в `movement_engine.py:461-500`.

**Гипотеза (по логам прогона):** серия `RELOCATE ... reason=proactive_offer_job` рвёт релокацию к `tent_2` в момент, когда Горан уже стоит в boundary-узле; S186 помечает перенос, но proactive-цель возвращает его в узел таверны, а `location_id` в записи затирается. После FIX-8 воспроизведите прогон `borko_shadow_full_day_test.py` + `same_loc_disappearance_forensic.py`: если torn-state остался — добавьте инвариант «запись НПС обязана иметь `location_id == <сцена>` при `position` без префикса чужой локации» в `scene_state_manager.apply_change` (валидатор), чтобы аномалия ловилась громко, а не молча.

### FIX-7. Рассинхрон времени между сценами (BUG-7)

**Симптом:** в прогоне tavern показывает `time='19:00'`, а параллельно city_gate — `time='12:00'`; LifeEngine во вторичной сцене живёт по неверному времени.

**Корневая причина:**
- `game_loop.py:1410-1421` — при создании сцены-цели переноса копируются только `tick` и `game_time_seconds`, а `environment.time_of_day` остаётся `"12:00"`.
- `life_engine.py:191-215` `_parse_game_time()` читает `environment.time_of_day` (строку), а не абсолютное `game_time_seconds`. `_advance_idle_time` обновляет строку только в активной сцене (`tick_orchestrator.py:2626-2628`).

**Исправление (устойчивое):** `_parse_game_time` должен предпочитать абсолютное время:

```python
# life_engine.py, _parse_game_time — в начало функции:
gts = scene_state.get("game_time_seconds")
if isinstance(gts, (int, float)) and gts > 0:
    from app.core.calendar import Calendar
    return Calendar.format_time(int(gts))
# ... далее прежний fallback на environment.time_of_day
```

И в `game_loop.py` при создании сцены переноса копировать и строку времени:

```python
_target_scene["environment"]["time_of_day"] = _active_scene.get(
    "environment", {}
).get("time_of_day", Calendar.format_time(_active_scene.get("game_time_seconds", 43200))
)
```

**Проверка:** в `probes/check_time_and_borko.py` после перехода НПС в city_gate время в обеих сценах должно совпадать.

### FIX-8. Пинг-понг proactive-перемещений (BUG-8)

**Симптом:** НПС каждые 1-2 тика срывается с маршрута: `RELOCATE npc=X → zone=... reason=proactive_offer_job/ spread_rumor/ seek_ally/ change_role` с дистанциями 1-4 м и длительностью 1-3 тика. Из-за этого кросс-локационные релокации (Орм к палатке, Горан к палатке) никогда не завершаются, а потребности не насыщаются.

**Корневая причина:** `backend/app/services/npc/npc_tick_pipeline.py:1323-1367` — если социальный интент не зарезолвил реактивное движение, `_resolve_proactive_target()` выбирает произвольный узел и создаёт `MacroMovementGoal(reason=f"proactive_{intent}")` **без приоритета и без учёта уже идущего traversal**. Арбитраж (`movement_engine.py:152-176`, S139.3) пропускает реактивные интенты поверх schedule.

**Исправление:** перед генерацией proactive-цели проверить активную релокацию НПС и её причину:

```python
# npc_tick_pipeline.py, перед _resolve_proactive_target(...)
_active_trav = (state.scene_state.get("active_traversals") or {}).get(npc_id)
if isinstance(_active_trav, dict) and _active_trav.get("status") in ("MOVING",):
    _trav_reason = str(_active_trav.get("reason", ""))
    # Релокация выживания/расписания не должна рваться социальными proactive-целями
    if any(p in _trav_reason for p in ("need_driven", "schedule:", "relocation")):
        _target_node = None   # пропускаем proactive-перемещение на этом тике
```

(Точное имя поля причины сверить по `traversal_execution_system.py` / записи `active_traversals`.)

Альтернатива на уровне арбитража: в `_spatial_intent_gate`/S139.3 присваивать proactive-целям пониженный приоритет (ниже schedule-relocation) — тогда они будут отбиваться без правки пайплайна.

**Проверка:** `probes/track_npc.py` — последовательность `INTENT_SCHEDULE target=tent_1 reason=need_driven...` должна завершиться прибытием в палатку, без врезанных `proactive_*` RELOCATE между тиками пути.

### FIX-9 (дизайн-долг). Расстановка НПС на старте по расписанию

**Симптом:** все 6 НПС всегда стартуют в таверне (editor-JSON `npcs`), даже если по расписанию должны быть в city_gate/market_square. Это создаёт «исход» при любом стартовом времени, отличном от вечернего.

**Рекомендация:** после `ensure_scene_initialized` для новой игры нормализовать позиции: для каждого НПС взять `_get_current_activity(schedule, start_time)` → `activity_map[activity]` → если локация активности ≠ локации спавна, переместить НПС в его сцену/узел активности (и не создавать запись в таверне). Место: `scene_init.py` (после `_materialize_npc_inventory`, строка ~237) или отдельный `initial_placement_normalizer`. Пока FIX-9 не сделан, стартовое время из FIX-1 должно быть согласовано с расписаниями (для текущих конфигов — 18:00-20:00).

---

## 5. Приложение A. Расписания НПС (config/npc/individuals/*.json)

| НПС | 06-08 | 08-12 | 12-14 | 14-18 | 18-20 | 20-22 | 22-06 |
|---|---|---|---|---|---|---|---|
| Торнин | working (за стойкой) | working | **eating** | working | working | working | sleeping (кухня, кровать 2) |
| Люся | working (кухня) | working | working | working | working | working → 21:00 | sleeping (кухня, кровать 1) |
| Борко | sleeping (**city_gate**, guard_bed) | **guarding_gate (city_gate)** | guarding_gate | guarding_gate | guarding_gate | drinking (бар) | sleeping (city_gate) |
| Орм | **working (market_square)** | working | eating (зал) | **working (market_square)** | drinking (бар) | drinking (бар) | sleeping (**city_gate**, tent_1) |
| Тень | **sleeping (city_gate, tent_3)** | sleeping | sleeping | sleeping | observing (тёмный угол) | observing | observing |
| Горан | sleeping (**city_gate**, tent_2) | working (правый стол) | eating (зал) | working | drinking (бар) | drinking | sleeping (city_gate) |

Жирным выделены слоты **вне таверны**. Одиночный момент, когда в таверне одновременно все шестеро — примерно 20:00-22:00 (питьё у Орма/Горана, Борко после поста, Тень в углу, Торнин и Люся на работе).

## 6. Приложение B. Ключевые файлы

| Файл | Роль в цепочке |
|---|---|
| `backend/app/services/game_loop/scene_init.py` | стартовое время (FIX-1), инициализация сцены |
| `backend/app/services/npc/life_engine.py` | расписания, потребности, need-driven, exploration (FIX-2, FIX-3) |
| `backend/app/services/npc/npc_tick_pipeline.py` | proactive-перемещения (FIX-8) |
| `backend/app/services/game_loop/game_loop.py` | инжект аватара (FIX-3), ленивое создание сцен переноса (FIX-7) |
| `backend/app/services/spatial/movement_engine.py` | релокации, BOUNDARY_DWELL, арбитраж S139.3 |
| `backend/app/services/tick_orchestrator.py` | продвижение времени, S186-переносы |
| `backend/app/models/contracts.py` | `BodyCapabilities.movement_speed` (FIX-4) |
| `backend/app/services/game_loop/service_factories.py` | экономические профили, stock_for_sale (FIX-5) |
| `backend/app/core/constants.py` | `GOODS_PRICES`, `GAME_TICK_INTERVAL_SECONDS=10`, `BOUNDARY_DWELL_TICKS=2` |
| `config/npc/individuals/*.json`, `config/npc/archetypes/*.json` | расписания, activity_map, carried_objects |
| `frontend/map_editor/campaigns/Open_road/locations/*.json` | графы локаций (tavern: 16 узлов, adjacency east→city_gate, south→market_square), стартовая расстановка |
| `frontend/game_screen.py`, `frontend/constants.py` | интервалы idle-тика 500/1500/3000 мс, lerp-рендер |
| `docs/audits/ADR-159 [FIX] Shelter Urge Saturation.md` | история предыдущего фикса насыщения shelter_urge (город без BED-узлов) |
| `scripts/s363_roadmap_mutations.py` (S362) | статус ROLLOUT-PENDING флагов WORK/DESIRES/ACTIVITY_LIFECYCLE |

## 7. Приложение C. Как проверять исправления

Все скрипты лежат в `probes/` рядом с этим файлом. Запуск:

```bash
cd backend
python /path/to/probes/repro_startup.py          # общая картина старта (40 тиков)
python /path/to/probes/track_npc.py              # траектория каждого НПС по тикам
python /path/to/probes/check_time_and_borko.py   # стартовое время + судьба Борко
python /path/to/probes/dump_needs.py             # матрица потребностей (детектор BUG-2)
python /path/to/probes/validate_evening_start.py # контроль старта 19:00
python /path/to/probes/check_bar_resources.py    # сток бара и покупка эля (FIX-5)
```

**Критерии приёмки (после всех фиксов):**
1. Новая игра стартует в согласованное время (по умолчанию — вечер), в таверне минимум 5 НПС.
2. За 60 тиков ни один НПС, чьё расписание в таверне, не покидает локацию.
3. `dump_needs.py`: ни одна потребность не превышает 0.5 в первый игровой час.
4. У Торнина с 14:00 (или с 19:00 при вечернем старте) стабильно `behind_bar`, ярлык `innkeeping`.
5. `player` не встречается в логах `Need-driven`/`EXPLORATION`, его позиция меняется только от ввода.
6. `create_order(..., "ale")` возвращает ордер; после settle у покупателя эль, у Торнина деньги.
7. Ни в одном тике ни один НПС не присутствует в двух сценах одновременно (`loc=None` отсутствует).
