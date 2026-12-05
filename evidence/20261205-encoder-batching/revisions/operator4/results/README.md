# Encoder batching ablation: observed batching, incomplete capacity validation

**Scientific verdict: INCONCLUSIVE.** The two calibration deployments completed. Real multi-request encoder forwards and their timing/accounting are verified. Both backlog calibrations failed the frozen PD-nonbinding condition, so the controller stopped before publishing a qualified forecast or starting any of the four heldout deployments. These data do not establish a service-capacity, prediction-accuracy or SLO improvement.

Governing acceptance record: [Issue #6](https://github.com/Kelvin-Al/epd-provisioning/issues/6). Measured source: [`7656cd854b04ec261570e2a499674a629c331355`](https://github.com/Kelvin-Al/epd-provisioning/commit/7656cd854b04ec261570e2a499674a629c331355); source/input inventory: [unchanged freeze](../freeze.json), SHA256 `cced2bf9c52dfdd1791c287a5a368b2da4213c2c05d4b267fb3248b3e35ec121`.

## Completed scope

Four H800 GPUs, Qwen2.5-VL-3B-Instruct, 1 encoder and 3 PD workers; media capacity 4, actual visual length 4096, output length 8. The only arm difference was `encoder_max_seqs=1` versus `4`. Both used E timing on and PD timing off. Each arm completed 24 strict-serial requests and a 60-second C64 backlog calibration, with a [10,50) second primary window. All 48 serial and 1341 backlog requests actually offered in this revision completed successfully. Reserved but unoffered workload slots are not counted as requests or failures.

| Calibration observation | B1: limit 1 | B4: limit 4 |
| --- | ---: | ---: |
| Backlog offered and successful requests, including drain | 654 | 687 |
| Backlog physical encoder forwards | 654 | 345 |
| Backlog actual call-size histogram | 654 singletons | 174 singletons; 171 triples |
| Primary physical call-size histogram | 402 singletons | 105 singletons; 106 triples |
| Primary images in multi-request forwards | 0/402 | 318/423 (75.1773%) |
| Backlog normalized worker-slot X, ms/image | 95.3064 | 94.0787 |
| Backlog CUDA elapsed, ms/image | 75.1897 | 74.5713 |
| Primary encoder API returns, requests/s | 10.0500 | 10.5750 |
| Primary SSE DONE, requests/s | 10.0500 | 10.5000 |
| Maximum sampled waiting on each PD worker | 1; 1; 1 | 1; 1; 1 |
| Backlog interpretation qualification | INCONCLUSIVE | INCONCLUSIVE |

The configured B4 limit did not produce observed size-4 forwards: the maximum observed size was 3. Each triple has three distinct request members. The forward-containment and API/SSE completion cohorts are different definitions. Full offered-prefix counts must not be divided by the 60-second clock to obtain primary throughput. The X/CUDA demand values use the full backlog offered prefix through drain, not just the primary window. Worker occupancy counts each batch once and divides by actual encoded images; CUDA elapsed counts each physical forward once. CUDA elapsed is nested within X and must not be added to it as a separate lane.

## What the experiment establishes and leaves open

Real batching occurred, and batch membership, image/token counts, cache-miss lineage and physical/native timing records close. Independent replay of all four profiles gives identical decoded JSON fields; an independent raw-event counter reproduces the call histogram and normalized X/GPU arithmetic. Within the audited lanes, encoder-worker occupancy remains the largest normalized demand in both calibrations. This is useful instrumentation evidence for analyzing a batched black box.

The frozen interpretation condition required positive encoder waiting and **zero maximum PD waiting** on all three PD workers in the sampled primary window. The maximum was 1 on each PD worker in each arm. This does not prove PD is the sustained bottleneck, but it invalidates the predeclared encoder-limited interpretation. The gate was not changed after observing the data. The controller's nonzero exit records this planned qualification stop.

All four prospective heldout deployments are **NOT_RUN**; both heldout-pair comparisons remain unknown. The diagnostic forecast is unqualified, and each arm uses its own calibration. Agreement within the same calibration is not heldout prediction validation. Single calibration-window rate differences are not causal speedups or SLO improvements. The workload has one synthetic JPEG per group at one visual scale; production profiling-off behavior and input-distribution generalization remain untested.

## Evidence and reproducibility

- [Calibration report](report/CALIBRATION.md) and [comparison CSV](report/calibration-comparison.csv), generated from the original profile JSON.
- [Heldout report](report/SUMMARY.md), [fixed four-case table](report/comparison.csv), and [two unresolved pairs](report/pairs.csv).
- Original analyzer reports: [B1 serial](calibration/B1/serial-profile.json), [B1 backlog](calibration/B1/backlog-profile.json), [B4 serial](calibration/B4/serial-profile.json), [B4 backlog](calibration/B4/backlog-profile.json).
- [Unqualified diagnostic forecast](forecast.json) and [controller stop record](controller-final.json).
- Public selected-field event tables: [physical forwards](tables/physical_calls.csv), [whole worker batches](tables/worker_batches.csv), [CPU active slots](tables/CPU_active_slots.csv), [offered requests](tables/offered_requests.csv), and [source hashes/export limits](tables/manifest.json). These are labelled projections, not a claim that private path-bearing configs/logs are published.
- [Independent raw-event replay](verification/raw-profile-replay-review.json) and [final table/report review](verification/final-report-review.json). These check evidence integrity, not service-performance acceptance.
- Reproduction code: [frozen analyzer](../validator/batch_analysis.py), [frozen heldout summarizer](../analysis/summarize.py), [calibration-report generator](../analysis/summarize_calibration.py), [selected-field exporter](../analysis/export_physical_calls.py). The last two are post-execution reporting tools; neither changes frozen gates or measurements.

## Resource reconciliation

The [complete ledger](resource-ledger.json) includes every reservation in this authorization: cancelled pending job 854219 (0 GPUh), startup failure 854243 (0.001111 GPUh), partial calibration 854266 (0.497778 GPUh), and this revision 854391 (0.644444 GPUh). **Total: 1.143333 reserved GPU-hours**, against the unchanged 8 GPU-hour cap; maximum simultaneous allocation was 4 H800. All reservations are terminal and released. Final allocation ended **2026-12-05 18:00:18 Hong Kong**, before the authorized 20:00 deadline. Earlier failed/partial evidence remains preserved in the earlier revision directories.

No 8-GPU Algorithm 2 experiment was run. Manuscript, LaTeX, PDF, old PRs and old evidence branches were not changed.
