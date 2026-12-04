"""DEF-2 валидатор дисциплины секретов профилей NPC.

Запуск: python scripts/check_secrets_discipline.py
Сканирует config/npc/individuals/*.json и сообщает:
  - есть ли private_backstory;
  - есть ли структурные секреты (origin_events.is_secret / hidden_truth);
  - WARN, если структурные секреты есть, а private_backstory пуст:
    секрет, возможно, втекает в публичный backstory — проверить вручную.
Report-only (exit 0 всегда) — инструмент автора, не CI-гейт.
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DIR = ROOT / "config" / "npc" / "individuals"


def main() -> int:
    if not DIR.is_dir():
        print(f"[CHECK] нет каталога: {DIR}")
        return 0
    for path in sorted(DIR.glob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        npc = data.get("id", path.stem)
        has_private = bool(str(data.get("private_backstory", "")).strip())
        secret_events = [e for e in data.get("origin_events", []) if e.get("is_secret")]
        hidden_truth = data.get("hidden_truth") or []
        has_struct = bool(secret_events or hidden_truth)
        status = "OK" if (has_private or not has_struct) else "WARN"
        print(
            f"[{status}] {npc}: private_backstory={'есть' if has_private else 'НЕТ'}, "
            f"структурных секретов={len(secret_events)} (hidden_truth={len(hidden_truth)})"
        )
        if status == "WARN":
            print(
                f"        -> проверь backstory {path.name}: секреты не должны "
                f"жить в публичной биографии (docs/DEF-2_SECRET_DISCIPLINE.md)"
            )
    return 0


if __name__ == "__main__":
    sys.exit(main())