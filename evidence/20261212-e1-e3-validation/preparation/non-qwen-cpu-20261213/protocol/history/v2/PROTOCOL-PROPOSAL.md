# Non-Qwen EPD experiment proposal — CPU preparation only

Status: **INCONCLUSIVE / PREPARATION_ONLY**. No GPU execution, download, job,
transport, installation or publication is authorized or performed here. This
proposal does not amend the running original E2/E3 campaign or its evidence.
The new campaign needs its own accepted Issue, frozen RunSpec/gates, reviewed
adapter, source freeze, and execution grant.

## Model and evidence scope

Prefer `OpenGVLab/InternVL2_5-8B` for the fully non-Qwen test: the official
[2.5 config](https://huggingface.co/OpenGVLab/InternVL2_5-8B/blob/fcffbdd97a6c583c210136624b67c207f2ee2aba/config.json)
has an InternLM text backbone and InternVision vision model. The official
[3-8B config](https://huggingface.co/OpenGVLab/InternVL3-8B/blob/853e3a797a661694b1b8ece0cb72dc2b23e3dac9/config.json)
has a Qwen2 text backbone, so that alternative supports a non-Qwen *vision*
mechanism test, not an entirely non-Qwen text/vision claim. These citations are
research provenance; the actual model/runtime revision remains an Issue-scoped
placeholder until accepted.

The proposed source-backed geometry is owned by the separate anchor slice:
calibration tile counts `T={1,3,5,7,10}` and heldout `T={6,13}` under one fixed
448-pixel tile / patch14 / downsample0.5 / thumbnail policy. Expected merged
visual tokens are `V=256*T`; actual native V remains unknown until qualified.
One image becomes several tiles; these are not separate requests or proof of
cross-request batching. The
[official model-card preprocessing](https://huggingface.co/OpenGVLab/InternVL2_5-8B/blob/b5fb839054fdda5b646a27afe0aa9211edcb3efb/README.md)
uses dynamic grids and an additional thumbnail for multi-tile images. The
anchor slice must bind exact reachable geometry, source bytes and seeded JPEGs.

T13 is runtime-supported by the unchanged tile ceiling but exceeds calibration
Tmax10. The user requested this point, so the new non-Qwen protocol permits the
reachable support `{1,3,...,13}` and labels T13 as **predeclared extrapolation**;
no additional permission is needed for that design. Freeze the implementation
before calibration. Do not expand the runtime tile ceiling or fit after seeing
that point. The old Qwen no-extrapolation policy remains unchanged.

Public MMMU has 900 validation examples, not 720, according to the
[official dataset repository](https://github.com/MMMU-Benchmark/MMMU).
The existing 720 single-image source cohort is a campaign subset. Freeze the
same independently audited source-ID/image-hash manifest into **16 PD-calibration
entities + 704 heldout entities**, with empty intersection. No new dataset
download or performance-selected repartition is part of this preparation.
Repeated request occurrences do not increase the number of distinct entities.

## Required chronology and scope

1. Accept the new Issue, execution grant, tier, model/runtime pins, observer graph,
   primary estimator, permitted extrapolation, gates, zero/unknown policy and
   stopping rules. Use placeholders until accepted; no CI threshold changes.
2. Freeze source and validators before acquiring calibration. Verify existing
   local weight/config/tokenizer bytes without downloading or loading weights
   during this CPU task. Native readiness later uses calibration-only inputs.
3. Run five qualified calibration anchors. Each has 24 strict-serial requests
   and one 45-second closed-loop C64 backlog capture, with a proposed fixed
   15-second fill + 30-second primary window and declared combined drain cap.
   Capture all offered requests, failures, unknowns and physical members; no
   partial-anchor fit or later-success substitution.
4. Calibrate one PD replica using only the 16-source bank, C64, the same fixed
   45-second/primary-window policy, output64 and output128 for the full tier.
   Optional output256/384 references must also be declared and collected before
   forecast freeze. This is a **finite empirical reference**, not peak capacity.
5. Audit, fit the predeclared primary and named diagnostics, freeze all forecasts,
   rates, occurrence-weighted moments, output/flip rule and arrival schedules.
   Publish/ACK their exact bound source graph **before any heldout synthetic
   anchor or heldout MMMU GPU request**, including warm/sanity requests.
6. Test the two heldout anchors with the same 24-serial +45-second-C64 protocol.
   Never refit or select a model/degree/positivity policy from those outcomes.
7. If the chosen tier includes service, run the pre-enumerated counterbalanced
   matrix with static open-loop arrivals. Preserve every failed/incomplete arm;
   missing source/required work is INCONCLUSIVE, not a positive result.
8. Close processes, capture exact bytes, reconcile allocated GPU-hours, then run
   frozen CPU validators and independent review. Proposed gates are not results.

The user did not specify a new native encoder batch cap. Freeze
`<encoder_batch_cap>` as part of the runtime tuple, calibrate and validate that
one cap, and observe actual physical batch/member histograms. Configured caps,
tile counts and observed cross-request call sizes must remain distinct.
Also freeze `<calibration_output_tokens>` and input/output generation controls.
C64 is a client population, not an actual encoder batch or proof of E backlog.
Use actual queue/timeline/source coverage to qualify the intended demand
capture; do not infer encoder saturation from C64 or zero/nonzero PD waiting.
PD waiting remains a disclosed interpretation limit, not an invented global
source exclusion. Transfer of calibrated demand across output and replica
counts is an explicit assumption to assess, not a fact supplied by the formula.

## Encoder and PD resource arithmetic

For the supplied audited graph, normalized M/P/X demands are milliseconds per
encoded image. Normalize each lane by its **actual independent resource
capacity**, not by a configured request batch cap. X is the serialized worker
wrapper including its GPU work; G is the CUDA diagnostic nested within X.

```text
D_E(F) = max(E_F[M_normalized], E_F[P_normalized], E_F[X_normalized])
mu_E  = 1000 / D_E(F)                         # when demands are milliseconds
worker diagnostic = 1000 / E_F[X]
GPU diagnostic    = 1000 / E_F[G]
serial diagnostic = 1000 / E_F[serial_API]
C(nE) = min(nE*mu_E, (4-nE)*mu_PD), nE in {1,2,3}
```

Use max of lane expectations, not their sum or expectation of their maximum.
Unknown/uncovered H/C/R is not zero: an M/P/X reference describes that audited
graph, not automatic discovery or complete independent hardware capacity.
Same-information classic with the same demands and enumeration is expected to
be numerically identical; it is not independent evidence of an algorithmic win.
The tile-linear OLS and nonnegative-coefficient proposals in the anchor slice
are new prospective model families. The parent selected **tile-linear OLS as
primary**, with **NNLS as a predeclared same-calibration sensitivity**. Freeze
both exact implementations and equal-anchor weights before calibration. Keep
OLS/NNLS as distinct named outputs, with no fallback or outcome-driven swap;
negative/nonpositive forecasts abstain without clipping, dropped anchors or
outcome-driven rescue. Do not claim this by itself validates original Algorithm2.

For Eq16/17 in the supplied paper text, let actual total PD input length include
text, visual tokens and tokenizer/template overhead; let `Bc` be the actual
chunked-prefill configuration and `tau` the qualified mean engine-step time:

```text
q = ceil(Lin/Bc) - 1
WKV = Bc*q*(q+1)/2 + Lin*(1+Lout) + Lout*(Lout+1)/2
Lmax = max_occurrence(Lin+Lout), require M_KV > Lmax
PD_lower = (M_KV-Lmax) / (tau * E_occurrence[WKV])
PD_upper = M_KV        / (tau * E_occurrence[WKV])
relative packing slack against upper = Lmax/M_KV
```

Report Eq17 only when actual M_KV tokens, step events, lengths and assumptions
are source-qualified. Otherwise leave it unavailable; do not replace it with
finite C64 and call that Eq17. A narrow/wide packing band is not a diagnosis of
compute, memory bandwidth or control overhead. Such claims need independent
utilization/stall/scheduler evidence and an appropriate intervention.

Auto-KV means no deliberate tiny-cache override; it does **not** guarantee
45–55 GiB, a given token capacity, peak throughput, or a compute-bound regime.
[vLLM's cache configuration](https://docs.vllm.ai/en/stable/api/vllm/config/)
describes auto sizing when explicit KV bytes are absent and notes that explicit
KV bytes override utilization. Defaults change by runtime version. Bind the
actual selected runtime flags and startup-resolved per-replica KV bytes/tokens,
dtype, block layout, graph memory and chunk size; never copy a current-doc
default into a different frozen image. Reproduce per-replica differences rather
than assuming one PD measurement transfers exactly to every replica.

## Static matrix, coldness and output flip

Full service matrix: 2 output cases (64/128) ×2 rounds ×3 splits ×2 loads =24
waves. For **each frozen output/workload case**, rates are global across splits
and rounds: `lambda_low=.85*max_split(frozen_primary_score)` and
`lambda_high=1.15*max_split(frozen_primary_score)`. They are never recomputed per
split or from a heldout observation. This is the proposed interpretation of
“global”: inter-output comparisons do not compare different arrival rates as
capacity gains. An alternative single rate pair for every output case must be
explicitly chosen and frozen before calibration, not switched afterward.

Round1 uses splits [1:3,2:2,3:1]; round2 reverses them. Reverse output/load order
within the second round. This controls some order drift but is **not** a full
position-balanced design: 2:2 remains in the middle. Each split/round deployment
runs its cases without changing the frozen runtime tuple. Proposed wave choices
are 120s with primary[20,100), or180s with primary[30,150), plus a combined60s
drain cap. Freeze one choice; do not shorten a window when the budget runs low.

Prepare enough absolute arrivals for the entire duration. If requests exceed
704 distinct images, freeze repeated catalogue occurrences, prompts, seeds,
wire bytes and cache identities ahead of time. Weight moments by occurrences.
The cache policy must demonstrate actual cold encodes through source-bound
EC/MM-cache controls, hit/miss counters and per-request physical forwards.
UUID uniqueness alone is not evidence of coldness. Fixed disjoint warm inputs
must not replace the measured bank or start heldout work before forecast ACK.

For positive `r=mu_E/mu_PD`, four-GPU conditional optimum regions are 3:1 for
`r<.5`, 2:2 for `.5<r<2`, and 1:3 for `r>2`, with adjacent ties at endpoints.
With the same E demand, longer output normally reduces PD rate and raises r,
favoring **fewer E replicas**. If output64 already selects1:3, longer outputs
cannot guarantee a flip to2:2. Predeclare ascending calibration-only candidates
128/256/384 and choose the first unique changed optimum in that direction; a
tied/unknown base or no eligible crossing gives **NOT_TRIGGERED**. Do not hunt
for a flip in heldout data or adjust input composition after seeing a result.
Optional256/384 execution needs its own budget; default full plan stops at128.

Low-load successful SSE is capped by lambda and cannot identify a capacity
oracle when splits are unsaturated. Compare observed responses against the
explicit conditional response reference `min(lambda,C(nE))`; retain all tied
responses and unknowns. Report per-round raw results, throughput/latency/SLO
tradeoffs and Pareto/incomparable sets. Do not assert unconditional throughput
and SLO “dual first.” The capacity-only predictor does not establish SLO safety.
Retain both rounds separately and predeclare any uncertainty/tie or Pareto
rule in the Issue; this two-round design alone supplies no general superiority
or high-confidence capacity estimate. The CPU calculator retains exact
mathematical ties only and does not invent an empirical significance margin.

## Proposed acceptance framing — not accepted or measured

The accompanying JSON retains user targets R²>0.98, MAPE<8%, per-configuration
response error<10%, zero failures, and descriptive TTFT2s/TPOT50ms references
as **proposed Issue-scoped preregistration fields**. They require acceptance
before search; none becomes a repository/CI default or a promised result.

Define calibration R² lane-by-lane (five points), heldout MAPE over the two
predeclared qualified anchors, and split-response errors over complete declared
cells/rounds. Near-constant response makes R² undefined; zero denominators,
abstentions, unsupported extrapolation and missing source cannot be hidden or
imputed into a passing average. Fit R² is not heldout or service validation.
Whether the proposed “all configurations<10%” bar applies to every primary
response cell or another quantity must be frozen explicitly; this draft uses
the arrival-capped primary response, never low-load capacity error.

Zero failures covers all offered transport/protocol/generation failures and
unknowns under the frozen definition; an unoffered closed-loop reserved tail is
reported separately. Absolute open-loop planned arrivals are not optional
tails: missed offers remain incomplete/failed evidence as declared. R²/MAPE
alone cannot justify service claims. Numeric SLO references are user proposals;
any SLO gate needs declared quantiles, denominator, deadlines, unknown policy
and complete L4 evidence. No answer-quality claim follows from token counts.

## Reservation proposal and conditional commands

All accounting is **allocated four-GPU wall time**, including source audit CPU,
bringup, failed work, drain, idle/public ACK and closure. `plan_math.py` enumerates
these conservative caps rather than assuming useful kernel time equals cost.
Its assumptions include10s per strict-serial request,6min per process bringup,
1min disjoint warmup per deployment,15min live publication wait,20min failure
reserve and10min admission/10min final capture. These are proposed reservation
caps, not measured times or latency gates. Exceeding a cap leaves work NOT_RUN;
it does not authorize extension or result-selected retries.

CPU preparation and future GPU Stage0 are separate. This task spends zero
allocated GPU-hours. Metadata/source/cache inspection and adapter development
are CPU preparation; all four candidate weight caches inspected by the separate
compatibility slice are absent, and this task authorizes no download. Future
model acquisition and byte verification must finish under separate authority
before requesting a GPU allocation. The first allocated native readiness probe
(calibration-only inputs, connector/physical-call/cache checks) is future GPU
Stage0: its admission/health, first bringup and warmup caps are included below.
If it fails, preserve failure/cost and stop before fitting/heldout work. These
caps are conservative planning assumptions, not a guarantee an unqualified
adapter will become ready in ten minutes.

| Tier | Scope | Service waves | Conservative wall cap | Allocated GPUh | New rounded request |
| --- | --- | ---: | ---: | ---: | ---: |
| Core estimator only | Five cal +two heldout anchors +single-PD output64; no MMMU service ranking | 0 | 114.75min | 7.65 | 8GPUh /2h |
| Reduced E2 | Core +output64, two rounds, three splits, two loads,120s waves | 12 | 192.75min | 12.85 | 14GPUh /3.5h |
| Full | Core +64/128, two rounds, three splits, two loads,180s waves | 24 | 254min | 16.9333 | 18GPUh /4.5h |
| Full +optional one flip case | Also calibrate256/384 and execute at most one preselected case | 36 max | 304.5min | 20.3 | 22GPUh /5.5h |

The previous grant is E2/E3-only. The supplied ledger arithmetic is
`20 -6.6522 -8.2667 =5.0811 GPUh` after reserving the full E3 cap. That is below
even this estimator-only core. It also does not authorize non-Qwen execution.
Request the selected **new** scope/cap/deadline explicitly. Queue time before
allocation is separate from allocated cost, but affects the latest full-start
deadline and must not cause shortened scientific windows. No1.5–2h full-run
promise is supported by this enumeration.

These exact commands are CPU-only and implemented here; outputs must be fresh:

```text
python -B protocol/plan_math.py --tier core_estimator_only --wave-seconds 120 --output protocol/core-plan-v2.json
python -B protocol/plan_math.py --tier reduced_one_output --wave-seconds 120 --output protocol/reduced-plan-v2.json
python -B protocol/plan_math.py --tier full_two_output --wave-seconds 180 --output protocol/full-plan-v2.json
python -B protocol/plan_math.py --tier full_two_output --wave-seconds 180 --include-flip-case --output protocol/full-flip-plan-v2.json
```

From `protocol/`, run `python -B -m unittest test_plan_math -v` and
`python -B -m ruff check plan_math.py test_plan_math.py`.
The earlier unsuffixed plan exports predate the parent selection/support
decision and are superseded drafts. Use only the v2 exports and final snapshot.

There is intentionally **no GPU launch command yet** and generated plans are
`NOT_GPU_READY`. Actual inspected SIF code has a generic InternVL model/tower,
but its parser has no embedding fields for the current EC path, leaving empty
metadata and proxy raw-image fallback; single-PD seed/clone handling is also
unsupported. A CPU adapter proposal does not qualify those native seams.
Compatibility must supply
reviewed exact argv arrays for encoder/PD/proxy, source hooks, client and cleanup,
with only runtime placeholders `<MODEL_PATH>`, `<PORT>`, `<OWNED_RUN_ROOT>` and
accepted model/runtime pins. Do not transplant Qwen `min_pixels/max_pixels`,
EC-transfer or cache flags into InternVL. The current shared Pool restriction
and native instrumentation seams need a separate bounded adapter/review.
`blocked_run_argv:null`, uncached weights, unknown actualV/KV, unresolved native
seams, exact selected model implementation/source freeze and absent GPU grant
are explicit execution blockers, not guessed flags or simulated support.
