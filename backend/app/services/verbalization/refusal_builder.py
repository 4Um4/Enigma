# path: backend/app/services/verbalization/refusal_builder.py
# Назначение: ADR-O-454A.2 (шаг Д) — резервный конструктор отказа из целых
#   клауз. Второй исполнитель того же SpeechActSpec: LLM и fallback
#   различаются способом выражения, но не смыслом отказа. Работает без LLM
#   (инвариант 4): сборка — чистая функция от каркаса, профиля NPC и
#   воспроизводимого ключа (md5, прецедент К0-б / ADR-O-399); второго
#   механизма случайности нет.
#   Персональные клаузы — авторский материал V1 (config/npc/
#   voice_clauses.json); в дальнейшем голос — производная от профиля
#   личности (Personality Evolution; границы — Этап 0 аудита), структура
#   данных и сигнатура рассчитаны на подмену источника профиля.
#   Ограничение V1: обращения выбираются по address_form (отношению);
#   профессиональные обращения («господин стражник») — вне V1: в
#   fallback-пути собеседник — игрок, его роли система не знает.
# Зависимости: hashlib, json, logging, pathlib, typing; speech_act (тип
#   каркаса); app.core.config.BASE_DIR (путь к данным).
# Основные сущности: load_clauses, build_refusal, enumerate_refusals.

from __future__ import annotations

import hashlib
import json
import logging
from pathlib import Path
from typing import Any, Dict, List, Optional

from app.core.config import BASE_DIR
from app.services.verbalization.speech_act import SpeechActSpec

logger = logging.getLogger(__name__)

_DATA_PATH = BASE_DIR / "config" / "npc" / "voice_clauses.json"

# Слоты сборки: [обращение?] + [ядро отказа] + [основание?] + [закрепление?].
# Ядро выбирается по emotion, основание — по basis: та же семантика, что в
# директиве Г.2 (один SpeechActSpec — два исполнения).
_SLOT_ADDRESS = "address"
_SLOT_CORE = "core"
_SLOT_REASON = "reason"
_SLOT_CLOSE = "close"
# Отсутствие сигнала эмоции — сдержанный отказ (не нейтральная болтовня).
_DEFAULT_EMOTION = "холод"

# Алиасы пола: NPCState.gender ("male"/"female"/"other") и конфиги
# ("мужской"/"женский"). Неизвестный пол — мужская форма пары (в русском
# она традиционно нейтральна); нейтральные клаузы от пола не зависят.
_GENDER_ALIASES = {
    "male": "m",
    "мужской": "m",
    "m": "m",
    "female": "f",
    "женский": "f",
    "f": "f",
}
_GENDER_DEFAULT = "m"

_cache: Optional[Dict[str, Any]] = None


def load_clauses(path: Optional[Path] = None) -> Dict[str, Any]:
    """Данные клауз. Контракт: словарь с непустым "_archetype"; кэш — только
    для файла по умолчанию (подменённый путь читается каждый раз)."""
    global _cache
    if path is None and _cache is not None:
        return _cache
    p = Path(path) if path is not None else _DATA_PATH
    with open(p, "r", encoding="utf-8") as f:
        data = json.load(f)
    if not isinstance(data, dict) or not isinstance(data.get("_archetype"), dict):
        raise ValueError(f"refusal_builder: в данных нет _archetype: {p}")
    if path is None:
        _cache = data
    return data


def clear_cache() -> None:
    """Сброс кэша (тесты правят файл данных между проверками)."""
    global _cache
    _cache = None


def _clause_text(clause: object, gender: str) -> str:
    """Клауза — строка (нейтральная) или пара {"m": ..., "f": ...}."""
    if isinstance(clause, dict):
        return str(clause.get(gender) or clause.get(_GENDER_DEFAULT) or "").strip()
    return str(clause or "").strip()


def _pick(pool: object, gender: str, key: str, slot: str) -> str:
    """Детерминированный выбор из пула: md5(key|slot) — слоты независимы,
    один вход даёт один результат (ТЗ §2.1: детерминированы правила)."""
    if not isinstance(pool, list) or not pool:
        return ""
    variants: List[str] = []
    for c in pool:
        t = _clause_text(c, gender)
        if t and t not in variants:
            variants.append(t)
    if not variants:
        return ""
    digest = hashlib.md5(f"{key}|{slot}".encode("utf-8")).hexdigest()
    return variants[int(digest, 16) % len(variants)]


def _variants(pool: object, gender: str) -> List[str]:
    """Все непустые варианты пула (для перебора-теста), порядок данных."""
    if not isinstance(pool, list):
        return []
    out: List[str] = []
    for c in pool:
        t = _clause_text(c, gender)
        if t and t not in out:
            out.append(t)
    return out


def _pool_for(profile: Optional[Dict[str, Any]], archetype: Dict[str, Any], slot: str, key: str) -> object:
    """Пул слота: персона -> архетип (profile=None = generic-voice, легально);
    у core отсутствующий ключ эмоции сперва падает в её же «холод», затем в архетипный ключ."""
    for src in (profile, archetype):
        node = src.get(slot) if isinstance(src, dict) else None
        if node is None:
            continue
        if isinstance(node, dict):
            variants = node.get(key)
            if variants is None and slot == _SLOT_CORE:
                variants = node.get(_DEFAULT_EMOTION)
            if variants is not None:
                return variants
        elif isinstance(node, list):
            return node
    return []


def _assemble(addr: str, core: str, reason: str, close: str) -> str:
    """Склейка целых клауз: обращение отделяется запятой, остальные —
    точкой-пробелом; повторы и пустые части отбрасываются."""
    parts: List[str] = []
    if addr and core:
        parts.append(f"{addr}, {core}")
    else:
        if addr:
            parts.append(addr)
        if core:
            parts.append(core)
    if reason and reason not in parts:
        parts.append(reason)
    if close and close not in parts:
        parts.append(close)
    return " ".join(parts).strip()


def build_refusal(
    spec: SpeechActSpec,
    npc_id: str,
    gender: str,
    key: str,
    *,
    data: Optional[Dict[str, Any]] = None,
) -> str:
    """Резервная реплика отказа из целых клауз (без LLM).

    Контракт: spec — тот же каркас, что ушёл в директиву (оси задают
    смысл); npc_id — ключ персонального профиля; gender — пол ГОВОРЯЩЕГО
    (для пар m/f); key — воспроизводимый ключ события (кампания:NPC:
    цель:тема:тик). Чистая функция: входы не мутируются, результат не
    хранится. Пустая сборка невозможна — неполные данные дают ValueError
    (громче, чем молчание).
    """
    data = data if data is not None else load_clauses()
    archetype: Dict[str, Any] = data.get("_archetype") or {}
    raw_profile = data.get(str(npc_id or ""))
    profile: Optional[Dict[str, Any]] = raw_profile if isinstance(raw_profile, dict) else None
    if profile is None:
        # Метрика generic-voice: долю считаем по логам на шаге Е.
        logger.info("[REFUSAL][generic-voice] npc=%s (нет персонального профиля)", npc_id)
    g = _GENDER_ALIASES.get(str(gender or "").strip().lower(), _GENDER_DEFAULT)

    addr_key = str(getattr(spec, "address_form", None) or "")
    emotion = str(getattr(spec, "emotion", None) or _DEFAULT_EMOTION)
    basis = str(getattr(spec, "basis", None) or "")

    addr = _pick(_pool_for(profile, archetype, _SLOT_ADDRESS, addr_key), g, key, _SLOT_ADDRESS) if addr_key else ""
    core = _pick(_pool_for(profile, archetype, _SLOT_CORE, emotion), g, key, _SLOT_CORE)
    reason = _pick(_pool_for(profile, archetype, _SLOT_REASON, basis), g, key, _SLOT_REASON) if basis else ""
    close = _pick(_pool_for(profile, archetype, _SLOT_CLOSE, ""), g, key, _SLOT_CLOSE)

    text = _assemble(addr, core, reason, close)
    if not text:
        raise ValueError(f"refusal_builder: пустая сборка для npc={npc_id!r} (данные неполны?)")
    return text


def enumerate_refusals(
    npc_id: str,
    gender: str,
    *,
    data: Optional[Dict[str, Any]] = None,
) -> List[str]:
    """Все допустимые сборки NPC (декартово произведение вариантов слотов)
    — для перебор-теста: грамматика/регистр/знаки/род на каждой сборке."""
    data = data if data is not None else load_clauses()
    archetype: Dict[str, Any] = data.get("_archetype") or {}
    raw_profile = data.get(str(npc_id or ""))
    profile: Optional[Dict[str, Any]] = raw_profile if isinstance(raw_profile, dict) else None
    g = _GENDER_ALIASES.get(str(gender or "").strip().lower(), _GENDER_DEFAULT)

    def _all(slot: str, with_empty: bool) -> list:
        # Персона и архетип сливаются: конструктор в любом раскладе может
        # взять из обоих (персона без ключа -> архетип), перебор обязан это
        # покрыть.
        seen: List[str] = []
        for src in (profile, archetype):
            node = src.get(slot) if isinstance(src, dict) else None
            for v in _variants(node if not isinstance(node, dict) else None, g):
                if v not in seen:
                    seen.append(v)
            if isinstance(node, dict):
                for variants in node.values():
                    for v in _variants(variants, g):
                        if v not in seen:
                            seen.append(v)
        return ([""] + seen) if with_empty else seen

    # address/reason зависят от ключей spec — в переборе берём все их
    # варианты плюс «слот пропущен»; core всегда присутствует.
    addrs = _all(_SLOT_ADDRESS, True)
    cores = _all(_SLOT_CORE, False)
    reasons = _all(_SLOT_REASON, True)
    closes = _all(_SLOT_CLOSE, True)

    out: List[str] = []
    for a in addrs:
        for c in cores:
            for r in reasons:
                for cl in closes:
                    text = _assemble(a, c, r, cl)
                    if text and text not in out:
                        out.append(text)
    return out
