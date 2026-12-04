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
  primary window. These runs are ongoing; terminal-arm captures and independent audits
  are retained. Request/deployment failures remain part of
  accounting; partial pairs cannot support paired inference.
- **Historical evidence:** `historical/` and `prior_work/` preserve the unfavorable
  CPU-inclusive RF and direct-saturation comparisons. They are retrospective analyses,
  separate from P0 and P1.

The four-H800 allocation activates two GPUs during P0. Allocated GPU-hours and active
experimental GPU-hours must be reported separately. The qualified host may be shared;
these measurements do not establish host-independent performance.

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

## P1 interim paired observations

The first three of six planned seed/deployment pairs are audited in
`results/serving-audit-progress03/` and summarized without changing the frozen
design in `results/serving-analysis-progress03/`. They are an interim capture,
not the final six-pair result. Fixed completion-window throughput averages
23.4667 requests/s for 1E3PD and 25.0343 for 2E2PD; the mean paired ratio is
1.06683. TPOT p90 increases in all three pairs. Primary-window exact response
text agreement is approximately 82-83%, despite matching fixed token counts
and request payloads. This is not evidence of preserved answer quality.
With three independent seed/deployment pairs the two-sided sign-test p-value
is 0.25; requests are not independent experimental replicates. Deterministic
alternating order is not randomized assignment. Final inference must retain
all six planned seeds and every attempted arm.

A later progress capture, `results/serving-analysis-progress04/`, contains
four complete pairs plus one unpaired arm. The fourth pair has lower TPOT p90
for 2E2PD, so the three-pair direction does not generalize to every pair. Its
mean four-pair fixed-window throughput difference is +1.49375 requests/s;
the descriptive sign-test p-value is 0.125. All planned seeds remain listed.
These progress snapshots remain distinct from the eventual complete result.

## Reproduction and qualifications

`harness/` is the executed code freeze, `prepared/` contains the exact prepared inputs,
and `validator/` contains independent consistency checks. Runtime/checkpoint/container
identities are in `qualification/` and `prepared/runtime-qualification.json`.
`code-manifest.json` inventories the original executed capsule at commit
`3af3f4b2f4cb0418f85304ac9254491be8b8c847`; it is not a rolling inventory of
later validators, metadata or analysis added to this evidence branch. Verify
those original entries against that Git revision and use subsequent frozen
manifests for their respective extensions. The independent replay found five
CRLF/LF-only publication variants; all executed harness bytes match. Exact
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
