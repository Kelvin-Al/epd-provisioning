# Validation scope

`check_replay.py` independently reconstructs capacities, actions, costs, fixed references, trace RNG/state order,
all per-seed/scenario/mirror summaries and every primary CSV row. It never imports runner or generator math.
The checker source is unchanged from its independent review; root inspected its decision/scoring, trace, coverage,
hash and output-inventory logic and reran its known-answer/tamper tests before the real-anchor replay.

`test_replay.py` contains24 synthetic runner tests. Publication changes only its import loader to locate `../patch/replay.py`.
The independent source-review note retains the original author test hash; `plan/freeze.json` binds the published loader-adjusted file.
`test_check_replay.py` contains10 independent checker tests, including rehashed false math/missing mirror and missing seed/extra output rejection.
Both test suites use fictional response rates. These tests do not estimate real performance.

The independent pre-execution source review remains immutable and correctly says actual replay consistency was then `INCONCLUSIVE`.
The later `results/verification.json` reports the completed replay check separately.
`plan/source_verification.json` records root's exact pinned-source byte/scalar checks, not a full original wire/SLO re-audit.

Float serialization uses relative tolerance2e-12 / absolute tolerance1e-8; actions, strings and counts are exact.
This is numerical rounding tolerance, not a scientific win threshold.
All real-service, latency/SLO, online switching and measured downtime claims remain **INCONCLUSIVE**.
