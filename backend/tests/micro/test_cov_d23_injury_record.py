# path: backend/tests/micro/test_cov_d23_injury_record.py
# Назначение: COV-D23 FIX-гейт — «одна травма, одна запись» (S4):
#     ЛЮБОЙ ненулевой структурный урон материализует InjuryDTO. Прежде
#     force ≤ 15 давал blood_loss_delta > 0 при injuries = () — кровь без
#     записи-причины → вечный [DECAY_INJURY_LOST] (Phase 0.5) + беспричинная
#     кровь. Инвариант: нет раны → нет крови; кровь ⟺ рана.
# Зависимости: app.models.idle_tick, app.services.combat.impact_engine,
#     app.services.tick_utils (production-снапшот)
# Основные сущности: TestCOVD23InjuryRecord

import copy

from app.models.idle_tick import NPCStateSnapshot
from app.services.combat.impact_engine import ImpactIntentDTO, resolve_physical_impact
from app.services.tick_utils import build_npc_snapshots

_FORCE_LADDER = (100.0, 60.0, 40.0, 25.0, 15.0, 10.0, 5.0, 1.0)


def _snap(npc_id: str) -> NPCStateSnapshot:
    """Пустой боевой снапшот (форма ADR-O-373)."""
    return NPCStateSnapshot(
        npc_id=npc_id, stress=0.0, relationship_cache={}, base_values={}, faction_affiliations=[],
        hp=100.0, max_hp=100.0, pain=0.0, fatigue=0.0, blood_loss=0.0, consciousness=1.0,
        shock_impulse=0.0, life_status="ALIVE", injuries_by_zone={}, base_abilities={},
        modifiers={}, statuses=[], velocity=(0.0, 0.0), activity="", coupling_mode="",
        body_mass=1.0, affective_load=0.0, emotion="neutral",
    )


def _defender_deltas(force: float):
    intent = ImpactIntentDTO(
        actor_id="player", target_id="guard_1", damage_type="slash", target_zone="leg_l", force=force
    )
    deltas = resolve_physical_impact(_snap("player"), _snap("guard_1"), intent, rng_seed=42)
    return [d for d in deltas if d.npc_id == "guard_1"]


class TestCOVD23InjuryRecord:
    """S4-инвариант: кровопотеря существует только вместе с записью раны."""

    def test_blood_implies_injury_record_on_ladder(self) -> None:
        """Кровь без раны запрещена на всей лестнице сил (S4 «одна травма — одна запись»)."""
        for force in _FORCE_LADDER:
            for d in _defender_deltas(force):
                p = d.payload
                has_blood = p.blood_loss_delta > 0.0
                has_record = len(p.add_injuries or ()) > 0
                assert has_blood == has_record, (
                    f"force={force}: blood={p.blood_loss_delta:.4f}, injuries={len(p.add_injuries or ())} — "
                    "кровь без записи-причины (S4-нарушение, COV-D23)"
                )

    def test_weak_strike_materializes_injury(self) -> None:
        """Прежний разрыв: force=10 → кровь была, раны не было. Теперь запись есть."""
        for d in _defender_deltas(10.0):
            p = d.payload
            if p.blood_loss_delta > 0.0:
                assert len(p.add_injuries) == 1
                inj = p.add_injuries[0]
                assert inj.target_zone == "leg_l"
                # слабый удар: запись есть, функционального ограничения нет (порог >15)
                assert inj.functional_loss == 0.0
                assert 0.0 < inj.structural_damage < 0.2
                return
        raise AssertionError("force=10 не дал кровопотери — тест не на том пути")

    def test_functional_loss_threshold_preserved(self) -> None:
        """Ограничение функций остаётся только у существенного урона (>15): не меняем баланс."""
        _fl_by_force = {}
        for force in (10.0, 15.0, 25.0, 60.0):
            for d in _defender_deltas(force):
                for inj in d.payload.add_injuries or ():
                    _fl_by_force[force] = inj.functional_loss
        assert _fl_by_force[10.0] == 0.0
        assert _fl_by_force[15.0] == 0.0  # строго больше 15
        assert _fl_by_force[25.0] > 0.0
        assert _fl_by_force[60.0] > _fl_by_force[25.0]

    def test_snapshot_delivers_injury_no_lost_pattern(self) -> None:
        """Production-снапшот Phase 0.5 видит рану слабого удара → [DECAY_INJURY_LOST] невозможен."""
        from app.models.npc_state import BODY_STATE_HEALTHY

        raw = dict(BODY_STATE_HEALTHY)
        raw["npc_id"] = "guard_1"
        raw["id"] = "guard_1"
        raw["body_state"] = dict(BODY_STATE_HEALTHY)
        raw["body_state"]["injuries"] = []
        for d in _defender_deltas(10.0):
            p = d.payload
            raw["body_state"]["blood_loss"] = max(0.0, raw["body_state"]["blood_loss"] + p.blood_loss_delta)
            raw["body_state"]["injuries"].extend(
                [dict(
                    target_zone=i.target_zone,
                    damage_type=i.damage_type,
                    structural_damage=i.structural_damage,
                    functional_loss=i.functional_loss,
                    received_tick=5,
                ) for i in (p.add_injuries or ())]
            )
        snap = build_npc_snapshots([copy.deepcopy(raw)])[0]
        assert raw["body_state"]["blood_loss"] > 0.01, "сценарий D23 не собран (кровь должна быть)"
        assert snap.get("injuries_by_zone"), "рана не дошла до снапшота — LOST-паттерн воспроизвёлся"
