# Independent mechanism predictor

Local, issue-scoped Python implementation. Dependencies: Python 3.10+ and numpy.
It does not import vLLM or invoke a GPU, HTTP endpoint, SSH, or a scheduler. Its
only scientific inputs are short calibration captures and standalone unit cost.
Service/held-out isolated outcomes are forbidden inputs.

## Entry points and freeze order

Run from this directory, or pass the absolute script path. Each output must be a
new file: an existing freeze is never overwritten.

```text
python predictor.py freeze-rule --output rule-before-profiles.json
python predictor.py reduce --cell-dir <N1_PROFILE_DIR> --cell N1 --placement N --pool-workers 1 --output <PROFILE_DIR>/N1.json
python ../hook_implementation/probe_unit.py unit --fixture <FROZEN_JPEG> --samples <PREDECLARED_N> --output unit-cost.json
python predictor.py freeze-a --baseline <PROFILE_DIR>/N1.json --unit-cost unit-cost.json --output freeze-a.json
python predictor.py reduce --cell-dir <P4_PROFILE_DIR> --cell P4 --placement P --pool-workers 4 --output <PROFILE_DIR>/P4.json
python predictor.py freeze-b --profiles <PROFILE_DIR> --output freeze-b.json
python -B -m unittest -v test_predictor
```

The last command uses synthetic fixtures only. `<PROFILE_DIR>` contains only six
normalized short-profile JSON files, never other JSON artifacts. `--profiles` also
accepts an explicit list of paths. The controller must independently bind these
files and publication timestamps, verify all six unique cells, and forbid a service
attempt before Freeze B. A generated timestamp alone cannot prove temporal order.
The predictor does not create an experiment success verdict.

Freeze A accepts only native N/pool1 plus standalone probe-unit observations. Its
predeclared rule selects `selected_repeats = clip(floor(raw+0.5),1,256)`, where
`raw = (1.5*base_worker_ms - base_media_ms)/unit_wall_ms` at V=2304. The target is
**total** P demand, and the same selected count is used in every P/X and pool1/4
condition. Clipping and an unrealized bottleneck transition are retained outcomes,
not reasons to retune. No P/X trace or service observation enters this selection.

For P, the additive work changes media-pool occupancy; for X it changes whole
worker-slot occupancy after the actual forward. GPU demand is unchanged by this
declared conditional rule. Native per-item demands are assumed invariant across
pool changes. Pool multiplicity is nominal: GIL, interference or shared-core effects
can falsify attainability. Unit CPU time is included in a shared-CPU constraint only
when such a qualified capacity was explicitly supplied; it is never fabricated.

Freeze B fits each condition after its own short profiles. It is **conditioned
profile-to-capacity prediction**, not an unknown-intervention zero-shot test.

## Raw directory contract

```text
<CELL_DIR>/
  traces/*.jsonl                     # epd-mechanism-v1 hook events only
  epd-profile/*.jsonl                # native stage, worker GPU and actual-V events
  ec-audit.jsonl                     # native cache audit if captured
  profile-serial-1600/{events.jsonl,run.json}
  profile-backlog-1600/{events.jsonl,run.json}
  profile-serial-3136/{events.jsonl,run.json}
  profile-backlog-3136/{events.jsonl,run.json}
  profile-serial-5184/{events.jsonl,run.json}
  profile-backlog-5184/{events.jsonl,run.json}
```

The reducer reads only these three profile-anchor client trees and common profile
logs. It never globs service/isolated client trees. Hook schemas are specified in
`../hook_implementation/TRACE_SCHEMA.md`. Canonical IDs remove exactly one
`chatcmpl-` prefix. Native worker and token events use explicit request IDs.
Unscoped processor/output-ready events are associated only through a **unique,
strict-serial encoder API interval**, with concurrency=1. Missing/ambiguous stages
produce ineligible samples and an ineligible retained anchor; they are not paired
by arbitrary chronological order. No paired concurrent samples are invented.

For each request, the reducer unions intervals within `(pid,thread)` first and sums
across distinct instances. Media resource ownership includes native decoding and P
auxiliary work; queue waiting before a thread begins work is excluded. X auxiliary
work is already nested in the full worker envelope and is not added again. GPU
event duration is a separate nested resource constraint. The serial target is API
ingress through native `output_ready`, not full E+PD SSE latency. The reducer also
retains full encoder API elapsed time separately.

Every serial anchor requires 24 successful, fixed-eight-token requests and measured
visual tokens equal to the frozen anchor. Native physical-forward item counts and
placement guards are checked. The independent validator remains responsible for
complete cache misses, source/runtime identity, queue/backlog/PD headroom, trace
coverage and observer qualification. A successful reduction is not a substitute for
that audit.

Short backlog rate counts successful client completions whose done timestamp lies
in **[client start, client start+20s)**, with denominator 20 seconds. All terminal
requests including drain, failures and conservation errors remain in the output.
The reducer neither divides by drain time nor uses drained arrivals as completion
window throughput. This empirical E+PD path rate identifies E capacity only if the
independent headroom/backlog qualifications pass.

## Normalized profile schema

```json
{
  "schema_version": 1,
  "phase": "short_profile",
  "case_id": "N1",
  "placement": "N",
  "pool_workers": 1,
  "resources": {
    "media_pool": {"capacity": 1},
    "processor_slot": {"capacity": 1},
    "worker_slot": {"capacity": 1},
    "gpu": {"capacity": 1}
  },
  "identities": {"config_sha256": "<HASH>", "fixture_sha256": "<HASH>"},
  "source_files": [{"path": "traces/mechanism.jsonl", "sha256": "<HASH>"}],
  "anchors": [{
    "visual_tokens": 1600, "serial_n": 24, "status": "qualified",
    "resource_ms": {"media_pool": 2, "processor_slot": 1, "worker_slot": 10, "gpu": 6},
    "serial_e_ms": 14,
    "samples": [{"request_id": "<ID>", "resource_ms": {"media_pool": 2, "processor_slot": 1, "worker_slot": 10, "gpu": 6}, "serial_e_ms": 14}],
    "backlog": {"status": "qualified", "completion_count": 2000, "measurement_duration_s": 20, "completion_rps": 100}
  }]
}
```

The example shows field shapes, not an executable complete profile: all three
anchors and all 24 samples per anchor are required. When the reducer cannot provide
paired vectors, the fitter also accepts aggregate resource means with `samples`
absent; uncertainty is then explicitly unknown. Every primitive number rejects
booleans, NaN and infinities. Failed anchors are retained, with all method predictions
ineligible rather than silently dropped.

Standalone unit schema:

```json
{"phase":"unit_work","repeats_per_sample":1,
 "samples":[{"wall_ms":2.0,"cpu_ms":1.8,"rgb_digest":"<HASH>"}],
 "identities":{"operation_source_sha256":"<HASH>","fixture_sha256":"<HASH>","fixture_rgb_sha256":"<HASH>"}}
```

## Same-information methods

| Row | Frozen interpretation |
| --- | --- |
| `components` | GPU quadratic; worker = GPU + endpoint-nonnegative affine non-GPU wrapper; other resource demands affine; maximum normalized demand |
| `trace_operational_same_basis` | Same resource graph and fitted demand basis, independently evaluated as resource load inequalities; may be exactly equivalent |
| `trace_operational_unrestricted` | Unrestricted quadratic per resource, same three anchors and trace measurements |
| `simple_X` | Unrestricted quadratic CPU-inclusive whole-worker demand; ignores other binding constraints explicitly |
| `direct_saturation` | Quadratic inverse short-window measured completion rate, same calibration captures; no extra profiling exposure |
| `isolated_elapsed_diagnostic` | Quadratic ingress-to-ready elapsed demand; diagnostic ablation, not the sole strong baseline |

With three anchors, quadratics interpolate the three anchor means; this is not
evidence of fit superiority. All methods receive the same resource/knob metadata.
At Freeze A a scalar native capacity cannot uniquely identify the consequences of
work placement; `direct_saturation` therefore explicitly abstains from a point
prediction rather than receiving an invented unfavorable score. Its fully informed
Freeze B prediction remains a strong comparator. Better direct-saturation/simple-X
results are retained. There is no formula-novelty claim over an equivalent trace
model and no estimator-win threshold.

## Uncertainty, identity and limits

Default 256 paired-vector bootstrap resamples within each serial anchor preserve
cross-resource covariance. Freeze A also resamples paired unit wall/CPU observations
while keeping the already selected repeat count fixed. Percentile ranges and
bottleneck frequencies describe calibration-sampling sensitivity only, not independent
deployment uncertainty. Invalid draws are counted. No direct-saturation deployment
interval is fabricated from one 20-second capture per anchor. Missing paired data
produce unknown intervals. Neither nominal thread counts nor these ranges quantify
unmodeled scheduler/GIL/CPU-contention changes.

Freeze files bind input SHA256, predictor/reducer source SHA256, canonical rule
SHA256, Python/numpy versions and UTC generation time. These bind the computation;
external protocol/audit identities and temporal freeze checks remain necessary.
The capacity formula is a necessary load bound. Attainable capacity, a static split,
answer quality and controller/SLO guarantees are separate questions.
