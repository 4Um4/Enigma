# RED-1 / S199-завершение: обновление юнит-ожидания микро-теста claim-guard.
# БЫЛО: fallback (без SQ) -> listeners {target_id} -> revise ровно 1 раз.
# СТАЛО: listeners {target_id, "player"} (игрок не оглушается в degraded; ADR-O-447).
# Якорь обязан встретиться ровно 1 раз; при рассинхроне — abort БЕЗ записи.
import io

P = "backend/tests/sandbox/micro/test_claim_guard.py"
src = io.open(P, encoding="utf-8", newline="").read()
nl = "\r\n" if "\r\n" in src else "\n"

old = "    sub._engine.revise.assert_called_once()"
new = (
    "    # S199-завершение (RED-1, ADR-O-447): fallback без SQ слышит и target_id, и игрока.\n"
    "    _heard = {c.args[0] for c in sub._engine.revise.call_args_list}\n"
    "    assert _heard == {\"maid_lusya\", \"player\"}"
).replace("\n", nl)

cnt = src.count(old)
assert cnt == 1, "якорь найден %d раз (ожидался 1) — abort без записи" % cnt
src = src.replace(old, new, 1)
io.open(P, "w", encoding="utf-8", newline="").write(src)
print("[PATCH-CLAIM-GUARD-TEST] OK: assert_called_once -> S199-множество {maid_lusya, player}")
