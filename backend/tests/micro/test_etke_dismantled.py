# -*- coding: utf-8 -*-
"""
path: backend/tests/micro/test_etke_dismantled.py
Назначение: гейт демонтажа ETKE (ADR-O-458 «ETKE Cleanup», вердикт Мастера):
    мёртвый runtime-корпус удалён (фаза continuous motion, math-компоненты
    SteeringResolver/CollisionAvoidance/MotionIntegrator, hard-слой стигмергии,
    DeformationRecord); в проде не осталось ссылок; живые контуры (soft-следы
    combat, геометрия комнат, WTP-фасад, velocity-SSOT/проекция Step A) — на месте.
    DriveVector/MotionPrimitive/BodySchema/KinematicProfile сохранены как
    контракты будущего Locomotion Controller (этап 3).
Зависимости: pathlib, re
Основные сущности: TestEtkeDismantled
Запуск: python -m pytest backend/tests/micro/test_etke_dismantled.py -v
"""

import importlib
import re
from pathlib import Path

import pytest

_APP_DIR = Path(__file__).resolve().parents[2] / "app"
_BACKEND_DIR = Path(__file__).resolve().parents[2]


class TestEtkeDismantled:
    def test_dead_modules_absent(self) -> None:
        """Удалённые модули не импортируются."""
        for module in ("app.services.phases.motion", "app.services.motion.motion_pipeline"):
            with pytest.raises(ModuleNotFoundError):
                importlib.import_module(module)

    def test_dead_files_absent(self) -> None:
        """Файлов удалённых компонентов не существует."""
        assert not (_APP_DIR / "services" / "phases" / "motion.py").exists()
        assert not (_APP_DIR / "services" / "motion").exists()

    def test_no_prod_references_to_dismantled(self) -> None:
        """В прод-коде не осталось ЖИВЫХ использований демонтированных
        сущностей (импорты/вызовы); исторические упоминания в комментариях
        о самом демонтаже — не использования и не считаются."""
        forbidden = re.compile(
            r"from app\.services\.phases\.motion import|from app\.services\.motion|"
            r"import motion_pipeline|SteeringResolver\.|CollisionAvoidance\.|"
            r"MotionIntegrator\.|DeformationRecord\(|purge_hard_overrides\(|"
            r"_process_continuous_motion\("
        )
        hits: list[str] = []
        for py in (_APP_DIR).rglob("*.py"):
            code_lines = [
                line
                for line in py.read_text(encoding="utf-8", errors="ignore").splitlines()
                if not line.strip().startswith("#")
            ]
            if forbidden.search("\n".join(code_lines)):
                hits.append(str(py.relative_to(_BACKEND_DIR)))
        assert hits == [], f"Живые ссылки на демонтированный ETKE в проде: {hits}"

    def test_hard_layer_gone_soft_layer_alive(self) -> None:
        """Hard-слой деформаций удалён; soft-следы (боевые) и decay — живы."""
        wtp_text = (_APP_DIR / "services" / "spatial" / "world_topology_provider.py").read_text(
            encoding="utf-8", errors="ignore"
        )
        assert "apply_trace" in wtp_text, "soft-слой (боевые следы) должен жить"
        assert "step_decay" in wtp_text, "decay следов должен жить"
        assert "apply_deformation" not in wtp_text, "hard-слой удалён"
        idle_text = (_APP_DIR / "services" / "phases" / "idle_services.py").read_text(
            encoding="utf-8", errors="ignore"
        )
        assert "step_decay()" in idle_text, "тик-обслуживание soft-слоя живо"

    def test_controller_contracts_preserved(self) -> None:
        """Контракты этапа 3 сохранены в motion_core (DriveVector/BodySchema/
        KinematicProfile/AffordanceVector) — по вердикту не удалялись."""
        core_text = (_APP_DIR / "domain" / "motion_core.py").read_text(encoding="utf-8", errors="ignore")
        for contract in ("class DriveVector", "class BodySchema", "class KinematicProfile", "class AffordanceVector"):
            assert contract in core_text, f"Контракт {contract} должен сохраниться"
        assert "class DeformationRecord" not in core_text, "DeformationRecord демонтирован"

    def test_rooms_geometry_preserved(self) -> None:
        """Геометрия комнат не тронута (compile_graph → spatial_service)."""
        svc_text = (_APP_DIR / "services" / "spatial" / "spatial_service.py").read_text(
            encoding="utf-8", errors="ignore"
        )
        assert "rooms_geometry" in svc_text
        graph_text = (_APP_DIR / "services" / "spatial" / "graph_compiler.py").read_text(
            encoding="utf-8", errors="ignore"
        )
        assert "rooms_geometry" in graph_text

    def test_velocity_ssot_single_writer_unchanged(self) -> None:
        """SSOT velocity: писатель по-прежнему один (SSM-ветка SceneChange);
        запись velocity в npc-dict — только проекция Step A (life_engine)."""
        vel_writes = [
            py.name
            for py in (_APP_DIR).rglob("*.py")
            if re.search(r'\[.velocity.\]\s*=', py.read_text(encoding="utf-8", errors="ignore"))
        ]
        assert vel_writes == ["life_engine.py"], f"Лишние писатели velocity: {vel_writes}"
