# -*- coding: utf-8 -*-
"""
[JOURNAL-B4-FIX] контракт журнального гейта NpcDialogueSubscriber.

Skip только если SQ-снимок старше канонического «сейчас» более чем на
_JOURNAL_SQ_STALE_TICKS. event_tick (submit-время) в гейте не участвует:
queued-реплика дренится позже постановки на LLM-латенси.

Запуск: cd backend; python -m pytest tests/test_journal_b4_gate.py -v
"""
import unittest

from app.services.events.npc_dialogue_subscriber import (
    NpcDialogueSubscriber,
    _JOURNAL_SQ_STALE_TICKS,
)


class _Session:
    def to_prompt_block(self):
        return ""


class _Memory:
    def get_dialogue_session(self, *a, **k):
        return _Session()

    def add_dialogue_turn(self, **kwargs):
        pass


class _Store:
    def update(self, *args, **kwargs):
        return None


class _Avatar:
    def __init__(self):
        self.journal = []

    def get_known_name(self, cid, nid):
        return None

    def get_name_display(self, cid, nid, resolved, confirmed):
        return resolved or nid

    def note_name_intro(self, *a, **k):
        pass

    def note_name_heard(self, *a, **k):
        pass

    def append_journal(self, **kwargs):
        self.journal.append(kwargs)


class _SQ:
    def __init__(self, tick_id, dist):
        self.tick_id = tick_id
        self._dist = dist
        self._npc_positions = {
            "npc_x": {"name": "Горан", "local_position": {"x": 1.0, "y": 1.0}},
            "player": {"name": "Игрок", "local_position": {"x": 2.0, "y": 2.0}},
        }

    def player_distances(self, ids):
        return {nid: self._dist for nid in ids}


def _event(event_tick=4):
    return {
        "source": "npc_x",
        "payload": {
            "target_id": "player",
            "text": "Ночь сегодня тихая, но мосты скрипят.",
            "tone": "NEUTRAL",
            "topic": "ночь",
            "event_tick": event_tick,
        },
    }


def _subscriber(tick, sq):
    avatar = _Avatar()
    sub = NpcDialogueSubscriber(
        memory_manager=_Memory(),
        relationship_store=_Store(),
        avatar_service=avatar,
        spatial_query_provider=lambda: sq,
        tick_provider=lambda: tick,
    )
    return sub, avatar


class TestJournalB4Gate(unittest.TestCase):
    def test_fresh_snapshot_writes_journal_despite_submit_lag(self):
        """event_tick=4 (submit), мир и SQ на 10-м тике — реплика пишется."""
        sub, avatar = _subscriber(tick=10, sq=_SQ(tick_id=10, dist=2.0))
        sub.on_npc_spoke(_event(event_tick=4))
        self.assertEqual(len(avatar.journal), 1)
        self.assertEqual(avatar.journal[0]["channel"], "direct")
        self.assertEqual(avatar.journal[0]["npc_id"], "npc_x")

    def test_one_tick_behind_is_tolerated(self):
        """Отставание снимка ровно на допуск — пишем (артефакт turn-пайплайна)."""
        sub, avatar = _subscriber(tick=10, sq=_SQ(tick_id=10 - _JOURNAL_SQ_STALE_TICKS, dist=2.0))
        sub.on_npc_spoke(_event(event_tick=4))
        self.assertEqual(len(avatar.journal), 1)

    def test_stale_snapshot_skips_journal(self):
        """Снимок старше мира за пределом допуска — skip + диагностируемый WARN."""
        sub, avatar = _subscriber(tick=10, sq=_SQ(tick_id=10 - _JOURNAL_SQ_STALE_TICKS - 1, dist=2.0))
        with self.assertLogs("app.services.events.npc_dialogue_subscriber", level="WARNING") as cm:
            sub.on_npc_spoke(_event(event_tick=4))
        self.assertEqual(avatar.journal, [])
        self.assertTrue(any("journal SKIP (stale SQ" in line for line in cm.output))

    def test_no_tick_provider_fail_open(self):
        """Без tick_provider (тестовый dict-контракт) гейт отключён — паритет."""
        avatar = _Avatar()
        sub = NpcDialogueSubscriber(
            memory_manager=_Memory(),
            relationship_store=_Store(),
            avatar_service=avatar,
            spatial_query_provider=lambda: _SQ(tick_id=999, dist=2.0),
        )
        sub.on_npc_spoke(_event(event_tick=4))
        self.assertEqual(len(avatar.journal), 1)

    def test_direct_reply_bypasses_distance_membrane(self):
        """M17 (DEF-KNOW RM-JOURNAL-DIRECT): прямая реплика игроку пишется в журнал
        без SQ-дистанции - разговор состоялся по определению канала
        (npc_dialogue_subscriber:348-363); дефект player_distances 999.0 больше
        не роняет ответы НПС молча. Bypass сопровождается [JOURNAL-DIRECT]."""
        sub, avatar = _subscriber(tick=10, sq=_SQ(tick_id=10, dist=20.0))
        with self.assertLogs("app.services.events.npc_dialogue_subscriber", level="INFO") as cm:
            sub.on_npc_spoke(_event(event_tick=4))
        self.assertEqual(len(avatar.journal), 1)
        self.assertTrue(any("JOURNAL-DIRECT" in line for line in cm.output))


if __name__ == "__main__":
    unittest.main()
