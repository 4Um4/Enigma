"""
DEGOD Phase3B: владелец жизненного цикла кампании.
Отвечает на один вопрос: как кампания создаётся/сбрасывается/загружается/мигрирует.
Все операции — публичные API владельцев состояния (seam-волна 3B.0); порядок reset 1→12 = контракт.
Коммит атомарный (SSM.commit); EPOCH-FINAL не трогается.
Назначение: владелец жизненного цикла кампании — create/reset/load/migrate + campaign-level persistence (DEGOD Phase3B extraction).
Зависимости: app.models.world_state_diff (лениво), app.services.state.world_diff_applicator (лениво), app.services.state.save_format_detector (лениво; inventory), app.services.state.save_migrations (детект-и-мигрировать, COV-D59), app.models.schemas.CampaignLoadResponse
Основные сущности: CampaignLifecycle
"""

import logging
from pathlib import Path
from typing import TYPE_CHECKING, Any, Dict, Optional

from app.models.schemas import CampaignLoadResponse

if TYPE_CHECKING:
    from app.models.world_continuity import WorldContinuityMode
    from app.models.world_state_diff import WorldStateDiff

logger = logging.getLogger(__name__)


class CampaignResetError(RuntimeError):
    """COV-D60 / ADR-O-426 Шаг 3: громкий отказ сброса кампании (fail-loud).

    Раньше reset_campaign глотал отказы шагов (try/except + warning) и всегда
    возвращал {"reset": True} — кампания могла остаться полусброшенной молча
    (тихая подмена состояния — табу ADR-O-426). Теперь: немедленное прерывание
    (мир остаётся консистентно-старым, ребилд поверх полусброса запрещён) +
    машиночитаемый отказ (прецедент В7): campaign_id, step, detail.
    """

    def __init__(self, campaign_id: str, step: str, detail: str) -> None:
        self.campaign_id = campaign_id
        self.step = step
        self.detail = detail
        super().__init__(f"campaign_reset_failed: campaign_id={campaign_id!r} step={step!r} detail={detail!r}")


class CampaignLifecycle:
    def __init__(
        self,
        *,
        scene_manager: Any,
        rel_store: Any,
        memory_manager: Any,
        tick_orch: Any,
        avatar_service: Any,
        mvp_controller: Any,
        get_life_engine: Any,
        load_npcs: Any,
        saves_dir: Path,
    ) -> None:
        self.scene_manager = scene_manager
        self.rel_store = rel_store
        self.memory_manager = memory_manager
        self._tick_orch = tick_orch
        self.avatar_service = avatar_service
        self.mvp_controller = mvp_controller
        self._get_life_engine = get_life_engine
        self._load_npcs = load_npcs
        self._saves_dir = Path(saves_dir)
        # Campaign-owned state (переехало из GameLoop)
        self._campaign_diffs: Dict[str, "WorldStateDiff"] = {}
        self._diffs_path = self._saves_dir / "_world_diffs.json"
        self._campaign_world_index: dict[str, str] = {}

    # ── diff IO (P7-13) ───────────────────────────────────────────────────

    def save_diff_to_disk(self, campaign_id: str, diff: "WorldStateDiff") -> None:
        """Сохраняет WorldStateDiff на диск, чтобы он пережил рестарт бэкенда."""
        import json
        from dataclasses import asdict

        try:
            all_diffs = {}
            if self._diffs_path.exists():
                with open(self._diffs_path, "r", encoding="utf-8") as f:
                    all_diffs = json.load(f)
            all_diffs[campaign_id] = asdict(diff)
            self._diffs_path.parent.mkdir(parents=True, exist_ok=True)
            with open(self._diffs_path, "w", encoding="utf-8") as f:
                json.dump(all_diffs, f, ensure_ascii=False, indent=2)
            logger.info(f"[WORLD_DIFF] Saved diff for '{campaign_id}' to disk.")
        except Exception as e:
            logger.error(f"[WORLD_DIFF] Failed to save diff for '{campaign_id}': {e}")

    def load_diff_from_disk(self, campaign_id: str) -> Optional["WorldStateDiff"]:
        """Загружает WorldStateDiff с диска, если он там есть."""
        import json

        from app.models.world_state_diff import WorldStateDiff

        try:
            if not self._diffs_path.exists():
                return None
            with open(self._diffs_path, "r", encoding="utf-8") as f:
                all_diffs = json.load(f)
            diff_data = all_diffs.get(campaign_id)
            if diff_data:
                return WorldStateDiff(**diff_data)
            return None
        except Exception as e:
            logger.error(f"[WORLD_DIFF] Failed to load diff for '{campaign_id}': {e}")
            return None

    def record_campaign_diff(self, campaign_id: str, diff: "WorldStateDiff") -> None:
        """Публичный seam для routes (ранее: game_loop._campaign_diffs[cid] = diff + _save_diff_to_disk)."""
        self._campaign_diffs[campaign_id] = diff
        self.save_diff_to_disk(campaign_id, diff)

    def get_diff(self, campaign_id: str) -> Optional["WorldStateDiff"]:
        """Diff кампании: RAM → disk fallback."""
        source_diff = self._campaign_diffs.get(campaign_id)
        if not source_diff:
            source_diff = self.load_diff_from_disk(campaign_id)
        return source_diff

    def load_campaign(self, campaign_id: str, world_id: str) -> CampaignLoadResponse:
        # ADR-O-146: AdventureLoader удалён. Файлов world_lore/npc.json/locations.json не существует.
        loaded: dict = {"status": "not_found", "files": {}}
        self._campaign_world_index[campaign_id] = world_id

        # COV-D59 / ADR-O-426 Шаг 2 (вердикты Мастера В1-В8): «детект-и-
        # удалить» заменён на «детект-и-мигрировать». Удаление сейва запрещено:
        # MIGRABLE -> верифицированная конвертация (.pre-migration.bak, В6);
        # UNMIGRABLE -> честный отказ, файл не тронут (В3/В7).
        from app.services.state.save_migrations import (
            STATUS_MIGRATED,
            STATUS_REFUSED,
            migrate_save_file_if_needed,
        )

        _migration = migrate_save_file_if_needed(self._saves_dir / campaign_id / "campaign_state.json")
        if _migration.status == STATUS_REFUSED:
            # В7: машинно различимый отказ; событие campaign_loaded не пишем —
            # загрузки не было (история кампании не лжёт).
            logger.error(f"[SAVE_MIGRATION] Отказ загрузки '{campaign_id}': {_migration.reason}")
            self.memory_manager.persist_campaign_event(
                campaign_id,
                event="campaign_load_refused",
                world_id=world_id,
                data={"reason": _migration.reason},
            )
            return CampaignLoadResponse(
                campaign_id=campaign_id,
                world_id=world_id,
                status=STATUS_REFUSED,
                loaded_files=[],
                load_refusal_reason=_migration.refusal_text,
            )
        if _migration.status == STATUS_MIGRATED:
            loaded = {"status": STATUS_MIGRATED, "files": {}}
        for filename, payload in loaded.get("files", {}).items():
            self.memory_manager.persist_world_canon(
                world_id,
                campaign_id=campaign_id,
                source=filename,
                payload=payload,
            )
        self.memory_manager.persist_campaign_event(
            campaign_id,
            event="campaign_loaded",
            world_id=world_id,
            data={
                "loaded_files": list(loaded.get("files", {})),
                "status": loaded["status"],
            },
        )
        # COV-D61 fix / GC-02 vertical slice (S373): симметрия load_campaign
        # к reset_campaign:441. Без init_campaign mvp_controller.action_compiler
        # оставался с _campaign_id=None → WriteGate.apply в HELP/BLACKMAIL/ACCUSE
        # не вызывался (if self._write_gate and self._campaign_id:) → trust-дельты
        # дропались на полпути к V2-RAM (RE-D2-класс: зелёная архитектура пишет
        # нулевую игровую реальность). Graceful degradation: load_campaign не
        # падает из-за MVP (мёртвый mvp_controller = понижение, не краш ядра).
        if self.mvp_controller:
            try:
                self.mvp_controller.init_campaign(campaign_id)
                logger.info(f"[LOAD_CAMPAIGN] MVP controller initialized for '{campaign_id}'")
            except Exception as e:
                logger.error(f"[LOAD_CAMPAIGN] MVP controller init failed: {e}")
        return CampaignLoadResponse(
            campaign_id=campaign_id,
            world_id=world_id,
            status=loaded["status"],
            loaded_files=list(loaded.get("files", {})),
        )

    def resolve_world_id(self, campaign_id: str) -> str:
        if campaign_id in self._campaign_world_index:
            return self._campaign_world_index[campaign_id]
        history = self.memory_manager.read_campaign_history(campaign_id, limit=100)
        for item in reversed(history):
            if item.get("event") == "campaign_loaded" and item.get("world_id"):
                self._campaign_world_index[campaign_id] = item["world_id"]
                return str(item["world_id"])
        return "manual"

    def reset_campaign(
        self,
        campaign_id: str,
        continuity_mode: Optional["WorldContinuityMode"] = None,
        source_campaign_id: Optional[str] = None,
    ) -> dict:
        """Сбрасывает runtime состояние кампании к чистому static.
        Опционально применяет WorldStateDiff из source_campaign_id (если continuity_mode == CONTINUOUS).

        Полная очистка: SQLite + JSON + все кэши.
        Переинициализация: сцена из editor JSON + NPC со здоровым body_state.
        Источник чистого мира: config/npc/ + map_editor/campaigns/
        Оставляет: characters.json, character_profiles.json (выбор персонажа)

        Returns: {"reset": True, "campaign_id": str, "files_removed": [str]}
        Raises: CampaignResetError — немедленный громкий отказ шага сброса
            (COV-D60 / ADR-O-426 Шаг 3; step-ids: sqlite_persistence, json_files,
            relationships, crystallized_beliefs, player_session, life_engine_npc,
            scene_reinit, current_location_seed, body_topology, atomic_commit,
            memory_manager, temporal_engine, avatar_session, npc_runtime_caches,
            mvp_controller_init).
        """
        from app.models.world_continuity import WorldContinuityMode

        if continuity_mode is None:
            continuity_mode = WorldContinuityMode.ISOLATED

        removed = []
        saves_campaign = self._saves_dir / campaign_id

        # === 1. ОЧИСТКА PERSISTENCE (SQLite: scene + runtime) ===
        # КОРЕНЬ БАГА: раньше не чистили SQLite → LifeEngine читал старый runtime
        try:
            if self.scene_manager.reset_campaign_persistence(campaign_id):
                removed.append("sqlite:scene+runtime")
                logger.info(f"[NEW_GAME] SQLite cleared for '{campaign_id}'")
        except Exception as e:
            logger.warning(f"[NEW_GAME] SQLite cleanup failed: {e}")
            raise CampaignResetError(campaign_id, "sqlite_persistence", str(e)) from e

        # === 1.5. S85-NEW-GAME: Инициализация player_world_x/y из player_spawn ===
        # Без этого metadata пуста до первого turn, Spatial Oracle в idle-тике
        # получает None и не может определить локацию игрока при resume.
        try:
            from app.services.campaign_state_service import get_campaign_state_service

            _cs_init = get_campaign_state_service().get_campaign_state(campaign_id)
            if _cs_init is not None:
                # Используем self.scene_manager напрямую (нет self.game_loop)
                _start_loc = self.scene_manager.find_starting_location(campaign_id)
                if _start_loc:
                    # Читаем player_spawn из editor JSON стартовой локации
                    from pathlib import Path

                    _editor_root = (
                        Path(__file__).resolve().parents[4]
                        / "frontend"
                        / "map_editor"
                        / "campaigns"
                        / campaign_id
                        / "locations"
                    )
                    _start_json = _editor_root / f"{_start_loc}.json"
                    if _start_json.exists():
                        import json as _json

                        _editor_data = _json.loads(_start_json.read_text(encoding="utf-8"))
                        _spawn = _editor_data.get("player_spawn")
                        if _spawn and isinstance(_spawn, dict):
                            _cs_init.metadata["current_location"] = _start_loc
                            _cs_init.metadata["player_world_x"] = float(_spawn.get("x", 0.0))
                            _cs_init.metadata["player_world_y"] = float(_spawn.get("y", 0.0))
                            logger.info(
                                f"[NEW_GAME] player_world initialized: "
                                f"location={_start_loc}, x={_cs_init.metadata['player_world_x']}, y={_cs_init.metadata['player_world_y']}"
                            )
        except Exception as _e_init:
            logger.error(f"[NEW_GAME] player_world init failed: {_e_init}")
            import traceback

            traceback.print_exc()

        # === 2. ОЧИСТКА JSON ФАЙЛОВ в saves/<campaign_id>/ ===
        runtime_files = [
            "npc_runtime.json",
            "campaign_state.json",
            "player_avatar.json",
            "npc_relationships.json",
            "campaign_meta.json",
            # Phase 4.1 (вердикт Мастера 1): reset = новая история.
            # Расследовательская доска — часть персонального расследования
            # конкретного прохождения, не глобального профиля игрока:
            # старые выводы не должны переживать новую игру. Continue
            # (load_campaign) этот список не проходит — доска сохраняется.
            "board_state.json",
        ]
        for fname in runtime_files:
            fpath = saves_campaign / fname
            if fpath.exists():
                try:
                    fpath.unlink()
                except Exception as e:
                    logger.error(f"[NEW_GAME] Atomic commit: Failed to remove {fpath}: {e}")
                    raise CampaignResetError(campaign_id, "json_files", f"unlink failed: {fpath}") from e
                removed.append(fname)
                logger.info(f"[NEW_GAME] Removed: {fpath}")

        # === 3. СБРОС ОТНОШЕНИЙ (RelationshipStore: кэш + диск) ===
        try:
            self.rel_store.reset_campaign(campaign_id)
            removed.append("relationships")
        except Exception as e:
            logger.warning(f"[NEW_GAME] RelationshipStore reset failed: {e}")
            raise CampaignResetError(campaign_id, "relationships", str(e)) from e

        # === 3b. СБРОС УБЕЖДЕНИЙ L2.5 (FIX-RC3 / P3: old memories = 0) ===
        # enigma_memory.db не чистился NEW_GAME: убеждения прошлых сессий
        # переживали рестарт и душили драйвы нового мира.
        try:
            _belief_store = getattr(self._tick_orch, "crystallized_belief_store", None)  # noqa: ENIGMA002
            if _belief_store is not None:
                _belief_store.reset_campaign(campaign_id)
                removed.append("sqlite:crystallized_beliefs")
                logger.info(f"[NEW_GAME] BeliefStore cleared for '{campaign_id}'")
        except Exception as e:
            logger.warning(f"[NEW_GAME] BeliefStore reset failed: {e}")
            raise CampaignResetError(campaign_id, "crystallized_beliefs", str(e)) from e

        # === 3c. СБРОС ЭПИСТЕМИКИ L1 (DEF-GHOST FIX-K4) ===
        # EpistemicStore (RAM, tick_orch) загружается при старте бэкенда ДО
        # new_game и переживал сброс: диск чистился, а RAM-стор каждым тиком
        # персистил призрак обратно в базу (кейс: клейм {player, attacked,
        # maid_lusya} conf=1.0 — НПС несли ложную записку с тика 1 чистого
        # мира). Чистим стор синхронно с диском; диск перезапишется чистыми
        # коммитами первого же тика.
        try:
            _epi_store = getattr(self._tick_orch, "_epistemic_store", None)  # noqa: ENIGMA002
            if _epi_store is not None and hasattr(_epi_store, "clear"):
                _epi_n = _epi_store.clear()
                removed.append(f"epistemic_records({_epi_n})")
                logger.info(f"[NEW_GAME] EpistemicStore cleared for {campaign_id!r} ({_epi_n} records)")
        except Exception as e:
            logger.warning(f"[NEW_GAME] EpistemicStore reset failed: {e}")
            raise CampaignResetError(campaign_id, "epistemic_store", str(e)) from e

        # === 4. СБРОС СЕССИИ ===
        try:
            from app.services.player_session_service import player_session_service

            player_session_service.deactivate_player(campaign_id)
            player_session_service._delete_session_from_disk(campaign_id)
        except Exception as e:
            logger.warning(f"[NEW_GAME] Session reset failed: {e}")
            raise CampaignResetError(campaign_id, "player_session", str(e)) from e

        # === 5. СБРОС + ПЕРЕИНИЦИАЛИЗАЦИЯ NPC (healthy body_state) ===
        # КОРЕНЬ БАГА: раньше только чистили кэш → NPC грузились без body_state
        # → Normalization Gate инжектил BODY_STATE_DISABLED (shock=1.0, pain=100)
        _npcs_for_commit: list[Any] = []
        try:
            engine = self._get_life_engine()
            _npcs_for_commit = engine.reset_campaign(campaign_id) or []
        except Exception as e:
            logger.warning(f"[NEW_GAME] LifeEngine NPC reset failed: {e}")
            raise CampaignResetError(campaign_id, "life_engine_npc", str(e)) from e

        # === 5.1 WORLD CONTINUITY (P7-13) ===
        # Если режим CONTINUOUS, применяем WorldStateDiff из source-кампании к чистым NPC до коммита
        if continuity_mode == WorldContinuityMode.CONTINUOUS and source_campaign_id and _npcs_for_commit:
            source_diff = self._campaign_diffs.get(source_campaign_id)
            if not source_diff:
                source_diff = self.load_diff_from_disk(source_campaign_id)
            if source_diff:
                from app.services.state.world_diff_applicator import WorldStateApplicator

                _applicator = WorldStateApplicator(mode=continuity_mode)
                # Превращаем list[dict] в dict[npc_id, dict] для мутации
                _npc_cache = {n.get("npc_id"): n for n in _npcs_for_commit if n.get("npc_id")}
                _applicator.apply(diff=source_diff, npc_cache=_npc_cache)
                _npcs_for_commit = list(_npc_cache.values())
                logger.info(f"[NEW_GAME] Applied WorldStateDiff from '{source_campaign_id}' to {campaign_id}")

        # === 6. ПЕРЕИНИЦИАЛИЗАЦИЯ СЦЕНЫ из editor JSON ===
        # КОРЕНЬ БАГА: раньше сцена не пересоздавалась → get_scene_state() = None
        _scene_for_commit = None
        try:
            _scene_for_commit = self.scene_manager.reinit_campaign(campaign_id)
            # FIX-WALLS-2: seed авторитета локации игрока при new_game.
            # Без current_location в metadata idle-путь угадывает активную
            # локацию («первую попавшуюся», sqlite:206) → ротация сцен →
            # фронтенд получает снапшот чужой локации («NPC сквозь стену»).
            # Стартовая локация = где заспавнен игрок (reinit возвращает её).
            try:
                if isinstance(_scene_for_commit, dict) and _scene_for_commit.get("location_id"):
                    from app.services.campaign_state_service import get_campaign_state_service

                    _cs = get_campaign_state_service().get_campaign_state(campaign_id)
                    if _cs:
                        _cs.metadata["current_location"] = _scene_for_commit["location_id"]
                        # S-КАУЗ FIX-1: время старта кампании — из факта сцены
                        # (создана через reinit с editor-временем, см. P2).
                        _env_tod = (_scene_for_commit.get("environment") or {}).get("time_of_day")
                        if _env_tod:
                            _cs.metadata["time_of_day"] = str(_env_tod)
                        logger.info(f"[NEW_GAME] current_location seeded: {_scene_for_commit['location_id']}")
            except Exception as _seed_err:
                logger.warning(f"[NEW_GAME] current_location seed failed: {_seed_err}")
                raise CampaignResetError(campaign_id, "current_location_seed", str(_seed_err)) from _seed_err
        except CampaignResetError:
            # COV-D60 (П1-18): уже классифицированный отказ (current_location_seed)
            # проходит наверх как есть: переупаковка в scene_reinit заставляла бы
            # step-поле машиночитаемого отказа лгать (ADR-O-426, В7).
            raise
        except Exception as e:
            logger.warning(f"[NEW_GAME] Scene reinit failed: {e}")
            raise CampaignResetError(campaign_id, "scene_reinit", str(e)) from e

        # === 6.5 F3 (S292): топология тела рождается вместе со сценой ===
        # Было: player_body_topology=None из scene_factory → idle-тики до
        # первого действия несли None → «Топология недоступна» (БАГ-1 ТЗ
        # проекционного слоя: инициализация была привязана к первому
        # действию в turn_pipeline). Теперь: один init-писатель в точке
        # рождения мира, поле входит в атомарный коммит секции 7.
        # Дефолтный strength (10) — паритет с SSM-писателем (INVENTORY);
        # STR-aware уточнение ёмкости — при выборе персонажа (tech-debt,
        # repair-ветка turn_pipeline покрывает legacy-сейвы).
        try:
            if isinstance(_scene_for_commit, dict) and not _scene_for_commit.get("player_body_topology"):
                from app.services.body.body_topology_service import BodyTopologyService

                _scene_for_commit["player_body_topology"] = BodyTopologyService.serialize(
                    BodyTopologyService.create_topology("player")
                )
                logger.info("[NEW_GAME] player_body_topology initialized at scene birth (F3)")
        except Exception as _topo_err:
            logger.warning(f"[NEW_GAME] topology init failed: {_topo_err}")
            raise CampaignResetError(campaign_id, "body_topology", str(_topo_err)) from _topo_err

        # === 7. АТОМАРНЫЙ КОММИТ (scene + npcs) ===
        # BUG-AUDIT-13: Сохраняем сцену и NPC в одной транзакции, чтобы избежать рассинхрона.
        if _scene_for_commit and _npcs_for_commit:
            try:
                self.scene_manager.commit(
                    campaign_id=campaign_id,
                    scene_state=_scene_for_commit,
                    npc_dicts=_npcs_for_commit,
                    events=[],
                    significant_events=[],
                )
                logger.info(f"[NEW_GAME] Atomic commit OK for {campaign_id}")
            except Exception as e:
                logger.error(f"[NEW_GAME] Atomic commit FAILED for {campaign_id}: {e}")
                raise CampaignResetError(campaign_id, "atomic_commit", str(e)) from e

        # === 7. СБРОС LRU-КЭША загрузчика ===
        if hasattr(self._load_npcs, "cache_clear"):
            self._load_npcs.cache_clear()

        # === 9. СБРОС MemoryManager (narrative_cache + dialogue sessions) ===
        # COV-D60: явная инициализация — фикс латентного NameError в секции 12
        # (раньше отказ здесь глотался, имя оставалось несвязанным).
        _mem_reset: Optional[dict] = None
        try:
            _mem_reset = self.memory_manager.reset_campaign_state(campaign_id)
        except Exception as e:
            logger.warning(f"[NEW_GAME] MemoryManager reset failed: {e}")
            raise CampaignResetError(campaign_id, "memory_manager", str(e)) from e

        # === 10. СБРОС TemporalEngine (tick=0 + удаление world_tick.json) ===
        try:
            engine_temporal = self._get_life_engine()._temporal
            engine_temporal.reset_campaign(campaign_id)
            removed.append("world_tick.json")
        except Exception as e:
            logger.warning(f"[NEW_GAME] TemporalEngine reset failed: {e}")
            raise CampaignResetError(campaign_id, "temporal_engine", str(e)) from e

        # === 11. СБРОС СЕССИИ АВАТАРА (player body_state из предыдущей игры) ===
        try:
            # DEGOD Phase3B.0-Seam5: сброс у владельца (устранён DOUBLE TRUTH пути —
            # старый код удалял player_avatar.json по чужому пути, настоящий переживал new_game)
            if self.avatar_service.reset_campaign(campaign_id):
                removed.append("player_avatar.json")
        except Exception as e:
            logger.warning(f"[NEW_GAME] Avatar session reset failed: {e}")
            raise CampaignResetError(campaign_id, "avatar_session", str(e)) from e

        # === 12. СБРОС ПАМЯТИ NPC (narrative_cache + campaign history) ===
        try:
            # Очистить все dialogue sessions (STM)
            _cleared_npcs = self._get_life_engine().clear_runtime_caches(campaign_id)
        except Exception as e:
            logger.warning(f"[NEW_GAME] Memory reset failed: {e}")
            raise CampaignResetError(campaign_id, "npc_runtime_caches", str(e)) from e

        # === 12. ОЧИСТКА SQLITE ПАМЯТИ (старые воспоминания) ===
        # COV-D60: гвард биндинга — раньше при несвязанном _mem_reset этот
        # блок давал NameError ВНЕ try (криптический крах после полного свипа).
        if _mem_reset is not None:
            removed.append(f"sqlite:memories({_mem_reset['sqlite_rows']})")
            logger.info(f"[NEW_GAME] SQLite memories cleared: {_mem_reset['sqlite_rows']} rows")

        # === 12b. ЗАЧИСТКА SESSION-MEMORY JSONL (DEF-NEWGAME FIX-K6) ===
        # Закон Мастера: новая игра = чистое прошлое. Jsonl-файлы памяти
        # (session_memory_{cid}.jsonl + legacy playthrough_{cid}.jsonl в
        # data/ хранилища) переживали new_game: апрельские записи
        # (player_attacks, «ударить Люсю») плыли в контекст нового мира
        # через LayeredMemory.build_context (read_session_memory).
        # Чистим у владельца (store.root) + инвалидируем read-cache.
        try:
            # FIX-K6b: SqliteMemoryStore не имеет .root — data-каталог ищем
            # по живым якорям: store.root (если есть), <saves>/../backend/data
            # (backend/data лежит рядом с saves) и CWD-относительный data/
            # (прецедент JsonMemoryStore(root="data")). Дубликаты путей
            # отсекаются, музейные апрельские файлы выносятся при new_game.
            _sm_dirs = []
            _lm_store = getattr(getattr(self.memory_manager, "_layered", None), "store", None)
            _mem_root = getattr(_lm_store, "root", None)
            if _mem_root is not None:
                _sm_dirs.append(Path(_mem_root))
            _sm_dirs.append(self._saves_dir.parent / "backend" / "data")
            _sm_dirs.append(Path("data"))
            _sm_removed = 0
            _sm_seen = set()
            for _sm_dir in _sm_dirs:
                if _sm_dir is None or str(_sm_dir) in _sm_seen:
                    continue
                _sm_seen.add(str(_sm_dir))
                for _sm_name in (f"session_memory_{campaign_id}.jsonl", f"playthrough_{campaign_id}.jsonl"):
                    _sm_path = _sm_dir / _sm_name
                    if _sm_path.exists():
                        _sm_size = _sm_path.stat().st_size
                        _sm_path.unlink()
                        _sm_removed += 1
                        removed.append(_sm_name)
                        logger.info(f"[NEW_GAME] Removed legacy memory file: {_sm_path} ({_sm_size} bytes)")
            _sm_cache = getattr(_lm_store, "_recent_cache", None)
            if isinstance(_sm_cache, dict):
                _sm_cache.clear()
            logger.info(f"[NEW_GAME] session_memory cleanup done: {_sm_removed} files (dirs={sorted(_sm_seen)})")
        except Exception as e:
            logger.warning(f"[NEW_GAME] session_memory cleanup failed: {e}")
            raise CampaignResetError(campaign_id, "session_memory_jsonl", str(e)) from e

        # P-MVP-1: Инициализация эпистемического фасада для новой кампании
        if self.mvp_controller:
            try:
                self.mvp_controller.init_campaign(campaign_id)
                logger.info(f"[NEW_GAME] MVP controller initialized for '{campaign_id}'")
            except Exception as e:
                logger.error(f"[NEW_GAME] MVP controller init failed: {e}")
                raise CampaignResetError(campaign_id, "mvp_controller_init", str(e)) from e

        logger.info(f"[NEW_GAME] Campaign '{campaign_id}' fully reset. Removed: {removed}")
        # FIX-K23-beta (DIAG141h): karmany impulssov proshloy bitvy ne dolzhny
        # podtekat v novuyu kampaniyu (new_game bez perapuska backend).
        try:
            from app.services.npc.dialogue_impulse import get_dialogue_impulse_registry

            get_dialogue_impulse_registry().clear_campaign(campaign_id)
        except Exception as _k23_clear_err:
            logger.warning("[K23-IMPULSE] clear_campaign failed for %s: %s", campaign_id, _k23_clear_err)
        return {"reset": True, "campaign_id": campaign_id, "files_removed": removed}
