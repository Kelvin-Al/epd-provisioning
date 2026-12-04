# Prospective selection: execution status

Scientific verdict: **INCONCLUSIVE**. No valid common profile, prospective recommendation, heldout comparison, or gain exists yet under this grant.

## Initial attempt849300

The source-frozen attempt passed global four-H800/container/model/module qualification but failed during the first deployment's warmup. The newly added connector audit referenced `num_encoder_token` before its native consumer/cache guard and assignment, causing an encoder `UnboundLocalError`. Eight warm requests were offered, dispatched and terminated; all failed transport qualification and produced no valid SSE. Serial/backlog/isolated-PD/other-configuration calibration, prediction freezes,24headline deployments and6diagnostics were NOT_RUN.

Owned children were reaped, allocated GPUs observed empty, the deployment cache removed, and pre/post environment identities matched. The host terminated a lingering container and recorded returncode−9. Slurm reports its enclosing job COMPLETED; that is a scheduler state, while the controller execution is **FAIL**. It is not a scientific success.

Actual allocation:2026-12-04T12:40:55Z to12:44:46Z,231seconds×4 GPUs = **0.2566666667 reserved GPU-hours**. Remaining grant:39.7433333333 GPU-hours, with the original calendar/resource caps unchanged. The allocation metadata's later end is its maximum reservation, not the actual charged stop.

See [independent failure review](attempts/849300/attempt-1-failure-review.md), [resource ledger](attempts/849300/execution/resource-ledger.json), [failed client journal](attempts/849300/results/profiles/frontend_png_o8/common/A/warm/events.jsonl), and [public artifact identities](attempts/849300/public-artifact-manifest.json). Original source snapshot, failed records and costs are preserved. A separately reviewed source revision is required before another attempt; this is an instrumentation correction, with no input, scientific gate or performance-case replacement.
