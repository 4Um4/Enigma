r"""
sandbox_tick.py — Часть 3/5 пакета NPC-сэндбокса.

Тик-конвейер одного NPC: только легальные сервисные вызовы и чистые вычисления.
Вынесено из npc_sandbox.py (реорганизация, этап 3 ТЗ V0.5.4.8.1.1).

Граница ответственности (замок D2 в app/models/npc_state.py):
  этот модуль НЕ мутирует NPCState/PerceptualKernel напрямую.
  Все записи в состояние (break-дельты, соматика голода, декей kernel,
  аффективная память, стресс, лорные ночи) выполняет GLOBAL_Economix_Sandbox_scenario.py
  — единственный модуль пакета под D2-исключением {"*"}.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional


@dataclass
class NpcTickResult:
    """Результат одного тика NPC: вычисленные значения БЕЗ записи в состояние."""

    new_state: Any
    intent: str
    intent_score: float
    eco_modifiers: Dict[str, float] = field(default_factory=dict)
    active_drives: List[str] = field(default_factory=list)
    # BreakProgressEngine.calculate — дельты применяет npc_sandbox.py
    break_deltas: Any = None
    # Аффективный конвейер (Фаза 9.1) — пишет npc_sandbox.py
    affective_new_load: Optional[float] = None
    affective_new_memory: Any = None
    affective_stress_delta: float = 0.0
    affective_emotion_tag: Optional[str] = None
    # calculate_economic_stress — пишет npc_sandbox.py
    econ_stress: float = 0.0
    econ_stress_reason: str = ""
    # Трекер разговоров (для дневной проверки SOCIAL)
    talk_initiated: bool = False


def run_npc_tick(
    npc_id: str,
    state_l2: Any,
    profile_l0: Any,
    ep: Any,
    tick_event: Any,
    tick: int,
    need_engine: Any,
    eco_mod: Any,
    hub: Any,
    drive_resolver: Any,
    applicator: Any,
) -> NpcTickResult:
    """Один тик одного NPC: потребности -> экономмодификатор -> решение -> аффекты."""
    eco_modifiers: Dict[str, float] = {}
    active_drives: List[str] = []

    # === NEED ENGINE + ECONOMIC MODIFIER ===
    if ep is not None:
        drives = need_engine.tick(ep)
        eco_result = eco_mod.calculate(ep, drives)
        eco_modifiers = eco_result.modifiers
        active_drives = eco_result.active_drives

    # === DECISION HUB + STATE APPLICATOR + BREAK PROGRESS ===
    intent_str = "ERROR"
    intent_score = 0.0
    new_state = state_l2
    break_deltas = None
    try:
        # ADR-O-304: DecisionHub требует L3 проекцию (effective_drives).
        # В песочнице используем L0 + пустые убеждения (L2.5), так как нет L1Chronicle.
        _effective_drives = drive_resolver.resolve_drives(profile_l0, None)

        result = hub.compute(
            state=state_l2,
            personality=profile_l0,
            effective_drives=_effective_drives,
            event=tick_event,
            scene_state={},
            social_modifiers=eco_modifiers if eco_modifiers else None,
        )
        intent_str = result.intent.value
        intent_score = result.score

        # Полное применение: стресс, эмоции, черты, нарратив
        new_state = applicator.apply(
            state=state_l2,
            result=result,
            campaign_id="sandbox",
            current_tick=tick,
        )

        # P8: BreakProgressEngine — деформация идентичности от стресса (дельты)
        from app.services.npc.break_progress_engine import BreakProgressEngine

        _willpower_val = getattr(new_state, "willpower", 50) or 50
        break_deltas = BreakProgressEngine.calculate(
            state=new_state,
            willpower=float(_willpower_val),
            recent_failures=getattr(new_state, "recent_failures", 0),
            support_present=False,
            social_pressure=0.0,
        )
    except Exception as e:
        print(f"[SANDBOX_ERROR] npc={npc_id} tick={tick} error={e}")
        intent_str = "ERROR"
        intent_score = 0.0
        new_state = state_l2

    # === AFFECTIVE PIPELINE (Фаза 9.1) — чистые вычисления ===
    affective_new_load = None
    affective_new_memory = None
    affective_stress_delta = 0.0
    affective_emotion_tag = None
    try:
        from app.services.affective.affective_integrator import integrate_affective_pressure
        from app.services.affective.emotion_transition import resolve_emotion_transition

        _drives_raw = profile_l0.drives_base or {}
        _willpower_val = getattr(new_state, "willpower", 50) or 50

        psyche = {
            "fear": _drives_raw.get("fear", 0.25),
            "control": _drives_raw.get("control", 0.25),
            "significance": _drives_raw.get("significance", 0.25),
            "willpower": min(1.0, float(_willpower_val) / 100.0),
        }

        current_load = new_state.affective_load
        current_memory = new_state.affective_memory

        new_load, new_memory = integrate_affective_pressure(
            kernel=new_state.perceptual_kernel,
            psyche=psyche,
            current_load=current_load,
            current_memory=current_memory,
        )
        affective_new_load = new_load
        affective_new_memory = new_memory

        emotion_payload = resolve_emotion_transition(new_load, current_load, psyche)
        if emotion_payload:
            affective_stress_delta = emotion_payload.stress_delta
            affective_emotion_tag = emotion_payload.emotion_tag
    except Exception as e:
        print(f"[AFFECTIVE_ERROR] npc={npc_id} tick={tick} error={e}")

    # === ЭКОНОМИЧЕСКИЙ И ПОТРЕБНОСТНЫЙ СТРЕСС (чистая функция) ===
    econ_stress = 0.0
    econ_stress_reason = ""
    if ep is not None:
        from app.services.economy.stress_calculator import calculate_economic_stress

        econ_stress, econ_stress_reason = calculate_economic_stress(ep, need_engine)

    return NpcTickResult(
        new_state=new_state,
        intent=intent_str,
        intent_score=intent_score,
        eco_modifiers=eco_modifiers,
        active_drives=active_drives,
        break_deltas=break_deltas,
        affective_new_load=affective_new_load,
        affective_new_memory=affective_new_memory,
        affective_stress_delta=affective_stress_delta,
        affective_emotion_tag=affective_emotion_tag,
        econ_stress=econ_stress,
        econ_stress_reason=econ_stress_reason,
        talk_initiated=(intent_str == "talk"),
    )


def emotion_label(affective_load: float) -> str:
    """Эмоция для отображения — из load (P8: личность решает через resolve_emotion_transition)."""
    if affective_load > 0.85:
        return "паника"
    if affective_load > 0.6:
        return "страх"
    if affective_load > 0.3:
        return "тревога"
    return "нейтрально"
