# Post-planned exploratory long-window stability inputs

This is an explicitly exploratory addition prepared after the campaign owner observed P0 and the first 1E:3PD serving arm. It does not replace the original six P1 pairs or four P2 attempts. The sole 2E:2PD allocation follows the previously published frozen-model recommendation, not selection of the best newly measured arm. No paired inference, semantic-quality claim, or long-horizon stability/SLO guarantee is supported by this single seed.

The fixed design is seed 8120401, Poisson 24.95 requests/s, 1200 seconds of arrivals, and the fixed primary interval [60,1140), lasting 1080 seconds. Generation and reference SLO are inherited exactly from P1. The deployment is four GPUs, 2E:2PD, 1-GiB PD KV memory, chunking 512, context 8192 and encoder concurrency one. This follows the old P1 configuration; it is not deployment driven by the newly fitted P0 model.

The source 720-entity file is copied byte for byte. Images are not decoded or JPEG-encoded. Existing JPEG/body hashes, prompts, image references, generation, model/runtime and cohort identities remain unchanged. Original entity-preparation software is distinguished from the local Python that generates the new schedule. The actual frozen replay client must reconstruct and verify JPEG/body bytes before measurement.

Scheduling is conditional on the primary campaign being terminal, all twelve original P1 seed/arm slots having unique actual terminal records, and all four P2 slots having unique actual terminal records. A marker or a vacuously true check over a smaller set is insufficient; the controller must independently reconcile the frozen slot sets. It must hold the global allocation lock and have no active earlier-phase processes. Reserve the entire arm: 600 seconds startup + 1200 arrivals + 180 drain + 60 cleanup = 2040 seconds before the execution deadline, and reserve startup + all arrivals before the 11:45 Hong Kong dispatch cutoff. This serial phase shares the same followup allocation; it does not authorize parallel resources or a result-dependent execution gate. If the full arm cannot fit, retain a not-run disposition.

Report both the entire [0,1200) interval and the fixed [60,1140) primary interval, including all failed, timeout, unfinished and never-dispatched requests. Operational reference limits remain unchanged. Fixed 60-second diagnostic bins may report completion-time throughput, all-planned-arrival joint violations, and per-role/per-worker queue means and peaks separately. Missing data are not zero. No new victory threshold is introduced.

```bash
python prepare_stability.py \
  --source-manifest <ORIGINAL_FROZEN>/prepared/serving/seed-4120401/manifest.json \
  --protocol <ORIGINAL_FROZEN>/plan/protocol.json \
  --p2-preparer <P2_SOURCE>/prepare_followup.py \
  --benchmark-source <ORIGINAL_FROZEN>/harness/prospective_serving/benchmark.py \
  --output prepared
python -m unittest -v test_stability
python freeze_inventory.py --prepared prepared
```

Preparation and tests use only the Python standard library. Tests compare schedule bytes to the scheduling loop extracted from the original frozen `benchmark.freeze`, using the actual frozen entities. They also check arrival scope, payload binding, exact entity/generation reuse, exploratory disclosure, prerequisites, budget and refusal to overwrite. Only input/code identities are read, never scientific result files or remote state.

Execution authorization should bind `prepared/prepared-manifest.json` by SHA-256 and verify its `files` list relative to its parent directory. The inventory binds local source files and the original P2-helper and input identities. `ARTIFACTS.sha256` contains the final source/input hashes.

The final reviewed preparation is `prepared-v2/`; `prepared/` is the retained first draft and must not be executed or published as final. V2 adds the explicit twelve-slot P1 requirement; image entities and arrival schedule bytes are unchanged.
