# C3 Identity Schema Decision (v3)

Статус: архитектурный контракт C3. Production-код и анкеты не изменяются.
Вне области: STM/память (D9/H-11 отдельно), C4, C5, SP-4C, ADR-O-409.

## 1. Целевая модель

NPCIdentity: name (собственное имя), role (роль, str|None),
epithet (прозвище, str|None), display_name (производное представление).
NPCProfileL0 получает role/epithet; display_name — вычисляемое свойство.

## 2. Канонические значения (авторские, без смены регистра)

| NPC ID | name | role | epithet |
|---|---|---|---|
| blacksmith_orm | Орм | Кузнец | пусто |
| guard_borko | Борко | пусто (кандидаты: «Стражник» / «Начальник стражи городских ворот») | пусто |
| tavern_keeper_tornin | Торнин | пусто (кандидаты: «Хозяин таверны» / «Тавернщик») | Серебряная Луна |
| merchant_goran | Горан | пусто (кандидаты: «Купец» / «Торговец тканями») | пусто |
| thief_shadow | Тень | пусто | пусто |
| maid_lusya | Люся | пусто (кандидат «Служанка таверны» — роль или статус, подтвердить отдельно) | пусто |

Источники: составные имена (orm.json:8, borko.json:8, tornin.json:10,
goran.json:8, shadow.json:8, lusya.json:8), name_forms, descriptions,
biographies, status_profile.title. Кандидаты в role НЕ переносятся
автоматически. Правило: неизвестное поле остаётся пустым.

## 3. Регистр канона (вердикт Мастера)

Каноническое значение role хранится КАК ЗАПИСАЛ АВТОР («Кузнец»).
Сборка display_name НЕ изменяет регистр, никакой скрытой нормализации.
Пример сборки: «Орм — Кузнец» (регистр авторский).
UI-форматирование (нижний регистр и т.п.) — отдельная проекция позже,
канон и проекции не смешиваются.

## 4. Сборка display_name (детерминированный алгоритм)

UI/повествование:
  display_name = name
               + (" " + epithet, если epithet непуст)
               + (" — " + role, если role непуст)
Без изменений регистра и значений. Пустые поля пропускаются, не
замещаются эвристиками (_archetype, title, description, name_forms).
Примеры: «Орм — Кузнец»; «Торнин Серебряная Луна»; «Тень».

Промпт (поля раздельно): «Твоё имя: Орм.» + «Ты — Кузнец.» (при
непустой role); «Твоё имя: Тень.» — фраза роли не генерируется.
Морфология обращений — pymorphy3, ручные словари падежей запрещены.
Ни одна проекция не пишется обратно в канон.

## 5. Режим анкеты и legacy fallback

Маркер "identity_schema": "v2" проставляет автор при нормализации.
Отсутствие маркера = legacy-режим, загрузчик личность НЕ угадывает.

Legacy (дословно):
  legacy.name = "Кузнец Орм"
  canonical name = НЕ нормализуется (остаётся "Кузнец Орм")
  role = None; epithet = None
  display = "Кузнец Орм" (сырая строка, без разреза по пробелам)
Старые сохранения не переписываются; ID не меняются; name_forms
не удаляются и не пересчитываются; извлечение роли/эпитета из
_archetype/title/description/name_forms/морфологии запрещено.

name_forms и role разделены: name_forms — legacy-реестр алиасов
распознавания (включая «кузнец» в orm.json:9-15 — алиас обращения),
сохраняется как есть; role не читает name_forms и не порождает
алиасов. Судьба «кузнец» после нормализации — явное авторское
решение (рекомендация: оставить как алиас обращения).

## 6. DTO и потребители (после отдельного разрешения)

- npc_loader.py (единый читатель): читает маркер режима; legacy —
  сырая строка; новый SSOT не создаётся.
- npc_profile.py: NPCProfileL0 += role: Optional[str] = None,
  epithet: Optional[str] = None; display_name — property без
  собственного writer (v2 — сборка §4; legacy — сырая строка);
  обратное восстановление канона из display запрещено.
- Промпт-путь (npc_tick_pipeline:1826-1829, post_decision:234-243,
  dialogue_executor:925-943, verbalization_context): имя и роль
  раздельно; npc_id не попадает в промпт как имя; STM не меняется.
- UI/сцена (dialogue_executor:891-914, npc_display_name.py,
  scene_state_manager.py, world_snapshot_builder:331-380):
  производное представление; ADR-O-319 и name_gate ADR-O-409 без
  изменений; имя не раскрывается до гейтов знания.
- Адресация (player_target_pipeline, player_target_extractor,
  phase_1_input, intent_compressor, decomposition_normalizer):
  ID прежние; name_forms — источник алиасов; role/epithet не
  становятся алиасами автоматически; sticky target сохраняется.

## 7. Тесты при реализации

Анкеты-контракт; loader (round-trip реальных словарей, legacy без
role/epithet, НЕ-вывод роли из _archetype/title, property в обоих
режимах, НЕ-нормализация «Кузнец Орм»); промпт («Твоё имя: Орм.
Ты — Кузнец.» / «Твоё имя: Тень.»); UI (display производный,
гейты живы); адресация («Орм/Орма/Орму» и «Кузнец» →
blacksmith_orm, «Торнин» → tavern_keeper_tornin). Регрессия:
test_npc_loader.py, test_name_gate.py, test_player_target_extractor_r4*,
test_speaker_binding_c2.py, micro (skipped/xfail честно), rules-прогон
scenario_player (в отчёте: слова игрока, реплики NPC, адресат,
fallback/латиница). Live Scenario 7 — отдельно.

FIX_SCOPE: 2 (загрузчик + DTO). FILES: docs/audits/C3_IDENTITY_SCHEMA_DECISION.md,
backend/app/services/npc/npc_loader.py, backend/app/models/npc_profile.py,
config/npc/individuals/*.json, далее потребители отдельными шагами.