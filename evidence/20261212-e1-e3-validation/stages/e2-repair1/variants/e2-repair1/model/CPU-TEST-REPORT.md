# CPU preparation and integration handoff

Author: Codex subagent `positive_calibration`, implementer. Exact runtime model
and reasoning-effort identifiers were not supplied to this subtask; no model
admission or independent-review approval is asserted here.

All changes are confined to this model slice. No actual calibration capture or
heldout result was read, and no GPU, SSH, Git, publication, original forecast,
shared predictor, frozen validator, LaTeX or PDF operation was performed.
Scientific status is `INCONCLUSIVE`; fresh prospective measurement and
independent review remain outstanding.

The final checked content ran on CPU with Python 3.14.6 / NumPy 2.4.6:

| Check | Completed result |
| --- | --- |
| `python -B -m unittest test_original_ols test_nonnegative_variant` | 59 tests, exit 0, 8.214 seconds |
| `python -B -m ruff check freeze_forecast.py nonnegative_lstsq.py test_nonnegative_variant.py` | All checks passed, exit 0 |

The 35 original synthetic tests run against the byte-identical OLS snapshot.
The 24 new tests cover analytic NNLS boundary/interior answers, nonorthogonal
support refitting rather than coefficient clipping, raw V-squared conditioning,
duplicate/zero columns and deterministic exact-objective ties, tiny-response
underflow, invalid inputs and numerical failures, polynomial degree/support,
unchanged complete OLS output, no partial-anchor rescue, source-lock and loaded
byte binding, forbidden outcome paths before read, source mutation after
original freeze, E2 primary projection, E3 projection rejection, and fresh-only
output. All fixture data are synthetic and temporary.

An initial system-alias invocation could not launch Python; the explicit CPU
interpreter rerun succeeded. Initial lint found one unused test import, which
was removed. The final 59-test and lint run above covers the resulting content.

The runtime source hashes checked in this run are:

| File | SHA-256 |
| --- | --- |
| `freeze_forecast.py` | `3b5ae22793023510e9144fa44341923785acc1b668f2c0f86d51706da15b1e94` |
| `original_ols.py` | `41fd2b744db42b73e156532f0314ef505e5e06ae82eb1339880bf95b597cd72b` |
| `nonnegative_lstsq.py` | `1f2aa1e09a441d5b4ed3b4d051ea33944c1eaef1a1057ebe74a791ae889af778` |
| `test_nonnegative_variant.py` | `21877dd74de6485b6e59ae5deefacecdce4e52f2c8bebda8f603802ec8e54d0b` |
| `test_original_ols.py` | `23eea160407f4f3d6fc47bb1807eca354f435a302e272b1a9d0f9c3257fda70f` |

The parent may integrate a **new E2-repair1-only runner** after reviewing this
slice, completing original E2/E3 unchanged, and checking accepted scope and
remaining budget. The interface is:

```text
python -B SOURCE_DIR/freeze_forecast.py --stage e2 \
  --campaign-root RUNROOT --calibration-index FRESH_INDEX.json \
  --prepared PREPARED_INPUTROOT --token-log CPU_TOKEN_LOG.json \
  --source-lock SOURCE_LOCK.json --source-lock-sha256 SOURCE_LOCK_SHA \
  --primary-nonnegative-e2 --output FRESH_E2_REPAIR1_FORECAST.json
```

All paths are supplied at runtime. All source, input and output paths must be
within `RUNROOT`. Output must be fresh, with a regular existing parent directory,
and outside the prepared/code protected input paths.

The source-lock JSON must have exactly this runtime-source inventory:

```json
{
  "schema_version": 1,
  "estimator_id": "nonnegative_coefficients_v1",
  "files": {
    "freeze_forecast.py": {"path": "<campaign-relative-source-dir>/freeze_forecast.py", "sha256": "<entry-sha256>"},
    "original_ols.py": {"path": "<campaign-relative-source-dir>/original_ols.py", "sha256": "<original-ols-sha256>"},
    "nonnegative_lstsq.py": {"path": "<campaign-relative-source-dir>/nonnegative_lstsq.py", "sha256": "<solver-sha256>"}
  }
}
```

Each path must match the actual executing entry/sibling location, not merely
another file with equal bytes. The supplied lock SHA hashes the entire exact
lock-file bytes, including any newline. The new calibration index preserves
all original required fields and adds this required binding:

```json
{"stage": "e2", "prospective_variant_source_lock_sha256": "<exact-source-lock-sha256>"}
```

This binding alone does not prove prospective chronology. Freeze the reviewed
sources/lock and plan before acquiring fresh source-qualified calibration, and
bind those new captures and the unchanged five-anchor input matrix in the new
index. A common separately corrected serial reader may supply both estimators
in a new run; this slice does not modify that reader or its qualification.

With `--primary-nonnegative-e2`, top-level `kind:e2_frozen_forecast`, `stage`,
`runtime_descriptor`, `source_sha256`, `calibration_index_sha256`, input hashes,
`fit_inputs`, `fit_models`, `forecasts`, status and abstentions preserve the
legacy E2 layout expected by a source-bound scorer. Root predictor SHA identifies
the actual new entry; the source map also binds its siblings/lock. Top-level
`fit_models`/`forecasts` are explicitly NNLS-primary, while both full outputs
remain under `named_estimators.original_ols` and
`named_estimators.nonnegative_coefficients_v1`. The new version, fit method,
primary estimator and projection label disclose the changed model. Original
OLS numbers and negative-point abstentions remain intact within that named
output. `outputs` is empty and E3 primary projection is forbidden.

Without the explicit primary flag, output is sensitivity-only under a new
kind, with both models in `estimators` and no root materializable rates. No
default serving or acceptance path is changed. `DESIGN.md` records numerical
choices and the additional monotonic/convex shape assumption.
