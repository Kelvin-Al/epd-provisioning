# Isolated R4 decoder scoring facts

R4 is one postplanned logical replicate4 using native block1 IDs in its own `results-decoder-r4` namespace. It is never merged with or substituted for original R3 block1. The original forecasts/rates/reference SLO/output64 and scoring remain unchanged. All10 new service windows are qualified in the retained original audit reports; all79440 planned service requests have terminal success, including requests completing after the fixed300s admission window. Warmup requests are outside these counts.

The two nominal rates are22.48 and30.91rps. The primary metric counts successful exact-output requests meeting planned-offer TTFT<=2000ms and per-request client-observed TPOT<=50ms whose DONE occurs in the fixed[60,240) completion window, divided by180s. Utility averages the two load goodput rates equally.

| Timing-off configuration | Low primary good completions | High primary good completions | Utility (rps) |
| --- | ---: | ---: | ---: |
| e1m1 | 3991 | 5485 | 26.322222222 |
| e1m4 | 3993 | 5485 | 26.327777778 |
| e2m1 | 3991 | 5485 | 26.322222222 |
| e2m4 | 3994 | 5485 | 26.330555556 |

All four frozen methods achieve **26.322222222rps**: components, classical same-information and X-only choosee2m1; short empirical choosese1m1. The one-block finite oracle is e2m4 at26.330555556rps. Its difference is only0.008333333rps, exactly3 good completions across the two windows; relative regret is0.000316489 (0.0316489%). No frozen method is top1 in this extra block, but this tiny difference is not evidence of a stable ranking. Same-information classical behavior remains identical to components.

All37880 primary-arrival-cohort requests across the four timing-off layouts meet the references. Their primary successful counts equal strict-good counts. These original offered loads again leave the tested layouts near demand-limited; finite completion-boundary differences do not establish global saturation or a new component advantage. This does not revise the separate R3 S2 pressure result or establish new-image generalization.

The all-on e2m1 diagnostic utility is26.325000000rps. Relative to its R4 all-off counterpart, on-minus-off is0.002777778rps (one good completion across two windows), ratio1.000105530. One underloaded pair does not prove zero observation overhead; all-on differs from calibrationA's E-on/PD-off mode.

Independent scoring result: `analysis/r4-final-review/scoring-review.json` SHA987a42558a8fd78638668ce0a241acebce61fcb00531eead319a6bc622600139. Compared frozen evaluator result: `analysis/r4-final/decoder-supplement.json` SHAd078ec35c2eed4cdbbf16af275e9f417207ca79e1a2bcf594fdb65e6e52d41ef. Independent raw-SSE program imports no campaign scorer, evaluator, client or auditor; it uses only its own earlier journal arithmetic helper. Protocol separately reviews actual source/role/closure/order/native chain. Reviewer authorship of predictor/reducer/R4inputs is disclosed. This is same-observer independent arithmetic, not a second network observer. No p-value, CI, quality/production guarantee or scientific PASS is introduced; scientific verdict remains INCONCLUSIVE.
