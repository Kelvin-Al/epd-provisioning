# Closed E2/E3 supplementary evidence

Scientific verdict: **INCONCLUSIVE**. Both new runs completed all 12 planned
response windows, and the frozen evaluator qualifies every window for its stated
comparisons. Numerical source qualification is distinct from model-quality,
SLO, peak-capacity or universal prediction acceptance.

## Encoder batching: E2

[Results and limitations](results/e2-repair1/README.md) ·
[Response/SLO CSV](results/e2-repair1/response-and-SLO-table.csv) ·
[Physical batch CSV](results/e2-repair1/B4-physical-batch-table.csv) ·
[Independent raw audit](results/e2-repair1/independent-data-review/README.md)

| Same-cohort response MAPE | Full model | GPU inverse | Serial inverse |
| --- | ---: | ---: | ---: |
| B1, six windows |8.42%|19.03%|18.30%|
| B4, six windows |**11.16%**|19.71%|22.88%|
| Both, twelve windows |9.79%|19.37%|20.59%|

All four frozen full-model choices select 2E:2PD and match the observed largest
primary response rate. Original OLS, NNLS and serial choices also match those
four groups; classic and worker-only equal full. No unique ranking or NNLS
advantage is claimed. The B4-specific error remains above 10%.

The configured batch cap is four, while heldout physical sizes reach only two
or three. Three of six B4 primary windows contain multi-request forwards; the
other three retain their single-request histograms. All 20,604 actual offered
requests strictly complete, with 176,004 unused reserved bank slots listed
separately. Batch-policy throughput differences vary by layout and are not
identified causal effects from these single runs.

## Qwen3.5-9B and automatic KV: E3

[Results and limitations](results/e3-ackretry1/README.md) ·
[Response/SLO CSV](results/e3-ackretry1/response-and-SLO-table.csv) ·
[Independent raw audit](results/e3-ackretry1/independent-data-review/README.md) ·
[PD population diagnostic](results/e3-ackretry1/PD-population-diagnostic/README.md)

The resolved PD startup budget is 47.68 GiB, with no explicit small KV-byte cap.
Full response MAPE is **14.05%**, versus 14.99% for GPU inverse and 18.11% for
serial inverse on the same 12 cells. The full model matches the exact largest
observed response in 2/4 input/load groups; maximum selection regret is 1.55%.
The high-load long-output measurement does not verify an optimal-placement flip.
Overflow rejections and all planned SLO denominators remain in the data.

A separately labeled post-run encoder-limited single-window diagnostic gives
aggregate E-ready prediction gaps of +7.30% (full), +69.53% (GPU inverse) and
−48.84% (serial). It does not replace the 12-cell result. Same-information classic
and worker-only equal full. Closed-log PD concurrency data support a descriptive
finite-population transfer limitation, without a causal or corrected-forecast claim.

## CPU-only non-Qwen preparation and resources

[InternVL preparation](preparation/non-qwen-cpu-20261213/README.md) includes seven
reproducible anchors, the 720-source MMMU subset, a tile-linear protocol proposal,
metadata/PD adapter proposals and independent CPU reviews. It used **zero GPU
hours**. Actual model loading, tokenizer/Pool/cache/observer integration remains
**NOT_GPU_READY**; no non-Qwen runtime result is claimed.

[Final allocation ledger](results/resource-accounting-closed.json) records all six
accepted campaign jobs, including the failed original E3 attempt: **57,024
allocated GPU-seconds = 15.84/20 GPU hours**, with **4.16 GPU hours unused** and at
most four H800s concurrently. Startup, failed work, acknowledgement waits, idle
allocation and cleanup are included. Archival and final scoring use CPU after
the allocations close. Governing [Issue7](https://github.com/Kelvin-Al/epd-provisioning/issues/7)
contains source pins, prior freezes and the full chronology.

The public projections list exact, normalized and withheld artifacts with separate
raw/projected/stored hashes. They are not complete byte-for-byte private archives.
Original OLS, failed attempts and negative findings remain preserved. Old PRs,
manuscript, LaTeX and PDF are unchanged.
