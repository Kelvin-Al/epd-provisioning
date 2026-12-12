# E2/E3 prospective heldout CPU accounting

```text
python -B analysis/evaluate_heldout.py --stage e2|e3 \
  --campaign-root CLOSED_ROOT --code-root CLOSED_ROOT/code \
  --output FRESH_JSON_OUTSIDE_CLOSED_ROOT
```

The output parent must exist. Output is exclusive/fresh and outside both sealed capture and reconstructed CODE. The program does not import serving code, use a network, operate GPUs, fit a model, or glob for result files. Run it only after the operator has independently verified the closed archive and reconstructed the exact published CODE. `capture-inventory.json` is a captured consistency table, not hardware attestation or a signature.

`CLOSED_ROOT/source-identity.json` supplies `public_commit` and `freeze_sha256`; the source commit must agree with `submission-receipt.json` and the capture inventory. The exact `CODE/freeze.json` hash and every listed CODE SHA/size are verified. Every runtime leaf listed in the closed inventory, including unused logs and partial artifacts, is SHA/size-checked before scoring. Every consumed source is recorded in the output SHA map and rechecked before output. The evaluator's own SHA is separate, including when the post-capture caller executes a copy outside CODE.

The fixed plan is `CODE/plan/protocol.json`. Its `heldout_deployments` and `waves` define exactly twelve unique planned cells: E2 has B1/B4 × three splits × two workloads; E3 has B1 × three splits × two outputs × two loads. Expected report paths are always `profiles/{deployment.id}/{wave.id}.json`. The authoritative index is `closed-index/heldout-{len(calibration_deployments)+deployment_ordinal}.json`; its entries must have the exact expected file, SHA, B, workload, deployment, run, manifest and profile identities. If `profile-index.json` exists it is a consistency check, not a replacement for missing authoritative indexes. Unindexed but sealed reports remain visible as unqualified raw observations. There is no result-based choice between files.

Forecast bytes are bound by `forecast-frozen.json` and the captured publication ACK, source commit and source SHA map. ACKs here are captured declarations; independent publication/Git checking is an operator responsibility. Missing or abstaining forecasts do not remove cells or invent zero predictions. E2 uses `CODE/e2/prepared`; E3 uses the complete captured `runtime_inputs` tree and its `runtime-inputs-manifest.json`, frozen marker and publication ACK. Both use `CODE/plan/traffic-features.json` and `qualification/runtime.json`.

Each report is read as a source-bound artifact, not recomputed from network observations. Primary fixed-completion-window arithmetic is:

- E2: `[15,75)` of a90s fixed-C64 closed-loop wave, denominator60s.
- E3: `[20,100)` of a120s open-loop wave, denominator80s.
- Strict fixed-output successful SSE DONE count/rate fields are `completion_windows.primary.SSE_success_DONE_count` and `SSE_success_DONE_rps`; the source reducer also exposes a fixed-output count alias. Whole-window counts, primary offer-cohort latency and SLO observations are retained separately.

`raw_metrics` preserves counts, full/primary completion windows, latency populations, SLO reference, native-ready diagnostics, physical batch histograms and qualification. Unknowns remain null. Native/source `INCONCLUSIVE` does not erase known SSE/latency/SLO values. Source qualification, frozen-input identity, exact layout/model/revision/reducer identity and complete input protocol are required for qualified error columns. The historical sampled PD-waiting-zero interpretation is retained as a diagnostic and is not a new heldout stop or comparison gate. Open-loop unoffered planned arrivals are not a free reserved tail.

For each method, signed relative error is `(prediction-observed)/observed`. Observed zero preserves signed/absolute rps gaps and marks relative errors undefined. Missing predictions, missing observations and ABSTAIN are not accuracy failures with invented zero values. Per-method descriptive means report their own qualified-cell and positive-denominator counts; no request is treated as an independent deployment replicate.

E2 compares its frozen finite-response reference directly with the primary SSE rate. It does not claim the finite C64 wave proves a stationary capacity plateau. E3 additionally reports `min(frozen_reference, manifest.offered_rate_rps)` using the frozen Poisson rate, never a rate estimated from actual offers/completions. Uncapped reference gaps and load-capped response gaps have separate columns. A low offered load cannot establish a capacity winner, and the tool labels reference-above-arrival cases. All references retain the forecaster's conditional hybrid meaning, not Eq17, a strict joint capacity bound or an SLO-safe rate.

Full lane, same-information classic, worker-only, GPU-inverse and serial-inverse are read from the frozen forecast. Full/classic numerical identity is reported rather than presented as a new algorithmic advantage. `direct_calibration_response_polynomial` is compared only at1E:3PD as a same-layout finite-response diagnostic. It is not treated as encoder demand and has no multi-split recommendation or ranking accuracy.

Observed oracle groups are `(B, workload, load)`. All three split cells must be qualified and share exact frozen manifest, prepared/input inventory, token log, runtime/model/revision and reducer identities. Missing or incompatible splits leave the entire oracle unknown; observed subsets are not promoted to a complete oracle. Ties within1e-12 use1:3,2:2,3:1. The original frozen recommendation is compared with the observed SSE best/tied best; the tool does not select a new action from load-capped ties. Relative regret is `(best-achieved)/best`, undefined when best is zero. SLOs remain observations: no SLO selection accuracy is invented.

`python -B analysis/test_evaluate_heldout.py` executes synthetic closed snapshots only. Public source/CPU review must be performed by another reviewer: the evaluator author also authored the forecaster/reducer. The resulting scientific verdict remains `INCONCLUSIVE` regardless of error signs, source coverage or arithmetic completeness. No p-values, confidence intervals, gain bars, quality claims or new experimental rules are introduced.

For an independent real-reducer CPU seam check, `e2/test_reduce_profile.py:file_fixture(base)` returns fully synthetic file arguments for `e2/reduce_profile.py:analyze(args)` with a heldout90/[15,75) contract. `FileTests.token_log(base,args)` adds the explicit CPU feature log. The evaluator's row-level entry is `evaluate_cell(inputs,stage,plan,cell,index,final_index,forecast_row,forecast_ok,prepared_context,common_issues)`; `Inputs` reads only safe sealed/reconstructed files. `test_evaluate_heldout.py:Fixture` supplies a complete synthetic twelve-cell capture and frozen forecast. No real campaign data is needed for either path.
