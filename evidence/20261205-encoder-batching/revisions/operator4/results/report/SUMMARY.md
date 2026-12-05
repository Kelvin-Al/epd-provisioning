# Encoder batching descriptive comparison

Protocol: single scale (4096-token target, requiring actual-token validation), one JPEG per group, instrumented E on / PD off. B1 and B4 are **separately calibrated** when performed; no B1→B4 zero-calibration extrapolation is claimed.

Primary rates use [30,210) / 180 s. Frozen audited-lane ceilings are conditional necessary bounds; GPU-elapsed and isolated-serial inverses are diagnostics, not service/SLO point forecasts.

Frozen forecast bindings: INCONCLUSIVE.

| Planned order / case | Profile qualification | E API return rps (reported) | SSE success DONE rps (reported) | Frozen audited-lane ceiling rps | Primary call histogram |
| --- | --- | ---: | ---: | ---: | --- |
| 1 / pair1-B1 | NOT_RUN | — | — | 10.4925 | — |
| 2 / pair1-B4 | NOT_RUN | — | — | 10.6294 | — |
| 3 / pair2-B4 | NOT_RUN | — | — | 10.6294 | — |
| 4 / pair2-B1 | NOT_RUN | — | — | 10.4925 | — |

Numbers above remain reported diagnostics when qualification is INCONCLUSIVE or the row is unusable due to source/clock checks. Qualified columns, derived primary image histograms, all outcomes, source hashes and the GPU/serial frozen diagnostics are in `comparison.csv`. Missing data are not zero.

| Pair | Observation pairing | B4−B1 E API rps | B4/B1 E API | B4−B1 SSE rps | B4/B1 SSE |
| --- | --- | ---: | ---: | ---: | ---: |
| 1 | INCONCLUSIVE | — | — | — | — |
| 2 | INCONCLUSIVE | — | — | — | — |

The two deployment pairs follow deterministic ABBA order, not randomized request replicates. Mean/min/max across eligible pairs are descriptive, not confidence intervals:

- B4_minus_B1_encoder_API_return_rps: n=0, mean=—, range=[—, —].
- B4_over_B1_encoder_API_return_rps: n=0, mean=—, range=[—, —].
- B4_minus_B1_SSE_success_DONE_rps: n=0, mean=—, range=[—, —].
- B4_over_B1_SSE_success_DONE_rps: n=0, mean=—, range=[—, —].

Physical batch histograms count fully contained forward brackets and are separate from API/SSE completion cohorts. A B4 flag alone does not prove actual batching. No new gain gate, CI, p-value or best-case selection is introduced.

Real-service gain, production/off-mode generality and quality conclusions: **INCONCLUSIVE**.
