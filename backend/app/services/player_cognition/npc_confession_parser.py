"""
Файл: backend/app/services/player_cognition/npc_confession_parser.py
Назначение: Парсинг LLM-ответов NPC на предмет признаний секретов. Использует PropositionMatcher (семантический матч, не keyword overlap).
Зависимости: app.models.truth_state, app.services.player_cognition.observation_log, app.services.player_cognition.player_belief_model, app.services.player_cognition.legacy_bridge
Основные сущности: NpcConfessionParser
"""

import logging
from typing import Optional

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
