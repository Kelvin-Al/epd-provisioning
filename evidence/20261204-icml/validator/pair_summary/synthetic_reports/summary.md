# Paired deployment observations

Campaign verdict: INCONCLUSIVE. Order is deterministic and alternating; p values are descriptive exact sign tests, without a victory threshold.

| Seed | Arm | Runner | Completion-time rps | Arrival-cohort completed / window s, including drain | Joint SLO violations / all primary arrivals | Primary failed / timeout / unfinished / not dispatched | All-wave successful TTFT p90 ms | All-wave successful TPOT p90 ms | Unknown usage, all-wave successes |
|---|---|---|---:|---:|---|---|---:|---:|---:|
| 101 | 1e3pd | completed | 20 | 1 | 40 / 400 | 40 / 0 / 0 / 0 | 200 | 200 | 3 |
| 101 | 2e2pd | completed | 21 | 1 | 40 / 400 | 40 / 0 / 0 / 0 | 200 | 200 | 3 |
| 102 | 1e3pd | completed | 20 | 1 | 40 / 400 | 40 / 0 / 0 / 0 | 200 | 200 | 3 |
| 102 | 2e2pd | completed | 22 | 1 | 40 / 400 | 40 / 0 / 0 / 0 | 200 | 200 | 3 |
| 103 | 1e3pd | completed | 20 | 1 | 40 / 400 | 40 / 0 / 0 / 0 | 200 | 200 | 3 |
| 103 | 2e2pd | completed | 23 | 1 | 40 / 400 | 40 / 0 / 0 / 0 | 200 | 200 | 3 |
| 104 | 1e3pd | completed | 20 | 1 | 40 / 400 | 40 / 0 / 0 / 0 | 200 | 200 | 3 |
| 104 | 2e2pd | completed | 24 | 1 | 40 / 400 | 40 / 0 / 0 / 0 | 200 | 200 | 3 |
| 105 | 1e3pd | completed | 20 | 1 | 40 / 400 | 40 / 0 / 0 / 0 | 200 | 200 | 3 |
| 105 | 2e2pd | completed | 25 | 1 | 40 / 400 | 40 / 0 / 0 / 0 | 200 | 200 | 3 |
| 106 | 1e3pd | completed | 20 | 1 | 40 / 400 | 40 / 0 / 0 / 0 | 200 | 200 | 3 |
| 106 | 2e2pd | completed | 26 | 1 | 40 / 400 | 40 / 0 / 0 / 0 | 200 | 200 | 3 |

Complete identity-matched pairs: 6 / 6.

| Metric | Paired n | Mean delta | Median delta | Nonzero signs | Exact two-sided p | Minimum attainable p |
|---|---:|---:|---:|---:|---:|---:|
| all_wave_successful_actual_ttft_p50_ms | 6 | 0 | 0 | 0 | 1 | 1 |
| all_wave_successful_actual_ttft_p90_ms | 6 | 0 | 0 | 0 | 1 | 1 |
| all_wave_successful_actual_ttft_p99_ms | 6 | 0 | 0 | 0 | 1 | 1 |
| all_wave_successful_planned_ttft_p50_ms | 6 | 0 | 0 | 0 | 1 | 1 |
| all_wave_successful_planned_ttft_p90_ms | 6 | 0 | 0 | 0 | 1 | 1 |
| all_wave_successful_planned_ttft_p99_ms | 6 | 0 | 0 | 0 | 1 | 1 |
| all_wave_successful_tpot_p50_ms | 6 | 0 | 0 | 0 | 1 | 1 |
| all_wave_successful_tpot_p90_ms | 6 | 0 | 0 | 0 | 1 | 1 |
| all_wave_successful_tpot_p99_ms | 6 | 0 | 0 | 0 | 1 | 1 |
| arrival_cohort_completed_including_drain_per_window_second | 6 | 0 | 0 | 0 | 1 | 1 |
| completion_time_window_throughput_rps | 6 | 3.5 | 3.5 | 6 | 0.03125 | 0.03125 |
| primary_compliant_arrivals_including_drain_per_window_second | 6 | 0 | 0 | 0 | 1 | 1 |
| primary_joint_violation_fraction_actual_dispatch | 6 | 0 | 0 | 0 | 1 | 1 |

All deltas are comparison minus reference. Ratios and all request outcome counts remain in the JSON report. Failed/incomplete attempts are displayed and excluded only from complete-pair inference. Timing quantiles are descriptive all-wave successful measurements; component SLO rates and primary unknown usage are unavailable.
