# Fair comparisons for encoder demand and GPU provisioning

The most useful comparison isolates the measured resource boundary from the regression family. The retained historical data support CPU-inclusive encoder demand estimation over GPU-only timing. They do not establish that the mechanism-guided regression is more accurate than a strong CPU-inclusive estimator. The historical negative results below must remain part of the evidence package.

## ModServe measurement and implementation boundaries

The inspected public snapshot is [Azure/ModServe at c7a3e9ac](https://github.com/Azure/ModServe/tree/c7a3e9ac116b735b14bfaeaf575ee048b4c02c23). Its [encoder profiler](https://github.com/Azure/ModServe/blob/c7a3e9ac116b735b14bfaeaf575ee048b4c02c23/src/lmm_serving/profiler/profile_encoder.py#L28) creates GPU-resident random tensors, performs two warmups, and measures forward execution with CUDA events. It reports the median latency. Its [StageModel](https://github.com/Azure/ModServe/blob/c7a3e9ac116b735b14bfaeaf575ee048b4c02c23/src/lmm_serving/profiler/model.py#L6) fits a 300-tree random forest with seed zero using parallelism, batch size, and load unit as features.

The complete serving implementation has a broader boundary. The [image node manager](https://github.com/Azure/ModServe/blob/c7a3e9ac116b735b14bfaeaf575ee048b4c02c23/src/lmm_serving/modserve/components/image_node_manager.py#L283) decodes and preprocesses images on the CPU, records preprocessing time separately, and then times encoder execution. Describing the entire ModServe system as GPU-only would therefore be inaccurate. The [paper](https://arxiv.org/html/2502.00937v3#S4.SS1) also describes reusable stage profiles across load, batch size, and parallelism.

This snapshot's image manager [accepts Llama and InternVL architectures](https://github.com/Azure/ModServe/blob/c7a3e9ac116b735b14bfaeaf575ee048b4c02c23/src/lmm_serving/modserve/components/image_node_manager.py#L83), and rejects a Qwen model identifier. Its [vLLM build script](https://github.com/Azure/ModServe/blob/c7a3e9ac116b735b14bfaeaf575ee048b4c02c23/llm-backend/build_vllm.sh#L5) uses a different patched backend. An estimator adaptation on Qwen is a useful comparison, but it is not a reproduction of full ModServe serving performance.

## Estimator comparison with a shared measurement budget

Use the same calibration anchors, image bytes, repetition counts, and GPU exposure for these four estimators:

| Estimator | Target | Regression |
| --- | --- | --- |
| RF G | Mean normalized GPU-active milliseconds | Pinned ModServe StageModel, 300 trees, seed zero |
| Quadratic G | Same GPU-active target | Unweighted degree-two least squares |
| RF X | Mean normalized CPU-inclusive worker milliseconds | Same pinned StageModel |
| Quadratic X | Same worker target | Unweighted degree-two least squares |

Add the frozen full resource-lane model and a direct saturation-demand estimator fitted to `1000 / measured_encoder_requests_per_second`. The latter uses the same calibration captures and must count all profiling time in its budget.

The RF adaptation fixes parallelism and batch to one, sets load unit to the merged visual token count, and replaces the original median GPU-latency target with the common mean service-demand target. Name it an adapted estimator. For a fixed traffic distribution, predict demand per request and calculate `mu_E = 1000 / mean(predicted_demand_ms)`. Do not optimize ModServe's `max_capacity` over the request-size grid: selecting a favorable request size would change the tested workload. Feed all rate estimators to the same integer allocation rule.

## Retained historical comparison

`offline_estimator_compare.py` consumes the historical frozen model and held-out validation file, checks their byte binding, and fits the new regressors only to the eleven retained calibration anchors. The six held-out token counts are 100, 1156, 2500, 3844, 5476, and 7396. All lie inside the calibration range. The full outputs, input hashes, and software versions are in [historical_estimator_comparison.json](historical_estimator_comparison.json).

| Estimator | Encoder-rate MAE in requests/s | MAPE |
| --- | ---: | ---: |
| Frozen resource components | 2.7601 | 8.9322% |
| Quadratic G | 10.8548 | 43.4669% |
| RF G | 8.1626 | 36.1753% |
| Quadratic X | 2.6786 | 8.8214% |
| RF X | 1.1190 | 4.5443% |
| Direct saturation demand | 1.5824 | 5.2701% |
| Frozen X alone | 2.7601 | 8.9322% |

These are retrospective CPU analyses, not new GPU measurements. Each held-out anchor averages its two saturation windows before scoring. Paired bootstrap intervals resample six anchors, with 10,000 draws and seed 327. The RF-X minus component MAE interval is `[-4.3631, -0.0619]` requests/s. The baseline selection is retrospective and several comparisons are present, so this interval is exploratory rather than a confirmatory superiority test. The direct-saturation interval is `[-4.3177, 0.9800]` requests/s.

The observations favor the narrower conclusion that including the worker's non-GPU occupancy matters. RF-X has the lowest interpolation error in this retained set. The data do not justify presenting the mechanism-guided curve as uniformly more accurate than RF or direct saturation fitting.

Run the analysis with NumPy and scikit-learn installed:

```bash
python offline_estimator_compare.py \
  --frozen-model <COMPONENT_FROZEN_JSON> \
  --validation <COMPONENT_VALIDATION_JSON> \
  --output <NEW_COMPARISON_JSON>
```

The unchanged RF model and its MIT license are retained under `third_party/modserve/`. `sources.json` records immutable source revisions, file identities, and line pointers.

## Conditions for equivalence with a single worker curve

If the same worker lane X dominates every request in a workload, the frozen full model reduces exactly to its frozen X curve. In the historical comparison, their maximum absolute predicted-rate difference is zero. Measuring the other lanes still identifies the validity of that reduction; it does not independently improve predictions when the same X curve remains binding.

An unrestricted quadratic regression directly fitted to X is a different estimator from the actual mechanism-guided implementation. The latter fits a quadratic GPU interval G and an affine CPU wrapper `c = X - G`, then adds them, sharing the attention curvature. Without active affine nonnegativity constraints, let P1 and P2 be the affine and quadratic least-squares projections. Then

```text
X_shared = P2 G + P1 c
X_direct = P2 G + P2 c
X_direct - X_shared = (P2 - P1) c
```

The two regressions agree when the CPU wrapper is exactly affine on the fitted samples, or otherwise has no residual quadratic component. When an affine nonnegativity constraint binds, replace `P1 c` with that constrained fit; the unconstrained projection identity alone is insufficient. This is a testable regularization distinction, and its benefit should be measured rather than assumed.

## EPD Serve and EAServe allocation comparisons

The [EPD-Serve paper](https://arxiv.org/html/2501.05460v4#S3.SS2.SSS3) describes simulator-based configuration optimization. In the inspected [public snapshot](https://github.com/vbdi/epdserve/tree/9b111f710dfb4724072b603d626a1e4dad93ef1f), [ResourceAllocatorSimulator](https://github.com/vbdi/epdserve/blob/9b111f710dfb4724072b603d626a1e4dad93ef1f/epdserve/resource_allocation.py#L304) imports `simulator.simulate_dist`, but the 188-file tree contains no simulator module. That code also enumerates an eight-GPU three-pool configuration space. This snapshot alone does not support a claim that the original offline optimizer was executed. Its queue-based runtime rule can be adapted, provided the E/P/D-to-E/PD mapping and role-switching cost are declared.

[EAServe](https://arxiv.org/html/2609.31551v1#S3.SS1) profiles stage capacity, screens allocations by maximum utilization, and refines coupled configurations with TPE. Restrict that screening rule to two independent pools with fixed positive rates:

```text
score(e) = max(lambda / (e * mu_E), lambda / ((N-e) * mu_PD))
         = lambda / min(e * mu_E, (N-e) * mu_PD)
```

For a fixed positive arrival rate, minimizing this score and maximizing the paper's bottleneck capacity select the same integer allocations. This equivalence supports an EAServe-inspired screening baseline; it cannot establish superiority of the allocation formula when both methods receive identical rates. Compare the cost and accuracy of obtaining those rates instead. The full EAServe runtime also searches batch and offload parameters outside this restricted comparison.

[TriInfer](https://proceedings.mlsys.org/paper_files/paper/2026/hash/f068c65585985c25c17f221390774ec7-Abstract-Conference.html) is another relevant hybrid EPD system for related-work positioning. Its architectural objective differs from this fixed two-pool estimator comparison.

## Suggested contribution wording

“We provide an auditable measurement and provisioning procedure for fixed-budget E/PD serving. The procedure separates GPU execution from CPU-inclusive worker occupancy and distinguishes single-request elapsed time from concurrent service demand. Under a declared dominant-lane regime, a quadratic demand model reduces encoder workload characterization to two visual-token moments. A closed-form integer allocator and explicit uncertainty intervals translate calibrated rates into deployment choices. The resulting estimator exposes an accuracy–interpretability trade-off: in the retained interpolation study, a CPU-inclusive random forest is more accurate, while the mechanism-guided curve supports compact arithmetic and a separately tested extrapolation hypothesis.”

New results should retain this distinction, preserve negative baselines, and report any verified extrapolation result only for the model, processor, workload, and resource configuration actually tested.
