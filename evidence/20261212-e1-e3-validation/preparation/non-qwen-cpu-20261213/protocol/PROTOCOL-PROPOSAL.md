# Non-Qwen EPD experiment proposal — CPU preparation only

Status: **INCONCLUSIVE / PREPARATION_ONLY**. No GPU execution, download, job,
transport, installation or publication is authorized or performed here. This
proposal does not amend the running original E2/E3 campaign or its evidence.
The new campaign needs its own accepted Issue, frozen RunSpec/gates, reviewed
adapter, source freeze, and execution grant.

The recommended user matrix is **output64 only, two rounds ×three splits ×two
global fixed loads,120s per wave:12 waves**. Output128 is an optional alternative
or expansion, not a mandatory second case. Explicit settings are
`encoder_max_seqs=1`, media pool `kM=4`, calibration output8, context8192 subject
to pinned metadata/prepared-length checks, and utilization0.85 with auto-KV
(`kv_cache_memory_bytes=None`). These are already supplied design choices;
they do not require a standing extra acceptance question.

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
   45-second/primary-window policy and output64 for the recommended tier.
   Output128 is an elected alternative/expanded case.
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
8. Seal persistent journals and release GPU processes/allocation. Exact archive
   capture, final CPU scoring and reconciliation can then run from persistent
   logs without charging GPU time. If work is actually done while an allocation
   remains live, its elapsed allocated cost still counts. Proposed gates are
   not results.

Freeze the explicit B1/kM4/output8 tuple and input/output generation controls,
and observe actual physical call/member/tile histograms. A single image's
InternVL tiles are not multiple requests; configured request cap, tile count
and observed physical-call dimensions remain distinct.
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

Recommended service matrix: one output64 case ×2 rounds ×3 splits ×2 loads =12
waves of120s. Optional expanded64/128 is24 waves; it is not the default.
For **each frozen output/workload case**, rates are global across splits
and rounds: `lambda_low=.85*max_split(frozen_primary_score)` and
`lambda_high=1.15*max_split(frozen_primary_score)`. They are never recomputed per
split or from a heldout observation. This is the proposed interpretation of
“global”: inter-output comparisons do not compare different arrival rates as
capacity gains. An alternative single rate pair for every output case must be
explicitly chosen and frozen before calibration, not switched afterward.

Round1 uses splits [1:3,2:2,3:1]; round2 reverses them. Reverse optional output/load order
within the second round. This controls some order drift but is **not** a full
position-balanced design: 2:2 remains in the middle. Each split/round deployment
runs its cases without changing the frozen runtime tuple. Proposed wave choices
are120s with primary[20,100) for the recommended design. An optional180s
expansion uses primary[30,150). Both have a combined60s drain cap. Freeze the
choice; do not shorten a window when the budget runs low.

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
For an elected64/128 expansion, a128 flip is **already covered**, so the
optional-extra rule returns NOT_TRIGGERED. Only if128 does not already provide
the unique directional flip may the first eligible256/384 become one new
extra case. Generic first-flip selection and optional-extra selection are
separate tested functions. The extra envelope never materializes a placeholder
or NOT_TRIGGERED output value as a runnable wave, and never duplicates128.
Optional256/384 execution needs its own scope/budget; recommended work stops at64.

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
On four GPUs the best conditional split reference can be three times a weaker
split's reference. Thus the shared `1.15*best` load can reach **3.45×** that
weaker reference, causing large queues, drain expiry and cancellations. Zero
failure is not guaranteed. Keep strict missed offers, cancelled and incomplete
planned open-loop requests in their frozen failure/unknown accounting; never
relabel them as an unoffered reserved closed-loop tail or weaken the gate to
force zero failures.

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

Resource math separates four quantities: irreducible fixed scientific clocks,
literal phase caps, unknown measured runtime, and the reservation ceiling. A
cap is not a forecast of actual elapsed time and is not always spent. Actual
cost follows authoritative allocated GPU count ×elapsed time, including any
live failure, drain or idle interval.

CPU preparation is zero allocated GPU-hours. Weight/model/source preflight and
adapter work should finish before allocation where possible; currently the
candidate weight caches are absent and this task authorizes no download.
Final exact archive capture and CPU scoring are offline **after GPU release**
from persistent sealed logs, so they add no GPU charge in this proposal. The
pre-heldout live source audit/fit/freeze has its own120s allocated cap because
its outcome is needed before continuing the still-live measurement allocation.

Future GPU **Stage0 is separate from the main campaign**: propose one E plus
one PD GPU for at most600s if the reviewed adapter/allocator supports this
two-GPU topology, at most0.3333GPUh. Its literal caps are240s bringup,60s warmup,
120s native metadata/transfer/cache/physical-call probe,60s cleanup and120s
preserved-failure allowance. If two GPUs are unsupported, a separately selected
four-GPU Stage0 would cap at0.6667GPUh; it is not an automatic fallback. Use
calibration-only images/output8. Failure preserves cost/bytes and stops before
the main run, with no in-allocation unreviewed patch or automatic retry. This
Stage0 does not establish four-GPU service performance.

Main literal caps use240s per deployment bringup,60s disjoint warmup, a **single
120s phase cap for each24-request strict-serial capture**,45s backlog capture,
15s serial/30s backlog drain caps,60s combined service drain,120s binding/health,
two live public ACK caps of180s each,120s live source audit/fit/freeze and120s
journal seal/shutdown. If24 serial requests cannot finish inside120s, evidence
is INCONCLUSIVE; there is no24×10s runtime guarantee or second serial charge.
An explicit360s bringup-cap alternative can be frozen if justified by the SIF
readiness contract; it raises the reservation and is not silently substituted.

| Tier | Service waves | Fixed scientific clock lower bound | Literal main cap sum | Main ceiling incl10min contingency | Rounded main request | New grant incl conditional2-GPU Stage0 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Core estimator only | 0 | 6min +168 serial requests | 47.75min | 57.75min /3.85GPUh | 60min /4GPUh | 5GPUh proposal |
| **Recommended output64** | **12×120s** | **30min +168 serial requests** | **113.75min** | **123.75min /8.25GPUh** | **135min /9GPUh** | **10GPUh proposal** |
| Optional expanded64/128 | 24×120s | 54.75min +168 serial requests | 151min | 161min /10.7333GPUh | 165min /11GPUh | 12GPUh proposal |
| Expanded +one optional256/384 extra | 36 max×120s | 80.25min max +168 serial requests | 189.5min max | 199.5min /13.3GPUh | 210min /14GPUh | 15GPUh proposal |

The lower bound omits unknown serial, startup, warmup, audit, drain and ACK
times. **Expected measured runtime is unknown**. Optimistic operation may use
less than the literal-cap envelope, but no honest1.5–2h completion promise
follows. The recommended240s-startup main ceiling is123.75min before rounding;
using360s startup raises it to139.75min /9.3167GPUh before rounding, a150min
/10GPUh main request plus Stage0 (11GPUh new-grant proposal). Optional180s
expanded waves yield185min /12.3333GPUh main ceiling and195min /13GPUh rounded
main request, plus Stage0 (14GPUh proposal). All such requests remain ungranted.

The previous grant is E2/E3-only. The supplied ledger arithmetic is
`20 -6.6522 -8.2667 =5.0811 GPUh` after reserving the full E3 cap. This is below
the recommended main reservation envelope. The current grant remains E2/E3-only
even if a new minimal core could fit arithmetically; no non-Qwen GPU work is
authorized.
Request the selected **new** scope/cap/deadline explicitly. Queue time before
allocation is separate from allocated cost, but affects the latest full-start
deadline and must not cause shortened scientific windows. No1.5–2h full-run
promise is supported by this enumeration.

These exact commands are CPU-only and implemented here; outputs must be fresh:

```text
python -B protocol/plan_math.py --tier core_estimator_only --wave-seconds 120 --output protocol/core-plan-v3.json
python -B protocol/plan_math.py --tier recommended_one_output --wave-seconds 120 --output protocol/recommended-plan-v3.json
python -B protocol/plan_math.py --tier expanded_two_output --wave-seconds 120 --output protocol/expanded-plan-v3.json
python -B protocol/plan_math.py --tier expanded_two_output --wave-seconds 120 --include-extra-flip-envelope --output protocol/expanded-extra-envelope-v3.json
```

From `protocol/`, run `python -B -m unittest test_plan_math -v` and
`python -B -m ruff check plan_math.py test_plan_math.py`.
Earlier unsuffixed/v2 exports and their exact source snapshot are preserved in
`history/v2/`; they are superseded drafts. Use only v3 exports and the v3 snapshot.
The extra envelope materializes only the24 base expanded waves and records a
maximum12 additional waves. Freeze the actual calibration-only selection or
NOT_TRIGGERED before any heldout execution;128 is never an extra duplicate.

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
