# SESSION MEMORY — ТЗ Этап 2 World-Centric (перезаписывается на каждом шаге)

Обновлён: ТЗ УТВЕРЖДЕНО (v1.2, замечания ревью внесены). Чистка docs: A+C исполнены. Следующий шаг: ПЕРВЫЙ БЛОК ИСПОЛНЕНИЯ world-centric (Ф3-подготовка: World State как НОВЫЕ файлы; Ф1 заблокирована чужими правками movement_engine.py).
Файлы: ТЗ v1.2; РЕВЬЮ-КАРТА; этот файл.

## Протокол
Мозг = автор ТЗ + исполнитель; Мастер = ревьюер + руки (PS-блоки); специалист = техревьюер. Один шаг = один блок. locations/*.json — только чтение. Чужие незакоммиченные правки второй сессии НЕ трогать (snapshot.py, world_snapshot_builder.py, post_decision.py, dialogue_impulse.py, movement_engine.py, tick_orchestrator.py, spatial_coherence_probe.py, game_screen.py, game_types.py, focus_renderer.py, movement_health.py, Устав, test_e0_shared.json, npc_relationships.json, b4_transcript.json, LAST_SESSION.md; untracked: Устав_изменения.md, AUDIT-docs x2). НЕ коммитить без команды. HEAD 80c9facd; [WT]-якоря перепроверять.

## Вердикт ревью (Мастер, одобрение + 5 замечаний)
Разделение трёх задач одобрено: онтология / исполнение / познание — защита от "нового слоя поверх сценической модели".
Внесены в ТЗ v1.2: (1) §5.4 переход=индекс только для чанков, двери/порталы остаются событиями; (2) §6.3 один писец = владелец права изменения (все 4 точки входа; ADR-O-407); (3) §8.4 три зоны — начальная модель, не догма, бюджеты пер-подсистемные; (4) §9.3 provenance записей, слои не взаимозаменяемы; (5) §10.2 enforcement не автоматический — критерии допуска + откат.

## Чистка docs (исполнена TZM10/CLEAN1)
- УДАЛЕНО: FIX-4 (Почти Актуальные TZ), БУДУЩЕЕ.md, SMART_VALIDATION (по wildcard).
- АРХИВИРОВАНО (docs\Архив): TZ2_v2 Narrative Frame; Visible_World_Living_Activity; TZ_Stage_2_5.
- TZ-EKS — ОСТАЁТСЯ (статус М1-М8 неизвестен).
- B-лист (COUPLING_RATIFICATION, ROADMAP-AUDIT-01, Loop Closure, TRAIT-134 x3, ПРЕЕМНИКУ x3, UX-UE-01, Behaviour MASK) — скан имён напечатан блоком; перемещение в Архив/удаление после подтверждения имён (fuzzy-паттерны, осторожность). D-лист — не трогается.

## План исполнения world-centric (по ТЗ v1.2, §10.4)
Ф1 (мёртвый канал adjacency) — ЗАБЛОКИРОВАНА: потребители в movement_engine.py (чужие правки). Начинаем с Ф3-подготовки: World State как НОВЫЕ файлы (нет конфликта с чужой сессией): backend/app/services/world/world_state.py — хранилище data/worlds/<campaign_id>/world_state.json, атомарная запись (tmp+os.replace), agent_states/world_time, загрузка/сохранение, рестарт-безопасность; + unit-тест. Решение по делегированию: формат — один файл с версионированием (§6.1, открытая точка закрыта де-факто, ревью при необходимости). Потом: мировая координата Agent (Ф3), shadow-тик (Ф4) — только когда чужая сессия закоммитится.

## Бэклаг
Правило diagnostic fields — предложить Мастеру для Устава. Baseline Qwen 56.7% — к research. DEF-H — анти-flap ТЗ 7.6. Дубль memory-функций — ТЗ 9.6 (Ф8). Старые пункты без изменений (test_intent_withdrawal_wakes, LOD-проверка DEF-I, [CCH_SEED], test_spatial_unification_b, 5 красных P4, PROBE_FAIL INV-SC-1-8) — test_spatial_unification_b и 5 красных P4 закрыть ДО Ф2.

## Точки внимания
- [WT]-якоря — перепроверять на закоммиченном состоянии. Кириллица в grep нестабильна. Временные скрипты — в корень, удалять в том же блоке (try/finally). НОВЫЕ файлы реализации — не трогать чужие.
