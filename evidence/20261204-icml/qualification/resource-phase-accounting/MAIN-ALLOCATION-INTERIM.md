# Completed main allocation reconciliation

The main allocation is completed. Its Slurm interval is reconciled with all
sixteen recorded P0/P1 controller attempts. The supplied ledger snapshot is
interim because a separate followup allocation was still running; this report
does not include that allocation or a final campaign total.

```bash
python -B reconcile_allocation.py \
  --status <EVIDENCE>/results/serving-p1-complete/results/status.json \
  --slurm-ledger <RESOURCE_INTERIM_LEDGER> --job-id 845063 \
  --reserved-gpus 4 --output <NEW_OUTPUT>/main-allocation-accounting.json \
  --markdown <NEW_OUTPUT>/main-allocation-table.md
```

The source status remains bound to SHA-256
`d2162fc2a18e68c60ff65e99e5c63953458fb5e36a8598edb8347e3d3d45b525`.
The ledger SHA-256 is
`473c32fc651333abfbd1d93eef4b5fb80afd4b7d43a718fafa0e15cc6153f3ee`.
The original controller-only report is preserved and its pending wording
describes that earlier reporting stage. This document and the new allocation
report add the completed main allocation boundaries.

Start/End and ElapsedRaw agree at 11,743 seconds. AllocTRES independently
specifies four GPUs, matching the report's reservation count. All phases lie
inside the allocation and do not overlap. Their durations, controller gaps,
and outside-controller intervals exactly partition the allocation using
integer microsecond arithmetic before conversion to GPU-hours.

The allocation total is **13.047777778 reserved GPU-hours**. P0 accounts for
3.393608080, P1 for 7.895124242, and unassigned intervals for 1.759045456.
The unassigned total includes 1,258.195662 seconds before the controller,
163.546538 seconds after it, and 161.398710 seconds of controller gaps.
No activity labels are inferred for those intervals.

All phase charges use **four reserved GPUs**, including CPU freeze/score
intervals and P0's two deployed GPU roles. These are reservation-time charges,
not GPU busy time, one calibration algorithm's cost, or estimator-specific
cost comparisons. P0 includes heldout evaluation as well as shared training
capture and estimator freeze. No monetary price or cost-saving claim is made.

The script reads only the explicitly selected completed top-level allocation.
It rejects duplicate/non-numeric job identities, unfinished allocations,
inconsistent elapsed times, GPU counts, or undeclared timestamp timezones.
An invalid phase partition is retained as INCONCLUSIVE rather than accepted.
The original and new report files are not overwritten by the CLI.
