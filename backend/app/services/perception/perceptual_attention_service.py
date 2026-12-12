from __future__ import annotations

# path: backend/app/services/perception/perceptual_attention_service.py
# Назначение: Фильтрация PerceptionEvent по бюджету и сборка PlayerPerceptionDTO.
# ТЗ EMBODIED UI: Строгий attention_budget = 1.0.
# Зависимости: app.domain.perception, app.domain.snapshot
# Тикет P2 (ТЗ V0.5.4.8.1.1, метка Т): живых потребителей нет — материал
# per-agent восприятия §5.7 (EMBODIED UI, PlayerPerceptionDTO). Не удалять
# (защищено) и не подключать без вердикта; контекст интеграции — TODO
# npc_tick_pipeline (Фаза 2 / Эпоха 7).

# Словарь наблюдений (семантические семена -> человекочитаемый текст)
# ЗАПРЕТ: Здесь не может быть слов "Боится", "Злится". Только наблюдения.
OBSERVATION_TEXTS = {
    "замер": "Замер на месте",
    "отворачивается": "Отвел взгляд",
    "напряжение": "Напряжение висит в воздухе",
    "крик": "Раздался крик",
}


class PerceptualAttentionService:
    """Пропускает события через диафрагму внимания.

    1. Сортирует по salience.
    2. Вычитает cost из бюджета.
    3. Преобразует в DTO для фронтенда.
    """

    CATEGORY_COST = {
        "CENTRAL": 0.6,
        "ATMOSPHERE": 0.2,
        "PERIPHERAL": 0.2,
        "RECONSTRUCTION": 0.8,
    }

    def _seed_to_cue_key(self, semantic_seed: str) -> str:
        if "замер" in semantic_seed:
            return "FREEZE"
        if "отворач" in semantic_seed:
            return "AVOID_GAZE"
        if "тороп" in semantic_seed:
            return "HURRY"
        return "GENERIC"
