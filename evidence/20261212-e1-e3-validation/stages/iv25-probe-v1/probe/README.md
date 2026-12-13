# InternVL2.5-8B stage0: isolated two-GPU mechanical probe

Research verdict remains **INCONCLUSIVE**. CPU preparation is not a runtime
qualification. Only the central operator may allocate/launch/publish this package.
No original E1/E2/E3 or non-Qwen preparation file is edited.

## Fixed scope

- `OpenGVLab/InternVL2_5-8B` at immutable revision
  `e9e4c0dc1db56bfab10458671519b7fa3dd29463`: InternViT plus InternLM2, hidden4096.
- One encoder and one PD, each one allocated H800;16logical CPUs partitioned
  into2client/14server. Encoder media pool4, encoder_max_seqs1, eager execution;
  selection/native E observers on, PD native timing off. This is instrumented
  correctness work, not observer-off performance.
- Native448/patch14/downsample0.5/min1/max12+thumbnail, `mm_processor_kwargs={}`.
  Three frozen image witnesses yield expected T1/6/13; native actual counts remain
  unknown until the probe audit. **T tiles remain one original image/request.**
- Six serial requests: T1/output8, T1/output64, T6/output8, T6/output64,
  T13/output8, T13/output64. Fixed prompt, ignore_eos, typed streaming usage/DONE,
  unique request-scoped EC UUIDs. No retries, fitting, rates, SLO or answer-quality
  assessment. No single-PD throughput/seed-clone reference is claimed.
- Context8192, chunk4096, PDmaxseq128, noasync, BF16 and automatic PD KV at0.85;
  no explicit KV-byte cap. Actual startup budget/cache-token literals are retained
  as startup values, never peak memory use.

## Runtime requirements supplied by the central operator

Use the exact prior SIF SHA
`9f6352cf8220b8caafa06c48dd88e649d9fb11112dcf7e1837e0f16dc22e4cb0`.
The host hashes the SIF freshly and exclusively writes `ROOT/container.sha256`.
The SIF itself need not be mounted as a readable file inside the container.

`EPD_BASE_PACKAGE` must be the old **full merged native EPD vllm tree**,5802leaves
(17regular overrides plus container-target symlinks), not just17source files,
stock vLLM, or an already selection-patched runtime. Host-broken symlinks such as
`__init__.py` are normal only when they resolve to exact source inside the SIF.
Every leaf and the captured source bytes are verified before a NEW overlay is
created below the fresh probe output. No base package is modified or constructed.

The model directory must be the exact21-file snapshot: four BF16 shards, index,
tokenizer.model and reviewed JSON/Python files, all with external SHA/byte pins.
Standard HF snapshot symlinks may only point into that same repository's blobs.
Bind the model snapshot read-only. Both roles run by **local snapshot path** with
explicit served-model-name; `--revision` is retained but the local byte inventory,
not a network fetch or API alias, establishes revision identity. Both roles use
trust_remote_code only after an exact static-review record; HF offline flags and
a fresh owned HF_MODULES_CACHE are mandatory. No install/download fallback exists.
Actual loaded custom-module hashes and native parser/model origins are audited.

The source review record has `{schema_version,model,rev,audit_verdict:'PASS',
reviewed_files:[{file,sha256,bytes}],allow_trust_remote_code:true,
unresolved_blockers:[]}` and covers every model `.py` and `.json` row. This review
is static, separate from actual tokenizer/model execution.

The host writes `ROOT/allocation.json` with `{job_id,gpu_count:2,CPU_count:16,
allocation_started_utc,allocation_ends_utc,time_limit_seconds:900}` from the actual
Slurm allocation. The controller checks job ID, visible2H800, actual16CPU affinity,
timezone-aware interval and explicit deadline. Use ISO UTC such as
`2026-12-13T10:15:00Z`, never a naïve timestamp. All started work/failures remain.

## Central launch interface

Stage this directory as `CODE`, separately from a fresh per-allocation `ROOT`.
Before dispatch, review source/tests and freeze by running `python -B
freeze_package.py`; externally pin the printed package-manifest SHA. No code or
new review files may be added inside CODE afterward. Package outputs must be
outside CODE. The existing model/source reviews and central resource ledger still
govern admission; there is no sbatch/SSH implementation here.

Inside the same container, preserve allocated CUDA_VISIBLE_DEVICES/SLURM_JOB_ID
and16CPU affinity; use the central host's PID-namespace/container teardown and
allocation watchdog. Bind CODE and model read-only, ROOT writable. Set:

The central Slurm request is one node/one task, two H800s,16logical CPUs,96GiB
host memory and00:15:00 (use the already qualified local partition/account syntax).
No four-GPU resource default or old campaign calendar is reused. The central
operator must reconcile the cumulative grant and own the pending/timeout policy.

```text
IV_STAGE0_ROOT=<fresh parent containing allocation.json and container.sha256>
IV_STAGE0_CODE=<this frozen package>
IV_STAGE0_PACKAGE_SHA=<external package-manifest SHA>
IV_STAGE0_MODEL_DIR=<exact read-only snapshot>
IV_STAGE0_MODEL_MANIFEST=<21-file manifest>
IV_STAGE0_MODEL_MANIFEST_SHA=<external manifest SHA>
IV_STAGE0_MODEL_REVIEW=<static review JSON>
IV_STAGE0_MODEL_REVIEW_SHA=<external review SHA>
EPD_BASE_PACKAGE=<qualified merged native vllm>
IV_STAGE0_DEADLINE_UTC=<at or before actual allocation end/owner stop>
bash CODE/run_inside.sh
```

`run_inside.sh` invokes the explicit `iv_probe.py` CLI; `python -B iv_probe.py
--help` lists identical parameters. It never submits/cancels/resubmits a job.
The fixed request sequence is generated from source-pinned input images and
canonical wire code before any network dispatch. The central run is bounded by
900s/2GPUs (at most0.5reservedGPUh), not a completion promise: preflight<=150s,
parallel startup<=480s, serial client<=120s plus bounded backend drain30s, owned
cleanup<=60s plus final30s external kill reserve. Caps share the actual allocation
deadline; slow phases fail/retain evidence instead of truncating a scientific
window or expanding a budget.

## Audit and evidence

The strict proxy requires actual producer `image_num_patches` metadata and rejects
raw fallback/NO_REWRITE. Actual PD API requests are checked as image_embeds; native
producer/consumer placeholder V is separately observed. Actual vision tensor
tile rows and projected shape `(T,256,4096)` share the exact physical forward ID
and one-image members. Saved/loaded BF16 embedding shapes and whole-file SHA must
agree. These extra conversions/file hashes are deliberate stage0 overhead.

All6requests must close with fixed output/usage/DONE, cold encoder forwards,
unique source hashes, matching producer metadata/nativeV/cache tensors, no PD
vision in the request epoch, correct actual module/CPU/role identity, two empty
backend observations, task-owned birth-bound cleanup and allocated-GPU idle.
Unknown/missing evidence is INCONCLUSIVE. `audit.json` may give a narrow mechanical
`probe_verdict:PASS`; **scientific_verdict remains INCONCLUSIVE**. It does not grant
model quality, throughput, capacity, SLO, family generalization or readiness for
the proposed full non-Qwen campaign.

The parent controller always retains `controller-final.json`; partial attempts,
client journals, role logs/traces, module resolution, source manifests and cleanup
records remain below ROOT/probe. Capture these after closure. Do not capture model
weights or treat startup KV budget as measured peak use. No evidence publication
or old PR/LaTeX change is performed by this package.
