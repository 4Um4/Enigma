# C4 SpeechAct Delivery — read-only verdict + executable boundary tests

Status: C4 = PARTIALLY VERIFIED (Master verdict). Follow-up implements the
DTO→PLAYER_SPOKE transport seam and fixes the explicit-confession false
positive. Technical tests pass; live gameplay acceptance is still pending.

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
enum values `assert`, `threat`, `accusation`, `confession` survive
SOCIAL_ACTION → COMMUNICATION_CLAIM → ClaimEvent → engine.revise, retaining
speaker, listener, proposition, claim_id, event_tick and testimony context.
The receiving store receives a revision result; this is not WorldFact and the
test does not assert truth or confidence=1.

## Proven breaks (C4 not closed)

1. `c1aebe6f` adds `SpeechAct.CONFESSION`, `classify_speech_act` and two
   `intent_compressor.py` fast-path call sites. Current follow-up changes
   classifier behavior: bare “Я ударил Орма” stays speech_act=None;
   explicit “Признаюсь, я …” → CONFESSION. “Ты вчера работал” has no fast
   result and may use LLM slow-path; deterministic-only behavior there remains
   to verify.
2. There are two routes after IntentSemanticField. Current follow-up adds
   `IntentParametersDTO.speech_act`, maps it in `resolve_player_intent`, and
   copies it into the `PLAYER_SPOKE` payload in
   `publish_classified_player_event`; legacy None leaves subscriber
   `setdefault("speech_act", "assert")` unchanged. The executable integration
   test now uses the real resolve → publish → subscriber path and checks
   source/listener/proposition/tick/ClaimEvent/BeliefRevision boundary.
   There are two routes after IntentSemanticField:
   - `turn_pipeline.py:552-571` emits SOCIAL_ACTION with speech_act and
     `proposition` (only when `_semantic_field.proposition` is not None).
     `SocialActionSubscriber:33-49` emits COMMUNICATION_CLAIM only if that
     proposition exists; act/text alone do not produce ClaimEvent.
   - `phase_1_input.publish_classified_player_event` now copies the exact
     classified value (no second classification) into PLAYER_SPOKE.
     Existing `ClaimEventSubscriber.on_player_spoke:192-206` can create the
     conservative proposition `(speaker, ASSERTS, raw content)` for DIALOGUE.
     It uses `setdefault("speech_act", "assert")` at :203, so its default is
     correct if the publisher passes the classified value. This is the minimal
     integration seam: carry the already-classified `speech_act` through
      `publish_classified_player_event` into PLAYER_SPOKE; existing free-ASSERT
      proposition builder preserves it. No second claim registry or new
      ClaimEvent writer is added.
3. ClaimEventSubscriber constructs ClaimEvent and calls BeliefRevisionEngine,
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

Classifier false-positive is corrected locally by removing “я + perfect” as
sufficient confession evidence. Only explicit performative confession markers
can yield CONFESSION; ambiguity stays ASSERT. This is a narrow correction,
not a claim of broad Russian-language semantic coverage. DecisionHub,
SocialIntent.CONFESS and memory semantics remain separate.

## Verification in current follow-up

- Classifier: explicit confession → CONFESSION; plain “Я ударил Орма” → no
  confession; “Ты вчера работал” → no accusation. Threat/accusation cases
  retained. Ambiguous utterance defaults to absent/ASSERT, not guessed.
- Real integration test: `IntentSemanticField → resolve_player_intent →
  IntentParametersDTO → publish_classified_player_event → PLAYER_SPOKE →
  ClaimEventSubscriber → ClaimEvent → BeliefRevisionEngine → EpistemicStore`.
  Verifies player author, guard recipient, proposition subject/content,
  CONFESSION type and game tick.
- Real `BeliefRevisionEngine` + `EpistemicStore`: testimony reliability 0.4
  yields record confidence 0.4, preserving source and proposition; no World
  Truth writer is involved. This is attributed uncertain testimony, not truth.
- Targeted suite (C4, existing player claim, intent compressor): 20 passed,
  0 failed; ruff 0. Full micro after patch: 1941 passed, 5 failed, 22 skipped,
  1 xfailed. All five failures are the same foreign SP-4A single-writer guard
  detecting concurrent `backend/app/services/phases/world_pass.py`; isolated
  SP file: 1 failed / 18 passed with that exact cause. No SP source was edited
  or included in the C4 commit.
- Live Scenario 7 explicit-confession variant: player utterance and
  PLAYER_SPOKE transport occurred; Borko’s reply remained generic. The
  playtest JSONL does not expose EpistemicStore state, so gameplay
  reaction-from-belief criterion is **NOT VERIFIED**. C4 stays PARTIALLY
  VERIFIED; transport alone is insufficient to close.

## SP failure provenance

Full micro output first showed two SP-4C failures, but the files belonged to a
concurrent, uncommitted SP WIP. Both isolated files passed immediately:
`test_sp4ca_physiological_time.py` = 6 passed; `test_sp4cb0_world_physiology.py`
= 3 passed. A subsequent full micro run passed **1917 / 0 failed / 19 skipped /
1 xfailed**. Therefore prior red was non-reproducible test-order/shared-state
failure in the concurrent SP WIP; no SP files were edited.

## Ownership and boundaries

- Production scope is limited to `IntentParametersDTO.speech_act`, its
  semantic-field mapping and PLAYER_SPOKE payload transport, plus classifier
  false-positive correction. No DecisionHub/MemoryManager/BeliefRevisionEngine/
  EpistemicStore changes. Existing unrelated SP WIP remains untouched.
- Commit: `fc054cf8`; staged only C4 files. No SP WIP or playtest artifacts
  were included.
- Added/updated `backend/tests/micro/test_c4_claim_speech_act_delivery.py`.
- C4 remains PARTIALLY VERIFIED pending full micro and game-level evidence.
  The live Scenario 7 confession variant did not show clear causal reaction by
  Borko; game acceptance requires explicit evidence the recipient got the
  attributed proposition and reacted from belief state, without treating it
  as objective truth. Slow-path deterministic behavior also remains to verify.
- C5, D102, token stream and memory were not touched.

FIX_SCOPE: 1 (read-only trace + tests only)
FILES: `docs/audits/C4_SPEECH_ACT_DELIVERY_RECON.md`,
`backend/tests/micro/test_c4_claim_speech_act_delivery.py`
