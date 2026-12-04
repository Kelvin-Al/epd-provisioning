# Independent replay and descriptive comparison

This program is separate from the frozen predictor implementation. It never imports
or executes that predictor, starts resources, chooses a new method, or fits service
outcomes. Dependencies: Python 3.10+ and numpy. Development/qualification uses only
clearly synthetic fixtures. Real validation inputs must remain unopened until the
root operator explicitly unseals them.

## Replay before prediction-review tokens

```text
python compare_frozen.py replay --freeze <FREEZE_A_JSON> --inputs <N1_PROFILE_JSON> <UNIT_COST_JSON> --source-root <CODE_ROOT> --raw-root <CALIBRATION_ROOT> --rule-freeze <RULE_JSON> --expected-freeze-sha <FROZEN_SHA256> --output <NEW_A_REPLAY_JSON>
python compare_frozen.py replay --freeze <FREEZE_B_JSON> --input-dir <NORMALIZED_PROFILES_DIR> --source-root <CODE_ROOT> --raw-root <CALIBRATION_ROOT> --rule-freeze <RULE_JSON> --expected-freeze-sha <FROZEN_SHA256> --output <NEW_B_REPLAY_JSON>
```

`--inputs` supplies exact paths; `--input-dir` supplies exact basenames from the
freeze's `input_files` list, without discovering other result files. For A the input
directory alternative works only when its baseline and unit-cost files are in the
same directory. `<CODE_ROOT>/predictor_implementation/` must contain the exact
frozen predictor/reducer. `<CALIBRATION_ROOT>/<CELL>/` contains each normalized
profile's raw `source_files`. Optional identity checks are explicitly reported as
unchecked when omitted; a numerical match alone does not establish full provenance.

The replay verifies input-file SHA256, canonical rule SHA256, source SHA256, optional
preprofile rule identity, and optional raw-calibration file SHA256. It independently
recomputes the frozen arithmetic: Lagrange interpolation at the three declared
anchors, closed-form affine least squares with the declared endpoint constraint,
shared GPU/worker curvature, resource normalization, unit-cost repeat selection,
additive N/P/X transformations, and each available point prediction. B's stored
resource curves are checked at all three anchors plus V=2304. A's direct-saturation
abstention remains an abstention. This repeats the original calibration calculation;
it does not refit or search using validation data.

The explicit numeric tolerances are only floating-point arithmetic tolerances.
They are not scientific accuracy or improvement gates. A mismatch is retained in
the output and the CLI exits with code 2. The independent replay currently covers
point predictions/resource curves, **not a second implementation of the bootstrap**.
It cannot establish temporal precedence on its own: the controller still binds
publication/review tokens and forbids service before both freezes.

## Comparison, only after unsealing

```text
python compare_frozen.py compare --freeze-a <FREEZE_A_JSON> --freeze-b <FREEZE_B_JSON> --arms <AUDIT_INDEX_JSON> --artifact-root <AUDIT_ROOT> --validation-root <VALIDATION_ROOT> --output <NEW_COMPARISON_JSON>
```

The index explicitly lists reviewed reports and their SHA256. It does not discover
or select attempts from outcomes:

```json
{"schema_version":1,"arms":[
  {"file":"seed-9120401-N1/attainment.json","sha256":"<HASH>"}
]}
```

Missing reports leave their planned slots `not_run`. Duplicate actual slots cause
an error; an independent auditor must resolve and retain all actual attempts rather
than let this program select a favorable retry. The full target inventory remains
N/P/X × pool1/4 × seeds9120401/9120402, including a budget-limited nine-arm fallback.

Each report follows `qualify_attainment.py`: `placement`, `pool_workers`, `seed`,
`cell`, `qualification`, `observed.full/primary`, `isolated`, and `source_sha256`.
`capture_complete=true` plus frozen consistency-audit `PASS` permits descriptive
error calculation. An attainment verdict of `INCONCLUSIVE` is preserved and does
not remove such descriptive observations. Consistency failures/missing capture
remain visible with null scored errors; they never become model successes.

With `--validation-root`, source labels map to `<ROOT>/<SEED>-<CELL>/`: final
deployment-relative `service/`, `isolated/`, `traces/`, `epd-profile/`, `status.json`,
metrics and EC-audit paths remain literal. Compatibility `client/` maps to
`service/` and `deployment/` maps to the deployment root. Raw source
hashes are rechecked. External/unrecognized audit references remain explicitly
unchecked and bound only through the report's SHA256. Without that option, report
SHA identities are checked but raw sources and workload identities are not claimed
to have been independently reverified.

When raw client run metadata is available, the program checks the service input
manifest, generation/model parameters and client source against Freeze B, as well
as service V=2304, concurrency32 and duration300. A contradiction is an identity
error. Unknown identity is recorded as unknown, not silently treated as verified.

## Measurements and reporting

- Every planned arm is retained with status/qualification, full and primary window
  observations, and isolated sample counts. Primary error uses encoder-ready
  completions in fixed [60,240), denominator180 seconds. Separate error columns use
  full E+PD SSE completion rate over the same fixed window. Neither uses drain as
  the throughput denominator. Fixed-window counts/rates are arithmetically checked.
- Frozen A and B remain separate. Each of six methods retains predicted rate,
  frozen status, signed error `prediction-observation`, absolute error, signed
  relative error and absolute relative error. Relative quantities are fractions,
  not percentages. A zero observed rate keeps its absolute error and an undefined
  relative error. Summary denominators explicitly show numeric qualified slots
  out of all12; abstentions/missing/zero-relative cases are not hidden.
- P-minus-X isolated comparisons distinguish API ingress→native `output_ready`,
  encoder API return, and full E+PD SSE elapsed time. Missing native-ready stays
  null: API return is not its fallback. A's elapsed diagnostic predicts only the
  encoder-ready target, not SSE. Differences are descriptive; no equivalence margin
  or statistical claim is introduced.
- For each seed block, the output reports pool4-minus-pool1 response for each
  placement and `(P4-P1)-(X4-X1)` interaction, beside fixed A/B predictions and
  signed response error. All qualification flags remain visible. Requests and
  60-second bins are not independent repetitions; the unit is a fresh deployment
  within a seed block. There are no p-values or result-selected tests.
- Same-basis trace/component differences are reported numerically across both
  freezes. Equality is not an accuracy win. Direct saturation/simple X may perform
  better; no ranking-based exclusion, new fitting, or new victory threshold occurs.

Encoder-ready completion is an aggregate instantaneous-event count, with the
independent auditor's binding/coverage qualifications. It is not silently converted
into a per-request native-ready timestamp during concurrent service. Qualification
and finite-window completion do not establish stationary capacity, effective
independent CPU cores, answer quality, a production optimization or a controller.

## CPU qualification

```text
python -B -m unittest -v test_compare_frozen
```

Tests use only `predictor_implementation/selftest_evidence/` and temporary synthetic
objects. They cover independent A/B replay, hash/prediction mutation, all12 slots,
missing/ineligible/zero-rate retention, direct-saturation abstention, paired block
arithmetic, equivalent trace algebra, distinct latency boundaries and rejecting
unhashed real-report inputs. Replay output files named `*-synthetic-*` are fixture
evidence, never scientific results.
