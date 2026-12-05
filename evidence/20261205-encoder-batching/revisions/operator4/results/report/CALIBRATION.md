# Calibration diagnostics; heldout validation NOT_RUN

These values are copied or arithmetically derived from the original frozen analyzer JSON reports. No original profile, forecast, gate or runtime was modified. The four heldout cases remain NOT_RUN and both planned pair comparisons remain unknown.

The original forecast qualification is **INCONCLUSIVE**. Both backlog profiles retain their sole false check: `PD_nonbinding_operational_condition`. The other recorded structural checks pass, and both strict-serial profiles retain PASS. The four profile SHA bindings match the recorded forecast; the failed condition is not a file-integrity mismatch.

The controller stopped at the pre-heldout qualification gate. No calibration rate is an independently validated prediction, and no capacity or SLO gain PASS is issued.

| Arm / max-seqs limit | Backlog qualification | Offered-prefix successes | Physical calls | Actual call-size histogram | Primary E API rps | Primary raw SSE DONE rps |
| --- | --- | ---: | ---: | --- | ---: | ---: |
| B1 / 1 | INCONCLUSIVE | 654 | 654 | {"1": 654} | 10.0500 | 10.0500 |
| B4 / 4 | INCONCLUSIVE | 687 | 345 | {"1": 174, "3": 171} | 10.5750 | 10.5000 |

The histogram above covers the actual offered prefix through drain. Primary rates use [10,50) / 40 seconds within the 60-second calibration run. A full offered-prefix count divided by60 is not the completion-window rate. Protocol-success SSE completions are not SLO compliance.

For B4, the configured limit is 4, but the maximum observed physical call contains 3 images. Actual batch mix is not equal to the configured limit. The primary fully contained physical calls have histogram {"1": 105, "3": 106}: 211 calls, 423 encoded images, of which 318 (75.177305%) belong to multi-request calls. These host-forward cohorts are separate from API/SSE completion cohorts.

| Arm | Normalized X ms/image | CUDA elapsed ms/image (diagnostic) | Maximum audited lane | Conditional lane ceiling rps (unqualified) | GPU inverse rps (diagnostic) | Serial API ms/image | Serial inverse rps (diagnostic) |
| --- | ---: | ---: | --- | ---: | ---: | ---: | ---: |
| B1 | 95.3064 | 75.1897 | encoder_worker | 10.4925 | 13.2997 | 161.0076 | 6.2109 |
| B4 | 94.0787 | 74.5713 | encoder_worker | 10.6294 | 13.4100 | 158.6313 | 6.3039 |

X is whole-batch worker slot occupancy normalized by actual encoded images; shared spans are not duplicated per member. CUDA elapsed is not absolute GPU busy time. Serial API means use the24 actually offered requests in each serial run;24/120 (the configured upper clock) is not presented as a serial throughput measurement.

The same calibration captures supply these demand values and finite response references, so their apparent agreement is in-sample diagnostic evidence. Each B is calibrated separately: this is not B1→B4 zero-calibration extrapolation, not heldout prediction validation, and not proof that encoder_worker is the global bottleneck outside the audited lanes.

| Arm | Sampled E waiting mean | PD1 waiting max | PD2 waiting max | PD3 waiting max | Original PD condition |
| --- | ---: | ---: | ---: | ---: | --- |
| B1 | 59.8974 | 1.0000 | 1.0000 | 1.0000 | INCONCLUSIVE |
| B4 | 55.5897 | 1.0000 | 1.0000 | 1.0000 | INCONCLUSIVE |

The frozen condition required all three PD waiting maxima to be zero and sampled E waiting mean to be positive. Nonzero PD queues make that condition fail; this alone does not establish that PD is the sustained bottleneck. The condition is not relaxed after seeing the data.

The two nonrandomized calibration primary windows differ by 5.223881% in finite encoder-API response and 4.477612% in raw SSE response. These are single calibration-window differences, not two heldout-pair results, a confidence interval, a causal speedup, sustained capacity gain or measured SLO improvement.

Scope: single scale with actual4096-token checks, one JPEG per group/fresh seed, fixed E1m4/3PD, instrumented E on/PD off. No production/off-mode gain or image-distribution generalization. Root separately owns raw physical-call CSV verification, resource accounting and publication.

**Scientific verdict: INCONCLUSIVE.**
