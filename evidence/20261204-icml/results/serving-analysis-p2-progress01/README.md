# First-pair frozen P2 progress summary

The index copies the independently prepared two-seed P2 design: 7120401 and
7120402, deterministic alternating split order, 180-second primary interval
[60,240), arrival duration 300 seconds and 24.95 requests/s. Configuration
identity is checked separately against the predeclared 8 GiB/512/8192 plan.
P1 and P3 observations are not included in this index.

Only the first complete pair is captured. Both second-seed arms remain
explicitly missing, without inferring they failed or were never attempted.
Exact report/status copies and their source hashes are recorded in
`input-copy-provenance.json`. `summary.json` and `summary.md` are unedited
outputs from pre-outcome frozen summarizer v1.0.0. No replacement, favorable
subwindow or outcome-based selection is applied.

With one available pair, the exact two-sided sign-test p and minimum
attainable p are 1 for each nonzero effect. TPOT p50 and p90 increases and
text disagreements are retained. Latency quantiles are all-wave successful
observations; all planned primary arrivals remain in the joint-reference
violation denominator. Matching token counts do not establish quality.

When the terminal four-arm snapshot is ready, reuse this pair only after
all original/public source hashes and sizes match. Append the second pair
with all outcomes, and retain two seed/deployment pairs as the replication
units. Even with two same-sign nonzero pairs, minimum two-sided p is 0.5.
P2 measures configuration sensitivity, with no validated calibration-transfer
claim, new scientific threshold or campaign PASS. Verdict: INCONCLUSIVE.
