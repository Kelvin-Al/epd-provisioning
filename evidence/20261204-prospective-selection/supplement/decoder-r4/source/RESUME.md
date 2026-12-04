# R3: approved continuation of closed common calibration

R2 completed all four common A/B deployments and generated the candidate and ready artifacts before its20minute approval gate expired. No candidate approval token was issued in R2, no other-configuration empirical probe ran, and no heldout service outcome was observed. R3 imports those exact closed observations and predictions instead of rerunning calibration or changing a case according to its outcome.

Only the controller's continuity path and the new `harness/resume.py` are changed in this slice. Policy, prepared inputs, native/runtime instrumentation, client, auditor, predictor and rules remain byte-identical to R2. The migration-aware utility adapter is a separate reviewed addition; the legacy evaluator stays immutable.

Before allocating GPUs, generate the migration manifest from the closed captured root:

```sh
python -B revisions/r3/harness/resume.py \
  --source-root CLOSED_R2_CAPTURE_ROOT --code-root revisions/r3 \
  --source-archive-sha256 ORIGINAL_ARCHIVE_SHA --output RESUME_MANIFEST
```

The manifest binds all leaves under code/prepared/results/qualification/execution plus code identity, all imported common leaves, the old code/driver, original candidate/ready, complete prepared inputs, two common profiles and two baseline empirical summaries. Later-stage or old approval markers are refused. The archive SHA is the owner's externally verified provenance; the extracted consumed tree is independently hashed here.

The owner must independently audit, publish and approve this manifest **before the next allocation**. The new approval JSON requires:

```json
{
  "kind": "r3_common_resume_candidate_approval",
  "audit_verdict": "PASS",
  "resume_manifest_sha256": "<manifest>",
  "ready_sha256": "<original-ready>",
  "artifact_sha256": "<original-candidate>",
  "source_driver_sha256": "<original-r2-driver>",
  "resumed_driver_sha256": "<r3-driver>",
  "source_allocation_id": "<r2-allocation>",
  "approved_before_allocation": true,
  "approved_before_empirical": true,
  "approved_utc": "<explicit-offset-time>",
  "prior_reserved_gpu_hours_minimum": 2.4833333333333334,
  "forecast_public_commit": "<already-published-forecast-commit>"
}
```

The minimum charge is the authoritative sum `(231+2004)*4/3600`, including both previous task allocations. It cannot be reset at continuation. `forecast_public_commit` records public chronology; the operator remains responsible for independently verifying publication time.

The normal driver arguments remain required, with exactly four extra identity arguments:

```sh
--resume-manifest CODE/plan/resume-migration.json \
--resume-manifest-sha256 MANIFEST_SHA \
--resume-approval ROOT/resume-approval.json \
--resume-approval-sha256 APPROVAL_SHA
```

Transport the unchanged R2 capture to `ROOT/resume-source` and the unchanged complete prepared tree to `ROOT/prepared-v2`. Results must be new at `ROOT/results`. The resume manifest must itself be a leaf of the new code manifest. Fresh R3 source/model/runtime/SIF/hardware qualification remains mandatory. Model/source/software/patch identities and4 H800/32 logical2+30 policy must match; actual logical/device IDs may differ and no independent-hardware replication is claimed.

The controller copies original candidate and ready bytes into the new results, and copies the **new R3 approval** as `results/freezes/candidate-reviewed.json`. It never writes to the R2 source capture or invents an old token. `results/resume-provenance` retains migration/approval/original-status/code-identity bytes, while the new status explicitly identifies imported attempts and prior allocation charges.

The resumed scientific path skips all common measurements, input schedule generation, candidate refitting and candidate waiting. It seeds the two baseline empirical summaries, runs the fixed six remaining300second empirical deployments, freezes all methods and still requires the genuine new1200second all-methods gate before heldout execution. The mandatory24 headline plus six diagnostic deployments keep the original source/arrival/order/900second caps. Remaining profile work is capped at1920seconds; full remaining mandatory controller work is28980seconds. Actual grant/calendar/outer execution deadlines and postflight reserve still apply.

CPU checks: `python -B revisions/r3/harness/test_resume_r3.py` passes10 synthetic migration and actual-controller-flow tests. `python -B revisions/r3/harness/test_runtime_adapter_r2.py` reruns31 existing contracts/connector regression tests against R3 imports. The actual closed R2 source contract was checked locally without remote/GPU operations. R3 actual runtime and scientific outcomes remain INCONCLUSIVE.
