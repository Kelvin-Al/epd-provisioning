# Prospective recommendation rules and actual-profile reducers

This new code belongs to [issue4](https://github.com/Kelvin-Al/epd-provisioning/issues/4). It reads only explicitly named common/calibration artifacts. It does not discover validation directories, import old fit parameters, fit curves, execute a model, or connect remotely. Input policies are in `inputs/README-v2.md` and `inputs/phase-input-contract-v2.json`.

## Scientific meaning

For each workload, the supplied resource graph has native media pool, processor slot, logical E worker and nested GPU demand. E demand is measured from24 serial requests covering16 calibration entities; repeated measurements are averaged within entity, then16 entities receive equal weight. Interval unions occur within actual resource instances before summing; CUDA duration is not added again to its containing worker. Unbound native processor intervals are paired only by unique serial API/PID containment. Request aliases are matched with anchored canonical IDs and the known child/engine suffix grammar, never arbitrary substrings.

With known action metadata, the component rule's E-side constraint is `1000/max(Dmedia/m,Dprocessor,Dworker,Dgpu)` per replica. The same-information classical operational analysis independently reduces the same inequalities and is exactly equivalent. X-only uses `1000/Dworker`, deliberately omitting other E resources, while receiving the same PD reference and configuration metadata. Resource graph/action ownership is supplied from source inspection, not automatically discovered from an opaque system.

PD uses only the **fixed per-replica concurrency64 level**, all three baseline PD replicas simultaneously, within the20-second completion clock. Per-replica concurrency32 is retained as sensitivity and never substitutes for an unknown/unqualified64 level. The reference is the sum of three qualified SSE completion counts divided by60. Actual metadata-only cached-embedding replay, input/embedding/cache identities, no E calls during measurement, fixed output/usage, complete protocol/window/drain evidence and parseable metrics are required. Waiting0 or positive preemption are retained observations, not exclusion gates. Neither observed queueing nor fixed C64 proves maximum or stationary capacity. PD runtime is fixed per replica at8GiB KV,512-token chunks and context8192. Three versus two PD replicas consequently have24 versus16GiB total KV; this is not a pure-KV causal experiment.

The score `min(nE*E_constraint,nPD*PD_reference)` is a **conditional configuration-ranking heuristic**. Its PD term is empirical finite-C64 behavior, not a physical-capacity or necessary-bound proof. It is not an attainable-throughput/SLO point forecast. It assumes replica scaling, local pool changes and calibration-to-heldout demand transfer despite shared CPU/memory/H/JSON/network/PD scheduling effects. Missing qualifying PD or E information causes joint **ABSTAIN**, with raw coverage and reasons preserved. A qualified zero PD reference remains zero; when all configuration scores are zero the method explicitly abstains from action while retaining the zero ranking. A fixed `e1m1` diagnostic fallback after abstention is explicitly not a fabricated recommendation.

Numerical score ties within1e-12 use preference `e1m1,e1m4,e2m1,e2m4`, preserving unrounded score values. Each method freezes one recommendation per workload, reused across three blocks and two loads: there are two workload-specific recommendations, not six independently fitted predictions. The method does not guarantee pool4 benefit or different full/X recommendations. E timings are measured with E heavy instrumentation on/PD heavy off; headline service is all-heavy-off. Paired timing-on diagnostics may include both E and PD observers and must not be described as an isolated estimate of E-only calibration overhead.

The strong empirical baseline uses each of four configurations' calibration-only30-second low/high open-loop captures at the same frozen arrival rates and reference SLO. It ranks the arithmetic mean of the two fixed-window SSE SLO-goodput rates, with the same1e-12 numerical tie preference. Qualified zero goodput is retained. Unknown captures cause abstention, not favorable-point exclusion. All methods freeze before independent heldout scoring. Only two calibration-open captures, not heldout oracle performance, drive this baseline.

## Common A/B and the early rate-policy artifact

The common parent is `results/profiles/{workload}/common`. Fresh A (`A/`) is E-heavy-on/PD-heavy-off for resource serial24 and PD isolation; fresh B (`B/`) is all-heavy-off for cold backlog and two calibration-open windows. Earlier A/backlog data are auxiliary and do not select the arrival rate.

Within B, after `profile_backlog` ends:

```bash
python -B predictor/predict.py rate-from-backlog --run-dir <COMMON>/B/profile_backlog --prepared <PREPARED_V2> --workload <WORKLOAD> --output <COMMON>/B/profile_backlog/rate.json
python -B inputs/arrival_windows.py build --prepared <PREPARED_V2> --rates <COMMON>/B/profile_backlog/rate.json --workload <WORKLOAD>
```

This early artifact uses the immutable completed client journal's20-second successful SSE completion count to set arrival factors0.8/1.1. Its scope is an operational rate-policy derivation; final native/cache/source qualification is not pretended complete while B continues recording. After B's low/high captures, backend drain and cleanup, independent audit-v2 sidecars bind the final closed raw logs. The common reducer then replays the earlier rate exactly. Both workload schedules are finalized before candidate freeze and other-configuration probes.

## Actual common reduction

```bash
python -B predictor/reduce_common.py \
  --campaign-root <CAMPAIGN_ROOT> --deployment <COMMON> \
  --resource-deployment <COMMON>/A \
  --serial-dir <COMMON>/A/profile_serial --backlog-dir <COMMON>/B/profile_backlog \
  --serial-artifact-root <COMMON>/A --backlog-artifact-root <COMMON>/B \
  --serial-audit <SERIAL_AUDIT_V2_JSON> --backlog-audit <BACKLOG_AUDIT_V2_JSON> \
  --pd-profile <COMMON>/A/pd_isolation/pdprofile.json \
  --rate-file <COMMON>/B/profile_backlog/rate.json \
  --prepared <PREPARED_V2> --workload <WORKLOAD> --output <COMMON>/common-profile.json
```

Resource files are recursive `A/traces/encoder-1/*.jsonl` and `A/epd-profile/encoder-1/*.jsonl`. Inventory hashes also retain all role files and sidecar-bound artifacts. E source spans must be encoder instance1, mode on, config `e1m1`, with24 successful fixed-output serial requests, exact payload identities, one physical forward/image, zero auxiliary work, actual native CUDA duration and observed positive actualV≤1600. Same calibration entities must have consistent observed V; source pixel geometry is not used to fill missing tokens.

The sidecars are generated by `validator/selection_audit_v2.py --artifact-root <A_OR_B>`. They must have `qualified:true,capture_complete:true` and six true `qualification_checks`: actual_tokens, physical_forward, cold_cache, input_identity, source_runtime_identity, complete_capture. `source_sha256` must contain actual deployment-relative paths, including current phase `run.json/events.jsonl` and `source-qualification.json`; the reducer rehashes them. The auditor's reported VERSION and logical self-source SHA must match the version literal and actual source bytes of the sibling validator file in the controller-manifest-frozen code tree. This reads source metadata via AST rather than importing the independent metric implementation. Run/sidecar workload, phase, block0 and load IDs are matched; source qualification must bind the actual configuration and all role modes (A E-on/PD-off, B all-off). External input/code identities remain separately labelled. Old-shaped, unbound or stale sidecar claims do not qualify new data.

Normalized output includes `kind:common_baseline_profile,workload_id,baseline_config_id:e1m1,deployment_directory,static_input_manifest_sha256,calibration_entities_sha256,source_sha256,qualification,E,common_cold_backlog,PD_profile_file,PD_profile_sha256,common_rate_artifact_sha256`. It retains every serial sample and qualified/unknown reasons. A missing resource is not replaced with zero.

PD writer contract: `pdprofile.json` has `workload_id,calibration_entities_sha256,PD_runtime,levels,source_root_relative_to_common,source_sha256`. The source root is `A/pd_isolation`; source hashes bind all C32/C64 per-PD client run/events, actual returned encoder metadata, actual-cache-hash alias/seed-shape verification, seed file hashes and metrics/light-observation records. External code/prepared hashes are separate. Each level has `per_pd_concurrency,duration_s:20,instances[3],qualification`; instance fields are `pd_instance,completion_count,backlog_observed,input_tokens_verified,usage_known,preemptions,cache_queries,cache_hits`, with waiting/running/KV and actual-inflight distributions retained. Required level qualification booleans are capture_complete,all3_simultaneous,no_E_calls_during_measurement,no_PD_physical_forward,fixed_output_verified,load_protocol_verified,metrics_parseable,backend_drain_verified,cache_identity_verified,role_route_verified,window_verified. Backlog presence and zero preemption are not required. Missing source/identity/qualification retains abstention. Raw PD files are rehashed by the predictor, not trusted merely because their summary says qualified.

## Candidate freeze and explicit common-only index

An index contains `kind:common_baseline_only_index,profiles:[{workload_id,file,sha256},...]`, exactly one common profile per workload. `file` is relative to the campaign root. The loader never globs other configurations or validation results.

```bash
python -B inputs/arrival_windows.py finalize --prepared <PREPARED_V2>
python -B predictor/predict.py candidate --campaign-root <CAMPAIGN_ROOT> --index <COMMON_ONLY_INDEX> --prepared <PREPARED_V2> --output <CANDIDATE_FREEZE>
```

The command rehashes static and dynamic prepared inventories, common raw sources and PD sources; verifies both workload arrival-rate SHA bindings; and writes all three methods' statuses/rankings/recommendations, exact classic equivalence and diagnostic targets. All output files require fresh paths. This freeze occurs before the other six empirical calibration deployments. `predict.py rates` is a final two-profile replay utility; it is not the live per-workload bootstrap interface.

## Empirical calibration reduction and final all-method freeze

For each calibration-only configuration, including B of the common baseline:

```bash
python -B predictor/reduce_empirical.py --campaign-root <CAMPAIGN_ROOT> --deployment <CLOSED_ALL_OFF_DEPLOYMENT> --prepared <PREPARED_V2> --workload <WORKLOAD> --config-id <CONFIG> --low-dir <LOW30_RUN> --high-dir <HIGH30_RUN> --low-audit <LOW30_AUDIT_V2> --high-audit <HIGH30_AUDIT_V2> --output <CALIBRATION_GOODPUT_JSON>
```

This reducer requires physically distinct low/high captures and audits, matches both run/sidecar load identities, and binds the actual source-qualified configuration and all-off role modes. It replays per-request planned-offer TTFT and output-token-normalized TPOT, counts only qualified successful completions in[0,30), checks calibration entities/wire/fixed generation, retains all terminal outcomes, and binds independent sidecars/current raw sources. It does not use after-drain cohort completion counts as throughput or the client's goodput flag as the sole truth.

The empirical index has `kind:calibration_empirical_only_index` and eight `profiles[{workload_id,config_id,file,sha256}]`, relative to the campaign root.

```bash
python -B predictor/predict.py empirical --campaign-root <CAMPAIGN_ROOT> --index <CALIBRATION_EMPIRICAL_INDEX> --candidate <ALREADY_FROZEN_CANDIDATE> --output <ALL_METHODS_FREEZE>
```

This binds the earlier candidate freeze, all eight actual calibrated source summaries and their raw hashes. Only after this final freeze may heldout evaluation start. The heldout four-configuration oracle may score regret/ranking but may never replace recommendations or refit the rule.

## Cost, qualification and tests

`cost-report-schema.json` distinguishes global physical capture counted once, per-method consumed subcaptures, available information exposure and the same declared budget cap. Shared startup/warm/drain/cleanup and reserved idle/failure time remain visible. Pure empirical need not consume A's E/PD data just because it was available. Removing unneeded phases is hypothetical accounting unless a standalone procedure was actually executed; no minimal-cost advantage is presumed. Planned caps are not observed costs.

```bash
python -B -m unittest discover -s predictor -p 'test_*.py' -v
```

Twenty-nine synthetic CPU tests currently exercise same-information equivalence, PD-dependent ranking, fixed C64/no C32 substitution, PD source/KV/protocol unknown abstention, retained zero-waiting/positive-preemption observations, zero-reference no-action, raw/arrival-source tamper rejection, fixed completion clocks excluding drain, a stronger empirical method selecting a different configuration while retaining zero, raw serial/CUDA/token/ownership coverage, per-entity weighting, strict suffix matching and per-instance union. They also reject duplicate-load captures, wrong load/configuration/mode identities, old auditor versions and PD vision recomputation. Calibration metric tests cover planned-offer versus dispatch TTFT, fixed output/usage, finish errors, output-token versus chunk counts, coalescing,30-second boundary exclusion and retained timeout outcomes. They are not performance experiments or a campaign PASS. The four additional input tests use actual prepared-v2 images but synthetic arrival rates.
