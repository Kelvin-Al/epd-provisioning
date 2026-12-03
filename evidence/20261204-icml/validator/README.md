# Independent native EPD evidence audit

This standalone standard-library validator reads native `wave.json`,
`wave-window.json`, `run-config.json` and `wave-metrics.jsonl` files. It never
edits inputs or campaign results. It recomputes accounting, token lengths,
latency percentiles, throughput denominators, aligned worker counters and queue
telemetry. A passing consistency audit is not campaign acceptance or a proof of
stationary SLO behavior.

Run with Python 3.10 or later:

```text
python audit_evidence.py --input-root <RESULTS_ROOT> --output audit.json
python -m unittest -v test_audit_evidence
python inventory_windows.py <RESULTS_ROOT> --output window-inventory.json
```

`audit_evidence.py` exits 1 on a definite consistency failure and 0 otherwise.
The machine-readable report distinguishes PASS, FAIL and INCONCLUSIVE. Its
separate `campaign_verdict` remains INCONCLUSIVE because scientific acceptance
is outside this validator's scope.

The historical default measurement window is the middle 60% of actual request
starts. The report separately labels the native benchmark's drain-inclusive
`completed / duration` and the aligned in-window completion rates. It does not
relabel either as an exact saturation capacity. Counter endpoint brackets are
used to reconcile client completion counts without inventing a percentage
tolerance. Strict bounds use both HTTP scrape start and end. A start-only
timestamp retains an interpolation estimate but leaves strict reconciliation
INCONCLUSIVE. Raw series are checked in capture order, including per-label resets.

## Optional prospectively frozen requirements

Supply a JSON plan with an `audit_requirements` object and optional
`wave_overrides` keyed by the wave directory path relative to the input root.
Supported fields:

- `central_fraction`: two numbers in [0, 1], default `[0.2, 0.8]`.
- `min_arrival_span_s`: campaign-owned minimum actual arrival span.
- `expected_cache`: `cold` requires zero EC/resident hits and actual visual work.
- `slo`: `ttft_ms` and `tpot_ms`; these are supplied by the campaign, never guessed.
- `require_paired_lengths`: reject different request-indexed input/output length
  sequences for a matched seed and workload group.
- `request_records_name`: optional canonical per-request JSONL filename,
  default `audit-requests.jsonl`.

Canonical per-request records can close otherwise unavailable identity/cache
checks. Each row requires `request_id`, `input_sha256` and
`intended_arrival_offset_s`. `input_sha256` must bind the complete model input
representation, including ordered image bytes and text, and the generation
parameters must be fixed by the plan. Add typed `visual_forwards`,
`visual_items`, `ec_hit` and `resident_hit` for cache qualification. These fields
must be produced from real server events, not inferred from a cold flag.
Batching means one forward call can encode multiple images; the validator
therefore checks actual positive visual work rather than equating these counts.

Without canonical records, length sequences provide only request-indexed
agreement. Neither matching lengths nor zero `mm_cache_hits_total` proves
identical model inputs or a cold encoder-output EC store. These checks remain
INCONCLUSIVE. Failed/unfinished requests remain in the SLO denominator; latency
percentiles over completed requests are reported separately. ITL event counts
may differ from generated-token counts when SSE chunks contain multiple tokens.

Reports omit input paths, shell commands, metric labels, generated text and raw
error messages. Source files are bound by content hashes. The isolated tests
cover genuine evidence mutations: counter resets, missing workers or queue
series, changed denominators, failure/incomplete accounting, cache hits, length
mismatch and impossible timing.

## Prospective SSE adapter

The independent adapter reads the new client's frozen schedule, entity manifest,
run configuration, append-only event journal and summary:

```text
python audit_sse.py --run-dir <ARM_DIR>/client --manifest <SEED_MANIFEST> --pool-dir <ARM_DIR> --output sse-audit.json
python compare_sse.py --arm-a <ARM_A>/client --arm-b <ARM_B>/client --manifest-a <SEED_MANIFEST> --manifest-b <SEED_MANIFEST> --pool-a <ARM_A> --pool-b <ARM_B> --output pair-audit.json
python -m unittest -v test_audit_evidence test_audit_sse test_cache_events test_compare_sse
```

`--pool-dir` reads runner status, interleaved worker/host telemetry and
`ec-audit-*.jsonl` files. It checks manifest binding, worker roles, success-only
counter deltas, scrape coverage, resets, queue observations and explicit cleanup.
Alternatively repeat `--cache-events` for separate worker files. Without server events, cache
qualification remains INCONCLUSIVE. `audit_sse.py` recomputes lifecycle coverage,
the executed payload hash, timings and actual token usage. All frozen request IDs
must have exactly one terminal record. The primary arrival cohort is selected
from the frozen schedule, never from the observed successes. Failed, timed-out,
unfinished, never-dispatched and unknown-usage requests remain SLO violations.
Successful finish reasons are restricted to `stop` and `length`; the Prometheus
metric name `request_success_total` alone is insufficient because it also has
abort/error label series.

The report separately provides the primary-arrival SLO observation and the
completion-time-window throughput. It also recomputes planned-arrival TTFT and
dispatch lateness so a delayed load generator cannot silently improve the
reported service latency. A long drain cannot replace full primary-cohort
dispatch. Every summary field is checked against independently read raw events.
Model weight bytes, the actual deployment source and semantic answer quality
still require separate qualification.

The paired adapter compares byte-identical frozen manifests and stable-ID
schedule rows, then matches executed payloads despite concurrent completion
ordering. It compares actual input/output usage for shared successful requests;
requests without comparable successful usage remain explicitly unavailable.
The per-arm original arrival denominators remain intact. Reported paired
differences have no victory threshold or statistical significance claim.

Server events use the inspected historical instrumentation schema:
`visual_forward` has `stage,time_ns,items`; `ec_hit`, `ec_miss` and `resident`
have `stage,time_ns,request,image`. The scheduler ID mapping is anchored to
`chatcmpl-<HTTP_ID>:<image-index>:<6hex>` with an optional engine `-<8hex>` suffix.
Only the first decision for each engine request/image diagnoses cross-request
reuse; later resident accesses in the same request are not false cold failures.
The inspected source is the pinned
[historical instrumentation](https://github.com/Kelvin-Al/epd-provisioning/blob/3ed184e3a83229806a9fa1adb2bc75f1744c6518/experiments/ec-cache/audit.py).
The deployment's patched source identity must be frozen separately.

Visual-forward events have no request ID. The validator therefore reports
aggregate call/item reconciliation and does not claim per-request forward
binding. One batched forward can process several images. Client and worker
monotonic timestamps must share the same host clock. The full-wave,
primary-time-window and primary-arrival-cohort cache counts remain separate.

The 38 independent tests passed: 16 native, 11 SSE, six cache and five paired
input tests. Six retained packages generated by
the actual loopback SSE client were independently audited: two successful arms,
missing usage, invalid finish reason, timeout, and early cutoff. No summary-recomputation FAIL was
found. The negative cases retained all requests and violations. Their audit
reports remain INCONCLUSIVE for server-cache qualification, as these fixtures
contain no actual GPU encoder events or service-pool telemetry. These are client/validator checks only.

## Executed historical audit

`historical-783695-audit.json` audits the 17 native waves in the supplied local
snapshot, binding every source file by SHA-256. The independently recomputed
request accounting covers 14,016 completed requests. All 17 waves have no
definite consistency failure. The report contains 310 PASS checks and 89
INCONCLUSIVE checks: 17 missing prospective SLO requirements, 17 missing
request-content/ID/arrival identity records, 17 missing EC/visual-work cache
qualification records, 34 checks requiring missing HTTP scrape intervals for
strict counter bounds/reconciliation, and four paired groups lacking content identity.
All four paired groups have identical request-indexed input/output length
sequences. The formal campaign remains INCONCLUSIVE.

Actual arrival spans range from approximately 28.74 to 59.99 seconds, apart
from the low-load shape sample's 47.66 seconds; the historical middle-60%
audit windows therefore reach at most 35.99 seconds. Some overloaded waves
spend more than 100 seconds draining after the final arrival. Neither those
drains nor the runner's setup/capture time establish a 600-second service run.

`epd-native-results-window-inventory.json` inspects 206 native window metadata
files. None has a runner window of 500 seconds or more; the maximum is 301.05
seconds. `epd-superpod-results-window-inventory.json` records that the older
snapshot uses a different layout and has no matching window files. Its 15
available run-config files declare 10–75-second waves. No 600-second protocol
was found in these inspected local snapshots. This does not rule out other
remote or unavailable historical data.
