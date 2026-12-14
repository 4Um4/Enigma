# Ориентир-1 «NPC отвечает по контексту» — пошаговая инструкция архитектору

**Срез кода:** Enigma V.0.5.4.8.2 (`version.txt`; docs синхронизированы на V.0.5.4.7.8, MUTATIONS — до S427).
**Цель (ориентир-1):** игрок подходит к NPC, говорит — и NPC отвечает по контексту: слышит вопрос, помнит, чего касался, отвечает из памяти и состояния. Молчание вместо ответа — дефект, а не «особенность LLM».
**Документ-основание:** список задач владельца (10 пунктов, порядок от самого срочного). Все пути и номера строк ниже проверены по фактическому коду среза V.0.5.4.8.2.

---

## Ревизия 2026-12-14 (имеет приоритет над текстом ниже)

Сверено с веткой `V.0.5.4.8.3_Эххх` (коммит `731da859`) чтением кода; pytest и IPT с LLM не прогонялись.

- **Этап 1:** `ruff check backend/ frontend/` проходит. Остальная приёмка этапа не проверялась.
- **Этап 2:** внесены правки по F9, F5, F6, F8, F3, F4. Открыто: F7 (шаг 2.2), шаг 2.8, шаги 2.9–2.11 (новые), переделка 2.5.
- **Этап 4:** исправлено. Прежний вариант опирался на `TICKS_PER_DAY` и давал ложные игровые дни (см. шаг 4.0).
- **Порядок этапов:** изменён (см. карту).
- `docs/MUTATIONS.md` и `version.txt` после 0.5.4.8.2 не обновлялись — закрыть по правилу 0.1.

**Режим:** один шаг = одно изменение = один коммит = запись в MUTATIONS.

---

## 0. Общие правила работы (обязательные, до первого коммита)

1. **Лог изменений — `docs/MUTATIONS.md`.** Каждая рабочая сессия = запись `S<номер>` (текущий max S427): что изменено, файлы, вердикты гейтов. Без записи в MUTATIONS работа считается незавершённой.
2. **Протокол фикса багов — `docs/Правила Фикса БАГОВ.md`**: локализация Pipeline Object, causal topology, SSOT, ownership, contract. Грубые нарушения: правка чужого домена мимо его владельца, «лечим симптом».
3. **Табу миграций (ADR-O-426):** builtin-реестр `MigrationRunner` не трогать. Сторонние миграции — только через `register_migrations()`.
4. **Канон-хеш реплея:** новые поля событий/записей реплея либо входят в хеш осознанно, либо оформляются как §15.2-исключение (прецедент — `real_ts` в `_dlg_entry`, `task_scheduler.py`). Меняешь хеш — перепрогоняешь детерминизм.
5. **Доктрина D61 (ADR-O-425):** «отказа без паузы не существует». Никаких тихих деградаций LLM/каналов — только явный отказ, модаль или протоколированный фолбэк.
6. **Устав §1, Silent Failure Eradication:** запрещены `X if cond else None`, `getattr(X, "y", None)` без логирования, `in locals()/globals()`. Контролирует `scripts/lint_enigma_ast.py` (249 замечаний на срезе; advisory, бюджет noqa — 45).
7. **Не объявлять пункт закрытым по факту unit-тестов** (Письмо №18 Завещания, про BC-2/S425). Закрытие = гейт зелёный + запись в MUTATIONS + сверка с ROADMAP §0.2.
8. **Правило ТЗ:** исполненный ТЗ-файл удаляется из `docs/Почти Актуальные TZ/` (реестр хвостов §2.1 — прецедент).
9. **Ветвление:** Ветвь А (нарратив/память: NL, DLG, MEM, BC) и Ветвь Б (COV, контент, CCH) — см. `docs/WORK_ORDER_TWO_BRANCHES.md`. Этапы 1–2 — общий фундамент.
10. **Каждый этап заканчивается прогоном:** `ruff check backend/ frontend/` (0 находок) и `cd backend && python -m pytest tests/ --tb=short`. Зелёный CI — предусловие перехода к следующему этапу.

---

## Порядок выполнения (карта этапов)

| Порядок | Что делать | Ключевой результат | Гейт перехода |
|---|---|---|---|
| 1 | Этап 2: шаги 2.9 → 2.5 → 2.2 → 2.8 → 2.10 → 2.11 | реплика доходит или честно отказывает | IPT с LLM зелёный |
| 2 | Шаг 10.1: только V-MEM-01 и V-LUCY-01 | красные маяки цели | оба xfail с причиной |
| 3 | Этап 4: шаги 4.0 → 4.2 → 4.3 → 4.4 | память знает время | V-MEM-01 XPASS |
| 4 | Шаг 5.1 | NPC отвечает из памяти | recall попадает в промпт |
| 5 | Шаг 3.1 | адресованный вопрос получает ответ | V-LUCY-01 XPASS + ручной ритуал |
| 6 | Шаги 5.2, 3.2, 3.3 | состояние, беседа 5+ ходов, составные команды | гейты этапов 3 и 5 |
| заморожено | Этапы 6–9, остальной этап 10 | — | открыть после «Люси-теста» |

Номера этапов ниже сохранены, меняется только очередность.

---

## Этап 1. Зелёный CI (~1 час)

**Цель:** `ruff check` — 0 находок; джобы `static-analysis`, `test`, `e2e-canary` в `.github/workflows/` зелёные.

### Шаг 1.1. ghost_reaper — вернуть или убрать

`scripts/ghost_reaper.py` в репозитории **отсутствует** (восстановить из истории git нельзя — файл удалён целиком). Живые вызовы — 4 места в 3 тестах, все обёрнуты в `try/except Exception` (ModuleNotFoundError тесты не роняет, но даёт шум `KILLER_SPIRIT FAULT`):

- `backend/tests/IPT.py:57` и `:3010` — `from scripts.ghost_reaper import reap as _reap`
- `backend/tests/gameplay/test_butterfly_b4_verified_belief.py:642` (блок внутри теста, начало :636)
- `backend/tests/micro/test_cch8_character_debug_runtime_fields.py:106`

Выбор (по заданию — любой из двух):

- **Вариант А — вернуть файл.** Контракт восстановим по `docs/audits/LLM_RUNTIME_ЭТАП2_IMPACT.md` (история S415/S416/S418 в `docs/MUTATIONS.md`): публичная `reap(dry_run: bool = False) -> dict` с ключами `{"killed": [...], "spared": [...], "fault": [...]}`; внутри `_reap_orphans()` + `_has_active_clients(port)` через `psutil.net_connections(kind="tcp")`; «трёхуровневая identity-проверка» перед kill; убивает осиротевшие `llama-server` (:8181) и `uvicorn` (:8000), при живых клиентах пишет `[KILLER_SPIRIT] SPARE ...`. `psutil==6.0.0` уже в `backend/requirements.txt`. Брать, если локальная разработка на Windows с ручным запуском llama-server сохраняется (гигиена процессов между прогонами).
- **Вариант Б — убрать вызовы.** Удалить все 4 try-блока целиком. Тесты уже имеют opt-out env (`IPT_NO_REAPER=1`, `B4_NO_REAPER=1` — `ADR-O-408_IMPACT.md:34`), поэтому удаление не меняет семантики проверок. Брать, если reaper на CI бесполезен (GitHub-раннеры не держат llama-server).

Рекомендация: вариант Б для скорости + отдельная задача на восстановление reaper в ветке Б, если гигиена процессов понадобится.

### Шаг 1.2. ruff F402 — `frontend/game_screen.py:409`

Импорт `from i18n import t` — строка 43 (36 использований `t(...)` по файлу). Переменная цикла затеняет импорт:

```python
409:        for t in traversals:          # F402
410:            if t.get("npc_id") == npc_id:
411:                trav = t
```

Фикс: переименовать переменную цикла `t` → `entry` в строках 409–411. Импорт не трогать. `# noqa: F402` — не вариант (замусоривает).

### Шаг 1.3. ruff F402 — бенчмарк

Файл: `backend/tests/LLM Benchmark/ENIGMA_LLM_COMPREHENSIVE_BENCHMARK.py` (путь с пробелом — экранировать в шелле).

- Импорт: `:131` `from dataclasses import dataclass, field, asdict` — `field` фактически не используется.
- Нарушение: `:5470` `for field in ev["require_anchor_fields"]:` затеняет импорт (использования `field` в :5470, :5473, :5476, :5479).

Фикс (чище): убрать `field` из импорта `:131`. Альтернатива: переименовать переменную цикла `field` → `anchor_field` в :5470–5479.

### Шаг 1.4. Скрытые поломки CI (без них «зелёным» не станет)

Проверено фактическим прогоном: `ruff check backend/ frontend/` даёт ровно 2 ошибки (обе — шаги 1.2–1.3). Но падают ещё две джобы:

1. **`ci.yml`, джоба `e2e-canary`:** вызывается `python scripts/test_full_playthrough_end_screen_non_empty.py` — **файла нет** (скрипт мигрирован в `backend/tests/canary/test_full_playthrough.py`, тест `test_full_playthrough_end_screen_non_empty(mvp_controller)` на строке 32). Обновить шаг воркфлоу на pytest-прогон canary-файла (см. прецедент `docs/Правила Фикса БАГОВ.md:598`).
2. **`test.yml` (полный pytest):** collection error в `backend/tests/micro/test_cch8_character_debug_runtime_fields.py:49` — захардкожен Windows-путь venv `_VENV_PY = _BACKEND.parent / ".venv" / "Scripts" / "python.exe"`, `subprocess.Popen` на Linux кидает `FileNotFoundError` ещё до строки 106. Фикс: OS-зависимый путь (`sys.executable` либо `.venv/Scripts/python.exe` на Windows / `.venv/bin/python` на POSIX) или гейт по `sys.platform`.

### Проверка этапа

```bash
ruff check backend/ frontend/            # 0 находок
python scripts/lint_enigma_ast.py        # advisory, 249 — не растёт
cd backend && python -m pytest tests/ --tb=short   # collection без ошибок
python backend/tests/IPT.py              # без "KILLER SPIRIT FAULT"
```

Приёмка: джобы `static-analysis`, `test`, `e2e-canary` зелёные; шум reaper отсутствует.

---

## Этап 2. Цепочка «реплика NPC → игрок»

**Источник:** `docs/Тесты причинности ТЗ/Задачи сегодняшнего дня/ИНСТРУКЦИЯ_ФИКС_ДИАЛОГОВАЯ_СИСТЕМА.md` (631 строка). Реестры считают закрытыми 4/11 (F1, F2 частично, F7, F8 — `EDINYJ_REESTR_OTKRYTYKh_KhVOSTOV_1.md` §2.8). **Сверка с кодом V.0.5.4.8.2:** F1 закрыт (stale-SQ гейт, `npc_dialogue_subscriber.py:336-339`); F2 частично (stream_turn «done»-снапшот `game_loop.py:2697-2710` всё ещё без инжекта полей презентации); F7 закрыт лишь наполовину (информационная карточка вместо fail-fast); F8 — основное закрыто, хвост открыт. Бесспорно открытых в вашем списке: F9, F5, F6, F3, F4 — берём в порядке **F9 → F7 → F5 → F6 → F8 → F3 → F4**.

Сквозная цепочка (для навигации): игрок → `game_loop.stream_turn` → TopicExtractor (`tick_orchestrator.py:2272-2358`, тема `ответить: <текст>`) → DecisionHub (TALK) → TaskScheduler → DialogueQueue → SpeechScheduler → `DialogueExecutor.execute` (LLM) → `DialogueMaterializer` → outbox/drain (`task_scheduler.py:328-364`, здесь пишется `_recent_dialogues`) → `NpcDialogueSubscriber` (журнал+STM+отношения) → снапшот/облака (`narrative_projector.py`).

### Шаг 2.1. F9 — каузальное окно связности (первым)

**Дефект.** Адресат строит тему `f"ответить: {_text}"` из `get_recent_dialogues()` (`tick_orchestrator.py:2337-2358`), но запись попадает в `_recent_dialogues` только в дренаже воркера, и её `timestamp` — это game-time **сабмита** в пул (`task_scheduler.py`, `_dlg_entry`: `"timestamp": _game_time`). TTL-фильтр (`:400-401`, `_RECENT_TTL_GAME_SEC` = 120 game-сек = 12 тиков) выметает запись от сабмита. LLM отвечает 3–30 с wall (таймаут 30 с: `config.py:102`, `dialogue_executor.py:29` `_L_TIMEOUT_SEC`, abort-таймер `:195`) при idle-интервале 500 мс (`frontend/constants.py:19-21`) — латентность съедает 6–60 тиков; пейсинг SpeechScheduler (120 game-сек между репликами одного спикера, `speech_scheduler.py:27,92`) закрывает окно гарантированно. Итог: при медленной LLM адресат теряет тему ответа.

**Правка:**
1. В `drain_task_worker_outbox` и `_dlg_entry` (`backend/app/services/game_loop/task_scheduler.py`) добавить поле `arrival_game_time` — game-time фактического прибытия реплики в дренаж.
2. TTL-фильтр `:400-401` — по `max(timestamp, arrival_game_time)`.
3. В `decision_hub.py:2136-2138` (`pending_response_target`): добавить буст utility для TALK (+0.25), когда у NPC есть адресат ответа и тема «ответить:» — прецедент бустов D8.
4. `speech_scheduler.py:23-29` — актуализировать комментарии (утверждают «1 тик = 60 game-сек», фактически `GAME_TICK_INTERVAL_SECONDS = 10`, `constants.py:173`). Значения 120/600/240 не менять — они в канон-хеше реплеев; только комментарии.
5. Канон-хеш не трогаем: `arrival_game_time` оформить как §15.2-исключение по прецеденту `real_ts`.

**Приёмка:** тест с искусственной латентностью LLM ≥ 6 с — адресат всё ещё отвечает на тему игрока, а не по агенде; `grep -c "journal SKIP" logs/…` → 0; IPT зелёный.

### Шаг 2.2. F7 — честная остановка без LLM (D61)

**Дефект.** `game_launcher.py:295-302`: `except Exception` вокруг `ensure_llm(label="game", pinned=True)` → печать «✗ LLM недоступна», `_LLM_DIAG["reason"]="broker_error"`, `return None` — запуск продолжается; карточка `:611-612` сообщает «Игра продолжится без AI-диалогов NPC» (реализация `_draw_llm_diag_screen` `:201-243`); ожидание `/health` fail-open до 900 с (`:584-588`). Это прямое нарушение D61 (ADR-O-425). Внутриигровой контур D61 уже есть: `frontend/llm_outage_ui.py` (модаль «Перезапустить | Выйти»), подключён в `frontend/game_screen.py:609-625` через `/api/llm/outage` (`backend/app/api/routes.py:376`) — но лаунчер им не пользуется. Env-гейта `ENIGMA_ALLOW_NO_LLM` в коде нет вообще.

**Правка:**
1. В `game_launcher.py:295-302` заменить тихий `return None` на явное ветвление: модаль D61 (переиспользовать `llm_outage_ui.py`) либо выход.
2. Добавить env `ENIGMA_ALLOW_NO_LLM=1` — единственный легальный тихий старт, для development/CI.
3. Прецедент проверки: `backend/tests/sandbox/SUPERBOX/scenarios/d61_llm_outage_doctrine_test.py`.
4. Путь `model_missing` (`:284-290`, экран настроек LLM в `main() :815-816`) не трогать — он уже честный.

**Приёмка:** запуск без брокера → модаль, а не тихий старт; с `ENIGMA_ALLOW_NO_LLM=1` — старт с явным предупреждением; SUPERBOX-сценарий D61 зелёный.

### Шаг 2.3. F5 — честный терминал тихого дропа в DialogueQueue

**Дефект.** `backend/app/services/execution/dialogue_queue.py:157-161`: немое `continue` при не-строчном `speaker_id` — задача исчезает без следа.

**Правка:** перед `continue` — `logger.error(f"[DLG_QUEUE] malformed task dropped: {candidate}")` и счётчик `self._malformed_dropped += 1` (кормит инвариант INV-DIALOGUE-SCHEDULER-FAIL).

### Шаг 2.4. F6 — отказ материализатора ≠ success

**Дефект.** `backend/app/services/game_loop/task_scheduler.py:905-906`: `COMPLETED` записывается **до** материализатора; при падении `materialize()` — только `logger.error` и `events = []` (`:919-923`), артефакт остаётся успешным, ни `NPC_SPOKE`, ни `_dlg_entry`, ни записи журнала. Симметрично ветка «No materializer» (`:924-926`).

**Правка:** в except-ветке — `self._record_task_outcome(task.owner_id, "FAILED", fail_reason="materializer_crash")` + `continue`; симметрично для отсутствующего материализатора. Учесть: воркер не публикует события (ADR-O-399), терминальное состояние пишется через outcome-механизм.

### Шаг 2.5. F8 — хвост: пословный `_check_forbidden`

Основное закрыто: fallback не публикуется как речь NPC (`dialogue_executor.py:1425-1426` — тишина вместо «Ничего не произошло.»), один ретрай с усиленной директивой (`:1312-1374`). Хвост: `_check_forbidden` (`response_validator.py`) сравнивает с речью NPC слова **самого правила**.

**Дефект текущей правки.** «Я не буду описывать их действия» бракуется правилом «описывать действия за других», хотя нарушения нет. Правило — инструкция для промпта, а не признак нарушения. Основы, обрезанные на 2 буквы, — ручная морфология.

**Правка:**
1. Правила-инструкции остаются только в промпте.
2. Для правил, которые нужно проверять кодом, контракт хранит отдельные данные `violation_markers` (что именно в речи является нарушением). Правило без маркеров не проверяется.
3. Если нужно сравнение слов — леммы через `pymorphy3` (уже в requirements).

**Приёмка:** тест «фраза с отказом описывать действия проходит», тест «реплика с маркером нарушения бракуется».

### Шаг 2.6. F3 — единая мембрана слышимости облаков

**Дефект.** `backend/app/services/perception/narrative_projector.py` — хардкод-радиусы `PERCEPTION_CLEAR_RADIUS=5.0 / PARTIAL=10.0 / MAX=15.0`; SSOT-лестница `exposure_radius()` (`backend/app/domain/communication.py:26-40`: secret 1.5 / whisper 3 / normal 6 / loud 10 / shout 15 / private 0) не импортируется; `"private"` маппится в WHISPER-облако (`_DELIVERY_MAP` `:20-27`); спикер вне позиций → dist=999 → clarity 0 → мусорное «*невнятно*» (`:57-75`); заглушки-реплики не фильтруются.

**Правка:** радиусы из `exposure_radius(exposure)`; `private` → skip; dist=999 (нет позиции) → skip; фильтр заглушек (маркер `"[Заглушка]"` из `dialogue_executor.py:181-183`).

### Шаг 2.7. F4 — event_id в кэш реплик

**Дефект.** `_dlg_entry` (`task_scheduler.py:949-965`) не несёт `event_id`; потребитель `narrative_projector.py:55` читает `d.get("event_id", "")  # Ожидаем event_id снаружи!` — всегда пусто. Без этого клик-облако не сшивается с журналом (ADR-O-409).

**Правка:** в `_dlg_entry` добавить `"event_id": str(getattr(_speech_event, "id", "") or "")`. Проверить канон-хеш реплея: при изменении хеша — оформить по прецеденту `real_ts` (§15.2-исключение) и перепрогнать детерминизм (`backend/tests/sandbox/SUPERBOX/`, drift).

### Шаг 2.8. Тихие отказы: `dialogue_executor.py` (28) + `npc_dialogue_subscriber.py` (25)

Проверено прогоном `python scripts/lint_enigma_ast.py` (из корня, обходит `backend/app`): всего 249 = 58×ENIGMA001 + 189×ENIGMA002 + 2×ENIGMA003. В двух диалоговых файлах — 53 из 249 (~21%; формулировка «почти половина» в задании — завышение, но это два крупнейших источника):
- `backend/app/services/execution/dialogue_executor.py` — 28: 1×ENIGMA001 (`:619`, тихая деградация имён в `_resolve_name_for`), 27×ENIGMA002 (типовые: `:720` гейт STM молча пропускает proposition; `:635` тихий пропуск воспоминаний; `:434-445` сброс давления диалога в 0.0 при любой ошибке; `:875-885` fail-open SECRET-GATE).
- `backend/app/services/events/npc_dialogue_subscriber.py` — 25: 2×ENIGMA001 (`:251` гейт F2, `:600` канал EAVESDROP отключается молча), 23×ENIGMA002 (самая плотная строка — `:308`, 5 находок в diagnostic-зонде).

**Правка (по прецеденту S324/S326, отдельным коммитом):** каждый случай — либо логирование первого вхождения, либо обоснованный `# noqa: ENIGMA00x` в бюджет (текущий парк 45 noqa; гейт пока advisory). Поведение не менять — только громкость. Существенные fail-open (SECRET-GATE `:875-885`, проглатывание `:675-676`, потеря STM `:783-784`) — пометить как кандидаты в fail-loud и решить отдельно с владельцем домена.

### Шаг 2.9. Канон-хеш не должен зависеть от скорости LLM (делать первым)

**Дефект.** `arrival_game_time` ставится в тик дренажа, а он зависит от длительности ответа LLM. Комментарий в `task_scheduler.py` называет поле детерминированным — это неверно. `drift_laboratory.py` исключает из хеша только `real_ts`. Это расходится с п.5 шага 2.1.

**Правка:**
1. `backend/tests/sandbox/SUPERBOX/drift_laboratory.py`: `_REALTIME_META_KEYS = {"real_ts", "arrival_game_time"}`.
2. Отдельным коммитом исправить комментарий в `task_scheduler.py`.

**Ограничение:** исключение поля не делает детерминированным сам момент появления реплики в кэше (а его читает TopicExtractor). Занести в реестр хвостов: «запись тика прибытия реплики как входа реплея».

**Приёмка:** drift/replay SUPERBOX без MISMATCH по этому полю.

### Шаг 2.10. Убрать временные зонды

Удалить `[E2E-WITNESS]` и `[E2E-WITNESS-0]` из `task_scheduler.py` после зелёного INV-DIALOGUE-E2E-LLM. До этого пометить: `TODO: временная заглушка, будет удалено после: зелёный INV-DIALOGUE-E2E-LLM`. Callback, логирующий падение future, оставить — это не зонд.

### Шаг 2.11. Долги учёта

Запись в `docs/MUTATIONS.md` по правкам F9–F4 и обновление `version.txt`.

### Проверка этапа

```bash
python scripts/lint_enigma_ast.py          # 249 → не выше 249-53+noqa
python backend/tests/IPT.py                # зелёный, без FAULT-шума
cd backend && python -m pytest tests/test_emb1_speak_gate.py tests/gameplay/test_butterfly_b4_verified_belief.py -v
```

Приёмка: по чеклисту §7.2 инструкции F-листа (журнал без SKIP, IPT зелёный); ни одна реплика не теряется молча на всём пути; F9-тест с латентностью зелёный.

---

## Этап 3. NL-8b + DLG-2/3: каждый адресованный NPC получает ответ или уточнение

**Источники:** ROADMAP `docs/ENIGMA_ROADMAP_v4_12_WPS.md` §0.2 (Ступень 8), детализация NL-8b — §12.3 (строка ~2515), гейт GC-58 — §9.3b; DLG-2/3 — §3.6, гейты DLG-GC-02/03 — §9.3i.

### Шаг 3.1. NL-8b — Receptivity Contract («тотальность ответа»)

1. **Биндинг-валидатор** — расширение `ResponseValidator` (`backend/app/services/verbalization/response_validator.py`): ответ обязан отражать акт адресации — на вопрос об имени NPC называет имя, на «что делаешь?» — текущую активность (источник активности — state/текущая задача DecisionHub).
2. **Арбитраж «ответ игроку > агенда»:** при конфликте пейсинга/агенды адресованное уточнение (N1 «не услышал, повтори», N2 переспрос по существу) выигрывает у молчания и у реплики по агенде. Точка — `decision_hub.py` (TALK-буст из шага 2.1 уже создал основу; добавить правило приоритета).
3. **Метрика NL-DEAF** с атрибуцией по швам (кто проглотил: сцена/валидатор/пейсинг/LLM) — публикуется в IPT-сводке.
4. Скелет социальных скриптов и слоты — по §12.3.

### Шаг 3.2. DLG-2 — состояние беседы (5+ ходов)

1. `DialogueSession` (session-state: тема, открытые вопросы, факт знакомства) — хранить в контексте NPC-пары, персистентно между тиками; гвардия повторов (не здороваться повторно); анафора («он», «она») резолвится из контекста беседы и попадает в промпт.
2. Персистенция claims между беседами и тиками — через существующие сторы (`CrystallizedBeliefStore`, STM).
3. Гейт DLG-GC-02: беседа 5+ ходов — представление один раз, переспрос адресован, возврат к теме работает; через 50 тиков новая беседа открывается без повторного знакомства.

### Шаг 3.3. DLG-3 — составные команды

1. Multi-act декомпозиция в компрессоре входа игрока: команда из 3 действий → 3 semantic_acts, независимые slow-path ветки, порядок сохранён.
2. Гейт DLG-GC-03: ни одна часть команды не теряется (tail loss = дефект).

**Приёмка этапа:** DLG-GC-02, DLG-GC-03, GC-58 зелёные; маяки V-SYM-01, V-DLG-05 (этап 10) из красных стали XPASS → конвертированы в регрессионные тесты; ручной сценарий «3 вопроса подряд одному NPC — 3 связанных ответа».

---

## Этап 4. NL-1 + MEM-1: время в памяти

**Без этого этапы 5 и 6 строить не на чем.**
**Источники:** ROADMAP §0.2 (Ступень 8 NL-1, Ступень MEM), §16, чеклист NL-1 ~`:2457`; дефекты NL-D3, MEM-D1/D4/D9/D10, MEM-D2 (decay).

### Шаг 4.0. Одна ось времени (обязателен до 4.2)

**Дефект.** В проекте две несовместимые модели суток:

| Источник | Сутки |
|---|---|
| `Calendar` + `SECONDS_PER_DAY`, тик = `GAME_TICK_INTERVAL_SECONDS` = 10 с | 86 400 игровых секунд = 8640 тиков при масштабе 1 |
| `TemporalContext.game_day` = `tick // TICKS_PER_DAY` (24) | 240 игровых секунд |

`run_decay_if_needed` вызывается раз в 10 тиков с `game_days=1.0`: рабочая память стареет на сутки за 100 игровых секунд (в 864 раза быстрее календаря). Через несколько игровых часов «вчерашнего» у NPC не остаётся, и V-LUCY-01 в игре не пройдёт.

**Решение:** для памяти единственный источник времени — `game_time_seconds`. `TemporalContext.game_day` и `TICKS_PER_DAY` в памяти не использовать.

**Правка:** одна функция в домене времени `memory_day(game_time_seconds: int) -> int`, внутри — `age_math.day_offset(game_time_seconds, 0)` (та же ось, что у хроник: прошлое < 0, первый день кампании = 0).

**Ограничение:** верно, пока кампания стартует в нулевые сутки. Если есть кампании с другим стартом — остановиться и сначала ввести сохраняемый стартовый момент.

**Вне этапа (в реестр хвостов):** `TICKS_PER_DAY` используют также экономика и `TemporalEngine`.

### Шаг 4.1. Диагноз (уже зафиксирован в коде)

- `backend/app/services/memory/memory_manager.py:327` — `day=payload.get("day", 0)`: ни один продюсер не пишет day; у всех runtime-записей `day=0`. Долг канонизирован в `backend/app/models/causality_manifest.py:75-77` (`event_memory.day` = DEBT, authority NL-D3).
- Контраст: канон-сеялка датирует (`chronicle_seeder.py:166,179-185` — `day<0` по historical_age), рантайм — нет; `dm_scene_builder.py:156` пишет `EventContext(day=0)` всегда.
- Decay: `EventMemory.decayed(game_days=1.0)` (`backend/app/models/npc_state.py:244-267`), `run_decay_if_needed(game_days=1.0)` (`memory_manager.py:800-826`), боевой вызов без аргумента (`backend/app/services/phases/memory.py:111`); при `DECAY_EVERY=10` и `TICKS_PER_DAY=24` (`constants.py:156-157`) календарь ускорен в 2.4× (MEM-D2).
- В схеме `event_memories` (`sqlite_store.py:153`, `:231`) нет `event_id`/`tick`. Колонка `day` уже есть.

### Шаг 4.2. Миграция — только через `register_migrations`

`backend/app/services/state/migration_runner.py`:
- `:541-543` — слот уже зарезервирован комментарием: «Сторонние миграции (S1: ветвь А — event_memories NL-1/MEM-1 — через register_migrations, БЕЗ правки раннера; табу ADR-O-426). `_EXTERNAL_SPECS: list[MigrationSpec] = []`».
- `:606-631` — `register_migrations(*specs)`: ограничения — `from_version >= 1`, уникальность `(store_id, from_version)`, после append — полный `validate_registry()`.
- Образец спеки: `_MEMORY_SPEC_V2` (`:264`, `ALTER TABLE event_memories ADD COLUMN secret_id`). Текущий HEAD для `enigma_memory` = 2 (`_BUILTIN_REGISTRY :517-539`).

Написать `MigrationSpec` (from_version=2): добавить в `event_memories` только колонки `event_id` и `tick` (`day` уже есть, второй столбец `game_day` стал бы дублем SSOT); бэкфилл старых строк безопасными дефолтами; зарегистрировать через `register_migrations()` из модуля ветви А (не правя раннер). Тесты — расширить `backend/tests/micro/test_migration_runner.py`; приёмка — старый сейв стартует без ошибок, схема мигрирует один раз, повторный старт идемпотентен (`run_startup_migrations :879`).

### Шаг 4.3. Write-path: время и identity

1. В `MemoryManager.apply()` (`memory_manager.py`, создание EventMemory ~`:327`) заполнять `day = memory_day(game_time_seconds)` (шаг 4.0) и `tick`. `game_time_seconds` и `tick` передавать в apply-контракт явно.
2. `event_id` на memory-пути через EventBus-identity (MEM-D4).
3. `mem_id` без md5-каннибализации одинакового контента (`memory_manager.py:374-388` — сейчас `f"{event.id}:{npc_id}:{digest}"`, идентичный контент схлопывается, MEM-D9).
4. Перспектива наблюдателя и канал/provenance (MEM-D10 — сейчас спикер, слушатель и свидетель получают идентичный текст).

### Шаг 4.4. Read-path и decay

1. Read-path за пределами top-10 (NL-D10): тематическая bounded-выборка; `load_event_memories` уже есть (`sqlite_store.py:498`), потолок кэша — `NARRATIVE_CACHE_MAX = 10` (`constants.py:66`).
2. Decay по календарю: `game_days = (game_time_seconds - время_прошлого_decay) / SECONDS_PER_DAY`; убрать дефолт 1.0. Первый вызов после запуска только запоминает точку отсчёта и память не старит. Мёртвый дубль `working_memory_tick.py:164-167` не трогать (тикет Ф8) либо удалить по вердикту.
3. Тесты: `backend/tests/test_decay_game_days_stage8.py`, `backend/tests/test_phase_a_memory_fixes.py` — расширить на «тик прошёл → day/decay изменились».

**Приёмка:** новые записи имеют `tick` и `day = memory_day(...)`; после сдвига на ≥ 86 400 игровых секунд новая запись получает `day ≥ 1` (V-MEM-01 XPASS); за одни игровые сутки decay суммарно равен `game_days = 1.0`; старый сейв мигрирует.

---

## Этап 5. NL-3 + NL-4: NPC отвечает из памяти и состояния

**Источники:** ROADMAP §0.2 (NL-3, NL-4), дефекты NL-D1, NL-D2, NL-D5, NL-D6; контракт `architecture/verbalization.yaml`.

### Шаг 5.1. Оживить мёртвый канал VerbalizationContext (NL-3, дефект NL-D1)

Состояние канала (проверено грепом — потребителей полей recall — 0):
- DTO: `backend/app/services/verbalization/verbalization_context.py:34-84` — поля `narrative_hints`, `recalled_facts`, `suppressed_secrets`, `stm_buffer`, `npc_npc_context`, `is_explain_mode`.
- Наполнение живо: `build_verbalization_context` (`backend/app/services/npc/npc_tick_pipeline.py:1743-1827`) реально вызывает `memory_manager.recall(...)` (`:1784-1792`; recall — `memory_manager.py:555-609`, limit=3) и собирает контекст.
- Потребление мертво: единственный читатель `post_decision.py:212-222` → `:224-239` берёт из контекста только статику (имя, backstory ≤200 симв., voice_profile, author_notes, emotional_nuance, can_speak/can_move). Recall-поля не читает никто. Промпт LLM собирает сам `dialogue_executor.py:675-731` (тема `:675`, beliefs `:678-692`, npc_npc_context из DialogueRequest `:694-705` — отдельный канал T-04, STM-блок `:707-731`).

**Правка:**
1. Тему вопроса игрока (`topic_extractor.py:74-85` уже детектирует «биография», «самочувствие») соединить с выборкой памяти: вопрос → `recall()` по теме → `recalled_facts` в промпт DM (в точку сборки `dialogue_executor.py`, не плодя дубль — единая точка сборки).
2. SUBJ-индекс «о ком вопрос» (обращение по имени) — влияет на выборку памяти и адресата.
3. Бюджет K-записей в промпт (K≤5, защиты от раздувания).
4. NL-D6: тема «биография» детектируется, но контент биографии не подгружается — тянуть из биографий/хроник (готовится этапом 9), пока fallback на backstory.
5. NL-D5: `PLAYER_ASKS_WHY` объявлен в `event_types.py`, издателя нет; `_explain_mode` (`decision_hub.py:2030`) мёртв — завести издателя и включить `is_explain_mode` в VerbalizationContext.

### Шаг 5.2. Вербализация состояния (NL-4, дефект NL-D2)

1. `StateInterpreter` (`backend/app/services/verbalization/state_interpreter.py:215` — `interpret()`, `:315` `derive_can_speak`, `:327` `derive_can_move`) — слепок состояния (affect/PK/body-оси/drives, `temporary_drives.reason/intent/life_project_state`) → Python-слова в промпт.
2. Починить `generate_emotional_nuance` (`verbalization_context.py:96-151`): читает `getattr(state, "dominant_drive"/"redirect_magnitude")` — таких полей в NPCState нет (DecisionHub держит их в `self._last_*`), ветка всегда в fallback. Либо пробросить поля в state, либо читать из DecisionHub-снапшота.
3. Desires — по флаговому протоколу (F5-лаборатория → калибровка → прод), фолбэк — EffectiveDrives.

**Приёмка:** вопрос «что ты делал вчера?» — NPC отвечает событием из памяти (с датой из этапа 4); вопрос о самочувствии — слепком состояния, не общими словами; маяки V-DLG-01..04 XPASS; `NPC не телепаты` — ни одного факта, которого нет в памяти. Финальная точка этапа — сборный маяк **V-LUCY-01 «Что ты делала, пока меня не было?»** (спецификация — Шаг 10.1): именно здесь его механика (время + выборка + адресованность) собирается в целое, XPASS ожидается по закрытии этого этапа.

---

## Этап 6. Цепочка «вывод → ожидание → решение → ошибка предсказания» (заморожен)

При открытии разбить пункты 6.2.1–6.2.5 на отдельные шаги под флагом `BC2_ENABLED=OFF`; включать флаг только после диф-теста 6.3.

**Источники:** ROADMAP §0.2 (Ступень 4), §3.5 (BC-2/BC-3), MEM-8 (`:417`), дефекты MEM-D23/D26/D27, EPI-D3; инфраструктурный вердикт S425 (`docs/MUTATIONS.md:695`). Важно: S425 — номер сессии MUTATIONS, не ADR-O-425 (ADR-O-425 — доктрина LLM-устойчивости).

### Шаг 6.1. Что уже готово (BC-2, инфраструктура закрыта 2026-11-13, S425)

- DTO: `backend/app/domain/expectations.py` (ExpectationPredicate — MVP-предикаты `MAY_CAUSE_PHYSICAL_HARM`, `MAY_USE_FORCE_IN_CONFLICT`; ExpectationRecord — per-agent RAM, round-trip через `scene_state["expectations"]`, собственная SQLite запрещена).
- Store: `backend/app/services/npc/expectation_store.py:37` `ContextualExpectationStore` (RAM-SSOT, apply — единственный write-path).
- Bridge: `backend/app/services/npc/expectation_bridge.py:71` `conclusion_to_expectations` (pure reducer).
- Runtime: `backend/app/services/memory/expectation_runtime.py` — `bc2_enabled()` (`:16-26`, env `BC2_ENABLED`, default OFF = полный no-op), `run_expectation_formation_guarded()` (`:57-100`, Фаза 9).
- Wiring: `tick_orchestrator.py:164-177` (ленивые атрибуты), `:829` (pre-commit проекция), `:2898-2903` (formation сразу после BC-1); restore — `game_loop.py:890-907`.
- Тест: `backend/tests/test_bc2_expectation_layer.py` — 14/14.

### Шаг 6.2. Разрывы, которые закрываем одним куском

1. **BC-2 formation заблокирована:** `ExpectationContext` (`domain/expectations.py:93-116`) приходит со всеми сигналами None — в NPCState нет `physical_strength`, в L1Chronicle нет таксономии агрессии (blocker BC2-2). Добавить поля/источники, bridge начнёт производить записи.
2. **BC-2 → включение:** `BC2_ENABLED=ON` (ROLLOUT-PENDING, см. Письмо №18 Завещания — не объявлять закрытие по unit-тестам; включение = отдельный вердикт + SUPERBOX-прогон).
3. **BC-3:** DecisionHub читает ExpectationStore без специальных action-флагов (full-cell GC-04) и **пишет `expected_success`** — поле объявлено (`decision_hub.py:137`), никогда не заполнялось (MEM-D23/EPI-D3).
4. **Вызов ResolutionEngine после DecisionHub:** точка — `backend/app/services/npc/npc_tick_pipeline.py`, вызов `DecisionHub(...).compute(...)` на `:1183-1209`, интеграционный TODO-якорь `:1463-1465`: «Здесь будет вызов ResolutionEngine().resolve(...) и передача ResolutionOutcome в формирование TickMutation». Движок готов и спит (`resolution_engine.py:118` класс; `:134-199` `resolve(...)` → ResolutionOutcome; `:351-392` `apply_gap_learning()` не вызывается нигде; тикет P1.11 «слой спит»). Спящее поле-получатель: `state_applicator.py:251` `resolution_outcome`.
5. **Prediction error → память (MEM-8):** gap = actual − expected из ResolutionOutcome; `apply_gap_learning` пишет дельты стресса/трейтов; surprise-эмоция (`resolution_engine.py:302-343`) меняет важность/decay записи (зависит от этапа 4); per-source ожидания «что этот человек сделает» (`ExpectationStore` как StateApplicator-writer, MEM-D23). Соседний TODO `npc_tick_pipeline.py:620-622` — вычисление prediction_error.

### Шаг 6.3. Диф-тест приёмки

Сквозной: NPC ожидает успех (`expected_success=0.8`) → действие не удаётся → зафиксированы: (а) `prediction_error > 0`; (б) surprise-эмоция; (в) обновление памяти (важность/decay); (г) следующее решение иное. Плюс `test_r2_r5_math.py` зелёный, `test_bc2_expectation_layer.py` остаётся 14/14, детерминизм SUPERBOX drift/replay не сломан (KernelRNG в `resolve` уже используется).

---

## Этап 7. COV-7: MVP-персистенция эпистемики + COV-3: ConsumptionResolver

**Источники:** ROADMAP §0.2 (Ступень COV), §17, дефекты COV-D41/EPI-D6, COV-D1; гейты COV-GC-08, COV-GC-05.

### Шаг 7.1. COV-7 — рестарт стирает детективный цикл

**Дефект.** `backend/app/services/social/mvp_tavern_controller.py:50-69`: `ObservationLog`, `PlayerBeliefModel`, `SocialFabricTracker`, `FateTracker`, `FactionAlignmentTracker`, `DilemmaEngine`, `CognitiveDissonanceTracker`, `PlayerEpistemicState` — всё создаётся в RAM и не попадает в снапшот сцены. Рестарт = потеря всего детективного цикла игрока.

**Правка:**
1. Выбрать уровень: MVP-сторы сериализуются в `scene_state` (round-trip) — прецедент restore ожиданий `game_loop.py:890-907`; либо прямой путь через `SqlitePersistenceAdapter` (`backend/app/services/state/sqlite_persistence_adapter.py:39`, таблица `state_kv`, `enigma_runtime.db`) — но только если снапшот сцены не подходит по объёму (правило ExpectationRecord: per-agent RAM, round-trip через сцену).
2. `scene_state_manager.py` (`:293`, `:761`, `:1560`) — точки включения в атомарный коммит `atomic_commit_all` (`persistence_port.py:61`).
3. Приёмка COV-GC-08: рестарт процесса сохраняет наблюдения/убеждения/проверенные секреты игрока; e2e: найти 2–3 секрета → перезапустить → уровни (`levels`) на месте.

### Шаг 7.2. COV-3 — еда не снимает голод

**Дефект.** `ConsumptionResolver` не существует (упоминание-обязательство: `backend/app/services/economy/need_engine.py:114-115` — «Вызов вручную через ConsumptionResolver если NPC решает поесть»). Авто-удовлетворение отключено; FOOD снимается только строковым матчем активности (`_ACTIVITY_TO_NEED :77-83`, подстрочный матч `:106-109`). Голод растёт и никогда не снимается едой каузально.

**Правка:**
1. ADR-вердикт + реализация `ConsumptionResolver` в экономическом домене: приём пищи — это решение NPC (не рефлекс), резолвер применяет каузальное снятие FOOD по совершённому действию с предметом еды.
2. Гейт COV-GC-05: «NPC ест — голод снимается каузально (не строковым матчем активности)»; маяк V-COV-01 («еда причинно облегчает голод») — целевой тест уже спроектирован в §24.
3. WORK-контур остаётся за флагом `WORK_ENABLED` (default OFF, `work_orders.py:20,45,69`) — разворачивать после COV-3, не раньше.
4. Контекст для вердикта: текущий субститут — activity-терминал в LifeEngine (`life_engine.py:1481-1514`, `_tick_needs`, флаг `_living_activity_owns_needs`).

**Приёмка:** маяк V-COV-01 XPASS; тест «съел → сыт» зелёный; рестарт не стирает эпистемику (COV-GC-08).

---

## Этап 8. «Реакции на общение»: TZ SOC-1, VIS-1, VIS-2, EMB-1

**Источники:** `docs/Тесты причинности ТЗ/Задачи сегодняшнего дня/Реакции на общение/` (4 ТЗ + `AUDIT_DIRECT_DIALOGUE_INTEGRITY.md`).
**Предусловие владельца:** начинать только после стабильного этапа 2.
**Жёсткий порядок (из ТЗ):** EMB-1 → VIS-1 → VIS-2 → SOC-1. SOC-1 Э2 запрещён до зелёных EMB-1/VIS-1/VIS-2.

### Шаг 8.1. EMB-1 «Телесность общения: намерение → тело → слово»

Уже в коде: **E1.1 SPEAK-GATE** (закрыт) — `task_scheduler.py:228-256` `_owner_cannot_speak()` («True только при доказанной неспособности тела говорить»), гейты в `dialogue_executor.py:138-139`, `response_validator.py:130-131`, сериализация в `post_decision.py:183-186`, тест `backend/tests/test_emb1_speak_gate.py`.
Осталось: **E1.2 SpeechWindup** (тип `SPEECH_WINDUP` в event_types отсутствует — завести), **E1.3 BodyEnvelope** (`body_marker_selector.py` — тело с характером), Этапы 2–4 конвейера `INTEND → SPEAK-GATE → ATTEMPT → BODY → WORDS → WITNESS → LISTENER → MEMORY`. Целевые симптомы из ТЗ: «бестелесная речь», «тень продолжает говорить», «одинаковые тела».

### Шаг 8.2. VIS-1 «Жёлтая строка над NPC: видимые реакции свидетелей»

1. Backend: сущности `WitnessReaction` + `get_reaction_ledger().record(...)` не существуют (греп: 0) — создать. Точка вставки: цикл `for npc_id in perceiving_ids` в `backend/app/services/events/reaction_subscriber.py` (~`:328`), после `modifier = _compute_reaction_modifier(...)` (`:337`); условие — свидетель видел событие и `npc_id != target_id`.
2. Детерминизм порядка свидетелей: ReactionPriority удалён (P1.10, мёртвый) — если нужна сортировка, писать заново (Эпоха 7), иначе порядок итерации.
3. `witness_reaction_verbalizer.py` (отсутствует в `backend/app/services/verbalization/`) — детерминированный литературный словник (без LLM).
4. Frontend: жёлтая строка над NPC, литературно, не цифрами; гигиена восприятия (только то, что игрок мог увидеть).

### Шаг 8.3. VIS-2 «Адресованные реакции + телепатия разработчика»

1. `WitnessAppraisal` (роль/знание/валентность, включая позитивную — «одобрил арест») до дельт фазы 8.
2. Dev-оверлей «Эмпатия» — `EMPATHY_MANIFEST` по прецеденту `DEBUG_MANIFEST` (см. этап 9): «→ игрок: страх +34, доверие −12».
3. База готова: `RelationshipStore` (направленные trust/fear/debt/respect/attraction), `CrystallizedBeliefStore`, `resolve_emotion_transition`.

### Шаг 8.4. TZ SOC-1 «От реакции — к мнению»

1. C1 `AttributedReaction` — эмоция с адресатом (участник@роль / событие / исход); нужен `EventFrame`/`AttributionStore` (отсутствуют).
2. C2 `Stance` — позиция свидетеля (наблюдаю / вмешаюсь / отойду / доложу), TTL, условия пересчёта → модификаторы DecisionHub.
3. Часть II (C4 Goal System) — **только проектирование, без кода**.
4. Перед SOC-1 Э2 — сверить предусловие: EMB-1, VIS-1, VIS-2 зелёные.

**Приёмка этапа:** конвейер EMB-1 (слово не рождается без тела), жёлтая строка над свидетелем-очевидцем, адресованные эмоции видны в dev-слое, Stance влияет на решения.

---

## Этап 9. Контент (COV-10, CCH-02, DEBUG_MANIFEST, UX-1..4)

### Шаг 9.1. COV-10: 6 → 22+ NPC

- Сейчас: 6 индивидов в `config/npc/individuals/` (`borko`, `goran`, `lusya`, `orm`, `shadow`, `tornin`) + 6 архетипов + 6 хроник в `config/npc/chronicles/`. Цель — 22+ (COV-D92: end-screen судьбы ссылаются на 22+).
- План расширения: приоритет — NPC, на которых ссылается end-screen и детективный цикл (MVP-таверна), остальные по мере контента. Каждый новый индивид = полный комплект (individual + chronicle + биография по формату CCH-02).
- Сопутствующее: `dilemmas.json`, last-words контент (сейчас 3/22+), спрайты.

### Шаг 9.2. Гейт CCH-02 «≥3 утверждённых биографий»

- Факт: 3 автобиографии уже лежат в `frontend/map_editor/autobiographies/` (`blacksmith_orm.txt`, `guard_borko.txt`, `maid_lusya.txt`) — порог RD-02-11 «≥3 биографий (`draft_source: human | llm_draft_reviewed`)» **практически достигнут**, но не в целевом формате.
- Целевой формат (ТЗ `docs/Почти Актуальные TZ/TZ_CCH-02_Biography_State_Audit.md`): `config/npc/autobiographies/<npc_id>.md` (каталог не существует — создать), YAML front-matter (`id, name, canon_version, author, draft_source, date_precision_policy`), полный комплект — 17 файлов, приёмка T-CCH-02-02.
- Порядок CCH-02-0…CCH-02-6 (ROADMAP ~`:2730`): автобиографии → PSYCH_EXTRACTION → ECR → аудит R/S/A/N → PSC → MechanismSpec → RP-1 (пилот — Люся). Извлечение механизмов — НЕ в этом треке (CCH-03).
- Старт CCH-02 — за Мастером; примечание реестра: целесообразно после USL-вердиктов (строка 7 МАЯК-таблицы WORK_ORDER).

### Шаг 9.3. DEBUG_MANIFEST в Workbench

- Определён: `frontend/ui_workbench/windows/debug_window.py:19-32` (`window_id="character_debugger"`, layer 4, `data_source` = `GET /chronicle/{campaign}/{npc}/debug`, хоткей F11, read-only рендер состояний KNOWN/NOT_AUTHORED/NOT_LOADED/INIT_ERROR).
- Не зарегистрирован: точка регистрации — `frontend/ui_workbench/workbench_screen.py:340-350` (`self.registry.register(JOURNAL_MANIFEST)` и далее WORLD_CLOCK, TIME_SCALE, OBSERVATIONS, INVENTORY, BOARD — добавить `self.registry.register(DEBUG_MANIFEST)`).
- Тикет P2 на файле: «0 импортов — вне ближайших фаз не подключать и не удалять без вердикта Мастера». Регистрация — и есть хвост CCH-4 (`ENIGMA_NPC_AUTHORING_INTEGRATION_v0_1.md:76,300,475`); backend-эндпоинт уже существует (`routes_chronicle.py`).
- После регистрации: проверить хоткей F11 не конфликтует, окно открывается по кнопке из списка окон Workbench.

### Шаг 9.4. UX-1..4 редактора хроник (ROADMAP §0.2, строки 302–305)

Редактор: `frontend/chronicle_editor/` (`chronicle_app.py` — ядро 3 панелей, F1/F2/Ctrl+G/F9/Shift+F9; `api.py`), вход из карты — `frontend/map_editor/chronicle/editor_screen.py`.

- **UX-1 F1-урок:** обучающий экран «написал → разобрал (Ctrl+G) → канонизировал (F9) → игра получила»; статусы `needs-confirmation / runtime-compatible / unknown-type`; что делать с «✗ не поняла».
- **UX-2 Визуализация статуса канона:** иконка «канон / черновик / нет хроники» + счётчик `needs-confirmation` на каждого NPC в списке.
- **UX-3 Путь «исправить непонятое»:** клик на «✗ не поняла» → подсветка фрагмента → кнопка «пере-декомпозировать с уточнением».
- **UX-4 Что сеется в игру:** после F9 дифф «в игру посеется: 5 EventMemory, 2 убеждения, 1 травма, 3 связи».
- Рядом (при наличии ресурса): UX-FIX-2..4 (ручная правка/удаление записей в ЛЕНТЕ, массовая резолюция белых пятен).

**Приёмка этапа:** гейт RD-02-11 достижим и достигнут в целевом формате; F11 открывает Character Debugger; UX-1..4 демонстрируются на реальной биографии Люси.

---

## Этап 10. Измерительная база: `backend/tests/vision/` + «17/17»

**Источники:** ROADMAP §24 «Vision Suite — исполняемый красный маяк» (строка ~3925), §24.1 стартовая десятка, гейты V-GC-INIT / V-GC-CLOSE-XX, §9.13; реестр хвостов §2.1.

### Шаг 10.1. Создать каталог и маяки §24 (xfail)

1. Создать `backend/tests/vision/` (сейчас не существует) + маркер `vision` в конфиге pytest.
2. Формат каждого маяка: `@pytest.mark.vision` + `@pytest.mark.xfail(strict=False, reason="ROADMAP: <ID>")`. Правило §24: «xfail без диагностического сообщения = ложный маяк (равносильно отсутствию теста)».
3. Стартовая десятка (§24.1), один файл на маяк:

| Маяк | Суть | Измеряет этап |
|------|------|---------------|
| V-SYM-01 | идентичная разборка реплики PLAYER vs NPC | 3 |
| V-DLG-01 | презентация состояния NPC без чисел | 5 |
| V-DLG-02 | не называет игрока по имени дважды | 3 |
| V-DLG-03 | реплика помнит контекст предыдущего тика | 3 |
| V-DLG-04 | тема адресована ситуации | 3 |
| V-DLG-05 | 3-action команда → 3 semantic_acts без tail loss | 3 (DLG-3) |
| V-MOT-01 | threat slice не может тихо no-op | 8 |
| V-MEM-01 | после ≥ 1 игровых суток у новой записи day ≥ 1 | 4 |
| V-LC-01 | idle event достигает renderer'а | 2 (F2-хвост) |
| V-COV-01 | еда причинно облегчает голод | 7 (COV-3) |

**Плюс одиннадцатая строка каталога — V-LUCY-01 «Люси-тест» (маяк-кандидат, предложен владельцем 2026-12-13 в этом документе).** Зарегистрировать при создании каталога наряду с десяткой §24.1 — это ручная инстанция главного вертикального теста проекта и финальная точка Ориентира-1.

- **Сценарий:** игрок ~15–20 минут не общается с NPC (NPC в это время живёт: работает, говорит с другими, перемещается) → игрок подходит и спрашивает: **«Что ты делала, пока меня не было?»** → ответ собирается из реально произошедших событий, а не из заготовки.
- **Составной маяк:** XPASS возможен только когда одновременно зелёны время в памяти (V-MEM-01; Этап 4, Шаги 4.2–4.4), выборка памяти по теме вопроса (NL-3; Этап 5, Шаг 5.1) и адресованность ответа (NL-8b; Этап 3, Шаг 3.1). XPASS V-LUCY-01 = Ориентир-1 достигнут.
- **Автоматизированная версия** (MockProvider, LLM-вызовов нет) — ассерты на механику: (а) события периода отсутствия записаны в `event_memories` с верными `day` (шаг 4.0) и `tick`; (б) `recall()` по теме вопроса вернул их; (в) они попали в контекст промпта. Каноническая истина — контекст, не текст LLM (`LLM ≠ Canonical Truth`).
- **Файл:** `backend/tests/vision/test_v_lucy_01_living_memory.py` (по образцу `test_v_cov_01_eating_relief.py`, §24 ~строка 3948); формат стандартный: `@pytest.mark.vision` + `@pytest.mark.xfail(strict=False, reason="ROADMAP: V-LUCY-01")`.
- **Пилот:** Люся — `config/npc/individuals/lusya.json`, биография `frontend/map_editor/autobiographies/maid_lusya.txt`; она же пилот RP-1 в CCH-02 (Этап 9, Шаг 9.2).
- **Ручной ритуал владельца (найти этот пункт, когда время придёт):** после XPASS маяка запустить игру, прожить ~20 минут, задать Люсе вопрос. Ответ из реальных событий — записать вердикт в MUTATIONS: «Ориентир-1 закрыт». Именно этот тест — живое доказательство формулы «NPC живёт в своих словах».

4. Детерминизм: MockProvider (без LLM-вызовов), temp-saves, KernelRNG.
5. Гейт V-GC-INIT: каталог создан, 11 тестов (10 стартовых §24.1 + V-LUCY-01), `pytest -m vision` < 30 с.
6. Жизненный цикл: XPASS (strict=False) = сигнал конвертации маяка в регрессионный тест (§9.9) + запись в MUTATIONS (V-GC-CLOSE-XX). Счётчик «XPASS/11» — это и есть числовой прогресс этапов 3–7; публиковать его в IPT-сводке/отчёте сессии.

### Шаг 10.2. Сквозной тест «17/17» (§2.1 реестра хвостов)

Контекст: ТЗ `mvp_secret_tavern_dev_tz_p1_p11.md` исполнен на 11/11 (файл удалён по правилу «исполненный ТЗ = удалённый файл»); `truth_state` содержит 17 секретов (`test_p7_01_truth_state.py:30`, `test_end_screen_api.py:51`); среза `backend/tests/e2e/` не существует; canary `backend/tests/canary/test_full_playthrough.py` — без тиков. Реестр помечал хвост «опция, не блокер» — в этой инструкции владелец поднял его до обязательного измерителя.

1. Создать `backend/tests/e2e/test_17_of_17_playthrough.py` — оркестратор 17 сценариев детективного цикла (семантика «ТЗ P10» удалена вместе с файлом — восстановить по: truth_state (17 секретов), существующим тестам `test_p1_02…p7_06`, `test_mvp_tavern_integration.py`, canary-прогону, записям MUTATIONS).
2. Ожидаемый паспорт: «17/17 → EXIT → ENDGAME, score 170».
3. Проверки из §2.1: рестарт процесса сохраняет `levels`; `grep -r "16"` по коду end-screen чист.
4. Привязать к измеримой базе: прогон «17/17» + `pytest -m vision` в отчёте каждой сессии этапов 3–7.

### Проверка этапа

```bash
cd backend && python -m pytest tests/vision/ -m vision -v   # 11 xfail (10 стартовых §24.1 + V-LUCY-01), <30 с, 0 XPASS на старте
cd backend && python -m pytest tests/e2e/ -v               # 17/17 → EXIT → ENDGAME, score 170
```

---

## Сквозная приёмка (чек-лист владельца)

| # | Этап | Критерий «сделано» |
|---|------|--------------------|
| 1 | CI | ruff 0; джобы static-analysis / test / e2e-canary зелёные; reaper-шума нет |
| 2 | Диалог | IPT зелёный; журнал без SKIP; тест с латентностью LLM ≥ 6 с — адресат отвечает на тему; старт без LLM = модаль D61 (тихий старт только с `ENIGMA_ALLOW_NO_LLM=1`) |
| 3 | NL-8b/DLG | DLG-GC-02 (беседа 5+ ходов), DLG-GC-03 (3 действия → 3 акта), GC-58 (тотальность ответа) — зелёные; V-SYM-01, V-DLG-02..05 → XPASS |
| 4 | Время памяти | runtime-записи с календарным day и tick; decay по игровому времени; старый сейв мигрирует через `register_migrations`; V-MEM-01 → XPASS |
| 5 | Ответ из памяти | вопрос о прошлом — ответ событием из памяти; вопрос о состоянии — слепком; V-DLG-01, V-DLG-04 → XPASS; V-LUCY-01 «Люси-тест» → XPASS (механика Ориентира-1 собрана) |
| 6 | Предсказание | диф-тест «ожидание → отказ → prediction_error → surprise → память → новое решение» зелёный; `expected_success` пишется |
| 7 | Персистентность/экономика | COV-GC-08 (рестарт хранит детектив), COV-GC-05 (еда снимает голод каузально); V-COV-01 → XPASS |
| 8 | Реакции | EMB-1 конвейер (слово после тела), VIS-1 жёлтая строка, VIS-2 адресованные реакции/оверлей, SOC-1 Stance |
| 9 | Контент | ≥3 биографии в целевом формате (RD-02-11); ростер к 22+; F11 = Character Debugger; UX-1..4 в редакторе |
| 10 | Метрики | `pytest -m vision` — 11 маяков (10 стартовых + V-LUCY-01), счётчик XPASS растёт с этапами; «17/17 → EXIT → ENDGAME, score 170» |

**Главный вертикальный тест проекта (ROADMAP, канонический порядок):** человеческое описание → компиляция NPC → живёт → воспринимает → помнит → убеждения → хочет → решает → действует → меняет мир → помнит последствия → **отвечает игроку из собственной истории**. Его игровая, ручная инстанция — «Люси-тест» V-LUCY-01 (Шаг 10.1): первый вопрос живого игрока, на который NPC обязан ответить из собственной истории; XPASS маяка автоматически + ручной ритуал владельца = Ориентир-1 закрыт. Каждое решение на этапах 3–9 сверять с этим тестом и формулой Завещания №1: «NPC этой игры не могут передать то, чего не воспринимали» (Dialogue ≠ Memory; LLM ≠ Canonical Truth).

---

## Приложение. Карта ключевых файлов среза V.0.5.4.8.2

| Домен | Файлы |
|-------|-------|
| Реестры | `docs/ENIGMA_ROADMAP_v4_12_WPS.md` (§0.2 статусы, §3.5 BC, §3.6 DLG, §12.3 NL-8b, §16 MEM, §17 COV, §24 vision); `docs/Тесты причинности ТЗ/Задачи сегодняшнего дня/Чистим документацию/EDINYJ_REESTR_OTKRYTYKh_KhVOSTOV_1.md`; `docs/MUTATIONS.md`; `docs/WORK_ORDER_TWO_BRANCHES.md` |
| Диалог F-лист | `ИНСТРУКЦИЯ_ФИКС_ДИАЛОГОВАЯ_СИСТЕМА.md` (та же папка «Задачи сегодняшнего дня»); `backend/app/services/game_loop/task_scheduler.py`; `backend/app/services/execution/dialogue_queue.py`; `backend/app/services/execution/dialogue_executor.py`; `backend/app/services/events/npc_dialogue_subscriber.py`; `backend/app/services/narrative/narrative_projector.py`; `backend/app/services/game_loop/speech_scheduler.py`; `backend/app/services/npc/decision_hub.py` |
| Лаунчер/LLM | `game_launcher.py`; `frontend/llm_outage_ui.py`; `backend/app/api/routes.py` (`/api/llm/outage`); `config.py` (`llama_cpp_timeout_sec`) |
| Память | `backend/app/services/memory/memory_manager.py`; `backend/app/services/memory/sqlite_store.py`; `backend/app/services/state/migration_runner.py`; `backend/app/models/npc_state.py` (EventMemory); `backend/app/models/temporal.py`; `backend/app/services/phases/memory.py` |
| Вербализация | `backend/app/services/verbalization/verbalization_context.py`; `backend/app/services/verbalization/state_interpreter.py`; `backend/app/services/verbalization/response_validator.py`; `backend/app/services/npc/npc_tick_pipeline.py` (`build_verbalization_context`); `backend/app/services/phases/post_decision.py`; `backend/app/services/npc/topic_extractor.py` |
| Предсказание | `backend/app/services/npc/resolution_engine.py`; `backend/app/domain/expectations.py`; `backend/app/services/npc/expectation_store.py`; `backend/app/services/npc/expectation_bridge.py`; `backend/app/services/memory/expectation_runtime.py`; `backend/app/services/npc/state_applicator.py`; `backend/tests/test_bc2_expectation_layer.py`; `backend/tests/test_r2_r5_math.py` |
| MVP/экономика | `backend/app/services/social/mvp_tavern_controller.py`; `backend/app/services/scene_state_manager.py`; `backend/app/services/state/sqlite_persistence_adapter.py`; `backend/app/services/economy/need_engine.py`; `backend/app/services/economy/work_orders.py` |
| Реакции | `docs/Тесты причинности ТЗ/Задачи сегодняшнего дня/Реакции на общение/` (TZ_EMB-1, TZ_VIS-1, TZ_VIS-2, TZ_SOC-1, AUDIT_DIRECT_DIALOGUE_INTEGRITY); `backend/app/services/events/reaction_subscriber.py`; `backend/tests/test_emb1_speak_gate.py` |
| Контент/инструменты | `config/npc/individuals/`; `config/npc/chronicles/`; `frontend/map_editor/autobiographies/`; `docs/Почти Актуальные TZ/TZ_CCH-02_Biography_State_Audit.md`; `frontend/ui_workbench/` (`workbench_screen.py:340-350`, `windows/debug_window.py`); `frontend/chronicle_editor/` |
| Тесты/CI | `.github/workflows/ci.yml`, `test.yml`, `superbox.yml`; `backend/tests/IPT.py`; `backend/tests/canary/test_full_playthrough.py`; `backend/tests/micro/test_migration_runner.py`; `scripts/lint_enigma_ast.py`; `ruff.toml`; `backend/tests/sandbox/SUPERBOX/` |
