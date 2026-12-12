# E1–E3 supplementary validation

Governing record: [Issue 7](https://github.com/Kelvin-Al/epd-provisioning/issues/7). Authorization: at most 4 H800 GPUs simultaneously, 20 cumulative reserved GPU-hours including startup, failures, idle time and cleanup, with a hard stop at 06:00 Hong Kong on 13 December 2026.

E1 completed all eight workload windows in four fresh on/off/off/on deployments. The observed native-profiler SSE throughput losses were:

| Workload | Pair 1 | Pair 2 | Mean paired loss |
|---|---:|---:|---:|
| N4 | 1.6839% | 0.1971% | 0.9405% |
| Cold MMMU | 1.8151% | 0.0000% | 0.9076% |

These are descriptive observations from two fixed pairs per workload. Common light, proxy and client observations remain enabled in both arms. The scientific verdict remains INCONCLUSIVE; the measurements do not establish a universal overhead bound or statistical significance.

[Findings and scope](results/e1-calendar3/final/analysis/E1_FINDINGS.md), [all paired metrics](results/e1-calendar3/final/analysis/pairs/SUMMARY.md), and [independent raw-journal replay](results/e1-calendar3/final/analysis/independent-data-review.json) retain every pair. All 38,419 actual service requests were dispatched and strictly successful, with no unknown usage or fixed-output deviation. [Public projection lineage](results/e1-calendar3/final/projection-manifest.json) distinguishes exact bytes, anonymized identities and the private raw archive.

[Authoritative resource accounting](status/e1-resource-reconciliation.json): 2,657 seconds on 4 GPUs, or 2.952222 reserved GPU-hours. GPUs are currently released.

[E2 source, inputs and validators](stages/e2) are frozen and remotely byte-verified before dispatch; E2 has not run. E3 remains separately prepared and requires a closed prior allocation ledger and its own source freeze. The [reserve amendment](stages/e2/plan/input-reserve-amendment.json) changes calibration request reserves only; the [heldout evaluator](stages/e2/analysis/HELDOUT-ACCOUNTING.md) preserves missing cells and load-aware prediction semantics.

All earlier snapshots and negative/incomplete outcomes remain visible. Earlier PRs, branches, evidence, manuscript, LaTeX and PDF files are unchanged.
