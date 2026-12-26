# path: backend/tests/micro/test_body_conditions_sp1.py
# Назначение: SP-1 гейты (ADR-O-462 §10 контракт + ADR-O-463 §7.4 вердикт):
#   (1) persistence round-trip (в т.ч. на реальных BODY_STATE-константах —
#   «проверка на реальных состояниях тела», п.4 порядка Мастера);
#   (2) S4-уникальность причин (повторный onset не плодит записей);
#   (3) кластеризация по первопричинам (manifestations — не самостоятельные);
#   (4) машина статусов (5 фаз; symptom-отсутствие ≠ заживление);
#   (5) trauma_markers-адаптер без миграции;
#   (6) единственный writer (grep-гейт);
#   (7) deterministic replay.
# Зависимости: app.domain.body_conditions, app.models.npc_state (константы).
# Основные сущности: Test*.

import sys
from pathlib import Path

_BACKEND = Path(__file__).resolve().parents[2]
for _p in (str(_BACKEND),):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import json  # noqa: E402
import subprocess  # noqa: E402

import pytest  # noqa: E402

from app.domain.body_conditions import (  # noqa: E402
    CONDITION_TYPE_REGISTRY,
    CauseKind,
    Condition,
    ConditionOp,
    ConditionStatus,
    apply_condition_changes,
    cluster_causes,
    condition_to_cause,
    trauma_markers_to_causes,
)
from app.models.npc_state import BODY_STATE_DISABLED_DATA, BODY_STATE_HEALTHY  # noqa: E402


def _cond(cid: str = "cond_t1", ctype: str = "trauma", caused_by: str | None = "event_hit_1",
          severity: float = 0.25, status: ConditionStatus = ConditionStatus.ONSET) -> Condition:
    return Condition(
        condition_id=cid, type=ctype, caused_by=caused_by, severity=severity, status=status,
        manifestations=("fever_001", "weakness_001"), functional_effects=("reduced_endurance",),
        recovery_conditions=("treatment", "rest"), origin_event_id="event_hit_1",
    )


class TestPersistenceRoundTrip:
    def test_condition_round_trip_twice(self) -> None:
        """to_dict → from_dict → to_dict — байт-равенство (SP-0 §10.6)."""
        c = _cond()
        d1 = c.to_dict()
        c2 = Condition.from_dict(d1)
        assert c2.to_dict() == d1

    def test_round_trip_on_real_body_states(self) -> None:
        """П.4 порядка Мастера: механизм пишет в РЕАЛЬНЫЕ константы тела
        (BODY_STATE_HEALTHY/DISABLED) и переживает JSON-сериализацию."""
        for base in (BODY_STATE_HEALTHY, BODY_STATE_DISABLED_DATA):
            bs = dict(base)
            apply_condition_changes(bs, [ConditionOp("onset", _cond(), tick=7)])
            bs2 = json.loads(json.dumps(bs, ensure_ascii=False))
            recs = bs2["conditions"]
            assert len(recs) == 1
            c = Condition.from_dict(recs[0])
            assert c.type == "trauma" and c.origin_event_id == "event_hit_1"
            assert c.history[-1] == {"tick": 7, "what": "onset", "to": "onset"}


class TestS4UniqueCauses:
    def test_second_onset_same_cause_rejected(self) -> None:
        """S4 «одна травма — одна запись»: повторный onset той же причины — ValueError."""
        bs: dict = dict(BODY_STATE_HEALTHY)
        apply_condition_changes(bs, [ConditionOp("onset", _cond("cond_a"), tick=1)])
        with pytest.raises(ValueError, match="S4"):
            apply_condition_changes(bs, [ConditionOp("onset", _cond("cond_b"), tick=2)])
        assert len(bs["conditions"]) == 1

    def test_reinforce_updates_not_duplicates(self) -> None:
        """Повторное событие той же причины обновляет запись (вердикт S4)."""
        bs: dict = dict(BODY_STATE_HEALTHY)
        apply_condition_changes(bs, [ConditionOp("onset", _cond("cond_a", severity=0.2), tick=1)])
        apply_condition_changes(bs, [ConditionOp("reinforce", _cond("cond_b", severity=0.4), tick=3)])
        assert len(bs["conditions"]) == 1
        rec = bs["conditions"][0]
        assert rec["condition_id"] == "cond_a" and rec["severity"] == 0.4
        assert [h["what"] for h in rec["history"]] == ["onset", "reinforce"]

    def test_resolved_cause_allows_new_onset(self) -> None:
        """Рецидив после разрешения = НОВАЯ запись (resolved — терминал)."""
        bs: dict = dict(BODY_STATE_HEALTHY)
        apply_condition_changes(bs, [
            ConditionOp("onset", _cond("cond_a"), tick=1),
            ConditionOp("transition", _cond("cond_a"), to_status=ConditionStatus.STABLE, tick=2),
            ConditionOp("transition", _cond("cond_a"), to_status=ConditionStatus.RECOVERING, tick=3),
            ConditionOp("transition", _cond("cond_a"), to_status=ConditionStatus.RESOLVED, tick=4),
        ])
        apply_condition_changes(bs, [ConditionOp("onset", _cond("cond_b"), tick=9)])
        assert len(bs["conditions"]) == 2


class TestClustering:
    def test_manifestations_cluster_with_cause(self) -> None:
        """Инфекция + проявления (один caused_by) = ОДИН кластер; + перелом = два."""
        infection = condition_to_cause(_cond("cond_inf", "infection", caused_by="pathogen_1", severity=0.6))
        fever = condition_to_cause(_cond("cond_fev", "infection", caused_by="pathogen_1", severity=0.4))
        fracture = condition_to_cause(_cond("cond_frac", "trauma", caused_by="fall_1", severity=0.5))
        clusters = cluster_causes((infection, fever, fracture))
        assert len(clusters) == 2, "проявления одной причины кластеризуются вместе (анти-двойной-учёт)"
        flat = [c.cause_id for cl in clusters for c in cl]
        assert flat == ["cond_inf", "cond_fev", "cond_frac"]

    def test_manifestations_are_not_sources(self) -> None:
        """Контракт §10.1 п.2: manifestations — данные, их нельзя подать как p_i."""
        c = _cond()
        assert set(c.manifestations) == {"fever_001", "weakness_001"}
        assert c.to_dict()["manifestations"] == ["fever_001", "weakness_001"]
        # у PhysiologicalCause нет поля manifestations — проявления не источник
        assert not hasattr(condition_to_cause(c), "manifestations")


class TestStatusMachine:
    def test_legal_chain_full_lifecycle(self) -> None:
        """Полный цикл: onset → worsening → stable → recovering → resolved."""
        bs: dict = dict(BODY_STATE_HEALTHY)
        apply_condition_changes(bs, [ConditionOp("onset", _cond(), tick=1)])
        seq = [ConditionStatus.WORSENING, ConditionStatus.STABLE, ConditionStatus.RECOVERING, ConditionStatus.RESOLVED]
        for i, nxt in enumerate(seq):
            apply_condition_changes(bs, [ConditionOp("transition", _cond(), to_status=nxt, tick=i + 2)])
        assert bs["conditions"][0]["status"] == "resolved"

    def test_no_symptom_does_not_heal(self) -> None:
        """Вердикт 7.6.1: отсутствие активного симптома ≠ заживление —
        worsening напрямую в resolved ЗАПРЕЩЁН (только через recovering)."""
        bs: dict = dict(BODY_STATE_HEALTHY)
        apply_condition_changes(bs, [
            ConditionOp("onset", _cond(), tick=1),
            ConditionOp("transition", _cond(), to_status=ConditionStatus.WORSENING, tick=2),
        ])
        with pytest.raises(ValueError, match="нелегальный переход"):
            apply_condition_changes(bs, [ConditionOp("transition", _cond(), to_status=ConditionStatus.RESOLVED, tick=3)])
        assert bs["conditions"][0]["status"] == "worsening"

    def test_resolved_is_terminal(self) -> None:
        bs: dict = dict(BODY_STATE_HEALTHY)
        apply_condition_changes(bs, [
            ConditionOp("onset", _cond(), tick=1),
            ConditionOp("transition", _cond(), to_status=ConditionStatus.STABLE, tick=2),
            ConditionOp("transition", _cond(), to_status=ConditionStatus.RECOVERING, tick=3),
            ConditionOp("transition", _cond(), to_status=ConditionStatus.RESOLVED, tick=4),
        ])
        with pytest.raises(ValueError, match="терминал"):
            apply_condition_changes(bs, [ConditionOp("transition", _cond(), to_status=ConditionStatus.STABLE, tick=5)])


class TestTraumaMarkersAdapter:
    def test_projection_zero_threat_no_migration(self) -> None:
        """Исторические маркеры ≠ текущие травмы: kind=trauma_marker, нулевая
        угроза; само поле маркеров НЕ мутируется (миграция запрещена)."""
        markers = {"will_broken", "battle_scar"}
        snapshot_markers = set(markers)  # копия — проверка неизменности
        causes = trauma_markers_to_causes(markers)
        assert len(causes) == 2
        assert all(c.kind == CauseKind.TRAUMA_MARKER for c in causes)
        assert all(c.severity == 0.0 and c.immediate_life_threat == 0.0 for c in causes)
        assert markers == snapshot_markers, "адаптер мутировал trauma_markers — миграция запрещена"

    def test_legacy_reader_contract_untouched(self) -> None:
        """Читатель will.py: trauma_markers остаётся Set[str] в psyche —
        адаптер работает на проекции, не на поле (grep-гейт §6 закрывает остальное)."""
        assert trauma_markers_to_causes([]) == ()
        assert trauma_markers_to_causes(None) == ()
        assert trauma_markers_to_causes("not-a-set") == ()


class TestSingleWriter:
    def test_single_writer_gate(self) -> None:
        """Единственная точка записи body_state["conditions"] — apply_condition_changes
        (grep-гейт по ПРОД-КОДУ backend/app: только body_state-контекстные
        чтения/записи и setdefault; локальные переменные conditions /
        state.conditions — другой домен, не матчятся; тесты/доки — вне гейта,
        там свободное чтение своих фикстур). Новые прод-писатели роняют тест."""
        out = subprocess.run(
            ["git", "grep", "-l", "-E", r'body_state\.get\("conditions"|body_state\["conditions"\]|setdefault\("conditions"', "--", "backend/app"],
            cwd=_BACKEND.parent, capture_output=True, text=True,
        ).stdout.splitlines()
        allowed = {"backend/app/domain/body_conditions.py"}
        strays = [f for f in out if f not in allowed]
        assert not strays, f"писатели/читатели body_state.conditions ВНЕ единственного механизма: {strays}"

    def test_registry_is_closed_data(self) -> None:
        """Реестр типов — закрытые данные (не каталог болезней с логикой)."""
        assert set(CONDITION_TYPE_REGISTRY) == {
            "trauma", "infection", "poisoning", "hypothermia", "exhaustion", "deficiency"
        }
        with pytest.raises(Exception):
            Condition(condition_id="cond_x", type="game_magic_disease")


class TestDeterministicReplay:
    def test_same_ops_same_state(self) -> None:
        """Два прогона одинаковой последовательности → идентичный body_state (без RNG)."""
        import copy as _copy

        def _run() -> dict:
            bs = dict(BODY_STATE_HEALTHY)
            apply_condition_changes(bs, [
                ConditionOp("onset", _cond("cond_a", "infection", "pathogen_1", 0.65), tick=1),
                ConditionOp("transition", _cond("cond_a", "infection", "pathogen_1"), to_status=ConditionStatus.WORSENING, tick=2),
                ConditionOp("reinforce", _cond("cond_c", "infection", "pathogen_1", 0.7), tick=3),
            ])
            return json.loads(json.dumps(bs, sort_keys=True, ensure_ascii=False))

        assert _run() == _run()
