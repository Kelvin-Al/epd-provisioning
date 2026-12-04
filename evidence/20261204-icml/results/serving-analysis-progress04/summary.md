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
| 4120404 | 1e3pd | completed | 23.7139 | 24.9972 | 8999 / 8999 | 0 / 0 / 0 / 0 | 23810.8 | 17.2081 | 0 |
| 4120404 | 2e2pd | completed | 24.9861 | 24.9972 | 0 / 8999 | 0 / 0 / 0 / 0 | 695.416 | 16.8299 | 0 |
| 4120405 | 1e3pd | completed | 23.9139 | 24.8444 | 8889 / 8944 | 0 / 0 / 0 / 0 | 15725.6 | 16.6407 | 0 |
| 4120405 | 2e2pd | missing | unavailable | unavailable | unavailable | unavailable | unavailable | unavailable | unavailable |
| 4120406 | 1e3pd | missing | unavailable | unavailable | unavailable | unavailable | unavailable | unavailable | unavailable |
| 4120406 | 2e2pd | missing | unavailable | unavailable | unavailable | unavailable | unavailable | unavailable | unavailable |

Complete identity-matched pairs: 4 / 6.

| Metric | Paired n | Mean delta | Median delta | Nonzero signs | Exact two-sided p | Minimum attainable p |
|---|---:|---:|---:|---:|---:|---:|
| all_wave_successful_actual_ttft_p50_ms | 4 | -13396.7 | -13689.8 | 4 | 0.125 | 0.125 |
| all_wave_successful_actual_ttft_p90_ms | 4 | -26436.5 | -26918.7 | 4 | 0.125 | 0.125 |
| all_wave_successful_actual_ttft_p99_ms | 4 | -27679.1 | -27546.6 | 4 | 0.125 | 0.125 |
| all_wave_successful_planned_ttft_p50_ms | 4 | -13397 | -13690.2 | 4 | 0.125 | 0.125 |
| all_wave_successful_planned_ttft_p90_ms | 4 | -26436.4 | -26918.4 | 4 | 0.125 | 0.125 |
| all_wave_successful_planned_ttft_p99_ms | 4 | -27679.3 | -27546.7 | 4 | 0.125 | 0.125 |
| all_wave_successful_tpot_p50_ms | 4 | 0.554735 | 0.679826 | 4 | 0.125 | 0.125 |
| all_wave_successful_tpot_p90_ms | 4 | 0.560278 | 0.7452 | 4 | 0.625 | 0.125 |
| all_wave_successful_tpot_p99_ms | 4 | 0.715179 | 0.956672 | 4 | 0.625 | 0.125 |
| arrival_cohort_completed_including_drain_per_window_second | 4 | 0 | 0 | 0 | 1 | 1 |
| completion_time_window_throughput_rps | 4 | 1.49375 | 1.47222 | 4 | 0.125 | 0.125 |
| primary_compliant_arrivals_including_drain_per_window_second | 4 | 24.4167 | 24.5611 | 4 | 0.125 | 0.125 |
| primary_joint_violation_fraction_actual_dispatch | 4 | -0.97599 | -0.981872 | 4 | 0.125 | 0.125 |

All deltas are comparison minus reference. Ratios and all request outcome counts remain in the JSON report. Failed/incomplete attempts are displayed and excluded only from complete-pair inference. Timing quantiles are descriptive all-wave successful measurements; component SLO rates and primary unknown usage are unavailable.
