# Frozen real-image workloads

Governing scope: [acceptance issue4](https://github.com/Kelvin-Al/epd-provisioning/issues/4). These CPU-only tools do not connect to SuperPOD, download data, or execute a model.

The two input policies are `vision5184_o8` (target approximately5,184 merged visual tokens, eight output tokens) and `decode1600_o64` (approximately1,600 visual tokens,64 output tokens). These names identify frozen policies, not experimentally established bottlenecks. Both use real MMMU questions and image pixels. Resizing and output budgets are experimental processing policies; no original-resolution-distribution or answer-quality claim follows.

The immutable source is [MMMU validation revision876ce5cb](https://huggingface.co/datasets/MMMU/MMMU/tree/876ce5cb130f7f7e290ce4d9984357737d4db5cf). All30 local parquet files are rehashed against the immutable LFS catalog before reading. There is no download fallback. The normalizer in `vendor/cluster_data.py` is copied byte-for-byte from the pinned Apache-2.0 [public preparation source](https://github.com/Kelvin-Al/epd-provisioning/blob/3ed184e3a83229806a9fa1adb2bc75f1744c6518/cluster_data.py), SHA `a80f2691c0e89b181a84c89be57f17be1ac48587c6a8cc6cbeb2f60ba4c9972c`.

The old720 public row IDs and original encoded-image SHA values are excluded before selection. The900-row public release has139 unused unique eligible single images after this exclusion and the fixed domain filters (aspect ratio≤10, prompt≤6,000 characters). Unique image groups are sorted by `SHA256('selection4-source-order-v1:'+original_image_SHA)`. The first96 groups are alternated between workloads; each workload's first16 are calibration and next32 heldout. Duplicate source images are deduplicated before this split. Thus all four groups, the two workloads, and the old720 have disjoint source-image SHA/row IDs. This is prospective separation from old experiment inputs, not a claim of untouched benchmark secrecy: the public dataset and the selection algorithm are known.

Source pixels are converted to RGB and resized once with Pillow LANCZOS, approximately preserving aspect on a28-pixel grid with area not exceeding the target. JPEG encoding is quality93/subsampling2, optimize/progressive false. Source encoded-image SHA, resized pre-encode RGB SHA, persisted JPEG SHA, decoded-JPEG RGB SHA, dimensions, prompt SHA and exact canonical request-body SHA are retained. `actual_visual_tokens` remains null until new native per-request token qualification. Geometry is an expectation and never substitutes for the runtime observation. The common processor range is `min_pixels=784,max_pixels=4064256`; input dimensions are already28-grid and within that range.

## Local build and checks

```powershell
python -B inputs/prepare.py build --parquet-cache <VERIFIED_LOCAL_PARQUET_CACHE> --catalog <IMMUTABLE_CATALOG_JSON> --old-rows <OLD_ORDERED_PUBLIC_ROW_IDENTITIES_JSON> --client-source harness/wire.py --output prepared
python -B inputs/prepare.py profiles --prepared prepared
python -B -m unittest discover -s inputs -p test_prepare.py -v
```

`build` requires a fresh directory. It emits `input-plan.json`, a static `input-manifest.json` with `files[{path,bytes,sha256}]`, four entity JSONL files,96 JPEGs, and a question-free identity projection. The static inventory binds files at input freeze; it is not silently rolled forward after schedules are added. Wire payloads use the shared stable `harness/wire.py` builder, URL-only JPEG messages, and no runtime JPEG re-encoding.

Entity files are `entities/{workload}/{calibration|heldout}.jsonl`. Each entity includes `entity_id,workload_id,split,source,prompt,image_relative_path,source_jpeg_sha256,rgb_sha256,width,height,requested_visual_tokens,geometry_visual_tokens,actual_visual_tokens,generation,payload_sha256`. The image path is relative to `prepared`. Runtime generation is deterministic temperature0/ignore_eos true/seed121204, with stream usage enabled. Payloads bind the complete prompt, JPEG and generation policy.

`profiles` emits client-compatible manifests under `profiles/{workload}/{warm|serial|backlog}/manifest.json`: warm8, serial24 from the frozen16-image shuffled cycles, and20-second concurrency32 cold backlog. The finite backlog schedule is a reserved request queue: unused tail is not an actually offered open-loop request population. All calibration requests use calibration images only. PD-isolation calibration separately reuses only these calibration embeddings and is explicitly warm at the EC boundary; headline service remains cold with new IDs and per-deployment cache isolation.

## Arrival freeze after common calibration

```powershell
python -B inputs/prepare.py arrivals --prepared prepared --rates <FROZEN_COMMON_RATES_JSON>
```

Rates JSON has `workloads:{workload_id:{common_cold_baseline_sse_rps:positive_rate}}`. The predictor must bind and qualify that value from the common baseline's20-second cold SSE completion window. Arrival rates are exactly0.8× and1.1× that value. No candidate-probe or heldout observation is used to choose either rate. The command refuses nonpositive/nonfinite rates and existing output files.

The command first writes30-second calibration-open manifests `profiles/{workload}/open-{low|high}/manifest.json`, then heldout service manifests `windows/{workload}/b{1|2|3}/{low|high}/manifest.json`. All are frozen before empirical candidate probes and heldout validation. Service duration is300s with primary[60,240). Poisson offsets use `Random(seed).expovariate(rate)`; image cycles use independent `Random(seed XOR0x5EED)` reshuffling. Seeds are `12124000+workload_index*1000+block*10+load_index`; block0 is calibration-open. Configuration IDs never enter arrival offsets, request IDs or wire hashes. The four fresh configurations share exactly the same per-workload/block/load manifest. Different windows have distinct IDs; cache isolation must also be enforced by the launcher.

The reference SLO is planned-offer-to-first-token≤2,000ms and per-request TPOT≤50ms; no extra E2E gate is added. These are operational references, not quality criteria or a new scientific win threshold. Failed, unknown-usage, late-dispatched, uncompleted and unoffered requests remain visible. Absolute-arrival service has max_inflight8192; hitting the cap records overflow rather than delaying arrivals to conceal the offered load.

`arrival-freeze.json` binds the rate artifact and exact schedule inventory. It is a second freeze, separate from the static image inventory. Client invocation is `harness/client.py run --inputs prepared --manifest <manifest> ...`; `run-profile` is used for serial/closed-loop profiles. No heldout result is read by these tools.

The three CPU tests check actual96-image identities/pixels/body bytes, every static inventory entry and the real client profile contract, then independently replay all schedule offsets using synthetic rates in a temporary directory. They do not supply scientific measurements or run HTTP/GPU traffic.

Images, question text and cached parquet are input material, not automatically a public publication bundle. The question-free identity projection and reproduction recipe can be staged independently; preserve immutable dataset/source attribution and the underlying dataset's image-source licensing qualifications.
