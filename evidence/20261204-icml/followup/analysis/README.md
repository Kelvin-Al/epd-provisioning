# P2 analysis preparation and P3 audit checklist

This preparation reads frozen plans, input inventories and analysis sources
only. It reads no P2 or P3 result, status, log or outcome. P1 outcomes were
already known to this analyst; the design below is copied from the earlier
optional protocol and immutable P2 input plan, without a new scientific
threshold or an outcome-dependent choice.

## P2 optional configuration sensitivity

`index-template.json` uses the unchanged frozen paired summarizer v1.0.0
contract. It contains exactly seeds 7120401 and 7120402, splits 1E3PD and
2E2PD, deterministic orders 1E then 2E and 2E then 1E, 24.95 requests/s,
and a 180-second primary interval [60,240) within 300 seconds of arrivals.
The referenced plan specifies 8 GiB PD KV memory, chunk 512 and context
8192 on four GPUs with the same model/runtime identities. P2 measures
configuration sensitivity; it does not validate a calibration transfer.

The template has empty `runs` and `pair_reports`. They will be populated
only after a terminal snapshot is supplied. Every actual arm remains visible;
missing, duplicated, failed and incomplete attempts receive no replacement
or best-result selection. Pair inference requires the same complete,
identity-matched pair criteria as the frozen summarizer. Failures and unknown
usage remain joint-reference violations in all planned primary-arrival
denominators. Complete observation with request failures is not automatically
excluded. TTFT 2 s / TPOT 50 ms are operational references, not victory gates.

Completion-time throughput uses successful completion timestamps in the
fixed 180-second window. Arrival-cohort completed requests including drain
use a separate numerator and the same declared window length; they are not
capacity estimates. Quantiles supplied by frozen audit reports describe
all-wave successful requests. Separate TTFT/TPOT component violation rates
and primary unknown-usage fields remain null if the frozen report cannot
provide them. No component rate will be inferred from quantiles.

With two nonzero pair differences, the minimum attainable exact two-sided
sign-test p is 0.5. A single nonzero pair has minimum p=1, and zero differences
are excluded with the reduced n reported. There is no acceptance threshold.
Execution order is deterministic, not randomized assignment. P2 will have a
separate index and outputs; its requests, seeds and 180-second denominator
will not be pooled with P1's six 360-second pairs or P3's single arm.

## Planned output layout

Create `serving_audit/p2_final/seed-<seed>/arm-{1,2}e-audit.json` with the
unchanged SSE v1.0.4 validator, and `pair-audit.json` with unchanged paired
adapter v1.0.0. Preserve raw/public numerical provenance, expected 8 GiB
configuration identity, actual lengths, worker telemetry, cold-cache work,
all failures and exact text disagreement in that audit directory. Identity
mismatches must be disclosed rather than silently described as an 8 GiB run.

Create `serving_analysis/p2_final/index.json` from this exact template, and
copy every available audit/status byte to
`inputs/seed-<seed>/<1e3pd|2e2pd>/{audit.json,runner-status.json}` and each
paired report to `inputs/seed-<seed>/pair-audit.json`. Bind copied bytes in
`input-copy-provenance.json`. Preserve absent slots without inventing files.
All paths referenced by the index stay inside its directory. Write unedited
frozen summarizer outputs `summary.json` and `summary.md`, plus metadata.

P3 uses its own single-arm audit and descriptive time-bin reports as specified
in `p3-audit-checklist.md`; it receives no two-arm paired index or sign test.
All Python invocations use `-B` or equivalent bytecode suppression. No source,
input, validator, counter convention, window or scientific criterion changes.
