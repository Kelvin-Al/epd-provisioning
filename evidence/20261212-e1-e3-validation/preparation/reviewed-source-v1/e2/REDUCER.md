# Shared E2/E3 raw reducer

`reduce_profile.py` is a new CPU-only, stdlib reader; it does not alter the frozen5d31 analyzer or any historical qualification. Source ownership and wire checks run before any fit consumer. It imports only the rehashed frozen URL-only wire builder from the declared code root. No runtime/model/GPU/network import or action occurs.

## CLI

```
python -B e2/reduce_profile.py analyze --contract e2 --deployment DEP --run-dir RUN --inputs PREP --manifest MF --phase backlog --expected-v V --code-root CODE --runtime-qualification ROOT/qualification/runtime.json --output FRESH.json
```

Run only after the entire Pool/deployment is closed: completed status, children reaped, allocated GPUs idle, EC directory removed, collector stopped and owned end clock are mandatory. Phase directory names do not select scientific clocks; explicit `--phase` plus `--contract` do. Output must be fresh and outside input/code trees. Report writes are flushed/fsynced.

The external runtime JSON must hash to `source-qualification.runtime_qualification_sha256`; otherwise the source/capture result remains INCONCLUSIVE. Actual model weight identity belongs to the root runtime/host qualification chain; an API model name is not treated as a weight proof. Every actual light role/PID/config/hook/native-env flag, model/settings hash, entity/image/body, journal and native PID/FID is bound. Source labels are relative; malformed evidence errors use constant classifications instead of private exception paths.

## Fixed contracts

| Contract / phase | Configured clock | Primary | Policy / max client inflight |
| --- | --- | --- | --- |
| e2 serial | 120s upper bound, finite24 | serial timing, no24/120 throughput | serial/1 |
| e2 backlog | 40s | [5,35)/30s | closed-loop/64 |
| e2 heldout | 90s | [15,75)/60s | closed-loop/64 |
| e3 serial | 240s upper bound, finite24 | serial timing, no24/240 throughput | serial/1 |
| e3 backlog | 40s | [5,35)/30s | C64 at64,256,1024; C4 at4096,16384 |
| e3 heldout | 120s | [20,100)/80s | absolute open-loop/128 |

E3 backlog requires `--expected-v` from the frozen anchor metadata; it cannot choose C from a measured outcome. Its runtime is B1, Qwen3.5-9B, context32768, chunk4096, auto KV (`kv_bytes:null`), PD utilization0.85 and `mm_processor_kwargs:{}`. E3 also requires `--expected-settings-sha256` (canonical sorted compact JSON of frozen settings) and `--expected-inputs-sha256`. Calibration uses the static `prepared-manifest.json`; heldout must additionally select `--input-inventory runtime-inputs-manifest.json`, whose external hash certifies the complete materialized arrival/input tree. The report exposes both static and selected dynamic identities. A stale static inventory cannot certify newly added schedules. E3 thinking=false is checked as a request-policy field; actual server thinking behavior still needs runtime qualification.

Default e2 remains exact context16384/chunk512/8GiB/mm784..6071296 and B1/B4. There is no automatic shortened-window adoption, inferred concurrency, unknown-as-zero handling, or result-selected clock. Partial source, missing runtime pin, or mismatched contract is INCONCLUSIVE.

## Accounting and populations

Physical forward membership uses exact frozen parent IDs plus only anchored known engine suffixes. Each encoded image occurs once; batches can contain heterogeneous positive native V, including1 or16384. X is unioned per actual worker/thread once per batch. Media/processor active intervals union per physical instance/thread, sum threads, then divide capacity and that instance's unique encoded images. Multi-E samples remain role-local; idle roles and the replica-scaling assumption are exposed. GPU elapsed is one value per native/physical FID with identical ordered members; null is unknown, not0. X-G is a non-CUDA residual, not CPU thread time.

For every protocol-success request the reducer checks E miss/query/save, actual token agreement, PD allocation/prompt metadata/query/load, same cache file/inode/device/bytes and producer-consumer clock order. No source-image SHA dedup suppresses cold execution. Source-qualified API/M/P/X ownership closes by role and clock. Native output_ready is counted only after aggregate chain conservation/feasible interval matching; it is not forged as per-request IDs and never falls back to API end.

TTFT/TPOT are recomputed from all primary attempts with actual available timestamps, sealed content milestones and typed usage. Missing/failed/unoffered outcomes remain counted. Successful quantiles are not mislabeled as all-attempt quantiles. Fixed completion-window SSE/API rates, raw protocol-DONE rates, strict fixed-output completions and arrival-cohort SLO counts are separate. Closed-loop reserved unused tail is not an admitted failure; an open-loop unoffered planned request is an incomplete-capture/violation item, not that free tail. Serial configured upper clocks are never throughput denominators.

The old sampled condition (E waiting positive, all PD waiting maxima0) is a separate encoder-only interpretation. Nonzero PD waiting does not invalidate raw capture, remove a negative cell, stop all new heldout, or make an E-only bound an E2E predictor. Source/capture consistency and calibration-fit eligibility are separate. Heldout is always ineligible for refitting.

## H/C/R limits

All native stages are inventoried by qualified PID/phase clock. Strict-serial outer-request containment can produce uniquely bound ingress/handoff/scheduler timing; ambiguous scheduler attribution remains null. H/C/R missing or unbound is not0, and handoff can be nested in X. The reader does not invent independent resource capacities for these spans or claim automatic six-lane discovery. Existing callbacks do not supply a justified fully paired H/C/R capacity model under backlog.

## CPU validation scope

The30 synthetic tests cover complete file-level identity/manifest checks, V1 and mixed-member batches, two/three-E role arithmetic, unique CUDA and whole X, per-thread capacity normalization, missing per-request processor, cache tamper, missing native ready, absent G, reserved-tail versus unoffered-open arrivals, failed-cohort retention, source milestone mutation, serial overlap, E3 strict clocks/concurrency and frozen settings. Tests write only fresh task-local temporary fixtures and perform no server/GPU/auth operation.

A separate historical op4 development-kernel replay compares old raw membership/M/P/X/G/cache timing arithmetic. It is not a new E2/E3 execution, does not certify old60s data as a new40s profile, does not refit any predictor and leaves old PD-gate INCONCLUSIVE/heldout NOT_RUN unchanged.

## CPU token-log binding

Optional `--token-log` loads only kind `CPU_processor_traffic_feature_log`, declared zero GPU calls and no actual-native-V population. Its static prepared-manifest hash and entities hash must match the actual static inputs even when a separate dynamic runtime inventory is selected. Every used entity must match image/body SHA and typed positive expected V; actual native token metadata/physical members must still equal that value. The file SHA enters the source inventory and report. CPU expected V is never relabeled actual V. Root source logs contain733 E2 and1445 E3 entities; this reader does not modify them.

The compatibility aliases `CUDA_elapsed_ms_per_image`/`GPU_elapsed_ms_per_image` and `serial_api_mean_ms`/`serial_encoder_API_elapsed_ms_per_image` have the same measured meaning. Missing resource/GPU data leaves those fields null while validated all-attempt SSE/latency arithmetic is retained in an INCONCLUSIVE partial report. Unbound E/PD vision activity during the measurement epoch is reported as an integrity issue, never silently called zero.
