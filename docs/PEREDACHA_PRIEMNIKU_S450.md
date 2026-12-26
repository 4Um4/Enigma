# ПЕРЕДАЧА ПРИЁМНИКУ S450 — телесно-когнитивная линия «Движение-Жизнь» + лечение

**Кому:** следующая сессия-исполнитель (новое окно).
**От:** сессия S450 (лечение + план DL-01).
**База:** ветка `V.0.5.4.9.2_Движение-Жизнь`, HEAD `b19fbd8e` (2026-12-27).
**Среда:** venv **3.14.3** (канон `backend/pyproject.toml` requires-python >=3.14) + `backend/pytest.ini` (timeout в addopts) + доставлены `pytest-timeout==2.4.0`, `mypy 2.5.0`, `ruff` (в venv: `python -m ruff`).

---

## 1. Прочитай ДО работы (порядок обязателен)

1. `docs/ПРОТОКОЛ_РАБОТЫ.md` + `docs/ЗАКОНЫ_ENIGMA.md` + `docs/СПРАВОЧНИК_ИНСТРУМЕНТОВ.md` — старт-набор.
2. `docs/MUTATIONS.md` — **запись S450** (в конце журнала) — твоя точка входа: 10 шагов сессии, метрики, уроки.
3. `docs/ENIGMA_ROADMAP_v4_12_WPS.md` — §0.2 очередь, §1.3 реестр (строка `TZ_DL-01` — план DL-01 на вердикте).
4. **План DL-01 — ОСНОВНАЯ ЗАДАЧА МАСТЕРА:** `docs/Почти Актуальные TZ/Движение НПС/TZ_DL-01_Movement_Life_Plan.md` — развилки §8 (5 вердиктов) Мастером НЕ даны; исполнение — после вердиктов: T2.1 X-11 → T2.2 GLC→Movement мост → T2.3 Species → T2.4 Surprise. Основания: ADR-O-457 (GLC), ADR-O-458 (Kinematic Continuity, этапы 1-6), ТЗ LIFE-2, BUILD_MAP, PHY-01/ACT-100.
5. ADR свежей эпохи: O-461/462/463 (PE/SP), O-457 (GLC), O-458, O-459/460 (тайны/охрана).

## 2. Что сделано S450 (все в коммитах — не переоткрывать)

| Шаг | Коммит | Суть |
|---|---|---|
| План DL-01 | c260b21b | документ-план «Движение-Жизнь» + реестр §1.3; на вердикте |
| DL-1 | cb5f42a3 | интерференция a19 → autouse-барьер `EPISTEMIC_DISPOSITIONS` в conftest |
| DL-2 | 6f4ae93d | need_satisfaction + action_commitment → каноны S-КАУЗ FIX-2 / SLEEP-SLICE |
| DL-3 | 2f1533a3 | closure_bridge_7 → семантический regex (D1 FIX-канон) |
| DL-4 | e5eb2bb3 | mypy + флак stage3 → `DecisionHub(seed=42)` (§7.19) |
| DL-5 | 83f07355 | IPT 58/2 → 60/0 (CONSUMER-GAP 13→0 + lived_recall:76 лог) |
| DL-6 | f99f6687 | npc_tick_pipeline:454 → 2-кортежная нормализация (ADR-O-331) |
| DL-7 | 1c74b961 | mypy 6 → 0/599 (body_conditions guard; identity_events tuple[str,...]; refusal_builder Optional) |
| DL-8 | ea80c26b | валидатор 16 broken → 0 (historical-snapshot-маркер) + аудит/BUILD_MAP в tracked |
| DL-9 | 75dbbeea | Superbox: 12 сценариев `_test`→`_scenario` (69 по канону D4), 28 файлов, пустышки разобраны |
| DL-10+11 | b19fbd8e | IPT-гигиена чужих свежих коммитов + обе красные → канон NAME-GATE; **полный pytest 4329/0** |

**Финальные метрики:** полный pytest **4329 passed / 0 failed**, IPT **60/0**, mypy **0/600**, 12 AST-линтеров PASS, ruff 0 (2 — чужой WIP), валидатор 0 broken, APS норма.

## 3. Среда — выученные грабли (оплачены)

- **Store-python 3.13 умер молча** (alias-каталог исчез из WindowsApps) → venv-redirector мёртв → весь конвейер «did not find executable». Лечение: python.org 3.13.13 side-by-side + pyvenv.cfg-переточка. **Затем чужая сессия пересоздала venv на 3.14.3** (канон pyproject) и сняла пакеты молча (mypy/pytest-timeout исчезли между шагами!). Урок: venv — общий ресурс; после чужих шагов — сверять `pip show pytest-timeout`/`mypy`.
- **pytest-timeout** теперь в addopts `backend/pytest.ini` — без плагина полный прогон = exit 4 «unrecognized arguments».
- **PS 5.1:** `??`-оператор отсутствует (PS7-only); stderr pytest при `$ErrorActionPreference="Stop"` рвёт блок — pytest-вызовы окружать Continue; `2>&1` не использовать.
- **Тяжёлые прогоны:** только WMI-detach (уроки S448-Д2); лог писать самим процессом; их llama-пары воскресают nanny-механикой — гасить пару.

## 4. Anti-Race (карта на момент передачи; проверять mtime/git log перед каждым шагом)

| Зона | Владелец | Режим приёмника |
|---|---|---|
| SP-трек (body_conditions, conditions-манифест, reserve_probe, superbox_adapter, d8p_intelligence_scenario — их WIP в дереве) | SP-сессия (ADR-O-462, SP-1/3 исполнены) | НЕ ТРОГАТЬ пока WIP; их «F=0.0 заглушка» — их TODO |
| PE-хвост (identity_events:123 type-arg — их ошибку исправлять только по вердикту) | PE-сессия (S449 закрыта) | их 1 mypy-ошибка отдана им |
| Этап 2 ADR-O-458 (traversal/projection/SSM + их WIP `test_single_writer_position.py` — NameError `Any` без импорта + ruff ×2) | сессия этапа 2 | их WIP; mypy/ruff нарушения — их |
| Вербальный приёмник (C3: имена+латиница prepared/STM) | приёмник C2-сессии | их 2 mypy (refusal_builder ×4) отданы им |
| EKR MCP-утечка | OpenHarn-конфиг | каждая сессия оставляет пару `ekr.cli.py mcp` навсегда; чистка ручная (гасить старые пары, хранить свежайшую) |

## 5. Открытые фронты (очередность приёмника)

1. **Вердикты Мастера по плану DL-01 §8** (5 развилок: место плана; GLC→движение целевая модель; X-11 первым; шов этапа 2 × WORLD-CENTRIC Ф5; включение флагов) — развилки зафиксированы в плане, не в очереди §0.2.
2. **X-11 провод маркировки живых фактов** (T2.1) — свободная зона, старт возможен сразу (commitment_resolver/chronicle_seeder — факт-подкрепление desire:<id>, порог ≥2 живыми фактами).
3. Их E2E-флак INV-DIALOGUE-E2E-LLM «журнал: нет 1» ~1/3 прогонов — их C2-допущение («"Имя: …" всегда захват») — зарегистрирован в S450, владелец — вербальный приёмник.
4. Хвосты чужих зон: SP body_conditions (1 mypy отдан), PE identity_events (1 mypy), вербальные refusal_builder ×4 (mypy), их WIP ruff ×2.
5. push: **gh-токен истёк** — `gh auth login -h github.com`, затем `git push`.

## 6. Гейты приёмки (что считалось зелёным на b19fbd8e — повторять перед закрытием)

- полный pytest: **4329 passed / 0 failed** (14-18 мин; `--ignore=tests/sandbox/micro/test_single_writer_position.py` пока жив их WIP);
- IPT: 60/0; mypy: 0; линтеры 12: PASS; ruff: 0 (вне их WIP); валидатор: 0 broken;
- MY: heavy-прогоны — WMI-detach, окно тишины, llama-пары гасить перед стартом.

## 7. Ключевой инвариант сессии S450

**«Имя цели в промпте — через NAME-GATE (ADR-O-409/DEF-KNOW): знает viewer — имя; не знает — "незнакомец"; ID не утекает».** Тесты `test_dialogue_context_and_target.py` фиксируют оба сценария (знает/не знает). Это канон для всего C3-трека приёмника вербальной сессии.

*Передача составлена S450; история шагов — MUTATIONS (S450-запись); вопросы — вердикт Мастера.*
