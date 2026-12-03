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
  frozen eligibility checks. Held-out capture is running; no estimator ordering is claimed here.
- **P1 long cold-cache serving:** six predeclared Poisson schedules, fresh 1E:3PD and
  2E:2PD deployments in alternating order, 480-second arrivals and a fixed 360-second
  primary window. These runs are pending. Request/deployment failures remain part of
  accounting; partial pairs cannot support paired inference.
- **Historical evidence:** `historical/` and `prior_work/` preserve the unfavorable
  CPU-inclusive RF and direct-saturation comparisons. They are retrospective analyses,
  separate from P0 and P1.

The four-H800 allocation activates two GPUs during P0. Allocated GPU-hours and active
experimental GPU-hours must be reported separately. The qualified host may be shared;
these measurements do not establish host-independent performance.

## Reproduction and qualifications

`harness/` is the executed code freeze, `prepared/` contains the exact prepared inputs,
and `validator/` contains independent consistency checks. Runtime/checkpoint/container
identities are in `qualification/` and `prepared/runtime-qualification.json`.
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
