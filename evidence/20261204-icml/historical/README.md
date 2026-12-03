# Historical EPD evidence audit

This is a **retrospective computational audit**, prepared on 2026-12-04. It
preserves the historical campaign verdict **INCONCLUSIVE**. It does not report
a new GPU experiment, independent hardware reproduction, answer-quality result,
long-horizon SLO guarantee, or prospectively accepted performance gain.

## Findings

The exact frozen model referenced by the published four-GPU MMMU, synthetic,
and cold plans is available. Its byte-level SHA-256 is
`91e22357828838743e77796a0eae05bb0e9cc0ed54fb46eaf06e04e2a63025ec`.
The exported model matches all three plan references and the model embedded in
the existing public reproducer archive. Its encoder calibration range is
1600-7744 merged visual tokens. The recorded PD model uses 29120 KV tokens,
512-token chunks, and a 0.01618081578313253-second step estimate from 1328 steps.

An earlier held-out study already compared mechanism-guided components against
a CPU-inclusive direct saturation fit. The component estimator did **not**
establish superiority over that baseline:

| Historical E-rate estimator | MAE (requests/s) | MAPE (%) |
| --- | ---: | ---: |
| Components | 2.760116 | 8.932241 |
| GPU-only | 10.854774 | 43.466905 |
| Serial components treated as demand | 4.778773 | 33.492012 |
| Direct serial total treated as demand | 5.444632 | 33.962394 |
| Direct saturation fit | 1.582416 | 5.270050 |

The 95% paired anchor-bootstrap interval for
`MAE(direct saturation) - MAE(components)` is
`[-4.317656267234245, 0.9800337310834408]` requests/s. It spans zero. The direct
fit has a lower point estimate, while these data do not establish a statistically
resolved ordering. The serial-wall MAPE is 6.012924% for components and 3.144663%
for direct total regression. All original observations, including unfavorable
ones, are retained in `data/component-validation.json`.

The study used 11 training token anchors
`[64,144,256,400,576,1600,3136,4096,5184,6400,7744]` and six distinct held-out
anchors `[100,1156,2500,3844,5476,7396]`. Each training anchor had one serial/
saturation pair. Each held-out anchor had two such pairs at different offered
rates. Saturation waves were 14 seconds, with an 8.4-second central window;
serial waves contained 24 requests. Summaries first average the two windows for
each held-out anchor, then weight the six anchors equally. The bootstrap
resamples anchors, not requests (10000 resamples; seed 327).

The direct saturation model is an unweighted quadratic fit to
`1000 / observed_encoder_requests_per_second`, inverted to predict a rate.
The component fitter fits GPU time quadratically and the CPU-exclusive worker
wrapper affinely, then adds them; X and G therefore share curvature. Affine
fits enforce nonnegative endpoints within the calibration range. A freely
quadratic direct X regression is a different regularization choice and should
be reported separately in any new ablation.

## Source identities and applicability

- Published plan source: [EPD provisioning snapshot](https://github.com/Kelvin-Al/epd-provisioning/tree/3ed184e3a83229806a9fa1adb2bc75f1744c6518).
- Existing public artifacts: [vLLM artifact snapshot](https://github.com/Kelvin-Al/vllm/tree/271a17af0967c5bd5270a6fb5e893675b74478d4).
- [Profiler/model reproducer archive](https://github.com/Kelvin-Al/vllm/blob/271a17af0967c5bd5270a6fb5e893675b74478d4/epd-sizing-67204-reproducer.tar.gz):
  36630 bytes; SHA-256 `6dfde91a45150412ad6c991e16a8230ef06bca9d8a6f2c51661b9bb53584bf4d`.
- [Serving results archive](https://github.com/Kelvin-Al/vllm/blob/271a17af0967c5bd5270a6fb5e893675b74478d4/epd-sizing-783695-results.tar.gz):
  11444620 bytes; SHA-256 `b7bdc63bd80a5b4e4dd2166444328e6689a138356c5ef15244f16b3c1c8d4cd3`.

The local archive bytes match both sizes and the Git blob SHA-1 values recorded
by the pinned public repository tree. The reproducer names vLLM source revision
`4ba787ec9959e566d3b587a796dff07673324da5`. This archive association must not be
treated as proof that every historical job used identical source bytes.

The historical reported model is Qwen2.5-VL-3B-Instruct on H800 hardware. The
component study ran 1E+1PD on two GPUs, with `encoder_max_seqs=1`, 4 GiB PD KV
storage, 2048-token PD chunks, and 64/8 input/output token settings. The later
four-GPU serving plans used 1 GiB PD KV storage and 512-token chunks. These are
different deployment regimes. The model's weight-byte revision remains
unverified in this audit. Source file identities are listed in `provenance.json`;
private raw captures remain at the caller's local source root.

The failed first cold attempt is separately preserved in
`public_plans/failed-cold-attempt.json`: inconsistent E/PD media keys caused an
incomplete comparison. Its execution status remains FAILED and its campaign
verdict remains INCONCLUSIVE. It is not pooled into the corrected cold rerun.

## Reproduce this audit

Python 3.10+ and NumPy are required. The copied reference fitter is Apache-2.0;
its original attribution and license are preserved in `reference/`.

```bash
python audit.py --output audit-recomputed.json
```

This checks exported input hashes, public-plan model references, training/test
separation, component refits, direct quadratic refits, held-out predictions,
aggregation, and the original bootstrap arithmetic. It does not execute vLLM.

To additionally verify the retained original files and the existing public
archive bytes against their identities, supply the local historical archive
root (the directory containing `epd-native-results` and the two tarballs):

```bash
python audit.py --source-root '<LOCAL_ARCHIVE_ROOT>' --output audit-recomputed.json
```

The private source-root value is never written to the report. No network,
SSH, credentials, GPU allocation, or changes to historical files are involved.
Floating-point replay tolerances in the script are computation checks, not
serving acceptance gates.

## Remaining evidence gaps

This pack closes an input-discoverability and computational-replay gap. New
matched experiments are still needed to assess estimator robustness across
resource contention, traffic shifts, longer windows, and deployment settings.
The short historical windows and six held-out anchors do not qualify long-term
SLO behavior. This pack does not upgrade imported observations or numerical
agreement to a campaign PASS.
