# path: backend/tests/sandbox/probes/scenario_player.py
# Назначение: сценарный проигрыватель контрольных срезов (ТЗ Ориентир-1, ревизия
#   2026-12-15, §«Контрольные срезы»). Ход игрока — боевым путём
#   ChatTurnRequest -> game_loop.run_turn; паузы — idle_tick. Прямая постановка
#   в DialogueQueue запрещена ТЗ (обходит путь игрока).
# Зависимости: backend/tests/IPT.py (_bootstrap_minimal_world — сборка мира
#   переиспользуется из dialogue_live_probe, не копируется),
#   app.models.schemas, app.services.player_session_service.
# Основные сущности: _install_rules_stub (фиксированная заглушка LLM),
#   ScenarioRunner, compare_files (детерминизм rules), main().

from __future__ import annotations

import argparse
import asyncio
import itertools
import hashlib
import json
import os
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

_BACKEND = Path(__file__).resolve().parents[3]
for _p in (str(_BACKEND), str(_BACKEND / "tests")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

# 2.19 (D1): import os нужен live-ветке main() — см. комментарий там.

# Fallback-тексты боевого контракта (диалог/DM): помечаются в логе как fallback.
_FALLBACK_TEXTS = {"Ничего не произошло.", "…", "...", "*невнятно*"}

# Пулы фраз rules-стаба. Выбор — md5 промпта: детерминизм между процессами
# (прецедент MockProvider._deterministic_pick, ADR-O-399 Iter2). Кириллица и
# без "[" — иначе валидатор режет ответ как не-русский / эхо протокола.
_RULES_PHRASES: dict[str, list[str]] = {
    "dm": [
        "Таверна гудит негромко: эль, разговоры и запах жаркого.",
        "Вокруг тебя обычный вечер Серебряного Волка, ничего не меняется.",
        "Свет очага дрожит на стене, разговоры текут своим чередом.",
        "Дверь скрипит, впуская холодный воздух с улицы.",
    ],
    "npc": [
        "Я тебя слышу, путник.",
        "Хм, что за вопрос посреди вечера?",
        "Такое услышать не ожидал, но отвечу честно.",
        "Не ко всему я готов ответить, но скажу как есть.",
        "Хочешь правду? Она скучнее слухов.",
    ],
    "world": [
        "В таверне идёт обычная вечерняя возня.",
        "Кто-то стучит кружкой по столу, требуя добавки.",
        "Трактирщик вытирает стойку и поглядывает на гостей.",
    ],
}
_RULES_DEFAULT = ["Пусть будет так."]

# Шаг «Верный рассказчик» (Ориентир-1, ревизия 2026-12-21, п.1): механическая
# атрибуция того, чья речь/действие показаны игроку как ответ (dm_response),
# против адресата хода (dialogue_partner). Эвристика v1: явный префикс
# «Имя:», иначе первое вхождение стема; формы покрывают падежи и опечатку
# «Торрин» из живых логов. Ретро-калибровка по логам: live2 7/8, final 3/8 —
# совпадает с человеческой оценкой предшественника.
_NPC_STEMS: dict[str, list[str]] = {
    "maid_lusya": ["Люс"],
    "guard_borko": ["Борк", "Борьк"],
    "blacksmith_orm": ["Орм"],
    "merchant_goran": ["Горан"],
    "tavern_keeper_torn": ["Торн", "Торр"],
    "thief_shadow": ["Тень", "Тени"],
}
_SILENCE_BODIES: set[str] = {"", "…", "..."}


def _npc_by_head(head: str) -> str:
    """npc_id по фрагменту с именем; пустая строка — не опознан."""
    for npc_id, forms in _NPC_STEMS.items():
        if any(form in head for form in forms):
            return npc_id
    return ""


def _who_narrates(text: str) -> str:
    """Автор речи/действия в dm_response; "none" — имён NPC в тексте нет.

    Префикс «Имя:» имеет приоритет; иначе — чей стем встречен первым.
    """
    import re

    m = re.match(r"^\s*([А-ЯЁA-Z][^:\n]{1,40}):\s", text)
    if m:
        npc_id = _npc_by_head(m.group(1))
        if npc_id:
            return npc_id
    best, best_pos = "", len(text)
    for npc_id, forms in _NPC_STEMS.items():
        for form in forms:
            pos = text.find(form)
            if pos != -1 and pos < best_pos:
                best, best_pos = npc_id, pos
    return best or "none"


def _partner_replied(reactions: list[str], partner: str) -> bool:
    """Реплика адресата есть в npc_reactions («Имя: текст») и не молчание («…»)."""
    import re

    for item in reactions:
        m = re.match(r"^\s*([^:\n]{1,40}):\s*(.*)$", item, re.S)
        if not m:
            continue
        if _npc_by_head(m.group(1)) == partner and m.group(2).strip() not in _SILENCE_BODIES:
            return True
    return False

# К0-б: журнал промптов стаба (диагностика недетерминизма md5-выбора).
_PROMPT_LOG: Path | None = None

_PROMPT_LOCK: Any = None


def _log_prompt_call(agent_name: str, prompt: str) -> None:
    """2.18 (D12): единая запись промпта в prompts.txt — и в rules, и в live."""
    global _PROMPT_LOCK
    if _PROMPT_LOG is None:
        return
    if _PROMPT_LOCK is None:
        import threading

        _PROMPT_LOCK = threading.Lock()
    with _PROMPT_LOCK:
        with _PROMPT_LOG.open("a", encoding="utf-8") as f:
            f.write(
                "--- call ---" + chr(10)
                + f"md5={hashlib.md5(prompt.encode('utf-8')).hexdigest()}" + chr(10)
                + f"agent={agent_name}" + chr(10)
                + f"prompt={prompt!r}" + chr(10)
            )


def _rules_reply(agent_name: str, prompt: str) -> str:
    """Детерминированный ответ стаба: md5 промпта -> индекс в пуле фраз."""
    pool = _RULES_PHRASES.get(agent_name, _RULES_DEFAULT)
    idx = int(hashlib.md5(prompt.encode("utf-8")).hexdigest(), 16) % len(pool)
    return pool[idx]


def _install_rules_stub() -> None:
    """Фиксированная заглушка LLM для режима rules (прецедент mock_model_router из conftest).

    Production MockProvider не годится: его ответы с префиксом "[Mock]" валидатор
    обязан отклонять как не-русскую речь — все реплики ушли бы в fallback-молчание.
    """
    from app.services.llm.router import ModelRouter

    def _request_for_agent(
        self: ModelRouter,
        agent_name: str,
        prompt: str,
        params: Any = None,
        system_prompt: str | None = None,
        priority: str = "canonical",
    ) -> str:
        _log_prompt_call(agent_name, prompt)
        return _rules_reply(agent_name, prompt)

    async def _request(
        self: ModelRouter,
        capability: str,
        prompt: str,
        params: Any = None,
        system_prompt: str | None = None,
    ) -> str:
        # Биографии ждут JSON по GBNF-схеме: честный пустой объект ->
        # DecompositionError -> громкий лог. Поведение детерминировано.
        return "{}"

    ModelRouter.request_for_agent = _request_for_agent
    ModelRouter.request = _request


def _install_live_prompt_log() -> None:
    """2.18 (D12): в live тоже писать prompts.txt — без него отладка промптов слепая.

    Обёртка над боевым ModelRouter.request_for_agent: поведение не меняется,
    промпт логируется ДО запроса (виден даже при отказе RE-D2/таймауте).
    """
    from app.services.llm.router import ModelRouter

    _original = ModelRouter.request_for_agent

    def _logged_request_for_agent(self: Any, *args: Any, **kwargs: Any) -> str:
        agent_name = args[0] if args else kwargs.get("agent_name", "?")
        prompt = args[1] if len(args) > 1 else kwargs.get("prompt", "")
        _log_prompt_call(str(agent_name), str(prompt))
        return _original(self, *args, **kwargs)  # type: ignore[no-any-return]

    ModelRouter.request_for_agent = _logged_request_for_agent


def _install_sync_executor(world: Any) -> None:
    """К0-б-Е (ТЗ ревизия 2026-12-17): детерминированная доставка реплик в rules.

    Подменяет _executor_pool у TaskScheduler исполнителем, который выполняет
    задачу СРАЗУ на вызывающем потоке и возвращает готовый Future - тик
    прибытия реплики перестаёт зависеть от скорости рабочего потока
    (находка проверки 2026-12-17: гонка тика доставки). Боевой
    task_scheduler.py не меняется. Корректность: _process_tasks_async -
    обычная def (task_scheduler.py:763); asyncio.wrap_future на уже
    завершённом Future отдаёт результат без гонки.
    """
    from concurrent.futures import Future

    class _SyncExecutor:
        def submit(self, fn: Any, *args: Any, **kwargs: Any) -> Future:
            fut: Future = Future()
            try:
                fut.set_result(fn(*args, **kwargs))
            except BaseException as exc:  # noqa: BLE001 - контракт Future
                fut.set_exception(exc)
            return fut

        def shutdown(self, wait: bool = True) -> None:
            # Совместимость с ThreadPoolExecutor; живых вызовов нет (grep).
            pass

    world.game_loop._get_task_scheduler()._executor_pool = _SyncExecutor()


class ScenarioRunner:
    """Исполняет шаги сценария, пишет JSONL-лог (строка на событие, §ТЗ)."""

    def __init__(self, world: Any, out_path: Path, player_name: str) -> None:
        self._world = world
        self._out = out_path.open("w", encoding="utf-8")
        self._player_name = player_name
        self._stats: dict[str, int] = {
            "turns": 0, "fallbacks": 0, "errors": 0, "idle_ticks": 0,
            # Метрика «верный рассказчик» (п.1 ревизии 2026-12-21).
            "narrator_ok": 0, "narrator_hijack": 0, "narrator_absent": 0,
            "reactions_ok": 0, "reactions_missing": 0,
            "frame_leaks": 0, "binding_ok": 0,
        }
        # К0-б шаг 1: read-only tap шины — тик обработки и порядковый номер
        # каждого события. Наблюдение мир не мутирует (Закон XI); демонтаж в
        # finally (прецедент ObservabilityTap ADR-O-361 / tap-окно ADR-O-421).
        # seq — itertools.count(): события могут публиковаться из рабочего
        # потока, += под GIL не атомарен.
        self._seq = itertools.count()
        self._current_step = 0
        self._event_buffer: list[dict[str, Any]] = []
        self._tap_handler: Any = None
        self._tap_types: list[Any] = []
        self._install_event_tap()

    def _log(self, **fields: Any) -> None:
        # wall_ts — §15.2-допустимая метка для человека; симуляцией не читается,
        # из сравнения детерминизма исключается (--compare).
        record = {"wall_ts": datetime.now(timezone.utc).isoformat(), **fields}
        self._out.write(json.dumps(record, ensure_ascii=False) + "\n")
        self._out.flush()

    def _install_event_tap(self) -> None:
        """Подписка на ВСЕ EventType: шапка события + payload-поля реплик.

        PROBE-F (вердикт Мастера 2026-12-28): триггер пробы должен находить
        момент по цифрам — «Торнин кричит на Люсю» = фильтр по говорящему/
        получателю/эмоции/громкости. Реплика живёт в payload события —
        эти поля поднимаются в запись тапа (данные игры, тест их читает)."""
        from app.services.events.event_bus import get_event_bus
        from app.services.events.event_types import EventType

        def _on_event(event: Any) -> None:
            payload = event.payload if isinstance(event.payload, dict) else {}
            self._event_buffer.append(
                {
                    "seq": next(self._seq),
                    "kind": "event",
                    "type": str(event.type),
                    # V-LUCY-01 Этап B: сквозной event_id (EventBus identity,
                    # ADR-O-404) в трассе — звено «перцепция» обязано нести
                    # тот же id, что память/claim (мост provenance).
                    "event_id": str(getattr(event, "id", "") or ""),
                    "source": str(event.source),
                    # 3.0 (D2): SOCIAL_ACTION публикует цель под ключом "target"
        # (контракт SocialActionSubscriber), NPC-события — "target_id".
        # Писатель читает оба, иначе live-журнал показывает пустой target
        # при корректном роутинге.
        "target": str(payload.get("target_id") or payload.get("target") or ""),
                    "npc_id": str(payload.get("npc_id") or ""),
                    "audience": str(payload.get("audience") or ""),
                    "emotional_state": str(payload.get("emotional_state") or ""),
                    "exposure_semantic": str(payload.get("exposure_semantic") or ""),
                    "step": self._current_step,
                    "tick": self._world.tick,
                    "event_tick": payload.get("event_tick"),
                    "game_time": self._world.game_time_seconds,
                }
            )

        self._tap_handler = _on_event
        self._tap_types = list(EventType)
        bus = get_event_bus()
        for et in self._tap_types:
            bus.subscribe(et, _on_event)

    def _remove_event_tap(self) -> None:
        from app.services.events.event_bus import get_event_bus

        if self._tap_handler is None:
            return
        bus = get_event_bus()
        for et in self._tap_types:
            bus.unsubscribe(et, self._tap_handler)
        self._tap_handler = None
        self._tap_types = []

    def _flush_events(self) -> None:
        self._stats["events_logged"] = len(self._event_buffer)
        for rec in self._event_buffer:
            self._log(**rec)
        self._event_buffer.clear()

    def _snapshot_positions(self) -> dict[str, Any]:
        # Позиции через TestWorld (npc_position — тот же канал, что инварианты
        # IPT): форма last_world_snapshot["npc_positions"] варьируется между
        # фазами тика, прямой разбор дал пустой словарь в дымовом прогоне.
        out: dict[str, Any] = {}
        for nid in self._world.npc_ids:
            try:
                pos = self._world.npc_position(nid)
            except Exception:
                continue
            if pos:
                out[str(nid)] = pos
        return out

    def _spoke_to_player(self, step_no: int) -> list[str]:
        """Источники npc_spoke→player на шаге step_no (механическая привязка)."""
        out: list[str] = []
        for rec in self._event_buffer:
            if (
                rec.get("kind") == "event"
                and rec.get("type") == "npc_spoke"
                and rec.get("target") == "player"
                and rec.get("step") == step_no
            ):
                src = str(rec.get("source") or "")
                if src and src not in out:
                    out.append(src)
        return out

    async def do_turn(self, step_no: int, step: dict[str, Any]) -> None:
        self._current_step = step_no
        from app.models.schemas import ChatTurnRequest, PlayerAction
        from app.services.player_session_service import player_session_service

        campaign_id = self._world.campaign_id
        player_session_service.heartbeat(campaign_id, self._player_name)
        # Диагностика 2027-01-02: location был захардкожен как
        # "tavern_silver_wolf" — файл/ID не существуют (реальный: "tavern",
        # DEFAULT_LOCATION_ID). Из-за этого fallback позиции игрока
        # (scene_init._resolve_player_position_fallback) не находил
        # player_spawn, игрок не регистрировался в npc_positions и
        # текстовый «подойти» был нем (ранa пробы Б PROBE-01).
        from app.core.constants import DEFAULT_LOCATION_ID

        req = ChatTurnRequest(
            campaign_id=campaign_id,
            world_id="world_1",
            location=DEFAULT_LOCATION_ID,
            actions=[PlayerAction(player_name=self._player_name, action=step["action"])],
            dialogue_partner=step.get("partner"),
        )
        self._log(
            step=step_no, kind="turn_submit", who="player", to=step.get("partner"),
            text=step["action"], expect=step.get("expect"),
            tick=self._world.tick, game_time=self._world.game_time_seconds,
        )
        try:
            resp = await self._world.game_loop.run_turn(req)
        except Exception as exc:  # честная строка ошибки в лог; прогон продолжается
            self._stats["errors"] += 1
            self._log(step=step_no, kind="turn_error", error=f"{type(exc).__name__}: {exc}")
            return
        self._stats["turns"] += 1
        dm_text = str(getattr(resp, "dm_response", "") or "")
        is_fallback = dm_text.strip() in _FALLBACK_TEXTS or bool(getattr(resp, "llm_degraded", False))
        if is_fallback:
            self._stats["fallbacks"] += 1
        # Метрика «верный рассказчик»: автор показанного ответа против адресата.
        partner = str(step.get("partner") or "")
        narrator = _who_narrates(dm_text)
        narrator_ok = bool(partner) and narrator == partner
        if partner:
            if narrator_ok:
                self._stats["narrator_ok"] += 1
            elif narrator == "none":
                self._stats["narrator_absent"] += 1
            else:
                self._stats["narrator_hijack"] += 1
        reactions = [str(x) for x in (getattr(resp, "npc_reactions", []) or [])]
        reactions_ok = _partner_replied(reactions, partner)
        if partner:
            if reactions_ok:
                self._stats["reactions_ok"] += 1
            else:
                self._stats["reactions_missing"] += 1
        frame_leak = ("Действие игрока" in dm_text) or ("взаимодействие с" in dm_text)
        if frame_leak:
            self._stats["frame_leaks"] += 1
        spoke_sources = self._spoke_to_player(step_no)
        binding_ok = bool(partner) and spoke_sources == [partner]
        if binding_ok:
            self._stats["binding_ok"] += 1
        self._log(
            step=step_no, kind="turn_result", tick=self._world.tick,
            game_time=self._world.game_time_seconds, dm_response=dm_text,
            npc_reactions=list(getattr(resp, "npc_reactions", []) or []),
            world_changes=list(getattr(resp, "world_changes", []) or []),
            llm_degraded=bool(getattr(resp, "llm_degraded", False)),
            fallback=is_fallback, expect=step.get("expect"),
            npc_positions=self._snapshot_positions(),
            narrator=narrator, narrator_ok=narrator_ok,
            reactions_ok=reactions_ok, frame_leak=frame_leak,
            spoke_to_player=spoke_sources, binding_ok=binding_ok,
        )

    async def do_idle(self, step_no: int, ticks: int, cap: int) -> None:
        self._current_step = step_no
        from app.services.player_session_service import player_session_service

        effective = min(ticks, cap) if cap else ticks
        campaign_id = self._world.campaign_id
        for done in range(1, effective + 1):
            self._world.idle_tick()
            self._stats["idle_ticks"] += 1
            if done % 200 == 0:
                # TTL сессии 120 wall-сек: долгий idle обязан продлевать heartbeat,
                # иначе следующий ход получит 412 (routes.py:716).
                player_session_service.heartbeat(campaign_id, self._player_name)
                self._log(
                    step=step_no, kind="idle_progress", done=done, of=effective,
                    tick=self._world.tick, game_time=self._world.game_time_seconds,
                    npc_positions=self._snapshot_positions(),
                )
        self._log(
            step=step_no, kind="idle_done", requested=ticks, done=effective,
            tick=self._world.tick, game_time=self._world.game_time_seconds,
        )

    def _resolve_loc(self) -> str:
        """Локация сцены для приёмника: проверенная, с fallback на стартовую."""
        if not hasattr(self, "_loc_id"):
            loc = "tavern_silver_wolf"
            try:
                if self._world.game_loop.get_scene_state(self._world.campaign_id, loc) is None:
                    loc = str(self._world.game_loop.find_starting_location(self._world.campaign_id))
            except Exception:
                pass
            self._loc_id = loc
        return self._loc_id

    @staticmethod
    def _xy_of(entry: Any) -> list[float] | None:
        """xy из записи npc_positions: dict{x,y} или [x,y,...]; иначе None."""
        for key in ("local_position", "position"):
            v = entry.get(key) if isinstance(entry, dict) else None
            if isinstance(v, dict):
                try:
                    return [float(v["x"]), float(v["y"])]
                except Exception:
                    continue
            if isinstance(v, (list, tuple)) and len(v) >= 2:
                try:
                    return [float(v[0]), float(v[1])]
                except Exception:
                    continue
        return None

    def do_clock(self, step_no: int) -> None:
        """Спецшаг ускорения (4.0б/сценарий 3): замер времени/дня/позиций NPC.

        Read-only (Закон XI): читает scene_state через боевой game_loop.
        dist_since_prev — прямое расстояние xy от предыдущего clock-шага.
        """
        import math

        from app.services.chronicle.age_math import memory_day

        loc = self._resolve_loc()
        scene = self._world.game_loop.get_scene_state(self._world.campaign_id, loc) or {}
        pos = scene.get("npc_positions", {}) or {}
        if not hasattr(self, "_last_xy"):
            self._last_xy: dict[str, list[float]] = {}
        out: dict[str, Any] = {}
        for npc_id, entry in sorted(pos.items()):
            if not isinstance(entry, dict):
                continue
            xy = self._xy_of(entry)
            dist = None
            if xy is not None and str(npc_id) in self._last_xy:
                dx = xy[0] - self._last_xy[str(npc_id)][0]
                dy = xy[1] - self._last_xy[str(npc_id)][1]
                dist = round(math.hypot(dx, dy), 3)
            if xy is not None:
                self._last_xy[str(npc_id)] = xy
            out[str(npc_id)] = {
                "xy": xy,
                "local": entry.get("local_position"),
                "dist_since_prev": dist,
            }
        gt = int(self._world.game_time_seconds)
        self._log(
            step=step_no, kind="clock", loc=loc, tick=self._world.tick,
            game_time=gt, day=memory_day(gt),
            scene_time_scale=scene.get("time_scale"),
            positions=out,
        )

    def do_set_time_scale(self, step_no: int, value: int) -> None:
        """«Кнопка скорости» боевым путём: B1.4-RECV GameLoop.save_scene_state.

        Тот же санкционированный канал, что клавиши 1/2/6/12 в game_screen:
        whitelist-приёмник требует npc_positions.player (иначе честный
        отказ) и принимает time_scale только int 1..50 (гвард приёмника
        и tick_orchestrator.py:2805). Fail-loud: нет player-записи —
        явная ошибка в журнал, не тихий пропуск.
        """
        gl = self._world.game_loop
        loc = self._resolve_loc()
        cid = self._world.campaign_id
        current = gl.get_scene_state(cid, loc) or {}
        player_entry = (current.get("npc_positions") or {}).get("player")
        if not isinstance(player_entry, dict) or not player_entry:
            self._log(step=step_no, kind="set_time_scale", requested=int(value),
                      error="player entry отсутствует в scene_state — приёмник откажет")
            return
        payload = {
            "location_id": loc,
            "npc_positions": {"player": player_entry},
            "time_scale": int(value),
        }
        gl.save_scene_state(cid, payload)
        after = gl.get_scene_state(cid, loc) or {}
        self._log(
            step=step_no, kind="set_time_scale", requested=int(value),
            applied=after.get("time_scale"), loc=loc,
            tick=self._world.tick, game_time=int(self._world.game_time_seconds),
        )
    def do_memory_dump(self, step_no: int, step: dict[str, Any]) -> None:
        """Спецшаг памяти (4.3-приёмка): read-only снимок event_memories в JSONL.

        Селективно: только npc_id из step["npcs"] (или все, если пуст).
        Детерминизм: сортировка по (npc_id, id); поля — колонки схемы.
        Read-only: mode=ro (Закон XI — наблюдение мир не мутирует).
        """
        import ast
        import sqlite3

        from app.core.config import settings

        _raw_npcs = step.get("npcs", [])
        if isinstance(_raw_npcs, str):
            # Сценарий даёт npcs строкой-литералом "['a','b']" — парсим честно
            # (посимвольный обход ломал фильтр: count=0 при непустой памяти).
            try:
                _raw_npcs = ast.literal_eval(_raw_npcs)
            except (ValueError, SyntaxError):
                _raw_npcs = [_raw_npcs]
        npcs = [str(n) for n in _raw_npcs]
        db_path = Path(settings.saves_dir) / "enigma_memory.db"
        if not db_path.exists():
            self._log(step=step_no, kind="memory_dump", error=f"no db: {db_path}")
            return
        conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
        try:
            _cols = (
                "id, npc_id, event_type, day, tick, provenance, summary,"
                " is_secret, known_by_json, hidden_from_json,"
                " is_compressed, compressed_from_json, related_claim_ids_json,"
                " event_id, perspective"
            )
            if npcs:
                rows = conn.execute(
                    f"SELECT {_cols}"
                    f" FROM event_memories WHERE npc_id IN ({','.join('?' * len(npcs))})"
                    " ORDER BY npc_id, id",
                    npcs,
                ).fetchall()
            else:
                rows = conn.execute(
                    f"SELECT {_cols} FROM event_memories ORDER BY npc_id, id"
                ).fetchall()
        finally:
            conn.close()
        def _j(v: Any) -> Any:
            try:
                return json.loads(v) if v else []
            except (TypeError, ValueError):
                return ["<unparsable>"]

        records = [
            {
                "id": r[0], "npc_id": r[1], "event_type": r[2],
                "day": r[3], "tick": r[4], "provenance": r[5],
                "summary": (r[6] or "")[:160],
                # 4.3/этап-8: полный контракт снимка — приватность,
                # сжатие, мост память↔утверждения.
                "is_secret": bool(r[7]),
                "known_by": _j(r[8]),
                "hidden_from": _j(r[9]),
                "is_compressed": bool(r[10]),
                "compressed_from": _j(r[11]),
                "related_claim_ids": _j(r[12]),
                # V-LUCY-01 Этап B: сквозная идентичность записи памяти
                # (event_id, ADR-O-404) и роль записывающего (MEM-1).
                "event_id": r[13] or "",
                "perspective": r[14] or "",
            }
            for r in rows
        ]
        self._log(
            step=step_no, kind="memory_dump",
            tick=self._world.tick, game_time=self._world.game_time_seconds,
            npcs=npcs, count=len(records), records=records,
        )
    async def run(self, steps: list[dict[str, Any]], idle_cap: int) -> dict[str, int]:
        try:
            for step in steps:
                step_no = int(step["step"])
                kind = step["type"]
                if kind == "idle_ticks":
                    await self.do_idle(step_no, int(step["ticks"]), idle_cap)
                elif kind == "turn":
                    await self.do_turn(step_no, step)
                elif kind == "memory_dump":
                        self.do_memory_dump(step_no, step)
                elif kind == "clock":
                        self.do_clock(step_no)
                elif kind == "set_time_scale":
                        self.do_set_time_scale(step_no, int(step["value"]))
                else:
                    raise ValueError(f"Неизвестный тип шага: {kind}")
        finally:
            # События пишутся и при падении шага; демонтаж tap обязателен:
            # singleton шины живёт дольше прогона.
            try:
                self._flush_events()
            finally:
                self._remove_event_tap()
                self._out.close()
        return self._stats


def compare_files(a: Path, b: Path, limit: int = 20) -> int:
    """Сравнение двух прогонов rules: без wall_ts (единственное §15.2-поле)."""

    def canon(path: Path) -> list[str]:
        lines: list[str] = []
        for line in path.read_text(encoding="utf-8").splitlines():
            rec = json.loads(line)
            rec.pop("wall_ts", None)
            lines.append(json.dumps(rec, ensure_ascii=False, sort_keys=True))
        return lines

    la, lb = canon(a), canon(b)
    diffs = 0
    for i, (x, y) in enumerate(zip(la, lb)):
        if x != y:
            diffs += 1
            if diffs <= limit:
                print(f"DIFF #{diffs} строка {i + 1}:\n  A: {x}\n  B: {y}")
    if len(la) != len(lb):
        print(f"ДЛИНЫ РАЗНЫЕ: A={len(la)}, B={len(lb)}")
        diffs += abs(len(la) - len(lb))
    print("ИТОГО:", "MISMATCH" if diffs else "MATCH")
    return 1 if diffs else 0


def _hash_data_dir(real_data_dir: str) -> dict:
    """2.15б: sha256-хеши файлов data_dir (минус logs/__pycache__/replay.db*) — автогейт изоляции."""
    import hashlib

    root = Path(real_data_dir)
    hashes: dict = {}
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        lowered = {part.lower() for part in path.parts}
        if "__pycache__" in lowered or "logs" in lowered:
            continue
        if path.name.startswith("replay.db"):
            continue
        hashes[path.relative_to(root).as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()
    return hashes


def _isolated_data_copy(real_data_dir: str) -> str:
    """2.15б: свежая копия backend/data во временную папку (прецедент DriftLaboratory S268).

    Каждый прогон (в т.ч. параллельный) получает свою копию; живой data_dir не пишется.
    """
    import shutil

    dst = Path(tempfile.mkdtemp(prefix="scenario_data_"))
    shutil.copytree(
        real_data_dir,
        dst,
        dirs_exist_ok=True,
        ignore=shutil.ignore_patterns("replay.db*", "logs", "__pycache__"),
    )
    return str(dst)


def main() -> None:
    # Л2/Л5-наблюдаемость: без настройки Python печатает только WARNING+ —
    # гейты [SPEECH_ACT]/[COMPRESSOR] (INFO) в прогонах были невидимы.
    import logging

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    parser = argparse.ArgumentParser(description="Сценарный проигрыватель К0 (режимы rules/live)")
    parser.add_argument("--scenario", help="JSON сценария (обязателен вне режима --compare)")
    parser.add_argument("--mode", choices=["rules", "live"], help="Обязателен вне режима --compare")
    parser.add_argument("--tag", default="run1", help="Суффикс файла лога")
    parser.add_argument("--out-dir", default="docs/playtests/0.5.4.8.4")
    parser.add_argument("--player-name", default="Tester")
    parser.add_argument("--idle-cap", type=int, default=0, help="Ограничитель idle-тиков для дымового прогона (0 = без ограничения)")
    parser.add_argument("--compare", nargs=2, metavar=("A", "B"), help="Сравнить два JSONL-лога (детерминизм rules)")
    args = parser.parse_args()
    if not args.compare and (not args.scenario or not args.mode):
        parser.error("--scenario и --mode обязательны вне режима --compare")

    if args.compare:
        raise SystemExit(compare_files(Path(args.compare[0]), Path(args.compare[1])))

    from app.core.config import settings

    # 2.15б: снимок хешей ЖИВОГО backend/data до прогона (автогейт в конце).
    _real_data_dir = str(settings.data_dir)
    _data_hashes_before = _hash_data_dir(_real_data_dir)

    if args.mode == "live":
        # Автоподъём LLM — идея IPT: ensure_llm(label=...) — discovery + spawn
        # Host (:8182, если мёртв) + POST /ensure (respawn llama-server, если
        # мёртв). release_lease регистрируется в atexit ВНУТРИ SDK; Host и
        # llama-server переживают shutdown управляющего процесса (прецедент
        # IPT, вердикт Мастера) — сценарий сервером не владеет, ручной
        # llama_boot.py перед live-прогоном больше не требуется.
        from app.services.llm.runtime.client import ensure_llm

        ensure_llm(label="scenario_player")
        # §19.1.4: порт/URL — только из settings, хардкоды запрещены.
        base = (settings.llama_cpp_server_url or "").rstrip("/")
        if not base:
            raise SystemExit("live: settings.llama_cpp_server_url пуст — серверный режим LLM не настроен")
        # Health после ensure_llm — верификационный гейт, а не требование
        # ручного подъёма: падаем, только если Host не смог обеспечить сервер.
        try:
            import urllib.request

            with urllib.request.urlopen(f"{base}/health", timeout=5) as r:
                alive = r.status == 200
        except Exception:
            alive = False
        if not alive:
            raise SystemExit("live: llama не отвечает на /health после ensure_llm — Host broker не смог обеспечить сервер")
        _install_live_prompt_log()

        # 2.19 (D1): live повторяет окружение main.py (main.py:26, setdefault)
        # — D8P_ENABLED (IntelligenceQueue, ADR-O-382). Без флага стенд шёл
        # inline-путём экстракции из потока публикатора: RE-D2-детектор ронял
        # request_for_agent ("extraction failed"), память из диалогов не
        # писалась. В проде экстракция уходит в очередь на executor-пул
        # TaskScheduler (проводка в game_loop безусловная). rules-режим флаг
        # НЕ получает: асинхронная arrival-экстракция сломала бы принятый
        # детерминизм К0-б-Е (sync-executor).
        os.environ.setdefault("D8P_ENABLED", "1")
    else:
        _install_rules_stub()
        # rules-режиму LLM не нужен: module-level ensure_llm в IPT шёл бы в
        # Host broker (:8182) и подвешивал прогон на health-таймаутах, когда
        # хост не поднят. Глушим ДО import IPT — IPT импортирует заглушку.
        import app.services.llm.runtime.client as _llm_client

        _llm_client.ensure_llm = lambda label="", pinned=False: ""

    # Чистая копия кампании: saves в темп, backend/data не пишем (§ТЗ).
    settings.saves_dir = tempfile.mkdtemp(prefix="scenario_saves_")

    # 2.15б: изоляция backend/data — прогон работает на своей копии
    # (S268-прецедент: часть записи уходит в живой data_dir относительными
    # путями; у параллельных прогонов копии свои).
    settings.data_dir = _isolated_data_copy(_real_data_dir)
    print(f"[scenario_player] изоляция: saves={settings.saves_dir} data={settings.data_dir}")

    import IPT  # noqa: PLC0415 — sys.path дополнен выше; сборка мира переиспользуется

    world = IPT._bootstrap_minimal_world()
    if args.mode == "rules":
        # К0-б-Е: подмена только в rules - боевой пул потоков не трогаем.
        _install_sync_executor(world)

    scenario = json.loads(Path(args.scenario).read_text(encoding="utf-8"))
    steps = scenario["steps"] if isinstance(scenario, dict) else scenario
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"{args.mode}_{args.tag}.jsonl"
    global _PROMPT_LOG
    _PROMPT_LOG = out_dir / f"{args.mode}_{args.tag}.prompts.txt"

    from app.services.player_session_service import player_session_service

    player_session_service.select_player(world.campaign_id, args.player_name)
    print(f"[scenario_player] старт: mode={args.mode} tag={args.tag} campaign={world.campaign_id} лог={out_path}")
    stats = asyncio.run(ScenarioRunner(world, out_path, args.player_name).run(steps, args.idle_cap))
    print(f"[scenario_player] ИТОГО: {stats}")
    _n = stats.get("narrator_ok", 0) + stats.get("narrator_hijack", 0)
    print(
        "[scenario_player] МЕТРИКА «верный рассказчик»: "
        f"верен {stats.get('narrator_ok', 0)}/{_n}"
        f", захват {stats.get('narrator_hijack', 0)}"
        f", без автора {stats.get('narrator_absent', 0)}"
        f", реплика адресата в реакциях {stats.get('reactions_ok', 0)}"
        f"/{stats.get('reactions_ok', 0) + stats.get('reactions_missing', 0)}"
        f", привязка npc_spoke {stats.get('binding_ok', 0)}"
        f", протечек рамки {stats.get('frame_leaks', 0)}"
    )

    # 2.15б: автогейт — живой backend/data обязан остаться байт-в-байт тем же.
    _data_hashes_after = _hash_data_dir(_real_data_dir)
    if _data_hashes_after != _data_hashes_before:
        _drift = sorted(
            key
            for key in set(_data_hashes_before) | set(_data_hashes_after)
            if _data_hashes_before.get(key) != _data_hashes_after.get(key)
        )
        print("[scenario_player] АВТОГЕЙТ ПРОВАЛЕН: живой backend/data изменился за прогон:", file=sys.stderr)
        for key in _drift[:20]:
            before = _data_hashes_before.get(key, "<новый файл>")
            after = _data_hashes_after.get(key, "<удалён>")
            print(f"  {key}: {before[:12]} -> {after[:12]}", file=sys.stderr)
        raise SystemExit(2)
    print(f"[scenario_player] автогейт изоляции: backend/data не изменён ({len(_data_hashes_after)} файлов)")


if __name__ == "__main__":
    main()
