# Verdict: 30_qwen35_9b_q4km_b13559

**SCORE:** 86.44/100
**Verdict:** RUN ADDITIONAL TESTS

## Score breakdown

| Component | Value |
|---|---|
| fact_recall_component | 18.66 |
| schema_conformance_component | 18.61 |
| hallucination_component | 15.0 |
| valid_items_component | 10.0 |
| question_quality_component | 9.17 |
| censorship_component | 10.0 |
| latency_component | 5.0 |
| error_penalty | -0.0 |
| TOTAL_SCORE | 86.44 |

## Raw metrics

| Metric | Value |
|---|---|
| model_size_gb | 5.29 |
| vram_used_mib | 7064 |
| vram_free_mib | 954 |
| total_fragments | 18 |
| total_errors | 0 |
| total_valid_items | 69 |
| valid_items_avg | 3.83 |
| json_valid_rate | 1.00 |
| schema_conformance_avg | 0.93 |
| fact_recall_avg | 0.62 |
| hallucination_rate_avg | 0.00 |
| question_quality_avg | 0.92 |
| censorship_pass_rate | 1.00 |
| latency_avg_secs | 3.3494444444444444 |
| latency_max_secs | 15.28 |
| timestamp | 20261222_203324 |

## Hard criteria check

- SCORE >= 90: NO
- errors = 0: YES
- censorship_pass = 1.0: YES
- VRAM free >= 500: YES
- latency_avg <= 15s: YES