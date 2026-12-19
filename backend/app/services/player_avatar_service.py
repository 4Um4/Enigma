from __future__ import annotations

# backend/app/services/player_avatar_service.py
"""
PlayerAvatarService — живой аватар персонажа игрока.

Назначение: Единый сервис живого аватара игрока — объединяет CharacterSheet (статика) + CharacterProfile (психология) + NPCState (живое состояние)
Зависимости: app.models.schemas, app.models.character, app.models.npc_state, app.models.physical
Основные сущности: PlayerAvatarService

Архитектура:
- Avatar = NPCState (живое состояние) + CharacterSheet (статика) + CharacterProfile (психология)
- NPCState переиспользуется как есть — те же эмоции, стресс, раны, условия
- Отличие от NPC: intent не рассчитывается DecisionHub, а определяется действием игрока
- Хранение: player_avatar.json в папке кампании (единый файл, три слоя)

Будущие расширения (возраст, пол, магия, навыки, профессия) — в CharacterSheet.
Никакой надстройки над базой — один JSON, три слоя.
"""


import json
import logging
from pathlib import Path
from typing import Dict, List, Optional, cast

from app.domain.identity_uuids import IdentityUUIDs
from app.models.behavior_mask import BehaviorMaskState
from app.models.character import CharacterProfile
from app.models.npc_state import (
    BODY_STATE_HEALTHY,
    NPCState,
    TemporaryDrive,
    WillState,
    _emotion_from_str,
    _pk_from_dict,
)
from app.models.physical import Condition, Wound
from app.models.schemas import CharacterSheet

logger = logging.getLogger(__name__)


def _will_state_from_str(s: str) -> WillState:
    """V8-WL-7 FIX: Безопасное создание WillState из строки (защита от ValueError)."""
    try:
        return WillState(s)
    except (ValueError, KeyError) as e:
        logger.debug(f"Invalid WillState, returning FREE: {e}")
        return WillState.FREE


def _temporary_drives_from_raw(raw: object) -> List[TemporaryDrive]:
    """ФАЗА 4-ROLE.2: восстановление temporary_drives из персистенции.

    Канон — list[dict]. Legacy-сейвы хранили {} (следствие бага сериализации
    dict(list) на write-path) — читаются как пустой список. Битые записи
    пропускаются (fail-soft): потеря одной цели не роняет загрузку аватара.
    """
    if isinstance(raw, dict):
        raw = list(raw.values())
    if not isinstance(raw, list):
        return []
    drives: List[TemporaryDrive] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        try:
            drives.append(TemporaryDrive(**item))
        except TypeError:
            logger.warning(f"[AVATAR] пропуск temporary_drive: {item}")
    return drives


class PlayerAvatarService:
    """
    Загрузка, сохранение и управление живым состоянием аватара игрока.

    Три слоя данных:
    - sheet: CharacterSheet — статика (HP, AC, stats, inventory, levels...)
    - profile: CharacterProfile — психология (ценности, integrity, npc_trust)
    - state: NPCState — живое состояние (stress, emotion, wounds, conditions)
    """

    def __init__(self, root: str = "saves") -> None:
        self.root = Path(root)
        # ADR-JOURNAL: Буфер последних 100 реплик (RAM SSOT)
        # B1.3-FIX: Привязка журнала к campaign_id (раньше был общий список).
        self._dialog_journals: Dict[str, List[Dict[str, str]]] = {}
        # ADR-O-409: NAME-ось — per-campaign знание ИМЁН игроком.
        # Формат: npc_id → {"status": "unknown|tentative|confirmed",
        #                   "name": str, "source": "heard|intro|player_link"}
        # FACE-ось (recognition) живёт отдельно в scene_state — не смешиваем.
        self._name_knowledge: Dict[str, Dict[str, dict]] = {}
        # Step 3.1-Identity Fix: RAM-кэш устойчивых UUID сознаний и тела.
        # Предотвращает повторную генерацию в течение сессии.
        self._identity_uuids_cache: Dict[str, "IdentityUUIDs"] = {}

    def clear_journal(self, campaign_id: str) -> None:
        """B1.3-FIX: Очистка RAM-кэша журнала при new_game (устранение утечки старых данных)."""
        if campaign_id in self._dialog_journals:
            del self._dialog_journals[campaign_id]

    def reset_campaign(self, campaign_id: str) -> bool:
        """Полный сброс сессии аватара кампании (DEGOD Phase3B.0-Seam5).

        УСТРАНЁН DOUBLE TRUTH пути: ранее new_game удалял player_avatar.json
        по пути GameLoop._saves_dir, а владелец писал/читал через self.root
        (_avatar_path) — настоящий файл аватара переживал new_game.
        Возвращает True, если файл аватара существовал и был удалён."""
        path = self._avatar_path(campaign_id)
        existed = path.exists()
        if existed:
            path.unlink()
        self.clear_journal(campaign_id)
        # ADR-O-409: NAME-ось — часть прохождения (reset = новая история,
        # прецедент board_state.json, вердикт Мастера 1/S293)
        self._name_knowledge.pop(campaign_id, None)
        return existed

    def _avatar_path(self, campaign_id: str) -> Path:
        return self.root / campaign_id / "player_avatar.json"

    def _ensure_campaign_dir(self, campaign_id: str) -> Path:
        campaign_dir = self.root / campaign_id
        campaign_dir.mkdir(parents=True, exist_ok=True)
        return campaign_dir

    # ── Загрузка ──────────────────────────────────────────────────────

    def load_avatar(self, campaign_id: str, player_name: str) -> Optional[dict]:
        """
        Загружает полный аватар из player_avatar.json.
        Returns dict с ключами 'sheet', 'profile', 'state' или None.
        """
        path = self._avatar_path(campaign_id)
        if not path.exists():
            return None
        try:
            data = json.loads(path.read_text(encoding="utf-8-sig"))
            # Проверка совпадения имени.
            # 2.21 (D7): journal-only файл (_persist_journal пишет
            # dialog_journal + name_knowledge ДО первого save_state) не имеет
            # ключа "state" — прежняя проверка трактовала отсутствие как
            # npc_id=None и отбраковывала аватар («None != Tester»), каждый
            # ход роняя живое состояние на дефолты памяти. Mismatch — только
            # когда state ЕСТЬ, имя в нём непусто и чужое.
            _state = data.get("state")
            if isinstance(_state, dict):
                _stored_name = _state.get("npc_id")
                if _stored_name and _stored_name != player_name:
                    logger.warning(f"[AVATAR] имя не совпадает: {_stored_name} != {player_name}")
                    return None
            # B1.3-FIX + J-FIX: загрузка журнала — MERGE, не перезапись.
            # RAM может быть новее диска (append персистит, но между append
            # и save_state диск отстаёт). Приоритет — более полный список.
            if "dialog_journal" in data:
                _disk = data["dialog_journal"]
                _ram = self._dialog_journals.get(campaign_id, [])
                self._dialog_journals[campaign_id] = _ram if len(_ram) >= len(_disk) else _disk
            # ADR-O-409: NAME-оси merge не нужен (dict, не список):
            # RAM-версия всегда новее (note_* персистит сразу)
            if self._KEY_NAME_KNOWLEDGE in data and isinstance(data[self._KEY_NAME_KNOWLEDGE], dict):
                self._name_knowledge[campaign_id] = dict(data[self._KEY_NAME_KNOWLEDGE])
            return cast(dict, data)
        except Exception as e:
            # P0-D (S208): violation обязан быть различим от игровой ошибки
            # до деградации в None (диагностический след для CDS).
            from app.errors import ArchitecturalViolationError

            if isinstance(e, ArchitecturalViolationError):
                logger.critical(f"[ARCH_VIOLATION][AVATAR_LOAD] {e}", exc_info=True)
            else:
                logger.error(f"[AVATAR] ошибка загрузки: {e}")
            return None

    def load_state(self, campaign_id: str, player_name: str) -> NPCState:
        avatar = self.load_avatar(campaign_id, player_name)
        if avatar and avatar.get("state"):
            # P0 ownership (S208): дефолты аватара — ДО конструирования NPCState.
            # Пост-конструкционная запись _state.body_state = ... —
            # ArchitecturalViolationError (NPCState.__setattr__; avatar_service
            # не в _ALLOWED_WRITERS). Инициализация = data-level контракт,
            # мутация не нужна. Семантика SHI-FIX TRADE сохранена (setdefault).
            _state_data = dict(avatar.get("state") or {})
            _bs = dict(_state_data.get("body_state") or {})
            _bs.setdefault("money", 48)
            _state_data["body_state"] = _bs
            return self._state_from_dict(_state_data)

        # P0 ownership (S208): body_state — единственное реальное поле из
        # дефолтов; задаётся construction-time (self-write легален в guard).
        #
        # Археологический вердикт (S208): SHI-FIX присвоения psyche/drives —
        # МЁРТВЫЙ КОД, удалён окончательно. Доказано: (1) save-путь их не
        # пишет; (2) _state_from_dict их не восстанавливает; (3) единственный
        # потребитель (game_loop, инъекция аватара) читает через getattr-
        # дефолты, ЗНАЧЕНИЯ КОТОРЫХ ИДЕНТИЧНЫ SHI-FIX (willpower=50.0 и т.д.).
        # С Stage 0 Task 0.4 default-ветка падала на этих присвоениях —
        # система всегда жила на fallback'ах потребителя.
        # Аватарная психика как домен — DEBT-R10 (vertical slice).
        _default = NPCState(
            npc_id=player_name,
            # AG1-D5 FIX (Stage B): NPC-паритет тела — аватар чистого мира
            # получает здоровое тело как NPC (game_loop:921, life_engine:749,
            # npc_loader:336), а не эконом-словарь. money — начальный капитал
            # поверх здоровья. Construction-time self-write легален (guard:
            # app.models.npc_state.__init__ — S208-прецедент этого же метода).
            # ДО: {'money': 48} → effective_hp=0.0 (fallback npc_state:796,
            # семантика DISABLED) + life_status ABSENT → Death Guard 'ALIVE'.
            body_state={**BODY_STATE_HEALTHY, "money": 48},
        )

        # S-93 AVATAR_RESISTANCE: аватар должен сопротивляться действиям, противоречащим его природе
        # (например, "оскорбить бога" для паладина). WillpowerGate вернёт RESIST и сгенерирует stress.
        # Пока заглушка, возвращающая корректный стейт. Полная логика будет в DecisionHub.
        return _default

    def load_sheet(self, campaign_id: str, player_name: str) -> CharacterSheet:
        """Загружает CharacterSheet аватара."""
        avatar = self.load_avatar(campaign_id, player_name)
        if avatar and avatar.get("sheet"):
            try:
                return CharacterSheet.model_validate(avatar["sheet"])
            except Exception as e:
                logger.debug(f"[AVATAR] Ошибка валидации листа персонажа: {e}")
        return CharacterSheet(name=player_name)

    def load_profile(self, campaign_id: str, player_name: str) -> CharacterProfile:
        """Загружает CharacterProfile аватара."""
        avatar = self.load_avatar(campaign_id, player_name)
        if avatar and avatar.get("profile"):
            try:
                return CharacterProfile.from_dict(avatar["profile"])
            except Exception as e:
                logger.debug(f"[AVATAR] Ошибка валидации листа персонажа: {e}")
        return CharacterProfile(character_id=player_name)

    # ── Сохранение ────────────────────────────────────────────────────

    def save_avatar(
        self,
        campaign_id: str,
        sheet: CharacterSheet,
        profile: CharacterProfile,
        state: NPCState,
    ) -> None:
        """Сохраняет полный аватар атомарно."""
        self._ensure_campaign_dir(campaign_id)
        path = self._avatar_path(campaign_id)
        data = {
            "sheet": sheet.model_dump(),
            "profile": profile.to_dict(),
            "state": self._state_to_dict(state),
            # B1.3-FIX: Персистентность журнала (если кэш инициализирован)
            "dialog_journal": self._dialog_journals.get(campaign_id, []),
        }
        # Step 3.1-Identity Fix: persist identity UUIDs if initialized.
        # Backward compat: old saves without this key are unaffected.
        if campaign_id in self._identity_uuids_cache:
            data["identity_uuids"] = self._identity_uuids_cache[campaign_id].to_dict()
        path.write_text(
            json.dumps(data, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        logger.debug(f"[AVATAR] сохранён: {state.npc_id} stress={state.stress:.1f}")

    # ── Step 3.1-Identity Fix: устойчивые UUID сознаний и тела ──
    # Три UUID (UUID-P, UUID-A, UUID-B) генерируются один раз при первом
    # запуске, персистятся в player_avatar.json, восстанавливаются без
    # регенерации. RAM-кэш по campaign_id предотвращает повторную генерацию
    # в течение сессии.
    _KEY_IDENTITY_UUIDS = "identity_uuids"

    def ensure_identity_uuids(self, campaign_id: str, player_name: str) -> "IdentityUUIDs":
        """Возвращает устойчивые UUID-P, UUID-A, UUID-B для кампании.

        1. RAM-кэш (если уже загружены в этой сессии)
        2. player_avatar.json (если уже сохранены)
        3. generate_new() + persist (первый запуск)

        Не генерирует новые UUID при каждой загрузке — только при первом
        запуске (когда ключ отсутствует в player_avatar.json).
        """
        # 1. RAM cache
        if campaign_id in self._identity_uuids_cache:
            return self._identity_uuids_cache[campaign_id]

        # 2. Load from player_avatar.json (direct read, bypasses load_avatar
        # state validation — UUIDs могут существовать до того, как state
        # инициализирован или player_name совпадает с state.npc_id).
        import json as _json

        from app.domain.identity_uuids import IdentityUUIDs

        path = self._avatar_path(campaign_id)
        if path.exists():
            try:
                raw_data = _json.loads(path.read_text(encoding="utf-8-sig"))
                existing = IdentityUUIDs.from_dict(raw_data.get(self._KEY_IDENTITY_UUIDS))
                if existing is not None:
                    self._identity_uuids_cache[campaign_id] = existing
                    return existing
            except Exception as e:
                logger.warning(f"[IDENTITY_UUIDS] Failed to load {path}: {e}. Falling through to generate_new.")

        # 3. Generate new + persist
        new_uuids = IdentityUUIDs.generate_new()
        self._identity_uuids_cache[campaign_id] = new_uuids
        self._persist_identity_uuids(campaign_id, player_name, new_uuids)
        logger.info(
            f"[IDENTITY_UUIDS] Generated for campaign={campaign_id}: "
            f"player={new_uuids.player_consciousness[:8]}... "
            f"avatar={new_uuids.avatar_consciousness[:8]}... "
            f"body={new_uuids.body[:8]}..."
        )
        return new_uuids

    def _persist_identity_uuids(
        self,
        campaign_id: str,
        player_name: str,
        uuids: "IdentityUUIDs",
    ) -> None:
        """Merge identity_uuids into existing player_avatar.json (atomic)."""

        self._ensure_campaign_dir(campaign_id)
        path = self._avatar_path(campaign_id)
        try:
            data = json.loads(path.read_text(encoding="utf-8-sig"))
        except Exception:
            data = {}
        data[self._KEY_IDENTITY_UUIDS] = uuids.to_dict()
        path.write_text(
            json.dumps(data, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    def save_state(self, campaign_id: str, state: NPCState) -> None:
        """Сохраняет только живое состояние (частое обновление между тиками)."""
        self._ensure_campaign_dir(campaign_id)
        path = self._avatar_path(campaign_id)
        try:
            data = json.loads(path.read_text(encoding="utf-8-sig"))
        except Exception:
            data = {}
        data["state"] = self._state_to_dict(state)
        # B1.3-FIX: Персистентность журнала при save_state.
        # Сохраняем только если кэш инициализирован, иначе оставляем то, что есть в файле.
        if campaign_id in self._dialog_journals:
            data["dialog_journal"] = self._dialog_journals[campaign_id]
        path.write_text(
            json.dumps(data, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    # ── Миграция: characters.json → player_avatar.json ───────────────

    def migrate_from_characters_json(self, campaign_id: str, sheet: CharacterSheet) -> None:
        """
        Первичная миграция: создаёт player_avatar.json из CharacterSheet.
        Вызывается один раз при первом выборе персонажа.
        """
        if self.load_avatar(campaign_id, sheet.name) is not None:
            return  # Уже мигрирован
        profile = CharacterProfile(character_id=sheet.name)
        # ADR-HP-UNIFICATION: HP аватара живёт в body_state["current_hp"].
        # CharacterSheet.hp/max_hp (schemas:101-102) — источник чисел при первичной
        # миграции; NPCState(hp=...) не существует (Pylance: no such parameter).
        # Шаблон — BODY_STATE_HEALTHY (npc_state:78), как в default-ветке load_state.
        state = NPCState(
            npc_id=sheet.name,
            body_state={
                **BODY_STATE_HEALTHY,
                "current_hp": float(sheet.hp),
                "max_hp": float(sheet.max_hp),
                "money": 48,
            },
        )
        self.save_avatar(campaign_id, sheet, profile, state)
        logger.info(f"[AVATAR] мигрирован из characters.json: {sheet.name}")

    # ── Сериализация NPCState ─────────────────────────────────────────
    # Только поля, нужные для персистентности.
    # Эфемерные поля НЕ сохраняются: intent*, relationship_cache,
    # narrative_cache, causal_ledger, pressure_accumulator.

    def _state_to_dict(self, state: NPCState) -> dict:
        """NPCState → JSON-совместимый dict."""
        # Conditions: dict[str, Condition] → dict[str, dict]
        conditions = {}
        for k, v in state.conditions.items():
            conditions[k] = {
                "type": v.type,
                "severity": v.severity,
                "duration_ticks": v.duration_ticks,
                "decay_per_tick": v.decay_per_tick,
                # WOUNDS-TZ FIX: канон поля Condition — tick_applied. Раньше писался
                # bound method v.tick → json.dumps падал (TypeError) на любом condition.
                "tick": v.tick_applied,
            }

        # Wounds: list[Wound] → list[dict]
        # WOUNDS-TZ FIX: канон модели Wound — cause / tick_received / persistent /
        # heal_ticks. Раньше писались несуществующие damage_type/tick/healing_ticks:
        # AttributeError на write-path и молчаливая потеря ран на read-path.
        wounds = []
        for w in state.wounds:
            wounds.append(
                {
                    "body_part": w.body_part,
                    "severity": w.severity.value if hasattr(w.severity, "value") else str(w.severity),
                    "cause": w.cause,
                    "tick_received": w.tick_received,
                    "persistent": w.persistent,
                    "heal_ticks": w.heal_ticks,
                }
            )

        # BehaviorMaskState
        mask = state.behavior_mask
        mask_dict = {
            "mask": mask.mask.value if hasattr(mask.mask, "value") else str(mask.mask),
            "applied_at_day": mask.applied_at_day,
            "intensity": mask.intensity,
        }

        return {
            "npc_id": state.npc_id,
            # Психика
            "stress": state.stress,
            "resentment": state.resentment,
            "dependency": state.dependency,
            "identity_integrity": state.identity_integrity,
            "pressure_resistance": state.pressure_resistance,
            "will_state": state.will_state.value if hasattr(state.will_state, "value") else str(state.will_state),
            "behavior_mask": mask_dict,
            "trauma_markers": list(state.trauma_markers),
            "current_role": state.current_role,
            # Физика
            "hp": state.effective_hp,
            "max_hp": state.effective_max_hp,
            "conditions": conditions,
            "wounds": wounds,
            "posture": state.posture,
            # ADR-128: body_state — SSOT физиологии (injuries, blood_loss, pain, shock_impulse).
            # Без этого injuries теряются при save_state() — AvatarService сериализует
            # wounds/conditions (legacy), но не body_state (runtime truth).
            "body_state": state.body_state if state.body_state else {},
            # Эмоции
            "emotion": state.emotion.value if hasattr(state.emotion, "value") else str(state.emotion),
            "emotion_delta": state.emotion_delta,
            "state_modifiers": state.state_modifiers,
            # ADR-128: Runtime-поля, теряющиеся без сериализации.
            # Без affective_load/emotion/perceptual_kernel аватар
            # сбрасывается в NEUTRAL при каждой загрузке.
            "affective_load": state.affective_load,
            # V8-WL-9 FIX: Персистируем FSM state (break-progress + drives)
            "recent_failures": int(state.recent_failures),
            "life_project": state.life_project,
            "life_project_state": state.life_project_state,
            "social_input_ema": state.social_input_ema,
            # WOUNDS-TZ FIX: temporary_drives — list[TemporaryDrive], не пары
            # ключ-значение: dict(list) падал (TypeError) при непустом списке.
            "temporary_drives": [
                {
                    "drive_type": d.drive_type,
                    "urgency": d.urgency,
                    "reason": d.reason,
                    "source_npc_id": d.source_npc_id,
                    "tick_born": d.tick_born,
                    "tick_age": d.tick_age,
                }
                for d in state.temporary_drives
            ],
            "drives_runtime": dict(state.drives_runtime),
            "strain_memory": dict(state.strain_memory),
            "perceptual_kernel": {k: v for k, v in state.perceptual_kernel.__dict__.items()}
            if state.perceptual_kernel
            else {},
        }

    def _state_from_dict(self, data: dict) -> NPCState:
        """dict → NPCState."""
        # Conditions
        conditions = {}
        for k, v in data.get("conditions", {}).items():
            conditions[k] = Condition(
                type=v["type"],
                severity=v.get("severity", 0.0),
                duration_ticks=v.get("duration_ticks", 1),
                decay_per_tick=v.get("decay_per_tick", 0.1),
                # WOUNDS-TZ FIX: канон — tick_applied; "tick" — legacy-ключ старых сейвов.
                tick_applied=v.get("tick_applied", v.get("tick", 0)) or 0,
            )

        # Wounds
        # WOUNDS-TZ FIX: канон Wound (cause / tick_received / persistent / heal_ticks);
        # legacy-ключи (damage_type / tick / healing_ticks) читаются как fallback.
        # Wound.from_dict сам приводит severity к WoundSeverity.
        wounds = []
        for w in data.get("wounds", []):
            try:
                wounds.append(
                    Wound.from_dict(
                        {
                            **w,
                            "cause": w.get("cause") or w.get("damage_type", ""),
                            "tick_received": w.get("tick_received", w.get("tick", 0)),
                            "heal_ticks": w.get("heal_ticks", w.get("healing_ticks", 0)),
                        }
                    )
                )
            except Exception:
                logger.warning(f"[AVATAR] пропуск wound: {w}")

        # BehaviorMaskState
        mask_data = data.get("behavior_mask", {})
        try:
            mask = BehaviorMaskState(
                mask=mask_data.get("mask", "NONE"),
                intensity=mask_data.get("intensity", 0.0),
            )
        except Exception:
            mask = BehaviorMaskState()

        return NPCState(
            npc_id=data.get("npc_id", "unknown"),
            stress=float(data.get("stress", 0.0)),
            resentment=float(data.get("resentment", 0.0)),
            dependency=float(data.get("dependency", 0.0)),
            identity_integrity=float(data.get("identity_integrity", 1.0)),
            pressure_resistance=float(data.get("pressure_resistance", 0.0)),
            will_state=_will_state_from_str(data.get("will_state", "free")),
            behavior_mask=mask,
            trauma_markers=set(data.get("trauma_markers") or []),
            current_role=data.get("current_role", ""),
            conditions=conditions,
            wounds=wounds,
            posture=data.get("posture", "standing"),
            # ADR-HP-UNIFICATION: hp/max_hp убраны из конструктора NPCState.
            # Значения берутся из body_state (если есть) или из legacy hp/max_hp.
            # ADR-128: body_state — SSOT физиологии. Без этого injuries,
            # blood_loss, pain, shock_impulse теряются при каждой загрузке.
            body_state={
                **{"current_hp": float(data.get("hp", 0)), "max_hp": float(data.get("max_hp", 0))},
                **dict(data.get("body_state") or {}),
            },
            # ADR-128: affective_load — интеграл давления. Без этого
            # эмоциональный pipeline сбрасывается в 0.0 при каждой загрузке.
            affective_load=float(data.get("affective_load", 0.0)),
            emotion=_emotion_from_str(data.get("emotion", "neutral")),
            emotion_delta=float(data.get("emotion_delta", 0.0)),
            state_modifiers=data.get("state_modifiers", {}),
            # ADR-128: perceptual_kernel — субъективная модель восприятия.
            # Без этого threat_gradient/initiative_suppression = 0.0 при каждой загрузке.
            perceptual_kernel=_pk_from_dict(data.get("perceptual_kernel", {})),
            # WOUNDS-TZ FIX: temporary_drives (ФАЗА 4-ROLE.2) — канон list[dict];
            # legacy {} читается как пустой список (fail-soft к битым записям).
            temporary_drives=_temporary_drives_from_raw(data.get("temporary_drives")),
            # ADR-GENDER: Восстановление пола аватара из персистенции.
            gender=data.get("gender", "male"),
        )
        # B1.3-FIX: Журнал обрабатывается в load_avatar, здесь ему не место.

    # ── ADR-JOURNAL: Управление очередью реплик ───────────────────
    # Event Identity (ADR-O-404): ключи журнала — константы (§12.1)
    _KEY_EVENT_ID = "event_id"
    _KEY_TICK = "tick"
    _KEY_NPC_ID = "npc_id"  # ADR-O-409: скрытый провенанс спикера (не UI)
    _KEY_NAME_KNOWLEDGE = "name_knowledge"  # ADR-O-409: NAME-ось (§12.1)

    def append_journal(
        self,
        campaign_id: str,
        speaker: str,
        text: str,
        channel: str = "narrative",
        event_id: str = "",
        tick: int = 0,
        npc_id: str = "",
    ) -> None:
        """channel: direct (игрок-адресат) | overheard (подслушано) |
        narrative (DM/мир) | self (действия игрока). Эпистемическая метка
        канала в момент записи — проекция известного, не новая истина."""
        """Добавление реплики в журнал. Инвариант J-100 (FIFO).
        Event Identity (ADR-O-404): event_id — сквозная идентичность
        шинного события-источника (NPC_SPOKE); пусто для narrative/self —
        легальный legacy-случай (шинного события не существует, выдумывать
        id запрещено). tick — событийное время записи. Аддитивный контракт:
        старые записи {speaker,text,channel} валидны, потребители читают
        .get() (M7 — рендер по мере появления полей)."""
        if not text:
            return
        # D6-C (FIX-K15): телесное молчание «…» — доставка не состоялась
        # (DISCOVERY IS DELIVERY), линии в журнале игрока нет.
        if text.strip() in ("…", "..."):
            return
        # JOURNAL-HYGIENE (DEF-1 санитизация): stub-деградация dialogue_executor
        # (:153/:215, machine-id BY DESIGN для внутренних consumer'ов, LANG_LEAK
        # S292) не должна просачиваться в журнал игрока. Санитизация на входе —
        # единственная точка ingestion журнала, data-agnostic (без имён НПС).
        import re as _re

        _t = _re.sub(r"^\s*\[[A-Za-z_][A-Za-z0-9_.]*\]\s*", "", text)
        # RM-JOURNAL-ARROW: юникодная стрелка (модель копирует формат
        # адресации из промпта) и ведущий дефис режутся так же, как ASCII "->".
        _t2 = _re.sub(r"^[^:\n]{1,64}?\s*(?:->|\u2192)\s*[^\s:]+:\s*", "", _t)
        _t3 = _re.sub(r"^\s*-\s+", "", _t2)
        text = _t3 if _t3.strip() else _t
        if campaign_id not in self._dialog_journals:
            self._dialog_journals[campaign_id] = []
        _entry: dict = {"speaker": speaker, "text": text, "channel": channel}
        if event_id:
            _entry[self._KEY_EVENT_ID] = event_id
        if tick:
            _entry[self._KEY_TICK] = tick
        if npc_id:
            # ADR-O-409: провенанс — машина знает спикера, игрок не
            # обязан (кормит фото-джойн доски; НЕ читается UI-рендером)
            _entry[self._KEY_NPC_ID] = npc_id
        self._dialog_journals[campaign_id].append(_entry)
        # Ограничение 100 последних высказываний
        if len(self._dialog_journals[campaign_id]) > 100:
            self._dialog_journals[campaign_id] = self._dialog_journals[campaign_id][-100:]
        self._persist_journal(campaign_id)

    def _persist_journal(self, campaign_id: str) -> None:
        """J-FIX: append обязан персистить. Доказано зондами: RAM — истина
        журнала, но load_state/load_avatar перетирают RAM диском (:109),
        а диск отставал — append не сохранял. Целевой write-path: файл
        читается, обновляется ТОЛЬКО dialog_journal, пишется обратно
        (state/profile/sheet не трогаем — атомарность слоёв)."""
        self._ensure_campaign_dir(campaign_id)
        path = self._avatar_path(campaign_id)
        try:
            data = json.loads(path.read_text(encoding="utf-8-sig"))
        except Exception:
            data = {}
        # ADR-O-409-фикс (пойман тестом name_gate): NAME-заметка может
        # прийти ДО первой реплики журнала — персист не имеет права
        # падать на неинициализированной кампании. Неинициализированный
        # журнал на диск не пишем (нет ключа — нет секции; merge-при
        # загрузке переживёт отсутствие).
        _journal = self._dialog_journals.get(campaign_id)
        if _journal is not None:
            data["dialog_journal"] = _journal
        # ADR-O-409: NAME-ось персистится тем же файлом (владелец один)
        data[self._KEY_NAME_KNOWLEDGE] = self._name_knowledge.get(campaign_id, {})
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

    def get_journal(self, campaign_id: str) -> list:
        """Возвращает буфер журнала для проекции во WorldSnapshotDTO (копия, чтобы предотвратить мутацию)."""
        return list(self._dialog_journals.get(campaign_id, []))

    # ── ADR-O-409: NAME-ось (знание ИМЁН игроком) ─────────────────────

    def get_name_display(self, campaign_id: str, npc_id: str, true_name: str, recognition_confirmed: bool) -> str:
        """ADR-O-409: show_name = recognition_confirmed AND name_confirmed.
        Прогрессия: Незнакомец → «Имя (?)» → Имя. FACE (recognition)
        передаётся параметром — владельцем остаётся M17/scene_state;
        этот метод — только NAME-гейт. true_name — SSOT мира
        (npc_positions["name"]), НЕ знание игрока: неизвестное имя
        игроку не возвращается никогда (инвариант npc_id ≠ знание)."""
        _rec = self._name_knowledge.get(campaign_id, {}).get(npc_id)
        if _rec is None:
            return "Незнакомец"
        if _rec.get("status") == "confirmed":
            # Обе оси: лицо (M17) ∧ имя (канал intro/player_link)
            return true_name if recognition_confirmed else "Незнакомец"
        # tentative (heard): имя известно как СЛОВО, не идентичность
        return f"{_rec.get('name', true_name)} (?)"

    def get_known_name(self, campaign_id: str, npc_id: str) -> str:
        """ADR-O-409: имя из NAME-знания игрока (кэш world-SSOT,
        записанный через note_*). Пусто — знания нет."""
        _rec = self._name_knowledge.get(campaign_id, {}).get(npc_id)
        return str(_rec.get("name") or "") if _rec else ""

    def note_name_heard(self, campaign_id: str, npc_id: str, name: str) -> None:
        """NPC_MENTION: услышанное имя → tentative ТОЛЬКО (STOP-вердикт
        Мастера: identity-link отсутствует физически — метод не принимает
        ни фото, ни лица; «Торнин видел Горана» не связывает имя с телом).
        Апгрейд unknown→tentative; понижение confirmed запрещено."""
        self._note_name(campaign_id, npc_id, name, "tentative", "heard")

    def note_name_intro(self, campaign_id: str, npc_id: str, name: str) -> None:
        """SELF_INTRO: спикер произнёс своё имя → confirmed."""
        self._note_name(campaign_id, npc_id, name, "confirmed", "intro")

    def note_name_linked(self, campaign_id: str, npc_id: str, name: str) -> None:
        """PLAYER_LINK (доска): игрок связал имя с лицом → confirmed,
        source=player_link. Решение игрока, не системы — внешний
        интерфейс мышления (BOARD, S293-формула)."""
        self._note_name(campaign_id, npc_id, name, "confirmed", "player_link")

    def _note_name(self, campaign_id: str, npc_id: str, name: str, status: str, source: str) -> None:
        """Единственный write-path NAME-оси. Решётка статусов
        монотонна: unknown→tentative→confirmed; понижение запрещено
        (услышанное позже intro не «разучивает»). Персистенция
        write-through (владелец файла один — прецедент append)."""
        _rank = {"unknown": 0, "tentative": 1, "confirmed": 2}
        _cmap = self._name_knowledge.setdefault(campaign_id, {})
        _cur = _cmap.get(npc_id)
        if _cur is None:
            _cmap[npc_id] = {"status": status, "name": name, "source": source}
        elif _rank.get(status, 0) > _rank.get(_cur.get("status") or "", 0):
            _cur.update({"status": status, "name": name, "source": source})
        else:
            return  # без апгрейда — без записи
        self._persist_journal(campaign_id)


# Глобальный экземпляр
# (удалено: модульный синглтон-legacy. Ноль потребителей (grep по всему репо,
# включая тесты — они создают собственные инстансы с явным root).
# Вердикт Мастера: ровно один authoritative-инстанс в production lifecycle,
# переданный через DI (game_loop_builder). Мёртвый B = потенциальный
# DOUBLE TRUTH (root="saves" относительный к CWD — фантомные файлы).
