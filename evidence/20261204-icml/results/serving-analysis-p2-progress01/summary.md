# Paired deployment observations

Campaign verdict: INCONCLUSIVE. Order is deterministic and alternating; p values are descriptive exact sign tests, without a victory threshold.

| Seed | Arm | Runner | Completion-time rps | Arrival-cohort completed / window s, including drain | Joint SLO violations / all primary arrivals | Primary failed / timeout / unfinished / not dispatched | All-wave successful TTFT p90 ms | All-wave successful TPOT p90 ms | Unknown usage, all-wave successes |
|---|---|---|---:|---:|---|---|---:|---:|---:|
| 7120401 | 1e3pd | completed | 23.4167 | 24.8778 | 4478 / 4478 | 0 / 0 / 0 / 0 | 19139.3 | 17.179 | 0 |
| 7120401 | 2e2pd | completed | 24.8444 | 24.8778 | 0 / 4478 | 0 / 0 / 0 / 0 | 370.526 | 17.3439 | 0 |
| 7120402 | 1e3pd | missing | unavailable | unavailable | unavailable | unavailable | unavailable | unavailable | unavailable |
| 7120402 | 2e2pd | missing | unavailable | unavailable | unavailable | unavailable | unavailable | unavailable | unavailable |

Complete identity-matched pairs: 1 / 2.

| Metric | Paired n | Mean delta | Median delta | Nonzero signs | Exact two-sided p | Minimum attainable p |
|---|---:|---:|---:|---:|---:|---:|
| all_wave_successful_actual_ttft_p50_ms | 1 | -12324.7 | -12324.7 | 1 | 1 | 1 |
| all_wave_successful_actual_ttft_p90_ms | 1 | -18768.8 | -18768.8 | 1 | 1 | 1 |
| all_wave_successful_actual_ttft_p99_ms | 1 | -19584.3 | -19584.3 | 1 | 1 | 1 |
| all_wave_successful_planned_ttft_p50_ms | 1 | -12324.5 | -12324.5 | 1 | 1 | 1 |
| all_wave_successful_planned_ttft_p90_ms | 1 | -18769 | -18769 | 1 | 1 | 1 |
| all_wave_successful_planned_ttft_p99_ms | 1 | -19584.3 | -19584.3 | 1 | 1 | 1 |
| all_wave_successful_tpot_p50_ms | 1 | 0.346665 | 0.346665 | 1 | 1 | 1 |
| all_wave_successful_tpot_p90_ms | 1 | 0.164918 | 0.164918 | 1 | 1 | 1 |
| all_wave_successful_tpot_p99_ms | 1 | 0.403002 | 0.403002 | 1 | 1 | 1 |
| arrival_cohort_completed_including_drain_per_window_second | 1 | 0 | 0 | 0 | 1 | 1 |
| completion_time_window_throughput_rps | 1 | 1.42778 | 1.42778 | 1 | 1 | 1 |
| primary_compliant_arrivals_including_drain_per_window_second | 1 | 24.8778 | 24.8778 | 1 | 1 | 1 |
| primary_joint_violation_fraction_actual_dispatch | 1 | -1 | -1 | 1 | 1 | 1 |

All deltas are comparison minus reference. Ratios and all request outcome counts remain in the JSON report. Failed/incomplete attempts are displayed and excluded only from complete-pair inference. Timing quantiles are descriptive all-wave successful measurements; component SLO rates and primary unknown usage are unavailable.
