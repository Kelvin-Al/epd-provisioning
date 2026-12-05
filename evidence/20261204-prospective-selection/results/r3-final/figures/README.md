# Closed R3 figures and data

These figures reproduce the two SHA-pinned final reports only. They do not refit a predictor, rerank configurations, read raw/live experiments, or change qualification. Scientific verdict remains INCONCLUSIVE.

- Figure 1: four frozen methods, equal-weight low/high selected utility, reported mean/min/max and original deployment-block points. Both y axes start at zero. Components and classic have identical recommendations/utility. Frontend n=3; decoder n=2, with original block 1 incomplete.
- Figure 2: independent S2 frontend stress protocol, e2m1/e2m4 only, two reversed deployment blocks at frozen offered rates 26.6933333333/36.7033333333. Strict SLO goodput and raw successful SSE completions are shown separately; high-load near-zero goodput is retained.
- Completion denominators: primary DONE clock [60,240), 180 seconds; full clock [0,300), 300 seconds. Goodput requires planned-offer TTFT <=2000 ms and TPOT <=50 ms. Ranges are descriptive, not confidence intervals. There is no p-value, speedup ratio, interpolated curve or four-configuration S2 oracle.
- CSV missing/null fields are empty, never replaced by zero. True observed zero goodput remains numeric 0. Primary-report latency p50/p95 are absent and explicitly marked not_in_primary_selection_report; no quantiles were reconstructed. Diagnostic/S2 report quantiles are copied with their conditional successful-DONE cohort scope and millisecond units.
- primary_summary.csv preserves source mean/min/max/n, regret, baseline ratios, top1 and coverage. primary_method_blocks.csv and primary_method_loads.csv retain incomplete original block values. primary_window_counts.csv retains all 48 windows at primary/full intervals, including four unqualified high windows and raw reported counts. Diagnostic/S2 CSVs preserve outcomes over full arrival run plus drain separately from completion-window counts.
- Static e1m1 is not plotted as an extra method. Original per-block baseline values/ratios remain in the CSVs; no ratio-of-means baseline was invented.
- generator.py uses only Matplotlib/Python, preserves 300 dpi PNG plus editable-text SVG, and refuses existing generated outputs. Reproduce to a new directory with python -B generator.py --input-root ../r3-final --output NEW_DIRECTORY.

This plotting author also authored parts of the execution harness; this rendering/serialization check is not an independent scientific validation or a gain claim. All source facts are traceable to JSON pointers and input SHA256 in CSVs and artifact-manifest.json. No active R4 data was accessed.
