# Independent single-arm audit

The frozen SSE validator v1.0.4 produced 32 consistency PASS checks and no
FAIL/INCONCLUSIVE checks for seed 4120401, 1E/3PD. Its separate campaign verdict
remains INCONCLUSIVE. This is one arm; its companion and other deployment/seed
pairs are not included, so no paired or superiority inference is made.

The raw archive SHA-256 matches the supplied capture identity. All 19 original
and published file hash/byte-count pairs in capture provenance were checked.
The journal, summary, client configuration, EC audit and runner status retain
their original bytes. Metrics were redacted in model-name label values only:
all 2,560 row metadata records and 28,672 metric-name/value tokens match the raw
archive, including the 20,480 selected observations consumed by the validator.
No frozen validator source or gate was changed.

The 12,040 scheduled requests all have one successful terminal record, known
actual input/output usage, bound executed payload hashes and 64 output tokens.
Input usage spans 1,644–2,785 tokens, with mean 1,741.44 and median 1,716. These
are actual reported usage observations, not target-length assumptions.

The full planned primary arrival cohort contains 9,016 requests. All were
dispatched and completed; 8,791/9,016 (97.5044%) violate the joint 2,000-ms
TTFT/50-ms TPOT operational reference. Unknown usage, failed, timed-out,
unfinished and never-dispatched counts are zero in this arm. Both dispatch-
and planned-arrival-based joint counts equal 8,791.

The fixed [60,420) completion-time interval contains 8,392 successful
completions, giving 23.3111 requests/s over 360 seconds. The primary-arrival
cohort, including later drain completions, gives 9,016/360 = 25.0444 requests/s.
These quantities have different numerators; the latter is not saturation
capacity. The reference-compliant primary-arrival count is 225, giving a
descriptive cohort-compliant rate of 0.625/s including drain, rather than a
completion-window goodput.

All-wave successful TTFT p50/p90/p99 are 9.263/29.873/34.738 seconds. TPOT
p50/p90/p99 are 16.078/16.995/17.882 ms. These percentiles cover all 12,040
successful requests, not just primary arrivals. Dispatch lateness p99 is
1.886 ms, with maximum 46.243 ms.

Each of the 12,040 images maps to an initial EC miss; initial EC and resident
hits are zero. Aggregate actual visual work reconciles to 12,040 calls/items.
Forward events have no request ID, so this is aggregate physical-work evidence,
not a new per-request forward association. Parsing the raw proxy wrapper AST
without executing it independently recovered its adapted-source identity and
the frozen original proxy identity. The original source uses CRLF; Python's
declared read_text operation normalizes it to LF before inserting the exact
two-line request-scoped UUID patch. Both raw and adapted identities reconcile.

All four worker streams bracket the primary interval with recorded scrape
start/end times and no detected counter resets or scrape failures. Successful
PD counter bounds [8,368,8,414] contain the exact client count 8,392; abort/error
reasons are excluded. Encoder waiting queue rises from 45 to 663, with estimated
slope 1.679 requests/s; PD waiting peaks are 2/1/1. Queue growth prevents a
stationarity or long-horizon SLO guarantee from this observation. Explicit child
cleanup and EC-directory removal are recorded as successful.

The JSON audit and separate provenance audit retain all observations and source
hashes. They do not establish answer quality, a cross-configuration gain or a
campaign PASS.
