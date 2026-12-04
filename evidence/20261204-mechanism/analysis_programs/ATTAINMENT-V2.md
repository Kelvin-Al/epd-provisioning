# Attainment analysis integrity addendum, version 2

The preserved `qualify_attainment.py` remains byte-identical at SHA-256
`94ef5f7442278cd86ff15310573c778baaec4699af624897dbd84a17fc85cc1f`.
The new `qualify_attainment_v2.py` imports that exact version, checks its hash,
and adds two integrity checks. It changes no frozen checker, hook, scientific
measurement, predictor, window or performance threshold. Development and tests
read synthetic fixtures only; no actual service validation outcome was read.

## Service readiness coverage

The v1 coverage check could be satisfied by an isolated-test ready event from
the same API process even if every service ready event was missing. A precise
synthetic regression reproduces v1's incorrect `capture_complete: true` and
zero E completions. V2 requires aggregate conservation for all completed
admitted E child chains over the full service capture, including drain.
An E child remains included if PD/SSE subsequently fails or is unfinished.

Every native ready point must be feasibly assigned, on the same API process,
to one interval `[logical_worker_end, API_end]`. Points are processed in time
order and assigned to the available interval with the earliest deadline.
Missing, extra or temporally impossible points leave coverage INCONCLUSIVE.
Isolated points before service admission cannot fill the service cohort.
Existence of a matching is an aggregate consistency check; it does not create
per-request native IDs, imply a unique matching or prove causal attainment.

On incomplete coverage, original timestamp counts remain in
`unqualified_native_ready_completion_count/rps`, while qualified
`e_ready_completion_count/rps` become null. API elapsed is never substituted.
A fully observed window with zero completions is allowed: there is no new
positive-throughput gate. Original full [0,300) and primary [60,240) clocks
are unchanged.

## Current-capture audit binding

Ordinary immutable base audits must bind the current run/events bytes and
their declared input-manifest/client-source identities. The known explicit
wire-contract composition is recognized only with source SHA-256
`925fc095baa3a30ac5dba31995f5b5ce6187ce49ebdae9bcead32cfca56be563`
and original checker SHA-256
`10cff6ad429fce194cde2fc01bf3209d1de0d0f41e97ed884c2e8d98ce25c17d`.
It must retain the original false wire FAIL, all twenty other PASS checks,
the original base-report hash and campaign INCONCLUSIVE. Four source
identities are checked against the current run, including actual frozen
client `2ab947...`. A composed consistency PASS is represented explicitly;
the original base audit remains FAIL and is never rewritten.

Raw image/client bytes are independently checked by the bound immutable
audit/supplement. This analysis verifies that those reports concern the
current capture; it does not pretend that identity strings alone re-read
external files not supplied to it. Changed input files during analysis are
reported, rather than silently mixing snapshots.

## Interface and downstream use

The CLI is unchanged except for the new program name:

```bash
python -B qualify_attainment_v2.py --deployment <DEPLOYMENT> \
  --consistency-audit <CURRENT_EXPLICIT_AUDIT.json> \
  --binding <RESOURCE_FROM_FROZEN_PREDICTION> --output <NEW_REPORT.json>
```

Reports use `schema_version: 2`, `analysis_version: 2.0.0` and these explicit
capabilities:

- `service_readiness_conservation_checked` / `complete`
- `current_capture_consistency_binding_checked` / `complete`

The detailed result is in `service_native_ready_coverage`, with the current
audit interpretation in `consistency_binding`. A downstream descriptive
comparison can require these capabilities, complete capture and a correctly
bound consistency PASS. Scientific attainment stays INCONCLUSIVE; it is not
used to discard otherwise supported descriptive observations. All raw or
unqualified observations remain in the report.

Ten new synthetic tests cover the precise v1 regression, complete and extra
ready data, impossible timing, valid zero-completion windows, E completion
with later SSE failure, drain, explicit composition and wrong-capture audit
bindings. They run without network, model or GPU access:

```bash
python -B test_qualify_attainment_v2.py
```
