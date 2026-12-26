# path: /project/backend/tests/micro/test_d40_mask_roles.py
# Назначение: Шаг 3.3 (ревизия 2026-12-21) — ролевой контракт маски (MEM-D40):
#   прямой вопрос посторонним, свидетель, доверенное лицо; решает
#   disclosure_policy; невинное не маскируется никому.
# Зависимости: app.services.verbalization.disclosure_policy.
# Основные сущности: test_direct_question_stranger_withholds, test_witness_discloses,
#   test_trusted_mask_not_disclose, test_innocent_never_masked, test_guard_directive_ready.

from app.services.verbalization.disclosure_policy import GUARD_DIRECTIVE, disclosure_policy

_VIOLENCE = "начал насиловать Люсю — ей тогда было одиннадцать"
_GUILD = "предупредил Гильдию воров о заказе меча"
_INNOCENT = "пришёл из гор; единственный кузнец в посёлке"


def test_direct_question_stranger_withholds() -> None:
    # прямой вопрос от постороннего (не в известных, доверие неизвестно)
    assert disclosure_policy(_VIOLENCE, asker_id="player", trust=None) == "withhold"
    assert disclosure_policy(_GUILD, asker_id="player", trust=None) == "withhold"


def test_witness_discloses() -> None:
    # свидетель события уже знает тайну: плата раскрытия с него не берётся
    assert disclosure_policy(
        _VIOLENCE, asker_id="guard_borko", known_ids={"blacksmith_orm", "guard_borko"}, trust=30.0
    ) == "disclose"


def test_trusted_mask_not_disclose() -> None:
    # доверенное лицо (>=50): тайна не выдаётся целиком — только маска
    assert disclosure_policy(_VIOLENCE, asker_id="player", trust=60.0) == "mask"
    assert disclosure_policy(_GUILD, asker_id="player", trust=60.0) == "mask"


def test_innocent_never_masked() -> None:
    # невинная биография не маскируется никому — иначе «молчат не в темры
    for trust in (None, 10.0, 40.0, 90.0):
        assert disclosure_policy(_INNOCENT, asker_id="player", trust=trust) == "disclose"


def test_guard_directive_ready() -> None:
    # охрана — единый непустой текст (один источник, K22-7)
    assert GUARD_DIRECTIVE.strip()
    assert "тайн" in GUARD_DIRECTIVE.lower()
