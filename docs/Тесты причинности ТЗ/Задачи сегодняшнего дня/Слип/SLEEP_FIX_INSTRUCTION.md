# Инструкция: сон NPC на кроватях и в палатках

**Проект:** Enigma-V 0.5.4.7.2
**Режим:** пошаговое исправление, один шаг = одно изменение системы
**Статусы доказательности:** VERIFIED (проверено запуском или чтением кода), PARTIALLY VERIFIED, PROPOSED (предложение)

---

## 0. Что должно происходить (целевое поведение)

1. Вечером NPC идёт к узлу со спальным местом: `kitchen_bed_1`, `kitchen_bed_2` (таверна), `guard_bed` (караульная), `tent_1`…`tent_9` (городские ворота).
2. По прибытии начинается сон: модель NPC исчезает.
3. Над кроватью или палаткой игрок видит подпись с именем спящего.
4. После пробуждения модель возвращается, подпись пропадает.

Подпись строится по тем же правилам узнавания, что и имя над головой NPC. Если игрок не знает NPC, подпись будет «Незнакомец», а не настоящее имя (см. раздел 6, решение 1).

---

## 1. Диагноз

### Причина 1. Модель никогда не скрывается (VERIFIED)

`backend/app/services/npc/life_engine.py`, строки 2164–2205. Видимость считается так:

```python
resolve_affordance(affordance_type="sleep", ..., owner=npc_id)
```

Метод `SpatialService.resolve_affordance` при `owner` оставляет только объекты с тегом `owner:<npc_id>`. У всех 12 спальных объектов `tags=[]`. Результат запуска на реальных картах:

| Карта | NPC | `owner=npc_id` | `owner=None` |
|---|---|---|---|
| tavern | tornin | `None` | `tavern:kitchen_bed_2` |
| tavern | maid_lusya | `None` | `tavern:kitchen_bed_1` |
| city_gate | blacksmith_orm | `None` | `city_gate:tent_1` |
| city_gate | borko | `None` | `city_gate:guard_bed` |

Итог: `_on_bed` всегда `False`, значение `visible` всегда `True`. Торнин приходит на `kitchen_bed_2`, сон начинается, но модель остаётся стоять.

### Причина 2. Наивная починка скрыла бы NPC в момент выхода к кровати (VERIFIED по коду)

`_on_bed` сравнивает кровать с целевой позицией `new_position`, а не с текущей. Блок выполняется при смене расписания, то есть когда NPC только выходит. Если убрать `owner`, NPC исчезнет прямо на ходу. Поэтому скрытие нужно перенести в момент настоящего начала сна (Фаза 0.6).

### Причина 3. Пробуждение не возвращает видимость (VERIFIED)

`SleepLifecycleService` нигде не пишет `visible`. Единственный код, который это делал при пробуждении, `LifeEngine._arousal_gate`, нигде не вызывается. Если включить скрытие без правки пробуждения, NPC останутся невидимыми навсегда.

### Причина 4. Нет данных и отрисовки подписи над кроватью (VERIFIED)

- `world_snapshot_builder._extract_npc_positions` (строки 276–277) целиком выбрасывает скрытых NPC.
- В `WorldSnapshotDTO` нет поля о занятости кроватей.
- `scene_renderer._draw_obstacles` не рисует никаких подписей.

### Причина 5. Привязка «объект → узел» через ближайший узел неоднозначна (VERIFIED запуском)

Объект `obj_57` («Палатка №2») ближе к узлу `guard_post` (1.12 м), чем к `tent_2` (1.15 м). Если искать ближайший узел любой роли, подпись для Гората попадёт не туда. Если искать ближайший узел с ролью `bed` с учётом один-к-одному, привязка верна для всех 12 мест:

```
tavern:    obj_36→kitchen_bed_1, obj_37→kitchen_bed_2
city_gate: obj_56→tent_1, obj_57→tent_2, obj_58→tent_3, obj_59→tent_4, obj_60→tent_5,
           obj_61→tent_6, obj_62→tent_7, obj_63→tent_8, obj_64→tent_9, obj_69→guard_bed
```

Все 12 объектов попадают в `spatial_obstacles` (у них `passability.walk=False`), поэтому фронтенд их получает.

### Причина 6. Утреннего пробуждения по расписанию, скорее всего, нет (PARTIALLY VERIFIED)

После начала сна `LifeEngine._apply_schedule` выходит рано (строки ~2030–2031, условие `sleep_onset_tick is not None`). Будит только `arousal > sleep_resistance`. Время суток в `SleepLifecycleService` не участвует. **Пока это не решено, шаг 8 (скрытие) нельзя включать в рабочую игру.** См. шаг 9.

---

## 2. Целевая цепочка данных

```
Расписание (22:00) → LifeEngine: MovementIntent к узлу BED
   → NPC идёт, модель видна
   → прибытие на узел, Фаза 0.6: eligibility (bed_ok ∧ settled)
   → SleepLifecycleService: sleep_onset_tick (ФАКТ)
        + activity="sleeping" + visible=False     ← единственный писатель скрытия
   → WorldSnapshotBuilder:
        NPC с visible=False исчезает из npc_positions (как сейчас)
        bed_occupancy[object_id] = display_name   ← новая проекция
   → Frontend: подпись над объектом кровати
   → пробуждение: visible=True, подпись исчезает
```

Принципы:
- **SSOT** остаётся физиологический факт `sleep_onset_tick`. Подпись это проекция, отдельного хранилища «кто на какой кровати» нет.
- Привязка «объект → узел» вычисляется один раз при компиляции карты в одной функции.
- Имя в подписи считается тем же кодом, что и имя NPC (без дубля).

---

## 3. Порядок шагов

Шаги 1–6 готовят данные и отрисовку, на игру они не влияют: пока никто не скрыт, подписей нет. **Переключатель поведения это шаг 8.**

| # | Модуль | Суть |
|---|---|---|
| 1 | `graph_compiler.py` | функция привязки «объект → узел BED» |
| 2 | `graph_compiler.py` | `bed_node` в `spatial_obstacles` |
| 3 | `domain/snapshot.py` | поле `bed_occupancy` в `WorldSnapshotDTO` |
| 4 | `world_snapshot_builder.py` | общий резолв имени + расчёт занятости |
| 5 | `frontend/game_screen.py` | чтение `bed_occupancy` из снапшота |
| — | контрольная точка | архитектурный контроль |
| 6 | `frontend/scene_renderer.py` | подпись над кроватью/палаткой |
| 7 | `life_engine.py` | убрать расчёт `visible` по `owner` |
| 8 | `sleep_lifecycle_service.py` | скрытие при засыпании, возврат при пробуждении |
| 9 | (требует решения) | утреннее пробуждение по расписанию |

---

## Шаг 1. Функция привязки «объект кровати → узел BED»

**Файл:** `backend/app/services/spatial/graph_compiler.py`
**Контекст:** работаем только с компилятором графа.
**Анализ влияния:** чистая функция, новый код ничего не вызывает, существующее поведение не меняется.

### 1.1. Импорт

ЗАМЕНИ (строки 17–18):

```python
import json
import logging
```

НА:

```python
import json
import logging
import math
```

### 1.2. Новая функция

Вставить **после** `_extract_affordance_objects` и **до** `_build_spatial_data` (перед строкой 590):

```python
# Роль узла-спальни в editor JSON (SSOT: поле role в locations/*.json).
_SLEEP_NODE_ROLE: str = "bed"
# Аффорданс спального объекта (выставляется в _extract_affordance_objects).
_SLEEP_AFFORDANCE: str = "sleep"


def bind_sleep_objects_to_nodes(editor_data: Dict[str, Any]) -> Dict[str, str]:
    """Привязывает объекты-кровати/палатки к узлам BED один-к-одному.

    Вход:  editor_data — editor JSON локации (ключи "nodes", "objects").
    Выход: {object_id: editor_node_id}, например {"obj_57": "tent_2"}.
    Ограничения: учитываются только узлы с ролью BED; узел или объект
    участвует в привязке не более одного раза.

    Почему не «ближайший узел любой роли»: «Палатка №2» (obj_57) ближе к
    guard_post, чем к tent_2 — подпись спящего Гората оказалась бы на
    чужом объекте. Жадное сопоставление по возрастанию расстояния среди
    BED-узлов даёт однозначную пару для каждого места.
    """
    objects: List[Dict[str, Any]] = [
        o
        for o in _extract_affordance_objects(editor_data)
        if _SLEEP_AFFORDANCE in o["affordances"] and not o.get("destroyed", False)
    ]
    nodes: Dict[str, Dict[str, Any]] = {
        node_id: node
        for node_id, node in (editor_data.get("nodes") or {}).items()
        if node.get("role") == _SLEEP_NODE_ROLE
    }
    # Все пары (расстояние, объект, узел), ближайшие — первыми.
    pairs = sorted(
        (math.hypot(n["x"] - o["x"], n["y"] - o["y"]), o["object_id"], node_id)
        for o in objects
        for node_id, n in nodes.items()
    )
    bound_objects: Set[str] = set()
    bound_nodes: Set[str] = set()
    result: Dict[str, str] = {}
    for _distance, object_id, node_id in pairs:
        if object_id in bound_objects or node_id in bound_nodes:
            continue
        result[object_id] = node_id
        bound_objects.add(object_id)
        bound_nodes.add(node_id)

    # Громкая диагностика: потерянная пара означает, что спящий не получит подпись.
    for o in objects:
        if o["object_id"] not in bound_objects:
            logger.warning("[SLEEP_BIND] объект %s не получил BED-узел", o["object_id"])
    for node_id in nodes:
        if node_id not in bound_nodes:
            logger.warning("[SLEEP_BIND] BED-узел %s не получил объект кровати", node_id)
    return result
```

**ИЗМЕНЕНИЕ:** добавлена функция и две константы.
**Причина:** единственный источник привязки для подписей.
**Влияние:** нулевое до шага 2.

**Проверка (VERIFIED запуском на Open_road):** функция вернула `{'obj_37': 'kitchen_bed_2', 'obj_36': 'kitchen_bed_1'}` для таверны и 10 корректных пар для city_gate (список в разделе 1, причина 5).

---

## Шаг 2. Поле `bed_node` в `spatial_obstacles`

**Файл:** `backend/app/services/spatial/graph_compiler.py`, функция `_build_spatial_data` (строки 667–693)
**Анализ влияния:** в словарь obstacle добавляется необязательный ключ `bed_node` (только для спальных объектов). Потребители, читающие `id`, `x`, `y`, `w`, `h`, не затронуты. Фронтенд собирает свои obstacles через `geometry_builder.build_geometry` и этого ключа не увидит, ему он не нужен.

БЫЛО (строки 667–693):

```python
    # Препятствия с passability и blocks_los
    for obj in editor_data.get("objects", []):
        ...
        if pos and size:
            ...
            _w = max(0.0, size.get("w", 0) - 0.2)
            _h = max(0.0, size.get("h", 0) - 0.2)
            spatial_obstacles.append(
                {
                    "x": pos["x"] - _w / 2,
                    "y": pos["y"] - _h / 2,
                    "w": _w,
                    "h": _h,
                    "id": obj.get("id", ""),
                    "type": obj.get("type", "decoration"),
                    "blocks_los": obj.get("cover", 0) >= 0.8,
                    "passability": obj.get("passability", {}),
                }
            )
```

СТАЛО:

```python
    # Привязка спальных объектов к BED-узлам: нужна подписи спящего над кроватью.
    _bed_bindings: Dict[str, str] = bind_sleep_objects_to_nodes(editor_data)

    # Препятствия с passability и blocks_los
    for obj in editor_data.get("objects", []):
        ...
        if pos and size:
            ...
            _w = max(0.0, size.get("w", 0) - 0.2)
            _h = max(0.0, size.get("h", 0) - 0.2)
            _obstacle: Dict[str, Any] = {
                "x": pos["x"] - _w / 2,
                "y": pos["y"] - _h / 2,
                "w": _w,
                "h": _h,
                "id": obj.get("id", ""),
                "type": obj.get("type", "decoration"),
                "blocks_los": obj.get("cover", 0) >= 0.8,
                "passability": obj.get("passability", {}),
            }
            # Ключ добавляется только для спальных мест, остальные obstacles не меняются.
            _bed_node = _bed_bindings.get(obj.get("id", ""))
            if _bed_node:
                _obstacle["bed_node"] = _bed_node
            spatial_obstacles.append(_obstacle)
```

Строки с `...` оставь как есть: меняется только блок формирования словаря и добавление в список.

**Причина:** подписи нужна связь «спящий на узле → объект кровати», и она должна быть в данных сцены, а не вычисляться на лету.
**Риск:** `scene_state_manager._build_spatial_data` (стр. 770–774) делегирует в эту же функцию, дубля нет.

---

## Шаг 3. Поле `bed_occupancy` в `WorldSnapshotDTO`

**Файл:** `backend/app/domain/snapshot.py`, класс `WorldSnapshotDTO`
**Анализ влияния:** поле с дефолтом, существующие конструкторы не ломаются. Через `asdict` (builder) поле поедет во фронтенд автоматически.

ДОБАВЬ после строки 230 (`ambient_phenomenology`):

```python
    # Занятость спальных мест: {object_id кровати/палатки: отображаемое имя спящего}.
    # Имя уже прошло фильтр узнавания (может быть «Незнакомец»): настоящие
    # имена через границу backend → frontend не пересекают.
    bed_occupancy: Dict[str, str] = field(default_factory=dict)
```

---

## Шаг 4. Расчёт занятости в `WorldSnapshotBuilder`

**Файл:** `backend/app/services/integration/world_snapshot_builder.py`
**Анализ влияния:** вынос резолва имени в метод не меняет результат для видимых NPC; новый метод читает только `scene_state`.

### 4.1. Импорт

Добавь к импортам модуля:

```python
from app.services.npc.sleep_states import is_sleeping
```

### 4.2. Общий метод резолва имени (убираем дубль логики)

БЫЛО (строки 286–305, внутри цикла `_extract_npc_positions`):

```python
            # ADR-O-319: RecognitionMemory projection.
            # Читаем confidence из scene_state (персистится в SQLite).
            _recog_map = scene_state.get("player_recognition", {})
            _recog_data = _recog_map.get(npc_id, {})
            _confidence = float(_recog_data.get("confidence", 0.0))
            _real_name = data.get("name", npc_id)

            _display_name = "Незнакомец"
            # M17: status — семантический источник, пороги confidence —
            # легаси-fallback. tentative = предположение (обращение краем уха).
            _recog_status = _recog_data.get("status", "")
            logger.debug(f"[SNAPSHOT_RECOG] npc={npc_id} confidence={_confidence} status={_recog_status}")
            if _recog_status == "confirmed" or _confidence >= 0.9:
                # ADR-O-409 (шаг 6): ...
                _display_name = scene_state.get("name_gate", {}).get(npc_id, _real_name)
            elif _recog_status == "tentative" or _confidence >= 0.6:
                _display_name = f"{_real_name} (?)"
```

СТАЛО (в цикле остаётся одна строка):

```python
            _real_name, _display_name, _confidence = self._resolve_display_name(npc_id, data, scene_state)
```

И новый метод в классе `WorldSnapshotBuilder` (например, сразу после `_extract_npc_positions`):

```python
    def _resolve_display_name(
        self,
        npc_id: str,
        data: Dict[str, Any],
        scene_state: Dict,
    ) -> Tuple[str, str, float]:
        """Имя NPC для игрока по уровню узнавания.

        Вход: npc_id, запись npc_positions, scene_state.
        Выход: (настоящее имя, отображаемое имя, confidence).
        Один метод для NPC в сцене и для подписи над кроватью: правила
        узнавания не должны расходиться между двумя местами.
        """
        # ADR-O-319: RecognitionMemory projection (дословно из прежнего кода).
        _recog_data = scene_state.get("player_recognition", {}).get(npc_id, {})
        _confidence = float(_recog_data.get("confidence", 0.0))
        _real_name = data.get("name", npc_id)
        _display_name = "Незнакомец"
        _recog_status = _recog_data.get("status", "")
        logger.debug(f"[SNAPSHOT_RECOG] npc={npc_id} confidence={_confidence} status={_recog_status}")
        if _recog_status == "confirmed" or _confidence >= 0.9:
            _display_name = scene_state.get("name_gate", {}).get(npc_id, _real_name)
        elif _recog_status == "tentative" or _confidence >= 0.6:
            _display_name = f"{_real_name} (?)"
        return _real_name, _display_name, _confidence
```

В исходном коде порогов 0.9 и 0.6 стоят литералы. При переносе оставь их как есть, чтобы не менять поведение, а в `TODO` пометь вынос в константы (отдельный шаг, не смешивать с этим).

### 4.3. Метод занятости

```python
    def _extract_bed_occupancy(self, scene_state: Dict) -> Dict[str, str]:
        """Занятость спальных мест: {object_id: отображаемое имя спящего}.

        Источник — проекция факта сна: NPC скрыт (visible=False), его
        activity — «sleeping», а его узел привязан к объекту кровати
        (obstacle.bed_node). Отдельного хранилища занятости нет.
        """
        node_to_object: Dict[str, str] = {
            obs["bed_node"]: obs["id"]
            for obs in scene_state.get("spatial_obstacles", [])
            if obs.get("bed_node") and obs.get("id")
        }
        if not node_to_object:
            return {}

        current_location = scene_state.get("location_id", "")
        result: Dict[str, str] = {}
        for npc_id, data in scene_state.get("npc_positions", {}).items():
            if npc_id == "player" or data.get("visible", True):
                continue
            if not is_sleeping(str(data.get("activity", ""))):
                continue
            npc_loc = data.get("location_id") or data.get("location", "")
            if npc_loc and current_location and npc_loc != current_location:
                continue
            # Позиция приходит и голой, и с префиксом локации: берём хвост.
            node_tail = str(data.get("position", "")).split(":")[-1]
            object_id = node_to_object.get(node_tail)
            if object_id is None:
                continue
            _, display_name, _ = self._resolve_display_name(npc_id, data, scene_state)
            result[object_id] = display_name
        return result
```

### 4.4. Передача в DTO

В `build(...)` рядом с `npc_positions = self._extract_npc_positions(scene_state)` (строка 67) добавь:

```python
        bed_occupancy = self._extract_bed_occupancy(scene_state)
```

и в конструктор `WorldSnapshotDTO(` (строка 128, после `npc_positions=npc_positions,`) добавь:

```python
            bed_occupancy=bed_occupancy,
```

**Примечание:** в билдере есть второй конструктор `WorldSnapshotDTO(` на строке 438 (пустой снимок с `npc_positions={}`). Дефолт поля покрывает его, править не нужно.

**Статус:** логика `_extract_bed_occupancy` ПРЕДЛОЖЕНА по прочитанному коду, отдельно на живом `scene_state` не запускалась. Тест для неё см. в разделе 5.

---

## Шаг 5. Фронтенд получает `bed_occupancy`

**Файл:** `frontend/game_screen.py`
**Анализ влияния:** одна строка записи в `scene_state` на каждом месте, где уже копируются поля снапшота.

Поле нужно копировать в двух каноничных местах рядом с `avatar_state`.

ЗАМЕНИ (строки 1467–1468, idle-тик):

```python
                if "avatar_state" in _ws:
                    scene_state["avatar_state"] = _ws["avatar_state"]
```

НА:

```python
                if "avatar_state" in _ws:
                    scene_state["avatar_state"] = _ws["avatar_state"]

                # Занятость кроватей: каждый снапшот несёт полную карту, поэтому
                # перезаписываем целиком (иначе подпись пережила бы пробуждение).
                scene_state["bed_occupancy"] = dict(_ws.get("bed_occupancy") or {})
```

То же самое сделай в блоке action-тика рядом со строкой 1800:

```python
                            scene_state["avatar_state"] = _action_ws["avatar_state"]
```

добавив ниже (с тем же отступом):

```python
                            scene_state["bed_occupancy"] = dict(_action_ws.get("bed_occupancy") or {})
```

**Не трогай** строки 1841 и 1998 (там `avatar_state` берётся из других источников, не из `world_snapshot`). Если подпись в игре пропадает после действия игрока, проверь именно эти пути.

**Передача в рендерер** (вызов `self.renderer.render(` около строки 2120), добавь аргумент:

```python
                bed_occupancy=scene_state.get("bed_occupancy"),
```

---

## Контрольная точка (после 5 шагов)

| Проверка | Результат |
|---|---|
| Связность модулей | `world_snapshot_builder` (integration) импортирует `npc.sleep_states`. Это модуль констант и предикат `is_sleeping`, зависимости от сервисов NPC нет. Допустимо |
| Дубли логики | Резолв имени вынесен в один метод. Привязка «объект → узел» одна. Существующий дубль `graph_compiler._build_spatial_data` и `geometry_builder.build_geometry` не трогаем (вне задачи), но зафиксирован |
| Утечка ответственности | Занятость кроватей не хранится: это проекция от `visible=False ∧ sleeping ∧ bed_node`. Фронтенд получает только отображаемое имя, `npc_id` через границу не пересекает |
| Идентификаторы | Ключ `bed_occupancy` это `object_id` (`obj_NN`). Он должен быть уникален в пределах кампании. В Open_road уникален (`obj_36`, `obj_37`, `obj_56…64`, `obj_69`), при добавлении локаций проверяй коллизии |

Проблем, требующих остановки, не обнаружено.

---

## Шаг 6. Подпись над кроватью/палаткой

**Файл:** `frontend/scene_renderer.py`
**Анализ влияния:** новый необязательный параметр `bed_occupancy` с дефолтом `None`; все существующие вызовы продолжают работать.

### 6.1. Сигнатура `render` (строки 90–106)

ДОБАВЬ последним параметром (после `floor_rects`):

```python
        bed_occupancy: Optional[Dict[str, str]] = None,  # {object_id кровати: имя спящего}
```

### 6.2. Вызов отрисовки

ЗАМЕНИ (строка 148):

```python
        self._draw_obstacles(obstacles, cam_x, cam_y)
```

НА:

```python
        self._draw_obstacles(obstacles, cam_x, cam_y, bed_occupancy or {})
```

### 6.3. Сигнатура `_draw_obstacles` (строки 296–301)

ЗАМЕНИ:

```python
    def _draw_obstacles(
        self,
        obstacles: List[dict],
        cam_x: float,
        cam_y: float,
    ) -> None:
```

НА:

```python
    def _draw_obstacles(
        self,
        obstacles: List[dict],
        cam_x: float,
        cam_y: float,
        bed_occupancy: Dict[str, str],
    ) -> None:
```

### 6.4. Рисование подписи

В конце тела цикла `for obj in obstacles:` (после блока `if sprite ... else: ... pygame.draw.rect(...)`, перед `def _draw_npcs`, строка ~355) добавь с отступом тела цикла:

```python
            # Подпись спящего: объект занят, игрок видит имя над кроватью/палаткой.
            # Стиль имени тот же, что у NPC (name_style из верстака), чтобы
            # подпись читалась как «имя персонажа», а не как служебная метка.
            _sleeper = bed_occupancy.get(obj.get("id", ""))
            if _sleeper:
                _ns = getattr(self, "name_style", None)
                _color = _ns.token("text_muted") if _ns is not None else COLOR_TEXT_DIM
                _label = self.font_small.render(_sleeper, True, _color)
                # Над верхним краем объекта, по центру (sx, sy — левый верх).
                self.screen.blit(_label, (sx + sw // 2 - _label.get_width() // 2, sy - _label.get_height() - 2))
```

Переменные `sx`, `sy`, `sw` определены выше в этом же цикле (строки 311–312).

**Риск:** палатки (~2×2 м) стоят близко друг к другу. Если подписи наезжают, сдвинь подпись внутрь объекта (`sy + sh // 2`). Это визуальная правка одной строки.

---

## Шаг 7. Убрать расчёт `visible` по `owner` из расписания

**Файл:** `backend/app/services/npc/life_engine.py`, строки 2164–2205
**Анализ влияния:** расписание перестаёт управлять скрытием NPC. Скрытие переходит в Фазу 0.6 (шаг 8). Для не-сонных активностей прежнее поведение `visible=True` сохраняется. После блока переменные `going_to_sleep`, `_bed_ref`, `_on_bed`, `_norm_node` не используются (проверено поиском: следующее вхождение `going_to_sleep` на строке 2271 это строковое значение, а не переменная).

БЫЛО (строки 2164–2205):

```python
        # VISIBILITY CONTRACT (мандат, k0t8yr): visible=False
        # ⇔ is_sleeping(activity) И целевой узел — BED. ...
        going_to_sleep = is_sleeping(new_activity)
        # Н-4 (вердикт Мастера): ...
        _bed_ref = (
            self._spatial_service.resolve_affordance(  # noqa: ENIGMA001
                affordance_type="sleep",
                origin_xy=(...),
                origin_zone=npc.get("location_id"),
                owner=npc_id,
            )
            if (going_to_sleep and self._spatial_service is not None)
            else None
        )

        def _norm_node(s: str) -> str:
            return s.split(":")[-1] if s else s

        _on_bed = bool(
            going_to_sleep and new_position and _bed_ref and _norm_node(_bed_ref.node_id) == _norm_node(new_position)
        )
        changes.append(
            SceneChange(
                type=ChangeType.NPC_POSITION,
                target=npc_id,
                field="visible",
                value=not (going_to_sleep and _on_bed),
                cause="life_engine_schedule",
                tick=tick,
            )
        )
```

СТАЛО:

```python
        # VISIBILITY CONTRACT (обновлён): расписание НЕ скрывает модель NPC.
        # Скрытие — только ФАКТ сна (Фаза 0.6, SleepLifecycleService:
        # onset → visible=False, wake → visible=True).
        # Почему не здесь: этот блок срабатывает в момент ВЫХОДА к кровати,
        # а не прибытия, и раньше полагался на resolve_affordance(owner=...) —
        # тег owner отсутствует у всех кроватей, поэтому NPC не скрывался вовсе.
        # Для активностей, не относящихся ко сну, видимость восстанавливается
        # сразу (прежнее поведение без изменений).
        if not is_sleeping(new_activity):
            changes.append(
                SceneChange(
                    type=ChangeType.NPC_POSITION,
                    target=npc_id,
                    field="visible",
                    value=True,
                    cause="life_engine_schedule",
                    tick=tick,
                )
            )
```

**Причина:** устраняет причины 1 и 2.
**Влияние:** до шага 8 NPC перестают скрываться совсем (как и сейчас фактически), после шага 8 скрытие работает по факту сна.
**Тесты:** прогнать `backend/tests/test_activity_visibility.py` и `backend/tests/sandbox/live_visibility_monitor.py`, `same_loc_disappearance_forensic.py` (они проверяют старый контракт «скрытие при выходе», при необходимости обнови ожидания).

---

## Шаг 8. Скрытие и возврат модели в `SleepLifecycleService` (переключатель)

**Файл:** `backend/app/services/npc/sleep_lifecycle_service.py`
**Анализ влияния:** `visible` пишется только здесь и только по факту сна. Изменения идут в штатный канал `SceneChange`, который уже применяется вызывающим кодом (`tick_orchestrator`, Фаза 0.6, `_apply_with_shadow_observation`). Новых зависимостей нет (`SceneChange`, `ChangeType` уже импортированы).

> **Не включай этот шаг в рабочую игру без шага 9.** Иначе спящие NPC останутся невидимыми, пока их не разбудит стимул.

### 8.1. Вспомогательный метод (единое место создания изменения)

Добавь в класс `SleepLifecycleService`:

```python
    @staticmethod
    def _visibility_change(npc_id: str, tick: int, visible: bool, cause: str) -> SceneChange:
        """SceneChange видимости модели NPC.

        Единая точка создания: onset и все ветки пробуждения пишут видимость
        одинаково, чтобы скрытие и возврат не разъезжались.
        """
        return SceneChange(
            type=ChangeType.NPC_POSITION,
            target=npc_id,
            field="visible",
            value=visible,
            cause=cause,
            tick=tick,
        )
```

### 8.2. Засыпание

БЫЛО (строки 84–93):

```python
                _label_changes = [
                    SceneChange(
                        type=ChangeType.NPC_POSITION,
                        target=npc.get("id", "unknown"),
                        field="activity",
                        value="sleeping",
                        cause="sleep_onset_projection",
                        tick=tick,
                    )
                ]
```

СТАЛО:

```python
                _label_changes = [
                    SceneChange(
                        type=ChangeType.NPC_POSITION,
                        target=npc.get("id", "unknown"),
                        field="activity",
                        value="sleeping",
                        cause="sleep_onset_projection",
                        tick=tick,
                    ),
                    # Спящий ложится на кровать: модель скрывается, подпись над
                    # кроватью строит WorldSnapshotBuilder из этого же факта.
                    self._visibility_change(npc.get("id", "unknown"), tick, False, "sleep_onset_projection"),
                ]
```

### 8.3. Пробуждение по порогу arousal

БЫЛО (строки 238–246):

```python
            return [
                SceneChange(
                    type=ChangeType.NPC_POSITION,
                    target=npc_id,
                    field="activity",
                    value="",
                    cause="sleep_lifecycle",
                )
            ]
```

СТАЛО:

```python
            return [
                SceneChange(
                    type=ChangeType.NPC_POSITION,
                    target=npc_id,
                    field="activity",
                    value="",
                    cause="sleep_lifecycle",
                ),
                # Проснувшийся NPC снова виден; без этого скрытие необратимо.
                self._visibility_change(npc_id, tick, True, "sleep_lifecycle"),
            ]
```

### 8.4. Отмена интента сна

БЫЛО (строки 117–121):

```python
        elif not is_sleeping(_current):
            self._wake_from_sleep(npc, tick)
            self._publish_sleep_event("sleep_end", npc, tick)
            self._update_coupling_profile(npc)
            return []
```

СТАЛО:

```python
        elif not is_sleeping(_current):
            self._wake_from_sleep(npc, tick)
            self._publish_sleep_event("sleep_end", npc, tick)
            self._update_coupling_profile(npc)
            # Интент сна снят (например, need-контур разбудил): возвращаем модель.
            return [self._visibility_change(npc.get("id", "unknown"), tick, True, "sleep_withdrawal")]
```

**Влияние:** ветка достижима только при наличии факта сна (`sleep_onset_tick is not None`), поэтому не затрагивает NPC, которые не спали.
**Статус:** изменения предложены по прочитанному коду, интеграционно не запускались. Обязательно прогнать тесты семейства sleep и `test_activity_visibility.py` (раздел 5).

---

## Шаг 9. Утреннее пробуждение (PROPOSED, требует вашего решения)

**Проблема (PARTIALLY VERIFIED):** в просмотренном коде нет механизма «проснуться, когда по расписанию уже не время сна». Расписание после начала сна заблокировано (`life_engine.py`, строки ~2030–2031), а `_check_wake_up` реагирует только на `arousal`.

**Как проверить, что это правда, до любых правок:** запусти игру, дай Торнину уснуть и промотай время за конец его сна (в расписании это «22:00–06:00 sleeping», уточни по `config/npc/individuals/tornin.json`). Если в логе нет `[SLEEP_LIFECYCLE] <npc>: WAKE` и `[SLEEP_ONSET]`-цикл не заканчивается, механизма нет.

**Набросок решения (минимально):**

1. В Фазе 0.6 (`tick_orchestrator`, около строки 1893) вычислять `scheduled_activity` тем же способом, что и `LifeEngine` (`_get_current_activity(schedule, current_time)`, время из `_parse_game_time(scene_state)`). Лучше вынести вычисление в публичный метод `LifeEngine`, чтобы не звать приватный.
2. Передать `scheduled_activity` в `SleepLifecycleService.process_sleep_lifecycle(...)` необязательным параметром.
3. В сервисе: если факт сна есть и `scheduled_activity` не является сном (и это не `going_to_sleep`), то выполнить штатное пробуждение (`_wake_from_sleep`, `sleep_end`, `visible=True`).

Это меняет **поведение NPC** (когда они просыпаются), поэтому по вашим правилам оно требует утверждения до реализации. Вопрос для решения: будить строго по расписанию или с индивидуальным разбросом (детерминированным, от `npc_id`, без скрытой энтропии).

---

## 4. Порядок включения

1. Шаги 1–6 можно применять сразу: игра выглядит как раньше.
2. Шаг 7 и шаг 9 (после утверждения) применять **вместе** с шагом 8.
3. Шаг 8 это единственный шаг, после которого игрок увидит новое поведение.

---

## 5. Проверка

### 5.1. Существующие тесты, которые прогнать

```
backend/tests/test_activity_visibility.py
backend/tests/test_affordance_resolver.py
backend/tests/test_affordance_facts.py
backend/tests/test_affordance_shadow.py
backend/tests/micro/ (файлы, связанные со сном)
```

### 5.2. Новый тест привязки (шаги 1–2)

path: `/project/backend/tests/test_sleep_bed_binding.py`

Назначение файла: фиксирует, что каждый спальный объект Open_road привязан к своему узлу BED один-к-одному, включая случай `obj_57 → tent_2`.

Зависимости: `app.services.spatial.graph_compiler.bind_sleep_objects_to_nodes`, JSON карт кампании.

Основные сущности: `test_open_road_bindings`.

```python
"""Привязка спальных объектов к узлам BED на картах Open_road."""

import json
from pathlib import Path
from typing import Dict

import pytest

from app.services.spatial.graph_compiler import bind_sleep_objects_to_nodes

# Корень проекта: backend/tests/ -> backend -> корень.
_LOCATIONS = Path(__file__).resolve().parents[2] / "frontend/map_editor/campaigns/Open_road/locations"

_EXPECTED: Dict[str, Dict[str, str]] = {
    "tavern": {"obj_36": "kitchen_bed_1", "obj_37": "kitchen_bed_2"},
    "city_gate": {
        "obj_56": "tent_1", "obj_57": "tent_2", "obj_58": "tent_3",
        "obj_59": "tent_4", "obj_60": "tent_5", "obj_61": "tent_6",
        "obj_62": "tent_7", "obj_63": "tent_8", "obj_64": "tent_9",
        "obj_69": "guard_bed",
    },
}


@pytest.mark.parametrize("location", sorted(_EXPECTED))
def test_open_road_bindings(location: str) -> None:
    # Проверяем на реальных данных: именно они ломали «ближайший узел любой роли».
    data = json.loads((_LOCATIONS / f"{location}.json").read_text(encoding="utf-8-sig"))
    assert bind_sleep_objects_to_nodes(data) == _EXPECTED[location]
```

### 5.3. Наброски тестов (не запускались, адаптируй под фикстуры проекта)

- `SleepLifecycleService`: при `eligibility.eligible=True` результат содержит `field="visible", value=False`; при пробуждении по порогу `arousal` содержит `visible=True`; при снятом интенте сна возвращается ровно один `visible=True`.
- `WorldSnapshotBuilder._extract_bed_occupancy`: `scene_state` с одним скрытым NPC (`visible=False`, `activity="sleeping"`, `position="tavern:kitchen_bed_2"`) и obstacle `{"id": "obj_37", "bed_node": "kitchen_bed_2"}` даёт `{"obj_37": <имя по правилам узнавания>}`; видимый NPC и NPC из другой локации в результат не попадают.

### 5.4. Ручной сценарий

1. Начать игру до вечернего расписания, смотреть на таверну.
2. Торнин идёт к `kitchen_bed_2`: модель видна на всём пути.
3. После прибытия модель исчезает, над кроватью появляется имя (или «Незнакомец»).
4. Подождать пробуждения: модель возвращается, подпись пропадает.
5. Повторить для палаток (Горат, Орм, Тень) и `guard_bed` (Борко) на городских воротах.

---

## 6. Решения, которые нужны от вас

1. **Имя в подписи.** Сейчас план: подпись использует те же правила узнавания, что и имя над головой NPC. Незнакомый спящий подписан «Незнакомец». Если нужно всегда показывать настоящее имя, это меняет эпистемический контракт, и делать это надо осознанно (одна замена в `_extract_bed_occupancy`).
2. **Утреннее пробуждение** (шаг 9): по расписанию строго или с детерминированным разбросом.
3. **Положение модели при засыпании.** Узлы стоят рядом с кроватью (0.9–1.6 м от центра объекта), поэтому модель исчезает у кровати, а не на ней. Если нужен визуальный «шаг на кровать» перед исчезновением, это отдельный шаг (короткий финальный участок траектории); в эту инструкцию он не входит.

---

## 7. Что не удалось проверить

- Живой прогон симуляции целиком (Фаза 0.6 вместе с `LifeEngine`) не выполнялся. Причины 1–5 подтверждены запуском отдельных функций на реальных картах и чтением кода.
- Пути `scene_state["avatar_state"]` на строках 1841 и 1998 `game_screen.py` не прослеживались до конца.
- Поведение NPC, живущих на других локациях, пока игрок в таверне (Орм, Горат, Тень, Борко спят в `city_gate`): `LifeEngine` использует `SpatialService` текущей сцены. Скрытие и подписи для них проверь отдельно, когда игрок находится на городских воротах.
