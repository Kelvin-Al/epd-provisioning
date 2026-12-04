# Paired deployment observations

Campaign verdict: INCONCLUSIVE. Order is deterministic and alternating; p values are descriptive exact sign tests, without a victory threshold.

| Seed | Arm | Runner | Completion-time rps | Arrival-cohort completed / window s, including drain | Joint SLO violations / all primary arrivals | Primary failed / timeout / unfinished / not dispatched | All-wave successful TTFT p90 ms | All-wave successful TPOT p90 ms | Unknown usage, all-wave successes |
|---|---|---|---:|---:|---|---|---:|---:|---:|
| 4120401 | 1e3pd | completed | 23.3111 | 25.0444 | 8791 / 9016 | 0 / 0 / 0 / 0 | 29872.9 | 16.9945 | 0 |
| 4120401 | 2e2pd | completed | 25.0694 | 25.0444 | 314 / 9016 | 0 / 0 / 0 / 0 | 1079.7 | 17.5947 | 0 |
| 4120402 | 1e3pd | missing | unavailable | unavailable | unavailable | unavailable | unavailable | unavailable | unavailable |
| 4120402 | 2e2pd | missing | unavailable | unavailable | unavailable | unavailable | unavailable | unavailable | unavailable |
| 4120403 | 1e3pd | missing | unavailable | unavailable | unavailable | unavailable | unavailable | unavailable | unavailable |
| 4120403 | 2e2pd | missing | unavailable | unavailable | unavailable | unavailable | unavailable | unavailable | unavailable |
| 4120404 | 1e3pd | missing | unavailable | unavailable | unavailable | unavailable | unavailable | unavailable | unavailable |
| 4120404 | 2e2pd | missing | unavailable | unavailable | unavailable | unavailable | unavailable | unavailable | unavailable |
| 4120405 | 1e3pd | missing | unavailable | unavailable | unavailable | unavailable | unavailable | unavailable | unavailable |
| 4120405 | 2e2pd | missing | unavailable | unavailable | unavailable | unavailable | unavailable | unavailable | unavailable |
| 4120406 | 1e3pd | missing | unavailable | unavailable | unavailable | unavailable | unavailable | unavailable | unavailable |
| 4120406 | 2e2pd | missing | unavailable | unavailable | unavailable | unavailable | unavailable | unavailable | unavailable |

Complete identity-matched pairs: 1 / 6.

| Metric | Paired n | Mean delta | Median delta | Nonzero signs | Exact two-sided p | Minimum attainable p |
|---|---:|---:|---:|---:|---:|---:|
| all_wave_successful_actual_ttft_p50_ms | 1 | -8938.57 | -8938.57 | 1 | 1 | 1 |
| all_wave_successful_actual_ttft_p90_ms | 1 | -28793.2 | -28793.2 | 1 | 1 | 1 |
| all_wave_successful_actual_ttft_p99_ms | 1 | -32318.7 | -32318.7 | 1 | 1 | 1 |
| all_wave_successful_planned_ttft_p50_ms | 1 | -8938.86 | -8938.86 | 1 | 1 | 1 |
| all_wave_successful_planned_ttft_p90_ms | 1 | -28792.9 | -28792.9 | 1 | 1 | 1 |
| all_wave_successful_planned_ttft_p99_ms | 1 | -32318.9 | -32318.9 | 1 | 1 | 1 |
| all_wave_successful_tpot_p50_ms | 1 | 0.641668 | 0.641668 | 1 | 1 | 1 |
| all_wave_successful_tpot_p90_ms | 1 | 0.600172 | 0.600172 | 1 | 1 | 1 |
| all_wave_successful_tpot_p99_ms | 1 | 0.947447 | 0.947447 | 1 | 1 | 1 |
| arrival_cohort_completed_including_drain_per_window_second | 1 | 0 | 0 | 0 | 1 | 1 |
| completion_time_window_throughput_rps | 1 | 1.75833 | 1.75833 | 1 | 1 | 1 |
| primary_compliant_arrivals_including_drain_per_window_second | 1 | 23.5472 | 23.5472 | 1 | 1 | 1 |
| primary_joint_violation_fraction_actual_dispatch | 1 | -0.940217 | -0.940217 | 1 | 1 | 1 |

All deltas are comparison minus reference. Ratios and all request outcome counts remain in the JSON report. Failed/incomplete attempts are displayed and excluded only from complete-pair inference. Timing quantiles are descriptive all-wave successful measurements; component SLO rates and primary unknown usage are unavailable.
