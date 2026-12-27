# C4 SpeechAct Delivery — read-only verdict + executable boundary tests

Status: C4 = PARTIALLY VERIFIED (Master verdict). No production implementation
of a classifier or CONFESSION was performed in this follow-up. Scope is the
delivery trace and reproducible gaps only.

## Proven path (existing acts with an explicit Proposition)

```text
IntentSemanticField.speech_act
  → turn_pipeline.py:552-571 SOCIAL_ACTION payload["speech_act"]
  → SocialActionSubscriber.on_social_action:26,33-49
  → COMMUNICATION_CLAIM payload["speech_act"] (copied unchanged)
  → ClaimEventSubscriber.on_claim_event:350-377
  → ClaimEvent.speech_act = SpeechAct(payload["speech_act"])
  → BeliefRevisionEngine.revise(listener_id, claim, existing, reliability_context)
  → EpistemicStore.upsert(updated_record)
```

Observed in `backend/tests/micro/test_c4_claim_speech_act_delivery.py`:
existing enum values `assert`, `threat`, `accusation` survive
SOCIAL_ACTION → COMMUNICATION_CLAIM → ClaimEvent → engine.revise, retaining
speaker, listener, proposition, claim_id, event_tick and testimony context.
The receiving store receives a revision result; this is not WorldFact and the
test does not assert truth or confidence=1.

## Proven breaks (C4 not closed)

1. `SpeechAct` has no `CONFESSION`; `SpeechAct("confession")` raises ValueError.
2. `c1aebe6f` adds `classify_speech_act` and two call sites in
   `intent_compressor.py` (early fast-path and action fast-path). I previously
   misread a temporary local revert and reported the classifier absent; that
   statement was incorrect. HEAD classifier behavior is verified by the
   executable diagnostics: “Я ударил Орма” → CONFESSION (false positive vs
   Master oracle); “Признаюсь, я ударил Орма” → CONFESSION; “Ты украл деньги”
   → ACCUSATION; “Я тебя уничтожу” → THREAT; “Ты вчера работал” → no fast
   result (slow path may call LLM). Thus C4 classification is connected, but
   its ambiguity contract is violated and slow-path behavior for ordinary
   utterances is not deterministic.
3. There are two routes after IntentSemanticField:
   - `turn_pipeline.py:552-571` emits SOCIAL_ACTION with speech_act and
     `proposition` (only when `_semantic_field.proposition` is not None).
     `SocialActionSubscriber:33-49` emits COMMUNICATION_CLAIM only if that
     proposition exists; act/text alone do not produce ClaimEvent.
   - `phase_1_input.publish_classified_player_event:599-629` reads
     `IntentParametersDTO.semantic_action`, target and semantic_acts, but does
     not read/copy its speech_act; payload built at :684+ therefore omits it.
     Existing `ClaimEventSubscriber.on_player_spoke:192-206` can create the
     conservative proposition `(speaker, ASSERTS, raw content)` for DIALOGUE.
     It uses `setdefault("speech_act", "assert")` at :203, so its default is
     correct if the publisher passes the classified value. This is the minimal
     integration seam: carry the already-classified `speech_act` through
     `publish_classified_player_event` into PLAYER_SPOKE, then let the existing
     free-ASSERT proposition builder preserve it. No second claim registry or
     new ClaimEvent writer is needed.
4. ClaimEventSubscriber constructs ClaimEvent and calls BeliefRevisionEngine,
   but BeliefRevisionEngine currently computes confidence from trust/provider
   and does not branch on speech_act (`belief_revision_engine.py:52-63`). Thus
   “confession as stronger source” is not implemented by C4 yet. A confession
   remains attributed testimony; it cannot establish WorldFact or auto-set
   belief to certainty.

## False-positive probes (Master’s examples)

Required oracle:
- “Признаюсь, я ударил Орма” → CONFESSION candidate.
- “Ты украл деньги” → ACCUSATION candidate.
- “Я тебя уничтожу” → THREAT candidate.
- “Я ударил Орма” → ASSERT absent explicit/contextual confession act.
- “Ты вчера работал” → ASSERT, not ACCUSATION.

Current classifier patch is in HEAD `c1aebe6f`; diagnostic tests show it
currently fails the “Я ударил Орма” oracle. No keyword-list replacement is
authorized as proof of semantic adequacy. Ambiguity must be ASSERT. LLM cannot
overwrite deterministic speech_act. DecisionHub, SocialIntent.CONFESS and
memory semantics remain separate.

## SP failure provenance

Full micro output first showed two SP-4C failures, but the files belonged to a
concurrent, uncommitted SP WIP. Both isolated files passed immediately:
`test_sp4ca_physiological_time.py` = 6 passed; `test_sp4cb0_world_physiology.py`
= 3 passed. A subsequent full micro run passed **1917 / 0 failed / 19 skipped /
1 xfailed**. Therefore prior red was non-reproducible test-order/shared-state
failure in the concurrent SP WIP; no SP files were edited.

## Ownership and boundaries

- No production files changed by this follow-up. Existing unrelated SP WIP
  remains untouched.
- Added only `backend/tests/micro/test_c4_claim_speech_act_delivery.py` as
  delivery/RED diagnostics.
- C4 is not closed. Open work: evidence-backed deterministic act classification
  with false-positive tests; correct passage on the actual player input path;
  explicit proposition/utterance provenance without inventing WorldFact;
  receiver-side handling through existing BeliefRevisionEngine; integration
  acceptance proving source, recipient, context/tick and uncertainty survive.
- C5, D102, token stream and memory were not touched.

FIX_SCOPE: 1 (read-only trace + tests only)
FILES: `docs/audits/C4_SPEECH_ACT_DELIVERY_RECON.md`,
`backend/tests/micro/test_c4_claim_speech_act_delivery.py`
