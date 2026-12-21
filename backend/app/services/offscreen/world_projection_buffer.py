"""
path: backend/app/services/offscreen/world_projection_buffer.py
Назначение: Shadow causality layer. Reads committed world state, builds narrative
diff, generates WorldProjectionEvent[] как производный слой.
НЕ мутирует первичную реальность (scene_state, npc_states).
Зависимости: app.domain.world_projection
Тикет P2 (ТЗ V0.5.4.8.1.1, решение Мастера): буфер OFF (AUDIT #10,
_SHADOW_CAUSALITY_DISABLED, scene_state_manager) — не подключать; роль
(объективный журнал вне сцены) в целевой архитектуре закрывает Event
History Ф8. При Ф8 удалить буфер вместе с пер-тиковым зеркалированием в
SSM (вкл. мёртвый консюмер get_last_committed_npcs, OBSERVATION-7 DEGOD;
зона S16 — по вердикту, осторожно). Реактивация до Ф8 — только отдельное
решение Мастера.
"""

from __future__ import annotations

import hashlib
import logging
from typing import Any, Dict, List

from app.core.loud_getattr import loud_getattr as _lg_la
from app.domain.world_projection import ProjectionType, WorldProjectionEvent

logger = logging.getLogger(__name__)


class WorldProjectionBuffer:
    """Stateless causal projection engine. Генерирует вторичные эффекты
    (слухи, репутацию) из committed state.

    Вызывается в конце Фазы 10 (после commit). Является чистой функцией (pure function).
    НЕ хранит состояние между тиками. Исторические данные предоставляются вызывающим кодом.
    """

    def project(
        self,
        tick: int,
        campaign_id: str,
        location_id: str,
        all_npcs_raw: List[Dict[str, Any]],
        significant_events: List[Dict[str, Any]],
        previous_npcs_raw: List[Dict[str, Any]],  # Обязательный вход. Отсутствие = баг.
    ) -> List[WorldProjectionEvent]:
        """Строит проекцию последствий. НЕ мутирует входные данные. Stateless.
        Форма: project(state_t, state_t-1) → WorldProjectionEvent[]
        """
        projections: List[WorldProjectionEvent] = []

        # 1. Анализ significant_events на предмет рождения слухов
        for event in significant_events:
            _ev_type = getattr(event, "type", None) or (event.get("type") if isinstance(event, dict) else None)  # noqa: ENIGMA001, ENIGMA002
            if _ev_type in ("combat", "death", "steal"):
                _ev_source = _lg_la(event, "source", None) or (
                    event.get("source", "world") if isinstance(event, dict) else "world"
                )  # noqa: ENIGMA002
                # BUG-FB-038 FIX: Детерминированный event_id через md5(tick:source:type)
                _proj_seed = f"{tick}:{_ev_source}:{ProjectionType.RUMOR.value}".encode()
                _proj_id = hashlib.md5(_proj_seed).hexdigest()[:8]
                projections.append(
                    WorldProjectionEvent(
                        event_id=f"proj_{_proj_id}",
                        tick=tick,
                        projection_type=ProjectionType.RUMOR,
                        source_id=event.get("source", "world"),
                        location_id=location_id,
                        description=f"Прошёл слух о событии: {event.get('description', 'что-то случилось')}",
                        salience=0.8 if event.get("type") == "death" else 0.5,
                    )
                )

        # 2. Анализ изменений состояния NPC (строгий diff state_t vs state_t-1)
        _prev_map = {(n.get("npc_id") or n.get("id")): n for n in previous_npcs_raw if n.get("npc_id") != "player"}

        for npc_dict in all_npcs_raw:
            npc_id = npc_dict.get("npc_id") or npc_dict.get("id")
            if not npc_id or npc_id == "player":
                continue

            prev_state = _prev_map.get(npc_id, {})

            # Детект кровотечения/ран для вторичных эффектов
            current_bs = npc_dict.get("body_state", {})
            prev_bs = prev_state.get("body_state", {})

            if current_bs.get("blood_loss", 0) > 0.5 and prev_bs.get("blood_loss", 0) <= 0.5:
                _proj_seed = f"{tick}:{npc_id}:{ProjectionType.AMBIENT.value}".encode()
                _proj_id = hashlib.md5(_proj_seed).hexdigest()[:8]
                projections.append(
                    WorldProjectionEvent(
                        event_id=f"proj_{_proj_id}",
                        tick=tick,
                        projection_type=ProjectionType.AMBIENT,
                        source_id=npc_id,
                        location_id=location_id,
                        description=f"{npc_dict.get('name', npc_id)} сильно истекает кровью.",
                        salience=0.6,
                    )
                )

        return projections
