from __future__ import annotations

# backend/app/services/integration/world_snapshot_builder.py
# Назначение: Собирает WorldSnapshotDTO из финального состояния тика.
# Чистый маппер: Dict[str, Any] → DTO. Не лезет в NPCState, DecisionHub, MemoryManager.
# Читает только scene_state dict и мета-данные тика.
# Зависимости: app.domain.snapshot, typing
import logging

logger = logging.getLogger(__name__)

from typing import Any, Dict, List, Optional, Tuple, cast

from app.domain.presentation import EmbodiedStatusDTO, PerceivedNarrativeDTO
from app.domain.snapshot import (
    ActivePerception,
    AvatarStateDTO,
    ManifestationDTO,
    NPCPositionDTO,
    PeripheralCueDTO,
    PlayerPerceptionDTO,
    RecentDialogueDTO,
    VisibleEventDTO,
    WorldSnapshotDTO,
)
from app.models.economy import EconomicProfile
from app.services.economy.need_presentation_mapper import NeedPresentationMapper
from app.services.integration.avatar_status_builder import AvatarStatusBuilder
from app.services.integration.legacy_dialogue_adapter import LegacyDialogueAdapter
from app.services.npc.sleep_states import is_sleeping


class WorldSnapshotBuilder:
    """Маппер: scene_state dict → WorldSnapshotDTO.

    Не имеет побочных эффектов. Не вызывает логику.
    Только агрегирует то, что уже вычислено другими фазами.
    """

    def build(
        self,
        scene_state: Dict,
        tick: int,
        last_event_id: Optional[Any] = None,
        epistemic_store: Optional[Any] = None,  # Phase 8.2: Для проекции убеждений игрока
        avatar_state: Optional["AvatarStateDTO"] = None,  # ADR-035
        all_npcs_raw: Optional[List[Dict]] = None,  # ADR-037: Для вычисления среды
        player_perception: Optional["PlayerPerceptionDTO"] = None,  # ТЗ EMBODIED UI PERCEPTION
        recent_dialogues: Optional[List[Dict]] = None,  # ADR-O-313: Для Speech Bubbles
        perceived_narratives: Optional[
            List[PerceivedNarrativeDTO]
        ] = None,  # S313: готовая проекция S159 — перекрывает naive-конверсию
        player_body_topology: Optional[Dict] = None,  # ТЗ Presentation v2.0: Инвентарь
        visual_dto: Optional[Dict] = None,  # ТЗ Presentation v2.0: Канал визуальной презентации
        audible_dto: Optional[Dict] = None,  # ТЗ Presentation v2.0: Канал аудио презентации
        eco_profile: Optional[EconomicProfile] = None,  # S151: Профиль игрока для EmbodiedStatusDTO
    ) -> WorldSnapshotDTO:
        """Собирает снимок из финального состояния тика.

        Args:
            scene_state: Dict[str, Any] из SceneStateManager.get_scene_state()
            tick: номер текущего тика
            last_event_id: ID последнего обработанного события (опционально)
        """
        if not scene_state:
            return self._empty_snapshot(tick, recent_dialogues)

        npc_positions = self._extract_npc_positions(scene_state, all_npcs_raw=all_npcs_raw)
        bed_occupancy = self._extract_bed_occupancy(scene_state)

        # INV-DEF: Проверка инвариантов WorldSnapshot
        from app.errors import SimulationIntegrityError

        for npc_id, npc_data in npc_positions.items():
            if not (
                getattr(npc_data, "name", None)  # noqa: ENIGMA002
                or getattr(npc_data, "display_name", None)  # noqa: ENIGMA002
            ):
                raise SimulationIntegrityError(
                    invariant_id="INV-NPC-NAME",
                    message=f"NPC {npc_id} не имеет поля name. Fuzzy matching ослепнет.",
                    suspect_files=[
                        "backend/app/services/scene_state_manager.py",
                        "backend/app/services/npc/npc_loader.py",
                    ],
                    file=__file__,
                    line=44,
                )
        visible_events = self._extract_visible_events(scene_state)
        player_pos = self._extract_player_position(scene_state)
        self.avatar_state = avatar_state  # Проброс проекции в DTO
        location_id = scene_state.get("location_id", "")
        environment = scene_state.get("environment", {})
        version = tick

        # ADR-037: Вычисление средового давления на основе психики NPC в сцене
        ambient_phenomenology = self._compute_ambient_phenomenology(all_npcs_raw)

        # Phase 8.2: Эпистемическая проекция убеждений игрока (UI DOCTRINE §IV, §XII)
        _player_beliefs = []
        if epistemic_store:
            _player_beliefs = [r for r in epistemic_store.to_dict() if r.get("agent_id") == "player"]
        # G3-B завершение (мини-ревизия ADR-O-360): witness-канал —
        # убеждения NPC об игроке (agent_id != player). Эпистемически
        # честно: NPC выразит это поведением; канал — отладка+UI Material
        # для Board/реакций. НЕ телепатия: убеждение СУЩЕСТВУЕТ у NPC.
        _npc_beliefs_about_player = []
        if epistemic_store:
            _npc_beliefs_about_player = [r for r in epistemic_store.to_dict() if r.get("agent_id") != "player"]

        # Sprint UI-EPISTEMIC-01A: Транспорт реплик через PerceivedNarrativeDTO.
        # S313: caller передал готовую проекцию (NarrativeProjector, S159) —
        # используем её; naive-конверсия остаётся для прочих callers.
        if perceived_narratives is not None:
            _perceived_narratives = list(perceived_narratives)
        else:
            _perceived_narratives = []
            for d in recent_dialogues or []:
                _perceived_narratives.append(
                    PerceivedNarrativeDTO(
                        event_id=f"{d.get('speaker_id', 'unk')}_{d.get('game_time', 0.0)}",
                        speaker_id=d.get("speaker_id"),
                        visible_text=d.get("text", ""),
                    )
                )

        # ADR-O-313: recent_dialogues генерируется из новых DTO для обратной совместимости
        _legacy_dialogues = LegacyDialogueAdapter.to_legacy_dto(_perceived_narratives)

        result = WorldSnapshotDTO(
            tick=tick,
            version=version,
            last_event_id=last_event_id,
            # Phase 8.2 (S199) + G3-B: эпистемические каналы.
            # ⚠️ Археологическая находка: player_beliefs не передавался
            # вовсе — вкладка «Мои убеждения» получала пустоту в idle/turn
            # путях (builder-параметр существовал, конструктор молчал).
            player_beliefs=_player_beliefs,
            npc_beliefs_about_player=_npc_beliefs_about_player,  # G3-B
            player_position=player_pos,
            npc_positions=npc_positions,
            bed_occupancy=bed_occupancy,
            avatar_state=self.avatar_state,  # ADR-035: Внедрение феноменологической проекции
            ambient_phenomenology=ambient_phenomenology,  # ADR-037: Средовое давление
            recent_dialogues=_legacy_dialogues,  # ADR-O-313: Проброс кэша реплик (через адаптер)
            perceived_narratives=_perceived_narratives,  # Sprint UI-EPISTEMIC-01A: Новый транспортный мост
            player_perception=self._convert_perception(
                player_perception, tick=tick
            ),  # ТЗ EMBODIED UI: domain → API DTO конвертация
            player_body_topology=player_body_topology,  # ТЗ Presentation v2.0
            visual_dto=visual_dto,  # ТЗ Presentation v2.0
            embodied_status=self._build_embodied_status(eco_profile, player_body_topology),  # S151
            audible_dto=audible_dto,  # ТЗ Presentation v2.0
            visible_events=visible_events,
            available_actions=self._extract_available_actions(scene_state),
            location_id=location_id,
            weather=environment.get("weather_inside", "unknown"),
            time_of_day=environment.get("time_of_day", "day"),
            game_time_seconds=scene_state.get("game_time_seconds", 0),
            active_traversals=self._extract_active_traversals(scene_state),
        )

        # INV-DEF: Проверка инвариантов WorldSnapshot
        # NOTE(mypy): статически active_traversals — Dict (unreachable-детект гасит
        # runtime-гейт INV-TRAV-DICT). Any-прочтение оставляет защиту живой.
        _at: Any = result.active_traversals
        if not isinstance(_at, dict):
            from app.errors import SimulationIntegrityError

            raise SimulationIntegrityError(
                invariant_id="INV-TRAV-DICT",
                message=(
                    f"active_traversals имеет тип {type(_at).__name__}, ожидался dict. "
                    f"Frontend упадёт на isinstance(traversals, list) в game_screen.py."
                ),
                suspect_files=[
                    "backend/app/services/integration/world_snapshot_builder.py:_extract_active_traversals",
                    "backend/app/domain/snapshot.py:WorldSnapshotDTO.active_traversals",
                ],
                file=__file__,
                line=89,
            )

        return result

    # Маппинг cue_key → hover_text (наблюдение, не диагноз — Правило X: телепатия запрещена)
    _CUE_TEXT_MAP = {
        "FROZEN": "Замер на месте",
        "TENSE_POSTURE": "Напряжённая поза",
        "SWAYING": "Покачивается",
        "UNEVEN_STANCE": "Неустойчивая стойка",
        "ABRUPT_STOP": "Резко остановился",
        "FREQUENT_PAUSES": "Часто останавливается",
        "BLOOD_VISIBLE": "Кровь на одежде",
        "PAIN_REACTION": "Держится за рану",
        "LIMPING": "Хромает",
        "ARM_GUARDING": "Бережёт руку",
        "WINCING": "Морщится от боли",
        "HOLDING_SIDE": "Держится за бок",
        "BLEEDING": "Кровоточит",
        "STAGGERED": "Пошатнулся",
        "PALE": "Бледен как полотно",
        "SHORT_OF_BREATH": "Тяжело дышит",
    }

    _ATM_TEXT_MAP = {
        "ATMOSPHERE_THICK_TENSION": "Напряжение висит в воздухе",
        "ATMOSPHERE_UNEASY": "Обстановка тревожная",
    }

    def _convert_perception(self, domain_perception: Any, tick: int = 0) -> Optional[PlayerPerceptionDTO]:
        """Конвертация domain PlayerPerceptionDTO → API PlayerPerceptionDTO.

        Domain DTO (embodied_trace) кладёт cue-дикты в active_perceptions.
        API DTO (snapshot) разделяет на peripheral_cues (PeripheralCueDTO) и
        active_perceptions (ActivePerception с text/intensity).
        Без конвертации asdict() сериализует domain DTO, и фронтенд
        не находит ключ 'peripheral_cues'.
        """
        if domain_perception is None:
            return None

        # Если уже API DTO — пропускаем (isinstance не сработает при одинаковых именах,
        # проверяем по наличию поля peripheral_cues)
        if hasattr(domain_perception, "peripheral_cues"):
            return cast("PlayerPerceptionDTO", domain_perception)

        peripheral_cues = []
        active_perceptions = []

        # Cue-дикты с npc_id → PeripheralCueDTO (Слой 1: периферия)
        for cue in getattr(domain_perception, "active_perceptions", []):  # noqa: ENIGMA002
            if isinstance(cue, dict) and "npc_id" in cue:
                cue_key = cue.get("cue_key", "UNKNOWN")
                peripheral_cues.append(
                    PeripheralCueDTO(
                        npc_id=cue["npc_id"],
                        cue_key=cue_key,  # A3-FIX: renamed from cue_type
                        hover_text=self._CUE_TEXT_MAP.get(cue_key, cue_key) or "",
                    )
                )

        # Атмосфера → ActivePerception (Слой 2: фоновая температура)
        atm_key = getattr(domain_perception, "atmosphere_key", None)  # noqa: ENIGMA002
        atm_intensity = getattr(domain_perception, "atmosphere_intensity", 0.0)
        if atm_key:
            active_perceptions.append(
                ActivePerception(
                    text=self._ATM_TEXT_MAP.get(atm_key, atm_key),
                    intensity=atm_intensity,
                    decay_rate=-0.05,
                    created_tick=tick,
                )
            )

        # ADR-MANIFEST: Конвертируем domain manifestations → API ManifestationDTO
        _api_manifestations = []
        _domain_manifests = getattr(domain_perception, "manifestations", {})  # noqa: ENIGMA002
        if _domain_manifests:
            for _nid, _tags in _domain_manifests.items():
                _api_manifestations.append(ManifestationDTO(npc_id=_nid, tags=list(_tags)))

        return PlayerPerceptionDTO(
            active_perceptions=active_perceptions,
            peripheral_cues=peripheral_cues,
            manifestations=_api_manifestations,
            embodied_traces=getattr(domain_perception, "embodied_traces", []),  # noqa: ENIGMA002
            observed_facts=getattr(domain_perception, "observed_facts", []),  # noqa: ENIGMA002
        )

    def _extract_npc_positions(self, scene_state: Dict, all_npcs_raw: Optional[List[Dict]] = None) -> Dict[str, NPCPositionDTO]:
        """Вытаскивает позиции NPC из scene_state['npc_positions'].
        БАГ I FIX: Фильтрует NPC по текущей локации — NPC в других локациях не отрисовываются.
        A2-FIX: Возвращает Dict[str, NPCPositionDTO] напрямую, не List."""
        result: Dict[str, NPCPositionDTO] = {}
        npc_positions = scene_state.get("npc_positions", {})
        current_location = scene_state.get("location_id", "")
        logger.info(
            f"[TRACE][SNAPSHOT_BUILD] npc_count={len(npc_positions)} keys={list(npc_positions.keys())[:5]} location={current_location}"
        )

        # FEAT-01 (фикс живого прогона): пока NPC в активном traversal —
        # он ФИЗИЧЕСКИ идёт (позиция бэкенда уже target_xy, но рендер
        # интерполирует) — тело НЕ прячем и лейбл сна не имеем права.
        _trav_raw = scene_state.get("active_traversals", [])
        if isinstance(_trav_raw, list):
            _traversing = {t.get("npc_id") for t in _trav_raw if isinstance(t, dict)}
        elif isinstance(_trav_raw, dict):
            _traversing = set(_trav_raw.keys())
        else:
            _traversing = set()

        # FEAT-01 (решение Мастера 2026-12-10): тело прячется на BED-узле
        # «полюбому» — и в going_to_sleep, и в sleeping; возврат тела —
        # уход с BED-узла (снапшот пересчитывается каждый тик).
        _bed_nodes = {obs.get("bed_node") for obs in scene_state.get("spatial_obstacles", []) if obs.get("bed_node")}

        # П3 (ADR ТЗ PROBE-01 §17.15): hp-карта из SSOT body_state
        # (ADR-HP-UNIFICATION). all_npcs_raw — живые NPC с body_state
        # (game_loop: страховка BODY_STATE_HEALTHY). Нет NPC в карте →
        # hp=None: фронт не рисует бейдж, не маскирует неизвестность.
        _hp_map: Dict[str, Dict[str, Any]] = {}
        # ADR-466: телесные данные (пол/рост) из конфига NPC — тот же
        # all_npcs_raw, что и body_state; отсутствуют → дефолты фронта.
        _body_map: Dict[str, Dict[str, Any]] = {}
        for _npc in all_npcs_raw or []:
            if not isinstance(_npc, dict):
                continue
            _nid = str(_npc.get("npc_id") or _npc.get("id") or "")
            if not _nid:
                continue
            _bs = _npc.get("body_state")
            if isinstance(_bs, dict):
                _hp_map[_nid] = _bs
            _gender_raw = str(_npc.get("gender", "") or "").lower()
            _g = "female" if "жен" in _gender_raw else ("male" if "муж" in _gender_raw else "")
            _h = 0.0
            _caps = _npc.get("body_capabilities")
            if isinstance(_caps, dict):
                _h = float(_caps.get("height", 0.0) or 0.0)
            _body_map[_nid] = {"gender": _g, "height_m": _h}

        for npc_id, data in npc_positions.items():
            # ADR-048: player читается через _extract_player_position,
            # в npc_positions он не нужен — иначе фронтенд рисует его как NPC
            if npc_id == "player":
                continue
            if not data.get("visible", True):
                continue
            # БАГ I FIX: NPC в другой локации не отрисовываются в текущей
            # ADR-048: location_id — авторитетный источник. "location" — легаси-мусор от переходов.
            npc_loc = data.get("location_id") or data.get("location", "")
            if npc_loc and current_location and npc_loc != current_location:
                continue

            local = data.get("local_position", {})
            logger.info(f"[TRACE][SNAPSHOT] npc={npc_id} x={local.get('x') or 0.0} y={local.get('y') or 0.0}")
            _real_name, _display_name, _confidence = self._resolve_display_name(npc_id, data, scene_state)

            _node_tail = str(data.get("position", "")).split(":")[-1]
            # только Люсю и видно»): мигрант, уснувший в другой локации, приехал
            # с залипшим body_hidden=True и навсегда пропадал из отрисовки
            # бодрствующим. Тело прячем только при ЧЕСТНОМ сне: физиологический
            # флаг ПОДТВЕРЖДЁН лейблом активности спящего, либо NPC на
            # кроватном узле; в транзите не прячем (как и раньше).
            _sleeping_label = str(data.get("activity", "")).lower() in ("sleeping", "lying", "bed_ridden")
            _body_hidden = (
                (bool(data.get("body_hidden", False)) and _sleeping_label) or (_node_tail in _bed_nodes)
            ) and (npc_id not in _traversing)
            result[npc_id] = NPCPositionDTO(
                npc_id=npc_id,
                # S132.1: Передаем local_position с x, y, z
                local_position={"x": local.get("x", 0.0), "y": local.get("y", 0.0), "z": local.get("z", 0.0)},
                location_id=data.get("location_id", ""),
                facing=data.get("facing", "south"),
                body_heading=data.get("body_heading", 1.5708),
                activity=data.get("activity", "idle"),
                body_hidden=_body_hidden,
                name=_real_name,
                display_name=_display_name,
                recognition_confidence=_confidence,
                initiative_suppression=data.get("initiative_suppression", 0.0),
                velocity=data.get("velocity", (0.0, 0.0)),
                exertion_level=data.get("exertion_level", 0.0),
                in_transition=npc_id in (scene_state.get("boundary_dwell") or {}),
                # П3: проекция тела в снапшот (None = нет данных — не рисуем)
                hp=(
                    int(_hp_map[npc_id]["current_hp"])
                    if npc_id in _hp_map
                    and isinstance(_hp_map[npc_id].get("current_hp"), (int, float))
                    else None
                ),
                max_hp=(
                    int(_hp_map[npc_id]["max_hp"])
                    if npc_id in _hp_map
                    and isinstance(_hp_map[npc_id].get("max_hp"), (int, float))
                    else None
                ),
                gender=_body_map.get(npc_id, {}).get("gender", ""),
                height_m=float(_body_map.get(npc_id, {}).get("height_m", 0.0)),
            )

        return result

    def _resolve_display_name(
        self,
        npc_id: str,
        data: Dict[str, Any],
        scene_state: Dict,
    ) -> Tuple[str, str, float]:
        """Имя NPC для игрока по уровню узнавания.

        Вход: npc_id, запись npc_positions, scene_state.
        Выход: (настоящее имя, отображаемое имя, confidence).
        Один метод для NPC в сцене и для подписи над кроватью: правила
        узнавания не должны расходиться между двумя местами.
        """
        # ADR-O-319: RecognitionMemory projection (дословно из прежнего кода).
        # Читаем confidence из scene_state (персистится в SQLite).
        _recog_map = scene_state.get("player_recognition", {})
        _recog_data = _recog_map.get(npc_id, {})
        _confidence = float(_recog_data.get("confidence", 0.0))
        _real_name = data.get("name", npc_id)

        _display_name = "Незнакомец"
        # M17: status — семантический источник, пороги confidence —
        # легаси-fallback. tentative = предположение (обращение краем уха).
        # TODO(S-КАУЗ): пороги 0.9/0.6 оставлены литералами по ТЗ; вынос
        # в константы — отдельный шаг, не смешивать.
        _recog_status = _recog_data.get("status", "")
        logger.debug(f"[SNAPSHOT_RECOG] npc={npc_id} confidence={_confidence} status={_recog_status}")
        # (name_gate). Настоящее имя мира никогда не фолбэчится
        # игроку (закон «не знает — значит не знает»): лицо ≠ имя.
        # Нет npc в гейте = «Незнакомец», даже если лицо подтверждено.
        # Легаси-паритет — только когда гейт выключен (ключа нет).
        _rm_gate = scene_state.get("name_gate")
        if _rm_gate is None:
            if _recog_status == "confirmed" or _confidence >= 0.9:
                _display_name = _real_name
            elif _recog_status == "tentative" or _confidence >= 0.6:
                _display_name = f"{_real_name} (?)"
        else:
            _rm_gate = _rm_gate or {}
            if _recog_status == "confirmed" or _confidence >= 0.9:
                _rm_val = _rm_gate.get(npc_id)
                if _rm_val:
                    _display_name = str(_rm_val)
                else:
                    logger.info("[SNAPSHOT-NAME] confirmed-face, gate miss -> Незнакомец: npc=%s", npc_id)
                    _display_name = "Незнакомец"
            elif _recog_status == "tentative" or _confidence >= 0.6:
                _display_name = str(_rm_gate.get(npc_id) or "Незнакомец")
        return _real_name, _display_name, _confidence

    def _extract_bed_occupancy(self, scene_state: Dict) -> Dict[str, str]:
        """Занятость спальных мест: {object_id: отображаемое имя спящего}.

        Источник — проекция факта сна: NPC скрыт (visible=False), его
        activity — «sleeping», а его узел привязан к объекту кровати
        (obstacle.bed_node). Отдельного хранилища занятости нет.
        """
        node_to_object: Dict[str, str] = {
            obs["bed_node"]: obs["id"]
            for obs in scene_state.get("spatial_obstacles", [])
            if obs.get("bed_node") and obs.get("id")
        }
        if not node_to_object:
            return {}

        current_location = scene_state.get("location_id", "")
        result: Dict[str, str] = {}
        for npc_id, data in scene_state.get("npc_positions", {}).items():
            if npc_id == "player" or data.get("visible", True):
                continue
            if not is_sleeping(str(data.get("activity", ""))):
                continue
            npc_loc = data.get("location_id") or data.get("location", "")
            if npc_loc and current_location and npc_loc != current_location:
                continue
            # Позиция приходит и голой, и с префиксом локации: берём хвост.
            node_tail = str(data.get("position", "")).split(":")[-1]
            object_id = node_to_object.get(node_tail)
            if object_id is None:
                continue
            _, display_name, _ = self._resolve_display_name(npc_id, data, scene_state)
            result[object_id] = display_name
        return result

    def _extract_visible_events(self, scene_state: Dict) -> List[VisibleEventDTO]:
        """Вытаскивает видимые события.

        TODO: когда EventDTO будет интегрирован в scene_state,
        фильтровать по visibility и радиусу от игрока.
        """
        # Пока событий в scene_state нет — пустой список
        return []

    def _build_embodied_status(
        self,
        eco_profile: Optional[EconomicProfile],
        topology: Optional[Dict[str, Any]],
    ) -> Optional[EmbodiedStatusDTO]:
        """S151: Сборка DTO воплощённого статуса для UI."""
        if not eco_profile:
            return None
        _mapper = NeedPresentationMapper()
        _builder = AvatarStatusBuilder(_mapper)
        return _builder.build(eco_profile, topology)

    def _extract_player_position(self, scene_state: Dict) -> Tuple[float, float]:
        """Вытаскивает координаты игрока."""
        # ADR-048: Игрок читается из единого словаря npc_positions
        spatial = scene_state.get("npc_positions", {}).get("player", {})
        local = spatial.get("local_position", {})
        return (local.get("x", 0.0), local.get("y", 0.0))

    def _extract_active_traversals(self, scene_state: Dict) -> Dict[str, Any]:
        """Проецирует active_traversals из scene_state для фронтенда (ADR-019, CEI-2).
        SnapshotBuilder НЕ мутирует scene_state. Только чистая проекция.
        Возвращает Dict[npc_id, traversal_data] — синхронно с scene_state форматом.
        CEI-2 FIX: сохраняет ПОЛНЫЙ path_waypoints (без 2-point collapse)."""
        traversals = scene_state.get("active_traversals") if scene_state else None  # noqa: ENIGMA001
        if not isinstance(traversals, dict):
            return {}
        result = {}

        for npc_id, trav in traversals.items():
            if trav.get("status") == "MOVING" and len(trav.get("path_waypoints", [])) >= 2:
                # CEI-2: Сохраняем ПОЛНЫЙ маршрут (intermediate nodes не теряются)
                wp = trav.get("path_waypoints", [])
                # Нормализация: гарантируем [[x,y], [x,y], ...]
                normalized_wp = []
                for pt in wp:
                    if isinstance(pt, (list, tuple)) and len(pt) >= 2:
                        normalized_wp.append([float(pt[0]), float(pt[1])])
                    elif isinstance(pt, dict):
                        normalized_wp.append([float(pt.get("x", 0)), float(pt.get("y", 0))])

                if len(normalized_wp) >= 2:
                    result[npc_id] = {
                        "npc_id": npc_id,
                        "status": "MOVING",
                        "from_node": trav.get("from_node", ""),
                        "target_node": trav.get("target_node", ""),
                        "path_waypoints": normalized_wp,
                        "current_waypoint_idx": trav.get("current_waypoint_idx", 0),
                        "started_tick": trav.get("started_tick", 0),
                        "duration_ticks": trav.get("duration_ticks", 1),
                        "speed": trav.get("speed", 2.0),
                        "locomotion": trav.get("locomotion", "WALK"),
                    }
        return result

    def _compute_ambient_phenomenology(self, all_npcs_raw: Optional[List[Dict]]) -> Optional[Dict[str, Any]]:
        """Вычисляет феноменологическое давление среды на основе стресса и страха NPC (ADR-037)."""
        if not all_npcs_raw:
            return None

        total_stress, total_fear, count = 0.0, 0.0, 0
        for npc in all_npcs_raw:
            if npc.get("npc_id") == "player":
                continue
            psyche = npc.get("psyche", {})
            total_stress += float(psyche.get("stress", 0.0))
            total_fear += float(psyche.get("fear", 0.0))
            count += 1

        if count == 0:
            return None

        # Эмоциональная температура: от -1 (ледяное спокойствие) до 1 (паника/агрессия)
        avg_neg_emotion = (total_stress + total_fear) / (2 * count)
        emotional_temperature = (avg_neg_emotion * 2) - 1.0

        # Давление скопления: количество NPC нормализованное
        proximity_compression = min(1.0, count / 5.0)  # 5 NPC = максимальное давление

        return {
            "emotional_temperature": max(-1.0, min(1.0, emotional_temperature)),
            "proximity_compression": proximity_compression,
            "directional_pressure_bias": [
                0.0,
                0.0,
            ],  # Заглушка: вычисление вектора требует координат
        }

    def _extract_available_actions(self, scene_state: Dict) -> List[str]:
        """Доступные действия на основе контекста.

        TODO: вычислять из ближайших объектов, NPC, инвентаря.
        """
        return ["look", "move", "talk"]

    def _empty_snapshot(
        self,
        tick: int,
        recent_dialogues: Optional[List[Dict]] = None,
    ) -> WorldSnapshotDTO:
        """Пустой снимок когда scene_state не загружен."""
        # FIX(mypy/runtime): результат собирался, но не возвращался — API отвечал
        # null'ом при пустом scene_state (разрыв контракта WorldSnapshotDTO).
        return WorldSnapshotDTO(
            tick=tick,
            version=0,
            last_event_id=None,
            player_position=(0.0, 0.0),
            # A2-FIX: empty default changed from list to dict
            npc_positions={},
            visible_events=[],
            available_actions=["look", "move"],
            location_id="",
            weather="unknown",
            time_of_day="day",
            game_time_seconds=0,
            # NOTE(mypy): legacy-совместимость (ADR-O-313) — пустой путь получает
            # сырые dict-реплики; RecentDialogueDTO — str-Enum-совместимый контракт.
            recent_dialogues=cast("List[RecentDialogueDTO]", recent_dialogues or []),  # ADR-O-313: Проброс кэша реплик
            active_traversals={},  # FIX: Гарантируем dict, иначе DTO возвращает None и ломает фронтенд
        )
