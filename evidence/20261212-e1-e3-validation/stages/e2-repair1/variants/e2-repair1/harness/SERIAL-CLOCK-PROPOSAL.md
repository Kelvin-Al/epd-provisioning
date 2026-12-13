# Separate serial-clock reader proposal

This is CPU preparation for a possible future prospective supplement. It is not
a repair of the published original forecast, its reports, or current E2/E3
execution. The original reader remains byte-identical at its original location.
No actual calibration report has been replayed with this variant.

The original serial24 client can finish before its configured120s safety cap.
The original reader nevertheless used primary `[0,120)` when asking the whole
deployment metric log for queue coverage. Later backlog samples can then enter
the nominal serial population; the final serial phase may fail to bracket120s
even when its actual17.358512436s sequence was completely observed. The source
shows this mismatch. The reduced real report does not establish exact raw scrape
endpoints or prove a collector failure; raw calibration evidence is still needed
for an actual corrected-consistency assessment.

The variant uses `[run.start_mono_ns, run.end_mono_ns)` for serial metric and
completion/API/native-ready/physical-primary counters. The actual end is the
client's final recorded closure after the finite sequence, not a value inferred
from throughput, native timing, later backlog, or selected requests. Its typed
clock must have positive length and remain within the original declared drain.
The configured duration, manifest primary fields, admission cutoff and original
drain stay untouched. The120s E2 (240s E3) admission/request-timeout cap is not
replaced by a measured duration; an admitted final request may use its original
drain allowance. Serial SSE, protocol-DONE, API and native-ready rates remain
null. No serial count/duration ratio is promoted to capacity.

Existing24-request completeness, success, serial nonoverlap, native ownership,
source/cache closure, queue parseability/bracketing and fit-eligibility rules
remain. Shortening the metric interval does not make23/24 eligible or turn an
unobserved end bracket into zero waiting. Normalized resource union/N and all
fit mathematics are unchanged. This variant does not address affine-lane
positivity, clipping, anchor selection or any estimator choice.

Backlog and heldout use the exact old windows. The proposed source changes are
one new interval helper and its serial counter/queue call sites, a version
string, and serial clock metadata. The10 local tests cover the17s/120s mismatch,
future-phase exclusion from the central population, missing actual brackets,
invalid clocks, incomplete24, overlap, null serial rates and exact nonserial
kernel equality. All30 existing reducer CPU tests also pass against this copy.
These are synthetic files and functions only, not GPU or runtime evidence.

Run `python -B test_serial_clock.py` and `python -B run_parent_regressions.py`
from any directory. The latter keeps all original assertions and algorithms;
its in-memory test context separates the original source-code lookup from the
owned temporary-file directory. No original test source is edited. The first
author regression invocation used the original tests' temporary directory under
the original E2 folder; it was automatically removed with no existing file edit.
The reproducible entry now confines temporary writes to this owned harness.

The CLI remains the copied reader's `analyze` CLI. This source is deliberately
outside the frozen campaign tree. A future independently reviewed source freeze
must explicitly map it to that new bundle's canonical `CODE/e2/reduce_profile.py`
and pin its SHA before forecast creation. The forecaster checks the reducer's
actual source SHA; do not bypass that binding or edit the old CODE to load new
reports. Any corrected historical-calibration analysis must be separate and
retain the original INCONCLUSIVE/ABSTAIN reports. A new forecast requires a new
public immutable acknowledgement and fresh independent heldout validation.
Original E2/E3 actual terminal costs, the same cumulative20GPUh grant and the
absolute calendar must be checked before any future GPU work. This proposal is
not permission to rerun, publish a new primary result, or claim original PASS.
