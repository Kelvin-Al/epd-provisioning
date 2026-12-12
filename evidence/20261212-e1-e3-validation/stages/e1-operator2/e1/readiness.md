# E1 readiness: local source audit and proposed execution contract

**Inputs and CPU analysis are ready for independent review; the runner/source freeze is still required.** This is a local planning/source review for [Issue 7](https://github.com/Kelvin-Al/epd-provisioning/issues/7). No GPU, remote, authentication or Git action was performed. The accompanying `protocol.json` records source SHA256 values and the remaining decisions. The author contributed to prior controller/validator code; this review cannot independently certify that entire stack.

## Treatment and endpoints

Root selected **native profiler only**. Keep the encoder selection hook `mode="on"` in both arms; set the encoder `VLLM_EPD_PROFILE_DIR` only for native-on. Keep all three PD roles selection-off and native-off. Each arm must start fresh processes: `epd_profiling._DIRECTORY` and profiling decorators are evaluated at import, so changing an environment variable after import does not toggle those paths.

The existing batching Pool does **not** expose that independent switch. Its per-role mode simultaneously changes selection wall spans and whether the native profiling environment exists. A bounded new Pool option is required; invoking the existing mode-on/off option would measure a bundled treatment. Record the actual process environment and imported module origins, rather than merely labelling an arm on/off.

Native-on adds native wall records and CUDA timing events around actual forwards. It queries event completion and reads elapsed times after the existing EC handoff; this is not evidence of absolute GPU utilization or a new synchronization-free production path. Both E1 arms retain common selection wall/light lifecycle events, actual-V and physical-forward membership, EC lineage, proxy observation, metrics and the load client. **Native-off is not all-observer-off.** There is no expected numerical overhead range or equivalence threshold.

Shared light `api_started`/`api_finished` provide encoder API latency and completed-return counts in both arms. The API endpoint follows response-object construction and differs from native `output_ready` and end-user SSE DONE. Native `output_ready` currently has a process/time identity but no request ID and only exists when native profiling is enabled. Off native-ready must therefore stay unavailable/null; it cannot be filled with API return, SSE first token or a nearest-time event. The on-arm native count is diagnostic aggregate evidence. A paired native-ready result would require a separately reviewed common event before execution, changing the shared observer, rather than an analysis-side substitution.

## Four deployments, two workload windows each

The order is native **on, off, off, on**. Adjacent deployments form two pairs. Every deployment runs N4 and then Cold MMMU, each with its own warm phase and fresh client clock. Workloads share a deployment and are not independent replicates. This is a deterministic ABBA order, not randomized treatment assignment.

Each service clock is **240 seconds**, with primary **[30,210)** and a **180-second denominator**, followed by at most 30 seconds of client/backend drain. All pending requests, overflow/timeout/unfinished records and source identity failures remain visible. Primary TTFT distributions use the primary-offered cohort and show the number observed, cohort total and missing/ineligible count; completion throughput instead uses DONE timestamps in the primary clock. These are different denominators. Report dispatch-to-first and offer-to-first p50/p90 separately, with linear interpolation at `(n−1)p`. Do not replace unknown values with zero.

The prepared manifests use closed-loop concurrency 32 for both workloads to hold the client policy fixed. That is a finite-load overhead experiment, not an assertion of physical capacity or open-arrival SLO attainment. Per-pair entity order, generation and payloads are identical; actual admitted prefix lengths may differ with completion rate. Do not trim the faster arm to match the slower arm. Pair request IDs can match across fresh deployments; workload and warm/science namespaces must differ inside a deployment.

Record each pair's on-minus-off rate and latency differences, and on/off rate ratio where the off denominator is positive. Keep the two differences and their arithmetic mean/range. Two pairs do not justify an invented confidence interval, request-level effective sample size, significance claim, small-overhead promise or production gain claim. PD queueing is reported; it is not a reason to reject a negative or small overhead effect and choose another rate.

## Existing sources and inputs

Aliases below denote old read-only campaign roots, not dependencies that may be edited:

| Alias / source | Reuse and boundary |
| --- | --- |
| `OLD_BATCH/harness/runtime_hook.py`, SHA `17d89a5af3b5eea2fc3564b3cc507287ec5036bec9a57b785be4c3aeb1acddc6` | Batch-aware common lifecycle/actual-V/physical membership; optional selection spans. No auxiliary P/X work. |
| `OLD_BATCH/harness/runtime_adapter.py`, SHA `ed763e4a310243909ea897e0bd90c59af407b9ad0f515a50356b8db9bcc15644` | Guarded source captures/patches; verify generated package, imported origins, SIF and base-source hashes freshly. |
| `OLD_BATCH/harness/client_v2.py` and `OLD_SELECTION/harness/client_v2.py`, both SHA `d1538ea1427e013c46b7c93abcae5a7e38ee4005b8ecb98cae68f21a6f91d6c4` | Same client; pair with its unchanged `wire_v2.py`. Supports frozen `run-profile` closed-loop manifests and explicit full-window authorization. |
| `OLD_BATCH/harness/pool.py` | Reuse owned-process, source qualification, metrics/drain/cleanup patterns. Existing guard fixes MM processor size to batching V4096, so cannot launch this E1 input policy unchanged. Native-only switch is also absent. |
| `OLD_SELECTION/harness/driver.py`, SHA `03f4b379f5ac5bf91141bfd48db24f871207ac6110112b71ef8cdf41d9b53da4` | Read-only reference for client invocation and full-window admission. Its old grant, stage matrix and calendar guards cannot govern Issue7. Do not call its whole main controller. |
| `OLD_MECHANISM/private/captures/primary-final/root/inputs/manifest.json`, SHA `bf1ab0707d71241c52eac91d15c9c0af916f3b2a60a9fc193aa53a5c8a346988` | N4 means no auxiliary work, four media threads. Use fixed V2304 JPEG entries 4–7, output8; requested geometry is not a replacement for actual-token evidence. |
| `OLD_ICML/publication/evidence/20261204-icml/prepared/serving/entities.jsonl`, SHA `3412534a66e342570271895fb6a65f9406489d990b7826e1d9a17b36a409c0ae` | Original720 MMMU entities/prompts, output64. Actual720 JPEGs are available in `OLD_ICML/cohort_rebuild_check/root-independent-rowid-replay/rebuilt-cohort/images`. Final preparation must rehash each used image against those entity records. |

Old mechanism and MMMU input manifests use different shapes from `client_v2`. The old MMMU manifest is480s and references a different entities schema. Reuse image/prompt/generation bytes through a **new frozen input adapter**, not by passing either old manifest directly. N4 old client used `mech3-` IDs; the shared selection hook/client require valid `sel4-...-000000` IDs. Freeze the transformed entities, request order, body hash, generation and the final manifest before the first arm. For variable-size MMMU, retain per-entity actual-V metadata; do not hardcode2304 or1600.

Client interface, using only final E1 frozen inputs:

```text
python -B harness/client_v2.py run-profile
  --inputs PREPARED --manifest PREPARED/WORKLOAD/PAIR/manifest.json
  --endpoint http://LOOPBACK:PORT/v1/chat/completions
  --output FRESH_RUN --deployment-id E1_DEPLOYMENT_RELATIVE_ID
  --drain 30 --deadline-utc AUTHORIZED_PHASE_END
  --last-dispatch-utc AUTHORIZED_LAST_ADMISSION
  --cpu-affinity CLIENT_LOGICAL_ID_1,CLIENT_LOGICAL_ID_2
```

The manifest contains `arrival_policy="closed_loop"`, `duration_s=240`, `primary_start_s=30`, `primary_end_s=210`, `max_inflight=32`, required SLO metadata, identities and a sufficiently long reserved request sequence. Its actual offered prefix has exactly one terminal per offered request. Unused reserved tail is not offered traffic. The source code loads image bodies and hashes payloads **before** setting the run clock; preparation is still paid in the whole-deployment budget. Never enforce only270s of process time and accidentally subtract preparation from the fixed240s run or its30s drain.

## CPU, cache and resource configuration

Old selection/batching pools divide allocated32 logical CPU IDs into2 for the client and30 for servers/proxy/controller, record the effective sets and run the client with an affinity wrapper. Retain the partition and inspect actual child affinity; no exclusive physical-core claim follows from it. CUDA devices are allocated4 H800, one per E/PD role. New admission must use the Issue7 grant and current ledger, never the old resource guard's expired deadlines.

Proposed constants are1E3PD, media4 at E/media1 at PD, E max-seqs1, PD max-seqs128, eager execution, prefix caching disabled, context8192, each PD8GiB KV/chunk512/no-async, no auxiliary work. Shared MM processor policy proposed `min_pixels=784,max_pixels=4064256`. That is a newly frozen setup; old N4 used1GiB PD KV and old MMMU used default processor policy, so do not describe it as a bitwise historical rerun.

The proxy adaptation injects `sha256("selection:"+request_id+":"+image_index)` UUIDs. Each fresh deployment creates a new EC store. Warm and scientific keys, and both workloads' keys, must be disjoint; repeat content can retain processor caches but each scientific request still needs audited E first-miss and actual physical forwarding. Neither `--disable-prefix-caching` nor request-scoped EC coldness proves all native processor/file caches are disabled. Preserve/cache-policy source and disclose it. Backend drain requires proxy/API and media/processor work plus all E/PD running/waiting queues to reach zero; client terminal/HTTP cancellation alone is insufficient. Retain birth-bound process ownership, role reaping, cache cleanup and allocated-GPU-idle evidence.

## Budget gap and admission

At root's four-deployment optimization, each inclusive900s envelope comprises:

| Component | Seconds/deployment |
| --- | ---: |
| Shared startup, source checks, **both** warm phases, both client payload preparations and workload-transition control |300|
| Two full240s service clocks |480|
| Two bounded30s drains |60|
| Owned cleanup and idle verification |60|
| Total |900|

Four envelopes use3600s at4 GPUs =**4 GPUh**. Root's E1 share4.5 GPUh is4050 reserved seconds and leaves only**450s** for any additional global fresh qualification, final postflight and control idle time. The old conservative600s preflight plus600s postflight allowances would require4800s total =**5.3333 GPUh**, exceeding the E1 share by**0.8333 GPUh**. Faster actual startup can make the run fit, but the current proposal cannot guarantee that global worst case. Root must either freeze a450s combined global cap or explicitly account one shared global qualification/postflight once in the overall E1/E2/E3 ledger. Root accepted the strict4.5GPUh admission bound and combined global qualification/postflight cap450s. The conservative600+600 example is **not the selected allowance**; it explains why there is no worst-case completion guarantee. If a cap is exceeded, retain INCONCLUSIVE/NOT_RUN and do not shrink measurement. The300s envelope must reserve the second workload's warm/preparation time rather than allowing the initial setup to spend all of it.

No service clock or180s primary window may be shortened to fit. Admit a new full remaining stage only when its fixed windows and mandatory release fit both the shared20 reservedGPUh cap and the2026-12-13 03:00HKT GPU hard stop. Charge all elapsed reservations, failed startup, idle review and cleanup; retain an incomplete arm/pair as INCONCLUSIVE. Do not retry because the effect is small or negative.

## Pure CPU arithmetic helper

`analyze_run.py` reads sealed `run.json/events.jsonl`, common light `traces/**/*.jsonl` and optional native `epd-profile/**/*.jsonl`; it recomputes the fixed-window SSE/API counts and TTFT populations without importing client or hook mathematics. Example:

```text
python -B e1/analyze_run.py --deployment SEALED_DEPLOYMENT
  --run-dir SEALED_DEPLOYMENT/N4/service --native-mode on --output FRESH_REPORT.json
```

It records deployment-relative input hashes, checks they remain stable, and never edits input evidence. Native mode is declared, so fresh runtime/source/mode/wire/actual-V/cache and backend qualification remain external requirements. `arithmetic_integrity=PASS` is **not scientific PASS**; its `scientific_verdict` remains INCONCLUSIVE. The five arm-arithmetic synthetic tests cover endpoint denominator separation, failure retention, duplicate/missing terminals, off-mode native leakage and clock shortening. Five further pair-summary tests retain signed ABBA contrasts, missing cells, identity/input mismatches and zero ratio denominators. Three adapter tests check complete inventories, namespace separation, immutable source identities and fresh outputs. This helper has not read any Issue7 GPU output.

## Final prepared tree and adapter correction

`prepare_inputs.py` accepts all source locations via CLI; no personal absolute path is stored in generated metadata. Output `prepared/` contains724 physical JPEG files (four N4 plus720 MMMU),743 inventory leaves and eight compatible manifests: `pairs/pair{1,2}/{N4,cold_mmmu}/{warm,service}/manifest.json`. Warm is12 serial requests; service is240s closed-loop32 with16384 reserved requests. Each paired native-on/off deployment reuses the same pair/workload manifest. There are distinct workload/warm/service request namespaces.

The first direct-copy preparation attempt stopped before creating output because rebuilt-cohort image SHA equals the old `source_sha256`, not the old wire-image SHA. `preparation-attempt1-failure.json` and the original direct-wire adapter snapshot preserve this fact. The final adapter reproduces SHA-pinned old `prospective_serving/benchmark.py` image_bytes: Pillow decode, convertRGB, default JPEG save. All720 reconstructed wire images must match the **unchanged old wire SHA and byte_count**. This is recovery of existing wire bytes, not a new quality or size policy. N4 bytes are copied unchanged. `input-compatibility.json` records successful pure-CPU loading of all8 manifests using the unchanged root-copied client plus a second complete743-leaf SHA/size check. No endpoint/run/GPU was invoked.

Exact preloaded wire payload totals are7,285,416 bytes for the four N4 entities and87,059,260 bytes for the720 MMMU entities. Service schedules are about3MB per pair/workload. These are byte components, **not measured RSS**; JSON/Python objects and the journal add memory.16384 offers correspond to68.2667/s over240s but do not guarantee an inexhaustible tail. An exhausted early schedule must retain the shorter observed clock as INCONCLUSIVE; it is not silently accepted as full240s.

Paired summary CLI is `python -B e1/analyze.py --index INDEX.json --output FRESH_DIR`. The index has8 arm rows with ordinal, pair, workload_id, native_mode, relative arithmetic-report path/SHA, and separately supplied native-only source qualification. Required identity declarations are E selectionon, PD selectionoff, E native profile enabled iff native-on, PD native disabled, fresh deployment and PASS/source-qualification SHA. This utility trusts that separate qualified declaration rather than independently reproducing the entire runtime certificate. Within each pair the manifest/entities/schedule/client/wire SHA values must match. Unknown/missing identity or source mismatch preserves raw observations and explicitly unqualified raw differences, while qualified paired differences stay null. Output contains8arms,4pairs (two per workload), signed on−off/ratio where defined and observed pair ranges. Native-ready pair contrasts remain null.
