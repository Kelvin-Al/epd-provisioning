This program makes a descriptive scientific figure from the main mechanism campaign. It fits no model and adds no acceptance threshold. Natural-experiment windows and old readiness-incomplete qualifier reports are rejected.

Use Python with NumPy and Matplotlib. Choose a new output directory:

```sh
python -B analysis_programs/plot_mechanism.py \
  --comparison analysis/validation/comparison-v2.json \
  --arms-index analysis/validation/arms-index.json \
  --arm-root analysis/validation \
  --frozen-b results/freeze-B/predictions/freeze-B.json \
  --validation-root results/validation \
  --output figures/mechanism
```

Paths in the command are illustrative and must point to the matching captured artifacts. `--validation-root` contains deployment directories named `<seed>-<cell>` and is optional: when supplied, every deployment-relative raw source SHA in each bound qualifier report is rechecked. External consistency reports remain bound by their qualifier-report SHA and are explicitly marked not reread as deployment files. The index and frozen B must also appear in the comparison's input SHA inventory. Every eligible slot requires a matching SHA-bound indexed v2 qualifier report with complete readiness conservation and current-capture consistency binding.

Outputs are PNG, PDF, SVG, `figure-data.json`, `caption.txt`, and `provenance.json`. The data file keeps all twelve planned slots, including missing and unqualified entries, and includes exact frozen resource numbers and qualified per-seed values. Two-seed ranges are min-max, not confidence intervals. Bounds are not treated as point estimates or ranked by point error. Resource demands are not stacked; GPU is nested inside worker X. Shared instrumentation has no observer-off measurement.

The default frozen-B SHA is campaign-scoped. `--expected-frozen-b-sha256` exists for explicit source identity verification and synthetic fixture tests; changing it is not a refit. The program refuses an existing output directory. Its provenance records plot-source SHA, input and output hashes, and Python/NumPy/Matplotlib versions.

Synthetic checks:

```sh
python -B analysis_programs/test_plot_mechanism.py
```

The author's initial rendering smoke test used only the three completed deployments explicitly released for plotting. Nine missing slots remained visible; this partial figure is not the complete campaign result. The natural predictor and validator were already paused for independent source review before this partial-output access and were not changed afterward.
