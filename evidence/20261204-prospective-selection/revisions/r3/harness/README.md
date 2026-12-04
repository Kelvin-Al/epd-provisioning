# Prospective four-configuration controller

This new source belongs to accepted issue4. It never submits or cancels a job. An owner-controlled launcher supplies fresh allocation metadata, the prior-resource ledger, code/policy/input hashes and grant limits. Older evidence/source roots remain read-only. All scientific execution is still unqualified until the actual allocation passes the source, container, model, module-resolution and per-phase evidence checks.

The implementation copies the previously reviewed PID-birth ownership helper and source/environment collector into this campaign. `runtime_adapter.py` verifies17 captured native overrides,13 original SIF modules and5 newly captured actual SIF modules; it also verifies all5802 leaves of the read-only native base. It writes a new runtime overlay containing8 explicitly guarded and compiled patches. No old runtime is edited. The absent `inputs/data.py` is recorded as absent rather than guessed.

## Entry contracts

Run qualification before restricting the controller's original32-logical-CPU affinity. Only the owner may execute it in an authorized allocation:

```bash
python -B code/harness/qualification.py prepare \
  --root "$TASK" --code-root "$TASK/code" --epd-source "$EPD_SOURCE" \
  --base-package "$EPD_MECHANISM_ROOT/runtime/native/vllm" \
  --code-manifest "$TASK/code-manifest.json" --code-manifest-sha256 "$CODE_SHA" \
  --container-sha256-file "$TASK/qualification/container-sha256.txt"
```

The fresh capability report is `qualification/preflight/runtime.json`; the new package is `runtime/selection/vllm`. The executing container must set `PYTHONPATH` to `runtime/selection` plus `code/harness`, with `PYTHONDONTWRITEBYTECODE=1`. All model/checkpoint/container identities are checked against captured source qualification. The `EPD_MECHANISM_ROOT` native package is read-only. `EPD_PRIOR_ROOT` need not be repointed.

Before any profile, the code inventory also pins `code/input-identities/profile-schedules-manifest.json`. Its bytes must match the prepared profile inventory, its source-input hash must match the static input pin, and all12 initial warm/serial/backlog leaves are rehashed. After candidate freeze, the complete dynamic arrival inventory is pinned for every following deployment, including empirical calibration.

```bash
python -B code/harness/driver.py \
  --root "$TASK" --code-root "$TASK/code" --prepared "$TASK/prepared-v2" \
  --output "$TASK/results" --authority "$TASK/code/plan/authority.json" \
  --policy "$TASK/code/plan/campaign-policy.json" --policy-sha256 "$POLICY_SHA" \
  --allocation "$TASK/qualification/allocation.json" --allocation-id "$JOB_ID" \
  --prior-ledger "$TASK/qualification/prior-resource-ledger.json" \
  --runtime-qualification "$TASK/qualification/preflight/runtime.json" \
  --code-manifest "$TASK/code-manifest.json" --code-manifest-sha256 "$CODE_SHA" \
  --input-manifest-sha256 "$STATIC_INPUT_SHA" \
  --deadline-utc "$GPU_HARDSTOP" --last-dispatch-utc "$LAST_DISPATCH" \
  --execution-deadline-utc "$DRIVER_STOP_BEFORE_POSTFLIGHT" \
  --last-full-start-utc "$LATEST_FULL_START" --max-gpu-hours 40 --max-wall-seconds 36000
```

The allocation record requires `job_id,state:RUNNING,gpu_count:4,cpu_count:32,start_utc,end_utc,source_qualification_passed:true`. The authoritative prior ledger requires `cap_reserved_gpu_hours,charged_reserved_gpu_hours,remaining_reserved_gpu_hours,all_prior_allocations_terminal:true`. These records contain actual UTC times and cumulative prior charges including failures. Allocation length is an upper cap, not an exact-equality/minimum test. The complete remaining mandatory profile/deployment caps must fit; reserve may shrink. The separate explicit execution deadline must be no later than the actual resource deadline and is used by every controller admission/review/arm bound; the outer launcher reserves postflight time outside it. Calendar and resource values are explicit arguments checked against the accepted issue-scoped authority. No old deadline is compiled into the controller.

## Prospective stages and directory layout

Common source data are `results/profiles/{workload}/common/A` and `B`. A is E-heavy-on/PD-heavy-off with serial24, auxiliary coldbacklog20 and two PD isolation levels; B is fresh all-heavy-off with coldbacklog20 and two30s calibration-open windows. The rate artifact is created immediately after each workload's B backlog, then that workload's schedules are built while B remains deployed. Final audits run only after each deployment closes, so no stale growing-log hash is used in a freeze.

Common A/B are at most570/390seconds, with16minutes inclusive per workload. Global profile work is bounded by64minutes; candidate review wait pauses this scientific-profile stopwatch and is charged to the separately bounded review reserve. Other six empirical deployments are at most300seconds each. Source/input checks rerun before each deployment. No unknown resource is filled with zero.

The first gate is `results/freezes/candidate-ready.json`. The owner must write `candidate-reviewed.json` containing `audit_verdict:PASS,ready_sha256,artifact_sha256`, all matching current files. Only then may other configurations' empirical calibration start. The second gate is analogous `all-methods-ready.json`/`all-methods-reviewed.json`, required before heldout execution. Each wait is at most20minutes and additionally preserves all mandatory following deployment caps and cleanup time. Review PASS approves identity/completeness, never a scientific win. Prediction files and complete arrival inventories remain hash-pinned afterward.

All24 headline slots and six prediction-selected timing-on diagnostics follow `plan/campaign-policy.json` exactly. Block2 places the diagnostic before its matching headline; blocks1/3 place it after. The order is deterministic and not fully position-balanced. A model abstention selects only the explicitly labelled baseline diagnostic fallback. Main and diagnostic deployments get fresh stores, while two windows of a deployment share servers but use distinct request/UUID namespaces and require observed backend emptiness between them. Unattempted slots are NOT_RUN; attempted failures and all costs remain.

## Timing, CPU and teardown

Each headline/diagnostic deployment has a900second inclusive cap. Complete300second arrivals are measured from the client-recorded start; body reading/base64/hash preparation is outside that clock but inside the deployment cap. The controller never gives the whole process a misleading330second timeout. It reserves both full windows, two shared30second client/backend drains and60second owned cleanup. If preparation consumes the remaining allowance, the client refuses to start a shortened scientific window.

Servers/proxy/controller use30 of the original32 allocated logical IDs; clients use the other2 through an exec affinity wrapper. Effective sets are recorded. This makes no physical-core exclusivity claim. Minimum observation retains per-role request identity, actual V from CPU placeholder metadata, actual physical forward calls/items, EC decisions/save/load/file-stat metadata, API/worker/media/processor pending counters, proxy byte/lifecycle counts and allocated-logical-CPU OS counters. Headline off mode adds no CUDA timing event or synchronization. Detailed native timings are enabled only for A's E side and the separately selected diagnostics. No complete H/shared-CPU resource model or native-ready coverage is claimed off mode.

Backend drains require all four roles' parseable running/waiting queues to be zero, tracked API/media/processor/Python worker counts empty and proxy calls empty, twice. They share the client's existing30second deadline; cancellation does not restart a fresh drain allowance. These are observed application-quiescence checks, not fabricated CUDA-ready timestamps. Teardown signals only currently birth-matched owned process groups, checks all assigned GPUs empty, stops the metrics collector, and removes only that deployment's EC directory in a bounded child. Any forced command interruption, missing quiescence or incomplete cleanup stops following work.

## PD reference

`pd_profile.py` exports the deterministic first serial occurrence of every one of16 calibration entities. Actual E-returned metadata, native V, source EC key, safetensors header/shape and source file SHA must agree. The actual frozen proxy rewrite helper is extracted by AST; raw-image fallback is rejected. Source anchors are retained outside the deletable EC store.

Each metadata-only PD request has a unique frozen-formula UUID. The actual frontend's rendered `mm_hashes` and CPU placeholder count are checked before engine submission; no LoRA is allowed because the inspected engine source then preserves the actual hash as the EC identifier. A task-owned actual-hash route hardlinks the corresponding verified seed into the connector's expected filename. SHA is checked once per seed/process, not over every headline embedding. Per-request inode/size, actual query/load and non-residency evidence bind the replay. Clone/route cost is included in this finite calibration procedure.

Three PD replicas run simultaneously with configured per-replica closed-loop lanes32 and64 for20seconds, followed by shared30second drains.64 is primary;32 cannot substitute. Waiting0, a lower observed in-flight peak or positive preemption are reported, not performance exclusion gates. The source-configured load protocol, complete window/terminal accounting, actual metadata/hash/cache/role evidence, parseable per-role metrics and verified drain are qualification requirements. Missing evidence causes ABSTAIN. The empirical per-GPU reference is not stationary/maximum physical capacity and its transfer to mixed cold headline execution remains an explicit assumption.

## Local checks

```bash
python -B -m unittest discover -s harness -p test_selection_harness.py -v
```

These tests use actual captured source contexts plus synthetic metadata/metrics/process snapshots. They exercise source patch compilation, exact aliases, actual-hash hardlink routing and unknown-hash rejection, CPU-only token metadata, delayed SSE lifecycle closure, cancellation with still-running media, PID reuse, drain incompleteness, both actual command layouts/KV/MM flags, deterministic order and cumulative resource admission. No GPU, model inference, remote service or Slurm call is made. Linux process/GPU/runtime qualification is still required in the owner's actual allocation.
