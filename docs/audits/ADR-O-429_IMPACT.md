# ADR-O-429 Impact Audit: R4/D2 Tick-Scene Abort Marker — контракт acquisition/release тик-сцены

> Детальный аудит ОДНОГО ADR. Единый атлас всех ADR: `docs/ADR (Architecture Decision Records).md`

`ADR-O-429` [STANDARD] **R4/D2 — контракт acquisition/release тик-сцены (abort marker)** (S372)

## Суть

Отдельная ревизия (не roadmap-трек): контракт acquisition/release тик-сцены. Реализация: `scene_state_manager.py` (поле `_tick_aborted`, метод `mark_tick_aborted` с guard владения, `unlock_tick` с `if not _tick_aborted` + finally) + `game_loop.py` (skip_time/idle_tick/run_turn обёрнуты в try/except/finally с mark_tick_aborted + unlock_tick).

## Приёмка

PAT ×8: 37/37 PASS. Артефакты: download/R4_*.md; backup .r4_backup.

## Нюанс (открытая граница)

atomic_commit_all из других компонентов до unlock_tick — отдельный вопрос о границах транзакции.

## Status

ACCEPTED / CLOSED (S372, вердикт Мастера 2026-10-25)

## Files

- `backend/app/services/scene_state_manager.py` (mark_tick_aborted / unlock_tick)
- `backend/app/services/game_loop.py` (try/except/finally-обёртки skip_time/idle_tick/run_turn)

> Заполнено 2026-12-08 из ROADMAP §R (STUB унификации ADR погашен).