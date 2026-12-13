# E2 encoder batching: complete prospective rerun

Scientific verdict: **INCONCLUSIVE**. The frozen evaluator qualifies all 12
planned response-comparison windows with no global source issue. Runtime closure
and source qualification do not establish semantic model-quality or SLO PASS.

This Qwen2.5-VL-3B test compares `encoder_max_seqs=1` (B1) with enabled batching
at `encoder_max_seqs=4` (B4), retaining the original E2 runtime/input protocol.
The frozen PD settings use an explicit **8 GiB** KV-byte budget per PD,
context16384 and chunk512. Automatic large KV is evaluated separately in E3.
It is a closed-loop, finite-client backlog test, not a fixed open-loop arrival
experiment. The published input bank is reused; it is not a new blind dataset.

## Prediction and placement

[Frozen evaluation](final/analysis/heldout-evaluation.json),
[per-window response and SLO table](response-and-SLO-table.csv),
[placement table](placement-table.csv).

| Cohort | Full MAPE | GPU inverse | Serial inverse | Cells |
| --- | ---: | ---: | ---: | ---: |
| B1 |8.4178%|19.0332%|18.3044%|6|
| B4 |**11.1585%**|19.7127%|22.8832%|6|
| Combined |9.7882%|19.3730%|20.5938%|12|

The B4 subset exceeds 10%; the combined mean is not a waiver. Same-information
classic and worker-only equal full lane on these observations. The direct
same-layout baseline covers only four cells and is not compared using its
different-denominator aggregate against the 12-cell aggregates.

All four frozen full-lane choices select 2:2 and match the largest observed
primary response rate: B1 Mixed19.95/Cold30.8167 rps; B4 Mixed19.3/Cold26.6 rps.
The named original OLS, NNLS, worker-only, classic and serial choices all agree,
so this does not show a unique full-model or NNLS selection advantage. Original
OLS and NNLS full E references differ by at most 1.99e-13 rps. GPU inverse misses
only B4 Cold (chooses1:3), with1.5664% observed response regret. These are single
deployment, finite-population response comparisons, without confidence intervals
or a claim of statistically unique capacity optima.

## Actual physical batching

B4 is a configured upper limit, not a physical batch-size observation.
[Complete batch table](B4-physical-batch-table.csv) and the independent raw audit
show actual heldout sizes 2–3, with no size4 observed. Only three of six B4 primary
windows contain multi-request forwards:

| Split / workload | Primary contained physical calls by size |
| --- | --- |
|1:3 / Mixed|2:430|
|1:3 / Cold|2:785|
|2:2 / Mixed|1:671, 2:188, 3:36|
|2:2 / Cold|1:1595|
|3:1 / Mixed|1:623|
|3:1 / Cold|1:886|

Some single-request primary windows contain larger batches in warm/full-prefix
data. Those are not substituted for the primary histogram. Every encoded image
is conserved in the physical member sums; GPU G is counted once per forward.
X−G is a nonCUDA worker residual, not measured CPU busy time.

Batch-policy throughput changes vary by layout: 1:3 Mixed/Cold increase15.42%/
18.48%; 2:2 decrease3.26%/13.68%; 3:1 decrease1.73%/9.13%. This is a descriptive
single-run comparison, not a causal batch effect or a universal service gain.

## Secondary encoder-reference diagnostic

[A separate post-run diagnostic](independent-data-review/secondary-E-diagnostic/README.md)
includes all four 1:3 observations selected by the frozen encoder-reference versus
PD-reference inequality. It does not select by observed error. Mean aggregate
E-ready reference gaps are 6.004% for full/classic/worker, 34.803% for GPU inverse
and 41.713% for serial inverse. The unfavorable B1 Mixed full error of 11.129%
is retained. All four observations have sampled positive E waiting, but also
some positive PD waiting; none meets a sampled PD-zero interpretation. These
are coupled-service observations, not pure E-only peak-capacity validation.
The 12-cell primary result and B4-specific error above 10% remain unchanged.

## Requests, validation and provenance

Across the 12 scored service runs, all 20,604 actual offered requests reach
HTTP200, typed usage, DONE and fixed
8/64-token success; no actual reject, timeout, unfinished request, generation
deviation or unknown usage is observed. The 176,004 unused reserved bank slots
are separate, unoffered tails, not failed traffic or SLO-denominator requests.
Primary throughput uses strict completions in [15,75)/60 seconds; latency and
SLO references use actual primary offer cohorts, with known/missing counts shown.
Drain completions are retained separately. No semantic answer-quality test follows
from fixed output length.
The CSV column `TTFT_p90_ms_known_only` uses dispatch-based `TTFT_ms` for
known observations. SLO fractions use the reference's actual closed-loop offer
cohort and offer clock, rather than the unused bank tail or dispatch quantiles.

[Independent raw arithmetic](independent-data-review/README.md) was sealed before
parent output comparison. [Post-seal comparison](independent-data-review/postseal-comparison/README.md)
matches640 checks,1,065 overlapping source hashes, all primary/full-prefix batch
histograms and separate B1/B4 error aggregates. No fit, threshold, case or
eligibility rule was changed after outcomes.

Source094eaffb5cfd08de981cea8f5a189b5367a63d0a, freeze
7ebf666f6d16c72e13f20422adf079666fa1452f66adb828d9c560b272cc82c4,
retains the predeclared serial actual-interval correction and named estimators.
Forecast6f9b46f314166bc4d44fa38ee179bc14900bf5b9473cce537602642e6ef1fd49
was frozen2026-12-13T06:09:33UTC, publicly committed at
4ba0fed2449d06fc5d7efdea4a2831fd3a5b2810 and ACKed06:10:31UTC before heldout work,
inside the unchanged180-second fence. Earlier original E2 results and failures
remain separately preserved; this rerun does not retroactively relabel them.

Job879758 completed05:46:35–06:42:03UTC,3328 seconds×4GPUs=3.6977777778 GPUh.
All six accepted campaign jobs, including the failed original E3 attempt,
total15.84 of20 allocated GPU hours;4.16 remain unused. No additional GPU work
is performed for archival, CPU validation or non-Qwen preparation.

Exact private archive SHA256:
`1d0833c97ef5d3cd4768856bbf907e7df42ee3c63894e16a0a6f287b8504b313`
(714raw files/1,955,832,029 bytes). The [projection manifest](final/projection-manifest.json)
lists716 raw/analysis records:536exact,155normalized,25withheld. Original raw
hashes are preserved; normalized/stored bytes have their own hashes. The public
projection is not the complete exact raw archive. Manuscript, LaTeX, PDF and old
PRs are unchanged.
