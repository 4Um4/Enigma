r"""
gest_report.py — Часть 5/5 пакета GLOBAL_Economix_Sandbox_scenario (GEST).

Отчётность: консольная таблица, итоги с вердиктами, CSV, графики matplotlib,
belief-отчёт (L1 хроника + L2.5 кристаллизованные убеждения).
Перенесено из npc_sandbox.py (реорганизация, этап 3 ТЗ V0.5.4.8.1.1).

Имена артефактов сохранены для совместимости:
  sandbox_results.csv, sandbox_chart_*.png, sandbox_beliefs.md
"""

from __future__ import annotations

import csv
from typing import TYPE_CHECKING, Any, Dict, List, Optional

from tests.sandbox.SUPERBOX.gest_config import TickSnapshot

if TYPE_CHECKING:
    from app.services.npc.l1_chronicle import L1Chronicle


class SandboxReporter:
    """Вывод результатов симуляции."""

    # Маппинг для отображения — enum значения не трогаем, только вывод
    INTENT_LABELS: Dict[str, str] = {
        "spread_rumor": "распространить слух",
        "offer_job": "предложить работу",
        "change_role": "сменить роль",
        "seek_ally": "найти союзника",
        "call_for_help": "позвать на помощь",
        "request_service": "запросить услугу",
        "block_path": "преградить путь",
        "ambush": "устроить засаду",
        "talk": "разговор",
        "trade": "торговля",
        "observe": "наблюдение",
        "idle": "бездействие",
        "attack": "атака",
        "flee": "бегство",
        "warn": "предупреждение",
        "intimidate": "запугивание",
        "help": "помощь",
    }
    DRIVE_LABELS: Dict[str, str] = {
        "hunger": "голод",
        "income_urge": "нужда в доходе",
        "social_urge": "нужда в общении",
        "shelter_urge": "нужда в жилье",
    }

    def __init__(self, snapshots: List[TickSnapshot]) -> None:
        self.snaps = snapshots
        self.npc_ids = sorted(set(s.npc_id for s in snapshots))
        self.ticks = sorted(set(s.tick for s in snapshots))

    def _fmt_intent(self, intent: str) -> str:
        """Переводит intent для отображения."""
        return self.INTENT_LABELS.get(intent, intent)

    def _fmt_drives(self, drives: List[str]) -> str:
        """Переводит список драйвов для отображения."""
        if not drives:
            return "-"
        import re

        result = []
        for d in drives[:2]:
            # Формат: "hunger(0.60)" -> извлекаем ключ и значение
            match = re.match(r"^(\w+)\(([\d.]+)\)$", d)
            if match:
                key, val = match.groups()
                label = self.DRIVE_LABELS.get(key, key)
                result.append(f"{label}({val})")
            else:
                result.append(self.DRIVE_LABELS.get(d, d))
        return ", ".join(result)

    def print_table(self) -> None:
        """Консольная таблица: каждый тик — строка на NPC."""
        if not self.snaps:
            print("[REPORTER] Нет данных")
            return

        print(
            f"{'ТИК':>5} | {'NPC':<25} | {'СТРЕСС':>7} | {'ЭМОЦИЯ':<12} | {'НАМЕРЕНИЕ':<22} | {'ОЦЕНКА':>6} | {'ЗОЛОТО':>8} | {'ПОБУЖДЕНИЯ':<30}"
        )
        print("-" * 130)

        for tick in self.ticks:
            for npc_id in self.npc_ids:
                snap = next((s for s in self.snaps if s.tick == tick and s.npc_id == npc_id), None)
                if snap:
                    print(
                        f"{tick:>5} | {npc_id:<25} | {snap.stress:>7.2f} | {snap.emotion:<12} | {self._fmt_intent(snap.intent):<22} | {snap.intent_score:>6.3f} | {snap.gold:>8.1f} | {self._fmt_drives(snap.active_drives):<30}"
                    )
            print()

    def print_summary(self) -> None:
        """Итоговая таблица: кто выиграл/проиграл за всю симуляцию."""
        print("\n=== ИТОГИ СИМУЛЯЦИИ ===")
        print(
            f"{'NPC':<25} | {'Δ СТРЕСС':>9} | {'Δ ЗОЛОТО':>8} | {'Δ ОЗ':>6} | {'ИТОГ. СТРЕСС':>12} | {'ИТОГ. ЗОЛОТО':>11} | {'ИТОГ. ЦЕЛ.':>10} | {'ВЕРДИКТ':<15}"
        )
        print("-" * 115)

        for npc_id in self.npc_ids:
            first = next((s for s in self.snaps if s.npc_id == npc_id and s.tick == 1), None)
            last = next((s for s in self.snaps if s.npc_id == npc_id and s.tick == max(self.ticks)), None)
            if not first or not last:
                continue

            delta_stress = round(last.stress - first.stress, 2)
            delta_gold = round(last.gold - first.gold, 2)
            delta_hp = last.hp - first.hp

            # Вердикт (учитывает абсолютное богатство, не только дельту)
            if delta_stress < -5 and delta_gold > 0:
                verdict = "Процветает"
            elif delta_stress > 10:
                verdict = "На грани слома"
            elif last.gold < 5.0:
                verdict = "Нищий"
            elif delta_gold < -5 and last.gold < first.gold * 0.3:
                verdict = "Разорён"
            elif delta_gold > 5:
                verdict = "Прибыль"
            else:
                verdict = "Стабилен"

            print(
                f"{npc_id:<25} | {delta_stress:>+9.2f} | {delta_gold:>+8.2f} | {delta_hp:>+6d} | {last.stress:>10.2f} | {last.gold:>9.1f} | {last.identity_integrity:>10.3f} | {verdict:<15}"
            )

    def save_csv(self, path: str = "sandbox_results.csv") -> None:
        """Сохраняет все слепки в CSV."""
        if not self.snaps:
            return
        fieldnames = [
            "tick",
            "npc_id",
            "hp",
            "max_hp",
            "stress",
            "resentment",
            "identity_integrity",
            "intent",
            "intent_score",
            "emotion",
            "gold",
            "delta_stress",
            "delta_gold",
            "delta_hp",
            "max_urgency",
            "active_drives",
        ]
        with open(path, "w", newline="", encoding="utf-8-sig") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()
            for snap in self.snaps:
                row = {k: getattr(snap, k) for k in fieldnames}
                row["active_drives"] = "; ".join(snap.active_drives)
                writer.writerow(row)
        print(f"\n[REPORTER] CSV сохранён: {path}")

    def plot_charts(self, path_prefix: str = "sandbox_chart") -> None:
        """Рисует графики через matplotlib (опционально)."""
        try:
            import matplotlib

            matplotlib.use("Agg")  # без GUI
            import matplotlib.pyplot as plt
        except ImportError:
            print("[REPORTER] matplotlib не установлен — графики пропущены")
            print("  Установка: pip install matplotlib")
            return

        if not self.snaps:
            return

        # 1. Стресс по тикам
        fig, ax = plt.subplots(figsize=(12, 5))
        for npc_id in self.npc_ids:
            ticks = [s.tick for s in self.snaps if s.npc_id == npc_id]
            stresses = [s.stress for s in self.snaps if s.npc_id == npc_id]
            ax.plot(ticks, stresses, label=npc_id, marker="o", markersize=3)
        ax.set_xlabel("Тик")
        ax.set_ylabel("Стресс")
        ax.set_title("Стресс NPC по тикам")
        ax.legend()
        ax.grid(True, alpha=0.3)
        fig.tight_layout()
        fig.savefig(f"{path_prefix}_stress.png", dpi=150)
        plt.close(fig)

        # 2. Золото по тикам
        fig, ax = plt.subplots(figsize=(12, 5))
        for npc_id in self.npc_ids:
            ticks = [s.tick for s in self.snaps if s.npc_id == npc_id]
            golds = [s.gold for s in self.snaps if s.npc_id == npc_id]
            ax.plot(ticks, golds, label=npc_id, marker="s", markersize=3)
        ax.set_xlabel("Тик")
        ax.set_ylabel("Золото")
        ax.set_title("Деньги NPC по тикам")
        ax.legend()
        ax.grid(True, alpha=0.3)
        fig.tight_layout()
        fig.savefig(f"{path_prefix}_gold.png", dpi=150)
        plt.close(fig)

        # 3. Intent distribution (stacked bar)
        intent_set = set(s.intent for s in self.snaps)
        intent_ticks = {intent: {npc: 0 for npc in self.npc_ids} for intent in intent_set}
        for snap in self.snaps:
            intent_ticks[snap.intent][snap.npc_id] += 1

        fig, ax = plt.subplots(figsize=(12, 5))
        bottom = {npc: 0 for npc in self.npc_ids}
        for intent in sorted(intent_set):
            values = [intent_ticks[intent][npc] for npc in self.npc_ids]
            ax.bar(self.npc_ids, values, bottom=list(bottom.values()), label=intent, alpha=0.8)
            bottom = {npc: bottom[npc] + intent_ticks[intent][npc] for npc in self.npc_ids}
        ax.set_ylabel("Тики")
        ax.set_title("Распределение намерений по NPC")
        ax.legend(bbox_to_anchor=(1.05, 1), loc="upper left")
        ax.grid(True, alpha=0.3, axis="y")
        fig.tight_layout()
        fig.savefig(f"{path_prefix}_intents.png", dpi=150)
        plt.close(fig)

        print(f"[REPORTER] Графики сохранены: {path_prefix}_*.png")


def save_beliefs_report(
    npc_beliefs: Dict[str, List[Any]],
    l1_chronicle: Optional["L1Chronicle"],
    path: str = "sandbox_beliefs.md",
) -> None:
    """Отчёт по убеждениям (L2.5) и хронике (L1) — вынесено из старого main()."""
    print("\n[REPORTER] Формирование отчёта убеждений...")
    with open(path, "w", encoding="utf-8") as f:
        f.write("# Убеждения NPC (L2.5) и Хроника (L1)\n\n")

        # L1: Статистика по хронике
        f.write("## Накопленные события (L1 Chronicle)\n\n")
        f.write("| NPC | Событий в L1 |\n")
        f.write("|-----|--------------|\n")
        if l1_chronicle is not None:
            for _nid in npc_beliefs.keys():
                _events = l1_chronicle.query_raw(_nid)
                f.write(f"| {_nid} | {len(_events)} |\n")

        # L2.5: Кристаллизованные убеждения
        f.write("\n## Кристаллизованные убеждения (L2.5)\n\n")
        f.write("| NPC | Источник | Трейт | Вес |\n")
        f.write("|-----|----------|-------|-----|\n")
        for _nid, _beliefs in npc_beliefs.items():
            if _beliefs:
                for b in _beliefs:
                    if b.weight > 0.01:
                        f.write(f"| {_nid} | {b.source_id} | {b.trait} | {b.weight:.2f} |\n")
    print(f"[REPORTER] Убеждения сохранены: {path}")
