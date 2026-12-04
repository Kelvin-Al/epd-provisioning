# Recorded resource-phase accounting

This first-stage report accounts only the completed main controller status.
It records P0 training capture, shared estimator freeze, heldout capture,
scoring, and all twelve P1 arm attempts. Every interval is charged against
**four reserved GPUs**, including CPU-only freeze/score work and P0 intervals
that used fewer deployed GPU roles. No utilization or kernel-busy time is
inferred.

```bash
python -B account_status.py \
  --status <EVIDENCE>/results/serving-p1-complete/results/status.json \
  --reserved-gpus 4 --output <NEW_OUTPUT>/main-phase-accounting.json \
  --markdown <NEW_OUTPUT>/main-phase-table.md
```

The source status SHA-256 is
`d2162fc2a18e68c60ff65e99e5c63953458fb5e36a8598edb8347e3d3d45b525`.
The script is standard-library-only, reads input without changing it, and
refuses to overwrite report files. Timestamp arithmetic uses integer
microseconds before conversion to seconds and reserved GPU-hours.

For this status, all 16 recorded intervals have complete timestamps, lie
within the controller's start/finish window, and do not overlap. The phase
intervals plus explicitly unassigned gaps exactly partition that window.
An attempt's duration includes its outer controller launch and completion
interval; it is not just the request measurement window.

The unassigned gaps are **not** subdivided by assumption. They may include
publication waits, controller bookkeeping, setup or teardown. The status
window itself is shorter than the entire scheduler allocation: bootstrap or
publication time before controller start and teardown after controller
finish have not yet been accounted from Slurm.

Final top-level Slurm accounting is pending. Consequently, allocation-wide
containment, total allocation GPU-hours and all outside-controller time are
explicitly unverified. P2/P3 and any other allocation will be incorporated
only after their final source records are supplied. Do not treat the present
controller window as the whole campaign's allocation interval, and do not
sum Slurm job rows and their child batch/extern steps as separate allocations.

This is reservation-time accounting, not estimator-specific cost analysis.
The P0 group includes heldout evaluation and scoring as well as training.
Neither the P0 study total nor the entire campaign total is the cost of one
calibration algorithm. No estimator-specific cost advantage, active-role
utilization, throughput advantage or answer-quality conclusion follows.
