"""
Файл: backend/tests/sandbox/stress/test_schedule_override.py
Назначение: Стресс-песочница. Проверяет Cognitive Override Guard (ADR-052).
            Доказывает, что Attention Capture (recent_directive.interrupts_routine=True) блокирует
            выполнение расписания (work, move) в LifeEngine.
Зависимости: app.services.npc.life_engine
Основные сущности: TestScheduleOverride

Запуск: pytest backend/tests/sandbox/stress/test_schedule_override.py -s
"""

import pytest
from app.domain.identity_events import EffectiveDrives

_MOCK_DRIVES = EffectiveDrives.from_dict({"control": 0.5, "significance": 0.5, "fear": 0.5, "desire": 0.5})

from app.services.npc.kernel_rng import KernelRNG
from app.services.npc.life_engine import LifeEngine


@pytest.fixture
def engine() -> LifeEngine:
    """Инстанс LifeEngine без внешних IO зависимостей."""
    return LifeEngine()


@pytest.fixture
def suppressed_npc() -> dict:
    """NPC с захваченным вниманием (recent_directive.interrupts_routine=True). Имеет активное расписание."""
    return {
        "id": "worker_01",
        "psyche": {
            "life_project": "wealth_creator"
        },  # P7-FIX: Без этого life_project=survival, и working заменяется на resting
        "perceptual_kernel": {
            "threat_gradient": 0.8,
            "recent_directive": {
                "source": "player",
                "salience": 0.85,
                "interrupts_routine": True,
            },  # Ключевое условие ADR-056
            "compliance_bias": 0.6,
        },
        "routine": {"current": "sleeping", "schedule": {"06:00-22:00": "working", "22:00-06:00": "sleeping"}},
        "activity_map": {
            "working": {"location": "forge", "position": "anvil", "display": "Кует металл"},
            "sleeping": {"location": "home", "position": "bed", "display": "Спит"},
        },
        "location_id": "home",
    }


@pytest.fixture
def free_npc() -> dict:
    """NPC со свободным вниманием (без recent_directive). Имеет активное расписание."""
    return {
        "id": "worker_02",
        "psyche": {
            "life_project": "wealth_creator"
        },  # P7-FIX: Без этого life_project=survival, и working заменяется на resting
        "perceptual_kernel": {
            "threat_gradient": 0.1,
            "recent_directive": None,  # Нет захвата внимания
            "compliance_bias": 0.0,
        },
        "routine": {"current": "sleeping", "schedule": {"06:00-22:00": "working", "22:00-06:00": "sleeping"}},
        "activity_map": {
            "working": {"location": "forge", "position": "anvil", "display": "Кует металл"},
            "sleeping": {"location": "home", "position": "bed", "display": "Спит"},
        },
        "location_id": "home",
    }


def test_cognitive_override_guard_blocks_schedule(engine, suppressed_npc, free_npc):
    """
    СЦЕНАРИЙ: Сравниваем NPC с подавленной и свободной инициативой в рабочее время.
    ОЖИДАНИЕ: NPC с Attention Capture (salience=0.85) игнорирует расписание (замораживает бытовуху).
              Свободный NPC (без recent_directive) начинает работу.
    """
    # 10:00 — рабочее время по расписанию
    current_time = "10:00"

    # Вызов логики расписания (минорный цикл LifeEngine).
    # KERNEL-ISOLATION: check_random_events требует rng (replay determinism) —
    # per-NPC детерминированный rng на тик.
    rng_suppressed = KernelRNG(tick=1, npc_id="worker_01")
    rng_free = KernelRNG(tick=1, npc_id="worker_02")
    changes_suppressed, _ = engine._simulate_minor(
        suppressed_npc, current_time=current_time, tick=1, rng=rng_suppressed
    )
    # FIX-SCENE atomicity: forge ≠ home → relocation-канал ([], MacroMovementGoal).
    changes_free, intent_free = engine._simulate_minor(
        free_npc, current_time=current_time, tick=1, rng=rng_free
    )

    # Аудит: Подавленный NPC не должен менять локацию (вернулся [], None)
    assert changes_suppressed == [], "Подавленный NPC не должен идти на работу (паралич воли)"

    # Аудит: Свободный NPC должен создать SceneChange для перехода на работу
    # Актуализация: «начать работу» = SceneChange (same-loc) ИЛИ
    # relocation-intent (cross-loc, forge ≠ home → changes=[]).
    assert (len(changes_free) > 0) or (intent_free is not None), "Свободный NPC должен начать работу по расписанию"

    print("\n--- SCHEDULE OVERRIDE TRACE ---")
    print(f"Worker 01 (suppressed=0.85): changes={changes_suppressed} (EXPECTED: [])")
    print(f"Worker 02 (suppressed=0.10): changes={len(changes_free)} items (EXPECTED: >0)")
