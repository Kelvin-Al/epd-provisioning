# Exploratory duration extension

This new package adds a single post-planned phase inside the same future
four-GPU/32-CPU/96-GiB, at-most-140-minute allocation. The campaign owner had
already seen P0 and the first 1E/3PD result before this addition. The 2E/2PD
configuration comes from the previously frozen recommendation; it is not a
selection of the best newly observed arm. This phase replaces no primary or
sensitivity attempt and supports no paired inference, answer-quality claim,
general stability guarantee or general long-horizon SLO claim.

`stability.sbatch` copies the reviewed host structure: dependency afterany of
845063, one allocation flock, one container and the same deadline watchdog.
It calls `sequence_inside.sh`, which first runs the unchanged old
`followup/controller/run_inside.sh`. A nonzero exit stops the sequence. Only
after a successful return does the new driver evaluate the extension.
No old host launcher is nested, so there is no second lock or container.
Original source, token, manifests and the 240-minute cumulative P1 logic remain
unchanged. The original host's dynamic allocation marker and observed-container
digest retain their existing runtime role.

Keep all previously reviewed `EPD_FOLLOWUP_*`, source/cache/cohort and SIF
environment values. Add:

```text
EPD_STABILITY_DIR=<task root>/stability/controller
EPD_STABILITY_PREPARED=<task root>/stability/prepared
EPD_STABILITY_TOKEN_SHA256=<independently pinned new EXECUTE digest>
EPD_STABILITY_FREEZE_COMMIT=<new publication commit>
```

Deploy the exact `stability_inputs/prepared-v2` bytes as the new prepared
directory, not the earlier draft. Its prepared-manifest SHA-256 is
`1c0455ee4f40818000ccbb781437f24b47f658d99a5ef3e496a13e6dfcb5a1b2`.
The new controller directory contains its own `code-manifest.json` and
`EXECUTE`; the original followup token and freeze remain unchanged. The new
token fields are:

```text
source_allocation: "845063"
post_planned: true
freeze_commit: <EPD_STABILITY_FREEZE_COMMIT>
code_manifest_sha256: <new controller/code-manifest.json>
prepared_manifest_sha256: <new prepared/prepared-manifest.json>
old_execute_token_sha256: <unchanged old EXECUTE, also EPD_FOLLOWUP_TOKEN_SHA256>
old_freeze_commit: <unchanged EPD_FOLLOWUP_FREEZE_COMMIT>
old_controller_sha256: 67bc69b06c52e9da63165c4d3330c4b0bf7eeb5f423ae8eb49447151348a6686
protocol_sha256: <original code/plan/protocol.json>
runtime_leaf_manifest_sha256: <qualification/serving-overlay-manifest.json>
container_sha256: <same observed SIF identity as the old token>
```

The driver verifies these bindings and hashes the old controller before loading
only its safe helpers. The unchanged old input verifier checks original/new
followup code, both earlier input inventories, SIF identity, proxy source and
all runtime leaf identities. The new code and input inventories are then
checked separately. Generation, entity, runtime, model and reference-SLO
identities must equal the original P1 manifest. Paths resolve inside the task
root; new output is exclusively `results-stability/` and cannot overwrite any
existing result directory.

The prerequisite gate reconstructs actual P1 records from the original and
followup statuses, requiring exactly twelve unique terminal slots. It separately
requires all four unique actual P2 terminal slots. Empty collections, missing
mates, duplicate records, unknown labels and nonterminal records do not pass.
The original terminal marker must match its final status timestamp. The old
controller must have normally finished in this same allocation, with its exact
token/source, no stop/error/discovery-incomplete flag and verified cleanup.
Terminal request/arm failures are retained; there is no throughput, latency or
success-rate eligibility threshold.

The exploratory arm is seed 8120401, 2E/2PD, 1-GiB PD KV memory, 512-token
chunks, context 8192, rate 24.95/s, 1200-second arrivals and primary [60,1140).
The service-pool command sets every one of these deployment parameters
explicitly, with startup-timeout 300 for each ready stage. It does not use the
old optional-sensitivity command builder, whose memory setting is 8 GiB.
The full 2040-second arm budget plus 60 seconds of final cleanup must fit.
Its latest arrival, after a conservative 600-second startup, must precede
03:45 UTC; the global deadline is the earlier of allocation end and 03:58 UTC.
Insufficient time or missing prerequisites leave an explicit not-run status.

The same-allocation environment qualification from the just-completed old
controller is checked against the original expected model/source/torch/vLLM/
GPU/CPU metadata and current dependency versions. No download, installation or
overlay rewrite occurs. Before budget admission, the existing checkpoint file
set and actual bytes are independently rehashed against the frozen byte
manifest using CPU reads only. GPU-idle checks run before and after the new phase.
The unchanged 67bc Executor supplies its process-birth-identity-aware ownership,
hard cap, signal handling and group/GPU cleanup. A forced interruption retains
the attempted outcome and cannot initiate a retry.

CPU tests:

```text
python -B -m unittest -v test_stability
```

When testing a relocated package, set `FROZEN_FOLLOWUP_CONTROLLER` to the exact
unchanged old controller file. Nineteen tests use synthetic statuses and mocked
execution/GPU interfaces; the actual frozen prepared-v2 plan/manifest contract
was also checked without inference. No GPU job was submitted or started during
implementation. Post-run analysis must retain all declared time bins and
failures; a transient good interval cannot be selected as a victory gate.
