# Completed primary mechanism study

Scientific campaign verdict: **INCONCLUSIVE**. All twelve planned deployments completed in two seed/deployment blocks on one allocation. Source/trace/wire-composition consistency and process/GPU cleanup qualified; this is separate from a scientific performance verdict.

The controlled probe places identical real CPU work either in the native media pool (P) or in the encoder logical worker hold (X); N has no added work. Pool sizes1/4 use the same 1E+3PD four-GPU layout. This isolates resource ownership under source-qualified instrumentation. It does not establish API-only identification of an entirely opaque implementation.

| Case | Block1 E-ready rps | Block2 E-ready rps | Block1 isolated E-ready ms | Block2 isolated E-ready ms |
|---|---:|---:|---:|---:|
| N1 | 17.294444 | 17.244444 | 93.725723 | 94.225752 |
| N4 | 17.244444 | 17.138889 | 93.684073 | 94.204683 |
| P1 | 13.272222 | 13.533333 | 150.817064 | 149.346001 |
| P4 | 17.044444 | 17.011111 | 152.350165 | 150.589791 |
| X1 | 8.566667 | 8.755556 | 153.352999 | 153.891431 |
| X4 | 8.633333 | 8.466667 | 153.178424 | 156.085519 |

Rates use actual native encoder-ready completion boundaries in the fixed primary [60,240)180-second window. Full300-second and independent SSE completion windows, admission/drain cohorts, every terminal status including not_dispatched, resource ownership and native aggregate matching are retained in the underlying reports. Isolated requests and service completions have separate clocks. Two blocks are not independent request-level replication; no p-value or equivalence margin is asserted.

| Pool1 to4 intervention | Block1 rate change | Block2 rate change |
|---|---:|---:|
| N | -0.2891% | -0.6121% |
| P | +28.4219% | +25.6979% |
| X | +0.7782% | -3.2995% |

Freeze A was fixed using only native N1 baseline and independent unit-work timing before intervention measurements. Its numeric transfer error remains a negative result. Freeze B used the six common short calibration profiles before fresh validation. It is a conditional profile transfer, not a zero-shot unknown-intervention forecast. The component and classic operational trace rules on the same information are algebraically identical; the experiment establishes no new bottleneck-law formula.

Component and simple-X numbers are modeled necessary constraints on the declared resource graph, conditional on cost transfer. Bound tightness is reported separately from attainable point prediction. Simple-X omits frontend constraints; A direct-saturation abstains. B direct-saturation is an SSE empirical forecast and is evaluated against SSE, not encoder-ready counts. Unknown shared CPU, PD, proxy and memory constraints can limit attainment.

The mechanism evidence supports exposing resource ownership and interpreting a pool intervention under this workload. It does not establish universal superiority over saturation/regression baselines, numerical counterfactual accuracy, quality preservation, observer-free overhead, stationarity, or production capacity. Synthetic perturbations, small replication, one allocation and instrumented boundaries limit external validity. The separately frozen optional natural-input study is reported separately, including NOT_RUN or failed qualification if applicable.

All original frozen checker FAILs caused by request-URL reconstruction mismatch are retained. The versioned supplement only replaces that check after verifying the literal executed client and frozen images; the other twenty original checks must qualify. No scientific gate, input, measurement window, model or predictor was changed after unsealing.
