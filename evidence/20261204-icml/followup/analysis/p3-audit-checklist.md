# P3 single-arm exploratory audit checklist

## Scope and source identity

- Wait for the owner to mark the snapshot ready; read no live result directory.
- Keep P3 separate under `serving_audit/p3_final/` and
  `serving_analysis/p3_final/`. Use only the terminal captured single-arm
  `results-stability/p3-exploratory-seed-8120401-2e/` and captured top-level
  records, preserving every failed, unknown, missing or interrupted outcome.
- Disclose exploratory post-planned status: the owner had observed P0 and
  the first 1E3PD P1 arm before adding P3. The 2E2PD choice comes from the
  previously frozen recommendation, not a winner selected from new outcomes.
- Verify prepared-v2 inventory SHA, all six inventory leaves, seed 8120401,
  30,053 planned arrivals, schedule/entity/payload/image hashes, model/runtime
  revisions and generation settings. Preserve relative `../entities.jsonl`
  structure; never substitute the earlier draft input inventory.
- Verify actual deployment is 2E2PD on four GPUs, 32 available CPU-affinity
  cores, 1 GiB PD KV, chunk 512, context 8192 and encoder max sequences 1.
  Verify proxy wrapper, original source, runtime-leaf and container identities.
  A mismatch is an integrity limitation, not a new scientific victory gate.
- Preserve exact old/new execution tokens and code manifests, observed
  container/SIF identity, actual qualification, spooled Slurm script, parent
  terminal marker, old followup terminal status and final allocation logs.
  Verify recorded 12 P1 plus four P2 unique actual terminal attempts and prior
  cleanup/stop status. Do not infer admission safety merely from a P3 directory.

## Frozen whole-wave consistency audit

- Run unchanged SSE audit v1.0.4 with the actual captured client/pool paths
  and prepared-v2 seed manifest. Do not alter a frozen validator if it reports
  a schema discrepancy; report the discrepancy first.
- Check unique planned IDs, exact actual sent-payload binding, complete
  lifecycle accounting and exactly one terminal per planned request. Preserve
  failed, timeout, unfinished, never-dispatched and missing-terminal counts.
- Primary planned arrivals are [60,1140), giving 1,080 seconds. Arrival
  duration is 1,200 seconds at 24.95 requests/s. Verify actual observation
  coverage and dispatch completeness separately; drain reaching the end
  cannot replace an unexecuted primary arrival cohort.
- Keep fixed-window successful completions by completion timestamp separate
  from primary-arrival completions including drain. Preserve all planned
  primary arrivals in the joint TTFT 2 s / TPOT 50 ms reference denominator;
  failure, timeout, unfinished, not-dispatched and unknown usage violate it.
- Audit actual per-request input/output lengths, finish reasons, usable timing
  fields and all-wave successful timing quantiles. A matching 64-token budget
  is not an answer-quality measurement.
- Check per-worker successful stop/length counters, separate abort/error,
  resets, scrape failures and scrape start/end intervals. Preserve conservative
  counter bounds; do not equate scrape-start observations with atomic samples.
- Audit cache miss/hit/resident events by anchored request identity, request-
  scoped image UUIDs, physical aggregate visual forwards, worker queue coverage
  and runner cleanup. Missing telemetry is not a zero value.

## Predeclared descriptive time bins

- Follow the immutable P3 plan's 60-second bins over full [0,1200) and
  primary [60,1140): 20 full bins and the 18 matching primary bins. Align
  bin edges to client `start_mono_ns`; bins are half-open. Report actual
  coverage and retain incomplete bins without shortening their denominators.
- For throughput in each bin, count successful completions whose done
  timestamp lies in the bin, divided by the fixed 60 seconds. This count may
  include earlier-arriving requests and is not an arrival-cohort count.
- For per-bin operational references and outcomes, assign requests by their
  planned arrival offset in the bin and retain the full frozen planned cohort
  denominator, including later drain completions and all terminal failures,
  missing terminal records and unknown usage. Report actual-dispatch and
  planned-arrival TTFT conventions distinctly when available.
- Report successful latency observations with their observed count and
  exclusions, without relabeling them whole-cohort quantiles. Retain full-wave
  frozen audit quantities unchanged alongside any descriptive raw-bin report.
- For queues, report per-role and per-worker mean/peak sample observations,
  sample counts, first/last times and gaps. Preserve each port's scrape times;
  do not infer zero from missing scrapes, interpolate missing measurements or
  silently sum asynchronous worker maxima as a simultaneous system peak.
- Preserve every bin, including adverse intervals. Do not choose a favorable
  subwindow, add a trend victory threshold, treat bins as independent seed
  replicates or retrofit scientific gates after observing results.

## Publication and interpretation

- Verify raw archive digest and every original/published file hash/size.
  Check all numerical metric tokens, monotonic times, ports and label keys
  survive redaction; record allowed label-value redactions separately.
- Keep raw prompts/text and machine/user addresses private. Public reports
  contain summaries, approved placeholders and descriptive hashes only.
- Record frozen validator source hashes, manifests and audit output hashes.
  Use Python bytecode suppression and verify no public cache files are added.
- P3 has one arm and one seed: no paired difference, paired sign test,
  request-level significance or semantic quality claim. Describe only this
  exploratory finite window; do not claim long-horizon stability or an SLO
  guarantee, and do not replace the original P1/P2 experiments.
