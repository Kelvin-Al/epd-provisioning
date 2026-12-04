# Prospective input contract, version2

Scope is governed by [issue4](https://github.com/Kelvin-Al/epd-provisioning/issues/4). This version supersedes the proposed workload policies in `README.md`; that earlier source and its generated inputs are preserved as development artifacts. No new GPU or performance observation informed this change.

## Two fixed real-image policies

`frontend_png_o8` selects the48 unused public MMMU images with the largest original pixel counts, breaking ties by source SHA. It preserves the original PNG bytes, dimensions and MIME; the serving runtime must perform native image decode and any model resize. Output is eight tokens.

`decoder_jpeg_o64` selects the first48 of the remaining91 images by source SHA. It converts to RGB JPEG quality93/subsampling2/nonprogressive, with LANCZOS downsampling to a28-pixel grid only when original area exceeds1,254,400 pixels. It never upsamples offline. Smaller source dimensions remain unchanged. Output is64 tokens.

Both policies use runtime `min_pixels=784,max_pixels=1254400` and a1600-visual-token cap. This is **not a fixed actualV claim**. Original pixel geometry is not model token geometry; every entity's `actual_visual_tokens` stays null until new native observations. Actual per-request values and per-entity consistency are audited separately. The fixed source policy is never changed after seeing performance.

Within each48-image policy, sources are sorted by pixel count descending/source SHA tie and partitioned into16 adjacent triples. The minimum `SHA256('selection4-v2-split:'+workload+':'+sourceSHA)` in each triple is calibration, the other two heldout. Thus each policy has16 calibration and32 heldout images with approximately matched pixel strata. All96 row IDs/original-image SHA values are mutually disjoint and excluded from the old720 public row/image identities.

The immutable source revision is [MMMU validation876ce5cb](https://huggingface.co/datasets/MMMU/MMMU/tree/876ce5cb130f7f7e290ce4d9984357737d4db5cf). The30 cached parquet files are rehashed against the immutable LFS catalog, with no network fallback. There are139 unique eligible unused images; all are original PNG. The eligibility restrictions are one image, aspect ratio≤10 and prompt≤6,000 characters. The normalizer is the unchanged pinned Apache-2.0 source in `vendor/cluster_data.py`, with its license in `vendor/LICENSE`.

These are **metadata pressure-selected workloads**, not a representative sample of original subject/resolution distributions. The frontend class includes18 Agriculture and11 Diagnostics/Laboratory-Medicine images out of48. Subject mix, image processing and output budget differ across workloads: their contrast is not a pure source-pixel causal effect. Original PNG payloads can be large and can expose H/JSON/network/client/shared-CPU limits. The design does not guarantee native media is the bottleneck, that pool4 helps, or that full and X-only recommendations differ. Null, reversed and unresolved results remain valid outcomes. There is no answer-quality inference.

## Exact bytes and schema

Use `harness/wire_v2.py`, `harness/client_v2.py` and `validator/selection_audit_v2.py`. Earlier v1 files are retained rather than silently modified. The v2 wire recipe validates `image_mime_type` as `image/png|image/jpeg`, image signature and exact `image_sha256`, then emits canonical JSON with a URL-only image message. It performs no JPEG/PNG re-encoding during requests.

Each entity carries `schema_version:2,entity_id,workload_id,split,source,prompt,prompt_sha256,image_relative_path,image_mime_type,image_sha256,rgb_sha256,preencode_rgb_sha256,width,height,encoded_pixels,offline_downsampled,requested_visual_tokens,runtime_min_pixels,runtime_max_pixels,actual_visual_tokens,generation,payload_sha256`. `requested_visual_tokens=1600` denotes the cap policy, not an observed value. `source` includes immutable dataset/subset/row/image-column/original-image SHA and original size. No v2 PNG is labelled with a JPEG hash field. The decoded RGB hash follows Pillow `convert('RGB')`; it is a reproducibility check, not a measurement of GPU-visible pixels.

## Build and static freeze

```powershell
python -B inputs/prepare_v2.py build --parquet-cache <VERIFIED_LOCAL_PARQUET_CACHE> --catalog <IMMUTABLE_CATALOG_JSON> --old-rows inputs/reference/old720-public-row-identities.json --wire-source harness/wire_v2.py --output prepared-v2
python -B inputs/prepare_v2.py profiles --prepared prepared-v2
python -B -m unittest discover -s inputs -p test_prepare_v2.py -v
```

The actual static inventory is `prepared-v2/input-manifest.json`, SHA `6c47d913de11f4be827abe5cee48746ba03c68dc6d784da8e811b98ebdca61fc`. It binds96 encoded images, four entity files, a question-free identity projection and `input-plan.json`. It does not roll forward when schedules are later added.

The source-only v1 builder remains `prepare.py`; the v2 profiles command reuses its image-independent schedule helper with the new entity files. Warm8, serial24 and20-second closed-loop concurrency32 schedules are emitted under `profiles/{workload}/{warm|serial|backlog}/manifest.json`. Serial24 covers all16 calibration entities then eight repeated images in frozen shuffled cycles. E resource means average repeats within each entity, then weight the16 entities equally. Reserved unused backlog rows are not offered open-loop failures. All profile entities are calibration only.

`prepared-v1-provisional` is a byte-identical116-file copy of the earlier draft (`855f40ff...` static inventory); the original `prepared` was also left untouched. `v1-provisional-preservation.json` records the checks. Only `prepared-v2` is intended for this phase's execution.

## Per-workload arrival freeze and final prepared inventory

The fresh common baseline has two subdeployments: A uses E heavy timing on/PD heavy timing off for E resource and cached-embedding PD isolation; B is all-heavy-off for cold backlog and short open-loop observations. For each workload, B must obtain its cold backlog rate before its own short-open windows; it cannot wait for the other workload's deployment.

```powershell
python -B predictor/predict.py rate-from-backlog --run-dir <COMMON_B>/profile_backlog --prepared prepared-v2 --workload <WORKLOAD> --output <COMMON_B>/profile_backlog/rate.json
python -B inputs/arrival_windows.py build --prepared prepared-v2 --rates <COMMON_B>/profile_backlog/rate.json --workload <WORKLOAD>
# After both workloads have their schedules:
python -B inputs/arrival_windows.py finalize --prepared prepared-v2
```

The rate artifact uses only completed common cold-baseline client events,20-second SSE completion clock, calibration wire/output identity, and no candidate or validation observations. Final closed-deployment source/cache/token qualification and exact count replay are still required by the common reducer. This separates the early rate-policy derivation from the final binding of logs that continue growing during later common-open sampling.

Arrival factors are0.8 and1.1. The absolute Poisson generator and independent shuffled image-cycle generator are unchanged from v1, using seeds `12124000+workload_index*1000+block*10+load_index` and `seed XOR0x5EED`. No configuration enters the schedule, request ID or payload. Block0 uses calibration entities for30-second low/high windows; blocks1–3 use heldout entities for300-second low/high service windows with primary[60,240). Paths are `profiles/{workload}/open-{low|high}/manifest.json` and `windows/{workload}/b{block}/{low|high}/manifest.json`.

`arrival-freeze-{workload}.json` binds its rate artifact and every exact window file. Finalization checks all static and arrival leaves, then writes `prepared-manifest.json` with `files[{path,bytes,sha256}]` and design IDs. Candidate freeze checks this final inventory and rechecks each arrival-rate SHA against the finalized common profile before any other-configuration empirical probes or heldout validation.

Reference SLO is planned-offer-to-first-token≤2,000ms and client-observed per-request TPOT≤50ms, with no additional E2E gate. Absolute-open windows have the central policy's max_inflight256; hitting the cap records overflow rather than delaying arrivals. These are operational references, not quality or a victory threshold. Four fresh configurations share identical per-workload/block/load arrivals, entities and wire bytes. Distinct windows use distinct request/cache IDs and deployment caches must be isolated. Failed, unknown, overflow, late-dispatched and unfinished requests remain visible; completion-clock goodput is not after-drain arrival-cohort throughput.

Four CPU tests check the actual selected source strata/exclusions, all encoded-image/RGB/MIME/body identities, static inventory and real client-v2 profile interface, then replay all Poisson offsets and compare the per-workload request sequence byte-for-byte to the earlier batch algorithm using synthetic rates in temporary directories. The v2 manifest explicitly differs by max_inflight256 from the preserved v1 draft's8192. They provide no GPU/performance evidence.

Public staging of recipes and identity projections is separate from the private encoded image/question/parquet transport. Preserve the pinned dataset attribution and its underlying-image licensing qualifications.
