# -*- coding: utf-8 -*-
# path: /project/backend/tests/gameplay/test_dialogue_journal_order.py
# Назначение: [J-ORDER FIX] инвариант порядка журнала диалогов (FIFO J-100):
#   реплика игрока (channel="self") обязана стоять в SSOT РАНЬШЕ реплик мира
#   того же хода: direct-ответа NPC и narrative Рассказчика.
#   Причина: пост-тик self-запись (после unlock_tick) писалась ПОСЛЕ
#   in-turn direct-записи — ответ NPC попадал в журнал раньше вопроса.
#   Production-path ONLY (§5a.2): TavernGameplayHarness.player_action.
import pytest

try:
    from tests.gameplay.harness import TavernGameplayHarness
except ImportError:
    from gameplay.harness import TavernGameplayHarness

_TEXT = "Ты Торнин?"


def test_self_entry_precedes_world_entries_in_journal():
    h = TavernGameplayHarness()
    h.new_game()
    try:
        resp = h.player_action(_TEXT)
        assert resp is not None, "run_turn вернул None"
        journal = h.game_loop.avatar_service.get_journal(h.campaign_id)
        print("[J-ORDER] журнал после хода игрока:")
        for _i, _e in enumerate(journal):
            print(
                f"  [{_i}] {_e.get('channel')} | {_e.get('speaker')} | "
                f"tick={_e.get('tick')} | {str(_e.get('text', ''))[:60]}"
            )

        self_idx = [
            i for i, e in enumerate(journal)
            if e.get("channel") == "self" and _TEXT in str(e.get("text", ""))
        ]
        assert self_idx, "self-запись игрока потеряна: перенос [J-ORDER FIX] сломал запись"
        _s = self_idx[-1]

        _direct = [i for i, e in enumerate(journal) if e.get("channel") == "direct"]
        _narr = [i for i, e in enumerate(journal) if e.get("channel", "narrative") == "narrative"]
        if _direct:
            assert _s < _direct[0], (
                f"[J-ORDER] self({_s}) стоит ПОЗЖЕ direct({_direct[0]}): "
                "ответ NPC снова опережает вопрос игрока"
            )
        if _narr:
            assert _s < _narr[0], (
                f"[J-ORDER] self({_s}) стоит ПОЗЖЕ narrative({_narr[0]}): "
                "проза Рассказчика опережает слова игрока"
            )
    finally:
        if hasattr(h, "dispose"):
            h.dispose()