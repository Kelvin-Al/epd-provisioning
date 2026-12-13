# E3 prospective 9B / automatic KV validation

Scientific verdict: **INCONCLUSIVE**. The frozen evaluator qualifies all 12 planned
response-comparison windows, with no global source issue. This is not an SLO,
model-quality, strict joint-capacity or campaign-wide PASS.

Qwen3.5-9B ran on 4 H800s with automatic KV budgeting (`gpu_memory_utilization=0.85`,
no explicit KV-byte cap). Nine PD startup logs report 47.68 GiB available KV budget
and 1,469,098 cache tokens at context 32768. These are resolved startup figures,
not measured peak occupancy or a diagnosis of compute/bandwidth limitation.

## Primary response results

All values below use the same 12 qualified cells and the frozen arrival-capped
response rule. [Full evaluation](final/analysis/heldout-evaluation.json),
[12-window response/SLO table](response-and-SLO-table.csv),
[placement table](placement-table.csv).

| Frozen method | Response MAPE | Cells |
| --- | ---: | ---: |
| Full lane |14.0506%|12|
| GPU inverse |14.9856%|12|
| Isolated serial inverse |18.1060%|12|
| Same-information classic / worker-only |exactly equal full lane|12|

The 14.05% response error does **not** meet a 10% target. Uncapped full-reference
gap is 25.0584%; uncapped reference and arrival-capped response are different
quantities. The direct same-layout baseline covers only 4 cells and is not compared
using its 4-cell aggregate against the 12-cell aggregates above.

Full-lane placement matches the exact observed largest response rate in 2 of 4
same-input/load groups. Maximum selected-response regret is 1.5544%. For output 64
high load, 2:2 wins 28.125 rps versus 1:3 at 27.575. For output 192 high load, 2:2 wins
16.8875 rps versus the frozen 1:3 choice at 16.625: this does **not** verify an
optimal-placement flip. Low-load o64 differs by one primary completion
(20.1 versus 20.0875 rps). These single-window, arrival-capped response rankings
are not evidence of statistically unique capacity optima. No tie tolerance,
forecast, gate or missing-case policy was changed after measurement.

## Secondary encoder diagnostic

An explicitly **post-run, single-window diagnostic** selects 1:3/output 64/high
using frozen E-limited scores and overload, then checks sampled queue evidence.
Aggregate native E-ready is 27.5625 rps; frozen full-lane E reference 29.57593
overestimates by 7.3050%, GPU inverse 46.72683 overestimates by 69.5304%, and serial
inverse 14.10101 underestimates by 48.8399%. All 78 sampled E queues are positive;
each PD has 78 sampled zero-waiting observations with bracketed primary coverage.
This supports the encoder decomposition in that window. It is not per-request
native binding, continuous queue observation, peak-capacity proof, superiority
over worker-only/classic, or a replacement for the primary 14.05% result.

[Sealed independent raw review](independent-data-review/README.md) preceded
comparison with parent results. [Post-seal comparison](independent-data-review/postseal-comparison/README.md)
matches 468 arithmetic checks and 1,732 overlapping source hashes. Across all
windows, 32,955 planned/offered requests include 26,313 strict successes and 6,642
explicit overflow rejections. None are silently excluded. Latency quantiles use
known observations; SLO fractions retain every planned primary arrival, including
failed or missing observations. Client completion, strict DONE, SLO-good response,
offer cohorts and completion windows are separately reported.
The CSV column `TTFT_p90_ms_known_only` uses the dispatch-based `TTFT_ms`
clock for known observations. SLO references use the planned-offer clock and
all planned primary arrivals. These clocks and populations are distinct.

## PD population diagnostic (retrospective)

[Closed-log diagnostic](PD-population-diagnostic/README.md) keeps every primary
score unchanged. Single-PD reference throughput changes from 10.2 to 14.85 rps
for output64, and 4.8 to 7.35 for output192, when the calibration client population
changes from C32 to C64. In service, the global client cap is128: per-PD sampled
mean running populations range from106.532–118.658 with one PD, versus
12.833–46.282 with three PDs. All24 role/window records have bracketed primary
sampling; the complete table also retains the two-PD cases.

These observations support a finite-population transfer limitation when a C64
single-PD reference is multiplied by the replica count. They do not identify a
causal compute/bandwidth bottleneck, prove a capacity plateau, or justify a
retrospective C128 fit. No alternate forecast or improved score was substituted.

## Chronology and evidence

Scientific source 98322414d20d0c886c0d67158fba77d0bfa1058f;
forecast 49a2cf6d91fdbe02e5964aa692017a3fc2f5cc26f851d52c5bda99bc8ef9c86f
was frozen 04:47:04 UTC, publicly committed f21f87362081ad081b74c43a6b68b602970b3fee
and ACKed 04:47:58 UTC. Dynamic inputs were frozen 04:48:07 UTC, publicly committed
cd3128f3a97530845590a3ab026e7f2d590b58c8 and ACKed 04:49:02 UTC, before first
heldout deployment 04:49:03 UTC. Both unchanged 180s fences were satisfied.

Job 879307 completed 04:29:28–05:29:19 UTC on 2026-12-13,3591 seconds×4 GPUs = 3.99 GPUh.
The earlier failed E3 calibration remains separately retained and charged; it
was not imported into this fresh attempt. Code reconstruction is explicitly
separate from the captured raw leaves. Full original predictor replay checks
908 of 908 source hashes; host library/rounding differences are disclosed separately.

Exact private archive SHA256:
`f6816a183b84ada648f1180228f7bf8b496d7f9bc9c0565c809ddb693eb8d5cf`
(1244 raw files/1,710,259,284bytes). The [public projection manifest](final/projection-manifest.json)
lists 1246 raw/analysis records:391 exact,90 normalized,765 withheld. All 481 published
stored and decompressed files were hash-verified and checked for known private
identities. Original raw hashes are preserved; normalized bytes have separate
hashes. This projection is not the complete exact raw archive. No old PR,
manuscript, LaTeX or PDF was changed.
