# path: backend/tests/gameplay/test_body_manifestation_axes.py
# Назначение: Шаг 1.0 (B1.L3, Г1-Б) — гейт контура проявлений тела.
#     Оси тела (§23.2) не смешиваются: боль/шок/кровопотеря/усталость дают
#     наблюдаемые моторные и физиологические следы; наблюдатель (проекция
#     восприятия) видит только внешние признаки, без чисел состояния (§27).
# Зависимости: app.services.perception.behavior_manifestation_service,
#     app.services.perception.phenomenology_projection_service
# Основные сущности: test_* (оси: боль, шок, кровопотеря, усталость, рана ноги;
#     анти-телепатия; детерминизм; отсечение здоровых)
# Запуск: cd backend; python -m pytest tests/gameplay/test_body_manifestation_axes.py -v

from dataclasses import asdict

from app.services.perception.behavior_manifestation_service import (
    BehaviorManifestationService,
)
from app.services.perception.phenomenology_projection_service import (
    PhenomenologyProjectionService,
)

# Наблюдаемые игроком ключи (§27 К18): только внешние признаки, не состояния NPC
OBSERVABLE_CUES = {
    "FROZEN",
    "TENSE_POSTURE",
    "ARM_GUARDING",
    "LIMPING",
    "SWAYING",
    "UNEVEN_STANCE",
    "ABRUPT_STOP",
    "FREQUENT_PAUSES",
    "PALE",
    "SHORT_OF_BREATH",
    "WINCING",
    "HOLDING_SIDE",
    "BLEEDING",
    "STAGGERED",
}


def _scene(body_state=None, psyche=None):
    """Сцена с одним NPC, standing на месте."""
    return {
        "npc_positions": {"npc_a": {"in_transit": False}},
        "all_npcs": None,
    }, [
        {
            "id": "npc_a",
            "body_state": body_state or {},
            "psyche": psyche or {},
        }
    ]


def _project_traces(body_state=None, psyche=None):
    scene, raw = _scene(body_state, psyche)
    traces = BehaviorManifestationService().produce_traces(scene, all_npcs_raw=raw)
    perception = PhenomenologyProjectionService().project(traces, scene, tick=1)
    return traces, perception


def test_pain_axis_rigidity_and_tremor():
    """Ось жизни: боль даёт напряжённость и дрожь, без психики."""
    traces, _ = _project_traces(body_state={"pain": 60.0})
    assert len(traces) == 1
    t = traces[0]
    assert t.posture_rigidity > 0.5
    assert t.locomotion_instability > 0.5
    assert t.is_shaking


def test_shock_freezes():
    """Шок — замер (is_frozen), ось дееспособности видна снаружи."""
    traces, perception = _project_traces(body_state={"shock_impulse": 0.9})
    assert traces[0].is_frozen
    assert any(c["cue_key"] == "FROZEN" for c in perception.active_perceptions)


def test_blood_loss_pallor_and_pauses():
    """Кровопотеря: бледность (Шаг 1.0) и частые остановки."""
    traces, perception = _project_traces(body_state={"blood_loss": 0.3})
    assert traces[0].pallor > 0.4
    assert traces[0].micro_pause_density > 0.5
    assert any(c["cue_key"] == "PALE" for c in perception.active_perceptions)


def test_fatigue_breathlessness():
    """Усталость: одышка (Шаг 1.0), наблюдаемая со стороны."""
    traces, perception = _project_traces(body_state={"fatigue": 70.0})
    assert traces[0].breathlessness > 0.5
    assert any(c["cue_key"] == "SHORT_OF_BREATH" for c in perception.active_perceptions)


def test_leg_wound_gives_limp():
    """Рана ноги → хромота; причина помечается как leg_injury (не как эмоция)."""
    wounds = [{"body_part": "leg", "severity": "crippling"}]
    traces, perception = _project_traces(body_state={"injuries": wounds})
    assert traces[0].gait_asymmetry > 0.3
    assert "leg_injury" in traces[0].possible_causes
    assert any(c["cue_key"] == "LIMPING" for c in perception.active_perceptions)


def test_no_telepathy_in_projection():
    """§27 К18: в восприятии игрока только наблюдаемые ключи, без чисел состояния."""
    _, perception = _project_traces(
        body_state={"pain": 60.0, "blood_loss": 0.3, "fatigue": 70.0, "shock_impulse": 0.9},
        psyche={"stress": 50.0, "fear": 80.0},
    )
    for cue in perception.active_perceptions:
        assert cue["cue_key"] in OBSERVABLE_CUES
    for trace in perception.embodied_traces:
        # сырые числа состояния (боль, страх, HP) не покидают контур тела
        for forbidden in ("pain", "fear", "stress", "hp", "max_hp", "blood_loss"):
            assert forbidden not in trace


def test_healthy_npc_produces_no_traces():
    """Здоровый и спокойный NPC не порождает видимых проявлений."""
    traces, perception = _project_traces(
        body_state={"pain": 0.0, "fatigue": 10.0, "blood_loss": 0.0, "shock_impulse": 0.0},
        psyche={"stress": 0.0, "affective_load": 0.0},
    )
    assert traces == []
    assert perception.active_perceptions == []


def test_determinism_same_input_same_traces():
    """Детерминизм ядра: одинаковый снимок → одинаковые следы."""
    a = _project_traces(body_state={"pain": 45.0, "fatigue": 55.0})[0]
    b = _project_traces(body_state={"pain": 45.0, "fatigue": 55.0})[0]
    assert [asdict(t) for t in a] == [asdict(t) for t in b]
