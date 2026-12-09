"""
Слой связи Pygame ↔ Backend.

Архитектура (три уровня):
  1. GameGateway (Protocol) — чистый интерфейс, знает только домен
  2. BackendContract — маппинг JSON ↔ доменные объекты, знает структуру API
  3. HttpClient — чистый транспорт, знает только URL/методы/таймауты

Плюс:
  4. ActionQueue — неблокирующая очередь (LLM latency 1-10s не замораживает Pygame)

Pygame знает ТОЛЬКО GameGateway и ActionQueue.
При смене транспорта (WebSocket, gRPC) — меняется только HttpGameGateway.
При смене контракта API — меняется только BackendContract.

path: /frontend/api_client.py

Назначение: Слой связи Pygame ↔ Backend. Три уровня: Protocol (что знает Pygame) → Contract (маппинг) → Transport (HTTP). Плюс неблокирующая очередь.
Зависимости: urllib.request, json, threading, queue (stdlib)
Основные сущности: GameGateway, GameActionResponse, HttpClient, BackendContract, HttpGameGateway, ActionQueue

TODO:
"""

from __future__ import annotations

import json
import logging
import threading

logger = logging.getLogger(__name__)
import time  # noqa: E402
import urllib.error  # noqa: E402
import urllib.request  # noqa: E402
import uuid  # noqa: E402
from dataclasses import dataclass  # noqa: E402
from queue import Queue  # noqa: E402
from typing import Protocol  # noqa: E402

# ═══════════════════════════════════════════════════════════════════════
# УРОВЕНЬ 1: Доменные типы (знает Pygame)
# ═══════════════════════════════════════════════════════════════════════


class BackendError(Exception):
    """Ошибка взаимодействия с backend."""

    def __init__(self, message: str, status_code: int | None = None) -> None:
        self.status_code = status_code
        super().__init__(message)


@dataclass
class GameActionResponse:
    """Доменный объект ответа на действие игрока."""

    dm_response: str
    npc_reactions: list[dict]
    world_changes: list[dict]
    journal_entry_id: str | None
    game_time_seconds: int = 0  # total_seconds для HUD
    # TASK 1: Force Merge — world_snapshot из player action tick (ADR-0014)
    world_snapshot: dict | None = None
    npc_positions: dict | None = None
    # Resistance Medium: Данные конфликта воли для заражения UI
    will_conflict_data: dict | None = None
    # S82: Backend подтверждает spatial truth. Frontend reconciles при расхождении.
    confirmed_location_id: str | None = None
    # A1-FIX: S85 fields — проброс scene_state и metadata для инициализации UI.
    # Раньше передавались в _map_action_response, но отсутствовали в dataclass → TypeError.
    scene_state: dict | None = None
    metadata: dict | None = None
    # Шаг C (UX-FB): фидбек боя игроку — промах/вне досягаемости (ADR-075: поле есть всегда)
    combat_feedback: dict | None = None


# ═══════════════════════════════════════════════════════════════════════
# УРОВЕНЬ 2: Protocol (знает Pygame — через typing.Protocol)
# ═══════════════════════════════════════════════════════════════════════


class GameGateway(Protocol):
    """B3-FIX: Протокол расширен методами send_action_stream и get_world_state.
    Заготовка для будущей миграции на SSE и автономный бэкенд.
    """

    """
    Чистый интерфейс шлюза к backend.
    Pygame вызывает ТОЛЬКО эти методы.
    Не знает про HTTP, endpoints, JSON структуру.
    """

    def send_action(
        self,
        campaign_id: str,
        player_name: str,
        action_text: str,
        player_x: float = 0.0,
        player_y: float = 0.0,
        world_x: float | None = None,
        world_y: float | None = None,
        dialogue_partner: str = "",
    ) -> GameActionResponse:
        """Отправить действие игрока. Блокирующий — вызывать из worker thread."""
        ...

    def health(self) -> dict:
        """Проверка здоровья backend."""
        ...

    def new_game(self, campaign_id: str, continuity_mode: str = "isolated", source_campaign_id: str = "") -> dict:
        """ADR-O-146: Сброс runtime мира к чистому static. Опционально применяет WorldStateDiff."""
        ...

    def create_player_session(self, campaign_id: str, player_name: str) -> dict:
        """Создать/активировать сессию игрока."""
        ...

    def get_session_state(self, campaign_id: str) -> dict:
        """Получить состояние сессии."""
        ...

    def get_characters(self, campaign_id: str) -> list[dict]:
        """Получить список персонажей."""
        ...

    def skip_time(self, campaign_id: str, ticks: int) -> dict:
        """
        Промотка времени (Time Skip).
        """
        ...

    def idle_tick(self, campaign_id: str, world_x: float | None = None, world_y: float | None = None) -> dict:
        """
        Тик мира без действия игрока.
        Pygame вызывает по таймеру пока игрок думает.
        Неблокирующий — вызывать из worker thread.
        """
        ...

    def save_scene_state(self, campaign_id: str, scene_state: dict) -> None:
        """Push updated scene_state to backend."""
        ...

    def load_campaign(self, campaign_id: str, world_id: str = "default") -> dict:
        """Загрузить кампанию (скопировать исходники в saves при первом запуске)."""
        ...

    def start_autonomous_simulation(self, campaign_id: str) -> dict:
        """R6: запустить фоновую автономную симуляцию (opt-in, F10)."""
        ...

    def stop_autonomous_simulation(self, campaign_id: str) -> dict:
        """R6: остановить фоновую автономную симуляцию."""
        ...

    def get_autonomous_simulation_status(self, campaign_id: str) -> dict:
        """R6: статус фоновой автономной симуляции."""
        ...


# ═══════════════════════════════════════════════════════════════════════
# УРОВЕНЬ 3: Transport — чистый HTTP, без знания домена
# ═══════════════════════════════════════════════════════════════════════


class HttpClient:
    """
    Чистый транспортный слой.
    Знает только: URL, метод, timeout, JSON encode/decode.
    Не знает про GameActionResponse, campaign_id, player_name.
    """

    def __init__(self, base_url: str, timeout_sec: int = 30) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout_sec = timeout_sec

    def post(self, path: str, payload: dict | None = None, timeout_sec: int | None = None) -> dict:
        """POST запрос → распарсенный JSON (timeout_sec: per-call override)."""
        url = self.base_url + path
        data = json.dumps(payload).encode("utf-8") if payload else b"{}"
        headers = {"Content-Type": "application/json"}
        req = urllib.request.Request(url, data=data, headers=headers, method="POST")
        return self._execute(req, timeout_sec=timeout_sec)

    def put(self, path: str, payload: dict | None = None) -> dict:
        """PUT запрос → распарсенный JSON (CCH-3: chronicle draft)."""
        url = self.base_url + path
        data = json.dumps(payload or {}).encode("utf-8")
        headers = {"Content-Type": "application/json"}
        req = urllib.request.Request(url, data=data, headers=headers, method="PUT")
        return self._execute(req)

    def get(self, path: str) -> dict:
        """GET запрос → распарсенный JSON."""
        url = self.base_url + path
        req = urllib.request.Request(url, method="GET")
        return self._execute(req)

    def _execute(self, req: urllib.request.Request, timeout_sec: int | None = None) -> dict:
        """Выполняет запрос, возвращает dict. При ошибке — BackendError."""
        try:
            _timeout = timeout_sec if timeout_sec is not None else self.timeout_sec
            with urllib.request.urlopen(req, timeout=_timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            body = ""
            try:
                body = e.read().decode("utf-8", errors="replace")
            except Exception as e:
                logger.warning(f"[B5-FIX] silent failure suppressed: {e}")  # не удалось прочитать тело ошибки HTTP
            raise BackendError(
                f"HTTP {e.code}: {body}",
                status_code=e.code,
            ) from e
        except urllib.error.URLError as e:
            raise BackendError(f"Backend недоступен ({self.base_url}): {e.reason}") from e


# COV-2/D61: таймаут HTTP-транспорта для рестарта llama-server.
# Авторитет длительности — backend model_load_timeout_sec (загрузка
# модели до ~90с); импорт backend-настроек во frontend запрещён
# (Закон 6.2), поэтому константа фронта с запасом. Дефолт транспорта
# 30с даёт ложный FAILED при штатно долгом рестарте (находка живого
# прогона D61, доктрина №4 — только честные причины провала).
_LLM_RESTART_TIMEOUT_SEC = 180


# ═══════════════════════════════════════════════════════════════════════
# УРОВЕНЬ 4: Contract — маппинг JSON ↔ домен
# ═══════════════════════════════════════════════════════════════════════


class BackendContract:
    """
    Знает структуру API: какие endpoints, какие поля в JSON.
    Склеивает HttpClient ↔ GameGateway.
    При изменении API — меняется только этот класс.
    """

    def __init__(self, transport: HttpClient) -> None:
        self._t = transport

    def send_action(
        self,
        campaign_id: str,
        player_name: str,
        action_text: str,
        player_x: float = 0.0,
        player_y: float = 0.0,
        world_x: float | None = None,
        world_y: float | None = None,
        dialogue_partner: str = "",
    ) -> GameActionResponse:
        """Маппинг: доменные аргументы → JSON payload → JSON response → доменный объект."""
        payload = {
            "campaign": campaign_id,
            "player": player_name,
            "action": action_text,
            "player_x": player_x,
            "player_y": player_y,
            "is_telegraph": getattr(action_text, "_is_telegraph", False),
        }
        # S82: Мировые координаты — PRIMARY spatial input. Отправляем только если есть.
        if world_x is not None and world_y is not None:
            payload["world_x"] = world_x
            payload["world_y"] = world_y
        if dialogue_partner:
            payload["dialogue_partner"] = dialogue_partner
        raw = self._t.post("/api/game/action", payload)
        return self._map_action_response(raw)

    def health(self) -> dict:
        return self._t.get("/api/health")

    def get_llm_outage(self) -> dict:
        """COV-2/D61: статус LLM-контура бэкенда.

        {"status": "outage"|"unconfirmed"|"online", "reason": str}:
        доказанный outage (pool backoff) — пауза фронта немедленно;
        unconfirmed (health offline, чистый пул) — дебаунс 2 проб.
        """
        return self._t.get("/api/llm/outage")

    def restart_llm(self) -> dict:
        """COV-2/D61: перезапуск llama-server (прод-роут lifecycle).

        Таймаут транспорта — _LLM_RESTART_TIMEOUT_SEC: прод-роут живёт
        до model_load_timeout_sec бэкенда; дефолт транспорта 30с давал
        ложный FAILED при штатно долгом рестарте (доктрина №4 — только
        честные причины провала).
        """
        return self._t.post("/api/llm/restart", {}, timeout_sec=_LLM_RESTART_TIMEOUT_SEC)

    def create_player_session(self, campaign_id: str, player_name: str) -> dict:
        return self._t.post(
            f"/api/player/session/{campaign_id}",
            {"player": player_name},
        )

    def get_session_state(self, campaign_id: str) -> dict:
        return self._t.get(f"/api/session/state/{campaign_id}")

    def get_end_screen(self, campaign_id: str) -> dict:
        """MVP Mini-game: GET /api/game/end_screen/{campaign_id}"""
        return self._t.get(f"/api/game/end_screen/{campaign_id}")

    def finalize_campaign(self, campaign_id: str) -> dict:
        """MVP Mini-game: POST /api/game/finalize/{campaign_id}"""
        return self._t.post(f"/api/game/finalize/{campaign_id}", {})

    def new_game(self, campaign_id: str, continuity_mode: str = "isolated", source_campaign_id: str = "") -> dict:
        """ADR-O-146: POST /api/game/new/{campaign_id}"""
        payload = {"continuity_mode": continuity_mode, "source_campaign_id": source_campaign_id}
        print(f"[DIAG_HTTP] POST /api/game/new/{campaign_id} payload={payload}", flush=True)
        result = self._t.post(f"/api/game/new/{campaign_id}", payload)
        print(f"[DIAG_HTTP] POST result: {result}", flush=True)
        if not isinstance(result, dict):
            raise BackendError(f"Backend returned non-dict for new_game: {result}")
        return result

    def get_characters(self, campaign_id: str) -> list[dict]:
        result = self._t.get(f"/api/characters/{campaign_id}")
        return result.get("characters", [])

    def idle_tick(self, campaign_id: str, world_x: float | None = None, world_y: float | None = None) -> dict:
        _body: dict = {}
        if world_x is not None and world_y is not None:
            _body["world_x"] = float(world_x)
            _body["world_y"] = float(world_y)
        return self._t.post(f"/api/game/idle_tick/{campaign_id}", _body)

    def skip_time(self, campaign_id: str, ticks: int) -> dict:
        """Промотка времени (Time Skip)."""
        return self._t.post(f"/api/game/skip_time/{campaign_id}?ticks={ticks}", {})

    def start_autonomous_simulation(self, campaign_id: str) -> dict:
        return self._contract.start_autonomous_simulation(campaign_id)

    def stop_autonomous_simulation(self, campaign_id: str) -> dict:
        return self._contract.stop_autonomous_simulation(campaign_id)

    def get_autonomous_simulation_status(self, campaign_id: str) -> dict:
        return self._contract.get_autonomous_simulation_status(campaign_id)

    def save_scene_state(self, campaign_id: str, scene_state: dict) -> None:
        """B1.4-FIX: push scene_state to backend via HTTP."""
        try:
            self._t.post(f"/api/game/{campaign_id}/scene_state", scene_state)
        except Exception as e:
            logger.warning(f"[HTTP_GATEWAY] save_scene_state failed: {e}")
            raise

    def load_campaign(self, campaign_id: str, world_id: str = "default") -> dict:
        return self._t.post(
            "/api/campaign/load",
            {"campaign_id": campaign_id, "world_id": world_id},
        )

    # ── Investigation Board (Phase 4): presentation-persistence ─────
    # Board хранит организацию ссылок, не знание: ref_id opaque, резолв
    # материала — работа клиента (джойн против dialog_journal).

    def get_board(self, campaign_id: str) -> dict:
        return self._t.get(f"/api/board/{campaign_id}")

    def board_card_add(
        self,
        campaign_id: str,
        ref_type: str,
        ref_id: str,
        pos: list | None = None,
    ) -> dict:
        _payload: dict = {"op": "add", "ref_type": ref_type, "ref_id": ref_id}
        if pos is not None:
            _payload["pos"] = [float(pos[0]), float(pos[1])]
        return self._t.post(f"/api/board/{campaign_id}/cards", _payload)

    def board_card_move(
        self,
        campaign_id: str,
        card_id: str,
        pos: list,
    ) -> dict:
        return self._t.post(
            f"/api/board/{campaign_id}/cards",
            {"op": "move", "card_id": card_id, "pos": [float(pos[0]), float(pos[1])]},
        )

    def board_card_remove(self, campaign_id: str, card_id: str) -> dict:
        return self._t.post(
            f"/api/board/{campaign_id}/cards",
            {"op": "remove", "card_id": card_id},
        )

    def board_link(
        self,
        campaign_id: str,
        from_id: str,
        to_id: str,
        kind: str,
        unlink_op: bool = False,
    ) -> dict:
        # Ключи "from"/"to" — JSON-схема доски (Pydantic alias на бэкенде)
        return self._t.post(
            f"/api/board/{campaign_id}/links",
            {"op": "unlink" if unlink_op else "link", "from": from_id, "to": to_id, "kind": kind},
        )

    def board_hypothesis(
        self,
        campaign_id: str,
        op: str,
        hyp_id: str | None = None,
        text: str | None = None,
        status: str | None = None,
    ) -> dict:
        _payload: dict = {"op": op}
        if hyp_id is not None:
            _payload["hyp_id"] = hyp_id
        if text is not None:
            _payload["text"] = text
        if status is not None:
            _payload["status"] = status
        return self._t.post(f"/api/board/{campaign_id}/hypotheses", _payload)

    def player_link_name(self, campaign_id: str, npc_id: str, name: str) -> dict:
        """ADR-O-409 PLAYER_LINK: ассоциация имя↔лицо — решение игрока,
        не системы (канал player_link → NameKnowledge confirmed)."""
        return self._t.post(f"/api/avatar/{campaign_id}/names/link", {"npc_id": npc_id, "name": name})

    @staticmethod
    def _map_action_response(raw: dict) -> GameActionResponse:
        """Маппинг JSON → доменный объект. Единственное место с полями ответа."""
        _world_snapshot = raw.get("world_snapshot") or {}
        return GameActionResponse(
            dm_response=raw.get("response", ""),
            npc_reactions=raw.get("npc_reactions", []),
            world_changes=raw.get("world_changes", []),
            journal_entry_id=raw.get("journal_entry_id"),
            game_time_seconds=raw.get(
                "game_time_seconds",
                _world_snapshot.get("game_time_seconds", 0),
            ),
            # TASK 1: Force Merge — пробрасываем snapshot позиций (ADR-0014)
            world_snapshot=_world_snapshot,
            npc_positions=raw.get("npc_positions"),
            # Resistance Medium: Проброс конфликта воли
            will_conflict_data=raw.get("will_conflict_data"),
            # S85: Проброс scene_state и metadata для инициализации UI
            scene_state=raw.get("scene_state", {}),
            metadata=raw.get("metadata", {}),
            # Шаг C (UX-FB): фидбек боя игроку — промах/вне досягаемости
            combat_feedback=raw.get("combat_feedback"),
            # S82: Backend подтверждает spatial truth. Frontend reconciles при расхождении.
            confirmed_location_id=raw.get("confirmed_location_id"),
        )


# ═══════════════════════════════════════════════════════════════════════
# УРОВЕНЬ 5: Реализация Gateway (склеивает Contract)
# ═══════════════════════════════════════════════════════════════════════


class HttpGameGateway:
    """
    Реализация GameGateway через HTTP.
    При смене транспорта — создаём другой Gateway (WebSocketGameGateway и т.д.)
    """

    def __init__(self, contract: BackendContract) -> None:
        self._contract = contract

    def send_action(
        self,
        campaign_id: str,
        player_name: str,
        action_text: str,
        player_x: float = 0.0,
        player_y: float = 0.0,
        world_x: float | None = None,
        world_y: float | None = None,
        dialogue_partner: str = "",
    ) -> GameActionResponse:
        return self._contract.send_action(
            campaign_id, player_name, action_text, player_x, player_y, world_x, world_y, dialogue_partner
        )

    def health(self) -> dict:
        return self._contract.health()

    def get_llm_outage(self) -> dict:
        # FIX-K21-8 (DIAG118/119/120): проброс K20-5 до contract. Без него
        # hasattr(primary)=False -> ложный unconfirmed x2 -> D61-модалка
        # при живом бэкенде (бой 18:15, "ллм не доступен").
        return self._contract.get_llm_outage()

    def restart_llm(self) -> dict:
        # FIX-K21-8: проброс K20-6 (рестарт llama-server; прод-таймаут
        # _LLM_RESTART_TIMEOUT_SEC уже живёт в contract).
        return self._contract.restart_llm()

    def new_game(self, campaign_id: str, continuity_mode: str = "isolated", source_campaign_id: str = "") -> dict:
        """ADR-O-146: Сброс runtime мира к чистому static."""
        return self._contract.new_game(campaign_id, continuity_mode, source_campaign_id)

    def create_player_session(self, campaign_id: str, player_name: str) -> dict:
        return self._contract.create_player_session(campaign_id, player_name)

    def get_session_state(self, campaign_id: str) -> dict:
        return self._contract.get_session_state(campaign_id)

    def get_end_screen(self, campaign_id: str) -> dict:
        return self._contract.get_end_screen(campaign_id)

    def finalize_campaign(self, campaign_id: str) -> dict:
        """БАГ-4 (S292): HASATTR-КОНТРАКТ FallbackGateway. Без этого метода
        hasattr(primary)=False → finalize отбрасывался («not available»),
        флаг завершённости не писалcя, «Продолжить» жил после финала.
        Реализация = делегация контракту (стиль класса)."""
        return self._contract.finalize_campaign(campaign_id)

    def get_characters(self, campaign_id: str) -> list[dict]:
        return self._contract.get_characters(campaign_id)

    def idle_tick(self, campaign_id: str, world_x: float | None = None, world_y: float | None = None) -> dict:
        return self._contract.idle_tick(campaign_id, world_x, world_y)

    def skip_time(self, campaign_id: str, ticks: int) -> dict:
        """Промотка времени через HTTP."""
        return self._contract.skip_time(campaign_id, ticks)

    def start_autonomous_simulation(self, campaign_id: str) -> dict:
        return self._contract.start_autonomous_simulation(campaign_id)

    def stop_autonomous_simulation(self, campaign_id: str) -> dict:
        return self._contract.stop_autonomous_simulation(campaign_id)

    def get_autonomous_simulation_status(self, campaign_id: str) -> dict:
        return self._contract.get_autonomous_simulation_status(campaign_id)

    def send_action_stream(
        self,
        campaign_id: str,
        player_name: str,
        action_text: str,
        player_x: float = 0.0,
        player_y: float = 0.0,
        world_x: float | None = None,
        world_y: float | None = None,
    ):
        """B3-FIX: SSE streaming заглушка. Делегирует в contract, если поддерживается.
        Возвращает генератор токенов DM-ответа.
        """
        if hasattr(self._contract, "send_action_stream"):
            return self._contract.send_action_stream(
                campaign_id,
                player_name,
                action_text,
                player_x,
                player_y,
                world_x,
                world_y,
            )
        raise NotImplementedError("SSE streaming is not supported by this contract.")

    def get_world_state(self, campaign_id: str, after_tick: int | None = None) -> dict | None:
        """B3-FIX: Read-only запрос состояния мира для polling'а.
        Не продвигает симуляцию (не выполняет tick).
        """
        return get_world_state(campaign_id, after_tick, base_url=self._contract._t.base_url)

    def save_scene_state(self, campaign_id: str, scene_state: dict) -> None:
        return self._contract.save_scene_state(campaign_id, scene_state)

    def load_campaign(self, campaign_id: str, world_id: str = "default") -> dict:
        return self._contract.load_campaign(campaign_id, world_id)

    # ── Investigation Board (Phase 4): делегирование контракту ──────

    def get_board(self, campaign_id: str) -> dict:
        return self._contract.get_board(campaign_id)

    def board_card_add(
        self,
        campaign_id: str,
        ref_type: str,
        ref_id: str,
        pos: list | None = None,
    ) -> dict:
        return self._contract.board_card_add(campaign_id, ref_type, ref_id, pos)

    def board_card_move(self, campaign_id: str, card_id: str, pos: list) -> dict:
        return self._contract.board_card_move(campaign_id, card_id, pos)

    def board_card_remove(self, campaign_id: str, card_id: str) -> dict:
        return self._contract.board_card_remove(campaign_id, card_id)

    def board_link(
        self,
        campaign_id: str,
        from_id: str,
        to_id: str,
        kind: str,
        unlink_op: bool = False,
    ) -> dict:
        return self._contract.board_link(
            campaign_id,
            from_id,
            to_id,
            kind,
            unlink_op,
        )

    def board_hypothesis(
        self,
        campaign_id: str,
        op: str,
        hyp_id: str | None = None,
        text: str | None = None,
        status: str | None = None,
    ) -> dict:
        return self._contract.board_hypothesis(
            campaign_id,
            op,
            hyp_id,
            text,
            status,
        )

    def player_link_name(self, campaign_id: str, npc_id: str, name: str) -> dict:
        return self._contract.player_link_name(campaign_id, npc_id, name)


# ═══════════════════════════════════════════════════════════════════════
# УРОВЕНЬ 5: DirectGameGateway — прямой вызов GameLoop без HTTP
# ═══════════════════════════════════════════════════════════════════════


class DirectGameGateway:
    """
    Реализация GameGateway через прямой вызов GameLoop.
    НЕ требует запущенного FastAPI — GameLoop вызывается напрямую.

    Используется в pygame режиме для локальной работы без HTTP.
    """

    def __init__(self) -> None:
        # Инициализация ModelPool через bridge (Закон 1.1 — frontend не импортирует backend)
        from game_loop_bridge import get_game_loop_bridge

        self._bridge = get_game_loop_bridge()
        self._bridge.initialize_model_pool()
        self._last_player_pos: tuple[float, float] | None = None

    def send_action(
        self,
        campaign_id: str,
        player_name: str,
        action_text: str,
        player_x: float = 0.0,
        player_y: float = 0.0,
        world_x: float | None = None,
        world_y: float | None = None,
        dialogue_partner: str = "",
    ) -> GameActionResponse:
        # Инициализируем при первом вызове (долго — загружает модели)
        if not self._bridge.ready:
            self._bridge.initialize()

        # Координаты игрока передаются в GameLoop для пространственных интентов (APPROACH и др.)
        # S82: world_x/y пробрасываются для Spatial Oracle (если bridge поддерживает)
        if dialogue_partner:
            logger.warning("[DIALOGUE_MODE] Direct-путь: partner не прокинут в bridge.turn (fallback-режим)")
        result = self._bridge.turn(
            campaign_id=campaign_id,
            player_name=player_name,
            action_text=action_text,
            player_x=player_x,
            player_y=player_y,
            world_x=world_x,
            world_y=world_y,
        )

        if result.error:
            raise BackendError(result.error)

        return GameActionResponse(
            dm_response=result.dm_text,
            npc_reactions=result.npc_reactions,
            world_changes=[],
            journal_entry_id=None,
            game_time_seconds=result.game_time_seconds,
            # ADR-0014: Force Merge — пробрасываем позиции NPC на фронтенд
            world_snapshot=result.world_snapshot,
            npc_positions=result.npc_positions,
            # ADR-075: Строгий контракт Эмбодимента. Никаких getattr. Если поля нет — значит схема мертва.
            will_conflict_data=result.will_conflict_data,
            # A1-FIX: Проброс S85 fields и spatial truth. Contract parity with HTTP mode.
            scene_state=result.scene_state,
            metadata=result.metadata,
            confirmed_location_id=result.confirmed_location_id,
        )
        # ADR-075 DIAG: Диагностический след. Показывает, дошли ли данные до шлюза.
        if hasattr(result, "will_conflict_data"):
            logger.debug(f"[PIPELINE][EMBODIMENT] gateway received={result.will_conflict_data is not None}")
        else:
            logger.debug("[EMBODIMENT_PIPELINE] field missing on result")

    def health(self) -> dict:
        return {"status": "ok", "mode": "direct"}

    def new_game(self, campaign_id: str, continuity_mode: str = "isolated", source_campaign_id: str = "") -> dict:
        """ADR-O-146: Сброс runtime мира к чистому static."""
        try:
            import importlib

            from game_loop_bridge import get_game_loop_bridge

            WorldContinuityMode = importlib.import_module("app.models.world_continuity").WorldContinuityMode

            _bridge = get_game_loop_bridge()
            mode = WorldContinuityMode(continuity_mode)
            src = source_campaign_id if source_campaign_id else None

            if _bridge.ready and hasattr(_bridge, "_loop") and hasattr(_bridge._loop, "new_game"):
                result = _bridge._loop.new_game(campaign_id=campaign_id, continuity_mode=mode, source_campaign_id=src)
                if not isinstance(result, dict):
                    raise RuntimeError(f"GameLoop.new_game returned non-dict: {result}")
                return result
            return {"reset": False, "campaign_id": campaign_id, "error": "Game loop bridge not ready"}
        except Exception as e:
            return {"reset": False, "campaign_id": campaign_id, "error": str(e)}

    def create_player_session(self, campaign_id: str, player_name: str) -> dict:
        # Инициализируем при первом вызове (долго — загружает модели)
        if not self._bridge.ready:
            self._bridge.initialize()
        # Инициализация сцены теперь происходит на backend при /player/select (routes.py)
        return {"campaign_id": campaign_id, "player": player_name, "active": True}

    def get_session_state(self, campaign_id: str) -> dict:
        return {"campaign_id": campaign_id}

    def finalize_campaign(self, campaign_id: str) -> dict:
        """БАГ-4 (S292): контракт-паритет с HttpGameGateway (hasattr-гейт
        FallbackGateway смотрит на _primary; прямая оффлайн-игра не имеет
        backend-сессии — флаг завершённости persist'ится только Http-путём).
        Честный no-op: офлайн-финал не персистится, статус недоступен."""
        return {
            "status": "skipped",
            "reason": "direct gateway has no backend session",
            "campaign_id": campaign_id,
        }

    def get_end_screen(self, campaign_id: str) -> dict:
        """MVP Mini-game: Direct mode — получение EndScreenData из GameLoop."""
        if not self._bridge.ready or not self._bridge._loop:
            return {}
        if hasattr(self._bridge._loop, "mvp_controller") and self._bridge._loop.mvp_controller:
            # 8.1 FIX: Делегируем сериализацию контроллеру, чтобы получить текстовые поля
            return self._bridge._loop.mvp_controller.serialize_end_screen()
        return {}

    def get_characters(self, campaign_id: str) -> list[dict]:
        # ADR-O-146: Через bridge, не через файлы. Law 1.1 — frontend не читает backend данные напрямую.
        if not self._bridge.ready:
            return []
        return self._bridge.get_characters(campaign_id)

    def idle_tick(self, campaign_id: str, world_x: float | None = None, world_y: float | None = None) -> dict:
        """Idle tick через TickOrchestrator (10 фаз, Устав §3).

        Делегирует в GameLoopBridge.idle_tick() → GameLoop → TickOrchestrator.
        Все фазы (0-10) выполняются внутри orchestrator, включая
        LifeEngine, DecisionHub, EventBus, Memory, WorldSnapshotBuilder.
        """
        try:
            from game_loop_bridge import get_game_loop_bridge

            _bridge = get_game_loop_bridge()
            if not _bridge.ready:
                logger.debug("[IDLE_TICK_CLIENT] bridge not ready, skipping")
                return {"status": "not_ready"}

            return _bridge.idle_tick(campaign_id)
        except Exception as e:
            import traceback

            logger.debug(f"[IDLE_TICK_CLIENT] ERROR: {e}\n{traceback.format_exc()}")
            return {"status": "error", "error": str(e), "npc_positions": {}}

    def start_autonomous_simulation(self, campaign_id: str) -> dict:
        """R6: прямой вызов game_loop.world_scheduler."""
        if not self._bridge.ready:
            self._bridge.initialize()
        _gl = getattr(self._bridge, "_game_loop", None)
        if _gl is None or not hasattr(_gl, "world_scheduler"):
            return {"status": "unavailable", "is_running": False}
        import asyncio as _asyncio

        _sched = _gl.world_scheduler
        try:
            _loop = _asyncio.get_event_loop()
            if _loop.is_running():
                _loop.create_task(_sched.start_background_loop([campaign_id], interval_seconds=60.0))
            else:
                _asyncio.run(_sched.start_background_loop([campaign_id], interval_seconds=60.0))
            return {"status": "started", "is_running": True}
        except Exception as _e:
            return {"status": "error", "is_running": False, "error": str(_e)}

    def stop_autonomous_simulation(self, campaign_id: str) -> dict:
        _gl = getattr(self._bridge, "_game_loop", None)
        if _gl is None or not hasattr(_gl, "world_scheduler"):
            return {"status": "unavailable", "is_running": False}
        import asyncio as _asyncio

        _sched = _gl.world_scheduler
        try:
            _loop = _asyncio.get_event_loop()
            if _loop.is_running():
                _loop.create_task(_sched.stop_background_loop())
            else:
                _asyncio.run(_sched.stop_background_loop())
            return {"status": "stopped", "is_running": False}
        except Exception as _e:
            return {"status": "error", "is_running": False, "error": str(_e)}

    def get_autonomous_simulation_status(self, campaign_id: str) -> dict:
        _gl = getattr(self._bridge, "_game_loop", None)
        if _gl is None or not hasattr(_gl, "world_scheduler"):
            return {"status": "unavailable", "is_running": False}
        _sched = _gl.world_scheduler
        return {
            "status": "running" if _sched.is_loop_running else "stopped",
            "is_running": _sched.is_loop_running,
            "running_ticks": _sched.running_ticks,
        }

    def send_action_stream(self, *args, **kwargs):
        """B3-FIX: SSE не поддерживается в Direct mode (нет HTTP-сервера)."""
        raise NotImplementedError("SSE streaming is not supported in Direct mode.")

    def get_world_state(self, campaign_id: str, after_tick: int | None = None) -> dict | None:
        """B3-FIX: Возвращает текущий WorldSnapshot из GameLoop без выполнения тика."""
        from game_loop_bridge import get_game_loop_bridge

        _bridge = get_game_loop_bridge()
        if not _bridge.ready or not _bridge._loop:
            return None
        # Возвращаем кэшированный снапшот
        return _bridge._loop.get_world_snapshot(campaign_id)

    def save_scene_state(self, campaign_id: str, scene_state: dict) -> None:
        """B1.4-FIX: push scene_state to backend via Direct bridge."""
        from game_loop_bridge import get_game_loop_bridge

        _bridge = get_game_loop_bridge()
        if not _bridge.ready:
            _bridge.initialize()
        _bridge.save_scene_state(campaign_id, scene_state)

    def load_campaign(self, campaign_id: str, world_id: str = "default") -> dict:
        # Direct mode: GameLoop загружает лор при первом turn()
        return {
            "campaign_id": campaign_id,
            "world_id": world_id,
            "status": "ok",
            "loaded_files": [],
        }


# ═══════════════════════════════════════════════════════════════════════
# УРОВЕНЬ 5.5: FallbackGateway — HTTP с fallback на Direct
# ═══════════════════════════════════════════════════════════════════════


class FallbackGateway:
    def skip_time(self, campaign_id: str, ticks: int) -> dict:
        """FIX-2: FallbackGateway не имел skip_time — вызывало AttributeError."""
        # Делегируем в primary gateway, если есть
        if self._primary and hasattr(self._primary, "skip_time"):
            return self._primary.skip_time(campaign_id, ticks)
        # Если нет — заглушка (возвращаем пустой результат)
        logger.warning("[FALLBACK_GATEWAY] skip_time not available, returning empty")
        return {"status": "skipped", "ticks": 0}

    def start_autonomous_simulation(self, campaign_id: str) -> dict:
        if self._primary and hasattr(self._primary, "start_autonomous_simulation"):
            return self._primary.start_autonomous_simulation(campaign_id)
        logger.warning("[FALLBACK_GATEWAY] start_autonomous_simulation not available")
        return {"status": "unavailable", "is_running": False}

    def stop_autonomous_simulation(self, campaign_id: str) -> dict:
        if self._primary and hasattr(self._primary, "stop_autonomous_simulation"):
            return self._primary.stop_autonomous_simulation(campaign_id)
        logger.warning("[FALLBACK_GATEWAY] stop_autonomous_simulation not available")
        return {"status": "unavailable", "is_running": False}

    def get_autonomous_simulation_status(self, campaign_id: str) -> dict:
        if self._primary and hasattr(self._primary, "get_autonomous_simulation_status"):
            return self._primary.get_autonomous_simulation_status(campaign_id)
        return {"status": "unavailable", "is_running": False}

    def get_llm_outage(self) -> dict:
        """FIX-K20-5 (COV-2/D61): старт-гейт (game_screen:617) звал этот
        метод у FallbackGateway → AttributeError → _d61_out=None →
        гейт стартовал слепым (лог 16:57:13, [D61]). Прецедент:
        skip_time (:861). Делегируем primary; без него — честное
        unconfirmed (watcher доберёт пробой 2), не ложное online."""
        if self._primary and hasattr(self._primary, "get_llm_outage"):
            return self._primary.get_llm_outage()
        logger.warning("[FALLBACK_GATEWAY] get_llm_outage not available, returning unconfirmed")
        return {"status": "unconfirmed", "reason": "primary gateway offline (FallbackGateway)"}

    def restart_llm(self) -> dict:
        """FIX-K20-6 (COV-2/D61): кнопка рестарта модалки аварии звала
        gateway.restart_llm() у FallbackGateway → AttributeError →
        «транспортная ошибка рестарта» (бой 17:0x, скриншот Мастера).
        Прецедент: board-методы S290 — честный BackendError, который
        модалка уже умеет рисовать."""
        if self._primary and hasattr(self._primary, "restart_llm"):
            return self._primary.restart_llm()
        raise BackendError("LLM-рестарт недоступен: primary gateway offline", status_code=None)

    # V8-FIX: Добавлены методы для End-Screen, чтобы избежать AttributeError
    def finalize_campaign(self, campaign_id: str) -> dict:
        if self._primary and hasattr(self._primary, "finalize_campaign"):
            return self._primary.finalize_campaign(campaign_id)
        logger.warning("[FALLBACK_GATEWAY] finalize_campaign not available, returning empty")
        return {}

    # ── Phase 4: Investigation Board (S290-фикс: FallbackGateway не имел
    # board-методов → AttributeError. Отклонение от прецедента заглушки
    # осознанное: пустая доска в офлайне лжёт игроку («расследование
    # пропало»); BackendError честно рисуется в окне через _board_error.) ──

    def get_board(self, campaign_id: str) -> dict:
        if self._primary and hasattr(self._primary, "get_board"):
            return self._primary.get_board(campaign_id)
        raise BackendError("Board недоступна: primary gateway offline", status_code=None)

    def board_card_add(
        self,
        campaign_id: str,
        ref_type: str,
        ref_id: str,
        pos: list | None = None,
    ) -> dict:
        if self._primary and hasattr(self._primary, "board_card_add"):
            return self._primary.board_card_add(campaign_id, ref_type, ref_id, pos)
        raise BackendError("Board недоступна: primary gateway offline", status_code=None)

    def board_card_move(self, campaign_id: str, card_id: str, pos: list) -> dict:
        if self._primary and hasattr(self._primary, "board_card_move"):
            return self._primary.board_card_move(campaign_id, card_id, pos)
        raise BackendError("Board недоступна: primary gateway offline", status_code=None)

    def board_card_remove(self, campaign_id: str, card_id: str) -> dict:
        if self._primary and hasattr(self._primary, "board_card_remove"):
            return self._primary.board_card_remove(campaign_id, card_id)
        raise BackendError("Board недоступна: primary gateway offline", status_code=None)

    def board_link(
        self,
        campaign_id: str,
        from_id: str,
        to_id: str,
        kind: str,
        unlink_op: bool = False,
    ) -> dict:
        if self._primary and hasattr(self._primary, "board_link"):
            return self._primary.board_link(campaign_id, from_id, to_id, kind, unlink_op)
        raise BackendError("Board недоступна: primary gateway offline", status_code=None)

    def board_hypothesis(
        self,
        campaign_id: str,
        op: str,
        hyp_id: str | None = None,
        text: str | None = None,
        status: str | None = None,
    ) -> dict:
        if self._primary and hasattr(self._primary, "board_hypothesis"):
            return self._primary.board_hypothesis(campaign_id, op, hyp_id, text, status)
        raise BackendError("Board недоступна: primary gateway offline", status_code=None)

    def player_link_name(self, campaign_id: str, npc_id: str, name: str) -> dict:
        """ADR-O-409 PLAYER_LINK — fallback-слой (канон board-методов)."""
        if self._primary and hasattr(self._primary, "player_link_name"):
            return self._primary.player_link_name(campaign_id, npc_id, name)
        raise BackendError("PLAYER_LINK недоступна: primary gateway offline", status_code=None)

    """
    HTTP приоритет, Direct fallback при обрыве.

    Логика:
    - send_action: пробует HTTP, при ошибке — Direct
    - Каждые _retry_interval запросов — перепроверяет HTTP
    - health: пробует HTTP, если упал — возвращает статус degraded
    """

    # Каждые N запросов пробуем HTTP снова (backend мог перезапуститься)
    _retry_interval: int = 5

    def __init__(self, primary: GameGateway, fallback: GameGateway) -> None:
        self._primary = primary
        self._fallback = fallback
        self._primary_healthy: bool | None = None  # None = ещё не проверяли
        self._requests_since_fail: int = 0

    def send_action(
        self,
        campaign_id: str,
        player_name: str,
        action_text: str,
        player_x: float = 0.0,
        player_y: float = 0.0,
        world_x: float | None = None,
        world_y: float | None = None,
        dialogue_partner: str = "",
    ) -> GameActionResponse:
        # Если HTTP помечен мёртвым — пробуем заново каждые _retry_interval запросов
        if self._primary_healthy is False:
            self._requests_since_fail += 1
            if self._requests_since_fail >= self._retry_interval:
                self._requests_since_fail = 0
                if self._try_primary_health():
                    self._primary_healthy = True
            if self._primary_healthy is False:
                return self._fallback.send_action(
                    campaign_id,
                    player_name,
                    action_text,
                    player_x,
                    player_y,
                    world_x,
                    world_y,
                    dialogue_partner,
                )

        try:
            result = self._primary.send_action(
                campaign_id,
                player_name,
                action_text,
                player_x,
                player_y,
                world_x,
                world_y,
                dialogue_partner,
            )
            self._primary_healthy = True
            self._requests_since_fail = 0
            return result
        except BackendError:
            self._primary_healthy = False
            self._requests_since_fail = 0
            return self._fallback.send_action(
                campaign_id,
                player_name,
                action_text,
                player_x,
                player_y,
                world_x,
                world_y,
                dialogue_partner,
            )

    def _try_primary_health(self) -> bool:
        """Тихая проверка — не бросает исключение."""
        try:
            result = self._primary.health()
            return result.get("status") == "ok"
        except Exception:
            return False

    def health(self) -> dict:
        try:
            result = self._primary.health()
            self._primary_healthy = True
            return result
        except Exception:
            self._primary_healthy = False
            return {"status": "degraded", "mode": "direct_fallback"}

    def new_game(self, campaign_id: str, continuity_mode: str = "isolated", source_campaign_id: str = "") -> dict:
        """ADR-O-146: Сброс runtime мира к чистому static."""
        try:
            print(f"[DIAG_CLIENT] Calling primary.new_game... (type: {type(self._primary).__name__})", flush=True)
            result = self._primary.new_game(campaign_id, continuity_mode, source_campaign_id)
            print(f"[DIAG_CLIENT] Primary returned: {result} (type: {type(result).__name__})", flush=True)
            self._primary_healthy = True
            return result
        except Exception as e:
            print(f"[DIAG_CLIENT] Primary failed: {e}", flush=True)
            self._primary_healthy = False
            fb_result = self._fallback.new_game(campaign_id, continuity_mode, source_campaign_id)
            print(f"[DIAG_CLIENT] Fallback returned: {fb_result}", flush=True)
            return fb_result

    def create_player_session(self, campaign_id: str, player_name: str) -> dict:
        try:
            result = self._primary.create_player_session(campaign_id, player_name)
            self._primary_healthy = True
            return result
        except Exception:
            self._primary_healthy = False
            return self._fallback.create_player_session(campaign_id, player_name)

    def get_session_state(self, campaign_id: str) -> dict:
        if self._primary_healthy is False:
            return self._fallback.get_session_state(campaign_id)
        try:
            return self._primary.get_session_state(campaign_id)
        except Exception:
            self._primary_healthy = False
            return self._fallback.get_session_state(campaign_id)

    def get_end_screen(self, campaign_id: str) -> dict:
        if self._primary_healthy is False:
            return self._fallback.get_end_screen(campaign_id)
        try:
            return self._primary.get_end_screen(campaign_id)
        except Exception:
            self._primary_healthy = False
            return self._fallback.get_end_screen(campaign_id)

    def get_characters(self, campaign_id: str) -> list[dict]:
        if self._primary_healthy is False:
            return self._fallback.get_characters(campaign_id)
        try:
            return self._primary.get_characters(campaign_id)
        except Exception:
            self._primary_healthy = False
            return self._fallback.get_characters(campaign_id)

    def idle_tick(self, campaign_id: str, world_x: float | None = None, world_y: float | None = None) -> dict:
        # idle_tick некритичен — при ошибке молча игнорируем
        try:
            if self._primary_healthy is not False:
                return self._primary.idle_tick(campaign_id, world_x, world_y)
            return self._fallback.idle_tick(campaign_id, world_x, world_y)
        except Exception:
            return {"status": "error"}

    def save_scene_state(self, campaign_id: str, scene_state: dict) -> None:
        try:
            if self._primary_healthy is not False:
                self._primary.save_scene_state(campaign_id, scene_state)
            else:
                self._fallback.save_scene_state(campaign_id, scene_state)
        except Exception as e:
            logger.debug(f"[RETRY_GATEWAY] save_scene_state failed: {e}")

    def load_campaign(self, campaign_id: str, world_id: str = "default") -> dict:
        if self._primary_healthy is False:
            return self._fallback.load_campaign(campaign_id, world_id)
        try:
            return self._primary.load_campaign(campaign_id, world_id)
        except Exception:
            self._primary_healthy = False
            return self._fallback.load_campaign(campaign_id, world_id)


# ═══════════════════════════════════════════════════════════════════════
# УРОВЕНЬ 6: ActionQueue — неблокирующая очередь для Pygame
# ═══════════════════════════════════════════════════════════════════════


class _TelegraphText(str):
    """Строка с меткой — телеграф NPC, не действие игрока."""

    _is_telegraph: bool = True


@dataclass
class _PendingAction:
    """Внутреннее представление запроса в очереди."""

    action_id: str
    campaign_id: str
    player_name: str
    action_text: str
    submitted_at: float
    player_x: float = 0.0  # локальные координаты (legacy)
    player_y: float = 0.0
    # S82: Мировые координаты — PRIMARY spatial input для backend oracle.
    # Backend вычисляет actual_chunk НЕЗАВИСИМО. Никаких prediction-подсказок.
    world_x: float | None = None
    world_y: float | None = None
    is_telegraph: bool = False  # NPC телеграф — не действие игрока
    dialogue_partner: str = ""


@dataclass
class CompletedAction:
    """Результат обработки действия. Pygame читает это."""

    action_id: str
    response: GameActionResponse | None
    error: BackendError | None
    completed_at: float


class ActionQueue:
    """
    Неблокирующая очередь: Pygame main thread → Worker thread → Pygame main thread.

    LLM latency 1-10 секунд — без этого Pygame заморозится на каждый запрос.

    Использование:
        queue = ActionQueue(gateway)
        queue.start()  # запускает worker daemon thread

        # В Pygame main thread (при вводе):
        action_id = queue.submit("бью гоблина")

        # В Pygame main loop (каждый кадр):
        result = queue.poll()  # None если ещё не готово
        if result:
            if result.error:
                message_log.append(f"[Ошибка] {result.error}")
            else:
                message_log.append(result.response.dm_response)

    def stop(self) при завершении.
    """

    def __init__(self, gateway: GameGateway) -> None:
        self._gateway = gateway
        self._input: Queue[_PendingAction | None] = Queue()
        self._output: Queue[CompletedAction] = Queue()
        self._worker: threading.Thread | None = None
        self._running = False
        # Telegraph: id текущего автономного хода (None = нет активного)
        self._telegraph_id: str | None = None

    def start(self) -> None:
        """Запускает worker thread. Потоко-безопасно."""
        if self._running:
            return
        self._running = True
        self._worker = threading.Thread(target=self._worker_loop, daemon=True)
        self._worker.start()

    def stop(self) -> None:
        """Останавливает worker thread."""
        self._running = False
        self._input.put(None)  # Сигнал завершения
        if self._worker:
            self._worker.join(timeout=5)
            self._worker = None

    def submit(
        self,
        campaign_id: str,
        player_name: str,
        action_text: str,
        player_x: float = 0.0,
        player_y: float = 0.0,
        world_x: float | None = None,
        world_y: float | None = None,
        dialogue_partner: str = "",
    ) -> str:
        """
        Добавить действие в очередь. Неблокирующий — возвращает сразу.

        Returns:
            action_id для сопоставления с результатом
        """
        action_id = uuid.uuid4().hex[:8]
        self._input.put(
            _PendingAction(
                action_id=action_id,
                campaign_id=campaign_id,
                player_name=player_name,
                action_text=action_text,
                submitted_at=time.monotonic(),
                player_x=player_x,
                player_y=player_y,
                world_x=world_x,
                world_y=world_y,
                dialogue_partner=dialogue_partner,
            )
        )
        return action_id

    def poll(self) -> CompletedAction | None:
        """
        Проверить готовый результат. Неблокирующий.
        Вызывать каждый кадр из Pygame main loop.

        Returns:
            CompletedAction если есть, иначе None
        """
        # B7-FIX: ловит только queue.Empty, не KeyboardInterrupt.
        import queue

        try:
            return self._output.get_nowait()
        except queue.Empty:
            return None
        except Exception as e:
            logger.error(f"[ACTION_QUEUE] poll failed: {e}")
            return None

    def pending_count(self) -> int:
        """Количество действий в очереди (для UI индикатора)."""
        return self._input.qsize()

    def submit_telegraph(
        self,
        campaign_id: str,
        player_name: str,
        player_x: float = 0.0,
        player_y: float = 0.0,
        world_x: float | None = None,
        world_y: float | None = None,
        action_text: str | None = None,
    ) -> str:
        """
        Автономный ход мира — NPC действуют пока игрок думает.
        Telegraph отменяется если игрок нажал Enter раньше.
        """
        action_id = uuid.uuid4().hex[:8]
        self._telegraph_id = action_id
        self._input.put(
            _PendingAction(
                action_id=action_id,
                campaign_id=campaign_id,
                player_name=player_name,
                action_text=action_text or "[TELEGRAPH: мир живёт, опиши что делают NPC]",
                submitted_at=time.monotonic(),
                player_x=player_x,
                player_y=player_y,
                world_x=world_x,
                world_y=world_y,
                is_telegraph=True,
            )
        )
        return action_id

    def cancel_telegraph(self) -> None:
        """
        Игрок нажал Enter — отменяем telegraph.
        Результат будет проигнорирован по telegraph_id.
        """
        self._telegraph_id = None

    def is_telegraph_result(self, result: "CompletedAction") -> bool:
        """Возвращает True если result — это завершённый telegraph (не отменённый)."""
        return result.action_id == self._telegraph_id

    def _worker_loop(self) -> None:
        """Цикл worker thread — берёт из input, вызывает gateway, кладёт в output."""
        while self._running:
            pending = self._input.get()
            if pending is None:
                # Сигнал завершения
                break

            try:
                # Помечаем action_text флагом для передачи в payload
                _text = pending.action_text
                if pending.is_telegraph:
                    _text = _TelegraphText(_text)
                response = self._gateway.send_action(
                    campaign_id=pending.campaign_id,
                    player_name=pending.player_name,
                    action_text=_text,
                    player_x=pending.player_x,
                    player_y=pending.player_y,
                    world_x=pending.world_x,
                    world_y=pending.world_y,
                    dialogue_partner=pending.dialogue_partner,
                )
                self._output.put(
                    CompletedAction(
                        action_id=pending.action_id,
                        response=response,
                        error=None,
                        completed_at=time.monotonic(),
                    )
                )
            except BackendError as e:
                self._output.put(
                    CompletedAction(
                        action_id=pending.action_id,
                        response=None,
                        error=e,
                        completed_at=time.monotonic(),
                    )
                )
            except Exception as e:
                self._output.put(
                    CompletedAction(
                        action_id=pending.action_id,
                        response=None,
                        error=BackendError(str(e)),
                        completed_at=time.monotonic(),
                    )
                )


# ═══════════════════════════════════════════════════════════════════════
# ФАБРИКА — вместо singleton
# ═══════════════════════════════════════════════════════════════════════


def create_game_gateway(
    base_url: str | None = None,
    timeout_sec: int = 30,
) -> tuple[GameGateway, ActionQueue]:
    """AUDIT #22/#5: без явного base_url берём ENIGMA_BACKEND_URL из окружения."""
    if base_url is None:
        import os

        base_url = os.environ.get("ENIGMA_BACKEND_URL", "http://127.0.0.1:8000")
    """
    Создаёт gateway с fallback: HTTP приоритет, Direct при обрыве.

    Pygame вызывает только этот метод — не знает про транспорт.

    Returns:
        (gateway, action_queue)
    """
    # Primary — HTTP через FastAPI
    transport = HttpClient(base_url=base_url, timeout_sec=timeout_sec)
    contract = BackendContract(transport)
    http_gateway = HttpGameGateway(contract)

    # Fallback — прямой вызов GameLoop без сети
    direct_gateway = DirectGameGateway()

    # Обёртка с автоматическим переключением
    gateway: GameGateway = FallbackGateway(http_gateway, direct_gateway)
    queue = ActionQueue(gateway)
    return gateway, queue


# ── Read-only запросы состояния (не через gateway) ────────────────────


def get_world_state(
    campaign_id: str,
    after_tick: int | None = None,
    base_url: str = "http://127.0.0.1:8000",
) -> dict | None:
    """Запрос снимка мира. Read-only, не идёт через GameGateway.

    Frontend вызывает для рендера NPC из WorldSnapshotDTO.
    Возвращает None при ошибке или 304 — frontend отрендерит без обновления.
    """
    try:
        client = HttpClient(base_url=base_url)
        params = f"campaign_id={campaign_id}"
        if after_tick is not None:
            params += f"&after_tick={after_tick}"
        return client.get(f"/api/world_state?{params}")
    except Exception:
        return None
