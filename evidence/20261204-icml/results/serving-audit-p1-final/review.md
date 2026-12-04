# Final six-pair independent P1 audit

All six planned seed/deployment pairs are complete and identity matched.
Each of twelve arms passes all 32 frozen SSE v1.0.4 consistency checks;
each of six paired reports passes all six frozen identity checks. Nine
previous arm reports and four pair reports were reused after every source
file in those arms matched its previous original/public hashes and sizes.
Only the final three arms and final two pair reports were newly audited.
These are consistency results; the campaign verdict remains INCONCLUSIVE.

The supplied archive SHA256 is verified. All 199 raw/public file hash and
byte-count pairs were checked. Of these, 130 arm files are unchanged from
the previous capture. All three new metrics streams preserve numerical
tokens, times, ports and label keys, with only model-name label values
redacted. All three new proxy wrappers match the exact bytes already
independently recovered by AST, including the adapted and original source
identities. The controller records phase `finished`, stopped=false and
twelve unique primary attempts with exit code zero. Frozen validator and
summarizer hashes match their manifests. No source, input, selection,
scientific threshold or frozen criterion changed. Python used bytecode
suppression; archive code was never executed.

| Seed | Declared order | Requests per arm | Primary arrivals per arm | Completion-window rps, 1E / 2E | Actual joint SLO violations, 1E / 2E |
|---|---|---:|---:|---|---|
| 4120401 | 1E then 2E | 12,040 | 9,016 | 23.3111 / 25.0694 | 8,791 / 314 |
| 4120402 | 2E then 1E | 11,949 | 8,982 | 23.5639 / 24.9528 | 8,982 / 258 |
| 4120403 | 1E then 2E | 12,027 | 9,028 | 23.5250 / 25.0806 | 9,028 / 68 |
| 4120404 | 2E then 1E | 11,964 | 8,999 | 23.7139 / 24.9861 | 8,999 / 0 |
| 4120405 | 1E then 2E | 11,839 | 8,944 | 23.9139 / 24.8667 | 8,889 / 111 |
| 4120406 | 2E then 1E | 11,863 | 8,876 | 23.8833 / 24.6444 | 8,049 / 0 |

All 143,364 planned requests across twelve arms have successful terminal
records and known input/output usage. Failed, timed out, unfinished and
never-dispatched counts are zero, rather than omitted. Every output has
64 tokens; actual input lengths vary and are retained. Within every pair,
the executed payload and actual input/output token counts match by stable
request ID. Both layouts use four GPUs, 32 available CPU-affinity cores,
1 GiB PD KV memory, 512-token chunks and context 8192, with matching model
and runtime identities. The declared encoder/PD split differs. Cold-cache,
physical visual-work, queue telemetry and counter checks pass.

The primary arrival cohort is fixed by planned arrival in [60,420), and
completion-time throughput uses the fixed 360-second measurement window.
All 53,845 primary arrivals per layout remain in joint-reference violation
denominators. The separate arrival-cohort completion rate includes drain;
it is identical between arms within each pair and is not a capacity measure.
The mean offered-load completion-window rates are 23.65185/s and 24.93333/s.
The mean paired delta is +1.28148/s, median +1.33056/s, and mean pairwise
ratio 1.054309. Pairwise ratios range from 1.031868 to 1.075429. These are
finite-window observations at the frozen offered load, not maximum-capacity
estimates.

| Pair-level observation | Reference mean | Comparison mean | Mean paired difference | Signs, comparison minus reference | Exact two-sided sign p |
|---|---:|---:|---:|---|---:|
| Completion-window throughput, rps | 23.65185 | 24.93333 | +1.28148 | 6 positive / 0 negative | 0.03125 |
| Actual joint-reference violation fraction | 97.92871% | 1.39156% | -96.53714 percentage points | 0 positive / 6 negative | 0.03125 |
| All-wave successful TPOT p50, ms | 15.92293 | 16.50828 | +0.58536 | 6 positive / 0 negative | 0.03125 |
| All-wave successful TPOT p90, ms | 16.97187 | 17.51741 | +0.54553 | 4 positive / 2 negative | 0.68750 |

The six equally weighted seed/deployment pairs are the replication units;
requests are not independent replicates. At n=6 nonzero differences,
0.03125 is the minimum attainable two-sided sign-test p. P values are
unadjusted descriptive results conditional on independent pair signs, with
no acceptance threshold applied. Deterministic alternating order is not
randomized assignment or randomization inference. Favorable throughput and
TTFT observations coexist with the unfavorable TPOT p50 change in all six
pairs. TPOT p90 worsens by +0.6002, +1.1289, +0.8902 and +1.1126 ms in seeds
1, 2, 3 and 5; it improves by -0.3782 and -0.0806 ms in seeds 4 and 6.
Latency quantiles describe all-wave successful requests; averages of these
quantiles are not pooled request quantiles or primary-only distributions.

Joint-reference violations use TTFT 2 seconds and TPOT 50 milliseconds as
the frozen operational references. Planned-arrival and actual-dispatch
timing conventions remain separate: seed 4120401 2E has 315 planned versus
314 actual violations, and seed 4120406 1E has 8,050 versus 8,049. Other
listed joint counts agree. Separate TTFT-only/TPOT-only counts and the
primary unknown-usage field are unavailable in the frozen report contract
and remain null; no component rate is reconstructed from percentiles.

| Seed | Exact text agreement, full primary cohort | Unequal primary text hashes |
|---|---:|---:|
| 4120401 | 7,453 / 9,016 = 82.6642% | 1,563 |
| 4120402 | 7,459 / 8,982 = 83.0439% | 1,523 |
| 4120403 | 7,435 / 9,028 = 82.3549% | 1,593 |
| 4120404 | 7,435 / 8,999 = 82.6203% | 1,564 |
| 4120405 | 7,444 / 8,944 = 83.2290% | 1,500 |
| 4120406 | 7,325 / 8,876 = 82.5259% | 1,551 |

All-wave text agreement, missing-terminal and nonjoint-success counts are
also retained in the provenance audit. Exact text equality is descriptive:
matching payloads and token counts do not establish semantic correctness
or quality preservation, and disagreement does not identify which answer
is better. No semantic quality evaluator was supplied by this audit.

The frozen final index contains every planned seed and every actual arm,
with no excluded, duplicate, missing or replacement pair. These results
support the reported finite-window observations for this configuration and
offered load. They do not establish general superiority, stationary capacity,
quality preservation or a long-horizon SLO guarantee. P2 sensitivity and any
post-planned stability extension require their own evidence and cannot be
substituted for these six predeclared P1 pairs.
