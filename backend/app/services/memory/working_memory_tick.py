"""
Working Memory — запись реплик NPC и decay в конце тика.

Вынесен из game_loop/__init__.py. P0.2 и P0.3 из R1 CONNECT.
Закон 5.1: все события идут через EventBus.
Закон 4.1.2: только MemoryManager пишет в память.

path: backend/app/services/memory/working_memory_tick.py
Назначение: Запись реплик NPC в Working Memory, STM и decay. Вынесено из game_loop.
Зависимости: event_bus, EventDTO, EventType, memory_manager (через параметр)
Основные сущности: write_npc_reactions_to_memory(), run_decay_and_resonance()
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any, Dict, List, Optional

from app.domain.communication import exposure_radius  # Р-В (SpeechExposure): SSOT-радиус речи
from app.domain.events import EventDTO
from app.models.temporal import TemporalContext
from app.services.events.event_bus import get_event_bus
from app.services.events.event_types import EventType
from app.services.verbalization.speaker_binding import is_silence_text

if TYPE_CHECKING:
    from app.services.memory.memory_manager import MemoryManager

logger = logging.getLogger(__name__)


def write_npc_reactions_to_memory(
    memory_manager: MemoryManager,
    npc_reactions: List[str],
    all_npcs_raw: Dict[str, Any] | list,
    campaign_id: str,
) -> None:
    """P0.2: ответы NPC → Working Memory + STM.

    Строит обратную маппинг имя → npc_id, затем для каждой реплики NPC:
    - публикует NPC_SPOKE в EventBus (persistence_level=working)
    - записывает в STM через memory_manager.add_dialogue_turn
    """
    # Обратная маппинг имя → npc_id для STM-записи
    name_to_id: Dict[str, str] = {}
    id_to_name: Dict[str, str] = {}
    if isinstance(all_npcs_raw, dict):
        for nid, ndata in all_npcs_raw.items():
            nname = ndata.get("name", "") if isinstance(ndata, dict) else ""
            if nname:
                name_to_id[nname.lower()] = nid
                id_to_name[nid] = nname
    elif isinstance(all_npcs_raw, list):
        for ndata in all_npcs_raw:
            if not isinstance(ndata, dict):
                continue
            nid = ndata.get("npc_id", "")
            nname = ndata.get("name", "")
            if nid and nname:
                name_to_id[nname.lower()] = nid
                id_to_name[nid] = nname

    for reaction in npc_reactions:
        if not isinstance(reaction, str):
            # S313: runtime-гвард (cast лжёт на мусоре)
            continue
        if not reaction or ":" not in reaction:
            continue

        npc_name_raw = reaction.split(":")[0].strip()
        npc_text = reaction.split(":", 1)[1].strip()[:120]
        # FT-3 FIX (S248, вердикт закрыт): пустой хвост ("Имя:" / "Имя:   ") —
        # артефакт парсинга DM-нарратива, не речь. Без гварда пустышка шла в
        # ОБА стока: NPC_SPOKE с content="" (6 хендлеров) и пустой ход в
        # STM-сессию (npc, player) — partner_id по умолчанию, источник
        # симптома «npc → player: ''» (§5d/FT-3). Пропуск, не запись.
        if not npc_text:
            continue
        # C2 (канон молчания BN-SILENCE): «…» — отсутствие реплики, не её
        # содержание. NPC_SPOKE «NPC сказал многоточие» — мусор в памяти
        # (факт live: summary='…' у blacksmith_orm t=18, tavern_keeper
        # t=48). Реакция-молчание остаётся в списке для отображения —
        # событие речи не публикуется и в STM не пишется.
        if is_silence_text(npc_text):
            logger.info(f"[SILENCE] реакция-молчание без публикации речи: {npc_name_raw!r}")
            continue
        matched_id = name_to_id.get(npc_name_raw.lower())

        # EventBus: NPC_SPOKE — Working Memory (Закон 5.1)
        try:
            get_event_bus().publish(
                # Р-В (SpeechExposure): радиус — SSOT-вывод из semantic;
                # 999-дефолт и хардкод запрещены (ADR-148). Импорт — шапка модуля.
                EventDTO.create(
                    event_type=EventType.NPC_SPOKE,
                    # F2 (S292): source — канонический npc_id. Все потребители
                    # NPC_SPOKE — id-мир (player_distances, npc_positions,
                    # M17-recognition, RelationshipStore): display-имя в source
                    # роняло дистанцию в 999.0 (ключи позиций — id) → RCE-реплики
                    # не доходили в журнал игрока, а M17 confirmed ложил
                    # display-имя ключом. Резолв имени — обязанность подписчика
                    # (INV-NPC-NAME журнал-путь). Fallback на имя — fail-open
                    # (нет соответствия в реестре — parity с прежним).
                    source=matched_id or npc_name_raw,
                    payload={
                        # Контракт NPC_SPOKE-потребителей (npc_dialogue_subscriber,
                        # dialogue_memory_subscriber): text — реплика, target_id —
                        # адресат. Было: "content" (никем не читается) + нет
                        # target_id → guard подписчика listener=None → return:
                        # RCE-реплики не доходили в журнал/память/убеждения
                        # (BUG-JOURNAL-CHANNEL, S290-археология).
                        "npc_id": matched_id or "",
                        "text": npc_text,
                        # DM-проза отвечает игроку → адресат извлечённых реплик
                        # — игрок (RCE извлекает реакции на player-action).
                        "target_id": "player",
                        "action_type": "dialogue_key",
                        # ⑤ (S292): RCE извлекает реплику из DM-прозы — эмоция
                        # в структуре отсутствует, парсинг текста запрещён (§13).
                        # Явный provenance NEUTRAL: потребители знают, что тон
                        # не измерен, а дефолтен (подписчик клампит дельты
                        # таблицей _compute_rel_delta; NEUTRAL = микро-привыкание).
                        "tone": "NEUTRAL",
                        "tone_provenance": "rce_default_unmeasured",
                        # FIX-K20-1 (ОДНО РЕШЕТО): реплика извлечена RCE
                        # из прозы Рассказчика — это ПЕРЕСКАЗ, не
                        # провалидированная речь NPC (мимо executor,
                        # sieve, капканов и capture). Проза уже в
                        # журнале каналом narrative — вторая запись
                        # прямым = дубль (бой 16:1x). Бирка для
                        # subscriber-гейта.
                        "text_source": "rce_extracted",
                    },
                    visibility="public",
                    radius=exposure_radius("normal"),  # Р-В: 999-дефолт запрещён (ADR-148)
                    persistence_level="working",
                )
            )
        except Exception as bus_err:
            logger.debug(f"[EVENT_BUS] npc_speech publish skipped: {bus_err}")

        # STM: записываем реплику NPC в его сессию (Закон 4.1.2)
        # Используем имя NPC как speaker — DM должен видеть "Купец Горан", не "merchant_goran"
        if matched_id:
            _speaker_name = id_to_name.get(matched_id, matched_id)
            logger.debug(f"[STM_WRITE] npc={matched_id} speaker={_speaker_name} text={npc_text[:60]}")
            memory_manager.add_dialogue_turn(
                campaign_id=campaign_id,
                npc_id=matched_id,
                speaker=_speaker_name,
                text=npc_text,
            )


def run_decay_and_resonance(
    memory_manager: MemoryManager,
    campaign_id: str,
    temporal: TemporalContext,
    active_npc_ids: Optional[List[str]],
) -> None:
    """P0.3: decay + resonance для активных NPC.

    roadmap: Ф8 (реформа памяти §9, ТЗ P1.6) - в production НЕ вызывается
    (фаза 3 делает то же через run_decay_if_needed + detect_resonance);
    не подключать одиночным PR, решение - подключить к тику или удалить - в Ф8.

    Decay запускается когда temporal.should_run_memory_decay == True.
    Decay → identity_weights → NPCIdentityL1 cache (РАЗРЫВ #2 закрыт).
    Resonance → identity_weights для каждого активного NPC.
    """
    if not temporal.should_run_memory_decay:
        return

    identity_weights = memory_manager.run_decay_if_needed(
        campaign_id,
        temporal.current_tick,
    )
    if identity_weights:
        for npc_id in active_npc_ids or []:
            resonance = memory_manager.detect_resonance(campaign_id, npc_id, actor_id="player")
            if not resonance:
                continue
            memory_manager.commit_identity_deltas(campaign_id, npc_id, resonance, provenance="resonance")
