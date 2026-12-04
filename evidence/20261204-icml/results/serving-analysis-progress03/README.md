# Three-pair frozen progress summary

The six-seed design in `index.json` is unchanged. Three available complete
pairs supply six audit/status inputs and three pair reports under
`inputs/seed-<seed>/`; remaining planned seeds stay explicitly missing. Pair 1
is reused after unchanged source hashes, while pairs 2 and 3 were newly audited.
`input-copy-provenance.json` binds every exact copied report/status byte.

`summary.json` and `summary.md` are unedited outputs from the pre-outcome frozen
summarizer v1.0.0. For subsequent captures, retain this index schema and design,
append every actual attempt without replacing failures or selecting repeats,
and preserve missing/duplicate slots. All relative references remain bounded
to the index directory. The independent audit keeps raw/public numerical
provenance and descriptive text disagreement outside the frozen summary's
input contract.

There are three deployment/seed-pair replicates out of six planned, with exact
two-sided sign-test p=0.25 and minimum attainable p=0.25 for the three consistent
nonzero signs. Request count is not the independent replication count. Order
is deterministic and alternating, not randomized. TPOT increases and text
disagreement remain alongside favorable throughput/TTFT observations. No new
criterion, source change, generalization or campaign PASS is introduced.
