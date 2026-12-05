# Closed R3: prospective selection and the separate S2 pressure comparison

Governing scope: [Issue 4](https://github.com/Kelvin-Al/epd-provisioning/issues/4). Scientific campaign verdict: **INCONCLUSIVE**. Original main measurements show near parity between the frozen methods. The separately preregistered S2 comparison shows a conditional benefit from the component/classic recommendation at its lower pressure load, and SLO failure at its higher load. These results do not establish superiority over a same-information classical rule or a strong empirical saturation search.

## Protocol and preserved qualification gap

Recommendations were frozen before heldout execution: components and the same-information classical method select frontend `e2m4` and decoder `e2m1`; X-only selects `e2m1` for both; the budgeted fixed-rate short empirical probes select frontend `e2m1` and decoder `e1m1`. The exact [all-methods forecast](results/all-methods-freeze.json) has SHA256 `b41438775c4a7073dca8a76e69530764af78fe2e13d9667a9c178b4ad8df8991` and was already published in commit `51054e809fd19a7d06c03f91a0a4049ff99f1563` before heldout execution.

All 24 main deployments, 6 timing diagnostics and 4 S2 deployments completed. Original-auditor replay reproduces all **68/68** captured audit JSON objects exactly. Qualification is **44/48 main**, **11/12 diagnostic**, and **8/8 S2** windows. The original decoder block-1 high-load windows omit the last scheduled arrival, 0.227023 ms before the 300 s cutoff. They remain INCONCLUSIVE; no window, seed, eligibility rule or prediction was replaced. The actual client wake instant is not recorded. Exact replay is arithmetic on the same observer, not a second network observer.

The authoritative [complete-slot replay](reviews/final-complete-replay-summary.json) retains the five unqualified windows. The inner present-file replay summary's PASS refers only to JSON equality; it is not campaign qualification. Frontend therefore has three complete four-configuration oracle blocks and decoder has two.

## Original main comparison

Utility is the equal-weight mean of strict-SLO goodput at the two frozen loads, using each fixed 180 s completion window. Each qualifying request must have planned-offer TTFT at most 2000 ms, a client-observed TPOT estimate at most 50 ms, and the exact declared output length. These offered loads do not identify global maximum capacity.

| Workload | Frozen method | Recommendation | Complete oracle blocks | Mean utility (rps) | Top-1 |
| --- | --- | --- | ---: | ---: | ---: |
| Frontend | Components | e2m4 | 3 | 11.038889 | 3/3 |
| Frontend | Classical, same information | e2m4 | 3 | 11.038889 | 3/3 |
| Frontend | X-only | e2m1 | 3 | 11.034259 | 1/3 |
| Frontend | Short empirical probes | e2m1 | 3 | 11.034259 | 1/3 |
| Decoder | Components | e2m1 | 2 | 26.443056 | 1/2 |
| Decoder | Classical, same information | e2m1 | 2 | 26.443056 | 1/2 |
| Decoder | X-only | e2m1 | 2 | 26.443056 | 1/2 |
| Decoder | Short empirical probes | e1m1 | 2 | 26.450000 | 1/2 |

Frontend's component-minus-X difference is only **0.004630 rps (0.04196%)**, five good completions across six comparison windows. Both two-encoder layouts meet the references for all 23,804 primary-arrival-cohort requests; the fixed completion boundaries account for the small ranking difference. The 3/3 versus 1/3 top-1 count is not evidence of a material throughput advantage. Decoder's component recommendation is **0.006944 rps below** the short empirical recommendation, five good completions across four comparison windows. No significant or stable ranking is claimed.

![Original main comparison, means and deployment ranges](figures/figure1_primary_selection.png)

Sources: [full primary scores](reviews/primary-selection.json), [index](reviews/primary-index.json), [independent raw-SSE arithmetic](reviews/primary-scoring-review.json), [CSV with source hashes and JSON pointers](figures/primary_summary.csv).

## S2: a separate, calibration-informed pressure comparison

S2 was specified before heldout validation, with two configurations, two counterordered deployment blocks, and the same original 32 frontend heldout images. It is not a new-image generalization test or a four-configuration oracle. Counts below use the same fixed 180 s completion window; each cell shows **strict-SLO good / successful SSE completions**.

| Offered load (rps) | Configuration | Block 1 count | Block 2 count | Mean strict-SLO goodput (rps) | Mean successful completion rate (rps) |
| ---: | --- | ---: | ---: | ---: | ---: |
| 26.693333 | e2m1 | 0 / 4276 | 0 / 4382 | 0 | 24.050000 |
| 26.693333 | e2m4 | 4826 / 4826 | 4810 / 4810 | 26.766667 | 26.766667 |
| 36.703333 | e2m1 | 0 / 4267 | 0 / 4308 | 0 | 23.819444 |
| 36.703333 | e2m4 | 13 / 5697 | 0 / 5942 | 0.036111 | 32.330556 |

At 26.69 offered rps, `e2m4` achieves **26.81 and 26.72** strict-SLO rps; `e2m1` has successful responses but zero strict-SLO goodput in both fixed primary completion windows. Conditional successful-completion TTFT medians are about 426/407 ms for `e2m4`, versus 9459/7974 ms for `e2m1`. The higher 36.70 offered rps overloads both layouts. No 36.70-rps SLO capacity, zero server throughput, infinite speedup, or global maximum-capacity claim is justified. Failures and overflow outcomes remain in the detailed records.

This is evidence that the supplied resource decomposition can select a useful parallel configuration under this pressure regime. The same-information classical rule makes exactly the same recommendation. The empirical baseline is the frozen short, fixed-rate probe procedure; it is not an optimized saturation-search baseline. Graph and action mappings are supplied and source-qualified: automatic discovery of an unknown parallel graph is not demonstrated.

![Separate S2 strict-SLO goodput and successful response rates](figures/figure2_S2_goodput_and_success.png)

Sources: [S2 and diagnostics](reviews/diagnostics-and-S2.json), [independent raw-SSE arithmetic](reviews/diagnostics-S2-scoring-review.json), [all per-window counts and conditional latencies](figures/S2_window_details.csv). Figure points are deployment observations; ranges are not confidence intervals.

## Observer diagnostic, resource ledger and provenance

All-on timing instruments both encoder and prefill/decode roles. Its qualified on-minus-off mean utility differences are -0.002778 rps for frontend (three pairs) and +0.008333 rps for decoder (two pairs). These underloaded observations do not prove zero overhead. Calibration A uses encoder timing with PD timing off, so this all-on diagnostic does not directly measure that exact calibration mode.

The first three allocations are closed and released: 231 s, 2004 s and 25,587 s, each at four GPUs, totaling **30.9133333333 reserved GPU-hours**. Failed warmup, review wait, idle, cleanup and teardown allocation time are charged. This is the R3-closure subtotal, **not** the final four-allocation grant total: the separately registered R4 decoder supplement is still running when this report is prepared, has a 7-GPU-hour maximum request, and will receive its own ledger and results. Original decoder block 1 remains unchanged and will not be replaced or pooled with R4.

See the [three-allocation actual ledger](global-resource-ledger.json), [execution/resource cross-check](reviews/execution-resource-review.json), [source/role addendum](reviews/execution-resource-review-addendum.json), and [frozen recommendation cross-check](reviews/frozen-recommendations-crosscheck.json). Independent arithmetic was performed by another agent using the same source observations; reviewer authorship involvement and its limits are disclosed in each report. No p-value, answer-quality evaluation, cross-model result or production-service guarantee is claimed.

The complete private archive is 938,956,083 bytes, SHA256 `75bb583617bda397ab42f74431b7e7fb782378138c2e6974fa527b1d51e3e697`. The [public manifest](public-artifact-manifest.json) identifies exact safe source bytes, lossless gzip representations, withheld selected files and review hashes. Images, prompts, model tensors, private configs and server/command logs are excluded. This selective projection is not a standalone reproduction bundle. [Reconstruction](reviews/final-reconstruction.json), [capture receipt](reviews/r3-final-identity.json), and [figure/CSV manifest](figures/artifact-manifest.json) preserve the byte chain.
