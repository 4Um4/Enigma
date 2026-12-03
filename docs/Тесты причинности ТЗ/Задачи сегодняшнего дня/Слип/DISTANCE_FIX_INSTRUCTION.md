# Инструкция: дистанция 999 между игроком и NPC

**Проект:** Enigma-V 0.5.4.7.2
**Режим:** пошаговое исправление, один шаг = одно изменение системы
**Статусы:** VERIFIED (проверено запуском или чтением кода), PROPOSED (предложение, не запускалось)

---

## 0. Что именно сломано

«999» в проекте это не расстояние, а **маркер «данных нет»**, записанный числом. Он размножен по ~25 местам, а причина («нет игрока», «нет координат NPC», «другая локация») теряется в момент возврата.

### Что я воспроизвёл и чего нет

- **Не воспроизвёл** вашу конкретную 999 в живой игре. Полный игровой цикл требует LLM, в этом окружении он не запускается. На свежей сцене `Open_road` (таверна) дистанции игрок→NPC считаются верно: 3.4 / 4.5 / 6.6 / 8.3 / 8.5 / 10.6 м (проверено запуском).
- Значит 999 появляется в ходе игры, когда у одной из сторон пропадают координаты. Шаг 3 ниже добавляет в лог **причину** (`[DIST_UNKNOWN] ... status=...`), и после следующего запуска мы увидим, какая именно.

### Подтверждённые дефекты (VERIFIED)

| № | Дефект | Где |
|---|---|---|
| 1 | Любая нехватка данных возвращает одно число 999.0 без причины | `spatial/spatial_runtime.py:87–101` (`euclidean_distance`) |
| 2 | `distance_to_target` **читается, но нигде не записывается**: в DM-пайплайне это всегда 999.0 | `action/dm_orchestrator.py:76`; ключ строится в `spatial/player_target_pipeline.py:134–222` без `distance_to_target` |
| 3 | Параметр `distance` в роутере DM принимается, но не используется | `action/dm_router.py:220` |
| 4 | `get_nearest_npc` возвращает NPC без координат как «ближайшего», если он единственный кандидат | `spatial/spatial_query_service.py:60–71` |
| 5 | `visibility()` при отсутствии координат подставляет (0, 0) и считает видимость от угла карты | `spatial/spatial_query_service.py:73–82` |
| 6 | 10+ независимых реализаций расчёта дистанции (дублирование логики) | см. раздел 4 |
| 7 | Магическое число 999.0 в ~25 местах | см. шаг 4 |

Воспроизведено на прототипе: для NPC без `local_position` результат 999.0; для `local_position={}` тоже 999.0; для NPC в другой локации (`city_gate` против `tavern`) функция выдаёт **ложную близость 5.0 м**, потому что `location_id` она не смотрит.

---

## 1. Принцип исправления

1. **Дистанция всегда приходит с причиной.** Результат это `DistanceResult(meters, status)`, а не число.
2. **Старые вызовы не ломаются.** `distance()` и `euclidean_distance()` по-прежнему возвращают число (999.0 при неизвестном), но теперь через общую константу и с записью причины в лог.
3. **Новый код пользуется `measure()`** и явно обрабатывает «неизвестно».
4. **Проверка локации включается не сразу.** В тестах проекта одна и та же таверна записана как `tavern` и `tavern_silver_wolf`. Если в боевых данных id локаций тоже бывают разными, строгая проверка превратит нормальные дистанции в «неизвестные». Сначала наблюдаем (шаг 7), потом включаем.

Проверено на копии проекта: после шагов 1–3 проходят все 100 тестов из шести релевантных файлов (`test_spatial_runtime_r4`, `test_tz4_spatial_authority`, `test_phase3_spatial_social`, `test_perception_filter`, `micro/test_idle_event_projection`, `micro/test_self_talk_sentinel`). Правила `lint_enigma_ast`, `lint_spatial_ssot`, `lint_position_mutation`, `lint_kernel_rng`, `lint_wall_clock`, `lint_domain_purity` новых нарушений не дали.

---

## Шаг 1. Новый модуль измерения дистанции

path: `/project/backend/app/services/spatial/distance_measure.py`

Назначение файла: единая чистая функция расчёта дистанции между двумя сущностями с явной причиной отсутствия результата.

Зависимости: только стандартная библиотека.

Основные сущности: `UNKNOWN_DISTANCE_M`, `DistanceStatus`, `DistanceResult`, `measure_distance`, `is_known_distance`.

```python
"""Измерение дистанции между сущностями с явной причиной отсутствия результата."""

from __future__ import annotations

import math
from dataclasses import dataclass
from enum import Enum
from typing import Any, Final, Mapping, Optional, Tuple

# Устаревший маркер «дистанция неизвестна» для вызывающих, которые ждут число.
# Единственное место в проекте, где это значение записано литералом.
UNKNOWN_DISTANCE_M: Final[float] = 999.0


class DistanceStatus(str, Enum):
    """Почему дистанция есть или отсутствует."""

    OK = "ok"
    MISSING_ENTITY = "missing_entity"  # сущности нет в npc_positions
    MISSING_POSITION = "missing_position"  # нет или некорректен local_position
    DIFFERENT_LOCATION = "different_location"  # разные локации (только при check_location=True)


@dataclass(frozen=True)
class DistanceResult:
    """Метры при status=OK, иначе None и причина в status."""

    meters: Optional[float]
    status: DistanceStatus

    @property
    def known(self) -> bool:
        return self.status is DistanceStatus.OK


def is_known_distance(meters: float) -> bool:
    """True, если число получено расчётом, а не маркером UNKNOWN_DISTANCE_M.

    Нужна старым вызывающим, которые получают float: сравнение с литералом 999.0
    в каждом из них заменяется одним вызовом.
    """
    return meters < UNKNOWN_DISTANCE_M


def _xy(entry: Mapping[str, Any]) -> Optional[Tuple[float, float]]:
    """Координаты из local_position или None, если они отсутствуют или некорректны.

    (0.0, 0.0) валидная точка (угол карты), поэтому проверяем тип, а не «ложность».
    bool исключён явно: isinstance(True, int) истинно, но это не координата.
    """
    lp = entry.get("local_position")
    if not isinstance(lp, Mapping):
        return None
    x, y = lp.get("x"), lp.get("y")
    if isinstance(x, bool) or isinstance(y, bool):
        return None
    if isinstance(x, (int, float)) and isinstance(y, (int, float)) and math.isfinite(x) and math.isfinite(y):
        return float(x), float(y)
    return None


def measure_distance(
    a: Optional[Mapping[str, Any]],
    b: Optional[Mapping[str, Any]],
    *,
    check_location: bool = False,
) -> DistanceResult:
    """Евклидова дистанция между записями npc_positions.

    Вход: две записи (или None), флаг проверки location_id.
    Выход: DistanceResult; meters округлены до сотых.
    check_location=False по умолчанию: сначала наблюдаем расхождения id локаций
    (шаг 7), и только потом включаем проверку.
    """
    if not a or not b:
        return DistanceResult(None, DistanceStatus.MISSING_ENTITY)
    loc_a, loc_b = a.get("location_id"), b.get("location_id")
    if check_location and loc_a and loc_b and loc_a != loc_b:
        return DistanceResult(None, DistanceStatus.DIFFERENT_LOCATION)
    pa, pb = _xy(a), _xy(b)
    if pa is None or pb is None:
        return DistanceResult(None, DistanceStatus.MISSING_POSITION)
    return DistanceResult(round(math.hypot(pa[0] - pb[0], pa[1] - pb[1]), 2), DistanceStatus.OK)
```

**Проверено запуском (прототип):**

| Случай | meters | status |
|---|---|---|
| обе в одной локации, 3 и 4 м по осям | 5.0 | ok |
| другая локация, `check_location=False` | 5.0 | ok |
| другая локация, `check_location=True` | None | different_location |
| нет `local_position` | None | missing_position |
| `local_position={}` | None | missing_position |
| координата (0, 0) | 14.14 | ok (валидная точка) |
| NaN в координате | None | missing_position |
| сущности нет | None | missing_entity |

### Тест к шагу 1

path: `/project/backend/tests/test_distance_measure.py`

Назначение файла: фиксирует таблицу выше как контракт.

Зависимости: `app.services.spatial.distance_measure`.

Основные сущности: `test_measure_distance_table`.

```python
"""Контракт измерения дистанции: причина вместо безликого 999."""

from typing import Any, Dict, Optional

import pytest

from app.services.spatial.distance_measure import (
    DistanceStatus,
    UNKNOWN_DISTANCE_M,
    is_known_distance,
    measure_distance,
)

_PLAYER: Dict[str, Any] = {"location_id": "tavern", "local_position": {"x": 10.0, "y": 10.0}}


@pytest.mark.parametrize(
    "other, check_location, meters, status",
    [
        ({"location_id": "tavern", "local_position": {"x": 13.0, "y": 14.0}}, False, 5.0, DistanceStatus.OK),
        ({"location_id": "city_gate", "local_position": {"x": 13.0, "y": 14.0}}, False, 5.0, DistanceStatus.OK),
        ({"location_id": "city_gate", "local_position": {"x": 13.0, "y": 14.0}}, True, None, DistanceStatus.DIFFERENT_LOCATION),
        ({"location_id": "tavern", "position": "bar"}, False, None, DistanceStatus.MISSING_POSITION),
        ({"location_id": "tavern", "local_position": {}}, False, None, DistanceStatus.MISSING_POSITION),
        ({"location_id": "tavern", "local_position": {"x": 0.0, "y": 0.0}}, False, 14.14, DistanceStatus.OK),
        ({"location_id": "tavern", "local_position": {"x": float("nan"), "y": 1.0}}, False, None, DistanceStatus.MISSING_POSITION),
    ],
)
def test_measure_distance_table(other: Dict[str, Any], check_location: bool, meters: Optional[float], status: DistanceStatus) -> None:
    result = measure_distance(other, _PLAYER, check_location=check_location)
    assert result.status is status
    assert result.meters == meters


def test_missing_entity() -> None:
    assert measure_distance(None, _PLAYER).status is DistanceStatus.MISSING_ENTITY


def test_unknown_marker() -> None:
    assert not is_known_distance(UNKNOWN_DISTANCE_M)
    assert is_known_distance(55.0)
```

---

## Шаг 2. `euclidean_distance` делегирует новому модулю

**Файл:** `backend/app/services/spatial/spatial_runtime.py`, функция `euclidean_distance` (строки 87–101)
**Влияние:** возвращаемые значения те же; меняется только то, что причина считается в одном месте. Проверено на копии: 100 тестов проходят.

БЫЛО:

```python
    """Евклидово расстояние между сущностями по local_position.
    Возвращает 999.0 если local_position отсутствует. Выбрасывает ValueError при отсутствии координат.
    """
    # BUG-SPATIAL-007 FIX: Проверяем отсутствие local_position, а не равенство (0,0).
    # (0.0, 0.0) — это валидная координата (угол карты), её нельзя считать "нет данных".
    if not a.get("local_position") or not b.get("local_position"):
        return 999.0

    ax, ay = _local(a)
    bx, by = _local(b)
    return round(math.hypot(ax - bx, ay - by), 2)
```

СТАЛО:

```python
    """Евклидово расстояние между сущностями по local_position.
    Возвращает UNKNOWN_DISTANCE_M, если координат нет. Причину отсутствия даёт
    measure_distance(): новый код должен вызывать его.
    """
    # Расчёт вынесен в distance_measure: один источник правды вместо десятка копий.
    # (0.0, 0.0) по-прежнему валидная координата (BUG-SPATIAL-007).
    from app.services.spatial.distance_measure import UNKNOWN_DISTANCE_M, measure_distance

    _result = measure_distance(a, b)
    return _result.meters if _result.known else UNKNOWN_DISTANCE_M
```

Заодно убрана ложная строка в docstring («Выбрасывает ValueError»): функция его никогда не выбрасывала.

---

## Шаг 3. `SpatialQueryService`: причина в логе, исправления `get_nearest_npc`

**Файл:** `backend/app/services/spatial/spatial_query_service.py`
**Влияние:** `distance()` сохраняет прежний контракт (число). Добавляется `measure()`. `get_nearest_npc` перестаёт возвращать NPC без координат. Проверено на копии: 100 тестов проходят, поведение проверено вручную (таблица ниже).

### 3.1. Импорты и логгер

ЗАМЕНИ:

```python
from typing import Any, Dict, List, Optional

from app.models.cfrm import ClusterOccupancy
```

НА:

```python
import logging
from typing import Any, Dict, List, Optional, Set, Tuple

from app.models.cfrm import ClusterOccupancy
from app.services.spatial.distance_measure import (
    UNKNOWN_DISTANCE_M,
    DistanceResult,
    DistanceStatus,
    measure_distance,
)
```

и перед `class SpatialQueryService:` добавь:

```python
logger = logging.getLogger(__name__)
```

### 3.2. Хранилище уже записанных причин

В `__init__`, сразу после `self.tick_id = tick_id`:

```python
        # Пары (a, b, статус), по которым причина «дистанция неизвестна» уже записана в лог
        # в этом тике: снимок живёт один тик, поэтому лог не разрастается.
        self._reported_unknown: Set[Tuple[str, str, DistanceStatus]] = set()
```

### 3.3. `distance` и новый `measure`

БЫЛО:

```python
    def distance(self, entity_a: str, entity_b: str) -> float:
        """Евклидово расстояние между двумя сущностями. 999.0 если данных нет."""
        pos_a = self._npc_positions.get(entity_a, {})
        pos_b = self._npc_positions.get(entity_b, {})
        return euclidean_distance(pos_a, pos_b)
```

СТАЛО:

```python
    def measure(self, entity_a: str, entity_b: str) -> DistanceResult:
        """Дистанция с причиной: число метров или статус, почему её нет.

        Вход: идентификаторы двух сущностей из npc_positions.
        Выход: DistanceResult (meters заполнено только при status=OK).
        """
        result = measure_distance(self._npc_positions.get(entity_a), self._npc_positions.get(entity_b))
        if not result.known:
            key = (entity_a, entity_b, result.status)
            if key not in self._reported_unknown:
                self._reported_unknown.add(key)
                # Причина видна в логе: раньше все случаи сводились к безликому 999.
                logger.info(
                    "[DIST_UNKNOWN] tick=%s a=%s b=%s status=%s",
                    self.tick_id,
                    entity_a,
                    entity_b,
                    result.status.value,
                )
        return result

    def distance(self, entity_a: str, entity_b: str) -> float:
        """Евклидово расстояние в метрах; UNKNOWN_DISTANCE_M, если данных нет.

        Контракт сохранён для существующих вызывающих; новый код использует measure().
        """
        result = self.measure(entity_a, entity_b)
        return result.meters if result.known else UNKNOWN_DISTANCE_M
```

Если после этого импорт `euclidean_distance` в файле нужен только `visibility()`, оставь его там (3.5).

### 3.4. `get_nearest_npc`

БЫЛО (строки 60–71):

```python
        _min_dist = float("inf")
        _nearest = None
        for nid in npc_ids:
            if nid == source_id:
                continue
            _d = self.distance(source_id, nid)
            if _d < _min_dist:
                _min_dist = _d
                _nearest = nid
        return _nearest
```

СТАЛО:

```python
        """Возвращает ID ближайшего NPC к source_id, исключая его самого.

        NPC с неизвестной дистанцией не участвуют: раньше единственный кандидат
        без координат возвращался как «ближайший».
        """
        _min_dist = float("inf")
        _nearest = None
        for nid in npc_ids:
            if nid == source_id:
                continue
            result = self.measure(source_id, nid)
            if result.known and result.meters < _min_dist:
                _min_dist = result.meters
                _nearest = nid
        return _nearest
```

(старую строку docstring метода удали, чтобы не было двух.)

### 3.5. `visibility`: не считать от угла карты (PROPOSED)

Сейчас при отсутствии координат подставляются 0.0 и видимость считается от (0, 0). Предлагаю вернуть `False`, если дистанция неизвестна:

```python
        if not self.measure(entity_a, entity_b).known:
            return False  # нет координат — прямую видимость подтвердить нельзя
```

в начало `visibility()`. Это **меняет поведение** (раньше «видел» от точки (0,0)), поэтому не включено в проверенный пакет; примените отдельным коммитом и прогоните тесты восприятия.

**Результат проверки шага 3 (запуск):**

```
distance(near)=2.0   distance(ghost без координат)=999.0   distance(нет такой сущности)=999.0
get_nearest_npc(['ghost'])=None   get_nearest_npc(['ghost','far','near'])='near'
player_distances={'near': 2.0, 'ghost': 999.0, 'far': 56.57}
[DIST_UNKNOWN] tick=7 a=ghost b=player status=missing_position
[DIST_UNKNOWN] tick=7 a=nobody b=player status=missing_entity
```

### После шага 3 сделайте так

Запустите игру на 1–2 минуты и найдите в логе строки `[DIST_UNKNOWN]`. Поле `status` скажет, откуда 999:

| status | Что значит | Где копать |
|---|---|---|
| `missing_entity` | в `npc_positions` нет игрока или NPC | инициализация сцены (`scene_init._update_player_position`), материализация NPC |
| `missing_position` | запись есть, `local_position` нет или не число | записи позиции в `scene_state_manager.py` (строки ~929–1756), `projection_engine.py:99–115` |

Пришлите мне эти строки, и я укажу точную причину.

---

## Шаг 4. Заменить литерал 999.0 у потребителей

Механическая замена: вместо сравнения с литералом использовать `is_known_distance()` и `UNKNOWN_DISTANCE_M` из `distance_measure`. Делайте по одному файлу и после каждого прогоняйте его тесты.

| Файл:строка | Сейчас | Замена |
|---|---|---|
| `npc/perception_filter.py:104` | `distances.get(npc_id, 999.0)` | `distances.get(npc_id, UNKNOWN_DISTANCE_M)` |
| `npc/perception_filter.py:133` | `if distance >= 999.0:` | `if not is_known_distance(distance):` |
| `npc/perception_filter.py:261` | `if distance < 999` | `if is_known_distance(distance)` |
| `npc/reaction_priority.py:108` | `distances.get(npc_id, 999.0)` | `UNKNOWN_DISTANCE_M` |
| `social/social_engine.py:412, 415` | `.get(..., 999.0)` | `UNKNOWN_DISTANCE_M` |
| `events/npc_dialogue_subscriber.py:222, 224` | `999.0` | `UNKNOWN_DISTANCE_M` |
| `npc/npc_tick_pipeline.py:1040` | `... else 999.0` | `UNKNOWN_DISTANCE_M` |
| `perception/perception_physics_engine.py:36` | `if dist >= 999.0:` | `if not is_known_distance(dist):` |
| `scene_state/dm_presentation.py:98, 268` | `< 999.0` | `is_known_distance(...)` |
| `action/player_target_extractor.py:921` | `if spatial_distance < 999.0:` | `if is_known_distance(spatial_distance):` |
| `perception/narrative_projector.py:57` | `dist = 999.0` | `UNKNOWN_DISTANCE_M` |
| `action/dm_scene_builder.py:97, 115` | `.get("distance_to_player", 999.0)` | `UNKNOWN_DISTANCE_M` |
| `player_cognition/types.py:52, 99` | `distance: float = 999.0` | `UNKNOWN_DISTANCE_M` |
| `frontend/game_types.py:52, 127` | то же | **см. примечание** |
| `frontend/game_screen.py:378` | `min_dist = 999.0` | **см. примечание** |

**Примечание про фронтенд.** `lint_frontend_isolation.py` запрещает фронтенду импортировать backend. Там константу нужно объявить локально (одна на весь `frontend/game_types.py`) и ссылаться на неё, а не копировать литерал.

**Не путать:** `radius=999.0` в `spatial/player_target_pipeline.py:127`, `domain/events.py:88` и `npc/perception_filter.py:193` это **радиус события «слышно везде»**, другая сущность. Для неё нужна отдельная именованная константа (не `UNKNOWN_DISTANCE_M`). Проект уже начал убирать такой дефолт (`working_memory_tick.py:117`: «999-дефолт запрещён (ADR-148)»).

---

## Шаг 5. DM: `distance_to_target` либо пишется, либо не читается (PROPOSED)

Сейчас `build_spatial_data_for_dm` возвращает `{location_id, npcs, objects, light_level}`, а `DMOrchestrator.process_player_action` читает несуществующий ключ `distance_to_target` и всегда передаёт 999.0 в роутер, который параметр `distance` не использует. Сейчас это безвредно, но при первом использовании параметра в роутере DM всегда будет считать цель «бесконечно далёкой».

Предлагаемое исправление:

1. `player_target_pipeline.build_spatial_data_for_dm(...)` принимает `target_npc_id: Optional[str] = None` и добавляет в результат:

```python
    _result["distance_to_target"] = _player_distances.get(target_npc_id) if target_npc_id else None
```

   (ключ со значением `None`, когда цели нет или дистанция неизвестна; сборку словаря результата сделайте в переменную `_result`).
2. `game_loop/dm_phase.py:108`: передать `target_npc_id=shared_context.player_target_id`.
3. `action/dm_orchestrator.py:76`: `distance=spatial_data.get("distance_to_target")`.
4. `action/dm_router.py:220`: тип `distance: Optional[float]`.

Не запускалось. Касается DM-пайплайна: прогоните тесты DM и `tests/gameplay`.

---

## Шаг 6. Свести дубли расчёта дистанции (P2, не срочно)

Найдено 10+ отдельных реализаций, каждая со своим поведением при отсутствии данных:

| Реализация | Что делает |
|---|---|
| `spatial_runtime.euclidean_distance` | центр до центра, 999 при отсутствии `local_position` (теперь делегирует) |
| `spatial_runtime.resolve_distance_between_entities` | узлы графа плюс смещение, 999 для разных локаций и пустых узлов |
| `player_cognition/spatial_layer.compute_distance_and_los` | `math.hypot` напрямую, **это дистанция, которую видит игрок в UI** |
| `action/player_target_extractor._get_distance` | `euclidean_distance`, а при 999 откат на «лингвистический прокси» по словам в реплике |
| `event_compiler._euclidean_distance`, `_path_distance` | своя формула и сумма отрезков маршрута |
| `npc/perception_filter._npc_distance`, `npc/reaction_priority._get_npc_distance` | `dict.get(id, 999.0)` |
| `spatial/spatial_event_detector._compute_pair_distances` | свой попарный расчёт |
| `game/combat_math.distance` | своя формула боя |
| `spatial/spatial_service.world_distance` | `math.dist` |

Рекомендация: **не сводить всё сразу**. После шагов 1–4 переводите по одному потребителю на `measure_distance` и сравнивайте поведение (особенно `compute_distance_and_los`: игрок видит дистанцию там, и если там NaN или 0 вместо «неизвестно», это уже баг в UI).

---

## Шаг 7. Проверка локации: сначала наблюдение

Сейчас дистанция между сущностями из **разных** локаций считается как будто они в одной системе координат (ложная близость). Чтобы это исправить без риска (в тестах «таверна» названа двумя id):

1. В `SpatialQueryService.measure` добавьте второй расчёт `measure_distance(..., check_location=True)` только для лога: если он даёт `DIFFERENT_LOCATION`, а обычный `OK`, записывайте `[DIST_LOCATION_MISMATCH] a=... b=... loc_a=... loc_b=...`.
2. Прогоните длинную игровую сессию. Если расхождения реальные (NPC действительно в другой локации), включайте `check_location=True`. Если это разные написания одной локации, сначала приведите `location_id` к одному виду там, где они пишутся.

Не включать `check_location=True` по умолчанию без этого наблюдения.

---

## Шаг 8. «Реальная дистанция»: что ещё можно мерить (нужно ваше решение)

Сейчас «дистанция» это прямая линия от центра до центра. В проекте уже есть всё для других видов, но они дают разные ответы на разные вопросы:

| Вид | Чем считать | Для чего |
|---|---|---|
| Прямая линия | `measure_distance` (шаг 1) | восприятие, слышимость, подход |
| Путь по графу | `SpatialService.find_path` (`spatial_service.py:515`) | сколько идти NPC до игрока, время в пути |
| Прямая видимость | `is_line_of_sight_clear` (`spatial_runtime`) | видит ли NPC игрока (уже используется) |
| От поверхности тела | радиус тела (в проекте есть только в `transition_topology_solver`, `body_radius`) | «вплотную», контакт, драка |

**Вопрос к вам:** слышимость и разговор должны учитывать стены, то есть считаться по пути или через прямую видимость, или остаться по прямой? От ответа зависит, не появятся ли «слышат сквозь стену» и «не слышат за дверью» там, где сейчас это решается прямой линией. До вашего ответа этот шаг не трогаю: он меняет игровое поведение NPC.

---

## 2. Порядок и проверка

1. Шаги 1–3: безопасны, обратная совместимость проверена. Применять сразу.
2. Запустить игру, собрать `[DIST_UNKNOWN]` из лога, прислать мне.
3. Шаг 4 по одному файлу с прогоном тестов файла.
4. Шаг 5 отдельным коммитом (прогнать DM-тесты).
5. Шаги 6–8 после анализа лога и вашего решения.

**Тесты, которые прогнать после шагов 1–3:**

```
backend/tests/test_distance_measure.py            (новый)
backend/tests/test_spatial_runtime_r4.py
backend/tests/test_tz4_spatial_authority.py
backend/tests/test_phase3_spatial_social.py
backend/tests/test_perception_filter.py
backend/tests/micro/test_idle_event_projection.py
backend/tests/micro/test_self_talk_sentinel.py
```

Для `test_tz4_spatial_authority.py::TestPatchB_NoSilentFailure` нужна папка `frontend/` рядом с `backend/` (тест читает `frontend/game_loop_bridge.py`).

---

## 3. Что я не проверил

- Живую игру: не запускал (нужен LLM). Причину вашей 999 назовёт лог `[DIST_UNKNOWN]` после шага 3.
- Шаги 3.5, 5, 6, 7, 8 в код не внесены даже в копию: это предложения.
- Полный набор тестов проекта (489 файлов): сбор не уложился в лимит времени окружения, запускались только перечисленные файлы. Окружение Python 3.12, проект требует 3.14.
