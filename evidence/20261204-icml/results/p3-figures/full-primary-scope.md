# P3 full-window and primary-window scope

This is the single post-planned exploratory arm, seed 8120401, using the previously published 2E:2PD recommendation. It was prepared after P0 and the first P1 1E:3PD arm had been observed. It neither replaces the original P1/P2 pairs nor supplies a paired comparison or sign test.

The deployment uses four H800 GPUs, 32 CPU-affinity slots, 1-GiB PD KV memory, chunking 512, context 8192 and encoder concurrency one. Arrivals last 1200 seconds at the declared 24.95 requests/s, with the fixed primary interval [60,1140). The actual time-series plot contains every 60-second bin: twenty full-window bins, including both trim periods, and eighteen primary bins.

| Fixed observation | Full [0,1200) | Primary [60,1140) |
| --- | ---: | ---: |
| Fixed duration, seconds | 1200 | 1080 |
| All planned-arrival outcomes | 30053 | 27038 |
| Successful completions by done timestamp | 30021 | 27044 |
| Fixed completion-time throughput, requests/s | 25.01750 | 25.04074 |
| Arrival-cohort completions including drain / fixed seconds | 25.04417 | 25.03519 |
| Joint operational-reference violations | 199/30053 | 5/27038 |
| Joint-reference violation fraction | 0.662164% | 0.0184925% |

Both the full 199 and primary five violations are retained. The 194 violations outside the predeclared primary cohort remain in the full result. Actual-dispatch and planned-arrival conventions yield the same joint counts here. Done-time counts and planned-arrival counts are different numerators: a primary completion window can include completions from earlier arrivals, and full-window completions exclude later drain completions. No denominator is changed to make the measurements agree.

All 30053 planned requests have successful terminal records, known usage, finish reason length and 64 output tokens. Failed, timeout, unfinished, never-dispatched and missing-terminal counts are zero. These outcomes are observed finite-window facts, not a long-horizon guarantee. All-wave successful TTFT/TPOT percentiles are not primary-only or failure-inclusive distributions. No counterpart arm supplies a text-agreement or quality comparison.

Queue means and peaks remain separate sampled observations for each worker. Means are arithmetic means of recorded gauge samples, not time-weighted integrals; peaks are sampled maxima, not continuous bounds. All bins remain visible and missing data would remain null. One exploratory seed provides no independent replication from requests or bins and no paired superiority, quality, stationary-capacity or production-stability claim.
