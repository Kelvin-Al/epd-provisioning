# Fixed-bin exploratory stability diagnostics

Dependencies: NumPy and Matplotlib. Only explicitly supplied files are read. Real inputs must first be independently audited; the plotter does not establish evidence acceptance. It does not modify inputs, fit a model, test superiority, or add a scientific threshold.

```bash
python -m unittest -v test_diagnostics
python make_fixture.py --output synthetic
python plot_stability.py \
  --manifest <FROZEN_STABILITY>/seed-8120401/manifest.json \
  --events <AUDITED_CLIENT>/events.jsonl \
  --config <AUDITED_CLIENT>/run-config.json \
  --summary <AUDITED_CLIENT>/summary.json \
  --runner <AUDITED_POOL>/runner-status.json \
  --metrics <AUDITED_POOL>/metrics.jsonl \
  --output <NEW_PUBLIC_SVG_DIR> --private-preview <PRIVATE_PREVIEW_DIR>
```

The four panels report fixed 60-second completion-time throughput, joint reference violations for requests grouped by planned arrival, and waiting-queue sampled means and peaks separately per worker. The full 1200-second interval and fixed 1080-second primary interval are both retained in the numerical sidecar. Warmup and final-trim intervals are shaded. Completions in drain do not enter an earlier fixed completion window; planned-arrival outcomes still retain every failure, unknown terminal/usage and unfinished/never-dispatched request. Actual-dispatch and planned-arrival reference counts are separately retained.

Queue means are arithmetic means of observed gauge scrapes, not time-weighted integrals. Sampled peaks are not population bounds. Missing queue bins and incompletely observed throughput bins stay null. Raw request IDs, worker ports, prompts, generated text, metric labels and private paths are not copied into public output. Worker ports are replaced with E1/E2/PD1/PD2 labels.

This is a disclosed post-planned single-seed diagnostic after earlier results were observed. It does not replace the original P1/P2 studies, support paired inference, or establish semantic answer quality or a long-horizon SLO/stability guarantee. No actual stability or additional P1 data have been used to develop the tests; all tests use synthetic inputs.
