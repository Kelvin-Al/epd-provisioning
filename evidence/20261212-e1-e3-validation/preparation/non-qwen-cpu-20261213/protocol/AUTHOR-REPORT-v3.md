# Protocol preparation handoff — v3

Author: Codex subagent `positive_calibration`, implementer. Exact runtime model
and reasoning-effort identifiers are not available to this subtask. This is an
author check; independent review is recorded separately.

Only the new preparation root's `protocol/` slice was written. No GPU/job,
transport/Git/publication, installation or weight download occurred, and current
campaign sources/evidence/papers were not changed. Scientific status is
**INCONCLUSIVE**, execution is unauthorized and readiness is **NOT_GPU_READY**.

The parent corrected the earlier proposal to reflect already explicit user
settings: B1/kM4, calibration output8, context8192 where pinned metadata and
prepared lengths permit it, utilization0.85 with auto-KV, primary ColdMMMU
output64. The **recommended matrix is12 waves: two rounds ×three splits ×two
global fixed loads,120s each**. Output128 is an optional alternative/expansion,
not a required second output. Tile-linear OLS remains primary, NNLS a separate
predeclared same-calibration sensitivity. User-requested T13 is explicitly
extrapolative under the new support; no extra permission question is needed.
The old Qwen policy remains unchanged.

The v2 reviewer found a real optional-case coupling ambiguity: generic flip
selection could choose128 although the expanded matrix already contained it.
The v3 code separates generic first flip from optional-extra selection.
An already covered128 flip makes the extra NOT_TRIGGERED; otherwise the first
eligible256/384 may be selected using calibration only. No duplicate128 or
placeholder/NOT_TRIGGERED wave is materialized. The extra envelope contains24
base waves with at most12 additional conditional waves, not36 unconditional
ones. Exact prior exports/source/snapshot were preserved in `history/v2/`.

Resource accounting now distinguishes fixed scientific clocks, literal phase
caps, unknown measured runtime and the rounded reservation. A serial phase is
24 requests inside one120s cap, not a24×10s duration guarantee. Main startup is
240s/deployment, with an explicit optional360s-cap alternative; public ACK waits
are180s each. Offline source/weight preflight and post-release capture/CPU
scoring add no GPU charge. Any work actually done under a live allocation still
counts. Expected measured runtime remains null; no1.5–2h promise is made.

For the recommended main design, fixed scientific clocks total30min plus168
required serial completions of unknown elapsed duration. Literal phase caps
sum to113.75min; ten minutes separately identified contingency produces a
123.75min /8.25GPUh ceiling. Round the main request to135min /9GPUh. A separate
conditional two-GPU native Stage0 cap is10min /0.3333GPUh; propose a new10GPUh
grant for both, not use of the E2/E3-only grant. Other proposed new grant caps
are5GPUh estimator-only,12GPUh optional expanded64/128,15GPUh expanded+extra
envelope. These are proposed reservation ceilings, not authorized allocations
or measured cost. A two-GPU Stage0 is conditional on adapter/allocator support;
four-GPU fallback is separately selected, never automatic.

The global high load may reach3.45times a weaker split's conditional reference.
Large queues/drain expiry/cancellation are possible; zero failures are not
guaranteed and the gate is not relaxed. Missed/cancelled planned open-loop
requests cannot be relabeled as unoffered reserved tails. Capacity-only scores
do not establish TTFT/TPOT/SLO safety or unconditional throughput/SLO dual wins.

Current readiness blockers remain absent candidate weights, parser/EC metadata
and raw-image-fallback seams, single-PD seed/clone support, source/native hooks
and exact argv, plus no non-Qwen GPU execution grant. CPU adapter proposals and
generic model/tower support do not establish working disaggregation.

The v3 snapshot records final test results and exact current source/export
hashes. Current exports are `core-plan-v3.json`, `recommended-plan-v3.json`,
`expanded-plan-v3.json` and `expanded-extra-envelope-v3.json`; earlier exports
are historical proposals. User R²/MAPE/error/zero-failure/SLO targets remain
proposed Issue-scoped preregistration fields, not results or CI defaults.

Completed final CPU checks on Python3.14.6 (standard library only):11 synthetic
unit tests, no skips, exit0; Ruff exit0; four documented v3 enumeration commands
exit0. Cases include the corrected128 coupling, separate clock/cap/ceiling
accounting, explicit B1/kM4/output8/settings, single-output recommendation,
Stage0/offline separation and the3.45x overload example, in addition to the
original lane/ratio/Eq16/Eq17/tie/flip/counterbalance known answers. These checks
do not establish any native runtime or performance result.
