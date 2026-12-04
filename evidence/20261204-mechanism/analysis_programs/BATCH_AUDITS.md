# Independent frozen-checker batch integration

Run only on an owner-declared ready local capture. This adds an offline wrapper;
it does not change the frozen validator, protocol, runtime or scientific gates.

```
python -B analysis_programs/run_independent_audits.py \
  --root <LOCAL_CAPTURE_ROOT> --code <EXACT_EXECUTED_CODE_ROOT> \
  --output <NEW_AUDIT_OUTPUT_DIRECTORY>
```

The code root must contain `validator_implementation/audit_mechanism.py` with exact
SHA256 `10cff6ad429fce194cde2fc01bf3209d1de0d0f41e97ed884c2e8d98ce25c17d`,
`harness/client.py` as actually executed and `execution_protocol/protocol.json`.
The capture root supplies `inputs/manifest.json`, calibration/validation trees,
optional progress and selected-validation-matrix records. This permits source and
measurement packages to be separate while binding both exact byte sets.

The wrapper enumerates six calibration deployments with warmup and three pairs of
serial/backlog phases, plus all twelve planned validation deployments with warmup,
isolated and service phases: 78 planned phase slots. It retains unexpected captured
deployment/phase directories too. A frozen nine-arm selection leaves its omitted
three validation deployments explicitly NOT_RUN, rather than silently disappearing.
Other absent paths are MISSING_FROM_CAPTURE; absence is not proof of no attempt.
All attempt metadata records, duplicate attempts, failures and unknown states remain.

Every existing phase is passed to the immutable checker with the input manifest,
actual executed client source, exact deployment hook config and all deployment
mechanism/native/cache logs. The wrapper sets the same in-memory expected config
digest as the frozen CLI; it never changes a config/input file, phase or request ID.
Reports are written unchanged. A checker exception receives a separate INCONCLUSIVE
exception report with its type; batching continues and raw failed-terminal counts
remain visible. Path versus metadata/configuration disagreements are wrapper-side
observations, not edits to frozen checker reports. Bound source hashes are rechecked
after batching to expose a capture that changed during the audit.

Frozen v0.1.0 does not support phase `warm` or the `warm3-` prefix. Its warm FAIL
reports are deliberately retained and labeled as an unsupported warmup contract.
They must not be called treatment failures, filtered away, or upgraded to a warmup
PASS. Warmup verdict counts are displayed separately from scientific phases. Raw
warm terminals are described without pretending that this supplies a complete
independent warmup/zero-aux-work qualification. An explicit future supplement would
need its own version/provenance; this wrapper does not retrofit the frozen checker.

Output is a new directory with `index.json` and `reports/<deployment>/<phase>.json`.
The index contains all raw checker verdicts, scope-separated counts, missing slots,
attempt metadata, descriptive unvalidated terminal counts, invocation inputs and
source fingerprints. CLI exit zero means batching finished, never scientific PASS.
Output directories are exclusive and may not overlap code/inputs/measurement trees.

CPU-only CLI smoke:

```
python -B -m unittest discover -s analysis_programs \
  -p test_run_independent_audits.py -v
```

Three tests use the real copied frozen checker with synthetic captures: complete
isolated plus unsupported warm plus malformed/failed partial service; safe refusal
to overwrite; and refusal of altered checker bytes before output creation. No model,
remote HTTP, SSH or GPU call is made. The fixture generator reuses the existing
synthetic audit-test helper; it does not consume scientific measurements.
