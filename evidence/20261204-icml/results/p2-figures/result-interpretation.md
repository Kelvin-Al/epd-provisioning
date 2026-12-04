# Interpretation of the complete P2 sensitivity study

All two predeclared P2 seed/deployment pairs are complete. Four arms pass 128 frozen arm-consistency checks and twelve paired-identity checks. All 29,778 planned requests succeed with known input/output usage and 64 output tokens; failed, timeout, unfinished and never-dispatched counts are zero. Payload and actual token counts match within each pair. Cold-cache, physical-visual-work, queue, counter and cleanup checks are retained. These are consistency checks, not a scientific acceptance gate.

P2 uses four H800 GPUs, 32 available CPU-affinity slots, 8-GiB PD KV memory, chunking 512, context 8192 and encoder concurrency one. The two layouts differ in the declared E/PD split. Each arm receives 300 seconds of frozen arrivals at 24.95 requests/s; the fixed primary interval is [60,240), lasting 180 seconds. Both pairs reuse the original entity and generation identities. All 8967 planned primary arrivals per layout remain in the joint-reference denominator.

| Pair-level metric | 1E:3PD mean | 2E:2PD mean | Mean paired difference, 2E minus 1E | Direction in both pairs |
| --- | ---: | ---: | ---: | --- |
| Fixed completion-window throughput, requests/s | 23.66111 | 24.84722 | +1.18611 | Higher |
| Primary joint-reference violation fraction | 93.81822% | 0.00000% | −93.81822 percentage points | Lower |
| All-wave successful TTFT p90, seconds | 14.30498 | 0.39530 | −13.90968 | Lower |
| All-wave successful TPOT p50, ms | 15.99111 | 16.45575 | +0.46463 | Higher |
| All-wave successful TPOT p90, ms | 17.02289 | 17.52510 | +0.50220 | Higher |
| All-wave successful TPOT p99, ms | 18.08213 | 18.69065 | +0.60852 | Higher |

The mean of pairwise throughput ratios is 1.050240, a descriptive 5.0240% increase, with ratios 1.060973 and 1.039507. The fixed-window rate counts done timestamps inside the 180-second window. The separate arrival-cohort completion rates including drain are equal between arms within each pair. This is a finite-window comparison at one offered load, not a maximum-capacity estimate or a complete allocation search.

The joint operational references remain TTFT 2 seconds and TPOT 50 ms. The 1E arms have 4478/4478 and 3934/4489 violations; both 2E arms have zero observed violations. Actual-dispatch and planned-arrival joint counts agree in all four arms. Separate TTFT-only/TPOT-only rates and primary unknown-usage fields remain unavailable in the frozen summary contract rather than being inferred from percentiles. Zero observed violations in two finite windows do not establish a long-horizon guarantee.

The TPOT changes are retained alongside the favorable throughput and TTFT observations. Both pairs have higher TPOT p50, p90 and p99 in the 2E layout. The quantiles describe all-wave successful requests, not a primary-only distribution or a pooled request percentile. Exact primary text agreement is 3697/4478 (82.5592%) and 3733/4489 (83.1588%). Equal token budgets do not imply identical answers, and disagreement does not identify which answer is better. No semantic-quality evaluator was supplied.

Two deployment/seed pairs are the independent units. Same-direction nonzero effects have exact two-sided sign-test p=0.5, the minimum attainable at n=2. These are unadjusted descriptive statistics conditional on independent pair signs. Order is deterministic alternating, not randomized assignment, and no new significance or acceptance threshold is applied. The campaign verdict remains INCONCLUSIVE.

P2 supports a scoped configuration-sensitivity observation. It must remain separate from the six P1 pairs. P1 and P2 differ in KV memory, seeds, arrival duration, primary-window length and deployment session; their difference cannot be attributed purely to KV capacity. This study does not validate a transferred PD calibration or the accuracy of an optimizer under the memory change. The new P0 fit did not directly drive either serving phase. No P3 scientific result is interpreted here.

For this figure, use [the P2-specific scope caption](p2-specific-scope-caption.md). The original frozen plotter's `captions.md` and `provenance.json` remain unchanged and contain its fixed P0/P1 background statement. [p2-scope-provenance.json](p2-scope-provenance.json) binds the actual P2 setting; [publication-checks.json](publication-checks.json) binds the final summary and audit sources.
