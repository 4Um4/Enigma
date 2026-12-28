# path: backend/tests/micro/benchmark_rig_kinematics.py
# Назначение: измерительный прогон pure Collider Rig для 200 актёров.
# Зависимости: stdlib, app.services.body.rig_kinematics.
# Основные сущности: build/contact timings; это не нормативный тест CI.
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

_backend_root = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_backend_root))

from app.domain.traversal import BodyPart, Pose
from app.services.body.rig_kinematics import capsule_contacts, capsule_transforms


def _parts() -> tuple[BodyPart, ...]:
    zones = ("Head", "Torso", "Pelvis", "Arm_L", "Arm_R", "Leg_L", "Leg_R")
    return tuple(
        BodyPart(zone_id=zone, offset_z=0.2 * index, size_w=0.2, size_h=0.3, size_d=0.2, mass_share=1 / 7)
        for index, zone in enumerate(zones)
    )


def main() -> None:
    parts = _parts()
    t0 = time.perf_counter()
    rigs = [
        capsule_transforms(
            parts,
            Pose(float(actor) * 2.0, float(actor % 11) * 2.0, 0.0),
            0.01 * actor,
            "standing",
            {"standing": {}},
        )
        for actor in range(200)
    ]
    build_seconds = time.perf_counter() - t0

    t1 = time.perf_counter()
    contacts = sum(len(capsule_contacts(rig)) for rig in rigs)
    contact_seconds = time.perf_counter() - t1
    result = {
        "actors": 200,
        "parts_per_actor": 7,
        "capsules": len(rigs) * 7,
        "contacts": contacts,
        "build_seconds": build_seconds,
        "contact_seconds": contact_seconds,
        "total_seconds": build_seconds + contact_seconds,
    }
    out = Path(__file__).with_name("rig_kinematics_benchmark.json")
    out.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))
    print("SAVED:", out)


if __name__ == "__main__":
    main()
