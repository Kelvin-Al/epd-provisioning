# Batch-aware independent accounting

This analyzer imports neither the runtime observer nor the client. It consumes
closed deployment evidence and independently reconstructs exact canonical wire
hashes, offered-prefix accounting, image/physical-forward/native-CUDA membership,
resource occupancy and the root-frozen sampled PD condition.

```text
python -B validator/batch_analysis.py analyze --deployment DEP --run-dir DEP/serial --manifest CLIENT_MANIFEST --inputs PREPARED --output NEW_SERIAL_PROFILE.json
python -B validator/batch_analysis.py analyze --deployment DEP --run-dir DEP/backlog --manifest CLIENT_MANIFEST --inputs PREPARED --output NEW_BACKLOG_PROFILE.json
python -B validator/batch_analysis.py analyze --deployment DEP --run-dir DEP/service --manifest CLIENT_MANIFEST --inputs PREPARED --output NEW_HELDOUT_PROFILE.json
python -B validator/batch_analysis.py freeze --b1-profile B1_BACKLOG --b4-profile B4_BACKLOG --b1-serial B1_SERIAL --b4-serial B4_SERIAL --output NEW_FORECAST.json
```

`--manifest` is the exact client run manifest. `--inputs` is its declared root.
Analyze only after Pool exit, role cleanup and final native/light/metric flush.
All trace files below the deployment's `traces/` and `epd-profile/` namespaces
are consumed. `run.json`, `events.jsonl`, `source-qualification.json`, role
configs, `deployment-config.json`, `status.json` and `metrics.jsonl` are bound
by hashes. Source paths in outputs are deployment-/prepared-relative; no
absolute filesystem paths or entire private runtime configs are copied.

The normal report has `qualification: PASS|INCONCLUSIVE`, actual batch and
image histograms, actual offered-prefix outcomes, full/primary encoder-API
return and SSE-success DONE rates, per-resource service occupancy, unique
CUDA-forward elapsed diagnostics, strict-serial API wall time and sampled
PD-condition coverage. Scientific verdict is always INCONCLUSIVE: structural
qualification does not establish gain, production capacity or quality.

Each scientific image key must occur exactly once over actual successful
physical calls, although a worker batch can have multiple calls. B4 requires
an actual forward with at least two different single-image HTTP requests,
fully within each required primary interval; scheduled counts or flags do not
suffice. Model startup events without scientific membership are excluded.
CUDA entries are joined by unique forward ID, not position. Actual visual
tokens must be 4096. Cache-miss/no-hit and cache-save lineage are preserved.

M and processor occupancy are unioned per physical `(resource_id, tid)` slot,
then summed across threads, divided by pool capacity and actual encoded-image
count. X is whole worker-batch occupancy counted once, not once per member.
G is unique CUDA-event elapsed sum per image, not device busy union, and is
never added to X. Missing native spans, inconsistent membership, a flag without
real batching, failed/unknown actual offered requests or unmet PD condition
remain INCONCLUSIVE. Reserved unoffered closedloop tail remains separate.

Freeze compares used calibration image hashes, actual source identities and
analyzer SHA across B1/B4 serial/backlog. Demand-derived forecasts are frozen
before heldout: `resource_lane_conditional_ceiling_rps=1000/max(demand_ms)`,
`GPU_elapsed_inverse_diagnostic_rps=1000/G_ms`, and
`serial_API_inverse_diagnostic_rps=1000/serial_API_ms`. Observed calibration
completion rate is a separately labeled reference, not a fitting target.
The audited lanes omit some proxy/control/shared-host work, so their ceiling
can be loose and is not an SLO capacity point prediction.

The experiment is one scale, one image per request, common E-on/PD-off observer,
fixed E1m4/3PD, and deterministic ABBA with two paired seeds. No token-size
extrapolation, general image distribution, randomization, confidence interval,
off-mode production gain or universal B4 efficiency is claimed. The protocol
review and root Issue6 own timing/budget/source qualification. Analyzer author
has prior harness/validator involvement and requires independent review.

Synthetic tests: `python -B -X utf8 validator/test_batch_analysis.py -v`.
