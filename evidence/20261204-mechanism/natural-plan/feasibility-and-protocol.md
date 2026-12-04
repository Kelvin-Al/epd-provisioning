# Optional native frontend sensitivity: feasibility and strict stop conditions

Status: local design/CPU observations only, prepared without reading any main
validation outcomes. No remote, GPU, scheduler or natural service run was performed.
All original main code, inputs, models, predictions and parameters remain intact.

## Recommendation

**Do not run this as a promised native-media bottleneck or media-pool speedup.**
The local measurements instead suggest a credible risk that resizing in the serial
multimodal processor dominates decoding. The scientifically useful narrower question
is whether a fixed visual-token workload can develop a native frontend/processor
constraint as source pixels increase, and whether media-pool parallelism is then an
ineffective action. This could add natural non-X diagnostic evidence, but only if
actual processor ownership and completion coverage make that interpretation possible.

The narrow resource-ownership study is conditionally worth doing; it is **NOT_RUN**
unless source/capture observability and the complete budget/calendar conditions
below are satisfied. Missing H must remain unknown, so it cannot establish a unique
global bottleneck. If actual processor ownership cannot be observed, or a complete
global causal diagnosis is required despite missing H, do not spend the allocation
to force that explanation. The absence of a pool speedup is not, by itself, proof
that the processor is binding. Admission never depends on favorable profile values
or the main validation outcomes.

This is a separately labeled exploratory appendix. It does not replace or interrupt
the main12 arms, establish a new model's superiority, or manufacture evidence for a
production optimization. Same-trace operational-demand analysis is allowed the
same information and may be equivalent to the component interpretation.

## Local CPU evidence, not a SuperPOD prediction

`local_cpu_observations.json` records complete sample vectors and image hashes.
The environment was local Windows, Python3.14.6, Pillow12.3.0. No host identity was
recorded. Each native-decode proxy has two warmups and eight timed samples; the
existing exact probe has five timed samples. Values below are median wall times.

| Source | JPEG bytes | JSON proxy bytes | Native PIL decode proxy | Existing decode+RGB-copy+tobytes+SHA probe | PIL BICUBIC resize to1344 proxy |
| --- | ---: | ---: | ---: | ---: | ---: |
| 1344² solid RGB | 28,852 | 38,635 | 1.92ms | 7.07ms | 0.67ms |
| 5600² solid RGB | 490,628 | 654,335 | 32.04ms | 130.29ms | 85.77ms |
| 5600² coarse-color blocks | 553,411 | 738,047 | 30.87ms | 132.13ms | 85.94ms |

A separate CPU reference follows the source-level main iid-RGB/JPEG85 generator
family at1344²: 1,366,209 JPEG bytes, native-decode proxy9.09ms and exact probe14.03ms
(`local_iid_reference.json`). It is a generator-family reference, not a claimed
fresh rebuild of the main input manifest.

The distinction between native and probe work is material. The inspected
`ImageMediaIO.load_bytes` loads the image and converts modes as needed. For an
already-RGB JPEG, the local native proxy reuses that RGB object. The existing probe
also copies RGB, materializes all RGB bytes and hashes them. **130ms cannot be used
as native-media demand**. The natural service cases contain no such auxiliary work.

Local native-only decoding of16 tasks with pool1 versus4 gave31.2 versus69.4 tasks/s
for5600² solid RGB. This establishes some local decoder concurrency, not encoder or
service capacity. Local stdlib JSON/base64 proxy medians were0.27/0.68ms for the
solid case; actual async HTTP/proxy/Pydantic/pybase64 costs are not measured here.

The PIL resize probe is not the actual Qwen processor implementation. Nevertheless,
its large cost warns against assuming the decoder becomes dominant. Local CPU and
library versions differ from the GPU host. The public native X value of about54ms
is from another host/configuration; comparing it directly with these local times
cannot establish a bottleneck or a quantitative throughput forecast.

## Source-qualified interpretation and remaining unknowns

The captured actual source has the native data-URL path submitted to
`connector.global_thread_pool`; its advertised capacity is controlled by
`VLLM_MEDIA_LOADING_THREAD_COUNT`. The image-loading path includes decode and RGB
mode handling. `BaseRenderer._process_multimodal` has a native `processor` span;
the inspected renderer's MM executor is serial. High source resolution can increase
both media loading and processor resizing/materialization costs while visual-token
count stays fixed. Thus the old V-only calibration is not assumed to transfer.

The updated, actually pinned client is
`2ab947aef3df1815f0415536a8333309091b7198c430a3b35a32229dfd8df8cc`.
Its image URL is URL-only; it does **not** insert per-image min/max-pixel overrides.
An earlier warning based on a previously read version does not apply to this
source. No private generator was used as the current implementation contract.

The proposed source is5600×5600=31,360,000 pixels. Native decoded-budget accounting
is four bytes/pixel, or125,440,000 bytes per live image, before additional processor
buffers.32 outstanding images could retain about4.0GB at one frontend; E and PD
may both preprocess images, so total host use can be substantially larger. Check
actual image limits, decoded budgets, host memory and pressure. Do not silently
raise limits, change concurrency or accept memory-thrashing runs.

H before the instrumented encoder API, proxy work, PD frontend work, CPU sharing,
GIL behavior and memory bandwidth may be unmodeled. Full end-to-end completion
conservation, source-qualified stage coverage and actual media/processor ownership
are prerequisites for interpretation. A large measured processor span alone is not
proof that every other constraint is slack.

## Predeclared independent experiment, if admitted

All four arms use N: no auxiliary CPU work, the same instrumentation, one encoder
and three PD GPUs, fixed output8/ignore-EOS/temperature0, closed-loop concurrency32,
and unchanged PD settings from the main experiment. Only the encoder's native media
pool varies1 versus4. No frozen main file is edited. A separate launcher must record
its effective commands/source and apply the same new processing bounds to all four
arms; it is a new configuration, not the old configuration under another name.

Input choice is now locked to **5600² solid RGB JPEG85/4:2:0**, not coarse blocks.
Freeze a small cohort of four5600² solid-color JPEGs, baseline encoding,
before any new GPU observation. Suggested colors are(96,128,160), (112,144,160),
(144,112,160), (160,128,96). Their purpose is compressibility, not image semantics.
Freeze every original byte hash, decoded-RGB hash, prompt, model/runtime/generation
identity and payload hash. The local solid fixture is a feasibility candidate, not
a complete prepared runtime cohort. No size, entropy or pool count may be selected
again from native throughput or from the main validation outcomes.

Set new global processor `min_pixels=max_pixels=1,806,336` (=1344²=2304×28²),
separately from source-image metadata5600². The current URL-only client can consume
such a new independent manifest. Actual trace visual tokens must be2304; do not
infer tokens from source pixels or CLI text. On a mismatch, stop the optional
experiment as qualification failure; do not tune until it works and call that the
same frozen test. Preserve model-input identity and one real forward/image.

Use block seeds10120401 and10120402, with paired arms sharing the exact cyclic
cohort order and generation parameters. The seed is a deployment/workload-order
block, not a quality sample. The predeclared arm order is:

1. seed10120401, pool1;
2. seed10120401, pool4;
3. seed10120402, pool4;
4. seed10120402, pool1.

Each arm is a fresh deployment. The main input/cohort is not rebuilt or overwritten.
Fresh request-scoped media UUIDs are required; verify actual native loading,
processor execution, CPU/EC cache decisions and one successful physical image
forward. Bytes reused across requests are not proof of cold preprocessing.

Each arm gets startup/warmup8 plus24 isolated requests within one aggregate120-second
setup allowance, then180 seconds of closed-loop service. Primary fixed interval
is[30,150), denominator120 seconds; report full180 seconds, all statuses, dispatch
lag, unknown usage, separate E-ready
and SSE completions, isolated native-ready/API-return/SSE elapsed, queues, resource
ownership and memory/CPU pressure. Drain is at most30 seconds and is not the
completion-rate denominator. Cleanup is at most30 seconds, making each arm at most
360 seconds. Keep all incomplete/failed/not-run arms.

Before all four service arms, acquire one fixed-V short profile for each of the two
pool cells and freeze both condition-matched resource vectors/bounds. The proposed
common exposure is24 strict-serial requests and a fixed20-second bounded-backlog
capture. Each calibration cell has a150-second hard cap including startup, all
measurements, drain and cleanup; this is not an extra120-second startup allowance.
If the fixed captures cannot complete, preserve the attempt and mark subsequent
optional work NOT_RUN rather than reduce samples, resize the input or tune pool
settings. Native profile magnitudes/signs do not select whether to run service.

No new predictor is fitted to service outcomes. Use fixed-point resource-demand
plugins, same-information classic trace-demand algebra (equality permitted), and
simple-X as a partial bound. The shared20-second completion observation may also be
reported as an empirical direct-capacity reference; no regression at a single V is
invented. These are new, condition-matched calibrations. Main Freeze A/B V-curves
do not transfer zero-shot to this new source-pixel/configuration dimension. If all
cell predictions cannot be frozen before service within budget, the four-arm plan
is NOT_RUN. Do not invent a post-hoc forecast from the service trace.

## Observability acceptance before committing the group

- Confirm current source/module origins and exact processing policy; qualify actual
  V2304 on all requests, correct roles and fixed PD settings. Confirm no N auxiliary
  `cpu_work` events. No encoder batching change is permitted.
- Require complete service-E native-ready conservation and current-capture-bound
  independent consistency audit, following the repaired v2 contract. Concurrent
  native-ready counts remain aggregate; isolated pairing uses unique API containment.
- Verify actual `processor` spans are captured on their real serial instance and
  that full-cohort processor-call counts/owned-interval coverage can be reconciled
  with the completed E flow. Do not fabricate concurrent per-request associations.
- Report media-pool per-instance interval unions, effective overlap and queue
  waiting separately from processor ownership, worker/GPU occupancy and scheduler
  waiting. Pool1→4 does not mean four independent CPU cores or guaranteed4× scaling.
- H/proxy/PD/memory effects may remain unobserved. Retain those unknowns and an
  unresolved possible-bottleneck set; report a measured processor constraint and
  conditioned bound, not a proven unique processor cause. If actual processor
  coverage is unavailable, or this limited claim would have no scientific value,
  choose **NOT_RUN** before profiles. A null pool response alone is uninterpretable.

These are source/capture/interpretability qualifications, not new performance win
thresholds. Zero or negative pool response is retained and may be consistent with
a processor constraint; it is not discarded. No SLO, quality, production-gain,
universal model, unique trace-formula or long-term guarantee follows.

## Hard budget and deterministic admission

The optional group may use one separate allocation of at most45 minutes on4 GPUs,
at most3 reserved GPU-hours. It must never run in parallel with the main allocation.
All original12 planned main arms, their actual attempts, and task-owned teardown
must already be terminal. A budget fallback that leaves original primary arms
unrun is a reason to prioritize the main work, not a reason to run this appendix.

Before submission and again at actual allocation start:

```text
charged = sum(all new-grant terminal allocations' allocated_GPU_count * ElapsedRaw / 3600)
require authoritative sacct final rows and no other active/new reservation
require main12 completion/teardown, no remaining required main work
require charged + 3.0 <= 12.0 reserved GPU-hours
require actual allocation start no later than09:10UTC
require the full45-minute group fits before the effective hard stop
require source/input/observability/protocol freeze complete
otherwise record NOT_RUN, without inspecting scientific outcomes
```

The root's latest trigger is stricter than merely40 minutes remaining: actual
allocation start must be no later than09:10UTC (17:10 Hong Kong). The design does
not shrink windows or omit a seed to fit a late start. A45-minute allocation then
ends by09:55UTC, before the09:58UTC cleanup hard stop. Honor an earlier active
dispatch deadline if applicable. A queued allocation that starts too late must
decline science immediately and clean up; charged reservation time still counts.

Worst-case45-minute allocation ledger:

| Phase | Upper allowance |
| --- | ---: |
| Requalify source/inputs/host capacity and actual-token policy | 3min |
| Two fixed-V calibration cells, all-inclusive150s hard cap each | 5min |
| Freeze both resource predictions and independent review/publication | 5min |
| Four arms, each setup+isolated120s + service180s + drain30s + cleanup30s | 24min |
| Final task-owned cleanup, assigned-GPU idle check and accounting | 3min |
| Fixed phase ledger | 40min |
| Additional allocation margin; cannot change windows/sample sizes | 5min |
| Allocation ceiling | 45min =3GPUh |

No extra calibration waves, retries, added jobs or favorable-arm reruns fit this
ledger. Admission is all-or-none for the complete four-arm plan, based solely on
source/observability and final cost/calendar. A forced interruption preserves every
attempt and marks subsequent arms NOT_RUN. Never infer available budget from GPU
busy time, requested walltime alone or a still-running main job.

## Decision to carry forward

The strongest current evidence is the CPU accounting warning: the redundant SHA
probe costs roughly four times the native RGB decode proxy for the large solid
image, while a resize proxy is slower than decoding. This makes a forced “native
media bottleneck” headline scientifically fragile. The narrower natural processor/
fixed-V sensitivity question is worth considering in a future fully observed
configuration, but this appendix should remain NOT_RUN unless the main task finishes
early, all accounting/coverage conditions are met, and the small new evidence gain
justifies3GPUh. Leaving it unrun is preferable to weakening the main evidence chain.
