# P2 optional configuration-sensitivity inputs

This directory prepares and freezes the already declared optional sensitivity slice. It reads only frozen inputs and code. It does not inspect P1 scientific results, run inference, contact SuperPOD, or change existing artifacts.

`prepared/entities.jsonl` is an exact byte copy of the published P1 entity file. Its JPEG hashes, prompt hashes, body hashes, image references, model/runtime identities, generation parameters, cohort identity and reference SLO are reused. No image is decoded or re-encoded by this preparation. The inherited manifest `software` field describes the original entity preparation; local schedule-generation Python is recorded separately in `provenance.json`. It must not be described as another JPEG-encoding environment.

At execution, the frozen benchmark client still reconstructs actual JPEG/body bytes from the original image root and checks image/payload hashes before its measurement clock starts. This local preparation has no image files and cannot substitute for that check.

The new schedules use seeds 7120401 and 7120402, 24.95 arrivals/s, duration 300 seconds, primary interval [60,240), and the exact canonical JSON, exponential-arrival, and independently reshuffled-cohort algorithms of the frozen benchmark. `prepared/plan.json` declares orders [[1,2],[2,1]] (encoder GPU counts), four allocated GPUs, 8-GiB PD KV memory, 512-token chunking, and context 8192. P2 executes only after the primary study and within the existing authorization/cutoff. It is measured configuration sensitivity, not a new accuracy claim for the old PD calibration.

## Prepare and test

Run from this directory with a Python environment that has the standard library; the preparer and tests import no inference, image-encoding, or GPU libraries.

```bash
python prepare_followup.py \
  --source-manifest <FROZEN_EVIDENCE>/prepared/serving/seed-4120401/manifest.json \
  --protocol <FROZEN_EVIDENCE>/plan/protocol.json \
  --benchmark-source <FROZEN_EVIDENCE>/harness/prospective_serving/benchmark.py \
  --output prepared
python -m unittest -v test_followup
python freeze_inventory.py --prepared prepared
```

Tests use the actual frozen 720-entity cohort. They verify byte-exact reuse, inherited identities, arrival bounds, primary membership, stable IDs, shuffled cycles, payload binding, source provenance, refusal to overwrite, and byte-for-byte equality to the schedule loop extracted from the frozen `benchmark.freeze` implementation. They do not re-encode JPEGs or evaluate any serving results. `freeze_inventory.py` writes a non-overwriting `prepared/prepared-manifest.json` whose `files` entries contain paths relative to that manifest's directory, SHA-256 and byte count for every other prepared file. The inventory also binds the four local source files and original input identities. Its sidecar records its own SHA-256. Execution authorization should bind these exact inventory bytes and verify every listed file. `ARTIFACTS.sha256` lists local source and generated artifact hashes.

## Calibration and deployment boundaries

P0 is a new two-GPU synthetic iid-JPEG calibration with 4-GiB PD KV memory, chunking 2048 and context 16384. Its new fit does **not** directly drive P1 deployment. P1 uses four GPUs, the MMMU cohort, 1-GiB PD KV memory, chunking 512 and context 8192; it compares splits recommended by the previously published frozen model. These are complementary studies, not an end-to-end transfer of the new P0 fit into P1, and they do not validate calibration transfer across those configurations.

P2 changes PD KV memory to 8 GiB while retaining the serving context/chunking and frozen image/generation identities. Without a separately qualified PD calibration, report it only as configuration sensitivity. Preserve every attempted arm and incomplete pair, and do not reinterpret P2 as outcome-dependent tuning of P1.
