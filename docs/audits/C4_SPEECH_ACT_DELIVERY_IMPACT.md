# C4 SpeechAct Delivery — IMPACT (partial verification)

Status: implementation step committed; C4 remains PARTIALLY VERIFIED because
game-level reaction-from-belief is not demonstrated. Master authorization:
C4 only; DecisionHub/MemoryManager/BeliefRevisionEngine/EpistemicStore internals,
C5, D102 and token stream remain untouched.

## Changed files

- `backend/app/domain/intent.py` — additive `IntentParametersDTO.speech_act`.
  Optional/None preserves old constructor callers and legacy ASSERT fallback.
- `backend/app/services/game_loop/phase_1_input.py` — copies
  `IntentSemanticField.speech_act` into DTO and then `PLAYER_SPOKE` payload;
  no second classification; legacy None leaves subscriber `setdefault` intact.
- `backend/app/services/dialogue/speech_act_classifier.py` — removes bare
  first-person perfect as sufficient confession evidence. Only explicit
  performative markers classify CONFESSION; ambiguity is not guessed.
- `backend/tests/micro/test_c4_claim_speech_act_delivery.py` — cross-boundary
  tests for enum survival, provenance, tick, legacy default, real
  `BeliefRevisionEngine` + `EpistemicStore` confidence < 1.
- `docs/audits/C4_SPEECH_ACT_DELIVERY_RECON.md` — trace and current gaps.

## Causal path proven by test

```text
IntentSemanticField.speech_act
 → resolve_player_intent → IntentParametersDTO.speech_act
 → publish_classified_player_event → PLAYER_SPOKE payload
 → ClaimEventSubscriber free-ASSERT proposition (ASSERTS, raw utterance)
 → ClaimEvent(speaker/listener/proposition/speech_act/tick)
 → BeliefRevisionEngine.revise(reliability_context=testimony)
 → EpistemicStore.upsert(EpistemicRecord, confidence from reliability)
```

This records what the speaker asserted to a listener. It is not WorldFact.
Test reliability=0.4 yields confidence=0.4, not certainty. No DecisionHub,
MemoryManager or BeliefRevisionEngine formula changes.

## Verification

- Targeted C4 + player speech claim + intent compressor: **20 passed / 0 failed**.
- `ruff check` changed code/tests: **0 errors**.
- Full micro: **1941 passed / 5 failed / 22 skipped / 1 xfailed**. All five
  failures are from foreign concurrent SP-4A guard finding
  `backend/app/services/phases/world_pass.py`; isolated test reproduces
  **1 failed / 18 passed** solely for that file. SP code is untouched/uncommitted.
- Live explicit-confession Scenario 7 variant: utterance carried through
  PLAYER_SPOKE; recipient reply was generic. Gameplay acceptance is therefore
  **NOT VERIFIED**, C4 stays partial. The playtest JSONL does not expose
  EpistemicStore state; targeted integration test verifies belief provenance
  and uncertainty instead.
- Scenario rules pair previously yielded MISMATCH (event counts 190 vs 189),
  so no deterministic MATCH claim is made for that pair.

## Rollback

`git revert <C4 implementation commit>` restores prior `IntentParametersDTO`
and PLAYER_SPOKE payload; old callers remain compatible because the field is
optional. Existing `ClaimEventSubscriber.setdefault("speech_act", "assert")`
continues as legacy fallback.

## Scope

FIX_SCOPE: 2 (DTO boundary field + adapter/publisher transport; classifier
false-positive correction is a local classifier edit).
FILES: `backend/app/domain/intent.py`,
`backend/app/services/game_loop/phase_1_input.py`,
`backend/app/services/dialogue/speech_act_classifier.py`,
`backend/tests/micro/test_c4_claim_speech_act_delivery.py`,
`docs/audits/C4_SPEECH_ACT_DELIVERY_RECON.md`,
`docs/audits/C4_SPEECH_ACT_DELIVERY_IMPACT.md`.
