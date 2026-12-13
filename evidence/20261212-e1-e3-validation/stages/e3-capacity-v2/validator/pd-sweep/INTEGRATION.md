# Prospective E3 PD sweep integration

Owner-directed CPU preparation under [Issue 7](https://github.com/Kelvin-Al/epd-provisioning/issues/7). Runtime and scientific status remain **INCONCLUSIVE**. Nothing here submits a job, changes the shared source tree or authorizes GPU use.

Copy these two new files into a freshly frozen candidate, retaining their names:

| Owned candidate | Future frozen location |
| --- | --- |
| `single_pd_profile_v2.py` | `code/e3/single_pd_profile_v2.py` |
| `pd_sweep_runner.py` | `code/e3/pd_sweep_runner.py` |

Replace the existing stage runner `pd_measurements` body with this delegation. Its arguments and returned `{'spec': ..., 'seed': <campaign-relative label>}` records remain compatible:

```python
def pd_measurements(common, root, code, inputs, pool, cpus, specs, stop, arm_end):
    sys.path.insert(0, str(code / 'e3'))
    from pd_sweep_runner import pd_measurements as sweep
    return sweep(common, root, code, inputs, pool, cpus, specs, stop, arm_end,
                 profile_fn=profile)
```

In `run_calibration`, import `single_pd_profile_v2 as pd`, so the post-Pool-close `pd.summarize` also uses the new helper. Existing `export_seeds`, `prepare_level`, `measure`, `deactivate`, `summarize` and `kv_metadata` interfaces remain available. `summarize` still emits `<seed parent>/pd-reference.json`. It requires closed deployment cleanup, actual producer identities, all six captures and their original backend drain receipts. Export or level execution failures stop; there is no later successful seed substitution, shortened level or lower-concurrency rescue.

During calibration-index construction, add:

```python
index['external_source_paths'] = {
    'helper': 'code/e3/single_pd_profile_v2.py',
}
```

Replace the original predictor `read_PD` definition with the definition in `read_PD_v2_snippet.py` and add its `import ast`. The snippet deliberately uses the original predictor namespace (`Sources`, `require`, `finite`, JSON/path/hash helpers and `external_code_paths`). It is not a separately importable predictor module. No other predictor change is supplied here.

The adapter preserves config/runtime/source inventory, seed-bank/wire/client/hook and exact helper hash bindings. It re-executes only five pure function ASTs from the already hash-verified new helper; it never imports serving code. It checks each of the six raw run clocks/statuses, journal statuses and typed full-length HTTP200/SSE-DONE successes, exact primary count/90 arithmetic, every third, original same-window drain and the complete selector object. Rehashing a wrong summary, shortened raw clock, failed run or shortened generation does not rescue qualification. The summary namespace is `schema_version=2`, `kind=single_PD_sweep_reference_v2`; the old C64/30-second reader deliberately rejects it.

## Fixed executable contract

Outputs are exactly 64 and 192. Each output measures C32, C64, C96, C128, C192 and C256, in that order. Every level has a full 120-second admission window, primary SSE completion window `[30,120)` with denominator 90, and at most 90 seconds **shared by client completion and backend drain**. The drain clock is exactly start+210 seconds, never a second 90-second allowance after client completion. A shortened clock, failed status, worker error, missing terminal or unverified drain cannot qualify.

The command for each prepared level is:

```text
python -B code/e3/single_pd_profile_v2.py measure \
  --deployment <owned-calibration-deployment> \
  --level-dir <owned-seed-bank>/level<declared-C> \
  --cpu-affinity <two-explicit-client-CPU-ids> \
  --deadline-utc <aware-owner-deadline>
```

`pd_sweep_runner` supplies this command under the existing affinity wrapper, a 215-second subprocess limit and 45-second deployment cleanup reserve. Before every level, the full 210-second clock plus five seconds of invocation slack must fit both the owner epoch stop and deployment monotonic stop. It validates the saved run before draining or advancing. A direct `measure` CLI invocation also rejects a failed or incomplete saved run instead of returning success.

Keep the existing PD server `--max-num-seqs 128` unchanged. C192/C256 are client closed-loop lanes and test queue backpressure; neither the helper nor the runner changes the server limit or claims 256 active sequences. Source-checked metrics, preemptions, waiting/running, failures and clone/cache lineage remain visible. Valid captured request failures reduce finite throughput and remain in status counts; they are not silently omitted and no zero-failure/SLO acceptance rule is introduced.

## Predeclared selector

`select_reference(levels)` is callable without files, model or runtime. It requires six ordered source-qualified rows and exact measured primary count/90 rates. Missing, malformed, unqualified or duplicate levels yield `ABSTAIN` with no primary rate. A measured zero remains zero; it is not imputed.

Only the terminal C128→C192 and C192→C256 steps establish a prospective plateau. Both must have absolute relative change at most 5% of the preceding positive rate. The primary rate is the minimum of those three measured rates; exact ties select the lowest C. Earlier candidate triples are recorded but cannot establish the terminal plateau. All five adjacent deltas and every monotonic drop are retained.

If all six levels qualify as captured evidence but the terminal plateau does not, the sole finite fallback is the measured C256 rate. `primary_qualification` and `plateau_qualification` remain `INCONCLUSIVE`; no maximum, C64 replacement or capacity claim is made. The predictor can carry that source-qualified finite fallback while preserving its explicit qualification and scientific `INCONCLUSIVE` status. A missing/unqualified level cannot use this fallback.

Each level reports three 30-second primary completion thirds `[30,60)`, `[60,90)`, `[90,120)`, their exact counts/rates and temporal drops. Whole-run 40-second completion thirds `[0,40)`, `[40,80)`, `[80,120)` are also reported. These are completion windows, not offered-cohort latency or SLO claims.

## Resource accounting and CPU checks

The twelve full levels reserve 1440 seconds of observation and up to 1080 seconds of shared drain: 2520 seconds before seed production, startup, invocation slack and cleanup. The per-level subprocess ceilings sum to 2580 seconds; add both declared seed-phase caps and all deployment startup/cleanup/idle/ACK costs to the future plan. At four allocated GPUs, 2580 seconds alone is 2.8667 GPU-hours. This is arithmetic, not a measured runtime or an admission decision; the parent must reconcile the complete actual ledger and full new reservation.

```text
python -B -X utf8 -m unittest test_pd_v2 -v
python -B -m ruff check single_pd_profile_v2.py pd_sweep_runner.py read_PD_v2_snippet.py test_pd_v2.py
```

Tests use synthetic data, fake transports/sessions, fake clocks and CPU-only source contexts. They are author tests, not an independent model or scientific review. No actual calibration, heldout outcome, parent evaluation, network, SSH, Git or GPU is used. The immutable helper used as the source baseline has SHA256 `c15155b2b73159642c1d353c99934826ada4fc87eb284ceda707abc7a6c18e0b`.
