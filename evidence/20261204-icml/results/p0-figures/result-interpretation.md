# Interpretation of the prospective P0 estimator study

All six declared heldout anchors qualified, each with two repeats: in-range V = {1936, 3600, 6084} and extrapolation V = {9216, 10816, 12544}, beyond the training maximum of 7744. Anchor-weighted MAPE averages the two observed repeat rates before computing each anchor's relative error. The two-repeat ranges in the rate figure are descriptive ranges, not confidence intervals.

| Frozen estimator | In-range MAPE (3/3 anchors) | Extrapolation MAPE (3/3 anchors) |
| --- | ---: | ---: |
| Components | 6.2095% | 3.1207% |
| Frozen X only | 6.2095% | 3.1207% |
| Unrestricted quadratic X | 6.2051% | 3.1126% |
| Quadratic G | 34.9446% | 22.6180% |
| Direct saturation demand | 1.9684% | 2.1450% |
| RF X | 8.7991% | 70.4074% |
| RF G | 38.3267% | 107.4127% |

Direct saturation-demand fitting has the lowest aggregate MAPE in both groups. The component model has lower error than the adapted RF estimators on this prospective set, particularly outside the training range, but does not improve on direct saturation fitting. The unrestricted quadratic X fit is slightly more accurate than the component fit in both groups; the near-coincidence gives no point-estimate advantage for shared-curvature component fitting here. Full-component and frozen-X rate predictions are exactly equal at every tested anchor, so the full decomposition supplies no additional prediction difference in this dominant-X regime. Aggregate rankings do not imply pointwise dominance.

The GPU-only estimators have greater error than their corresponding CPU-inclusive X estimators. This supports the measurement-boundary distinction within this deployment, rather than an end-to-end comparison with a complete prior system. Both frozen RF estimators return constant predictions at the three extrapolation anchors, while measured rates decrease. The quadratic models follow that decrease more closely over this finite range. These observations are consistent with the tested structural prior, but do not establish general extrapolation accuracy or a benefit unique to component decomposition.

The earlier retained interpolation analysis remains a separate negative result: RF-X and direct saturation fitting had lower MAPE than components there (4.5443% and 5.2701%, versus 8.9322%). Those historical and prospective studies use different calibration/test sets and must not be pooled into a new statistical superiority claim or selectively replaced by favorable extrapolation results.

The present evidence covers one model/runtime configuration, synthetic iid-RGB images encoded as JPEG, three in-range and three out-of-range anchors, and two repeats per anchor. Qualification and capture consistency do not establish long-term service stability, semantic answer quality, a general SLO guarantee, or predictive-controller performance. This is a matched-observation estimator comparison, not a reproduction of full ModServe, EPD-Serve or EAServe.

P0 uses a new two-GPU calibration with 4-GiB PD KV memory, 2048-token chunking and context 16384. P1 instead uses four GPUs, MMMU, 1-GiB PD KV memory, chunking 512 and context 8192 to test splits recommended by the previously published frozen model. The new P0 fit does not directly drive P1 deployment; the studies do not validate calibration transfer across these configurations. No P1 result is interpreted here.

The figures were generated without refitting or changing input artifacts. Exact predictor, score and frozen-plotter SHA-256 identities are recorded in [provenance.json](provenance.json); plotted values are retained in [figure-data.json](figure-data.json).
