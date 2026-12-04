# INV-FLAG-REGISTRY / C1 NO-RECORD: регистрация dialogue_topic_raw_echo (WORD-THEFT WT-D).
# Аппенд в хвост census-секции flags.yaml; идемпотентность + sanity-якоря;
# при любом рассинхроне — abort БЕЗ записи.
import io

P = "architecture/flags.yaml"
src = io.open(P, encoding="utf-8", newline="").read()
nl = "\r\n" if "\r\n" in src else "\n"

assert "llm_flash_attn" in src, "SANITY: census-секция не найдена — abort без записи"
assert "dialogue_topic_raw_echo" not in src, "флаг уже зарегистрирован — abort (идемпотентность)"

lines = [
    "",
    "  # ── COV-GC-04: погашение C1 NO-RECORD (цензус lint_flags 2026-12-04:",
    "  #    dialogue_topic_raw_echo born в WORD-THEFT WT-D WIP — прецедент S325) ──",
    "  dialogue_topic_raw_echo:",
    "    type: pydantic",
    "    read_mode: pydantic",
    '    default: "false"',
    "    verdict: ROLLOUT-PENDING",
    '    adr: "WORD-THEFT WT-D"',
    "    owner: master",
    '    note: "WT-D rollback-хатч: True = легаси сырой-текст-в-topic (источник эха); False (born) = content-free topic — слова игрока доходят до LLM только через STM с атрибуцией. Включение True = только вердикт Мастера (rollback одной правкой); приёмка = full pytest + IPT на WORD-THEFT-коммите; после стабилизации — кандидат BURY. Born в незакоммиченном WIP (pickaxe пуст); сайты: tick_orchestrator:2147/:2174, npc_tick_pipeline:164."',
]

out = src
if not out.endswith(nl):
    out += nl
out += nl.join(lines) + nl
io.open(P, "w", encoding="utf-8", newline="").write(out)
print("[PATCH-FLAG-WTD] OK: dialogue_topic_raw_echo -> ROLLOUT-PENDING (registry 68 -> 69)")
