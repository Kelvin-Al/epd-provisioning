# Stability extension review scope

This review covers the separately declared exploratory single arm and its new
inputs, wrapper and driver. The old controller must remain exactly
`67bc69b06c52e9da63165c4d3330c4b0bf7eeb5f423ae8eb49447151348a6686`;
the original study, its cumulative 240-minute P1 budget and its inputs remain
unchanged.

The added arm is 2E+2PD, 1-GiB PD KV storage, 512-token chunks, context 8192,
seed 8120401, rate 24.95 requests/s, duration 1200 seconds and primary interval
[60,1140). Its launch requires all twelve actual primary slots and all four
P2 slots to have unique terminal attempts, successful prior controller cleanup,
no outstanding stop request, and enough time for the entire arm. New dispatch
must end by 03:45 UTC; cleanup and the outer watchdog remain bounded before
03:58 UTC. A 2040-second whole-arm allowance includes the existing aggregate
startup, arrival, drain and per-arm cleanup allowances, with a separate final
cleanup margin.

The wrapper must use one allocation lock and one container, then invoke the
unchanged old controller before considering the new arm. Publication tokens,
code, input, container, runtime leaves and external proxy identities require
exact checks. New results must not overwrite any earlier attempt. Process
ownership and cleanup use the old birth-identity-aware Executor.

The plan must disclose that the owner already inspected P0 results and the
first 1E service arm before this addition. The 2E+2PD choice comes from the
previously frozen model recommendation. The single arm supplies an exploratory
observation, not paired inference, answer-quality evidence, a preregistered
primary result, or a long-horizon reliability guarantee. No scientific victory
threshold is added by this review.
