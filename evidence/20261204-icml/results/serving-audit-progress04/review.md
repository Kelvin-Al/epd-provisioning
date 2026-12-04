# Four-pair and one-arm independent progress audit

The unchanged frozen SSE validator v1.0.4 passes all 32 consistency checks
for each of the three newly available arms: both arms of seed 4120404 and
the 1E arm of seed 4120405. The fourth complete pair passes all six paired
identity checks. Nine prior reports for the first three pairs are reused
after matching the original and published hashes of all 93 captured pair
files. The campaign verdict remains INCONCLUSIVE.

The raw archive SHA256 matches the supplied digest. Original/public hashes
and byte counts were checked independently for 50 new or auxiliary files.
All three new metrics streams retain numerical tokens, times, ports and
label keys; only model-name label values differ through redaction. Each raw
proxy wrapper has the exact previously AST-verified wrapper bytes, adapted
source identity and frozen original-source identity. No validator, source,
criterion or selection changed. Python ran with bytecode suppression.

| Seed | Declared order | Requests per arm | Primary arrivals per arm | Completion-window rps, 1E / 2E | Actual joint SLO violations, 1E / 2E |
|---|---|---:|---:|---|---|
| 4120401 | 1E then 2E | 12,040 | 9,016 | 23.3111 / 25.0694 | 8,791 / 314 |
| 4120402 | 2E then 1E | 11,949 | 8,982 | 23.5639 / 24.9528 | 8,982 / 258 |
| 4120403 | 1E then 2E | 12,027 | 9,028 | 23.5250 / 25.0806 | 9,028 / 68 |
| 4120404 | 2E then 1E | 11,964 | 8,999 | 23.7139 / 24.9861 | 8,999 / 0 |
| 4120405 | 1E then 2E | 11,839 observed 1E | 8,944 observed 1E | 23.9139 / missing | 8,889 / missing |
| 4120406 | 2E then 1E | missing | missing | missing / missing | missing / missing |

All nine available arms have successful terminal records for every planned
request, known input/output usage and 64 output tokens. Failed, timed out,
unfinished and never-dispatched counts are zero, rather than omitted. Within
each complete pair, executed payload and actual input/output token counts
match by stable ID. Deployment identity and configuration match apart from
the declared split. Cold EC/physical visual-work and counter checks pass.

Only the four complete, identity-matched pairs enter paired inference. The
fixed 360-second completion-window mean rates are 23.52847/s and 25.02222/s;
the paired mean delta is +1.49375/s, median delta +1.47222/s and mean pairwise
ratio 1.063536. These are finite-window observations at the frozen offered
load, not maximum-capacity estimates. Primary-arrival completion rates that
include drain are reported separately. The unpaired fifth 1E arm is displayed
without changing either paired mean or paired replication count.

The equally weighted pair-level mean actual joint-reference violation
fractions are 99.37611% and 1.77708%; the paired mean difference is -97.59903
percentage points. Full primary-arrival denominators remain visible. Planned
arrival violations are also retained: seed 4120401 2E has 315 versus 314 by
actual dispatch. Separate TTFT/TPOT component rates and primary unknown-usage
counts are unavailable in the frozen report contract and remain null.

All-wave successful TPOT p90 changes are +0.6002, +1.1289, +0.8902 and
-0.3782 ms. Thus three pairs worsen and the fourth improves; the mean paired
change is +0.56028 ms and mean pairwise ratio is 1.033140. These are effects
on per-wave percentiles, not pooled request percentiles or primary-only
latency distributions. The incomplete fifth pair has observed 1E TPOT p90
16.64068 ms; no comparison is inferred.

| Seed | Exact text agreement, full primary cohort | Unequal primary text hashes |
|---|---:|---:|
| 4120401 | 7,453 / 9,016 = 82.6642% | 1,563 |
| 4120402 | 7,459 / 8,982 = 83.0439% | 1,523 |
| 4120403 | 7,435 / 9,028 = 82.3549% | 1,593 |
| 4120404 | 7,435 / 8,999 = 82.6203% | 1,564 |

For the new fourth pair, all-wave text hashes agree on 9,876/11,964 requests;
2,088 differ. The raw provenance report retains all-wave, primary, missing
and nonjoint-success counts. Text equality is descriptive: matching token
counts do not establish semantic correctness or quality preservation.
Pair 5 has no text comparison because its second arm is absent.

The frozen summary lists all six planned seeds: four complete pairs, one
single-arm pair and one pair absent from this capture. Absence from this
progress capture does not prove a run failed or was never attempted. Exact
two-sided sign-test p is 0.125 for throughput and joint SLO fractions, equal
to the attainable minimum with four nonzero pair differences. TPOT-p90 has
three positive and one negative difference, giving p=0.625. Deterministic
alternating order is not randomized assignment. This progress audit does
not establish general superiority, quality preservation, stationary capacity
or a long-horizon SLO guarantee.
