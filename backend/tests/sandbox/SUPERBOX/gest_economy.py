r"""
gest_economy.py — Часть 4/5 пакета GLOBAL_Economix_Sandbox_scenario (GEST).

Экономический мин-контур сэндбокса на живых опорах.
Переписан из npc_sandbox.py (реорганизация, этап 3 ТЗ V0.5.4.8.1.1).

НЕ воскрешено (маркер S313, Mode недописан владельцем):
  TransactionEngine / TradeResolver / RandomMarketState / TravellerGenerator.
Вместо них — симуляционная имитация уровня сэндбокса:
  - обязательства: живой EconomicProfile.tick_obligations() + Obligation;
  - контракты: ежедневные выплаты работодатель -> работник (метка [WAGE]);
  - торговля: парный обмен gold<->goods по GOODS_PRICES из stock_for_sale;
  - странник: внешний шок спроса раз в TRAVELLER_INTERVAL тиков;
  - дневные проверки INCOME/SOCIAL: живой прод-аналог EconomyTracker
    (app/services/economy/economy_tracker.py) — подключает оркестратор.

Мутации только на EconomicProfile (модель данных) — NPCState не трогается,
замок D2 не затрагивается.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Dict, List, Optional

from app.core.constants import GOODS_PRICES

if TYPE_CHECKING:
    from app.models.economy import EconomicProfile
    from app.services.economy.economy_tracker import EconomyTracker


# ── Трудовые контракты ──


@dataclass
class EmploymentContract:
    """Ежедневная выплата работодатель -> работник (без TransactionEngine)."""

    employer_id: str
    employee_id: str
    wage: float  # G за день
    job_type: str = "employment"


# (работодатель, работник, дневная_зарплата)
EMPLOYMENT_CONTRACTS = [
    # Служанка: кров+еда от хозяина, мелкие деньги — 0.3G/день
    ("tavern_keeper_tornin", "maid_lusya", 0.3),
    # Стражник: наёмник, еда включена — 0.7G/день
    ("merchant_goran", "guard_borko", 0.7),
]


def setup_employment_contracts(eco_profiles: Dict[str, "EconomicProfile"]) -> List[EmploymentContract]:
    """Создаёт начальные трудовые контракты для симуляции."""
    contracts: List[EmploymentContract] = []
    for employer_id, employee_id, daily_wage in EMPLOYMENT_CONTRACTS:
        employer = eco_profiles.get(employer_id)
        employee = eco_profiles.get(employee_id)
        if not employer or not employee:
            print(f"[GEST] Пропуск контракта: {employer_id} → {employee_id} (нет профиля)")
            continue
        contracts.append(EmploymentContract(employer_id=employer_id, employee_id=employee_id, wage=daily_wage))
        print(f"[GEST] Контракт: {employer_id} → {employee_id} ({daily_wage}G/день)")
    return contracts


def process_daily_wages(
    contracts: List[EmploymentContract],
    eco_profiles: Dict[str, "EconomicProfile"],
    tracker: "EconomyTracker",
    tick: int,
) -> None:
    """Дневная выплата зарплат: деньги двигаются, доход идёт в трекер INCOME."""
    for contract in contracts:
        employer = eco_profiles.get(contract.employer_id)
        employee = eco_profiles.get(contract.employee_id)
        if not employer or not employee:
            continue
        if not employer.can_afford(contract.wage):
            print(f"[WAGE] {contract.employer_id} не может выплатить {contract.wage}G → {contract.employee_id}")
            continue
        employer.spend(contract.wage)
        employee.receive(contract.wage)
        tracker.record_income(contract.employee_id, contract.wage)
        print(f"[WAGE] {contract.employer_id} → {contract.employee_id}: {contract.wage}G (тик {tick})")


def tick_all_obligations(eco_profiles: Dict[str, "EconomicProfile"]) -> None:
    """P8: уменьшаем due_in_ticks для всех NPC (живой механизм Obligation)."""
    for ep in eco_profiles.values():
        if ep:
            ep.tick_obligations()


# ── Торговля (мин-версия) ──


@dataclass
class TradeOutcome:
    """Итог одной сделки (для лога [TRADE] и накопления дохода продавца)."""

    buyer_id: str
    seller_id: str
    goods: Dict[str, float]
    price: float
    success: bool = True
    reason: str = ""


FOOD_RESERVE = 3.0  # дневной запас порций еды, который NPC держит про запас


def _execute_purchase(
    eco_profiles: Dict[str, "EconomicProfile"],
    buyer_id: str,
    seller_id: str,
    good_id: str,
    amount: float,
    tracker: "EconomyTracker",
) -> Optional[TradeOutcome]:
    """Парный обмен gold<->goods по GOODS_PRICES. None = сделка невозможна."""
    buyer = eco_profiles.get(buyer_id)
    seller = eco_profiles.get(seller_id)
    if not buyer or not seller or buyer_id == seller_id:
        return None
    if not seller.has_stock(good_id, amount):
        return None
    price = amount * GOODS_PRICES.get(good_id, 0.1)
    if not buyer.can_afford(price):
        return None
    seller.remove_stock(good_id, amount)
    buyer.spend(price)
    # Купленное — в личные запасы покупателя (модель данных, не NPCState)
    buyer.goods[good_id] = buyer.goods.get(good_id, 0.0) + amount
    seller.receive(price)
    tracker.record_income(seller_id, price)
    return TradeOutcome(buyer_id=buyer_id, seller_id=seller_id, goods={good_id: amount}, price=price)


def _find_seller(eco_profiles: Dict[str, "EconomicProfile"], good_id: str, exclude_id: str) -> Optional[str]:
    """Продавец с наибольшим стоком товара (не сам покупатель, не игрок)."""
    best_id = None
    best_amount = 0.0
    for seller_id, seller in eco_profiles.items():
        if not seller or seller_id == exclude_id or seller_id == "player":
            continue
        amount = seller.stock_for_sale.get(good_id, 0.0)
        if amount > best_amount:
            best_id = seller_id
            best_amount = amount
    return best_id


def resolve_tick_trades(
    eco_profiles: Dict[str, "EconomicProfile"],
    trade_intents: Dict[str, float],
    tracker: "EconomyTracker",
) -> List[TradeOutcome]:
    """Мин-торговля: 1) явные trade-инты, 2) докупка еды по голоду, 3) аренда жилья."""
    outcomes: List[TradeOutcome] = []

    # Проход 0: NPC сам выбрал intent=trade — берёт самый доступный товар
    for buyer_id in trade_intents:
        buyer = eco_profiles.get(buyer_id)
        if not buyer or not buyer.stock_for_sale and not buyer.goods:
            pass  # покупатель без запасов всё равно может быть покупателем
        best_good = None
        best_amount = 0.0
        for good_id in GOODS_PRICES:
            for seller_id, seller in eco_profiles.items():
                if not seller or seller_id == buyer_id or seller_id == "player":
                    continue
                amount = min(seller.stock_for_sale.get(good_id, 0.0), 1.0)
                if amount > best_amount:
                    best_good = good_id
                    best_amount = amount
        if best_good:
            tr = _execute_purchase(
                eco_profiles, buyer_id, _find_seller(eco_profiles, best_good, buyer_id), best_good, 1.0, tracker
            )
            if tr:
                outcomes.append(tr)
                goods_str = "+".join(f"{k}×{v:.0f}" for k, v in tr.goods.items())
                print(f"[TRADE] {tr.buyer_id} покупает {goods_str} у {tr.seller_id} за {tr.price}G")

    # Проход 1: базовый инстинкт — докупка еды при голоде (без intent)
    for buyer_id, buyer in eco_profiles.items():
        if not buyer or buyer_id == "player":
            continue
        food_need = next((n for n in buyer.base_needs if n.need_type.value == "food"), None)
        if not food_need or food_need.effective_urgency < 0.4:
            continue
        have = buyer.goods.get("food", 0.0)
        want = int(min(FOOD_RESERVE - have, FOOD_RESERVE))
        if want < 1.0:
            continue
        seller_id = _find_seller(eco_profiles, "food", buyer_id)
        if not seller_id:
            continue
        tr = _execute_purchase(eco_profiles, buyer_id, seller_id, "food", float(want), tracker)
        if tr:
            outcomes.append(tr)
            goods_str = "+".join(f"{k}×{v:.0f}" for k, v in tr.goods.items())
            print(f"[TRADE] {tr.buyer_id} покупает {goods_str} у {tr.seller_id} за {tr.price}G")

    # Проход 2: аренда жилья (SHELTER) — игрок и NPC без крыши
    p_ep = eco_profiles.get("player")
    if p_ep:
        shelter_need = next((n for n in p_ep.base_needs if n.need_type.value == "shelter"), None)
        if shelter_need and shelter_need.effective_urgency > 0.3:
            seller_id = _find_seller(eco_profiles, "room_rent", "player")
            if seller_id:
                tr = _execute_purchase(eco_profiles, "player", seller_id, "room_rent", 1.0, tracker)
                if tr:
                    outcomes.append(tr)
                    print(f"[TRADE] player покупает room_rent×1 у {seller_id} за {tr.price}G")

    return outcomes


# ── Странник (внешний шок спроса) ──

TRAVELLER_INTERVAL = 72  # попытка раз в 3 дня


def maybe_traveller(
    tick: int,
    eco_profiles: Dict[str, "EconomicProfile"],
    tracker: "EconomyTracker",
) -> Optional[str]:
    """Странник ТОЛЬКО покупает — продаёт нельзя, нет цепочек использования.

    Когда появятся: iron→tools craft, lockpick→steal, silk→status — добавим продажи.
    """
    if tick % TRAVELLER_INTERVAL != 0:
        return None
    if random.random() > 0.5:
        return None

    wants = random.choice([{"food": 5.0}, {"ale": 10.0}, {"cloth": 2.0}, {"tools": 1.0}])
    gold_budget = 2.0
    wants_str = ", ".join(f"{k}×{v:.0f}" for k, v in wants.items())
    print(f"[TRAVELLER] Странник хочет: {wants_str} (бюджет {gold_budget}G)")

    for good_id, amount in wants.items():
        for seller_id, seller in eco_profiles.items():
            if not seller or seller_id == "player":
                continue
            if seller.has_stock(good_id, amount):
                cost = amount * GOODS_PRICES.get(good_id, 0.1)
                if cost <= gold_budget:
                    seller.remove_stock(good_id, amount)
                    seller.receive(cost)
                    tracker.record_income(seller_id, cost)
                    gold_budget -= cost
                    print(f"  [BUY] {amount:.0f}×{good_id} у {seller_id} за {cost:.2f}G")
                    break
    return wants_str


# ── Производство / расходы / потребление ──

# Производство: один котёл похлёбки = 15-20 порций (историческая реальность)
PRODUCTION_RATES = {
    "tavern_keeper_tornin": {"food": 30, "ale": 10},  # большой котёл похлёбки + бочка эля
    "blacksmith_orm": {"tools": 1},  # кует инструменты
    "merchant_goran": {},  # торговец не производит, перепродаёт
}


def produce_daily(eco_profiles: Dict[str, "EconomicProfile"]) -> None:
    """Восполнение stock_for_sale каждый день: тавернщик варит, кузнец кует."""
    for producer_id, products in PRODUCTION_RATES.items():
        ep = eco_profiles.get(producer_id)
        if not ep:
            continue
        for good_id, amount in products.items():
            ep.stock_for_sale[good_id] = ep.stock_for_sale.get(good_id, 0.0) + amount


def apply_daily_expenses(eco_profiles: Dict[str, "EconomicProfile"]) -> List[str]:
    """Фактическое списание ежедневных расходов. Возвращает id банкротов (стресс пишет оркестратор)."""
    bankrupt: List[str] = []
    for npc_id, ep in eco_profiles.items():
        if not ep:
            continue
        daily_cost = sum(ep.expense_categories.values())
        if daily_cost <= 0:
            continue
        if ep.can_afford(daily_cost):
            ep.spend(daily_cost)
            print(f"[EXPENSE] {npc_id} потратил {daily_cost:.2f}G (осталось {ep.gold:.2f}G)")
        else:
            # Банкротство — списываем всё что есть; стресс добавит оркестратор
            _spent = ep.gold
            ep.spend(_spent)
            print(f"[BANKRUPT] {npc_id} не может оплатить {daily_cost:.2f}G (заплатил {_spent:.2f}G) — СТРЕСС!")
            bankrupt.append(npc_id)
    return bankrupt


def consume_food(eco_profiles: Dict[str, "EconomicProfile"]) -> None:
    """Еда — базовый инстинкт, не психологическое решение.

    Психология влияет на decay_rate (как быстро голодает), не на акт еды.
    """
    for npc_id, ep in eco_profiles.items():
        if not ep:
            continue
        # Ищем еду в личных запасах ИЛИ в stock_for_sale (тавернщик ест своё)
        food = ep.goods.get("food", 0.0)
        food_source = "goods"
        if food < 1.0 and ep.stock_for_sale.get("food", 0.0) >= 1.0:
            food = ep.stock_for_sale.get("food", 0.0)
            food_source = "stock"
        if food < 1.0:
            continue  # нечего есть

        food_need = next((n for n in ep.base_needs if n.need_type.value == "food"), None)
        if not food_need:
            continue

        # Есть если голоден (urgency >= 0.4 — базовый порог голода)
        if food_need.effective_urgency >= 0.4:
            if food_source == "stock":
                ep.remove_stock("food", amount=1.0)
            else:
                ep.remove_good("food", amount=1.0)
            ep.satisfy_need(food_need.need_type)
            remaining = ep.goods.get("food", 0.0) + ep.stock_for_sale.get("food", 0.0)
            print(
                f"[EAT] {npc_id}: поел из {food_source} (urgency={food_need.effective_urgency:.2f} food_left={remaining:.0f})"
            )
