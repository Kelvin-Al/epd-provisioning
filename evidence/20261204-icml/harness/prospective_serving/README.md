# Prospective paired SSE serving benchmark

This client freezes request bodies and Poisson arrival schedules before either GPU allocation is served. Both arms consume the same ordered manifest. Dispatch follows planned arrival times independently of earlier completions, and every planned request receives one terminal record, including failures and requests that never start.

The campaign defaults are six seeds `4120401` through `4120406`, 24.95 requests/s, a 480-second dispatch interval, and a primary planned-arrival cohort `[60, 420)` seconds. Generation uses `max_tokens=64`, `ignore_eos=true`, temperature zero, a fixed generation seed, SSE streaming, and reported token usage. TTFT 2000 ms and TPOT 50 ms are operational references from the paper, not a gate for claiming a quality or performance improvement.

## Dependencies

Python 3.10 or newer, aiohttp, and Pillow are sufficient. No inference-engine or GPU library is imported.

```bash
python -m pip install -r requirements.txt
python -m unittest -v test_benchmark
```

The six self-tests use only a loopback SSE fixture. They check identical paired inputs, usage-based token counts, failure retention, invalid finish reasons, unfinished and never-dispatched accounting, incremental persistence, and rejection of changed frozen inputs.

`python make_selftest_evidence.py --output <NEW_FIXTURE_DIR>` retains actual synthetic client artifacts for an independent validator. It produces paired success runs, missing-usage and invalid-finish runs, a timeout run, and an early-cutoff run against one common frozen manifest. `selftest_evidence_v2` records the current client, including invalid-finish handling; the earlier `selftest_evidence` is retained as an earlier execution. Both contain only synthetic text and images.

## Freeze the requests before serving

The cohort is JSONL or a JSON list. Each row contains a `prompt` string and an `image_files` list. Image paths must resolve inside the explicitly supplied image root. The historical MMMU cohort has 720 rows in this format. Absolute input paths are resolved locally and stored as paths relative to the image root; endpoint and private host identities are not written to the output.

Choose image encoding explicitly. `jpeg` matches the historical `process_image(PIL)` call by decoding the source image, converting it to RGB, and calling Pillow `save(format="JPEG")` with default options. `preserve` sends the source JPEG, PNG, or WebP bytes unchanged. The manifest records both source-file and transmitted-image hashes. Runtime reconstruction must reproduce the frozen body hash exactly.

```bash
python benchmark.py freeze \
  --cohort <COHORT_DIR>/requests.jsonl \
  --image-root <IMAGE_ROOT> \
  --image-encoding jpeg \
  --model Qwen/Qwen2.5-VL-3B-Instruct \
  --model-revision <MODEL_REVISION> \
  --runtime-revision <RUNTIME_REVISION> \
  --output <NEW_FROZEN_DIR>
```

`entities.jsonl` contains each cohort entity once, including its prompt, relative image references, source and transmitted image hashes, and body hash. Each seed directory contains `requests.jsonl`, `manifest.json`, and `manifest.sha256`. The manifest binds the cohort bytes, entity bytes, ordered schedule bytes, generation parameters, and declared model/runtime identities. These declarations still need the independent server qualification record.

Each request includes `request_id`, `entity_id`, `planned_offset_s`, `in_primary`, `prompt_sha256`, `image_sha256` (one value per image), and `payload_sha256`. Arrival offsets use `random.Random(seed).expovariate(rate)`. A separate RNG reshuffles the 720 cohort indices for each cycle, so cycling order does not alter the Poisson stream.

The body hash covers model, text, encoded images, and all generation parameters. The stable request ID is sent separately as `X-Request-Id`. Cold-media UUID injection and server-side forward/cache counters are handled by the campaign proxy and validator; an HTTP ID alone is not evidence of a cache miss.

## Replay one frozen seed

```bash
python benchmark.py run \
  --manifest <NEW_FROZEN_DIR>/seed-4120401/manifest.json \
  --image-root <IMAGE_ROOT> \
  --endpoint <LOCAL_ENDPOINT>/v1/chat/completions \
  --arm-label 2e2pd \
  --deadline-utc 2026-12-04T04:00:00Z \
  --dispatch-cutoff-utc 2026-12-04T03:45:00Z \
  --output <NEW_ARM_SEED_OUTPUT>
```

The limits correspond to noon and 11:45 in Hong Kong on December 4, 2026. The script rejects deadlines beyond those authorized campaign boundaries. It dispatches no request past the earlier of the manifest end, dispatch cutoff, or authorization deadline. Drain lasts at most 180 seconds and never crosses the authorization deadline. SIGTERM or SIGINT stops dispatch and cancels unfinished requests. A new output directory is required, preventing a rerun from overwriting a frozen attempt.

Use `--retain-text` only for local quality inspection. Without that flag, the output contains generated-text hashes but no answer text. Errors use constant categories rather than raw server messages or connection exception strings.

## Event and result schema

`events.jsonl` is append-only and flushed with `fsync` at 0.5-second intervals. It includes:

- `dispatch`: the frozen request identity and planned offset, `planned_dispatch_mono_ns`, `actual_dispatch_mono_ns`, and `executed_payload_sha256` computed from the actual body bytes supplied to aiohttp.
- `first_token`: the request ID and `first_token_mono_ns`. Role-only or empty-content SSE chunks do not count as the first text token.
- `result`: one terminal record with status `success`, `failed`, `timeout`, or `unfinished`.
- `not_dispatched`: one terminal record for a planned request that never starts.

Terminal records preserve the frozen request fields and contain `actual_dispatch_mono_ns`, `first_token_mono_ns`, `last_token_mono_ns`, `done_mono_ns`, `input_tokens`, `output_tokens`, `finish_reason`, `http_status`, `text_sha256`, `ttft_ms`, `tpot_ms`, `e2e_ms`, `usage_known`, and a constant `error` category. Unknown values stay null. Token counts come only from server-reported usage; characters and SSE event counts are never substituted.

All duration calculations use the same process monotonic clock. TTFT is first nonempty text content minus actual dispatch. TPOT is response completion minus first text content, divided by `(reported_output_tokens - 1)`, and is null for missing usage or fewer than two output tokens. `last_token_mono_ns` is also retained for alternate inter-token analysis. A terminal `success` requires an HTTP 200 response, an SSE `[DONE]` marker, and finish reason `stop` or `length`. Other non-null reasons are failed with `invalid_finish_reason`; generation-length qualification remains an independent check against the frozen `max_tokens`.

## Summary denominators and qualification

`run-config.json` binds the frozen manifest and records `start_mono_ns`, `cutoff_mono_ns`, `deadline_mono_ns`, UTC anchors, and client versions. `summary.json` adds measurement start/end and actual run-end monotonic times, full-request status counts, and the event-file checksum.

Primary SLO accounting uses requests whose **planned** arrivals fall in `[60,420)`. A request violates the reference if it fails, times out, remains unfinished, never dispatches, has unknown token usage, or exceeds either latency budget. Completed-only latency observations do not remove those requests from the denominator.

`completion_window_throughput_rps` counts all successful completions whose **done timestamps** lie in the primary interval and divides by 360 seconds. `primary_arrival_completed_per_window_second` instead counts successful requests from the primary arrival cohort, including those completed during drain, and divides by the same duration. These answer different questions and must remain separately named.

`observation_reached_measurement_end` says whether the process observed the entire primary time interval. `primary_arrivals_fully_dispatched` additionally requires the dispatch cutoff to reach the primary end and every primary request to have an actual dispatch timestamp. `measurement_window_fully_observed` requires both. An early dispatch stop followed by a long drain does not qualify as a full offered-load window.

The independent validator should recompute request coverage, paired ordered payload identity, dispatch lateness, planned-to-first latency, actual-dispatch-to-first latency, both throughput denominators, and all-request violation fractions from the manifest and event records. Client summaries alone do not establish campaign acceptance, image-cache qualification, model integrity, or answer quality.
