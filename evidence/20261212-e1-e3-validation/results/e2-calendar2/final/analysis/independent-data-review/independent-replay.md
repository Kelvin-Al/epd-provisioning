# Independent original E2 replay

Scientific status: **INCONCLUSIVE**. Counts and arithmetic are descriptive.

The separate calculator imports no frozen reducer or evaluator. Every accessed capture leaf was checked against its inventory digest and rechecked. The supplied archive digest was independently reproduced. The author previously wrote a separate future model/interface, not the original predictor or evaluator.

| B | Workload | Split | Primary strict DONE /60s | rps | Primary offers | Offered TTFT P50/P90 ms (nearest rank) | Unoffered tail |
| --- | --- | --- | ---: | ---: | ---: | --- | ---: |
| B1 | cold_mmmu_o64 | 1:3 | 1389 | 23.150000 | 1389 | 1796.560414 / 1842.061639 | 14266 |
| B1 | mixed_resolution_o8 | 1:3 | 773 | 12.883333 | 773 | 4938.111823 / 5132.643899 | 15171 |
| B1 | cold_mmmu_o64 | 2:2 | 1854 | 30.900000 | 1854 | 929.799806 / 1617.230961 | 13589 |
| B1 | mixed_resolution_o8 | 2:2 | 1204 | 20.066667 | 1204 | 3281.363204 / 5854.459930 | 14538 |
| B1 | cold_mmmu_o64 | 3:1 | 1016 | 16.933333 | 1016 | 2781.012147 / 2840.081770 | 14814 |
| B1 | mixed_resolution_o8 | 3:1 | 650 | 10.833333 | 648 | 5914.422087 / 6233.103328 | 15361 |
| B4 | cold_mmmu_o64 | 1:3 | 1541 | 25.683333 | 1541 | 1506.636971 / 1573.049004 | 14048 |
| B4 | mixed_resolution_o8 | 1:3 | 844 | 14.066667 | 844 | 4527.650258 / 4764.642830 | 15067 |
| B4 | cold_mmmu_o64 | 2:2 | 1881 | 31.350000 | 1882 | 916.007630 / 1717.417537 | 13548 |
| B4 | mixed_resolution_o8 | 2:2 | 1210 | 20.166667 | 1209 | 3058.693958 / 5203.233807 | 14529 |
| B4 | cold_mmmu_o64 | 3:1 | 1016 | 16.933333 | 1016 | 2772.405099 / 2855.644848 | 14814 |
| B4 | mixed_resolution_o8 | 3:1 | 601 | 10.016667 | 601 | 6387.132125 / 6654.409468 | 15418 |

TTFT uses raw first-content minus planned-offer clocks. JSON also reports linear type7 quantiles, all failure/unknown counts, and clock-cohort and milestone checks. Unoffered reserved tails are not offered failures. Unknown primary TTFT is never imputed.

Frozen method selection and regret are recomputed only for already eligible methods. Frozen B1 mixed-resolution full-lane/classic abstentions and all B4 abstentions remain unchanged. Direct response remains a same-layout diagnostic without split selection.

B4 physical-forward/member evidence is matched between hook traces and native GPU-forward records, with histograms and coverage checks in JSON. This is not full runtime or source requalification.

Limits: one run; no general performance/SLO claim, no refit, no changed gate or source, no GPU, remote, Git or publication action.
