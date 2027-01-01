# path: backend/app/services/phases/world_pass.py
# Назначение: SP-4C-B0 (вердикт Мастера 2026-12-27) — МИРОВОЙ ПРОХОД
#   физиологического/социального/аффективного времени, ВЫНЕСЕННЫЙ из
#   локационного цикла TickOrchestrator.execute().
#   Инвариант: один execute() = один проход мирового времени на NPC,
#   независимо от числа сцен и LOD. Количество локаций — пространственная
#   характеристика, не множитель скорости организма.
#   Порядок в execute(): ПОСЛЕ цикла по сценам (все сценовые apply_batch
#   применены), ДО unlock_tick (единый atomic_commit_all сохранит режим).
#   Wellbeing Projection (SP-4C) — здесь же: один survival_mode_step на
#   живого NPC на мировой тик (единственный writer — survival_mode_step;
#   body_state перечитывается после apply_batch — находка B6).
# Зависимости: app.services.tick_utils.build_npc_snapshots,
#   app.domain.survival_mode, app.services.body.wellbeing_evaluator,
#   app.domain.body_reserve.debts_to_causes.
# Основные сущности: run_world_pass, WorldPassResult.

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any, List

logger = logging.getLogger(__name__)


@dataclass
class WorldPassResult:
    """Телеметрия мирового прохода (наблюдаемость, не состояние)."""

    snapshots_count: int = 0
    handler_deltas: int = 0
    applied_deltas: int = 0
    wellbeing_updates: int = 0
    reserve_repay_events: int = 0
    handler_errors: List[str] = field(default_factory=list)


# ── Калибровочные гипотезы Reserve Dynamics (SP-3/SP-3.5 activation) ──
# Скорости таяния/восстановления резерва — СТАРТОВЫЕ гипотезы калибровки
# (прецедент HOLD_TICKS_FOR_EXIT; не физиологический закон). R ∈ [0,1].
# Дрейф: working (load 0.5) при scale 0.0015 списывает 0.00075 R/тик —
# полный резерв сгорает за ~1333 тика ≈ 3.7 игровых часа умеренной работы
# (тик = 10 игровых сек); полная нагрузка (бег/бой 0.9-1.0) — за ~1.1 часа.
# Долг растёт ТОЛЬКО после исчерпания R (expenditure: сначала резерв,
# перелив в долг). Ночной сон 8ч (2880 тиков) восстанавливает R за ~50 тиков
# и гасит дневной долг за ~45 тиков (repay 0.05/тик) — суточный баланс
# сходится: день работы истощает, ночь сна восстанавливает.
RESERVE_DRAIN_SCALE: float = 0.0015   # доля R за тик при полной нагрузке 1.0
RESERVE_RESTORE_SLEEP: float = 0.02   # базовое восстановление R за тик сна
RESERVE_RESTORE_REST: float = 0.008   # восстановление R за тик бодрствующего покоя (2.5× медленнее сна)
RESERVE_REPAY_SLEEP: float = 0.05     # погашение sleep-канальных долгов за тик сна
RESERVE_REPAY_REST: float = 0.02      # погашение rest/light_activity-долгов за тик покоя


def run_world_pass(
    orchestrator: Any,
    campaign_id: str,
    tick_number: int,
    all_npcs_raw: List[dict],
    game_time_seconds: float,
    *,
    scene_states: dict[str, dict] | None = None,
) -> WorldPassResult:
    """Один мировой проход временных обработчиков + Wellbeing Projection.

    Вызывается РОВНО ОДИН РАЗ из execute() после локационного цикла.
    Обработчики не мутируют all_npcs_raw — возвращают StateDeltas,
    применяемые единым StateApplicator.apply_batch() (контракт IdleTickHandler).
    Дельты идут в ЕДИНСТВЕННУЮ финальную apply_batch этого тика —
    сценовые дельты уже применены своими Phase 10.

    Wellbeing Projection (SP-4C, ADR-O-465):
      - по всем ЖИВЫМ NPC независимо от наличия дельт (время не останавливается);
      - body_state ПЕРЕЧИТЫВАЕТСЯ после apply_batch (находка B0.2/B6:
        apply_batch заменяет dict — stale-ссылка = молчаливая потеря режима);
      - survival_mode_step — единственный writer body_state["survival_mode"],
        один вызов на NPC на мировой тик (hold считается мировыми тиками).
    """
    result = WorldPassResult()
    if not all_npcs_raw:
        return result

    from app.services.tick_utils import build_npc_snapshots

    # Снапшоты строим из ТЕКУЩЕГО all_npcs_raw (после всех сценовых apply_batch)
    snapshots = build_npc_snapshots(all_npcs_raw, campaign_id=campaign_id, scene_states=scene_states)
    result.snapshots_count = len(snapshots)

    # ── 1. Мировые обработчики (перенесены из Phase 0.5 без изменения формул) ──
    collected: List[Any] = []
    for handler in orchestrator._idle_handlers:
        try:
            deltas = handler.handle(snapshots, campaign_id, tick_number)
        except Exception as e:
            logger.error(f"[WORLD_PASS] {handler.name} handle() failed: {e}. Deltas lost this tick.")
            result.handler_errors.append(f"{handler.name}: {e}")
            continue
        if deltas:
            collected.extend(deltas)
            # SHI-FIX (перенос): L1Chronicle emission для physiology_decay
            if getattr(handler, "name", "") == "physiology_decay" and orchestrator.l1_chronicle is not None:
                from app.domain.identity_events import TraitDriftEvent

                _decay_events = []
                for _d in deltas:
                    if _d.npc_id and (
                        abs(getattr(_d.payload, "pain_delta", 0.0)) > 0
                        or abs(getattr(_d.payload, "blood_loss_delta", 0.0)) > 0
                    ):
                        _decay_events.append(
                            TraitDriftEvent(
                                tick_id=tick_number,
                                target_id=_d.npc_id,
                                source_id="physiology_decay",
                                effect_value=-0.01,
                                observation_weight=1.0,
                                event_type="decay",
                            )
                        )
                if _decay_events:
                    orchestrator.l1_chronicle.commit_tick_buffer(_decay_events, tick_number)

    result.handler_deltas = len(collected)

    # ── 2. Единое применение мировых дельт ──
    if collected and orchestrator._state_applicator is not None:
        from app.services.tick_utils import aggregate_deltas

        _aggregated = aggregate_deltas(collected)
        if _aggregated:
            orchestrator._state_applicator.apply_batch(_aggregated, all_npcs_raw, campaign_id)
            result.applied_deltas = len(_aggregated)
            # S467 FIX (регресс GC09 от SP-4C-B0): носитель мирового прохода —
            # входная копия execute() (комментарий оркестратора :931), in-place
            # дельты умирали вместе с копией; LifeEngine-кэш (через который
            # читают inspect/read и строятся следующие тики) не видел их —
            # физиология/аффект не переживали тик (RE-класс). Мерж пост-pass
            # диктов в HOT-кэш — та же семантика, что S186-мерж game_loop:1789.
            _life = orchestrator._get_life_engine()
            if _life is not None:
                _cached = _life.get_npc_states(campaign_id) or []
                _merged = {n.get("npc_id", n.get("id")): n for n in _cached}
                for _n in all_npcs_raw:
                    _nid = _n.get("npc_id") or _n.get("id")
                    if _nid:
                        _merged[_nid] = _n
                _life.update_cache(campaign_id, list(_merged.values()))

    # ── 3. Perceptual decay (перенесён из Phase 0.5, Rule 38 / ADR-122) ──
    # Один decay за мировой тик (был: по одному на сцену).
    from app.core.constants import GAME_TICK_INTERVAL_SECONDS  # noqa: F401 — контекст ставки

    _PERCEPTUAL_DECAY = {
        "threat_gradient": 0.05,
        "uncertainty": 0.03,
        "anomaly_score": 0.02,
    }
    for npc_dict in all_npcs_raw:
        pk = npc_dict.get("perceptual_kernel")
        if pk and isinstance(pk, dict):
            for _key, _rate in _PERCEPTUAL_DECAY.items():
                if _key in pk:
                    pk[_key] = max(0.0, float(pk[_key]) - _rate)

    # ── 4. Wellbeing Projection (SP-4C, условие 3 вердикта ADR-O-465) ──
    # После apply_batch: перечитываем npc["body_state"] — apply_batch
    # заменяет dict (B6). Дельт нет — организм всё равно проживает тик (B2).
    from app.domain.body_reserve import debts_to_causes
    from app.domain.survival_mode import survival_mode_step
    from app.services.body.wellbeing_evaluator import evaluate_wellbeing

    snap_by_id = {str(getattr(s, "npc_id", "") or s.get("npc_id", "")): s for s in snapshots}
    for npc_dict in all_npcs_raw:
        bs = npc_dict.get("body_state") or {}
        if not isinstance(bs, dict) or not bs:
            continue
        # ADR-124 DEATH LOCK: мёртвые не проживают время
        if bs.get("life_status", "ALIVE") == "DEAD":
            continue
        # Аватар игрока: физиология аватара — avatar/body-слой (S-КАУЗ FIX-3),
        # LifeEngine-контур его не тикает — и режим не пишет.
        if npc_dict.get("id") == "player" or npc_dict.get("npc_id") == "player":
            continue
        snap = snap_by_id.get(str(npc_dict.get("npc_id") or npc_dict.get("id") or ""))
        causes = debts_to_causes(bs)
        blood_loss = float(bs.get("blood_loss", 0.0))
        report = evaluate_wellbeing(causes, blood_loss)
        rsv = bs.get("reserve")
        reserve = float(rsv.get("value", 1.0)) if isinstance(rsv, dict) else 1.0

        # ── Reserve Dynamics activation (SP-3/SP-3.5 в живой цикл, §13 ADR-O-462) ──
        # ЕДИНАЯ точка «нагрузка → резерв → долг» (контракт expenditure_with_debt,
        # SP-3.5): нагрузка тика сначала тратит резерв R, перелив уходит в долг
        # (устранение плато-иммунитета). Контур был спящим (0 production-вызовов):
        # R не таял, долги не росли, θ(R) стоял на максимуме. Сон/отдых/питание
        # восстанавливают R (sleep_recovery_quality: болезнь перекрывает
        # восстановление); открытые долги гасятся своими каналами (REPAY_CHANNELS).
        # Сервис вызывает домен-механизм; сам reserve НЕ пишет (гейт SP-3).
        # snap = снапшот этого же NPC (строю параллельно с bs-перечиткой).
        from app.domain.body import is_sleep_coupling
        from app.domain.body_reserve import (
            REPAY_CHANNELS,
            apply_reserve_changes,
            expenditure_with_debt,
            repay_debts,
            reserve_recovery_multiplier,
            sleep_recovery_quality,
        )
        from app.domain.physiology_loads import PHYSIOLOGICAL_LOADS

        _snap_activity = str(snap.get("activity", "")) if snap else ""
        _tick_load = min(1.0, float(PHYSIOLOGICAL_LOADS.get(_snap_activity, 0.0))) * max(
            0.5, float(snap.get("body_mass", 1.0)) if snap else 1.0
        )
        if _tick_load > 0.0:
            expenditure_with_debt(
                bs,
                _tick_load * RESERVE_DRAIN_SCALE,
                kind="exertion",
                cause_id=_snap_activity,
                game_time=game_time_seconds,
                seq=tick_number,
            )

        # Restore: сон — главный восстановитель (качество режется истощением
        # reserve_recovery_multiplier и активными причинами — анти-эксплойт);
        # бодрствующий покой восстанавливает слабее (2.5× медленнее сна, 📐).
        _coupling = str(snap.get("coupling_mode", "")) if snap else ""
        if is_sleep_coupling(_coupling):
            _restore = sleep_recovery_quality(
                RESERVE_RESTORE_SLEEP * reserve_recovery_multiplier(reserve, has_active_drains=bool(causes)),
                organism_healthy=not causes,
                rest_environment_ok=True,
                has_active_drains=bool(causes),
            )
            if _restore > 0.0:
                apply_reserve_changes(
                    bs, [("sleep", +_restore, "sleep_pass", "мировой проход: сон")], game_time=game_time_seconds
                )
        elif _tick_load == 0.0:
            _restore_rest = RESERVE_RESTORE_REST * reserve_recovery_multiplier(reserve, has_active_drains=bool(causes))
            if _restore_rest > 0.0:
                apply_reserve_changes(
                    bs, [("rest", +_restore_rest, "rest_pass", "мировой проход: покой")], game_time=game_time_seconds
                )

        # Repay: открытые долги гасятся СВОИМИ каналами (REPAY_CHANNELS):
        # exertion — сон/отдых/лёгкая активность; wound/disease — time_rest
        # (лёгкая активность ≠ лечение — не гасим на проходе, лечение — отдельная
        # механика). Один канал за тик, объём — калибровочная константа.
        for _debt in list(bs.get("recovery_debts", []) or []):
            if _debt.get("settled"):
                continue
            _kind = str(_debt.get("kind", ""))
            _channels = REPAY_CHANNELS.get(_kind, ())
            _repay = 0.0
            if "sleep" in _channels and is_sleep_coupling(_coupling):
                _repay = RESERVE_REPAY_SLEEP
            elif "rest" in _channels and _tick_load == 0.0:
                _repay = RESERVE_REPAY_REST
            elif "light_activity" in _channels and 0.0 < _tick_load <= 0.2:
                _repay = RESERVE_REPAY_REST
            if _repay > 0.0:
                repay_debts(bs, _channels[0], _repay, game_time=game_time_seconds)
                result.reserve_repay_events += 1

        reserve = float(bs.get("reserve", {}).get("value", reserve))
        survival_mode_step(
            bs,
            p=report.p,
            danger=report.danger,
            blood_loss=blood_loss,
            reserve=reserve,
            game_time=game_time_seconds,
            tick=tick_number,
        )
        result.wellbeing_updates += 1

    logger.debug(
        f"[WORLD_PASS] tick={tick_number} campaign={campaign_id}: "
        f"snapshots={result.snapshots_count} handler_deltas={result.handler_deltas} "
        f"applied={result.applied_deltas} wellbeing={result.wellbeing_updates}"
    )
    return result


def refresh_tick_runtime_snapshot(scene_manager: Any, campaign_id: str, all_npcs_raw: List[dict]) -> None:
    """Обновляет PERSIST-RECOVERY R2 снимок ПОСЛЕ мирового прохода.

    Phase 10 каждой сцены снимает deepcopy npc_dicts В ЦИКЛЕ — до мирового
    прохода. World_pass применяет физиологию/режим ПОСЛЕ цикла → без этого
    обновления unlock_tick пишет pre-pass состояние (рассинхрон cache/SQLite:
    cache 99.9, SQLite 100.0 — доказано тестом sp4cb0_persistence).
    Вызывается из execute() сразу после run_world_pass.
    """
    if scene_manager is None or not all_npcs_raw:
        return
    import copy

    if getattr(scene_manager, "_tick_locked", False) and getattr(scene_manager, "_tick_campaign_id", "") == campaign_id:
        scene_manager._tick_npc_runtime = copy.deepcopy(all_npcs_raw)  # noqa: SLF001 — единственный post-pass корректор, граница SSM
        logger.debug(f"[WORLD_PASS] tick runtime snapshot refreshed ({len(all_npcs_raw)} NPC)")
