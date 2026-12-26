# path: /project/backend/tests/micro/test_43_stage5_memory_claim_bridge.py
# Назначение: приёмка 4.3/ЭТАП-5 — мост память<->утверждения. ТЗ: память о
#   разговоре НЕ свидетельство; EventMemory несёт ССЫЛКУ на линию claim_id
#   из payload (В2: перенос метаданных), без выдумывания; выживание ссылки
#   после загрузки = A14. Fallback-синтетика dialogue_line наследует линию.
import inspect
import tempfile
from types import SimpleNamespace
from unittest.mock import MagicMock

from app.core.constants import TICKS_PER_DAY
from app.domain.events import EventDTO
from app.services.memory.memory_manager import MemoryManager
from app.services.memory.sqlite_store import SqliteMemoryStore

_NS = SimpleNamespace(narrative_cache=(), stress=0.0)


def _mm():
    sig = inspect.signature(MemoryManager.__init__)
    return MemoryManager(**{n: MagicMock() for n in sig.parameters if n != "self"})


def _apply(mm, etype, payload):
    ev = EventDTO.create(event_type=etype, source="npc_a", payload=payload)
    mm.apply(ev, _NS, campaign_id="camp")
    return mm._layered.store.save_event_memory.call_args.kwargs["mem_data"]


def test_apply_links_claim_line_from_payload() -> None:
    mm = _mm()
    mem = _apply(
        mm, "npc_spoke",
        {"npc_id": "npc_b", "text": "меч у вора", "claim_id": "claim-1", "event_tick": 2 * TICKS_PER_DAY + 5},
    )
    assert mem.related_claim_ids == ("claim-1",)
    assert mem.provenance == "direct_dialogue"
    assert mem.day == 2 and mem.tick == 2 * TICKS_PER_DAY + 5


def test_apply_without_claim_links_nothing() -> None:
    mm = _mm()
    mem = _apply(mm, "npc_moved", {"npc_id": "npc_b", "event_tick": 10})
    assert mem.related_claim_ids == ()  # выдумывать линию запрещено (ТЗ 4.3)


def test_link_survives_load_roundtrip_a14() -> None:
    mm = _mm()
    mem = _apply(mm, "npc_spoke", {"npc_id": "npc_b", "text": "меч", "claim_id": "claim-9", "event_tick": 5})
    store = SqliteMemoryStore(tempfile.mktemp(suffix=".sqlite"))
    store.save_event_memory("mx", "camp", mem)
    mm._layered.store = store
    restored = mm.load_narrative_from_sqlite("camp", "npc_b")
    assert restored is not None and len(restored) == 1
    r = restored[0]
    assert r.related_claim_ids == ("claim-9",)  # A14: ссылка выжила
    assert r.provenance == "direct_dialogue" and r.tick == 5


def test_fallback_synthetic_carries_claim_id() -> None:
    from app.services.events.npc_dialogue_subscriber import NpcDialogueSubscriber

    sig = inspect.signature(NpcDialogueSubscriber.__init__)
    sub = NpcDialogueSubscriber(**{n: MagicMock() for n in sig.parameters if n != "self"})
    sub.memory = MagicMock()
    sub.memory.add_dialogue_turn.side_effect = RuntimeError("DL-06-test")
    sub._process_canonical(
        "npc_a", "npc_b", "меч у вора", "NEUTRAL", "тема", 5,
        event_id="", event_tick=7, claim_id="claim-1",
    )
    ev = sub.memory.add_pending_dialogue_memory.call_args[0][0]
    assert ev.payload["claim_id"] == "claim-1"  # линия доезжает до отложенной записи
    assert ev.payload["event_tick"] == 7
    assert ev.payload["npc_id"] == "npc_b"

# 4.3/ЭТАП-5 live-fix: реестр-мост — клейм минтится ПОСЛЕ публикации события,
# payload памяти приходит без claim_id. Связь по (event.id, content).
def _bridge():
    from app.services.memory import claim_bridge

    claim_bridge.clear()
    return claim_bridge


def test_bridge_links_minted_claim_for_player_speech() -> None:
    br = _bridge()
    mm = _mm()
    content = "мой меч называется Заря Юга"
    ev = EventDTO.create(
        event_type="PLAYER_SPOKE",
        source="Игрок",
        payload={"npc_id": "npc_b", "content": content, "event_tick": 5},
    )
    br.record(str(ev.id), content, f"player-claim-{ev.id}")  # минт в подписчике
    mm.apply(ev, _NS, campaign_id="camp")
    mem = mm._layered.store.save_event_memory.call_args.kwargs["mem_data"]
    assert mem.related_claim_ids == (f"player-claim-{ev.id}",)
    assert mem.provenance == "direct_dialogue"


def test_bridge_without_mint_links_nothing() -> None:
    _bridge()
    mm = _mm()
    ev = EventDTO.create(
        event_type="PLAYER_SPOKE",
        source="Игрок",
        payload={"npc_id": "npc_b", "content": "не минтилось", "event_tick": 6},
    )
    mm.apply(ev, _NS, campaign_id="camp")
    mem = mm._layered.store.save_event_memory.call_args.kwargs["mem_data"]
    assert mem.related_claim_ids == ()  # нет минта — нет линии (выдумывать запрещено)

# 4.3/ЭТАП-5 live-fix: порядок диспатча — минт клейма раньше памяти.
def test_bridge_mint_dispatched_before_memory_writer() -> None:
    from app.services.events.event_bus import EventBus
    from app.services.events.event_types import EventType

    bus = EventBus()
    order: list[str] = []

    def _memory_writer(event: object) -> None:
        order.append("memory")

    def _mint(event: object) -> None:
        order.append("mint")

    bus.subscribe(EventType.PLAYER_SPOKE, _memory_writer)
    bus.subscribe(EventType.PLAYER_SPOKE, _mint)
    bus.prioritize(EventType.PLAYER_SPOKE, _mint)
    ev = EventDTO.create(event_type="PLAYER_SPOKE", source="Игрок", payload={"content": "тест порядка"})
    bus.publish(ev)
    assert order == ["mint", "memory"]

# 4.3/ЭТАП-5 live-fix ч.4: речевой вектор (DIALOGUE) без пропозиции —
# клейм обязан минтиться: DM ставит DIALOGUE для обычной речи (k43fix4
# 7/7 реплик), иначе free-ASSERT не выполняется никогда.
def _subscriber():
    from app.services.events.claim_event_subscriber import ClaimEventSubscriber

    sig = inspect.signature(ClaimEventSubscriber.__init__)
    sub = ClaimEventSubscriber(**{n: MagicMock() for n in sig.parameters if n != "self"})
    sub.on_claim_event = MagicMock()
    return sub


def test_bridge_mints_assert_for_dialogue_vector() -> None:
    _bridge()
    sub = _subscriber()
    content = "мой меч называется Заря Юга"
    ev = EventDTO.create(
        event_type="PLAYER_SPOKE",
        source="player",
        payload={"npc_id": "npc_b", "content": content, "semantic_action": "DIALOGUE", "event_tick": 5},
    )
    sub.on_player_spoke(ev)
    call = sub.on_claim_event.call_args[0][0]
    prop = call.payload["proposition"]
    assert prop["object_id"] == content[:300]  # дословная реплика
    assert call.payload["speech_act"] == "assert"
    assert call.payload["claim_id"] == f"player-claim-{ev.id}"
    # мост отвечает: память по тому же (event.id, content) получает линию
    mm = _mm()
    mm.apply(ev, _NS, campaign_id="camp")
    mem = mm._layered.store.save_event_memory.call_args.kwargs["mem_data"]
    assert mem.related_claim_ids == (f"player-claim-{ev.id}",)
    assert mem.provenance == "direct_dialogue"


def test_bridge_does_not_mint_for_action_vectors() -> None:
    _bridge()
    sub = _subscriber()
    ev = EventDTO.create(
        event_type="PLAYER_SPOKE",
        source="player",
        payload={"npc_id": "npc_b", "content": "иду к двери", "semantic_action": "MOVE", "event_tick": 6},
    )
    sub.on_player_spoke(ev)
    sub.on_claim_event.assert_not_called()  # действие ≠ утверждение
    mm = _mm()
    mm.apply(ev, _NS, campaign_id="camp")
    mem = mm._layered.store.save_event_memory.call_args.kwargs["mem_data"]
    assert mem.related_claim_ids == ()  # выдумывать линию запрещено (ТЗ 4.3)
