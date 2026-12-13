# Original E2 findings

Scientific verdict: **INCONCLUSIVE**. All12 observations are source-qualified; full-lane prediction coverage is only3cells (B1 Cold-MMMU). Original B4 and B1-mixed abstentions remain.

Frozen full-lane choice2:2 reaches30.90req/s on B1 Cold-MMMU; GPU-only choice1:3 reaches23.15, descriptive regret7.75req/s (25.0809%). On the same3cells, MAPE is4.2295% full-lane,15.6472% GPU-only,20.2648% serial-inverse. Worker-only and same-information classic equal full-lane here. Extra-lane superiority is not established.

All5 B4 backlog anchors have actual batches2or3. B4 Cold1:3 primary has771 size2 calls; Cold2:2 and3:1 primary calls are size1. Configured max4 does not imply physical size4. Every observed rate, histogram, abstention and method denominator is retained in [the complete evaluation](heldout-evaluation.json).

B4 last serial completed24requests in17.3585s but lacks configured120s metric coverage. B1 mixed includesV196 with fitted media demand -0.0497294ms. Original qualification and positivity rules correctly abstain; no clipping/refit. Separate repair proposals do not replace this experiment.

Single counterbalanced matrix; no replicate CI or universal batching gain. X-G is non-CUDA residual, not CPU execution. Planned-offer TTFT includes the closed-loop wait for an inflight slot; no latency/SLO improvement claim. Actual cost3330s x4GPUs=3.70GPUh; cumulative E1+E2=6.652222222222223GPUh.

| Workload | Max seqs | 1:3 req/s | 2:2 req/s | 3:1 req/s |
| --- | ---: | ---: | ---: | ---: |
| mixed_resolution_o8 | 1 | 12.8833 | 20.0667 | 10.8333 |
| cold_mmmu_o64 | 1 | 23.1500 | 30.9000 | 16.9333 |
| mixed_resolution_o8 | 4 | 14.0667 | 20.1667 | 10.0167 |
| cold_mmmu_o64 | 4 | 25.6833 | 31.3500 | 16.9333 |
