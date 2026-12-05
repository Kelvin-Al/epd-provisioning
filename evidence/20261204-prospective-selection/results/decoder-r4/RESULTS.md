# R4 decoder supplement: qualified observations, near parity

Scientific campaign verdict: **INCONCLUSIVE**. This is one separately registered, postplanned decoder deployment block (logical replicate 4, native block 1). It preserves the original R3 decoder block-1 failure and does not replace it, pool it into the original protocol, or establish original three-block completeness. Governing scope and source pins are in [Issue 4](https://github.com/Kelvin-Al/epd-provisioning/issues/4).

## Fixed scope and exact replay

The original frozen forecasts are unchanged: components, the same-information classical rule and X-only select `e2m1`; short fixed-rate empirical probes select `e1m1`. The supplement uses the same original 32 decoder heldout images, output length 64, and two newly frozen arrival schedules at 22.48 and 30.91 offered rps. There are 6726 and 9162 scheduled requests per configuration. Configuration order is fixed: `e2m4`, `e1m1`, `e1m4`, `e2m1` with detailed timing off, then `e2m1` with E+PD timing on. Each deployment has two complete 300 s windows and a 900 s inclusive cap. Audits run after all five deployments; there are no outcome-dependent retries.

All **10/10** original window audits qualify and reproduce exactly with the original auditor. The eight timing-off windows form one complete four-configuration oracle; the two timing-on windows form the separate diagnostic. The original five unqualified R3 windows remain unchanged. All 79,440 scheduled service observations in R4 terminate successfully; this does not mean every observation meets an SLO or forms an independent statistical replicate.

## Results

Utility is the equally weighted mean of strict-SLO goodput at the two loads, using each fixed [60,240) completion window, with denominator 180 s. A request must meet planned-offer TTFT at most 2000 ms, client-observed TPOT estimate at most 50 ms, and exact output length. The following are strict-SLO completion counts, not all eventual successful responses.

| Timing-off configuration | Low-load good completions | High-load good completions | Equal-load utility (rps) |
| --- | ---: | ---: | ---: |
| e1m1 | 3991 | 5485 | 26.322222 |
| e1m4 | 3993 | 5485 | 26.327778 |
| e2m1 | 3991 | 5485 | 26.322222 |
| e2m4 | 3994 | 5485 | 26.330556 |

All four frozen methods obtain **26.322222 rps**. Their observed oracle regret is **0.008333 rps (0.03165%)**, just three good completions across the two fixed completion windows. All four miss exact top-1 under the original 1e-12 arithmetic tolerance, while their performance is nearly identical to the observed oracle. No stable winner or material method advantage is established. All 37,880 matched primary-arrival-cohort observations across the four timing-off layouts meet the references; these reuse the same offered-request schedules across configurations. Small completion-boundary differences do not identify maximum saturation capacity.

The all-on diagnostic gives 26.325000 rps versus 26.322222 timing-off, one additional good completion over the two fixed windows. This +0.002778-rps underloaded difference does not prove zero observation overhead. All-on E+PD timing also differs from calibration A's E-on/PD-off mode.

See the [unchanged frozen evaluator output](reviews/001.json), [explicit ten-slot original-auditor replay](reviews/002.json), and [independent raw-SSE scoring review](reviews/scoring-review.json). Independent arithmetic uses the same observation stream, not a new network observer. Reviewer authorship and scope are disclosed in the reports.

These observations reinforce the near-parity decoder result. The separate frontend S2 pressure result remains the positive conditional selection evidence; see [closed R3 results](../r3-final/RESULTS.md). Supplied resource graphs/action mappings, a single model/hardware setting, reused images, and a short fixed-rate empirical baseline limit the claim. Automatic unknown-graph discovery, superiority over the same-information classical rule, a global saturation search, answer quality and production guarantees are not demonstrated.

## Actual resources, closure and byte provenance

The supplement's four-H800 allocation ran from **2026-12-04 23:50:49 UTC to 2026-12-05 00:53:09 UTC**, 3740 s, or **4.1555555556 reserved GPU-hours**. All four allocations in this grant are terminal, with no queued task allocation and at most four GPUs simultaneously. Including all prior failed/waiting/idle/cleanup allocation time, the final grant total is **35.0688888889 / 40 reserved GPU-hours**, leaving **4.9311111111** unused. Older grants are separate. See the [final four-allocation ledger](global-resource-ledger.json), [owner arithmetic review](reviews/003.json), and [execution/resource source cross-check](reviews/execution-resource-review.json).

Controller execution completed and the postflight environment/GPU audit passed. The host recorded container return code **-9** with stop reason `finished_record` after the source-bound finished record; this is preserved rather than relabelled a normal container exit. Slurm reports the enclosing allocation COMPLETED. The exact closure and owned-process/drain evidence are reviewed separately from scientific scoring.

The byte archive is **159,671,174 bytes**, SHA256 `b02d8e16b576845d5534db734511eccf77c987799d01588e23833fc83a24563a`, with 309 regular members. Its [capture receipt](byte-capture-receipt.json) has SHA256 `a69c6ec6d7f4d9919336b56e378880c3d248402fee36dfb93d5f1665883c1c20`. The 96 omitted image leaves were restored from the exact original prepared-manifest source; only the original 32 decoder heldout images form this experiment's workload. [Reconstruction](independent-replay/r4-reconstruction.json) verifies auxiliary source/control/approval, prepared metadata and image bytes. Capture `complete:true` means byte capture only.

Creation `code-identity.json` and `source-publication.json` were retrieved separately and retain explicit external origins; they are not claimed to be archive members. The exact source publication precedes execution at commit `1c77c023e3a114ed6fcad1c9bd3178dd81230af0`. The [public manifest](public-artifact-manifest.json) records original hashes, stored representations, withheld private files and qualification coverage. Images, prompts, model tensors, private configs and server/command logs remain excluded. This selective release is not a standalone runtime reproduction bundle. Storage repacking changes no raw hash, original audit, forecast, eligibility or score.
