# Protocol preparation handoff

Author: Codex subagent `positive_calibration`, implementer. Exact runtime model
and reasoning-effort identifiers are not available to this subtask; no admission
or independent-review approval is asserted here.

This slice writes only `protocol/` under the new preparation root. It performs
no GPU/job/transport/Git/publication, install or model-weight download, and makes
no changes to current campaign code, evidence, papers or frozen outputs.
Scientific status remains **INCONCLUSIVE**; readiness is **NOT_GPU_READY**.

Final decisions incorporated from the parent: tile-linear OLS primary; NNLS
predeclared same-calibration sensitivity without fallback/outcome swap; new
reachable tile support1/3..13 with user-requested T13 explicitly extrapolative.
No additional permission is requested for that design. Old Qwen support policy
remains unchanged. Issue/gate/source freeze and a new GPU execution grant are
still required for execution.

The executable CPU enumerator produces fresh v2 preparation plans with no
runnable GPU argv. They cover estimator-only core (7.65 proposed allocated GPUh),
one-output12-wave matrix (12.85GPUh), full24-wave matrix (16.9333GPUh), and full
plus one optional preselected flip case (20.3GPUh maximum). These include process
bringups, source-audit CPU while allocated, serial/backlog work, warmup, drains,
publication idle, failure reserve and closure. Rounded new grant requests are
8/14/18/22GPUh respectively; none is an authorized allocation or timing promise.
CPU preparation spends zero allocated GPU-hours. Future GPU Stage0 native
qualification is separate and included in the proposed GPU budget caps.

Compatibility blockers are explicit: uncached candidate weights; current
InternVL parser/EC metadata/raw-image fallback path; single-PD seed/clone seams;
unqualified native hooks and exact launch argv. Existing generic model/tower
support and a CPU adapter proposal do not establish working disaggregation.
The original E3 run is outside this task's control.

Completed CPU verification on Python3.14.6, standard library only:

| Check | Result |
| --- | --- |
| `python -B -m unittest test_plan_math -v` | 7 tests, exit0, no skips |
| `python -B -m ruff check plan_math.py test_plan_math.py` | All checks passed, exit0 |
| Four documented v2 enumeration commands | All exit0; wave counts0/12/24/36, expected proposed cost totals |

Known answers cover normalized-lane max, four-GPU ratio-boundary ties,
arrival-capped low-load ties, Eq16/17 work/slack, direction-correct calibration-
only flip/NOT_TRIGGERED behavior, exact wave/budget counts, and reversed split
orders. These are arithmetic/CPU checks, not native/runtime/performance tests.

`PROTOCOL-PROPOSAL.md`, `acceptance-proposal.json` and `research-sources.json`
provide the protocol, proposed user gates, source attribution and limits.
The old unsuffixed plan exports are superseded drafts from before the parent
selected the primary/support policy; current plans are the four `*-v2.json`
exports. The final source snapshot enumerates the current reviewable artifacts.

The proposed R²/MAPE/error/zero-failure/SLO references are Issue-scoped draft
acceptance fields, not results, CI defaults or execution authority. Same-
information classic remains identical by construction; finite C64 is not peak;
auto-KV does not prove45–55GiB or compute boundedness; Eq17 packing width does
not diagnose a hardware bottleneck. Low-load SSE ties cannot identify capacity.
