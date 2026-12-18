"""3.0 (D2, новая постановка): адресат = структурный dialogue_partner.

Дефекты (ТЗ Ориентир-1.1, поправка к D2):
1. Текстовое разрешение «Горану» даёт «Тень» — падеж не приводится к имени.
2. target события то merchant_goran, то player — текст-резолв перебивает
   структурного адресата.
Правило: адресат = dialogue_partner; имена в тексте — тема; конфликт
логируется громко. Падежи — pymorphy3.
"""

import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from app.domain.intent_profile import ActionType, IntentSemanticField
from app.services.game_loop.phase_1_input import (
    resolve_player_intent,
    resolve_target_with_candidates,
)


_CTX = {
    "all_npcs_raw": [
        {"npc_id": "merchant_goran", "name": "Горан"},
        {"npc_id": "maid_lusya", "name": "Люся"},
    ]
}


def _field(raw: str = "Что я вчера сказал Горану?") -> IntentSemanticField:
    return IntentSemanticField(raw_text=raw, action=ActionType.UNCERTAIN, target_reference="player")


def test_block2_lemma_dative_matches_goran():
    """«Горану» (дат. падеж) лемматизируется в «горан» и матчится в имя."""
    tid, _cands = resolve_target_with_candidates(_field(), _CTX)
    assert tid == "merchant_goran"


def test_structural_partner_wins_over_text_resolve(caplog):
    """Структурный адресат (dialogue_partner) не перебивается текст-резолвом; конфликт логируется."""
    with caplog.at_level(logging.WARNING):
        res = resolve_player_intent(
            raw_action="Что я вчера сказал Горану?",
            action_type="player_interacts",
            target="maid_lusya",
            player_dict=None,
            scene_context=_CTX,
            semantic_field=_field(),
        )
    assert res.original_intent.target == "maid_lusya"
    assert any("D2_ADDRESSEE" in r.message for r in caplog.records)


def test_no_structural_keeps_text_resolve():
    """Нет структурного адресата — детерминированный текст-резолв темы.

    После лемматизации Блок 2 сам находит «Горану»→merchant_goran и
    анафорный fallback (LLM-референс «player») больше не вызывается —
    это и есть устранение «target то merchant_goran, то player»: теперь
    резолв детерминирован падежной нормализацией, а не угадкой LLM.
    """
    res = resolve_player_intent(
        raw_action="Что я вчера сказал Горану?",
        action_type="player_interacts",
        target="",
        player_dict=None,
        scene_context=_CTX,
        semantic_field=_field(),
    )
    assert res.original_intent.target == "merchant_goran"


def test_extractor_dative_is_topic_not_sticky():
    """Экстрактор: «Горану» даёт merchant_goran (тема), а не sticky-«Тень»."""
    from app.services.spatial.player_target_pipeline import extract_player_target

    npcs = [{"npc_id": "merchant_goran", "name": "Горан", "name_forms": ["Горан"]}]
    scene = {"npc_positions": {"merchant_goran": {"position": ""}}}
    res = extract_player_target(lambda: npcs, scene, "Что я вчера сказал Горану?")
    assert res.target_id == "merchant_goran"
