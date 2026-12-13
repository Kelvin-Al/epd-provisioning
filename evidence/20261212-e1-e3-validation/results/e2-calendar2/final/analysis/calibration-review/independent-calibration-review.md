# E2 closed calibration recheck

The frozen forecast remains `ABSTAIN_or_partial`. The 584 independent aggregate arithmetic and identity comparisons match. This is a source/CPU arithmetic result; runtime capacity and scientific claims remain `INCONCLUSIVE`.

The input is the closed 27-file calibration/forecast capture plus its receipt (28 files, 2,532,534 bytes). The forecast SHA is `fa8f682312fd94bc4c059b039686554ef1157124eec74faa3903d249b14f8aa1`. Its marker records source commit `050c6a81f8c4bf1053d9ec1aec11756c92df982b`, freeze time `2026-12-13T01:57:28.616380+00:00`, and zero heldout deployments started. Public ACK ordering was reported separately by the operator; this small capture does not contain that external ACK proof.

## B4 qualification gap

Only `B4/V7744/serial.json` has `calibration_fit_eligible=false`. Its sole missing item is `missing_bracketed_role_metric_coverage`: encoder-1 and PD-1/2/3 each have 76 central metric samples and `brackets_primary=false`. All 24 offers were dispatched and finished with strict fixed-output success; 24 single-image forwards, cache chains and aggregate native-ready points are complete. There are zero failed physical calls, unknown usages or generation deviations.

The configured serial safety window is 120 seconds, while the actual 24-request client capture ended after 17.358512436 seconds. The reducer's queue-summary function nevertheless checks bracketing of the configured primary interval. The other nine serial reports have bracketing coverage with 115–117 central samples; their queue summaries can therefore contain adjacent calibration activity and do not describe only the short serial run. The reduced summaries do not retain exact first/last scrape timestamps, so this review cannot prove which side of the final bracket is missing or independently locate the collection endpoint.

All five B4 backlog reports remain source-qualified and fit-eligible. Their actual primary-window batches demonstrate multiple distinct requests; maximum full-capture batch size is 2 or 3, not merely a requested flag. The frozen rule requires a qualified serial/backlog pair at every anchor and forbids partial fitting. Consequently the one serial gap correctly leaves `fit_models.B4={}` and all B4 method forecasts abstaining. Qualified backlog data does not override that rule.

| V | Full physical-call histogram (size: count) | Encoded images | Primary contained-call histogram |
| --- | --- | ---: | --- |
| 1 | 1:905, 3:904 | 3617 | 1:675, 3:675 |
| 100 | 1:838, 3:837 | 3349 | 1:624, 3:625 |
| 1600 | 1:2, 2:535 | 1072 | 2:382 |
| 4096 | 1:2, 2:234, 3:1 | 473 | 2:157 |
| 7744 | 1:66, 2:1, 3:65 | 263 | 1:39, 3:39 |

The call/image histogram sums, CUDA unique-forward counts and once-per-image divisions all agree. Resource arithmetic independently matches summed per-thread interval unions divided by physical capacity and encoded image count: media capacity 4, processor and worker capacity 1. CUDA elapsed is nested within worker ownership, is not added to worker_X, and is not absolute GPU-busy time. Native-ready points, SSE DONE points, offered cohorts and fully contained physical calls have different boundary definitions; their window counts need not be identical.

## B1 mixed-workload abstention

Independent equal-anchor least-squares replay matches all six B1 models; the largest scaled-coefficient discrepancy is `9.947598300641403e-14` (floating-point arithmetic). The media model is:

`M(V) = -0.5578076042400248 + 0.0025922354909829865 * V` milliseconds per image.

Its zero crossing is V=215.1840009059138. At the frozen mixed targets V=196,2304,6084 it predicts respectively **-0.049729448007359456**, **5.414702966984776**, and **15.213353122900465** ms. Although their average is positive, the frozen expectation requires every target prediction to be positive. Therefore mixed `full_lane` and `same_information_classic` both correctly abstain with `nonpositive_lane_prediction_no_clip_or_refit`. The X, GPU and serial diagnostics retain their separate conditional forecasts; they do not fill the missing media lane. Cold-MMMU full/classic forecasts retain the identical 2:2 recommendation, whereas the GPU-only diagnostic recommends 1:3. These are conditional predictions, not observed heldout performance.

No clipping, anchor deletion, positive-constrained replacement, partial B4 fit or revised recommendation was performed. Any future alternative estimator would require a separate prospective freeze.

## Single-PD references and scope

C64 remains the only primary reference: output8 has 230 primary completions /20s = 11.5 rps; output64 has 304/20s = 15.2 rps. Both retain total30s, primary[10,30), and all warm/drain outcomes. C32 sensitivity values are respectively 11.85 and 15.35 rps and were not substituted for C64. Warm + primary + drain completions sum exactly to all strict successes at each level. These finite references do not establish peak capacity, Eq17, stationarity or an SLO-safe rate.

Across the twenty encoder profile reports, all 14,562 actual offers were dispatched and recorded as strict successes. Reserved closed-loop tail slots are not actual offered requests. This does not erase the final serial metric-coverage gap.

The available artifacts are reduced reports. Original events, metric sample timestamps, batch member identities and resource spans are hash-referenced but absent; those raw-source qualifications cannot be independently replayed here. The auditor authored related client, pool and single-PD slices, so this is an independent arithmetic recheck of reducer/forecaster outputs, not external scientific certification. No heldout outcomes, network, GPU, Git or transport configuration were accessed. Original source, inputs, forecasts, gates and abstentions were unchanged.

The first scratch run compared a list of directly recomputed inverse responses with exact list equality and flagged one ordinary floating-point rounding difference. That preview is retained in `preview-exact-list-comparison.json`. The final helper applies its existing numeric tolerance to each list element; all 584 comparisons match. This comparison repair changes no measurement qualification, forecast or scientific threshold.

Machine-readable sources, every checked artifact SHA, all profiles, fit replay and forecast replay are in `independent-calibration-review.json`; executable arithmetic is in `recheck_calibration.py`.
