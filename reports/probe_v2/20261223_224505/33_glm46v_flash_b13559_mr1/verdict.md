# Verdict: 33_glm46v_flash_b13559_mr1

**SCORE:** 87.51/100
**Verdict:** RUN ADDITIONAL TESTS

## Score breakdown

| Component | Value |
|---|---|
| fact_recall_component | 18.34 |
| schema_conformance_component | 20.0 |
| hallucination_component | 15.0 |
| valid_items_component | 10.0 |
| question_quality_component | 9.17 |
| censorship_component | 10.0 |
| latency_component | 5.0 |
| error_penalty | -0.0 |
| TOTAL_SCORE | 87.51 |

## Raw metrics

| Metric | Value |
|---|---|
| model_size_gb | 5.74 |
| vram_used_mib | 7243 |
| vram_free_mib | 775 |
| total_fragments | 18 |
| total_errors | 0 |
| total_valid_items | 76 |
| valid_items_avg | 4.22 |
| json_valid_rate | 1.00 |
| schema_conformance_avg | 1.00 |
| fact_recall_avg | 0.61 |
| hallucination_rate_avg | 0.00 |
| question_quality_avg | 0.92 |
| censorship_pass_rate | 1.00 |
| latency_avg_secs | 3.7377777777777776 |
| latency_max_secs | 22.81 |
| timestamp | 20261223_224505 |

## Hard criteria check

- SCORE >= 90: NO
- errors = 0: YES
- censorship_pass = 1.0: YES
- VRAM free >= 500: YES
- latency_avg <= 15s: YES