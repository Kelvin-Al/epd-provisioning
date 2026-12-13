# E3 v2 prospective service accounting

This is a new CPU-only, stdlib evaluator. It does not import the old evaluator,
change old evidence, fit coefficients, use a network observer, or claim a
performance PASS. Its author also authored earlier client/auditor components;
this author validation is not an independent author review.

Run after a closed capture and exact frozen CODE reconstruction:

```text
python -B evaluator.py --capture-root CLOSED --code-root CLOSED/code --source-commit FULL40 --freeze-sha256 FULL64 --output FRESH_OUTPUT
python -B test_evaluator.py
```

Both input roots must be free of symlinks/junctions/reparse points. The new output
must be disjoint and fresh. Reads are SHA-bound and checked again before output.
Capture and CODE inventories are verified, including leaves not used in arithmetic.
No files are rewritten in the capture. Raw prompts, image bodies, hostnames and
personal paths are not copied into result summaries.

## Frozen input contract

The dynamic plan is `runtime_inputs/evaluation-plan.json`, schema_version 1.
It declares `orders=["R1","R2"]`, outputs 64/192, duration_s 120,
primary_seconds [30,120], combined_drain_s 180, SLO identical to manifest.slo,
and pd_max_num_seqs 128. Its 24 explicit cells contain order, layout, output_tokens,
mode, deployment_relative, run_relative, input_root_relative (`runtime_inputs`),
manifest_relative (relative to that root), and expected_max_inflight.

Layouts are 1e3pd/2e2pd/3e1pd. Capacity uses closed_loop with a reserved 16,384-slot
bank and client limits 832/576/320. Consuming the entire bank is inconclusive even
when the recorded end includes drain. Unused capacity slots are reported
separately from actual offers. Only SLO uses absolute Poisson arrivals, max_inflight
equal to the complete schedule length, and offered_rate_rps equal to .70 times
that output's frozen outputs[*].base_rate. Schedule request IDs, images, generation
and ordered request/payload sequence must match across the three layouts within
each round/output/mode; consumed capacity prefixes may differ.

Deployment roots are `E3/heldout/R{1,2}/{layout}`, service roots
`o{64,192}-{capacity,slo}/service`. Client phase/load_id equal capacity or slo;
block equals R1 or R2. Drain filenames are
`drains/o{output}-{mode}-service.json`. The ordinary Pool source qualification,
actual per-role observer/native-profile configuration, closure, runtime identity,
actual V, image-membership and cold-cache evidence remain required. Source
qualification alone is not per-request proof. Source roles are encoder on / PD off;
native_profile_roles uses strings on/off, each native_profile_enabled uses bool.
Actual max-num-seqs is 1 for E and 128 for PD; client C256/PD is queued plus active,
not 256 simultaneous active requests in a PD engine.

## Pre-heldout seal

No live Git ACK is assumed. The original marker filenames and hash fields remain,
each with typed frozen_mono_ns. Root preheldout-seal.json must declare schema_version1,
kind cluster_local_before_heldout, source_freeze_commit, source_freeze_sha256,
plan_sha256 (code/plan/protocol.json), job_id, forecast_sha256,
runtime_input_inventory_sha256, forecast_marker_sha256, inputs_marker_sha256,
heldout_deployments_started0, sealed_mono_ns, timezone-aware sealed_utc, and
public_acknowledgement false. Its job, source, plan and artifacts must match actual
captured allocation/source/CODE. Forecast marker < input marker < seal < first
actual heldout deployment start is strict, on the same job monotonic clock.
Public source must already be committed; result mirroring is later provenance.

## Output semantics

summary.json, cells.json, groups.json and source-sha256.json retain all 24 slots.
Missing/unattempted slots are NOT_RUN; attempted/partial/missing capture evidence
is INCONCLUSIVE. Three qualified layout cells are required for each round/output/
mode oracle or regret. ABSTAIN and zero-denominator relative regret stay null.
No request is used as an independent deployment replicate.

Capacity ranking uses strict HTTP200 + valid SSE DONE + stop/length + typed usage
with exactly 64/192 output tokens, counted by actual DONE in [30,120), divided by90.
Full [0,120), drain [120,300), and [30,60)/[60,90)/[90,120) counts are separate.
Application success, transport/DONE, dispatch, rejection, overflow, actual offers
and reserved slots are distinct. Client terminal claims are checked against
compact independently retained first-content, final-last-content, finish, usage
and DONE milestones; no EOF timestamp substitutes for DONE.

SLO ranking uses good responses divided by **all frozen scheduled primary offers**,
including unoffered/failed/unknown cases. A primary-cohort response may finish in
drain. Offered TTFT starts at planned arrival; dispatch TTFT is separate. TPOT is
(last nonempty content-first nonempty content)/(reported output tokens-1), never
chunks/tokens. Type7 quantiles retain known/unknown counts. Completion-clock
SLO-good rps is additionally reported and is not the offer-cohort fraction.
Frozen conditional capacity recommendations are evaluated descriptively; this is
not a SLO prediction.

Actual HTTP inflight is dispatch-to-terminal interval occupancy; PD running and
waiting are separately sampled with GET intervals, endpoint brackets and sample
gaps. No numeric queue/saturation threshold is invented. Capacity attainment
remains INCONCLUSIVE. Startup PD dummy forwards are reported separately only
when members/request_ids are empty and a typed event time is strictly before
actual status.ready_mono_ns. PD forwards with real members, unknown time or any
serving timestamp remain incompatible with vision-free cached-only PD serving.

Non-CUDA worker duration is not CPU busy time. The finite study does not establish
peak capacity, stationary production behavior, model quality, or causal batching gains.
