# Independent closure review

Review disposition: **PASS** for captured-artifact consistency and arithmetic. Scientific campaign: **INCONCLUSIVE**.

## Resource and lifecycle closure

All 493 captured files matched the archive inventory. Three known top-level allocations charge **7.507777778 reserved GPU-hours**, with **4.492222222 GPU-hours** remaining in the 12-hour grant. Their maximum simultaneous reserved count is 4 GPUs; the final allocation ended at 09:00:33 UTC, before the 10:00 UTC authorization deadline. The unallocated cancellation and one-second failed optional allocation are retained. This accounting is allocated reservation time, not GPU busy time or estimator-specific cost.

All 12 validation and 6 calibration deployments recorded completed execution, reaped child processes and idle allocated GPUs. The last main measurement ended at 08:57:53.290635 UTC, before the explicit allocation release at 08:59:54.219508 UTC. The CANCELLED scheduler state therefore follows the completed scientific arms. The read-only post-integrity capture contains 40 matching SHA/declared-size checks after both allocated jobs ended.

## Natural study and public result

Optional job 848119 failed at its original combined host metadata guard. The captured tree has no allocation metadata, preflight, calibration, prediction, validation or progress output for that optional study. Its one-second allocation is charged; all four scientific arms remain NOT_RUN, without retry. Which guard operand failed remains unknown.

For each of the 12 main arms, this review independently counted raw native-ready timestamps and successful stop/length SSE results in [60,240), and recomputed the isolated mean from 24 uniquely contained same-PID native-ready points. All rates and isolated means matched the public comparison. The reported pool contrasts and **2.5360%** B direct-saturation SSE mean absolute relative error reproduce. The component and same-information classic bounds remain exactly equivalent.

RESULTS.md preserves the INCONCLUSIVE scientific verdict and the controlled/synthetic, single-allocation, two-block, shared-observer scope. Bounds remain separate from point forecasts; observer-off overhead, quality, stationary attainment and natural-input effects are not claimed. No blocker was found.

## Limits

This is a delegated author-side independent closure check, not an external scientific review. Scheduler authority and GPU/process status are captured observations; no live scheduler or hardware was queried. Aggregate service timestamps do not establish actual per-request native identities. The final SSH-closure statement was not independently tested. The JSON report binds source hashes and exact per-arm arithmetic. No frozen source or result was changed.
