# Prospective nonnegative-coefficient sensitivity variant

This is preparation for a **new prospective estimator**, not a correction of a
frozen original forecast or validation of the paper's Algorithm 2. Scientific
status remains `INCONCLUSIVE`. No GPU experiment, campaign acceptance, physical
capacity, service/SLO or performance claim is established by these CPU tests.

`original_ols.py` is an exact byte copy of the original predictor. Its SHA-256 is
`41fd2b744db42b73e156532f0314ef505e5e06ae82eb1339880bf95b597cd72b`.
The original OLS fits, forecasts, nonpositive-point abstentions, single-PD
reference, split scoring and direct-response comparator remain separately
visible. Existing original forecasts are never overwritten.

The variant minimizes the same equal-weight five-anchor squared residuals,
subject to nonnegative polynomial coefficients. M/P retain their two-coefficient
affine form; X/G/serial retain three-coefficient quadratic form. V is first
scaled by 4096 as before. Every matrix column is additionally divided by its L2
norm, and response values receive a positive common scale. These positive
scalings preserve both the minimizer and nonnegative-coefficient constraint;
coefficients are transformed back to the original scaled and raw V bases.

Nonnegative coefficients imply a nondecreasing curve for positive V, and a
convex curve for a quadratic. This is a stronger prospective shape assumption,
not a consequence proved by calibration data. It can underfit saturation or
other nonmonotonic behavior. It is fixed for all five lanes without choosing
degrees, constraints, anchors or regularization based on an outcome.

The solver enumerates all four/eight coefficient supports, solves each
independent free-column least-squares problem and rejects negative free
coefficients. It does not clip an OLS fit. KKT checks use
`64 * float64_epsilon * max(matrix_shape)` on the normalized system, solely for
floating-point certification. Exact equal floating-point objectives choose
fewer free columns, then the lower a/b/c support bit mask; small objective
improvements are retained. Singular supports are skipped, and no certified
candidate or numerical failure yields an explicit abstention. Diagnostics,
scales, support masks and tie rule are recorded per fit.

Only the original source-qualified complete five-anchor graph is eligible. A
missing or invalid source anchor cannot produce a partial lane fit; a numerical
failure clears that B's constrained lane model. Target support and strict
positive-point checks remain in force. No heldout outcomes enter either fit.
The original direct-calibration-response OLS diagnostic is retained unchanged;
the nonnegative variant applies only to M/P/X/G/serial.

The entry executes the exact sibling bytes it records, then requires a supplied
source-lock SHA, an exact three-file source inventory, matching runtime paths,
and the same lock SHA in `prospective_variant_source_lock_sha256` of the new
calibration index. Actual disk bytes and every inherited source are rechecked
before output. The original source firewalls remain unchanged; the wrapper also
rejects outcome-scoped calibration-index and source-lock paths before reading.
Source binding does not prove chronology or GPU data freshness: the run owner
must freeze the reviewed source before acquiring new calibration captures and
check the accepted budget/scope separately. Old calibration is not authorized
for a new prospective performance conclusion.

Default output has kind `prospective_physical_constraint_sensitivity_freeze`,
`estimators.original_ols` and `estimators.nonnegative_coefficients_v1`, and empty
top-level `outputs`. It cannot supply the existing E3 materializer with rates.

`--primary-nonnegative-e2` explicitly selects a new E2-only legacy-schema
projection for a separately frozen static-schedule E2 run. Root `forecasts` and
`fit_models` come from NNLS; `runtime_descriptor`, calibration/input identities,
and the inherited source graph are retained. Root predictor identity binds the
actual entry, and `source_sha256` additionally binds all helper/legacy bytes and
the source lock. Both full outputs remain under `named_estimators`; version,
`fit_method`, `primary_estimator` and `projection_kind` label the changed
estimator. This flag rejects E3 before calibration reads. Top-level `outputs`
remain empty. No existing forecast, scorer, validator or materializer is edited.

Example after a separately approved fresh source/data freeze:

```text
python -B freeze_forecast.py --stage e2 --campaign-root RUNROOT \
  --calibration-index FRESH_INDEX.json --prepared INPUTROOT \
  --token-log TRAFFIC.json --source-lock SOURCE_LOCK.json \
  --source-lock-sha256 SOURCE_LOCK_SHA --primary-nonnegative-e2 \
  --output FRESH_FORECAST.json
```

The source lock is a JSON object with `schema_version:1`,
`estimator_id:"nonnegative_coefficients_v1"`, and `files` mapping exactly
`freeze_forecast.py`, `original_ols.py`, `nonnegative_lstsq.py` to objects with
campaign-relative `path` and SHA-256 `sha256`. Paths must identify the actual
three executing files within `RUNROOT`. The calibration index must carry that
lock digest under `prospective_variant_source_lock_sha256`. Output must be fresh,
owned, and outside the protected prepared/code input paths.

Run the synthetic checks from this directory:

```text
python -B -m unittest test_original_ols test_nonnegative_variant -v
python -B -m ruff check freeze_forecast.py nonnegative_lstsq.py test_nonnegative_variant.py
```

`test_original_ols.py` is the original synthetic suite with only its import
redirected to the exact OLS snapshot. Fixture files are private temporary files
within this slice and are removed after each test. Tests acquire no models,
network resources, remote sessions or GPU resources.
