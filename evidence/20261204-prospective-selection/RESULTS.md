# Prospective selection: execution status

Scientific selection/service verdict: **INCONCLUSIVE**. Common calibration has now been independently replayed and a conditional recommendation is frozen; no heldout comparison or service gain exists yet under this grant.

## Completed calibration and preserved candidate-review timeout

Attempt849407 completed all four common A/B deployments and generated its unchanged common-only forecast before any other-configuration empirical probe or heldout measurement. Eight upstream client audits were exactly replayed; independent E and PD source/arithmetic reviews matched. See the [original forecast and limitations](calibration/r2/FORECAST.md), [E/common review](calibration/r2/common-independent-review.md), and [finite-PD review](calibration/r2/PD-independent-review.md).

Frontend recommendations are components=e2m4, same-information classic=e2m4, and X-only=e2m1. Decoder recommendations are all e2m1. These are predictions awaiting validation; classic equivalence is not algorithmic superiority. The original primary loads and all scientific rules remain unchanged.

The r2 allocation stopped after its bounded20minute candidate-review wait expired while monitoring access was unavailable. It consumed2004allocated seconds×4 =2.2266666667reserved GPU-hours. Together with the first failed attempt, the reconciled total is **2.4833333333 GPU-hours**, with **37.5166666667** remaining and no active allocation as of the reconciliation. No candidate token was issued in r2 and no heldout window ran. Its source, forecast, raw capture and timeout remain preserved; an explicitly reviewed provenance migration is required to continue.

## Initial attempt849300

The source-frozen attempt passed global four-H800/container/model/module qualification but failed during the first deployment's warmup. The newly added connector audit referenced `num_encoder_token` before its native consumer/cache guard and assignment, causing an encoder `UnboundLocalError`. Eight warm requests were offered, dispatched and terminated; all failed transport qualification and produced no valid SSE. Serial/backlog/isolated-PD/other-configuration calibration, prediction freezes,24headline deployments and6diagnostics were NOT_RUN.

Owned children were reaped, allocated GPUs observed empty, the deployment cache removed, and pre/post environment identities matched. The host terminated a lingering container and recorded returncode−9. Slurm reports its enclosing job COMPLETED; that is a scheduler state, while the controller execution is **FAIL**. It is not a scientific success.

Actual allocation:2026-12-04T12:40:55Z to12:44:46Z,231seconds×4 GPUs = **0.2566666667 reserved GPU-hours**. Remaining grant:39.7433333333 GPU-hours, with the original calendar/resource caps unchanged. The allocation metadata's later end is its maximum reservation, not the actual charged stop.

See [independent failure review](attempts/849300/attempt-1-failure-review.md), [resource ledger](attempts/849300/execution/resource-ledger.json), [failed client journal](attempts/849300/results/profiles/frontend_png_o8/common/A/warm/events.jsonl), and [public artifact identities](attempts/849300/public-artifact-manifest.json). Original source snapshot, failed records and costs are preserved. A separately reviewed source revision is required before another attempt; this is an instrumentation correction, with no input, scientific gate or performance-case replacement.
