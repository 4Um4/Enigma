# path: backend/tests/sandbox/probes/frame_probe.py
# Назначение: PROBE-01 «проба кадра» — визуальный ревью-контур без запуска
#   игры (ТЗ PROBE-01). Прогоняет сценарий headless (переиспользует сборку мира
#   и шаги scenario_player), отбирает кадры по тику / событию / предикату,
#   экспортирует снапшоты (snapshots.jsonl), дергает рендерер
#   frontend/probe_frame_renderer.py (SDL dummy), пишет манифест
#   probe_manifest.json, state_diff.csv, контактные листы.
#   Канонические запросы Мастера (ТЗ §1/§9):
#   А) «сидение НПС, 24 игровые сутки»:
#     python backend/tests/sandbox/probes/frame_probe.py \
#       --scenario backend/tests/sandbox/probes/scenario_sutki_taverna.json \
#       --mode rules --tag sit_24h --until +24h \
#       --filter predicate:npc_sitting --pack-size 120 --sample 1m \
#       --out-dir docs/playtests/0.5.4.9.4/probe_sit_24h
#   Б) «удар по Тени, тик 1128»:
#     python backend/tests/sandbox/probes/frame_probe.py \
#       --scenario backend/tests/sandbox/probes/scenario_udar_po_Teni.json \
#       --mode rules --tag hit_1128 --until tick:1200 \
#       --trigger event:*#target=thief_shadow --strip -3..+6 \
#       --crop-npc thief_shadow --overlay none \
#       --out-dir docs/playtests/0.5.4.9.4/probe_hit_1128
# Зависимости: scenario_player (правила/изоляция/шаги — импорт, не копия),
#   IPT._bootstrap_minimal_world, probe_predicates (реестр), pygame — только в
#   дочернем процессе рендерера (frontend/probe_frame_renderer.py).
# Основные сущности: ProbeConfig, ProbeRunner (ScenarioRunner), main().
#
# Изоляция (как scenario_player): saves и data_dir — во временных папках,
#   автогейт sha256 живого backend/data в конце прогона. Артефакты — в
#   docs/playtests/<версия>/probe_<tag>/ (НЕ в коммит случайно).

from __future__ import annotations

import argparse
import asyncio
import copy
import json
import logging
import sys
import tempfile
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

# scenario_player при импорте ставит backend/ и backend/tests в sys.path и
# отдаёт переиспользуемые помощники (правила, изоляция, шаги, tap событий).
import scenario_player as sp  # noqa: E402

import probe_predicates as pp  # noqa: E402

_REPO_ROOT = Path(__file__).resolve().parents[4]
RENDERER = _REPO_ROOT / "frontend" / "probe_frame_renderer.py"

logger = logging.getLogger("frame_probe")  # тихие диагностические ветки (except-пути)

# Пересчёт времени (ADR-O-449; ТЗ §5.3): 1 тик = 10 игровых секунд,
# 360 тиков = игровой час, 8640 тиков = игровые сутки.
TICKS_PER_GAME_HOUR = 360


@dataclass
class ProbeConfig:
    """Параметры пробы (CLI + probe-секция сценария; CLI сильнее)."""

    until_tick: int | None = None
    until_game_seconds: float | None = None
    triggers: list[dict[str, Any]] = field(default_factory=list)  # {type, filters}
    filter_spec: str = ""                 # 'predicate:npc_sitting' / ''
    sample_every_ticks: int = 60          # периодический сэмпл
    strip_from: int = -3
    strip_to: int = 6
    pack_size: int = 120
    per_group_cap: int = 3


class _StopRun(Exception):
    """Внутренний: достигнута граница --until."""


class ProbeRunner(sp.ScenarioRunner):
    """Прогон сценария + пер-тиковые хуки отбора кадров.

    Наследует у ScenarioRunner: боевой путь хода игрока (do_turn), tap всех
    событий шины, лог JSONL, спецшаги (clock, memory_dump, set_time_scale),
    heartbeat сессии. Переопределяет только цикл idle: каждый тик проходит
    через _after_tick() — там триггеры, предикаты, сэмплы и ленты.
    """

    def __init__(
        self,
        world: Any,
        out_path: Path,
        player_name: str,
        cfg: ProbeConfig,
    ) -> None:
        super().__init__(world, out_path, player_name)
        self.cfg = cfg
        self.captures: list[dict[str, Any]] = []
        self._pending_ticks: set[int] = set()
        self._group_counts: Counter[str] = Counter()
        self._prev_predicate_hits: set[str] = set()
        self._events_seen = 0
        self.hits_total = 0
        self.activity_hist: Counter[str] = Counter()
        self._stopped_at: int | None = None
        # PROBE-R (ТЗ §17.2): наблюдатель регистрирует неизвестное, а не
        # превращает его в нормальное. hp_missing — кадры/НПС, у которых HP
        # не удалось прочитать из правильного источника.
        self.hp_missing = 0
        self.hp_source = "body_state.current_hp"

    # --- служебные --------------------------------------------------------

    def _scene(self) -> dict[str, Any]:
        """scene_state боевой локации (тот же канал, что do_clock)."""
        loc = self._resolve_loc()
        return self._world.game_loop.get_scene_state(self._world.campaign_id, loc) or {}

    def _snapshot_scene(self, scene: dict[str, Any]) -> dict[str, Any]:
        """PROBE-R: снапшот кадра — глубокая копия в момент capture + HP из
        правильного источника.

        Почему копия: get_scene_state при заблокированном тике возвращает
        ТОТ ЖЕ живой объект (scene_state_manager.py:501-504) — ссылка в
        captures зачерпнула бы состояние поздних тиков («кадр не своего
        тика»). Обогащение HP пишет только в копию: наблюдатель не мутирует
        мир (контракт наблюдателя, ТЗ §17.6 / 0.3).

        Источник HP: `body_state["current_hp"]` (SSOT, ADR-HP-UNIFICATION),
        канал — полный снимок NPC прогона (прецедент test_bar_counter_trade).
        Запись не содержит body_state — честный None + счётчик hp_missing
        (попадёт в манифест): неизвестность фиксируется, не маскируется.
        """
        snap = copy.deepcopy(scene)
        positions = snap.get("npc_positions") or {}
        npc_ids = [nid for nid in positions if nid != "player"]
        body_by_id: dict[str, dict[str, Any]] = {}
        hp_channel_alive = True
        try:
            full = self._world.game_loop._resolve_npcs_snapshot(self._world.campaign_id) or []
        except Exception as exc:  # noqa: BLE001 — регистрируем канал, не роняем прогон
            hp_channel_alive = False
            print(f"[frame_probe][PROBE-R] HP-канал недоступен: {type(exc).__name__}: {exc}")
        if hp_channel_alive:
            for n in full:
                if isinstance(n, dict):
                    body_by_id[str(n.get("npc_id") or n.get("id") or "")] = n.get("body_state") or {}
        for npc_id in npc_ids:
            entry = positions.get(npc_id)
            if not isinstance(entry, dict):
                continue
            hp: int | None = None
            if hp_channel_alive:
                bs = body_by_id.get(npc_id)
                raw = bs.get("current_hp") if isinstance(bs, dict) else None
                if isinstance(raw, (int, float)):
                    hp = int(raw)
            entry["body_state_hp"] = hp
            if hp is None:
                self.hp_missing += 1
        return snap

    def _until_reached(self) -> bool:
        if self._stopped_at is not None:
            return True
        if self.cfg.until_tick is not None and self._world.tick >= self.cfg.until_tick:
            self._stopped_at = self._world.tick
            return True
        if (
            self.cfg.until_game_seconds is not None
            and self._world.game_time_seconds >= self.cfg.until_game_seconds
        ):
            self._stopped_at = self._world.tick
            return True
        return False

    # --- отбор кадров ------------------------------------------------------

    def _trigger_fired(self) -> list[dict[str, Any]]:
        """Новые события, совпавшие с триггерами (с момента прошлого тика)."""
        if not self.cfg.triggers:
            return []
        fired: list[dict[str, Any]] = []
        for rec in self._event_buffer[self._events_seen :]:
            for trig in self.cfg.triggers:
                if trig["type"] not in ("*", str(rec.get("type", ""))):
                    continue
                ok = True
                for key, value in trig["filters"].items():
                    if str(rec.get(key, "")) != value:
                        ok = False
                        break
                if ok:
                    fired.append(rec)
        return fired

    def _capture(self, scene: dict[str, Any], reason: str, npc: str = "", loc: str = "") -> None:
        """Снимок кадра: полный scene_state + паспорт (ТЗ §8).

        loc — явная локация снапшота (ADR-469 этап 3: мульти-сценовые
        кадры «видимость мира»); пусто = активная сцена (группа без префикса).
        """
        tick = self._world.tick
        game_time = self._world.game_time_seconds
        positions = scene.get("npc_positions") or {}
        entry = positions.get(npc) or {}
        _loc_part = f"{loc}|" if loc else ""
        group = (
            f"{npc}|{str(entry.get('activity', ''))[:16]}|{pp.day_part(game_time)}"
            if npc
            else f"scene|{_loc_part}{pp.day_part(game_time)}"
        )
        if self._group_counts[group] >= self.cfg.per_group_cap and reason == "frontier":
            return
        self._group_counts[group] += 1
        self.captures.append(
            {
                "tick": tick,
                "game_time": game_time,
                "game_time_hhmm": pp.game_time_hhmm(game_time),
                "reason": reason,          # tick | event | frontier | sample
                "npc": npc,
                "npc_display": str(entry.get("display_name", npc)),
                "activity": str(entry.get("activity", "")),
                "group": group,
                "scene_state": self._snapshot_scene(scene),
            }
        )

    def _after_tick(self) -> None:
        """Пер-тиковый отбор: until → триггеры → предикат-фильтр → сэмпл → pending."""
        if self._until_reached():
            raise _StopRun()
        tick = self._world.tick
        scene: dict[str, Any] | None = None

        # 1) Событийные триггеры (+ лента соседних тиков в pending).
        # Сработавший триггер — попадание пробы (2027-01-02: hits_total
        # считался только из предиката; у проб без filter_spec «hits=0»
        # врал при сработавшем триггере).
        _fired = self._trigger_fired()
        self.hits_total += len(_fired)
        for rec in _fired:
            self._pending_ticks.update(
                range(tick + self.cfg.strip_from, tick + self.cfg.strip_to + 1)
            )
            if scene is None:
                scene = self._scene()
            self._capture(scene, "event", str(rec.get("target") or rec.get("source") or ""))
        self._events_seen = len(self._event_buffer)

        # Д-контракт (сутки sutki_clean: гистограмма была пустой без фильтра —
        # сбор был завязан на filter_spec): активность собирается ВСЕГДА —
        # это главная разведданные суток (словарь/пробелы жизни).
        if scene is None:
            scene = self._scene()
        self.activity_hist.update(pp.activity_histogram(scene))

        # 2) Предикат-фильтр: фронтиры (не сидел → сел) и статистика попаданий.
        if self.cfg.filter_spec:
            if scene is None:
                scene = self._scene()
            hits = set(pp.evaluate(self.cfg.filter_spec, scene))
            self.hits_total += len(hits)
            for npc in sorted(hits):
                if npc not in self._prev_predicate_hits:
                    if scene is None:
                        scene = self._scene()
                    self._capture(scene, "frontier", npc)
            self._prev_predicate_hits = hits
            # Фон архива: раз в сэмпл — устойчивое состояние в группе.
            if hits and tick % max(1, self.cfg.sample_every_ticks) == 0:
                if scene is None:
                    scene = self._scene()
                self._capture(scene, "sample", sorted(hits)[0])

        # 3) Периодический сэмпл (обзорный пакет, когда фильтра нет).
        elif tick % max(1, self.cfg.sample_every_ticks) == 0:
            if scene is None:
                scene = self._scene()
            self._capture(scene, "sample", "")
            # ADR-469 этап 3 (вердикт Мастера «до Вехи-7 — давай»): видимость
            # МИРА — снапшот всех локаций кампании, не только сцены игрока
            # (иначе ревью слепо к жизни оффскрина: «Борко спит на посту»
            # не доказать кадром). Раз в сэмпл — на каждую локацию.
            try:
                from app.services.spatial.spatial_registry import SpatialRegistry as _SRv3

                _regv3 = _SRv3.get_or_load(self._world.campaign_id)
                for _loc_id in (_regv3.get_all_location_ids() if _regv3 else []):
                    if _loc_id == scene.get("location_id"):
                        continue
                    _other = self._world.game_loop.get_scene_state(
                        self._world.campaign_id, _loc_id
                    )
                    if _other:
                        self._capture(_other, "sample", "", loc=_loc_id)
            except Exception as _multi_err:  # noqa: BLE001 — видимость мира не роняет тик
                logger.debug(f"[FRAME_PROBE] multi-scene capture skipped: {_multi_err}")

        # 4) Ленты: отложенные триггером тики.
        if tick in self._pending_ticks:
            self._pending_ticks.discard(tick)
            if scene is None:
                scene = self._scene()
            self._capture(scene, "strip", "")

    # --- шаги --------------------------------------------------------------

    async def do_idle(self, step_no: int, ticks: int, cap: int) -> None:
        """Пер-тиковый idle (копия сценарного + хук отбора кадров).

        cap игнорируется: границу задаёт --until (ТЗ §5.1); idle_progress
        пишется как в scenario_player (каждые 200 тиков + heartbeat).
        """
        from app.services.player_session_service import player_session_service

        self._current_step = step_no
        campaign_id = self._world.campaign_id
        done = 0
        try:
            for _ in range(max(0, ticks)):
                self._world.idle_tick()
                done += 1
                self._stats["idle_ticks"] += 1
                if done % 200 == 0:
                    player_session_service.heartbeat(campaign_id, self._player_name)
                    self._log(
                        step=step_no, kind="idle_progress", done=done, of=ticks,
                        tick=self._world.tick, game_time=self._world.game_time_seconds,
                    )
                self._after_tick()
        except _StopRun:
            pass
        self._log(
            step=step_no, kind="idle_done", requested=ticks, done=done,
            tick=self._world.tick, game_time=self._world.game_time_seconds,
            stopped_at=self._stopped_at,
        )

    async def run_probe(self, steps: list[dict[str, Any]]) -> dict[str, Any]:
        """Шаги сценария → (если нужно) досидка idle до --until → выхлоп пробы."""
        try:
            try:
                for step in steps:
                    if self._until_reached():
                        break
                    step_no = int(step["step"])
                    kind = str(step["type"])
                    if kind == "idle_ticks":
                        await self.do_idle(step_no, int(step["ticks"]), 0)
                    elif kind == "turn":
                        await self.do_turn(step_no, step)
                        self._after_tick()
                    elif kind == "memory_dump":
                        self.do_memory_dump(step_no, step)
                    elif kind == "clock":
                        self.do_clock(step_no)
                    elif kind == "set_time_scale":
                        self.do_set_time_scale(step_no, int(step["value"]))
                    else:
                        raise ValueError(f"Неизвестный тип шага: {kind}")
            except _StopRun:
                pass

            # Сценарий кончился раньше границы — досидеть idle-тиками.
            if not self._until_reached():
                remaining = 10**9
                if self.cfg.until_tick is not None:
                    remaining = self.cfg.until_tick - self._world.tick
                elif self.cfg.until_game_seconds is not None:
                    remaining = max(
                        0,
                        int(
                            (self.cfg.until_game_seconds - self._world.game_time_seconds)
                            // 10
                        ),
                    )
                if remaining > 0:
                    await self.do_idle(999_999, remaining, 0)

            # Хвост ленты после последнего тика.
            while self._pending_ticks and self._pending_ticks - {self._world.tick}:
                self._pending_ticks.discard(self._world.tick)
                scene = self._scene()
                self._capture(scene, "strip", "")
                break
        finally:
            try:
                self._flush_events()
            finally:
                self._remove_event_tap()
                self._out.close()

        return {
            "captures": len(self.captures),
            "hits_total": self.hits_total,
            "groups": len(self._group_counts),
            "idle_ticks": self._stats["idle_ticks"],
            "turns": self._stats["turns"],
            "stopped_at_tick": self._stopped_at or self._world.tick,
            "activity_histogram": dict(self.activity_hist),
        }


# --- Разбор аргументов времени и триггеров ----------------------------------


def parse_until(spec: str) -> dict[str, Any]:
    """'tick:1128' | 'game:18:42' | '+24h' | '+8640t' -> ProbeConfig-поля."""
    spec = spec.strip()
    if spec.startswith("tick:"):
        return {"until_tick": int(spec.split(":", 1)[1])}
    if spec.startswith("game:"):
        hh, mm = spec.split(":", 1)[1].split(":")
        return {"until_game_seconds": int(hh) * 3600 + int(mm) * 60}
    if spec.startswith("+"):
        value, unit = spec[1:-1], spec[-1]
        amount = int(value)
        if unit == "t":
            return {"until_game_seconds": None, "_duration_ticks": amount}
        if unit == "h":
            return {"_duration_ticks": amount * TICKS_PER_GAME_HOUR}
        if unit == "m":
            return {"_duration_ticks": amount * 6}
        if unit == "d":
            return {"_duration_ticks": amount * 24 * TICKS_PER_GAME_HOUR}
    raise ValueError(f"Не разобрано --until: {spec!r} (форматы: tick:N, game:HH:MM, +Nh/+Nm/+Nd/+Nt)")


def parse_trigger(spec: str) -> dict[str, Any]:
    """'event:TYPE#target=thief_shadow' -> {'type': TYPE, 'filters': {...}}."""
    body = spec.strip()
    if body.startswith("event:"):
        body = body[len("event:"):]
    trig_type, _, raw = body.partition("#")
    filters: dict[str, str] = {}
    for chunk in raw.split("#") if raw else []:
        key, _, value = chunk.partition("=")
        if key.strip():
            filters[key.strip()] = value.strip()
    return {"type": trig_type.strip(), "filters": filters}


def parse_sample(spec: str) -> int:
    """'1m' | '10m' | '1h' | '6t' -> период сэмпла в тиках."""
    spec = spec.strip()
    if spec.endswith("t"):
        return max(1, int(spec[:-1]))
    if spec.endswith("m"):
        return max(1, int(spec[:-1]) * 6)
    if spec.endswith("h"):
        return max(1, int(spec[:-1]) * TICKS_PER_GAME_HOUR)
    return max(1, int(spec))


def _trim_to_pack(captures: list[dict[str, Any]], pack_size: int) -> list[dict[str, Any]]:
    """Ревью-пакет ≤ pack_size: сначала все группы (по одному), затем
    достройка по приоритету причин event > frontier > strip > sample."""
    if len(captures) <= pack_size:
        return captures
    priority = {"event": 0, "frontier": 1, "strip": 2, "sample": 3}
    ordered = sorted(captures, key=lambda c: priority.get(str(c["reason"]), 9))
    keep: list[dict[str, Any]] = []
    seen_groups: set[str] = set()
    for capture in ordered:  # первый представитель каждой группы
        if capture["group"] not in seen_groups:
            keep.append(capture)
            seen_groups.add(capture["group"])
    for capture in ordered:  # добить до пакета
        if len(keep) >= pack_size:
            break
        if capture not in keep:
            keep.append(capture)
    return sorted(keep, key=lambda c: c["tick"])


def _write_outputs(
    out_dir: Path,
    runner: ProbeRunner,
    meta: dict[str, Any],
) -> None:
    """snapshots.jsonl + state_diff.csv + probe_manifest.json (ТЗ §8)."""
    frames_dir = out_dir / "frames"
    frames_dir.mkdir(parents=True, exist_ok=True)

    with (out_dir / "snapshots.jsonl").open("w", encoding="utf-8") as handle:
        for capture in runner.captures:
            handle.write(json.dumps(capture, ensure_ascii=False) + "\n")

    with (out_dir / "state_diff.csv").open("w", encoding="utf-8") as handle:
        # Токены — как в игре (симметрия, ревью Мастера 2026-12-28 #2):
        # тест не переводит данные, русский лексикон — задача игрового слоя.
        handle.write("tick,game_time,npc,activity,x,y,hp\n")
        for capture in runner.captures:
            positions = (capture["scene_state"].get("npc_positions") or {}).items()
            for npc, entry in sorted(positions):
                if npc == "player" or not isinstance(entry, dict):
                    continue
                lp = entry.get("local_position") or {}
                handle.write(
                    f"{capture['tick']},{capture['game_time_hhmm']},{npc},"
                    f"\"{str(entry.get('activity', ''))}\","
                    f"{lp.get('x', '')},{lp.get('y', '')},{pp.npc_hp(entry)}\n"
                )

    manifest = {
        "probe": meta["tag"],
        "scenario": meta["scenario"],
        "mode": meta["mode"],
        "srez": meta["srez"],
        # PROBE-G (ТЗ §17.4): диагностическая идентичность — манифест отвечает
        # на «можно ли воспроизвести и доказать происхождение» (вопрос 5).
        "identity": {
            "git_head": _git_head(),
            "code_sha256": {
                "frame_probe": _file_sha256(Path(__file__).resolve()),
                "probe_predicates": _file_sha256(_HERE / "probe_predicates.py"),
                "scenario_player": _file_sha256(_HERE / "scenario_player.py"),
            },
            "world_id": meta["world_id"],
            "hp_source": meta["hp_source"],
        },
        "ticks": {
            "from": 0,
            "until": meta["stopped_at_tick"],
            "game_time_end": pp.game_time_hhmm(meta["game_time_end"]),
        },
        "filter": runner.cfg.filter_spec or None,
        "triggers": runner.cfg.triggers or None,
        "stats": {
            "hits_total": runner.hits_total,
            "in_archive": len(runner.captures),
            "in_review": len(_trim_to_pack(runner.captures, runner.cfg.pack_size)),
            "groups": len(runner._group_counts),
            # PROBE-R: HP только из правильного источника; пропуски честные
            "hp_source": runner.hp_source,
            "hp_missing": runner.hp_missing,
        },
        "activity_histogram": dict(runner.activity_hist),
        "warnings": meta["warnings"],
        "frames": [],
        "render": {"resolution": f"{meta['width']}x{meta['height']}", "phases": "canonical"},
    }
    (out_dir / "probe_manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def _merge_render_report(out_dir: Path, render_result: Any) -> dict[str, Any]:
    """Манифест + render_report → итоговый probe_manifest.json.

    PROBE-R: failed_frames / sheet_errors / fallbacks рендерера
    переносятся в манифест — наблюдатель отчитывается громко на обоих
    уровнях (отчёт рендерера + паспорт пробы)."""
    manifest_path = out_dir / "probe_manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if isinstance(render_result, dict):
        manifest["frames"] = render_result.get("frames", [])
        manifest["render"]["sheets"] = render_result.get("sheets", [])
        for key in ("failed_frames", "sheet_errors", "fallbacks", "hp_source", "overlays"):
            if key in render_result:
                manifest["render"][key] = render_result[key]
    else:
        manifest["render"]["error"] = str(render_result)
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return manifest


def _run_renderer(args: argparse.Namespace, out_dir: Path) -> Any:
    """Дочерний процесс frontend/probe_frame_renderer.py (изоляция слоёв).

    PROBE-R контракт exit-кодов рендерера: 0 = чисто, 2 = отрендерено с
    ошибками/заглушками (render_report.json написан ПОЛНОСТЬЮ — читаем его,
    отбрасывать годную работу наблюдателя запрещено), иное/нет отчёта =
    полный провал (строка ошибки)."""
    if not RENDERER.exists():
        return f"рендерер не найден: {RENDERER}"
    import subprocess

    cmd = [
        sys.executable,
        str(RENDERER),
        "--in",
        str((out_dir / "snapshots.jsonl").resolve()),
        "--out-dir",
        str(out_dir.resolve()),
        "--width",
        str(args.width),
        "--height",
        str(args.height),
        "--sheet-cols",
        str(args.sheet_cols),
        "--sheet-cell",
        str(args.sheet_cell),
    ]
    if args.crop:
        cmd += ["--crop", str(args.crop)]
    if args.crop_npc:
        cmd += ["--crop-npc", args.crop_npc]
    if getattr(args, "overlay", "none") != "none":
        cmd += ["--overlay", args.overlay]
    proc = subprocess.run(cmd, cwd=str(_REPO_ROOT), capture_output=True, text=True)
    report_path = out_dir / "render_report.json"
    if proc.returncode in (0, 2) and report_path.exists():
        return json.loads(report_path.read_text(encoding="utf-8"))
    if proc.returncode != 0:
        return f"exit={proc.returncode}: {(proc.stderr or proc.stdout)[-800:]}"
    if not report_path.exists():
        return "render_report.json не создан"
    return json.loads(report_path.read_text(encoding="utf-8"))


def _file_sha256(path: Path) -> str:
    """SHA256 файла модуля (PROBE-G: происхождение манифеста доказуемо)."""
    import hashlib

    return hashlib.sha256(path.read_bytes()).hexdigest()[:16]


def _git_head() -> str:
    """HEAD репозитория на момент прогона (PROBE-G; артефакт-метаданные)."""
    import subprocess

    try:
        return subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            capture_output=True,
            text=True,
            cwd=str(_REPO_ROOT),
        ).stdout.strip()
    except Exception as exc:  # noqa: BLE001 — метаданные не роняют прогон
        return f"unavailable: {exc}"


def _version_dir(srez: str) -> str:
    """Каталог версии из среза: 'V.0.5.4.9.4_Движение-Жизнь_3' → '0.5.4.9.4'."""
    digits = "".join(ch if ch.isdigit() or ch == "." else "" for ch in srez.split("_")[0])
    return digits.strip(".") or "unversioned"


def _compare_probes(dir_a: Path, dir_b: Path) -> int:
    """Сравнение двух проб (ТЗ §8.5): кадры паруются по порядку попадания
    внутри одной группы (не по тику — после правок тики сдвигаются)."""
    def load(directory: Path) -> dict[str, list[dict[str, Any]]]:
        manifest = json.loads((directory / "probe_manifest.json").read_text(encoding="utf-8"))
        groups: dict[str, list[dict[str, Any]]] = {}
        for frame in manifest.get("frames", []):
            groups.setdefault(str(frame.get("group") or "?"), []).append(frame)
        return groups

    groups_a, groups_b = load(dir_a), load(dir_b)
    diffs = 0
    for key in sorted(set(groups_a) | set(groups_b)):
        fa, fb = groups_a.get(key, []), groups_b.get(key, [])
        if not fa or not fb:
            print(f"ГРУППА {key}: только в {'A' if fa else 'B'} ({len(fa or fb)} кадров)")
            diffs += 1
            continue
        for i, (x, y) in enumerate(zip(fa, fb)):
            if x.get("file_sha256") != y.get("file_sha256"):
                diffs += 1
                print(
                    f"DIFF {key} #{i}: A t{x.get('tick')} {x.get('file')}"
                    f" | B t{y.get('tick')} {y.get('file')}"
                )
    print("ИТОГО:", "MISMATCH" if diffs else "MATCH")
    return 1 if diffs else 0


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    parser = argparse.ArgumentParser(description="PROBE-01: проба кадра (визуальный ревью без игры)")
    parser.add_argument("--scenario", help="JSON-сценарий (probe-секция — значения по умолчанию)")
    parser.add_argument("--mode", choices=["rules", "live"], default="rules")
    parser.add_argument("--tag", default="probe1")
    parser.add_argument("--out-dir", default="", help="каталог пробы; по умолчанию docs/playtests/<версия>/<дата-время>_<tag>")
    parser.add_argument("--player-name", default="Tester")
    parser.add_argument("--srez", default="V.0.5.4.9.4_Движение-Жизнь_3")
    parser.add_argument("--until", default="", help="tick:N | game:HH:MM | +Nh/+Nm/+Nd/+Nt")
    parser.add_argument("--trigger", action="append", default=[], help="event:TYPE#target=X (можно много)")
    parser.add_argument("--strip", default="-3..+6", help="лента тиков вокруг триггера")
    parser.add_argument("--filter", default="", help="predicate:npc_sitting")
    parser.add_argument("--no-filter", action="store_true", help="отменить фильтр probe-секции — обзорный пакет без предиката")
    parser.add_argument("--sample", default="", help="шаг архива: 1m | 10m | 1h | 6t")
    parser.add_argument("--pack-size", type=int, default=120)
    parser.add_argument("--per-group-cap", type=int, default=3)
    parser.add_argument("--no-render", action="store_true", help="только snapshots/манифест (без pygame)")
    parser.add_argument("--width", type=int, default=1280)
    parser.add_argument("--height", type=int, default=720)
    parser.add_argument("--sheet-cols", type=int, default=12)
    parser.add_argument("--sheet-cell", type=int, default=320, help="ширина ячейки листа (рендерер); 960 — читаемые")
    parser.add_argument("--crop", type=int, default=0)
    parser.add_argument("--crop-npc", default="")
    parser.add_argument("--overlay", default="none", help="диагностический слой: none | activity (машинно помечается в манифесте)")
    parser.add_argument("--compare", nargs=2, metavar=("PROBE_A", "PROBE_B"))
    args = parser.parse_args()

    if args.compare:
        raise SystemExit(_compare_probes(Path(args.compare[0]), Path(args.compare[1])))
    if not args.scenario:
        parser.error("--scenario обязателен вне режима --compare")

    # --- probe-секция сценария (значения по умолчанию; CLI сильнее) --------
    scenario = json.loads(Path(args.scenario).read_text(encoding="utf-8"))
    steps = scenario["steps"] if isinstance(scenario, dict) else scenario
    probe_sec = scenario.get("probe", {}) if isinstance(scenario, dict) else {}
    warnings: list[str] = []

    cfg = ProbeConfig()
    # --no-filter сильнее всех: обзорный пакет без предиката (П1, ТЗ §7.1);
    # без него probe-секция сценария навязывает свой фильтр CLI-прогону.
    cfg.filter_spec = "" if args.no_filter else (args.filter or str(probe_sec.get("filter", "")))
    cfg.pack_size = args.pack_size if args.pack_size != 120 else int(probe_sec.get("pack_size", 120))
    if cfg.filter_spec and not pp.is_known(cfg.filter_spec):
        warnings.append(f"неизвестный предикат фильтра: {cfg.filter_spec!r} — кадры не отберутся по нему")
    if args.trigger:
        cfg.triggers = [parse_trigger(t) for t in args.trigger]
    elif probe_sec.get("triggers"):
        cfg.triggers = [parse_trigger(str(t)) for t in probe_sec["triggers"]]
    if args.sample:
        cfg.sample_every_ticks = parse_sample(args.sample)
    elif probe_sec.get("sample"):
        cfg.sample_every_ticks = parse_sample(str(probe_sec["sample"]))
    if not cfg.filter_spec and not cfg.triggers and cfg.sample_every_ticks == 60:
        cfg.sample_every_ticks = 60  # обзорный пакет по умолчанию: раз в 10 игровых минут

    until_spec = args.until or str(probe_sec.get("until", ""))
    duration_ticks = None
    if until_spec:
        parsed = parse_until(until_spec)
        duration_ticks = parsed.pop("_duration_ticks", None)
        for key, value in parsed.items():
            setattr(cfg, key, value)
        if duration_ticks is not None:
            cfg.until_tick = 0  # пересчитается от старта мира ниже

    # --- окружение: как scenario_player (изоляция, стаб/LLM) ---------------
    from app.core.config import settings

    _real_data_dir = str(settings.data_dir)
    _data_hashes_before = sp._hash_data_dir(_real_data_dir)

    if args.mode == "live":
        from app.services.llm.runtime.client import ensure_llm

        ensure_llm(label="frame_probe")
        sp._install_live_prompt_log()
        import os as _os

        _os.environ.setdefault("D8P_ENABLED", "1")
    else:
        sp._install_rules_stub()
        import app.services.llm.runtime.client as _llm_client

        _llm_client.ensure_llm = lambda label="", pinned=False: ""

    settings.saves_dir = tempfile.mkdtemp(prefix="probe_saves_")
    settings.data_dir = sp._isolated_data_copy(_real_data_dir)
    print(f"[frame_probe] изоляция: saves={settings.saves_dir} data={settings.data_dir}")

    import IPT  # noqa: PLC0415 — sys.path поднят импортом scenario_player

    world = IPT._bootstrap_minimal_world()
    if args.mode == "rules":
        sp._install_sync_executor(world)

    if duration_ticks is not None:
        start_tick = world.tick
        cfg.until_tick = start_tick + duration_ticks

    from app.services.player_session_service import player_session_service

    player_session_service.select_player(world.campaign_id, args.player_name)

    out_dir = Path(args.out_dir)
    if not str(args.out_dir).strip():
        # Вердикт Мастера 2026-12-28 (п.7): каталог пробы обязан нести дату-
        # время и смысл проверки, чтобы через месяцы было видно, что искали.
        # wall-clock здесь — имя артефакта (инфраструктура, §15.2), не симуляция.
        from datetime import datetime as _dt

        _stamp = _dt.now().strftime("%Y%m%d-%H%M")
        out_dir = Path(f"docs/playtests/{_version_dir(args.srez)}/{_stamp}_{args.tag}")
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"{args.mode}_{args.tag}.jsonl"
    sp._PROMPT_LOG = out_dir / f"{args.mode}_{args.tag}.prompts.txt"

    print(
        f"[frame_probe] старт: mode={args.mode} tag={args.tag}"
        f" until={'tick:' + str(cfg.until_tick) if cfg.until_tick else cfg.until_game_seconds}"
        f" filter={cfg.filter_spec or '-'} triggers={len(cfg.triggers)}"
    )
    runner = ProbeRunner(world, out_path, args.player_name, cfg)
    summary = asyncio.run(runner.run_probe(steps))
    print(f"[frame_probe] прогон: {summary['turns']} ходов, {summary['idle_ticks']} idle-тиков, стоп на тике {summary['stopped_at_tick']}")

    _write_outputs(
        out_dir,
        runner,
        {
            "tag": args.tag,
            "scenario": Path(args.scenario).name,
            "mode": args.mode,
            "srez": args.srez,
            "world_id": str(getattr(world, "campaign_id", "") or ""),
            "hp_source": runner.hp_source,
            "stopped_at_tick": summary["stopped_at_tick"],
            "game_time_end": world.game_time_seconds,
            "width": args.width,
            "height": args.height,
            "warnings": warnings,
        },
    )

    if args.no_render:
        print("[frame_probe] ИТОГО: кадров-снапшотов=%d hits=%d групп=%d (рендер отключён)" % (
            summary["captures"], summary["hits_total"], summary["groups"],
        ))
    else:
        render_result = _run_renderer(args, out_dir)
        manifest = _merge_render_report(out_dir, render_result)
        frames_n = len(manifest.get("frames", []))
        sheets = manifest.get("render", {}).get("sheets", [])
        failed_n = len(manifest.get("render", {}).get("failed_frames", []))
        sheet_err_n = len(manifest.get("render", {}).get("sheet_errors", []))
        fallback_n = len(manifest.get("render", {}).get("fallbacks", []))
        print(
            f"[frame_probe] ИТОГО: hits={summary['hits_total']} снапшотов={summary['captures']}"
            f" кадров={frames_n} листов={len(sheets)} групп={summary['groups']}"
            f" failed_frames={failed_n} sheet_errors={sheet_err_n} fallbacks={fallback_n}"
            f" hp_missing={runner.hp_missing}"
        )
        print(f"[frame_probe] ревью-пакет: {out_dir / 'sheet_01.png' if sheets else '-'}")
        # PROBE-R (ТЗ §17.2 п.5–6): ненулевой exit code при наличии ошибок И
        # заглушек-фоллбэков — наблюдатель отчитывается громко; выхлоп полный.
        if failed_n or sheet_err_n or fallback_n:
            raise SystemExit(2)
        print("[frame_probe] гистограмма активностей: " + json.dumps(summary["activity_histogram"], ensure_ascii=False))

    # Автогейт изоляции (как scenario_player): живой backend/data байт-в-байт.
    _data_hashes_after = sp._hash_data_dir(_real_data_dir)
    if _data_hashes_after != _data_hashes_before:
        drift = sorted(
            key
            for key in set(_data_hashes_before) | set(_data_hashes_after)
            if _data_hashes_before.get(key) != _data_hashes_after.get(key)
        )
        print("[frame_probe] АВТОГЕЙТ ПРОВАЛЕН: живой backend/data изменился:", file=sys.stderr)
        for key in drift[:20]:
            print(f"  {key}", file=sys.stderr)
        raise SystemExit(2)
    print(f"[frame_probe] автогейт изоляции: backend/data не изменён ({len(_data_hashes_after)} файлов)")


if __name__ == "__main__":
    main()
