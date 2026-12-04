# Four-pair and one-arm frozen progress summary

The index preserves all six planned seeds. Nine available arms and four
complete pair reports are copied under `inputs/seed-<seed>/`; seed 4120405
has only 1E and seed 4120406 is absent. The fifth pair contributes no paired
effect. The first three pairs are reused after unchanged source hashes;
pair 4 and the fifth 1E arm were newly audited. Exact copied bytes are bound
by `input-copy-provenance.json`.

`summary.json` and `summary.md` are unedited outputs of the pre-outcome
frozen summarizer v1.0.0. Preserve this index layout for the terminal capture,
append every actual attempt without selecting replacements, and keep
missing or duplicate slots explicit. Relative references remain inside the
index directory. Raw/public numerical provenance and descriptive text
disagreement are retained in the independent audit outside the summarizer's
frozen input contract.

Four deployment/seed pairs supply the paired observations. Throughput and
joint-SLO-fraction exact sign-test p=0.125 equals the minimum attainable for
four nonzero differences. TPOT p90 worsens in three pairs and improves in
one, with p=0.625. All latency percentiles are descriptive all-wave successful
observations. Request count is not independent replication count; alternating
order is deterministic, not randomized. Failures, missing arms, unfavorable
TPOT changes and text disagreement remain visible. The campaign verdict is
INCONCLUSIVE; no scientific threshold or campaign PASS is added.
