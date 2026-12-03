# Prospective EPD interpolation and extrapolation harness

This independent harness prepares a fully explicit experiment, captures fresh
training observations, freezes every estimator and held-out prediction, and
only then permits the held-out capture. It never submits a Slurm job. The
campaign owner must freeze the final configuration, identities, deadline and
resource allocation before invoking it. It does not change historical source
or any prior PR.

## Declared experiment

`config.json` contains all design choices. The current proposal uses
Qwen2.5-VL-3B-Instruct, one E and one PD GPU, encoder batch limit one, 4 GiB PD
KV storage, 2048-token PD chunks, context limit 16384, input 64/output 8 tokens.
Training anchors are V=1600,2304,3136,4096,5184,6400,7744 (square pixel widths
1120,1344,1568,1792,2016,2240,2464). Each has 24 serial requests and one
45-second saturation wave. Held-out interpolation anchors V=1936,3600,6084 and
extrapolation anchors V=9216,10816,12544 each have two independently seeded
serial/saturation pairs, with 24 serial requests and 60-second saturation waves.
The declared checkpoint revision is
`66285546d2b821cf421d4f5eb2576359d3770cd3`; the adapted workers receive it via
`--revision`. This revision is a campaign input, not a library default.

Every offered rate is computed before capture from the old frozen model as
`round(min(64, 1.5 * old_E_rate(V)), 3)`. Extrapolation of that old polynomial is
used only for the predeclared load rule; it is not a new validated capacity
claim. Wave order and all image/arrival seeds are written into `protocol.json`.
The benchmark uses the native vLLM random-mm generator. A benchmark-only
`sitecustomize.py` hook records actual JPEG bytes as SHA-256, dimensions and
mode after Pillow's save call, without changing RNG or image encoding options.
New training/held-out overlap is checked on these recorded payload hashes.
Historical payload disjointness remains unverified because old payload hashes
were not retained.

The generated proxy sets a request-scoped UUID before constructing both E and
PD requests. Native traces must demonstrate one actual one-image visual
forward per successful encoder request. Failed or ineligible points remain
recorded; rates are never increased in response to the results. Eligibility
thresholds live in the explicit configuration: E mean waiting >0, PD mean
waiting <=1, closed serial timelines and available image hashes. The campaign
owner must accept these before running.

Worker completion counters include only `finished_reason="stop"` or `"length"`.
All finish-reason counter endpoints and deltas are retained; abort, error,
repetition, unlabelled finishes, or counter resets make that anchor ineligible.

## Prepare without a GPU

Use the prepared historical vLLM deployment containing profiling hooks. The
legacy runner and proxy are read, hashed, copied and adapted into the new
prepared directory. Only the new copies change: context length becomes an
explicit argument, the proxy gets shared request-scoped media UUIDs, and JPEG
auditing is enabled in benchmark processes. Unsupported source layouts fail
closed. The source, adapter, validator, old model and complete wave schedule
are hash-bound before training.

```bash
python prospective.py prepare \
  --config config.json \
  --old-model '<OLD_FROZEN_MODEL_JSON>' \
  --legacy-runner '<HISTORICAL_SOURCE_ROOT>/run_epd_superpod.py' \
  --proxy-source '<HISTORICAL_SOURCE_ROOT>/examples/disaggregated/disaggregated_encoder/disagg_epd_proxy.py' \
  --profile-source '<HISTORICAL_SOURCE_ROOT>/overrides/vllm/epd_profiling.py' \
  --output '<NEW_PREPARED_DIRECTORY>'
```

## Capture, freeze, then test

Run inside the authorized GPU allocation and the prepared vLLM environment.
Python 3.11+ is required by the legacy runner. The parent operator owns the hard
deadline, model/container identities and Slurm cleanup. Set the existing
profiling overlay on PYTHONPATH exactly as in the historical deployment.

```bash
python prospective.py run --plan '<NEW_PREPARED_DIRECTORY>/protocol.json' \
  --phase training --engine-root '<HISTORICAL_SOURCE_ROOT>' --output '<TRAINING_CAPTURE>'

python prospective.py freeze --plan '<NEW_PREPARED_DIRECTORY>/protocol.json' \
  --capture '<TRAINING_CAPTURE>' --output '<FREEZE_DIRECTORY>/predictors.json'

python prospective.py run --plan '<NEW_PREPARED_DIRECTORY>/protocol.json' \
  --phase heldout --frozen '<FREEZE_DIRECTORY>/predictors.json' \
  --engine-root '<HISTORICAL_SOURCE_ROOT>' --output '<HELDOUT_CAPTURE>'

python prospective.py score --plan '<NEW_PREPARED_DIRECTORY>/protocol.json' \
  --frozen '<FREEZE_DIRECTORY>/predictors.json' --capture '<HELDOUT_CAPTURE>' \
  --output '<RESULT_DIRECTORY>/results.json'
```

`run --dry-run` prints its command without starting workers. Training and
held-out phases each reuse one E/PD deployment; every wave uses fresh image
seeds and request-scoped cache keys. The legacy runner retains native span
JSONL, worker metrics, window boundaries, detailed benchmark JSON and logs.
The JPEG manifests remain alongside each wave. The original raw captures can
contain runtime paths; retain them privately and publish reviewed redacted
copies rather than dumping the capture directory to GitHub.

## Frozen estimators

Every estimator gets the same seven training anchors. Components reuse the
archived Apache-2.0 fitter: G is quadratic and the CPU-exclusive worker wrapper
is affine, giving X the same curvature as G. `direct_X_quad`, `G_quad` and
`direct_saturation` are unrestricted quadratic least-squares fits. The last
fits `1000 / observed_E_rate`, not serial latency. `RF_X` and `RF_G` use the
pinned ModServe StageModel with 300 trees and random_state=0, supplied identical
normalized X or G demands. The workload size is held fixed during each
prediction; ModServe's load-grid capacity search is not invoked.

The coefficient model, random-forest artifact, exact predictions at all six
held-out anchors, runtime versions and SHA-256 are frozen before any held-out
request is admitted. Negative/nonfinite extrapolated demands are reported as
invalid; they are not clipped. Reporting averages repeats within each anchor
and keeps interpolation and extrapolation separate. It does not claim a
significant ordering from only three anchors per regime. Final campaign status
defaults to INCONCLUSIVE pending independent review and the governing gates.

`reference/` preserves the Apache-2.0 fitter and span reducer, adapted only to
use a local relative import. `third_party/modserve/` preserves the MIT source
and license supplied by the parallel prior-work audit. Their hashes are bound
into the prospective protocol.

The prepared profiling module counts physical forward invocations separately
from CUDA timing spans. It records completed/failed calls in both paths of
`gpu_forward`, including when a profiling event list is active. `run` creates a
new symlink overlay of the active vLLM package and replaces only this module in
that new overlay. Existing engine and historical overlays are not edited.

The following CPU-only check exercises both branches and retains failed
forward events without counting them as completed:

```bash
python test_forward_audit.py --profile-source '<HISTORICAL_PROFILING_MODULE>'
```
