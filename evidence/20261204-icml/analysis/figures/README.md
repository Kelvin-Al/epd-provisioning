# Scientific figure scripts

Dependencies are NumPy and Matplotlib, with a noninteractive Agg backend. The scripts read only explicitly supplied JSON files. They do not fit models, read raw requests, access remote services, calculate significance tests, or add scientific acceptance thresholds. Actual results should be plotted only after the owner supplies formally audited JSON. The included example inputs and every generated example figure are prominently marked synthetic.

```bash
python -m unittest -v test_figures
python make_fixture.py --output synthetic
```

The fixture deliberately contains ineligible observations, a missing repeat, a measured zero, an incomplete pair, a missing arm, and duplicate attempts. It also sets an unrelated drain-based metric to 999 to ensure it cannot be mistaken for fixed-window throughput. Those values are synthetic software checks, not scientific evidence.

For accepted P0 inputs:

```bash
python plot_evidence.py p0 \
  --predictors <AUDITED>/predictors.json \
  --results <AUDITED>/p0-results.json \
  --output <NEW_PUBLIC_SVG_DIR> \
  --private-preview-dir <PRIVATE_PREVIEW_DIR>
```

The declared default anchors are in-range [1936,3600,6084] and extrapolation [9216,10816,12544], with two expected repeats. CLI arguments can explicitly supply another declared partition. Every frozen prediction must belong to exactly one group. All seven methods are included; duplicated or unexpected anchor/repeat records raise an error. Missing/ineligible repeats remain in the observation panel and data sidecar. A measured zero is preserved. MAPE uses equal anchor weights after averaging the expected qualified repeats; the qualified/planned n is visible. Predictor byte identity, protocol identity, row predictions, and supplied score-summary MAPE/counts are reconciled before rendering.

For the independent paired summarizer's output:

```bash
python plot_evidence.py pairs \
  --summary <AUDITED>/pair-summary.json \
  --output <NEW_PUBLIC_SVG_DIR> \
  --private-preview-dir <PRIVATE_PREVIEW_DIR>
```

Only `completion_time_window_throughput_rps` supplies throughput. No fallback to arrival-cohort completions including drain exists. Joint violations use `primary_joint_violation_fraction_actual_dispatch` and the all-planned-primary denominator; when available the count binding is checked. Every planned seed and recorded attempt is displayed. Missing quantities remain null, duplicate attempts remain separate, and incomplete pairs are explicitly distinguished. No all-wave successful latency percentile is presented as a primary-cohort percentile.

Public output directories contain SVG, captions, numerical sidecars, and source/software hash provenance. PNG is written only to the separate private preview directory, never beneath the public output directory. Do not publish `synthetic/private_preview/`; publish only intended SVG/caption/data artifacts and source code. Public artifacts contain role-based input hashes rather than local filesystem paths. New output directories are required, avoiding accidental replacement of a prior rendering.

Captions identify discrete observed support, the two-repeat range as a range rather than a confidence interval, and deployment/seed as the paired unit. Deterministic alternating order is not randomized assignment. Finite-window SLO observations are not long-horizon guarantees or semantic-quality evidence.

P0's new two-GPU synthetic iid-JPEG fit uses 4-GiB PD KV memory, chunking 2048 and context 16384. It does not directly drive P1, which uses four GPUs, MMMU, 1-GiB PD KV memory, chunking 512 and context 8192 to test splits recommended by the previously published frozen model. The two studies do not establish calibration transfer across those configurations. This boundary is embedded in figure captions and metadata.
