# Independent read-only protocol review

The P0 driver runs training before predictor fitting, requires successful
qualification of all training anchors, and waits for publication authorization
before held-out capture. Held-out launch checks the frozen predictor digest,
its protocol digest and the referenced random-forest artifact digest. Failed
training, missing publication authorization and exhausted budgets retain an
explicit disposition. No additional scientific threshold was introduced.

The preliminary P0 seed fields differ from the generated actual manifest.
The premeasurement `plan/amendment-0001.json` explicitly supersedes those
preliminary fields and binds the actual serial/saturation seed rules and
qualification configuration. Review must cite that amendment and the actual
input freeze, rather than silently presenting the initial fields as executed.

P1 uses six frozen seeds with alternating arm order, matched Poisson schedules,
24.95 requests/s, 480-second arrival duration and a fixed [60,420) primary
interval, giving a 360-second denominator. The driver reserves a complete
pair independently of outcomes before starting either arm. Each arm starts
fresh worker processes and a new EC directory; request-scoped UUIDs distinguish
repeated entities. Actual server events are still required to qualify cold work.

All scheduled primary arrivals remain in the SLO cohort, including failures,
timeouts, unknown usage, unfinished and never-dispatched requests. Completion
throughput uses completion timestamps in the fixed interval; primary-arrival
completion throughput is a separate quantity. Independent deployment/seed
pairs, rather than individual requests, are the statistical replication unit.

Two reporting limitations were recorded before reading prospective results:

- For abnormal partial dispatch followed by a long drain, the client may
  report a completion-window rate when the independent validator suppresses
  that rate because the primary arrival cohort was not fully dispatched.
  The driver's normal full-pair budget guard avoids this branch. If reached,
  retain raw records and the incomplete disposition; the discrepancy is not
  evidence of a scientific gain or regression.
- P0 group MAE/MAPE can be computed from only those anchors having both
  qualified held-out rounds. Always report the qualified-anchor count and
  every ineligible point; a subset metric is not complete validation of all
  declared held-out anchors.

The later batch template's duplicate `flock` was identified separately and
corrected only in the local future template, as described in the lock review.
The campaign owner confirmed that the actually spooled job used a different,
earlier allocation-lock script; its saved source remains necessary for the
independent final provenance audit.
