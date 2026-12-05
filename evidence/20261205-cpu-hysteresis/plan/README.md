# Frozen CPU-only Eq.4 replay protocol

Governing scope: [acceptance issue #5](https://github.com/Kelvin-Al/epd-provisioning/issues/5).
This is an offline fluid surrogate illustration, with no GPU, SSH, serving, manuscript, LaTeX or PDF changes.
The plan, inputs, runner and independent checker are committed before the first real-anchor numerical replay.
`freeze.json` binds their exact bytes. Synthetic unit fixtures may run before this freeze.

## Decision and scoring

For supported split n:(N-n), compute forecast capacity
`C_hat(n)=min(n*r_hat*muPD_hat,(N-n)*muPD_hat)` and forecast useful rate `q_hat(n)=min(lambda_hat,C_hat(n))`.
The capacity-maximizing candidate uses declared configuration order for ties. Equal useful throughput retains the incumbent.
No hysteresis switches on strict useful-rate improvement. Eq.4 additionally requires
`(W-T)*q_hat(candidate) > W*q_hat(incumbent)`; W<=T retains incumbent.
The saturated ratio threshold `1/(1-T/W)` is a special case, not applied to arrival-limited windows.

Scoring uses the independent response anchor of the actual state, never the component-model capacity formula:
`max(0,W - T*changed)*min(lambda_actual,response_anchor(actual_state,chosen_split))`.
All policies start at the same split and pay the same assumed cost, including fixed-other's first change.
The score is modeled completion opportunity. No queue, backlog catch-up, latency tails, drain, overlap or cost carry-over is modeled.
Retrospective nonbeneficial switches compare this window's changed score to staying at its old split; this diagnostic never enters the decision.

## Inputs, coverage and controls

4-GPU cold anchors average three archived order-balanced rounds; mixed anchors average two reversed-order highest-rung repeats.
They are finite native PD completion rates over roughly 12–19-second central windows, not stationary capacity or SLO goodput.
Original nominal offered rates are retained (34.27 and15.034rps). Only common measured splits {1:3,2:2} can be chosen;
cold-only3:1 is excluded. Forecast component parameters come separately from frozen source plans.
8-GPU {2:6,3:5} rates are manuscript-reported rounded values only; raw lineage is unavailable.
Its common103rps working point is assumed because original offered rungs differ. It is a secondary sensitivity, not independent empirical validation.
Low-arrival states copy response upper bounds under an explicit arrival-limited fluid assumption, not a new low-load observation.

All24 windows and32 seeds5202601..5202632 are retained for all13 declared platform/family cases.
Boundary forecasts alternate around r=2.0 (4GPU) or2.5 (8GPU), amplitude0.08 plus independent uniform[-0.01,0.01] perturbation.
Noise-amplitude0.02/0.25 controls use paired random streams. These are deliberate forecast stresses, not fitted error distributions.
The 8-GPU boundary stress is deliberately biased from reported nominal r≈3.986.
4-GPU persistent traces alternate cold/mixed in four six-window blocks, with forecasts centered on the state's model reference.
This assumes condition knowledge; it does not validate learning or estimating the state. Stable, low-arrival and systematically misleading forecasts are retained.
Every case is run both from split2 and its mirrored alternative. This exposes wrong-incumbent lock-in.

Primary W=7200s, T=450s follow the manuscript worked example. Reported startup range300–600s is not a new measured mean/distribution.
The complete W={1800,3600,7200}s × T={300,450,600}s grid, zero cost, and W=T=450s are retained, with mirrored initialization throughout.
There is no positive-gain acceptance threshold and no post-result seed/parameter selection.

## Verification and interpretation

Independent code recomputes decisions, useful rates, costs, fixed references, per-window math and all declared summary coverage.
Zero-cost adaptive trajectories must agree; arrival-limited ties must not switch; Eq.4 must hold when W<=T.
Source hashes, input hashes and archived scalar means must agree. Missing coverage or mismatches fail the consistency check.
Any `PASS` applies only to these byte/math/coverage checks. New real-service improvement remains `INCONCLUSIVE`.
Holding finite response observations constant over hours, transferring across synthetic state changes, and assuming complete downtime on every change are unvalidated.
All signed results, including negative initialization/forecast cases, must be published.
