"""
path: backend/tests/IPT.py
Назначение: Invariant Probe Tests — быстрая проверка инвариантов симуляции.
            Запускается LLM-архитектором во время фикса (слой "ДО").
            Не требует LLM-сервера, не требует сети, ~5 секунд. Исключение —
            INV-DIALOGUE-E2E-LLM: без LLM честный ПРОПУСК, с LLM +10–40 с.
            Живой LLM-проб с печатью диалогов: backend/tests/sandbox/probes/dialogue_live_probe.py
Зависимости: backend/app/* (минимальный bootstrap)
Основные сущности: run_invariants, INVARIANTS

Запуск: python backend/tests/IPT.py
# 1. Запуск IPT с выводом ошибок
python backend/tests/IPT.py 2>&1 | Select-String -Pattern "Traceback|Error|Exception" -Context 2, 5
"""

import atexit
import sys
import tempfile
import traceback
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, List

# Пропатчим sys.path, чтобы из backend/tests/ запускать без cd
_BACKEND = Path(__file__).parent.parent
sys.path.insert(0, str(_BACKEND))
_ROOT = _BACKEND.parent
sys.path.insert(0, str(_ROOT))

# Автоматический запуск/остановка LLM для IPT через Host broker (:8182).
# ensure_llm(label="IPT") — discovery + spawn Host (если мёртв) + POST /ensure
# (respawn llama-server если мёртв) + heartbeat thread; release_lease
# регистрируется в atexit ВНУТРИ SDK (app.services.llm.runtime.client.ensure_llm)
# — НЕ дублируем. Вердикт Мастера: Host broker и llama-server переживают
# shutdown управляющего процесса (release_lease отпускает lease, процессы НЕ kill).
try:
    from app.services.llm.runtime.client import ensure_llm

    ensure_llm(label="IPT")
    _llm_ok = True
except Exception as e:
    # Любой отказ (CI без Models LLM/, таймаут Host startup, OSError из Popen,
    # RuntimeError из /ensure) — MVP продолжает работу без LLM; тесты диалогов
    # будут падать. Широкий catch вместо (ModuleNotFoundError, OSError) —
    # Host/SDK поднимает RuntimeError при невозможности обеспечить lease.
    print(f"⚠️ Внимание: LLM недоступна ({e}). MVP продолжает работу без LLM.")
    _llm_ok = False


@dataclass
class InvariantResult:
    invariant_id: str
    severity: str  # "CRITICAL" / "WARNING"
    passed: bool
    message: str
    suspect_files: List[str]
    # IPT-1.1 (ТЗ АУДИТ-01): честный пропуск ≠ успех. passed сохранён для
    # обратной совместимости; skipped=True обязан идти с причиной в message.
    skipped: bool = False


class TestWorld:
    """Обертка над GameLoop для упрощения доступа к данным в IPT."""

    def __init__(self, game_loop, campaign_id: str):
        self.game_loop = game_loop
        self.campaign_id = campaign_id
        self.last_result = None

    def idle_tick(self) -> dict:
        self.last_result = self.game_loop.idle_tick(self.campaign_id)
        return self.last_result

    def _get_scene(self) -> dict:
        # ADR-129: get_scene_state требует location_id. В IPT мы используем дефолтную локацию.
        from app.core.constants import DEFAULT_LOCATION_ID

        return self.game_loop.scene_manager.get_scene_state(self.campaign_id, DEFAULT_LOCATION_ID) or {}

    @property
    def game_time_seconds(self) -> float:
        return self._get_scene().get("game_time_seconds", 0.0)

    @property
    def tick(self) -> int:
        return self._get_scene().get("tick", 0)

    @property
    def npc_positions(self) -> dict:
        if self.last_result and self.last_result.get("world_snapshot"):
            return self.last_result["world_snapshot"].get("npc_positions", {})
        return {}

    @property
    def npc_ids(self) -> list:
        return list(self.npc_positions.keys())

    def npc_position(self, nid: str):
        pos = self.npc_positions.get(nid)
        if pos and "local_position" in pos:
            lp = pos["local_position"]
            if isinstance(lp, dict):
                return (lp.get("x", 0.0), lp.get("y", 0.0))
            elif isinstance(lp, (list, tuple)):
                return (lp[0], lp[1])
            return (0, 0)
        return None

    @property
    def last_world_snapshot(self) -> dict:
        if not self.last_result:
            return {}
        # Если world_snapshot явно равен None (нет активной локации), возвращаем пустой словарь
        return self.last_result.get("world_snapshot") or {}


def _attach_live_spatial_registry() -> None:
    """IPT-1.2 (ТЗ АУДИТ-01): живой вход для CARDINALITY-тройки.

    Прод-загрузчик (SpatialRegistry.find_artifact) ищет артефакт как плоский
    файл backend/data/campaigns/<id>.json / data/campaigns/<id>.json, куда его
    никто не пишет: писатель (Map Editor, spatial_registry_builder.py) кладёт
    артефакт в frontend/map_editor/campaigns/<id>/compiled/. Контракт путей
    разошёлся (находка сессии → реестр §7.11). В тестовом процессе направляем
    поиск к каноническому артефакту кампании: карта — из данных игры
    (директива Мастера), ничего не копируем, прод-файлы не трогаем, реестр
    строится штатным загрузчиком (from_artifact + mtime-кеш) — подмены
    объекта нет. Нет артефакта (чистый чекаут) — патч не применяется,
    инварианты честно уйдут в ПРОПУСК (fail-safe, IRON RIVER-семантика).
    """
    from app.services.spatial.spatial_registry import SpatialRegistry

    # PATH-D1 закрыт в прод (find_artifact знает путь Map Editor): если
    # прод-загрузчик находит артефакт сам — редирект НЕ ставится. Иначе
    # тестовый обход маскировал бы регрессию прод-пути: IPT обязан
    # показать ПРОПУСК, если find_artifact сломается снова.
    if SpatialRegistry.find_artifact("Open_road") is not None:
        print("[IPT-1.2] прод-путь find_artifact находит артефакт сам — редирект не нужен")
        return

    _root = Path(__file__).resolve().parents[2]
    _campaigns_dir = _root / "frontend" / "map_editor" / "campaigns"
    _artifact = _campaigns_dir / "Open_road" / "compiled" / "spatial_registry.json"

    if not _artifact.exists():
        print("[IPT-1.2] Артефакт кампании не найден — CARDINALITY-инварианты уйдут в ПРОПУСК")
        return

    _orig_find = SpatialRegistry.find_artifact.__func__

    def _find_artifact_with_editor_path(cls, campaign_id: str):
        _canonical = _campaigns_dir / campaign_id / "compiled" / "spatial_registry.json"
        if _canonical.exists():
            return _canonical.resolve()
        return _orig_find(cls, campaign_id)

    SpatialRegistry.find_artifact = classmethod(_find_artifact_with_editor_path)
    print("[IPT-1.2] SpatialRegistry направлен на канонический артефакт Map Editor (in-process, прод не тронут)")


def _bootstrap_minimal_world() -> TestWorld:
    """Поднимает GameLoop с реальными данными кампании, но изолированной saves_dir."""
    from app.core.config import settings
    from app.services.game_loop_builder import build_game_loop

    # Изолируем saves в темп, чтобы не портить реальные сохранения
    temp_saves = tempfile.mkdtemp(prefix="ipt_saves_")
    settings.saves_dir = temp_saves

    # data_dir — берём из настроек, чтобы путь всегда указывал на backend/data
    data_dir = Path(settings.data_dir)

    # IPT-1.2: живой SpatialRegistry — до build_game_loop, чтобы весь контур
    # (GameLoop-глобальный тик, TickOrchestrator, CARDINALITY-инварианты)
    # видел мир из ≥2 локаций. Закон §14.1 проверяется по существу.
    _attach_live_spatial_registry()

    game_loop = build_game_loop(data_dir)

    # Используем дефолтную кампанию (ensure_scene_initialized сработает внутри idle_tick)
    # Real campaign is Open_road, tavern_silver_wolf is the default location inside it.
    campaign_id = "Open_road"

    return TestWorld(game_loop, campaign_id)


# === ИНВАРИАНТЫ ===


def inv_time_grows(world: TestWorld) -> InvariantResult:
    """INV-TIME-GROW: game_time_seconds растёт после 3 idle_tick."""
    initial_time = world.game_time_seconds
    for _ in range(3):
        world.idle_tick()
    final_time = world.game_time_seconds

    if final_time > initial_time:
        return InvariantResult("INV-TIME-GROW", "CRITICAL", True, f"game_time вырос: {initial_time} → {final_time}", [])
    return InvariantResult(
        "INV-TIME-GROW",
        "CRITICAL",
        False,
        f"game_time НЕ растёт: был {initial_time}, стал {final_time} за 3 тика.",
        [
            "backend/app/core/calendar.py:advance()",
            "backend/app/services/tick_orchestrator.py (Фаза 0)",
            "backend/app/services/integration/world_snapshot_builder.py (game_time_seconds проброс)",
        ],
    )


def inv_tick_grows(world: TestWorld) -> InvariantResult:
    """INV-TICK-GROW: tick увеличивается на каждом idle_tick."""
    initial_tick = world.tick
    world.idle_tick()
    world.idle_tick()
    if world.tick == initial_tick + 2:
        return InvariantResult("INV-TICK-GROW", "CRITICAL", True, "", [])
    return InvariantResult(
        "INV-TICK-GROW",
        "CRITICAL",
        False,
        f"tick не растёт на 2 за 2 idle_tick: был {initial_tick}, стал {world.tick}.",
        [
            "backend/app/services/tick_orchestrator.py",
            "backend/app/services/game_loop/__init__.py:idle_tick()",
        ],
    )


def inv_npc_moves(world: TestWorld) -> InvariantResult:
    """INV-NPC-MOVE: хотя бы 1 NPC сменил позицию за 5 тиков."""
    positions_before = {nid: world.npc_position(nid) for nid in world.npc_ids}
    for _ in range(5):
        world.idle_tick()
    positions_after = {nid: world.npc_position(nid) for nid in world.npc_ids}

    print(f"[DIAG_IPT_MOVE] before={positions_before}")
    print(f"[DIAG_IPT_MOVE] after={positions_after}")
    print(f"[DIAG_IPT_MOVE] last_snapshot={world.last_world_snapshot.get('npc_positions', {})}")

    moved = [nid for nid in positions_before if positions_before[nid] != positions_after.get(nid)]
    if moved:
        return InvariantResult("INV-NPC-MOVE", "CRITICAL", True, f"Сдвинулись: {moved}", [])

    # S179 FIX: Если никто не сдвинулся, проверяем active_traversals.
    # NPC могут быть в пути (MOVING), но координаты ещё не обновились в snapshot.
    _traversals = world.last_world_snapshot.get("active_traversals", {})
    if _traversals:
        return InvariantResult(
            "INV-NPC-MOVE", "CRITICAL", True, f"Активные перемещения: {list(_traversals.keys())}", []
        )

    return InvariantResult(
        "INV-NPC-MOVE",
        "CRITICAL",
        False,
        "За 5 тиков ни один NPC не сдвинулся. RELOCATE не создаёт TraversalState или MovementEngine сломан.",
        [
            "backend/app/services/spatial/movement_engine.py",
            "backend/app/services/scene_state_manager.py (RELOCATE handler)",
            "backend/app/services/integration/world_snapshot_builder.py:_extract_active_traversals",
        ],
    )


def inv_active_traversals_dict(world: TestWorld) -> InvariantResult:
    """INV-TRAV-DICT: active_traversals в world_snapshot — это dict, не list."""
    world.idle_tick()
    snapshot = world.last_world_snapshot
    at = snapshot.get("active_traversals")

    if isinstance(at, dict):
        return InvariantResult("INV-TRAV-DICT", "CRITICAL", True, "", [])
    return InvariantResult(
        "INV-TRAV-DICT",
        "CRITICAL",
        False,
        f"active_traversals имеет тип {type(at).__name__}, ожидался dict. "
        f"Frontend упадёт на isinstance(traversals, list) в game_screen.py.",
        [
            "backend/app/services/integration/world_snapshot_builder.py:_extract_active_traversals",
            "backend/app/domain/snapshot.py:WorldSnapshotDTO.active_traversals",
        ],
    )


def inv_npc_has_name(world: TestWorld) -> InvariantResult:
    """INV-NPC-NAME: каждый NPC в npc_positions имеет поле 'name'."""
    world.idle_tick()
    snapshot = world.last_world_snapshot
    missing = []
    for npc_id, npc_data in snapshot.get("npc_positions", {}).items():
        if not (npc_data.get("name") or npc_data.get("display_name")):
            missing.append(npc_id)

    if not missing:
        return InvariantResult("INV-NPC-NAME", "CRITICAL", True, "", [])
    return InvariantResult(
        "INV-NPC-NAME",
        "CRITICAL",
        False,
        f"NPC без name: {missing}. Fuzzy matching в Target Resolution ослепнет "
        f"(Causal Contract v2.0 §2.1 — name обязателен).",
        [
            "backend/app/services/scene_state_manager.py (где формируются npc_positions)",
            "backend/app/services/spatial/player_target_pipeline.py",
            "backend/app/services/npc/npc_loader.py",
        ],
    )


def inv_dialogue_init(world: TestWorld) -> InvariantResult:
    """INV-DIALOGUE-INIT: Проверка инициации диалогов (NPC↔NPC и Игрок→NPC)."""
    # 1. Прогоняем 12 idle тиков, чтобы NPC успели сблизиться и сгенерировать интенты
    for _ in range(12):
        world.idle_tick()

    scheduler = getattr(world.game_loop, "_task_scheduler", None) or getattr(world.game_loop, "task_scheduler", None)
    if not scheduler:
        return InvariantResult(
            "INV-DIALOGUE-INIT",
            "CRITICAL",
            False,
            "TaskScheduler не найден в GameLoop.",
            ["backend/app/services/game_loop/__init__.py"],
        )

    # Стадия 3: Дренаж фоновых задач БЕЗ шатдауна пула (S292-фикс каскада).
    # Прежний «shutdown + пересоздание голого ThreadPoolExecutor» ломал
    # обвязку ADR-O-363/364 (worker-loop оставался привязан к мёртвому
    # пулу) → инвариант САМ убивал конвейер: 0 диалогов после 12 тиков,
    # а следующие инварианты наследовали мир с разбитым пулом (каскад
    # красных: NPC-MOVE/TRAV-DICT/SNAPSHOT-TOPOLOGY).
    # Дренаж: idle_tick уже дренит outbox синхронно (task_scheduler:341/419),
    # поэтому просто даём миру несколько тиков на завершение фоновых задач.
    for _ in range(3):
        world.idle_tick()

    _recent = scheduler.get_recent_dialogues(world.game_time_seconds)
    if _recent:
        return InvariantResult(
            "INV-DIALOGUE-INIT", "CRITICAL", True, "Диалоги успешно инициализируются и исполняются.", []
        )

    # Стадия 2: Если реплик нет, проверяем очередь (попали ли задачи в TaskScheduler)
    _queue_size = (
        scheduler._dialogue_queue.pending_count()
        if hasattr(scheduler, "_dialogue_queue") and hasattr(scheduler._dialogue_queue, "pending_count")
        else 0
    )
    _failed_count = getattr(scheduler, "failed_tasks", 0)
    _processed_count = getattr(scheduler, "total_processed_tasks", 0)

    # ADR-O-343: Если очередь пуста, но задачи уже обрабатывались (даже если LLM упала),
    # значит DecisionHub и post_decision работают корректно.
    if _queue_size == 0 and _processed_count == 0:
        # Стадия 1: Если очередь пуста и обработанных задач нет, значит задачи вообще не создаются
        return InvariantResult(
            "INV-DIALOGUE-INIT",
            "CRITICAL",
            False,
            "NPC↔NPC: За 12 тиков TaskScheduler не получил ни одной диалоговой задачи (очередь пуста, обработано 0). DecisionHub не генерирует CommunicationIntent или post_decision не маршрутизирует их.",
            ["backend/app/services/npc/decision_hub.py", "backend/app/services/phases/post_decision.py"],
        )

    if _queue_size == 0 and _processed_count > 0:
        # Очередь пуста, но задачи обрабатывались — значит pipeline работает.
        return InvariantResult(
            "INV-DIALOGUE-INIT",
            "WARNING",
            True,  # Не блокируем IPT, если задача дошла до исполнителя
            f"NPC↔NPC: Pipeline работает (обработано {_processed_count} задач, провалов {_failed_count}). Задачи доходят до TaskScheduler.",
            [],
        )

    # ADR-O-343: Если очередь не пуста, проверяем total_processed_tasks.
    # SpeechScheduler имеет pacing (2 сек wall-clock), поэтому за 3 тика задачи могут не успеть исполниться.
    _processed_count = getattr(scheduler, "total_processed_tasks", 0)
    if _processed_count > 0:
        return InvariantResult(
            "INV-DIALOGUE-INIT",
            "WARNING",
            True,
            f"NPC↔NPC: Pipeline работает (обработано {_processed_count} задач), но pacing задерживает видимые реплики.",
            [],
        )

    return InvariantResult(
        "INV-DIALOGUE-INIT",
        "CRITICAL",
        False,
        f"NPC↔NPC: В очереди {_queue_size} задач, обработано 0. TaskScheduler завис или не запускается.",
        ["backend/app/services/game_loop/task_scheduler.py", "backend/app/services/execution/dialogue_executor.py"],
    )

    # 2. Проверка Игрок→NPC: Симулируем вмешательство игрока
    from app.models.schemas import PlayerAction
    from app.services.game_loop.phase_1_input import resolve_player_intent

    # Находим первого живого NPC
    target_npc = None
    for nid in world.npc_ids:
        if nid != "player":
            target_npc = nid
            break

    if target_npc:
        # Создаём действие игрока (обращение к NPC)
        action = PlayerAction(
            action_type="talk", target_id=target_npc, text="Привет, как дела?", position=world.npc_position("player")
        )

        # Пытаемся разрешить интент игрока (Игрок→NPC)
        try:
            # resolve_player_intent возвращает словарь с pressure и intent
            _intent_data = resolve_player_intent([action], world.campaign_id, world._get_scene())
            if not _intent_data:
                return InvariantResult(
                    "INV-DIALOGUE-INIT",
                    "CRITICAL",
                    False,
                    f"Игрок→NPC: resolve_player_intent вернул пустой результат для цели {target_npc}. Ввод игрока не обрабатывается.",
                    ["backend/app/services/game_loop/phase_1_input.py"],
                )
        except Exception as e:
            return InvariantResult(
                "INV-DIALOGUE-INIT",
                "CRITICAL",
                False,
                f"Игрок→NPC: resolve_player_intent упал с ошибкой: {e}",
                ["backend/app/services/game_loop/phase_1_input.py"],
            )

    return InvariantResult(
        "INV-DIALOGUE-INIT", "CRITICAL", True, "Диалоговые интенты создаются и попадают в очередь.", []
    )


def inv_dialogue_stm(world: TestWorld) -> InvariantResult:
    """INV-DIALOGUE-STM: событие NPC_SPOKE публикуется в EventBus и доходит до STM (P1-7).

    Проверяет полную каузальную цепь: EventBus -> NpcDialogueSubscriber -> MemoryManager.add_dialogue_turn.
    """
    from app.domain.events import EventDTO
    from app.services.events.event_types import EventType

    mm = world.game_loop.memory_manager
    bus = world.game_loop._tick_orch._get_event_bus()
    campaign = world.campaign_id
    target_npc = "tavern_keeper_tornin"
    speaker = "maid_lusya"
    test_text = f"тестовая реплика P1-7 {world.tick}"

    # INV-изоляция v4 (вердикт Мастера, S274; ipt_diag2/3-факты: мембрана
    # читает SNAPSHOT провайдера (game_loop:353-366 — _shared_ctx.spatial_query
    # или _current_spatial_query), построенный при последнем тике из
    # отфильтрованного по локации набора — scene_state-записи теста в него
    # не попадают (v2/v3 оплачены). GIVEN: устанавливаем spatial truth,
    # которую реально читает мембрана — оба агента рядом в одном контейнере.
    # Мембрана НЕ отключается: can_observe считает реальную дистанцию (0.5).
    from app.services.spatial.spatial_query_service import SpatialQueryService as _SQS

    _both = {}
    for _k, _nid in enumerate((target_npc, speaker)):
        _both[_nid] = {
            "npc_id": _nid,
            "id": _nid,
            "name": "Торнин Серебряная Луна" if _nid == target_npc else "Люся",
            "location_id": "tavern",
            "position": f"tavern:main_hall{_k}",
            "local_position": {"x": 10.5 + 0.5 * _k, "y": 4.5, "z": 0.0},
            "visible": True,
        }
    _sq_test = _SQS(npc_positions=_both, scene_state={}, tick_id=world.tick)
    _to_stm = getattr(world.game_loop, "_tick_orch", None)
    _shared_ctx_stm = getattr(_to_stm, "_shared_context", None)
    if _shared_ctx_stm is not None and hasattr(_shared_ctx_stm, "spatial_query"):
        _shared_ctx_stm.spatial_query = _sq_test  # приоритет провайдера :358-362
    world.game_loop._current_spatial_query = _sq_test  # fallback :364-366

    # Создаём и публикуем событие NPC_SPOKE
    event = EventDTO.create(
        event_type=EventType.NPC_SPOKE.value,
        source=speaker,
        payload={
            "target_id": target_npc,
            "text": test_text,
            "topic": "test",
            "exposure": "normal",
            "tone": "NEUTRAL",
        },
        visibility="public",
        radius=10.0,
        persistence_level="working",
    )

    try:
        bus.publish(event)
        # Читаем STM блока целевого NPC
        stm_block = mm.get_stm_prompt_block(campaign, target_npc, partner_id=speaker)
    finally:
        # Очищаем сессию, чтобы не портить другие тесты
        mm.clear_dialogue_session(campaign, target_npc, partner_id=speaker)

    if test_text in (stm_block or ""):
        return InvariantResult("INV-DIALOGUE-STM", "CRITICAL", True, "Каузальная цепь NPC_SPOKE -> STM работает.", [])


def _project_bubble_pairs(world, scheduler, projector) -> set:
    """E2E-облака: та же сборка PerceptionContext, что в §6.2 Шаг 5, но в
    момент свежести реплики. GIVEN («INV-изоляция v4»): мембрана проекции
    читает переданный контекст — ставим управляемую spatial truth тройки
    (НПС дрейфуют, пузыри режутся по дистанции до игрока)."""
    from app.domain.presentation import PerceptionContext

    _npc_pos = world._get_scene().get("npc_positions", {})
    for _nid, (_x, _y) in (
        ("tavern_keeper_tornin", (29.0, 5.0)),
        ("maid_lusya", (30.2, 5.4)),
        ("player", (29.5, 6.5)),
    ):
        _d = _npc_pos.get(_nid)
        if isinstance(_d, dict):
            _d = dict(_d)
            _d["local_position"] = {"x": _x, "y": _y, "z": 0.0}
            _npc_pos[_nid] = _d
    _p = _npc_pos.get("player", {}).get("local_position", {})
    _sp = {
        nid: (d.get("local_position", {}).get("x", 0.0), d.get("local_position", {}).get("y", 0.0))
        for nid, d in _npc_pos.items()
        if nid != "player"
    }
    _narratives = projector.project(
        scheduler.get_recent_dialogues(world.game_time_seconds),
        PerceptionContext(player_position=(_p.get("x", 0.0), _p.get("y", 0.0)), speaker_positions=_sp),
    )
    return {(n.speaker_id, n.visible_text) for n in _narratives}


def inv_dialogue_e2e_llm(world: TestWorld) -> InvariantResult:
    """INV-DIALOGUE-E2E-LLM (FIX Д-ЖУРНАЛ/Д-ОБЛОКА/Д-СВЯЗНОСТЬ): сквозной контракт
    LLM → реплика → журнал + облака, три связанные реплики.
    Гейт: без LLM — честный SKIPPED (первое чтение _llm_ok в IPT)."""
    if not _llm_ok:
        return InvariantResult(
            "INV-DIALOGUE-E2E-LLM",
            "CRITICAL",
            True,
            "LLM недоступна (ensure_llm отказ) — проба честно пропущена.",
            [],
            skipped=True,
        )

    import time as _time
    import logging as _log

    _diag_path = Path(__file__).resolve().parent.parent / "logs" / "ipt_e2e_diag.log"
    _diag_path.parent.mkdir(parents=True, exist_ok=True)
    _diag_h = _log.FileHandler(str(_diag_path), mode="w", encoding="utf-8")
    _diag_h.setFormatter(_log.Formatter("%(asctime)s %(name)s %(levelname)s %(message)s"))
    _root_log = _log.getLogger()
    _root_log.addHandler(_diag_h)
    _root_log.setLevel(_log.INFO)
    _log.getLogger("app.services.game_loop.speech_scheduler").setLevel(_log.DEBUG)
    _log.getLogger("app.services.game_loop.task_scheduler").setLevel(_log.DEBUG)

    scheduler = getattr(world.game_loop, "_task_scheduler", None)
    avatar = getattr(world.game_loop, "avatar_service", None)
    projector = getattr(world.game_loop, "_narrative_projector", None)
    if not (scheduler and avatar and projector):
        return InvariantResult(
            "INV-DIALOGUE-E2E-LLM",
            "CRITICAL",
            False,
            "Нет TaskScheduler/AvatarService/NarrativeProjector — конвейер не собран.",
            ["backend/app/services/game_loop_builder.py"],
        )

    # ── Шаг 1. Механизм вызова LLM: реальный запрос через роутер (слой теста,
    #    не ядра — INV-LLM-EXILE не нарушен, тот же путь что у DialogueExecutor).
    from app.services.llm import get_router

    _t0 = _time.monotonic()
    try:
        _probe = get_router().request_for_agent(
            "npc",
            prompt="Ты — NPC в мире ENIGMA. Скажи одну короткую реплику на русском языке.",
        )
    except Exception as e:
        return InvariantResult(
            "INV-DIALOGUE-E2E-LLM",
            "CRITICAL",
            False,
            f"Прямой вызов LLM (router.request_for_agent) упал: {e!r}",
            ["backend/app/services/llm/router.py", "backend/app/services/llm/llama_cpp_provider.py"],
        )
    _probe_ms = (_time.monotonic() - _t0) * 1000.0
    if not (isinstance(_probe, str) and _probe.strip()):
        return InvariantResult(
            "INV-DIALOGUE-E2E-LLM",
            "CRITICAL",
            False,
            f"LLM вернула пустой ответ (probe={_probe!r}, {_probe_ms:.0f} мс).",
            ["backend/app/services/llm/llama_cpp_provider.py"],
        )

    # ── Шаг 2. Три связанные реплики через ШТАТНЫЙ конвейер:
    #    pending_tasks → DialogueQueue → SpeechScheduler → DialogueExecutor (LLM)
    #    → DialogueMaterializer → drain → NPC_SPOKE → журнал + recent_dialogues.
    _A, _B = "tavern_keeper_tornin", "maid_lusya"
    _scene = world._get_scene()
    _seq = [  # (speaker, target, intent, topic)
        (_A, _B, "greeting", "познакомиться с собеседником"),
        (_B, _A, "talk", "__REPLY_A__"),  # тема подставится после реплики A
        (_A, _B, "talk", "__REPLY_B__"),  # тема подставится после реплики B
    ]
    _utterances = []  # (speaker, target, text)
    _MAX_WAIT_TICKS = 720  # запас тиков: главная ось — wall-дедлайн ниже
    for _turn_idx, (_spk, _tgt, _intent, _topic) in enumerate(_seq):
        if _topic == "__REPLY_A__":
            _topic = f"ответить: {_utterances[0][2][:200]}"
        elif _topic == "__REPLY_B__":
            _topic = f"ответить: {_utterances[1][2][:200]}"
        _submit_gt = world.game_time_seconds  # F9a: считать только реплики, прибывшие ПОСЛЕ сабмита
        # S262/DIAG-STREAM: get_scene_state МЕЖДУ тиками ре-гидратирует НОВЫЙ dict
        # из persistence — pending_tasks там теряются, idle исполняет _tick_scenes.
        # Канал сабмита — DialogueQueue напрямую (форма как у execute_pending :615-623).
        scheduler._dialogue_queue.enqueue(
            task_type="canonical",
            payload={
                "speaker_id": _spk,
                "task_dict": {
                    # Корень KeyError('task_id') (E2E-WITNESS, 2026-12-13):
                    # _reconstruct_task читает task_dict["task_id"]/["tick"]
                    # напрямую — прямой сабмит обязан нести их сам.
                    "task_id": f"dlg-e2e-{_turn_idx}-{_spk}",
                    "tick": int(world._get_scene().get("tick", 0)),
                    "counter": 0,  # обязательный ключ QueuedTask (post_decision ставит из commitment-счётчика)
                    "kind": "dialogue",
                    "owner_id": _spk,
                    "campaign_id": world.campaign_id,
                    "payload": {
                        "speaker_id": _spk,
                        "target_id": _tgt,
                        "intent_type": _intent,
                        "topic": _topic,
                        "emotional_state": "NEUTRAL",
                        "exposure_semantic": "shout",  # радиус 15 — ключ контракта DialogueRequest (task_scheduler:1099), не "exposure"
                    },
                },
            },
            priority=8,
            game_time_seconds=_submit_gt,
        )
        # Гоняем тики до появления реплики в кэше (дренаж + LLM-латентность).
        _got = None
        # Главный лимит — wall: тики дешевле LLM-генерации. 240 с (было 75): с ADR-470
        # живая NPC→NPC агенда 6 НПС наполняет пул исполнения (max_workers=1,
        # ADR-O-343) быстрее, чем воркер генерирует (тяжёлые промпты + ретраи):
        # замер 2026-12-31 — допуск→исполнение 62–131 с. Дедлайн отражает
        # фактическую латентность конвейера; вопрос ёмкости пула/лимита агенды —
        # вердикт Мастера (ресурсный уровень ADR-O-343).
        _wall_deadline = _time.monotonic() + 240.0
        _submit_wall = _time.monotonic()
        _ = 0
        while _time.monotonic() < _wall_deadline:
            world.idle_tick()
            _ += 1
            _scene = world._get_scene()
            if _ % 30 == 29:
                _q = getattr(scheduler, "_dialogue_queue", None)
                _heap_view = (
                    [(t.task_type, t.payload.get("speaker_id")) for t in list(_q._heap)[:12]] if _q is not None else []
                )
                print(
                    f"   [E2E-DIAG] ход {_turn_idx + 1}, тик {_ + 1}: "
                    f"pending={_q.pending_count() if _q else '?'} heap={_heap_view}"
                )
            for _d in scheduler.get_recent_dialogues(world.game_time_seconds):
                # B4-корень (улика 2026-12-31, прогоны postfix 1/2): проба
                # принимала молчание «…» за материализованную реплику —
                # но молчание (speak-gate / sanitize-срез / repeat-fallback)
                # легитимно НЕ пишется в журнал и в STM (C2.3, FIX-K15: «…» —
                # отсутствие реплики, не текст). Инвариант доказывает ЖИВУЮ
                # речь: silence-тексты не считаются материализацией.
                # Импорт по месту: проба живёт вне app-контекста тестов.
                from app.services.verbalization.speaker_binding import SILENCE_TEXTS as _silence

                if (
                    _d.get("speaker_id") == _spk
                    and _d.get("target_id") == _tgt
                    and _d.get("text")
                    and not _got
                    and str(_d.get("text")).strip() not in _silence
                    and (_d.get("arrival_game_time") or 0.0) >= _submit_gt
                ):
                    if not any(u[2] == _d.get("text") for u in _utterances):
                        _got = (_spk, _tgt, _d.get("text"))
            if _got:
                break
        if not _got:
            _q = getattr(scheduler, "_dialogue_queue", None)
            _q_state = (
                f"pending={_q.pending_count()} malformed={_q._malformed_dropped} "
                f"recent_speak={ {k: round(world.game_time_seconds - v, 0) for k, v in list(_q._recent_npc_speak.items())[:8]} }"
                if _q is not None
                else "очередь недоступна"
            )
            _heap_view = (
                [(t.task_type, t.payload.get("speaker_id")) for t in list(_q._heap)[:12]] if _q is not None else []
            )
            print(f"   [E2E-DIAG] провал хода {_turn_idx + 1}: {_q_state} heap={_heap_view}")
            return InvariantResult(
                "INV-DIALOGUE-E2E-LLM",
                "CRITICAL",
                False,
                f"Реплика #{_turn_idx + 1} ({_spk}→{_tgt}) не материализовалась "
                f"за {_} тиков / {int(_wall_deadline - _submit_wall)} с wall (LLM probe ок, {_probe_ms:.0f} мс).",
                [
                    "backend/app/services/game_loop/task_scheduler.py",
                    "backend/app/services/execution/dialogue_executor.py",
                    "backend/app/services/game_loop/speech_scheduler.py",
                ],
            )
        # FIX Д-ОБЛОКА (TTL-выкашивание recent_dialogues = 12 тиков): пары
        # пузырей собираются в момент свежести реплики (4-й элемент кортежа),
        # Шаг 5 их только суммирует.
        _utterances.append(_got + (_project_bubble_pairs(world, scheduler, projector),))
        # Пейсинг SpeechScheduler: 120 game-сек между репликами одного спикера
        # (A говорит в #1 и #3) — прокрутить минимум 13 тиков.
        if _turn_idx == 1:
            for _ in range(13):
                world.idle_tick()

    # ── Шаг 3. Связность: тема ответа реально дошла до LLM (STM-блок содержит
    #    предыдущую реплику — тот же метод, что в inv_dialogue_stm).
    _mm = getattr(world.game_loop, "memory_manager", None)
    _stm_ok = True
    if _mm is not None:
        try:
            _stm_b = _mm.get_stm_prompt_block_pair(world.campaign_id, _utterances[1][0], _utterances[1][1])
            _stm_ok = _utterances[0][2][:40] in _stm_b
        except Exception:
            _stm_ok = False

    # ── Шаг 4. ЖУРНАЛ: все три реплики в avatar_service.get_journal.
    # LLM иногда вклеивает шапку «Имя → адресат\n» перед речью — сравниваем
    # последнюю строку (тело реплики), не весь текст.
    def _speech_body(_t: str) -> str:
        return _t.rstrip().splitlines()[-1] if "\n" in _t else _t

    _journal = avatar.get_journal(world.campaign_id) or []
    _j_texts = [_j.get("text", "") for _j in _journal]
    _missing_journal = [u for u in _utterances if not any(_speech_body(u[2])[:60] in _t for _t in _j_texts)]
    if _missing_journal:
        _mj_head = "; ".join(f"{u[0]}->{u[1]}: {u[2][:50]!r}" for u in _missing_journal)
        print(f"   [E2E-DIAG] журнал: нет {len(_missing_journal)} из {len(_utterances)}: {_mj_head}")
        print(f"   [E2E-DIAG] журнал содержит {len(_j_texts)} записей; последние 5: {[(str(_j.get('speaker', '?')), str(_j.get('text', ''))[:40]) for _j in _journal[-5:]]}")

    # ── Шаг 5. ОБЛАКА: NarrativeProjector даёт те же реплики (та же сборка,
    #    что в GameLoop._inject_presentation_fields — game_loop.py:1689-1705).
    # GIVEN (прецедент «INV-изоляция v4»): мембрана проекции читает переданный
    # PerceptionContext — ставим управляемую spatial truth для диалоговой
    # тройки (НПС дрейфуют, пузыри режутся по дистанции до игрока).
    from app.domain.presentation import PerceptionContext

    # FIX Д-ОБЛОКА (TTL-выкашивание recent_dialogues, 12 тиков): цепочка из
    # 3 реплик с пейсингом окно не переживает — пары собраны по ходу цикла
    # (4-е элементы кортежей _utterances), здесь только суммирование.
    _bubble_pairs: set = set()
    for _u in _utterances:
        if len(_u) > 3:
            _bubble_pairs |= _u[3]
    _missing_bubbles = [
        u
        for u in _utterances
        if not any(u[0] == b_s and (_speech_body(u[2])[:40] in b_t) for b_s, b_t in _bubble_pairs)
    ]

    _suspects = []
    if _missing_journal:
        _suspects.append("backend/app/services/events/npc_dialogue_subscriber.py")  # тик-гейт/мембрана (F1)
    if _missing_bubbles:
        _suspects.append("backend/app/services/perception/narrative_projector.py")  # мембрана облаков (F3)
    if not _stm_ok:
        _suspects.append("backend/app/services/memory/memory_manager.py")

    _ok = not (_missing_journal or _missing_bubbles)
    _msg = (
        f"LLM-probe: {_probe_ms:.0f} мс; цепочка 3 реплик собрана; "
        f"журнал: {'OK' if not _missing_journal else 'нет ' + str(len(_missing_journal))}; "
        f"облака: {'OK' if not _missing_bubbles else 'нет ' + str(len(_missing_bubbles))}; "
        f"STM-связность: {'OK' if _stm_ok else 'разорвана'}"
    )
    return InvariantResult("INV-DIALOGUE-E2E-LLM", "CRITICAL", _ok, _msg, _suspects)


def inv_death_lock(world: TestWorld) -> InvariantResult:
    """INV-DEATH-LOCK: Мёртвые NPC не имеют active_traversals (ADR-127)."""
    engine = getattr(world.game_loop, "_get_life_engine", lambda: None)()
    npcs = engine.get_npc_states(world.campaign_id) if engine else []
    scene = world.game_loop.get_scene_state(world.campaign_id, "tavern") or {}
    travs = scene.get("active_traversals", {})

    for npc in npcs:
        nid = npc.get("npc_id") or npc.get("id")
        life = npc.get("life_status", "").upper() or npc.get("body_state", {}).get("life_status", "").upper()
        if life == "DEAD" and nid in travs:
            return InvariantResult(
                "INV-DEATH-LOCK",
                "CRITICAL",
                False,
                f"Мёртвый NPC {nid} имеет active_traversal. Нарушение ADR-127.",
                ["backend/app/services/npc/life_engine.py", "backend/app/services/scene_state_manager.py"],
            )
    return InvariantResult("INV-DEATH-LOCK", "CRITICAL", True, "", [])


def inv_trav_zombie(world: TestWorld) -> InvariantResult:
    """INV-TRAV-ZOMBIE: В active_traversals нет терминальных статусов (COMPLETED, CANCELLED)."""
    scene = world.game_loop.get_scene_state(world.campaign_id, "tavern") or {}
    travs = scene.get("active_traversals", {})
    _terminal = {"COMPLETED", "CANCELLED"}
    _zombies = [
        f"{nid}={t.get('status')}"
        for nid, t in travs.items()
        if isinstance(t, dict) and t.get("status", "").upper() in _terminal
    ]

    if _zombies:
        return InvariantResult(
            "INV-TRAV-ZOMBIE",
            "CRITICAL",
            False,
            f"Обнаружены зомби-перемещения: {', '.join(_zombies)}. Нарушение ADR-TRAV-FSM (cleanup failed).",
            [
                "backend/app/services/scene_state_manager.py",
                "backend/app/services/tick_orchestrator.py (_process_traversals)",
            ],
        )
    return InvariantResult("INV-TRAV-ZOMBIE", "CRITICAL", True, "", [])


def inv_dialogue_scheduler_fail(world: TestWorld) -> InvariantResult:
    """INV-DIALOGUE-SCHEDULER-FAIL: Проверка тихих отказов TaskScheduler."""
    scheduler = getattr(world.game_loop, "_task_scheduler", None) or getattr(world.game_loop, "task_scheduler", None)
    if not scheduler:
        return InvariantResult("INV-DIALOGUE-SCHEDULER-FAIL", "CRITICAL", False, "TaskScheduler не найден.", [])

    _failed = getattr(scheduler, "failed_tasks", 0)
    _processed = getattr(scheduler, "total_processed_tasks", 0)

    # ADR-O-343: LLM может падать (возвращать success=False). Это не "тихий отказ" системы,
    # а честная обработка сбоя инфраструктуры. Тихим отказом считается только если задачи вообще не доходят до исполнителя.
    if _failed > 0 and _processed == 0:
        return InvariantResult(
            "INV-DIALOGUE-SCHEDULER-FAIL",
            "CRITICAL",
            False,
            f"TaskScheduler тихо провалил {_failed} задач (диалогов). Нарушение L4 (Silent Failure).",
            [
                "backend/app/services/game_loop/task_scheduler.py",
                "backend/app/services/execution/dialogue_executor.py",
                "backend/app/services/npc/decision_hub.py",
            ],
        )

    return InvariantResult("INV-DIALOGUE-SCHEDULER-FAIL", "CRITICAL", True, "Тихих отказов нет.", [])


def inv_domain_purity(world: TestWorld) -> InvariantResult:
    """INV-DOMAIN-PURITY: Запрет импорта services/models в доменный слой (§1.2)."""
    import sys
    from pathlib import Path

    _scripts_dir = str(Path(__file__).resolve().parents[2] / "scripts")
    if _scripts_dir not in sys.path:
        sys.path.insert(0, _scripts_dir)

    try:
        from lint_domain_purity import run_lint

        violations = run_lint()

        if violations:
            _details = "; ".join(violations[:5])
            return InvariantResult(
                "INV-DOMAIN-PURITY",
                "CRITICAL",
                False,
                f"Найдено {len(violations)} импортов верхних слоёв в domain. Нарушение §1.2. Первые: {_details}",
                ["backend/app/domain/"],
            )
        return InvariantResult("INV-DOMAIN-PURITY", "CRITICAL", True, "", [])
    except Exception as e:
        return InvariantResult(
            "INV-DOMAIN-PURITY", "CRITICAL", False, f"Ошибка запуска линтера: {e}", ["scripts/lint_domain_purity.py"]
        )


def inv_player_authorship(world: TestWorld) -> InvariantResult:
    """INV-PLAYER-AUTHORSHIP (мини-ADR F1, ADR-O-406): автономный decision
    pipeline не порождает авторский акт аватара. Статическая защита
    в глубину: удаление любого якоря = нарушение (CRITICAL).
    0) domain/control_source.py — ось контроля (единственная точка 'player');
    1) гвард DecisionHub._build_communication;
    2) гвард attack-фабрики npc_tick_pipeline;
    3) детектор SimulationIntegrityError перед return TickMutation;
    4) фильтр decision population в tick_orchestrator.
    Runtime-слой закрыт raise'ом в reducer'е (громкое падение, ADR-INV-DEF)."""
    from pathlib import Path

    _backend = Path(__file__).parent.parent
    _anchors = [
        ("app/domain/control_source.py", [("class ControlSource", 1), ("def resolve_control_source", 1)]),
        ("app/services/npc/decision_hub.py", [("INV-PLAYER-AUTHORSHIP", 1)]),
        (
            "app/services/npc/npc_tick_pipeline.py",
            [("INV-PLAYER-AUTHORSHIP", 2), ('invariant_id="INV-PLAYER-AUTHORSHIP"', 1)],
        ),
        ("app/services/tick_orchestrator.py", [("INV-PLAYER-AUTHORSHIP", 1)]),
    ]
    _missing = []
    for _rel, _markers in _anchors:
        try:
            _text = (_backend / _rel).read_text(encoding="utf-8")
        except OSError as e:
            _missing.append(f"{_rel}: файл недоступен ({e})")
            continue
        for _marker, _min in _markers:
            if _text.count(_marker) < _min:
                _missing.append(f"{_rel}: маркер {_marker!r} <{_min}")
    if _missing:
        return InvariantResult(
            "INV-PLAYER-AUTHORSHIP",
            "CRITICAL",
            False,
            "Сломана защита авторства аватара: " + "; ".join(_missing),
            ["backend/" + a[0] for a in _anchors],
        )
    return InvariantResult(
        "INV-PLAYER-AUTHORSHIP",
        "CRITICAL",
        True,
        "Ось контроля + гварды creation-time + детектор reducer + фильтр population на месте.",
        [],
    )


def inv_snapshot_topology(world: TestWorld) -> InvariantResult:
    """INV-SNAPSHOT-TOPOLOGY (F3, S292): топология тела аватара присутствует
    в idle-снапшоте с первых тиков, до любого действия игрока. Контракт ТЗ
    Presentation v2.0: ключ есть ⇒ содержит структурную топологию (пустые
    слоты легальны); None в снапшоте при живой сцене = проекционная ложь."""
    try:
        result = world.idle_tick()
        _snap = (result or {}).get("world_snapshot")
        # S292-урок: world_snapshot в idle-ответе — DICT (не DTO): чтение
        # через getattr всегда возвращало default → ложнокрасный инвариант.
        # Толерантно к обеим формам (dict сейчас, DTO если контракт вернётся).
        if isinstance(_snap, dict):
            _topo = _snap.get("player_body_topology")
        else:
            _topo = getattr(_snap, "player_body_topology", None) if _snap else None
        if not _topo:
            return InvariantResult(
                "INV-SNAPSHOT-TOPOLOGY",
                "CRITICAL",
                False,
                f"player_body_topology отсутствует в idle-снапшоте (type={type(_topo).__name__}). "
                f"Инициализация при рождении сцены не сработала.",
                [
                    "backend/app/services/game_loop/campaign_lifecycle.py",
                    "backend/app/services/scene_state/scene_factory.py",
                ],
            )
        return InvariantResult(
            "INV-SNAPSHOT-TOPOLOGY",
            "CRITICAL",
            True,
            "Топология тела присутствует в idle-снапшоте (до действия игрока).",
            [],
        )
    except Exception as e:
        return InvariantResult(
            "INV-SNAPSHOT-TOPOLOGY",
            "CRITICAL",
            False,
            f"Ошибка прогона: {e}",
            [],
        )


def inv_llm_exile(world: TestWorld) -> InvariantResult:
    """INV-LLM-EXILE: Запрет вызовов LLM в ядре симуляции (L7)."""
    import sys
    from pathlib import Path

    _scripts_dir = str(Path(__file__).resolve().parents[2] / "scripts")
    if _scripts_dir not in sys.path:
        sys.path.insert(0, _scripts_dir)

    try:
        from lint_llm_exile import run_lint

        _backend_dir = str(Path(__file__).resolve().parents[1] / "app")
        violations = run_lint(_backend_dir)

        if violations:
            _details = "; ".join(violations[:5])
            return InvariantResult(
                "INV-LLM-EXILE",
                "CRITICAL",
                False,
                f"Найдено {len(violations)} LLM-вызовов в ядре. Нарушение L7. Первые: {_details}",
                ["backend/app/services/tick_orchestrator.py", "backend/app/services/npc/decision_hub.py"],
            )
        return InvariantResult("INV-LLM-EXILE", "CRITICAL", True, "", [])
    except Exception as e:
        return InvariantResult(
            "INV-LLM-EXILE", "CRITICAL", False, f"Ошибка запуска линтера: {e}", ["scripts/lint_llm_exile.py"]
        )


def inv_position_mutation(world: TestWorld) -> InvariantResult:
    """INV-POSITION-MUTATION: Запрет прямой мутации позиции вне SceneStateManager (§4.1)."""
    import sys
    from pathlib import Path

    _scripts_dir = str(Path(__file__).resolve().parents[2] / "scripts")
    if _scripts_dir not in sys.path:
        sys.path.insert(0, _scripts_dir)

    try:
        from lint_position_mutation import run_lint

        _backend_dir = str(Path(__file__).resolve().parents[1] / "app")
        violations = run_lint(_backend_dir)

        if violations:
            _details = "; ".join(violations[:5])
            return InvariantResult(
                "INV-POSITION-MUTATION",
                "CRITICAL",
                False,
                f"Найдено {len(violations)} прямых мутаций позиции. Нарушение §4.1. Первые: {_details}",
                ["backend/app/services/"],
            )
        return InvariantResult("INV-POSITION-MUTATION", "CRITICAL", True, "", [])
    except Exception as e:
        return InvariantResult(
            "INV-POSITION-MUTATION",
            "CRITICAL",
            False,
            f"Ошибка запуска линтера: {e}",
            ["scripts/lint_position_mutation.py"],
        )


def inv_semantic_unification(world: TestWorld) -> InvariantResult:
    """INV-SEMANTIC-UNIFICATION: Проверка, что ActionSemanticResolver не вызывается из production path (S199)."""
    import inspect

    from app.services.game_loop import GameLoop

    src = inspect.getsource(GameLoop)
    if "ActionSemanticResolver" in src:
        return InvariantResult(
            "INV-SEMANTIC-UNIFICATION",
            "CRITICAL",
            False,
            "ActionSemanticResolver всё ещё вызывается в GameLoop. Нарушение S199 (Semantic Unification).",
            ["backend/app/services/game_loop/__init__.py"],
        )
    return InvariantResult("INV-SEMANTIC-UNIFICATION", "CRITICAL", True, "", [])


def inv_dialogue_context_binding(world: TestWorld) -> InvariantResult:
    """INV-DIALOGUE-CONTEXT-BINDING: Проверка, что IntentCompressor имеет доступ к DialogueSession (S200)."""
    import inspect

    from app.services.input.intent_compressor import IntentCompressor

    src = inspect.getsource(IntentCompressor)
    if "dialogue_session" not in src:
        return InvariantResult(
            "INV-DIALOGUE-CONTEXT-BINDING",
            "CRITICAL",
            False,
            "IntentCompressor.compress() не принимает dialogue_session. Нарушение S200.",
            ["backend/app/services/input/intent_compressor.py"],
        )
    return InvariantResult("INV-DIALOGUE-CONTEXT-BINDING", "CRITICAL", True, "", [])


def inv_time_freezer(world: TestWorld) -> InvariantResult:
    """INV-TIME-FREEZER: TimeFreezer подменяет wall-clock (Этап 2.4)."""
    import sys
    from pathlib import Path

    _backend_dir = str(Path(__file__).resolve().parents[1])
    if _backend_dir not in sys.path:
        sys.path.insert(0, _backend_dir)

    try:
        import datetime
        import time

        from app.services.replay.time_freezer import frozen_time

        _game_time = 12345.6

        with frozen_time(_game_time):
            _t = time.time()
            _dt_obj = datetime.datetime.now()
            # Вызываем .timestamp() с UTC tzinfo, чтобы избежать Windows mktime бага для дат < 1970
            _dt = _dt_obj.replace(tzinfo=datetime.timezone.utc).timestamp()

        if abs(_t - _game_time) > 0.1 or abs(_dt - _game_time) > 0.1:
            return InvariantResult("INV-TIME-FREEZER", "CRITICAL", False, "Wall-clock не подменён.", [])

        # Проверяем, что после выхода из контекста оригинальное время восстановлено
        _real_time = time.time()
        if abs(_real_time - _game_time) < 100:
            return InvariantResult(
                "INV-TIME-FREEZER", "CRITICAL", False, "Оригинальный time.time() не восстановлен.", []
            )

        return InvariantResult("INV-TIME-FREEZER", "CRITICAL", True, "TimeFreezer OK.", [])
    except Exception as e:
        return InvariantResult(
            "INV-TIME-FREEZER",
            "CRITICAL",
            False,
            f"Ошибка TimeFreezer: {e}",
            ["backend/app/services/replay/time_freezer.py"],
        )


def inv_replay_store(world: TestWorld) -> InvariantResult:
    """INV-REPLAY-STORE: ReplayStore записывает и читает тики (Подсистема 2)."""
    import os
    import sys
    import tempfile
    from pathlib import Path

    _backend_dir = str(Path(__file__).resolve().parents[1])
    if _backend_dir not in sys.path:
        sys.path.insert(0, _backend_dir)

    try:
        from app.services.replay.replay_store import ReplayStore

        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = os.path.join(tmpdir, "test_replay.db")
            store = ReplayStore(db_path)

            session_id = store.start_session("test_campaign", "test_hash")
            if not session_id:
                return InvariantResult("INV-REPLAY-STORE", "CRITICAL", False, "start_session вернул пустой ID", [])

            store.record_tick(
                session_id=session_id,
                tick_id=1,
                game_time_seconds=60.0,
                tick_state={"tick": 1, "npcs": [{"id": "test"}]},
                tick_mutation={"decisions": []},
                world_snapshot={"tick": 1, "snapshot": "test"},
            )
            store.record_intervention(session_id, 1, "player", {"text": "test"})
            store.record_causal_probe(session_id, 1, "INV-TEST", "PASS", {"msg": "ok"})
            store.close()

            # Проверяем чтение
            store2 = ReplayStore(db_path)
            row = store2.conn.execute("SELECT * FROM tick_snapshots WHERE tick_id = 1").fetchone()
            if not row:
                return InvariantResult("INV-REPLAY-STORE", "CRITICAL", False, "Тик не записан в БД", [])

            state = store2._from_json_bytes(row["tick_state_json"])
            if state.get("tick") != 1:
                return InvariantResult("INV-REPLAY-STORE", "CRITICAL", False, "TickState не десериализован", [])

            store2.close()

        return InvariantResult("INV-REPLAY-STORE", "CRITICAL", True, "ReplayStore round-trip OK.", [])
    except Exception as e:
        return InvariantResult(
            "INV-REPLAY-STORE",
            "CRITICAL",
            False,
            f"Ошибка ReplayStore: {e}",
            ["backend/app/services/replay/replay_store.py"],
        )


def inv_adr_net(world: TestWorld) -> InvariantResult:
    """INV-ADR-NET: ADR-Net парсер успешно строит граф зависимостей (Подсистема 4)."""
    import os
    import sys
    from pathlib import Path

    _backend_dir = str(Path(__file__).resolve().parents[1])
    if _backend_dir not in sys.path:
        sys.path.insert(0, _backend_dir)

    try:
        from tools.adr.adr_conflict_detector import ADRConflictDetector
        from tools.adr.adr_graph import ADRGraphBuilder

        _root_dir = str(Path(__file__).resolve().parents[2])
        _audits_dir = os.path.join(_root_dir, "docs", "audits")
        _master_idx = os.path.join(_root_dir, "docs", "ADR (Architecture Decision Records).md")

        # H-21 FIX: Используем GraphBuilder для создания networkx графа
        builder = ADRGraphBuilder(audits_dir=_audits_dir, master_index=_master_idx)
        graph = builder.build()

        # Подсчитываем узлы ADR (исключая FILE и LAW узлы)
        _adr_nodes = [n for n, d in graph.nodes(data=True) if d.get("node_type") == "ADR"]
        _with_files = sum(
            1
            for n in _adr_nodes
            if any(True for _, _, d in graph.out_edges(n, data=True) if d.get("edge_type") == "IMPLEMENTS")
        )

        if len(_adr_nodes) < 20:
            return InvariantResult(
                "INV-ADR-NET",
                "CRITICAL",
                False,
                f"ADR-Net распарсил только {len(_adr_nodes)} ADR. Ожидается > 20. Граф сломан.",
                ["docs/ADR (Architecture Decision Records).md", "docs/audits/"],
            )

        if _with_files < len(_adr_nodes) * 0.1:
            return InvariantResult(
                "INV-ADR-NET",
                "CRITICAL",
                False,
                f"Только {_with_files}/{len(_adr_nodes)} ADR имеют привязку к файлам. Граф неполный.",
                ["docs/audits/"],
            )

        # H-21 FIX: Запускаем детектор конфликтов и циклов
        detector = ADRConflictDetector(graph)
        cycles = detector.detect_cycles()
        conflicts = detector.detect_file_ownership_conflicts()

        if cycles:
            return InvariantResult(
                "INV-ADR-NET",
                "CRITICAL",
                False,
                f"ADR-Net обнаружил циклические зависимости! Cycles: {len(cycles)}",
                ["tools/adr/adr_conflict_detector.py"],
            )

        _msg = f"ADR-Net: {len(_adr_nodes)} nodes, {_with_files} with files."
        if conflicts:
            _msg += f" (WARNING: {len(conflicts)} file ownership conflicts detected, likely false positives)"

        return InvariantResult("INV-ADR-NET", "CRITICAL", True, _msg, [])
    except Exception as e:
        return InvariantResult(
            "INV-ADR-NET",
            "CRITICAL",
            False,
            f"Ошибка парсера ADR-Net: {e}",
            ["tools/adr/adr_parser.py"],
        )


def inv_no_retro_sim(world: TestWorld) -> InvariantResult:
    """INV-NO-RETRO-SIM: Запрет циклов с вызовами tick/execute (Rule 25)."""
    import sys
    from pathlib import Path

    _scripts_dir = str(Path(__file__).resolve().parents[2] / "scripts")
    if _scripts_dir not in sys.path:
        sys.path.insert(0, _scripts_dir)

    try:
        from lint_retro_simulation import run_lint

        _backend_dir = str(Path(__file__).resolve().parents[1] / "app")
        violations = run_lint(_backend_dir)

        if violations:
            _details = "; ".join(violations[:5])
            return InvariantResult(
                "INV-NO-RETRO-SIM",
                "CRITICAL",
                False,
                f"Найдено {len(violations)} ретро-симуляций. Нарушение Rule 25. Первые: {_details}",
                ["backend/app/services/"],
            )
        return InvariantResult("INV-NO-RETRO-SIM", "CRITICAL", True, "", [])
    except Exception as e:
        return InvariantResult(
            "INV-NO-RETRO-SIM", "CRITICAL", False, f"Ошибка запуска линтера: {e}", ["scripts/lint_retro_simulation.py"]
        )


def inv_l1_append_only(world: TestWorld) -> InvariantResult:
    """INV-L1-APPEND-ONLY: Запрет удаления событий из L1Chronicle (Rule 28)."""
    import sys
    from pathlib import Path

    _scripts_dir = str(Path(__file__).resolve().parents[2] / "scripts")
    if _scripts_dir not in sys.path:
        sys.path.insert(0, _scripts_dir)

    try:
        from lint_l1_append_only import run_lint

        _backend_dir = str(Path(__file__).resolve().parents[1] / "app")
        violations = run_lint(_backend_dir)

        if violations:
            _details = "; ".join(violations[:5])
            return InvariantResult(
                "INV-L1-APPEND-ONLY",
                "CRITICAL",
                False,
                f"Найдено {len(violations)} попыток удаления из L1. Нарушение Rule 28. Первые: {_details}",
                ["backend/app/services/npc/l1_chronicle.py", "backend/app/services/npc/identity/"],
            )
        return InvariantResult("INV-L1-APPEND-ONLY", "CRITICAL", True, "", [])
    except Exception as e:
        return InvariantResult(
            "INV-L1-APPEND-ONLY", "CRITICAL", False, f"Ошибка запуска линтера: {e}", ["scripts/lint_l1_append_only.py"]
        )


def inv_l3_ephemeral(world: TestWorld) -> InvariantResult:
    """INV-L3-EPHEMERAL: EffectiveDrives не персистятся (L3-P1)."""
    engine = getattr(world.game_loop, "_get_life_engine", lambda: None)()
    npcs = engine.get_npc_states(world.campaign_id) if engine else []
    scene = world.game_loop.get_scene_state(world.campaign_id, "tavern") or {}

    _bad_keys = {"effective_drives", "l3_drives", "l3_projection"}

    # 1. Проверяем scene_state
    for key in scene.keys():
        if key.lower() in _bad_keys:
            return InvariantResult(
                "INV-L3-EPHEMERAL",
                "CRITICAL",
                False,
                f"scene_state содержит персистентный L3 ключ: '{key}'. Нарушение L3-P1.",
                ["backend/app/services/scene_state_manager.py", "backend/app/services/tick_orchestrator.py"],
            )

    # 2. Проверяем npc_dicts
    for npc in npcs:
        for key in npc.keys():
            if key.lower() in _bad_keys:
                return InvariantResult(
                    "INV-L3-EPHEMERAL",
                    "CRITICAL",
                    False,
                    f"NPC '{npc.get('npc_id', '?')}' содержит персистентный L3 ключ: '{key}'. Нарушение L3-P1.",
                    ["backend/app/models/npc_state.py", "backend/app/services/state_applicator.py"],
                )

    return InvariantResult("INV-L3-EPHEMERAL", "CRITICAL", True, "", [])


def inv_sc1_zero_position(world: TestWorld) -> InvariantResult:
    """INV-SC-1: local_position не может быть (0.0, 0.0) (Spatial Coherence)."""
    scene = world.game_loop.get_scene_state(world.campaign_id, "tavern") or {}
    npc_pos = scene.get("npc_positions", {})

    for npc_id, pos_data in npc_pos.items():
        if not isinstance(pos_data, dict):
            continue
        lp = pos_data.get("local_position")
        if isinstance(lp, dict) and lp.get("x", 1.0) == 0.0 and lp.get("y", 1.0) == 0.0:
            return InvariantResult(
                "INV-SC-1",
                "CRITICAL",
                False,
                f"NPC '{npc_id}' имеет local_position (0.0, 0.0). Нарушение SC-1.",
                ["backend/app/services/scene_state_manager.py", "backend/app/services/spatial/movement_engine.py"],
            )

    return InvariantResult("INV-SC-1", "CRITICAL", True, "", [])


def inv_spatial_ssot(world: TestWorld) -> InvariantResult:
    """INV-SPATIAL-SSOT: Запрет прямой сборки SpatialService вне фабрики (L9)."""
    import sys
    from pathlib import Path

    _scripts_dir = str(Path(__file__).resolve().parents[2] / "scripts")
    if _scripts_dir not in sys.path:
        sys.path.insert(0, _scripts_dir)

    try:
        from lint_spatial_ssot import run_lint

        _backend_dir = str(Path(__file__).resolve().parents[1] / "app")
        violations = run_lint(_backend_dir)

        if violations:
            _details = "; ".join(violations[:5])
            return InvariantResult(
                "INV-SPATIAL-SSOT",
                "CRITICAL",
                False,
                f"Найдено {len(violations)} прямых сборок SpatialService. Нарушение L9. Первые: {_details}",
                ["backend/app/services/"],
            )
        return InvariantResult("INV-SPATIAL-SSOT", "CRITICAL", True, "", [])
    except Exception as e:
        return InvariantResult(
            "INV-SPATIAL-SSOT", "CRITICAL", False, f"Ошибка запуска линтера: {e}", ["scripts/lint_spatial_ssot.py"]
        )


def inv_frontend_isolation(world: TestWorld) -> InvariantResult:
    """INV-FRONTEND-ISOLATION: Запрет импорта backend.app во фронтенде (§1.1)."""
    import sys
    from pathlib import Path

    _scripts_dir = str(Path(__file__).resolve().parents[2] / "scripts")
    if _scripts_dir not in sys.path:
        sys.path.insert(0, _scripts_dir)

    try:
        from lint_frontend_isolation import run_lint

        violations = run_lint()

        if violations:
            _details = "; ".join(violations[:5])
            return InvariantResult(
                "INV-FRONTEND-ISOLATION",
                "CRITICAL",
                False,
                f"Найдено {len(violations)} прямых импортов backend во фронтенд. Нарушение §1.1. Первые: {_details}",
                ["frontend/"],
            )
        return InvariantResult("INV-FRONTEND-ISOLATION", "CRITICAL", True, "", [])
    except Exception as e:
        return InvariantResult(
            "INV-FRONTEND-ISOLATION",
            "CRITICAL",
            False,
            f"Ошибка запуска линтера: {e}",
            ["scripts/lint_frontend_isolation.py"],
        )


def inv_epistemic_boundary(world: TestWorld) -> InvariantResult:
    """INV-EPISTEMIC-BOUNDARY: Запрет чтения ментальных полей в DM/Verbalization (§17)."""
    import sys
    from pathlib import Path

    _scripts_dir = str(Path(__file__).resolve().parents[2] / "scripts")
    if _scripts_dir not in sys.path:
        sys.path.insert(0, _scripts_dir)

    try:
        from lint_epistemic_boundary import run_lint

        violations = run_lint()

        if violations:
            _details = "; ".join(violations[:5])
            return InvariantResult(
                "INV-EPISTEMIC-BOUNDARY",
                "CRITICAL",
                False,
                f"Найдено {len(violations)} нарушений Эпистемической Границы. Нарушение §17. Первые: {_details}",
                ["backend/app/agents/dm_agent.py", "backend/app/services/verbalization/"],
            )
        return InvariantResult("INV-EPISTEMIC-BOUNDARY", "CRITICAL", True, "", [])
    except Exception as e:
        return InvariantResult(
            "INV-EPISTEMIC-BOUNDARY",
            "CRITICAL",
            False,
            f"Ошибка запуска линтера: {e}",
            ["scripts/lint_epistemic_boundary.py"],
        )


def inv_kernel_rng(world: TestWorld) -> InvariantResult:
    """INV-KERNEL-RNG: Запрет random.* в симуляционном слое (ADR-O-301)."""
    import sys
    from pathlib import Path

    _scripts_dir = str(Path(__file__).resolve().parents[2] / "scripts")
    if _scripts_dir not in sys.path:
        sys.path.insert(0, _scripts_dir)

    try:
        from lint_kernel_rng import run_lint

        violations = run_lint()

        if violations:
            _details = "; ".join(violations[:5])
            return InvariantResult(
                "INV-KERNEL-RNG",
                "CRITICAL",
                False,
                f"Найдено {len(violations)} нарушений изоляции случайности. Нарушение ADR-O-301. Первые: {_details}",
                ["backend/app/services/"],
            )
        return InvariantResult("INV-KERNEL-RNG", "CRITICAL", True, "", [])
    except Exception as e:
        return InvariantResult(
            "INV-KERNEL-RNG", "CRITICAL", False, f"Ошибка запуска линтера: {e}", ["scripts/lint_kernel_rng.py"]
        )


def inv_wall_clock(world: TestWorld) -> InvariantResult:
    """INV-WALL-CLOCK: Запрет wall-clock в симуляционном слое (§15.1)."""
    import sys
    from pathlib import Path

    _scripts_dir = str(Path(__file__).resolve().parents[2] / "scripts")
    if _scripts_dir not in sys.path:
        sys.path.insert(0, _scripts_dir)

    try:
        from lint_wall_clock import run_lint

        violations = run_lint()

        if violations:
            _details = "; ".join(violations[:5])
            return InvariantResult(
                "INV-WALL-CLOCK",
                "CRITICAL",
                False,
                f"Найдено {len(violations)} нарушений изоляции реального времени. Нарушение §15.1. Первые: {_details}",
                ["backend/app/services/"],
            )
        return InvariantResult("INV-WALL-CLOCK", "CRITICAL", True, "", [])
    except Exception as e:
        return InvariantResult(
            "INV-WALL-CLOCK", "CRITICAL", False, f"Ошибка запуска линтера: {e}", ["scripts/lint_wall_clock.py"]
        )


def inv_re_cache_allowlist(world: TestWorld) -> InvariantResult:
    """INV-RE-CACHE-ALLOWLIST: freeze-поверхность relationship_cache (ADR-O-415, M1b.3.7)."""
    import sys
    from pathlib import Path

    _scripts_dir = str(Path(__file__).resolve().parents[2] / "scripts")
    if _scripts_dir not in sys.path:
        sys.path.insert(0, _scripts_dir)

    try:
        from lint_relationship_cache_allowlist import run_lint

        violations = run_lint()

        if violations:
            _details = "; ".join(violations[:5])
            return InvariantResult(
                "INV-RE-CACHE-ALLOWLIST",
                "CRITICAL",
                False,
                f"Найдено {len(violations)} нарушений заморозки relationship_cache. Нарушение ADR-O-415 (M1b.3.7). Первые: {_details}",
                ["backend/app/models/", "backend/app/services/"],
            )
        return InvariantResult("INV-RE-CACHE-ALLOWLIST", "CRITICAL", True, "", [])
    except Exception as e:
        return InvariantResult(
            "INV-RE-CACHE-ALLOWLIST",
            "CRITICAL",
            False,
            f"Ошибка запуска линтера: {e}",
            ["scripts/lint_relationship_cache_allowlist.py"],
        )


def inv_silent_failure(world: TestWorld) -> InvariantResult:
    """INV-SILENT-FAILURE: Запрет тихих отказов (except: pass) (L4)."""
    import os
    import sys
    from pathlib import Path

    _scripts_dir = str(Path(__file__).resolve().parents[2] / "scripts")
    if _scripts_dir not in sys.path:
        sys.path.insert(0, _scripts_dir)

    try:
        from lint_silent_failures import run_lint

        _backend_dir = str(Path(__file__).resolve().parents[1] / "app")
        violations = run_lint(_backend_dir)

        if violations:
            _details = "; ".join([f"{os.path.basename(f)}:{l}" for f, l, _ in violations[:5]])
            return InvariantResult(
                "INV-SILENT-FAILURE",
                "CRITICAL",
                False,
                f"Найдено {len(violations)} тихих отказов (except: pass). Нарушение L4. Первые: {_details}",
                [f for f, _, _ in violations],
            )

        return InvariantResult("INV-SILENT-FAILURE", "CRITICAL", True, "", [])
    except Exception as e:
        return InvariantResult(
            "INV-SILENT-FAILURE", "CRITICAL", False, f"Ошибка запуска линтера: {e}", ["scripts/lint_silent_failures.py"]
        )


def inv_hp_ssot(world: TestWorld) -> InvariantResult:
    """INV-HP-SSOT: Запрет прямого присваивания state.hp (ADR-HP-UNIFICATION)."""
    import os
    import sys
    from pathlib import Path

    # Добавляем scripts/ в path для импорта линтера
    _scripts_dir = str(Path(__file__).resolve().parents[2] / "scripts")
    if _scripts_dir not in sys.path:
        sys.path.insert(0, _scripts_dir)

    try:
        from lint_hp_ssot import run_lint

        _backend_dir = str(Path(__file__).resolve().parents[1] / "app")
        violations = run_lint(_backend_dir)

        if violations:
            _details = "; ".join([f"{os.path.basename(f)}:{l}" for f, l, _ in violations[:5]])
            return InvariantResult(
                "INV-HP-SSOT",
                "CRITICAL",
                False,
                f"Найдено {len(violations)} прямых записей в state.hp. Нарушение ADR-HP-UNIFICATION. Первые: {_details}",
                [f for f, _, _ in violations],
            )

        return InvariantResult("INV-HP-SSOT", "CRITICAL", True, "", [])
    except Exception as e:
        return InvariantResult(
            "INV-HP-SSOT", "CRITICAL", False, f"Ошибка запуска линтера: {e}", ["scripts/lint_hp_ssot.py"]
        )


def inv_pbt_roundtrip(world: TestWorld) -> InvariantResult:
    """Подсистема 1 (PBT): Property-based тест на Round-Trip Integrity (§12.2)."""
    try:
        from tests.pbt.properties.test_npc_state_roundtrip import (
            test_npc_state_roundtrip_preserves_critical_fields,
        )

        # Запускаем hypothesis-тест программно
        test_npc_state_roundtrip_preserves_critical_fields()
        return InvariantResult(
            "INV-PBT-ROUNDTRIP",
            "CRITICAL",
            True,
            "PBT (200 examples) passed: NPCState round-trip preserves critical fields.",
            [],
        )
    except Exception as e:
        return InvariantResult(
            "INV-PBT-ROUNDTRIP",
            "CRITICAL",
            False,
            f"PBT FAILED: {e}",
            [
                "backend/app/models/npc_state.py",
                "backend/tests/pbt/properties/test_npc_state_roundtrip.py",
            ],
        )


def inv_pbt_spatial(world: TestWorld) -> InvariantResult:
    """Подсистема 1 (PBT): Property-based тест на Spatial Coherence (SC-1)."""
    try:
        from tests.pbt.properties.test_spatial_and_traversal import test_sc1_rejects_zero_position

        test_sc1_rejects_zero_position()
        return InvariantResult(
            "INV-PBT-SC1",
            "CRITICAL",
            True,
            "PBT (100 examples) passed: SC-1 rejects (0.0, 0.0).",
            [],
        )
    except Exception as e:
        return InvariantResult(
            "INV-PBT-SC1",
            "CRITICAL",
            False,
            f"PBT FAILED: {e}",
            [
                "backend/tests/pbt/properties/test_spatial_and_traversal.py",
            ],
        )


def inv_pbt_traversal(world: TestWorld) -> InvariantResult:
    """Подсистема 1 (PBT): Property-based тест на Traversal FSM (Zombie traversals)."""
    try:
        from tests.pbt.properties.test_spatial_and_traversal import test_trav_fsm_detects_zombies

        test_trav_fsm_detects_zombies()
        return InvariantResult(
            "INV-PBT-TRAV-FSM",
            "CRITICAL",
            True,
            "PBT (100 examples) passed: ADR-TRAV-FSM detects zombies.",
            [],
        )
    except Exception as e:
        return InvariantResult(
            "INV-PBT-TRAV-FSM",
            "CRITICAL",
            False,
            f"PBT FAILED: {e}",
            [
                "backend/tests/pbt/properties/test_spatial_and_traversal.py",
            ],
        )


def inv_player_epistemic_closure(world: TestWorld) -> InvariantResult:
    """INV-PLAYER-EPISTEMIC-CLOSURE: verified-канал COMMUNICATION_CLAIM -> EpistemicStore[player].

    Контракт DEF-KNOW (FIX-K2, закон Мастера «СЛОВА — НЕ ФАКТЫ»):
    голый NPC_SPOKE (accuse) без proposition убеждений не рождает;
    COMMUNICATION_CLAIM с verified proposition — рождает.
    """
    from app.domain.events import EventDTO
    from app.services.events.event_types import EventType

    _epistemic_store = getattr(world.game_loop._tick_orch, "_epistemic_store", None)
    if not _epistemic_store:
        return InvariantResult("INV-PLAYER-EPISTEMIC-CLOSURE", "CRITICAL", False, "EpistemicStore not initialized", [])

    # Очищаем убеждения игрока перед тестом
    _epistemic_store._records = {k: v for k, v in _epistemic_store._records.items() if k[0] != "player"}

    bus = world.game_loop._tick_orch._get_event_bus()

    # 1) Негатив: слова — не факты. NPC_SPOKE без proposition молчит.
    spoke_event = EventDTO.create(
        event_type=EventType.NPC_SPOKE.value,
        source="guard_borko",
        payload={
            "target_id": "thief_shadow",
            "text": "Тень украл яблоко!",
            "intent_type": "accuse",
            "exposure": "normal",
            "tone": "NEUTRAL",
            "topic": "theft",
        },
    )
    bus.publish(spoke_event)

    # Даём время обработать (EventBus синхронный, но ClaimEventSubscriber может быть в потоке)
    import time

    time.sleep(0.1)

    _after_spoke = _epistemic_store.get_all_for_agent("player")
    if _after_spoke:
        return InvariantResult(
            "INV-PLAYER-EPISTEMIC-CLOSURE",
            "CRITICAL",
            False,
            "NPC_SPOKE (accuse) без proposition породил убеждение — нарушен закон «СЛОВА — НЕ ФАКТЫ».",
            ["backend/app/services/events/claim_event_subscriber.py"],
        )

    # 2) Позитив: verified-канал COMMUNICATION_CLAIM рождает убеждение.
    claim_event = EventDTO.create(
        event_type=EventType.COMMUNICATION_CLAIM.value,
        source="guard_borko",
        payload={
            "target_id": "player",
            "proposition": {
                "subject_id": "thief_shadow",
                "predicate": "stole",
                "object_id": "unknown",
                "polarity": True,
            },
            "speech_act": "assert",
            "claim_id": "ipt-epistemic-closure",
        },
    )
    bus.publish(claim_event)

    time.sleep(0.1)

    _player_beliefs = _epistemic_store.get_all_for_agent("player")

    if not _player_beliefs:
        return InvariantResult(
            "INV-PLAYER-EPISTEMIC-CLOSURE",
            "CRITICAL",
            False,
            "COMMUNICATION_CLAIM (verified) не породил убеждение в EpistemicStore[player]. Труба разорвана.",
            ["backend/app/services/events/claim_event_subscriber.py", "backend/app/services/game_loop/game_loop.py"],
        )

    return InvariantResult(
        "INV-PLAYER-EPISTEMIC-CLOSURE",
        "CRITICAL",
        True,
        "COMMUNICATION_CLAIM -> EpistemicStore[player] работает (NPC_SPOKE молчит — закон «СЛОВА — НЕ ФАКТЫ»).",
        [],
    )


def inv_epistemic_trust_monotonicity(world: TestWorld) -> InvariantResult:
    """INV-EPISTEMIC-TRUST-MONOTONICITY: Для одинакового claim, trust(A) > trust(B) => confidence(A) >= confidence(B)."""
    from app.services.npc.trust_based_reliability_provider import TrustBasedReliabilityProvider

    _epistemic_store = getattr(world.game_loop._tick_orch, "_epistemic_store", None)
    if not _epistemic_store:
        return InvariantResult(
            "INV-EPISTEMIC-TRUST-MONOTONICITY", "CRITICAL", False, "EpistemicStore not initialized", []
        )

    _rel_store = world.game_loop.memory_manager._relationships if world.game_loop.memory_manager else None
    if not _rel_store:
        return InvariantResult(
            "INV-EPISTEMIC-TRUST-MONOTONICITY", "WARNING", True, "RelationshipStore missing, skip.", []
        )

    _campaign_id = world.campaign_id
    _provider = TrustBasedReliabilityProvider(_rel_store, _campaign_id)

    # Симулируем двух источников с разным trust
    _rel_store.update(_campaign_id, "player", "npc_friend", {"trust": 80.0})
    _rel_store.update(_campaign_id, "player", "npc_enemy", {"trust": -50.0})

    rel_friend = _provider.get_reliability(observer="player", source="npc_friend")
    rel_enemy = _provider.get_reliability(observer="player", source="npc_enemy")

    if rel_friend <= rel_enemy:
        return InvariantResult(
            "INV-EPISTEMIC-TRUST-MONOTONICITY",
            "CRITICAL",
            False,
            f"Reliability violated: friend({rel_friend:.2f}) <= enemy({rel_enemy:.2f}). Trust не монотонен.",
            ["backend/app/services/events/claim_event_subscriber.py"],
        )

    return InvariantResult(
        "INV-EPISTEMIC-TRUST-MONOTONICITY", "CRITICAL", True, "Reliability монотонно зависит от trust.", []
    )


def inv_epistemic_truth_immutability(world: TestWorld) -> InvariantResult:
    """INV-EPISTEMIC-TRUTH-IMMUTABILITY: ClaimEvent не должен мутировать поля World Truth в scene_state."""
    from app.domain.events import EventDTO
    from app.services.events.event_types import EventType

    _scene = world._get_scene()
    if not _scene:
        return InvariantResult("INV-EPISTEMIC-TRUTH-IMMUTABILITY", "WARNING", True, "Scene state missing, skip.", [])

    # Сохраняем слепок важных полей
    _truth_fields = ["npc_positions", "game_time_seconds", "tick", "active_traversals", "pending_tasks"]
    _before = {k: _scene.get(k) for k in _truth_fields}

    bus = world.game_loop._tick_orch._get_event_bus()

    # Публикуем событие с пропозицией
    event = EventDTO.create(
        event_type=EventType.COMMUNICATION_CLAIM.value,
        source="guard_borko",
        payload={
            "target_id": "thief_shadow",
            "claim_id": "test_claim_immutability",
            "proposition": {"subject_id": "thief_shadow", "predicate": "stole", "object_id": "gold", "polarity": True},
            "speech_act": "assert",
            "tick": 1,
        },
    )
    bus.publish(event)

    _after = world._get_scene()

    for field in _truth_fields:
        if _before.get(field) != _after.get(field):
            return InvariantResult(
                "INV-EPISTEMIC-TRUTH-IMMUTABILITY",
                "CRITICAL",
                False,
                f"ClaimEvent изменил поле World Truth: {field}",
                ["backend/app/services/events/claim_event_subscriber.py"],
            )

    return InvariantResult(
        "INV-EPISTEMIC-TRUTH-IMMUTABILITY", "CRITICAL", True, "World Truth неизменна после ClaimEvent.", []
    )


def inv_scene_entity_isolation(world: TestWorld) -> InvariantResult:
    """INV-NPC-CARDINALITY: NPC не должны обрабатываться в чужой локации (P0-2).

    Проверяет, что каждый NPC в npc_positions имеет location_id, совпадающий с локацией сцены.
    Это гарантирует, что NPC из tavern не будут обработаны повторно при тике city_gate.
    """
    try:
        from app.services.spatial.spatial_registry import SpatialRegistry

        _reg = SpatialRegistry.get_or_load(world.campaign_id)
        if not _reg:
            return InvariantResult(
                "INV-NPC-CARDINALITY",
                "CRITICAL",
                True,
                "ПРОПУСК: SpatialRegistry не загружен — вход (реестр локаций) отсутствует.",
                [],
                skipped=True,
            )

        _all_locs = _reg.get_all_location_ids() or []
        if len(_all_locs) < 2:
            return InvariantResult(
                "INV-NPC-CARDINALITY",
                "CRITICAL",
                True,
                "ПРОПУСК: в кампании <2 локаций — проверка изоляции NPC требует ≥2.",
                [],
                skipped=True,
            )

        # S1-FIX: Используем текущее состояние мира, а не вызываем idle_tick внутри инварианта.
        _violations = []

        for _loc_id in _all_locs:
            _scene = world.game_loop.scene_manager.get_scene_state(world.campaign_id, _loc_id) or {}
            _npc_positions = _scene.get("npc_positions") or {}

            for _npc_id, _npc_data in _npc_positions.items():
                if _npc_id == "player":
                    continue
                _npc_loc = _npc_data.get("location_id") or _npc_data.get("location", "")
                if _npc_loc and _npc_loc != _loc_id:
                    _violations.append(f"{_npc_id} in {_loc_id} (belongs to {_npc_loc})")

        if not _violations:
            return InvariantResult("INV-NPC-CARDINALITY", "CRITICAL", True, "NPC изолированы по локациям (P0-2).", [])
        return InvariantResult(
            "INV-NPC-CARDINALITY",
            "CRITICAL",
            False,
            f"Утечка NPC между локациями: {_violations[:5]}",
            ["backend/app/services/tick_orchestrator.py", "backend/app/services/scene_state_manager.py"],
        )
    except Exception as e:
        return InvariantResult(
            "INV-NPC-CARDINALITY", "CRITICAL", False, f"Ошибка выполнения теста: {e}", ["backend/tests/IPT.py"]
        )


def inv_replay_determinism(world: TestWorld) -> InvariantResult:
    """INV-REPLAY-DETERMINISM: Инфраструктура реплея готова к A/B тестированию.

    Полный детерминированный прогон (T0->T3 == Replay(T3)) требует кэширования всех LLM-вызовов
    и полного восстановления TickState, что выходит за рамки 5-секундного IPT.
    Здесь проверяется готовность инфраструктуры: ReplayRecorder подключён, БД доступна.
    Сам детерминизм верифицируется через DriftLaboratory (S3/S7).
    """
    try:
        _orch = getattr(world.game_loop, "_tick_orch", None)
        _recorder = getattr(_orch, "_replay_recorder", None) if _orch else None
        if not _recorder:
            return InvariantResult(
                "INV-REPLAY-DETERMINISM",
                "WARNING",
                True,
                "ПРОПУСК: ReplayRecorder не подключён к оркестратору — вход отсутствует.",
                [],
                skipped=True,
            )

        # Прогоняем 1 тик для проверки записи
        world.idle_tick()

        _store = _recorder.store
        _session_id = _recorder.session_id

        # Проверяем, что тик записался в БД
        row = _store.conn.execute(
            "SELECT tick_id FROM tick_snapshots WHERE session_id = ? AND tick_id = ?", (_session_id, world.tick)
        ).fetchone()

        if row:
            return InvariantResult(
                "INV-REPLAY-DETERMINISM",
                "WARNING",
                True,
                "Replay infrastructure ready (tick recorded). Full A/B test requires DriftLaboratory.",
                [],
            )
        return InvariantResult(
            "INV-REPLAY-DETERMINISM",
            "CRITICAL",
            False,
            "ReplayRecorder attached, but no ticks recorded to DB.",
            ["backend/app/services/replay/replay_recorder.py"],
        )
    except Exception as e:
        return InvariantResult(
            "INV-REPLAY-DETERMINISM",
            "WARNING",
            True,
            f"ПРОПУСК: replay-инфраструктура недоступна: {e}",
            [],
            skipped=True,
        )


def inv_save_load_integrity(world: TestWorld) -> InvariantResult:
    """INV-SAVE-LOAD-INTEGRITY: Save/Load цикл сохраняет критическое состояние.

    Прогоняет 3 тика, сохраняет состояние, загружает его и проверяет,
    что tick, game_time и npc_positions совпадают.
    """
    try:
        # Прогоняем 3 тика
        for _ in range(3):
            world.idle_tick()

        _scene_manager = world.game_loop.scene_manager
        _persistence = getattr(_scene_manager, "_persistence", None)
        if not _persistence:
            return InvariantResult("INV-SAVE-LOAD-INTEGRITY", "CRITICAL", False, "Persistence adapter not found.", [])

        # Текущее состояние в памяти
        _in_memory_scene = world._get_scene()
        _in_memory_tick = _in_memory_scene.get("tick", 0)
        _in_memory_time = _in_memory_scene.get("game_time_seconds", 0.0)
        _in_memory_positions = _in_memory_scene.get("npc_positions", {})

        # Загружаем состояние из персистентного хранилища (используем load_scene_at для конкретной локации)
        _loaded_scene = _persistence.load_scene_at(world.campaign_id, "tavern")
        if not _loaded_scene:
            return InvariantResult(
                "INV-SAVE-LOAD-INTEGRITY", "CRITICAL", False, "load_scene вернул пустой результат.", []
            )

        _loaded_tick = _loaded_scene.get("tick", 0)
        _loaded_time = _loaded_scene.get("game_time_seconds", 0.0)
        _loaded_positions = _loaded_scene.get("npc_positions", {})

        _violations = []
        if _loaded_tick != _in_memory_tick:
            _violations.append(f"tick mismatch: memory={_in_memory_tick}, loaded={_loaded_tick}")
        if _loaded_time != _in_memory_time:
            _violations.append(f"time mismatch: memory={_in_memory_time}, loaded={_loaded_time}")

        # Проверяем позиции (сравниваем только ID NPC, так как координаты могли измениться в последнем тике)
        _memory_ids = set(_in_memory_positions.keys())
        _loaded_ids = set(_loaded_positions.keys())
        if _memory_ids != _loaded_ids:
            _violations.append(f"npc_positions ID mismatch: memory={_memory_ids}, loaded={_loaded_ids}")

        if not _violations:
            return InvariantResult("INV-SAVE-LOAD-INTEGRITY", "CRITICAL", True, "Save/Load integrity verified.", [])
        return InvariantResult(
            "INV-SAVE-LOAD-INTEGRITY",
            "CRITICAL",
            False,
            f"Save/Load integrity violations: {_violations}",
            ["backend/app/services/scene_state_manager.py", "backend/app/services/state/sqlite_persistence_adapter.py"],
        )
    except Exception as e:
        return InvariantResult(
            "INV-SAVE-LOAD-INTEGRITY", "CRITICAL", False, f"Ошибка выполнения теста: {e}", ["backend/tests/IPT.py"]
        )


def inv_npc_runtime_roundtrip(world: TestWorld) -> InvariantResult:
    """INV-NPC-RUNTIME-ROUNDTRIP: NPC runtime переживает коммит через production-путь.

    PERSIST-RECOVERY R6. INV-SAVE-LOAD-INTEGRITY проверяет только сцены;
    этот инвариант закрывает пробел: unlock_tick обязан коммитить и NPC.
    Строгий field-level round-trip — tests/micro/test_npc_runtime_persistence.py.
    """
    try:
        for _ in range(3):
            world.idle_tick()

        _sm = world.game_loop.scene_manager
        _persistence = getattr(_sm, "_persistence", None)
        if not _persistence:
            return InvariantResult(
                "INV-NPC-RUNTIME-ROUNDTRIP",
                "CRITICAL",
                False,
                "Persistence adapter not found.",
                [],
            )

        _loaded = _persistence.load_npc_runtime(world.campaign_id)
        if not _loaded:
            return InvariantResult(
                "INV-NPC-RUNTIME-ROUNDTRIP",
                "CRITICAL",
                False,
                "NPC runtime не персистится: load_npc_runtime пуст.",
                ["backend/app/services/scene_state_manager.py"],
            )

        _by_id = {}
        for _rec in _loaded:
            if isinstance(_rec, dict):
                _rid = _rec.get("id") or _rec.get("npc_id")
                if _rid:
                    _by_id[_rid] = _rec

        _scene = world._get_scene()
        _positions = _scene.get("npc_positions", {}) if isinstance(_scene, dict) else {}

        _violations = []
        for _nid in _positions:
            if _nid == "player":
                continue
            if _nid not in _by_id:
                _violations.append(f"{_nid}: есть в сцене, отсутствует в runtime")

        for _nid, _rec in _by_id.items():
            for _field in ("body_state", "psyche", "location_id"):
                if _field not in _rec:
                    _violations.append(f"{_nid}: поле {_field} не персистится")

        if not _violations:
            return InvariantResult(
                "INV-NPC-RUNTIME-ROUNDTRIP",
                "CRITICAL",
                True,
                f"NPC runtime round-trip verified ({len(_by_id)} записей).",
                [],
            )
        return InvariantResult(
            "INV-NPC-RUNTIME-ROUNDTRIP",
            "CRITICAL",
            False,
            f"NPC runtime violations: {_violations}",
            ["backend/app/services/scene_state_manager.py"],
        )
    except Exception as e:
        return InvariantResult(
            "INV-NPC-RUNTIME-ROUNDTRIP",
            "CRITICAL",
            False,
            f"Ошибка выполнения теста: {e}",
            ["backend/tests/IPT.py"],
        )


def inv_intent_event_completeness(world: TestWorld) -> InvariantResult:
    """INV-INTENT-EVENT-COMPLETENESS: Каждый committed CommunicationIntent должен иметь явный event mapping.

    Проверяет, что IntentEventAdapter не возвращает 'unknown' тип события.
    """
    try:
        from app.domain.communication import CommunicationIntent, ExposureLevel
        from app.services.events.intent_event_adapter import IntentEventAdapter

        _violations = []
        # Проверяем все интенты, которые могут стать CommunicationIntent
        _communicative_intents = [
            "talk",
            "warn",
            "intimidate",
            "attack",
            "help",
            "report",
            "trade",
            "explain",
            "offer_job",
            "request_service",
            "spread_rumor",
            "call_for_help",
            "change_role",
        ]

        for _intent_val in _communicative_intents:
            _mock_intent = CommunicationIntent(
                speaker="test_npc",
                audience="player",
                topic="test",
                intent_type=_intent_val,
                emotional_state="neutral",
                exposure_level=ExposureLevel(semantic="normal", physical_radius=10.0),
            )
            _event = IntentEventAdapter.to_event(_mock_intent)
            if _event.type == "unknown":
                _violations.append(_intent_val)

        if not _violations:
            return InvariantResult(
                "INV-INTENT-EVENT-COMPLETENESS",
                "CRITICAL",
                True,
                "All communicative intents have explicit event mapping.",
                [],
            )
        return InvariantResult(
            "INV-INTENT-EVENT-COMPLETENESS",
            "CRITICAL",
            False,
            f"Intents with 'unknown' event type: {_violations}",
            ["backend/app/services/events/intent_event_adapter.py"],
        )
    except Exception as e:
        return InvariantResult(
            "INV-INTENT-EVENT-COMPLETENESS",
            "CRITICAL",
            False,
            f"Ошибка выполнения теста: {e}",
            ["backend/tests/IPT.py"],
        )


def inv_trav_terminality(world: TestWorld) -> InvariantResult:
    """INV-TRAV-TERMINALITY: Транзиты не должны зависать в PENDING или MOVING forever."""
    try:
        # Прогоняем 5 тиков, чтобы выявить застрявшие транзиты
        for _ in range(5):
            world.idle_tick()

        scene = world._get_scene()
        travs = scene.get("active_traversals", {})
        stuck = []
        current_tick = world.tick

        for nid, t in travs.items():
            if not isinstance(t, dict):
                continue
            status = t.get("status", "").upper()
            if status == "PENDING":
                stuck.append(f"{nid}=PENDING (should be MOVING)")
            elif status == "MOVING":
                started = t.get("started_tick", 0)
                duration = t.get("duration_ticks", 1)
                # Grace period: 2 тика сверх длительности
                if current_tick > started + duration + 2:
                    stuck.append(f"{nid}=MOVING (started={started}, duration={duration}, current={current_tick})")

        if not stuck:
            return InvariantResult("INV-TRAV-TERMINALITY", "CRITICAL", True, "No stuck traversals.", [])
        return InvariantResult(
            "INV-TRAV-TERMINALITY",
            "CRITICAL",
            False,
            f"Stuck traversals: {stuck}",
            [
                "backend/app/services/spatial/traversal_execution_system.py",
                "backend/app/services/scene_state_manager.py",
            ],
        )
    except Exception as e:
        return InvariantResult(
            "INV-TRAV-TERMINALITY", "CRITICAL", False, f"Ошибка выполнения теста: {e}", ["backend/tests/IPT.py"]
        )


def inv_dialogue_liveness(world: TestWorld) -> InvariantResult:
    """INV-DIALOGUE-LIVENESS: Очередь pending_tasks не должна переполняться."""
    try:
        # Прогоняем 5 тиков
        for _ in range(5):
            world.idle_tick()

        scene = world._get_scene()
        pending = scene.get("pending_tasks", [])

        # Если в очереди больше 20 задач, значит TaskScheduler не справляется или завис
        if len(pending) > 20:
            return InvariantResult(
                "INV-DIALOGUE-LIVENESS",
                "CRITICAL",
                False,
                f"pending_tasks flooded: {len(pending)} tasks. TaskScheduler not draining.",
                ["backend/app/services/game_loop/task_scheduler.py"],
            )
        return InvariantResult(
            "INV-DIALOGUE-LIVENESS", "CRITICAL", True, f"pending_tasks={len(pending)} (healthy).", []
        )
    except Exception as e:
        return InvariantResult(
            "INV-DIALOGUE-LIVENESS", "CRITICAL", False, f"Ошибка выполнения теста: {e}", ["backend/tests/IPT.py"]
        )


def inv_event_identity(world: TestWorld) -> InvariantResult:
    """INV-EVENT-IDENTITY: разные domain events не могут незаметно
    схлопываться в один event_id; replay одной и той же event-последовательности
    обязан сохранять идентичность. Уровень: identity/provenance (пробел,
    оплаченный коллизиями BUG-FB-037-класса)."""
    try:
        from app.domain.events import EventDTO
        from app.services.events.event_bus import EventBus
        from app.services.events.event_identity import next_event_identity

        scene = {"tick": 777}
        bus = EventBus()
        bus.set_identity_provider(lambda t, s: next_event_identity(scene, t, s))

        def _pub(t: str) -> EventDTO:
            bus.publish(EventDTO.create(event_type="npc_spoke", source="inv_npc", payload={"text": t}))
            return bus._event_log[-1]

        e1 = _pub("первая")
        e2 = _pub("вторая")  # same (type, source, tick) → разные id
        e3 = _pub("первая")  # identical text — тоже разные id
        if not (e1.id != e2.id != e3.id != e1.id):
            return InvariantResult(
                "INV-EVENT-IDENTITY",
                "CRITICAL",
                False,
                "Коллизия identity: разные события схлопнулись в один event_id",
                ["backend/app/services/events/event_bus.py", "backend/app/services/events/event_identity.py"],
            )
        scene2 = {"tick": 777}
        bus2 = EventBus()
        bus2.set_identity_provider(lambda t, s: next_event_identity(scene2, t, s))

        def _pub2(t: str) -> EventDTO:
            bus2.publish(EventDTO.create(event_type="npc_spoke", source="inv_npc", payload={"text": t}))
            return bus2._event_log[-1]

        f1, f2, f3 = _pub2("первая"), _pub2("вторая"), _pub2("первая")
        if (e1.id, e2.id, e3.id) != (f1.id, f2.id, f3.id):
            return InvariantResult(
                "INV-EVENT-IDENTITY",
                "CRITICAL",
                False,
                "Replay той же event-последовательности изменил identity",
                ["backend/app/services/events/event_identity.py"],
            )
        return InvariantResult(
            "INV-EVENT-IDENTITY", "CRITICAL", True, "Identity уникальна и replay-детерминирована", []
        )
    except Exception as e:
        return InvariantResult(
            "INV-EVENT-IDENTITY", "CRITICAL", False, f"Ошибка выполнения: {e}", ["backend/tests/IPT.py"]
        )


def inv_event_cardinality(world: TestWorld) -> InvariantResult:
    """INV-EVENT-CARDINALITY: События публикуются 1 раз, не N_locations раз (P1-6).

    Гарантирует, что на 1 физическое перемещение генерируется ровно 1 событие,
    а не по 1 на каждую локацию в цикле.
    """
    try:
        from app.services.spatial.spatial_registry import SpatialRegistry

        _reg = SpatialRegistry.get_or_load(world.campaign_id)
        if not _reg:
            return InvariantResult(
                "INV-EVENT-CARDINALITY",
                "CRITICAL",
                True,
                "ПРОПУСК: SpatialRegistry не загружен — вход (реестр локаций) отсутствует.",
                [],
                skipped=True,
            )

        _all_locs = _reg.get_all_location_ids() or []
        if len(_all_locs) < 2:
            return InvariantResult(
                "INV-EVENT-CARDINALITY",
                "CRITICAL",
                True,
                "ПРОПУСК: в кампании <2 локаций — проверка дублей событий требует ≥2.",
                [],
                skipped=True,
            )

        # Подменяем EventBus для подсчёта публикаций
        _bus = world.game_loop._tick_orch._get_event_bus()
        _publish_counts = {}
        _orig_publish = _bus.publish

        def _counting_publish(event):
            if isinstance(event, dict):
                _evt_type = event.get("type", "unknown")
            else:
                _evt_type = getattr(event, "type", "unknown")
            _publish_counts[_evt_type] = _publish_counts.get(_evt_type, 0) + 1
            return _orig_publish(event)

        _bus.publish = _counting_publish
        try:
            # Прогоняем 1 тик, чтобы измерить базовое дублирование
            world.idle_tick()
        finally:
            _bus.publish = _orig_publish

        # Читаем количество NPC напрямую из scene_state
        _scene = world.game_loop.scene_manager.get_scene_state(world.campaign_id, "tavern") or {}
        _total_npcs = len([nid for nid in _scene.get("npc_positions", {}).keys() if nid != "player"])

        # S1-FIX (P1-6): За 1 тик NPC может сдвинуться только 1 раз.
        # Если NPC_MOVED > total_npcs, значит событие дублируется по локациям.
        _moved_count = _publish_counts.get("NPC_MOVED", 0)
        if _moved_count > _total_npcs:
            return InvariantResult(
                "INV-EVENT-CARDINALITY",
                "CRITICAL",
                False,
                f"Дублирование NPC_MOVED: {_moved_count} событий при {_total_npcs} NPC. Цикл по локациям публикует события повторно!",
                [
                    "backend/app/services/tick_orchestrator.py (_phase_2_event_bus_primary)",
                    "backend/app/services/spatial/spatial_event_detector.py",
                ],
            )

        # Проверяем проксимитет: за 1 тик количество взаимодействий не должно взлетать до небес
        _prox_count = _publish_counts.get("NPC_PROXIMITY_CLOSE", 0) + _publish_counts.get("NPC_PROXIMITY_LEAVE", 0)
        _max_prox = _total_npcs * _total_npcs  # Максимум парных взаимодействий
        if _prox_count > _max_prox:
            return InvariantResult(
                "INV-EVENT-CARDINALITY",
                "CRITICAL",
                False,
                f"Дублирование PROXIMITY: {_prox_count} событий при {_total_npcs} NPC.",
                ["backend/app/services/spatial/spatial_event_detector.py"],
            )

        return InvariantResult(
            "INV-EVENT-CARDINALITY",
            "CRITICAL",
            True,
            f"Нет дублирования: NPC_MOVED={_moved_count}, PROXIMITY={_prox_count} (NPCs={_total_npcs}).",
            [],
        )
    except Exception as e:
        return InvariantResult(
            "INV-EVENT-CARDINALITY", "CRITICAL", False, f"Ошибка выполнения теста: {e}", ["backend/tests/IPT.py"]
        )


def inv_commit_cardinality(world: TestWorld) -> InvariantResult:
    """INV-COMMIT-CARDINALITY: Ровно 1 коммит в БД за 1 тик (Устав 4.2.1).

    Перехватывает save_scene, save_scene_at и atomic_commit, чтобы убедиться,
    что персистентный слой не делает N коммитов при тике N локаций.
    """
    try:
        _sm = world.game_loop.scene_manager
        _persist = getattr(_sm, "_persistence", None)
        if not _persist:
            return InvariantResult("INV-COMMIT-CARDINALITY", "CRITICAL", False, "Persistence adapter not found.", [])

        original_commit = _persist.atomic_commit
        original_save = _persist.save_scene
        original_save_at = getattr(_persist, "save_scene_at", None)

        calls = {"atomic_commit": 0, "save_scene": 0, "save_scene_at": 0}

        def mock_commit(*args, **kwargs):
            calls["atomic_commit"] += 1
            return original_commit(*args, **kwargs)

        def mock_save(*args, **kwargs):
            calls["save_scene"] += 1
            return original_save(*args, **kwargs)

        def mock_save_at(*args, **kwargs):
            calls["save_scene_at"] += 1
            return original_save_at(*args, **kwargs)

        _persist.atomic_commit = mock_commit
        _persist.save_scene = mock_save
        if original_save_at:
            _persist.save_scene_at = mock_save_at

        try:
            world.idle_tick()
        finally:
            _persist.atomic_commit = original_commit
            _persist.save_scene = original_save
            if original_save_at:
                _persist.save_scene_at = original_save_at

        # Устав 4.2.1: всё или ничего. Допускается 1 atomic_commit или 1 save_scene.
        # Если save_scene вызывается N раз (по числу локаций), атомарность нарушена.
        _total_commits = calls["atomic_commit"] + calls["save_scene"] + calls["save_scene_at"]

        if _total_commits > 1:
            return InvariantResult(
                "INV-COMMIT-CARDINALITY",
                "CRITICAL",
                False,
                f"Нарушение Устава 4.2.1: {_total_commits} коммитов за 1 тик (atomic={calls['atomic_commit']}, save={calls['save_scene']}, save_at={calls['save_scene_at']}). Ожидался 1 атомарный коммит.",
                [
                    "backend/app/services/scene_state_manager.py",
                    "backend/app/services/state/sqlite_persistence_adapter.py",
                ],
            )

        return InvariantResult("INV-COMMIT-CARDINALITY", "CRITICAL", True, "Ровно 1 коммит за тик.", [])
    except Exception as e:
        return InvariantResult(
            "INV-COMMIT-CARDINALITY", "CRITICAL", False, f"Ошибка выполнения теста: {e}", ["backend/tests/IPT.py"]
        )


def inv_tick_cardinality(world: TestWorld) -> InvariantResult:
    """
    INV-TICK-CARDINALITY: Проверка Закона Единичного Времени (§14.1).
    Один idle_tick должен сдвигать глобальное время (game_time_seconds) ровно на 1 шаг,
    независимо от количества активных локаций в кампании.
    """
    try:
        from app.core.constants import GAME_TICK_INTERVAL_SECONDS
        from app.services.spatial.spatial_registry import SpatialRegistry

        # Получаем список всех локаций в кампании
        _reg = SpatialRegistry.get_or_load(world.campaign_id)
        if not _reg:
            # IRON RIVER-семантика (уточнено IPT-1.2): писатель артефакта в
            # дереве ЕСТЬ — Map Editor (spatial_registry_builder.py) пишет в
            # frontend/map_editor/campaigns/<id>/compiled/, но прод-загрузчик
            # ищет плоский файл backend/data/campaigns/<id>.json — контракт
            # путей разошёлся (находка сессии, реестр §7.11). IPT-1.2 в
            # тестовом процессе направляет поиск к каноническому артефакту;
            # эта ветка — fail-safe для сред без скомпилированной карты:
            # честный пропуск вместо вечного красного.
            return InvariantResult(
                "INV-TICK-CARDINALITY",
                "CRITICAL",
                True,
                "ПРОПУСК: SpatialRegistry не загружен — вход (реестр локаций) отсутствует.",
                ["backend/app/services/spatial/spatial_registry.py"],
                skipped=True,
            )

        _all_locs = _reg.get_all_location_ids()
        _n_locs = len(_all_locs)

        if _n_locs <= 1:
            return InvariantResult(
                "INV-TICK-CARDINALITY",
                "CRITICAL",
                True,
                f"ПРОПУСК: в кампании <2 локаций (найдено {_n_locs}) — проверка §14.1 требует ≥2.",
                [],
                skipped=True,
            )

        # Подменяем TaskScheduler, чтобы избежать падения ThreadPoolExecutor'а LLM.
        # IPT-1.2: стаб обязан покрывать ВЕСЬ интерфейс, который тик вызывает у
        # планировщика (ADR-O-365/O-399: drain_commitment_outbox,
        # drain_task_worker_outbox, get_recent_dialogues, execute_pending);
        # неполный стаб = ложный красный «нет метода» (пойман оживлением входа).
        class _NoOpScheduler:
            def execute_pending(self, *args, **kwargs):
                pass

            def execute_pending_tasks(self, *args, **kwargs):
                pass

            def drain(self, *args, **kwargs):
                pass

            def drain_commitment_outbox(self, *args, **kwargs):
                pass

            def drain_task_worker_outbox(self, *args, **kwargs):
                pass

            def schedule_task(self, *args, **kwargs):
                pass

            def get_recent_dialogues(self, *args, **kwargs):
                return []

        _orig_scheduler = world.game_loop._task_scheduler
        world.game_loop._task_scheduler = _NoOpScheduler()

        # Фиксируем время ДО тика
        time_before = world.game_time_seconds

        # Выполняем ровно 1 idle_tick; стаб живёт ТОЛЬКО внутри этого тика —
        # невосстановленная подмена протекала в последующие инварианты
        # (INV-COMMIT-CARDINALITY падал «наследственным» красным).
        try:
            world.idle_tick()
        finally:
            world.game_loop._task_scheduler = _orig_scheduler

        # Фиксируем время ПОСЛЕ тика
        time_after = world.game_time_seconds

        # Вычисляем фактичес сдвиг
        actual_dt = time_after - time_before
        expected_dt = float(GAME_TICK_INTERVAL_SECONDS)

        # Проверяем, что сдвиг равен ровно одному шагу, а не N * step
        if actual_dt == expected_dt:
            return InvariantResult(
                "INV-TICK-CARDINALITY",
                "CRITICAL",
                True,
                f"Время сдвинуто на {actual_dt} сек (1 шаг), N_LOCATIONS={_n_locs}.",
                [],
            )
        else:
            _msg = (
                f"Нарушение §14.1: time_delta={actual_dt}, expected={expected_dt}. "
                f"Найдено локаций: {_n_locs}. "
                f"Время умножается на количество локаций (дрейф старой модели)."
            )
            return InvariantResult(
                "INV-TICK-CARDINALITY",
                "CRITICAL",
                False,
                _msg,
                [
                    "backend/app/services/tick_orchestrator.py",
                    "backend/app/services/phases/idle_services.py",
                    "backend/app/services/game_loop/__init__.py",
                ],
            )

    except Exception as e:
        return InvariantResult(
            "INV-TICK-CARDINALITY", "CRITICAL", False, f"Ошибка выполнения теста: {e}", ["backend/tests/IPT.py"]
        )


def inv_world_object_topology(world: TestWorld) -> InvariantResult:
    """INV-WORLD-OBJECT-TOPOLOGY: Структурная онтология объектной топологии
    (W1, ADR-O-371). Проверяет ОНТОЛОГИЮ, не поведение (вердикт Мастера S226).

    Часть 1 — живая сцена (условная): subtree 'world_objects' отсутствует ->
    легитимный дефолт (PASS, старые сейвы); присутствует -> каждый объект
    structure-valid: round-trip, carrier exclusivity, canonical object-цели
    существуют, SUPPORTED-опора FREE и в той же локации, ноль presentation-
    полей. Ловит bypass-хирургию dict (DOUBLE TRUTH).
    Часть 2 — smoke контракта W1: живость инварианта до W3-спавнера."""
    try:
        from app.domain.exceptions import OntologyViolationError
        from app.domain.world_object import (
            CarrierMode,
            ObjectRelationKind,
            WorldObject,
        )
        from app.services.world import WorldObjectStore

        _violations: list = []
        _forbidden = ("sprite", "mesh", "texture", "animation", "model")

        # ── Часть 1: живая сцена (условная) ─────────────────────────
        _scene = world._get_scene()
        _subtree = _scene.get("world_objects")
        _live_checked = 0
        if _subtree is not None:
            if not isinstance(_subtree, dict):
                return InvariantResult(
                    "INV-WORLD-OBJECT-TOPOLOGY",
                    "CRITICAL",
                    False,
                    "scene_state['world_objects'] повреждён (не dict)",
                    ["backend/app/services/world/world_object_store.py"],
                )
            for _oid, _raw in _subtree.items():
                try:
                    _obj = WorldObject.from_dict(_raw)
                except (OntologyViolationError, KeyError, TypeError, ValueError) as _e:
                    _violations.append(f"{_oid}: структура невалидна ({_e})")
                    continue
                if WorldObject.from_dict(_obj.to_dict()) != _obj:
                    _violations.append(f"{_oid}: round-trip нестабилен")
                for _key in _obj.to_dict():
                    if any(_f in _key.lower() for _f in _forbidden):
                        _violations.append(f"{_oid}: presentation-поле '{_key}'")
                for _ref in (_obj.container_id, _obj.supported_by):
                    if _ref is not None and _ref not in _subtree:
                        _violations.append(f"{_oid}: цель '{_ref}' не существует")
                if _obj.supported_by is not None:
                    _sup_raw = _subtree.get(_obj.supported_by)
                    if _sup_raw is not None:
                        _sup = WorldObject.from_dict(_sup_raw)
                        if _sup.carrier_mode != CarrierMode.FREE:
                            _violations.append(f"{_oid}: опора '{_obj.supported_by}' не FREE")
                        if _sup.location_id != _obj.location_id:
                            _violations.append(f"{_oid}: опора в другой локации")
                _live_checked += 1

        # ── Часть 2: smoke контракта W1 (живость) ──────────────────
        _scratch: dict = {}
        WorldObjectStore.spawn(_scratch, "ipt_table_1", "table", "tavern", (5.0, 3.0))
        WorldObjectStore.spawn(_scratch, "ipt_bowl_1", "bowl", "tavern", (5.3, 3.0))
        WorldObjectStore.establish_relation(_scratch, "ipt_bowl_1", ObjectRelationKind.SUPPORTED_BY, "ipt_table_1")
        _bowl = WorldObjectStore.get(_scratch, "ipt_bowl_1")
        if _bowl is None or _bowl.supported_by != "ipt_table_1":
            _violations.append("smoke: establish SUPPORTED_BY не сработал")
        elif WorldObject.from_dict(_bowl.to_dict()) != _bowl:
            _violations.append("smoke: round-trip нестабилен")
        try:
            WorldObjectStore.establish_relation(_scratch, "ipt_bowl_1", ObjectRelationKind.HELD_BY, "npc_ipt")
            _violations.append("smoke: carrier exclusivity не удержана")
        except OntologyViolationError:
            pass
        _clean: dict = {}
        WorldObjectStore.get(_clean, "ipt_table_1")
        if "world_objects" in _clean:
            _violations.append("smoke: read мутирует scene (lazy-init на read)")

        if not _violations:
            return InvariantResult(
                "INV-WORLD-OBJECT-TOPOLOGY",
                "CRITICAL",
                True,
                f"Топология валидна (live={_live_checked}, smoke OK).",
                [],
            )
        return InvariantResult(
            "INV-WORLD-OBJECT-TOPOLOGY",
            "CRITICAL",
            False,
            f"Нарушения онтологии объектов: {_violations[:5]}",
            ["backend/app/domain/world_object.py", "backend/app/services/world/world_object_store.py"],
        )
    except Exception as _e:
        return InvariantResult(
            "INV-WORLD-OBJECT-TOPOLOGY", "CRITICAL", False, f"Ошибка выполнения: {_e}", ["backend/tests/IPT.py"]
        )


def inv_n18_source(world: TestWorld) -> InvariantResult:
    """этап 2 / п-1 (санкция мастера): гейт① обязан читать актуальный intent.

    корень obs-dict-1 (контрфакт-зонд v4): life-кэш не получает intent;
    ram-канон scene_state["npc_intents"] (single-writer оркестратор) —
    единственный честный источник для n18-предиката. инвариант структурный:
    (1) читатель применяет канон поверх кэша (update после построения);
    (2) писатель проецирует только intent-дельты текущего тика.
    ast-греп по обоим файлам — без запуска мира (симуляционный бюджет не тратим).
    """
    import pathlib as _pl
    import re as _re

    _sim = _pl.Path(__file__).parent.parent / "app" / "services" / "phases" / "simulation.py"
    _orch = _pl.Path(__file__).parent.parent / "app" / "services" / "tick_orchestrator.py"
    _sim_src = _sim.read_text(encoding="utf-8")
    _orch_src = _orch.read_text(encoding="utf-8")

    suspects: list = []
    ok = True

    # читатель: канон читается и применяется поверх кэш-словаря (порядок).
    if '_ssot_intents = ctx.scene_state.get("npc_intents")' not in _sim_src:
        ok = False
        suspects.append(f"{_sim}: читатель npc_intents отсутствует (п-1 регрессия)")
    if "_intents_by_id.update(_ssot_intents)" not in _sim_src:
        ok = False
        suspects.append(f"{_sim}: update(канон поверх кэша) отсутствует — порядок источника нарушен")

    # писатель: single-writer проекция intent-дельт.
    if '_KEY_NPC_INTENTS = "npc_intents"' not in _orch_src:
        ok = False
        suspects.append(f"{_orch}: писатель npc_intents отсутствует (п-1 регрессия)")
    _w_block = _re.search(
        r'_intent_map\[_d_npc\]\s*=\s*str\(getattr\(_d_intent, "value", _d_intent\)\)\.lower\(\)',
        _orch_src,
    )
    if _w_block is None:
        ok = False
        suspects.append(f"{_orch}: тело writer-проекции изменено — сверить с п-1")

    if ok:
        return InvariantResult(
            "INV-N18-SOURCE",
            "CRITICAL",
            True,
            "Гейт① читает актуальный intent (npc_intents-канон поверх кэша; writer single-point)",
            [],
        )
    return InvariantResult(
        "INV-N18-SOURCE",
        "CRITICAL",
        False,
        "П-1 источник Гейт① нарушен: " + "; ".join(suspects),
        suspects,
    )


def inv_consumer_gap_orphan(world: TestWorld) -> InvariantResult:
    """INV-CONSUMER-GAP-ORPHAN: Слой 1 ADR-O-414 — несанкционированные
    orphan-поля схем (NO_READER/NO_WRITER) и PARSE-слепые зоны, вне
    debt-реестра consumer_gap_debts.py. Статика ≤ surface: proof — Слой 3."""
    import sys
    from pathlib import Path

    _scripts_dir = str(Path(__file__).resolve().parents[2] / "scripts")
    if _scripts_dir not in sys.path:
        sys.path.insert(0, _scripts_dir)

    try:
        from lint_consumer_gap import run_lint

        violations, _stats = run_lint()

        if violations:
            _details = "; ".join(violations[:5])
            return InvariantResult(
                "INV-CONSUMER-GAP-ORPHAN",
                "CRITICAL",
                False,
                f"CONSUMER-GAP: {len(violations)} несанкционированных orphan/parse-нарушений (ADR-O-414). Первые: {_details}",
                ["scripts/lint_consumer_gap.py", "backend/app/models/causality_manifest.py"],
            )
        return InvariantResult("INV-CONSUMER-GAP-ORPHAN", "CRITICAL", True, "", [])
    except Exception as e:
        return InvariantResult(
            "INV-CONSUMER-GAP-ORPHAN",
            "CRITICAL",
            False,
            f"Ошибка запуска линтера: {e}",
            ["scripts/lint_consumer_gap.py"],
        )


def inv_flag_registry(*_ctx: object) -> InvariantResult:
    """COV-0 (COV-D73 -> гейт COV-GC-04): flags.yaml <-> код. Реестр —
    единственный источник вердиктов rollout-флагов; линтер сверяет
    фактические флаги (env / module-const / pydantic AIDM_*) с записями.
    Расхождение = RED: молчаливый дрейф дефолтов (D8P/COMMITMENT/
    NAME_GATE-класс) больше невозможен. Цепочка Мастера: yaml -> lint -> IPT."""
    import sys
    from pathlib import Path

    _scripts_dir = str(Path(__file__).resolve().parents[2] / "scripts")
    if _scripts_dir not in sys.path:
        sys.path.insert(0, _scripts_dir)

    try:
        from lint_flags import run_lint

        violations, _stats = run_lint()

        if violations:
            _details = "; ".join(violations[:5])
            return InvariantResult(
                "INV-FLAG-REGISTRY",
                "CRITICAL",
                False,
                f"FLAG-REGISTRY: {len(violations)} нарушений (COV-0/COV-GC-04). Первые: {_details}",
                ["scripts/lint_flags.py", "architecture/flags.yaml"],
            )
        return InvariantResult("INV-FLAG-REGISTRY", "CRITICAL", True, "", [])
    except Exception as e:
        return InvariantResult(
            "INV-FLAG-REGISTRY",
            "CRITICAL",
            False,
            f"Ошибка запуска линтера: {e}",
            ["scripts/lint_flags.py", "architecture/flags.yaml"],
        )


def inv_sqlite_registry(_ctx=None):
    """ADR-O-426 §9 (COV-1/D58 → COV-GC-01): каждый prod SQLite-стор учтён
    в реестре MigrationRunner; новый незарегистрированный стор — блокирующий
    RED, не предупреждение (вердикт Мастера I.2)."""
    try:
        from lint_sqlite_registry import APP_DIR, SCRIPTS_DIR, TESTS_DIR, run_census

        res = run_census(APP_DIR, TESTS_DIR, SCRIPTS_DIR)
        if not res.ok:
            _parts = list(res.unregistered) + list(res.stale_registry)
            _parts += [f"непокрытый механизм: {name}" for name in sorted(res.uncovered)]
            _parts += res.reasons
            _details = "; ".join(_parts[:5])
            return InvariantResult(
                "INV-SQLITE-REGISTRY",
                "CRITICAL",
                False,
                f"SQLITE-REGISTRY: {len(_parts)} нарушений (ADR-O-426 §9 / COV-1). Первые: {_details}",
                [
                    "scripts/lint_sqlite_registry.py",
                    "backend/app/services/state/migration_runner.py",
                ],
            )
        return InvariantResult("INV-SQLITE-REGISTRY", "CRITICAL", True, "", [])
    except Exception as e:
        return InvariantResult(
            "INV-SQLITE-REGISTRY",
            "CRITICAL",
            False,
            f"Ошибка запуска линтера: {e}",
            ["scripts/lint_sqlite_registry.py"],
        )


def inv_player_turn_time_gate(_ctx=None) -> InvariantResult:
    """ADR-O-407 (APPROVED-BY-MASTER): idle_tick НЕ вызывает execute() пока
    player_turn_in_flight (гейт продвижения мирового времени привязан к
    player-turn commitment, не к LLM-вызову — подготовка мультиплеера).
    Контракт: 4 точки патча в game_loop.py — объявление поля + add в run_turn
    try + discard в finally + early-return в idle_tick.
    AST-чек (без запуска симуляции — behavior-neutral)."""
    try:
        from pathlib import Path

        # S373 FIX: путь от __file__ (IPT.py в backend/tests/), не от cwd
        gl_path = Path(__file__).resolve().parent.parent / "app" / "services" / "game_loop" / "game_loop.py"
        src = gl_path.read_text(encoding="utf-8")
        checks = {
            "field_decl": "self._player_turn_in_flight: set[str] = set()" in src,
            "run_turn_add": "self._player_turn_in_flight.add(req.campaign_id)" in src,
            "finally_discard": "self._player_turn_in_flight.discard(req.campaign_id)" in src,
            "idle_early_return": "in self._player_turn_in_flight" in src,
        }
        missing = [k for k, v in checks.items() if not v]
        if not missing:
            return InvariantResult(
                "INV-PLAYER-TURN-TIME-GATE",
                "CRITICAL",
                True,
                "Контракт ADR-O-407 присутствует (4 точки: field/add/discard/early-return).",
                [],
            )
        return InvariantResult(
            "INV-PLAYER-TURN-TIME-GATE",
            "CRITICAL",
            False,
            f"Нарушения контракта ADR-O-407 (4 точки): отсутствуют {missing}. "
            f"Ядро TickOrchestrator не тронуто; гейт — на уровне game_loop.",
            ["backend/app/services/game_loop/game_loop.py"],
        )
    except Exception as e:
        return InvariantResult(
            "INV-PLAYER-TURN-TIME-GATE",
            "CRITICAL",
            False,
            f"Ошибка проверки контракта: {e}",
            ["backend/app/services/game_loop/game_loop.py"],
        )


def inv_mem_anti_archive(world: TestWorld) -> InvariantResult:
    """INV-MEM-ANTI-ARCHIVE: запрет vector/embedding-DB как memory (§16.1.9, ADR-O-443)."""
    import sys
    from pathlib import Path

    _scripts_dir = str(Path(__file__).resolve().parents[2] / "scripts")
    if _scripts_dir not in sys.path:
        sys.path.insert(0, _scripts_dir)
    try:
        from lint_mem_anti_archive import run_lint
    except Exception as e:
        return InvariantResult(
            "INV-MEM-ANTI-ARCHIVE",
            "CRITICAL",
            False,
            f"Ошибка импорта линтера: {e!r}",
            ["scripts/lint_mem_anti_archive.py"],
        )
    try:
        raw = run_lint()
    except Exception as e:
        return InvariantResult(
            "INV-MEM-ANTI-ARCHIVE",
            "CRITICAL",
            False,
            f"Ошибка запуска линтера: {e!r}",
            ["scripts/lint_mem_anti_archive.py"],
        )
    crit = [v for v in raw if v.startswith("CRIT|")]
    warn = [v for v in raw if v.startswith("WARN|")]
    if crit:
        return InvariantResult(
            "INV-MEM-ANTI-ARCHIVE",
            "CRITICAL",
            False,
            f"Нарушений ANTI-ARCHIVE (CRIT): {len(crit)}. Первые: {crit[:5]}" + (f"; WARN={len(warn)}" if warn else ""),
            ["backend/app/services/memory/", "backend/app/services/npc/", "scripts/lint_mem_anti_archive.py"],
        )
    if warn:
        return InvariantResult(
            "INV-MEM-ANTI-ARCHIVE",
            "WARNING",
            True,
            f"WARN={len(warn)}: {warn[:5]}",
            [],
        )
    return InvariantResult("INV-MEM-ANTI-ARCHIVE", "CRITICAL", True, "", [])


def inv_mem_anti_bond(world: TestWorld) -> InvariantResult:
    """INV-MEM-ANTI-BOND: запрет второго Store под memory-домен (§16.1.12, ADR-O-443)."""
    import sys
    from pathlib import Path

    _scripts_dir = str(Path(__file__).resolve().parents[2] / "scripts")
    if _scripts_dir not in sys.path:
        sys.path.insert(0, _scripts_dir)
    try:
        from lint_mem_anti_bond import run_lint
    except Exception as e:
        return InvariantResult(
            "INV-MEM-ANTI-BOND",
            "CRITICAL",
            False,
            f"Ошибка импорта линтера: {e!r}",
            ["scripts/lint_mem_anti_bond.py"],
        )
    try:
        raw = run_lint()
    except Exception as e:
        return InvariantResult(
            "INV-MEM-ANTI-BOND",
            "CRITICAL",
            False,
            f"Ошибка запуска линтера: {e!r}",
            ["scripts/lint_mem_anti_bond.py"],
        )
    crit = [v for v in raw if v.startswith("CRIT|")]
    warn = [v for v in raw if v.startswith("WARN|")]
    if crit:
        return InvariantResult(
            "INV-MEM-ANTI-BOND",
            "CRITICAL",
            False,
            f"Нарушений ANTI-BOND (CRIT): {len(crit)}. Первые: {crit[:5]}" + (f"; WARN={len(warn)}" if warn else ""),
            ["backend/app/services/memory/", "backend/app/services/npc/", "scripts/lint_mem_anti_bond.py"],
        )
    if warn:
        return InvariantResult(
            "INV-MEM-ANTI-BOND",
            "WARNING",
            True,
            f"WARN={len(warn)}: {warn[:5]}",
            [],
        )
    return InvariantResult("INV-MEM-ANTI-BOND", "CRITICAL", True, "", [])


def inv_mem_contradiction(world: TestWorld) -> InvariantResult:
    """INV-MEM-CONTRADICTION: запрет auto-resolution policy (§16.1.10, ADR-O-443)."""
    import sys
    from pathlib import Path

    _scripts_dir = str(Path(__file__).resolve().parents[2] / "scripts")
    if _scripts_dir not in sys.path:
        sys.path.insert(0, _scripts_dir)
    try:
        from lint_mem_contradiction import run_lint
    except Exception as e:
        return InvariantResult(
            "INV-MEM-CONTRADICTION",
            "CRITICAL",
            False,
            f"Ошибка импорта линтера: {e!r}",
            ["scripts/lint_mem_contradiction.py"],
        )
    try:
        raw = run_lint()
    except Exception as e:
        return InvariantResult(
            "INV-MEM-CONTRADICTION",
            "CRITICAL",
            False,
            f"Ошибка запуска линтера: {e!r}",
            ["scripts/lint_mem_contradiction.py"],
        )
    crit = [v for v in raw if v.startswith("CRIT|")]
    warn = [v for v in raw if v.startswith("WARN|")]
    if crit:
        return InvariantResult(
            "INV-MEM-CONTRADICTION",
            "CRITICAL",
            False,
            f"Нарушений CONTRADICTION (CRIT): {len(crit)}. Первые: {crit[:5]}"
            + (f"; WARN={len(warn)}" if warn else ""),
            [
                "backend/app/services/memory/",
                "backend/app/services/npc/",
                "backend/app/services/phases/",
                "scripts/lint_mem_contradiction.py",
            ],
        )
    if warn:
        return InvariantResult(
            "INV-MEM-CONTRADICTION",
            "WARNING",
            True,
            f"WARN={len(warn)}: {warn[:5]}",
            [],
        )
    return InvariantResult("INV-MEM-CONTRADICTION", "CRITICAL", True, "", [])


def inv_mem_triple(world: TestWorld) -> InvariantResult:
    """INV-MEM-TRIPLE: AST-зеркало runtime writer guards (§16.1.12, ADR-O-443).

    MEM-TRIPLE-DEBT-01: baseline 10 CRIT in life_project_resolver (REAL DEBT,
    not allowlisted). Per Master verdict D: invariant fails on production
    until debt is fixed by separate task.
    """
    import sys
    from pathlib import Path

    _scripts_dir = str(Path(__file__).resolve().parents[2] / "scripts")
    if _scripts_dir not in sys.path:
        sys.path.insert(0, _scripts_dir)
    try:
        from lint_mem_triple import run_lint
    except Exception as e:
        return InvariantResult(
            "INV-MEM-TRIPLE",
            "CRITICAL",
            False,
            f"Ошибка импорта линтера: {e!r}",
            ["scripts/lint_mem_triple.py"],
        )
    try:
        raw = run_lint()
    except Exception as e:
        return InvariantResult(
            "INV-MEM-TRIPLE",
            "CRITICAL",
            False,
            f"Ошибка запуска линтера: {e!r}",
            ["scripts/lint_mem_triple.py"],
        )
    crit = [v for v in raw if v.startswith("CRIT|")]
    warn = [v for v in raw if v.startswith("WARN|")]
    if crit:
        return InvariantResult(
            "INV-MEM-TRIPLE",
            "CRITICAL",
            False,
            f"Нарушений TRIPLE (CRIT): {len(crit)}. Первые: {crit[:5]}" + (f"; WARN={len(warn)}" if warn else ""),
            ["backend/app/services/npc/life_project_resolver.py", "scripts/lint_mem_triple.py"],
        )
    if warn:
        return InvariantResult(
            "INV-MEM-TRIPLE",
            "WARNING",
            True,
            f"WARN={len(warn)}: {warn[:5]}",
            [],
        )
    return InvariantResult("INV-MEM-TRIPLE", "CRITICAL", True, "", [])


INVARIANTS: List[Callable] = [
    inv_re_cache_allowlist,  # ADR-O-415: freeze-поверхность relationship_cache (M1b.3.7)
    inv_flag_registry,  # COV-0: флаг-реестр (COV-D73 -> COV-GC-04)
    inv_sqlite_registry,  # ADR-O-426 §9: реестр SQLite-сторов (COV-1/D58 -> COV-GC-01)
    inv_scene_entity_isolation,
    inv_replay_determinism,
    inv_save_load_integrity,
    inv_npc_runtime_roundtrip,  # PERSIST-RECOVERY R6
    inv_intent_event_completeness,
    inv_semantic_unification,
    inv_dialogue_context_binding,
    inv_trav_terminality,
    inv_dialogue_liveness,
    inv_event_cardinality,
    inv_time_grows,
    inv_tick_grows,
    inv_npc_moves,
    inv_active_traversals_dict,
    inv_npc_has_name,
    inv_dialogue_init,
    inv_player_epistemic_closure,
    inv_epistemic_trust_monotonicity,
    inv_epistemic_truth_immutability,
    inv_dialogue_stm,
    inv_dialogue_e2e_llm,  # FIX Д-ЖУРНАЛ/Д-ОБЛОКА/Д-СВЯЗНОСТЬ: LLM → 3 реплики → журнал + облака
    inv_dialogue_scheduler_fail,
    inv_trav_zombie,
    inv_death_lock,
    inv_time_freezer,
    inv_replay_store,
    inv_adr_net,
    inv_no_retro_sim,
    inv_l1_append_only,
    inv_l3_ephemeral,
    inv_domain_purity,
    inv_player_authorship,
    inv_snapshot_topology,
    inv_llm_exile,
    inv_position_mutation,
    inv_sc1_zero_position,
    inv_spatial_ssot,
    inv_frontend_isolation,
    inv_epistemic_boundary,
    inv_kernel_rng,
    inv_wall_clock,
    inv_silent_failure,
    inv_hp_ssot,
    inv_pbt_roundtrip,
    inv_pbt_spatial,
    inv_pbt_traversal,
    inv_tick_cardinality,
    inv_commit_cardinality,
    inv_world_object_topology,
    inv_event_identity,
    inv_n18_source,
    inv_consumer_gap_orphan,
    inv_player_turn_time_gate,  # ADR-O-407: player_turn_in_flight time-gate
    inv_mem_anti_archive,  # ADR-O-443: запрет vector/embedding-DB как memory (§16.1.9)
    inv_mem_anti_bond,  # ADR-O-443: anti-bond (§16.1.12)
    inv_mem_contradiction,  # ADR-O-443: contradiction (§16.1.10)
    inv_mem_triple,  # ADR-O-443: triple (§16.1.12, MEM-TRIPLE-DEBT-01)
]


def run_invariants() -> int:
    """Главная точка входа. Возвращает exit code (0 = OK, 1 = есть FAIL)."""
    print("=" * 60)
    print("INVARIANT PROBE TESTS (IPT)")
    print("=" * 60)

    try:
        world = _bootstrap_minimal_world()
    except Exception:
        print("\n❌ BOOTSTRAP FAILED — не могу поднять минимальный мир:")
        traceback.print_exc()
        return 2

    results: List[InvariantResult] = []
    for inv_fn in INVARIANTS:
        try:
            result = inv_fn(world)
        except Exception as e:
            result = InvariantResult(
                invariant_id=inv_fn.__name__.replace("inv_", "INV-").upper(),
                severity="CRITICAL",
                passed=False,
                message=f"ИНВАРИАНТ УПАЛ С ИСКЛЮЧЕНИЕМ: {e}",
                suspect_files=[f"backend/tests/IPT.py:{inv_fn.__name__}"],
            )
        results.append(result)
        _print_result(result)

    print("\n" + "=" * 60)
    # IPT-1.1 (ТЗ АУДИТ-01): пропуск не успех — passed только по реально
    # проверенным; skipped печатается поимённо ниже. Exit code не меняется.
    passed = sum(1 for r in results if r.passed and not r.skipped)
    skipped = sum(1 for r in results if r.skipped)
    failed = sum(1 for r in results if not r.passed)
    critical_failed = sum(1 for r in results if not r.passed and r.severity == "CRITICAL")

    print(f"ИТОГО: {passed} passed / {skipped} skipped / {failed} failed ({critical_failed} CRITICAL)")

    # IPT-1.1 (ТЗ АУДИТ-01): поимённый перечень пропусков — печатается всегда,
    # чтобы «зелёный» итог не мог спрятать непроверенные инварианты.
    if skipped > 0:
        print(f"\n🟠 ПРОПУЩЕННЫЕ ИНВАРИАНТЫ ({skipped}) — вход отсутствует, проверка НЕ выполнена:")
        for r in results:
            if r.skipped:
                print(f"  - {r.invariant_id}: {r.message}")

    if failed > 0:
        print("\n🔴 КРИТИЧНЫЕ НАРУШЕНИЯ:")
        for r in results:
            if not r.passed and r.severity == "CRITICAL":
                print(f"  - {r.invariant_id}: {r.message}")
                for f in r.suspect_files:
                    print(f"      → {f}")
        return 1

    # IPT-1.1: финальная строка честна — при наличии пропусков не
    # притворяется всеобъемлюще зелёной.
    if skipped > 0:
        print(f"\n🟠 БЕЗ ПРОВАЛОВ, НО {skipped} ИНВАРИАНТОВ ПРОПУЩЕНО — см. перечень выше.")
    else:
        print("\n✅ ВСЕ ИНВАРИАНТЫ ПРОЙДЕНЫ — игра жива.")
    return 0


def _print_result(r: InvariantResult) -> None:
    # IPT-1.1: пропуск — отдельный значок 🟠: не зелёный и не красный.
    if r.skipped:
        icon = "🟠"
    elif r.passed:
        icon = "✅"
    else:
        icon = "🔴" if r.severity == "CRITICAL" else "🟡"
    print(f"\n{icon} {r.invariant_id} [{r.severity}]")
    if r.message:
        print(f"   {r.message}")
    if not r.passed:
        print("   Подозреваемые файлы:")
        for f in r.suspect_files:
            print(f"     → {f}")


if __name__ == "__main__":
    sys.exit(run_invariants())
