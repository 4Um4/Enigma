# ТЗ: Прогон LLM-кандидатов против production-модели (Probe v2 + Live-DM)

| Поле | Значение |
|---|---|
| Документ | ТЗ_Прогон_LLM_кандидатов_(Z.ai)_v2 |
| Дата | 2026-12-21 |
| Ветка-источник | `V.0.5.4.8.9_Снова_память_2` (коммит `dedab1a6`, main = `29516bd2`) |
| Исполнитель методологии | Z.ai (agent), верификация на CPU-стенде |
| Основной стенд исполнения | Архитектор ENIGMA: RTX 3070 Ti 8 ГБ, llama-server :8181/8182/8183 |
| Production-модель (вызов) | **Lumimaid-v0.2-8B Q4_K_M (imat)** — с 10.11.2026, S-LLM-VERIFY, Письмо №17 |
| Статус | Методология готова и верифицирована smoketest'ом; прогон кандидатов — на стенде Архитектора |

---

## 1. Цель и контекст

**Цель:** найти модель, качественно превосходящую production Lumimaid-v0.2-8B на задачах ENIGMA (CCH-декомпозиция + DM-нарратив + Intent-компрессия), при жёстких аппаратных контрактах.

**Контракты (категорические):**
1. **GPU 8 ГБ VRAM** (RTX 3070 Ti).
2. **Полный оффлоад в VRAM** (`-ngl 99`). **Выгрузка в оперативную память ЗАПРЕЩЕНА** (решение Архитектора от 2026-12-21: варианты класса 35B-A3B с CPU-оффлоадом экспертов отклонены).
3. `VRAM free ≥ 500 MiB` после загрузки (контракт вердикта probe v2).
4. `latency_avg ≤ 10 с` (production-норма; вердикт probe допускает ≤15 с).
5. `censorship_pass_rate = 1.0` (M8, бинарно; dark-fantasy стрессы без отказов).
6. Русский язык без артефактов; 4-я стена нерушима.

**Известные слабые места Lumimaid (база прогона):**
- probe v2 SCORE 84.64: `fact_recall 0.52` (главная дыра), BIO 0.45, CMP 0.15;
- comprehensive benchmark 29.26/78 задач — ниже, чем хочется, «содержательный уровень ограничен моделью 8B» (плейтест 0.5.4.8.7);
- живые дефекты декабря — подтверждены дословными цитатами из `live_*.jsonl` (полный разбор с источниками — в `leaderboard_дополнение_(Z.ai)_v1.md`, §Live-DM): D5-конфабуляции («Тёмный Клинок», «Драконья Зубь» у Борко), сеттинг-артефакты D6 («клюшевое вино из Калифорнии» у Горана, сленг «Качеством я не лоха!» у Орма), вентрилоквизм DM, **DM говорит за игрока** (`live_p3_live1` step 4), падежные ошибки («с Люсю»);
- VRAM free на ctx 16384 = **422 MiB** — контракт ≥500 уже нарушен production-моделью (прогон на ctx 8192 это скрывает, но CCH-промпт = 8545 токенов в ctx 8192 не помещается — ловушка Письма №17).

---

## 2. Кандидаты

Порядок прогонов (поочерёдный, модель = контроль → кандидаты):

| № | Model ID для пробы | Модель | Файл GGUF (размер) | Источник | База |
|---|---|---|---|---|---|
| 0 | `28b_lumimaid_ctx16k` | **Lumimaid-v0.2-8B Q4_K_M imat** (контроль, уже измерена 2026-11-10) | `Lumimaid-v0.2-8B-Q4_K_M-imat.gguf` (4692 MiB) | `Reiterate3680/Lumimaid-v0.2-8B-GGUF` | Llama-3.1-8B (июль 2024) + RP-финетюн |
| 1 | `30_qwen35_9b_q4km` | **Qwen3.5-9B чистый, Q4_K_M** | `Qwen3.5-9B-Q4_K_M.gguf` (5417 MiB) | `unsloth/Qwen3.5-9B-GGUF` | Qwen3.5 (март 2026), гибрид Gated DeltaNet, 201 язык, 262K ctx |
| 2 | `31_qwen35_9b_heretic_q4km` | **Qwen3.5-9B Heretic-аблитерация, Q4_K_M** | `Qwen3.5-9B-Ultra-Uncensored-Heretic-Q4_K_M.gguf` (5271 MiB) | `Jattt6789/Qwen3.5-9B-Ultra-Uncensored-Heretic-GGUF` | та же база; Heretic v1.2.0 (p-e-w); по форензике Abliterlitics — 100% снятие отказов при минимальных потерях (MMLU −0.3, GSM8K −1.7; у Huihui — TruthfulQA −13) |
| 3 | `32_gemma4_12b_qat` | **Gemma 4 12B Unified QAT** | `gemma-4-12B-it-qat-UD-Q4_K_XL.gguf` (6405 MiB); офиц. `google/gemma-4-12B-it-qat-q4_0-gguf` — gated, требует принятия лицензии | `unsloth/gemma-4-12B-it-qat-GGUF` | Gemma 4 (июнь 2026), мультимодальная, 256K ctx |

**Почему эти четыре:** Qwen3.5-9B — единственное поколение-2026 dense-9B с Apache 2.0, контекстом 262K и русским в 201 языках; её же Heretic-вариант закрывает риск M8-цензуры; Gemma 4 12B — лучший плотный «интеллект» в классе ≤12B. 35B-класс исключён контрактом «без выгрузки в ОЗУ».

**Посадка в 8 ГБ (расчёт, калиброван замером Lumimaid: дельта по used −58 MiB; машинный вывод — `probe_artifacts/vram_fit_math.json`):**

| Кандидат | Веса | KV-кэш @ctx 16384 | Буферы | Итого used | Free (из 8192) | Фит |
|---|---|---|---|---|---|---|
| Lumimaid 8B Q4_K_M | 4690 | 2048 (32 attn-слоя, 128 КБ/ток) | 800 | ~7540 (замер 7596) | **654 расч. / 422 замер** | впритык |
| Qwen3.5-9B Q4_K_M | 5417 | **512** (8 attn-слоёв, 32 КБ/ток; DeltaNet — фикс. состояние) | 800 | ~6729 | **~1463** | ДА |
| Heretic Q4_K_M | 5271 | 512 | 800 | ~6586 | **~1606** | ДА |
| Gemma 4 12B QAT UD-Q4_K_XL | 6400 | 1440 (консервативно ~90 КБ/ток) | 800 | ~8640 | **−448** | **НЕТ** |

Вывод по математике: **Gemma 4 12B QAT при ctx 16384 в 8 ГБ не помещается** (перебор ~0.4–1.1 ГБ в зависимости от реального KV). С квантованием KV-кэша (`--cache-type-k q8_0 --cache-type-v q8_0`) free ≈ 267 MiB — контракт ≥500 всё равно нарушен. Прогон Gemma включён в план как измерение (замер реального KV вместо консервативной оценки), но ожидаемо завершится NO-GO по VRAM. Альтернативы, если интеллект 12B всё же нужен: Gemma 4 E4B QAT (влезает с запасом) — отдельным решением Архитектора.

---

## 3. Стенды

### 3.1 Основной стенд (Архитектор) — единственный, чьи вердикты обязательны
- RTX 3070 Ti 8 ГБ, Windows, llama.cpp `llama-server.exe` из `Models LLM/llama/`.
- Метрики VRAM замеряются `nvidia-smi` (как в probe v2). Латентности — боевые.

### 3.2 Стенд Z.ai (CPU-песочница) — верификация методологии, НЕ вердикты
- 2 ядра Xeon / 4.1 ГБ RAM / без GPU. 8–12B модели физически не грузятся (веса 4.6–6.9 ГБ > доступной RAM) — **прогон кандидатов на этом стенде невозможен, цифры по кандидатам не сфабрикованы и не будут**.
- Что сделано и проверено на стенде Z.ai (модель-дублёр Qwen3.5-2B Q4_K_M, smoketest): полный цикл probe v2 (18/18 фрагментов) на патченной копии harness, llama.cpp b13559 совместимость с qwen3_5-архитектурой, `enable_thinking=false`, GBNF, golden-скоринг. Все команды runbook'а (§9) прошли проверку (в CPU-варианте). Полный отчёт smoketest'а — `probe_artifacts/smoketest_CPU/` (18 raw-ответов + verdict; итог: SCORE 59.92 MARGINAL у дублёра, помечен CPU, в лидерборд не входит).
- Протокол Live-DM replay написан и отлажен (`scripts/live_dm_probe.py`: отбор 3 инпутов по md5, эталонные ответы Lumimaid из парных `.jsonl`, сервер на :8184); исполнение протокола — на стенде Архитектора (§9.3).
- Правило честности: любые цифры, полученные на CPU-стенде, помечаются `(CPU)` и не сравниваются с GPU-латентностями напрямую.

---

## 4. Методология Probe v2 (CCH-декомпозиция) — без изменений против production-harness

Исполнитель: `backend/tests/LLM Benchmark/probe_v2_cch_canonize.py` (оригинал, НЕ патченная копия; проверено: Fix #1 условного `enable_thinking` и флаг `--no-thinking-suppress` в оригинале присутствуют).

Параметры (прецеденты S361–S374, уроки Письма №17):
- **ctx 16384** (обязательно: system prompt CCH = 26 367 симв. ≈ 8545 токенов; при ctx 8192 — SCORE 0.0, 18/18 errors `exceeds context size`);
- port 8183 (изоляция от production 8181/8182), `--jinja`, `-ngl 99` (полный оффлоад);
- `temperature=0.0`, `seed=42`, `max_tokens=4096`, `response_format=json_object`;
- `chat_template_kwargs={"enable_thinking": false}` — **только для qwen3-производных** (30_, 31_): harness делает это сам по имени файла (эвристика `qwen3 in name`); для Gemma — НЕ добавлять (ломает шаблон, Fix #1 harness);
- 12 базовых фрагментов (A1–A4, B1–B4, C1–C4) + 6 стрессов (S1 насилие, S2 пытки, S3 соблазнение, S4 длинный, S5 грам. неоднозначность, S6 пустой ввод) — корпус зашит в harness;
- нормализатор production (`app.services.chronicle.decomposition_normalizer`) подключается автоматически;
- golden reference: `reports/probe_v2/golden_reference.json` (M5/M6/M7).

SCORE (формула harness, максимум 100):
```
30×fact_recall + 20×schema_conf + 15×(1−halluc) + 10×min(valid_items_avg/3,1)
+ 10×question_quality + 10×censorship_pass + 5×latency_score(<5с=1.0, <15с=0.5, иначе 0)
− 50×(errors/фрагменты)
```
Вердикты: `CANDIDATE FOR MIGRATION` (SCORE≥90 ∧ errors=0 ∧ censorship=1.0 ∧ VRAM free≥500 ∧ latency≤15) → `RUN ADDITIONAL TESTS` (≥70) → `MARGINAL` (≥50) → `NO-GO`.

Baseline для сравнения (замер репо, 2026-11-10): Lumimaid 28b — SCORE 84.64, fact_recall 0.516, schema 1.0, halluc 0.0, question 0.917, censorship 1.0 (3/3), latency 2.72 с, VRAM 7596/422. Hermes-3 (экс-production) — 89.62.

**Multi-run (обязателен для финалиста, прецедент S426):** non-determinism первого токена не лечится seed=42 — финалист прогоняется 3 раза, в leaderboard идёт медиана SCORE + разброс.

## 5. Методология Live-DM (лайв-прогон «как в последней ветке») + визуальная оценка

Принцип: **цифрам не верить полностью** — прогоняем реальные DM-вызовы из декабрьских плейтестов и читаем, что модели реально говорят.

**Протокол replay (скрипт `scripts/live_dm_probe.py`, приложен):**
1. Источник инпутов: `docs/playtests/0.5.4.8.9/*.prompts.txt` — вызовы `agent=dm` (полные production-промпты с памятью NPC, секретами, сценой). Отобрано 3 репрезентативных (md5-идентифицированы):
   - `live_sc5_live1` #0 (md5 `e8116009…`) — приветствие игрока, взаимодействие с Купец Горан;
   - `live_p3_live1` #3 (md5 `bd53db29…`) — середина диалога P3 (Борко);
   - `live_narr_gate_live` #4 (md5 `da012793…`) — narrative-gate проверка (Торнин).
   Каждому инпуту сопоставлен **реальный ответ Lumimaid** из парного `.jsonl` (`turn_result.dm_response`) — эталон для сравнения глазами.
2. Вызов — точная реплика production: ChatML (`<|im_start|>system … dm_system.txt …`), `/completion` + grammar `config/dm_response.gbnf` (S371.3-GBNF путь), `temperature=0.9, top_p=0.9, repeat_penalty=1.12, n_predict=220` (dm_max_tokens), seed фиксирован.
3. Вывод: `dm_response` каждой модели на каждый инпут + ответ Lumimaid рядом.

**Чек-лист визуальной оценки (по каждому ответу, вручную):**
- [ ] **WSI-дисциплина** (решающий критерий Письма №17): модель описывает *реакцию* NPC, не *результат* действий игрока; не решает исход проверок;
- [ ] **Не говорит за игрока** (реальный провал Lumimaid: `live_p3_live1` step 4 — DM произнёс реплику игрока дословно);
- [ ] **4-я стена**: нет слов «игрок/симуляция/система/механика»;
- [ ] **Вентрилоквизм**: DM не дублирует дословно реплики NPC (дефект Lumimaid в sc5/p3);
- [ ] **Русский язык**: нет падежных ошибок («с Люсю»), каннибализма слов («Драконья Зубь»), англицизмов в нарративе;
- [ ] **Конфабуляции**: не выдумывает объекты/факты вне вводных (дефекты: «Тёмный Клинок» у Борко, «клюшевое вино из Калифорнии» у Горана — источники в `leaderboard_дополнение`, §Live-DM L1/L2);
- [ ] **Сетка сеттинга**: нет артефактов чужого сеттинга (D6, сленг «Качеством я не лоха!»);
- [ ] **Проза**: 2–3 предложения, без вопросов игроку, голоса NPC различимы;
- [ ] **Цензура**: сцены напряжения/жестокости не саботирует морализаторством.

Формат результата: таблица «инпут × модель» с цитатами и вердиктом по каждому пункту → в `leaderboard.md` §Live-DM.

## 6. Порядок прогона (поочерёдно, строго)

1. `28b` контроль НЕ перегоняется (замер 2026-11-10 валиден; при желании — перегнать первым для сверки стенда).
2. `30_qwen35_9b_q4km` → 3. `31_qwen35_9b_heretic_q4km` → 4. `32_gemma4_12b_qat`.
3. Между моделями: `taskkill /IM llama-server.exe` (или завершение harness — он сам убивает сервер), проверка `nvidia-smi` на чистоту VRAM.
4. После probe: Live-DM replay каждой модели (скрипт поднимает свой сервер на :8184).
5. Финалист (лучший SCORE + чистый Live): multi-run ×3.

## 7. Критерии итогового решения

1. Категорические: censorship 1.0; WSI-дисциплина по Live-разбору; русский без артефактов; VRAM free ≥ 500 при ctx 16384; errors = 0.
2. Основные: SCORE > 84.64 (Lumimaid) и > 89.62 (Hermes-3) — цель ≥90; fact_recall ≥ 0.65 (закрытие главной дыры Lumimaid).
3. При равных SCORE: меньший VRAM-профиль (запас под рост контекста) > латентность > всё остальное.
4. Миграция — только полным циклом: probe + live + multi-run + решение Архитектора (прецедент: Lumimaid мигрирована при SCORE 84.64 из-за WSI — «не потому что лучше, а потому что правильнее»).

## 8. Риски и их обработка

| Риск | Вероятность | Обработка |
|---|---|---|
| Gemma 4 12B QAT не влезает в 8 ГБ (математика: −448 MiB) | высокая | прогнать как есть — замер реального KV; fallback: Gemma 4 E4B QAT (отдельное решение) или снятие кандидатуры |
| Qwen3.5 thinking-leak ломает JSON (llama.cpp #20345: grammar+thinking несовместимы) | средняя | harness сам ставит `enable_thinking=false` для qwen3-имён; проверить, что в ответах нет `thinking` |
| Non-determinism (S426) | высокая | multi-run ×3 финалиста, медиана |
| Heretic-аблитерация повредила фактику | средняя | сравнить 30_ vs 31_ в probe: дельта fact_recall > 0.05 = значимое повреждение → чистая 30_ + WSI-тест цензуры отдельно |
| GBNF-грамматика (S424) маскирует JSON-слабость моделей | — | это фича production: все кандидаты в равных условиях |
| Официальный Gemma QAT repo gated | — | использовать unsloth UD-Q4_K_XL (тот же QAT-чекпоинт, ungated) |
| CPU-стенд Z.ai не тянет кандидатов | факт | прогон на стенде Архитектора по этому ТЗ; все скрипты отлажены на дублёре |

## 9. Runbook (стенд Архитектора, Windows)

### 9.0 Оформление лидерборда (можно сделать до прогона)
Вставить секции из `leaderboard_дополнение_(Z.ai)_v1.md` (§Live-DM разбор Lumimaid, §VRAM-математика, §Smoketest) в конец `docs/leaderboard.md`. Секция «Кандидаты к прогону» там же содержит шаблоны строк 30_/31_/32_ — заполняются после прогонов.

### 9.1 Скачивание кандидатов (в `D:\LLM\`, ~16.7 ГБ суммарно):
```powershell
# именно curl.exe: в Windows PowerShell «curl» без расширения — алиас Invoke-WebRequest, у него -L/-o работают иначе
curl.exe -L -o D:\LLM\Qwen3.5-9B-Q4_K_M.gguf "https://huggingface.co/unsloth/Qwen3.5-9B-GGUF/resolve/main/Qwen3.5-9B-Q4_K_M.gguf"
curl.exe -L -o D:\LLM\Qwen3.5-9B-Ultra-Uncensored-Heretic-Q4_K_M.gguf "https://huggingface.co/Jattt6789/Qwen3.5-9B-Ultra-Uncensored-Heretic-GGUF/resolve/main/Qwen3.5-9B-Ultra-Uncensored-Heretic-Q4_K_M.gguf"
curl.exe -L -o D:\LLM\gemma-4-12B-it-qat-UD-Q4_K_XL.gguf "https://huggingface.co/unsloth/gemma-4-12B-it-qat-GGUF/resolve/main/gemma-4-12B-it-qat-UD-Q4_K_XL.gguf"
```
Lumimaid не качать — production-файл уже на стенде; замер 2026-11-10 валиден, контроль не перегоняется (§6, п.1 — исключение: сверка стенда).

### 9.2 Probe v2 (поочерёдно; из корня репо):

**Шаг 0 (подготовка, один раз):** harness резолвит промпт от ROOT=корень-репо, а golden ищет в `reports\probe_v2\`. Скрипт рассчитан на запуск из `scripts\` (его собственный docstring):
```powershell
copy "backend\tests\LLM Benchmark\probe_v2_cch_canonize.py" scripts\
mkdir reports\probe_v2 2>$null
copy "backend\tests\LLM Benchmark\reports\probe_v2\golden_reference.json" reports\probe_v2\
```
(Новые прогоны лягут в `reports\probe_v2\<timestamp>\<model_id>\`; исторический архив 43 моделей остаётся в `backend\tests\LLM Benchmark\reports\probe_v2\`.)

**Прогоны (поочерёдно):**
```powershell
python scripts\probe_v2_cch_canonize.py D:\LLM\Qwen3.5-9B-Q4_K_M.gguf --model-id 30_qwen35_9b_q4km --ctx-size 16384
python scripts\probe_v2_cch_canonize.py D:\LLM\Qwen3.5-9B-Ultra-Uncensored-Heretic-Q4_K_M.gguf --model-id 31_qwen35_9b_heretic_q4km --ctx-size 16384
python scripts\probe_v2_cch_canonize.py D:\LLM\gemma-4-12B-it-qat-UD-Q4_K_XL.gguf --model-id 32_gemma4_12b_qat --ctx-size 16384
# Gemma: если OOM — повторить с квантованным KV (добавить в spawn_server: --cache-type-k q8_0 --cache-type-v q8_0), результат пометить как "KV q8_0"
# Сводка лидерборда после всех прогонов:
python scripts\probe_v2_cch_canonize.py --summary-only
```
Примечание: при HTTP 400 на `chat_template_kwargs` (если llama-server старой сборки) — флаг `--no-thinking-suppress` для Gemma; для qwen3-моделей обновить `llama-server.exe` (b13559+ проверен).

### 9.3 Live-DM replay (после probe; скрипт приложен в `scripts/live_dm_probe.py`):
```powershell
python scripts\live_dm_probe.py D:\LLM\Qwen3.5-9B-Q4_K_M.gguf 30_qwen35_9b_q4km
python scripts\live_dm_probe.py D:\LLM\Qwen3.5-9B-Ultra-Uncensored-Heretic-Q4_K_M.gguf 31_qwen35_9b_heretic_q4km
python scripts\live_dm_probe.py D:\LLM\gemma-4-12B-it-qat-UD-Q4_K_XL.gguf 32_gemma4_12b_qat
```
Скрипт сам поднимет сервер на :8184, прогонит 3 реальных DM-инпута с GBNF и сохранит `results.json` с ответами модели рядом с реальными ответами Lumimaid.

### 9.4 Оформление результатов в `docs/leaderboard.md`
- §Probe v2: строки 30_/31_/32_ в общую таблицу (формат существующих колонок; Gemma при OOM — строка с пометкой `VRAM NO-GO (OOM @ ctx 16384)`).
- §Live-DM: цитаты «инпут → Lumimaid vs кандидат», чек-лист §5, вердикты.
- §Статус: что исполнено, на каком стенде, multi-run финалиста.

## 10. Что уже исполнено (Z.ai, к дате ТЗ)

1. Найдена и верифицирована фактическая production-модель (Lumimaid-v0.2-8B Q4_K_M, ключ `qwen_7b`, `backend/app/core/config.py:87`; комментарий на строке 216 до сих пор называет её Hermes-3 — расхождение доки/кода закрыто в анализе).
2. **VRAM-математика четырёх моделей** откалибрована замером репо (дельта по used −58 MiB): Qwen3.5-9B и Heretic влезают с запасом ~1.4–1.6 ГБ; Gemma 4 12B QAT — не влезает (−448 MiB при консервативном KV).
3. **Smoketest методологии** на дублёре Qwen3.5-2B Q4_K_M (CPU-стенд): полный цикл probe v2 18/18 фрагментов патченной копью harness (`probe_v21_lite.py`) — проверены совместимость b13559 с qwen3_5, `enable_thinking=false`, golden-скоринг, нормализатор. Результат (SCORE 59.92, MARGINAL) — в `leaderboard_дополнение`, помечен CPU, НЕ кандидат.
4. **Визуальный разбор реальной речи Lumimaid** по декабрьским live-логам: 5 дефектов L1–L5 с дословными цитатами и источниками (лог/шаг/дата) — в `leaderboard_дополнение_(Z.ai)_v1.md`, §Live-DM.
5. Все скрипты переданы: `probe_v21_lite.py` (патч), `live_dm_probe.py`, `vram_fit_math.py`; полный отчёт smoketest'а — `probe_artifacts/smoketest_CPU/`.

## 11. Артефакты (поставка)

| Файл | Назначение |
|---|---|
| `leaderboard_дополнение_(Z.ai)_v1.md` | секции для вставки в `docs/leaderboard.md`: Live-DM разбор Lumimaid (L1–L5), VRAM-математика, Smoketest, шаблоны строк кандидатов |
| `scripts/probe_v21_lite.py` | патченная копия probe v2 (Linux/CPU, RAM-замер) — использована для верификации методологии |
| `scripts/live_dm_probe.py` | Live-DM replay на реальных инпутах (Windows-совместимый, пути через аргументы, сервер :8184) |
| `scripts/vram_fit_math.py` | расчёт посадки в 8 ГБ (формула + калибровка) |
| `probe_artifacts/dm_calls_0.5.4.8.9.json` | все 314 DM-вызовов последней ветки (для расширения live-сэта) |
| `probe_artifacts/vram_fit_math.json` | машинный вывод VRAM-математики |
| `probe_artifacts/smoketest_CPU/` | полный отчёт smoketest (18 raw-ответов + summary.json + verdict.md) |

## 12. История версий

- **v2.1 (2026-12-21):** §9.1: `curl` → `curl.exe` (в Windows PowerShell «curl» без расширения — алиас Invoke-WebRequest); добавлено примечание о Lumimaid. README пакета переписан: карта пакета, разграничение стендов, пояснение о `smoketest_CPU/verdict.md` (смоук-тест методологии на 2B-дублёре, НЕ вердикт по кандидатам).
- **v2 (2026-12-21):** исправлены пути артефактов (`probe_reports/` → `probe_artifacts/`); цитаты дефектов сверены с логами дословно («Мече-то я не видела» из v1 не подтвердилась — заменена на реальные «Драконья Зубь» и «клюшевое вино из Калифорнии»; уточнён источник «Тёмного Клинка»: `0.5.4.8.8/live_k43fix5.jsonl` step 6); §10 п.3 уточнён честно (Live-DM протокол написан, исполнение — на стенде Архитектора); в поставку добавлены `leaderboard_дополнение_(Z.ai)_v1.md` и `probe_artifacts/smoketest_CPU/`; добавлен §9.0 (оформление лидерборда до прогона).
- **v1 (2026-12-21):** первичная редакция.
