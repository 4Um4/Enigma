# -*- coding: utf-8 -*-
# ADR-O-447 (S199-завершение): генерация IMPACT-аудита из живого диффа WIP.
# Шаблон структуры: docs/audits/ADR-O-446_IMPACT.md. Формы: backend/tests/micro/test_adr_files_forms.py
#   (шапка `ADR-O-447` [STANDARD] **IMPACT**; Files: CSV путей от корня репо).
# Abort-якоря (рассинхрон -> abort БЕЗ записи): ровно 3 сайта _listeners.add("player")
# в файле и в диффе подписчика; дифф подписчика = 7 вставок; в диффе теста снят
# assert_called_once и добавлен _heard-набор. Шаг = одно изменение (Правила Фикса БАГОВ).
# Оградители diff-блоков в шаблоне — @@F@@ (chr(96)*3), чтобы heredoc не ломал разметку чата.
import io
import os
import subprocess

SUB = "backend/app/services/events/claim_event_subscriber.py"
TEST = "backend/tests/sandbox/micro/test_claim_guard.py"
OUT = "docs/audits/ADR-O-447_IMPACT.md"
assert not os.path.exists(OUT), "ADR-O-447_IMPACT.md уже существует — abort без записи"


def _diff(path):
    d = subprocess.run(
        ["git", "diff", "8d3802e4^", "8d3802e4", "-U2", "--", path],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    ).stdout
    return d.replace("\r\n", "\n").strip("\n")


diff = _diff(SUB)
tdiff = _diff(TEST)
assert diff and tdiff, "диффы пусты — S199-изменений нет в 8d3802e4? abort"

src = io.open(SUB, encoding="utf-8", newline="").read()
sites = [i + 1 for i, ln in enumerate(src.splitlines()) if '_listeners.add("player")' in ln]
assert len(sites) == 3, "ожидалось 3 сайта _listeners.add('player'), найдено %r — abort" % sites

ins = [line for line in diff.splitlines() if line.startswith("+") and not line.startswith("+++")]
assert len(ins) == 7, "ожидалось 7 вставок в диффе подписчика, найдено %d — abort" % len(ins)
assert sum(1 for line in ins if '_listeners.add("player")' in line) == 3, "в диффе не 3 S199-вставки — abort"

assert "-    sub._engine.revise.assert_called_once()" in tdiff, "в диффе теста нет снятого assert_called_once — abort"
assert '+    assert _heard == {"maid_lusya", "player"}' in tdiff, "в диффе теста нет нового _heard-набора — abort"

MD = """`ADR-O-447` [STANDARD] **IMPACT**
Files: backend/app/services/events/claim_event_subscriber.py, backend/tests/sandbox/micro/test_claim_guard.py
# ADR-O-447 Impact Audit — S199-завершение: игрок в fallback-слушателях ClaimEvent
> Детальный аудит ОДНОГО ADR. Единый атлас: `docs/ADR (Architecture Decision Records).md`
> Родительские законы (ADR-Net impact по файлу): ADR-O-358 (Epistemic Player Integration), ADR-O-388, ADR-EVENT-VISIBILITY.
> Завершаемый закон: S199 (`docs/audits/ADR-S199_IMPACT.md`); прецедент симметрии слушателя: S198 (target_id в fallback).
> Источник: красный инвариант IPT INV-PLAYER-EPISTEMIC-CLOSURE (погашен как RED-1; контрольный IPT 59/0/0).
> Коммиты: S199-завершение включено в 8d3802e4 (chore: версия 0.5.4.7.6, подготовка ветки V.0.5.4.7.6_Починяем_2) вместе с прочим WIP WT-D; патч-скрипты сессии: scripts/patch_red1_s199_player.py, scripts/patch_red1_claim_guard_test.py.

## Changed Domains
- `ClaimEventSubscriber.on_claim_event`: РОВНО три fallback-ветки (пути без активного пространственного контекста); в каждую после `_listeners.add(_primary_target)` добавлен `_listeners.add("player")` (сайты: @@SITES@@).
- Сопутствующее обновление ожидания микро-теста `test_claim_guard.py::test_valid_proposition_passes` (см. «Обратная совместимость»).
- НЕ затронуты: B5-контракт провайдера SQ (исторические SQ недоступны; `[SPATIAL-PROVIDER] no active SQ` продолжает стрелять), ветки с активным SQ, Proposition-guard, `EpistemicStore.upsert` (единственная точка записи, Taboo O-390), журнал.

## Решение (семантика)
- БЫЛО: fallback без пространственного разрешения доставляет claim только `target_id` — в degraded-режиме игрок «оглушён»: утверждения о происходящем не достигают его модели мира (INV-PLAYER-EPISTEMIC-CLOSURE RED).
- СТАЛО: fallback-слушатели `{target_id, "player"}` — симметрия с S198: игрок эпистемически замкнут и без SQ.
- Отклонённая альтернатива «научить провайдер отдавать исторические SQ»: нарушает B5-контракт (degraded-прозрачность — система не изобретает пространственные данные задним числом).
- Отклонённая альтернатива «заглушить инвариант IPT (KILLER_SPIRIT)»: запрещена протоколом; инвариант погашен по существу (убито=0).

## Инварианты и защиты
- B5-контракт провайдера нетронут: вставки лежат только в fallback-ветках, провайдер не получает новых запросов.
- Proposition-guard сохранён: слушатель добавляется ПОСЛЕ отсечения мусорных пропозиций; оба reject-теста (object_id None / пустой) зелёные без изменений.
- Слушатели — set: повторная доставка одному слушателю исключена структурно.

## Обратная совместимость
- Микро-тест `test_valid_proposition_passes`: БЫЛО `sub._engine.revise.assert_called_once()`; СТАЛО `assert _heard == {"maid_lusya", "player"}` (множество первых аргументов revise) — обновление ожидания под новую семантику: revise вызывается дважды (target_id и player). Это НЕ откат патча.
- Сигнатуры и DTO не менялись; `_listeners` — приватное поле, внешних потребителей нет.

## Downstream Consumers
- `BeliefRevisionEngine.revise(listener_id, ...)`: дополнительный вызов с `listener_id="player"` в fallback-пути — тот же контракт вызова, что у target_id-слушателя.
- IPT INV-PLAYER-EPISTEMIC-CLOSURE — зелёный в контрольном прогоне: 59 passed / 0 skipped / 0 failed (0 CRITICAL).
- Прецедентная семантика для будущих degraded-веток: «нет данных ≠ нет слушателя».

## Runtime Impact
- Пренебрежимо: +1 элемент множества и один дополнительный вызов `revise` на claim в fallback-пути; SQ-путь не меняется.

## Sandbox Tests
- `backend/tests/sandbox/micro/test_claim_guard.py` — 3/3: reject-тесты без изменений; valid-пропозиция проверяет множество слушателей `{maid_lusya, player}`.
- Юнит-контроль `claim or subscriber or epistemic` (с `--ignore=tests/test_obs_window_priority.py` — инфраструктурная проблема импорта, вне домена настоящего ADR): 118 passed / 4 skipped.
- Контрольный IPT: ИТОГО 59 passed / 0 skipped / 0 failed (0 CRITICAL); KILLER_SPIRIT убито=0, пощажено=1.

## Проверка привязки (природа hook WARNING)
- `.githooks/pre-commit` печатает `[WARNING] ADR IMPACT AUDIT REQUIRED` на изменения `backend/app/services/**` — advisory, не блокирует. WIP задевает `claim_event_subscriber.py`: предупреждение ожидаемо; закрытие = наличие настоящего аудита (прецедент трактовки: `reports/d60_close.py:161`, как в ADR-O-446).

## Rollback
- Удалить три вставки `_listeners.add("player")` (дифф ниже) и вернуть в микро-тесте `assert_called_once()`. SQ-ветки, guard и провайдер не менялись — откат бесследен для персистенции и контрактов.

## Открытые границы / долг
- Регистрация закона в атласе `docs/ADR (Architecture Decision Records).md` НЕ выполнена — требует отдельной санкции владельца атласа (тот же статус, что у ADR-O-446: узел ADR-Net без атласной записи).
- Изменение безфлаговое (COV-GC-04 не затронут); смежный WIP-флаг `dialogue_topic_raw_echo` (ROLLOUT-PENDING) относится к WT-D, не к S199.

## Верификация
- Формы шапки (`ADR-X [TYPE] **Title**`) и строки Files (CSV полных путей) — по формам `backend/tests/micro/test_adr_files_forms.py`.
- Диффы ниже извлечены при генерации из коммита 8d3802e4 (дифф против родителя; оба файла в рабочем дереве чисты); якоря: 3 сайта `_listeners.add("player")` в файле и в диффе, 7 вставок подписчика, снятый `assert_called_once` и добавленный `_heard`-набор в тесте. Рассинхрон = abort без записи.

## Дифф патча (извлечён при генерации)
### Микро-тест test_claim_guard.py (обновление ожидания, не откат)
@@F@@diff
@@TESTDIFF@@
@@F@@

### Подписчик claim_event_subscriber.py (7 вставок, из них 3 — S199)
@@F@@diff
@@SUBDIFF@@
@@F@@
"""

MD = (MD.replace("@@F@@", chr(96) * 3)
      .replace("@@SITES@@", ", ".join(str(s) for s in sites))
      .replace("@@TESTDIFF@@", tdiff)
      .replace("@@SUBDIFF@@", diff))
with io.open(OUT, "w", encoding="utf-8", newline="\n") as f:
    f.write(MD.rstrip("\n") + "\n")
print("OK: written %s; sites=%s; ins=%d" % (OUT, sites, len(ins)))
