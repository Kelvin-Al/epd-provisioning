# Offline natural fixed-point freeze review

This additional CPU-only reviewer reads closed calibration captures and never
modifies frozen natural inputs, scientific programs, predictions or reports.
It does not import the author's predictor. It reuses the pinned natural
validator and independently reconstructs resource samples, point arithmetic
and the400-draw conditional request bootstrap.

## Actual execution status

The planned natural allocation did not reach calibration. Root reported that
job848119 exited FAILED after one second at the host allocation guard, before
`allocation.json`, `progress.json`, `container.sha256`, preflight, calibration or
validation artifacts or inference were created. The combined RUNNING/exact2700-second condition rejected
the entry; the original scontrol fields were not captured, so the particular
subcondition is unknown. No retry is permitted under the frozen run rule.

This reviewer was **not used on real natural data**. Its PASS results are
synthetic software checks only. There is no actual natural profile, prediction
freeze, rate, pool response, audit PASS or scientific claim from this tool.
The failed allocation's resource charge remains in the root accounting ledger.
The main mechanism experiment remains a separate study.

## Freeze and report interface

The frozen driver publishes `freeze-ready.json`:

```json
{"sha256":"<original-freeze-file-sha256>","file":"predictions/freeze.json","ready_utc":"<UTC>"}
```

The independently inspected response is `freeze-reviewed.json`:

```json
{"sha256":"<same-original-freeze-file-sha256>","verdict":"PASS"}
```

The driver requires its freeze's `audit_verdict` to be PASS before waiting.
Its300-second analysis/review budget already includes both profile-check
durations and freeze generation; `freeze-ready` does not start a new five-minute
allowance. The reviewer emits `suggested_review_token` only if every required
check succeeds. It performs no upload and never releases a remote gate itself.

Each `calibration/N1/qualification.json` and
`calibration/N4/qualification.json` already embeds the original25-check reports
under `audit_reports.serial` and `audit_reports.backlog`. They remain untouched.
The reviewer reexecutes the pinned validator for each phase, normalizes the
ordinary JSON integer-map-key representation, and requires exact agreement with
those saved reports. Warm8 is setup; it is not renamed into a supported audited
scientific phase.

## Minimal closed snapshot

Preserve these paths under a separate snapshot's `<NATURAL>` directory:

- `freeze-ready.json`, `progress.json`, `admission.json`, `allocation.json`,
  `container.sha256`, and `predictions/freeze.json`.
- `inputs/manifest.json` and all eight exact frozen JPEG files.
- `preflight/qualification/environment.json` and `module-resolution.json`.
- For each `calibration/N1` and `calibration/N4`: `hook-config.json`,
  `command-contract.jsonl`, `qualification.json`, `status.json`, `metrics.jsonl`,
  `ec-audit.jsonl`, all `traces/*.jsonl` and `epd-profile/*.jsonl`, plus
  `run.json` and `events.jsonl` from `profile-serial-2304`,
  `profile-backlog-2304` and `warm`.

Do not copy EC-cache contents, runtime packages, large server logs or validation
outcomes into the fast review snapshot. The closed calibration logs can be
copied after the ready marker. Snapshot controller metadata must show exactly
the two completed calibration cells and the pre-validation waiting state.
The separately available approved main code and natural code must retain their
exact source bytes. This tool verifies the source pins rather than accepting
renamed or patched programs.

## Run locally

```bash
python -B analysis_programs/natural_freeze_review.py \
  --root <CLOSED_SNAPSHOT_NATURAL> \
  --main-code <EXACT_APPROVED_MAIN_CODE> \
  --natural-code <EXACT_APPROVED_BUNDLE>/natural_experiment \
  --output <NEW_LOCAL_REVIEW.json>
```

Exit0 means structural/arithmetic consistency; exit2 means FAIL or INCONCLUSIVE.
The output retains rerun phase reports, raw independent resource samples,
method/bootstrap reconstructions and source hashes. On PASS, an operator can
inspect the review and extract its `suggested_review_token`; no token is emitted
on a gap. The source program refuses an existing output file.

The independent reducer uses positive endpoint differences for exactly one
strict-serial resource span per request. All24 modeled E samples require actual
V2304 and one successful physical forward even if their later SSE outcome
failed. An SSE failure is retained and is not used to select resource samples.
The20-second empirical reference counts only actual successful SSE completion
timestamps in `[start,start+20s)`; zero remains zero.

Components and the same-information classic trace share the declared demand
bound. Simple-X remains partial, the inverse latency remains diagnostic and
the direct-saturation reference targets SSE. No old V curve, validation fit,
performance victory threshold, quality conclusion or attainability guarantee
is introduced. Runtime/environment metadata is cross-checked against the
existing expected environment; model files are not scanned again by this CPU
review. Resource admission and actual Slurm accounting remain separate.

## Synthetic verification

```bash
python -B -m unittest -v test_natural_freeze_review
```

Run from `analysis_programs`. Six tests cover a complete two-cell synthetic
freeze, changed prediction despite an updated ready hash, changed raw evidence,
wrong/missing ready and started validation, independent bootstrap random-index
reproduction, and a failed SSE whose modeled E lacks native actual-V evidence.
They launch no model, remote command or GPU operation. The author observed all6
tests passing in37.445seconds for the whole fixture-heavy suite, not a claimed
runtime guarantee for arbitrary captures.
