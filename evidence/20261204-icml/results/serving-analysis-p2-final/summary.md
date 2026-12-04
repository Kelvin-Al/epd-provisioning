# Paired deployment observations

Campaign verdict: INCONCLUSIVE. Order is deterministic and alternating; p values are descriptive exact sign tests, without a victory threshold.

| Seed | Arm | Runner | Completion-time rps | Arrival-cohort completed / window s, including drain | Joint SLO violations / all primary arrivals | Primary failed / timeout / unfinished / not dispatched | All-wave successful TTFT p90 ms | All-wave successful TPOT p90 ms | Unknown usage, all-wave successes |
|---|---|---|---:|---:|---|---|---:|---:|---:|
| 7120401 | 1e3pd | completed | 23.4167 | 24.8778 | 4478 / 4478 | 0 / 0 / 0 / 0 | 19139.3 | 17.179 | 0 |
| 7120401 | 2e2pd | completed | 24.8444 | 24.8778 | 0 / 4478 | 0 / 0 / 0 / 0 | 370.526 | 17.3439 | 0 |
| 7120402 | 1e3pd | completed | 23.9056 | 24.9389 | 3934 / 4489 | 0 / 0 / 0 / 0 | 9470.66 | 16.8668 | 0 |
| 7120402 | 2e2pd | completed | 24.85 | 24.9389 | 0 / 4489 | 0 / 0 / 0 / 0 | 420.069 | 17.7063 | 0 |

Complete identity-matched pairs: 2 / 2.

| Metric | Paired n | Mean delta | Median delta | Nonzero signs | Exact two-sided p | Minimum attainable p |
|---|---:|---:|---:|---:|---:|---:|
| all_wave_successful_actual_ttft_p50_ms | 2 | -8987.74 | -8987.74 | 2 | 0.5 | 0.5 |
| all_wave_successful_actual_ttft_p90_ms | 2 | -13909.7 | -13909.7 | 2 | 0.5 | 0.5 |
| all_wave_successful_actual_ttft_p99_ms | 2 | -14764.7 | -14764.7 | 2 | 0.5 | 0.5 |
| all_wave_successful_planned_ttft_p50_ms | 2 | -8987.76 | -8987.76 | 2 | 0.5 | 0.5 |
| all_wave_successful_planned_ttft_p90_ms | 2 | -13909.6 | -13909.6 | 2 | 0.5 | 0.5 |
| all_wave_successful_planned_ttft_p99_ms | 2 | -14764.3 | -14764.3 | 2 | 0.5 | 0.5 |
| all_wave_successful_tpot_p50_ms | 2 | 0.464635 | 0.464635 | 2 | 0.5 | 0.5 |
| all_wave_successful_tpot_p90_ms | 2 | 0.502202 | 0.502202 | 2 | 0.5 | 0.5 |
| all_wave_successful_tpot_p99_ms | 2 | 0.60852 | 0.60852 | 2 | 0.5 | 0.5 |
| arrival_cohort_completed_including_drain_per_window_second | 2 | 0 | 0 | 0 | 1 | 1 |
| completion_time_window_throughput_rps | 2 | 1.18611 | 1.18611 | 2 | 0.5 | 0.5 |
| primary_compliant_arrivals_including_drain_per_window_second | 2 | 23.3667 | 23.3667 | 2 | 0.5 | 0.5 |
| primary_joint_violation_fraction_actual_dispatch | 2 | -0.938182 | -0.938182 | 2 | 0.5 | 0.5 |

All deltas are comparison minus reference. Ratios and all request outcome counts remain in the JSON report. Failed/incomplete attempts are displayed and excluded only from complete-pair inference. Timing quantiles are descriptive all-wave successful measurements; component SLO rates and primary unknown usage are unavailable.
