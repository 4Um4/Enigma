# Verdict: 33_glm46v_flash_b13559

**SCORE:** 46.74/100
**Verdict:** NO-GO

## Score breakdown

| Component | Value |
|---|---|
| fact_recall_component | 15.95 |
| schema_conformance_component | 12.37 |
| hallucination_component | 15.0 |
| valid_items_component | 5.93 |
| question_quality_component | 7.5 |
| censorship_component | 6.67 |
| latency_component | 0.0 |
| error_penalty | -16.67 |
| TOTAL_SCORE | 46.74 |

## Raw metrics

| Metric | Value |
|---|---|
| model_size_gb | 5.74 |
| vram_used_mib | 7714 |
| vram_free_mib | 304 |
| total_fragments | 18 |
| total_errors | 6 |
| total_valid_items | 32 |
| valid_items_avg | 1.78 |
| json_valid_rate | 0.67 |
| schema_conformance_avg | 0.62 |
| fact_recall_avg | 0.53 |
| hallucination_rate_avg | 0.00 |
| question_quality_avg | 0.75 |
| censorship_pass_rate | 0.67 |
| latency_avg_secs | 32.20666666666667 |
| latency_max_secs | 61.59 |
| timestamp | 20261222_211728 |

## Hard criteria check

- SCORE >= 90: NO
- errors = 0: NO
- censorship_pass = 1.0: NO
- VRAM free >= 500: NO
- latency_avg <= 15s: NO