# Encoder batching ablation on four H800 GPUs

Authorized scope and gates: [issue #6](https://github.com/Kelvin-Al/epd-provisioning/issues/6).
This new evidence branch compares actual encoder batching with `max_num_seqs=1` and `4`.
The8GPU Qwen3.5-9B study, manuscript/LaTeX/PDF edits and old PR/evidence changes are excluded.
The source, inputs and validators are frozen before GPU measurement. A later calibration forecast is published before held-out execution.

## Fixed comparison

Qwen2.5-VL-3B-Instruct,1E:3PD on4H800,4 native media workers,8GiB KV per PD,512-token chunking,
context8192, one image/request, actual4096 visual tokens and8 generated output tokens.
Only the encoder sequence limit differs between B1/B4; B4 is a tested enabled-batching setting, not a claim about every library default.
The new observer records exact members of each native physical forward and preserves native grouping/model/scheduler semantics.
The previous one-request-per-forward audit cannot certify this experiment and is not reused as such.

There is one deterministic random RGB JPEG for calibration and one different fresh JPEG for each of two validation pairs.
The same image is cycled within its group using unique per-request EC UUIDs and cold encoder misses.
B1/B4 share the same image within a pair. This is a single-scale mechanism test, not image-distribution generalization or scale extrapolation.
E native timing is enabled and PD native timing is disabled in every arm; all rates describe this instrumented system.
32 allocated logical CPUs are recorded, with2 for clients and30 for servers/controller; physical-core exclusivity is not claimed.

## Frozen sequence and accounting

1. B1 calibration, then B4 calibration:12 warmups,24 serial requests,60s closed-loop backlog with64 client lanes.
2. Freeze per-arm resource-demand forecasts from calibration service spans, along with GPU-elapsed and serial-wall inverse diagnostics.
   Calibration completion rate is retained separately and never substituted for the demand predictor.
3. Persist/fsync the forecast, publish its exact bytes/hash to GitHub, then acknowledge that immutable commit to the waiting controller.
4. Four validation deployments in ABBA order: B1/pair1, B4/pair1, B4/pair2, B1/pair2.
   Each has12 warmups and a240s closed-loop window; primary interval is30â€“210s.

The actual batch-size call/image distributions are mandatory. A configuration flag or several single-item calls is insufficient:
B4 calibration and each B4 validation primary interval must include a successful physical forward with multiple distinct HTTP requests.
Shared X spans are counted once per worker batch. Media work sums thread-slot occupancy before dividing by the4-worker capacity.
GPU CUDA elapsed is counted once per physical forward and is not stacked on top of its enclosing X span or called device utilization.
Exact member/cache/input/output lineage, complete actually offered prefixes and all reserved unoffered tails are retained.

The encoder-limited interpretation additionally requires parseable primary role-metric coverage, sampled maximum PD waiting=0 and mean E waiting>0.
Missing conditions remain `INCONCLUSIVE`; rates, failures, batch mixtures and costs are never removed or retuned to obtain a positive result.
The demand model gives an audited-lane conditional ceiling. Omitted host/proxy/control demand, batching-mixture transfer and finite-window variation
may make it loose. No accuracy or gain threshold, universal capacity claim, production SLO improvement or paper-score guarantee is imposed.

## Resource and reproduction boundary

One planned90-minute allocation uses4GPUs, at most6 reservedGPU-hours; the grant cap is8 cumulative reservedGPU-hours including failures.
The hard stop is2026-12-05 20:00 Asia/Hong_Kong. The scheduler and running-job admission both enforce the absolute end and latest full start.
A failed submission/attempt is retained; its cost cannot be reset by creating another directory. Final accounting uses `sacct`.

The [protocol](plan/protocol.json), exact JPEGs/schedules, input inventory, shared observer, driver and validator are included.
The immutable `freeze.json` maps the new files before execution. Prior runtime source is an explicit read-only dependency with checked hashes,
not an unpinned installed package. Deployment requires the qualified container/model/captured native base in an authorized Slurm allocation.
Private connection details are injected at runtime and excluded from this branch.

CPU checks use Python plus the pinned source capture:

```sh
python -B patch/execution/test_resource_boundary.py -v
python -B -X utf8 patch/harness/test_batch_runtime.py --capture <PRIOR_SOURCE_CAPTURE>
python -B validator/test_batch_analysis.py -v
```

Scientific execution and results are pending at this pre-execution freeze. Source/fixture checks do not certify actual batching or performance.

This operator revision retains both prior startup/calibration failures and their measured costs. It changes only deployment port blocks and TCP availability probing; the observer, client, scientific timings and qualification gates remain unchanged. Earlier B1 serial24/backlog670 requests closed successfully, but the backlog PD condition was INCONCLUSIVE and the next deployment could not start. These data remain under the parent revision results; no threshold is relaxed and no favorable substitute is selected. Linux socket/AST fixtures passed8/8 with the declared source layout.
