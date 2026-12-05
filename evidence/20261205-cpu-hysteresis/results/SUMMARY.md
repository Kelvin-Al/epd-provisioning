# Offline replay results

All values below are modeled window-local completion opportunity, not measured completed requests or SLO gains. Means and ranges span all 32 synthetic seeds; they are not hardware confidence intervals. W=7200s and T=450s unless indicated. Downtime is assumed. Main initial splits are 2:2 / 2:6.

| Platform / family | Switches no-hyst → Eq.4 | Assumed downtime saved (min) | Eq.4 modeled volume gain vs no-hyst | Eq.4 vs best supported fixed |
| --- | ---: | ---: | ---: | ---: |
| p4 / boundary_forecast_jitter | 24.00 → 0.00 | 180.00 | +12.786% | +0.000% |
| p4 / boundary_noise_002 | 24.00 → 0.00 | 180.00 | +12.786% | +0.000% |
| p4 / boundary_noise_025 | 24.00 → 24.00 | 0.00 | +0.000% | -11.336% |
| p4 / low_arrival | 0.00 → 0.00 | 0.00 | +0.000% | +0.000% |
| p4 / misleading_forecasts | 1.00 → 1.00 | 0.00 | +0.000% | -11.083% |
| p4 / persistent_state_changes | 3.00 → 3.00 | 0.00 | +0.000% | +7.465% |
| p4 / stable_forecasts | 0.00 → 0.00 | 0.00 | +0.000% | +0.000% |
| p8 / boundary_forecast_stress | 23.00 → 0.00 | 172.50 | +14.183% | +0.000% |
| p8 / boundary_noise_002 | 23.00 → 0.00 | 172.50 | +14.183% | +0.000% |
| p8 / boundary_noise_025 | 23.00 → 23.00 | 0.00 | +0.000% | -12.421% |
| p8 / low_arrival | 0.00 → 0.00 | 0.00 | +0.000% | +0.000% |
| p8 / misleading_forecasts | 1.00 → 1.00 | 0.00 | +0.000% | -13.946% |
| p8 / stable_forecasts | 0.00 → 0.00 | 0.00 | +0.000% | +0.000% |

## Mirrored initialization (same traces, W/T)

| Platform / family | Eq.4 gain vs no-hyst | Eq.4 vs best supported fixed |
| --- | ---: | ---: |
| p4 / boundary_forecast_jitter | +0.285% | -10.618% |
| p4 / boundary_noise_002 | +0.285% | -10.618% |
| p4 / boundary_noise_025 | +0.000% | -10.872% |
| p4 / low_arrival | +0.000% | +0.000% |
| p4 / misleading_forecasts | +0.000% | -10.618% |
| p4 / persistent_state_changes | +0.000% | +6.727% |
| p4 / stable_forecasts | +0.000% | +0.000% |
| p8 / boundary_forecast_stress | -1.190% | -13.496% |
| p8 / boundary_noise_002 | -1.190% | -13.496% |
| p8 / boundary_noise_025 | +0.000% | -12.454% |
| p8 / low_arrival | +0.000% | +0.000% |
| p8 / misleading_forecasts | +0.000% | -13.496% |
| p8 / stable_forecasts | +0.000% | +0.000% |

Full signed results for all seeds, both initializations, zero cost, W<=T and the W/T grid are in [aggregate.csv](aggregate.csv) and [summaries/](replay/summaries/). No unfavorable family, seed or sensitivity is removed.

The positive boundary case combines restart avoidance with spending more time in the response-favored incumbent; it does not isolate downtime alone. Mirrored initialization tests this dependence. The low-arrival case is an arrival-limited fluid assumption, not new low-load measurement. Persistent traces assume state-informed forecasts. The 8-GPU inputs are reported-only with an assumed common working point.

Real-service performance / publication-strength validation: **INCONCLUSIVE**.
