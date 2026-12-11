# backend/app/services/replay/__init__.py
"""
Тикет: вердикт Мастера по ТЗ P3.4 (2026-12-12) — ЖИВАЯ прод-подсистема (метка Т).
НЕ переносить в tools/ и НЕ удалять: game_loop пишет пассивную сессию при
каждом запуске (replay_mode="passive", SSOT); router использует LLM-кэш
(громкий отказ на miss, COV-D67); INV-REPLAY-STORE жив в IPT; pinned/бюджет —
ADR-O-351/426; пути в lint_sqlite_registry/lint_mem_anti_bond.
Развитие: ReplayPlayer v2 (S301 R5), GC-21 (причинная цепочка, не только
координаты), MEM-D31 (память в трассировке), DEBT-CHRONICLE-REPLAY
(декомпозитор в кэш). Цель Мастера — реплей живой сессии «тик в тик».
Разбор: docs/Тесты причинности ТЗ/Replay_v_ENIGME_karta_TZ_i_lichny_razbor.md (§11).
"""
