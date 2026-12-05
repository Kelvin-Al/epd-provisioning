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

Completed results: [summary](results/SUMMARY.md), [all signed aggregate rows](results/aggregate.csv),
[416 per-seed records](results/replay/summaries/), [49,920 primary policy-window rows](results/replay/windows.csv),
and [independent verification](results/verification.json).
The [pre-execution freeze commit](https://github.com/Kelvin-Al/epd-provisioning/commit/fc790025f0cc24b93adac66e5907aee50ce4ac2b)
was pushed and registered in issue #5 before the one real-anchor replay run.

## Findings and limits

For the constructed 4-GPU boundary-jitter trace, across24 hypothetical two-hour windows and assumed450s complete downtime per change,
switches fall24→0, modeled ex-post nonbeneficial switches12→0, and assumed downtime falls180→0min.
Modeled completion opportunity increases from4,042,308.48 to4,559,155.98 (+12.786%, +516,847.49 opportunity units).
This case equals keeping the favorable fixed initial split; it does not outperform that fixed reference.
It combines downtime avoidance and spending more time in the response-favored configuration, rather than isolating the restart cost alone.
All32 seeds yield the same primary actions here; these are synthetic perturbations, not32 new hardware trials.

The 4-GPU persistent-state case makes3 changes under either adaptive rule: Eq.4 adds no improvement over no hysteresis.
Both adaptive policies exceed the best supported fixed reference by7.465% in the model, under assumed state-informed forecasts.
Stable and low-arrival primary cases show no gain; systematically misleading forecasts are not repaired by hysteresis.
At the larger0.25 boundary-noise amplitude both adaptive rules switch equally and gain disappears.

Unfavorable cases are retained. In the mirrored 8-GPU boundary case Eq.4 loses1.190% to no hysteresis.
With wrong initial split and stable forecasts, 4-GPU W=3600s/T=450s loses10.384%, and 8-GPU W=1800s/T=450s loses12.813%.
These expose the myopic rule's failure to amortize over future windows: a configuration can be worth changing over the full horizon
yet fail the single-window threshold indefinitely. The 8-GPU numbers remain reported-only sensitivity, not independently verified measurements.
Zero-cost adaptive trajectories agree exactly. W<=T and zero denominators are explicitly handled; undefined ratios remain blank/null.
The full cost/noise/initial-state grid is published without selecting positive seeds or suppressing unfavorable rows.

The experiment illustrates a conditional switching tradeoff. It does not establish learned forecasting, unknown-black-box identifiability,
real cold-start savings, queue behavior, SLO gains, global-horizon optimality or a guaranteed improvement in review score.
Finite response rates observed over12–19s are assumed transferable and constant over much longer synthetic windows.
**Consistency checks PASS; new real-service performance remains INCONCLUSIVE.**

## Reproduction (Python 3.10+, standard library only)

Run from this directory, choosing a fresh output directory:

```sh
python -m unittest discover -s validator -p 'test_replay.py' -v
python -m unittest discover -s validator -p 'test_check_replay.py' -v
python validator/verify_freeze.py
python patch/replay.py --config plan/config.json --output replay-local/replay
python validator/check_replay.py --config plan/config.json --config-sha256 0510dfcd4d9ea229ce90131b1be10be1c21c962db3b316589b5fd975603666f5 --runner-source patch/replay.py --runner-sha256 e8d6dc1f63eb379808b2d4d9d3714f022c668af548fced031694f88cfcc0fb04 --results replay-local/replay --output replay-local/verification.json
python patch/summarize.py --results replay-local/replay --output replay-local
```

The runner refuses to overwrite existing output. No remote service, network client or accelerator library is used.
Decisions see only explicit forecast fields. Scoring uses independent response-table values rather than the decision's capacity formula.
The fixed references share the same initial split and pay the same assumed cost for their first change.
These controls distinguish a switching illustration from independent validation of component identifiability or a deployed controller.
Input-review hashes of the original top-level README refer to its version in the freeze commit; this page was subsequently expanded with results.
The16 frozen plan/code/validator files remain byte-identical.
