# Диагностическая карта диалогового конвейера (NPC_SPOKE)

Собрано 2026-12-13 при отладке INV-DIALOGUE-E2E-LLM / probe chain3.
Назначение: быстро находить, ГДЕ оборвалась реплика, по лог-маркерам.
Условия: Если ты найдешь новую информацию ОБЯЗАТЕЛЬНО ВНЕ ТВОЕГО ТЗ ВСЕГДА ДОПОЛНЯЙ ЭТОТ ФАЙЛ!!! Считай это частью режима работы!

## Путь канонической реплики

dialogue_queue (enqueue, priority=8) → executor-пул (LLM, max_workers=1)
→ materializer (DialogueMaterializer) → события в артефакте
→ drain main-thread → EVENT_BUS `npc_spoke` (ADR-O-399: publish из воркера запрещён)
→ 7 подписчиков → npc_dialogue_subscriber.on_npc_spoke.

## Гарды npc_dialogue_subscriber.on_npc_spoke по порядку

1. Молчаливый return: пустые speaker/listener или listener=="all".
2. F2 (S292): слушатель-не-актор → лог `non-actor listener ... skip`;
   спасение через реестр акторов → `DEF-1 rescue`.
3. M17: listener==player → pending_recognition confirmed.
4. Журнал игрока (S128/Р-Г): порог = event.radius (лестница SpeechExposure:
   private 0 / whisper 3 / normal 6 / loud 10 / shout 15), легаси-фоллбек 8.0.
   Условие: listener==player ИЛИ dist(player,speaker) < порога.
   Гейт свежести SQ: cur_tick - SQ.tick_id > 1 → `journal SKIP (stale SQ, B4)`.
   text_source = deterministic / rce_extracted → журнал подавляется
   (`[STUB-JOURNAL]` / `[K20-RCE]`).
5. Имя: `[RM-FIX-INTRO]`, `[NAME-NOTE]` (name_gate, ADR-O-409).
6. EAVESDROP bridge (E2/P7-B).
7. SELF_TALK_SENTINEL: journal-only, агентной обработки нет.
8. Р-Б2 мембрана: PerceptualKernel.can_observe(event, dist(speaker,listener))
   — npc_state.py:626. private: только source; whisper: source или target;
   public: dist <= event.radius. Отказ → `membrane: X не воспринимает реплику Y`.
9. Только после мембраны: лог `X heard Y` → _process_canonical
   (STM / отношения / L1) или _process_ambient.

## Ключевые маркеры логов

- `[TASK_SCHED] dialogue executed: speaker=... target=...` — исполнение задачи.
- `[EVENT_BUS] npc_spoke от '...' → N обработчиков` — публикация состоялась.
- `[SPEECH_SCHED] Admitted/Denied` — гейт адмиссии (pacing 120 game-сек/спикер).
- `[DLG_QUEUE] enqueued task_id=... type=canonical|ambient`.
- `[DLG_ENQ_DEDUP] skip дубликата` — дедуп при enqueue.
- `journal SKIP (stale SQ, B4)` / `membrane: ...` — где именно не прошла реплика.

## Известные ловушки среды

- `[SPATIAL-PROVIDER] DEF-1 fallback: loc=None ... отдаю SQ чужой локации` —
  SQ-снимок может быть чужой локации; координаты/дистанции под вопросом.
- НПС дрейфуют по локации: дистанция «speaker↔listener» в момент drain
  может быть заметно больше, чем при постановке задачи (прогон 2026-12-13:
  tornin↔lusya dist=12.9 > normal 6 → мембрана честно отрезала слух).
- wall-clock: LLM 5–30 c при тиках ~150 мс — ожидание только по времени,
  не по числу тиков.

- `[R4A_POOL] active_model=... capability=...` (router.py:549) — активная модель
  пула перед выбором; конкретный исполнитель — в `calling complete() on {model_key}`.
- `[E2E-WITNESS] / [E2E-WITNESS-0]` (task_scheduler, временные) — вход задачи в
  worker / провал future пула. Отладка «молчаливой потери» canonical-задач:
  прогон 2026-12-13: задача admittена, но в worker не вошла — дифференциация
  «гейт до witness / пустой executor / исключение future».
- Гипотеза голодания: пул max_workers=1, FIFO; ambient-задачи (дренаж 1-3/тик)
  могут задерживать canonical. Проверяется witness-временем vs пиком ambient.

- Прямой сабмит в DialogueQueue ОБЯЗАН класть в task_dict `task_id` и `tick`:
  `_reconstruct_task` читает их напрямую (task_scheduler ~:1130), KeyError
  глотается future пула молча. Симптом: Admitted есть, worker-вход есть,
  дальше тишина. Зонд: [E2E-WITNESS] / [E2E-WITNESS-0] (временные).
- «Зелёный» ход инварианта может быть миражом: ambient-задача агенды того же
  спикера/адресата совпадает с проверкой. Фильтр по arrival_game_time не
  отличает ambient от нашего canonical — сверять ещё и по task_id.