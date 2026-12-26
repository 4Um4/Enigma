# backend/tests/test_npc_loader.py
# python -m pytest backend/tests/test_npc_loader.py -v --tb=short
"""
Тесты для NPC Loader (Migration Adapter).
Проверяем, что грязный JSON из major_npcs.json корректно маппится в чистый NPCProfileL0,
а весь легаси-мусор (routine, memory_trace, social_stats) отбрасывается.
"""

import pytest
from app.domain.identity_events import EffectiveDrives

_MOCK_DRIVES = EffectiveDrives.from_dict({"control": 0.5, "significance": 0.5, "fear": 0.5, "desire": 0.5})

from app.models.npc_profile import NPCProfileL0, PsycheBase
from app.services.npc.npc_loader import load_profile_from_legacy_json

# Фикстура: имитация реального куска major_npcs.json (с мусором)
RAW_TORNIN_LEGACY = {
    "id": "tavern_keeper_tornin",
    "name": "Торнин Серебряная Луна",
    "tier": "major",
    "gender": "мужской",
    "description": "Коренастый мужчина за пятьдесят, фартук залит пивом...",
    "status_profile": {"freedom": 75, "wealth": 40},  # Мусор для L0
    "visible_markers": ["apron", "keys"],  # Мусор для L0
    "drives": {"control": 0.5, "significance": 0.25, "fear": 0.15, "desire": 0.1},
    "psyche": {
        "willpower": 65,
        "stress": 0,  # Динамика! Должна быть проигнорирована
        "breakpoint": 80,
        "loyalty_true": 60,  # Старое имя поля
    },
    "social_stats": {"trust": 1.0},  # Динамика! Должна быть проигнорирована
    "routine": {"current": "working"},  # Мусор
    "memory_trace": [{"event": "Столовые приборы? Не дождишься..."}],  # МУСОР КРИТИЧЕСКИЙ
}


class TestNPCLoaderMigration:
    def test_load_returns_correct_l0_type(self) -> None:
        profile = load_profile_from_legacy_json(RAW_TORNIN_LEGACY)
        assert isinstance(profile, NPCProfileL0)
        assert isinstance(profile.psyche_base, PsycheBase)

    def test_base_fields_mapped_correctly(self) -> None:
        profile = load_profile_from_legacy_json(RAW_TORNIN_LEGACY)
        assert profile.id == "tavern_keeper_tornin"
        assert profile.tier == "major"
        assert "Коренастый" in profile.backstory

    def test_drives_extracted_ignoring_rest(self) -> None:
        profile = load_profile_from_legacy_json(RAW_TORNIN_LEGACY)
        assert profile.drives_base["control"] == 0.5
        assert profile.drives_base["desire"] == 0.1
        # Убеждаемся, что мусор из social_stats не просочился в drives
        assert "trust" not in profile.drives_base

    def test_psyche_extracted_ignoring_dynamic_stress(self) -> None:
        profile = load_profile_from_legacy_json(RAW_TORNIN_LEGACY)
        assert profile.psyche_base.willpower == 65
        assert profile.psyche_base.breakpoint == 80
        assert profile.psyche_base.loyalty_base == 60  # Проверяем маппинг старого имени

        # КРИТИЧЕСКО: У NPCProfileL0 НЕТ поля stress.
        # Если парсер попытается его записать, тест упадёт (frozen=True не даст).


# P1 FIX: Тест на парсинг долгосрочной цели (goal)
RAW_NPC_WITH_GOAL = {
    **RAW_TORNIN_LEGACY,
    "goal": "Найти убийцу брата",
}


class TestNPCLoaderGoalParsing:
    def test_goal_parsed_correctly(self) -> None:
        profile = load_profile_from_legacy_json(RAW_NPC_WITH_GOAL)
        assert not hasattr(profile, "goal"), "Поле goal должно быть удалено (S127)"

    def test_goal_defaults_to_empty(self) -> None:
        profile = load_profile_from_legacy_json(RAW_TORNIN_LEGACY)
        assert not hasattr(profile, "goal"), "Поле goal должно быть удалено (S127)"
        # Это гарантирует, что динамика отсечена.

    def test_missing_id_raises_value_error(self) -> None:
        bad_json = {"name": "Безымянный", "drives": {}}
        with pytest.raises(ValueError, match="Invalid NPC profile format"):
            load_profile_from_legacy_json(bad_json)


# =============================================================================
# C3 Identity Schema (docs/audits/C3_IDENTITY_SCHEMA_DECISION.md)
# =============================================================================

from pathlib import Path

_CONFIG_NPC = Path(__file__).resolve().parents[2] / "config" / "npc"


class TestC3IdentitySchemaV2:
    """v2-анкета: раздельные поля читаются как есть, display_name — сборка."""

    def test_v2_fields_loaded(self) -> None:
        raw = {
            "id": "test_npc",
            "name": "Орм",
            "occupation": "Кузнец",
            "identity_schema": "v2",
            "drives": {},
            "psyche": {},
        }
        profile = load_profile_from_legacy_json(raw)
        assert profile.name == "Орм"
        assert profile.occupation == "Кузнец"
        assert profile.epithet is None
        assert profile.identity_schema == "v2"

    def test_v2_display_name_assembly(self) -> None:
        # C3 §4: name + epithet + " — " + occupation, регистр авторский.
        raw = {
            "id": "test_npc",
            "name": "Торнин",
            "occupation": "Тавернщик",
            "epithet": "Серебряная Луна",
            "identity_schema": "v2",
            "drives": {},
            "psyche": {},
        }
        profile = load_profile_from_legacy_json(raw)
        assert profile.display_name == "Торнин Серебряная Луна — Тавернщик"

    def test_v2_display_name_name_only(self) -> None:
        raw = {
            "id": "test_npc",
            "name": "Тень",
            "identity_schema": "v2",
            "drives": {},
            "psyche": {},
        }
        profile = load_profile_from_legacy_json(raw)
        assert profile.display_name == "Тень"

    def test_no_role_derived_from_archetype_or_title(self) -> None:
        # Запрет C3 §5.3: role/occupation НЕ выводится из _archetype/title.
        raw = {
            "id": "test_npc",
            "name": "Кузнец Орм",  # legacy составное имя
            "_archetype": "blacksmith",
            "status_profile": {"title": "Кузнец"},
            "drives": {},
            "psyche": {},
        }
        profile = load_profile_from_legacy_json(raw)
        assert profile.occupation is None
        assert profile.epithet is None
        assert profile.identity_schema == ""
        # НЕ-нормализация: сырая строка остаётся каноническим name.
        assert profile.name == "Кузнец Орм"
        # Legacy display = сырая строка без разреза.
        assert profile.display_name == "Кузнец Орм"


class TestC3RealQuestionnaires:
    """Шесть реальных анкет: чистые имена, утверждённые occupation (контракт C3 §2)."""

    _EXPECTED = {
        "blacksmith_orm": ("Орм", "Кузнец", None),
        "guard_borko": ("Борко", "Стражник", None),
        "tavern_keeper_tornin": ("Торнин", "Тавернщик", "Серебряная Луна"),
        "merchant_goran": ("Горан", "Купец", None),
        "thief_shadow": ("Тень", "Вор", None),
        "maid_lusya": ("Люся", "Официантка", None),
    }

    def test_real_questionnaires_canonical(self) -> None:
        import json as _json

        from app.services.npc.npc_loader import _load_json_file

        for _id, (name, occupation, epithet) in self._EXPECTED.items():
            raw = _load_json_file(_CONFIG_NPC / "individuals" / f"{_id.split('_')[-1]}.json")
            profile = load_profile_from_legacy_json(raw)
            assert profile.id == _id, f"id изменён у {_id}"
            assert profile.name == name, f"name не канон у {_id}: {profile.name!r}"
            assert profile.occupation == occupation, f"occupation не канон у {_id}"
            assert profile.epithet == epithet, f"epithet не канон у {_id}"
            assert profile.identity_schema == "v2", f"маркер v2 отсутствует у {_id}"
            # name_forms сохранены (алиасы не удаляются).
            assert len(raw.get("name_forms", [])) >= 3, f"name_forms утеряны у {_id}"
            # display_name — производное, не содержит machine-id.
            assert _id not in profile.display_name, f"machine-id в display_name у {_id}"
