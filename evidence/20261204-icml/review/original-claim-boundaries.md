# Original manuscript claim boundaries

Source: *Provision Before You Serve: Demand-Calibrated GPU Allocation for Disaggregated Multimodal LLM Serving*, the supplied 20-page manuscript. Page references use its printed page numbers. PDF SHA-256: `c0c5e8f2dfd75af3cecec99a2469dc684656a2892470e545425e7d2924515138`.

This note locates the manuscript's actual claims. Short quotations normalize only line wrapping and hyphenation. It does not report new experiments or supply a scientific acceptance verdict.

| Topic | Location and short original wording | Classification and fair interpretation |
| --- | --- | --- |
| Forecast | p2, §1: “forecast of incoming traffic”; p5, Algorithm 1 takes forecast logs as input | The forecast is a supplied planning input. The paper does not propose or empirically validate a forecasting model. Forecast robustness remains a deployment boundary; absence of a forecasting experiment is not failure to deliver a claimed forecaster. |
| Runtime-controller interface | p2, §1: “handed to a runtime controller as an informed target” | This describes a possible consumer of the computed split. It does not claim measured controller integration or online policy performance. |
| Hysteresis | p2, contribution 2: “we derive a switching-cost-amortized deadband”; p5, §3.5, Eq.(8); p14, Appendix A.2 | Hysteresis is a central **analytical** contribution. The paper derives a switching condition under its capacity, window and downtime model. It is not presented as an experimentally measured switching benefit. Assess the derivation, assumptions and novelty on those terms. |
| Dynamic switching | p11, §6: “live time-varying traces with dynamic switching”; also “closed-loop handoff” | Both appear in the limitations/future-work discussion. They are explicitly future systems directions. Their absence should not be treated as an unfulfilled central empirical claim. |
| Answer quality | p18, Appendix E: “production SLO and answer-quality qualification remain separate deployment checks” | The manuscript explicitly separates these checks from its saturation-throughput and queueing experiments. Quantified performance gains do not constitute a semantic-quality-preservation claim. New text disagreements can be described without assigning a quality direction. |
| Discrete SLO ladder | p9, §5.4: “rather than identifying exact continuous stationary SLO boundaries” | The paper already distinguishes highest tested compliant rungs from an exact stationary boundary. Preserve this credit; a review should not claim the distinction is absent. |
| Conditional TTFT analysis | p4, §3.4: “rather than general continuous-batching tail proofs”; Appendix A.4 | The inheritance result assumes suitable stage-tail bounds. Single-server formulas are presented as heuristics, not a general tail theorem for continuous batching. These are stated model conditions. |
| Meaning of “closed-loop” in evaluation | p7, §5.2: “Closed-loop calibration to allocation”; p8, Table 2 | The surrounding protocol uses a fixed-V trace and evaluates calibration-to-deployment selection. Clarifying the heading could avoid ambiguity, but the text does not establish a live forecast/controller experiment as its evaluated endpoint. |
| Direct CPU-inclusive baseline | p11, §6: “remains valuable future work” | The original paper acknowledges the missing matched-budget comparison. The new comparison remains materially relevant because it tests the additional value of component fitting; acknowledge the disclosure rather than asserting that the original paper claimed to have beaten this untested baseline. |

## Consequences for interpreting new evidence

Longer repeated four-GPU P1 replays strengthen the original short-wave replication and finite-window measurement evidence. They should be described as that addition. The original eight-GPU discussion already contains the discrete-rung caveat, and a revision should preserve it.

Quality, future dynamic control and exact stationary boundaries should not be added as new demonstrated capabilities. Conversely, their absence should not be used to penalize a manuscript that explicitly excludes them. Fixed generation settings, token budgets and performance observations remain separate from semantic answer evaluation.

The central questions for reassessment remain the incremental contribution and the value of component decomposition relative to strong CPU-inclusive estimators. Under a common dominant X lane, the full model's reduction to its own X curve and the matched-budget estimator results bear directly on those questions. Scope clarification should sharpen that assessment without introducing out-of-scope requirements.

The separate endpoints also deserve their stated credit: p6 and Appendix H evaluate serial-latency prediction after recalibration on another encoder; p7 §5.1 and p11 §6 identify the eight-GPU study as using independently saturated stage rates. New P0 and P1 studies should retain their distinct configurations and should not be combined into a claim that the new P0 fit directly drove P1 deployment.
