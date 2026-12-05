# Descriptive batching postprocessing

```text
python -B analysis/summarize.py --results RESULTS_ROOT --output FRESH_REPORT_DIR
```

The input root contains `forecast.json`, the four calibration
`calibration/B{1,4}/{serial,backlog}-profile.json` files, and the fixed heldout
`validation/{pair1-B1,pair1-B4,pair2-B4,pair2-B1}/service-profile.json` files.
The output must be fresh and disjoint from the original results. The source
results are never edited. Source report paths/hashes are recorded relative
to that input root, without private absolute paths.

Outputs are four-row `comparison.csv`, two-row `pairs.csv`, `summary.json`,
`SUMMARY.md` and their `artifact-manifest.json`. All missing or unqualified
cases remain. Missing profiles with no deployment attempt are NOT_RUN;
partial attempts without a usable report are INCONCLUSIVE. Reported numbers
are kept separately from qualified/comparison-eligible values. CSV nulls are
empty; genuine measured zero rates remain numeric zero.

The primary physical-call histogram is copied from the frozen analyzer;
the image histogram is explicitly derived as size times call count. These
fully contained forward brackets are a different cohort/clock from API
return or SSE-DONE completions in [30,210) / 180 s. CUDA elapsed and isolated
API-wall inverse rates are diagnostics; the audited-lane ceiling is conditional,
not an exact SLO capacity point forecast or a newly refitted model.

Frozen forecast/calibration SHA bindings are checked. Prospective comparisons
are marked unknown when these are stale or missing. Pair deltas/ratios require
both usable profiles and matching used image/client/hook/runtime identities.
Every pair stays listed. Signed differences, including adverse B4 effects,
are retained in descriptive mean/min/max; zero-denominator ratios are null.
No significance test, CI, win gate or favorable-pair selection is introduced.

B1 and B4 each have their own calibration at the same4096-token scale. This is
not zero-calibration B1-to-B4 extrapolation. Each group uses one JPEG/fresh seed,
with instrumented E on/PD off and fixed E1m4/3PD. This postprocessor trusts the
frozen analyzer reports and does not re-audit native/client/cache evidence.
Scientific service/quality/production-off-mode claims remain INCONCLUSIVE.

Tests: `python -B -X utf8 analysis/test_summarize.py -v` use only synthetic
reports. No real experiment is read or fabricated during implementation.
