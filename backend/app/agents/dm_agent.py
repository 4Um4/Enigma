# C:\DDD\Codex\VSC_Enigma\Enigma\backend\app\agents\dm_agent.py
# -*- coding: utf-8 -*-
"""
DM Agent - Dungeon Master Narrative Layer

Uses capability-based routing to automatically select the best model.
Includes Phase 1 error handling + VRAM logging.
"""

import asyncio
import logging
import threading
from typing import TYPE_CHECKING, Any, AsyncIterator, Dict, List, Optional, cast

from app.core.config import settings
from app.models.schemas import PlayerAction
from app.services.llm import ModelRouter, get_router
from app.services.llm.provider import GenerationParams
from app.services.logging_tools import jsonl_log
from app.services.scene_state_manager import SceneStateManager
from app.services.verbalization.prompt_loader import load_system_prompt

if TYPE_CHECKING:
    from app.services.verbalization.dm_contract_builder import DMContract

logger = logging.getLogger(__name__)

# ───────────────────────────────────────────────────────────────────────────────
# Стоп-токены ChatML (Qwen2.5)
# ───────────────────────────────────────────────────────────────────────────────
_STOP_TOKENS = [
    "<|file_separator|>",
    "<|end_of_turn|>",
    "<end_of_turn>",
    "<|im_end|>",
    "</|im_end|>",
    "<|im_start|>",
    "</|im_start|>",
    "</s>",
    "<|endoftext|>",
    "<|file_end|>",
    "<|file_sep|>",
    "<|end|>",
    "<|user|>",
    "<|assistant|>",
]

# C3-FIX: MSG_ константы вынесены в app.core.constants
from app.core.constants import MSG_LLM_UNAVAILABLE, MSG_MAX_REPLIES, MSG_NOTHING_HAPPENED

MSG_ALREADY_SAID = "УЖЕ БЫЛО СКАЗАНО"
MSG_REACTION_RULE = "ПРАВИЛО РЕАКЦИЙ"


def _strip_stop_tokens(text: str) -> str:
    """Убирает стоп-токены из строки. Обрезает по первому вхождению."""
    for token in _STOP_TOKENS:
        idx = text.find(token)
        if idx != -1:
            text = text[:idx]
    return text.strip()


def _has_stop_token(text: str) -> bool:
    return any(st in text for st in _STOP_TOKENS)


class DmAgent:
    """
    Narrative DM layer with automatic model selection.
    Uses ModelRouter to request "narrative" capability.
    """

    def __init__(self, router: Optional[ModelRouter] = None) -> None:
        self._router = router

    @property
    def router(self) -> ModelRouter:
        if self._router is None:
            self._router = get_router()
        return self._router

    def run(
        self,
        location: str,
        actions: List[PlayerAction],
        rules_result: Dict,
        npc_result: Dict,
        world_result: Dict,
        world_canon_exists: bool,
        context: Optional[Dict] = None,
    ) -> Dict:
        """Main run method. SAFE FALLBACK: всегда возвращает dict."""
        try:
            return self.narrate(
                location,
                actions,
                rules_result,
                npc_result,
                world_result,
                world_canon_exists,
                context,
            )
        except Exception as e:
            import traceback

            logger.error(f"[DM_AGENT_CRASH] {type(e).__name__}: {e}")
            traceback.print_exc()
            jsonl_log({"level": "ERROR", "agent": "dm_agent", "error": str(e)})
            return self._fallback_narrate(e)

    @staticmethod
    def _has_real_check_flag(rules_result: Dict) -> bool:
        """Есть ли реальный бросок (не автоуспех)."""
        if not rules_result:
            return False
        for c in rules_result.get("checks", []):
            if c.get("result") not in ("Нет проверок", None, ""):
                if "автоматический" not in str(c.get("result", "")).lower():
                    return True
            if c.get("instruction"):
                return True
        return False

    def _build_contract(
        self,
        location: str,
        actions_str: str,
        rules_result: Dict,
        npc_result: Dict,
        world_result: Dict,
        context: Optional[Dict] = None,
    ) -> "DMContract":
        """Строит DMContract через DMContractBuilder."""
        from app.core.config import settings
        from app.services.verbalization.dm_contract_builder import DMContractBuilder

        builder = DMContractBuilder(
            max_sentences=settings.dm_max_tokens // 50 or 3,
        )

        # Intro для первой сессии — атмосферное описание вместо пустого промпта
        _is_session_start = context.get("session_start", False) if context else False
        if _is_session_start:
            _scene_block = ""
            _scene_state = context.get("scene_state", {}) if context else {}
            if _scene_state:
                _scene_block = SceneStateManager.get_scene_description(_scene_state) + "\n\n"
            builder.add_custom_block(
                "ВВОДНАЯ СЦЕНА",
                f"{_scene_block}Текущая локация: {(context or {}).get('location_id', 'таверна')}\n\n"
                "Напиши атмосферное описание от второго лица ('ты видишь...'). 2-3 предложения. Без вопросов.",
            )
            # После intro — стандартные блоки (DMFrame, таргет и т.д.)

        # Определяем тип действия — для диалога пропускаем шумные блоки
        _action_type = ""
        if rules_result:
            for _c in rules_result.get("checks", []):
                _action_type = _c.get("action_type", "")
                break
        _is_light_dialog = _action_type in (
            "SANDBOX_MILD",
            "SANDBOX_MEDIUM",
        ) and not self._has_real_check_flag(rules_result)

        # Блок 1: Действия игрока — всегда первый
        builder.add_player_action(actions_str)

        # Блок 2: DMFrame или legacy npc_reactions
        _dm_frame_block = ""
        _dm_frame = npc_result.get("dm_frame") if npc_result else None  # noqa: ENIGMA001
        if _dm_frame is not None:
            from app.services.verbalization.scene_outcome_builder import (
                SceneOutcomeBuilder,
            )

            _dm_frame_block = SceneOutcomeBuilder().to_dm_prompt_block(_dm_frame)

        npc_reactions = npc_result.get("npc_reactions", []) if npc_result else []
        npc_actions = npc_result.get("npc_actions", []) if npc_result else []

        # Sprint P9: DM Contract v2 — DM как интерпретатор подтекста
        _obs_facts = world_result.get("observed_facts", []) if world_result else []
        if _obs_facts:
            builder.add_custom_block(
                "УЖЕ ДОНЕСЁНО ИГРОКУ (НЕ ПОВТОРЯЙ ВИЗУАЛЬНОЕ)",
                "Игрок УЖЕ видит эти факты через визуал/аудио. "
                "НЕ ПОВТОРЯЙ их, если только они не несут новый смысл. "
                "Добавляй ТОЛЬКО подтекст, атмосферу, реакции.\n" + "\n".join(_obs_facts),
            )

        if _dm_frame_block:
            builder.add_dm_frame(_dm_frame_block)
        elif npc_reactions:
            _r3_header = "Что NPC уже сказали игроку (КОНТЕКСТ — не повторяй это, используй для согласованности своего описания):\n"
            npc_str = "\n".join(f"- {r}" for r in npc_reactions)
            builder.add_dm_frame(_r3_header + npc_str)
            if npc_actions:
                builder.add_custom_block("Физические действия NPC", "\n".join(f"- {a}" for a in npc_actions))

        # Блок 2.3b: Физические перемещения NPC (из PipelineContext)
        # Инвариант 2: Обязательная проекция намерения.
        # LLM НЕ имеет права описывать движение NPC, которого нет в этом списке.
        _npc_moves = npc_result.get("npc_movement_summary", []) if npc_result else []
        if _npc_moves:
            builder.add_custom_block(
                "Действия NPC (факт — отражай в повествовании)",
                "\n".join(f"- {m}" for m in _npc_moves),
            )
        else:
            # Инвариант 2: Явный запрет галлюцинации движения
            builder.add_custom_block(
                "Действия NPC (факт — отражай в повествовании)",
                "Никто из NPC не перемещается. ЗАПРЕЩЕНО описывать приближение, отход или любое изменение позиции NPC.",
            )

        # Блок 2.4: STM — последние реплики диалога (из WorkingMemory через game_loop)
        _recent_speech = (context or {}).get("npc_recent_speech", [])
        if settings.dm_debug:
            logger.debug(f"[STM_INJECT] npc_recent_speech={_recent_speech}")
        if _recent_speech:
            builder.add_npc_stm("\n".join(_recent_speech))

        # BUG-DL-03 FIX: Targeted STM block — контекст диалога с целевым NPC
        _targeted_stm = (context or {}).get("npc_stm_block_targeted", "")
        if _targeted_stm:
            builder.add_npc_stm(_targeted_stm)

        # BUG-DLG-010 FIX: L2 Memory block удалён из промпта (ADR L16: Epistemic Boundary).

        # V8-DLG-14 FIX: Hard Contract "нет STM → молчи" для DM-агента.
        # Если игрок обращается к NPC (есть target_id), но STM пуст — это greeting/approach (инициация игроком).
        _target_id = context.get("player_target_id", "") if context else ""
        _has_target = bool(_target_id)
        _has_stm = bool(_recent_speech) or bool(_targeted_stm)
        _is_intro = _is_session_start
        # Если игрок сам обращается к NPC (target_id есть), пустое STM допустимо — это старт диалога.
        if not _has_target and not _has_stm and not _is_intro:
            # BUG-DLG-002 FIX: Не крашим pipeline, если резолвер цели упал. Продолжаем с generic narrative.
            logger.warning("[DM_CONTRACT_WARN] NPC has no target and STM is empty. Proceeding with generic narrative.")

        # Epistemic Boundary: Ментальные объекты NPC (L2 память, секреты, черты)
        # скрыты от DM-агента. DM описывает только то, что физически проявлено.

        # Блок 2.6: Кому обращается игрок — без этого DM не знает что NPC должен отвечать
        if context:
            # Явный таргет из текста всегда приоритетнее sticky
            _target_id = context.get("player_target_id", "")
            if _target_id:
                # Обновляем sticky только для явного таргета, не для fallback
                self._last_target_id = _target_id
                # ADR-O-148: Каноническое имя NPC — единый источник истины.
                # DM НИКОГДА не должен видеть npc_id ("maid_lusya") — только display_name ("Люся").
                # Приоритет: DMFrame → _npc_id_to_display (config cache) → эвристика
                _target_name = _target_id  # абсолютный fallback
                # 1. Попытка из DMFrame (NpcOutcome.name из runtime state)
                if _dm_frame:
                    for _npc in _dm_frame.focus_npcs + _dm_frame.background_npcs:
                        if _npc.npc_id == _target_id and _npc.name and _npc.npc_id != _npc.name:
                            _target_name = _npc.name
                            break
                # 2. Если DMFrame не дал имени — используем канонический резолвер
                if _target_name == _target_id:
                    from app.services.scene_state_manager import npc_id_to_display as _npc_id_to_display

                    _resolved = _npc_id_to_display(_target_id)
                    if _resolved != _target_id:
                        _target_name = _resolved
                # DEF-KNOW (RM-DM-TARGET): модель видит ту же маску, что и
                # игрок (name_gate: Незнакомец / Имя (?) / Имя). Иначе
                # Рассказчик называет настоящее имя незнакомца (утечка
                # «Торнин Серебряная Луна поднял бровь», тик 71).
                _rm_ctx_scene = context.get("scene_state", {}) if isinstance(context, dict) else {}
                _rm_gate_t = _rm_ctx_scene.get("name_gate", {}) or {}
                if _rm_gate_t:
                    _target_name = str(_rm_gate_t.get(_target_id) or "Незнакомец")
                # ТЗ-v4 P3: save resolved display name для ResponseValidator.addressee wiring.
                # Только resolved name (не ID fallback) — иначе false positive:
                # ID ("tavern_keeper_ustin") не в text → wrong_addressee на каждый валидный ответ.
                # FIX-K15 (2026-12-06): маска «Незнакомец» — ярлык ДЛЯ ИГРОКА,
                # не имя для нарратива. Модель в рассказе пишет реальное имя
                # («Тень хмурится...») — проверка addressee по маске резала
                # живой нарратив (wrong_addressee x5 за сессию). Адресат
                # ставится ТОЛЬКО когда name_gate реально разрешил имя.
                self._last_target_name = (
                    _target_name if _rm_gate_t.get(_target_id) and _target_name != _target_id else None
                )
                builder.add_custom_block(
                    "Обращение игрока",
                    f"Игрок обращается напрямую к {_target_name}. {_target_name} ОБЯЗАН ответить — реплика в кавычках. Это диалог, NPC говорит. Остальные NPC — наблюдатели (могут отреагировать мимикой или жестом, но молчат).",
                )

        # Блок 3: Сцена — ADR-DM-001: ВСЕГДА минимум (локация + кто рядом)
        # Full mode: полная сцена с объектами. Light mode: только локация + присутствующие NPC.
        scene_block = ""
        if context:
            scene_state = context.get("scene_state", {})
            if scene_state:
                if not _is_light_dialog:
                    # Полная сцена (объекты, мебель, атмосфера)
                    try:
                        scene_block = SceneStateManager.get_scene_description(scene_state) + "\n\n"
                    except Exception as e:
                        jsonl_log(
                            {
                                "level": "ERROR",
                                "agent": "dm_agent",
                                "error": f"Scene build error: {e}",
                            }
                        )
                else:
                    # Минимальная сцена для диалога — кто в комнате
                    _npc_pos = scene_state.get("npc_positions", {})
                    # DEF-KNOW (RM-DM): Рассказчик называет присутствующих
                    # через книгу имён игрока (name_gate): Незнакомец /
                    # Имя (?) / Имя. Пустой гейт — прежнее поведение.
                    _rm_gate = scene_state.get("name_gate", {}) or {}
                    _present = []
                    for _nid, _ndata in _npc_pos.items():
                        if _nid == "player":
                            continue
                        if _rm_gate:
                            _nname = str(_rm_gate.get(_nid) or "Незнакомец")
                        else:
                            _nname = _ndata.get("name", _nid) if isinstance(_ndata, dict) else _nid
                        _activity = _ndata.get("activity", "") if isinstance(_ndata, dict) else ""
                        _act_str = f" ({_activity})" if _activity else ""
                        _present.append(f"{_nname}{_act_str}")
                    if _present:
                        scene_block = f"В помещении: {', '.join(_present)}.\n\n"
        builder.add_scene(scene_block, location)

        # Блок 4: Состояние игрока — ВСЕГДА если есть раны/стресс, skip только если полностью спокойный
        player_state_block = ""
        _skip_player_state = False  # ADR-DM-001: никогда не пропускать автоматически
        if context and context.get("player_state"):
            _lines = []
            for pname, pdata in context["player_state"].items():
                if not pdata or not isinstance(pdata, dict):
                    continue
                # BUG-EPISTEMIC FIX (§17): Читаем affective_load (проекция), а не скрытый stress
                _stress_val = pdata.get("affective_load", 0.0) * 100
                if _stress_val > 1.0:
                    _stress_word = (
                        "в напряжении" if _stress_val >= 60 else ("нервничает" if _stress_val >= 30 else "спокоен")
                    )
                else:
                    _stress_word = (
                        "в напряжении" if _stress_val >= 0.6 else ("нервничает" if _stress_val >= 0.3 else "спокоен")
                    )
                _lines.append(f"- {pname}: {_stress_word}, эмоция: {pdata.get('emotion', 'neutral')}")
                # P3: DM видит смерть как факт из player_state, не вычисляет
                if pdata.get("life_status") == "DEAD":
                    _lines.append("  МЁРТВ — смерть необратима")
                wounds = pdata.get("wounds")
                if wounds and wounds != "нет":
                    wounds_str = ", ".join(wounds) if isinstance(wounds, list) else str(wounds)
                    _lines.append(f"  травмы: {wounds_str}")
                conditions = pdata.get("conditions")
                if conditions and conditions != "нет":
                    cond_str = ", ".join(conditions) if isinstance(conditions, list) else str(conditions)
                    _lines.append(f"  состояния: {cond_str}")
                if pdata.get("posture") and pdata["posture"] != "standing":
                    _lines.append(f"  поза: {pdata['posture']}")
                if pdata.get("will_state") and pdata["will_state"] != "free":
                    _lines.append(f"  воля: {pdata['will_state']}")
                _integrity = pdata.get("identity_integrity", 1.0)
                if isinstance(_integrity, (int, float)) and _integrity < 0.8:
                    _lines.append("  целостность личности снижена — ДЕГРАДАЦИЯ")
            if _lines:
                # Для диалога пропускаем если только "спокоен" без ран
                if _skip_player_state and len(_lines) <= 1 and "спокоен" in _lines[0]:
                    player_state_block = ""
                else:
                    player_state_block = "Состояние игрока (факт — отражай в повествовании):\n" + "\n".join(_lines)
        builder.add_player_state(player_state_block)

        # P3: Death Scene — DM narrates смерть как проекция замороженного state
        # DM НЕ вычисляет смерть — life_status читается из player_state (проекция S75)
        _is_player_dead = False
        if context and context.get("player_state"):
            for _dp_name, _dp_data in context["player_state"].items():
                if isinstance(_dp_data, dict) and _dp_data.get("life_status") == "DEAD":
                    _is_player_dead = True
                    break
        if _is_player_dead:
            builder.add_custom_block(
                "СМЕРТЬ ИГРОКА",
                "Игрок мёртв. Это необратимо. Опиши момент смерти — последний вздох, угасание сознания, "
                "реакцию окружающего мира и свидетелей. Не предлагай вариантов воскрешения. "
                "Мир продолжает жить — NPC реагируют на произошедшее. "
                "Тон: трагический, финальный. Максимум 4 предложения.",
            )

        # Блок 4.5: Наблюдаемые симптомы NPC (The Fool: только видимые следы, не внутренние состояния)
        # ADR-DM-001: Симптомы — ВСЕГДА. DM описывает что видит игрок, даже в диалоге.
        if context:
            _perception = (
                getattr(context, "player_perception", None)  # noqa: ENIGMA002
                if hasattr(context, "player_perception")
                else (
                    context.get("player_perception")  # noqa: ENIGMA001
                    if isinstance(context, dict)
                    else None
                )
            )
            _traces = []
            if isinstance(_perception, dict):
                _traces = _perception.get("embodied_traces", [])
            elif _perception and hasattr(_perception, "embodied_traces"):
                _traces = _perception.embodied_traces
            if _traces:
                _obs_lines = []
                for _t in _traces:
                    if isinstance(_t, dict):
                        _npc_name = _t.get("npc_name", _t.get("npc_id", "???"))
                        # Собираем наблюдаемые моторные симптомы (не эмоции!)
                        _symptoms = []
                        if _t.get("is_shaking"):
                            _symptoms.append("явно дрожит")
                        if _t.get("is_frozen"):
                            _symptoms.append("замер на месте")
                        if _t.get("locomotion_instability", 0) > 0.2:
                            _symptoms.append("покачивается")
                        if _t.get("posture_rigidity", 0) > 0.3:
                            _symptoms.append("напряжённая поза")
                        if _t.get("locomotion_instability", 0) > 0.7:
                            _symptoms.append("шатается")
                        if _symptoms:
                            _obs_lines.append(f"- {_npc_name}: {', '.join(_symptoms)}")
                if _obs_lines:
                    builder.add_custom_block(
                        "Наблюдаемые симптомы NPC (видимые — отражай в повествовании)",
                        "\n".join(_obs_lines),
                    )

        # Блок 4.7: Контекст NPC (роль, описание — для правдоподобного нарратива)
        # ADR-DM-001: NPC онтология — ВСЕГДА в промпте. Без этого DM не знает КТО перед ним.
        _anr = getattr(context, "all_npcs_raw_snapshot", None) if context else None  # noqa: ENIGMA001, ENIGMA002
        if _anr is None and isinstance(context, dict):
            _anr = context.get("all_npcs_raw_snapshot")
        if _anr:
            _npc_ctx_lines = []
            for _npc in _anr:
                if not isinstance(_npc, dict):
                    continue
                _nid = _npc.get("npc_id") or _npc.get("id", "")
                if _nid == "player":
                    continue
                _desc = _npc.get("description", "")
                _title = ""
                _sp = _npc.get("status_profile")
                if isinstance(_sp, dict):
                    _title = _sp.get("title", "")
                _name = _npc.get("name", _nid)
                if _desc or _title:
                    _role_str = f"{_title}: " if _title else ""
                    _line = f"- {_name}: {_role_str}{_desc}"
                else:
                    _line = f"- {_name}"
                # SHI-FIX VOICE: добавляем voice_profile (стиль речи) и author_notes (режиссёрская)
                _voice = _npc.get("voice_profile", "")
                _author = _npc.get("author_notes", "")
                if _voice:
                    _line += f"\n  Голос: {_voice}"
                if _author and settings.content_policy.hardcore_mode:
                    _line += f"\n  Режиссёрская: {_author}"
                _npc_ctx_lines.append(_line)
            if _npc_ctx_lines:
                builder.add_custom_block(
                    "Контекст NPC (кто они и как говорят — используй для правдоподобия)",
                    "\n".join(_npc_ctx_lines),
                )

        # Блок 5: Проверки — для диалога пропускаем автоуспех
        if not _is_light_dialog:
            checks = rules_result.get("checks", []) if rules_result else []
            _has_real_check = (
                any(
                    c.get("result") not in ("Нет проверок", None, "")
                    and "провал" not in str(c.get("result", "")).lower()
                    or c.get("instruction")
                    for c in checks
                )
                if checks
                else False
            )
            rules_str = (
                "\n".join(
                    f"- {c.get('player', 'Unknown')}: {c.get('result', c.get('instruction', ''))}" for c in checks
                )
                if _has_real_check
                else ""
            )
            builder.add_rules(rules_str)

        # Блок 6: Изменения мира — для диалога только если кто-то пришёл
        _arrivals = (context or {}).get("npc_arrivals", [])
        if not _is_light_dialog or _arrivals:
            world_changes = world_result.get("world_events", []) if world_result else []
            if _arrivals:
                world_changes = list(world_changes) + [
                    f"В локацию вошёл NPC: {npc_id} — опиши его появление" for npc_id in _arrivals
                ]
            world_str = "\n".join(f"- {w}" for w in world_changes) if world_changes else ""
            if world_str:
                builder.add_world_changes(world_str)

        # Блок 7: Continuity
        continuity_block = ""
        if context:
            _cont = context.get("scene_continuity")
            if _cont and hasattr(_cont, "to_prompt_block"):
                continuity_block = _cont.to_prompt_block() + "\n\n"
        builder.add_continuity(continuity_block)

        # Блок 8: Guardrail — для 7B нельзя показывать предыдущий текст (модель его повторяет)
        # Вместо этого — краткий флаг без содержимого
        guardrail = ""
        if context:
            recent = context.get("recent_memory", [])
            _meaningful = [e for e in recent[-5:] if MSG_NOTHING_HAPPENED not in str(e)]
            if _meaningful:
                guardrail = "ЗАПРЕЩЕНО: повторять предыдущий ответ дословно или по смыслу. Опиши НОВУЮ реакцию."
        builder.add_guardrail(guardrail)

        # Блок 9: Физические ограничения — ВСЕГДА, когда есть факты невозможности
        # (WV REJECTED обязателен к уважению даже в лёгком диалоге);
        # python_engines — по-прежнему только для не-диалогов.
        if context and (not _is_light_dialog or context.get("physics_validation")):
            physics_warnings = ""
            if context.get("physics_validation"):
                invalid = [v for v in context["physics_validation"] if not v.get("valid")]
                if invalid:
                    physics_warnings = "Физические/логические ограничения сцены (ОБЯЗАТЕЛЬНО учитывай):\n"
                    for v in invalid:
                        physics_warnings += (
                            f"- Игрок пытался: {v.get('reason', 'неизвестно')}. "
                            f"Это невозможно потому что: {v.get('explanation', 'нарушение законов физики/логики игры')}. "
                            f"Предложи альтернативу: {v.get('alternative', 'другое действие')}\n"
                        )
                    physics_warnings += "\nТы обязан уважать эти ограничения и не допускать нарушения физики/логики.\n"
            builder.add_custom_block("Физические ограничения", physics_warnings)

            # Результаты вычислений — добавляем только если есть реальные данные
            _has_engine_data = False
            python_engines_block = ""
            if context.get("python_engines"):
                engines = context.get("python_engines")
                if isinstance(engines, dict) and engines:
                    for player_name, data in engines.items():
                        if not isinstance(data, dict):
                            continue
                        _player_block = ""
                        if data.get("combat"):
                            c = data["combat"]
                            _player_block += (
                                f"- Атака: бросок {c.get('roll_str', '?')}, "
                                f"попадание: {'да' if c.get('hit') else 'нет'}, "
                                f"крит: {'да' if c.get('critical') else 'нет'}, "
                                f"урон: {c.get('damage_total', 0)} ({c.get('damage_str', '?')})\n"
                            )
                        if data.get("sandbox"):
                            s = data["sandbox"]
                            success_str = "УСПЕХ" if s.get("success") else "ПРОВАЛ"
                            cons = s.get("consequences", {})
                            cons_str = ", ".join(f"{k}={v}" for k, v in cons.items()) if cons else "нет последствий"
                            _player_block += f"- {success_str}: {s.get('action_type', '?')}. {cons_str}.\n"
                        if _player_block:
                            _has_engine_data = True
                            python_engines_block += f"Игрок {player_name}:\n{_player_block}"
            if _has_engine_data and not _is_light_dialog:
                builder.add_custom_block("Результаты проверок", python_engines_block)

        # Блок 5.5: Combat Outcome (физические последствия для DM)
        _combat_data = {}
        if context:
            _combat_data = getattr(context, "combat_data", None) or (  # noqa: ENIGMA002
                context.get("combat_data", {}) if isinstance(context, dict) else {}
            )
        if _combat_data and not _is_light_dialog:
            _combat_lines = []
            for _npc_id, _cd in _combat_data.items():
                # Промах по расстоянию
                if _cd.get("miss"):
                    _target_name = _cd.get("target_name", _npc_id)
                    _combat_lines.append(
                        f"- {_target_name}: НЕ ДОСТИГНУТ — слишком далеко ({_cd.get('distance', '?')}м, достать можно до {_cd.get('max_range', '?')}м)"
                    )
                    continue
                _hit_parts = []
                if _cd.get("pain_delta", 0) > 0:
                    _hit_parts.append(f"боль +{_cd['pain_delta']:.0f}")
                if _cd.get("shock_impulse", 0) > 0:
                    _hit_parts.append(f"шок {_cd['shock_impulse']:.2f}")
                if _cd.get("blood_loss_delta", 0) > 0:
                    _hit_parts.append(f"кровопотеря +{_cd['blood_loss_delta']:.2f}")
                for _inj in _cd.get("injuries", []):
                    _hit_parts.append(
                        f"травма: {_inj.get('zone', '?')} ({_inj.get('severity', '?')}, {_inj.get('damage_type', '?')})"
                    )
                if _hit_parts:
                    _combat_lines.append(f"- {_npc_id}: {', '.join(_hit_parts)}")
            if _combat_lines:
                builder.add_custom_block(
                    "Последствия атаки (факт — отражай в повествовании)",
                    "\n".join(_combat_lines),
                )

            scene_events_block = ""
            _scene_state = (
                getattr(context, "scene_state", None) if not isinstance(context, dict) else context.get("scene_state")
            )  # noqa: ENIGMA002
            if _scene_state and isinstance(_scene_state, dict) and _scene_state.get("scene_events"):
                try:
                    scene_events_block = SceneStateManager.get_scene_events_block(_scene_state)
                except Exception as e:
                    jsonl_log(
                        {
                            "level": "ERROR",
                            "agent": "dm_agent",
                            "error": f"Scene events error: {e}",
                        }
                    )
            builder.add_custom_block("События сцены", scene_events_block)

            reaction_block = ""
            _ctx = context or {}
            if not _is_light_dialog and _ctx.get("reaction_order"):
                reaction_order = _ctx["reaction_order"]
                forced = _ctx.get("forced_first_speaker")
                if reaction_order:
                    reaction_block = f"{MSG_REACTION_RULE} (Python рассчитал — обязательно соблюдай):\n"
                    if forced:
                        forced_npc = next(
                            (r for r in reaction_order if r.get("npc_id") == forced),
                            None,
                        )
                        forced_name = forced_npc.get("npc_name", forced) if forced_npc else forced
                        reaction_block += f"- {forced_name} РЕАГИРУЕТ ПЕРВЫМ — он не может промолчать.\n"
                    for r in reaction_order:
                        threshold = r.get("threshold", "")
                        triggers = ", ".join(r.get("triggers", []))
                        if threshold == "must_react":
                            label = "обязан вмешаться"
                        elif threshold == "will_react":
                            label = "реагирует"
                        else:
                            label = "замечает"
                        reaction_block += (
                            f"- {r.get('npc_name', 'Unknown')}: {label}"
                            + (f" (причина: {triggers})" if triggers else "")
                            + "\n"
                        )
                    reaction_block += f"{MSG_MAX_REPLIES} NPC за ход. Остальные NPC молчат.\n"
            builder.add_custom_block("Очередность реакций", reaction_block)

        # Финальная директива — для 7B последний блок имеет наибольший вес.
        # Пакет C: actions_str уже канонизирован (raw запрещён инвариантом C) —
        # здесь сырого текста быть не может, вторая точка закрыта той же строкой.
        # FIX-DBL-PREFIX: actions_str уже несёт префикс «Действие игрока: ...»
        # (все 4 return-пути _presentation_safe_actions: :674/:675/:678/:713).
        # Вторая обёртка здесь порождала «Действие игрока: Действие игрока: ...»
        # в РЕАКЦИЯ-блоке, который рассказчик-LLM воспроизводил в narrative.
        _final_lines = [actions_str.strip()]
        if _target_id:
            _final_lines.append(f"Опиши реакцию {_target_name}. Не описывай перемещение — NPC уже рядом.")
        # FIX-ECHO-GUARD: рассказчик цитировал служебные блоки промпта в narrative
        # («Действие игрока: ...», «Игрок обратился к ... — ТОЛЬКО ... отвечает»).
        # Последний блок = наибольший вес для 7B — запрет ставим сюда.
        _final_lines.append(
            "Служебные пометки блоков («Действие игрока», «РЕАКЦИЯ», «Очередность реакций», "
            "правила «Игрок обратился...») — служебные: в рассказ их не переноси и не пересказывай. "
            "Выводи только художественный текст происходящего."
        )
        builder.add_custom_block("РЕАКЦИЯ", "\n".join(_final_lines))

        # Строим контракт с внешним system_prompt
        system_prompt = self._get_system_prompt(is_r3_direct=(_dm_frame is not None))
        return builder.build(system_prompt=system_prompt)

    @staticmethod
    def _presentation_safe_actions(context: Optional[Dict], actions: List[PlayerAction]) -> str:
        """Пакет C: канонизированное описание хода игрока для DM.

        Источник — player_intent_projection (результат Understanding:
        semantic_action / semantic_acts / target). Никакого сырого текста
        PlayerAction.action (инвариант C, вердикт Мастера).
        Деградация: без projection — нейтральный факт действия, без содержания.
        """
        _proj = (context or {}).get("player_intent_projection") or {}
        if not _proj:
            # Деградация без projection (порядок фаз: Understanding строится
            # ПОСЛЕ DM-вызова — бэклог «Understanding до DM»). Честный
            # структурный факт вместо пустой заглушки: адресат из контекста
            # DM (structural, инвариант C соблюдён — raw PlayerAction не
            # читается). Имя — канонический резолвер (ADR-O-148).
            _tgt = str((context or {}).get("player_target_id") or "").strip()
            if _tgt:
                try:
                    from app.services.scene_state_manager import npc_id_to_display as _n2d

                    _tgt_name = _n2d(_tgt)
                except Exception:
                    _tgt_name = ""
                if _tgt_name and _tgt_name != _tgt:
                    return f"Действие игрока: взаимодействие с {_tgt_name}"
                return "Действие игрока: взаимодействие с собеседником"
            # Деградация без projection: нейтральный факт, БЕЗ чтения полей
            # PlayerAction (инвариант C: player_name/action недоступны DM).
            return "Действие игрока (детали недоступны — канонизация не удалась)"
        _acts = _proj.get("semantic_acts") or []
        _act_desc: list = []
        for _a in _acts:
            _t = str(_a.get("type") or "").upper()
            _p = _a.get("params") or {}
            if _t == "GREETING":
                _act_desc.append("приветствие")
            elif _t == "SELF_INTRODUCTION":
                # Имя — знание NPC, НЕ факт DM: в summary имя НЕ попадает
                # (его источник — cognition-блок адресата в DMFrame).
                _act_desc.append("представление себя")
            elif _t == "QUESTION":
                _topic = _p.get("topic")
                _act_desc.append(f"вопрос (тема: {_topic})" if _topic else "вопрос")
            elif _t == "ASSERT":
                _claim = str(_p.get("claim") or "")
                # Содержимое claim — знание NPC через cognition, DM не получает.
                _act_desc.append("утверждение о себе/мире")
            elif _t == "ASK_NAME":
                _act_desc.append("вопрос об имени")
            elif _t == "ASK_IDENTITY":
                _act_desc.append("вопрос о личности собеседника")
            elif _t == "ASK_LOCATION":
                _act_desc.append("вопрос о местоположении")
            elif _t == "FAREWELL":
                _act_desc.append("прощание")
            elif _t == "COMPLIMENT":
                _act_desc.append("комплимент")
            elif _t == "THREAT":
                _act_desc.append("угроза")
            else:
                _act_desc.append(f"речевой акт {_t.lower()}" if _t else "неопределённый акт")
        _target = _proj.get("target") or _proj.get("target_id") or ""
        _sem = _proj.get("semantic_action") or ""
        _lines = ["Действие игрока (канонизировано):"]
        if _sem:
            _lines.append(f"- тип действия: {_sem}")
        if _target:
            _lines.append(f"- адресат: {_target}")
        if _act_desc:
            _lines.append("- речевые акты: " + "; ".join(_act_desc))
        else:
            _lines.append("- речевые акты: не определены")
        return "\n".join(_lines)

    def _build_prompt(
        self,
        location: str,
        actions_str: str,
        rules_result: Dict,
        npc_result: Dict,
        world_result: Dict,
        context: Optional[Dict] = None,
    ) -> str:
        """Обёртка для совместимости — делегирует на _build_contract."""
        contract = self._build_contract(
            location,
            actions_str,
            rules_result,
            npc_result,
            world_result,
            context,
        )
        # Диагностика: первый раз печатаем полный промпт
        if not getattr(self, "_prompt_printed", False):
            if settings.dm_debug:
                logger.debug(
                    f"[DM_CONTRACT]\nsystem: {contract.system_prompt[:200]}...\nuser: {contract.user_prompt[:1200]}...\n[/DM_CONTRACT]"
                )
            self._prompt_printed = True
        return cast('str', contract.user_prompt)

    def _get_system_prompt(self, is_r3_direct: bool = False) -> str:
        """Загружает системный промпт из файла. Fallback — минимальный."""
        try:
            file_prompt = load_system_prompt(settings.system_prompt_file)
            if file_prompt and len(file_prompt) > 20:
                return cast('str', file_prompt)
        except Exception as e:
            logger.warning(f"[B5-FIX] silent failure suppressed: {e}")

        # Fallback — только если файл промпта отсутствует
        return "Ты — Мастер Подземелий D&D 5e. Отвечай ТОЛЬКО по-русски. НЕ ПИШИ по-китайски (中文). 2-3 предложения. Не говори за игрока."

    @staticmethod
    def _as_dict(ctx: Any) -> dict:
        """PipelineContext → dict. Совместимость с legacy .get()/[] в _build_contract."""
        if ctx is None:
            return {}
        if isinstance(ctx, dict):
            return ctx
        from dataclasses import asdict

        return asdict(ctx)

    def narrate(
        self,
        location: str,
        actions: List[PlayerAction],
        rules_result: Dict,
        npc_result: Dict,
        world_result: Dict,
        world_canon_exists: bool,
        context: Optional[Dict] = None,
    ) -> Dict:
        context = self._as_dict(context)
        # Пакет C: инвариант C — канонизация вместо raw (второй путь).
        actions_str = self._presentation_safe_actions(context, actions)

        # Строим контракт (содержит system + user prompt)
        contract = self._build_contract(
            location,
            actions_str,
            rules_result,
            npc_result,
            world_result,
            context,
        )

        # Диагностика: конец промпта (для 7B последний блок = самый влиятельный)
        _sys_words = len(contract.system_prompt.split())
        _usr_words = len(contract.user_prompt.split())
        if settings.dm_debug:
            logger.debug(f"[DM_CONTRACT] id={contract.contract_id} sys_tokens~{_sys_words} user_tokens~{_usr_words}")
        if settings.dm_debug:
            logger.debug(f"[DM_CONTRACT] user (last 800 chars):\n...{contract.user_prompt[-800:]}\n[/DM_CONTRACT]")

        if not contract.user_prompt.strip():
            # Контракт пустой — не отправляем в LLM, сразу fallback
            jsonl_log(
                {
                    "level": "ERROR",
                    "agent": "dm_agent",
                    "error": "Empty contract",
                    "action": actions_str,
                }
            )
            return self._fallback_narrate()

        raw = self.router.request_for_agent(
            agent_name="dm",
            prompt=contract.user_prompt,
            system_prompt=contract.system_prompt,
            params=GenerationParams(max_tokens=settings.dm_max_tokens),
        )

        # A3-FIX: Вынесено в DMResponseNormalizer (DM Output Contract Layer).
        from app.services.verbalization.dm_response_normalizer import (
            DMResponseNormalizer,
        )

        dm_output = DMResponseNormalizer.normalize(raw)
        dm_text = dm_output.dm_text

        # FIX-3: Убрано `dm_text = result.get("dm_response", "")` —
        # result здесь не существует (DMResponseNormalizer возвращает DMOutput, не dict).
        # Это вызывало NameError → пустой dm_text → валидатор fallback → "Ничего не произошло".
        # dm_text уже установлен из dm_output.dm_text выше.

        # 2. Валидация — только текст dm_response, не сырой JSON
        from app.services.verbalization.response_validator import ResponseValidator

        validator = ResponseValidator(contract)
        # A4-FIX: передаём recent_text для проверки повторов.
        _recent = self._get_last_dm_response()

        # Инвариант 2: Передаём имена NPC, реально двигавшихся в симуляции
        _allowed_npcs = set()
        _npc_moves = npc_result.get("npc_movement_summary", []) if npc_result else []
        for move_str in _npc_moves:
            # Извлекаем имя NPC (берём первое слово до двоеточия или просто слово)
            parts = move_str.split(":")
            if len(parts) > 1:
                _allowed_npcs.add(parts[0].strip())
            else:
                _allowed_npcs.add(move_str.split()[0].strip())

        validation = validator.validate(
            dm_text,
            recent_text=_recent,
            allowed_moving_npcs=_allowed_npcs,
            addressee=getattr(self, "_last_target_name", None),
        )

        if validation.is_fallback and validation.violation == "non_russian":
            # ADR-O-147: CJK Retry — модель сгенерировала китайский.
            # Вместо слепого fallback — повторяем запрос с усиленным языковым якорем.
            _RUSSIAN_REINFORCE = (
                "\n\n!!! ВНИМАНИЕ: Твой предыдущий ответ содержал китайские иероглифы. "
                "Это КАТЕГОРИЧЕСКИ ЗАПРЕЩЕНО. Пиши ТОЛЬКО по-русски. "
                "Каждое слово — русское. Ни одного китайского символа. !!!\n"
            )
            _reinforced_system = contract.system_prompt + _RUSSIAN_REINFORCE
            jsonl_log(
                {
                    "level": "WARN",
                    "agent": "dm_agent",
                    "event": "cjk_retry_1",
                    "original_preview": dm_text[:100],
                }
            )

            raw_retry = self.router.request_for_agent(
                agent_name="dm",
                prompt=contract.user_prompt,
                system_prompt=_reinforced_system,
                params=GenerationParams(max_tokens=settings.dm_max_tokens),
            )
            # R18-A (вердикт Мастера): retry не парсит JSON сам — единый
            # владелец нормализации DMResponseNormalizer (ADR-TZ05-2, запрет
            # №49: dm_agent не знает, как устроен JSON-ответ LLM). Третий
            # формат в будущем = правка нормализатора, не нового if здесь.
            dm_text = DMResponseNormalizer.normalize(raw_retry).dm_text
            # A4-FIX: передаём recent_text для проверки повторов.
            _recent = self._get_last_dm_response()
            validation = validator.validate(
                dm_text,
                recent_text=_recent,
                addressee=getattr(self, "_last_target_name", None),
            )

        # Шаг «Верный рассказчик»: механическая привязка говорящего
        # (п.1 ревизии 2026-12-21). Захват ответа другим NPC заменяется
        # реальной репликой адресата; нет уверенности — не трогаем.
        dm_text = self._enforce_speaker_binding(dm_text, npc_result, context)

        if validation.is_fallback:
            jsonl_log(
                {
                    "level": "WARN",
                    "agent": "dm_agent",
                    "violation": validation.violation,
                    "fallback_text": validation.text,
                }
            )
            dm_text = validation.text

        # FIX-4: Гарантируем, что возвращаем dict с dm_response.
        # result может не существовать, если не было CJK retry.
        return {"dm_response": dm_text}

    def _get_last_dm_response(self) -> Optional[str]:
        """Возвращает последний DM-ответ из истории (safe access)."""
        mem_mgr = getattr(self, "_memory_manager", None)  # noqa: ENIGMA002
        if not mem_mgr:
            return None
        try:
            journal = mem_mgr.get_recent_dm_responses(limit=1)
            if journal:
                return cast(Optional[str], journal[0])
        except Exception as e:
            logger.warning(f"[DM_AGENT] could not get recent DM response: {e}")
        return None

    def _enforce_speaker_binding(self, dm_text: str, npc_result: Dict, context: Dict) -> str:
        """Механическая привязка говорящего (п.1 ревизии 2026-12-21, Ориентир-1).

        Диалоговый ход: показанный игроку ответ обязан быть репликой
        адресата. Автор определяется механически (ретро-калибровка на
        логах live2 7/8 и final 3/8 — совпало с человеческой оценкой):
        явный префикс «Имя:», иначе имя NPC сцены, встреченное раньше
        всех. Автор — другой NPC, адресат не назван вовсе, реальная
        реплика адресата существует — заменяем. Не уверены — не трогаем
        (урок wrong_addressee x5, D82b: сторож не режет живой нарратив).
        """
        import re

        try:
            _partner_id = str(context.get("player_target_id") or "")
            if not _partner_id or not dm_text.strip():
                return dm_text
            # Кандидаты-имена: DMFrame — канонические имена сцены (§21.1).
            _frame = npc_result.get("dm_frame") if npc_result else None
            _names: Dict[str, str] = {}
            if _frame is not None:
                for _npc in list(getattr(_frame, "focus_npcs", []) or []) + list(
                    getattr(_frame, "background_npcs", []) or []
                ):
                    _nid = str(getattr(_npc, "npc_id", "") or "")
                    _nm = str(getattr(_npc, "name", "") or "")
                    if _nid and _nm and _nm != _nid:
                        _names[_nid] = _nm
            if _partner_id not in _names:
                from app.services.scene_state_manager import npc_id_to_display as _res

                _resolved = str(_res(_partner_id) or "")
                if _resolved and _resolved != _partner_id:
                    _names[_partner_id] = _resolved
            _partner_name = _names.get(_partner_id, "")
            if not _partner_name:
                return dm_text  # имени адресата нет — не уверены, не трогаем

            def _forms(npc_id: str) -> List[str]:
                _nm = _names[npc_id]
                base = [_nm]
                _w = _nm.split()
                if _w:
                    base.append(_w[0])
                    if len(_w[0]) >= 5:
                        base.append(_w[0][:4])
                if npc_id == _partner_id:
                    for _f in (context.get("name_forms") or []):
                        base.extend([str(_f), str(_f).capitalize()])
                return list(dict.fromkeys(base))

            _author = ""
            _m = re.match(r"^\s*([А-ЯЁA-Z][^:\n]{1,40}):\s", dm_text)
            if _m:
                _head = _m.group(1)
                for _nid in _names:
                    if any(f in _head for f in _forms(_nid)):
                        _author = _nid
                        break
            if not _author:
                _best, _best_pos = "", len(dm_text)
                for _nid in _names:
                    for _f in _forms(_nid):
                        _pos = dm_text.find(_f)
                        if _pos != -1 and _pos < _best_pos:
                            _best, _best_pos = _nid, _pos
                _author = _best
            if not _author or _author == _partner_id:
                return dm_text

            # Захват подтверждён: ищем реальную реплику адресата.
            for _item in [str(x) for x in (npc_result.get("npc_reactions") or [])]:
                _mm = re.match(r"^\s*([^:\n]{1,40}):\s*(.*)$", _item, re.S)
                if not _mm:
                    continue
                _body = _mm.group(2).strip()
                if _partner_name in _mm.group(1) and _body not in ("", "…", "..."):
                    logger.warning(
                        f"[SPEAKER_BIND] dm_response говорил '{_author}', адресат "
                        f"'{_partner_id}' — заменено реальной репликой адресата"
                    )
                    jsonl_log(
                        {
                            "level": "WARN",
                            "agent": "dm_agent",
                            "event": "speaker_bind",
                            "hijacker": _author,
                            "addressee": _partner_id,
                        }
                    )
                    return _item.strip()
            logger.warning(
                f"[SPEAKER_BIND] захват '{_author}' подтверждён, реплики адресата "
                f"'{_partner_id}' нет — ответ оставлен как есть"
            )
            return dm_text
        except Exception as _bind_err:
            logger.warning(f"[SPEAKER_BIND] гейт упал, ответ не тронут: {_bind_err}")
            return dm_text

    async def stream_narrate(
        self,
        location: Any,
        actions: Any,
        rules_result: Any,
        npc_result: Any,
        world_result: Any,
        world_canon_exists: Any,
        context: Any = None,
        is_session_start: Any = False,
    ) -> AsyncIterator[str]:
        """
        Async streaming генерация для SSE роута.
        Загружает модель через ModelPool.get_model_async(), затем стримит токены.
        """
        context = self._as_dict(context)
        # Пакет C (вердикт Мастера): RAW PLAYER TEXT запрещён как канал
        # знания DM (инвариант C). Канонизированная проекция Understanding.
        actions_str = self._presentation_safe_actions(context, actions)

        # Контракт всегда — intro через флаг в контексте, не отдельный промпт
        if is_session_start and context:
            context["session_start"] = True
        prompt = self._build_prompt(
            location,
            actions_str,
            rules_result,
            npc_result,
            world_result,
            context,
        )

        system_prompt = self._get_system_prompt(is_r3_direct=(npc_result.get("dm_frame") is not None))

        _prompt_preview = (prompt[:500] + "...") if len(prompt) > 500 else prompt
        _sys_preview = (system_prompt[:200] + "...") if system_prompt and len(system_prompt) > 200 else system_prompt
        jsonl_log(
            {
                "level": "INFO",
                "agent": "llm_input",
                "capability": "narrative",
                "prompt_preview": _prompt_preview,
                "system_prompt": _sys_preview or "",
            }
        )

        # COV-2/D65: playback — стрим обслуживается из replay-кэша ДО запроса
        # провайдера (модель не запрашивается); miss = громко (стандарт D67).
        _cached_stream = self.router.playback_stream_lookup(
            "dm_narrative",
            prompt,
            system_prompt,
            GenerationParams(max_tokens=settings.dm_max_tokens),
        )
        if _cached_stream is not None:
            for _i in range(0, len(_cached_stream), 8):
                yield _cached_stream[_i : _i + 8]
            return

        _stream_params = GenerationParams(max_tokens=settings.dm_max_tokens)
        provider = await self._get_provider_async("narrative")

        if provider is None or not hasattr(provider, "stream_tokens"):
            # COV-2/D66-мин (вердикт Мастера — безусловно): семафорная ветка
            # router.request исполняет СИНХРОННЫЙ urllib внутри async → loop
            # замораживается на таймауты провайдера (probe П4a: ~3с; худший
            # случай до 9с+backoff-sleep). to_thread — преемник RE-D2: тяжёлый
            # вызов не имеет права стоять на потоке петли. Сериализация к
            # модели сохранена (внутри worker-ветки — свой lock).
            result: Any = await asyncio.to_thread(
                self.router.request,
                "narrative",
                prompt,
                system_prompt=system_prompt,
                params=_stream_params,
            )
            if isinstance(result, dict):
                yield result.get("dm_response", "")
            else:
                yield str(result)
            return

        # Router observability: streaming проходит ЧЕРЕЗ Router, не в обход (ADR-147)
        _router = self.router
        _stream_ctx = _router.notify_stream_start(
            "dm_narrative",
            "narrative",
            prompt=prompt,
            system_prompt=system_prompt,
            params=_stream_params,
        )
        _total_chars = [0]  # mutable counter для closure (thread-safe via GIL)
        _full_text: list[str] = []  # COV-2/D65: буфер полного ответа для replay-кэша

        q: asyncio.Queue[str | None] = asyncio.Queue()
        loop = asyncio.get_running_loop()

        import re as _re

        # S203/P0 FIX: Streaming-aware JSON field decoder.
        # Пропускает префикс JSON до значения dm_response и стримит только содержимое строки.
        class _StreamingJsonFieldDecoder:
            _PREFIX_RE = _re.compile(r'^\s*\{?\s*"dm_response"\s*:\s*"')

            def __init__(self) -> None:
                self._buf = ""
                self._streaming = False
                self._done = False

            def feed(self, token: str) -> str:
                if self._done:
                    return ""
                self._buf += token
                if not self._streaming:
                    m = self._PREFIX_RE.match(self._buf)
                    if not m and len(self._buf) > 60:
                        self._streaming = True
                        head = self._buf
                        self._buf = ""
                        return head
                    if m:
                        self._buf = self._buf[m.end() :]
                        self._streaming = True
                    else:
                        return ""
                out: list[str] = []
                i = 0
                while i < len(self._buf):
                    c = self._buf[i]
                    if c == "\\" and i + 1 < len(self._buf):
                        out.append(self._buf[i + 1])
                        i += 2
                        continue
                    if c == '"':
                        self._done = True
                        self._buf = ""
                        return "".join(out)
                    out.append(c)
                    i += 1
                self._buf = ""
                return "".join(out)

        def _producer() -> None:
            buffer = ""
            tail_len = max(len(st) for st in _STOP_TOKENS)
            decoder = _StreamingJsonFieldDecoder()
            try:
                for token in provider.stream_tokens(
                    prompt=prompt,
                    params=GenerationParams(max_tokens=settings.dm_max_tokens),
                    system_prompt=system_prompt,
                ):
                    if not token:
                        continue
                    # P0 FIX: Пропускаем токен через декодер, чтобы извлечь только dm_response
                    token = decoder.feed(token)
                    if not token:
                        continue
                    buffer += token
                    _total_chars[0] += len(token)
                    _full_text.append(token)  # COV-2/D65: полный ответ для кэша

                    if _has_stop_token(buffer):
                        clean = _strip_stop_tokens(buffer)
                        if clean and not loop.is_closed():
                            asyncio.run_coroutine_threadsafe(q.put(clean), loop)
                        if not loop.is_closed():
                            asyncio.run_coroutine_threadsafe(q.put(None), loop)
                        return

                    if len(buffer) > tail_len:
                        to_send = buffer[:-tail_len]
                        buffer = buffer[-tail_len:]
                        if to_send and not loop.is_closed():
                            asyncio.run_coroutine_threadsafe(q.put(to_send), loop)

                if buffer and not loop.is_closed():
                    clean = _strip_stop_tokens(buffer)
                    if clean:
                        asyncio.run_coroutine_threadsafe(q.put(clean), loop)

            except Exception as e:
                if not loop.is_closed():
                    asyncio.run_coroutine_threadsafe(q.put(f"\n[Ошибка стриминга: {e}]"), loop)
            finally:
                # Router observability: streaming завершён (ADR-147)
                if _stream_ctx is not None:
                    try:
                        # COV-2/D65: полный декодированный ответ уходит в кэш
                        _router.notify_stream_end(_stream_ctx, _total_chars[0], full_text="".join(_full_text))
                    except Exception as e:
                        logger.warning(f"[B5-FIX] silent failure suppressed: {e}")
                if not loop.is_closed():
                    asyncio.run_coroutine_threadsafe(q.put(None), loop)

        threading.Thread(target=_producer, daemon=True).start()

        while True:
            item = await q.get()
            if item is None:
                break
            yield item

    async def _get_provider_async(self, capability: str) -> Any:
        from app.services.llm.provider_manager import get_model_pool
        from app.services.llm.router import CAPABILITY_MODEL_PREFERENCES, Capability

        capability_obj = Capability(capability) if isinstance(capability, str) else capability
        preferred_keys = CAPABILITY_MODEL_PREFERENCES.get(capability_obj, [])

        pool = get_model_pool()
        if pool is None:
            return None  # S313: runtime-гвард (cast лжёт на мусоре)

        for model_key in preferred_keys:
            if pool.is_model_available(model_key):
                model_provider = await pool.get_model_async(model_key, agent="dm_narrative", timeout_sec=60)
                if model_provider and model_provider.is_available():
                    return model_provider.provider

        return None

    def _fallback_narrate(self, error: Optional[Exception] = None) -> Dict:
        _msg = MSG_NOTHING_HAPPENED
        _llm_degraded = False
        if error is not None:
            _err_text = str(error).lower()
            if "llama" in _err_text or "недоступн" in _err_text or "pool" in _err_text or "timeout" in _err_text:
                _msg = MSG_LLM_UNAVAILABLE
                # UX-FB (Тай): деградация хода — сигнал модалке-предложению
                # рестарта (D61-контур). НЕ record_failure: транзиент не
                # должен лочить пул на 300с (ход восстанавливается сам).
                _llm_degraded = True
        return {
            "dm_response": _msg,
            "npc_reactions": [],
            "world_changes": [],
            "llm_degraded": _llm_degraded,
            "llm_degraded_reason": (
                str(error)[:200] if (_llm_degraded and error is not None) else None  # noqa: ENIGMA001
            ),
        }
