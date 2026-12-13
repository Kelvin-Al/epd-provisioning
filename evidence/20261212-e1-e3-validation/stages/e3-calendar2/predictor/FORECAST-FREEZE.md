# CPU-only prospective forecast freeze

`freeze_forecast.py` requires NumPy. It imports no serving runtime and performs no network, model or GPU operation. It reads only the supplied calibration index, its source inventories, frozen inputs, CPU expected-token log, and explicitly named runtime descriptor. It never searches a validation result directory. Scientific status stays `INCONCLUSIVE`.

```text
python -B predictor/freeze_forecast.py --stage e2|e3 \
  --campaign-root RUNROOT --calibration-index INDEX.json \
  --prepared INPUTROOT --token-log TRAFFIC.json --output FRESH.json
```

All inputs and output must be within `RUNROOT`. Output must be fresh and outside the code/input tree. No file is overwritten. Malformed, missing or mismatched evidence produces an explicit abstention; unknown demand/reference is not zero. A failed input graph cannot produce materializable positive rates.

The index has the following shape (paths are campaign-root relative):

```json
{
  "stage": "e2",
  "source_roots": {"code": "code", "runtime_identity": "qualification"},
  "runtime_descriptor": {"file": "qualification/runtime.json", "sha256": "<sha256>"},
  "profiles": [{
    "B": "B1", "anchor_V": 1, "deployment_dir": "E2/calibration/B1",
    "serial_file": "profiles/B1/V1/serial.json", "serial_sha256": "<sha256>",
    "backlog_file": "profiles/B1/V1/backlog.json", "backlog_sha256": "<sha256>"
  }],
  "PD_profiles": [{
    "B": "shared", "applies_to_B": ["B1", "B4"],
    "workload_id": "mixed_resolution_o8", "output_tokens": 8,
    "deployment_dir": "E2/calibration/B1",
    "file": "E2/calibration/B1/pd_isolation/mixed_resolution_o8/o8/pd-reference.json",
    "sha256": "<sha256>"
  }]
}
```

E2 requires exactly B1/B4 × V={1,100,1600,4096,7744}; E3 requires B1 × V={64,256,1024,4096,16384}. Each needs both serial/backlog reports. Profile SHA may alternatively be supplied as `sha256:{serial:...,backlog:...}` or in each `serial_file/backlog_file:{file,sha256}`. `deployment_dir` is mandatory, never guessed from the report parent. `B:"shared"` or explicit `applies_to_B` declares a common preselected PD reference (E2 requires explicit B scope; E3 has only B1); duplicate references for the same B/workload/output are rejected rather than selected by performance.

Reducer source labels resolve as follows: `deployment/` against the entry's deployment; `prepared/` against `--prepared`; `code/` against index `source_roots.code`; `runtime_identity/` against index `source_roots.runtime_identity`; `token_identity/` against the token-log parent. Every resulting source must be a safe regular file inside the campaign root and match its recorded SHA/size. Deployment/runtime nested inventories forbid heldout/validation/result outcome scopes before reading. Frozen code may include static prepared heldout input templates; external PD helper/client sources must remain Python files inside the code root, never a live result directory. Sources are rehashed again before the output is sealed. The reducer's own `analysis_source_sha256` must match actual `code/e2/reduce_profile.py` (override only through explicit `reducer_source_relative_to_code`).

PD `source_sha256` is deployment-relative. `external_source_sha256` labels resolve to `code/e3/single_pd_profile.py` and `code/patch/harness/{client_v2,wire_v2,runtime_hook}.py`. An explicit `external_source_paths` map can bind another reviewed layout; missing/unmapped labels abstain. The actual deployment config and source-qualification SHA chain is verified. E and PD settings must agree. Runtime descriptor is independently SHA-bound and must carry `audit_verdict` or `verdict` equal to `PASS`.

The prepared static inventory and every listed file/image are rehashed. The CPU processor feature log must match the static inventory, entity file, and every image/body SHA. Expected V remains CPU metadata, never native evidence. Each calibration report must separately demonstrate the same homogeneous actual native V and bind this exact token log. E3 uses the original static inventory here, before any dynamic arrivals have been materialized.

For each B, equal-weight five-anchor least squares uses backlog capacity-normalized M/P affine forms and backlog X/G quadratic forms. Serial API latency has its own quadratic diagnostic. The scale is 4096; both scaled `(a,b,c)` and raw `(a,b,c)` for `a+bV+cV²` are emitted. No degree selection, clipping, coefficient constraint, outcome-based point dropping or refitting occurs. Nonpositive target predictions or support violations abstain. M is already pool-normalized by the reducer and is not divided by pool width again.

Target expectations use every frozen heldout catalogue entity occurrence with equal weight, including repeated image hashes. The complete resource reference is `1000/max(E[M],E[P],E[X])`, not a sum or `E[max(M,P,X)]`. Worker-only, GPU-inverse and serial-inverse diagnostics remain separate. Same-information classic uses the same source resource demands and is numerically identical; this is disclosed rather than treated as an independent algorithmic victory. X−G is a non-CUDA residual, not a CPU measurement. H/C/R absent from the supplied qualified graph are not asserted to have zero demand.

The predeclared `direct_calibration_response_polynomial` independently fits quadratic1000/primary calibration SSE rate from the same five B-specific backlog captures ([5,35)/30s). All five rates must be finite and positive; a zero/missing rate abstains only this baseline, with no anchor dropping. Its target moment prediction is a finite1E3PD same-layout response diagnostic. It is not identified E capacity, uses no nE scaling, and abstains on configuration ranking; generation/distribution transfer remains unvalidated.

The single-PD reference uses only qualified primary C64 count/20 seconds in [10,30) of a fixed30s closed-loop run. All0..30s work/errors remain in qualification; the first10s fill/warm phase cannot supply primary completions. The top/level window contract and actual level64 run cutoff/start/drain clocks are checked: cutoff=start+30s, drain_deadline=start+60s. C32, queue depth, preemption, warm phase and maxima cannot rescue or replace it. Zero valid counts remain zero and yield no positive joint action. The hybrid enumerates 1:3, 2:2, 3:1 and scores `min(nE*E_reference,nPD*PD_reference)`, with ties within 1e-12 following that order. This is a conditional empirical hybrid heuristic, not the paper's Eq17 packing bound, a strict joint capacity bound, or an SLO forecast. PD distribution, observation-mode and replication transfer are explicit assumptions; heldout data never fit this model.

E3 emits `kind:"e3_frozen_joint_rates"`, `static_prepared_manifest_sha256`, an actual campaign-relative `source_sha256` map, and `outputs:[{output_tokens,base_rate}]`. Only a positive, qualified full-lane hybrid supplies each base rate. If either output is absent or nonpositive, the separately frozen materializer must reject it and leave affected heldout work `NOT_RUN`. E3's 64/192 variants must have the same ordered image/prompt/expected-V catalogue; they receive the same encoder reference and output-specific PD references.

Run `python -B predictor/test_freeze_forecast.py` for synthetic CPU fixtures. These tests do not establish measurement integrity, physical capacity, performance advantage, quality or campaign PASS.
