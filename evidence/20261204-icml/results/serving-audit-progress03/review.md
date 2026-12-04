# Three-pair independent progress audit

New pairs 2 and 3 were audited with the unchanged frozen SSE validator v1.0.4:
each of four arms passes 32 consistency checks, and each paired adapter report
passes six checks. Pair 1's previously audited reports were reused only after
all 31 captured pair-1 files matched their prior original and published hashes.
No unchanged pair-1 audit was rerun. The campaign verdict remains INCONCLUSIVE.

The supplied raw archive digest was verified. For 66 new/auxiliary files,
original and published hashes/sizes were independently checked; the other 31
files are verified unchanged pair-1 reuse. All four new metrics streams retain
their numerical tokens, times, ports and label keys, with only model-name label
values redacted. Each new raw proxy wrapper matches the exact bytes already
independently recovered by AST in the earlier audit, including its adapted and
frozen original-source identities. No validator, criterion, selection or source
input was modified. Every Python invocation/import used bytecode suppression.

| Seed | Declared order | Requests per arm | Primary arrivals per arm | Completion-window rps, 1E / 2E | Actual joint SLO violations, 1E / 2E |
|---|---|---:|---:|---|---|
| 4120401 | 1E then 2E | 12,040 | 9,016 | 23.3111 / 25.0694 | 8,791 / 314 |
| 4120402 | 2E then 1E | 11,949 | 8,982 | 23.5639 / 24.9528 | 8,982 / 258 |
| 4120403 | 1E then 2E | 12,027 | 9,028 | 23.5250 / 25.0806 | 9,028 / 68 |

Every listed request has a successful terminal record and known input/output
usage; all outputs contain 64 tokens. Failed, timeout, unfinished and
never-dispatched counts are zero in these available arms, rather than omitted.
Within each pair, executed payloads and actual input/output token counts match
by stable request ID. Both arms retain the same model revision, CPU allocation,
total GPU count, KV memory, chunking and context; only the declared split differs.
Cold EC/physical-visual-work and counter checks pass for the new arms.

At the fixed declared offered load and 360-second primary time window, the
seed-level mean completion rates are 23.4667/s and 25.0343/s. The mean paired
delta is +1.56759/s (median +1.55556/s); the mean of pairwise ratios is 1.066831.
These are finite-window throughput observations, not measured maximum capacity.
Primary-arrival completion rates include drain and remain a separate metric.

The seed-level mean actual joint-reference violation fractions are 99.1681%
and 2.36944%, giving mean paired difference -96.7987 percentage points. These
means weight deployment/seed pairs equally, not requests as independent
replicates. Planned-arrival violations are also retained: seed 4120401 2E has
315 by planned arrival versus 314 by actual dispatch; the other listed
joint counts are unchanged between the two timing conventions.

Less favorable observations remain explicit. All-wave successful TPOT p90
increases in all three comparison arms: +0.6002, +1.1289 and +0.8902 ms,
respectively. The mean paired increase is +0.87309 ms; the mean of pairwise
ratios is 1.051512. These are per-wave percentile effects, not pooled request
percentiles or primary-only latency distributions.

| Seed | Exact text agreement, full primary cohort | Unequal primary text hashes |
|---|---:|---:|
| 4120401 | 7,453 / 9,016 = 82.6642% | 1,563 |
| 4120402 | 7,459 / 8,982 = 83.0439% | 1,523 |
| 4120403 | 7,435 / 9,028 = 82.3549% | 1,593 |

All-wave text agreement and full nonjoint/missing outcome counts are preserved
in the provenance audit as well. Exact text equality is descriptive only;
matching token counts do not establish semantic correctness or quality
preservation, and these checks do not identify which answer is better.

The frozen progress summary lists all six planned seeds. Three complete pairs
are available; the other three are missing from this progress capture, not
assumed failures or proven unattempted jobs. Throughput, violation-fraction and
TPOT-p90 signs are each consistent across the three available pairs, but their
exact two-sided sign-test p=0.25 equals the minimum attainable p with n=3.
Deterministic alternating order is not randomized assignment. No general
superiority, paired statistical significance, quality preservation, stationary
capacity or long-horizon SLO guarantee is established by this progress report.
