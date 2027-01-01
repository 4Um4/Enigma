"""
path: backend/tests/sandbox/probes/dialogue_live_probe.py
Назначение: живой LLM-проб диалоговой системы. Ручной CLI (НЕ pytest, CI не трогает).
Показывает на каждый ход ПОЛНУЮ механику реплики: что NPC «думает» (STM-блок),
что «говорит» (материализованный текст), и куда реплика легла (журнал + облака).
Каждый сценарий прогоняется N раз — отличие детерминированного качества
от случайно удачной генерации: X/N в сводке.

Расширение под новую механику = новый Scenario в SCENARIOS (реестр внизу).

Запуск:
  python backend/tests/sandbox/probes/dialogue_live_probe.py            # все сценарии
  python backend/tests/sandbox/probes/dialogue_live_probe.py --runs 3   # больше прогонов
  python backend/tests/sandbox/probes/dialogue_live_probe.py --list
Требует живую LLM (Host broker / llama-server): без неё проб бессмыслен и честно завершается.
"""

import argparse
import sys
import time
from dataclasses import dataclass
from pathlib import Path

_HERE = Path(__file__).resolve()
_BACKEND = _HERE.parents[2]
_ROOT = _BACKEND.parent
_TESTS_DIR = _HERE.parents[1]  # backend/tests — для импорта IPT
for _p in (str(_BACKEND), str(_ROOT), str(_TESTS_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import IPT  # noqa: E402  (импорт поднимает LLM через ensure_llm на уровне модуля)

MAX_WAIT_TICKS = 90  # ~3 реплики × (латентность LLM + пейсинг 12 тиков)
SETTLE_TICKS = 27  # между прогонами: 270 game-сек > DEDUP 240 (speech_scheduler)
FALLBACK_TEXTS = {"...", "…"}
PROGRESS_EVERY = 15

# "__REPLY_prev__" → тема «ответить: <текст предыдущей реплики>» (как строит TopicExtractor)


@dataclass
class Scenario:
    id: str
    title: str
    mechanic: str
    runs: int
    sequence: list  # [(speaker, target, intent, topic)]


SCENARIOS = {
    "chain3": Scenario(
        id="chain3",
        title="Связность: 3 реплики NPC↔NPC (A→B, ответ B, продолжение A)",
        mechanic="F9-окно ответа + STM-связность + журнал + облака",
        runs=2,
        sequence=[
            ("tavern_keeper_tornin", "maid_lusya", "greeting", "познакомиться с собеседником"),
            ("maid_lusya", "tavern_keeper_tornin", "talk", "__REPLY_prev__"),
            ("tavern_keeper_tornin", "maid_lusya", "talk", "__REPLY_prev__"),
        ],
    ),
}


def _submit_dialogue(world, scheduler, speaker, target, intent, topic):
    # S262/DIAG-STREAM: get_scene_state МЕЖДУ тиками ре-гидратирует НОВЫЙ dict
    # из persistence (tick не залочен, scene_state_manager:499-503) — pending_tasks,
    # добавленные туда, никогда не читаются idle-путём (он исполняет _tick_scenes).
    # Канал сабмита — DialogueQueue напрямую: форма ровно та, что execute_pending
    # кладёт на task_scheduler.py:615-623; canonical (приоритет 8) не рвётся
    # Backpressure (ambient дропается при 70% заполнения).
    # S462: мембрана честно режет по дистанции (normal=6м). Пин до сабмита,
    # чтобы допуск/исполнение не ловили дрейф позиций (класс «проба ≠ мир»).
    _pin_positions(world)
    scheduler._dialogue_queue.enqueue(
        task_type="canonical",
        payload={
            "speaker_id": speaker,
            "task_dict": {
                # Корень KeyError('task_id'): _reconstruct_task читает
                # task_dict["task_id"]/["tick"] напрямую — прямой сабмит
                # обязан нести их сам (E2E-WITNESS, 2026-12-13).
                "task_id": f"dlg-probe-{speaker}-{time.time_ns()}",
                "tick": int(world._get_scene().get("tick", 0)),
                "counter": 0,  # обязательный ключ QueuedTask (task_scheduler:1173)
                "kind": "dialogue",
                "owner_id": speaker,
                "campaign_id": world.campaign_id,
                "payload": {
                    "speaker_id": speaker,
                    "target_id": target,
                    "intent_type": intent,
                    "topic": topic,
                    "emotional_state": "NEUTRAL",
                    "exposure_semantic": "shout",  # ключ контракта DialogueRequest (task_scheduler:1099), не "exposure"
                },
            },
        },
        priority=8,
        game_time_seconds=world.game_time_seconds,
    )


def _pin_positions(world) -> None:
    """E2E (облака/мембрана/журнал): держим диалоговую тройку в радиусе
    проекции пузырей. НПС дрейфуют; проектор режет облака по дистанции
    до игрока (мембрана Шага 2.6)."""
    _scene = world._get_scene()
    _pos = _scene.setdefault("npc_positions", {})
    for _nid, (_x, _y) in (
        ("tavern_keeper_tornin", (29.0, 5.0)),
        ("maid_lusya", (30.2, 5.4)),
        ("player", (29.5, 6.5)),
    ):
        _d = _pos.get(_nid)
        if not isinstance(_d, dict):
            _d = {}
            _pos[_nid] = _d
        _d["local_position"] = {"x": _x, "y": _y, "z": 0.0}


def _wait_utterance(world, scheduler, speaker, target, seen_texts, submit_gt):
    deadline = time.monotonic() + 75.0  # главный лимит — wall: тики дешевле LLM
    i = 0
    while time.monotonic() < deadline:
        _pin_positions(world)
        world.idle_tick()
        i += 1
        if i % PROGRESS_EVERY == 0:
            print(f"    ... тик {i} (game_time={world.game_time_seconds:.0f})")
        for d in scheduler.get_recent_dialogues(world.game_time_seconds):
            txt = d.get("text")
            if (
                d.get("speaker_id") == speaker
                and d.get("target_id") == target
                and txt
                and txt not in seen_texts
                and (d.get("arrival_game_time") or 0.0) >= submit_gt
            ):
                return txt
    return None


def _stm_block(world, npc, partner):
    """Что NPC «думает»: STM-блок с партнёром (как его собирает промпт)."""
    mm = getattr(world.game_loop, "memory_manager", None)
    if mm is None:
        return "(memory_manager недоступен)"
    try:
        block = mm.get_stm_prompt_block_pair(world.campaign_id, npc, partner)
        return block or "(STM пуст)"
    except Exception as e:
        try:
            block = mm.get_stm_prompt_block(world.campaign_id, npc, partner_id=partner)
            return block or f"(STM пуст; pair упал: {e!r})"
        except Exception as e2:
            return f"(STM недоступен: {e!r} / {e2!r})"


def _journal_texts(avatar, campaign):
    return [j.get("text", "") for j in (avatar.get_journal(campaign) or [])]


def _cloud_pairs(world, scheduler, projector):
    """Облака NarrativeProjector — та же сборка, что в §6.2 шаг 5."""
    from app.domain.presentation import PerceptionContext

    scene = world._get_scene()
    npc_pos = scene.get("npc_positions", {})
    # GIVEN (прецедент «INV-изоляция v4», IPT ~:455): мембрана проекции читает
    # переданный PerceptionContext — ставим управляемую spatial truth для
    # диалоговой тройки (НПС дрейфуют, пузыри режутся по дистанции).
    for _nid, (_x, _y) in (("tavern_keeper_tornin", (29.0, 5.0)), ("maid_lusya", (30.2, 5.4)), ("player", (29.5, 6.5))):
        _d = npc_pos.get(_nid)
        if isinstance(_d, dict):
            _d = dict(_d)
            _d["local_position"] = {"x": _x, "y": _y, "z": 0.0}
            npc_pos[_nid] = _d
    p = npc_pos.get("player", {}).get("local_position", {})
    sp = {
        nid: (d.get("local_position", {}).get("x", 0.0), d.get("local_position", {}).get("y", 0.0))
        for nid, d in npc_pos.items()
        if nid != "player"
    }
    recent = scheduler.get_recent_dialogues(world.game_time_seconds)
    try:
        narratives = projector.project(
            recent, PerceptionContext(player_position=(p.get("x", 0.0), p.get("y", 0.0)), speaker_positions=sp)
        )
        return {(n.speaker_id, n.visible_text) for n in narratives}
    except Exception as e:
        print(f"    [probe] project() упал: {e!r}")
        return set()


def run_scenario(world, scheduler, avatar, projector, scenario: Scenario, runs: int) -> bool:
    print(
        f"\n{'=' * 70}\nСЦЕНАРИЙ {scenario.id}: {scenario.title}\n"
        f"механика: {scenario.mechanic} | прогонов: {runs}\n{'=' * 70}"
    )
    passed_runs = 0
    for run_idx in range(runs):
        if run_idx > 0:
            for _ in range(SETTLE_TICKS):
                world.idle_tick()
        print(f"\n--- прогон {run_idx + 1}/{runs} ---")
        utterances = []  # (speaker, target, text)
        turn_checks = []  # [(turn_no, {check: bool})]
        # S463-проба: TTL реплики в кэше 120 game-сек (F9a) — облака снимаем
        # СРАЗУ после каждого хода, а не после всех (поздние реплики 1-2
        # честно выпадали из recent-окна и проба ложно считала их невидимыми).
        seen_clouds: set = set()

        for turn_no, (spk, tgt, intent, topic) in enumerate(scenario.sequence, 1):
            if topic == "__REPLY_prev__":
                topic = f"ответить: {utterances[-1][2][:200]}"
            submit_gt = world.game_time_seconds  # F9a: реплики агенды до сабмита — не наши
            _submit_dialogue(world, scheduler, spk, tgt, intent, topic)

            seen = {u[2] for u in utterances}
            text = _wait_utterance(world, scheduler, spk, tgt, seen, submit_gt)
            checks = {"реплика материализовалась": text is not None}
            if text is None:
                turn_checks.append((turn_no, checks))
                break

            checks["не fallback"] = text.strip() not in FALLBACK_TEXTS
            if utterances:
                checks["не эхо предыдущей"] = text != utterances[-1][2]
                if topic.startswith("ответить: "):
                    prev = utterances[-1][2][:40]
                    checks["STM содержит предыдущую"] = prev in _stm_block(world, spk, tgt)

            print(f"\n  [ход {turn_no}] {spk} → {tgt} | тема: {topic[:80]}")
            print(f"    ДУМАЕТ (STM, до 400 симв.): {_stm_block(world, spk, tgt)[:400]!r}")
            print(f"    ГОВОРИТ: {text!r}")
            utterances.append((spk, tgt, text))
            seen_clouds |= _cloud_pairs(world, scheduler, projector)
            turn_checks.append((turn_no, checks))
            if turn_no == 1:  # пейсинг SpeechScheduler: 120 game-сек между репликами A
                for _ in range(13):
                    world.idle_tick()

        # Журнал — после всех ходов; облака уже накоплены per-turn (TTL F9a)
        j_texts = _journal_texts(avatar, world.campaign_id)
        clouds = seen_clouds
        print(f"    журнал ({len(j_texts)} записей, последние 4): {[t[:70] for t in j_texts[-4:]]}")
        print(f"    облака (спикеры): {sorted({s for s, _ in clouds})}")
        for turn_no, checks in turn_checks:
            u = utterances[turn_no - 1] if turn_no - 1 < len(utterances) else None
            if u is None:
                continue
            # LLM иногда вклеивает шапку «Имя → адресат\n» перед речью —
            # сравниваем последнюю строку (тело реплики), не весь текст.
            _body = u[2].rstrip().splitlines()[-1] if "\n" in u[2] else u[2]
            checks["в журнале игрока"] = any(_body[:60] in t for t in j_texts)
            checks["в облаке (проекция)"] = any(u[0] == s and _body[:40] in t for s, t in clouds)
            _pos = world._get_scene().get("npc_positions", {})
            print(
                f"    позы: player={_pos.get('player', {}).get('local_position')} | "
                f"{u[0]}={_pos.get(u[0], {}).get('local_position')}"
            )
            marks = " ".join(("✓" if v else "✗") + k for k, v in checks.items())
            print(f"    ПРОВЕРКИ хода {turn_no}: {marks}")

        run_ok = (
            bool(utterances)
            and len(utterances) == len(scenario.sequence)
            and all(all(c.values()) for _, c in turn_checks)
        )
        passed_runs += run_ok
        print(f"\n  ПРОГОН {run_idx + 1}: {'✅ зелёный' if run_ok else '🔴 падение'}")

    ratio = f"{passed_runs}/{runs}"
    if passed_runs == runs:
        verdict = "ДЕТЕРМИНИРОВАНО"
    elif passed_runs > 0:
        verdict = "ЛОТЕРЕЯ — смотри падавшие прогоны"
    else:
        verdict = "СЛОМАНО"
    print(f"\nИТОГ {scenario.id}: {ratio} — {verdict}")
    return passed_runs == runs


def main() -> int:
    ap = argparse.ArgumentParser(description="Живой LLM-проб диалогов ENIGMA")
    ap.add_argument("--runs", type=int, default=None, help="прогонов на сценарий (по умолчанию из сценария)")
    ap.add_argument("--scenario", default=None, help="id сценария (по умолчанию все)")
    ap.add_argument("--list", action="store_true", help="показать реестр и выйти")
    args = ap.parse_args()

    if args.list:
        for s in SCENARIOS.values():
            print(f"{s.id}: {s.title} [{s.mechanic}], прогонов по умолчанию: {s.runs}")
        return 0

    if not IPT._llm_ok:
        print("LLM недоступна (IPT._llm_ok=False) — живой проб бессмыслен, честный отказ (D61).")
        return 2

    t0 = time.monotonic()
    world = IPT._bootstrap_minimal_world()
    import logging as _log

    _sub_h = _log.StreamHandler(sys.stdout)
    _sub_h.setFormatter(_log.Formatter("%(message)s"))
    _sub_log = _log.getLogger("app.services.events.npc_dialogue_subscriber")
    _sub_log.addHandler(_sub_h)
    _sub_log.setLevel(_log.INFO)  # увидим 'journal SKIP (tick-gate)', если он есть
    gl = world.game_loop
    scheduler = getattr(gl, "_task_scheduler", None)
    avatar = getattr(gl, "avatar_service", None)
    projector = getattr(gl, "_narrative_projector", None)
    if not (scheduler and avatar and projector):
        print("Нет TaskScheduler/AvatarService/NarrativeProjector — конвейер не собран.")
        return 2

    scenarios = [SCENARIOS[args.scenario]] if args.scenario else list(SCENARIOS.values())
    results = {}
    for s in scenarios:
        results[s.id] = run_scenario(world, scheduler, avatar, projector, s, args.runs or s.runs)

    print(f"\n{'=' * 70}\nОБЩАЯ СВОДКА ({time.monotonic() - t0:.0f} с)")
    for sid, ok in results.items():
        print(f"  {sid}: {'✅' if ok else '🔴'}")
    return 0 if all(results.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
