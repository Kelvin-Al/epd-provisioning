# R3 all-methods checkpoint: independent review

**Artifact/arithmetic consistency: PASS. Scientific campaign verdict: INCONCLUSIVE.**

The unchanged pre-data helper `independent_allmethods_r3.py` (`6bf51625daabdbc59281a224816abf9c0ea476fa94459772c7b5c30b41e1730d`) reviewed the designated closed calibration checkpoint. Its machine-readable report is `r3-all-methods-independent-review.json`, SHA256 `cb76e58f4ffd8830b2088e2ebe2438319f9e5d03533f971ea11faa9c1a5fb117`. No helper repair or scientific source change was needed. No heldout result was accessed and no remote/GPU operation was made.

The all-methods artifact SHA256 is `b41438775c4a7073dca8a76e69530764af78fe2e13d9667a9c178b4ad8df8991`; its actual ready SHA256 is `8f8b3b48ee15e30587818b03327af6e9db04317d9271f33aff1ac791e099c35c`. Both match the operator's independently supplied identities. The report binds660 consumed files, the176-leaf frozen R3 source inventory, the unchanged original common-only candidate and ready object, exact R3 migration approval, imported R2 common captures, fresh R3 source qualification, and all8 empirical profile summaries. Both configurations with two E replicas have the declared2E/2PD role coverage. All6 new empirical attempts completed in fixed order within their300-second inclusive caps, with verified two-window backend drains and cleanup.

Each table entry is **good completions inside the fixed30-second DONE-clock window**, followed by the arithmetic mean of the two rates. Both loads use the same frozen offered rates for every configuration. Rows are ordered by the frozen configuration order, not by favorable outcomes.

| Workload | Configuration | Low good | High good | Mean goodput (rps) | Frozen empirical rank |
|---|---|---:|---:|---:|---:|
| frontend_png_o8 | e1m1 |267|53|5.3333333333|4|
| frontend_png_o8 | e1m4 |267|374|10.6833333333|2|
| frontend_png_o8 | e2m1 |267|375|10.7|1|
| frontend_png_o8 | e2m4 |267|366|10.55|3|
| decoder_jpeg_o64 | e1m1 |693|870|26.05|1|
| decoder_jpeg_o64 | e1m4 |691|865|25.9333333333|2|
| decoder_jpeg_o64 | e2m1 |689|865|25.9|3|
| decoder_jpeg_o64 | e2m4 |674|850|25.4|4|

All source-bound raw arithmetic matches the frozen summaries and recommendations: frontend `e2m1`, decoder `e1m1`; neither empirical method abstained. The frontend winner exceeds the runner-up by only one good completion across the two windows. This ranking has no automatic significance or stable-superiority interpretation.

Every one of the9084 offered requests has a recorded successful terminal result. Successful terminal status is not synonymous with in-window SLO-good throughput. The16 windows contain8745 successful DONE completions, of which8433 meet the reference SLO. There are312 in-window SLO violations:294 at frontend/e1m1/high,9 at frontend/e2m4/high and9 at decoder/e2m4/high. The339 successful completions after cutoff are excluded from fixed-window throughput. Per-window planned counts, all terminal status counts, successes and after-cutoff good counts remain in the JSON report. No failure or negative observation was filtered.

The old2.4833333333333334 reservedGPUh debit is preserved. The new allocation reservation is37.46666666666667GPUh; their maximum cumulative reservation is39.95GPUh. At freeze generation32009.031167984 seconds remained before the scientific execution deadline, exceeding the reserved27060 seconds for30 complete900-second mandatory deployments plus final controller cleanup. This checks the recorded checkpoint, not future execution success or final resource accounting.

These are **budgeted fixed-rate short-probe SLO baselines**; either offered rate may be demand-limited. They are not global saturation, stationary capacity, or unlimited-load results. The components/classic/X candidate predictions remain unchanged. S2 is outside this review and is not a four-configuration oracle. Native/cache qualification is upstream frozen evidence whose source, role, input and current raw bindings were checked; this helper independently replays client wire arithmetic and does not claim an independent second native observer. No heldout gain, answer quality or production SLO conclusion follows from this checkpoint PASS.
