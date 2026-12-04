# Interpretation of the complete six-pair P1 study

All six predeclared seed/deployment pairs are complete and identity matched. The twelve arms retain all 143,364 planned requests, with successful terminal records, known input/output usage and 64 output tokens each. Failed, timeout, unfinished and never-dispatched counts are zero. Within each pair, executed payloads and actual token counts match by stable request ID. The independent audit records 384 arm-consistency checks and 36 paired-identity checks, with unchanged source and frozen criteria. These are consistency checks, not scientific acceptance gates.

Both layouts use four GPUs, the same model/runtime identities, 32 available CPU-affinity cores, 1-GiB PD KV memory, 512-token chunking, context 8192 and encoder concurrency one. The declared E/PD split differs. Workers and EC storage are fresh, with audited cold-cache and physical-visual-work records. Arrivals follow the frozen paired manifests at the declared rate of 24.95 requests/s for 480 seconds. Every one of the 53,845 planned primary arrivals per layout remains in the joint-reference denominator for [60,420).

## Finite-window observations

| Pair-level metric | 1E:3PD mean | 2E:2PD mean | Mean paired difference, 2E minus 1E | Signs | Descriptive two-sided sign p |
| --- | ---: | ---: | ---: | --- | ---: |
| Fixed completion-window throughput, requests/s | 23.65185 | 24.93333 | +1.28148 | 6 higher / 0 lower | 0.03125 |
| Primary joint-reference violation fraction | 97.92871% | 1.39156% | −96.53714 percentage points | 0 higher / 6 lower | 0.03125 |
| All-wave successful TTFT p90, seconds | 23.46384 | 0.93331 | −22.53053 | 0 higher / 6 lower | 0.03125 |
| All-wave successful TPOT p50, ms | 15.92293 | 16.50828 | +0.58536 | 6 higher / 0 lower | 0.03125 |
| All-wave successful TPOT p90, ms | 16.97187 | 17.51741 | +0.54553 | 4 higher / 2 lower | 0.68750 |
| All-wave successful TPOT p99, ms | 18.07591 | 18.68630 | +0.61039 | 4 higher / 2 lower | 0.68750 |

The mean of pairwise throughput ratios is 1.054309, corresponding to a descriptive 5.4309% relative increase; individual ratios range from 1.031868 to 1.075429. These ratios are averaged by deployment/seed pair, not computed by pooling requests. The rate observations count successful completions whose done timestamps fall in the fixed 360-second window. Arrival-cohort completion counts including drain are equal between arms within each pair and answer a different question. Neither measure identifies maximum saturation capacity at this single offered load.

The joint operational reference uses TTFT 2 seconds and TPOT 50 ms. Actual-dispatch and planned-arrival latency conventions remain separate: the first seed's 2E arm has 314 versus 315 joint violations, and the sixth seed's 1E arm has 8,049 versus 8,050; other listed counts agree. Separate TTFT-only/TPOT-only rates and the primary unknown-usage field are unavailable in the frozen summary contract and remain null. They cannot be recovered from latency percentiles.

## TPOT and output-text differences remain visible

The latency result is not uniformly favorable across metrics. TPOT p50 increases in every pair. TPOT p90 increases in seeds 4120401, 4120402, 4120403 and 4120405, but decreases in 4120404 and 4120406. The first three pairs' common direction must not be generalized to all six. Reported TTFT/TPOT entries are means of per-wave successful-request percentiles; they are not pooled request percentiles or primary-only latency distributions.

Exact primary-cohort text agreement ranges from 82.3549% to 83.2290% across pairs. All outputs have the same token budget, but token-count agreement does not imply identical answers. Text disagreement does not identify which answer is better, and the audit supplied no semantic-quality evaluator. The original manuscript already separates answer-quality qualification in Appendix E; these performance observations should retain that boundary.

## Statistical and claim scope

The six deployment/seed pairs are the replication units. The exact sign-test results are unadjusted descriptive observations conditional on independent pair signs; 0.03125 is the minimum attainable two-sided value for six nonzero signs. Deterministic alternating execution order is not randomized assignment or randomization inference. No new significance, superiority or campaign-acceptance threshold is applied. The consistency audit and frozen summary retain an INCONCLUSIVE campaign verdict.

The completed replays strengthen repeated finite-window evidence for the old frozen model's 2E:2PD recommendation in this declared four-GPU configuration and offered-load regime. They do not establish general superiority over prior serving systems, a stationary capacity boundary, semantic-quality preservation, or a long-horizon SLO guarantee. The original manuscript's §5.4 already distinguishes highest tested SLO-compliant rungs from exact stationary boundaries; the additional P1 evidence improves replication and duration rather than correcting an absent distinction. Forecasts remain supplied planning inputs, dynamic controller handoff remains future work, and hysteresis is an analytical condition rather than an experimentally validated switching benefit.

P0 is a separate new two-GPU synthetic iid-JPEG calibration with 4-GiB PD KV memory, chunking 2048 and context 16384. P1 uses the previously published frozen-model recommendation and did not deploy the new P0 fit. The two studies do not establish cross-configuration calibration transfer. P2 sensitivity and post-planned stability evidence require their own reporting and cannot replace these six original P1 pairs.

The exact final summary and frozen plotter identities appear in [provenance.json](provenance.json). [publication-checks.json](publication-checks.json) additionally binds the independent audit sources. The plotted values are retained in [figure-data.json](figure-data.json); no inputs or model fits were changed to produce the figure.
