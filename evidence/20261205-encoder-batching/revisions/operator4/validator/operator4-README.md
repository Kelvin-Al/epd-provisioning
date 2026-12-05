# Operator revision 4: deployment port isolation

Only port allocation and its bind probe change from the original controller.
Each of six deployments uses base port
`20000 + (job_id % 150) * 60 + deployment_index * 8` and five consecutive
loopback ports. For all residues, these blocks are disjoint across the six
deployments and remain below 32768. Concurrent jobs with identical residues
can still collide; the fixed probe fails closed rather than choosing a new port.

The probe sets `SO_REUSEADDR` before binding, matching the native server's
reuse behavior. It never enables `SO_REUSEPORT`. All created sockets, including
one whose bind fails, are closed. It is an availability probe, not a reservation;
another process can claim a port before server startup, which remains a failure.

The observed prior address-in-use exception is retained. TIME_WAIT is a plausible
cause, not an established diagnosis. No failed calibration data is reused or
rewritten by this source. Scientific deployment order, inputs, windows, source
qualification, prediction freeze, analysis and deadlines remain unchanged.

CPU checks:

```text
python -B -X utf8 revisions/operator4/test_ports.py
```

Windows runs six source/mock checks and skips the two Linux-specific syscall
fixtures. To check just those fixtures in a fresh task-owned Linux directory,
copy only `controller.py` and `test_ports.py` and run:

```text
python3 -B -X utf8 test_ports.py PortTests.test_linux_live_listener_is_rejected PortTests.test_linux_reuseaddr_allows_own_time_wait
```

These two fixtures use only loopback ephemeral TCP sockets and temporary process
state. They require no model, GPU, scheduler, authentication, or dataset. The
full source-equivalence test additionally reads the original controller at the
relative `../../execution/controller.py` location. A source/mock PASS does not
establish native server startup or scientific qualification.
