# Independent first-pair progress audit

Both seed-4120401 arms pass all 32 frozen SSE v1.0.4 consistency checks. The
frozen paired adapter passes its six checks: the same 12,040 frozen requests
and executed payloads match by stable request ID, with no unequal input or
output token counts among 12,040 comparable successful requests. Both arms use
the same frozen model revision, 32 CPU affinity slots, four GPUs, 1-GiB PD KV
memory, 512-token chunks, context 8192 and encoder max sequences 1. Only the
declared GPU split differs. The campaign verdict remains INCONCLUSIVE.

All 35 original/published file hash and size pairs were independently checked
against the private archive. Both metrics streams retain all numerical tokens,
timestamps, ports and label keys; only model-name label values were redacted.
Both raw proxy wrappers were parsed without execution, confirming wrapper and
adapted hashes and recovering the exact frozen CRLF original source after
removing the declared request-scoped UUID patch. No validator, gate or source
input was modified. Python -B was used throughout.

Each arm has 12,040 successful terminal requests and known usage; all produce
64 output tokens. Their actual input-token counts match request by request
(range 1,644–2,785). Both fully dispatch and observe the primary 9,016-arrival
cohort. Failed, timed-out, unfinished, not-dispatched and unknown-usage counts
are zero in these two arms, rather than being removed from a denominator.

| Observation | 1E/3PD | 2E/2PD |
|---|---:|---:|
| Successful completions in fixed [60,420) | 8,392 | 9,025 |
| Completion-time-window throughput, /360 s | 23.3111/s | 25.0694/s |
| Primary-arrival completions including drain, /360 s | 25.0444/s | 25.0444/s |
| Joint reference-SLO violations / all primary arrivals | 8,791/9,016 | 314/9,016 |
| Joint violation fraction | 97.5044% | 3.4827% |
| All-wave successful TTFT p90 | 29,872.865 ms | 1,079.700 ms |
| All-wave successful TPOT p90 | 16.995 ms | 17.595 ms |
| Encoder waiting queue peaks, per worker | 663 | 2, 3 |
| PD waiting queue peaks, per worker | 2, 1, 1 | 17, 40 |

The observed completion-window delta is +1.7583 requests/s (+7.5429%). The
primary joint-violation difference is -94.0217 percentage points. The equal
arrival-cohort completion rates include drain and must not be relabelled
saturation capacity. TPOT p90 increases by 0.6002 ms (+3.5316%) in the second
arm, and its PD queues have larger peaks; these less favorable observations
remain alongside the throughput and TTFT observations.

Both arms have 12,040 initial EC misses, zero initial EC/resident hits and
12,040 aggregate actual visual items. Four-worker telemetry brackets the
measurement interval without detected resets or scrape failures. The second
arm's exact 9,025 client completions lie inside its successful-PD counter
bounds [9,006,9,056]. Visual-forward events remain aggregate evidence, not a
new per-request forward association or quality measurement.

The independent text-hash check reproduces 7,453/9,016 (82.6642%) exact matches
on the complete primary cohort and 9,958/12,040 (82.7076%) over all arrivals.
Thus 1,563 primary responses have different exact text hashes despite matching
payloads and token counts. This checks neither semantic equivalence nor answer
correctness; quality preservation is unverified, and neither arm is identified
as semantically better by these data.

The frozen progress summary retains all six planned seeds, with only this one
complete identity-matched pair available. The other five pairs are missing
from this progress report, not declared failures or proven unattempted jobs.
There is one independent deployment/seed pair, not 9,016 or 12,040 independent
replicates. Exact two-sided sign-test p=1 and minimum attainable p=1 for every
nonzero single-pair effect. Deterministic alternating order is not randomized
assignment. No general superiority, paired statistical significance, answer
quality, stationary capacity or long-horizon SLO claim follows from this pair.
