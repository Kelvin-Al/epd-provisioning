# Interpretation of the post-planned P3 observation

The single P3 2E:2PD arm completed all 30053 planned requests with successful terminal records, known input/output usage, finish reason length and 64 output tokens. Failed, timeout, unfinished, never-dispatched and missing-terminal counts are zero. The unchanged frozen SSE audit passes its 32 consistency checks. The plotter's fourteen indexed input hashes and sizes, together with six audit-artifact hashes, were checked before rendering. No source, fit, window or input was changed.

P3 is explicitly exploratory and post-planned: preparation followed observation of P0 and the first P1 1E:3PD arm. The layout follows the old published frozen-model recommendation, not an optimization over new observed arms. It ran after all twelve actual P1 slots and four actual P2 slots had terminal records. The new P0 fit did not directly drive this deployment.

The configuration is four H800 GPUs, 32 available CPU-affinity slots, 1-GiB PD KV memory, chunking 512, context 8192 and encoder concurrency one. Seed 8120401 uses 1200 seconds of arrivals at the declared 24.95 requests/s. The fixed primary interval is [60,1140), lasting 1080 seconds. Model/runtime, original entity, image, generation and schedule identities remain bound to the frozen plan.

| Descriptive endpoint | Full [0,1200) | Primary [60,1140) |
| --- | ---: | ---: |
| Planned arrivals, all outcomes retained | 30053 | 27038 |
| Successful completions by done timestamp | 30021 | 27044 |
| Completion-time throughput, requests/s | 25.01750 | 25.04074 |
| Joint reference violations / planned arrivals | 199/30053 | 5/27038 |
| Joint-reference violation fraction | 0.662164% | 0.0184925% |

The full result retains all 199 violations rather than reporting only the primary five. The remaining 194 fall outside the fixed primary cohort and remain visible in the twenty-bin figure. Actual-dispatch and planned-arrival conventions agree on these joint counts. Separate arrival-cohort completion rates including drain are 25.04417/s and 25.03519/s; they do not replace completion-time throughput. Completions can cross cohort boundaries, explaining why the primary done-time count is larger than its planned-arrival count.

All-wave successful actual TTFT p90/p99 are 0.819768/1.732177 seconds, with maximum 2.996088 seconds. TPOT p90/p99 are 17.225654/18.396185 ms, with maximum 22.473174 ms. These summaries have 30053 successful observations and are not primary-only quantiles. They do not establish semantic correctness or answer-quality preservation. There is no counterpart arm for a text-agreement comparison.

Whole-wave server audit records contain 30053 first EC misses, zero first EC/resident hits and 30053 visual-forward calls/items. Physical forward events do not carry request IDs; aggregate primary-time-window counts are not asserted as one-to-one primary-cohort bindings. This distinction remains in the independent audit.

All twenty full-window and eighteen primary sixty-second bins are retained. The queue panels report arithmetic sampled means and sampled peaks separately for E1, E2, PD1 and PD2. The full-wave sampled peaks are 4, 3, 26 and 39 requests, respectively; primary sampled peaks are 4, 3, 26 and 22. In particular, the higher full-wave PD2 peak is not removed by showing only the primary interval. Recorded samples do not imply continuous queue bounds or stationary stability.

This finite single-arm observation adds a longer duration diagnostic at the declared setting. It has no paired effect or sign test and does not establish maximum capacity, production stability, a long-horizon SLO guarantee, quality preservation or controller performance. It remains separate from the predeclared P1 and P2 comparisons. The original manuscript already distinguishes finite SLO rungs and separate quality qualification; these new observations retain those existing limits.

The recorded terminal and cleanup state, source/runtime/checkpoint bindings and Slurm metadata were audited separately. Those consistency and prerequisite checks are not scientific superiority gates. Overall reserved-resource accounting is a campaign-level ledger and is not the cost of a single calibration estimator or evidence of a cost saving.

See [full-primary-scope.md](full-primary-scope.md), [figure-data.json](figure-data.json), and [publication-checks.json](publication-checks.json) for the denominators, all bins and source binding. The original plotter's generated caption and provenance are preserved.
