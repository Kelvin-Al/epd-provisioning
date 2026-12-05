# Encoder batching observer v1

This is a new observer over the pinned native encoder. It preserves model calls,
native scheduler decisions, stable modality sorting, and the native compatibility
groups. It adds no synthetic batching and no auxiliary work. The old observer and
old audit reports are unchanged. Actual runtime qualification remains unknown.

Use `runtime_adapter.py --capture SOURCE_CAPTURE --base-package BASE_VLLM
--output FRESH_VLLM`. `SOURCE_CAPTURE` has `runtime-overlay/` directly below it.
It is not a `vllm/`-prefixed source capture. The adapter verifies captured source
hashes against the SIF identity, verifies all installed base leaves, and rejects
unsupported replacement contexts. Source capture is read only.

The pool keeps the existing `EPD_SELECTION_CONFIG`,
`EPD_SELECTION_CONFIG_SHA256`, and `EPD_SELECTION_TRACE_DIR` interface. Every
role config must explicitly contain integer `encoder_max_seqs: 1` or `4`.
Existing `sel4-`, `warm4-`, and `probe4-` request IDs remain supported. JSONL uses
`schema: epd-selection-batching-v1`, with `event`, `time_ns`, `pid`, `tid`, role,
instance, config identity and mode. Heavy spans require mode `on` and native
CUDA timing requires `VLLM_EPD_PROFILE_DIR` set before process import.

| Event | Important fields and boundary |
| --- | --- |
| `physical_forward` | `batch_id`, unique `forward_id`/`call_id`, exact `members`, `items`, status, worker resource ID, and host `start_ns/end_ns` when on. The bracket encloses the actual native model/cudagraph call. |
| `worker_span` | Whole worker batch `batch_id`, resource ID, capacity 1, start/end, all scheduled request IDs, completed/failed physical call/item counts. This is shared batch ownership X, not per-request isolated latency. |
| `cache_save` | `mm_hash`, exact matching `members` and batch ID when available. Other cache allocation/decision events retain native identities; unknown lineage is not filled from an arbitrary batch member. |
| `native_media` | Request ID, submitted/start/end, thread CPU ns, status, resource ID `media:instance:pid`, native pool capacity. |
| `native_processor` | Request ID, start/end, thread CPU ns, status, resource ID `processor:instance:pid`, capacity 1 (the pinned renderer executor remains one worker). |

`members` is an ordered list of `{request_id,raw_request_id,image_index,mm_hash,
modality,actual_visual_tokens}`. Visual tokens are counted from actual native
`mm_position` metadata. The stable native sort is applied to the prepared item
list; each yielded native compatibility group consumes its exact consecutive
slice. Scheduler membership alone is never copied onto every physical forward.

Native profile JSONL retains `stage: worker` and `start_ns/end_ns`; it adds
`batch_id` and `request_ids`. Its `gpu_forwards` array contains one entry per
physical call with `{items,gpu_ms,batch_id,forward_id,call_id,members,modality}`.
`gpu_ms` is elapsed CUDA event time, not a GPU busy fraction. The outer worker
scope remains active until native profile emission. Join physical and native
records by forward ID, rather than positional or request-count multiplication.

For the frozen one-image-per-request cold campaign, the worker checks each
scheduled image key occurs in exactly one successful physical forward. A worker
may legitimately contain several physical calls. It rejects skipped/resident
scientific inputs, duplicate or missing encoded items, malformed canonical IDs,
and cross-request hash collision. Failures emit their original counters/status
and propagate. Warmup/model startup calls outside a scheduled worker may have no
batch/request identity; they are not scientific batch evidence.

Actual B4 evidence requires a successful identified physical call with at least
two items from at least two distinct scientific HTTP IDs, in each required
calibration/validation window. Four scheduler requests, four items spread over
four single-item calls, or a max-sequence flag are insufficient. The separate
campaign analyzer determines qualification and retains all distributions and
failed/incomplete cases.

Resource accounting must count each physical CUDA event once. The media
`resource_id` names the shared pool, not a single serial slot. Union media
intervals separately within each `(resource_id, tid)` thread slot, then sum
the per-thread busy times and divide by pool capacity and encoded item count.
Do not union all concurrent pool tasks once and then divide by capacity.
Worker X is unioned within its single-worker resource and divided by items;
processor intervals use their actual thread slot (pinned capacity one).
Do not multiply a shared interval by its request count or stack nested G and X.
Per-item demand derived as total resource work divided by encoded items is a
batch-accounting quantity, not an independently measured isolated latency.

CPU verification:

```text
python -B -X utf8 harness/test_batch_runtime.py --capture SOURCE_CAPTURE
```

The tests exercise four-item calls, compatibility splits, stable modality/output
ordering from the actual patched encoder methods, exact native CUDA-forward ID
binding, off-mode counters, cache lineage, failures, missing/duplicate items,
canonical ID parsing, the sequence cap, and source context drift. They use fake
models/CUDA events, no GPU/network, and do not prove runtime batching or benefit.
