# Offline evaluation of frozen configuration choices

`evaluate_selection.py` reads explicitly supplied captured artifacts. It does not fit a model, create a network observer, call inference, or add an improvement threshold. The scientific verdict remains INCONCLUSIVE.

First index the closed, unsealed result tree. Use a new output file outside captured deployment directories:

```sh
python -B validator/evaluate_selection.py make-index \
  --campaign-root CAPTURE_ROOT --results-root CAPTURE_ROOT/RESULTS \
  --output analysis/selection-index.json
```

The expected layout is `RESULTS/validation/bBLOCK/WORKLOAD/CONFIG/low` and `high`, with `low-audit.json` and `high-audit.json` in each deployment directory. Diagnostics are not scanned as headline data. The index records all 48 planned windows and exact path/SHA maps for every leaf in the 24 deployment trees. Missing or partial attempts stay explicit; no missing slot receives a zero utility.

Then evaluate with the published frozen identities:

```sh
python -B validator/evaluate_selection.py evaluate \
  --campaign-root CAPTURE_ROOT --index analysis/selection-index.json \
  --prepared PREPARED_ROOT --candidate RESULTS/candidate-freeze.json \
  --candidate-sha256 CANDIDATE_SHA --all-methods RESULTS/all-methods-freeze.json \
  --all-methods-sha256 ALL_METHODS_SHA --policy plan/campaign-policy.json \
  --policy-sha256 POLICY_SHA --code-root FROZEN_CODE_ROOT \
  --code-manifest CODE_MANIFEST --code-manifest-sha256 CODE_MANIFEST_SHA \
  --candidate-ready-sha256 CANDIDATE_READY_SHA \
  --candidate-reviewed-sha256 CANDIDATE_REVIEWED_SHA \
  --all-methods-ready-sha256 ALL_METHODS_READY_SHA \
  --all-methods-reviewed-sha256 ALL_METHODS_REVIEWED_SHA \
  --output analysis/selection-evaluation.json
```

The four ready/reviewed files are read from `RESULTS/freezes/`; the controller's `RESULTS/status.json` must contain exactly matching approved-freeze records. Ready artifacts bind the prediction, policy and frozen driver source. These checks bind the supplied public pre-validation freeze identities; independent publication chronology remains an operator/reviewer responsibility.

The evaluator requires the current source-manifest-bound audit version and self SHA, all six qualification flags, unchanged full deployment leaf set, every audit-consumed raw hash, and exact heldout input/arrival manifests. It checks the actual configuration, four off-mode roles, role config hashes, model/runtime settings, completed task-owned cleanup, warm/low/high empty-backend observations, declared drain deadlines and the inclusive deployment cap. A deployment must start before its warm drain. Each low/high drain must follow that window's admission cutoff, client end and last terminal, before the next window or cleanup; a stale pre-window empty snapshot cannot qualify. It independently recounts goodput from compact client SSE milestones. The native token/forward/cache qualification is consumed from the separately approved upstream audit; it is not reimplemented here and is not claimed to be a cryptographic attestation.

Utility is the arithmetic mean of low/high primary `[60,240)` strict-SLO completion rates. A workload/block oracle exists only when all four configurations have both qualified windows. Otherwise every oracle-relative metric, including each load, is null while observed utilities remain visible. Ratios require a positive baseline, relative regret a positive oracle. ABSTAIN is preserved and never replaced by a diagnostic fallback or zero score. Three per-workload paired block effects and descriptive min/max are reported; no request-level replication or confidence interval is inferred. Full-window statistics, raw outcomes, missing/failed status and all source hashes remain available.

CPU tests: `python -B validator/test_evaluate_selection.py`. Synthetic fixtures cover the full 24-deployment/48-window grid, incomplete oracle, abstention, zero denominators, duplicate/unknown recommendations, raw leaf tampering, rehashed false PASS count, on-mode/cleanup/drain failures and frozen approval/source mismatch. They contain no actual experiment outcomes.
