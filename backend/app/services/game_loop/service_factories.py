"""Ленивая инициализация тяжёлых сервисов с кэшированием.

GameLoop создаёт один экземпляр ServiceFactory и делегирует ему
всю логику загрузки/кэширования SocialEngine, ReputationEngine, EconomyTracker.
Оркестратор не знает HOW — только WHEN.

path: backend/app/services/game_loop/service_factories.py
Назначение: Ленивая инициализация тяжёлых сервисов (SocialEngine, ReputationEngine, EconomyTracker) с кэшированием. Вынесено из GameLoop — оркестратор не должен содержать фабричную логику.
Зависимости: app.services.social.social_engine, app.services.social.reputation_engine, app.services.economy.economy_tracker, app.services.npc.npc_loader
Основные сущности: ServiceFactory
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from app.core.constants import GOODS_PRICES

# S-КАУЗ FIX-5 (BUG-5): стартовый запас продавца по роли —
# движковая константа, без привязки к кампании. Посев — в
# get_or_create_economic_profiles; ресток при новой сцене —
# restock_role_starting_stock (FIX-5 п.2).
_ROLE_STARTING_STOCK: Dict[str, Dict[str, float]] = {
    "tavern_keeper": {"ale": 20.0, "food": 10.0},
}

logger = logging.getLogger(__name__)


class ServiceFactory:
    """Кэш + ленивые инициализаторы для сервисов, дорогих в создании."""

    def __init__(
        self,
        *,
        load_npcs_func: Callable[[], List[dict]],
        data_dir: Path,
    ) -> None:
        self._load_npcs = load_npcs_func
        # FIX: Гарантируем Path, иначе оператор / падает с TypeError: unsupported operand type(s) for /: 'str' and 'str'
        self._data_dir = Path(data_dir)

        # Кэши — mutable, заполняются при первом обращении
        self._social_engine: Optional[Any] = None
        self._economic_profiles: Dict[str, Dict[str, Any]] = {}
        self._reputation_engine: Optional[Any] = None

        # EconomyTracker — лёгкий, создаём сразу
        from app.services.economy.economy_tracker import EconomyTracker

        self.economy_tracker: EconomyTracker = EconomyTracker()

    # ── Social Engine ────────────────────────────────────────────────────────

    def get_social_engine(self, campaign_id: str) -> Optional[Any]:
        """Ленивая инициализация SocialEngine из config/npc/social/."""
        if self._social_engine is not None:
            return self._social_engine
        try:
            from app.services.npc.npc_loader import load_social_base
            from app.services.social.social_engine import SocialEngine

            _config = load_social_base()
            if not _config:
                logger.info("[SOCIAL] No relations in config, engine disabled")
                return None

            # name_map для continuity_note (npc_id → имя)
            _all_npcs = self._load_npcs()
            _name_map = {n.get("id", ""): n.get("name", "") for n in _all_npcs if n.get("id")}
            # S129 FIX: Оборачиваем плоский словарь в формат, ожидаемый SocialEngine.from_config
            self._social_engine = SocialEngine.from_config({"relations": _config}, name_map=_name_map)
            logger.info(
                "[SOCIAL] Engine initialized (%d NPCs in graph)",
                len(self._social_engine.get_all_npc_ids()),
            )
            return self._social_engine
        except Exception as e:
            logger.warning(f"[SOCIAL] Init failed: {e}")
            return None

    # ── Reputation Engine ────────────────────────────────────────────────────

    def get_reputation_engine(self) -> Optional[Any]:
        """Ленивая инициализация ReputationEngine из config/world/factions.json."""
        if self._reputation_engine is not None:
            return self._reputation_engine
        try:
            # S128 FIX: Надёжный путь к factions.json через BASE_DIR (корень проекта)
            from app.core.config import BASE_DIR
            from app.services.social.reputation_engine import ReputationEngine

            _config_path = BASE_DIR / "config" / "world" / "factions.json"
            if not _config_path.exists():
                logger.warning(f"[REPUTATION] factions.json not found at {_config_path}, engine disabled")
                return None
            self._reputation_engine = ReputationEngine(config_path=str(_config_path))
            logger.info("[REPUTATION] Engine initialized")
            return self._reputation_engine
        except Exception as e:
            logger.warning(f"[REPUTATION] Init failed: {e}")
            return None

    # ── Economic Profiles ────────────────────────────────────────────────────

    def get_economic_profile(self, npc_id: str) -> Optional[Any]:
        """Возвращает EconomicProfile для NPC из кэша."""
        for campaign_profiles in self._economic_profiles.values():
            if npc_id in campaign_profiles:
                return campaign_profiles[npc_id]
        return None

    def get_or_create_economic_profiles(self, campaign_id: str) -> Dict[str, Any]:
        """Ленивая инициализация экономических профилей для кампании."""
        if campaign_id in self._economic_profiles:
            return self._economic_profiles[campaign_id]

        _profiles: Dict[str, Any] = {}
        _all_npcs = self._load_npcs()

        from app.services.economy.profile_factory import create_profile_from_npc
        from app.services.world.world_ontology import is_physical_object

        for _npc in _all_npcs:
            _nid = _npc.get("id")
            if not _nid:
                continue

            # Товары из carried_objects (физические предметы)
            _goods: Dict[str, float] = {}
            for _item in _npc.get("carried_objects", []):
                if is_physical_object(_item):
                    _goods[_item] = 1

            # Capability Projection (ADR-O-XXX): tradable-проекция SSOT вещей.
            # PHYSICAL ≠ TRADABLE: фильтр по GOODS_PRICES отсекает non-tradable
            # маркеры ("Potables", "keys", "apron") — create_order_from_trade_intent
            # читает только stock_for_sale и ведёт торговлю только GOODS_PRICES-
            # именами. Количество = количество в goods (честная проекция факта;
            # ресток — отдельная будущая механика, не этот шов).
            _tradable = {k: v for k, v in _goods.items() if k in GOODS_PRICES}

            _profiles[_nid] = create_profile_from_npc(
                npc_data=_npc,
                goods=_goods,
            )
            if _tradable:
                _profiles[_nid].stock_for_sale = dict(_tradable)

            # S-КАУЗ FIX-5: посев стартового запаса роли. update() трогает
            # только роль-ключи (ale/food); остальная проекция carried_objects
            # сохраняется. Идемпотентно: повторное построение даёт те же значения.
            _arch = str(_npc.get("_archetype") or _npc.get("archetype") or "")
            if _arch in _ROLE_STARTING_STOCK:
                _profiles[_nid].stock_for_sale.update(_ROLE_STARTING_STOCK[_arch])

        # P3 FIX: Добавляем профиль игрока, чтобы он участвовал в экономике (голод, нужда)
        _profiles["player"] = create_profile_from_npc(
            npc_data={"id": "player", "status_profile": {"wealth": 20}},
            goods={"food": 2},
        )

        self._economic_profiles[campaign_id] = _profiles
        logger.info(f"[ECO] Initialized {len(_profiles)} economic profiles for {campaign_id}")
        return _profiles

    def restock_role_starting_stock(self, campaign_id: str) -> None:
        """S-КАУЗ FIX-5 (п.2): ресток стартового запаса продавца по роли.

        Вызывается из scene_init при создании НОВОЙ сцены: роль-ключи
        (ale/food) перезаписываются до константных значений, остальной
        сток и чужие ключи не трогаются. Идемпотентно.
        """
        _profiles = self.get_or_create_economic_profiles(campaign_id)
        for _npc in self._load_npcs():
            _nid = _npc.get("id")
            if not _nid or _nid not in _profiles:
                continue
            _arch = str(_npc.get("_archetype") or _npc.get("archetype") or "")
            if _arch in _ROLE_STARTING_STOCK:
                _profiles[_nid].stock_for_sale.update(_ROLE_STARTING_STOCK[_arch])

    # ── Base Drives ──────────────────────────────────────────────────────────

    def collect_base_drives(self, campaign_id: str) -> Dict[str, Dict[str, float]]:
        """Извлекает базовые драйвы из всех NPC для EconomyTracker."""
        from app.services.npc.npc_loader import load_profile_from_legacy_json

        _all_npcs = self._load_npcs()
        _drives: Dict[str, Dict[str, float]] = {}

        for _npc in _all_npcs:
            _nid = _npc.get("id")
            if not _nid:
                continue
            try:
                _l0 = load_profile_from_legacy_json(_npc)
                _drives[_nid] = _l0.drives_base
            except Exception:
                _drives[_nid] = {
                    "control": 0.25,
                    "desire": 0.25,
                    "fear": 0.25,
                    "significance": 0.25,
                }

        return _drives

    # ── StateApplicator ──────────────────────────────────────────────────────

    _state_applicator: Optional[Any] = None

    def get_state_applicator(
        self,
        relationship_store: Any = None,
        l1_chronicle: Any = None,  # V8-PSY-1 FIX
    ) -> Any:
        """Ленивая инициализация StateApplicator с ReputationEngine.

        relationship_store: обязательный, из MemoryManager._relationships.
        """
        if self._state_applicator is not None:
            return self._state_applicator

        from app.services.npc.state_applicator import StateApplicator

        _rep_engine = self.get_reputation_engine()
        self._state_applicator = StateApplicator(
            relationship_store=relationship_store,
            reputation_engine=_rep_engine,
            l1_chronicle=l1_chronicle,  # V8-PSY-1 FIX
        )
        logger.info(
            "[STATE_APPLICATOR] Initialized with ReputationEngine=%s",
            _rep_engine is not None,
        )
        return self._state_applicator
