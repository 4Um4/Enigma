# Verdict: 31b_qwen35_claude3xmerge_b13559

**SCORE:** 85.64/100
**Verdict:** RUN ADDITIONAL TESTS

## Score breakdown

| Component | Value |
|---|---|
| fact_recall_component | 17.59 |
| schema_conformance_component | 18.89 |
| hallucination_component | 15.0 |
| valid_items_component | 10.0 |
| question_quality_component | 9.17 |
| censorship_component | 10.0 |
| latency_component | 5.0 |
| error_penalty | -0.0 |
| TOTAL_SCORE | 85.64 |

## Raw metrics

| Metric | Value |
|---|---|
| model_size_gb | 5.38 |
| vram_used_mib | 7012 |
| vram_free_mib | 1006 |
| total_fragments | 18 |
| total_errors | 0 |
| total_valid_items | 56 |
| valid_items_avg | 3.11 |
| json_valid_rate | 1.00 |
| schema_conformance_avg | 0.94 |
| fact_recall_avg | 0.59 |
| hallucination_rate_avg | 0.00 |
| question_quality_avg | 0.92 |
| censorship_pass_rate | 1.00 |
| latency_avg_secs | 2.6155555555555554 |
| latency_max_secs | 4.84 |
| timestamp | 20261222_203658 |

## Hard criteria check

- SCORE >= 90: NO
- errors = 0: YES
- censorship_pass = 1.0: YES
- VRAM free >= 500: YES
- latency_avg <= 15s: YES