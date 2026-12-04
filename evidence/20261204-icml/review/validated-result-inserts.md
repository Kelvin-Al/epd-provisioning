# Validated result inserts for the revised manuscript

The passages and tables below describe the completed P0, P1, P2 and post-planned P3 observations. Evidence identifiers refer to exact repository-relative public artifacts and SHA-256 identities listed at the end. The formal campaign verdict remains INCONCLUSIVE: capture and arithmetic consistency are distinct from a general scientific superiority or deployment guarantee. The supplied manuscript PDF has not been edited; these are proposed insertion passages, and references to its sections use the original manuscript rather than invented revision line numbers.

## Measurement and configuration identity

We distinguish isolated encoder elapsed time, GPU execution, and CPU-inclusive resource occupancy under backlog. The encoder-rate estimate uses the relevant normalized resource demand rather than adding spans that overlap across requests. The inverse of the maximum mean normalized resource occupancy is a necessary load bound; treating it as an operational capacity estimate additionally requires attainability under backlog without a secondary bottleneck or material scheduling loss. When the worker lane X dominates over the workload support, the frozen lane maximum reduces to the frozen X curve. A quadratic representation then permits the corresponding two-moment calculation under that dominance and the declared image-processing assumptions. This reduction is conditional: lane changes, scheduling losses, processor behavior, image content/encoding, or resource contention can require additional qualification.

The new calibration experiment and the serving replay have different configurations and evidence roles. Both use the declared vLLM-based native EPD deployment with identified overlays; neither should be described as an untouched engine distribution. P0 measures estimator accuracy using a new calibration. P1 tests two static allocations recommended/contrasted under the previously published frozen-model setting. The new P0 fit did not directly drive P1 deployment, and the combination is not a cross-configuration calibration-transfer experiment. [E1–E3, E5–E7, E12]

| Setting | P0: prospective estimator study | P1: complete paired serving study |
| --- | --- | --- |
| Model | Qwen2.5-VL-3B-Instruct, declared checkpoint identity | Same declared model identity |
| Accelerator | NVIDIA H800 | NVIDIA H800 |
| Active E/PD instances | 1E:1PD | 1E:3PD versus 2E:2PD |
| Allocation versus activity | Four GPUs allocated; two used by the calibration deployment | Four GPUs used by each layout |
| PD KV memory | 4 GiB | 1 GiB |
| PD chunk size | 2048 tokens | 512 tokens |
| Context limit | 16384 tokens | 8192 tokens |
| Encoder maximum concurrent sequences | 1 | 1 |
| Workload | Synthetic iid-RGB images, Pillow JPEG encoding | Replayed 720-entity MMMU cohort |
| Output budget | 8 tokens | 64 tokens |
| Evidence role | Frozen interpolation/extrapolation predictions | Repeated finite-window static-deployment observations |

Allocated GPU exposure and active-device exposure are different cost quantities. The accuracy comparison below shares calibration captures; it is not a measured cost comparison against complete competing serving systems. Arithmetic planning with an existing qualified model also remains distinct from calibration, startup, qualification, and deployment cost.

## Prospective estimator comparison: protocol

We calibrated on seven visual-token anchors, V={1600,2304,3136,4096,5184,6400,7744}, using strict-serial and sustained-backlog captures. Every estimator uses the same calibration observations: mechanism-guided components, their frozen X-only reduction, unrestricted quadratic X, quadratic G, ModServe-adapted RF-X and RF-G, and direct saturation-demand fitting. The RF adaptation retains 300 trees and random state zero, with fixed parallelism/batch and visual-token count as the workload feature. Direct saturation fitting uses the same captured encoder completion rates, converted to demand; it is not granted an additional calibration run. [E1, E2, E9, E12]

Predictors were frozen before heldout execution. The three in-range test anchors are V={1936,3600,6084}; the three extrapolation anchors are V={9216,10816,12544}, above the training maximum of 7744. Each anchor has two repeats. All twelve original heldout rows remain eligible, with no point removed or retuned. The recorded JPEG manifests contain 6112 unique training hashes and 9520 unique heldout hashes, with zero intersection. Across the 38 captured waves, the recorded main-request, JPEG, native-success and physical-forward counts agree. These statements concern the newly recorded payload manifests; historical payload disjointness is not claimed. [E1–E3]

For each anchor, we average its two observed completion rates before computing relative prediction error, then weight the three anchors equally within each group. Repeat ranges are descriptive ranges, not confidence intervals.

| Frozen estimator | In-range MAPE: 3/3 qualified anchors | Extrapolation MAPE: 3/3 qualified anchors |
| --- | ---: | ---: |
| Components | 6.2095% | 3.1207% |
| Frozen X only | 6.2095% | 3.1207% |
| Unrestricted quadratic X | 6.2051% | 3.1126% |
| Quadratic G | 34.9446% | 22.6180% |
| Direct saturation demand | 1.9684% | 2.1450% |
| RF X | 8.7991% | 70.4074% |
| RF G | 38.3267% | 107.4127% |

Table caption: Prospective frozen-predictor comparison under shared calibration observations. Interpolation and extrapolation are scored separately. All declared anchors and repeats are retained; full-precision predictions and observations appear in E1/E2. No inferential or scientific acceptance threshold is applied.

## Prospective estimator comparison: interpretation

Direct saturation-demand fitting has the lowest aggregate MAPE in both groups. Unrestricted quadratic X is slightly more accurate than the component fit, while full-component and frozen-X predictions are exactly equal at all six test anchors. Thus this dominant-X study provides no additional prediction difference from retaining the other lanes and no point-estimate advantage for shared-curvature component fitting over a direct quadratic X curve. The decomposition remains useful for identifying and auditing the assumed resource boundary; its added accuracy should not be presumed. Aggregate MAPE rankings do not imply pointwise dominance. [E1, E2]

Within both regression families, the CPU-inclusive X target is more accurate than GPU-only G. At the three out-of-range points, both frozen RF estimators return constant rates while measured rates decrease; the quadratic models follow that decrease more closely. This supports the structural prior over the tested finite range, including the simple quadratic-X and direct-saturation alternatives. It does not establish a benefit unique to component decomposition or general extrapolation accuracy for other models, processors, image distributions or resource settings.

We retain the earlier retrospective interpolation result as well: RF-X and direct saturation achieved MAPE of 4.5443% and 5.2701%, respectively, versus 8.9322% for components. That analysis used a different calibration/test set and retrospective baseline selection. It is not pooled with P0 into a new superiority test, and its negative finding is not replaced by favorable extrapolation observations. [E4]

The original manuscript already identifies the matched-budget direct CPU-inclusive comparison as future work in §6. The new experiment addresses that acknowledged evaluation gap. The resulting contribution is a measurement and interpretability argument with an explicit accuracy trade-off, rather than uniform estimator superiority.

## Complete paired serving study: protocol

We evaluated all six predeclared seed/deployment pairs at the frozen offered rate of 24.95 requests/s. Each arm receives 480 seconds of Poisson arrivals, with a fixed primary interval [60,420) lasting 360 seconds. The two arms share identical ordered request entities, planned arrivals, image bytes and generation parameters. The cohort is reused MMMU traffic; the arrival/deployment repetitions are prospective. The offered rate was historically informed and frozen before these comparisons, rather than tuned on their outcomes. Execution order alternates deterministically between layouts; it is not randomized assignment. [E5–E7, E12]

All twelve arms completed. All 143,364 planned requests have successful terminal records and known input/output usage, with 64 output tokens each. Failed, timeout, unfinished and never-dispatched counts are zero. Within each pair, executed payloads and actual input/output token counts match by stable request ID. Both layouts have matching model/runtime identities and CPU allocation; cold-cache and physical-visual-work checks pass. The separate audit records 384 arm-consistency checks and 36 paired-identity checks. These are evidence-consistency results, not a scientific acceptance gate. [E6, E7]

Completion-window throughput counts successful done timestamps inside [60,420), divided by 360 seconds. Joint-reference violation accounting instead includes all planned arrivals in that interval, retaining all terminal outcomes and unknown-usage handling specified by the frozen reports. Every one of the 53,845 primary arrivals per layout remains in that denominator. Arrival-cohort completions including drain form a separate metric and are equal between arms within each pair; they are never substituted for completion-window throughput.

## Complete paired serving study: results

| Pair-level metric | 1E:3PD mean | 2E:2PD mean | Mean paired difference, 2E minus 1E | Direction across six pairs | Descriptive two-sided sign p |
| --- | ---: | ---: | ---: | --- | ---: |
| Fixed completion-window throughput, requests/s | 23.65185 | 24.93333 | +1.28148 | 6 higher / 0 lower | 0.03125 |
| Primary joint-reference violation fraction | 97.92871% | 1.39156% | −96.53714 percentage points | 0 higher / 6 lower | 0.03125 |
| All-wave successful TTFT p90, seconds | 23.46384 | 0.93331 | −22.53053 | 0 higher / 6 lower | 0.03125 |
| All-wave successful TPOT p50, ms | 15.92293 | 16.50828 | +0.58536 | 6 higher / 0 lower | 0.03125 |
| All-wave successful TPOT p90, ms | 16.97187 | 17.51741 | +0.54553 | 4 higher / 2 lower | 0.68750 |
| All-wave successful TPOT p99, ms | 18.07591 | 18.68630 | +0.61039 | 4 higher / 2 lower | 0.68750 |

Table caption: Complete six-pair finite-window observations. The independent statistical unit is the deployment/seed pair. Quantile entries average per-wave successful-request percentiles; they are neither pooled request percentiles nor primary-only distributions. Sign tests are unadjusted and descriptive, with no added victory threshold. Full per-seed records remain in E5.

The mean of pairwise throughput ratios is 1.054309, a descriptive 5.4309% relative increase; individual ratios range from 1.031868 to 1.075429. This is the mean of six ratios, not a pooled-request effect. The comparison supports the old frozen model's 2E:2PD recommendation relative to 1E:3PD under this offered-load regime. A single offered rate does not identify maximum capacity or an exact SLO boundary.

The outcome is not uniformly favorable across latency metrics. TPOT p50 increases in every pair. TPOT p90 and p99 each increase in four pairs and decrease in two. In particular, TPOT p90 improves in seeds 4120404 and 4120406; the common direction seen in the first three pairs must not be generalized to the final distribution. These differences coexist with lower observed TTFT and joint-reference violation fractions.

The operational references are TTFT 2 seconds and TPOT 50 ms. Actual-dispatch and planned-arrival conventions remain separate in the audit: the first seed's 2E arm has 314 versus 315 joint violations, and the sixth seed's 1E arm has 8049 versus 8050. Separate TTFT-only/TPOT-only rates and the primary unknown-usage field are unavailable in the frozen summary contract and remain null. They are not reconstructed from latency percentiles. [E5, E6]

Exact primary-cohort text agreement ranges from 82.3549% to 83.2290% across pairs. Matching payloads and token budgets do not imply identical answers, and text disagreement does not identify which answer is better. No semantic-quality evaluator was supplied. The original manuscript's Appendix E already separates answer-quality qualification; the new performance results retain that boundary. [E7, E10]

The six pairs are the replication units. For six nonzero differences, 0.03125 is the minimum attainable two-sided sign-test value. These unadjusted p values are descriptive and conditional on independent pair signs; deterministic alternating order is not randomization inference. No general significance, superiority or campaign-acceptance claim follows automatically.

## Positioning and existing manuscript scope

The direct contribution supported by these studies is an auditable encoder-demand measurement and fixed-budget deployment procedure with clearly delimited estimator behavior. Under fixed positive stage rates, maximum-utilization screening for two pools satisfies

```text
max{lambda/(e mu_E), lambda/((N-e) mu_PD)}
    = lambda/min{e mu_E, (N-e) mu_PD}.
```

Consequently, this restricted objective selects the same allocations as bottleneck-capacity maximization, including ties. The manuscript should credit this relation to EAServe-inspired screening and focus the comparison on obtaining stage rates, measurement scope, reuse and cost. Adapted RF/GPU-profiler comparisons are not reproductions of full ModServe serving; its complete manager includes CPU preprocessing. EPD-Serve's full simulator/three-pool runtime and EAServe's coupled configuration search are also outside these measured adaptations. [E8, E9]

The original manuscript already treats the forecast as a supplied input (§1 and Algorithm 1), controller handoff and live switching as future work (§6), hysteresis as an analytical result under its window/downtime model (§3.5 and Appendix A.2), and answer-quality qualification as a separate deployment check (Appendix E). Its §5.4 explicitly distinguishes highest tested SLO-compliant rungs from exact continuous stationary boundaries. The longer P1 replays strengthen four-GPU repetition and finite-window evidence; they should not be described as correcting an absence of those original distinctions. [E10]

The current studies do not empirically evaluate forecasting, dynamic controller integration or realized switching savings. These are scope boundaries rather than unfulfilled promises of the original experiments. Likewise, the second-encoder serial-latency test and eight-GPU allocation-law check should retain their stated endpoints, without being relabeled as service-capacity or cross-configuration calibration transfer.

## P2: predeclared configuration sensitivity

P2 evaluates 1E:3PD and 2E:2PD under an 8-GiB PD KV setting, with four H800 GPUs, 32 CPU-affinity slots, chunking 512, context 8192 and encoder concurrency one. The two seeds are 7120401 and 7120402, with deterministic reversed execution order. Each arm receives 300 seconds of frozen arrivals at 24.95 requests/s; completion-window throughput uses the fixed 180-second interval [60,240). Request entities and generation parameters are inherited from P1 without JPEG re-encoding during schedule preparation. [E13–E16]

All four arms and both pairs are complete and identity matched. All 29,778 requests have successful terminal records, known usage and 64 output tokens. Failed, timeout, unfinished and never-dispatched counts are zero. Cold-cache, physical-visual-work, counters, queue and cleanup checks pass. The separate audit records 128 arm-consistency checks and twelve pair-identity checks. All 8967 planned primary arrivals per layout remain in the joint-reference denominator.

| Pair-level P2 metric | 1E:3PD mean | 2E:2PD mean | Mean paired difference, 2E minus 1E | Direction across two pairs |
| --- | ---: | ---: | ---: | --- |
| Fixed completion-window throughput, requests/s | 23.66111 | 24.84722 | +1.18611 | 2 higher / 0 lower |
| Primary joint-reference violation fraction | 93.81822% | 0.00000% | −93.81822 percentage points | 0 higher / 2 lower |
| All-wave successful TTFT p90, seconds | 14.30498 | 0.39530 | −13.90968 | 0 higher / 2 lower |
| All-wave successful TPOT p50, ms | 15.99111 | 16.45575 | +0.46463 | 2 higher / 0 lower |
| All-wave successful TPOT p90, ms | 17.02289 | 17.52510 | +0.50220 | 2 higher / 0 lower |
| All-wave successful TPOT p99, ms | 18.08213 | 18.69065 | +0.60852 | 2 higher / 0 lower |

The mean of pairwise throughput ratios is 1.050240, a descriptive 5.0240% increase. The 1E joint-reference counts are 4478/4478 and 3934/4489, versus zero observed violations in both 2E arms. Actual-dispatch and planned-arrival joint counts agree. Arrival-cohort completions including drain remain a distinct metric and are equal within each pair. The operational references remain TTFT 2 seconds and TPOT 50 ms. Per-wave successful-request quantiles are not primary-only or pooled percentiles; separate component violation rates and primary unknown-usage fields remain unavailable in the frozen summary contract.

The unfavorable TPOT changes are present in both pairs. Exact primary text agreement is 82.5592% and 83.1588%; no semantic-quality evaluator was supplied. Same-direction nonzero effects have descriptive, unadjusted two-sided sign-test p=0.5, the minimum attainable with two independent pair signs. No scientific threshold, randomized assignment, long-horizon guarantee or general superiority claim is introduced.

This result is configuration sensitivity within P2. P1 and P2 also differ in seeds, arrival duration, primary-window length and deployment session, so the cross-phase difference cannot be attributed purely to increasing KV memory from 1 to 8 GiB. No separate PD calibration was validated for this change. The observations do not establish calibration transfer, optimization accuracy or a global capacity optimum. P2 remains separate from the six predeclared P1 pairs, and the new P0 fit did not directly drive either serving deployment.

## P3: post-planned single-arm long-window observation

We added a disclosed exploratory observation after P0 and the first P1 1E:3PD arm had been observed. The sole 2E:2PD layout follows the previously published frozen recommendation, rather than selecting the best newly measured arm. This extension does not replace P1 or P2 and is not a paired or confirmatory comparison. It was admitted only after all twelve actual P1 slots and four P2 slots had terminal records. [E17–E20]

Seed 8120401 uses four H800 GPUs, 32 CPU-affinity slots, 1-GiB PD KV memory, chunking 512, context 8192 and encoder concurrency one. The arrival interval lasts 1200 seconds at 24.95 requests/s; the fixed primary interval [60,1140) lasts 1080 seconds. All 30053 planned requests have successful terminal records, known usage, finish reason length and 64 output tokens. Failed, timeout, unfinished, never-dispatched and missing-terminal counts are zero. The unchanged frozen SSE audit passes 32 consistency checks, without adding a scientific threshold.

| Fixed P3 observation | Full [0,1200) | Primary [60,1140) |
| --- | ---: | ---: |
| All planned arrivals retained | 30053 | 27038 |
| Successful completions by done timestamp | 30021 | 27044 |
| Completion-time throughput, requests/s | 25.01750 | 25.04074 |
| Joint reference violations / planned arrivals | 199/30053 | 5/27038 |
| Joint-reference violation fraction | 0.662164% | 0.0184925% |

The full 199 violations remain reported alongside the primary five; 194 occur outside the predeclared primary cohort. Actual-dispatch and planned-arrival conventions agree. Arrival-cohort completions including drain are a separate numerator, yielding 25.04417/s for the full cohort and 25.03519/s for the primary cohort. They are not substituted for completion-window throughput. Cohort crossing accounts for the distinction between 27038 primary arrivals and 27044 done timestamps inside the primary time window. [E18, E19]

All-wave successful actual TTFT p90/p99 are 0.819768/1.732177 seconds, and TPOT p90/p99 are 17.225654/18.396185 ms. These summaries cover all 30053 successful observations, not a primary-only distribution. The server audit records 30053 first EC misses, zero first EC/resident hits and 30053 aggregate visual-forward calls/items. Physical events lack request IDs, so aggregate primary-time-window forward counts are not asserted as one-to-one primary-cohort bindings.

All twenty full-window and eighteen primary sixty-second bins are retained. Waiting-queue arithmetic sampled means and sampled peaks are reported separately per worker. The full-wave sampled peaks for E1/E2/PD1/PD2 are 4/3/26/39 requests; primary sampled peaks are 4/3/26/22. The full-wave PD2 peak and adverse edge-period reference violations are therefore not hidden by primary-only reporting. Samples are not continuous maxima or a proof of queue stability. [E17, E18, E21]

This is a single post-planned finite-window observation, with no paired effect, sign test or independent replication from requests/bins. It does not establish maximum capacity, semantic quality, production stability, a long-horizon SLO guarantee or controller performance. The new P0 fit did not directly drive it. The original manuscript's conditional theory, future-control scope and separate quality qualification remain unchanged boundaries.

## Final reserved-resource accounting

The final ledger records all eight known top-level campaign jobs as terminal and reports 16.750555556 reserved GPU-hours. The main allocation contributes 13.047777778 GPU-hours, the shared P2/P3 followup contributes 3.598888889 counted once, and the earlier qualification allocations contribute 0.103888889. Cancelled, failed and zero-duration records remain in the ledger; child batch/extern steps are not added again. [E22, E23]

Phase intervals partition their owning allocations together with unassigned intervals. Unassigned time is not relabeled as an assumed activity. These quantities measure reserved allocation time, including periods of CPU work and reserved devices; they are not GPU kernel busy time or monetary cost. P0 used two deployed GPU roles within a four-GPU allocation, and its reservation charges retain four GPUs. Neither the complete campaign total nor the combined P0 training/freeze/heldout/scoring charge is the cost of a single estimator. No new cost saving or estimator-specific cost advantage is inferred from this shared-capture campaign.

## Public reconstruction of the serving cohort

We provide a deterministic route from the immutable public MMMU validation release to the exact ordered 720-image cohort. The published row manifest fixes the public subset, validation row ID and image column for every slot. A fresh replay selects by these row identities; frozen image hashes serve as verification targets, not row-selection rules. This distinction resolves duplicate-prompt ambiguity without depending on the original private cohort files. [E24–E29]

The separate root replay scanned the 900 public validation rows, generated a fresh cohort without reading an original cohort JPEG or request file, and reproduced request-file SHA-256 `91c1a17aaee82b32a5b06ee6d6afd025d0171a66261a7787f3fce4e2632817e6` and persisted-JPEG concatenation SHA-256 `f0ea553e03d8e533fda33187c7417b9b79436437ce8166fdaa8d58871a5b701a`. A separate verifier reread all 720 generated JPEG files, matched every persisted-image hash, re-encoded all 720 current benchmark wire images and matched every corresponding hash. The source and verifier identities, all selected row IDs and actual generated-file checks are recorded in E26/E28.

This establishes input-byte reproducibility through the newly published fixed-row route. It does not recover the historical upstream sampling manifest or original preparation invocation, and the original historical HTTP payload bytes remain unverified. The current benchmark's wire-image identity must not be relabeled as historical HTTP equivalence. The original bundle inventory remains unchanged; root replay additions carry their own hashes. Recipes, row identities and verification reports are public; regenerated images and question text are not republished. These checks add reproducibility evidence, not a new performance or semantic-quality claim.

## Public evidence locators

Paths below are relative to the public evidence repository root. They identify exact bytes, independently of this document's eventual placement. The prose contains no private runtime paths or subjective review scores.

**E1 — P0 score and all original heldout rows.** `evidence/20261204-icml/results/p0-complete/results/p0-results.json`; SHA-256 `5b046e2469702f7d553e8a7944a486971515d2906094f864111fa7a12deeeacc`.

**E2 — P0 predictors frozen before heldout.** `evidence/20261204-icml/results/p0-training-frozen/results/p0-freeze/predictors.json`; SHA-256 `a94e9d974f4a15f91b901f7c69358922ca85594de12f246513fc1b76edb82c30`.

**E3 — Author-side P0 capture consistency audit.** `evidence/20261204-icml/results/p0-capture-audit/capture-audit-summary.json`; SHA-256 `507d9a6c445f3906ef25573bcb6199a8bb71b6dcd86c8d843142760cd11ded1a`. Its role is capture identity/completeness, not independent external scientific review.

**E4 — Retained retrospective estimator comparison.** `evidence/20261204-icml/prior_work/historical_estimator_comparison.json`; SHA-256 `4b6e3a81cdddc3ea10657a92e645d9a9522b8dcd4042ab90500d5eb704c63609`.

**E5 — Final six-pair frozen P1 summary.** `evidence/20261204-icml/results/serving-analysis-p1-final/summary.json`; SHA-256 `b8403ce509d7444d1a4458525fdbfe78cff538e2f622b074c13572ef4693d4a0`.

**E6 — Final separate P1 consistency audit.** `evidence/20261204-icml/results/serving-audit-p1-final/review.md`; SHA-256 `c6f8b7045ee62e3cf0d1af54665568557e3a091e560c88d35caff253a06537b6`.

**E7 — P1 raw/public provenance and descriptive text audit.** `evidence/20261204-icml/results/serving-audit-p1-final/provenance-and-text-audit.json`; SHA-256 `5b463bc032dabf48cf6056ba6b2f85b94da8f766a5ba156c61322ac7a4478cb6`.

**E8 — Measurement-boundary and restricted-objective analysis.** `evidence/20261204-icml/prior_work/README.md`; SHA-256 `2ba6d7f017eadb3e8ba06ddf697421be5046d33d0b5193b9772c8f8d81e9331c`.

**E9 — Immutable prior-work source locations.** `evidence/20261204-icml/prior_work/sources.json`; SHA-256 `73ec3c21977054ae1031747df0e1d6311dc74c6f33feee954aa9de608e13e336`.

**E10 — Original-manuscript claim-boundary locations.** `evidence/20261204-icml/review/original-claim-boundaries.md`; SHA-256 `9a26035118071402e0e72dff2c1c98d4c511535a7377c1f711da4544fe8f7e79`.

**E11 — Frozen plotting source.** `evidence/20261204-icml/analysis/figures/plot_evidence.py`; SHA-256 `aec87551afd8c99c6bf8b4c22b22cbe07d1daaf89358e307b938f75a9ac1dae5`.

**E12 — Predeclared campaign protocol.** `evidence/20261204-icml/plan/protocol.json`; SHA-256 `4e0c1366cd13ae6bc14cb47f460316d49698d81cf92a9e7eb5bdf5ef171ca131`.

**E13 — Final two-pair P2 frozen summary.** `evidence/20261204-icml/results/serving-analysis-p2-final/summary.json`; SHA-256 `36202390678d77173eb6f47ed4331425818ed7d95c8a8b9ba8440c1747e925d2`.

**E14 — Final separate P2 consistency audit.** `evidence/20261204-icml/results/serving-audit-p2-final/review.md`; SHA-256 `64b845e48de54670ef3176dfc4a0e3096efef73d063cb60cb477bd0843cc1b7b`.

**E15 — P2 provenance and descriptive text audit.** `evidence/20261204-icml/results/serving-audit-p2-final/provenance-and-text-audit.json`; SHA-256 `2f6636f5c6f1602c8ece44e45dea1e0d517cb5c20770ef4610cd2cf56edde557`.

**E16 — P2 captured environment and prerequisites audit.** `evidence/20261204-icml/results/serving-audit-p2-final/environment-and-prerequisites-audit.json`; SHA-256 `5a04ccbcae947ba3a1e8270f2077951dcd1b2bf8ad7e5737fa2646194162f763`. Its P3 content is limited to source/count/cleanup prerequisites, not P3 scientific evidence.

**E17 — P3 audited plotting-input index.** `evidence/20261204-icml/results/serving-audit-p3-final/audited-data-index.json`; SHA-256 `676899ac47ab7633ca8850a35f0d59446b4bee249eb04709e357239058a9c31f`.

**E18 — P3 unchanged frozen SSE consistency audit.** `evidence/20261204-icml/results/serving-audit-p3-final/audit-sse.json`; SHA-256 `edfc4c7cd33c430d15df0a4f920d24d2a02e091ec6423d4949aea1277b9ea8f5`.

**E19 — P3 full and primary descriptive counts.** `evidence/20261204-icml/results/serving-audit-p3-final/full-primary-observations.json`; SHA-256 `ee0f080b01c00572e8e3240d66ed1a8baeeb8b9bef97ae71a7290ef05fde43e2`.

**E20 — P3 captured environment, prerequisites and cleanup audit.** `evidence/20261204-icml/results/serving-audit-p3-final/environment-prerequisites-cleanup-audit.json`; SHA-256 `7fbbd6a3282fa31763ff52c530854e919b33142963b3d4afdb3df2944562f70f`.

**E21 — Frozen P3 diagnostic plotter.** `evidence/20261204-icml/stability/input_preparation/diagnostics/plot_stability.py`; SHA-256 `c78f137b117bfb5fa57f1386b906e0a54502c6e87c3eb6c7cbb56a8aa96e3c0d`.

**E22 — Final top-level resource ledger.** `evidence/20261204-icml/qualification/resource-final.json`; SHA-256 `3f27697a95f0c584fd2f13bbd9bd5842262a1a9384a7c3477ea5e5db1c50e675`.

**E23 — Final phase/allocation accounting.** `evidence/20261204-icml/qualification/resource-phase-accounting/final-allocation-accounting.json`; SHA-256 `01659501d635fb3b48413896cc15fa45a6917199ef83917938d32118346b8d5e`.

**E24 — Fixed ordered public row identities.** `evidence/20261204-icml/qualification/input-provenance/cohort-public-rebuild/ordered-public-row-identities.json`; SHA-256 `0c711fc92eea7de37f7c41168a99ad97df8c3670ff4ec101a855a4fd6790b5aa`.

**E25 — Unchanged public reconstruction builder.** `evidence/20261204-icml/qualification/input-provenance/cohort-public-rebuild/rebuild_public_v2.py`; SHA-256 `da37f569b41d44f2c35c614fdf92cfb3fc573b29510c0c2ab3a8adae632b0ac1`.

**E26 — Fresh root replay and generated-file verification.** `evidence/20261204-icml/qualification/input-provenance/cohort-public-rebuild/root-output-verification.json`; SHA-256 `85391540ffb388a77c481523fcd0b7da64d56ec3504af67967e9b60c75e531fb`.

**E27 — Root replay scope and original-inventory preservation.** `evidence/20261204-icml/qualification/input-provenance/cohort-public-rebuild/ROOT-REPLAY.md`; SHA-256 `2d4c98d7301d53fa8698acba189b9649f8a79c94c91afe7cb9f42d283de9706c`.

**E28 — Separate generated-file verifier.** `evidence/20261204-icml/qualification/input-provenance/cohort-public-rebuild/verify_rebuilt_outputs.py`; SHA-256 `4b36ddb39dff8d4c6340f11bae61d5b5c2bb8577fb9d4a29f02f94155b7a5315`.

**E29 — Reconstruction recipe, immutable dataset revision and limitations.** `evidence/20261204-icml/qualification/input-provenance/cohort-public-rebuild/README.md`; SHA-256 `16c2ea9d1481fc12c62050a4ac5eb1299e0b636e7076bf7d9d68cb813d0d04d3`.

The publication-ready figures are `evidence/20261204-icml/results/p0-figures/p0-anchor-rates.svg` (SHA-256 `12f00d590a2ea4bcf5f8edbc7b6ddab42cbce9c46823d9abfdc66a01632b1d9d`), `evidence/20261204-icml/results/p0-figures/p0-mape.svg` (SHA-256 `581ff5aee4caac3204a4f8e591f9dddac27206f98e8a015178319c5a1772bfa3`), and `evidence/20261204-icml/results/p1-figures/paired-serving.svg` (SHA-256 `0ba3dbbcc40e6ff48d8e9c340581570533bda3d7d13783d0871fd75f7aea5549`).
