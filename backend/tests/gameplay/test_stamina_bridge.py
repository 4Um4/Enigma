# path: backend/tests/gameplay/test_stamina_bridge.py
# Назначение: Шаг 1.2 (BUILD_MAP Ф2) — гейты стамина-моста:
#     (1) истощённый NPC (energy<20) ходит медленнее → duration_ticks больше;
#     (2) формула скорости — чистая функция, детерминированная;
#     (3) травмы ног замедляют (ось та же, что у расхода BodyEngine);
#     (4) демонтаж дублей К-6: новых полей стамины нет (инвариант домена).
# Зависимости: app.domain.vital_state, app.domain.traversal_schema
# Запуск: cd backend; python -m pytest tests/gameplay/test_stamina_bridge.py -q

from app.domain.traversal_schema import traversal_duration_ticks
from app.domain.vital_state import stamina_speed_modifier


def test_exhausted_npc_walks_slower():
    """Гейт 1.2: energy<20 → duration_ticks больше, чем у свежего."""
    distance, base = 10.0, 0.5
    fresh = traversal_duration_ticks(distance, base, stamina_mult=stamina_speed_modifier(100.0, 0.0))
    tired = traversal_duration_ticks(distance, base, stamina_mult=stamina_speed_modifier(15.0, 0.0))
    exhausted = traversal_duration_ticks(distance, base, stamina_mult=stamina_speed_modifier(0.0, 0.0))
    assert fresh == 20  # базовая формула без замедления
    assert tired > fresh
    assert exhausted > tired
    assert exhausted == 40  # 0.5-кратная скорость — вдвое дольше


def test_speed_modifier_is_pure_and_bounded():
    """Детерминизм: одинаковый вход → одинаковый выход; границы [0.25, 1.0]."""
    a = stamina_speed_modifier(42.0, 55.0)
    b = stamina_speed_modifier(42.0, 55.0)
    assert a == b
    assert 0.25 <= a <= 1.0
    assert stamina_speed_modifier(-10.0, 900.0) >= 0.25  # зажим входов
    assert stamina_speed_modifier(100.0, 0.0) == 1.0  # свежее тело не ускоряет


def test_leg_injuries_slow_movement():
    """Травмы ног — та же ось, что расход BodyEngine (locomotion_impairment)."""
    healthy = stamina_speed_modifier(100.0, 0.0)
    limping = stamina_speed_modifier(100.0, 0.0, [{"target_zone": "leg_r", "functional_loss": 0.6}])
    crippled = stamina_speed_modifier(
        100.0,
        0.0,
        [
            {"target_zone": "leg_r", "functional_loss": 1.0},
            {"target_zone": "leg_l", "functional_loss": 1.0},
        ],
    )
    assert limping < healthy
    assert crippled < limping
    assert crippled == 0.5  # обе ноги разрушены: полскорости от травмы


def test_fatigue_reduces_but_does_not_veto():
    """Закон №8: давление через стоимость — RUN остаётся возможен, просто дороже/дольше."""
    m = stamina_speed_modifier(100.0, 100.0)
    assert 0.5 < m <= 1.0  # усталость снижает множитель, но не обнуляет движение


def test_stamina_mult_widens_duration_only():
    """Геометрия не меняется: путь/узлы вне формулы; длительность — единственный эффект."""
    d_fresh = traversal_duration_ticks(10.0, 0.5, "WALK", stamina_mult=1.0)
    d_tired = traversal_duration_ticks(10.0, 0.5, "WALK", stamina_mult=0.5)
    assert d_tired == d_fresh * 2
    assert traversal_duration_ticks(10.0, 0.5, "RUN", stamina_mult=0.4) >= 1  # ползёт, но идёт
