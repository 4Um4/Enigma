# backend/app/services/replay/llm_cache.py
"""
Подсистема 2: Логика кэширования LLM-ответов для Replay (Этап 2.3).
Инкапсулирует хеширование промпта, чтобы избежать дублирования (DRY).

Вердикт P3.4 (2026-12-12): обёртка LLMCache удалена — router работает
с ReplayStore напрямую (get_llm_call/record_llm_call, COV-D67); живой
API модуля — compute_prompt_hash.
"""

import hashlib
import logging
from typing import Any, Optional

logger = logging.getLogger(__name__)


def compute_prompt_hash(prompt: str, system_prompt: Optional[str] = None, params: Any = None) -> str:
    """Вычисляет стабильный SHA-256 хеш промпта для дедупликации (H-08 FIX)."""
    import json

    _params_str = json.dumps(params, default=str) if params else ""
    _hash_str = f"{prompt}|{system_prompt or ''}|{_params_str}"
    return hashlib.sha256(_hash_str.encode("utf-8")).hexdigest()
