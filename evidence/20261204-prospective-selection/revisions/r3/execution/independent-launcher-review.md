# Independent launcher review

Disposition: **PASS for local source and CPU boundaries only**. Scientific execution remains **INCONCLUSIVE**. No remote command, GPU operation, container execution or performance result was used for this review.

The reviewed hashes are in `independent-launcher-review.json`. All31 execution CPU tests pass, and `campaign.sbatch` passes `bash -n`.

The launcher binds the current scalar RUNNING allocation to one node,32 logical CPUs and4 GPUs; charges prior task allocations conservatively; and uses the minimum of actual scheduler end, cumulative remaining grant and the calendar hard stop. The nominal600minutes is an upper cap. Complete mandatory stages must fit, while optional reserve may shrink by scheduler rounding or previously charged failure time.

The shared600second preflight clock covers SIF hashing, container startup and qualification. The host watchdog stops an unqualified container even if the container entry never runs. Qualification and finished records are atomically replaced. The driver's explicit deadline is actual allocation end minus the separately reserved600second postflight interval, so the outer process timeout and the controller's whole-arm admission use the same boundary.

Only one task-owned flock is held. Old source/model/prior roots are read-only binds; the new package is qualified from `runtime/native/vllm`. Host and container parents move to the server30 logical set after the original32 are captured; clients retain2 logical IDs. Cleanup uses birth-matched owned groups and the host's independent allocation/calendar stop. Restoring32 for postflight occurs after scientific descendants are stopped.

The self-referential `execution/frozen-identities.json` exclusion is explicit. The owner must bind that small identity record through the separate immutable transport/publication envelope. This review does not independently certify my own driver/pool source and does not replace the actual allocation's Linux, container, model, source and GPU-idle observations.
