# CPU-only replay of downtime-amortized switching (Eq.4)

Scope and authorization: [issue #5](https://github.com/Kelvin-Al/epd-provisioning/issues/5).
This branch adds an offline CPU experiment only. No GPU allocation, manuscript/LaTeX/PDF change, old PR change or replacement of previous results is included.

The question is whether an assumed restart cost can justify retaining a configuration when forecast stage ratios fluctuate near a split boundary.
The result is a window-local fluid surrogate calculation, not measured requests, online switching, queueing behavior or SLO improvement.
4-GPU response anchors are archived finite observations. 8-GPU anchors are separately labelled manuscript-reported sensitivity values with missing raw lineage.

The [frozen protocol](plan/README.md), [configuration](plan/config.json), [response inputs](plan/inputs/response_tables.json),
[scalar provenance](plan/inputs/source_scalar_extracts.json), generated traces and exact source hashes are retained.
All32 seeds, both initial configurations, stable/persistent/boundary/misleading/low-load cases, noise amplitudes and the W/T cost grid are included.
No performance threshold or paper-score guarantee is attached. Real-service claims remain **INCONCLUSIVE**.

Results and independent consistency checks will be added after the pre-execution freeze commit.

## Reproduction (Python 3.10+, standard library only)

Run from this directory, choosing a fresh output directory:

```sh
python -m unittest discover -s validator -p 'test_replay.py' -v
python patch/replay.py --config plan/config.json --output replay-local/replay
python patch/summarize.py --results replay-local/replay --output replay-local
```

The runner refuses to overwrite existing output. No remote service, network client or accelerator library is used.
Decisions see only explicit forecast fields. Scoring uses independent response-table values rather than the decision's capacity formula.
The fixed references share the same initial split and pay the same assumed cost for their first change.
These controls distinguish a switching illustration from independent validation of component identifiability or a deployed controller.
