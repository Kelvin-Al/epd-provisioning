# Bounded followup controller

This is a new execution package. It does not patch or overwrite the original
P0/P1 harness, serving overlay, input preparation, results, or running job.
The parent operator submits/transports it only after independent review.
No job submission command is part of this package.

The host template requests one node, four GPUs, 32 CPU slots, 96 GiB memory,
2:20 wall time and dependency `afterany:845063`. It dynamically reduces that
time limit to end before 2026-12-04 03:58 UTC (11:58 Hong Kong). The host
watchdog sends TERM 25 seconds before that absolute boundary, and KILL at most
20 seconds later. All new request dispatch remains before 03:45 UTC. The
controller additionally leaves 60 seconds for final process/GPU cleanup.

Required exported host settings:

```text
EPD_CAMPAIGN_ROOT=<original task root>
EPD_FOLLOWUP_DIR=<task root>/followup/controller
EPD_FOLLOWUP_PREPARED=<task root>/followup/prepared
EPD_SOURCE=<unchanged source checkout>
EPD_HF_CACHE=<original cache>
EPD_SIF=<same container image>
EPD_COHORT_ROOT=<original cohort root>
EPD_FOLLOWUP_TOKEN_SHA256=<independently pinned EXECUTE digest>
EPD_FOLLOWUP_FREEZE_COMMIT=<published followup freeze commit>
```

The root operator places `EXECUTE` and `code-manifest.json` in the new
controller directory. The manifest has `files:[{path,sha256,bytes}]`, relative
to that directory, and binds the controller, host template and inside entry.
Exclude dynamic `EXECUTE`, `container-observed.sha256`, active-job marker,
temporary files and the code manifest itself. The token contains:

```text
source_allocation: "845063"
freeze_commit: <same as EPD_FOLLOWUP_FREEZE_COMMIT>
code_manifest_sha256: <new controller/code-manifest.json>
original_code_manifest_sha256: <old code/code-manifest.json>
prepared_manifest_sha256: <new prepared/prepared-manifest.json>
original_prepared_manifest_sha256: <old root/prepared-manifest.json>
runtime_leaf_manifest_sha256: <qualification/serving-overlay-manifest.json>
protocol_sha256: <old code/plan/protocol.json>
expected_environment_sha256: <old code/qualification/environment.json>
container_sha256: <same actual SIF SHA-256>
```

The host checks the independently pinned token digest, then the controller
checks that digest again and compares the token's exact source allocation and
publication commit. It verifies every old/new prepared and code file, the
runtime leaf set/kinds, materialized override bytes, and container-symlink
target hashes. Container targets must stay under the frozen package prefix;
their contents remain bound by the SIF digest and are not followed/hashed
individually. The original proxy source is separately checked against the
already-frozen P0 source identity, closing a gap in the old source manifest.

The new allocation reruns the existing qualification operator and compares
model/checkpoint bytes, source manifest, torch, vLLM, CUDA and dependency
versions. It requires exactly four H800 GPUs and 32 CPU affinity slots. The
qualification output lives in the new result directory; no preflight process
creates that directory before the controller's exclusive creation check.
The host binds original code, inputs, serving runtime and cohort read-only.
No dependency installation, model download or overlay rewrite occurs.

P1 continuation reads only the old attempt status. If either arm of a seed was
previously attempted, the whole pair is left intact and never repeated,
regardless of outcome. Never-attempted complete pairs continue in the declared
six-seed order and original alternating arm order. A complete pair must fit
before either arm starts, including the second arm's latest arrival before
03:45 UTC. Each arm has a hard cap of startup 600 + arrivals + drain 180 +
cleanup 60 seconds. The unchanged service pool receives `--startup-timeout 300`
for each of its two ready stages, so their total launch allowance is 600;
this changes startup tolerance only, not the measured model or scheduler.

The original 240-minute P1 phase budget is cumulative across allocations. Each
old actual P1 attempt consumes its nonnegative recorded elapsed time plus a
conservative 60-second cleanup/accounting allowance, regardless of outcome.
Missing, malformed, timezone-free, reversed or nonterminal timing evidence
leaves zero additional P1 budget and is explicitly marked unknown. Continuation
pair admission and actual execution both use the earlier of the allocation
deadline and now plus the remaining original P1 budget. Actual continuation
phase elapsed time, including cleanup and interruption, is recorded in status.
P2 restores the separate allocation/global deadline and never inherits or
resets the P1 budget.

P2 is allowed only after all twelve actual primary slots each contain exactly
one terminal attempt. Completed, failed and interrupted are terminal; missing,
duplicate and stale-running records block P2. An unattempted mate of an old
partial pair is not fabricated as an attempt. P2 uses the separately hashed
input plan: seeds 7120401/7120402, orders [1,2]/[2,1], 8-GiB PD KV memory,
512-token chunks, 300-second arrivals, primary [60,240), and 24.95 requests/s.
It is configuration sensitivity only, without recalibration or a new win gate.

Every child runs in a new session. The controller records only descendant PID
identities with `/proc` start ticks, excluding reused stale PIDs from tree
expansion. Before each process-group signal it rechecks that the group still
contains a matching owned process birth identity. It never kills an arbitrary
PID returned by GPU telemetry. Forced interruption stops all remaining phases;
ordinary child failure remains an attempted outcome. Cleanup signals owned
groups, verifies no process on the allocated GPU IDs, and records its result.
All output is new `results-followup/`, with source/current allocation IDs and
the exact original-status digest. Existing output is never overwritten.
Resolved code, bundle, prepared, runtime-manifest and output paths must remain
under the original task root; an aliased output parent cannot escape it.

CPU smoke uses synthetic files and mocked subprocess/GPU interfaces only:

```text
python -B -m unittest -v test_controller
```

The tests cover full/half/missing primary attempts, strict twelve-slot gating,
pair budget/dispatch boundaries, exact token/source/proxy identities, leaf-set
and symlink checks, explicit sensitivity arguments, signal cleanup, PID reuse,
and full main-loop continuation/interrupt policy. No GPU task was submitted or
started during implementation.
