# E1 native timing overhead: measured observations

Four fresh deployments followed on/off/off/on, with N4 then Cold MMMU in each deployment. Each service clock is240s; reported completion windows are[30,210)/180s atC32. The encoder native profiler is the treatment; common selection/light/proxy/client observations remain active in both arms.

| Workload | Pair1 SSE loss | Pair2 SSE loss | Mean paired loss |
|---|---:|---:|---:|
| N4 | 1.6839% | 0.1971% | 0.9405% |
| cold_mmmu | 1.8151% | 0.0000% | 0.9076% |

Across these four workload-pair observations, measured SSE loss is0–1.8151%. Offered-TTFT P90 changes range from-0.6961ms to+36.7768ms. Preserve each pair and all metrics in [the full summary](pairs/SUMMARY.md); do not infer a universal overhead bound or statistical significance. The two workloads sharing a deployment are not independent replicates.

Independent raw-journal replay matched all eight primary completion counts and offered-TTFT P50/P90 values. All38419 actual service offers were dispatched and strictly successful; failure, unknown usage and fixed-output deviations are0. The92653 reserved unoffered entries remain separate from attempted requests. See [independent replay](independent-data-review.json) and [source/native identity](identity.json).

Native-off native-ready is unavailable; no native-ready pair contrast is imputed. The measured endpoints are common SSE completion, API return and explicitly defined TTFT cohorts.

Reserved resource use:4H800 ×2657s =2.952222GPUh, including startup, warmups, measured windows, drains and shutdown. No manuscript/LaTeX/PDF was changed. Scientific claim status:INCONCLUSIVE; these are scoped descriptive results.
