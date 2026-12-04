# Exploratory work-time transfer in twelve completed arms

This is a descriptive interpretation of two complete six-cell seed blocks. No p-value, validation refit, quality claim or universal inference is made.

Standalone20-sample mean Ã—R3: wall 72.269ms; thread CPU 72.277ms. Warmups excluded.

| Arm | E-ready primary rps | Isolated E-ready ms | Isolated SSE ms | A modeled bound rps | B modeled bound rps |
| --- | ---: | ---: | ---: | ---: | ---: |
| 9120401-N1 | 17.294444 | 93.726 | 286.785 | 18.407849 | 18.407849 |
| 9120401-N4 | 17.244444 | 93.684 | 284.454 | 18.407849 | 17.757411 |
| 9120401-P1 | 13.272222 | 150.817 | 348.042 | 11.205747 | 13.656004 |
| 9120401-P4 | 17.044444 | 152.350 | 346.289 | 18.407849 | 18.425422 |
| 9120401-X1 | 8.566667 | 153.353 | 352.479 | 7.899289 | 8.784915 |
| 9120401-X4 | 8.633333 | 153.178 | 347.004 | 7.899289 | 8.918104 |
| 9120402-N1 | 17.244444 | 94.226 | 287.369 | 18.407849 | 18.407849 |
| 9120402-N4 | 17.138889 | 94.205 | 286.498 | 18.407849 | 17.757411 |
| 9120402-P1 | 13.533333 | 149.346 | 342.232 | 11.205747 | 13.656004 |
| 9120402-P4 | 17.011111 | 150.590 | 349.089 | 18.407849 | 18.425422 |
| 9120402-X1 | 8.755556 | 153.891 | 351.933 | 7.899289 | 8.784915 |
| 9120402-X4 | 8.466667 | 156.086 | 349.825 | 7.899289 | 8.918104 |

Every A/B resource value above is a modeled necessary load constraint under the declared demand-transfer assumptions. It is not an unconditional attainable-throughput point forecast. Bound tightness and model discrepancy must remain distinct from point accuracy.

A must not be judged only through B's better-informed condition-matched profiles. The table and pool contrasts retain A's baseline-only transfer discrepancies. In particular, an observed rate above a modeled constraint signals a mismatch in the estimate/assumptions; it does not violate a physical capacity law.

| Arm | Primary R3 work operations | Mean wall ms/R3 | Mean thread CPU ms/R3 | Wall / (3Ã—unit mean) | CPU / (3Ã—unit mean) |
| --- | ---: | ---: | ---: | ---: | ---: |
| 9120401-P1 | 2388 | 59.296 | 56.335 | 0.8205 | 0.7794 |
| 9120401-P4 | 3067 | 65.023 | 60.432 | 0.8997 | 0.8361 |
| 9120401-X1 | 1541 | 57.993 | 57.994 | 0.8025 | 0.8024 |
| 9120401-X4 | 1555 | 57.177 | 57.179 | 0.7912 | 0.7911 |
| 9120402-P1 | 2436 | 58.088 | 55.271 | 0.8038 | 0.7647 |
| 9120402-P4 | 3062 | 64.798 | 60.299 | 0.8966 | 0.8343 |
| 9120402-X1 | 1576 | 55.584 | 55.587 | 0.7691 | 0.7691 |
| 9120402-X4 | 1524 | 59.148 | 59.147 | 0.8184 | 0.8183 |

These are auxiliary operations starting in[60,240), not a completion-throughput denominator or independent deployment repetitions. Queue wait is outside the CPU-work span. Isolated and full-service distributions/status counts remain in JSON. N has no auxiliary work, which does not mean no native CPU work.

The actual in-path R3 wall/thread-CPU durations test the standalone-unit scaling assumption. Any discrepancy is reported without attributing it to CPU frequency, caches or another unobserved cause. It need not uniquely explain every capacity-gap component; native-demand fitting, load transfer and hidden resources remain separate assumptions.

Within the complete blocks, isolated P/X elapsed values are compared separately from concurrent throughput. No predeclared equivalence margin exists, so this is a descriptive proximity observation. Increasing media-pool width changes P much more than X and leaves N nearly unchanged in this block; the two block-specific contrasts remain separate. The exact differences and both A/B modeled-bound responses are retained below.

- Seed9120401 N: observed pool response -0.050000rps (-0.289%); A modeled-bound difference +0.000000, B -0.650438rps.
- Seed9120401 P: observed pool response +3.772222rps (+28.422%); A modeled-bound difference +7.202101, B +4.769418rps.
- Seed9120401 X: observed pool response +0.066667rps (+0.778%); A modeled-bound difference +0.000000, B +0.133188rps.
- Seed9120402 N: observed pool response -0.105556rps (-0.612%); A modeled-bound difference +0.000000, B -0.650438rps.
- Seed9120402 P: observed pool response +3.477778rps (+25.698%); A modeled-bound difference +7.202101, B +4.769418rps.
- Seed9120402 X: observed pool response -0.288889rps (-3.299%); A modeled-bound difference +0.000000, B +0.133188rps.

A difference of two necessary constraints is not itself a bound on a difference of attainable capacities. B's fresh-case measurements do not validate A's baseline-only intervention transfer, and equivalent same-information trace algebra remains an equally informed explanation.

Both complete blocks remain the deployment-level evidence units; thousands of requests do not create thousands of independent repetitions. All admitted/terminal statuses, source hashes and readiness capabilities are retained; failed/missing observations are not silently dropped. The campaign and attainability conclusions remain INCONCLUSIVE.

No natural-study input, parameter or admission condition was changed from these outcomes. Its separate source/pixel dimension and unresolved H/proxy/PD/memory limits remain as preregistered.
