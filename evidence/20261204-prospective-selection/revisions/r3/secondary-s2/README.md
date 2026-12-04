# Optional S2: calibration-informed higher offered load

This separately frozen secondary comparison leaves the original primary protocol,
all 24 main deployments and all six diagnostics unchanged. Its design uses only
the already frozen common-baseline candidate; no other-configuration probe or
heldout outcome informed these parameters. It is not an original primary result.

Only `frontend_png_o8`, `e2m1` versus `e2m4`, two fresh paired blocks are included.
The frozen component recommendation's conditional score is
33.36666666666667 requests/s. Multipliers 0.8 and 1.1 give
26.693333333333335 and 36.70333333333334 requests/s. This score is a conditional
heuristic, not an attainable forecast. Seeds are 22124010/22124011 for block 1
and 22124020/22124021 for block 2, low/high respectively. Block 1 runs e2m1 then
e2m4; block 2 reverses the order. Every deployment runs low then high.

The exact original image bytes, MIME, prompt, generation and 32 heldout entities
are copied into an independent input root. Images are neither reselected nor
reencoded. The client reconstructs and verifies actual bodies before running.
New arrivals use the native Poisson and independent shuffled-cycle RNG recipe.
Legal native b1/b2 request IDs are reused within this separate S2 namespace;
never join S2 and primary data by request ID alone. Each arm has a fresh owned
deployment/cache root. Runtime settings, observer mode off, SLO references,
300-second arrivals, primary [60,240), drain30 and max-inflight256 remain the
original contracts. Both arms share identical manifests in each block/load.

`run.py` reuses the qualified r3 Controller's Commands, Pool deployment, warm,
client, source qualification, backend drain and audit methods without modifying
r3. It requires a complete primary status with all 24 unique main slots and six
unique workload/block diagnostics completed. It independently applies the
original authority/allocation/prior-ledger resource guards with 3660 seconds
required: four complete900-second deployment caps plus60 seconds final margin.
The owner host must also preserve its own postflight/cleanup reserve. No new
allocation, scheduler operation, retry or budget is performed by this script.

Run `python -B run.py --help` for the explicit context arguments. They are the
same task root, qualified r3 code/runtime, policy, authority, running allocation
and cumulative prior-ledger identities used by the owner host; `--prepared`
points to this separately frozen input tree, `--output` must be the fresh fixed
`ROOT/results-s2`, and `--primary-status` is the completed original status. The
output must not overlap code, inputs or original results in either direction.
The actual executing `secondary-s2/run.py` must be inside the qualified code root
and be an exact SHA/size leaf of its verified code inventory; running an unfrozen
workspace copy is refused. Admission failure before
sampling is NOT_RUN; once sampling starts any failure/partial capture remains
a failed/incomplete attempt, with all records retained and no selective retry.

Report both full and fixed primary completion windows, strict reference-SLO
goodput and all failures/unknown usage using the unchanged auditor. Both loads
have equal descriptive weight within each pair. The two deployment blocks are
the comparison units; requests are not independent experimental repetitions.
There is no new win threshold, no p-value and no claim of quality, production
gain or physical maximum capacity. Optional execution is conditioned only on
original completion, valid source and whole-stage resource/calendar availability,
never on primary results.

CPU author validation: `python -B test_s2.py`. It replays all four actual arrival
and entity sequences, verifies the input inventory and rebuilds every payload
with the unchanged qualified client, plus missing/duplicate/failed primary-slot
negative tests. This author check is not independent review or runtime PASS.
