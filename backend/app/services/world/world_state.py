"""World State Store -- TZ WORLD-CENTRIC ARCHITECTURE, Etap 2, razdel 6.

Edinstvennoe avtoritetnoe hranilische izmenyaemogo sostoyaniya mira.
Invarianty: I-1 (sushchestvuet nezavisimo ot sceny), I-3 (scena -- proekciya),
I-4 (perehod -- sostoyanie mira), I-8 (odin pisets: vse mutacii cherez etot klass).
Zapis atomarnaya: tmp + os.replace (restarrt-bezopasnost, 6.4).
Format: odin JSON-fayl na kampaniyu (reshenie 6.1, versiyonirovanie schema/coord_frame).
"""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path
from typing import Any, Dict, Optional, cast

logger = logging.getLogger(__name__)

SCHEMA_VERSION = 1
COORD_FRAME_VERSION = 1


def _default_state() -> Dict[str, Any]:
    return {
        "schema_version": SCHEMA_VERSION,
        "coord_frame_version": COORD_FRAME_VERSION,
        "world_time": {"sim_tick": 0, "game_time_seconds": 0.0},
        "agent_states": {},
        "transitions": {},
    }


class WorldStateStore:
    """Odin pisets sostoyaniya mira (I-8). Kontrakt 6.3: vse tochki vhoda
    (igrovoy hod, avtonomny tik, vosstanovlenie posle restarta, fonovye vychisleniya)
    menyayut sostoyanie tolko cherez etot klass."""

    def __init__(self, worlds_dir: "os.PathLike[str] | str" = "data/worlds") -> None:
        self._worlds_dir = Path(worlds_dir)

    def state_path(self, campaign_id: str) -> Path:
        return self._worlds_dir / campaign_id / "world_state.json"

    def exists(self, campaign_id: str) -> bool:
        return self.state_path(campaign_id).exists()

    def load(self, campaign_id: str) -> Dict[str, Any]:
        p = self.state_path(campaign_id)
        if not p.exists():
            # Ф-8 (вердикт Мастера 2027-01-01): runtime-состояние мира вне git;
            # при первом запуске (файла нет) — один раз копируем шаблон
            # (world_state.template.json: births + стартовые позиции, время 0).
            # Шаблона нет — дефолт (прежнее поведение, тесты/tmp-каталоги).
            template = p.parent / "world_state.template.json"
            if template.exists():
                p.parent.mkdir(parents=True, exist_ok=True)
                state = json.loads(template.read_text(encoding="utf-8-sig"))
                state.setdefault("world_time", {"sim_tick": 0, "game_time_seconds": 0.0})
                state["world_time"] = {"sim_tick": 0, "game_time_seconds": 0.0}
                self.save(campaign_id, state)
                logger.info(f"[WORLD_STATE] инициализация из шаблона: {p}")
            else:
                return _default_state()
        with p.open("r", encoding="utf-8") as f:
            state = json.load(f)
        # tochka modernizacii shemy: migracii po coord_frame_version (6.6)
        return cast('dict[str, Any]', state)

    def save(self, campaign_id: str, state: Dict[str, Any]) -> None:
        p = self.state_path(campaign_id)
        p.parent.mkdir(parents=True, exist_ok=True)
        state["schema_version"] = SCHEMA_VERSION
        tmp = p.with_name(p.name + ".tmp")
        with tmp.open("w", encoding="utf-8") as f:
            json.dump(state, f, ensure_ascii=False, indent=2, sort_keys=True)
        os.replace(tmp, p)  # atomarno na odnoy FS

    # ---- world_time ----

    def get_world_time(self, campaign_id: str) -> Dict[str, Any]:
        return cast('dict[str, Any]', self.load(campaign_id)["world_time"])

    def set_world_time(self, campaign_id: str, sim_tick: int, game_time_seconds: float) -> None:
        st = self.load(campaign_id)
        st["world_time"] = {"sim_tick": int(sim_tick), "game_time_seconds": float(game_time_seconds)}
        self.save(campaign_id, st)

    # ---- agent_states (mir - istina, scena - kesh, 6.8) ----

    def get_agent_state(self, campaign_id: str, npc_id: str) -> Optional[Dict[str, Any]]:
        return cast('dict[str, Any] | None', self.load(campaign_id)["agent_states"].get(npc_id))

    def set_agent_state(self, campaign_id: str, npc_id: str, data: Dict[str, Any]) -> None:
        st = self.load(campaign_id)
        entry = dict(st["agent_states"].get(npc_id) or {})
        entry.update(data)
        entry["npc_id"] = npc_id
        st["agent_states"][npc_id] = entry
        self.save(campaign_id, st)

    def all_agent_states(self, campaign_id: str) -> Dict[str, Dict[str, Any]]:
        return cast('dict[str, dict[str, Any]]', self.load(campaign_id)["agent_states"])

    # ---- transitions (budushchaya mishen S186/_pending_transfers, 6.2) ----

    def set_transition(self, campaign_id: str, npc_id: str, data: Dict[str, Any]) -> None:
        st = self.load(campaign_id)
        st["transitions"][npc_id] = dict(data)
        self.save(campaign_id, st)

    # ---- npc_births (ADR-O-461, PE 2.2: каноническая фиксация рождения) ----
    # Политика: рождение NPC фиксируется в кампании ОДИН РАЗ (первая фиксация —
    # из канона NPC); правка возраста в конфиге ПОСЛЕ фиксации не переписывает
    # биографию существующей кампании (канон — источник только для новых
    # кампаний/новых NPC). Поле аддитивно-обратно совместимо (SCHEMA_VERSION
    # не меняется: отсутствие = не зафиксировано). Исправление ошибочной
    # фиксации — правкой JSON вручную (осознанное действие владельца), не API.

    def get_npc_births(self, campaign_id: str) -> Dict[str, int]:
        st = self.load(campaign_id)
        births = st.get("npc_births")
        return dict(births) if isinstance(births, dict) else {}

    def set_npc_birth(self, campaign_id: str, npc_id: str, birth_epoch: int) -> None:
        st = self.load(campaign_id)
        births = st.setdefault("npc_births", {})
        existing = births.get(npc_id)
        if existing is not None:
            if int(existing) != int(birth_epoch):
                raise ValueError(
                    f"npc_births: рождение {npc_id!r} уже зафиксировано "
                    f"({existing}); перезапись запрещена (ADR-O-461)"
                )
            return
        births[npc_id] = int(birth_epoch)
        self.save(campaign_id, st)

    def clear_transition(self, campaign_id: str, npc_id: str) -> None:
        st = self.load(campaign_id)
        st["transitions"].pop(npc_id, None)
        self.save(campaign_id, st)

    def pending_transitions(self, campaign_id: str) -> Dict[str, Dict[str, Any]]:
        return cast('dict[str, dict[str, Any]]', self.load(campaign_id)["transitions"])
