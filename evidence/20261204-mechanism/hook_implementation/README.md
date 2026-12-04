# Guarded CPU mechanism hook implementation

The actual captured vLLM 0.33.0 source qualifies the natural axis
`VLLM_MEDIA_LOADING_THREAD_COUNT=1/4`. Its data-URL image loading uses the
module-global media thread pool. The MM processor remains a separate fixed
single-worker pool; renderer worker count is not used as an MM concurrency
knob. No baseline or captured source file is edited by these tools.

`install.py` checks all seventeen original override identities and thirteen
captured base-file identities before creating output. Two unavailable legacy
base paths are recorded as disposition-only entries and are not mistaken for
captured bytes. Base metadata is bound to the whole-SIF SHA-256
`9f6352cf8220b8caafa06c48dd88e649d9fb11112dcf7e1837e0f16dc22e4cb0`;
prior symlink-target string hashes are not used as file-content hashes.

```bash
python -B install.py --source <TASK>/runtime/native/vllm \
  --output <TASK>/runtime/mechanism/vllm
```

The output is a new package containing source leaf links plus five regular
replacement files. It excludes cached bytecode, refuses existing output or
an existing installation manifest, and never writes through source links.
Set `PYTHONPATH` to `<TASK>/runtime/mechanism`, not its nested `vllm` directory.
Record resolved module paths/hashes during runtime qualification. The five
changes are the new mechanism helper, API instrumentation, encoder worker
decorator, native profile/forward audit additions, and native media-submit
observer. The generated manifest records all source and output identities.

## Required encoder environment

```text
EPD_MECHANISM_ROLE=encoder
EPD_MECHANISM_CONFIG=<deployment>/hook-config.json
EPD_MECHANISM_CONFIG_SHA256=<exact config-byte SHA-256>
EPD_MECHANISM_FIXTURE=<frozen JPEG>
EPD_MECHANISM_TRACE_DIR=<deployment>/traces
EPD_MECHANISM_PHASE=calibration or service
VLLM_MEDIA_LOADING_THREAD_COUNT=1 or 4
VLLM_EPD_PROFILE_DIR=<deployment>/epd-profile
EPD_EC_AUDIT_FILE=<deployment>/ec-audit.jsonl
```

Clear all `EPD_MECHANISM_*` variables in PD processes. The role gate makes
the helper inert outside explicitly marked encoder processes. Encoder
configuration is mandatory and SHA-checked; the frozen JPEG is read once
per process and its hash is checked before use. A configuration has exactly
the experiment fields below (actual digest strings are required):

```json
{"schema_version":1,"case":"P","pool_workers":1,"request_prefix":"mech3-","repeats":1,"fixture_sha256":"<JPEG SHA256>","fixture_rgb_sha256":"<decoded RGB bytes SHA256>"}
```

P and X must use the same fixture and repeat count selected by the frozen
baseline/unit-cost rule. N retains the common observers but does no auxiliary
work. Scientific HTTP IDs start with `mech3-`; warmup `warm3-` and readiness
`probe3-` never receive auxiliary work. API ingress and post-render canonical
IDs are checked. Scientific encoder requests must be nonstream, single-image
and have exactly one successful actual outer forward. Violations remain
explicit guard failures rather than silently changing the work unit.

## Exact execution boundaries

P submits `decode_digest` to the **actual native media pool** after rendering
and before engine submission, then awaits it. The function decodes the same
preloaded JPEG, materializes RGB and computes/verifies its SHA-256 on every
repeat. The input image sent to the model is unchanged.

X uses the identical CPU routine inside the native worker-profile decorator.
The original encoder method, including its connector context, has returned
before the extra work begins; the decorated worker call has not returned.
Thus the added work is inside worker wall time and outside the CUDA event
interval. It occupies the synchronous logical E execution path; under the
actual UniProc executor this can also block engine-core scheduling. It is not
described as exclusive GPU ownership or inferred CPU busy time. Thread CPU
and wall durations are recorded separately. No sleeps implement primary work.

Native media-submit observation preserves exactly one call to the original
data-URL loader, binding the originating API ID into the pool callback. It
records queue submission, full base64/image loading duration and thread CPU
time. The existing native processor/render/handoff spans remain available.
An API lifetime includes backend waits and is not a frontend busy-time sum.

The actual-forward observer is active with native profiling both enabled and
disabled. Existing EC visual-forward audit emits once in each branch; its
independent hook event is a cross-check, not another forward to add. Native
token events gain `request_id`, native worker events gain `request_ids`.
Detailed fields and conservation rules are in `TRACE_SCHEMA.md`.

## Standalone CPU unit qualification

```bash
python -B unit_cost.py --fixture <frozen JPEG> --output <NEW unit-cost.json> \
  --samples 20 --warmup 5
```

This uses the same CPU function, one decode per sample, after five separately
retained warmups. It imports no vLLM or torch and uses no GPU. The result has
`phase: unit_work`, `samples[{wall_ms,cpu_ms,rgb_digest}]`, `warmup_samples`,
and identities for operation source, encoded JPEG and decoded RGB bytes.
`probe_unit.py fixture --side <pixels> --seed <seed> --output <NEW JPEG>` is
an optional deterministic fixture constructor; it does not choose a dose.
The main campaign can instead freeze one of its existing synthetic JPEGs.

## Author-side CPU verification and limits

```bash
python -B test_runtime_hook.py
python -B test_generated_overlay.py
```

Sixteen checks passed using local Python/Pillow: real digest work and request
binding, N no-work and warmup/probe exclusion, actual-forward and failure
accounting, source/role/config/pool guards, ownership ordering, generated
native profile enabled/disabled branches, and input-byte preservation during
installation. CUDA events were mocked; the Windows installer test replaced
file symlink creation with file copies. These checks do not qualify Linux
importing, real model execution, actual CUDA event readiness, or performance.
Those remain the separately reviewed runtime qualification step. Initial
generated-v1 and regenerated-v2 outputs are preserved development artifacts;
`install.py` always regenerates from the current reviewed source files.
