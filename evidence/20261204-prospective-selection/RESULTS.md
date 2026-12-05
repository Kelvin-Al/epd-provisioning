# Prospective selection: results and execution history

Scientific selection/service verdict: **INCONCLUSIVE**. The original R3 main and diagnostic deployments, and the separate S2 comparison, are now closed. See the [final R3 results, figures, raw-count reviews and qualification limits](results/r3-final/RESULTS.md). Main outcomes are near parity; S2 shows a conditional lower-pressure benefit and higher-pressure SLO failure. Components and the same-information classical rule remain equivalent. Five original windows remain unqualified.

The separately registered [R4 decoder supplement](results/decoder-r4/RESULTS.md) is also closed: all ten audits qualify and exactly replay, and the four frozen methods obtain the same utility. Its one extra postplanned block does not replace or pool with original decoder block 1. Independent raw-SSE arithmetic matches both the original and supplementary scores.

All four allocations are terminal and GPUs are released. The final whole-grant ledger totals **35.0688888889 / 40 reserved GPU-hours**, including failures, review waits, idle allocation and cleanup, with at most four H800 simultaneously. The [final ledger](results/decoder-r4/global-resource-ledger.json) preserves every allocation; the R3 report's 30.9133333333 figure is its earlier three-allocation subtotal. Earlier grants remain separate and earlier PRs remain unchanged.

The following sections preserve the earlier execution history; their phase-specific forecasts and costs are not current final status.

## R3 continuation: all-methods review gate

The reviewed R3 harness imports exact original common data and forecast without refit or retroactive R2 approval. Job850989 started at2026-12-04T16:40:34Z with4GPUs/32logicalCPUs, passed fresh source/runtime qualification, and completed all6 remaining empirical short probes. Old PRs and frozen evidence remain unchanged. Both previous allocation costs remain charged to the original40GPU-hour grant; the new9h22m maximum request makes the nominal three-attempt maximum39.95GPU-hours, subject to actual accounting.

See [all-methods forecasts and limits](freezes/r3-all-methods/FORECAST.json), [independent raw review](freezes/r3-all-methods/reviews/r3-all-methods-independent-review.md), [exact safe artifacts](freezes/r3-all-methods/public-artifact-manifest.json), and [governing acceptance issue](https://github.com/Kelvin-Al/epd-provisioning/issues/4). Components/classic recommend frontend e2m4 and decoder e2m1; X recommends e2m1 for both. The budgeted fixed-rate empirical short-probe method recommends frontend e2m1 and decoder e1m1. It is not a global saturation baseline. Frontend empirical first and second differ by one good completion; no stable or significant ranking claim.

All8 empirical summaries/16calibration windows match independent arithmetic;12 new client audits exactly replay.9084 offered requests were terminal-successful, but only8745 completed inside the declared windows and8433 met reference SLOs.312 within-window SLO violations and339 after-cutoff completions remain visible. These are calibration qualifications, not independent validation gains. The actual all-methods artifact SHA256 is b41438775c4a7073dca8a76e69530764af78fe2e13d9667a9c178b4ad8df8991. Its new approval must bind the exact ready object before validation starts. The original24main+6diagnostic protocol and separately preregistered optional S2 remain unchanged.

## Completed calibration and preserved candidate-review timeout

Attempt849407 completed all four common A/B deployments and generated its unchanged common-only forecast before any other-configuration empirical probe or heldout measurement. Eight upstream client audits were exactly replayed; independent E and PD source/arithmetic reviews matched. See the [original forecast and limitations](calibration/r2/FORECAST.md), [E/common review](calibration/r2/common-independent-review.md), and [finite-PD review](calibration/r2/PD-independent-review.md).

Frontend recommendations are components=e2m4, same-information classic=e2m4, and X-only=e2m1. Decoder recommendations are all e2m1. These are predictions awaiting validation; classic equivalence is not algorithmic superiority. The original primary loads and all scientific rules remain unchanged.

The r2 allocation stopped after its bounded20minute candidate-review wait expired while monitoring access was unavailable. It consumed2004allocated seconds×4 =2.2266666667reserved GPU-hours. Together with the first failed attempt, the reconciled total is **2.4833333333 GPU-hours**, with **37.5166666667** remaining and no active allocation as of the reconciliation. No candidate token was issued in r2 and no heldout window ran. Its source, forecast, raw capture and timeout remain preserved; an explicitly reviewed provenance migration is required to continue.

## Initial attempt849300

The source-frozen attempt passed global four-H800/container/model/module qualification but failed during the first deployment's warmup. The newly added connector audit referenced `num_encoder_token` before its native consumer/cache guard and assignment, causing an encoder `UnboundLocalError`. Eight warm requests were offered, dispatched and terminated; all failed transport qualification and produced no valid SSE. Serial/backlog/isolated-PD/other-configuration calibration, prediction freezes,24headline deployments and6diagnostics were NOT_RUN.

Owned children were reaped, allocated GPUs observed empty, the deployment cache removed, and pre/post environment identities matched. The host terminated a lingering container and recorded returncode−9. Slurm reports its enclosing job COMPLETED; that is a scheduler state, while the controller execution is **FAIL**. It is not a scientific success.

Actual allocation:2026-12-04T12:40:55Z to12:44:46Z,231seconds×4 GPUs = **0.2566666667 reserved GPU-hours**. Remaining grant:39.7433333333 GPU-hours, with the original calendar/resource caps unchanged. The allocation metadata's later end is its maximum reservation, not the actual charged stop.

See [independent failure review](attempts/849300/attempt-1-failure-review.md), [resource ledger](attempts/849300/execution/resource-ledger.json), [failed client journal](attempts/849300/results/profiles/frontend_png_o8/common/A/warm/events.jsonl), and [public artifact identities](attempts/849300/public-artifact-manifest.json). Original source snapshot, failed records and costs are preserved. A separately reviewed source revision is required before another attempt; this is an instrumentation correction, with no input, scientific gate or performance-case replacement.
