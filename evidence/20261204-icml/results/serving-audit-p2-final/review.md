# Final two-pair independent P2 audit

All four planned P2 arms pass all 32 frozen SSE v1.0.4 consistency checks,
and both pairs pass all six frozen paired identity checks. The first pair's
three reports are reused after all 31 corresponding original/public files
and byte counts match the prior capture. The second pair is independently
audited. No seed, arm or unfavorable metric is omitted. The campaign verdict
remains INCONCLUSIVE; consistency PASS is not a scientific victory gate.

The raw archive digest and all 83 original/public file hashes and byte
counts match. New second-pair metrics preserve numerical tokens, monotonic
times, ports and label keys, with only model-name label values redacted.
Both new proxy wrappers independently recover the frozen original source
through AST without executing source. Frozen validator/summarizer source
hashes match. All 29,778 planned requests across four arms succeed with
known usage and 64 output tokens. Failed, timeout, unfinished and
never-dispatched counts are zero, rather than omitted. Actual input lengths
remain variable. Stable-ID payload/token identity, cold-cache and physical
visual-work, counters, queue telemetry and per-arm cleanup checks pass.

| Seed | Declared order | Requests per arm | Primary arrivals per arm | Fixed 180-second completion-window rps, 1E / 2E | Actual joint-reference violations, 1E / 2E |
|---|---|---:|---:|---|---|
| 7120401 | 1E then 2E | 7,483 | 4,478 | 23.41667 / 24.84444 | 4,478 / 0 |
| 7120402 | 2E then 1E | 7,406 | 4,489 | 23.90556 / 24.85000 | 3,934 / 0 |

Both configurations match the predeclared four GPUs, 32 CPU affinity slots,
8 GiB PD KV, chunk 512, context 8192 and model/runtime identities. Only the
encoder/PD split changes. Arrival duration is 300 seconds at 24.95 requests/s;
all planned primary arrivals in [60,240) remain in joint-reference violation
denominators. Primary-arrival completion rates including drain are separately
24.87778/s and 24.93889/s for the two seeds and equal within each pair. They
are distinct from completion-time throughput and are not capacity estimates.

The equally weighted pair means of completion-window throughput are
23.66111/s and 24.84722/s; the mean paired difference is +1.18611/s and
mean pairwise ratio 1.050240. Actual joint-reference violation fractions
have pair means 93.81822% and 0%, giving -93.81822 percentage points. Planned-
arrival and actual-dispatch joint counts agree in all four arms. Operational
references remain TTFT 2 s / TPOT 50 ms, without a scientific victory gate.

Unfavorable latency observations are retained. TPOT p50 increases in both
pairs, by +0.34666 and +0.58261 ms (mean +0.46463 ms). TPOT p90 increases
by +0.16492 and +0.83949 ms (mean +0.50220 ms). Quantiles describe all-wave
successful requests; pair means of percentiles are not pooled request
percentiles or primary-only distributions. Separate TTFT/TPOT component
violation rates and primary unknown usage are unavailable in the frozen
report contract and remain null rather than reconstructed from quantiles.

Exact text agreement in the full primary cohorts is 3,697/4,478 (82.5592%)
and 3,733/4,489 (83.1588%); 781 and 756 primary hashes differ. All-wave
agreement is 6,191/7,483 and 6,143/7,406, respectively. Missing/nonjoint-
success counts are zero and remain explicit. Equal token budgets and text
hashes do not establish semantic correctness or quality preservation;
disagreement does not identify which answer is better.

Fresh-allocation environment and source records are byte-identical to the
previously audited qualification: four H800 GPUs, 32 CPU slots, matching
14-entry checkpoint and 20-entry source manifests, model revision and
Python/torch/vLLM/CUDA versions. The recorded 5,802-leaf runtime verification,
17 materialized files/5,785 container symlinks, token/SIF/overlay bindings,
67bc controller and actual ff763 spooled script remain bound. This is an
audit of captured qualification and pinned code, not a repeated live model
or runtime filesystem hash operation from Windows.

The completed followup phase records phase `finished`, stopped=false and
verified cleanup, with every recorded allocated-GPU absence check true at
that phase boundary. The source original P1 terminal status/marker match;
twelve unique actual P1 and four unique actual P2 attempts are terminal.
P3 old/new source-token, code-manifest, input-manifest, protocol, SIF and
runtime-leaf bindings agree. These are count/source/cleanup prerequisites,
not P3 scientific evidence. The captured active P3 status is hash/size
verified only; its JSON contents and performance outcomes are not parsed.
Dynamic P3 admission budget and actual P3 outcome are outside this audit.
No GPU-idleness claim is made after a later P3 launch.

Two independent deployment/seed pairs are the replication units. Every
same-sign nonzero effect has exact two-sided sign-test p=0.5, the attainable
minimum at n=2; zero differences are excluded with n reported. There is no
acceptance threshold, request-level pseudo-replication or randomized
assignment. P2 measures configuration sensitivity and does not validate
calibration transfer, answer quality, maximum capacity or a long-horizon
SLO guarantee. It remains separate from the six P1 pairs and exploratory P3.
