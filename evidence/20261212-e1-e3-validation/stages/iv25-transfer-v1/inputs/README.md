# InternVL2.5 transfer input preparation

This CPU package copies exact existing image bytes, builds fixed request banks,
and later materializes open arrivals from a frozen positive forecast. It imports
Pillow and pure geometry only: no tokenizer, model, torch, transformers, network,
GPU or remote-code execution. This is author validation, not independent
runtime/model/source qualification.

The package is intended at CODE/inputs/ with prepare_inputs.py, anchor_recipe.py,
the exact wire_v2.py and client_v2.py copies, prepared/, and the separate
cpu-traffic-features.json. Development tests and temporary fixtures are not runtime
dependencies. No source or data outside this package is changed.

## Initial CPU build

```text
python -B prepare_inputs.py build --source E3_PREPARED --anchors CPU_ANCHOR_PREPARED --output FRESH_PREPARED --traffic-log FRESH_TRAFFIC_LOG.json
python -B test_inputs.py
```

The source prepared manifest, entity catalogue, seven anchor witnesses, pure
geometry source, wire and client have exact immutable pins in PINS. Source
inventory leaves and every copied image SHA are verified. Output must be fresh,
disjoint, and free of path aliases. No images are re-encoded or resized.

prepared/entities.jsonl has 727 rows: five calibration anchors T=1/3/5/7/10,
held interpolation T6, held support extrapolation T13, sixteen MMMU PD seed
occurrences, and 704 heldout MMMU occurrences. The source catalogue already
contains duplicate image bytes; all704 source occurrence weights are retained.
This is a previously exposed cohort, not a fresh blind quality benchmark.
All original MMMU prompt strings and image bytes remain unchanged.

Model is OpenGVLab/InternVL2_5-8B, revision
e9e4c0dc1db56bfab10458671519b7fa3dd29463. The request generation fields are model,
temperature0, seed0, max_tokens8 or64, ignore_eos true, stream true, and
stream_options.include_usage true. There are no thinking/chat_template_kwargs.
The exact E3 wire places original text followed by a URL-only image_url with the
exact JPEG bytes encoded as data:image/jpeg;base64. Request identity is conveyed
by the unchanged client header, not inserted into the body.

Tile geometry uses the reviewed448/14/.5/min1/max12/thumbnail policy. One logical
image may have T vision tiles. CPU expected V=256*T is metadata, not actual model
evidence; actual_tile_count and actual_visual_tokens remain null. A valid native
processor/packing/cache/source qualification is still necessary.

## Static phase paths and clocks

- calibration/T{1,3,5,7,10}/{warm,serial,backlog}/manifest.json
- heldout/T{6,13}/{warm,serial,backlog}/manifest.json
- pd_calibration/o64/seeds/manifest.json

Warm:12 serial requests, duration upper bound120s, clientC1. Serial:24 requests,
duration upper bound240s, C1. Backlog:16,384 reserved slots, closed-loopC64,
duration45s, primary[15,45). All synthetic outputs8. PD seed bank:16 serial
requests, output64, upper bound240s/C1. All static recommended_drain_s values30.
Unused closed-loop slots must stay separate from actual offered requests.
input-plan.json contains B1/anchor_T/anchor_V and each phase manifest/schedule SHA;
these are preparation identities, not actual deployment/reducer qualification.

The separate cpu-traffic-features.json has kind
CPU_processor_traffic_feature_log, actual_native_V_populated false, GPU_calls0,
prepared_manifest_sha256, entities_sha256, and entities[entity_id] with positive
visual_tokens, expected_tile_count, image_sha256, payload_sha256 and error null.
Heldout moments use all704 occurrences equally. Consumers must not substitute
these CPU expectations for observed native V in calibration.

## Post-forecast materialization

```text
python -B CODE/inputs/prepare_inputs.py materialize --static CODE/inputs/prepared --forecast ROOT/forecast.json --output ROOT/runtime_inputs
```

The forecast must bind static_prepared_manifest_sha256 and declare exactly one
positive output64 base_rate in outputs. The controller owns the stronger model/
calibration/source/freeze seal before service starts. This materializer does not
fit or select predictors and never reads service outcomes.

There are twelve waves: R1/R2 × three layouts × low/high factors .85/1.15.
Both use absolute open-loop Poisson arrivals for120s, primary[30,120), shared
combined drain420s. max_inflight equals the entire realized schedule length;
there is no global128 client cap. The engine PD max-num-seqs is an independent
deployment setting, not changed by this input package.

Dynamic plan runtime_inputs/evaluation-plan.json has orders/layouts/outputs,
duration_s, primary_seconds, combined_drain_s420, SLO, cells, forecast_sha256,
static_prepared_manifest_sha256, rate_factors, and scientific_verdict INCONCLUSIVE.
Every cell declares order, layout, output_tokens64, mode=load_id low/high,
deployment_relative IV25/heldout/{R}/{layout},
run_relative .../o64-{low,high}/service,
input_root_relative runtime_inputs, manifest_relative
v1/{R}/{layout}/o64-{low,high}/manifest.json, and expected_max_inflight.
Client phase/load_id are low/high, block R1/R2, workload_id ColdMMMU_o64.

Arrival seed is613251000+100*round_index+{low:0,high:1}; catalogue shuffle seed
613252000+round_index. Complete schedule bytes, request IDs, generation and image
order match across layouts in a round/load. R2 reverses layout/load order, with
independent fixed seeds. IDs are sel4-iv25-{R}-o64-{load}-{index:06d}; they are
unique across waves and paired only across fresh, independently cleaned layouts.

runtime-inputs-manifest.json binds the complete physical dynamic tree. All
manifests are passed through the exact source-pinned original client prepare_inputs
before the inventory is written. No service/quality/PASS result follows from this.

## Privacy and publication

Images, entity prompts, and data-URL bodies are private input payloads and must not
be automatically projected to public results. Public provenance may contain
recipes, source IDs, hashes, dimensions, tile expectations and licenses/source
citations, subject to the root publisher review. Generated metadata uses relative
source labels and contains no credentials, accounts, hostnames or personal paths.
Tests use owned temporary directories and synthetic forecasts; no real forecast
or live results are read.
