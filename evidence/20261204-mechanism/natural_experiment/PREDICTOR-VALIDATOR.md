# Separate natural fixed-point predictor and validator

This is a separately frozen, post-planned study of a new input/configuration
point. It uses no auxiliary CPU work, native media-pool sizes 1/4, 5600-square
solid RGB JPEGs, global MM min/max 1,806,336 pixels, and **native measured**
visual tokens 2304. It never imports or evaluates the old visual-token curves.
Main12 results, definitions and validators are unchanged. Main validation
outcomes were not read during this implementation or its synthetic tests.

## New validator, explicit contract

`validator.py` is an explicitly named fork of immutable main checker
`10cff6ad...`; its new version is `natural-1.0.0` and every report gives its
own source SHA and parent provenance. It does not pretend to be the old
checker or rename a run to fit the old checker. The declared differences are:

- Calibration phases are `serial2304` (24 requests, concurrency1) and
  `backlog2304` (20 seconds, concurrency32). The isolated phase has24 requests.
- Service is180 seconds, fixed primary [30,150), concurrency32 and drain30.
  Main300/[60,240) is rejected by this checker.
- The actual pinned client `2ab947...` emits an image URL object containing
  only `url`; its literal wire bytes are reconstructed accordingly.
- N1/N4 only, zero auxiliary events across every deployment phase, actual
  worker auxiliary counters0, fixed JPEG dimensions/solid decoded pixels,
  and four worker command-contract records for global min=max1,806,336.

All original lifecycle, independent SSE success, frozen input/source,
actual-token, actual-forward/item, native media, cold-cache and failure
checks remain. Source image geometry does not prove encoder token count.
Missing evidence is retained as INCONCLUSIVE; invalid evidence remains FAIL.
Warm8 is setup and is not relabelled into a supported scientific phase.

```bash
python -B validator.py --run-dir <DEPLOYMENT>/service \
  --input-manifest <NATURAL>/inputs/manifest.json \
  --client-source <MAIN_CODE>/harness/client.py \
  --trace <HOOK.jsonl> --native-trace <NATIVE.jsonl> \
  --cache-trace <DEPLOYMENT>/ec-audit.jsonl \
  --expected-hook <DEPLOYMENT>/hook-config.json --output <NEW_AUDIT.json>
```

Repeat trace arguments for every process file. Do not use the main attainment
program's hardcoded300-second window for this study. New validator reports
contain the natural full180 and primary120-second windows separately.

## Point reduction and prediction freeze

```bash
python -B predictor.py check-profile --deployment <NATURAL>/calibration/N1 \
  --input-manifest <NATURAL>/inputs/manifest.json \
  --client-source <MAIN_CODE>/harness/client.py \
  --output <NATURAL>/calibration/N1/qualification.json
# Repeat for N4 using its own deployment.
python -B predictor.py freeze --root <NATURAL> \
  --output <NATURAL>/predictions/freeze.json
```

`check-profile` reads only the named cell's strict serial24/backlog20 capture
and their common hook/native/cache evidence. It embeds both new audit reports.
It requires one native processor span and one durable-output boundary uniquely
contained in every serial API span, with correct process ownership. It unions
owned wall intervals per pid/thread, then sums across distinct serial
instances. CUDA duration is nested inside the worker and is not added to it.
Every request/failure remains present in the independent audits. Missing or
failed resource coverage is retained; it does not silently fit a subset.

Two qualified point profiles are required for freeze. Their exact file hashes
are recorded. There is **no single-V regression**. Each point uses its fresh
resource sample means and declared logical capacities to compute:

`1000 / max(mean_media/pool_size, mean_processor, mean_worker, mean_GPU)`

The fixed-point component rule and the classic same-information trace rule
use exactly the same samples and algebra. Their equivalence is expected and
explicit. Simple-X is a partial bound omitting frontend constraints; it is
not scored as a point forecast. Direct saturation is a shared-short-capture
**SSE** empirical reference, not an E-ready forecast. A zero short-window
completion count remains zero and is not a throughput abort rule. Inverse
isolated latency is an additional diagnostic, not a capacity prediction.

The request bootstrap has400 draws/seed10120409 and preserves resource-vector
correlation. It describes uncertainty conditional on the short profile, not
deployment replication or n2 significance. Unknown H/proxy/PD/shared-CPU or
memory limits can reduce attainability. Pool size is logical capacity, not
exclusive CPU cores. Bounds are not unconditional point forecasts or gains.

`audit_verdict: PASS` on a prediction freeze only clears source/data/arithmetic
qualification; `campaign_verdict` remains INCONCLUSIVE. No service may start
until the separate controller receives the exact-hash independent review
token. Failed/missing profiles produce INCONCLUSIVE with empty predictions.
The four arms and all admission/cost/calendar gates belong to the separately
reviewed controller, not this predictor. In particular the governing latest
start is09:05 UTC under protocol-v3, and qualification/failed/cleanup charges
remain inside the same45-minute/3reserved-GPU-hour allowance.

## Local tests

The tests use newly generated local synthetic JPEGs and mock timing/events;
they read no main validation outcome and launch no remote/model/GPU process.

```bash
python -B test_predictor_validator.py
```

They cover literal URL-only/new phases, fixedpoint processor ownership,
actual-V failures, deployment-wide zero-aux invariants, missing files,
equivalent same-trace bounds, partial-X semantics and zero empirical counts.
They do not qualify actual runtime execution or demonstrate a pool speedup.
