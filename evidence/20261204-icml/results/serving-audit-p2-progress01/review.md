# First-pair independent P2 progress audit

Both available P2 arms pass all 32 frozen SSE v1.0.4 consistency checks;
the paired adapter passes all six frozen identity checks. P2 seed 7120401
is complete and identity matched. Seed 7120402 has no captured client/runner
artifacts in this progress snapshot and is explicitly missing from the
two-seed analysis index. This absence does not establish that it failed or
was never attempted. The campaign verdict remains INCONCLUSIVE.

The supplied raw archive SHA256 and all 51 original/public file hashes and
byte counts match. Both raw/public metrics streams preserve numerical
tokens, monotonic times, ports and label keys, with only model-name label
values redacted. The two raw proxy wrappers independently recover the
previously frozen original source through AST without executing source.
Payload, image, schedule and actual per-request token counts match between
arms. All 7,483 requests per arm succeed with known usage and 64 output
tokens; failed, timeout, unfinished and never-dispatched counts are zero.
Actual input lengths remain variable rather than assumed from metadata.
Cache/physical-visual-work, worker counters and cleanup checks pass.

Fresh allocation 846049 records four H800 GPUs and 32 CPU affinity slots.
All 14 checkpoint-manifest and 20 source-manifest entries, model revision,
Python, torch, vLLM and CUDA runtime match the frozen expected environment.
Captured code and runtime manifests bind to the execution token; the
recorded startup check verifies 5,802 runtime leaves (17 materialized files
and 5,785 container symlinks). Token, recorded actual container and SIF
digest agree. Controller 67bc source and the actual spooled ff763 host
script match the reviewed identities. Original P1 status matches its final
archive, whose SHA256 is preserved in the environment identity report.
These are checks of captured qualification records and pinned code; this
Windows audit does not repeat physical checkpoint/runtime hashing on the
live allocation. Per-arm cleanup is verified, while final allocation-wide
cleanup is not asserted for an ongoing progress capture.

Both arms use the predeclared 8 GiB PD KV memory, chunk 512 and context
8192, with the same four total GPUs, CPU allocation, model and runtime.
Only the encoder/PD split changes. Arrival duration is 300 seconds at
24.95 requests/s. All 4,478 planned primary arrivals per arm in [60,240)
remain in the joint TTFT 2 s / TPOT 50 ms reference denominator.

| Observation | 1E3PD | 2E2PD | Comparison minus reference |
|---|---:|---:|---:|
| Successful completions in fixed 180-second window / second | 23.41667 | 24.84444 | +1.42778 |
| Primary-arrival completions including drain / 180 seconds | 24.87778 | 24.87778 | 0 |
| Actual joint-reference violations / all planned primary arrivals | 4,478 / 4,478 | 0 / 4,478 | -100 percentage points |
| All-wave successful TPOT p50, ms | 16.03886 | 16.38552 | +0.34666 |
| All-wave successful TPOT p90, ms | 17.17902 | 17.34394 | +0.16492 |

The completion-window ratio is 1.060973. Both TPOT changes are unfavorable
and remain visible beside favorable throughput and TTFT observations.
Timing quantiles describe all-wave successful requests, not primary-only
distributions. Arrival-cohort rates include drain and are distinct from
completion-time throughput; neither is measured maximum capacity. Separate
TTFT/TPOT component violation rates and the primary unknown-usage field are
unavailable in the frozen report contract and remain null. Planned-arrival
and actual-dispatch joint-reference counts agree in this pair.

Exact text hashes agree on 3,697/4,478 primary requests (82.5592%); 781
differ. All-wave agreement is 6,191/7,483 (82.7342%), with 1,292 different.
There are no missing/nonjoint-success requests in these cohorts. Text
equality is descriptive and cannot establish semantic correctness or quality
preservation; equal token lengths do not resolve these disagreements.

Only one deployment/seed pair is currently available: every nonzero exact
two-sided paired sign-test p is 1, also the attainable minimum at n=1.
Deterministic alternating order is not randomized assignment. No scientific
gate, source, window or selection changed. P2 is configuration sensitivity
and supplies no validated calibration-transfer, semantic-quality, general
capacity or long-horizon SLO claim. It remains separate from P1 and P3.
