# Failed attempt 1 provenance review

Allocation 849300 stopped with an instrumentation `UnboundLocalError` involving `num_encoder_token` before a valid scientific profile. Execution is **FAIL**; scientific evidence remains **INCONCLUSIVE**. This is an author-team read-only capture audit, not an external scientific review.

The first common-A deployment (`frontend_png_o8`, `e1m1`, encoder timing on / PD timing off) ran only its warm phase. All 8 planned requests were offered, dispatched, and assigned one terminal. All 8 terminals are failed/transport_failure despite HTTP 200: no SSE DONE, content chunks, known output usage, or valid SSE success was captured. Client `status=completed` denotes completion of the scheduler/journal, not successful inference.

Encoder physical-forward events: **0**. Each of the three PD instances recorded one completed item with an empty request-ID list; these unbound initialization observations are retained separately and cannot be attributed to the eight warm requests. One partial encoder token event (1564 tokens) and one cold miss are retained, without asserting full request coverage.

Serial/backlog and other common profiles, PD isolation, empirical probes, both prediction freezes, all 24 headline deployments (48 windows), and all 6 diagnostic deployments were **NOT_RUN**. No configuration utility, ranking, capacity, or performance loss is inferred from this failed run.

Deployment metadata records task children reaped, allocated GPUs idle (zero processes in the recorded observation), EC directory removed, metrics collector stopped, and no cleanup deadline reached. Pre/post environment values independently match for all 13 non-time fields, including 14 model-manifest entries, 20 source-manifest entries, software versions, four H800 GPUs and the GPU probe. Preflight/postflight identity PASS is retained with its narrow scope; serving/runtime request qualification remains INCONCLUSIVE.

The host records container return code -9 and a finished record; that exit is preserved rather than recast as normal success. Final scheduler cost/state is outside this capture audit. Failed-attempt resources remain chargeable to the root cumulative ledger.

The accompanying JSON binds every captured leaf by relative path and SHA256, plus the archive, frozen source and input identities. No source or captured data was modified or published.
