from __future__ import annotations

# backend/app/services/game_loop_builder.py
"""
Чистая функция сборки GameLoop.
НЕ создаёт синглтон — вызывается из main.py при startup.
"""

import logging
from pathlib import Path
from typing import Any, cast

from app.agents.dm_agent import DmAgent
from app.agents.world_sim_agent import WorldSimulationAgent
from app.core.config import settings
from app.services.action.dm_orchestrator import DMOrchestrator
from app.services.character_service import CharacterService
from app.services.game_loop import GameLoop
from app.services.llm import initialize_router
from app.services.memory import LayeredMemory
from app.services.memory.memory_manager import MemoryManager
from app.services.memory.sqlite_store import SqliteMemoryStore
from app.services.player_avatar_service import PlayerAvatarService
from app.services.scene_state_manager import SceneStateManager
from app.services.state.sqlite_persistence_adapter import SqlitePersistenceAdapter

# AdventureLoader удалён (ADR-O-146)
from app.services.system_requirements import SystemRequirements
from app.services.world_scheduler import WorldScheduler

logger = logging.getLogger(__name__)


def build_game_loop(data_dir: Path) -> GameLoop:
    """Собирает GameLoop со всеми зависимостями. Вызывать ТОЛЬКО из startup."""
    # Гарантируем инициализацию LLM-роутера и пула моделей (важно для IPT и sandbox)
    initialize_router()
    saves_dir = Path(settings.saves_dir)
    # Закон 4.2.1: SQLite = runtime truth
    store = SqliteMemoryStore(saves_dir / "enigma_memory.db")
    layered_memory = LayeredMemory(store)
    # ADR-O-146: RelationshipStore пишет в saves/ (runtime world), не data/ (static world)
    memory_manager = MemoryManager(layered_memory, data_dir=str(saves_dir))
    persistence = SqlitePersistenceAdapter(saves_dir / "enigma_runtime.db")

    # ADR-128: Инжекция PersistencePort в LifeEngine для read-back
    # при cache miss. Без этого injuries теряются после TTL/LRU eviction.
    from app.services.npc.life_engine import get_life_engine

    get_life_engine().set_persistence(persistence)

    scene_manager = SceneStateManager(
        data_dir, persistence=persistence, saves_dir=saves_dir, life_engine=get_life_engine()
    )
    char_service = CharacterService(root=str(saves_dir))
    avatar_service = PlayerAvatarService(root=str(saves_dir))

    # NPC cache — замыкание, одно на весь lifecycle
    _cache: dict[str, Any] = {"npcs": None, "runtime_path": None}

    def load_npcs(runtime_path: Any = None) -> list[Any]:
        # Инвалидируем кэш если изменился runtime_path
        if _cache["runtime_path"] != runtime_path:
            _cache["npcs"] = None
            _cache["runtime_path"] = runtime_path

        cached: Any = _cache["npcs"]
        if cached is not None:
            return cast(list[Any], cached)

        from app.services.npc.npc_loader import load_npcs_merged

        loaded = load_npcs_merged(runtime_path)
        _cache["npcs"] = loaded
        return cast('list[Any]', loaded)

    # NPC загружаются из config/npc/ через npc_loader.load_npcs_merged()
    # Runtime персистируется через PersistencePort

    world_scheduler = WorldScheduler(layered_memory, WorldSimulationAgent())

    dm_orchestrator = DMOrchestrator()

    loop = GameLoop(
        saves_dir=saves_dir,
        data_dir=data_dir,
        memory_manager=memory_manager,
        store=store,
        dm_orchestrator=dm_orchestrator,
        scene_manager=scene_manager,
        world_scheduler=world_scheduler,
        character_service=char_service,
        avatar_service=avatar_service,
        dm_agent=DmAgent(),
        load_npcs_func=load_npcs,
        # AdventureLoader удалён (ADR-O-146) — vestigial, нет файлов world_lore/npc/locations
        system_requirements=SystemRequirements(
            min_physical_cores=settings.min_cpu_physical_cores,
            min_ram_gb=settings.min_ram_gb,
        ),
    )

    # R4 (CCH-15 P4): WorldScheduler получает ссылку на game_loop —
    # единственный путь автономного тика через idle_tick → TickOrchestrator.
    # Инъекция после конструирования (разрешает циклическую зависимость).
    world_scheduler.set_game_loop(loop)
    logger.info("[BUILDER] GameLoop создан, WorldScheduler wired")
    return loop
