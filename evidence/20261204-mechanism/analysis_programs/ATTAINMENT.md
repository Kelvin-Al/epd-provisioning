# Continuous attainment diagnostics

`qualify_attainment.py` reads one deployment without changing frozen source,
validators, predictions, data or windows. It introduces no performance PASS
bar and no observer-off experiment. It produces continuous observations for
the full [0,300) and primary [60,240) service windows, while retaining missing,
failed and ambiguous observations as INCONCLUSIVE.

```bash
python -B qualify_attainment.py --deployment <DEPLOYMENT> \
  --consistency-audit <FROZEN_VALIDATOR_OUTPUT.json> \
  --binding <RESOURCE_FROM_FROZEN_PREDICTION> --output <NEW_REPORT.json>
```

Defaults are `<deployment>/service/{run.json,events.jsonl}` and
`<deployment>/isolated/{run.json,events.jsonl}`. Optional `--client-dir` and
`--isolated-dir` accept explicit locations. Repeat `--binding` for an
already predicted possible-bottleneck set. The program never selects that
set from observed throughput. Supported diagnostic views include
`media_pool`, `worker_slot`, and `gpu`; other resources remain unmeasured.
An absent prediction is explicitly unknown. Output files refuse overwrite.

The three latency boundaries stay separate:

1. `isolated.native_output_ready_mean_ms` uses the frozen native
   `output_ready.start_ns - api_span.start_ns` target, only at concurrency one
   with unique API containment, matching API process identity and readiness
   after logical-worker completion.
2. `isolated.api_elapsed_mean_ms` ends when the nonstream API method returns.
3. `isolated.sse_e2e_mean_ms` uses the independent end-to-end client result.

There is no fallback from a missing native-ready boundary to API elapsed.
At concurrency 32 the native ready events lack request IDs, so E completion
rates count their timestamps **in aggregate by encoder API process**. Those
are explicitly separate from per-request API/worker/physical-forward chains.
The latter expose retry or ambiguity, and overlapping nonservice API activity
is reported. SSE successes require a successful client result, stop/length
finish reason and DONE marker. Admission-cohort outcomes after drain are
reported separately from fixed-window completion-clock rates.

The program reports each E/PD instance's sampled waiting/running/KV values,
observed finish reasons, reset counts, scrape gaps and successful-counter or
preemption-counter endpoint bounds. Only stop/length counts are successful;
abort/error and unknown reason series remain separate. Bounds use the actual
GET start/end intervals on either side of each window endpoint. Missing
brackets or counter resets remain unknown instead of being interpolated.
Sequentially scraped PD instances are not asserted simultaneous, and sampled
positive queue fractions are not exact time fractions.

Media-pool diagnostics use native decode and P auxiliary ownership spans,
unioned within each pid/thread, then summed across serial instances. This
provides effective concurrency, occupied logical slots, observed queue waits,
queue-positive intervals and pending-work area. Missing queued-work starts
remain censored/unknown. Captured thread CPU is distinguished from wall
ownership and does not measure whole-system CPU. X auxiliary work is nested
inside worker ownership and is not added twice.

Worker owned time is unioned per instance. Native CUDA data contains elapsed
event durations without absolute GPU timestamps. The report shows ready
duration sums for fully contained worker records and per-instance boundary
censoring; exact CUDA interval union and GPU busy-time fractions remain
INCONCLUSIVE. Cleanup GPU-idle probes describe cleanup only. Observer-off
overhead remains unknown and unmeasured.

The report's `qualification.attainment_verdict` is INCONCLUSIVE because no
new causal, steady-state or bottleneck victory gate is invented.
`capture_complete` and the separately supplied frozen
`consistency_audit_verdict` describe data support. A descriptive prediction
error table may use complete captures with consistency PASS while retaining
attainment INCONCLUSIVE; it must not drop every such row or claim causal
attainment. Missing/inconsistent rows remain present with their reasons.

`source_sha256` maps actual deployment-relative file paths to SHA-256.
External inputs such as an audit outside the deployment use logical labels
listed in `external_source_labels_without_deployment_relative_path`; their
hashes bind the report, but cannot be rechecked under the deployment root
without another explicit artifact mapping. The analysis program hashes itself.

Eight synthetic tests cover fixed clocks, three latency boundaries, stop/length
counters, resets, sparse endpoints, nested ownership, missing telemetry and
unknown CUDA union. They read no scientific outcomes and start no network or
GPU process:

```bash
python -B test_qualify_attainment.py
```
