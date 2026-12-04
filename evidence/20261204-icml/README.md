# Prospective ICML evidence follow-up

Governing scope and deadline: [issue 2](https://github.com/Kelvin-Al/epd-provisioning/issues/2).
This isolated evidence branch leaves earlier PRs, branches and historical captures unchanged.
The campaign verdict remains **INCONCLUSIVE** until the declared experiments and independent
qualification have been assessed. An execution check or fitted model is not a service-performance verdict.

## Evidence chain

| Record | Immutable provenance |
| --- | --- |
| Historical audit, qualification and initial protocol | `37b398a604037d94fe60dd88b25dfd437a276012` |
| Executed harness and explicit seed amendment | `3af3f4b2f4cb0418f85304ac9254491be8b8c847` |
| Actual inputs, model-byte manifest and independent validator v1.0.4 | `0f9852f05815a1881f8a90db7a52933616f17bf7` |
| All seven training anchors and fixed predictions, before held-out inference | `1f3c54bd03029e2aa19502ce75badda78fbae4b5` |
| Complete held-out capture and independent arithmetic replay | `c12197d202d28ef74a9add5145df9fda3599f47f` |

The initial protocol is retained unchanged. `plan/amendment-0001.json` explicitly
supersedes its preliminary seed lists with the actual deterministic config and waves,
before any prospective inference. `plan/prepared-manifest.json` binds every prepared
input; its SHA-256 is `9e97b2ea828323237a4d049f807944b318a1649fe09f682c9e62c881744f8e44`.
The fixed predictor SHA-256 is
`a94e9d974f4a15f91b901f7c69358922ca85594de12f246513fc1b76edb82c30`.
The controller verified publication tokens before training and again before held-out capture.

## Experiments and current disposition

- **P0 calibration and extrapolation:** seven training anchors, three held-out
  interpolation anchors, three extrapolation anchors, two held-out repeats. Mechanistic
  lanes, free quadratic X, quadratic G, adapted ModServe RF-X/RF-G, and direct saturation
  fitting share calibration observations. All seven training anchors passed the original
  frozen eligibility checks. All twelve held-out rows are complete and eligible, with
  all three anchors qualified in each regime. Complete data and independent arithmetic
  replay are retained under `results/p0-complete/` and `results/p0-root-independent-replay.json`.
- **P1 long cold-cache serving:** six predeclared Poisson schedules, fresh 1E:3PD and
  2E:2PD deployments in alternating order, 480-second arrivals and a fixed 360-second
  primary window. All six pairs / twelve arms are complete and independently
  audited; final results and every earlier progress capture are retained.
  All planned requests and deployment attempts remain in the accounting.
- **P2 configuration sensitivity:** both predeclared pairs / four arms completed
  at 8-GiB PD KV memory with 300-second arrivals and a 180-second primary window.
  They are reported separately from P1, including unfavorable TPOT observations.
- **P3 post-planned observation:** one 1200-second 2E2PD arm with a fixed
  1080-second primary window is running. This exploratory extension has no
  paired inference and does not replace P1 or P2.
- **Historical evidence:** `historical/` and `prior_work/` preserve the unfavorable
  CPU-inclusive RF and direct-saturation comparisons. They are retrospective analyses,
  separate from P0 and P1.

P0 uses two deployed GPU roles inside a four-H800 reservation; P1/P2/P3
use four deployed roles. Allocation GPU-hours include idle reserved devices and
preparation/teardown; they are not kernel busy time. The qualified host may be
shared, and these measurements do not establish host-independent performance.

## P0 descriptive results

MAPE first averages the two observed rates at each anchor, then weights the three
anchors in each regime equally. These are scoped point estimates, without a new
superiority threshold.

| Estimator | Interpolation MAPE, 3/3 anchors | Extrapolation MAPE, 3/3 anchors |
| --- | ---: | ---: |
| Components | 6.2095% | 3.1207% |
| Frozen X only | 6.2095% | 3.1207% |
| Free quadratic X | 6.2051% | 3.1126% |
| Quadratic G | 34.9446% | 22.6180% |
| Direct saturation | 1.9684% | 2.1450% |
| Adapted RF X | 8.7991% | 70.4074% |
| Adapted RF G | 38.3267% | 107.4127% |

The mechanism-guided curve has lower extrapolation error than the adapted forests in
this setting. Direct saturation has the lowest point error in both regimes, and free
quadratic X is slightly more accurate than components. The full model and its frozen
X curve coincide on all six held-out predictions. This experiment does not establish
an accuracy benefit from decomposing the additional lanes, or from sharing GPU/CPU
curvature over a direct CPU-inclusive quadratic. The compact two-moment arithmetic
also applies to the CPU-inclusive quadratic baseline under the same dominant-lane
assumptions. Preserve these comparisons in any manuscript revision.

Across all 38 training/held-out waves, 15,632 generated JPEGs, native successful
requests and physical visual forwards reconcile exactly. No generated training/test
JPEG hash overlaps, counter resets or missing queue fields were detected. Capture
completeness and prediction arithmetic remain distinct from scientific superiority.

## P1 complete six-pair observations

All six predeclared seed/deployment pairs and twelve arms completed. The final
raw derivative is `results/serving-p1-complete/`; final independent audits,
the unchanged six-seed summary and figures are under
`results/serving-audit-p1-final/`, `results/serving-analysis-p1-final/` and
`results/p1-figures/`. Earlier progress captures remain historical snapshots.

At the declared 24.95 requests/s offered load, each arm has 480 seconds of
arrivals and a fixed [60,420) measurement interval. The table gives equally
weighted deployment/seed-pair observations, not pooled-request inference.

| Metric | 1E3PD mean | 2E2PD mean | Mean paired difference | Descriptive exact sign p |
| --- | ---: | ---: | ---: | ---: |
| Fixed completion-window throughput | 23.65185 req/s | 24.93333 req/s | +1.28148 req/s | 0.03125 |
| Primary actual-dispatch joint-reference violations | 97.92871% | 1.39156% | -96.53714 percentage points | 0.03125 |
| All-wave successful TPOT p50 | 15.92293 ms | 16.50828 ms | +0.58536 ms | 0.03125 |
| All-wave successful TPOT p90 | 16.97187 ms | 17.51741 ms | +0.54553 ms | 0.68750 |

The mean within-pair throughput ratio is 1.054309, with all six differences
positive. TPOT p50 increases in all six pairs; p90 worsens in four and improves
in two. All 143,364 planned requests have successful terminal records and known
usage; failed/timed-out/unfinished/never-dispatched counts are explicitly zero.
Each layout retains all 53,845 primary arrivals in its violation denominators.
The operational references are TTFT 2 seconds and TPOT 50 milliseconds.

All 420 frozen consistency checks pass. This is evidence consistency, not a
scientific superiority gate. Exact p-values are unadjusted descriptive results
conditional on independent pair signs; deterministic alternating order is not
random assignment. Fixed-window throughput is distinct from primary-arrival
completions including drain. These are finite-window observations at one load,
not estimates of maximum capacity or a long-horizon guarantee.

Primary exact-text agreement ranges from 82.3549% to 83.2290%, despite matched
payloads and 64-token outputs. This audit does not assign a semantic-quality
direction. The original manuscript already separates answer-quality checks
and future controller integration; see `review/original-claim-boundaries.md`.
An independent root arithmetic replay verifies all thirteen summary metrics.

The main allocation completed naturally after the measurement driver finished;
the explicit release check found it already COMPLETED and issued no cancellation.
P2 and P3 remain separately scoped extensions rather than additional P1 pairs.

## P2 complete configuration-sensitivity observations

Both predeclared P2 seed/deployment pairs completed with 8-GiB PD KV memory,
512-token chunks, context 8192 and 300-second arrival waves. The primary
window is [60,240), lasting 180 seconds. Final raw derivatives, audits,
two-seed summary and figures are under `results/serving-p2-complete/`,
`results/serving-audit-p2-final/`, `results/serving-analysis-p2-final/` and
`results/p2-figures/`. All 29,778 planned requests succeeded with known usage
and 64 output tokens. Every one of 8,967 primary arrivals per layout remains
in its joint-reference denominator. All 140 frozen consistency checks pass.

| Metric | 1E3PD mean | 2E2PD mean | Mean paired difference |
| --- | ---: | ---: | ---: |
| Fixed completion-window throughput | 23.66111 req/s | 24.84722 req/s | +1.18611 req/s |
| Primary joint-reference violation fraction | 93.81822% | 0% | -93.81822 percentage points |
| All-wave successful TPOT p50 | 15.99111 ms | 16.45575 ms | +0.46463 ms |
| All-wave successful TPOT p90 | 17.02289 ms | 17.52510 ms | +0.50220 ms |

The mean within-pair throughput ratio is 1.050240. Throughput is higher and
joint-reference violations lower in both pairs; TPOT p50/p90 are higher in
both pairs. With n=2, the descriptive two-sided sign-test value for each of
these common directions is 0.5, the minimum attainable value. Primary exact
text agreement is 82.5592% and 83.1588%; no semantic-quality direction is
assigned. The independent root arithmetic replay matches all thirteen metrics.

This is separately reported configuration sensitivity. P1 and P2 also differ
in seeds and wave/window lengths, so their between-study differences do not
isolate a causal KV-memory effect. No new PD calibration, global-optimality
proof, cross-configuration prediction accuracy or full-prior-system comparison
is supplied. The appended P3 observation remains a single post-planned arm.

## Reproduction and qualifications

`harness/` holds the original staged source freeze, `prepared/` contains the exact prepared inputs,
and `validator/` contains independent consistency checks. Runtime/checkpoint/container
identities are in `qualification/` and `prepared/runtime-qualification.json`.
`code-manifest.json` inventories the original executed capsule at commit
`3af3f4b2f4cb0418f85304ac9254491be8b8c847`; it is not a rolling inventory of
later validators, metadata or analysis added to this evidence branch. Verify
those original entries against that Git revision and use subsequent frozen
manifests for their respective extensions. The independent replay found five
CRLF/LF-only publication variants; all staged harness inventory bytes match.
The actual spooled outer wrapper is mapped separately below. Exact
original variants and an explicit hash mapping are retained under
`qualification/source-inventory-replay/`, without rewriting the original
manifest or normalizing away its byte differences.
The historical cohort recipe and its remaining reconstruction gaps are
documented in `qualification/input-provenance/cohort-reconstruction/`.
The original 720-row cohort is verified; its upstream selection manifest and
original image-library versions remain unverified. Persisted JPEG identity
does not establish historical HTTP wire-payload identity.
The actual spooled batch script is retained in the training snapshot under
`results/p0-training-frozen/qualification/`. It predates the later launch-template
flock correction; that correction is explicitly separate under `patch/future-template-lock/`
and was not applied to the running job. Protocol review is under `review/`.

Public captures are sanitized derivatives. Each snapshot's `capture-provenance.json`
records original and published hashes and redaction labels. Raw originals are retained
privately. Numerical samples, errors, failures and unsuccessful attempts are preserved.
Original linked-file hashes should not be silently reinterpreted as hashes of redacted files.

The supplementary P0 audit initially assumed one native ready-check probe. Actual
container logs disable ready checks, warmups and probe traffic. All fourteen training
waves have exactly N planned/generated JPEGs, N native requests and N successful physical
forwards. `plan/measurement-clarifications-0002.json` corrects the assumption; the v1
false-positive audit is preserved alongside v2. No executed fit, rate, seed, sample or
window was changed. The v2 training audit detected no completeness findings.

## Interpretation boundaries

An adapted stage estimator is not a full ModServe or EPD-Serve system reproduction.
For identical fixed stage rates, the restricted EAServe utilization screen and bottleneck
allocator select the same integer splits. This campaign measures estimator inputs and
declared deployment behavior rather than claiming a new allocation optimum.
Finite static replays do not test forecasting, controller hysteresis, answer quality,
cross-model transfer, or long-term SLO guarantees. The manuscript response outline in
`review/revision-outline.md` keeps all prospective-result placeholders unresolved.
