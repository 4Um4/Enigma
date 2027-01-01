"""path: /project/backend/tests/sandbox/probes/measure_player_latency.py

Назначение: замер player-addressed latency из JSONL-трассы scenario_player
    (вердикт Мастера 2027-01-01 п.6; метрики очереди S462-бис).
    Read-only: JSONL не изменяется. Запуск: python measure_player_latency.py <trace.jsonl>
Зависимости: стандартная библиотека.
Основные сущности: main (разбор трассы, p50/p90/p99).
"""
import json
import statistics
import sys
from collections import defaultdict
from pathlib import Path


def main(path: str) -> int:
    submits = []  # (step, game_time, partner)
    spokes = []  # (game_time, source, target, tick)
    with open(path, encoding="utf-8") as f:
        for line in f:
            try:
                r = json.loads(line)
            except json.JSONDecodeError:
                continue
            if r.get("kind") == "turn_submit":
                submits.append((r.get("step"), float(r.get("game_time") or 0), r.get("to")))
            elif r.get("kind") == "event" and r.get("type") == "npc_spoke":
                gt = r.get("game_time")
                if gt is not None:
                    spokes.append((float(gt), r.get("source"), r.get("target"), r.get("tick")))

    spokes.sort(key=lambda x: x[0])
    # Player-addressed: первое npc_spoke→player строго после каждого сабмита
    player_waits = []
    for step, gt, partner in sorted(submits, key=lambda x: x[1]):
        nxt = next((s for s in spokes if s[2] == "player" and s[0] > gt), None)
        if nxt:
            player_waits.append((step, partner, nxt[0] - gt, nxt[1]))

    # Агенда: реплики NPC→NPC (нагрузка) — интервалы между ними
    npc_spokes = [s for s in spokes if s[2] and s[2] != "player"]

    print(f"turn_submit (обращений к игроку): {len(submits)}")
    print(f"реплик NPC→player в трассе: {len({p for p in player_waits})}")
    print(f"реплик NPC↔NPC (агенда): {len(npc_spokes)}")
    if player_waits:
        waits = sorted(w for _, _, w, _ in player_waits)

        def q(p: int) -> float:
            return statistics.quantiles(waits, n=100)[p - 1] if len(waits) > 1 else waits[0]

        print("\nPLAYER-ADDRESSED LATENCY (game-сек):")
        print(f"  n={len(waits)} p50={statistics.median(waits):.0f} p90={q(90):.0f} p99={q(99):.0f} max={max(waits):.0f}")
        for step, partner, w, src in player_waits:
            print(f"  шаг {step}: {src} → player, wait={w:.0f}")
    else:
        print("\nPLAYER-ADDRESSED: нет реплик к игроку в окне трассы")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
