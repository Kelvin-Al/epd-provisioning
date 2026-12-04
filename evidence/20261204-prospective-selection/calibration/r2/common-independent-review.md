# Independent r2 common-calibration replay

The scoped arithmetic/identity review is **PASS**: 36,011 checks, zero mismatches. The scientific campaign remains **INCONCLUSIVE**. This author-team reviewer did not author the predictor, reducer or input generator. The replay imports none of the campaign client, auditor or predictor; it uses an independent endpoint sweep for resource unions and independent compact-SSE milestone arithmetic. The reviewer authored the upstream client/auditor, so this note does not claim their implementation is independently certified. Root separately replays all eight upstream audit reports.

Both workloads have exactly 24 successful strict-serial requests covering 16 calibration entities: eight appear once and eight twice. Repeats are averaged within each entity before equal averaging across all 16. Every independently recomputed sample and resource mean matches the frozen common profile exactly (maximum delta 0 ms). Actual native visual tokens are positive, at most 1600, and consistent for the same entity across all reviewed phases.

| Workload | Media ms | Processor ms | Worker ms | CUDA ms | Actual V range |
|---|---:|---:|---:|---:|---:|
| frontend_png_o8 | 84.813504531 | 16.003938094 | 39.592903594 | 28.816420048 | 816–1575 |
| decoder_jpeg_o64 | 1.139693531 | 3.386238844 | 25.680856719 | 18.273419142 | 25–784 |

Worker ownership contains the physical forward; CUDA demand is nested and is not added again to worker demand. Processor events use unique same-API-PID containment under strict serial execution, rather than claiming intrinsic per-request native labels. Common-A has encoder timing on / PD timing off, and fresh common-B has all timing off. Per-role config hashes, runtime epoch, source versions and actual light-event coverage match. All four closed deployment cleanup records show children reaped, GPUs idle, EC directory removed and collector stopped.

| Workload | Phase | Offered/dispatched | DONE within fixed window | Strict-SLO goodput count | DONE after window |
|---|---|---:|---:|---:|
| frontend_png_o8 | profile_backlog | 263/263 | 231 | 23 | 32 |
| frontend_png_o8 | open-low | 268/268 | 267 | 267 | 1 |
| frontend_png_o8 | open-high | 379/379 | 347 | 53 | 32 |
| decoder_jpeg_o64 | profile_backlog | 594/594 | 562 | 562 | 32 |
| decoder_jpeg_o64 | open-low | 718/718 | 693 | 693 | 25 |
| decoder_jpeg_o64 | open-high | 906/906 | 870 | 870 | 36 |

The fixed 20-second cold-backlog rates are 231/20 = 11.55 rps and 562/20 = 28.1 rps. The predeclared 0.8/1.1 factors produce frontend rates 9.24/12.705 rps and decoder rates 22.48/30.91 rps. Both open calibration windows remain fixed at 30 seconds with primary [0,30). Backlog reserved tails (8192 slots each) are explicitly outside the actual admitted-prefix denominator. All admitted requests ultimately succeed; drain completions are retained separately from finite-window counts. The frontend high-rate goodput count of 53 is retained without disqualifying the calibration based on its performance.

The frozen frontend recommendations replay as components=e2m4, classic=e2m4, X-only=e2m1. All three decoder recommendations replay as e2m1. Every configuration score and declared tie order matches; same-information classic score difference is zero. No ABSTAIN condition was silently replaced by a diagnostic fallback. The fixed PD C64 references (16.6833333333 and 35.2666666667 rps) are consumed conditionally here; their independent raw numerical qualification is covered by the separate PD reviewer.

The candidate-ready identity binds the unchanged frozen candidate. No heldout validation or other-configuration empirical probes were attempted. Common calibration does not establish service utility, regret, superior configuration choice, attainable throughput, quality, observer-off transfer or stationary capacity.

The JSON includes exact captured-source identities, 135 raw/source artifact hashes, per-request serial arithmetic, phase counts, and the review program SHA. The helper supports `--capture` and `--output`, refuses an existing output, uses only local CPU and does not edit the capture.
