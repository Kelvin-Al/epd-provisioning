# Retrospective encoder-reference diagnostic: all frozen-selected E2 points

This is explicitly post-run secondary analysis. Selection is only the strict frozen full-reference criterion `nE*muE < nPD*muPD`. The observed outcomes, queue samples and error signs are not inputs to selection. All12 classifications are recorded, selecting exactly all4 B1/B4×Mixed/Cold1:3 points. No selected point is discarded for bad prediction, PD queueing or any other result. No primary gate, source, forecast, coefficient, raw result or previous report is changed.

**Important negative qualification:** E waiting is positive at every fully contained primary sample in all four points, but each point has at least one PD role with nonzero sampled waiting. The clean PD-waiting-zero pattern is absent in all4. These are predicted E-reference-limited placements with bounded native throughput/queue observations, not a source-qualified proof of exclusively E-limited stationary capacity. Queue-reason/cause is not inferred.

| B / workload, all1:3 | Native primary points /60s | Native ready rps | Full reference rps | Full signed gap | GPU signed gap | Serial signed gap | Primary physical histogram |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| B1 / mixed_resolution_o8 | 743 | 12.383333 | 13.761475 | +11.129004% | +40.070637% | -34.171348% | {"1": 743} |
| B1 / cold_mmmu_o64 | 1328 | 22.133333 | 23.846864 | +7.741854% | +42.556426% | -36.893403% | {"1": 1327} |
| B4 / cold_mmmu_o64 | 1572 | 26.200000 | 25.246941 | -3.637629% | +30.557694% | -50.297511% | {"2": 785} |
| B4 / mixed_resolution_o8 | 860 | 14.333333 | 14.117423 | -1.506352% | +26.027844% | -45.491163% | {"2": 430} |

B1/Mixed full error is11.129004374%, and remains included. Four-point secondary absolute relative means are6.003709865% for full/classic/worker,34.803150310% for GPU inverse, and41.713356247% for serial inverse. All four denominators are observed positive and conservation-complete here. These four-point statistics are not substituted for the original12-cell response errors. Full/classic/worker references coincide, so the comparison does not establish full-component superiority over worker-only.

## Aggregate conservation and queue evidence

For B1/1:3, all3227 completed API/worker chains match3227 native output-ready points over the whole deployment; for B4/1:3, all3747 match3747 points. For the four selected complete service captures, API chains/native points are respectively1179/1179 (B1 Mixed),2024/2024 (B1 Cold),2375/2375 (B4 Cold),1348/1348 (B4 Mixed). Shared B4 worker ends support multiple logical image/API intervals. Matching checks feasibility of native points in same-API-PID `[worker_end,API_end]` intervals using the single-node monotonic clock. **It does not attach true request IDs to native points or prove a unique assignment.**

Every sampled role brackets its primary window. GET intervals must be entirely inside[15,75); each role has59 samples except B4/Mixed58. Maximum successive sample-start gap is about1.044s. The exact per-role means, maxima and positive-sample counts remain in diagnostic.json:

| B / workload | E positive samples / samples | E mean waiting | PD positive-sample counts (three roles) | PD waiting maxima |
| --- | ---: | ---: | --- | --- |
| B1 / mixed_resolution_o8 | 59/59 | 58.677966 | [7, 6, 9] | [2.0, 2.0, 2.0] |
| B1 / cold_mmmu_o64 | 59/59 | 37.372881 | [4, 0, 0] | [1.0, 0.0, 0.0] |
| B4 / cold_mmmu_o64 | 59/59 | 26.203390 | [5, 11, 10] | [1.0, 2.0, 2.0] |
| B4 / mixed_resolution_o8 | 58/58 | 53.258621 | [17, 7, 15] | [3.0, 2.0, 3.0] |

Neither positive E queues nor sparse/transient PD queues identify compute/bandwidth causality, a peak rate, continuous queue state or observer-off behavior. Native ready and SSE DONE are different endpoints; their finite-window counts need not equal. No full cache/physical/native revalidation of all other deployments is performed by this secondary helper. X−G remains non-CUDA enclosing-worker residual, not CPU thread busy; CUDA-event elapsed is not absolute GPU busy. B4 means a configured cap: the selected B4 points show actual size2 calls, not physical batch4.

## Primary results remain unchanged

All12 full response MAPE remains9.788163024%; B1 six-cell8.417791991%; B4 six-cell **11.158534057% (>10%)**. The four full choices match the four raw finite-response best splits, as do classic/worker/serial; original OLS and NNLS full forecasts are numerically equivalent within2e-13 and choose the same actions. The secondary analysis does not rescue a global/B4 error claim, prove NNLS superiority, erase low/zero SLO outcomes, or establish causal B4/B1 gains. Repeated earlier E2 inputs are not a new blind test.

Four pure CPU tests passed, including outcome-invariant selection, strict tie exclusion, B4 shared-worker interval feasibility, and conservative GET sampling. No GPU, transport, network, Git, publication or new hardware allocation occurred. All original sealed and post-seal reports remain unchanged. Scientific verdict remains **INCONCLUSIVE**.

Diagnostic SHA256:`4c981ae3aa87148d4f4285d1b7e90fe5428ccfb3649095a9830411c8d2f7e0cb`.
