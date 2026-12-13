# Conditional InternVL four-GPU runtime slice

Scientific verdict: **INCONCLUSIVE**. This is CPU-prepared integration, not a
runtime/probe result. No live probe or heldout outcomes were read. The central
operator owns admission, Slurm, whole-grant accounting, calendars, phase clocks,
forecast/input publication fences, capture and publication. This folder contains
no submission or network operator.

Place this complete folder at **CODE/runtime/**. Existing campaigns and the
frozen `iv25-probe-v1` remain unchanged. The source parents and exact hashes are
in `derivation.json`. The old client/wire are exact `d1538ea...`/frozen E3 bytes;
this is a new, separately source-frozen runtime.

## Central controller API

```python
import sys
sys.path.insert(0, str(code / "runtime"))
from runtime_api import install_and_qualify
runtime_record = install_and_qualify(root, code, plan, stop_epoch)
from pool import Pool, affinity_command
# Pool code_root must be code / "runtime", not the full CODE.
with Pool(deployment, root, code / "runtime", config_id, workload, plan["settings"],
          runtime_record["cpu_policy"], setup_deadline, arm_deadline,
          mode="on", role_modes={"encoder":"on", "pd":"off"},
          native_profile_roles={"encoder":"on", "pd":"off"},
          calibration_only=is_calibration, encoder_max_seqs=1) as pool:
    ...  # central warm/client/full-clock/drain logic, unchanged responsibility
    source_record = pool.source_qualification(code / "runtime/harness/client_v2.py",
                                               runtime_record)
```

`root` and `code` are absolute Paths; `stop_epoch` is the finite absolute UTC
execution stop, bounded by actual allocation/owner deadline. The callable writes
`root/qualification/runtime.json`, returning the dict plus `record_sha256`, as
the prior E3 interface did. It preserves `expected_native_model_source_sha256`,
CPU policy, runtime/hook/module manifest hashes and actual imported versions.
It verifies all32logical CPUs before restricting the controller/server parent to
30; clients use the separate2logical set through the supplied affinity helper.
Call it before the caller applies any smaller affinity mask. No exclusive
physical-core claim is made.

Required settings (no source/model auto-adaptation):

```json
{"model":"OpenGVLab/InternVL2_5-8B",
 "revision":"e9e4c0dc1db56bfab10458671519b7fa3dd29463",
 "kv_bytes":null,"chunk_tokens":4096,"max_model_len":8192,
 "mm_processor_kwargs":{},"pd_gpu_memory_utilization":0.85}
```

`plan.runtime` requires `package_manifest_sha256`, `model_manifest_sha256`,
`model_review_sha256`, `probe_attestation_sha256`; optional
`probe_attestation_file` defaults to `plan/iv25-probe-pass.json`, and a positive
finite `preflight_seconds` defaults to300. The entire preflight consumes actual
allocation time and must fit `stop_epoch`. It may fail early; no service window
is shortened or reference/threshold modified by this API.

Model metadata files are exactly `CODE/plan/iv25-model-manifest.json` and
`CODE/plan/iv25-static-review.json`, with the same21-file/16-source schemas as the
probe. `EPD_HF_CACHE` is standard HF_HOME; the model path is
`EPD_HF_CACHE/hub/models--OpenGVLab--InternVL2_5-8B/snapshots/<revision>`.
An explicit `IV_TRANSFER_MODEL_DIR` may name the same byte-pinned snapshot.
Bind it read-only. The server uses this local path with an explicit served-model
alias, BF16 and reviewed trust_remote_code; local file hashes establish revision,
not a network fetch. HF is offline and HF_MODULES_CACHE/HF_HOME are task-owned.

The host supplies `EPD_BASE_PACKAGE` (the exact merged5802-leaf native EPD package,
not17files/stock/already-patched runtime), `CUDA_VISIBLE_DEVICES`4allocated H800s,
`SLURM_JOB_ID`, and the actual32CPU affinity. The host freshly hashes the same
SIF and writes `root/container.sha256`. `root/allocation.json` uses
`job_id,gpu_count:4,CPU_count:32,allocation_started_utc,allocation_ends_utc`.
There is no old900s/oldcalendar or original campaign resource reset in this slice.
The central host still provides the PID-container watchdog and full cleanup.

## Probe PASS is a prerequisite

Before any new server is launched, the API verifies the externally pinned closed
probe attestation and the following copied raw reports:

- `CODE/plan/probe-audit.json`
- `CODE/plan/probe-controller-final.json`
- `CODE/plan/probe-deployment-status.json`

After the real probe closes, the central operator can create the record with:

```text
python -B CODE/runtime/probe_attestation.py --code CODE --job-id ACTUAL_PROBE_JOB \
  --source-commit PROBE_PUBLIC_COMMIT --output CODE/plan/iv25-probe-pass.json
```

It prints the SHA for `plan.runtime.probe_attestation_sha256`. It checks all six
T1/6/13 × output8/64 native mechanical witnesses, matching audit/controller hash,
1E1PD closure, allocated-GPU idle/reaping/cache removal, and exact frozen probe
source/package identity. Missing, incomplete or INCONCLUSIVE probe means no new
server. The record is only a mechanical prerequisite, not a new scientific PASS.
The main package inventory must be frozen after source/tests/reviews and before
dispatch; use `python -B freeze_package.py`, then externally pin its printed SHA.
Place peer reviews outside CODE/runtime after this inventory is frozen.

## Four-GPU Pool and client contracts

Only `e1m4/e2m4/e3m4` are accepted:1E3PD/2E2PD/3E1PD, each E media4 and B1.
Every command explicitly sets E maxseq1 or PD maxseq128. A once-per-worker
`internvl_scheduler_config.resolved_max_num_seqs` event reads the actual
GPUWorker.scheduler_config. `source_qualification` requires it for every role,
and returns `roles[*].resolved_max_num_seqs`. `deployment-config.json` carries
`pd_max_num_seqs:128`. Startup/dummy vision before ready is retained; actual
serving-time PD vision is rejected before feature extraction. Existing birth-bound
process ownership, actual queue/application/proxy drain, post-snapshot deadline
checks, full reaping/cache removal and allocated-GPU idle guards are retained.

Use `runtime/harness/client_v2.py` with the original CLI `run|run-profile
--inputs ROOT --manifest JSON --endpoint URL --output FRESH --deployment-id ID
--drain SECONDS --deadline-utc ISO --last-dispatch-utc ISO --cpu-affinity CPUS`.
The central controller passes each frozen manifest's actual duration/primary/load
and appropriate drain/deadline; this runtime does **not** impose the old30s on a
new stage's longer declared drain. `Pool.drain` takes the absolute monotonic
deadline supplied by the central controller and remains bounded by arm_deadline.

`harness/input_validation.validate_manifest(inputs,manifest,allowed_outputs=(8,64))`
reuses that exact client's image/entity/schedule/body SHA reconstruction, then
requires one inline source image, official IV model/fixed generation and no old
Qwen processor/thinking override. Requested V is expected-only; absent/positive
reachable256T is not native evidence. There is no rate/throughput/fit selection.

## Native/cold evidence schema

All light records retain `epd-selection-batching-v1`, role/instance/PID,
deployment/config/hash, monotonic clocks, canonical request/member identities.
The strict one-image proxy and actual PD API inspector are retained. All E
requests now emit already-computed `encoder_metadata.ec_transfer_params`
(including service, not only calibration). On every actual PD chat request,
`internvl_PD_received_metadata` records image_embeds-only declaration T/V;
`pd_prompt_metadata.visual_tokens` independently records actual native placeholders.

Every identified actual B1 E forward must produce the matching event:

```text
event: internvl_tensor_observed
forward_id/call_id, batch_id, members[...] # exact physical/source identity
actual_tile_counts: [T]
pixel_values_rows: T
raw_embedding_shape: [T,256,4096]
logical_image_count: 1
normalized.members: [{request_id,image_index,mm_hash,image_num_patches:T,
                      embedding_shape:[256*T,4096],native_placeholder_tokens:V}]
normalized.pixel_values_flat_rows: T
native_model_source_sha256: <source pin cached once per process>
```

T is actual `pixel_values_flat.shape[0]` under B1/one-original-image, never a
requested token field or GPU scalar conversion. Output shapes are actual projected
Tensor.shape and V comes from actual CPU placeholder metadata. No Tensor.cpu,
Tensor.item or Tensor.tolist occurs in these new request observers. Missing
identified tensor/FID proof remains INCONCLUSIVE; startup unbound rows are not
invented request members. The reducer must require every actual forward and keep
native API/E-ready/SSE endpoints distinct.

`internvl_cache_shape` records `operation:cache_save|cache_load,mm_hash,
tensor_shape:[V,4096],dtype:BF16,members/request_id when E-bound,device_type` from
the actual EC tensor's host metadata. Generic `cache_save/load/allocation/query`,
`cache_decision` cold miss/hit/resident and stat/inode/size witnesses remain.
No synchronous per-request embedding file header read or whole-file SHA remains.
The original EC transport's necessary tensor-to-CPU save/load is unchanged.
Per-seed retained header/file hashes belong in offline/calibration export once
per seed, not the main latency path. This light audit does not claim numerical
embedding byte equality per request or semantic answer quality.

All new method/family claims, fit/support/extrapolation rules and full-transfer
acceptance remain in the separately frozen protocol/validators. This source/CPU
runtime slice grants no GPU execution, no successful fit, no service gain or SLO
PASS, and does not alter any original Qwen gates or results.
