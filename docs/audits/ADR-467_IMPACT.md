# path: docs/audits/ADR-467_IMPACT.md
# Назначение: оценка влияния ADR-467 (П3: тело в снапшоте —
#   NPCPositionDTO.hp/max_hp + шкала слов здоровья).
# Зависимости: —
# Основные сущности: —

# ADR-467 IMPACT (заполнено исполнителем, 2026-12-29)

## Что изменено
| Слой | Файл | Изменение |
|---|---|---|
| DTO | backend/app/domain/snapshot.py | NPCPositionDTO += hp, max_hp (Optional[int], дефолт None) |
| Писец | backend/app/services/integration/world_snapshot_builder.py | hp-карта из all_npcs_raw (SSOT body_state); DTO получает hp/max_hp |
| Фронт тип | frontend/game_types.py | PerceivedEntity += hp, max_hp |
| Фронт сборщик | frontend/game_screen.py | перенос hp (канон) / body_state_hp (легаси-писец пробы) / max_hp |
| Шкала (данные) | frontend/i18n.py | HEALTH_SCALE (5 порогов) + health_word() — единая точка |
| Рендер | frontend/scene_renderer.py | _draw_hp_bar: полоска + слово под НПС |
| PROBE | (авто) | probe_frame_renderer переиспользует _build_perceived_scene → бейджи в кадре без правок |
| Тест | backend/tests/micro/test_p3_hp_badges.py | 7 стражей |

## Ответы на вопросы влияния
- ADR изменён? ДА — ADR-467 (этот).
- DTO изменён? ДА — NPCPositionDTO (frozen-расширение, 2 поля, backward-compatible).
- Ownership изменён? НЕТ — SSOT hp остаётся body_state (ADR-HP-UNIFICATION); снапшот — проекция.
- Источник истины? НЕ изменён — current_hp/max_hp читаются, не дублируются.
- Pipeline изменён? ДА, читатель — world_snapshot_builder теперь читает all_npcs_raw.body_state (данные уже передавались для ambient_phenomenology).
- Граф? Перестройка не требуется (нет yaml-атласа узлов для этого слоя).

## Риски
- «Полуобморок» v1 по доле hp, не по consciousness — TODO-стык (записан в i18n).
- Пороги шкалы калибровочные — правятся в i18n.HEALTH_SCALE без правки рендера.
