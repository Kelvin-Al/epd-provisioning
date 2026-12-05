# Operator revision 3

This operator-only revision starts from calendar2's published host. Scientific
inputs, native observer, analyzer, model calls, and controller are unchanged.
The failed one-second allocation has no admitted model measurement. Its current
terminal EndTime does not establish why the earlier host rejected admission;
rounding or clock skew is a hypothesis, not a diagnosed cause.

Admission requires an authoritative Slurm `TimeLimit` of 5400 seconds, four GPUs,
32 logical CPUs, one node, and the actual running job ID. A scheduler Start/End
interval may differ from TimeLimit by at most 30 seconds; scheduler Start may
be at most 30 seconds ahead of the host observation. These tolerances do not
extend execution. Effective end is the earliest of scheduler EndTime,
StartTime plus 5400 seconds, and the frozen 20:00 HK hard stop. The latest full
start of 18:30 HK remains strict. Significant shortages/oversize intervals,
wrong TimeLimit, late starts and expired allocations are rejected.

Every frozen prior allocation must be terminal, have nonnegative integer elapsed
seconds and integer GPU count, and carry a finite charge matching
`elapsed_seconds * gpu_count / 3600`. All prior charges plus the conservative six
GPU-hour current reservation must fit the unchanged eight GPU-hour total.
The operator independently verifies the frozen prior list against actual sacct
before submission; this host is the second check, not a fresh budget grant.

Before validation, `admission-probe.json` records only selected scheduler resource
and time fields plus host epoch, with exclusive creation and fsync. It excludes
NodeList, user/account, command, working directory, and the full scontrol output.
Failure to validate preserves this diagnostic and starts no container.

Run the local, stdlib-only checks with:

```text
python -B -X utf8 revisions/operator3/test_resource_boundary.py
```

The tests are synthetic. No scheduler, network, authentication, model or GPU is
used. Source/CPU correctness is distinct from actual admission or science.
