# Revision outline and reviewer-response skeleton

This document is an editorial plan, not an experimental verdict. It is based on the submitted manuscript, the retained historical captures, and the primary-source audit in [the prior-work note](../prior_work/README.md). Every new experimental result is a `{{PLACEHOLDER}}` until the independent validator accepts its measurement and provenance. Protocol constants describe planned experiments, not completed evidence. Preserve failed, interrupted, and ineligible trials.

The [original-claim boundary check](original-claim-boundaries.md) takes priority
over any reading of the anticipated concerns below as accusations. The supplied
manuscript already treats forecasting as an input, dynamic switching as future
work, hysteresis as analysis, and answer-quality qualification separately. It
also distinguishes tested SLO rungs from an exact stationary boundary. Preserve
that credit. The central new questions are incremental contribution and the
matched-budget CPU-inclusive estimator comparison; unclaimed future capabilities
are not additional acceptance requirements.

## 1. Revised thesis and contribution boundary

The strongest defensible thesis is an auditable procedure for measuring encoder demand and translating calibrated stage rates into fixed-budget deployment decisions. The two-pool allocation objective is elementary and overlaps restricted prior-work objectives. The contribution must therefore rest on the measurement boundary, the compact representation under explicit conditions, and the evidence connecting a frozen estimate to measured deployments.

The historical data do not support a claim that mechanism-guided component regression is the most accurate CPU-inclusive estimator. The new extrapolation study tests a narrower, prospectively frozen hypothesis. The long-wave serving study tests two static allocations under a fixed replay workload. Neither tests forecasting, live controller handoff, or switching hysteresis.

Suggested title, if narrowing the original title is useful:

> Measuring Encoder Demand for Fixed-Budget Multimodal Serving

The original title can also be retained if “before you serve” is consistently defined as offline planning for a declared traffic distribution, rather than a demonstrated predictive controller.

### Replacement contribution paragraph

> We study fixed-budget encoder/prefill-decode provisioning in a declared vLLM-based EPD deployment. Our contribution is an auditable measurement-to-deployment procedure. First, we distinguish isolated request elapsed time, GPU execution, and CPU-inclusive resource occupancy, with explicit nesting, concurrency, and cache checks. Second, under a verified dominant-resource regime, we represent encoder demand with a compact quadratic curve and derive the traffic statistics needed to reuse that curve; the accompanying integer rule and decision intervals describe the consequences of the two-pool capacity model. Third, we evaluate the accuracy and limitations of this procedure against CPU-inclusive regression baselines using shared calibration observations and frozen evaluation inputs, and report finite-window serving measurements for independently deployed allocations. The evidence characterizes an accuracy–interpretability trade-off and the limits of the tested deployment; it does not establish universal estimator superiority or an online-control guarantee.

Do not count the basic balancing formula as a separate broad algorithmic innovation. Do not describe the agent/knowledge-base example as evidence of systems performance, scientific novelty, or reliable autonomous operation.

## 2. Abstract replacement scaffold

> Encoder disaggregation introduces a fixed-budget choice between encoder and prefill-decode GPUs. This choice depends on calibrated stage rates, but GPU execution time and isolated encoder latency measure different quantities from concurrent service demand. We present an auditable calibration and provisioning procedure for a declared vLLM-based EPD configuration. Instrumentation separates nested execution spans and overlapping resource lanes; when one CPU-inclusive worker lane remains dominant, its quadratic demand curve permits reuse through two visual-token moments. A two-pool capacity model then gives an integer allocation and explicit decision intervals. We compare GPU-only and CPU-inclusive targets using quadratic and random-forest estimators trained on the same observations, while retaining direct saturation fitting as a baseline. In the retained interpolation study, CPU-inclusive RF and direct saturation fitting outperform the mechanism-guided estimator. A separately frozen study evaluates interpolation and extrapolation, yielding {{P0_VALIDATED_RESULT_SENTENCE}}. Paired long-wave cold-cache replays yield {{P1_VALIDATED_RESULT_SENTENCE}} under the tested configuration. These results delimit when compact demand calibration is useful; they do not establish a general latency guarantee, quality guarantee, or predictive-control advantage.

Replace the two result placeholders with scoped observations, including negative or inconclusive results. If a study does not qualify, state that limitation or omit its result sentence. Do not replace the interpolation negative finding with an extrapolation-only headline.

Remove or qualify these original abstract/introduction claims:

- “Once per hardware–model pair”: include processor version, worker concurrency, CPU allocation, cache policy, engine settings, and PD configuration in the reusable calibration identity. A hardware/model name alone is insufficient.
- “Any workload” or “every tested workload”: identify the finite workload set, calibrated support, and configurations. Legacy and new studies have different evidence roles.
- “Zero GPU time”: apply only to evaluating an already calibrated model from declared traffic features. Calibration, qualification, service validation, forecasting, and deployment still have costs.
- “15–30× cheaper”: retain only with a comparable, auditable cost ledger and a clearly named deployment-sweep baseline. This is not a measured cost advantage over full ModServe, EPD-Serve, or EAServe.
- Knowledge-base adoption: move to an appendix as an illustrative procedural example; remove it from the abstract and numbered main contributions.

## 3. Section-by-section changes

### Introduction and related work: state the actual comparison

Suggested replacement text:

> Prior systems also profile stages and allocate resources. We do not claim that CPU preprocessing is absent from complete prior serving systems. In the inspected ModServe snapshot, the standalone encoder profiler measures a GPU-resident forward pass, whereas its image node manager separately performs and records CPU preprocessing. Our comparison adapts the released estimator to a common Qwen configuration and measurement target; it does not reproduce full ModServe serving. EPD-Serve optimizes a broader three-pool configuration space using its simulator and runtime. We instead isolate demand estimation and fixed-budget E/PD allocation in one declared runtime.

Use immutable source citations: [ModServe profiler](https://github.com/Azure/ModServe/blob/c7a3e9ac116b735b14bfaeaf575ee048b4c02c23/src/lmm_serving/profiler/profile_encoder.py#L28), [complete image manager](https://github.com/Azure/ModServe/blob/c7a3e9ac116b735b14bfaeaf575ee048b4c02c23/src/lmm_serving/modserve/components/image_node_manager.py#L283), and [RF implementation](https://github.com/Azure/ModServe/blob/c7a3e9ac116b735b14bfaeaf575ee048b4c02c23/src/lmm_serving/profiler/model.py#L6). Cite the [EPD-Serve paper](https://arxiv.org/html/2501.05460v4) for its full system, and the inspected [allocator snapshot](https://github.com/vbdi/epdserve/blob/9b111f710dfb4724072b603d626a1e4dad93ef1f/epdserve/resource_allocation.py#L304) only for what that snapshot implements. The absent imported simulator in this snapshot limits our reproduction; it is not evidence that the published system lacks a simulator.

Add [EAServe](https://arxiv.org/html/2609.31551v1) and [TriInfer](https://proceedings.mlsys.org/paper_files/paper/2026/hash/f068c65585985c25c17f221390774ec7-Abstract-Conference.html) to related work. EAServe's broader search includes configuration choices outside our restricted comparison.

For positive arrival rate and fixed per-stage rates, explicitly acknowledge:

```text
max{lambda / (e mu_E), lambda / ((N-e) mu_PD)}
    = lambda / min{e mu_E, (N-e) mu_PD}.
```

Thus EAServe-style maximum-utilization screening and bottleneck-capacity maximization have identical optimal allocations in this restriction, including ties. A reported difference with identical inputs would require debugging or an additional constraint. Compare how rates are obtained, measurement cost, and prediction error rather than claiming the allocation objective wins against an equivalent objective.

Replace “stock vLLM” where it implies an untouched distribution with “the declared vLLM-based native EPD deployment,” and list the overlays and instrumentation. Distinguish the public engine, campaign patches, and measurement-only changes.

### Theory: preserve useful results with visible assumptions

Retain the integer balancing rule, rate-ratio intervals, and switching-cost inequality as transparent consequences of the effective model. State constant per-instance rates, routing, resource capacities, and attainability assumptions beside the corresponding result, not only in the appendix.

The resource-load quantity `1 / max_r E[d_r/k_r]` is a necessary throughput upper bound. Treating it as an attained capacity estimate additionally needs sustained backlog, no other binding lane, and no material blocking or scheduling loss. Report observed attainment separately; timeline closure does not prove throughput attainability.

The two-moment expression applies to a frozen quadratic demand curve under a common dominant lane across the workload support. If the binding lane changes, retain the per-lane means and take their maximum. In general, `E[max_r d_r]` and `max_r E[d_r]` differ. Single-image calibration does not by itself validate arbitrary multi-image overheads, audio/video paths, or other encoders. Mixed full/window-attention mechanisms motivate a candidate form, not a guarantee of quadratic wall time at unmeasured sizes.

When X remains dominant, the full frozen lane maximum equals its own frozen X curve. Decomposition can audit and diagnose this regime; it does not provide an independent prediction gain over that identical curve. Separate this equivalence from comparing a new unrestricted quadratic X fit with the shared-curvature component fit. The latter imposes a different regularizer because G is quadratic and X−G is affine; its empirical benefit must be tested.

Retain cost-amortized hysteresis as the analytical result that the manuscript
already presents. The inequality assumes a declared window, known candidate
capacities, and the specified loss of service during switching. Do not imply
measured switching savings. Forecasting, backlog carried across windows and
controller integration remain future deployment questions, not unfulfilled
central empirical claims.

Keep TTFT inheritance conditional on valid stage-tail bounds for the actual arrival processes. External Poisson arrivals do not make downstream arrivals automatically Poisson. Single-server M/G/1 or heavy-traffic approximations are not general tail guarantees for continuously batched vLLM execution. Capacity optimality and finite-wave SLO observations must remain separate claims.

### Evaluation: separate evidence roles

1. **Measurement audit:** timeline nesting/closure, lane definitions, image identity, actual forwards/cache hits, terminal outcomes, and bottleneck attainment.
2. **Historical estimator comparison:** retained interpolation results, explicitly retrospective and exploratory.
3. **Prospective estimator study:** common training observations, predictors frozen before heldout execution, separate in-range/extrapolation results, all eligibility failures retained.
4. **Prospective serving study:** paired static allocations, common frozen arrivals and bodies, all-request accounting and independent time-window throughput.
5. **Historical scale-up:** an allocation-law check using independently measured stage rates; not cross-hardware transfer of the encoder calibration or proof of the two-moment representation.

The cross-model serial-latency test supports that specific latency-prediction endpoint after recalibration. It does not establish service-capacity, allocation, or SLO transfer. Rename “closed-loop” experiments that simply calibrate, choose a split, and deploy it to “calibration-to-allocation” or “frozen-model deployment.”

## 4. Required evidence tables and figure captions

### Table A: retained historical negative comparison

Keep this table in the main evaluation rather than hiding it in limitations. It uses eleven retained training anchors and six interpolation anchors; two captures at each test anchor are averaged before scoring. The numbers are retained in [the offline comparison artifact](../prior_work/historical_estimator_comparison.json).

| Estimator | Rate MAE (requests/s) | MAPE |
| --- | ---: | ---: |
| Frozen components | 2.7601 | 8.9322% |
| Quadratic G | 10.8548 | 43.4669% |
| RF G | 8.1626 | 36.1753% |
| Quadratic X | 2.6786 | 8.8214% |
| RF X | 1.1190 | 4.5443% |
| Direct saturation demand | 1.5824 | 5.2701% |
| Frozen X only | 2.7601 | 8.9322% |

Caption scaffold:

> Retrospective held-out interpolation analysis from retained calibration captures. All new estimator fits use the same training observations; the component model was already frozen. RF-X has the lowest error in this set. Baseline selection was retrospective, and anchor-bootstrap intervals are exploratory with multiple comparisons. Frozen X and the full lane maximum coincide here because X remains dominant. These results compare estimators and measurement targets, not complete prior serving systems.

Retain the full paired intervals in the appendix: RF-X minus components MAE interval `[-4.3631, -0.0619]` requests/s; direct saturation minus components interval `[-4.3177, 0.9800]`. Neither interval authorizes a new confirmatory claim after baseline selection.

### Table B: prospectively frozen estimator comparison

Rows: components/shared curvature, unrestricted quadratic X, quadratic G, adapted RF-X, adapted RF-G, and direct saturation demand. Columns: shared calibration exposure, in-range MAE/MAPE, extrapolation MAE/MAPE, signed per-anchor errors, and eligibility counts. Every result cell remains `{{P0_RESULT}}` until validation. Show a per-anchor plot with every attempted point, not only the average.

Required caption language:

> Predictors were frozen at {{PREDICTOR_FREEZE_UTC}} with artifact hash {{PREDICTOR_HASH}} before heldout measurements. All estimators use the same calibration captures. Interpolation and extrapolation are scored separately. {{P0_ELIGIBILITY_COUNTS}} points satisfy the frozen capacity-interpretation requirements; all other attempted points are retained with their reasons. No outcome-dependent anchor, image distribution, or rate changes were made.

Do not equate the old isolated-latency extrapolation example with this CPU-inclusive service-demand test. Explain the prospective context-length change and other declared settings. JPEG size/content, preprocessing, attention/window geometry, and memory behavior can affect extrapolation. An out-of-range error or failure remains a result.

### Table C: paired long-wave serving

Protocol, not a claimed result: four allocated H800 GPUs; six planned seed/deployment pairs; 1E:3PD versus 2E:2PD; 480-second Poisson arrivals at the frozen offered rate, primary interval [60,420) seconds. Both arms use identical ordered request entities, generation parameters, image bytes, and planned offsets. Deployment order is counterbalanced, and workers/EC directories are fresh.

For each pair report `{{ATTEMPT_STATUS}}`, completion-window throughput, successful primary-arrival count, all-arrival TTFT/TPOT violations, planned-to-first latency, dispatch lateness, failed/timeout/unfinished/not-dispatched counts, usage coverage, actual output-token distribution, and server forward/cache counters. Then report `{{N_ELIGIBLE_COMPLETE_PAIRS}}`, paired effect `{{P1_EFFECT}}`, uncertainty/test `{{P1_UNCERTAINTY}}`, and every incomplete pair.

Caption scaffold:

> Finite-window paired static-allocation measurements on the declared deployment. Completion-window throughput counts successful completions whose timestamps fall in the common measurement interval. SLO accounting instead uses every request with a planned arrival in that interval, including failures and unfinished/never-dispatched requests. The pair, not an individual request or sub-window, is the replication unit. TTFT/TPOT thresholds are operational references. These replays do not establish stationary stability, long-horizon reliability, correctness of generated answers, or predictive-control performance.

Use client success only for HTTP 200, a complete SSE stream, and finish reason stop/length. Server completion counters must also exclude error/abort finishes. Unknown usage is not inferred from text length or SSE event count. Fixed generation settings and answer hashes are input/output audit evidence, not semantic-quality evidence.

### Table D: configuration and cost identity

List historical calibration, prospective calibration/heldout, and serving separately: model/processor bytes, engine/container/overlay hashes, GPU type, CPU affinity and host load, E/PD counts, encoder concurrency, PD KV memory, chunk size, context limit, cache policy, and output length. Do not silently transfer a calibrated PD rate across different KV/chunk configurations.

Separate active-GPU time from allocated-GPU time. If four GPUs are reserved while calibration actively uses two, report both quantities and use the allocation cost for resource billing. Include startup, profiling, retries, preparation, and qualification consistently. Label any extrapolated exhaustive-search cost as projected rather than measured. CPU fit/planning time should be reported separately from GPU exposure.

## 5. Reviewer-response skeleton

These are anticipated concerns, not quotations from an actual review. Replace each heading with the reviewer's exact point when available. The response paragraphs describe proposed revisions: use their completed-action wording only after those edits have actually been made. Fill the evidence placeholders only from independently checked artifacts.

### R1. The allocation formula is simple and overlaps prior work

> We agree that balancing two fixed-capacity pools is not, by itself, a new allocation objective. We have narrowed the contribution to the auditable measurement and reuse of encoder demand, and now explicitly show equivalence to maximum-utilization screening under the fixed-rate two-pool restriction. The integer rule and intervals explain how rate uncertainty affects decisions. They are not presented as superiority over EAServe with identical inputs. We added this distinction in {{SECTION_LINES}}.

### R2. The ModServe baseline omits CPU work and is unfair

> We agree that the original wording conflated a released profiler with the complete serving system. ModServe's image manager includes CPU preprocessing; its standalone GPU profiler uses a narrower measurement boundary. We now distinguish these implementations, label our Qwen estimator adaptation, and include the 2×2 RF/quadratic × G/X comparison using shared training observations. We make no end-to-end superiority claim over full ModServe. The revised comparison and immutable source pointers appear in {{TABLE_SECTION_LINES}}.

### R3. A direct CPU-inclusive fit may already solve the problem

> The retained data support this concern. RF-X obtains 4.5443% MAPE and direct saturation fitting 5.2701%, versus 8.9322% for the frozen component estimator on the historical interpolation set. We now report these negative results prominently. We also state that the full model reduces exactly to its own X curve when X remains dominant. The remaining claim is interpretability and a testable structural prior, not guaranteed accuracy. The separate prospective study yields {{P0_SCOPED_FINDING}}, and we retain that finding whether favorable, unfavorable, or inconclusive.

### R4. Profiling budgets or train/test boundaries are unequal

> The prospective estimator comparison uses the same serial/backlog captures and anchor means for all estimators. Predictors and RF artifacts were frozen before heldout capture, with hashes {{FREEZE_IDENTITIES}}. We report shared exposure, fit cost, and any extra observations separately; direct saturation fitting uses the same measured captures. Historical baseline selection remains explicitly retrospective. {{VALIDATOR_REPORT}} records the eligibility and provenance checks.

### R5. The extrapolation argument is architectural speculation

> We now separate mechanism motivation from empirical validity. The tested encoder combines window and selected full-attention layers; this motivates, but does not guarantee, a quadratic wall-time model. The new points and image protocol were frozen before measurement. We report interpolation separately from extrapolation and retain resize, bottleneck, memory, or saturation failures. The validated outcome is {{P0_SCOPED_FINDING}}, limited to {{ACTUAL_CONFIGURATION_AND_SUPPORT}}.

### R6. Short overload waves cannot establish service performance

> We agree that the original short windows limit interpretation. We add paired long-wave static-allocation replays with common planned arrivals, input hashes, deployment-order balancing, and explicit warmup/drain. The independent pair is the statistical unit. {{P1_SCOPED_FINDING}} is a finite-window observation; it is not a long-term SLO or stationary-stability guarantee. All attempted pairs and failed/unfinished requests remain visible in {{TABLE_AND_ARTIFACT}}.

### R7. Failure censoring or delayed dispatch inflates goodput

> We now retain one terminal outcome for every planned request, report actual and planned dispatch times, and count primary-cohort failures, timeouts, unfinished and never-dispatched requests in violation accounting. We separately report throughput by completion timestamps and completion counts for the planned-arrival cohort. Unknown token usage and abnormal finish reasons cannot create successful compliant requests. The independent validator recomputes these quantities from the manifest and events rather than trusting the client summary: {{AUDIT_REFERENCE}}.

### R8. Repeated images might turn a cold test into a cache test

> The serving comparison binds transmitted image/payload hashes to stable request identities and uses request-scoped media keys consistently across E and PD. Cold qualification additionally requires actual server forward counts and processor/encoder-cache events; a client UUID alone is insufficient. The observed qualification is {{CACHE_FORWARD_AUDIT}}. If these checks fail, we label the result cache-qualified only to the observed extent and do not call it an all-cold encoding experiment.

### R9. Clarify analytical planning versus future controller integration

> The manuscript treats forecasts as supplied inputs and explicitly identifies dynamic switching and closed-loop handoff as future work. Our measured studies select static deployments from a frozen model and declared traffic features. The hysteresis result is analytical under its stated switching-cost assumptions. We preserve these distinctions and clarify the calibration-to-allocation heading in {{SECTION_LINES}} to avoid suggesting an online-controller evaluation.

### R10. Preserve the stated SLO and answer-quality boundaries

> The manuscript already distinguishes the highest tested compliant rungs from exact stationary boundaries, gives conditional queueing assumptions, and separates answer-quality qualification. We preserve those qualifications while adding {{OBSERVED_SLO_SCOPE}} for the new finite-window replays. New output-text disagreements are reported without assigning a quality direction; fixed output settings and unchanged weights are not comparative semantic-quality evidence.

### R11. No full comparison with EPD-Serve or other complete systems

> We have made this limitation explicit. The evaluated estimator adaptations run within one common engine and two-pool configuration. We did not reproduce EPD-Serve's full simulator/three-pool runtime, ModServe's full manager, or EAServe's coupled configuration search. We cite their broader capabilities and avoid attributing their costs or performance to our restricted adaptations. A full cross-system comparison remains outside the measured evidence.

### R12. Cost, scale, and generalization claims are overstated

> We separate measured timings from projected sweep costs, active from allocated GPU exposure, and arithmetic planning from calibration and deployment. The eight-GPU study checks the allocation law with supplied stage rates; it is not a transfer test of a calibrated encoder curve. Cross-model serial timing is likewise a separate endpoint. The revised cost/configuration tables and limited claim wording appear in {{SECTION_LINES}}; unresolved evidence gaps are labeled inconclusive.

## 6. Outcome-dependent wording rules, fixed before new results

- If components extrapolate more accurately, say so only for the frozen out-of-range points and qualified deployment. Retain historical interpolation losses and all comparator rows.
- If RF-X or direct saturation remains best, make that the accuracy conclusion. The component model can still be an interpretable audit model; do not invent an accuracy advantage.
- If no estimator qualifies because PD binds, the encoder does not saturate, or the processor changes the inputs, preserve measured demand where valid and label capacity interpretation inconclusive.
- If long-wave serving favors one split, attribute the observation to those static deployments and that frozen arrival process. It does not independently identify the best demand regressor or validate dynamic switching.
- If no complete eligible pair remains, show the attempt record and do not conduct paired superiority inference. Missing required evidence does not become a pass because some sub-windows look favorable.
- Use the governing acceptance issue and frozen artifact identities in the eventual evidence citation. This outline does not authorize a public PASS or supply a new acceptance threshold.

## 7. Replacement limitations paragraph

> The results are limited to the declared model, processor, engine overlays, CPU/GPU allocation, cache policy, and workload support. A bottleneck resource-load bound becomes an operational capacity estimate only when the corresponding lane is attained under backlog. The two-moment reduction requires a common dominant quadratic lane and the stated image-processing assumptions. The retained interpolation results favor CPU-inclusive RF and direct saturation fitting over our component estimator, so we do not claim uniform regression superiority. Our prior-work comparisons adapt estimators and objectives within a common runtime, rather than reproducing complete competing serving systems. The new serving experiments evaluate finite static replay windows; forecasting, dynamic switching, long-horizon tail guarantees, and comparative answer quality remain unvalidated. Changes in batching, memory provisioning, input distribution, or host contention may require new qualification or recalibration.
