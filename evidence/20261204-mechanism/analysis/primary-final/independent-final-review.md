# Independent review of the complete controlled mechanism experiment

This note checks all twelve completed deployments, not an interim favorable subset. It contains no subjective paper score. The original PDF and previous PR were not modified. No remote operation, GPU execution, model fitting, or outcome-dependent input change was performed by this reviewer.

## Provenance and measurement qualification

The independent raw replay made **624 checks with zero discrepancies** against the captured event streams and reports. A separate work-transfer replay made **312 checks with zero discrepancies**; an independent arithmetic/provenance assembly made **1,011 checks with zero discrepancies**. These are audit checks, not experimental replicates. All twelve slots have complete captures and the repaired service-readiness/current-capture binding capabilities. Frozen A/B values and statuses were preserved. Both freezes predate the first validation deployment.

Across service admissions, the terminal records contain **49,537 successes and one `not_dispatched`**. The latter is retained in seed 9120401, P1; it is not a successful dispatch or a missing completed request. Isolated measurements contain 24 successful requests per deployment. Successful service output usage is eight tokens. Native-ready and SSE completion counts are separate: pooled over twelve different deployments, the full 300-second windows contain 49,192 native-ready and 49,154 SSE completions, while the fixed primary windows contain 29,557 and 29,559 respectively. These pooled counts describe capture accounting, not one deployment's throughput. After-drain admission-cohort successes do not replace fixed-window completion counts.

Native-ready events lack concurrent per-request identity. The replay independently checked conservation and feasible timing of aggregate ready points against completed worker/API chains, then counted the native-ready clock directly. It did not substitute API-return times for ready times or claim a unique concurrent request assignment. Isolated native-ready elapsed uses unique serial API containment; API-return and SSE elapsed remain distinct.

The original base checker FAIL is retained, together with an explicit composition for the actual frozen URL-only wire format. Composed consistency PASS does not erase the original result or establish attainable capacity. The scientific attainability verdict remains **INCONCLUSIVE**; the following comparisons are descriptive.

## Complete observations

All rates below use completion clocks within the fixed primary **[60,240) seconds / 180 seconds** of each 300-second, closed-loop concurrency-32 deployment. E denotes native encoder-output readiness. P is real redundant JPEG/RGB/SHA work in the native media executor; X places the same operation inside the logical E worker after physical forward; N adds no auxiliary work. Pool width is nominal executor capacity, not reserved CPU cores. All deployments use one E and three PD workers and a fixed eight-token output budget. See the captured RunSpecs for other runtime settings.

| Seed | Cell | E-ready rps | SSE rps | Isolated E-ready ms | Isolated API-return ms | Isolated SSE ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| 9120401 | N1 | 17.294444 | 17.294444 | 93.725723 | 93.874396 | 286.784848 |
| 9120401 | N4 | 17.244444 | 17.244444 | 93.684073 | 93.835464 | 284.453537 |
| 9120401 | P1 | 13.272222 | 13.272222 | 150.817064 | 150.981950 | 348.041544 |
| 9120401 | P4 | 17.044444 | 17.044444 | 152.350165 | 152.520245 | 346.289294 |
| 9120401 | X1 | 8.566667 | 8.566667 | 153.352999 | 153.497112 | 352.478901 |
| 9120401 | X4 | 8.633333 | 8.638889 | 153.178424 | 153.323632 | 347.003799 |
| 9120402 | N1 | 17.244444 | 17.238889 | 94.225752 | 94.401666 | 287.369161 |
| 9120402 | N4 | 17.138889 | 17.144444 | 94.204683 | 94.357011 | 286.498265 |
| 9120402 | P1 | 13.533333 | 13.533333 | 149.346001 | 149.510605 | 342.232328 |
| 9120402 | P4 | 17.011111 | 17.016667 | 150.589791 | 150.753844 | 349.089222 |
| 9120402 | X1 | 8.755556 | 8.755556 | 153.891431 | 154.048505 | 351.933478 |
| 9120402 | X4 | 8.466667 | 8.466667 | 156.085519 | 156.264464 | 349.825253 |

Resource placement provides useful information beyond isolated elapsed time in this construction. At pool width one, P versus X differs by −2.536/−4.545 ms in isolated native-ready elapsed across the two blocks, and by −4.437/−9.701 ms in SSE elapsed, while its E-ready completion rate is higher by 4.706/4.778 rps. At width four, P versus X differs by −0.828/−5.496 ms native-ready and −0.715/−0.736 ms SSE, while its rate is higher by 8.411/8.544 rps. No equivalence margin was registered: these elapsed differences are descriptive, not evidence of statistically equivalent latency.

| Seed | Pool4−pool1 N | Pool4−pool1 P | Pool4−pool1 X | (P4−P1)−(X4−X1) |
| --- | ---: | ---: | ---: | ---: |
| 9120401 | −0.050000 rps (−0.2891%) | +3.772222 rps (+28.4219%) | +0.066667 rps (+0.7782%) | +3.705556 rps |
| 9120402 | −0.105556 rps (−0.6121%) | +3.477778 rps (+25.6979%) | −0.288889 rps (−3.2995%) | +3.766667 rps |

P responds positively in both blocks; X changes sign and N is small and negative in both. This supports the limited explanation that the same knob has different effects under different resource ownership. It does not establish exact null effects for N/X, a generally optimal intervention, or a population-level production gain. The repetition unit is a fresh deployment within a seed block; there are **two complete blocks**, not thousands of independent request replicates. No p-values or request-level confidence intervals are reported.

## Frozen bounds, empirical forecasts, and negative results

Freeze A uses N-low calibration, standalone operation costs, and the declared placement/width metadata. Freeze B additionally uses condition-matched short profiles at three calibration anchors before fresh validation. B is not an unknown-intervention zero-shot test, and its agreement cannot retrospectively validate A's transfer assumptions.

| Cell | A component modeled bound rps | B component modeled bound rps |
| --- | ---: | ---: |
| N1 | 18.407849 | 18.407849 |
| N4 | 18.407849 | 17.757411 |
| P1 | 11.205747 | 13.656004 |
| P4 | 18.407849 | 18.425422 |
| X1 | 7.899289 | 8.784915 |
| X4 | 7.899289 | 8.918104 |

These are **modeled necessary resource constraints conditional on demand transfer and resource-graph assumptions**, not unconditional attainable-throughput point forecasts. Estimated or transferred demands can be wrong: notably A P1 is below the two observed rates by 15.570% and 17.199%; A X bounds are also below observation in both blocks. A's modeled P pool-response is 7.202101 rps, versus actual responses 3.772222/3.477778 rps. B's modeled response, 4.769418 rps, also exceeds both observations. B predicts a positive X bound difference, whereas the second observed X response is negative. A difference of necessary bounds is not itself a bound on actual capacity differences.

All six fixed methods are retained. The same-information classical operational-demand baseline is **exactly equal** to the component rule: maximum absolute numerical difference is zero for A and B. That is an equivalence, not an algorithmic win. The unrestricted trace basis is also retained; changing the fitted demand basis is distinct from changing the capacity law.

| Method | A mean absolute relative gap to E-ready | B mean absolute relative gap to E-ready | Meaning |
| --- | ---: | ---: | --- |
| Components | 9.0906% | 4.2913% | Descriptive modeled-bound gap |
| Classical trace, same basis | 9.0906% | 4.2913% | Exactly the same modeled bound |
| Trace, unrestricted basis | 9.2652% | 3.8819% | Descriptive modeled-bound gap |
| Simple X | 12.8830% | 9.7337% | Partial worker-only bound, omits other constraints |
| Direct saturation | Abstention | SSE point MARE 2.5360% | B has a condition-matched empirical SSE endpoint |
| Inverse isolated elapsed | Diagnostic only | Diagnostic only | No declared capacity point forecast |

The B direct-saturation mean signed relative SSE error is −2.3972% across twelve qualified deployments. This is scored against SSE, not native-ready. Bounds, partial bounds, diagnostics and abstentions have zero declared point-forecast slots and null point-MAPE. The 2.5360% empirical point error and the bound-gap percentages are different quantities and must not become one accuracy leaderboard. Earlier estimator comparisons in the previous campaign, where direct saturation and sometimes RF-X were better than components, remain valid negative evidence; this mechanism test does not supersede them.

## Standalone-to-in-path cost transfer

The standalone probe has 20 measured samples after five excluded warmups. Its wall and thread-CPU means multiplied by the fixed R3 are **72.269016 ms** and **72.276854 ms**. The service-path operation uses the same fixture, RGB digest, operation source and fixed repetition count; identical inputs and code do not imply equal runtime costs.

| Seed / cell | R3 operations in primary start cohort | Mean wall ms | Mean thread-CPU ms | Wall / standalone×3 |
| --- | ---: | ---: | ---: | ---: |
| 9120401 / P1 | 2,388 | 59.295698 | 56.335178 | 0.820486 |
| 9120401 / P4 | 3,067 | 65.023226 | 60.432320 | 0.899739 |
| 9120401 / X1 | 1,541 | 57.993451 | 57.994468 | 0.802466 |
| 9120401 / X4 | 1,555 | 57.177242 | 57.178576 | 0.791172 |
| 9120402 / P1 | 2,436 | 58.087594 | 55.271496 | 0.803769 |
| 9120402 / P4 | 3,062 | 64.798254 | 60.298687 | 0.896626 |
| 9120402 / X1 | 1,576 | 55.584047 | 55.586646 | 0.769127 |
| 9120402 / X4 | 1,524 | 59.147856 | 59.146960 | 0.818440 |

This exploratory cohort includes completed auxiliary operations starting within service [60,240), retaining their full operation duration. It is not a completion-throughput denominator. Full-sent and isolated distributions, status counts and invalid-work counts are retained in the JSON transfer artifact. N has zero auxiliary operations, not zero native CPU demand.

In-path mean wall costs are approximately 10.0–23.1% below the scaled standalone mean, and thread-CPU costs approximately 16.4–23.5% below it. This is a measured **transfer discrepancy**. Its cause is unidentified; no CPU-frequency/cache explanation or unique attribution of all capacity gaps follows. A was not refitted using validation costs. The discrepancy is a limitation of baseline-only quantitative transfer rather than a reason to replace A with B after seeing outcomes.

## Scientific and manuscript boundaries

The useful increment is an auditable serving-specific mapping of nested GPU time, held logical worker ownership, shared native media executors and fixed input identities into conditional resource constraints, supported by a controlled placement×width intervention. Operational bottleneck analysis, tracing/critical paths and causal profiling already have relevant explanatory capabilities. The study does not establish a new maximum-load law or a general inability of prior tools to explain parallel programs. A fair same-information trace baseline must remain in the manuscript.

The probe performs real work rather than sleeping, but it is redundant controlled work. The optional native-only high-source-pixel extension produced **no measurements**. Therefore the main result does not establish that natural production bottlenecks or real-image gains behave identically. H/proxy/PD bottlenecks, shared CPU capacity, scheduler effects and unmodeled memory resources remain possible limits on attainability. There is one model/runtime/hardware allocation, fixed output length, and two seed blocks; no cross-model or general workload-distribution result follows.

The original manuscript already treats forecasting as supplied input, dynamic controller handoff as future work, hysteresis as conditional analysis, and answer quality separately from performance. It also distinguishes highest tested compliant load rungs from exact stationary boundaries. The added evidence should strengthen mechanism and measurement arguments without alleging that these already-disclosed scope limits were missing. It does not validate an online controller, forecast accuracy, answer quality, or a long-term SLO guarantee. Full ModServe/EPD-Serve systems were not reproduced, and restricted two-pool allocation equivalence to prior formulations remains a novelty consideration. Earlier P0 recalibration and fixed-split service studies have different configurations and must not be presented as one newly fitted end-to-end deployment pipeline.

## Closure and optional NOT_RUN

All twelve main deployments and their process/GPU cleanup completed at **08:57:53 UTC**. The retained main allocation was explicitly released at **08:59:54 UTC**; its scheduler `CANCELLED` state does not mean scientific measurements were interrupted. The captured ledger charges 6,756 seconds×4 GPUs = 7.506667 reserved GPU-hours for the main allocation.

The optional natural allocation failed after one second before allocation metadata output, SIF hashing, preflight, calibration or inference. A combined host-metadata guard rejected execution, but its individual predicate values were not logged: the specific failing subcondition is **unknown**. All four optional scientific slots are **NOT_RUN**; no measurements/predictions or retry occurred. Its charged four GPU-seconds are retained. Total reserved cost for this new grant is **7.507778 GPU-hours**, below its separate 12 GPU-hour cap; all known allocations are terminal and task markers absent. The previous completed grant is accounted separately.

The closure integrity report records 40 unchanged source/model/SIF leaves. This reviewer checked its SHA and internal consistency locally, not a fresh remote rehash of large model/SIF files. Optional NOT_RUN neither supplies performance evidence nor invalidates the completed main twelve-arm study.

## Source bindings

Paths below are logical package-relative labels. The raw captures were read locally; publication staging is separate from this review. Full individual raw-source hashes and all arithmetic checks are in the JSON files.

| Source | SHA256 |
| --- | --- |
| `comparison-v2.json` | `d86e1d7a957c046b966c89b78de2132946347ae03d5c7171ec9bd6fce37046ea` |
| `independent-raw12.json` | `1ee823c57528bc7c70df97c8733cdfd98af806bf2149b011723d76caec03536c` |
| `transfer/independent-interpretation.json` | `e1ce1828215d320f6d6c1f963225da2c6a09bbb0dcf5c248743b8482a4f5a076` |
| `freeze-A.json` | `3ff4e7ac7bc3ed067b085b72ad12c3e7c949b98bae0610cd67ed3b226c9457a9` |
| `freeze-B.json` | `b23c4a3fee79eaf259c765adb1f78e0a0c77271f30de2e98edb78fb70ce5b44b` |
| `closure/resource-ledger-final.json` | `5ceb252c60fc77d93924d6d4df30b8cfc4ff22b8d46f6c5f37fe388843c51ad3` |
| `closure/main-release-record.json` | `5b3c82f21ff72b5e872e44f9f7ea353e960a032be84e2318dc025d47a0f23491` |
| `closure/natural/outcome.json` | `0d28e9cc552645c5c57ecb2f5e21a364805765379e0ab5e567f92ced8a412c90` |
| `closure/post-integrity.json` | `823ff31d47ccbffda3425d0528c062341e21bb2e3f378175963ab423dd9896f1` |

`independent-final-review.json` binds these sources and the three independent analysis programs. Its scientific campaign verdict is INCONCLUSIVE on unconditional attainability; consistent event arithmetic is not a universal systems-performance PASS.
