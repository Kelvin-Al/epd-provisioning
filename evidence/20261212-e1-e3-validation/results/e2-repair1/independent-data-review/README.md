# Independent E2-repair1 closed raw replay

The raw report and request CSV were sealed before the parent evaluator output was read. The scripts import no campaign client, reducer or evaluator and use only stdlib. The author previously authored the shared client/auditor and related instrumentation: this is separate offline arithmetic/source replay, not external-author scientific certification or a second network observer.

The exact source `094eaffb5cfd08de981cea8f5a189b5367a63d0a`, CODE freeze `7ebf666f6d16c72e13f20422adf079666fa1452f66adb828d9c560b272cc82c4`, pre-heldout forecast `6f9b46f314166bc4d44fa38ee179bc14900bf5b9473cce537602642e6ef1fd49` and all906 listed CODE files plus freeze.json were checked. Consumed raw files agree with the closed capture inventory. All six bounded source/config/role/cleanup checks have no discrepancy. Full cache/physical/native qualification is still not replaced by this audit. The parent-supplied closed-archive SHA is recorded explicitly as supplied after its independent transfer verification; this script did not rehash that archive.

Across12 service waves: 196608 reserved schedule slots; 20604 actual offers, dispatches, valid HTTP200/DONE application successes and exact8/64-token successes; 176004 unused reserved tail terminals. No actual-offer rejection, timeout, unfinished stream, unknown usage or generation deviation is observed. These unused slots are not failed exogenous arrivals. Primary[15,75)/60s has13428 strict DONEs, of which6005 meet offered-TTFT<=2000ms and TPOT<=50ms; drain completions are separately retained (768 in[90,120)). All actually offered primary-cohort IDs remain the SLO denominator. Type7 available-observation latency quantiles disclose known/missing counts; undefined values are never filled with zero.

The fixed C64 client records its planned-dispatch clock before waiting for a free C64 slot. That is the frozen TTFT-offer and cohort clock; the observed offer instant is separate. Closed-loop throughput and latency do not describe an independent Poisson/exogenous-arrival process.

| B cap | Split | Workload | Actual offered | Primary strict DONE | SSE rps | SLO goodput rps | Primary actual forward histogram |
| --- | --- | --- | ---: | ---: | ---: | ---: | --- |
| B1 | 1:3 | mixed_resolution_o8 | 1179 | 746 | 12.4333 | 0.0000 | {"1": 743} |
| B1 | 1:3 | cold_mmmu_o64 | 2024 | 1326 | 22.1000 | 21.5667 | {"1": 1327} |
| B4 | 1:3 | cold_mmmu_o64 | 2375 | 1571 | 26.1833 | 26.1833 | {"2": 785} |
| B4 | 1:3 | mixed_resolution_o8 | 1348 | 861 | 14.3500 | 0.0000 | {"2": 430} |
| B4 | 2:2 | mixed_resolution_o8 | 1786 | 1158 | 19.3000 | 4.2833 | {"1": 671, "2": 188, "3": 36} |
| B4 | 2:2 | cold_mmmu_o64 | 2433 | 1596 | 26.6000 | 16.0833 | {"1": 1595} |
| B1 | 2:2 | cold_mmmu_o64 | 2751 | 1849 | 30.8167 | 30.8167 | {"1": 1849} |
| B1 | 2:2 | mixed_resolution_o8 | 1835 | 1197 | 19.9500 | 1.1500 | {"1": 1198} |
| B1 | 3:1 | mixed_resolution_o8 | 1016 | 637 | 10.6167 | 0.0000 | {"1": 637} |
| B1 | 3:1 | cold_mmmu_o64 | 1504 | 975 | 16.2500 | 0.0000 | {"1": 975} |
| B4 | 3:1 | cold_mmmu_o64 | 1364 | 886 | 14.7667 | 0.0000 | {"1": 886} |
| B4 | 3:1 | mixed_resolution_o8 | 989 | 626 | 10.4333 | 0.0000 | {"1": 623} |

## Physical batching and resource boundaries

All original image keys have exactly one completed physical encoding. The physical item sum equals the unique image count. No duplicate call/image, failed physical call, PD vision forward, call/worker bracket inconsistency or missing/mismatched native per-forward CUDA elapsed is observed in this bounded replay. A configured cap is never substituted for observed membership. B1 physical calls are size1. Across B4, observed physical maxima are2 or3, **never4**.

Primary multi-request forwards occur in only3/6 B4 cells:1:3/Cold,1:3/Mixed,2:2/Mixed. B4/2:2/Cold and both3:1 primary windows have size1 calls only, although multirequest calls occur elsewhere in their complete service prefixes. Both the complete-prefix and primary-contained histograms are retained. This experiment therefore does not demonstrate universal physical batch4 or a universal B4 performance gain.

Worker X is the union of owned worker spans for each physical resource, then summed across resources and divided by original encoded-image count. CUDA elapsed G is counted once per unique actual forward and divided by the same image count, not by batch calls or pixels/visual tokens. X−G is a **non-CUDA worker-owned residual**, not CPU thread busy time; CUDA elapsed is not absolute GPU busy time. Unknown/missing coverage would remain null or an explicit issue.

## Frozen choices and limits

- B1/mixed_resolution_o8: observed finite-C64 best`2:2` at19.9500rps. Full/classic/worker/serial frozen choice`2:2`, regret0.00000000; GPU-inverse choice`2:2`, regret0.00000000.
- B1/cold_mmmu_o64: observed finite-C64 best`2:2` at30.8167rps. Full/classic/worker/serial frozen choice`2:2`, regret0.00000000; GPU-inverse choice`2:2`, regret0.00000000.
- B4/mixed_resolution_o8: observed finite-C64 best`2:2` at19.3000rps. Full/classic/worker/serial frozen choice`2:2`, regret0.00000000; GPU-inverse choice`2:2`, regret0.00000000.
- B4/cold_mmmu_o64: observed finite-C64 best`2:2` at26.6000rps. Full/classic/worker/serial frozen choice`2:2`, regret0.00000000; GPU-inverse choice`1:3`, regret0.01566416.

This repair run repeats the earlier E2 input set; a forecast frozen before this rerun does not turn that repeated set into a new blind generalization test. All four raw client-response best splits are2:2. Both pre-heldout named OLS and NNLS full forecasts choose2:2 in all four groups. This is **not NNLS superiority**; full/classic/worker choices also coincide, so no extra full-component ranking advantage is established over those baselines here. Direct polynomial remains a1:3 same-layout diagnostic without a multi-split recommendation. Oracle/regret fields are descriptive conditional client-response comparisons, not stationary/physical/SLO capacity or quality claims; native eligibility remains separately reviewed.

Sixteen synthetic tests passed before the real-data replay, covering reserved tail, exact output8/64, primary boundaries, drain, missing capture, milestone tamper, actual-vs-declared batches, unique GPU accounting, resource unions and cross-phase/PD vision observations. Original E1/E2/E3 reports and all frozen scientific source/gates were not modified. No GPU, SSH, network, Git, auth or publication was performed. Scientific verdict: **INCONCLUSIVE**. Parent evaluator output is still unread at this seal stage.

Raw report SHA256:`18e629d9df56d7e6e2aab633f31b44644e928c664b2794d08fba0b6f2132f867`. CSV SHA256:`b2f6710525cb1a1e877a3d9419a8de6081d0e766e270c7819336e116d67754b6`. Core replay SHA256:`34f86cf01913ecd4a2c2c0e5fe3a17487fa8c20ec290da6d691a24fe23372eea`; batch replay SHA256:`ea9ae3ca79e2e2a3538fe741c3ca1ab98d0e4952fdbdaa00d80e26615bcd9184`.
