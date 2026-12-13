# Post-seal comparison and bounded E3 secondary diagnostics

The independent raw review was sealed first (`51fd1db1...`); only then was the parent evaluation (`b11bbf26...`) read. All468 checked counts, full/primary DONE rates, all-planned cohort SLO fractions, available-observation type7 TTFT/TPOT distributions, manifest hashes, frozen recommendations and oracle/regret fields agree. All1732 overlapping source hashes agree. Independent all-cell response/uncapped MAPE replay also matches the parent for all six methods. This confirms arithmetic, not independent full native qualification or scientific PASS.

The complete primary result is retained: full lane, same-information classic and worker-only each have load-capped response **MAPE14.050576140530945%** over all12 cells; full lane uncapped-reference MAPE is25.05838125173054%. Full/classic/worker have identical chosen actions and hit **2/4** observed finite-response best placements. GPU-inverse response MAPE is14.985622875544896%; serial-inverse18.1059657289852%. Direct polynomial13.471248623306916% applies to just4 same-layout1:3 cells and has no split recommendation. This restricted denominator is not promoted to an all-placement advantage.

## Explicit post-run secondary diagnostic

The rule uses **frozen** full scores and frozen offered rates: `nE*muE < nPD*muPD` and `offered_rate > full_score`. Evaluating all12 cells selects exactly1:3/output64/high: frozen E reference29.57593035rps, PD aggregate reference44.55000000rps, offered rate32.67000000rps. This classification/diagnosis was requested post-run. It is not a new primary gate, an a-priori confirmation, or a reason to hide the other11 cells.

Across that deployment, all9678 completed E API/worker chains admit a same-API-PID feasible interval-to-native-point matching with all9678 output_ready points. Intervals are `[worker_span.end_ns, api_finished.time_ns]`. Native points have no request IDs: **existence does not establish true per-request binding or a unique assignment**. The single-node shared monotonic clock is assumed. The selected service has3357 completed E chains and3357 aggregate ready points over its complete capture, including drain.

The primary[20,100) native-point count is2205/80s = **27.56250000rps** (its independent SSE primary rate is27.575rps, a different completion boundary). Full[0,120) ready rate is27.41666667rps. Frozen E-reference signed relative gaps to the primary native-point rate are:

| Frozen reference | E rps | (reference-observed)/observed |
| --- | ---: | ---: |
| Full lane (also worker/classic here) | 29.57593035 | 7.30496274% |
| GPU inverse | 46.72682695 | 69.53043793% |
| Serial inverse | 14.10101125 | -48.83986849% |

This supports a bounded one-window comparison of declared E references. It does not establish a full-component advantage over worker-only, since those frozen references are identical here, and is not a second prospective experiment.

Conservative metrics samples require the entire GET interval to lie inside the primary window. All roles bracket the window and have78 such samples. Encoder waiting is positive in78/78, mean57.20512821, max67; each of three PD roles has waiting0 in78/78. Maximum successive sample-start gap is about1.0375s. Sampled zero is not continuous queue absence, a proof of unused compute bandwidth, a stationary peak or observer-off evidence.

## PD log corroboration

All9 parent-selected PD logs have matching original raw SHA and exact selected log substrings (3 calibration PD roles +6 heldout PD roles). Each prints **47.68GiB** of KV budget and token/context values1,469,098/32,768. These are allocation/log figures:47.68GiB is a printed rounded budget, not exact peak memory use or a compute/bandwidth causality proof. Actual cache residency/peak usage and causality are not inferred.

No original source, coefficients, gates, frozen predictions, inputs, sealed-v1 files or active E2 operator were modified. No GPU, SSH, network, auth, Git or publication operation was performed. Three synthetic matching tests, including500 randomized small cases against brute force, passed. Scientific verdict remains **INCONCLUSIVE**. Author relationship and original client-observer limits remain those stated in the sealed raw review.
