# -*- coding: utf-8 -*-
# path: backend/tests/micro/test_space_perception.py
# Назначение: стражи вычислимой перцепции (вердикт Мастера 2026-12-30: радиусы
#             из метража комнаты по человеческим нормам).
# Зависимости: pytest, math, app.domain.space_perception
# Основные сущности: TestSpacePerception

import math

import pytest

from app.domain.space_perception import (
    HEARING_SHOUT_M,
    HEARING_SPEECH_M,
    HEARING_WHISPER_M,
    SIGHT_CLEAR_M,
    SIGHT_NOTICE_M,
    bounded_by_room,
    location_hearing_cap_m,
    location_sight_cap_m,
    room_diagonal_m,
)


class TestRoomDiagonal:
    def test_tavern_hall_diagonal(self) -> None:
        """Метраж опорной локации: зал 13.5×12.5 → диагональ ≈ 18.4 м."""
        hall = [(0, 0), (13.5, 0), (13.5, 12.5), (0, 12.5)]
        d = room_diagonal_m(hall)
        assert abs(d - math.hypot(13.5, 12.5)) < 1e-9
        assert d == pytest.approx(18.4, abs=0.1)

    def test_empty_polygon(self) -> None:
        assert room_diagonal_m([]) == 0.0


class TestBoundedByRoom:
    def test_small_room_caps_shout(self) -> None:
        """Крик (15 м) в подсобке (диагональ 9.3) режется стенами до 9.3."""
        assert bounded_by_room(HEARING_SHOUT_M, 9.3) == pytest.approx(9.3, abs=1e-6)

    def test_big_room_keeps_norm(self) -> None:
        """В зале (18.4 м) норма крика (15) работает целиком."""
        assert bounded_by_room(HEARING_SHOUT_M, 18.4) == pytest.approx(HEARING_SHOUT_M, abs=1e-6)

    def test_tiny_room_minimum(self) -> None:
        """В каморке перцепция не падает ниже 2 м (вплотную всегда видно/слышно)."""
        assert bounded_by_room(HEARING_SPEECH_M, 1.0) == pytest.approx(2.0, abs=1e-6)

    def test_no_geometry_degrades_to_norm(self) -> None:
        """Геометрии нет — честная деградация к норме (не к нулю)."""
        assert bounded_by_room(HEARING_SPEECH_M, 0.0) == pytest.approx(HEARING_SPEECH_M, abs=1e-6)


class TestLocationCaps:
    def test_location_caps_from_rooms(self) -> None:
        """CAPы локации из метража комнат (таверна: зал 18.4 + подсобка 9.3)."""
        rooms = {
            "room_0": [(0, 0), (13.5, 0), (13.5, 12.5), (0, 12.5)],
            "room_1": [(14, 0), (19.5, 0), (19.5, 7.5), (14, 7.5)],
        }
        caps_sight = location_sight_cap_m(rooms)
        # Зрение (20) режется диагональю зала 18.4.
        assert caps_sight == pytest.approx(18.4, abs=0.1)
        # Крик (15) — норма ниже диагонали зала, CAP не режет.
        caps_shout = location_hearing_cap_m(rooms, HEARING_SHOUT_M)
        assert caps_shout == pytest.approx(HEARING_SHOUT_M, abs=1e-6)
        # Разговор (6) — норма (дальше идут стены зала, не норма).
        caps_speech = location_hearing_cap_m(rooms, HEARING_SPEECH_M)
        assert caps_speech == pytest.approx(HEARING_SPEECH_M, abs=1e-6)

    def test_no_geometry_falls_to_norms(self) -> None:
        assert location_sight_cap_m(None) == pytest.approx(SIGHT_NOTICE_M, abs=1e-6)
        assert location_hearing_cap_m(None, HEARING_SPEECH_M) == pytest.approx(HEARING_SPEECH_M, abs=1e-6)


class TestNormsSanity:
    def test_norm_ordering(self) -> None:
        """Человеческие нормы по порядку: шёпот < разговор < крик; лица < движение."""
        assert HEARING_WHISPER_M < HEARING_SPEECH_M < HEARING_SHOUT_M
        assert SIGHT_CLEAR_M < SIGHT_NOTICE_M
