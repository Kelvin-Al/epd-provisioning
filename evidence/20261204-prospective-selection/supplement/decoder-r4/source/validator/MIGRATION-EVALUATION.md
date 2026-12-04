# R3 migration-aware offline evaluation

`evaluate_selection_migrated.py` is an offline provenance adapter. It loads the unchanged, SHA-pinned `validator/evaluate_selection.py` and delegates every request/data qualification, utility, oracle, missing-data, ratio, regret, ABSTAIN and paired-block calculation to that legacy source. It imports no model or remote tool. Scientific conclusions remain INCONCLUSIVE until the campaign's complete evidence supports them.

Without both migration identity arguments, the adapter uses the legacy freeze checks unchanged. An old candidate ready record naming the R2 driver then fails against the R3 driver. With both published identities, only the candidate driver provenance may differ: source allocation 849407 and its original driver must match the exact approved common-only migration.

The adapter checks the fixed `RESULTS/resume-provenance/migration.json` and `migration-approved.json` against the supplied SHA256 values. The new approval must precede the fresh allocation and explicitly state that no original R2 approval was issued. The original candidate and ready bytes, every imported common leaf, protected scientific sources, original status/code identity, complete prepared inputs, policy and current R3 driver/helper are bound together. The new `candidate-reviewed.json` is exactly the R3 migration approval; no approval is written back to the old capture. The controller's approved-freeze/resume records must agree, including preservation of the already charged `(231 + 2004) * 4 / 3600` reserved GPU-hours, calculated from authoritative elapsed seconds rather than a rounded decimal literal. This is resource provenance, not a new performance threshold.

All-methods ready and approval still use the current R3 driver and the normal strict checks. A migration cannot excuse an old all-methods driver, changed scientific source, incomplete window, partial oracle, altered metric, missing usage or failed cleanup. The complete original source inventory is bound by the published migration/approval and retained archive; the adapter independently rehashes the actual imported leaves and original status/code-identity copies, without requiring a duplicate `resume-source` tree in the final result capture.

Create the post-capture index with the unchanged legacy `make-index` command. Then use the same evaluate arguments plus the two published migration identities:

```sh
python -B validator/evaluate_selection_migrated.py evaluate \
  --campaign-root CAPTURE_ROOT --index ANALYSIS/selection-index.json \
  --prepared CAPTURE_ROOT/prepared-v2 \
  --candidate CAPTURE_ROOT/results/candidate-freeze.json \
  --candidate-sha256 ORIGINAL_CANDIDATE_SHA \
  --all-methods CAPTURE_ROOT/results/all-methods-freeze.json \
  --all-methods-sha256 R3_ALL_METHODS_SHA \
  --policy FROZEN_CODE/plan/campaign-policy.json --policy-sha256 POLICY_SHA \
  --code-root FROZEN_CODE --code-manifest FROZEN_CODE/freeze-manifest.json \
  --code-manifest-sha256 R3_CODE_MANIFEST_SHA \
  --candidate-ready-sha256 ORIGINAL_READY_SHA \
  --candidate-reviewed-sha256 NEW_R3_MIGRATION_APPROVAL_SHA \
  --all-methods-ready-sha256 R3_ALL_METHODS_READY_SHA \
  --all-methods-reviewed-sha256 R3_ALL_METHODS_APPROVAL_SHA \
  --resume-manifest-sha256 PUBLISHED_MIGRATION_SHA \
  --resume-approval-sha256 NEW_R3_MIGRATION_APPROVAL_SHA \
  --output ANALYSIS/new-selection-evaluation.json
```

The frozen code manifest must include both the unchanged legacy evaluator and this new adapter. Existing outputs and writes inside captured deployment directories are rejected. Tests are local synthetic metadata and the existing synthetic 24-deployment/48-window fixture, not inference or evidence of actual runtime qualification:

```sh
python -B validator/test_evaluate_selection_migrated.py
```

The eight cases cover the exact prospective migration, old driver without migration, modified manifest, changed imported common bytes, old all-methods driver even with matching tokens, approval after the fresh allocation, invented R2 approval, and reset prior resource charges. The positive case keeps all 48 qualified synthetic windows and the original utility arithmetic.
