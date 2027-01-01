"""
path: backend/tests/sandbox/micro/test_no_telepathy_in_ui.py
Назначение: Верификация Rule 11 (Нет телепатии в UI) и контракта WorldSnapshotDTO
Зависимости: app.domain.snapshot
Основные сущности: WorldSnapshotDTO, NPCPositionDTO

Запуск: cd backend; python -m pytest tests/sandbox/micro/test_no_telepathy_in_ui.py -v --tb=short; cd ..
"""

from app.domain.identity_events import EffectiveDrives

_MOCK_DRIVES = EffectiveDrives.from_dict({"control": 0.5, "significance": 0.5, "fear": 0.5, "desire": 0.5})

from app.domain.snapshot import NPCPositionDTO, WorldSnapshotDTO


class TestNoTelepathyInUI:
    """Rule 11: Передача Игроку внутренних состояний NPC (HP, fear, trust) запрещена."""

    def test_npc_position_dto_has_no_internal_stats(self) -> None:
        """ДОКАЗЫВАЕТ: DTO позиции NPC, уходящее во фронтенд, не содержит скрытых внутренних параметров."""
        # Поля, которые NPCState имеет внутри, но фронтенд НЕ ДОЛЖЕН видеть напрямую.
        # hp/max_hp ИСКЛЮЧЕНЫ из запрета ADR-467 (вердикт Мастера 2026-12-29):
        # в DTO уходят проекции для СЛОВА-шкалы здоровья (i18n.HEALTH_SCALE);
        # цифры игроку не показываются — рендерер печатает только слово.
        forbidden_keys = {
            "fear",
            "trust",
            "stress",
            "pain",
            "blood_loss",
            "shock_impulse",
            "will_state",
        }

        # Получаем все поля DTO
        dto_fields = set(NPCPositionDTO.__dataclass_fields__.keys())

        leaks = dto_fields.intersection(forbidden_keys)
        assert not leaks, f"Rule 11 Нарушено: NPCPositionDTO содержит внутренние поля: {leaks}"

    def test_world_snapshot_dto_has_no_internal_npc_states(self) -> None:
        """ДОКАЗЫВАЕТ: WorldSnapshotDTO не имеет полей для передачи массива внутренних состояний NPC."""
        # Поля, которые нарушали бы мембрану восприятия, если бы существовали в снимке мира
        forbidden_keys = {"all_npcs_raw", "npc_states", "npc_internal_states", "affect_states"}

        dto_fields = set(WorldSnapshotDTO.__dataclass_fields__.keys())

        leaks = dto_fields.intersection(forbidden_keys)
        assert not leaks, f"Rule 11 Нарушено: WorldSnapshotDTO содержит поля с внутренними состояниями: {leaks}"
