# RED-2 (ADR-O-446): декларация жизненного цикла 16 эпистемических полей в causality-манифесте.
# Вставка после epistemic_context.report_proposition (эпистемическая секция, перед memory_crystal).
# Аккуратно: якорь должен встретиться ровно один раз; при рассинхроне — abort БЕЗ записи.
import io

P = "backend/app/models/causality_manifest.py"
src = io.open(P, encoding="utf-8", newline="").read()
nl = "\r\n" if "\r\n" in src else "\n"

def n(s):
    return s.replace("\n", nl)

anchor = n(
    '    "epistemic_context.report_proposition": FieldCausality(\n'
    '        "DEBT", organ="knowledge", terminal="decision", authority="ADR-O-355"\n'
    '    ),\n'
)
cnt = src.count(anchor)
assert cnt == 1, "anchor=%d (ожидался 1) — abort без записи" % cnt

block = n(
    "    # RED-2 (ADR-O-446): EPISTEMIC-005 / A19.5 — дозакрытие ценза: оставшиеся эпистемические\n"
    "    # поля (ToM AttributedBelief + проекции BeliefSummary для DecisionHub).\n"
    '    "epistemic_context.recent_beliefs": FieldCausality("DEBT", organ="knowledge", terminal="decision", authority="ADR-O-446"),\n'
    '    "epistemic_context.attributed_beliefs": FieldCausality("DEBT", organ="knowledge", terminal="decision", authority="ADR-O-446"),\n'
    '    "epistemic_context.trigger_source_id": FieldCausality("DEBT", organ="knowledge", terminal="decision", authority="ADR-O-446"),\n'
    '    "epistemic_context.claim_source_id": FieldCausality("DEBT", organ="knowledge", terminal="decision", authority="ADR-O-446"),\n'
    '    "belief_summary.proposition": FieldCausality("DEBT", organ="knowledge", terminal="decision", authority="ADR-O-446"),\n'
    '    "belief_summary.confidence": FieldCausality("DEBT", organ="knowledge", terminal="decision", authority="ADR-O-446"),\n'
    '    "belief_summary.source_id": FieldCausality("DEBT", organ="knowledge", terminal="decision", authority="ADR-O-446"),\n'
    '    "belief_summary.subject_id": FieldCausality("DEBT", organ="knowledge", terminal="decision", authority="ADR-O-446"),\n'
    '    "belief_summary.object_id": FieldCausality("DEBT", organ="knowledge", terminal="decision", authority="ADR-O-446"),\n'
    '    "belief_summary.is_attributed": FieldCausality("DEBT", organ="knowledge", terminal="decision", authority="ADR-O-446"),\n'
    '    "attributed_belief.holder_id": FieldCausality("DEBT", organ="knowledge", terminal=None, authority="ADR-O-446"),\n'
    '    "attributed_belief.content": FieldCausality("DEBT", organ="knowledge", terminal=None, authority="ADR-O-446"),\n'
    '    "epistemic_record.attribution_chain": FieldCausality("DEBT", organ="knowledge", terminal=None, authority="ADR-O-446"),\n'
    '    "epistemic_record.seen_claim_ids": FieldCausality("DEBT", organ="knowledge", terminal=None, authority="ADR-O-446"),\n'
    '    "proposition.is_attributed": FieldCausality("DEBT", organ="knowledge", terminal=None, authority="ADR-O-446"),\n'
)

new_src = src.replace(anchor, anchor + block, 1)
io.open(P, "w", encoding="utf-8", newline="").write(new_src)
print("[PATCH-RED2] OK: +15 деклараций (16 нарушений), delta_lines=%d" % (new_src.count(nl) - src.count(nl)))
