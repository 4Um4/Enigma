import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "../../..")))

from app.domain.presentation import PerceptionContext
from app.services.perception.narrative_projector import NarrativeProjector


def test_telepathy_barrier():
    """F3 (мембрана облаков = SSOT-exposure): за пределами мембраны слышимости
    облака нет вовсе (parity с журналом, ADR-O-387 ось 3 / ADR-O-311) —
    «*невнятно*»-мусор вместо тишины больше не контракт. Внутри мембраны,
    в зоне плохой слышимости, текст честно затемняется до «*невнятно*»."""

    projector = NarrativeProjector()

    # 1. dist > мембраны (default normal = 6.0): облака нет вовсе
    raw_dialogue = [{"speaker_id": "npc_fearful", "text": "Я так боюсь!", "event_id": "evt_001"}]
    context = PerceptionContext(player_position=(0.0, 0.0), speaker_positions={"npc_fearful": (20.0, 20.0)})
    assert projector.project(raw_dialogue, context) == []

    # 2. Внутри мембраны shout (15.0), зона плохой слышимости (10 < dist <= 15):
    #    облако есть, но текст затемнён до «*невнятно*»
    raw_shout = [
        {"speaker_id": "npc_crier", "text": "Я так боюсь!", "event_id": "evt_002", "exposure": "shout"}
    ]
    ctx_shout = PerceptionContext(player_position=(0.0, 0.0), speaker_positions={"npc_crier": (12.0, 0.0)})
    narratives = projector.project(raw_shout, ctx_shout)
    assert len(narratives) == 1
    n = narratives[0]
    assert n.visible_text == "*невнятно*"
    assert n.auditory_clarity < 0.2
    assert n.perception_certainty <= 0.3
    assert n.event_id == "evt_002"  # Проверяем, что event_id не генерируется внутри


if __name__ == "__main__":
    test_telepathy_barrier()
    print("✅ Telepathy Test PASSED")
