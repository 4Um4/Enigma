"""FIX-K23 (DIAG137/138a): одноразовые импульсы диалога -> utility.

Канал «слова -> дела»: после живой (не fallback) реплики НПС последняя строка
игрока из тетради STM классифицируется в одноразовый импульс; DecisionHub
следующего тика сам взвешивает — давление искривляет utility, не приказывает
(ADR-O-391, прецедент MEM-3).

Точки интеграции (все вызовы fail-open в try/except — тик и диалог не зависят
от канала):
- dialogue_executor: add_from_dialogue после живой реплики;
- npc_tick_pipeline: drain -> npc_memory_modifiers (FIX-K23 DIAG138a);
- campaign_lifecycle: clear_campaign на new_game (FIX-K23-beta DIAG141h —
  карманы прошлой битвы не подтекают в новую кампанию).

Ключи весов — канон scores DecisionHub: lowercase Intent.values (нормализация
кейса в decision_hub). Нелегальный ключ безвреден: модификатор применяется
только при `intent in scores`.
"""

from __future__ import annotations

import logging
import re
import threading
from typing import Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)

_MAX_WEIGHT = 0.5
_MAX_POCKET = 8
_SECRET_AMPLIFIER = 1.5

_THREAT_WORDS = (
    "убью",
    "сдохнешь",
    "сдохни",
    "проучу",
    "расправ",
    "ненавижу",
    "мерзав",
    "подонок",
    "тварь",
    "покараю",
)
_ORDER_WORDS = (
    "отдай",
    "верни",
    "дай мне",
    "принеси",
    "убирайся",
    "отойди",
    "немедленно",
    "требую",
    "приказываю",
    "перестань",
    "хватит",
)
_PLEA_WORDS = ("помоги", "спаси", "прошу тебя", "выручай", "нужна помощь")
_RUMOR_WORDS = ("слух", "говорят", "шепчут", "болтают", "слышал", "ходят разговоры")


def classify_player_line(line: str) -> Dict[str, float]:
    """Строка игрока -> веса-импульсы (малые веса: искривляет, не приказывает)."""
    text = (line or "").strip().lower()
    if not text:
        return {}
    weights: Dict[str, float] = {}

    def _bump(intent: str, delta: float) -> None:
        weights[intent] = round(min(weights.get(intent, 0.0) + delta, _MAX_WEIGHT), 4)

    if any(w in text for w in _THREAT_WORDS):
        _bump("flee", 0.30)
        _bump("intimidate", 0.15)
    if any(w in text for w in _ORDER_WORDS):
        _bump("approach", 0.20)
        _bump("talk", 0.10)
    if any(w in text for w in _PLEA_WORDS):
        _bump("talk", 0.25)
    if any(w in text for w in _RUMOR_WORDS):
        _bump("spread_rumor", 0.25)
        _bump("talk", 0.10)
    if "?" in text:
        _bump("talk", 0.20)
    if not weights:
        _bump("talk", 0.10)
    return weights


_PLAYER_LINE_RE = re.compile(
    r"^\s*Игрок(?:\s*→\s*[^:]+)?(?:\s*\[[^\]]*\])?\s*:\s*(.+?)\s*$",
    re.IGNORECASE,
)


def extract_last_player_line(stm_text: str) -> Optional[str]:
    """Последняя строка игрока из STM-блока.

    Формат — DialogueSession.to_prompt_block: строка игрока печатается как
    '  Игрок[ → target][ [intent]]: текст'. Fail-open: метки нет — None.
    """
    if not stm_text:
        return None
    found: Optional[str] = None
    for raw in str(stm_text).splitlines():
        match = _PLAYER_LINE_RE.match(raw)
        if match and match.group(1):
            found = match.group(1)
    return found


class DialogueImpulseRegistry:
    """Процессный RAM-реестр карманов импульсов (campaign_id, npc_id).

    Потокобезопасен: продюсер живёт в executor-воркере, drain — в main-потоке
    тика. One-shot: drain вынимает карман целиком — импульс одного разговора
    не переживает своё взвешивание.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._pockets: Dict[Tuple[str, str], List[Dict[str, float]]] = {}

    def add(self, campaign_id: str, npc_id: str, weights: Dict[str, float]) -> None:
        clean: Dict[str, float] = {}
        for k, v in (weights or {}).items():
            try:
                val = round(float(v), 4)
            except (TypeError, ValueError):
                logger.warning(f"[K23-IMPULSE] нечисловой вес отклонён: npc={npc_id} {k}={v!r}")
                continue
            if val > 0.0:
                clean[str(k)] = min(val, _MAX_WEIGHT)
        if not clean:
            return
        key = (str(campaign_id or ""), str(npc_id or ""))
        with self._lock:
            pocket = self._pockets.setdefault(key, [])
            pocket.append(clean)
            if len(pocket) > _MAX_POCKET:
                del pocket[: len(pocket) - _MAX_POCKET]

    def drain(self, campaign_id: str, npc_id: str) -> Dict[str, float]:
        key = (str(campaign_id or ""), str(npc_id or ""))
        with self._lock:
            pocket = self._pockets.pop(key, [])
        merged: Dict[str, float] = {}
        for impulse in pocket:
            for k, v in impulse.items():
                merged[k] = round(min(merged.get(k, 0.0) + v, _MAX_WEIGHT), 4)
        return merged

    def clear_campaign(self, campaign_id: str) -> int:
        target = str(campaign_id or "")
        with self._lock:
            stale = [key for key in self._pockets if key[0] == target]
            for key in stale:
                del self._pockets[key]
        return len(stale)


_registry: Optional[DialogueImpulseRegistry] = None
_registry_lock = threading.Lock()


def get_dialogue_impulse_registry() -> DialogueImpulseRegistry:
    global _registry
    if _registry is None:
        with _registry_lock:
            if _registry is None:
                _registry = DialogueImpulseRegistry()
    return _registry


def add_from_dialogue(
    campaign_id: str,
    npc_id: str,
    player_line: str,
    secret_directive: bool = False,
) -> Dict[str, float]:
    """Продюсер K23: строка игрока -> одноразовый импульс.

    Возвращает фактически поставленные веса ({} — импульс не поставлен).
    """
    line = (player_line or "").strip()
    if not line:
        return {}
    weights = classify_player_line(line)
    if secret_directive:
        weights = {
            k: round(min(v * _SECRET_AMPLIFIER, _MAX_WEIGHT), 4)
            for k, v in weights.items()
        }
    if not weights:
        return {}
    get_dialogue_impulse_registry().add(campaign_id, npc_id, weights)
    logger.info(
        "[K23-IMPULSE] queued npc=%s weights=%s secret_directive=%s",
        npc_id,
        weights,
        secret_directive,
    )
    return weights
