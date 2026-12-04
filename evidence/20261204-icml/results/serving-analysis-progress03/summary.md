# Paired deployment observations

Campaign verdict: INCONCLUSIVE. Order is deterministic and alternating; p values are descriptive exact sign tests, without a victory threshold.

| Seed | Arm | Runner | Completion-time rps | Arrival-cohort completed / window s, including drain | Joint SLO violations / all primary arrivals | Primary failed / timeout / unfinished / not dispatched | All-wave successful TTFT p90 ms | All-wave successful TPOT p90 ms | Unknown usage, all-wave successes |
|---|---|---|---:|---:|---|---|---:|---:|---:|
| 4120401 | 1e3pd | completed | 23.3111 | 25.0444 | 8791 / 9016 | 0 / 0 / 0 / 0 | 29872.9 | 16.9945 | 0 |
| 4120401 | 2e2pd | completed | 25.0694 | 25.0444 | 314 / 9016 | 0 / 0 / 0 / 0 | 1079.7 | 17.5947 | 0 |
| 4120402 | 1e3pd | completed | 23.5639 | 24.95 | 8982 / 8982 | 0 / 0 / 0 / 0 | 26702.6 | 16.8543 | 0 |
| 4120402 | 2e2pd | completed | 24.9528 | 24.95 | 258 / 8982 | 0 / 0 / 0 / 0 | 1038.68 | 17.9832 | 0 |
| 4120403 | 1e3pd | completed | 23.525 | 25.0778 | 9028 / 9028 | 0 / 0 / 0 / 0 | 29301.6 | 17.0405 | 0 |
| 4120403 | 2e2pd | completed | 25.0806 | 25.0778 | 68 / 9028 | 0 / 0 / 0 / 0 | 1128.13 | 17.9308 | 0 |
| 4120404 | 1e3pd | missing | unavailable | unavailable | unavailable | unavailable | unavailable | unavailable | unavailable |
| 4120404 | 2e2pd | missing | unavailable | unavailable | unavailable | unavailable | unavailable | unavailable | unavailable |
| 4120405 | 1e3pd | missing | unavailable | unavailable | unavailable | unavailable | unavailable | unavailable | unavailable |
| 4120405 | 2e2pd | missing | unavailable | unavailable | unavailable | unavailable | unavailable | unavailable | unavailable |
| 4120406 | 1e3pd | missing | unavailable | unavailable | unavailable | unavailable | unavailable | unavailable | unavailable |
| 4120406 | 2e2pd | missing | unavailable | unavailable | unavailable | unavailable | unavailable | unavailable | unavailable |

Complete identity-matched pairs: 3 / 6.

| Metric | Paired n | Mean delta | Median delta | Nonzero signs | Exact two-sided p | Minimum attainable p |
|---|---:|---:|---:|---:|---:|---:|
| all_wave_successful_actual_ttft_p50_ms | 3 | -12877.3 | -12424.6 | 3 | 0.25 | 0.25 |
| all_wave_successful_actual_ttft_p90_ms | 3 | -27543.5 | -28173.5 | 3 | 0.25 | 0.25 |
| all_wave_successful_actual_ttft_p99_ms | 3 | -29137.3 | -29029.1 | 3 | 0.25 | 0.25 |
| all_wave_successful_planned_ttft_p50_ms | 3 | -12877.5 | -12424.6 | 3 | 0.25 | 0.25 |
| all_wave_successful_planned_ttft_p90_ms | 3 | -27543.2 | -28172.8 | 3 | 0.25 | 0.25 |
| all_wave_successful_planned_ttft_p99_ms | 3 | -29137.5 | -29029.1 | 3 | 0.25 | 0.25 |
| all_wave_successful_tpot_p50_ms | 3 | 0.697261 | 0.717983 | 3 | 0.25 | 0.25 |
| all_wave_successful_tpot_p90_ms | 3 | 0.873088 | 0.890227 | 3 | 0.25 | 0.25 |
| all_wave_successful_tpot_p99_ms | 3 | 1.10577 | 0.965897 | 3 | 0.25 | 0.25 |
| arrival_cohort_completed_including_drain_per_window_second | 3 | 0 | 0 | 0 | 1 | 1 |
| completion_time_window_throughput_rps | 3 | 1.56759 | 1.55556 | 3 | 0.25 | 0.25 |
| primary_compliant_arrivals_including_drain_per_window_second | 3 | 24.2231 | 24.2333 | 3 | 0.25 | 0.25 |
| primary_joint_violation_fraction_actual_dispatch | 3 | -0.967987 | -0.971276 | 3 | 0.25 | 0.25 |

All deltas are comparison minus reference. Ratios and all request outcome counts remain in the JSON report. Failed/incomplete attempts are displayed and excluded only from complete-pair inference. Timing quantiles are descriptive all-wave successful measurements; component SLO rates and primary unknown usage are unavailable.
