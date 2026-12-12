"""
Файл: backend/app/services/player_cognition/npc_confession_parser.py
Назначение: Парсинг LLM-ответов NPC на предмет признаний секретов. Использует PropositionMatcher (семантический матч, не keyword overlap).
Зависимости: app.models.truth_state, app.services.player_cognition.observation_log, app.services.player_cognition.player_belief_model, app.services.player_cognition.legacy_bridge
Основные сущности: NpcConfessionParser
"""

import logging
from typing import Optional

from app.models.observation import EvidencePolarity, ObservationSourceType
from app.models.truth_state import TruthState
from app.services.player_cognition.legacy_bridge import PropositionMatcher
from app.services.player_cognition.observation_log import ObservationLog
from app.services.player_cognition.player_belief_model import PlayerBeliefModel

logger = logging.getLogger(__name__)


class NpcConfessionParser:
    """Парсит LLM-ответ NPC на предмет признаний секретов."""

    def __init__(
        self,
        truth_state: Optional[TruthState],
        observation_log: ObservationLog,
        belief_model: PlayerBeliefModel,
    ) -> None:
        self._truth = truth_state
        self._log = observation_log
        self._beliefs = belief_model
        self._matcher = PropositionMatcher(truth_state)

    def _record_confession(self, npc_id: str, secret_id: str, reply_text: str, tick: int, target_id: str) -> None:
        if not self._truth:
            return

        obs = self._log.add(
            tick=tick,
            observation_type="npc_confession",
            content=reply_text,
            source_id=npc_id,
            source_type=ObservationSourceType.NPC,
        )
        ev = self._log.add_evidence(
            observation_id=obs.observation_id,
            secret_id=secret_id,
            evidence_strength=1.0,
            polarity=EvidencePolarity.SUPPORTS,
        )
        self._beliefs.update_from_evidence(obs, ev)
        # P6/E1 (S255): mark_discovered удалён — монополия Bridge (Р1/T5).
        logger.info(f"[NPC_CONFESSION] npc={npc_id} secret={secret_id} recorded")
