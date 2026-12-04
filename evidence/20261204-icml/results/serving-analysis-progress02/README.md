# Frozen six-seed progress-summary layout

`index.json` preserves the complete frozen six-seed design and alternating
orders. The `runs` and `pair_reports` arrays currently include only seed 4120401.
`inputs/seed-4120401/` contains exact byte copies of the independently generated
audit reports and their bound runner statuses; `input-copy-provenance.json`
records source locations and hashes. This keeps all index references within
the frozen summarizer's bounded input root.

The JSON and Markdown summaries are unedited outputs of the pre-outcome frozen
summarizer v1.0.0. Reproduce from the campaign evidence root with:

```text
python -B validator/pair_summary/summarize_pairs.py --index <progress-root>/index.json --output <progress-root>/summary.json --markdown <progress-root>/summary.md
```

For later captures, retain the design and all six planned seeds. Add an input
subdirectory for each available seed with both per-arm audit/status pairs and
the paired audit, then list those relative paths in the same index schema.
Every actual attempt must retain its own row; do not replace failures or select
the best repeated attempt. Missing and duplicate slots remain visible and
cannot enter complete-pair inference. Copy provenance must be updated alongside
the source-bound reports. Do not edit the frozen summarizer or its eligibility
rules in response to outcomes.

This progress contains one eligible pair out of six. Its nonzero effects have
exact two-sided sign-test p=1 and minimum attainable p=1. The generated latency
quantiles are all-wave successful-request measurements, not primary-only or
pooled percentiles. Separate component SLO rates and primary unknown-usage
counts remain null where the frozen report schema does not provide them.

The separate first-pair audit also observes primary exact-text agreement of
7,453/9,016. Text identity is outside the frozen summary input contract and is
reported descriptively in the audit, without an answer-quality gate. Matching
token counts do not establish quality preservation. The campaign remains
INCONCLUSIVE.
