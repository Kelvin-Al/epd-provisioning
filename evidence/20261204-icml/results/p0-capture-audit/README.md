# Author-side P0 capture audit

This is a capture identity and completeness audit by the prospective harness author. It is not independent external scientific review. It leaves the original fit, scores, eligibility gates, windows, seeds and observations unchanged. No P1 data or outcome was read. The formal campaign verdict remains INCONCLUSIVE.

The public frozen v2 auxiliary auditor was run unchanged on both complete P0 captures. All 38 waves have zero integrity findings. Every wave logs readiness timeout 0, warmups 0 and probe rate 0, with an explicit readiness-skip message; expected and observed extra requests are zero.

| Capture | Waves | Planned main | JPEG records | Native successful requests | Physical forwards |
| --- | ---: | ---: | ---: | ---: | ---: |
| training | 14 | 6112 | 6112 | 6112 | 6112 |
| heldout | 24 | 9520 | 9520 | 9520 | 9520 |

All 15,632 generated JPEG hashes are unique across these new captures. Training has 6,112 unique hashes, heldout has 9,520, and the intersection is zero. This statement concerns the recorded actual JPEG-generation manifests; historical image payload disjointness is not claimed. Failed forwards and extra native requests are both zero.

All seven original training anchors and all twelve original heldout anchor/repeat rows remain eligible with empty ineligibility reasons. Every original row is retained. Heldout counts below combine the two repeats; each repeat has 24 serial requests.

| Heldout visual tokens | Serial JPEGs | Saturation JPEGs | Original eligible repeats |
| ---: | ---: | ---: | --- |
| 1936 | 48 | 3878 | 2/2 |
| 3600 | 48 | 2152 | 2/2 |
| 6084 | 48 | 1244 | 2/2 |
| 9216 | 48 | 778 | 2/2 |
| 10816 | 48 | 644 | 2/2 |
| 12544 | 48 | 536 | 2/2 |

No queue metric fields, finish-counter fields, invalid metric values, or counter resets were found in the audited full/central telemetry windows. There are 42 role/window checks for training and 72 for heldout, with at least 10 retained samples per check. Maximum observed sample gaps are 2.056389 seconds for training and 2.048209 seconds for heldout. These are descriptive sampling facts; no post-freeze density threshold or continuous-queue claim is added.

`capture-audit-summary.json` contains source/archive hashes and original per-anchor eligibility. `training-integrity-v2.json` and `heldout-integrity-v2.json` retain per-wave request, forward, JPEG and telemetry checks. `JPEG-manifest-file-identities.json` binds all 38 JPEG-generation manifest files. No estimator error, method ordering, SLO superiority, calibration transfer, or answer-quality conclusion is computed here.
