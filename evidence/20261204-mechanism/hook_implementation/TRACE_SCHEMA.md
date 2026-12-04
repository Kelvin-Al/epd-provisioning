# Mechanism trace v1 contract

Each JSONL event has `schema: "epd-mechanism-v1"`, `event`, `time_ns`
(monotonic), `pid`, `tid`, `case` (N/P/X), `pool_workers` (1/4),
`config_sha256`, `phase` and `fixture_sha256`. `request` is the canonical
encoder ID `chatcmpl-<HTTP x-request-id>`. Matching removes exactly one
`chatcmpl-` prefix, then tests anchored `mech3-`. Warmup `warm3-` and probe
`probe3-` never receive auxiliary CPU work. All cases share observers.

| event | Additional fields | Meaning |
| --- | --- | --- |
| api_span | request, scientific, start_ns, end_ns, status | Actual nonstream encoder API lifetime, including waits |
| api_observed | request, scientific, engine_input_count | Post-render ID checked against ingress; before engine submit |
| native_media_queued | request/null, scientific, submitted_ns, resource_id, actual_pool_workers | Actual native media submission, including jobs not yet started |
| native_media | request/null, scientific, submitted_ns, start_ns, end_ns, thread_cpu_ns, status, resource_id, actual_pool_workers | One real data-URL native loading call in the source-qualified media pool; request captured from API coroutine |
| work_queued | request, placement, submitted_ns, repeats | Auxiliary P work submitted to the same native media pool |
| cpu_work | request, placement (`front_pool`/`worker`), resource_id, submitted_ns, start_ns, end_ns, thread_cpu_ns, repeats, completed_repeats, rgb_digest, status | Real preloaded-JPEG decode + RGB digest work; all repeated digests checked; failed completed_repeats is unknown/null |
| physical_forward | request_ids, scientific, items, start_ns, end_ns, status | One actual outer encoder invocation; success item sum, not line count or CUDA kernels |
| worker_span | request_ids, scientific, start_ns, end_ns, successful_forward_calls, successful_forward_items, failed_forward_calls, auxiliary_work_calls, status | Synchronous logical E call path; X CPU work occurs before end and inside native worker-profile span |
| guard_failure | request/request_ids, reason | Identity/role/batching/pool/digest mismatch; run must not be silently qualified |

Native `epd_profiling` JSONL continues recording media/processor/render,
worker/engine_step/handoff, CUDA event GPU durations and actual visual tokens.
Native worker events gain `request_ids`. Existing native EC audit retains
`resident`, `ec_hit`, `ec_miss` with `{request,image,time_ns}` and
`visual_forward` with `{items,time_ns}`; the new patch emits successful
visual-forward audit in BOTH profiling branches. Scheduler cache decisions
are unchanged. Native visual-token fields are not inferred from JPEG size.

Only successful forward items count toward image conservation. Failed calls,
unknown IDs, warmups and partial requests remain explicit. N requires zero
aux work; P/X require exactly one aux event per counted successful one-image
request, with configured repeat count/digest. Resource wall-time and thread
CPU-time differ. Nested `cpu_work(worker)` is inside `worker_span`, not an
additional independent resource demand; union ownership intervals accordingly.
