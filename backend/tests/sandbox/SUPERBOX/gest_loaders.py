r"""
sandbox_loaders.py — Часть 2/5 пакета NPC-сэндбокса.

Загрузка NPC и построение экономических профилей.
Вынесено из npc_sandbox.py (реорганизация, этап 3 ТЗ V0.5.4.8.1.1).

Ремонты против старого npc_sandbox.py:
  - путь runtime-сохранения: parents[4] = корень проекта
    (старый parent.parent указывал на backend/tests/sandbox/saves — мимо);
  - npc_overrides применяются к сырому dict ДО загрузки состояния
    (старый блок был сломан: индексация npc_tuple[0] на dict).
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Any, Dict, List

from tests.sandbox.SUPERBOX.gest_config import SandboxConfig

if TYPE_CHECKING:
    from app.models.economy import EconomicProfile


def _project_root() -> Path:
    """Корень проекта: backend/tests/sandbox/SUPERBOX/ -> на 4 уровня выше."""
    return Path(__file__).resolve().parents[4]


def load_npcs(config: SandboxConfig) -> List[Dict[str, Any]]:
    """Загружает NPC через load_npcs_merged: static из config/npc/ + runtime overlay."""
    from app.services.npc.npc_loader import load_npcs_merged

    root = _project_root()
    runtime_path = root / "saves" / config.campaign_id / "npc_runtime.json"
    if not runtime_path.exists():
        # Fallback: data/campaigns (дефолтный _saves_dir в game_loop)
        runtime_path = root / "data" / "campaigns" / config.campaign_id / "npc_runtime.json"

    try:
        # ADR-S96.4: Self-seeding sandbox. Если runtime_path не существует,
        # load_npcs_merged загрузит чистый static из config/npc/individuals/.
        if runtime_path.exists():
            raw_npcs = load_npcs_merged(runtime_path=runtime_path)
            print(f"[SANDBOX] Загружен runtime: {runtime_path}")
        else:
            print("[SANDBOX] npc_runtime.json не найден. Self-seeding из static config...")
            raw_npcs = load_npcs_merged()  # Без аргументов = чистый static
    except Exception as e:
        print(f"[SANDBOX] load_npcs_merged ошибка: {e}")
        return []

    result = []
    for raw in raw_npcs:
        npc_id = raw.get("id") or raw.get("npc_id")
        if not npc_id:
            continue
        tier = raw.get("tier", "minor")
        if config.include_tiers and tier not in config.include_tiers:
            continue
        if config.only_npcs and npc_id not in config.only_npcs:
            continue
        result.append(raw)

    return result


def apply_npc_overrides(npc_data: List[Dict[str, Any]], overrides: Dict[str, Dict[str, Any]]) -> None:
    """Применяет переопределения к сырому NPC-dict ДО загрузки состояния."""
    if not overrides:
        return
    applied = 0
    for npc_id, fields in overrides.items():
        for raw in npc_data:
            if (raw.get("id") or raw.get("npc_id")) == npc_id:
                for key, value in fields.items():
                    raw[key] = value
                    applied += 1
    if applied:
        print(f"[SANDBOX] Применено overrides: {applied} полей")


def preload_npc_contexts(npc_data: List[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    """Предзагрузка state/profile — ONE TIME, не каждый тик.

    Без предзагрузки мутации (стресс, intent, черты) теряются между тиками.
    """
    from app.services.npc.npc_loader import load_l2_state_from_runtime_dict, load_profile_from_legacy_json

    npc_contexts: Dict[str, Dict[str, Any]] = {}
    for npc_raw in npc_data:
        npc_id = npc_raw.get("id", "unknown")
        state_l2 = load_l2_state_from_runtime_dict(npc_raw)
        profile_l0 = load_profile_from_legacy_json(npc_raw)
        # ADR-HP-UNIFICATION: canonical HP в body_state["current_hp"];
        # отсутствие body_state у static-NPC = здоров (100), а не мёртв
        _hp_val = float(state_l2.body_state.get("current_hp", 100.0)) if state_l2.body_state else 100.0
        if _hp_val <= 0:
            print(f"[GEST] Пропуск {npc_id}: hp=0 (мёртв)")
            continue
        npc_contexts[npc_id] = {
            "state": state_l2,
            "profile": profile_l0,
        }
    return npc_contexts


def create_player_profile() -> "EconomicProfile":
    """Игрок в экономическом контуре (P8): стартовый капитал и запас еды."""
    from app.models.economy import EconomicProfile, Need, NeedType

    player_ep = EconomicProfile(
        npc_id="player",
        gold=48.0,  # Стартовый капитал игрока (из body_state["money"])
        goods={"food": 3.0},  # Стартовый запас еды
        base_needs=[
            Need(need_type=NeedType.FOOD, base_urgency=0.0, budget_share=0.3),
            Need(need_type=NeedType.INCOME, base_urgency=0.3, budget_share=0.5),
            Need(need_type=NeedType.SHELTER, base_urgency=0.1, budget_share=0.1),
            Need(need_type=NeedType.SOCIAL, base_urgency=0.15, budget_share=0.1),
        ],
    )
    print(f"[SANDBOX] Игрок добавлен в экономику: {player_ep.gold}G, food={player_ep.goods.get('food', 0.0)}")
    return player_ep


def apply_lore_obligations(eco_profiles: Dict[str, "EconomicProfile"]) -> None:
    """Реальные долги по лору (P8) — через живой механизм Obligation."""
    from app.models.economy import Obligation

    # Торнин должен Гильдии Воров (Тень - сборщик)
    _tavern_ep = eco_profiles.get("tavern_keeper_tornin")
    if _tavern_ep:
        _tavern_ep.obligations.append(
            Obligation(
                obligation_type="debt_to_guild",
                amount=50.0,
                due_in_ticks=72,  # 3 дня на возврат
                penalty_per_tick=0.05,
                creditor_id="thief_shadow",
            )
        )
        print("[SANDBOX] Лор: Торнин должен 50.0G Гильдии Воров (срок: 72 тика)")

    # Горан должен криминалам за провал поставки
    _goran_ep = eco_profiles.get("merchant_goran")
    if _goran_ep:
        _goran_ep.obligations.append(
            Obligation(
                obligation_type="debt_to_criminals",
                amount=100.0,
                due_in_ticks=48,  # 2 дня на возврат
                penalty_per_tick=0.08,  # Криминалы давят сильнее
                creditor_id="criminals",
            )
        )
        print("[SANDBOX] Лор: Горан должен 100.0G криминалам (срок: 48 тиков)")


# Личные запасы — то, что NPC ест/использует сам
ROLE_GOODS = {
    "Хозяин таверны": {"food": 5},
    "Служанка таверны": {"food": 1},
    "Торговец тканями": {"food": 3},
    "Кузнец": {"food": 3},
    "Стражник городских ворот": {"food": 2},
    "Вор": {"food": 1},
}
# Товар на продажу — только торговцы и ремесленники
ROLE_STOCK = {
    "Хозяин таверны": {"food": 20, "ale": 30, "room_rent": 5},
    "Служанка таверны": {},
    "Торговец тканями": {"cloth": 50, "silk": 10},
    "Кузнец": {"iron": 30, "tools": 5},
    "Стражник городских ворот": {},
    "Вор": {},
}
# Расходы пересчитаны под реальные цены (food=0.03G, 3×/день = 0.09G)
ROLE_EXPENSES = {
    "Хозяин таверны": {"supplies": 0.15, "maintenance": 0.1},  # закупка зерна, ремонт
    "Служанка таверны": {"food": 0.1},  # еда (кров+еда от хозяина)
    "Торговец тканями": {"food": 0.1, "rent_stall": 0.3},  # еда + аренда лотка
    "Кузнец": {"coal": 0.2, "food": 0.1},  # уголь + еда
    "Стражник городских ворот": {"food": 0.1, "equipment": 0.05},  # еда + ремонт снаряжения
    "Вор": {"food": 0.1},  # еда
}


def create_eco_profiles(npc_data: List[Dict[str, Any]]) -> Dict[str, "EconomicProfile"]:
    """Создаёт экономические профили через единую фабрику + PsychoEconomy."""
    from app.models.economy import NeedType
    from app.services.economy.profile_factory import create_profile_from_npc
    from app.services.economy.psycho_economy import PsychoEconomy, PsychoProfile

    profiles: Dict[str, EconomicProfile] = {}
    print("[PSYCHO] Индивидуальные параметры:")

    for npc_raw in npc_data:
        npc_id = npc_raw.get("id", "unknown")
        title = npc_raw.get("status_profile", {}).get("title", "")

        # Психологический профиль из JSON drives
        drives_raw = npc_raw.get("drives", {})
        psycho = PsychoEconomy(
            PsychoProfile(
                control=float(drives_raw.get("control", 0.25)),
                significance=float(drives_raw.get("significance", 0.25)),
                fear=float(drives_raw.get("fear", 0.25)),
                desire=float(drives_raw.get("desire", 0.25)),
            )
        )

        # Фабрика создаёт профиль с едиными потребностями
        goods = dict(ROLE_GOODS.get(title, ROLE_GOODS["Вор"]))
        ep = create_profile_from_npc(
            npc_data=npc_raw,
            goods=goods,
            psycho=psycho,
        )
        ep.expense_categories = dict(ROLE_EXPENSES.get(title, ROLE_EXPENSES["Вор"]))
        # Товар на продажу — только для торговцев/ремесленников
        ep.stock_for_sale = dict(ROLE_STOCK.get(title, ROLE_STOCK["Вор"]))

        # Сохраняем PsychoEconomy для использования в trade/consumption
        ep._psycho = psycho
        profiles[npc_id] = ep

    # Выводим после создания
    for pid, p in profiles.items():
        psy = getattr(p, "_psycho", None)
        if psy:
            mods = psy._calculate_all_modifiers()
            print(
                f"  {pid}: еда×{mods.get(NeedType.FOOD, 1):.2f} "
                f"доход×{mods.get(NeedType.INCOME, 1):.2f} "
                f"ест каждые {psy.get_consumption_frequency()} тиков "
                f"копит={psy.get_savings_tendency():.0%} "
                f"риск={psy.get_risk_tolerance():.0%}"
            )
    return profiles
