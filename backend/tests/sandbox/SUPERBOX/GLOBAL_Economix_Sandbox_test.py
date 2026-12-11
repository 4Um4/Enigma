r"""
GLOBAL_Economix_Sandbox_test (GEST) — автономная экономическая симуляция NPC.

Полностью переписанный аналог npc_sandbox.py (реорганизация, этап 3 ТЗ V0.5.4.8.1.1).
Пакет: gest_config / gest_loaders / gest_tick / gest_economy / gest_report + этот оркестратор.

Запуск (через ангар SUPERBOX):
  cd backend
  python -m tests.sandbox.SUPERBOX.run npc quick_debug   # 168 тиков (1 неделя)
  python -m tests.sandbox.SUPERBOX.run npc full_test     # 1800 тиков (75 дней)

Симулирует без pygame/LLM:
- NeedEngine.tick() — рост потребностей
- DecisionHub.compute() — решения NPC
- StateApplicator — применение дельт
- BreakProgressEngine / аффективный конвейер / stress_calculator
- Экономический мин-контур (gest_economy): контракты, торговля, странник,
  производство, расходы, банкротство, обязательства через Obligation
- Дневные проверки INCOME/SOCIAL — живой прод-аналог EconomyTracker

Выводит: консольную таблицу по тикам, итоги с вердиктами, CSV, графики
(sandbox_results.csv, sandbox_chart_*.png, sandbox_beliefs.md).

D2-ЗАМОК: этот модуль — единственный в пакете с прямыми мутациями
NPCState/PerceptualKernel; исключение {"*"} в app/models/npc_state.py.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Dict, List

# SUPERBOX — добавляем backend/ в path (на 3 уровня выше)
sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from tests.sandbox.SUPERBOX.gest_config import TICK_PRESETS, SandboxConfig, TickSnapshot
from tests.sandbox.SUPERBOX.gest_economy import (
    apply_daily_expenses,
    consume_food,
    maybe_traveller,
    process_daily_wages,
    produce_daily,
    resolve_tick_trades,
    setup_employment_contracts,
    tick_all_obligations,
)
from tests.sandbox.SUPERBOX.gest_loaders import (
    apply_lore_obligations,
    apply_npc_overrides,
    create_eco_profiles,
    create_player_profile,
    load_npcs,
    preload_npc_contexts,
)
from tests.sandbox.SUPERBOX.gest_report import SandboxReporter, save_beliefs_report
from tests.sandbox.SUPERBOX.gest_tick import emotion_label, run_npc_tick


class GESTSandbox:
    """Ядро симуляции. Не зависит от pygame/LLM. Работает чисто на Python."""

    def __init__(self, config: SandboxConfig) -> None:
        self.config = config
        self.snapshots: List[TickSnapshot] = []
        self.npc_beliefs: Dict[str, List] = {}
        self.l1_chronicle: Any = None
        self.trade_intents: Dict[str, float] = {}

    def run(self) -> List[TickSnapshot]:
        """Запускает симуляцию, возвращает список слепков."""
        from app.models.economy import NeedType
        from app.models.npc_state import _emotion_from_str
        from app.services.economy.economic_modifier import EconomicModifier
        from app.services.economy.economy_tracker import EconomyTracker
        from app.services.economy.need_engine import NeedEngine
        from app.services.events.event_types import EventType
        from app.services.npc.belief_crystallization_engine import BeliefCrystallizationEngine
        from app.services.npc.decision_hub import DecisionHub
        from app.services.npc.decision_hub import EventContext as HubEventContext
        from app.services.npc.drive_resolver import DriveResolver
        from app.services.npc.l1_chronicle import L1Chronicle
        from app.services.npc.pattern_detector import PatternDetector
        from app.services.npc.state_applicator import StateApplicator

        # 1. Загружаем NPC из кампании
        npc_data = load_npcs(self.config)
        if not npc_data:
            print("[GEST] Ошибка: NPC не найдены")
            return []

        _names = [n.get("id", "?") for n in npc_data]
        print(f"[GEST] Загружено {len(npc_data)} NPC: {_names}")
        print(f"[GEST] Тиков: {self.config.tick_count}, локация: {self.config.location}")
        print()

        # 2. Применяем overrides (к сырому dict, ДО загрузки состояния)
        apply_npc_overrides(npc_data, self.config.npc_overrides)

        # 3. Экономические профили + игрок + лорные долги
        eco_profiles = create_eco_profiles(npc_data)
        eco_profiles["player"] = create_player_profile()
        apply_lore_obligations(eco_profiles)

        # 4. Движки
        hub = DecisionHub()
        need_engine = NeedEngine()
        eco_mod = EconomicModifier()
        applicator = StateApplicator(relationship_store=None)
        drive_resolver = DriveResolver()
        tracker = EconomyTracker()
        contracts = setup_employment_contracts(eco_profiles)

        # P8: L1/L2.5 Идентичность и Убеждения
        self.l1_chronicle = L1Chronicle(store=None)  # In-memory only
        pattern_detector = PatternDetector(chronicle=self.l1_chronicle)
        belief_engine = BeliefCrystallizationEngine()
        self.npc_beliefs = {nid: [] for nid in eco_profiles}

        # 5. Предзагрузка state/profile — ONE TIME, не каждый тик
        npc_contexts = preload_npc_contexts(npc_data)

        # 6. Цикл тиков
        for tick in range(1, self.config.tick_count + 1):
            print(f"[GEST] === TICK {tick} ===")

            # P8: Тик потребностей игрока (растёт голод)
            p_ep = eco_profiles.get("player")
            if p_ep:
                need_engine.tick(p_ep)
                # Игрок автоматически ест, если голоден и есть еда
                for need in p_ep.base_needs:
                    if need.need_type == NeedType.FOOD and need.is_urgent:
                        if p_ep.has_good("food", 1.0):
                            p_ep.remove_good("food", 1.0)
                            p_ep.satisfy_need(NeedType.FOOD)
                            print(f"[PLAYER] Съедена еда (остаток: {p_ep.goods.get('food', 0.0):.1f})")

            # P8: Тик обязательств + потребление еды (базовый инстинкт)
            tick_all_obligations(eco_profiles)
            consume_food(eco_profiles)

            # Формируем событие world_tick
            tick_event = HubEventContext(
                event_type=EventType.WORLD_TICK,
                actor_id="gest",
                success=True,
                intensity=0.3,
                distance=0.0,
                witness_count=0,
                location=self.config.location,
                scene_flags=set(),
                scene_facts=[],
            )

            for npc_id, ctx in npc_contexts.items():
                state_l2 = ctx["state"]
                profile_l0 = ctx["profile"]
                ep = eco_profiles.get(npc_id)

                # Сохраняем предыдущее состояние для дельт
                _cur_hp = float(state_l2.body_state.get("current_hp", 100.0)) if state_l2.body_state else 100.0
                prev = {
                    "stress": state_l2.stress,
                    "gold": ep.gold if ep else 0.0,
                    "hp": _cur_hp,
                }

                # === ТИК-КОНВЕЙЕР (сервисные вызовы, без мутаций) ===
                result = run_npc_tick(
                    npc_id=npc_id,
                    state_l2=state_l2,
                    profile_l0=profile_l0,
                    ep=ep,
                    tick_event=tick_event,
                    tick=tick,
                    need_engine=need_engine,
                    eco_mod=eco_mod,
                    hub=hub,
                    drive_resolver=drive_resolver,
                    applicator=applicator,
                )
                new_state = result.new_state

                # === D2-ЗОНА: прямые записи в состояние ===

                # P8: BreakProgressEngine — применение дельт
                if result.break_deltas is not None:
                    _bd = result.break_deltas
                    new_state.identity_integrity = max(
                        0.0, min(1.0, new_state.identity_integrity + _bd.identity_integrity_delta)
                    )
                    new_state.pressure_resistance = max(
                        0.0, min(2.0, new_state.pressure_resistance + _bd.pressure_resistance_delta)
                    )
                    if _bd.recent_failures_delta != 0:
                        _rf = getattr(new_state, "recent_failures", 0) + _bd.recent_failures_delta
                        new_state.recent_failures = max(0, _rf)
                    if _bd.identity_integrity_delta < -0.01:
                        print(
                            f"[BREAK] {npc_id} integrity={new_state.identity_integrity:.3f} (Δ {_bd.identity_integrity_delta:.4f})"
                        )

                # P8: Голод = телесный дистресс -> PerceptualKernel ДО аффективного конвейера
                if ep:
                    food_need = next((n for n in ep.base_needs if n.need_type == NeedType.FOOD), None)
                    if food_need and food_need.effective_urgency > 0.6:
                        new_state.perceptual_kernel.somatic_urgency = max(
                            new_state.perceptual_kernel.somatic_urgency, food_need.effective_urgency
                        )
                        # Смерть от голода только при максимуме и без еды
                        if food_need.effective_urgency >= 0.95 and not ep.has_good("food", 1.0):
                            # ADR-HP-UNIFICATION: canonical HP в body_state["current_hp"]
                            if not new_state.body_state:
                                new_state.body_state = {}
                            _hp_new = max(0.0, float(new_state.body_state.get("current_hp", 100.0)) - 2.0)
                            new_state.body_state["current_hp"] = _hp_new
                            print(f"[STARVATION] {npc_id} голодает! HP -2 (осталось {_hp_new:.0f})")
                            if _hp_new <= 0:
                                print(f"[DEATH] {npc_id} умер от голода!")

                # Стресс от нищеты = потеря контроля (uncertainty)
                if new_state.stress > 30.0:
                    _stress_norm = min(1.0, new_state.stress / 100.0)
                    new_state.perceptual_kernel.uncertainty = max(
                        new_state.perceptual_kernel.uncertainty, _stress_norm
                    )

                # P8: Декей PerceptualKernel и affective_load (Фаза 0.5)
                _pk = new_state.perceptual_kernel
                _pk.threat_gradient = max(0.0, _pk.threat_gradient - 0.1)
                _pk.uncertainty = max(0.0, _pk.uncertainty - 0.05)
                _pk.anomaly_score = max(0.0, _pk.anomaly_score - 0.05)
                _pk.somatic_urgency = max(0.0, _pk.somatic_urgency - 0.1)
                new_state.affective_load = max(0.0, new_state.affective_load - 0.05)

                # === АФФЕКТИВНЫЕ ЗАПИСИ (Фаза 9.1) ===
                if result.affective_new_load is not None:
                    new_state.affective_load = result.affective_new_load
                    new_state.affective_memory = result.affective_new_memory
                    if result.affective_stress_delta:
                        new_state.stress = min(100.0, new_state.stress + result.affective_stress_delta)
                    if result.affective_emotion_tag:
                        new_state.emotion = _emotion_from_str(result.affective_emotion_tag)

                # === ЭКОНОМИЧЕСКИЙ И ПОТРЕБНОСТНЫЙ СТРЕСС ===
                if ep and result.econ_stress > 0:
                    new_state.stress = min(100.0, new_state.stress + result.econ_stress)

                # === TICK RECOVERY ===
                # В мирном тике без стрессоров — восстановление раз в "день".
                is_rest_tick = tick % self.config.actions_per_day == 0
                if is_rest_tick:
                    # Ночь = полный сон (15 ед.), не лёгкая передышка (5 ед.)
                    new_state = applicator.apply_tick_recovery(new_state, is_sleeping=True)
                    # Таверна = крыша над головой (SHELTER удовлетворяется nightly)
                    if self.config.locked and ep:  # запертая сцена = есть укрытие
                        ep.satisfy_need(NeedType.SHELTER)

                    # P8: Лорные ночные взаимодействия (один раз за ночь, через Торнина)
                    if npc_id == "tavern_keeper_tornin":
                        from app.domain.identity_events import TraitDriftEvent

                        _goran_ep = eco_profiles.get("merchant_goran")
                        _borko_ep = eco_profiles.get("guard_borko")
                        _shadow_ep = eco_profiles.get("thief_shadow")

                        # 1. Взятка: Горан -> Борко
                        if _goran_ep and _borko_ep and _goran_ep.can_afford(5.0):
                            _goran_ep.spend(5.0)
                            _borko_ep.receive(5.0)
                            print("[NIGHT] Взятка: Горан заплатил Борко 5.0G")
                            self.l1_chronicle.append(
                                TraitDriftEvent(
                                    tick_id=tick,
                                    target_id="guard_borko",
                                    source_id="merchant_goran",
                                    effect_value=1.0,
                                    event_type="bribe",
                                )
                            )

                        # 2. Шантаж: Тень -> Горан
                        if _goran_ep and _shadow_ep and _goran_ep.can_afford(10.0):
                            _goran_ep.spend(10.0)
                            _shadow_ep.receive(10.0)
                            print("[NIGHT] Шантаж: Горан заплатил Тени 10.0G")
                            self.l1_chronicle.append(
                                TraitDriftEvent(
                                    tick_id=tick,
                                    target_id="merchant_goran",
                                    source_id="thief_shadow",
                                    effect_value=-1.0,
                                    event_type="blackmail",
                                )
                            )
                            _goran_ctx = npc_contexts.get("merchant_goran")
                            if _goran_ctx and _goran_ctx["state"]:
                                _goran_ctx["state"].stress = min(100.0, _goran_ctx["state"].stress + 5.0)

                # Сохраняем состояние для следующего тика
                ctx["state"] = new_state

                # Трекеры для дневных проверок (живой EconomyTracker)
                if result.talk_initiated:
                    tracker.record_talk(npc_id, tick)
                if result.intent == "trade":
                    self.trade_intents[npc_id] = result.intent_score

                # === СНЕПОТ ===
                if tick % self.config.snapshot_interval == 0:
                    max_urgency = 0.0
                    if ep:
                        for need in ep.base_needs:
                            if need.effective_urgency > max_urgency:
                                max_urgency = need.effective_urgency

                    _display_load = result.affective_new_load if result.affective_new_load is not None else 0.0
                    _snap_hp = float(new_state.body_state.get("current_hp", 100.0)) if new_state.body_state else 100.0
                    _snap_max_hp = float(new_state.body_state.get("max_hp", 100.0)) if new_state.body_state else 100.0
                    snap = TickSnapshot(
                        tick=tick,
                        npc_id=npc_id,
                        hp=int(round(_snap_hp)),
                        max_hp=int(round(_snap_max_hp)),
                        stress=round(new_state.stress, 2),
                        resentment=round(new_state.resentment, 2),
                        identity_integrity=round(new_state.identity_integrity, 3),
                        intent=result.intent,
                        intent_score=round(result.intent_score, 3),
                        emotion=emotion_label(_display_load),
                        gold=round(ep.gold, 2) if ep else 0.0,
                        delta_stress=round(new_state.stress - prev["stress"], 2),
                        delta_gold=round((ep.gold if ep else 0.0) - prev["gold"], 2),
                        delta_hp=int(round(_snap_hp - prev["hp"])),
                        max_urgency=round(max_urgency, 2),
                        active_drives=result.active_drives,
                        eco_modifiers=result.eco_modifiers,
                    )
                    self.snapshots.append(snap)

            # P8: Снимок состояния игрока
            if tick % self.config.snapshot_interval == 0:
                p_ep = eco_profiles.get("player")
                if p_ep:
                    p_max_urgency = max((n.effective_urgency for n in p_ep.base_needs), default=0.0)
                    p_snap = TickSnapshot(
                        tick=tick,
                        npc_id="player",
                        hp=100,
                        max_hp=100,
                        stress=0.0,
                        resentment=0.0,
                        identity_integrity=1.0,
                        intent="survive",
                        intent_score=0.0,
                        emotion="спокоен",
                        gold=round(p_ep.gold, 2),
                        max_urgency=round(p_max_urgency, 2),
                        active_drives=["hunger" if p_max_urgency > 0.6 else ""],
                    )
                    self.snapshots.append(p_snap)

            # === TRADE RESOLUTION (мин-торговля gest_economy) ===
            trade_intents = self.trade_intents
            # Всегда вызываем — второй проход покупает по потребностям даже без intent=trade
            resolve_tick_trades(eco_profiles, trade_intents, tracker)
            self.trade_intents = {}

            # === TRAVELLER (внешний шок для экономики) ===
            maybe_traveller(tick, eco_profiles, tracker)

            # === PRODUCTION (восполнение stock_for_sale каждый "день") ===
            if tick % self.config.actions_per_day == 1:
                produce_daily(eco_profiles)

            # === DAILY CHECK (раз в 24 тика) ===
            is_day_end = tick % self.config.actions_per_day == 0
            if is_day_end:
                # P8: Логирование баланса игрока и запасов тавернщика
                _p_ep = eco_profiles.get("player")
                _t_ep = eco_profiles.get("tavern_keeper_tornin")
                if _p_ep and _t_ep:
                    print(
                        f"[DAY END] День {tick // 24}: Игрок(gold={_p_ep.gold:.2f}G, food={_p_ep.goods.get('food', 0.0):.1f}) | Тавернщик(food_stock={_t_ep.stock_for_sale.get('food', 0.0):.1f})"
                    )

                # P8: L2.5 Кристаллизация убеждений (раз в день)
                for _npc_id in npc_contexts:
                    _evidence = pattern_detector.query_evidence(_npc_id)
                    if _evidence:
                        _npc_ctx = npc_contexts.get(_npc_id)
                        _drives = _npc_ctx["profile"].drives_base if _npc_ctx else {}
                        _existing = self.npc_beliefs.get(_npc_id, [])
                        _new_beliefs = belief_engine.crystallize(
                            evidence_list=_evidence,
                            drives_base=_drives,
                            existing_beliefs=_existing,
                            current_tick=tick,
                        )
                        self.npc_beliefs[_npc_id] = _new_beliefs
                        for b in _new_beliefs:
                            if b.source_id == "thief_shadow" and b.weight > 0.05:
                                print(f"[BELIEF] {_npc_id} кристаллизовал страх к {b.source_id} (вес={b.weight:.2f})")

                # Зарплаты (деньги двигаются, доход в трекер)
                process_daily_wages(contracts, eco_profiles, tracker, tick)

                # P8: Фактическое списание ежедневных расходов; банкротство = стресс
                for _bk_id in apply_daily_expenses(eco_profiles):
                    _ctx_bk = npc_contexts.get(_bk_id)
                    if _ctx_bk:
                        _ctx_bk["state"].stress = min(100.0, _ctx_bk["state"].stress + 15.0)

                # Дневные проверки INCOME/SOCIAL — живой прод-аналог EconomyTracker
                npc_drives = {nid: (ctx["profile"].drives_base or {}) for nid, ctx in npc_contexts.items()}
                tracker.check_daily_needs(eco_profiles, npc_drives, tick, location_locked=self.config.locked)
                tracker.reset_daily()

        return self.snapshots


def main() -> None:
    """Точка входа для run.py (ангар SUPERBOX)."""
    preset = sys.argv[1] if len(sys.argv) > 1 else "quick_debug"

    config = SandboxConfig(
        campaign_id="Open_road",
        location="tavern_silver_wolf",
        tick_count=TICK_PRESETS.get(preset, 40),
        snapshot_interval=1,
        # Пример: настроить конкретных NPC
        npc_overrides={
            # "thief_shadow": {"stress": 30.0, "resentment": 20.0},
            # "tavern_keeper_tornin": {"stress": 50.0},
        },
        # Фильтр: только эти NPC
        # only_npcs=["maid_lusya", "guard_borko", "thief_shadow"],
    )

    sandbox = GESTSandbox(config)
    snapshots = sandbox.run()

    if snapshots:
        reporter = SandboxReporter(snapshots)
        reporter.print_table()
        reporter.print_summary()
        reporter.save_csv()
        reporter.plot_charts()

        # P8: Отчёт по убеждениям (L2.5) и хронике (L1)
        if sandbox.npc_beliefs:
            save_beliefs_report(sandbox.npc_beliefs, sandbox.l1_chronicle)
        else:
            print("[REPORTER] Нет данных по убеждениям для сохранения.")


if __name__ == "__main__":
    main()