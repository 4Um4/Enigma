"""
path: /project/backend/app/services/phases/idle_services.py
Назначение: Инкапсуляция логики Фазы 0.5 (Time-driven decay & idle services).
Зависимости: app.services.affect, app.models.affect, app.core.constants, app.services.tick_utils
Основные сущности: Phase0_5Deps, run_phase_0_5
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any, List

from app.domain.identity_events import TraitDriftEvent
from app.services.dto import _TickContext

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Phase0_5Deps:
    """Зависимости Фазы 0.5. Frozen для предотвращения мутаций."""

    l1_chronicle: Any
    dynamic_field: Any
    homeostasis_sub: Any
    social_input_proj: Any
    idle_handlers: List[Any]
    life_engine: Any


def run_phase_0_5(ctx: _TickContext, deps: Phase0_5Deps) -> None:
    """Time-driven decay: социальные следы сцены + homeostasis.

    SP-4C-B0 (вердикт Мастера 2026-12-27): глобальные временные обработчики
    (BodyEngine, Injury, PhysiologyDecay, SocialDecay, AffectiveDecay,
    ReputationDecay) + perceptual decay + Wellbeing Projection ПЕРЕНЕСЕНЫ
    в мировой проход run_world_pass() — один раз на execute() после
    локационного цикла. Здесь остаются ТОЛЬКО процессы, у которых носитель
    — конкретный scene_state (стигмергия, isolation decay, imprints,
    relationship_dynamics с квантователем на сцене).

    Дельты собираются в ctx.delta_buffer → apply_batch() в Фазе 10.
    """
    # ADR-002: Время не останавливается. Каждый тик продвигает часы на GAME_TICK_INTERVAL_SECONDS
    # _advance_idle_time вызывается в самом tick_orchestrator, так как он 1 строку

    # S94-T2.3: L1Chronicle TTL — архивация старых событий каждые 500 тиков для предотвращения OOM
    if ctx.tick_number > 0 and ctx.tick_number % 500 == 0:
        if deps.l1_chronicle is not None:
            deps.l1_chronicle.archive_old_events(ctx.tick_number)

    # S91: Динамика стигмергических следов (Temporalization Layer).
    # purge_hard_overrides удалён (ADR-O-458 «ETKE Cleanup»): hard-слой
    # деформаций не имел ни одного писателя — мёртвый код демонтирован;
    # живой soft-слой (боевые следы) продолжает угасать здесь.
    deps.dynamic_field.step_decay()

    # Homeostasis: EMA decay (time-driven)
    _isolation_deltas = deps.homeostasis_sub.compute_isolation_decay(ctx.all_npcs_raw)
    if _isolation_deltas:
        ctx.delta_buffer.extend(_isolation_deltas)

    # ADR-036 / ADR-O-302: Affective Decay (Leaky Integrator для памяти)
    # Травмы затухают со временем, если не подкрепляются.
    from dataclasses import asdict

    from app.core.constants import GAME_TICK_INTERVAL_SECONDS
    from app.models.affect import AffectiveImprint
    from app.services.affect import decay_affective_imprints

    _current_time = ctx.scene_state.get("game_time_seconds", 0)
    for npc_dict in ctx.all_npcs_raw:
        imp_dicts = npc_dict.get("affective_imprints", [])
        if not imp_dicts:
            continue
        try:
            imprints = tuple(AffectiveImprint(**imp) for imp in imp_dicts)
            # ADR-O-302: delta_time = GAME_TICK_INTERVAL_SECONDS (60 сек). Магическое число 5.0 убито.
            decayed = decay_affective_imprints(imprints, float(GAME_TICK_INTERVAL_SECONDS), _current_time)
            npc_dict["affective_imprints"] = [asdict(d) for d in decayed]
        except Exception as e:
            # Инвариант 3: Аффективный decay — критический процесс, не debug
            logger.warning(f"[AFFECT_DECAY] Failed for {npc_dict.get('npc_id')}: {e}")

    # ADR-O-419 (RE G/H): time-driven динамика потребностей — ДО idle_handlers,
    # для всех NPC независимо от сна (вердикт Мастера: сон не останавливает
    # физиологию). Флаг OFF = полный no-op. Один носитель scene_state —
    # отметка кванта и дельты атомарны с Фазой 10.
    from app.services.social.relationship_dynamics import (
        compute_time_driven_deltas,
        relationship_dynamics_enabled,
    )

    if relationship_dynamics_enabled():
        # Канон commit_phase (урок I.2 / ADR-O-418 IMPACT): носитель =
        # player-сцена на player-пути, иначе idle-сцена. Отметка кванта и
        # чтение needs обязаны жить в ТОМ ЖЕ носителе, куда Фаза 9/10
        # применит дельты — иначе рассинхрон книги контура.
        _dyn_scene = (
            ctx.shared_context.scene_state
            if getattr(ctx, "is_player_turn", False) and ctx.shared_context is not None
            else ctx.scene_state
        )
        _dyn_ids = tuple(str(n.get("npc_id", "")) for n in ctx.all_npcs_raw if n.get("npc_id"))
        # Время — канон _advance_idle_time: ctx.scene_state (обновляются оба источника).
        _dyn_seconds = float(ctx.scene_state.get("game_time_seconds", 0) or 0)
        _dyn_deltas = compute_time_driven_deltas(_dyn_scene, _dyn_ids, _dyn_seconds, ctx.tick_number)
        if _dyn_deltas:
            ctx.delta_buffer.extend(_dyn_deltas)

    # SP-4C-B0: цикл по idle_handlers, perceptual decay и L1Chronicle emission
    # ПЕРЕНЕСЕНЫ в мировой проход (run_world_pass) — один раз на execute().
    # Здесь handler-цикла больше нет: глобальные обработчики (BodyEngine,
    # Injury, PhysiologyDecay, SocialDecay, AffectiveDecay, ReputationDecay)
    # не имеют сценовой семантики — их вызов на каждую сцену умножал
    # физиологическое время на число локаций (дефект B0.2, доказан тестом).

    # S75-R1 FIX: Cache Desync (Техзадание S75).
    # Синхронизация LifeEngine cache с применёнными idle-дельтами.
    # Хотя Фаза 10 тоже вызывает update_cache, этот вызов гарантирует,
    # что кэш обновлён ДО Фазы 9, предотвращая расхождение истин.
    if ctx.all_npcs_raw:
        deps.life_engine.update_cache(ctx.campaign_id, ctx.all_npcs_raw)
