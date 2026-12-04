# Final single-arm exploratory P3 audit

The single P3 arm passes all 32 unchanged frozen SSE v1.0.4 consistency
checks. All 30,053 planned requests have one successful terminal, known
input/output usage, finish reason `length` and 64 output tokens. Failed,
timed out, unfinished, never-dispatched and missing-terminal counts are
zero, rather than omitted. Actual input lengths range from 1,644 to 2,785
tokens (median 1,716), and executed payload/image identities remain bound
to the frozen schedule. Consistency PASS is not campaign acceptance; the
campaign verdict remains INCONCLUSIVE.

The raw complete-extensions archive digest and all 99 original/public file
hashes and sizes match. All 77 captured P2 and fixed prerequisite/source
files match the previously audited P2-final capture. P2 scientific checks
are reused rather than rerun. The new P3 metrics stream retains every
numerical token, monotonic time, port and label key, with model-name label
values redacted. The raw P3 proxy wrapper independently recovers the frozen
original source by AST without executing it. No source, input, validator,
scientific threshold or window changed.

This is explicitly an exploratory post-planned addition. Its disclosure
states it was prepared after P0 and the first P1 1E3PD arm had been observed.
The choice of 2E2PD follows the old frozen recommendation. It is not part of
the original six-pair P1 design, does not replace any P1/P2 result, and is not
a new-result optimization or a paired experiment.

Seed 8120401 uses 2E2PD, four H800 GPUs, 32 CPU affinity slots, 1 GiB PD KV,
chunk 512, context 8192 and encoder maximum sequences 1. Frozen generation,
model/runtime, inventory, entity/image and schedule identities match. The
arrival duration is 1,200 seconds at 24.95 requests/s, with predeclared primary
planned arrivals in [60,1140). The measured primary duration is 1,080 seconds.

| Fixed observation | Full [0,1200) | Primary [60,1140) |
|---|---:|---:|
| Planned-arrival cohort, including every outcome | 30,053 | 27,038 |
| Successful completions by done timestamp in the window | 30,021 | 27,044 |
| Completion-time throughput / fixed window seconds | 25.01750/s | 25.04074/s |
| Arrival-cohort completions including drain / fixed seconds | 25.04417/s | 25.03519/s |
| Joint TTFT 2 s / TPOT 50 ms reference violations | 199 / 30,053 | 5 / 27,038 |
| Joint-reference violation fraction | 0.662164% | 0.0184925% |

The 199 full-cohort violations and five primary violations are both retained;
194 violations lie outside the predeclared primary cohort. Planned-arrival
and actual-dispatch reference conventions produce the same joint counts in
both intervals. These are full planned-cohort denominators, including drain
outcomes and all failures/unknown usage had they occurred. The separate
completion-time counts include completions from earlier arrivals and exclude
later drain completions. Neither rate is maximum capacity or an SLO guarantee.
The supplementary full/primary counter source reproduces identical report
bytes and its primary counts reproduce the frozen audit.

All-wave successful actual TTFT p50/p90/p99 are 269.713, 819.768 and
1,732.177 ms, with maximum 2,996.088 ms. TPOT p50/p90/p99 are 16.321, 17.226
and 18.396 ms, with maximum 22.473 ms. These quantiles describe all-wave
successful observations, not primary-only or whole-cohort failure-inclusive
latency distributions. Token-budget identity supplies no semantic quality
evaluation. There is no counterpart arm for a text-agreement comparison.

Server audit events show 30,053 first EC misses, zero first EC/resident hits
and 30,053 aggregate visual-forward calls/items over the whole wave. The
27,038 primary-arrival image decisions are covered. Physical visual events
have no request IDs; primary-time-window forward count 27,039 is aggregate
time evidence, not a claimed one-to-one primary-cohort binding.

All four workers have 1,186 recorded snapshots with no reset or scrape
failure. Whole-capture maximum scrape gaps are below 1.075 seconds and
recorded observation intervals bracket the primary endpoints. Primary
waiting-queue peaks are 4 and 3 for the two encoders, and 26 and 22 for the
two PD workers. Queues are sampled observations, not inferred continuous
maxima or an assertion of stationary stability. The conservative primary
PD success-counter delta range [27,015,27,067] includes the exact 27,044
client completions. Stop/length success counts are kept separate from
abort/error; missing telemetry is never replaced by zero.

The reviewed 3efca driver, old 67bc controller, old/new tokens, runtime-leaf
manifest, observed SIF and prepared-v2 inventory bindings match. Captured
source records independently retain twelve unique actual terminal P1 and
four unique actual terminal P2 attempts, original terminal marker and the
normally finished, cleaned followup phase. The P3 checkpoint-reverification
record covers all 14 frozen checkpoint files and matches the independently
recomputed expected manifest identity. Its pinned source checks exact file
set, SHA256 and byte counts before dispatch. This Windows audit checks that
source and captured result; checkpoint bytes are not embedded in the archive
and were not physically rehashed a second time by this auditor.

P3 records one completed attempt, exit zero, stopped=false, phase `finished`,
children reaped, EC storage removed and final cleanup verified. Both captured
allocated-GPU absence checks are true. The additional final-metadata archive
has 21 independently checked original/public file pairs; 17 fixed source and
status files match the complete snapshot. The pinned safe Slurm ledger lists
all eight tracked jobs terminal, including both actual experiment allocations
as COMPLETED. Historical cancellations/failure remain in that ledger.
Resource attribution and partition analysis belong to the separate evidence
audit and are not recomputed here.

`audited-data-index.json` binds the plotting inputs and copies the immutable
60-second bin design: all twenty full-window bins and eighteen primary bins,
fixed completion-time denominators, planned-arrival outcome cohorts and
per-worker queue sample reporting. Keep all bins and adverse edge periods.
One exploratory seed/arm supplies no paired effect, sign test, independent
replication from requests/bins, semantic quality claim, stationary capacity
claim or long-horizon stability/SLO guarantee.
