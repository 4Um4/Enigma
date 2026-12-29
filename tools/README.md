# tools/

Живые утилиты проекта (реестр: roadmap §25, гейт SCRIPTS-GC-01). Запускать из
корня репозитория: `python tools/<имя>.py`, если не указано иное.

| Утилита | Назначение |
|---|---|
| `suppression_ratchet.py` | Ф-9 (аудит Мастера 2026-12-29): храповик подавлений — noqa (по кодам), pytest skip/xfail, type: ignore, mypy ignore-errors. Рост → exit 1 (повышение baseline — только по вердикту Мастера); снижение легально (`--update-baseline`). Baseline: `tools/suppression_baseline.json` |
| `sync_trees.py` | Ф-6 (вердикт 2026-12-29): проверяемый перенос путей между рабочими деревьями с гейтами (staged ⊆ список, add явным списком, без push). Пример: `python tools/sync_trees.py --from . --to ../Enigma_094_publish --paths docs/MUTATIONS.md --message "sync: ..."` |
| `APS.py` | Анализ графа зависимостей `backend/app` → `deps_compressed.json` + `deps_stats.json` (в корне репо). Артефакты не tracked — регенерируются запуском |
| `cycle_detector.py` | Поиск циклов в `deps_compressed.json` (сначала запустить `tools/APS.py`) |
| `llm_reaper.py` | Чистка llama-сирот (просьба Мастера 2026-12-29): работяга = слушает :8181; сирота = llama без порта — убивается `--clean`; неиспользуемый работяг (lease=0) — только `--clean --kill-idle` (по замыслу сервер «горячий»); чужие процессы не трогает. Запуск после live-прогонов |
| `llm_server_manager.py` | Управление локальным LLM-сервером (llama.cpp: старт/стоп/health) |
| `validate_doc_refs.py` | Проверка существования путей, упомянутых в docs/*.md |
| `preflight.py` | Предзапусковая проверка окружения backend |
| `seed_report.py` | Отчёт по сидам/фикстурам backend |
| `verify_autonomous_world.py` | Верификация автономного прогона мира |
| `migrations/me15_migrate.py` | Миграция данных редактора карт (ME15) — одноразовая, запускалась из `backend/` |
| `migrations/me16_migrate_location_templates.py` | Миграция шаблонов локаций (ME16) — одноразовая, запускалась из `backend/` |

CI: `tools/APS.py` вызывается в `.github/workflows/ci.yml` (шаг «Run APS graph analysis»).
Миграции запускались из `backend/` — при повторном запуске: `cd backend; python ../tools/migrations/<имя>.py`.