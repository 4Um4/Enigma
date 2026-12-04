# RED-1 / S199-завершение: игрок-наблюдатель в детерминированном fallback подписчика.
# Якорные вставки в 3 ветки; каждая якор-строка обязана встретиться ровно 1 раз.
# При любом рассинхроне — abort БЕЗ записи.
import io

P = "backend/app/services/events/claim_event_subscriber.py"
src = io.open(P, encoding="utf-8", newline="").read()
nl = "\r\n" if "\r\n" in src else "\n"

def n(s):
    return s.replace("\n", nl)

fixes = [
    # Ветка 1: SQ есть, но _npc_positions пуст (S198-fallback).
    (
        n(
            "                    if not _npc_positions:\n"
            "                        _primary_target = payload.get(\"target_id\")\n"
            "                        if _primary_target:\n"
            "                            _listeners.add(_primary_target)\n"
        ),
        n(
            "                    if not _npc_positions:\n"
            "                        _primary_target = payload.get(\"target_id\")\n"
            "                        if _primary_target:\n"
            "                            _listeners.add(_primary_target)\n"
            "                        # S199-завершение (RED-1): без пространственных данных fallback\n"
            "                        # слышит и игрока — симметрично S198 (target_id); иначе игрок оглушён.\n"
            "                        _listeners.add(\"player\")\n"
        ),
    ),
    # Ветка 2: _sq is None (провайдер вернул None — [SPATIAL-PROVIDER], B5).
    (
        n(
            "                else:\n"
            "                    _primary_target = payload.get(\"target_id\")\n"
            "                    if _primary_target:\n"
            "                        _listeners.add(_primary_target)\n"
        ),
        n(
            "                else:\n"
            "                    _primary_target = payload.get(\"target_id\")\n"
            "                    if _primary_target:\n"
            "                        _listeners.add(_primary_target)\n"
            "                    # S199-завершение (RED-1): игрок не оглушается в degraded-режиме.\n"
            "                    _listeners.add(\"player\")\n"
        ),
    ),
    # Ветка 3: провайдер не задан вовсе.
    (
        n(
            "            else:\n"
            "                _primary_target = payload.get(\"target_id\")\n"
            "                if _primary_target:\n"
            "                    _listeners.add(_primary_target)\n"
        ),
        n(
            "            else:\n"
            "                _primary_target = payload.get(\"target_id\")\n"
            "                if _primary_target:\n"
            "                    _listeners.add(_primary_target)\n"
            "                # S199-завершение (RED-1): игрок не оглушается в degraded-режиме.\n"
            "                _listeners.add(\"player\")\n"
        ),
    ),
]

for i, (old, new) in enumerate(fixes, 1):
    cnt = src.count(old)
    assert cnt == 1, "anchor %d found %d times (expected 1) — abort без записи" % (i, cnt)
    src = src.replace(old, new, 1)

io.open(P, "w", encoding="utf-8", newline="").write(src)
print("[PATCH-RED1-S199] OK: player добавлен в 3 fallback-ветки")
